#!/usr/bin/env python3
"""
Two-Tier Context Harvester, Multi-Epic Partitioning & Handoff Telemetry Tool.
- Harvest Mode (Default): Prints PROJECT_LEDGER.md, active epic state, implementer activity,
  git status across repositories, open contract RFCs, and active Kanban tasks.
- State Mode (--state): Writes epic state to .devtool/state/<epic_slug>.md (<= 20 lines)
  and renders .devtool/assistant_state.md rollup under fcntl.flock concurrency protection.
- Log Mode (--log): Appends structured programmer activity to .devtool/logs/activity_<epic_slug>.log
  and refreshes .devtool/activity_stream.log rollup under fcntl.flock concurrency protection.
- Compaction Mode (--complete <slug> "<summary>"): Appends permanent milestone to PROJECT_LEDGER.md,
  archives epic state and activity log to .devtool/archive/, and refreshes rollups.
- Prompt Mode (--emit-prompt <mode>): Emits deterministic handoff prompts across the four-persona roles.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import importlib.util
import json
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any

_KIT_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_KIT_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_KIT_SCRIPTS_DIR))

import _state_envelope
import project_charter

validate_state_dir_markdown = _state_envelope.validate_state_dir_markdown

WORKSPACE_ROOT = Path.home() / "Projects"
REPOS = ["ai-agent-tools", "D3Nexus", "lyrics-sync", "nexus"]
MAX_STATE_LINES = 20
COMPACT_MAX_BYTES = 4096
_AMBIENT_GIT_VARS: tuple[str, ...] = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
)
_SNAPSHOT_TRUNCATION_RE = re.compile(r"^\.\.\. \(truncated (\d+) lines; see (.+)\)$")
_WRAPPED_CONTINUATION_RE = (
    r"(?:\r?\n[ \t]+(?![ \t]|[-*+]\s|\d+\.\s|>\s|#{1,6}\s|\*\*[^*]+\*\*:)\S[^\n\r]*)*"
)
_BLOCKQUOTED_WRAPPED_CONTINUATION_RE = (
    r"(?:\r?\n(?:>(?:[ \t]{2,}|\t)|[ \t]+)"
    r"(?![ \t]|[-*+]\s|\d+\.\s|>\s|#{1,6}\s|\*\*[^*]+\*\*:)\S[^\n\r]*)*"
)
DEFAULT_PROGRAMMER_MODEL = "gemini-4-hydrogen-xhigh"
DEFAULT_PROGRAMMER_EFFORT = "xhigh"
LEGACY_PROGRAMMER_MODELS = frozenset({"gemini-3.8-flash", "gemini-3.8-flash-high"})
EXTRA_EFFORT_ALIASES = frozenset({"extra", "extra-high", "extra_high", "xhigh"})
CHECKPOINT_EVENTS: tuple[str, ...] = (
    "gate2_tasks_locked",
    "subagent_returned",
    "wave_merged",
    "model_unavailable",
    "turn_budget",
    "low_quota_stop",
    "quota_low",
    "low_disk_space",
)
ROLE_CHOICES: tuple[str, ...] = (
    "architect",
    "orchestrator",
    "programmer",
    "assistant",
)

DEFAULT_LEDGER_TEMPLATE = """# Project Architectural Ledger & Feature History (Permanent)

## 1. System Topology & Core Invariants
- **Hub (`D3Nexus`)**: Physical SSOT for `shared-contracts/`, Rust core + FastAPI engine, Flutter client.
- **Satellites (`lyrics-sync`, `nexus`)**: Outbound symlinks to `shared-contracts/`, mechanically verified by `check_contracts.py`.
- **Workflows (`ai-agent-tools`)**: Bilingual TOC (`doc-designer`), Contract-First `task_01` sequencing (`dev-designer`).

## 2. Completed Epics & Architectural Milestones
"""


def _load_module_by_path(module_name: str, module_path: Path) -> Any:
    """Load a kit helper module by path and register it in sys.modules."""
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(str(existing.__file__)).resolve() == module_path.resolve():
            return existing
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load module '{module_name}' from {module_path}")
    module: ModuleType = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_persona_config() -> Any:
    """Load scripts/persona_config.py by explicit path."""
    return _load_module_by_path(
        "persona_config", _KIT_SCRIPTS_DIR / "persona_config.py"
    )


def _load_reviewer_sandbox() -> Any:
    """Load scripts/reviewer_sandbox.py by explicit path."""
    return _load_module_by_path(
        "reviewer_sandbox", _KIT_SCRIPTS_DIR / "reviewer_sandbox.py"
    )


def _load_dev_config() -> Any:
    """Load scripts/dev_config.py by explicit path."""
    return _load_module_by_path("dev_config", _KIT_SCRIPTS_DIR / "dev_config.py")


def _cached_quota_snapshot(
    real_home: str | Path | None = None,
) -> dict[str, Any] | None:
    """Best-effort read of cached quota telemetry without network or CLI subprocesses."""
    try:
        dc = _load_dev_config()
        snap = dc.extract_cached_quota_snapshot(Path(_real_home(real_home)))
    except Exception:
        return None
    return snap if isinstance(snap, dict) and snap else None


def _load_observation_log_tools() -> Any:
    """Load scripts/observation_log_tools.py by explicit path."""
    return _load_module_by_path(
        "observation_log_tools", _KIT_SCRIPTS_DIR / "observation_log_tools.py"
    )


def _load_epic_docs() -> Any:
    """Load skills/dev-implementation/resources/scripts/_epic_docs.py by explicit path."""
    return _load_module_by_path(
        "_epic_docs",
        _KIT_SCRIPTS_DIR.parent
        / "skills"
        / "dev-implementation"
        / "resources"
        / "scripts"
        / "_epic_docs.py",
    )


def _load_full_auto_mode() -> Any:
    """Load scripts/full_auto_mode.py by explicit path."""
    return _load_module_by_path(
        "full_auto_mode", _KIT_SCRIPTS_DIR / "full_auto_mode.py"
    )


def _load_task_contract() -> Any:
    """Load skills/dev-implementation/resources/scripts/task_contract.py by explicit path."""
    return _load_module_by_path(
        "task_contract",
        _KIT_SCRIPTS_DIR.parent
        / "skills"
        / "dev-implementation"
        / "resources"
        / "scripts"
        / "task_contract.py",
    )


def normalize_role(role: str) -> str:
    """Normalize legacy 'assistant' role alias to 'architect'."""
    cleaned = role.lower().strip()
    return "architect" if cleaned == "assistant" else cleaned


def print_section(title: str) -> None:
    print(f"\n{'=' * 65}\n📌 {title}\n{'=' * 65}")


def print_role_banner(role: str) -> None:
    norm_role = normalize_role(role)
    if norm_role == "architect":
        print("=" * 65)
        print("🏛️ [PERSONA: Role 2.1 AI Architect & Reviewer]")
        print("⛔ READ-ONLY DESIGN & REVIEW: Author specs, plans, and reviews only.")
        print(
            "   Strictly prohibited from editing src/ or tests/ or executing code edits."
        )
        print("=" * 65)
    elif norm_role == "orchestrator":
        print("=" * 65)
        print("🎭 [PERSONA: Role 2.2 Orchestrator]")
        print(
            "⛔ NO IMPLEMENTATION: Strictly prohibited from reading/editing src/ or tests/"
        )
        print(
            "   or running test suites in main session. Coordinates & verifies Role 2.1/2.3."
        )
        print("=" * 65)
    elif norm_role in ("programmer", "implementer", "worker"):
        print("=" * 65)
        print("💻 [PERSONA: Role 2.3 Programmer — Senior TDD Software Engineer]")
        print("🎯 STRICT TDD & FIDELITY: Enforcing Red-Green-Refactor, Clean Code,")
        print("   Allowed files boundaries, and zero test fakery.")
        print("=" * 65)


def resolve_primary_repo_root(cwd: Path | None = None) -> Path:
    target_cwd = cwd or Path.cwd()
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=target_cwd,
            capture_output=True,
            text=True,
            check=True,
        )
        common_dir = Path(res.stdout.strip())
        if not common_dir.is_absolute():
            common_dir = (target_cwd / common_dir).resolve()
        return common_dir.parent
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return target_cwd


def resolve_current_worktree_root(cwd: Path | None = None) -> Path:
    target_cwd = cwd or Path.cwd()
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=target_cwd,
            capture_output=True,
            text=True,
            check=True,
        )
        top = Path(res.stdout.strip())
        if not top.is_absolute():
            top = (target_cwd / top).resolve()
        return top
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return target_cwd


def resolve_workspace_root(explicit_root: str | None = None) -> Path:
    if explicit_root:
        return Path(explicit_root).resolve()
    env_root = os.environ.get("WORKSPACE_ROOT")
    if env_root:
        return Path(env_root).resolve()
    primary = resolve_primary_repo_root()
    if primary.name in REPOS:
        return primary.parent
    for candidate in [Path.home() / "Projects", Path.home() / "AllProjects"]:
        if candidate.exists():
            return candidate.resolve()
    return primary


def resolve_current_epic_slug(cwd: Path | None = None) -> str:
    target_cwd = cwd or Path.cwd()
    try:
        res = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=target_cwd,
            capture_output=True,
            text=True,
            check=True,
        )
        branch = res.stdout.strip()
        if branch.startswith("epic/"):
            return branch[5:]
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return "general"
    return "general"


def _atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text via sibling temporary file, fsync, and os.replace."""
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


_MEMORY_LOCK_REGISTRY_GUARD = threading.Lock()
_INPROC_MEMORY_LOCKS: dict[Path, threading.RLock] = {}
_ACTIVE_MEMORY_FLOCKS: dict[Path, tuple[int, Any]] = {}


@contextlib.contextmanager
def file_lock(devtool_dir: Path) -> Iterator[None]:
    """Acquire a reentrant thread+process exclusive flock on `<devtool_dir>/.memory.lock`."""
    devtool_dir.mkdir(parents=True, exist_ok=True)
    lock_file = (devtool_dir / ".memory.lock").resolve()
    with _MEMORY_LOCK_REGISTRY_GUARD:
        rlock = _INPROC_MEMORY_LOCKS.setdefault(lock_file, threading.RLock())
    rlock.acquire()
    try:
        active = _ACTIVE_MEMORY_FLOCKS.get(lock_file)
        if active is None:
            handle = lock_file.open("a+", encoding="utf-8")
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            except BaseException:
                with contextlib.suppress(OSError):
                    handle.close()
                raise
            _ACTIVE_MEMORY_FLOCKS[lock_file] = (1, handle)
        else:
            depth, handle = active
            _ACTIVE_MEMORY_FLOCKS[lock_file] = (depth + 1, handle)
        try:
            yield
        finally:
            cur_depth, cur_handle = _ACTIVE_MEMORY_FLOCKS[lock_file]
            if cur_depth > 1:
                _ACTIVE_MEMORY_FLOCKS[lock_file] = (cur_depth - 1, cur_handle)
            else:
                _ACTIVE_MEMORY_FLOCKS.pop(lock_file, None)
                with contextlib.suppress(OSError):
                    fcntl.flock(cur_handle.fileno(), fcntl.LOCK_UN)
                with contextlib.suppress(OSError):
                    cur_handle.close()
    finally:
        rlock.release()


def migrate_legacy_storage(devtool_dir: Path) -> None:
    state_dir = devtool_dir / "state"
    logs_dir = devtool_dir / "logs"
    legacy_state = devtool_dir / "assistant_state.md"
    legacy_log = devtool_dir / "activity_stream.log"

    if legacy_state.exists() and not state_dir.exists():
        with contextlib.suppress(OSError):
            state_dir.mkdir(parents=True, exist_ok=True)
            gen_state = state_dir / "general.md"
            if not gen_state.exists():
                gen_state.write_text(
                    legacy_state.read_text(encoding="utf-8"), encoding="utf-8"
                )

    if legacy_log.exists() and not logs_dir.exists():
        with contextlib.suppress(OSError):
            logs_dir.mkdir(parents=True, exist_ok=True)
            gen_log = logs_dir / "activity_general.log"
            if not gen_log.exists():
                gen_log.write_text(
                    legacy_log.read_text(encoding="utf-8"), encoding="utf-8"
                )


def migrate_harvest_storage(root: Path) -> None:
    """Migrate legacy storage in every .devtool directory the full harvest scans."""
    for d_dir in [root / ".devtool"] + [root / r / ".devtool" for r in REPOS]:
        if d_dir.exists():
            migrate_legacy_storage(d_dir)


def ensure_ledger(root: Path) -> Path:
    devtool_dir = root / ".devtool"
    devtool_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = devtool_dir / "PROJECT_LEDGER.md"
    if not ledger_path.exists():
        ledger_path.write_text(DEFAULT_LEDGER_TEMPLATE, encoding="utf-8")
    return ledger_path


def read_tail(file_path: Path, lines: int = 15) -> str:
    if not file_path.exists():
        return ""
    content = file_path.read_text(encoding="utf-8").splitlines()
    return "\n".join(content[-lines:])


def enforce_state_line_limit(
    epic_slug: str,
    role: str,
    decisions: str,
    status: str,
    next_step: str,
    prompt: str,
) -> str:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    base_headers = [
        f"# Active Epic: {epic_slug}",
        f"- Role: {role} | Updated: {timestamp}",
        "",
        "## Recent Decisions Locked:",
    ]
    middle_headers = [
        "",
        "## Repo/Task Status:",
        f"- {status}" if status else "- In progress",
        "",
        "## Next Immediate Step:",
        f"- {next_step}" if next_step else "- Continue task execution",
    ]

    dec_lines = [l.strip() for l in decisions.splitlines() if l.strip()]
    if not dec_lines:
        dec_lines = ["- Initialized state snapshot"]

    prompt_lines: list[str] = []
    if prompt:
        prompt_lines = ["", "## Custom Prompt / Notes:"]
        prompt_lines.extend([l.strip() for l in prompt.splitlines() if l.strip()])

    total_lines = base_headers + dec_lines + middle_headers + prompt_lines
    if len(total_lines) <= MAX_STATE_LINES:
        return "\n".join(total_lines)

    # Budget lines to keep total <= MAX_STATE_LINES while preserving all 4 fields
    overhead = len(base_headers) + len(middle_headers)
    remaining_budget = MAX_STATE_LINES - overhead
    if remaining_budget <= 2:
        return "\n".join(base_headers + dec_lines[:1] + middle_headers)

    dec_budget = min(len(dec_lines), max(2, remaining_budget - 3))
    trimmed_dec = dec_lines[:dec_budget]
    lines_so_far = base_headers + trimmed_dec + middle_headers
    room_for_prompt = MAX_STATE_LINES - len(lines_so_far)

    if room_for_prompt >= 2 and prompt_lines:
        trimmed_prompt = prompt_lines[:room_for_prompt]
        return "\n".join(lines_so_far + trimmed_prompt)
    return "\n".join(lines_so_far)


def render_assistant_state_rollup(devtool_dir: Path) -> None:
    state_dir = devtool_dir / "state"
    if not state_dir.exists():
        return
    state_files = sorted(state_dir.glob("*.md"))
    parts: list[str] = []
    for sf in state_files:
        if not _state_envelope.is_valid_state_markdown_file(sf):
            continue
        content = sf.read_text(encoding="utf-8").strip()
        if content:
            parts.append(content)
    rollup = devtool_dir / "assistant_state.md"
    if parts:
        _atomic_write_text(rollup, "\n\n---\n\n".join(parts) + "\n")
    elif rollup.exists():
        _atomic_write_text(rollup, "No active epic state.\n")


def refresh_activity_stream_rollup(devtool_dir: Path) -> None:
    logs_dir = devtool_dir / "logs"
    if not logs_dir.exists():
        return
    all_entries: list[str] = []
    for lf in sorted(logs_dir.glob("activity_*.log")):
        lines = [l for l in lf.read_text(encoding="utf-8").splitlines() if l.strip()]
        all_entries.extend(lines)
    all_entries.sort()
    recent = all_entries[-50:]
    rollup = devtool_dir / "activity_stream.log"
    _atomic_write_text(rollup, "\n".join(recent) + ("\n" if recent else ""))


def parse_markdown_gate_row(line_str: str) -> dict[str, object] | None:
    line = line_str.strip()
    if not line.startswith("|") or not line.endswith("|"):
        return None
    if re.match(r"^\|(?:\s*:?-+:?\s*\|)+$", line):
        return None
    inner = line[1:-1]
    raw_cells = re.split(r"(?<!\\)\|", inner)
    if len(raw_cells) < 7:
        return None
    cells = [c.strip().replace(r"\|", "|") for c in raw_cells]
    if cells[0].lower() == "timestamp":
        return None
    try:
        gate_num = int(cells[2])
    except (ValueError, TypeError):
        return None
    approved_cell = cells[4]
    entry_row: dict[str, object] = {
        "timestamp": cells[0],
        "epic": cells[1],
        "gate": gate_num,
        "commit": cells[3],
        "approved": approved_cell,
        "deviations": cells[5],
        "by": cells[6],
    }
    if approved_cell.strip().upper().startswith("REVOKED"):
        entry_row["status"] = "REVOKED"
    return entry_row


def parse_gate_ledger_markdown(md_path: Path) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    if not md_path.exists():
        return entries
    for line in md_path.read_text(encoding="utf-8").splitlines():
        parsed = parse_markdown_gate_row(line)
        if parsed is not None:
            entries.append(parsed)
    return entries


@dataclass
class _GateLedgerLockSlot:
    rlock: threading.RLock = field(default_factory=threading.RLock)
    depth: int = 0
    handle: Any = None


_GATE_LEDGER_LOCK_GUARD = threading.Lock()
_GATE_LEDGER_LOCK_SLOTS: dict[Path, _GateLedgerLockSlot] = {}


@contextlib.contextmanager
def gate_ledger_lock(devtool_dir: Path) -> Iterator[Any]:
    """Acquire a reentrant thread+process exclusive lock on `devtool_dir/state/gate_ledger.jsonl`."""
    state_dir = devtool_dir / "state"
    jsonl_path = state_dir / "gate_ledger.jsonl"
    lock_key = jsonl_path.resolve()
    with _GATE_LEDGER_LOCK_GUARD:
        slot = _GATE_LEDGER_LOCK_SLOTS.setdefault(lock_key, _GateLedgerLockSlot())
    slot.rlock.acquire()
    try:
        if slot.depth == 0:
            state_dir.mkdir(parents=True, exist_ok=True)
            handle = jsonl_path.open("a+", encoding="utf-8")
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            except BaseException:
                with contextlib.suppress(OSError):
                    handle.close()
                raise
            slot.handle = handle
            slot.depth = 1
        else:
            slot.depth += 1
        try:
            yield slot.handle
        finally:
            if slot.depth > 1:
                slot.depth -= 1
            else:
                cur_handle = slot.handle
                slot.handle = None
                slot.depth = 0
                if cur_handle is not None:
                    with contextlib.suppress(OSError):
                        cur_handle.flush()
                    with contextlib.suppress(OSError):
                        fcntl.flock(cur_handle.fileno(), fcntl.LOCK_UN)
                    with contextlib.suppress(OSError):
                        cur_handle.close()
    finally:
        slot.rlock.release()


def _gate_entry_key(entry: Mapping[str, object]) -> tuple[str, str, str, str]:
    return (
        str(entry.get("timestamp")),
        str(entry.get("epic")),
        str(entry.get("gate")),
        str(entry.get("commit")),
    )


def parse_gate_timestamp_utc(raw: object) -> datetime | None:
    """Parse an ISO-8601 gate-ledger timestamp into a UTC-aware datetime, or None if invalid."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    return _state_envelope._parse_iso_datetime(raw)


def gate_entry_utc_sort_key(entry: Mapping[str, object]) -> tuple[int, datetime, str]:
    """Chronological UTC sort key placing valid timestamps first and unparsable strings in a deterministic tail bucket."""
    raw_ts = str(entry.get("timestamp", ""))
    parsed = parse_gate_timestamp_utc(entry.get("timestamp"))
    if parsed is not None:
        return (0, parsed, "")
    return (1, datetime.min.replace(tzinfo=timezone.utc), raw_ts)


_gate_entry_sort_key = gate_entry_utc_sort_key


def _parse_gate_ledger_jsonl_text(raw_jsonl: str) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    for line in raw_jsonl.splitlines():
        line_str = line.strip()
        if not line_str:
            continue
        try:
            data = json.loads(line_str)
        except Exception:
            continue
        if isinstance(data, dict):
            entries.append(data)
    return entries


def _dedup_and_sort_gate_entries(
    entries: Sequence[dict[str, object]],
) -> list[dict[str, object]]:
    seen: set[tuple[str, str, str, str]] = set()
    unique: list[dict[str, object]] = []
    for entry in entries:
        key = _gate_entry_key(entry)
        if key in seen:
            continue
        seen.add(key)
        unique.append(entry)
    return sorted(unique, key=_gate_entry_sort_key)


def _read_locked_jsonl_text(handle: Any) -> str:
    handle.flush()
    handle.seek(0)
    return str(handle.read())


def _append_jsonl_entries_locked(
    handle: Any,
    raw_existing: str,
    entries: Sequence[Mapping[str, object]],
) -> None:
    if not entries:
        return
    handle.seek(0, os.SEEK_END)
    prefix = "\n" if (raw_existing and not raw_existing.endswith("\n")) else ""
    handle.write(prefix + "".join(json.dumps(dict(e)) + "\n" for e in entries))
    handle.flush()


def hydrate_gate_ledger_jsonl_if_needed(
    devtool_dir: Path,
    *,
    already_locked: bool = False,
) -> None:
    state_dir = devtool_dir / "state"
    jsonl_path = state_dir / "gate_ledger.jsonl"
    md_path = devtool_dir / "GATE_LEDGER.md"
    if not md_path.exists() or not parse_gate_ledger_markdown(md_path):
        return

    lock_ctx: contextlib.AbstractContextManager[Any] = (
        contextlib.nullcontext(None)
        if already_locked
        else gate_ledger_lock(devtool_dir)
    )
    with lock_ctx as locked_handle:
        existing_md_entries = parse_gate_ledger_markdown(md_path)
        if not existing_md_entries:
            return
        if locked_handle is not None:
            raw_jsonl = _read_locked_jsonl_text(locked_handle)
        elif jsonl_path.exists():
            raw_jsonl = jsonl_path.read_text(encoding="utf-8")
        else:
            raw_jsonl = ""

        seen = {_gate_entry_key(e) for e in _parse_gate_ledger_jsonl_text(raw_jsonl)}
        missing: list[dict[str, object]] = []
        for entry in existing_md_entries:
            key = _gate_entry_key(entry)
            if key in seen:
                continue
            seen.add(key)
            missing.append(entry)

        if not missing:
            return

        if locked_handle is not None:
            _append_jsonl_entries_locked(locked_handle, raw_jsonl, missing)
        else:
            state_dir.mkdir(parents=True, exist_ok=True)
            prefix = "\n" if (raw_jsonl and not raw_jsonl.endswith("\n")) else ""
            with jsonl_path.open("a", encoding="utf-8") as f:
                f.write(
                    prefix
                    + "".join(json.dumps(dict(entry)) + "\n" for entry in missing)
                )
                f.flush()


def render_gate_ledger_markdown(devtool_dir: Path) -> Path:
    md_path = devtool_dir / "GATE_LEDGER.md"
    with gate_ledger_lock(devtool_dir) as locked_handle:
        hydrate_gate_ledger_jsonl_if_needed(devtool_dir)
        entries = _dedup_and_sort_gate_entries(
            _parse_gate_ledger_jsonl_text(_read_locked_jsonl_text(locked_handle))
        )

        lines = [
            "# Gate Approval Ledger (Permanent)",
            "",
            "| Timestamp | Epic | Gate | Commit | Approved Scope | Deviations | By |",
            "|---|---|---|---|---|---|---|",
        ]
        for e in entries:
            ts = str(e.get("timestamp", "")).replace("|", r"\|")
            ep = str(e.get("epic", "")).replace("|", r"\|")
            gt = str(e.get("gate", "")).replace("|", r"\|")
            cm = str(e.get("commit", "")).replace("|", r"\|")
            ap = str(e.get("approved", "")).replace("|", r"\|")
            dev = str(e.get("deviations", "")).replace("|", r"\|")
            by_user = str(e.get("by", "")).replace("|", r"\|")
            lines.append(f"| {ts} | {ep} | {gt} | {cm} | {ap} | {dev} | {by_user} |")

        _atomic_write_text(md_path, "\n".join(lines) + "\n")
    return md_path


def resolve_target_devtool_dir(root: Path, repo: str | None = None) -> Path:
    if not repo or repo == "workspace" or root.name == repo:
        return root / ".devtool"
    candidate = root / repo
    if (candidate / ".git").exists() or (candidate / ".devtool").exists():
        return candidate / ".devtool"
    sibling = root.parent / repo
    if root.name in REPOS and (
        (sibling / ".git").exists() or (sibling / ".devtool").exists()
    ):
        return sibling / ".devtool"
    if not (root / ".git").exists():
        return candidate / ".devtool"
    return root / ".devtool"


def _profile_folder_from_path(path_value: str | Path) -> str:
    parts = Path(path_value).expanduser().parts
    for idx, part in enumerate(parts):
        if part == "antigravity_homes" and idx + 1 < len(parts):
            candidate = parts[idx + 1].strip().lstrip("@")
            if candidate and candidate not in (".", ".."):
                return candidate
    return ""


def detect_current_profile(
    root: Path | None = None,
    *,
    real_home: str | Path | None = None,
) -> str:
    """Resolve active profile identifier prioritizing env and folder names before email or fallback."""
    env_profile = (
        (os.environ.get("AGY_PROFILE", "") or os.environ.get("ANTIGRAVITY_PROFILE", ""))
        .strip()
        .lstrip("@")
    )
    if env_profile:
        return env_profile

    home_str = os.environ.get("HOME", "")
    folder_profile = _profile_folder_from_path(home_str) if home_str else ""
    if folder_profile:
        return folder_profile

    target_root = root.resolve() if root is not None else None
    if target_root is not None:
        try:
            ps_out = subprocess.check_output(["ps", "-eo", "command"], text=True)
            for line in ps_out.splitlines():
                if (
                    ("agy" in line or "Antigravity IDE" in line)
                    and "antigravity_homes" in line
                    and (f"--add-dir={target_root}" in line or str(target_root) in line)
                ):
                    m = re.search(r"antigravity_homes/([^/\s]+)", line)
                    if m:
                        return m.group(1).strip().lstrip("@")
        except Exception:  # noqa: S110
            pass

    base_home = (
        Path(real_home).expanduser() if real_home else Path(os.path.expanduser("~"))
    )
    homes_dir = (
        base_home
        if base_home.parent.name == "antigravity_homes"
        else base_home / "antigravity_homes"
    )
    if (
        homes_dir.name == "antigravity_homes"
        and homes_dir.is_dir()
        and target_root is not None
    ):
        try:
            target_uri = f"file://{target_root}"
            matching: list[tuple[float, Path]] = []
            for h in sorted(homes_dir.iterdir()):
                if not h.is_dir():
                    continue
                ws_storage = h / "data" / "User" / "workspaceStorage"
                if not ws_storage.is_dir():
                    continue
                entries = sorted(
                    ws_storage.iterdir(),
                    key=lambda x: x.stat().st_mtime,
                    reverse=True,
                )
                for ws_entry in entries:
                    ws_json = ws_entry / "workspace.json"
                    if ws_json.is_file():
                        try:
                            ws_data = json.loads(ws_json.read_text(encoding="utf-8"))
                            if ws_data.get("folder") == target_uri:
                                matching.append((ws_entry.stat().st_mtime, h))
                                break
                        except Exception:  # noqa: S110
                            pass
            if matching:
                matching.sort(key=lambda x: x[0], reverse=True)
                return matching[0][1].name
        except Exception:  # noqa: S110
            pass

    if target_root is not None:
        settings_file = target_root / ".vscode" / "settings.json"
        if settings_file.is_file():
            try:
                s_data = json.loads(settings_file.read_text(encoding="utf-8"))
                title_val = s_data.get("window.title", "")
                if isinstance(title_val, str):
                    m_existing = re.search(r"\[@([a-zA-Z0-9_\-\.]+)\]", title_val)
                    if m_existing:
                        return m_existing.group(1)
            except Exception:  # noqa: S110
                pass

    if home_str and (Path(home_str) / "data").is_dir():
        email_id = extract_email_id_from_profile(Path(home_str))
        if email_id:
            return email_id

    return os.environ.get("USER", "").strip()


def extract_email_id_from_profile(profile_dir: Path) -> str | None:
    db_path = profile_dir / "data" / "User" / "globalStorage" / "state.vscdb"
    if not db_path.exists():
        return None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT value FROM ItemTable WHERE key = 'google.google-antigravity'"
        )
        row = cursor.fetchone()
        conn.close()
        if row and row[0]:
            data = json.loads(row[0])
            storage = data.get("antigravity-storage", {})
            username = storage.get("agy.onboarding.lastLoginUsername")
            if username:
                return username.split("@")[0] if "@" in username else username
    except Exception:  # noqa: S110
        pass
    return None


def _is_pool_slot_worktree(root: Path) -> bool:
    """Return True when root is an ephemeral worker-pool slot or replay worktree."""
    if _state_envelope._is_slot_worktree(root):
        return True
    try:
        resolved = root.resolve()
    except OSError:
        resolved = root
    if resolved != root and _state_envelope._is_slot_worktree(resolved):
        return True
    git_marker = root / ".git"
    if git_marker.is_file():
        try:
            for line in git_marker.read_text(
                encoding="utf-8", errors="replace"
            ).splitlines():
                stripped = line.strip()
                if stripped.startswith("gitdir:"):
                    gitdir_text = stripped[len("gitdir:") :].strip().replace("\\", "/")
                    if re.search(r"-slot-\d+(/|$)", gitdir_text):
                        return True
        except OSError:
            return False
    return False


def _is_tracked_vscode_settings_in_secondary_worktree(root: Path) -> bool:
    """Return True when `root` is a linked git worktree and `.vscode/settings.json` is git-tracked."""
    if not (root / ".git").is_file():
        return False
    try:
        res = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "ls-files",
                "--error-unmatch",
                ".vscode/settings.json",
            ],
            capture_output=True,
            check=False,
        )
        return res.returncode == 0
    except OSError:
        return False


def _is_title_sync_disabled() -> bool:
    return os.environ.get("D3NEXUS_NO_SYNC_TITLE", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def _should_sync_title(*, cli_no_sync: bool = False) -> bool:
    return not (cli_no_sync or _is_title_sync_disabled())


def sync_window_title(
    root: Path,
    epic_slug: str | None = None,
    stage_override: str | None = None,
    profile_override: str | None = None,
) -> None:
    if _is_title_sync_disabled():
        return
    if _is_pool_slot_worktree(
        root
    ) or _is_tracked_vscode_settings_in_secondary_worktree(root):
        return
    vscode_dir = root / ".vscode"
    settings_file = vscode_dir / "settings.json"
    vscode_dir.mkdir(parents=True, exist_ok=True)

    primary_for_root = resolve_primary_repo_root(root)
    if not settings_file.exists():
        primary_settings = primary_for_root / ".vscode" / "settings.json"
        if primary_for_root != root and primary_settings.exists():
            try:
                settings_file.write_text(
                    primary_settings.read_text(encoding="utf-8"), encoding="utf-8"
                )
            except Exception:
                settings_file.write_text("{}\n", encoding="utf-8")
        else:
            settings_file.write_text("{}\n", encoding="utf-8")

    REPO_SIGNATURES = {
        "lyrics-sync": ("🔴", "LYRICS-SYNC", "#7f1d1d"),
        "D3Nexus": ("🟢", "D3NEXUS", "#065f46"),
        "nexus": ("🔵", "NEXUS", "#0d47a1"),
        "ai-agent-tools": ("🟠", "AGENT-TOOLS", "#b45309"),
    }
    repo_name = (
        primary_for_root.name if primary_for_root.name in REPO_SIGNATURES else root.name
    )
    icon, tag, theme_color = REPO_SIGNATURES.get(
        repo_name, ("📁", repo_name.upper(), None)
    )

    account_id = (profile_override or "").strip().lstrip("@")

    epic_slug = epic_slug or resolve_current_epic_slug(root)

    # 1. Active Epic PIC / Profile metadata is authoritative SSOT (normalizing -/_)
    epic_docs = _load_epic_docs()
    if not account_id and epic_slug and epic_slug != "general":
        slug_variants = list(
            dict.fromkeys(
                [epic_slug, epic_slug.replace("-", "_"), epic_slug.replace("_", "-")]
            )
        )
        epic_candidates: list[Path] = []
        for variant in slug_variants:
            for base_r in (root, primary_for_root):
                ep_dir = base_r / ".devtool" / "epic" / variant
                if not ep_dir.is_dir():
                    continue
                for stem in ("handoff", variant):
                    resolved_doc = epic_docs.resolve_epic_doc(ep_dir, stem)
                    if resolved_doc is not None and not resolved_doc.name.endswith(
                        ".vi.md"
                    ):
                        epic_candidates.append(resolved_doc)
        for cand_f in epic_candidates:
            if cand_f.is_file():
                try:
                    m = re.search(
                        r"-\s+\*\*(?:PIC(?:\s*/\s*Assigned\s+Profile)?|Profile|Assigned Profile)\*\*:\s*`?@?([a-zA-Z0-9_.\-]+)`?",
                        cand_f.read_text(encoding="utf-8"),
                        re.IGNORECASE,
                    )
                    if m:
                        cand_id = m.group(1).strip().lstrip("@")
                        if cand_id and cand_id != "profile_account_id":
                            account_id = cand_id
                            break
                except Exception:  # noqa: S110
                    pass

    if not account_id:
        account_id = detect_current_profile(root, real_home=_real_home())

    if not account_id:
        account_id = os.environ.get("USER", "")

    profile_tag = f"[@{account_id}]" if account_id else ""

    epic_title = ""
    stage_text = stage_override or ""
    if epic_slug and epic_slug != "general":
        devtool_dir = root / ".devtool"
        if not devtool_dir.exists():
            primary = resolve_primary_repo_root(root)
            devtool_dir = primary / ".devtool"
        epic_dir = devtool_dir / "epic" / epic_slug
        if not epic_dir.exists():
            epic_dir = devtool_dir / "epic" / epic_slug.replace("-", "_")
        if not epic_dir.exists():
            epic_dir = devtool_dir / "epic" / epic_slug.replace("_", "-")
        if epic_dir.exists():
            title_docs: list[Path] = []
            for stem in dict.fromkeys(
                [
                    epic_dir.name,
                    epic_slug,
                    epic_slug.replace("-", "_"),
                    epic_slug.replace("_", "-"),
                ]
            ):
                resolved_doc = epic_docs.resolve_epic_doc(epic_dir, stem)
                if resolved_doc is not None and resolved_doc not in title_docs:
                    title_docs.append(resolved_doc)
            for spec_doc in epic_docs.resolve_design_specs(epic_dir):
                if spec_doc not in title_docs:
                    title_docs.append(spec_doc)
            for doc_file in title_docs:
                if doc_file.name.endswith(".vi.md"):
                    continue
                try:
                    for line in doc_file.read_text(encoding="utf-8").splitlines():
                        if line.startswith("# "):
                            raw = line.lstrip("#").strip()
                            if raw.lower().startswith("epic:"):
                                raw = raw[5:].strip()
                            epic_title = raw
                            break
                    if epic_title:
                        break
                except Exception:  # noqa: S110
                    pass

        if not stage_text:
            state_file = devtool_dir / "state" / f"{epic_slug}.md"
            if state_file.exists():
                try:
                    lines = state_file.read_text(encoding="utf-8").splitlines()
                    for i, l in enumerate(lines):
                        if "## Repo/Task Status:" in l and i + 1 < len(lines):
                            stage_text = lines[i + 1].lstrip("- ").strip()
                            break
                except Exception:  # noqa: S110
                    pass

    parts = [p for p in [icon, f"[{tag}]", profile_tag] if p]
    prefix = " ".join(parts)
    if epic_title:
        title_str = f"{prefix} {epic_title}"
        if stage_text:
            title_str += f" - {stage_text}"
    elif stage_text:
        title_str = f"{prefix} {stage_text}"
    else:
        title_str = f"{prefix} ${{activeEditorMedium}}${{separator}}${{rootName}}"

    try:
        content = settings_file.read_text(encoding="utf-8")
        settings = json.loads(content)
        dirty = False
        if settings.get("window.title") != title_str:
            settings["window.title"] = title_str
            dirty = True

        if theme_color:
            if "workbench.colorCustomizations" not in settings:
                settings["workbench.colorCustomizations"] = {}
                dirty = True
            colors = settings["workbench.colorCustomizations"]
            color_keys = {
                "titleBar.activeBackground": theme_color,
                "titleBar.inactiveBackground": theme_color,
                "statusBar.background": theme_color,
                "statusBar.inactiveBackground": theme_color,
                "titleBar.activeForeground": "#ffffff",
                "titleBar.inactiveForeground": "#ffffffcc",
                "statusBar.foreground": "#ffffff",
                "statusBar.inactiveForeground": "#ffffffcc",
            }
            for k, v in color_keys.items():
                if colors.get(k) != v:
                    colors[k] = v
                    dirty = True
        else:
            colors = settings.get("workbench.colorCustomizations")
            if isinstance(colors, dict):
                # Enforce inactive background parity for titleBar and statusBar
                title_active = colors.get("titleBar.activeBackground")
                if (
                    title_active
                    and colors.get("titleBar.inactiveBackground") != title_active
                ):
                    colors["titleBar.inactiveBackground"] = title_active
                    dirty = True
                status_active = colors.get("statusBar.background")
                if (
                    status_active
                    and colors.get("statusBar.inactiveBackground") != status_active
                ):
                    colors["statusBar.inactiveBackground"] = status_active
                    dirty = True

        if dirty:
            settings_file.write_text(
                json.dumps(settings, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
    except Exception:  # noqa: S110
        pass


def _matching_epic_worktrees(root: Path, epic_slug: str) -> list[Path]:
    """Return linked non-slot worktrees matching `epic_slug` or active worktree."""
    matches: list[Path] = []
    seen: set[Path] = set()
    root_resolved = root.resolve()

    def _consider(candidate: Path) -> None:
        resolved = candidate.resolve()
        if resolved != root_resolved and resolved not in seen and candidate.is_dir():
            seen.add(resolved)
            matches.append(candidate)

    current_wt = resolve_current_worktree_root()
    if (
        current_wt.resolve() != root_resolved
        and resolve_primary_repo_root(current_wt).resolve() == root_resolved
    ):
        _consider(current_wt)

    for wt_cand in (
        root / ".worktrees" / epic_slug,
        root / ".worktrees" / epic_slug.replace("-", "_"),
        root / ".worktrees" / epic_slug.replace("_", "-"),
    ):
        _consider(wt_cand)

    try:
        wt_res = subprocess.run(
            ["git", "worktree", "list", "--porcelain"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if wt_res.returncode == 0 and wt_res.stdout:
            target_branches = {
                f"refs/heads/epic/{v}"
                for v in _state_envelope.epic_slug_variants(epic_slug)
            } | {f"refs/heads/epic/{epic_slug}"}
            for wt_path, branch in _state_envelope._parse_worktree_branches(
                wt_res.stdout
            ):
                if branch in target_branches and not _state_envelope._is_slot_worktree(
                    wt_path
                ):
                    _consider(wt_path)
    except OSError:
        pass
    return matches


def _safe_archive_move(src: Path, archive_dir: Path, stem: str, suffix: str) -> None:
    """Move `src` into `archive_dir` without colliding on existing archive filenames."""
    if not src.exists():
        return
    archive_dir.mkdir(parents=True, exist_ok=True)
    dest = archive_dir / f"{stem}{suffix}"
    counter = 1
    while dest.exists():
        dest = archive_dir / f"{stem}_{counter}{suffix}"
        counter += 1
    src.rename(dest)


def _is_paused_status(status: str) -> bool:
    lowered = status.strip().lower()
    if not lowered:
        return False
    paused_markers = (
        "waiting",
        "paused",
        "pending",
        "halt",
        "blocked",
        "choice a",
        "human action",
        "circuit breaker",
        "awaiting",
    )
    if any(marker in lowered for marker in paused_markers):
        return True
    if re.search(
        r"(?<![a-z0-9_-])(?:quota_low|low_quota(?:_stop)?|low-quota|quota|stop(?:ped)?)(?![a-z0-9_-])",
        lowered,
    ):
        return True
    return bool(re.search(r"\bgate\s*[125]\b.*(?:approval|review|sign)", lowered))


def _read_existing_epic_state_fields(
    devtool_dir: Path, epic_slug: str
) -> tuple[str, str, str, str, str]:
    """Read `(role, decisions, status, next_step, prompt)` from existing epic state file."""
    state_file: Path | None = None
    for cand_slug in dict.fromkeys(
        [epic_slug, *_state_envelope.epic_slug_variants(epic_slug)]
    ):
        cand_path = devtool_dir / "state" / f"{cand_slug}.md"
        if _state_envelope.is_valid_state_markdown_file(cand_path):
            state_file = cand_path
            break
    if state_file is None:
        return ("", "", "", "", "")
    role = ""
    section = ""
    sections: dict[str, list[str]] = {
        "decisions": [],
        "status": [],
        "next_step": [],
        "prompt": [],
    }
    for raw_line in state_file.read_text(
        encoding="utf-8", errors="replace"
    ).splitlines():
        stripped = raw_line.strip()
        role_match = re.match(r"^-\s*Role:\s*([^|\n]+)", stripped)
        if role_match:
            role = normalize_role(role_match.group(1).strip())
            continue
        if stripped.startswith("## Recent Decisions Locked"):
            section = "decisions"
            continue
        if stripped.startswith("## Repo/Task Status"):
            section = "status"
            continue
        if stripped.startswith("## Next Immediate Step"):
            section = "next_step"
            continue
        if stripped.startswith("## Custom Prompt / Notes"):
            section = "prompt"
            continue
        if stripped.startswith("## "):
            section = ""
            continue
        if section and stripped:
            sections[section].append(stripped)
    decisions = "\n".join(sections["decisions"])
    status = " ".join(ln.lstrip("- ").strip() for ln in sections["status"]).strip()
    next_step = " ".join(
        ln.lstrip("- ").strip() for ln in sections["next_step"]
    ).strip()
    prompt = "\n".join(sections["prompt"])
    return (role, decisions, status, next_step, prompt)


def _inspect_pending_decision_state(
    devtool_dirs: Sequence[Path], slug_keys: set[str]
) -> tuple[bool, bool]:
    """Return `(has_active, has_matching)` for `slug_keys` across `pending_decision.json` mirrors."""
    has_matching = False
    for dt in devtool_dirs:
        empty_pdec: dict[str, Any] = {}
        data = _state_envelope.read_json_safe(
            dt / "state" / "pending_decision.json", default=empty_pdec
        )
        decisions_map = data.get("decisions")
        if isinstance(decisions_map, dict):
            for key in slug_keys:
                entry = decisions_map.get(key)
                if isinstance(entry, dict):
                    has_matching = True
                    if entry.get("active", True) is not False:
                        return True, True
        if data.get("active") is True and data.get("epic") in slug_keys:
            return True, True
    return False, has_matching


def write_epic_state(
    root: Path,
    epic_slug: str,
    decisions: str = "",
    status: str = "",
    next_step: str = "",
    prompt: str = "",
    role: str = "programmer",
    repo: str | None = None,
    *,
    refresh_heartbeat: bool = True,
    clear_pending: bool = True,
    sync_title: bool = True,
    mirror_roots: Sequence[Path] | None = None,
    active_wave: int | None = None,
) -> bool:
    cleared_pending = False
    norm_role = normalize_role(role)
    devtool_dir = resolve_target_devtool_dir(root, repo)
    primary_root = (
        resolve_primary_repo_root(devtool_dir.parent)
        if repo is None and (devtool_dir.parent / ".git").exists()
        else devtool_dir.parent
    )

    effective_status = status
    if status.strip() and not status.lstrip().startswith("[FULL-AUTO]"):
        fam = _load_full_auto_mode()
        if fam.is_full_auto_armed(primary_root, epic_slug, allow_stage1_wildcard=True):
            effective_status = f"[FULL-AUTO] {status.strip()}"

    target_devtool_dirs: list[Path] = []
    seen_dirs: set[Path] = set()

    def _add_devtool_dir(candidate: Path) -> None:
        resolved = candidate.resolve()
        if resolved not in seen_dirs:
            seen_dirs.add(resolved)
            target_devtool_dirs.append(resolved)

    _add_devtool_dir(devtool_dir)
    matching_wts: list[Path] = []
    if mirror_roots is not None:
        for mr in mirror_roots:
            _add_devtool_dir(mr if mr.name == ".devtool" else mr / ".devtool")
    elif repo is None:
        if (
            primary_root.resolve() != devtool_dir.parent.resolve()
            and (primary_root / ".devtool").is_dir()
        ):
            _add_devtool_dir(primary_root / ".devtool")
        matching_wts = _matching_epic_worktrees(primary_root, epic_slug)
        for wt in matching_wts:
            if (wt / ".devtool").is_dir():
                _add_devtool_dir(wt / ".devtool")

    canonical_lock_dt = (primary_root / ".devtool").resolve()
    with file_lock(canonical_lock_dt), _state_envelope._state_lock(canonical_lock_dt):
        canonical_slug = _state_envelope.resolve_epic_envelope_slug(
            primary_root, epic_slug, extra_devtool_dirs=target_devtool_dirs
        )
        effective_slug = (
            epic_slug
            if _state_envelope._sanitize_epic_slug(epic_slug) == canonical_slug
            else canonical_slug
        )
        effective_decisions = decisions
        if not effective_decisions.strip():
            for dt_cand in target_devtool_dirs:
                _, ex_dec, _, _, _ = _read_existing_epic_state_fields(
                    dt_cand, effective_slug
                )
                if ex_dec.strip():
                    effective_decisions = ex_dec
                    break
        content = enforce_state_line_limit(
            effective_slug,
            norm_role,
            effective_decisions,
            effective_status,
            next_step,
            prompt,
        )
        stale_md_names = {
            f"{v}.md"
            for v in _state_envelope.epic_slug_variants(epic_slug)
            if v != canonical_slug and f"{v}.md" != f"{effective_slug}.md"
        }
        for target_dt in target_devtool_dirs:
            with file_lock(target_dt):
                migrate_legacy_storage(target_dt)
                state_dir = target_dt / "state"
                state_dir.mkdir(parents=True, exist_ok=True)
                _atomic_write_text(state_dir / f"{effective_slug}.md", content + "\n")
                for stale_md in stale_md_names:
                    stale_path = state_dir / stale_md
                    if stale_path.is_file():
                        with contextlib.suppress(OSError):
                            stale_path.unlink()
                render_assistant_state_rollup(target_dt)

        if refresh_heartbeat:
            _state_envelope.update_epic_heartbeat(
                primary_root,
                effective_slug,
                stage=effective_status if effective_status else None,
                active_wave=active_wave,
                last_event=next_step or effective_status or "resume_context --state",
                extra_devtool_dirs=target_devtool_dirs,
            )

        if (
            clear_pending
            and effective_status.strip()
            and not _is_paused_status(effective_status)
        ):
            slug_keys = {
                effective_slug,
                *_state_envelope.epic_slug_variants(effective_slug),
            }
            pending_dirs = list(
                dict.fromkeys(
                    [
                        (primary_root / ".devtool").resolve(),
                        *(d.resolve() for d in target_devtool_dirs),
                        *(
                            d.resolve()
                            for d in _state_envelope._collect_target_devtool_dirs(
                                primary_root,
                                "pending_decision.json",
                                target_devtool_dirs,
                            )
                        ),
                    ]
                )
            )
            has_active_pending, has_matching_entry = _inspect_pending_decision_state(
                pending_dirs, slug_keys
            )
            if has_matching_entry:
                _state_envelope.clear_pending_decision(
                    primary_root,
                    effective_slug,
                    extra_devtool_dirs=target_devtool_dirs,
                )
            if has_active_pending:
                cleared_pending = True

    if sync_title:
        sync_window_title(root, epic_slug=epic_slug, stage_override=effective_status)
        if not matching_wts:
            matching_wts = _matching_epic_worktrees(root, epic_slug)
        for wt_cand in matching_wts:
            sync_window_title(
                wt_cand, epic_slug=epic_slug, stage_override=effective_status
            )
    return cleared_pending


def append_activity_log(
    root: Path,
    epic_slug: str,
    repo: str,
    task_id: str,
    request: str,
    action: str,
    note: str = "None",
) -> None:
    devtool_dir = resolve_target_devtool_dir(root, repo)
    with file_lock(devtool_dir):
        migrate_legacy_storage(devtool_dir)
        logs_dir = devtool_dir / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        line = f"[{timestamp}] [{repo}/{epic_slug}/{task_id}] Request: {request} | Action: {action} | Note: {note}\n"
        with (logs_dir / f"activity_{epic_slug}.log").open("a", encoding="utf-8") as f:
            f.write(line)
        refresh_activity_stream_rollup(devtool_dir)


def _epic_slug_variants(epic_slug: str) -> list[str]:
    """Return deduplicated hyphen/underscore variants of `epic_slug` and its safe slug."""
    safe_slug = _state_envelope._sanitize_epic_slug(epic_slug)
    candidates = (
        safe_slug,
        epic_slug,
        safe_slug.replace("_", "-"),
        safe_slug.replace("-", "_"),
        epic_slug.replace("_", "-"),
        epic_slug.replace("-", "_"),
    )
    variants: list[str] = []
    seen: set[str] = set()
    for cand in candidates:
        cleaned = cand.strip()
        if (
            not cleaned
            or cleaned in {".", ".."}
            or Path(cleaned).name != cleaned
            or cleaned in seen
        ):
            continue
        seen.add(cleaned)
        variants.append(cleaned)
    return variants


def _is_linked_non_slot_worktree(wt_root: Path, primary_root: Path) -> bool:
    """Return True when `wt_root` is a linked non-slot git worktree of `primary_root`."""
    try:
        wt_res = wt_root.resolve()
        prim_res = primary_root.resolve()
    except OSError:
        return False
    if wt_res == prim_res or _is_pool_slot_worktree(wt_root):
        return False
    if not (wt_root / ".git").exists():
        return False
    return resolve_primary_repo_root(wt_root).resolve() == prim_res


_SUPERPOWERS_DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[-_](.+)$")
_SUPERPOWERS_COMPANION_SUFFIXES = ("-decisions", "-results", "-prompt", "-notes")


def _matches_standalone_doc_slug(stem: str, norm_slug: str) -> bool:
    """Return True when a superpowers spec/plan stem matches `norm_slug` (ignoring companion suffixes)."""
    lowered = stem.lower()
    if any(lowered.endswith(sfx) for sfx in _SUPERPOWERS_COMPANION_SUFFIXES):
        return False
    m_date = _SUPERPOWERS_DATE_PREFIX_RE.match(stem)
    core = m_date.group(2) if m_date else stem
    norm_core = _normalize_epic(core)
    return norm_core in {norm_slug, f"{norm_slug}-design"}


def _tick_markdown_checkboxes_outside_fences(text: str) -> str:
    """Tick `- [ ] ` checkboxes to `- [x] ` outside fenced code blocks."""
    out_lines: list[str] = []
    in_fence = False
    for line in text.splitlines(keepends=True):
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
            out_lines.append(line)
            continue
        if not in_fence:
            line = re.sub(r"^(\s*[-*]\s+)\[ \](\s+)", r"\1[x]\2", line)
        out_lines.append(line)
    return "".join(out_lines)


_BOLD_STATUS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"^((?:-\s*)?\*\*Status(?:\*\*:\s*|:\*\*\s*))[^\n\r]*"
        + _WRAPPED_CONTINUATION_RE
        + r"(?=\r?$)",
        re.MULTILINE | re.IGNORECASE,
    ),
    re.compile(
        r"^(>\s*(?:-\s*)?\*\*Status(?:\*\*:\s*|:\*\*\s*))[^\n\r]*"
        + _BLOCKQUOTED_WRAPPED_CONTINUATION_RE
        + r"(?=\r?$)",
        re.MULTILINE | re.IGNORECASE,
    ),
)
_PLAIN_STATUS_RE = re.compile(
    r"^(Status:\s*)[^\n\r]*" + _WRAPPED_CONTINUATION_RE + r"(?=\r?$)",
    re.MULTILINE | re.IGNORECASE,
)


def _stamp_status_done_in_doc(text: str, today: str) -> str:
    """Stamp `Done` on frontmatter or Markdown Status metadata, or insert after H1."""
    done_label = f"Done ({today})"
    if text.startswith("---\n"):
        end_idx = text.find("\n---\n", 4)
        if end_idx != -1:
            fm = text[4:end_idx]
            if re.search(r"^status\s*:", fm, re.MULTILINE | re.IGNORECASE):
                fm_new = re.sub(
                    r"^(status\s*:\s*).*$",
                    r'\g<1>"done"',
                    fm,
                    count=1,
                    flags=re.MULTILINE | re.IGNORECASE,
                )
                text = "---\n" + fm_new + text[end_idx:]
                return text

    for tier_patterns in (_BOLD_STATUS_PATTERNS, (_PLAIN_STATUS_RE,)):
        matches = [m for pat in tier_patterns if (m := pat.search(text)) is not None]
        if matches:
            earliest = min(matches, key=lambda m: m.start())
            return (
                text[: earliest.start()]
                + f"{earliest.group(1)}{done_label}"
                + text[earliest.end() :]
            )

    lines = text.splitlines(keepends=True)
    for idx, ln in enumerate(lines):
        if ln.startswith("# "):
            insert = f"\n- **Status**: {done_label}\n"
            return "".join(lines[: idx + 1]) + insert + "".join(lines[idx + 1 :])
    return f"- **Status**: {done_label}\n\n" + text


def _stamp_standalone_superpowers_docs(
    target_root: Path, epic_slug: str, today: str
) -> list[Path]:
    """Stamp `Status: Done` (and `- [x]` on plans) on matching standalone superpowers specs/plans."""
    norm_slug = _normalize_epic(epic_slug)
    if not norm_slug or norm_slug == "general":
        return []
    stamped: list[Path] = []
    for subdir, is_plan in (
        (target_root / "docs" / "superpowers" / "specs", False),
        (target_root / "docs" / "superpowers" / "plans", True),
    ):
        if not subdir.is_dir():
            continue
        for md_file in sorted(subdir.glob("*.md")):
            if (
                not md_file.is_file()
                or md_file.name.startswith(".")
                or md_file.name.lower().endswith(".vi.md")
            ):
                continue
            stem = (
                md_file.name[:-6]
                if md_file.name.lower().endswith(".en.md")
                else md_file.stem
            )
            if not _matches_standalone_doc_slug(stem, norm_slug):
                continue
            orig = md_file.read_text(encoding="utf-8")
            updated = _stamp_status_done_in_doc(orig, today)
            if is_plan:
                updated = _tick_markdown_checkboxes_outside_fences(updated)
            if updated != orig:
                _atomic_write_text(md_file, updated)
            stamped.append(md_file)
    return stamped


def _untrack_if_ignored(repo_root: Path, file_path: Path) -> bool:
    """Untrack a force-added gitignored `.devtool/state/` or `.devtool/logs/` file without deleting it."""
    if not (repo_root / ".git").exists() or not file_path.exists():
        return False
    try:
        resolved_repo = repo_root.resolve()
        resolved_file = file_path.resolve()
    except OSError:
        return False
    allowed_roots = (
        (resolved_repo / ".devtool" / "state").resolve(),
        (resolved_repo / ".devtool" / "logs").resolve(),
    )
    in_allowed = False
    for allowed in allowed_roots:
        if resolved_file == allowed:
            continue
        try:
            resolved_file.relative_to(allowed)
            in_allowed = True
            break
        except ValueError:
            continue
    if not in_allowed:
        return False
    try:
        rel = resolved_file.relative_to(resolved_repo).as_posix()
    except ValueError:
        return False
    clean_env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    try:
        ls_res = subprocess.run(
            ["git", "-C", str(resolved_repo), "ls-files", "--error-unmatch", "--", rel],
            capture_output=True,
            text=True,
            check=False,
            env=clean_env,
        )
        if ls_res.returncode != 0:
            return False
        ign_res = subprocess.run(
            [
                "git",
                "-C",
                str(resolved_repo),
                "check-ignore",
                "--no-index",
                "-q",
                "--",
                rel,
            ],
            capture_output=True,
            text=True,
            check=False,
            env=clean_env,
        )
        if ign_res.returncode != 0:
            return False
        rm_res = subprocess.run(
            [
                "git",
                "-C",
                str(resolved_repo),
                "rm",
                "-f",
                "--cached",
                "--quiet",
                "--",
                rel,
            ],
            capture_output=True,
            text=True,
            check=False,
            env=clean_env,
        )
        return rm_res.returncode == 0
    except OSError:
        return False


def complete_feature_and_rotate(
    root: Path,
    epic_slug: str,
    summary: str,
    repo: str | None = None,
    checkpoint: bool = False,
    *,
    worktree_root: Path | None = None,
    sync_title: bool = True,
) -> None:
    if checkpoint:
        write_epic_state(
            root,
            epic_slug,
            status="Checkpoint saved",
            next_step="Resume development",
            prompt=summary,
            repo=repo,
            sync_title=sync_title,
        )
        append_activity_log(
            root,
            epic_slug,
            repo or "workspace",
            "checkpoint",
            summary,
            "Saved context checkpoint",
            note="None",
        )
        return

    today = datetime.now().strftime("%Y-%m-%d")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    milestone = f"- **[{today}] `{epic_slug}`**: {summary}\n"

    primary_root = (
        resolve_primary_repo_root(root)
        if repo is None and (root / ".git").exists()
        else root
    )
    ledger_root = (
        worktree_root
        if (
            worktree_root is not None
            and repo is None
            and _is_linked_non_slot_worktree(worktree_root, primary_root)
        )
        else primary_root
    )
    canonical_lock_dt = (primary_root / ".devtool").resolve()
    with file_lock(canonical_lock_dt), _state_envelope._state_lock(canonical_lock_dt):
        if ledger_root.resolve() != primary_root.resolve():
            wt_ledger = ledger_root / ".devtool" / "PROJECT_LEDGER.md"
            prim_ledger = primary_root / ".devtool" / "PROJECT_LEDGER.md"
            if not wt_ledger.exists() and prim_ledger.is_file():
                wt_ledger.parent.mkdir(parents=True, exist_ok=True)
                wt_ledger.write_text(
                    prim_ledger.read_text(encoding="utf-8"), encoding="utf-8"
                )
        ledger_path = ensure_ledger(ledger_root)
        dup_pattern = re.compile(
            rf"^\s*-\s+\*\*\[[^\]]+\]\s+`{re.escape(epic_slug)}`\*\*:",
            re.MULTILINE,
        )
        with file_lock(ledger_path.parent):
            existing_ledger = ledger_path.read_text(encoding="utf-8")
            if dup_pattern.search(existing_ledger):
                print(
                    f"ℹ️ Milestone for `{epic_slug}` already exists in {ledger_path.relative_to(ledger_root)}; skipped duplicate entry."
                )
            else:
                with ledger_path.open("a", encoding="utf-8") as f:
                    f.write(milestone)
                print(
                    f"✅ Appended milestone to {ledger_path.relative_to(ledger_root)}:\n   {milestone.strip()}"
                )

        _stamp_standalone_superpowers_docs(ledger_root, epic_slug, today)

        slug_variants = _epic_slug_variants(epic_slug)
        raw_candidates: list[Path] = (
            [root / ".devtool", primary_root / ".devtool", ledger_root / ".devtool"]
            + [root / r / ".devtool" for r in REPOS]
            + [
                wt / ".devtool"
                for wt in _matching_epic_worktrees(primary_root, epic_slug)
            ]
        )
        if (primary_root / ".git").exists():
            wt_out = _state_envelope._run_git(
                primary_root, "worktree", "list", "--porcelain"
            )
            if wt_out:
                for wt_path, _branch in _state_envelope._parse_worktree_branches(
                    wt_out
                ):
                    if _state_envelope._is_slot_worktree(wt_path):
                        continue
                    wt_dt = wt_path / ".devtool"
                    if any(
                        (wt_dt / "state" / f"{variant}.md").exists()
                        or (wt_dt / "state" / f"{variant}.heartbeat.json").exists()
                        or (wt_dt / "logs" / f"events_{variant}.jsonl").exists()
                        for variant in slug_variants
                    ):
                        raw_candidates.append(wt_dt)

        deduped_dirs: list[Path] = []
        seen_dt: set[Path] = set()
        for cand in raw_candidates:
            if not cand.exists():
                continue
            resolved = cand.resolve()
            if resolved not in seen_dt:
                seen_dt.add(resolved)
                deduped_dirs.append(resolved)

        active_repo_root = (
            worktree_root
            if (worktree_root is not None and repo is None)
            else resolve_target_devtool_dir(root, repo).parent
        ).resolve()

        for devtool_dir in deduped_dirs:
            can_untrack = devtool_dir.parent.resolve() == active_repo_root
            with file_lock(devtool_dir):
                archive_dir = devtool_dir / "archive"
                for variant in slug_variants:
                    for target_file, stem, suffix in (
                        (
                            devtool_dir / "state" / f"{variant}.md",
                            f"state_{variant}_{timestamp}",
                            ".md",
                        ),
                        (
                            devtool_dir / "state" / f"{variant}.heartbeat.json",
                            f"heartbeat_{variant}_{timestamp}",
                            ".json",
                        ),
                        (
                            devtool_dir / "logs" / f"activity_{variant}.log",
                            f"activity_{variant}_{timestamp}",
                            ".log",
                        ),
                        (
                            devtool_dir / "logs" / f"events_{variant}.jsonl",
                            f"events_{variant}_{timestamp}",
                            ".jsonl",
                        ),
                    ):
                        if can_untrack:
                            _untrack_if_ignored(devtool_dir.parent, target_file)
                        _safe_archive_move(target_file, archive_dir, stem, suffix)
                render_assistant_state_rollup(devtool_dir)
                refresh_activity_stream_rollup(devtool_dir)

        _state_envelope.clear_pending_decision(
            primary_root,
            epic_slug,
            extra_devtool_dirs=deduped_dirs,
        )
    if sync_title:
        sync_window_title(primary_root, epic_slug=epic_slug, stage_override="Completed")
        if ledger_root.resolve() != primary_root.resolve():
            sync_window_title(
                ledger_root, epic_slug=epic_slug, stage_override="Completed"
            )
        elif root.resolve() != primary_root.resolve():
            sync_window_title(root, epic_slug=epic_slug, stage_override="Completed")


def _append_gate_entry_jsonl_only(devtool_dir: Path, entry: dict[str, object]) -> None:
    """Append `entry` into `devtool_dir/state/gate_ledger.jsonl` without touching tracked `GATE_LEDGER.md`."""
    with file_lock(devtool_dir), gate_ledger_lock(devtool_dir) as locked_handle:
        hydrate_gate_ledger_jsonl_if_needed(devtool_dir)
        raw_jsonl = _read_locked_jsonl_text(locked_handle)
        key = _gate_entry_key(entry)
        existing_keys = {
            _gate_entry_key(parsed)
            for parsed in _parse_gate_ledger_jsonl_text(raw_jsonl)
        }
        if key in existing_keys:
            return
        _append_jsonl_entries_locked(locked_handle, raw_jsonl, [entry])


def record_gate_approval(
    root: Path,
    epic_slug: str,
    gate: int,
    approved: str,
    *,
    deviations: str = "",
    by: str = "developer",
    repo: str | None = None,
    worktree_root: Path | None = None,
    _full_auto_validated: bool = False,
    real_home: str | Path | None = None,
) -> dict[str, object]:
    primary_devtool = resolve_target_devtool_dir(root, repo)
    active_wt = (
        worktree_root
        if (
            worktree_root is not None
            and repo is None
            and _is_linked_non_slot_worktree(worktree_root, primary_devtool.parent)
        )
        else None
    )
    effective_by = by.strip() or "developer"
    if effective_by.lower() == "full-auto":
        if not _full_auto_validated:
            ok_fa, err_fa = validate_full_auto_gate_approval(
                primary_devtool.parent,
                epic_slug,
                gate,
                approved,
                effective_by,
                worktree_root=active_wt or worktree_root,
            )
            if not ok_fa:
                raise ValueError(err_fa)
        effective_by = "full-auto"
    devtool_dir = (active_wt / ".devtool") if active_wt is not None else primary_devtool

    sha_cwd = active_wt if active_wt is not None else root
    if active_wt is None and repo is None and gate >= 3:
        matching_wts = _matching_epic_worktrees(primary_devtool.parent, epic_slug)
        if matching_wts:
            sha_cwd = matching_wts[0]

    prior_entries = scan_gate_ledger(primary_devtool) if active_wt is not None else []

    with file_lock(devtool_dir), gate_ledger_lock(devtool_dir) as locked_handle:
        hydrate_gate_ledger_jsonl_if_needed(devtool_dir)
        if prior_entries:
            raw_jsonl = _read_locked_jsonl_text(locked_handle)
            existing_keys = {
                _gate_entry_key(d) for d in _parse_gate_ledger_jsonl_text(raw_jsonl)
            }
            seed_entries: list[dict[str, object]] = []
            for p_entry in prior_entries:
                p_key = _gate_entry_key(p_entry)
                if p_key not in existing_keys:
                    seed_entries.append(p_entry)
                    existing_keys.add(p_key)
            if seed_entries:
                _append_jsonl_entries_locked(locked_handle, raw_jsonl, seed_entries)

        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=sha_cwd,
            capture_output=True,
            text=True,
            check=False,
        )
        commit_sha = (
            res.stdout.strip()
            if res.returncode == 0 and res.stdout.strip()
            else "unknown"
        )
        now_utc = datetime.now(timezone.utc).isoformat()
        quota_snap = _cached_quota_snapshot(real_home)
        entry: dict[str, object] = {
            "timestamp": now_utc,
            "epic": epic_slug,
            "gate": gate,
            "commit": commit_sha,
            "approved": approved,
            "deviations": deviations,
            "by": effective_by,
        }
        if quota_snap:
            entry["quota_snapshot"] = quota_snap
        raw_jsonl = _read_locked_jsonl_text(locked_handle)
        _append_jsonl_entries_locked(locked_handle, raw_jsonl, [entry])
        render_gate_ledger_markdown(devtool_dir)

    if active_wt is not None and primary_devtool.resolve() != devtool_dir.resolve():
        _append_gate_entry_jsonl_only(primary_devtool, entry)

    shared_dt = list(
        dict.fromkeys(
            [
                primary_devtool,
                devtool_dir,
                *_state_envelope.resolve_shared_devtool_dirs(active_wt or root),
            ]
        )
    )
    _state_envelope.clear_pending_decision(
        root,
        epic_slug,
        extra_devtool_dirs=shared_dt,
    )
    with contextlib.suppress(Exception):
        _state_envelope.update_epic_heartbeat(
            root,
            epic_slug,
            sub_step=f"gate_{gate}",
            sub_step_detail=f"Gate {gate} Approved ({commit_sha})",
            last_event=f"Gate {gate} approved: {approved}",
            quota_snapshot=quota_snap,
            extra_devtool_dirs=shared_dt,
        )
    return entry


def scan_gate_ledger(
    root: Path, epic_slug: str | None = None
) -> list[dict[str, object]]:
    devtool_dir = root if root.name == ".devtool" else root / ".devtool"
    jsonl_path = devtool_dir / "state" / "gate_ledger.jsonl"
    md_path = devtool_dir / "GATE_LEDGER.md"

    jsonl_entries: list[dict[str, object]] = []
    if jsonl_path.is_file():
        with jsonl_path.open("r", encoding="utf-8") as fh:
            with contextlib.suppress(OSError):
                fcntl.flock(fh.fileno(), fcntl.LOCK_SH)
            try:
                jsonl_entries = _parse_gate_ledger_jsonl_text(fh.read())
            finally:
                with contextlib.suppress(OSError):
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)

    md_entries = parse_gate_ledger_markdown(md_path) if md_path.is_file() else []
    entries = _dedup_and_sort_gate_entries([*jsonl_entries, *md_entries])

    if epic_slug:
        norm_filter = epic_slug.replace("_", "-")
        return [
            e
            for e in entries
            if str(e.get("epic", "")) == epic_slug
            or str(e.get("epic", "")).replace("_", "-") == norm_filter
        ]

    return entries


_AMBIGUOUS_GATE1_BARE_REPLIES: frozenset[str] = frozenset(
    {
        "continue",
        "tiếp",
        "tiep",
        "tiếp tục",
        "tiep tuc",
        "ok",
        "okay",
        "next",
        "go",
        "go ahead",
        "proceed",
        "yes",
        "y",
        "ừ",
        "uh",
    }
)


_AMBIGUOUS_GATE1_FILLER_BIGRAMS: frozenset[str] = frozenset(
    {"go ahead", "tiếp tục", "tiep tuc"}
)
_AMBIGUOUS_GATE1_FILLER_WORDS: frozenset[str] = (
    _AMBIGUOUS_GATE1_BARE_REPLIES
    | frozenset({"please", "pls", "vâng", "vang", "được", "duoc", "rồi", "roi"})
)


def _is_ambiguous_gate1_filler(cleaned: str) -> bool:
    """True when `cleaned` is a bare reply or consists only of filler words/bigrams (#2252)."""
    if cleaned in _AMBIGUOUS_GATE1_BARE_REPLIES:
        return True
    words = cleaned.split()
    idx = 0
    while idx < len(words):
        if " ".join(words[idx : idx + 2]) in _AMBIGUOUS_GATE1_FILLER_BIGRAMS:
            idx += 2
        elif words[idx] in _AMBIGUOUS_GATE1_FILLER_WORDS:
            idx += 1
        else:
            return False
    return bool(words)


def validate_gate1_confirmation(
    confirm_text: str | None, approved_text: str
) -> tuple[bool, str]:
    """Reject bare and compound filler replies (e.g. 'okay, continue') from recording Gate 1 (#2152/#2253)."""
    for candidate in (confirm_text, approved_text):
        if candidate is None:
            continue
        cleaned = re.sub(r"[.!?,;:]+", " ", candidate.strip().lower())
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if _is_ambiguous_gate1_filler(cleaned):
            return (
                False,
                f"AMBIGUOUS_GATE1_CONFIRMATION: bare reply {candidate.strip()!r} cannot "
                "record Gate 1; require explicit spec/Gate 1 approval.",
            )
    return True, ""


_NON_SPEC_EPIC_FILES: frozenset[str] = frozenset(
    {
        "handoff.md",
        "handoff.en.md",
        "bdd_scenarios.md",
        "bdd_scenarios.en.md",
        "principal_review.md",
        "review_results.md",
        "hld.md",
        "hld.en.md",
        "overview.md",
        "overview.en.md",
        "manual_smoke_checklist.md",
        "manual_smoke_checklist.en.md",
    }
)

_NON_SPEC_STEM_SUFFIXES: tuple[str, ...] = (
    "-decisions",
    "-results",
    "-prompt",
    "-notes",
    "-hld",
    "-overview",
    "-plan",
    "-tasks",
    "-bdd",
    "-handoff",
    "-checklist",
)


def _has_hld_overview_markers(md_file: Path) -> bool:
    """Return True when a Markdown file carries Stage 2 HLD overview markers."""
    try:
        text = md_file.read_text(encoding="utf-8")
    except OSError:
        return False
    return bool(
        re.search(
            r"^##\s+Kanban Tasks Breakdown\b",
            text,
            re.MULTILINE | re.IGNORECASE,
        )
        or re.search(
            r"^-\s*\*\*Depends on epic\*\*:",
            text,
            re.MULTILINE | re.IGNORECASE,
        )
    )


def _is_bound_gate1_spec_candidate(
    md_file: Path,
    norm_slug: str,
    *,
    location: str,
    excluded_paths: set[Path] | None = None,
) -> bool:
    """Return True when `md_file` is a strictly slug-bound English Gate 1 spec for `norm_slug`."""
    low = md_file.name.lower()
    if (
        not md_file.is_file()
        or md_file.name.startswith(".")
        or low.endswith(".vi.md")
        or low.startswith(("task_", "fix_plan_", "principal_fix_proposal_"))
        or low in _NON_SPEC_EPIC_FILES
    ):
        return False
    if excluded_paths and md_file in excluded_paths:
        return False

    stem = md_file.name[:-6] if low.endswith(".en.md") else md_file.stem
    hyph_stem = stem.lower().replace("_", "-")
    if any(hyph_stem.endswith(sfx) for sfx in _NON_SPEC_STEM_SUFFIXES):
        return False

    m_date = _SUPERPOWERS_DATE_PREFIX_RE.match(stem)
    core = m_date.group(2) if m_date else stem
    norm_core = _load_full_auto_mode().normalize_epic_slug(core)
    if not norm_core:
        return False

    if location == "epic_subdir":
        allowed = {f"{norm_slug}-design", f"{norm_slug}-spec", "design", "spec"}
    elif location == "epic_root":
        allowed = {f"{norm_slug}-design", f"{norm_slug}-spec"}
    elif location == "superpowers_specs":
        allowed = {norm_slug, f"{norm_slug}-design", f"{norm_slug}-spec"}
    else:
        return False

    if norm_core not in allowed:
        return False
    return not _has_hld_overview_markers(md_file)


def _has_matching_gate1_spec(roots: Sequence[Path], epic_slug: str) -> bool:
    """Return True when an explicitly slug-bound English Gate 1 spec exists for `epic_slug`."""
    fam = _load_full_auto_mode()
    norm_slug = fam.normalize_epic_slug(epic_slug)
    if not norm_slug:
        return False

    epic_docs = _load_epic_docs()
    variants = list(
        dict.fromkeys(
            [
                *_epic_slug_variants(epic_slug),
                norm_slug,
                norm_slug.replace("-", "_"),
            ]
        )
    )
    unique_roots = list(dict.fromkeys(r.resolve() for r in roots))

    for base in unique_roots:
        epic_parent = base / ".devtool" / "epic"
        if epic_parent.is_dir():
            for variant in variants:
                if not variant:
                    continue
                epic_dir = epic_parent / variant
                if (
                    not epic_dir.is_dir()
                    or fam.normalize_epic_slug(epic_dir.name) != norm_slug
                ):
                    continue
                excluded = {
                    p
                    for stem_name in (epic_dir.name, variant, "hld", "overview")
                    if (p := epic_docs.resolve_epic_doc(epic_dir, stem_name))
                    is not None
                }
                for md_file in sorted(epic_dir.glob("*.md")):
                    if _is_bound_gate1_spec_candidate(
                        md_file,
                        norm_slug,
                        location="epic_subdir",
                        excluded_paths=excluded,
                    ):
                        return True

            for md_file in sorted(epic_parent.glob("*.md")):
                if _is_bound_gate1_spec_candidate(
                    md_file,
                    norm_slug,
                    location="epic_root",
                ):
                    return True

        specs_dir = base / "docs" / "superpowers" / "specs"
        if specs_dir.is_dir():
            for md_file in sorted(specs_dir.glob("*.md")):
                if _is_bound_gate1_spec_candidate(
                    md_file,
                    norm_slug,
                    location="superpowers_specs",
                ):
                    return True

    return False


def _find_epic_dir(roots: Sequence[Path], epic_slug: str) -> tuple[Path, str] | None:
    """The first root holding `.devtool/epic/<dir>` for `epic_slug`, with that directory's name."""
    fam = _load_full_auto_mode()
    norm_slug = fam.normalize_epic_slug(epic_slug)
    for base in dict.fromkeys(roots):
        for variant in _epic_slug_variants(epic_slug):
            epic_dir = base / ".devtool" / "epic" / variant
            if (
                epic_dir.is_dir()
                and fam.normalize_epic_slug(epic_dir.name) == norm_slug
            ):
                return base, epic_dir.name
    return None


def _load_bearing_stamp_refusal(
    root: Path, epic_slug: str, worktree_root: Path | None
) -> str:
    """Why a Gate 2 stamp `--by full-auto` is refused by the project charter; empty when allowed."""
    fam = _load_full_auto_mode()
    primary_root = fam.resolve_primary_repo_root(root)
    roots = [*([worktree_root] if worktree_root else []), root, primary_root]
    epic_root, epic_dir = _find_epic_dir(roots, epic_slug) or (root, epic_slug)
    try:
        charter = project_charter.load_charter(epic_root)
    except project_charter.CharterError as error:
        return f"Gate 2 --by full-auto refused: charter: {error}"
    if charter is None or charter.tier != project_charter.STRICT_TIER:
        return ""

    epic_path = epic_root / ".devtool" / "epic" / epic_dir
    if not epic_path.is_dir():
        return ""
    task_paths = [
        path
        for path in sorted(epic_path.glob("task_*.md"))
        if path.is_file() and not path.name.lower().endswith(".vi.md")
    ]
    if not task_paths:
        return ""

    task_contract = _load_task_contract()
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    }
    try:
        listed = subprocess.run(
            ["git", "-C", str(epic_root), "ls-files"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return (
            "Gate 2 --by full-auto refused: charter: "
            f"cannot list tracked files: {error}"
        )
    if listed.returncode != 0:
        raw = (listed.stderr or "").strip() or (listed.stdout or "").strip()
        lines = [line.strip() for line in raw.splitlines() if line.strip()]
        detail = (
            lines[-1] if lines else f"git ls-files exited with code {listed.returncode}"
        )
        return (
            "Gate 2 --by full-auto refused: charter: "
            f"cannot list tracked files: {detail}"
        )
    tracked = [line for line in listed.stdout.splitlines() if line]

    stems: list[str] = []
    for task_path in task_paths:
        entries = [
            (entry.pattern, entry.new)
            for entry in task_contract.parse_allowed_files(
                task_path.read_text(encoding="utf-8")
            )
        ]
        if project_charter.first_load_bearing(entries, tracked, charter) is not None:
            stems.append(task_path.stem)
    if not stems:
        return ""
    return (
        "Gate 2 --by full-auto refused: tier client-production and load-bearing "
        f"paths in {', '.join(stems)}; Role 1.0 stamps Gate 2 for this epic"
    )


def validate_full_auto_gate_approval(
    root: Path,
    epic_slug: str,
    gate: int,
    approved: str,
    by: str,
    *,
    worktree_root: Path | None = None,
) -> tuple[bool, str]:
    """Enforce fail-closed preconditions whenever `--by` normalizes to `full-auto`."""
    if by.strip().lower() != "full-auto":
        return True, ""
    if gate == 5:
        return (
            False,
            "Gate 5 is strictly human-only and cannot be stamped with --by full-auto.",
        )

    fam = _load_full_auto_mode()
    primary_root = fam.resolve_primary_repo_root(root)
    expired_halted, halt_payload = fam.enforce_ttl_or_halt(primary_root, epic_slug)
    if expired_halted:
        detail = (
            str(halt_payload.get("message") or "")
            if isinstance(halt_payload, dict)
            else ""
        )
        return (
            False,
            f"TTL_EXPIRED: Full Auto Mode expired before stamping Gate {gate} "
            f"for '{epic_slug}'. {detail}".strip(),
        )

    if not fam.is_full_auto_armed(primary_root, epic_slug, allow_stage1_wildcard=False):
        return (
            False,
            f"Full Auto Mode is not armed (or Stage 1 wildcard is unbound) for epic "
            f"'{epic_slug}'; run `d3nexus full-auto on` / `bind-epic` before using "
            f"--by full-auto on Gate {gate}.",
        )

    if "[FULL-AUTO]" not in approved:
        return (
            False,
            f"--approved must include '[FULL-AUTO]' when stamping Gate {gate} "
            "with --by full-auto.",
        )

    if gate == 1:
        search_roots = [root, primary_root]
        if worktree_root is not None:
            search_roots.append(worktree_root)
        if not _has_matching_gate1_spec(search_roots, epic_slug):
            return (
                False,
                f"Gate 1 --by full-auto requires a matching English spec .md file "
                f"for '{epic_slug}' under .devtool/epic/ or docs/superpowers/specs/.",
            )

    if gate == 2:
        refusal = _load_bearing_stamp_refusal(root, epic_slug, worktree_root)
        if refusal:
            return False, refusal

    return True, ""


def revoke_gate_approval(
    root: Path,
    epic_slug: str,
    gate: int,
    reason: str = "",
    *,
    by: str = "developer",
    repo: str | None = None,
    worktree_root: Path | None = None,
) -> dict[str, object]:
    """Append an auditable REVOKED entry for `gate` into gate_ledger.jsonl and GATE_LEDGER.md."""
    clean_reason = reason.strip() or f"Gate {gate} approval withdrawn"
    primary_devtool = resolve_target_devtool_dir(root, repo)
    active_wt = (
        worktree_root
        if (
            worktree_root is not None
            and repo is None
            and _is_linked_non_slot_worktree(worktree_root, primary_devtool.parent)
        )
        else None
    )
    devtool_dir = (active_wt / ".devtool") if active_wt is not None else primary_devtool
    sha_cwd = active_wt if active_wt is not None else root

    with file_lock(devtool_dir), gate_ledger_lock(devtool_dir) as locked_handle:
        hydrate_gate_ledger_jsonl_if_needed(devtool_dir)
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=sha_cwd,
            capture_output=True,
            text=True,
            check=False,
        )
        commit_sha = (
            res.stdout.strip()
            if res.returncode == 0 and res.stdout.strip()
            else "unknown"
        )
        now_utc = datetime.now(timezone.utc).isoformat()
        entry: dict[str, object] = {
            "timestamp": now_utc,
            "epic": epic_slug,
            "gate": gate,
            "commit": commit_sha,
            "status": "REVOKED",
            "approved": f"REVOKED: {clean_reason}",
            "deviations": clean_reason,
            "by": by,
        }
        raw_jsonl = _read_locked_jsonl_text(locked_handle)
        _append_jsonl_entries_locked(locked_handle, raw_jsonl, [entry])
        render_gate_ledger_markdown(devtool_dir)

    if active_wt is not None and primary_devtool.resolve() != devtool_dir.resolve():
        _append_gate_entry_jsonl_only(primary_devtool, entry)
    return entry


def check_gate_approval(
    root: Path,
    epic_slug: str,
    gate: int,
    *,
    repo: str | None = None,
    worktree_root: Path | None = None,
) -> dict[str, object] | None:
    primary_devtool = resolve_target_devtool_dir(root, repo)
    candidate_dirs: list[Path] = []
    if (
        worktree_root is not None
        and repo is None
        and _is_linked_non_slot_worktree(worktree_root, primary_devtool.parent)
    ):
        candidate_dirs.append(worktree_root / ".devtool")
    if repo is None:
        for wt in _matching_epic_worktrees(primary_devtool.parent, epic_slug):
            candidate_dirs.append(wt / ".devtool")
    candidate_dirs.append(primary_devtool)

    seen: set[Path] = set()
    for dt_dir in candidate_dirs:
        if not dt_dir.exists():
            continue
        res_dt = dt_dir.resolve()
        if res_dt in seen:
            continue
        seen.add(res_dt)
        entries = scan_gate_ledger(dt_dir, epic_slug=epic_slug)
        matching = [e for e in entries if e.get("gate") == gate]
        if matching:
            latest = matching[-1]
            status_val = str(latest.get("status") or "APPROVED").strip().upper()
            approved_val = str(latest.get("approved") or "").strip().upper()
            if status_val == "REVOKED" or approved_val.startswith("REVOKED"):
                return None
            return latest
    return None


def scan_project_ledger(root: Path) -> None:
    print_section("0. PROJECT ARCHITECTURAL LEDGER (.devtool/PROJECT_LEDGER.md)")
    try:
        ledger_path = ensure_ledger(root)
    except OSError:
        ledger_path = root / ".devtool" / "PROJECT_LEDGER.md"
    if ledger_path.exists():
        print(ledger_path.read_text(encoding="utf-8").strip())
    else:
        print(DEFAULT_LEDGER_TEMPLATE.strip())


def scan_assistant_state(root: Path) -> None:
    print_section("1. ACTIVE EPIC STATE (.devtool/assistant_state.md)")
    candidates = [root / ".devtool"] + [root / r / ".devtool" for r in REPOS]
    found = False
    for d_dir in candidates:
        if not d_dir.exists():
            continue
        migrate_legacy_storage(d_dir)
        state_dir = d_dir / "state"
        if state_dir.exists():
            for issue in _state_envelope.validate_state_dir_markdown(state_dir):
                sys.stderr.write(f"warning: {issue}\n")
            for sf in sorted(state_dir.glob("*.md")):
                if not _state_envelope.is_valid_state_markdown_file(sf):
                    continue
                text = sf.read_text(encoding="utf-8").strip()
                if text:
                    rel = sf.relative_to(root)
                    print(f"[{rel}]\n{text}\n")
                    found = True
        elif (d_dir / "assistant_state.md").exists():
            text = (d_dir / "assistant_state.md").read_text(encoding="utf-8").strip()
            if text:
                print(f"[{d_dir.relative_to(root)}/assistant_state.md]\n{text}\n")
                found = True
    if not found:
        print("  (No active assistant_state.md found yet.)")


def _collect_epic_checkpoints(root: Path) -> list[tuple[str, dict[str, Any]]]:
    """Collect latest non-empty checkpoint blocks keyed by epic across devtool candidates."""
    candidates = [root / ".devtool"] + [root / r / ".devtool" for r in REPOS]
    best_by_epic: dict[str, tuple[int, str, dict[str, Any]]] = {}
    seen_dirs: set[Path] = set()
    for d_dir in candidates:
        if not d_dir.exists():
            continue
        resolved_dir = d_dir.resolve()
        if resolved_dir in seen_dirs:
            continue
        seen_dirs.add(resolved_dir)
        state_dir = d_dir / "state"
        if not state_dir.is_dir():
            continue
        for hb_path in sorted(state_dir.glob("*.heartbeat.json")):
            empty_hb: dict[str, Any] = {}
            hb = _state_envelope.read_json_safe(hb_path, empty_hb)
            if not hb:
                continue
            cp = hb.get("checkpoint")
            if not isinstance(cp, dict) or not cp.get("event"):
                continue
            epic_name = str(
                hb.get("epic_slug") or hb_path.stem.removesuffix(".heartbeat")
            )
            gen = _state_envelope._safe_int(hb.get("generation"), 0)
            norm_key = _normalize_epic(epic_name)
            prev = best_by_epic.get(norm_key)
            if prev is None or gen >= prev[0]:
                best_by_epic[norm_key] = (gen, epic_name, cp)
    return [(epic_name, cp) for _, epic_name, cp in best_by_epic.values()]


def scan_epic_checkpoints(root: Path) -> None:
    """Print the latest checkpoint block for each active epic before the activity stream."""
    checkpoints = _collect_epic_checkpoints(root)
    if not checkpoints:
        return
    print_section("1.6. LATEST CHECKPOINTS (.devtool/state/*.heartbeat.json)")
    for epic_name, cp in checkpoints:
        parts = [f"event={cp.get('event', '')}"]
        if cp.get("persona"):
            parts.append(f"persona={cp['persona']}")
        if cp.get("wave") is not None:
            parts.append(f"wave={cp['wave']}")
        if cp.get("head_sha"):
            parts.append(f"sha={str(cp['head_sha'])[:8]}")
        if cp.get("next_step"):
            parts.append(f"next={cp['next_step']}")
        parts.append(f"turns={cp.get('turns_since_checkpoint', 0)}")
        parts.append(f"low_quota={bool(cp.get('low_quota', False))}")
        if cp.get("at"):
            parts.append(f"at={cp['at']}")
        if cp.get("warning"):
            parts.append(f"warning={cp['warning']}")
        print(f"  - [{epic_name}] " + " | ".join(parts))


def scan_activity_stream(root: Path, tail_lines: int = 15) -> None:
    print_section("2. RECENT PROGRAMMER ACTIVITY (.devtool/activity_stream.log)")
    candidates = [root / ".devtool"] + [root / r / ".devtool" for r in REPOS]
    found = False
    for d_dir in candidates:
        if not d_dir.exists():
            continue
        migrate_legacy_storage(d_dir)
        logs_dir = d_dir / "logs"
        if logs_dir.exists():
            for lf in sorted(logs_dir.glob("activity_*.log")):
                text = read_tail(lf, tail_lines).strip()
                if text:
                    print(
                        f"[{lf.relative_to(root)} - Last {tail_lines} entries]\n{text}\n"
                    )
                    found = True
        elif (d_dir / "activity_stream.log").exists():
            text = read_tail(d_dir / "activity_stream.log", tail_lines).strip()
            if text:
                print(
                    f"[{d_dir.relative_to(root)}/activity_stream.log - Last {tail_lines} entries]\n{text}\n"
                )
                found = True
    if not found:
        print("  (No activity_stream.log entries found yet.)")


def scan_git_status(root: Path) -> None:
    print_section("3. GIT WORKING TREE STATUS ACROSS REPOS")
    ws_base = root.parent if root.name in REPOS else root
    target_repos = (
        [ws_base / r for r in REPOS]
        if ws_base != root or not (root / ".git").exists()
        else [root]
    )
    for repo_path in target_repos:
        if not (repo_path / ".git").exists():
            continue
        res = subprocess.run(
            ["git", "-C", str(repo_path), "status", "-s", "-b"],
            capture_output=True,
            text=True,
            check=False,
        )
        print(f"🔹 {repo_path.name}:\n{res.stdout.strip()}\n")


def scan_open_rfcs(root: Path) -> None:
    print_section("4. OPEN CONTRACT GAPS & RFCS (shared-contracts/*/gaps_and_rfcs.md)")
    ws_base = root.parent if root.name in REPOS else root
    hub_contracts = ws_base / "D3Nexus" / "shared-contracts"
    if not hub_contracts.exists():
        print("  (D3Nexus/shared-contracts not initialized yet.)")
        return
    for rfc_file in sorted(hub_contracts.glob("*/gaps_and_rfcs.md")):
        lines = rfc_file.read_text(encoding="utf-8").splitlines()
        open_items = [
            line for line in lines if "OPEN" in line or line.startswith(("## ", "### "))
        ]
        if open_items:
            print(f"📄 {rfc_file.relative_to(ws_base)}:")
            for item in open_items[-10:]:
                print(f"  {item}")


def scan_active_tasks(root: Path, epic_filter: str | None = None) -> None:
    print_section("5. ACTIVE TASKS (.devtool/features/task_*.md)")
    ws_base = root.parent if root.name in REPOS else root
    candidates = [root] + [ws_base / r for r in REPOS]
    found = False
    seen_dirs: set[Path] = set()

    for r_path in candidates:
        if r_path in seen_dirs:
            continue
        seen_dirs.add(r_path)
        features_dir = r_path / ".devtool" / "features"
        if not features_dir.exists():
            continue

        repo_name = r_path.name
        active_tasks: list[tuple[str, str, str]] = []
        done_count = 0
        total_count = 0

        epic_docs = _load_epic_docs()
        for tf in epic_docs.iter_task_files(features_dir):
            lines = tf.read_text(encoding="utf-8").splitlines()[:15]
            if epic_filter:
                epic_line = next((l for l in lines if l.startswith("epic:")), "")
                normalized_filter = epic_filter.replace("_", "-")
                normalized_epic_line = epic_line.replace("_", "-")
                if normalized_filter not in normalized_epic_line:
                    continue
            status_line = next(
                (l for l in lines if "status:" in l.lower()), "status: unknown"
            )
            st_val = (
                status_line.replace("status:", "").strip().strip('"').strip("'").lower()
            )
            if st_val == "done":
                done_count += 1
                total_count += 1
            elif any(
                s in st_val
                for s in ["todo", "in-progress", "in_progress", "review", "backlog"]
            ):
                total_count += 1
                title_line = next((l for l in lines if l.startswith("# ")), tf.name)
                active_tasks.append((tf.name, status_line.strip(), title_line.strip()))

        done_dir = features_dir / "done"
        if done_dir.exists():
            for tf in epic_docs.iter_task_files(done_dir):
                lines = tf.read_text(encoding="utf-8").splitlines()[:15]
                if epic_filter:
                    epic_line = next((l for l in lines if l.startswith("epic:")), "")
                    normalized_filter = epic_filter.replace("_", "-")
                    normalized_epic_line = epic_line.replace("_", "-")
                    if normalized_filter not in normalized_epic_line:
                        continue
                done_count += 1
                total_count += 1

        if total_count > 0:
            print(
                f"📊 [{repo_name} (base branch)] Progress: {done_count}/{total_count} done"
            )
            for t_name, t_status, t_title in active_tasks:
                print(f"  [{repo_name}] {t_name} ({t_status}) -> {t_title}")
                found = True
        elif active_tasks:
            for t_name, t_status, t_title in active_tasks:
                print(f"  [{repo_name}] {t_name} ({t_status}) -> {t_title}")
                found = True

        worktrees_dir = r_path / ".worktrees"
        if worktrees_dir.is_dir():
            for wt_dir in sorted(worktrees_dir.iterdir()):
                if wt_dir.is_symlink():
                    continue
                wt_features = wt_dir / ".devtool" / "features"
                if not wt_dir.is_dir() or not wt_features.is_dir():
                    continue
                wt_done = (
                    len(epic_docs.iter_task_files(wt_features / "done"))
                    if (wt_features / "done").is_dir()
                    else 0
                )
                wt_todo = 0
                for tf in epic_docs.iter_task_files(wt_features):
                    lines = tf.read_text(encoding="utf-8").splitlines()[:15]
                    st_line = next((l for l in lines if "status:" in l.lower()), "")
                    st_val = (
                        st_line.replace("status:", "")
                        .strip()
                        .strip('"')
                        .strip("'")
                        .lower()
                    )
                    if st_val == "done":
                        wt_done += 1
                    else:
                        wt_todo += 1
                wt_total = wt_done + wt_todo
                dirty_res = subprocess.run(
                    ["git", "-C", str(wt_dir), "status", "--porcelain"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                dirty_lines = [l for l in dirty_res.stdout.splitlines() if l.strip()]
                dirty_tag = (
                    f", uncommitted dirty: {len(dirty_lines)} files"
                    if dirty_lines
                    else ", clean worktree"
                )
                if wt_total > 0 or dirty_lines:
                    print(
                        f"🌿 [{repo_name} worktree:{wt_dir.name}] Branch progress: {wt_done}/{wt_total} done{dirty_tag}"
                    )
                    found = True

    if not found:
        print("  (No active todo/in-progress/review tasks found.)")


def collect_harvest_data(
    root: Path, tail_lines: int = 15, epic_filter: str | None = None
) -> dict[str, object]:
    try:
        ledger_path = ensure_ledger(root)
    except OSError:
        ledger_path = root / ".devtool" / "PROJECT_LEDGER.md"
    ledger_text = (
        ledger_path.read_text(encoding="utf-8").strip() if ledger_path.exists() else ""
    )

    candidates = [root / ".devtool"] + [root / r / ".devtool" for r in REPOS]
    state_map: dict[str, str] = {}
    for d_dir in candidates:
        if not d_dir.exists():
            continue
        migrate_legacy_storage(d_dir)
        state_dir = d_dir / "state"
        if state_dir.exists():
            for sf in sorted(state_dir.glob("*.md")):
                if not _state_envelope.is_valid_state_markdown_file(sf):
                    continue
                text = sf.read_text(encoding="utf-8").strip()
                if text:
                    state_map[sf.stem] = text
        elif (d_dir / "assistant_state.md").exists():
            text = (d_dir / "assistant_state.md").read_text(encoding="utf-8").strip()
            if text:
                state_map["general"] = text

    activity_entries: list[str] = []
    for d_dir in candidates:
        if not d_dir.exists():
            continue
        logs_dir = d_dir / "logs"
        if logs_dir.exists():
            for lf in sorted(logs_dir.glob("activity_*.log")):
                lines = [
                    l.strip()
                    for l in read_tail(lf, tail_lines).splitlines()
                    if l.strip()
                ]
                activity_entries.extend(lines)
        elif (d_dir / "activity_stream.log").exists():
            lines = [
                l.strip()
                for l in read_tail(
                    d_dir / "activity_stream.log", tail_lines
                ).splitlines()
                if l.strip()
            ]
            activity_entries.extend(lines)

    ws_base = root.parent if root.name in REPOS else root
    git_status: dict[str, str] = {}
    target_repos = (
        [ws_base / r for r in REPOS]
        if ws_base != root or not (root / ".git").exists()
        else [root]
    )
    for repo_path in target_repos:
        if not (repo_path / ".git").exists():
            continue
        res = subprocess.run(
            ["git", "-C", str(repo_path), "status", "-s", "-b"],
            capture_output=True,
            text=True,
            check=False,
        )
        git_status[repo_path.name] = res.stdout.strip()

    rfcs: list[str] = []
    hub_contracts = ws_base / "D3Nexus" / "shared-contracts"
    if hub_contracts.exists():
        for rfc_file in sorted(hub_contracts.glob("*/gaps_and_rfcs.md")):
            lines = rfc_file.read_text(encoding="utf-8").splitlines()
            open_items = [
                line
                for line in lines
                if "OPEN" in line or line.startswith(("## ", "### "))
            ]
            if open_items:
                rfcs.extend(open_items[-10:])

    task_candidates = [root] + [ws_base / r for r in REPOS]
    active_tasks_list: list[dict[str, object]] = []
    seen_tasks: set[Path] = set()
    for r_path in task_candidates:
        if r_path in seen_tasks:
            continue
        seen_tasks.add(r_path)
        features_dir = r_path / ".devtool" / "features"
        if not features_dir.exists():
            continue

        repo_name = r_path.name
        epic_docs = _load_epic_docs()
        for tf in epic_docs.iter_task_files(features_dir):
            lines = tf.read_text(encoding="utf-8").splitlines()[:15]
            epic_line = next((l for l in lines if l.startswith("epic:")), "")
            epic_val = epic_line.replace("epic:", "").strip().strip('"').strip("'")
            if epic_filter and epic_filter != epic_val and epic_filter not in epic_line:
                continue
            status_line = next(
                (l for l in lines if "status:" in l.lower()), "status: unknown"
            )
            st_val = (
                status_line.replace("status:", "").strip().strip('"').strip("'").lower()
            )
            if any(
                s in st_val
                for s in ["todo", "in-progress", "in_progress", "review", "backlog"]
            ):
                title_line = next((l for l in lines if l.startswith("# ")), tf.name)
                active_tasks_list.append(
                    {
                        "repo": repo_name,
                        "task": tf.name,
                        "status": st_val,
                        "title": title_line.lstrip("# ").strip(),
                        "epic": epic_val,
                    }
                )

    gate_approvals = scan_gate_ledger(root, epic_slug=epic_filter)
    checkpoints = {epic_name: cp for epic_name, cp in _collect_epic_checkpoints(root)}

    return {
        "ledger": ledger_text,
        "state": state_map,
        "checkpoints": checkpoints,
        "activity": activity_entries,
        "git_status": git_status,
        "rfcs": rfcs,
        "active_tasks": active_tasks_list,
        "gate_approvals": gate_approvals,
    }


def harvest_json(
    root: Path, tail_lines: int = 15, epic_filter: str | None = None
) -> None:
    data = collect_harvest_data(root, tail_lines=tail_lines, epic_filter=epic_filter)
    print(json.dumps(data, indent=2))


def normalize_programmer_effort(raw: str | None) -> str:
    """Normalize thinking/effort aliases (including 'extra') to canonical CLI values."""
    cleaned = (raw or "").strip()
    if not cleaned or cleaned.lower() in EXTRA_EFFORT_ALIASES:
        return DEFAULT_PROGRAMMER_EFFORT
    return cleaned


def upgrade_legacy_programmer_provider(pdata: dict[str, object]) -> tuple[str, str]:
    """Upgrade deprecated Role 2.3 models in memory while preserving custom entries."""
    raw_model = str(pdata.get("model") or "").strip()
    raw_level = str(pdata.get("thinking_level") or pdata.get("effort") or "").strip()
    if not raw_model or raw_model.lower() in LEGACY_PROGRAMMER_MODELS:
        return DEFAULT_PROGRAMMER_MODEL, DEFAULT_PROGRAMMER_EFFORT
    return raw_model, normalize_programmer_effort(raw_level)


def resolve_programmer_model_config(root: Path | None = None) -> tuple[str, str]:
    """Read Role 2.3 model and effort from .devtool/review_config.json with safe fallback."""
    candidates: list[Path] = []
    seen: set[Path] = set()
    for base in (root, Path.cwd(), resolve_primary_repo_root(root or Path.cwd())):
        if base is None:
            continue
        resolved = base.resolve()
        if resolved not in seen:
            seen.add(resolved)
            candidates.append(base)
    for cand in candidates:
        cfg_path = cand / ".devtool" / "review_config.json"
        if not cfg_path.is_file():
            continue
        try:
            data: object = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            break
        if isinstance(data, dict):
            providers = data.get("providers")
            if isinstance(providers, dict):
                prog = providers.get("programmer")
                if isinstance(prog, dict):
                    return upgrade_legacy_programmer_provider(prog)
        break
    return DEFAULT_PROGRAMMER_MODEL, DEFAULT_PROGRAMMER_EFFORT


def _normalize_epic(slug: str) -> str:
    return slug.strip().lower().replace("_", "-")


def _truncate_utf8(text: str, max_bytes: int) -> str:
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    suffix = "\n...[truncated]"
    budget = max(0, max_bytes - len(suffix.encode("utf-8")))
    cut = raw[:budget].decode("utf-8", errors="ignore").rstrip()
    result = (cut + suffix) if cut else raw[:max_bytes].decode("utf-8", errors="ignore")
    while len(result.encode("utf-8")) > max_bytes:
        result = result[:-1]
    return result


def _compact_candidate_roots(
    root: Path,
    workspace_base: Path | None,
    worktree_root: Path | None,
) -> list[Path]:
    candidates: list[Path] = []
    seen: set[Path] = set()
    ws_dir = workspace_base or (root.parent if root.name in REPOS else root)
    raw_list: list[Path | None] = [worktree_root, root]
    raw_list.extend(ws_dir / r for r in REPOS)
    for item in raw_list:
        if item is None or not item.exists():
            continue
        resolved = item.resolve()
        if resolved not in seen:
            seen.add(resolved)
            candidates.append(item)
    return candidates


def _prioritize_state_snapshot_lines(
    sf: Path, root: Path, max_lines: int = 8
) -> list[str]:
    """Parse canonical state markdown and order Next Immediate Step and Repo/Task Status first."""
    if max_lines <= 0:
        return []
    raw_lines = [
        ln.strip()
        for ln in sf.read_text(encoding="utf-8", errors="replace").splitlines()
        if ln.strip()
    ]
    if not raw_lines:
        return []

    header: list[str] = []
    sections: dict[str, list[str]] = {
        "next_step": [],
        "status": [],
        "decisions": [],
        "prompt": [],
        "other": [],
    }
    current_section = ""
    saw_section = False
    for stripped in raw_lines:
        if stripped.startswith("## Next Immediate Step"):
            current_section = "next_step"
            saw_section = True
            continue
        if stripped.startswith("## Repo/Task Status"):
            current_section = "status"
            saw_section = True
            continue
        if stripped.startswith("## Recent Decisions Locked"):
            current_section = "decisions"
            saw_section = True
            continue
        if stripped.startswith("## Custom Prompt / Notes"):
            current_section = "prompt"
            saw_section = True
            continue
        if stripped.startswith("## "):
            current_section = "other"
            saw_section = True
            continue
        if not saw_section:
            header.append(stripped)
        elif current_section:
            sections[current_section].append(stripped)

    if saw_section:
        ordered = [
            *header[:2],
            *sections["next_step"],
            *sections["status"],
            *sections["decisions"],
            *sections["prompt"],
            *header[2:],
            *sections["other"],
        ]
    else:
        ordered = list(raw_lines)
    ordered = [ln[:160] for ln in ordered]

    if len(ordered) <= max_lines:
        return ordered

    try:
        rel_sf = sf.relative_to(root).as_posix()
    except ValueError:
        try:
            rel_sf = sf.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel_sf = f".devtool/state/{sf.name}"

    keep = max(0, max_lines - 1)
    omitted = len(ordered) - keep
    return [*ordered[:keep], f"... (truncated {omitted} lines; see {rel_sf})"]


def _collect_compact_snapshot(
    roots: list[Path],
    primary_root: Path,
    epic_slug: str | None,
    tail_lines: int,
) -> list[str]:
    lines: list[str] = []
    norm_epic = (
        _normalize_epic(epic_slug) if epic_slug and epic_slug != "general" else None
    )

    state_found = False
    for r in roots:
        state_dir = r / ".devtool" / "state"
        if not state_dir.is_dir():
            continue
        for sf in sorted(state_dir.glob("*.md")):
            if not _state_envelope.is_valid_state_markdown_file(sf):
                continue
            if norm_epic and _normalize_epic(sf.stem) != norm_epic:
                continue
            prioritized = _prioritize_state_snapshot_lines(sf, r)
            if prioritized:
                lines.extend(prioritized)
                state_found = True
                break
        if state_found:
            break

    if not state_found:
        for r in roots:
            active_state = r / ".devtool" / "ACTIVE_STATE.md"
            if active_state.is_file():
                raw_lines = [
                    ln.strip()
                    for ln in active_state.read_text(
                        encoding="utf-8", errors="replace"
                    ).splitlines()
                    if ln.strip()
                ]
                filtered = [
                    ln[:160]
                    for ln in raw_lines[:10]
                    if not ln.startswith("#") and "old log entry" not in ln.lower()
                ]
                if filtered:
                    lines.append("State: " + " | ".join(filtered[:4]))
                    state_found = True
                    break

    if norm_epic:
        epic_docs = _load_epic_docs()
        hld_found = False
        for r in roots:
            epic_root = r / ".devtool" / "epic"
            if not epic_root.is_dir():
                continue
            for ep_dir in sorted(epic_root.iterdir()):
                if not ep_dir.is_dir() or _normalize_epic(ep_dir.name) != norm_epic:
                    continue
                hld_path = epic_docs.resolve_epic_doc(ep_dir, ep_dir.name)
                if hld_path is None and epic_slug:
                    hld_path = epic_docs.resolve_epic_doc(ep_dir, epic_slug)
                if hld_path is not None and not hld_path.name.endswith(".vi.md"):
                    meta = [
                        ln.strip()[:140]
                        for ln in hld_path.read_text(
                            encoding="utf-8", errors="replace"
                        ).splitlines()[:35]
                        if ln.strip().startswith(
                            ("# ", "- **Epic", "- **Status", "- **Depends")
                        )
                    ]
                    if meta:
                        lines.append(
                            f"HLD ({hld_path.relative_to(r)}): " + " | ".join(meta[:4])
                        )
                        hld_found = True
                break
            if hld_found:
                break

        for ep_name, cp in _collect_epic_checkpoints(primary_root):
            if _normalize_epic(ep_name) == norm_epic:
                cp_ev = str(cp.get("event") or "")
                cp_next = str(cp.get("next_step") or "")
                cp_line = f"Checkpoint: {cp_ev}" + (f" -> {cp_next}" if cp_next else "")
                lines.append(cp_line[:160])
                break

        for r in roots:
            approvals = scan_gate_ledger(r, epic_slug=epic_slug)
            if approvals:
                summary = ", ".join(
                    f"G{a.get('gate')}@{a.get('commit')}" for a in approvals[-5:]
                )
                lines.append(f"Gates: {summary}")
                break

        log_limit = min(max(tail_lines, 1), 3)
        for r in roots:
            logs_dir = r / ".devtool" / "logs"
            if not logs_dir.is_dir():
                continue
            for lf in sorted(logs_dir.glob("activity_*.log")):
                slug_part = lf.stem.removeprefix("activity_")
                if _normalize_epic(slug_part) != norm_epic:
                    continue
                tail = [
                    ln.strip()[:140]
                    for ln in read_tail(lf, log_limit).splitlines()
                    if ln.strip()
                ]
                if tail:
                    lines.extend(f"Log: {ln}" for ln in tail)
                    break

    ledger = primary_root / ".devtool" / "PROJECT_LEDGER.md"
    if ledger.is_file():
        ledger_lines = ledger.read_text(encoding="utf-8", errors="replace").splitlines()
        matched_ledger = (
            [
                ln.strip()[:140]
                for ln in ledger_lines
                if norm_epic and norm_epic in _normalize_epic(ln)
            ][:2]
            if norm_epic
            else []
        )
        if matched_ledger:
            lines.extend(f"Ledger: {ln}" for ln in matched_ledger)
        else:
            lines.append(
                "Ledger: .devtool/PROJECT_LEDGER.md (historical milestones omitted)"
            )
    return lines


def _collect_compact_git_status(
    root: Path,
    workspace_base: Path | None,
    worktree_root: Path | None,
) -> list[str]:
    targets: list[Path] = []
    seen: set[Path] = set()
    for cand in (worktree_root, root):
        if cand is not None and (cand / ".git").exists():
            res_p = cand.resolve()
            if res_p not in seen:
                seen.add(res_p)
                targets.append(cand)
    if not targets:
        ws = workspace_base or root
        for r in REPOS:
            cand = ws / r
            if (cand / ".git").exists():
                targets.append(cand)
    status_lines: list[str] = []
    for repo_path in targets:
        res = subprocess.run(
            ["git", "-C", str(repo_path), "status", "-s", "-b"],
            capture_output=True,
            text=True,
            check=False,
        )
        raw = [ln.rstrip() for ln in res.stdout.splitlines() if ln.strip()]
        if not raw:
            continue
        branch = raw[0]
        dirty = raw[1:]
        if dirty:
            shown = "; ".join(d.strip() for d in dirty[:5])
            extra = f" (+{len(dirty) - 5} more)" if len(dirty) > 5 else ""
            status_lines.append(f"- {repo_path.name}: {branch} | {shown}{extra}")
        else:
            status_lines.append(f"- {repo_path.name}: {branch} (clean)")
    return status_lines


def _collect_compact_tasks(
    roots: list[Path],
    epic_slug: str | None,
) -> tuple[int, int, list[str]]:
    norm_filter = (
        _normalize_epic(epic_slug) if epic_slug and epic_slug != "general" else None
    )
    done_count = 0
    total_count = 0
    active_lines: list[str] = []
    seen_files: set[tuple[str, str]] = set()

    epic_docs = _load_epic_docs()

    def _scan_dir(task_dir: Path, repo_label: str, *, force_done: bool) -> None:
        nonlocal done_count, total_count
        if not task_dir.is_dir():
            return
        for tf in epic_docs.iter_task_files(task_dir):
            key = (repo_label, tf.name)
            if key in seen_files:
                continue
            head = tf.read_text(encoding="utf-8", errors="replace").splitlines()[:20]
            epic_line = next((ln for ln in head if ln.startswith("epic:")), "")
            epic_val = (
                epic_line.split(":", 1)[1].strip().strip('"').strip("'")
                if ":" in epic_line
                else ""
            )
            if norm_filter and _normalize_epic(epic_val) != norm_filter:
                continue
            seen_files.add(key)
            if force_done:
                done_count += 1
                total_count += 1
                continue
            status_line = next(
                (ln for ln in head if "status:" in ln.lower()), "status: todo"
            )
            st_val = (
                status_line.split(":", 1)[1].strip().strip('"').strip("'").lower()
                if ":" in status_line
                else "todo"
            )
            total_count += 1
            if st_val == "done":
                done_count += 1
            else:
                title_line = next((ln for ln in head if ln.startswith("# ")), tf.name)
                title = title_line.lstrip("# ").strip()[:90]
                active_lines.append(f"- [{repo_label}] {tf.name} ({st_val}): {title}")

    for r in roots:
        features_dir = r / ".devtool" / "features"
        if features_dir.is_dir():
            repo_label = resolve_primary_repo_root(r).name
            _scan_dir(features_dir, repo_label, force_done=False)
            _scan_dir(features_dir / "done", repo_label, force_done=True)

    if total_count == 0 and norm_filter:
        for r in roots:
            epic_root = r / ".devtool" / "epic"
            if not epic_root.is_dir():
                continue
            repo_label = resolve_primary_repo_root(r).name
            for ep_dir in sorted(epic_root.iterdir()):
                if ep_dir.is_dir() and _normalize_epic(ep_dir.name) == norm_filter:
                    _scan_dir(ep_dir, repo_label, force_done=False)

    return done_count, total_count, active_lines


def _collect_compact_rfcs(
    roots: list[Path],
    workspace_base: Path | None,
    epic_slug: str | None,
) -> list[str]:
    norm_epic = (
        _normalize_epic(epic_slug) if epic_slug and epic_slug != "general" else None
    )
    contract_dirs: list[Path] = []
    seen_dirs: set[Path] = set()
    candidates = [r / "shared-contracts" for r in roots]
    if workspace_base is not None:
        candidates.append(workspace_base / "D3Nexus" / "shared-contracts")
    for cdir in candidates:
        if cdir.is_dir():
            res_c = cdir.resolve()
            if res_c not in seen_dirs:
                seen_dirs.add(res_c)
                contract_dirs.append(cdir)

    matched_rfcs: list[str] = []
    generic_rfcs: list[str] = []
    for cdir in contract_dirs:
        rfc_files = sorted(
            set(cdir.glob("*/gaps_and_rfcs.md")) | set(cdir.glob("gaps_and_rfcs.md"))
        )
        for rfc_file in rfc_files:
            rel = str(rfc_file.relative_to(cdir))
            text = rfc_file.read_text(encoding="utf-8", errors="replace")
            sections: list[list[str]] = []
            current: list[str] = []
            for ln in text.splitlines():
                if ln.startswith(("## ", "### ")):
                    if current:
                        sections.append(current)
                    current = [ln.strip()]
                elif current:
                    current.append(ln.strip())
            if current:
                sections.append(current)

            for sec in sections:
                sec_text = "\n".join(sec)
                if "OPEN" not in sec_text.upper():
                    continue
                if (
                    "STATUS: CLOSED" in sec_text.upper()
                    or "STATUS: RESOLVED" in sec_text.upper()
                ):
                    continue
                epic_line = next(
                    (ln for ln in sec if ln.lower().startswith(("- epic:", "epic:"))),
                    "",
                )
                sec_epic = (
                    epic_line.split(":", 1)[1].strip() if ":" in epic_line else ""
                )
                if norm_epic and sec_epic and _normalize_epic(sec_epic) != norm_epic:
                    continue
                heading = sec[0][:100]
                meta = [
                    ln
                    for ln in sec[1:]
                    if ln.startswith(("- Status:", "Status:", "- Epic:", "Epic:"))
                ][:2]
                entry = f"- [{rel}] {heading}" + (
                    f" | {' | '.join(meta)}" if meta else ""
                )
                if norm_epic and norm_epic in _normalize_epic(sec_text):
                    matched_rfcs.append(entry[:180])
                else:
                    generic_rfcs.append(entry[:180])

    return matched_rfcs if matched_rfcs else generic_rfcs[:3]


def _render_compact_sections(
    epic_label: str,
    repo_label: str,
    snapshot_lines: list[str],
    git_lines: list[str],
    done_count: int,
    total_count: int,
    task_lines: list[str],
    rfc_lines: list[str],
    *,
    max_tasks: int | None = None,
    max_rfcs: int | None = None,
    max_snap: int | None = None,
    max_git: int | None = None,
) -> str:
    if max_snap is not None and len(snapshot_lines) > max_snap:
        existing_marker_idx: int | None = None
        existing_omitted = 0
        existing_path = ""
        for idx, ln in enumerate(snapshot_lines):
            m = _SNAPSHOT_TRUNCATION_RE.match(ln)
            if m:
                existing_marker_idx = idx
                existing_omitted = int(m.group(1))
                existing_path = m.group(2)
                break
        kept = snapshot_lines[:max_snap]
        if existing_marker_idx is not None:
            if existing_marker_idx < max_snap:
                snap_slice = kept
            else:
                extra_omitted = existing_marker_idx - max_snap
                total_omitted = existing_omitted + extra_omitted
                snap_slice = [
                    *kept,
                    f"... (truncated {total_omitted} lines; see {existing_path})",
                ]
        else:
            dropped = len(snapshot_lines) - max_snap
            snap_slice = [*kept, f"... (truncated {dropped} lines)"]
    else:
        snap_slice = snapshot_lines
    git_slice = git_lines[:max_git] if max_git is not None else git_lines
    rfc_slice = rfc_lines[:max_rfcs] if max_rfcs is not None else rfc_lines
    if max_tasks is not None and len(task_lines) > max_tasks:
        shown_tasks = task_lines[:max_tasks] + [
            f"- ... (+{len(task_lines) - max_tasks} more tasks)"
        ]
    else:
        shown_tasks = task_lines

    parts = [
        f"# Compact Context | Epic: {epic_label} | Repo: {repo_label}",
        *snap_slice,
        "",
        "## Git Status",
        *(git_slice or ["- (no git repo detected)"]),
        "",
        f"## Tasks ({done_count}/{total_count} done)",
        *(shown_tasks or ["- (no active tasks)"]),
    ]
    if rfc_slice:
        parts.extend(["", "## Open RFCs", *rfc_slice])
    return "\n".join(parts)


def build_compact_context(
    root: Path,
    *,
    workspace_base: Path | None = None,
    worktree_root: Path | None = None,
    epic_slug: str | None = None,
    tail_lines: int = 5,
    max_bytes: int = COMPACT_MAX_BYTES,
) -> str:
    """Build an epic-scoped context snapshot strictly bounded to <= max_bytes UTF-8 bytes."""
    roots = _compact_candidate_roots(root, workspace_base, worktree_root)
    snapshot_lines = _collect_compact_snapshot(roots, root, epic_slug, tail_lines)
    git_lines = _collect_compact_git_status(root, workspace_base, worktree_root)
    done_count, total_count, task_lines = _collect_compact_tasks(roots, epic_slug)
    rfc_lines = _collect_compact_rfcs(roots, workspace_base, epic_slug)

    epic_label = epic_slug or "general"
    repo_label = root.name
    budgets: list[tuple[int | None, int | None, int | None, int | None]] = [
        (None, None, None, None),
        (8, 4, 6, 6),
        (4, 2, 4, 3),
        (2, 1, 4, 2),
    ]
    for max_t, max_r, max_s, max_g in budgets:
        rendered = _render_compact_sections(
            epic_label,
            repo_label,
            snapshot_lines,
            git_lines,
            done_count,
            total_count,
            task_lines,
            rfc_lines,
            max_tasks=max_t,
            max_rfcs=max_r,
            max_snap=max_s,
            max_git=max_g,
        )
        if len(rendered.encode("utf-8")) <= max_bytes:
            return rendered

    return _truncate_utf8(rendered, max_bytes)


def build_compact_json(
    root: Path,
    *,
    workspace_base: Path | None = None,
    worktree_root: Path | None = None,
    epic_slug: str | None = None,
    tail_lines: int = 5,
    max_bytes: int = COMPACT_MAX_BYTES,
) -> str:
    """Build an epic-scoped JSON snapshot strictly bounded to <= max_bytes UTF-8 bytes."""
    roots = _compact_candidate_roots(root, workspace_base, worktree_root)
    snapshot_lines = _collect_compact_snapshot(roots, root, epic_slug, tail_lines)
    git_lines = _collect_compact_git_status(root, workspace_base, worktree_root)
    done_count, total_count, task_lines = _collect_compact_tasks(roots, epic_slug)
    rfc_lines = _collect_compact_rfcs(roots, workspace_base, epic_slug)

    for limit in (20, 8, 4, 2, 1):
        payload = {
            "epic": epic_slug or "general",
            "repo": root.name,
            "snapshot": snapshot_lines[:limit],
            "git_status": git_lines[:limit],
            "task_progress": {"done": done_count, "total": total_count},
            "active_tasks": task_lines[:limit],
            "rfcs": rfc_lines[:limit],
        }
        rendered = json.dumps(payload, indent=2, ensure_ascii=False)
        if len(rendered.encode("utf-8")) <= max_bytes:
            return rendered
        compact_rendered = json.dumps(
            payload, separators=(",", ":"), ensure_ascii=False
        )
        if len(compact_rendered.encode("utf-8")) <= max_bytes:
            return compact_rendered

    minimal = json.dumps(
        {
            "epic": epic_slug or "general",
            "repo": root.name,
            "task_progress": {"done": done_count, "total": total_count},
        },
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return minimal if len(minimal.encode("utf-8")) <= max_bytes else "{}"


_COLD_DIFF_RULE = (
    "Ignore any narrative of what was implemented; read the diff. "
    "Treat deviations_from_task as a claim to verify, not as a fact."
)

_RED_KIND_RULE = (
    'For each RED row whose evidence has red_kind "load-failure", say for each scenario of the '
    "row why its test would fail without the change; a run whose test file did not load does "
    "not show it."
)


def _red_kind_line(project_root: Path, evidence_rel: str) -> str:
    """Name the RED rows that the task evidence marks; empty when it cannot be read, never an error.

    The first checkout that holds the file is read: the one the brief is built for, then the one
    the command runs in (the command line builds its briefs for the primary checkout).
    """
    try:
        evidence = next(
            path
            for root in (project_root, resolve_current_worktree_root())
            if (path := root / evidence_rel).is_file()
        )
        rows = json.loads(evidence.read_text(encoding="utf-8"))["runs"]["red"]["rows"]
        ids = [str(r["id"]) for r in rows if r.get("red_kind") == "load-failure"]
    except Exception:  # missing or of another shape: the rule of the brief stands alone
        return ""
    return f"\n\nRED rows with red_kind load-failure: {', '.join(ids)}" if ids else ""


_REVIEW_DELTA_TOKEN_RE = re.compile(r"[0-9a-f]{4,64}|fork:epic/[A-Za-z0-9._/-]+")


def _review_delta_line(epic_dir: str, base: str, fallback_files: str) -> str:
    """The line below which `agy_dispatch.run_on_pool` attaches the review delta at dispatch."""
    valid_epic = re.fullmatch(r"[A-Za-z0-9._-]+", epic_dir) is not None
    if not valid_epic or _REVIEW_DELTA_TOKEN_RE.fullmatch(base) is None:
        return (
            "REVIEW DELTA: none can be attached to this brief (it names no usable base "
            f"revision); read in full {fallback_files} instead."
        )
    return (
        f"REVIEW DELTA (epic `{epic_dir}`, base `{base}`): the diff from this base to the slot's "
        "current tree is attached right below this line when the brief is dispatched. If no diff "
        f"follows, none was attached; read in full {fallback_files} instead."
    )


def _saved_work_block(project_root: Path, epic_dir: str, task_id: str) -> str:
    """Name the newest saved ref of the task; empty when there is none, and never an error."""
    if task_id == "<task_id>":
        return ""
    try:
        import _slot_snapshot

        refs = _slot_snapshot.saved_refs(project_root, epic=epic_dir, task=task_id)
    except Exception:
        return ""
    if not refs:
        return ""
    return (
        "\n\nSAVED WORK OF AN EARLIER ATTEMPT:\n"
        f"- A reset of the slot saved unfinished work of this task under `{refs[0]}`.\n"
        f"- Inspect it with `git show --stat {refs[0]}`; bring it back with "
        f"`git merge --squash {refs[0]}` or reuse parts of it.\n"
        "- That attempt did not finish, so do not assume that it works: read it and run the "
        "Verification rows before you rely on it."
    )


def _task_md_matches(
    folders: Sequence[Path], task_id: str, *, exact: bool
) -> list[Path]:
    """The files of `folders` named `<task_id>.md` (`exact`) or `<task_id>_*.md`; no `.vi.md`."""
    found: list[Path] = []
    for folder in folders:
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            named = (
                path.name == f"{task_id}.md"
                if exact
                else path.name.startswith(f"{task_id}_") and path.name.endswith(".md")
            )
            if named and not path.name.endswith(".vi.md") and path.is_file():
                found.append(path)
    return found


def _brief_task_file(
    roots: Sequence[Path], epic_dir: str, task_id: str
) -> tuple[Path, str] | None:
    """The task file that `finalize-slot` reads, with its posix path below its root; no `.vi.md`.

    Per root, in the order of `_resolve_slot_task_mirror`: the epic folder (`<task_id>.md`, else
    the only `<task_id>_*.md`), then `.devtool/features/` and its `done/` (`<task_id>.md`, else
    the only `<task_id>_*.md` of the two). Two matches in one step give None.
    """
    if not task_id or "/" in task_id or "\\" in task_id or task_id in (".", ".."):
        return None
    for root in roots:
        epic_folder = [root / ".devtool" / "epic" / epic_dir]
        features = root / ".devtool" / "features"
        copies = [features, features / "done"]
        for folders in (epic_folder, copies):
            exact = _task_md_matches(folders, task_id, exact=True)
            matches = exact or _task_md_matches(folders, task_id, exact=False)
            if len(matches) > 1 and not exact:
                return None
            if matches:
                return matches[0], matches[0].relative_to(root).as_posix()
    return None


def _task_checks_block(
    project_root: Path, epic_dir: str, task_id: str, skills_prefix: str
) -> str:
    """Name the task file that `finalize-slot` reads and the commands that check it; a missing file is named."""
    head = "\n\nTASK FILE AND CHECKS:\n"
    folder = f".devtool/epic/{epic_dir}"
    task_file = f"{folder}/{task_id}.md"
    task_text = ""
    if task_id != "<task_id>":
        roots = [project_root, resolve_primary_repo_root(project_root)]
        found = _brief_task_file(list(dict.fromkeys(roots)), epic_dir, task_id)
        if found is None:
            return (
                f"{head}- Task file: {task_file} does not exist. "
                "Ask the Orchestrator before you start."
            )
        path, task_file = found
        try:
            task_text = path.read_text(encoding="utf-8")
        except OSError:
            task_text = ""
    checks = f"python3 {skills_prefix}/dev-implementation/resources/scripts/run_task_checks.py"
    follows = (
        " The copy under .devtool/features/ follows it."
        if task_file.startswith(f"{folder}/")
        else ""
    )
    steps = [
        f"- Task file: {task_file}. `finalize-slot` reads this file, so tick the Definition "
        f"of Done here.{follows}"
    ]
    if not re.search(r"^RED:\s*n/a", task_text, re.MULTILINE):
        steps.append(f"- Before you implement: {checks} red {task_file}")
    if re.search(r"^\s*\|\s*V\d+\s*\|\s*MEASURE\s*\|", task_text, re.MULTILINE):
        steps.append(f"- To measure: {checks} measure {task_file}")
    steps += [
        f"- After the last change: {checks} verify {task_file}",
        f'- Before you return: {checks} status {task_file} (must print "done gate: PASS")',
    ]
    return head + "\n".join(steps)


FIX_PLANNER_SECTIONS = (
    "Every `plan_markdown` MUST include `## Same-Family Enumeration` (every sibling reader, "
    "writer, caller, or handler in the same family), `## Before/After Trace` (concrete "
    "execution/state trace before and after the proposed fix; for a finding tagged "
    "`[INCOMPLETE_FIX]` or `[NEW_REGRESSION]` also the behaviour at the previous round's SHA, "
    "and a verdict on whether the tag holds), and `## Convergence Options` (ranked options "
    "with trade-offs and selected path). "
    "Is the root cause in product code, the test double, or both? "
    "Why did earlier tasks' Verification rows not catch it? "
    "Note: a revert that makes a test pass names a trigger, not a cause."
)

_BRIEF_ROLE_CONTRACTS: dict[str, tuple[str, str]] = {
    "task-implementer": (
        "Implement assigned Kanban task in isolated slot worktree using strict Red-Green-Refactor TDD, "
        "execute and pass all mechanical Verification rows (RED -> GREEN -> REGRESSION -> TIER-B -> TIER-C), "
        "and tick all `- [x]` checkboxes in `## Definition of Done` with brief mechanical result notes "
        "(e.g. `exit 0, 42 passed`) before marking `done` or returning; if any departure from task wording "
        "occurs, list it in `deviations_from_task` and leave `finalized: false` for Role 2.1 review.",
        '{"task_id": "...", "slot": 1, "status": "DONE|BLOCKED|NEEDS_CONTEXT", '
        '"head_sha": "...", "verify": "PASS|FAIL", "changed_files": [...], '
        '"non_test_modules_changed": 0, "review_tier": "standard|full|skip", '
        '"labels": [...], "deviations_from_task": [...], "finalized": false}',
    ),
    "task-reviewer": (
        "Run a comprehensive Pass 1 audit of the slot diff against BDD scenarios, HLD/API contracts, "
        "`Allowed files`, AST, Zero Fakery, `run_task_checks.py status` (`done gate: PASS`), "
        "and `check_bdd_traceability.py` as read-only Role 2.1 AI Architect & Reviewer; "
        "do NOT edit files, mark tasks done, or commit (Orchestrator finalizes via `finalize-slot`). "
        "Report all BLOCKER defects upfront (`category` in `BDD_VIOLATION`, "
        "`CONTRACT_SCHEMA_VIOLATION`, `RUNTIME_SAFETY`, `OWNERSHIP_ARCHITECTURE_VIOLATION`) to return "
        "`CHANGES_REQUESTED`; log minor refinements/style nits as `NON_BLOCKING_OBSERVATION` under "
        '`Observations (Non-Blocking)` / `"observations"` with `"verdict": "APPROVED"`. '
        + _RED_KIND_RULE
        + " "
        + _COLD_DIFF_RULE,
        '{"task_id": "...", "pass": 1, "verdict": "APPROVED|CHANGES_REQUESTED", "head_sha": "...", '
        '"done_gate": "PASS|FAIL", "blockers": [...], "observations": [...]}',
    ),
    "fix-planner": (
        "Perform read-only root-cause analysis and draft the fix plan for high-risk findings "
        "or halt criteria; do NOT edit files or commit — return the plan body in JSON so the "
        "Orchestrator writes `fix_plan_round<N>.md` and commits. "
        + FIX_PLANNER_SECTIONS,
        '{"round": 1, "status": "PLANNED|ESCALATE", "halt_criteria": [...], '
        '"plan_markdown": "..."}',
    ),
    "review-fixer": (
        "Apply Cross-Model Review fixes in `fast-track` or `apply-plan` "
        "(from Orchestrator-written `fix_plan_round<N>.md`) mode with Tier 1 scoped tests only; "
        "never mint new `[PREFIX-XX-NN]` bracketed scenario IDs in added regression tests "
        "(`bdd_scenarios.md` is frozen and `check_bdd_traceability.py` flags unregistered tags as stale reference). "
        "Change only what a finding names. A related case goes into the decision text or a new "
        "observation, unless the finding cannot be closed without it. When a fix adds a list of "
        "names to match, one test uses each name where it means something else.",
        '{"round": 1, "mode": "fast-track|apply-plan", '
        '"status": "FIXED|BLOCKED", "fix_shas": [...], '
        '"decision_sha": "...", "changed_files": [...], "tier1": "PASS|FAIL"}',
    ),
    "gate4-verifier": (
        "Execute full Gate 4 verification (`generate_smoke_checklist.py`, `./bin/d3nexus prove-tests` "
        "(falling back to `d3nexus prove-tests` on `PATH`), "
        "`audit_epic.py --require-proof`, HLD integration results, `check_bdd_traceability.py`, "
        "`@quality_check --profile epic`) without editing code, and quote the `NEGATIVE_PROOF:` "
        "and `EPIC_AUDIT:` lines verbatim in your result. "
        "The Pre-Review Gate runs the same steps with `--critic-not-due` on the audit "
        "and ends with `verify_polyglot_registry.py --mark-pre-review-complete`; "
        "Gate 4 runs without the flag and ends with `--mark-gate4-complete`. "
        + _COLD_DIFF_RULE,
        '{"candidate_sha": "...", "verdict": "PASS|FAIL", "audit_exit": 0, '
        '"quality_check_report": "...", "failures": [...]}',
    ),
    "stage4-integrator": (
        "Execute Stage 4 branch integration inside the epic worktree: archive done tasks via "
        "`sync_task_status.py archive-done --epic-dir <epic_dir>`, stage and commit `.devtool/GATE_LEDGER.md`, "
        "`.devtool/PROJECT_LEDGER.md`, archived epic docs, and `docs/superpowers/` if modified, "
        "then run `integrate_branch.py preflight`, `rebase` (when needed), `verify-tier`, and "
        "`land` (for Option 1 local merge); NEVER run `git push` without explicit human authorization. "
        "The Orchestrator runs `d3nexus obs-close-epic <epic_dir> --base <base>` after `LANDED`; "
        "the integrator never runs it.",
        '{"epic": "...", "status": "LANDED|READY_FOR_PR|BLOCKED", "archival_sha": "...", '
        '"candidate_sha": "...", "verify_tier": "noop|clean|conflicts", "merge_commit": "..."}',
    ),
}

_BRIEF_ROLE_PERSONA: dict[str, tuple[str, str]] = {
    "task-implementer": ("programmer", "write"),
    "task-reviewer": ("ai_architect_reviewer", "read-only"),
    "fix-planner": ("ai_architect_reviewer", "read-only"),
    "review-fixer": ("programmer", "write"),
    "gate4-verifier": ("programmer", "write"),
    "stage4-integrator": ("programmer", "write"),
}

_PERSONA_DISPLAY: dict[str, tuple[str, str, str, str]] = {
    "ai_architect_reviewer": (
        "Role 2.1 AI Architect & Reviewer",
        "[PERSONA: Role 2.1 AI Architect & Reviewer]",
        "architect",
        "Stay strictly within read-only design/review boundaries. "
        "Never edit production or test files, never mark tasks done, and never commit.",
    ),
    "orchestrator": (
        "Role 2.2 Orchestrator",
        "[PERSONA: Role 2.2 Orchestrator]",
        "orchestrator",
        "NEVER read/edit `src/` or `tests/`, and NEVER run test suites or `run_task_checks.py` "
        "in the main session.",
    ),
    "programmer": (
        "Role 2.3 Programmer",
        "[PERSONA: Role 2.3 Programmer — Senior TDD Software Engineer]",
        "programmer",
        "Stay strictly within task `Allowed files`, `Decisions Already Made`, and approved HLD. "
        "Never call `manage_worker_pool.py` (pool state is Orchestrator-only). "
        "Never edit task Verification tables, DoD, `Allowed files`, or `shared-contracts/`.",
    ),
}


def _extract_task_allowed_shared_contracts(
    project_root: Path, target_dir: str, task_id: str | None
) -> list[str]:
    """Return `shared-contracts/...` paths explicitly listed under `Allowed files:` in `task_id`."""
    tid = (task_id or "").strip()
    if not tid or tid == "general":
        return []
    candidates = [
        project_root / ".devtool" / "features" / f"{tid}.md",
        project_root / ".devtool" / "epic" / target_dir / f"{tid}.md",
        project_root / ".devtool" / "features" / "done" / f"{tid}.md",
    ]
    task_path = next((p for p in candidates if p.is_file()), None)
    if task_path is None:
        return []
    try:
        lines = task_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    in_allowed = False
    found: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if not in_allowed:
            if stripped.lower().startswith("allowed files:"):
                in_allowed = True
            continue
        if (
            stripped.startswith("##")
            or stripped.lower().startswith("read-only context:")
            or (not stripped and found)
        ):
            break
        if not stripped:
            continue
        item = stripped.lstrip("-* ").strip()
        if item.startswith("`"):
            end_bt = item.find("`", 1)
            if end_bt > 1:
                item = item[1:end_bt].strip()
        else:
            item = item.split()[0].strip("`") if item else ""
        if item.startswith("shared-contracts/") and item not in found:
            found.append(item)
    return found


def _resolve_programmer_boundaries(
    project_root: Path, target_dir: str, task_id: str | None
) -> str:
    """Resolve Role 2.3 Programmer boundaries with Hub vs Satellite `shared-contracts/` rules."""
    base = (
        "Stay strictly within task `Allowed files`, `Decisions Already Made`, and approved HLD. "
        "Never call `manage_worker_pool.py` (pool state is Orchestrator-only). "
    )
    sc_path = project_root / "shared-contracts"
    if sc_path.is_symlink():
        return (
            base
            + "Never edit task Verification tables, DoD, `Allowed files`, or `shared-contracts/` "
            "(Satellite Mode: `shared-contracts/` is a symlink and strictly read-only — forbid all "
            "`shared-contracts/` edits)."
        )
    if sc_path.is_dir() and not sc_path.is_symlink():
        allowed_sc = _extract_task_allowed_shared_contracts(
            project_root, target_dir, task_id
        )
        if allowed_sc:
            listed = ", ".join(f"`{p}`" for p in allowed_sc)
            return (
                base + "Never edit task Verification tables, DoD, or `Allowed files`. "
                f"Hub Mode (physical `shared-contracts/` directory): editing paths under "
                f"`shared-contracts/` is permitted ONLY when explicitly listed in this task's "
                f"`Allowed files` ({listed}); all other `shared-contracts/` files remain read-only."
            )
        return (
            base + "Never edit task Verification tables, DoD, or `Allowed files`. "
            "Hub Mode (physical `shared-contracts/` directory): editing paths under "
            "`shared-contracts/` is permitted ONLY when explicitly listed in the active task's "
            "`Allowed files` (otherwise strictly read-only)."
        )
    return _PERSONA_DISPLAY["programmer"][3]


def _filter_english_doc_paths(paths: Sequence[str]) -> list[str]:
    """Filter out any Vietnamese mirror document path (`*.vi.md`)."""
    return [p for p in paths if p and not p.endswith(".vi.md")]


def _epic_has_backlog_task(epic_docs: Any, epic_path: Path) -> bool:
    """True when any `task_*.md` of the epic declares `status: backlog` in its frontmatter."""
    for task in epic_docs.iter_task_files(epic_path):
        text = task.read_text(encoding="utf-8")
        if text.startswith("---") and re.search(
            r'^status:\s*"?backlog"?\s*$', text.split("\n---", 1)[0], re.MULTILINE
        ):
            return True
    return False


def _resolve_prompt_epic_docs(
    project_root: Path, target_dir: str, epic_slug: str
) -> dict[str, Any]:
    """Resolve English-only HLD, BDD, handoff, and design spec paths for prompts."""
    epic_docs = _load_epic_docs()
    primary_root = resolve_primary_repo_root(project_root)
    epic_path: Path | None = None
    for base in dict.fromkeys([project_root, primary_root]):
        for cand_name in dict.fromkeys([target_dir, epic_slug]):
            cand = base / ".devtool" / "epic" / cand_name
            if cand.is_dir():
                epic_path = cand
                break
        if epic_path is not None:
            break

    hld_rel = f".devtool/epic/{target_dir}/{target_dir}.md"
    bdd_rel = f".devtool/epic/{target_dir}/bdd_scenarios.md"
    handoff_rel = f".devtool/epic/{target_dir}/handoff.md"
    design_rels: list[str] = []
    has_backlog = False

    if epic_path is not None:
        has_backlog = _epic_has_backlog_task(epic_docs, epic_path)
        hld_doc = epic_docs.resolve_epic_doc(epic_path, epic_path.name)
        if hld_doc is None:
            hld_doc = epic_docs.resolve_epic_doc(epic_path, target_dir)
        if hld_doc is not None and not hld_doc.name.endswith(".vi.md"):
            hld_rel = f".devtool/epic/{target_dir}/{hld_doc.name}"

        bdd_doc = epic_docs.resolve_epic_doc(epic_path, "bdd_scenarios")
        if bdd_doc is not None and not bdd_doc.name.endswith(".vi.md"):
            bdd_rel = f".devtool/epic/{target_dir}/{bdd_doc.name}"

        handoff_doc = epic_docs.resolve_epic_doc(epic_path, "handoff")
        if handoff_doc is not None and not handoff_doc.name.endswith(".vi.md"):
            handoff_rel = f".devtool/epic/{target_dir}/{handoff_doc.name}"

        design_rels = _filter_english_doc_paths(
            [
                f".devtool/epic/{target_dir}/{p.name}"
                for p in epic_docs.resolve_design_specs(epic_path)
            ]
        )

    doc_list = _filter_english_doc_paths(
        list(dict.fromkeys([hld_rel, bdd_rel, *design_rels]))
    )
    return {
        "hld": _filter_english_doc_paths([hld_rel])[0],
        "bdd": _filter_english_doc_paths([bdd_rel])[0],
        "handoff": _filter_english_doc_paths([handoff_rel])[0],
        "docs": doc_list,
        "has_backlog": has_backlog,
    }


def _load_pass1_blockers(
    blockers_file: Path | str | None,
    project_root: Path,
) -> Any | None:
    """Load and parse Pass 1 blockers JSON for Pass 2 task-reviewer delta briefs."""
    if blockers_file is None:
        return None
    raw_path = Path(blockers_file)
    candidate = raw_path
    if not candidate.is_absolute() and not candidate.exists():
        alt = project_root / raw_path
        if alt.exists():
            candidate = alt
    if not candidate.is_file():
        raise ValueError(f"Blockers file not found: {blockers_file}")
    try:
        return json.loads(candidate.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in blockers file {candidate}: {exc}") from exc


def _is_satellite_project(project_root: Path) -> bool:
    """Return True when `project_root` is a satellite repo rather than the kit checkout."""
    kit_marker = Path("skills") / "dev-implementation" / "resources" / "scripts"
    if (project_root / kit_marker).exists():
        return False
    primary = resolve_primary_repo_root(project_root)
    if (primary / kit_marker).exists():
        return False
    return (
        any((p / ".git").exists() for p in (project_root, *project_root.parents))
        or (project_root / ".devtool").exists()
    )


def render_handoff_prompt(
    mode: str,
    epic_slug: str,
    epic_dir: str | None = None,
    custom_prompt: str | None = None,
    root: Path | None = None,
    brief_role: str | None = None,
    real_home: Path | None = None,
    *,
    review_pass: int = 1,
    pass1_tree_sha: str | None = None,
    blockers_file: Path | str | None = None,
    task_id: str | None = None,
    delta_base: str | None = None,
) -> str:
    if review_pass not in (1, 2):
        raise ValueError(f"review_pass must be 1 or 2, got {review_pass!r}")
    target_dir = epic_dir or epic_slug
    project_root = Path(root) if root is not None else Path.cwd()
    prompt_note = f"\nNote: {custom_prompt}\n" if custom_prompt else ""
    is_satellite = _is_satellite_project(project_root)
    kit_root_path = Path(os.environ.get("D3NEXUS_KIT") or _KIT_SCRIPTS_DIR.parent)
    kit_env_header = (
        f'Kit root: export D3NEXUS_KIT="${{D3NEXUS_KIT:-{shlex.quote(str(kit_root_path))}}}" '
        '&& export PATH="$D3NEXUS_KIT/bin:$PATH"\n'
        if is_satellite
        else ""
    )
    scripts_prefix = "$D3NEXUS_KIT/scripts" if is_satellite else "scripts"
    skills_prefix = "$D3NEXUS_KIT/skills" if is_satellite else "skills"

    pc = _load_persona_config()
    arch_binding = pc.resolve_persona(
        "ai_architect_reviewer", project_root, real_home=real_home
    )
    orch_binding = pc.resolve_persona("orchestrator", project_root, real_home=real_home)
    prog_binding = pc.resolve_persona("programmer", project_root, real_home=real_home)

    docs = _resolve_prompt_epic_docs(project_root, target_dir, epic_slug)
    hld_rel = docs["hld"]
    bdd_rel = docs["bdd"]
    handoff_rel = docs["handoff"]
    docs_summary = ", ".join(docs["docs"])
    sync_status = f"python3 {skills_prefix}/dev-implementation/resources/scripts/sync_task_status.py"
    promote_line = (
        "Precondition (queued epic, tasks are `backlog`): before Gate 3 run "
        f"`{sync_status} check-prereqs {target_dir}`, "
        f"`{sync_status} check-conflicts {target_dir}`, then "
        f"`{sync_status} promote {target_dir}`.\n"
        if docs["has_backlog"]
        else ""
    )

    orch_banner = _PERSONA_DISPLAY["orchestrator"][1]
    arch_banner = _PERSONA_DISPLAY["ai_architect_reviewer"][1]

    if mode == "principal-review":
        return f"""{arch_banner}
You are acting as Role 2.1 AI Architect & Reviewer (Model: {arch_binding.model_id}, Thinking/Effort: {arch_binding.effort}).
{kit_env_header}Startup command:
python3 {scripts_prefix}/resume_context.py --role architect --epic {epic_slug}

MANDATORY TASKS & RULES:
1. Review the English SSOT docs: {docs_summary} (HLD at {hld_rel}, BDD at {bdd_rel}).
2. Run `d3nexus:principal-review` (`Claude -> Codex -> Kiro -> Argon`, max 3 rounds). Run `principal-reviser` inline in this Role 2.1 Stage 2 session or as a same-model subagent (`python3 {scripts_prefix}/dev_config.py resolve ai_architect_reviewer --format argv --mode write`), then run `check_epic_readiness.py {target_dir}` in the main session.
3. DO NOT read/edit `src/` or `tests/` or modify production code.{prompt_note}"""
    elif mode == "implement":
        hb_cmd = (
            f"python3 {scripts_prefix}/estimate_heartbeat.py (kit-local: python3 scripts/estimate_heartbeat.py)"
            if is_satellite
            else "python3 scripts/estimate_heartbeat.py"
        )
        return f"""{orch_banner}
You are acting as Role 2.2 Orchestrator (Model: {orch_binding.model_id}, Thinking/Effort: {orch_binding.effort}).
{kit_env_header}Startup command:
python3 {scripts_prefix}/resume_context.py --role orchestrator --epic {epic_slug}
{promote_line}
MANDATORY TASKS & RULES:
1. Activate `/dev-implementation` (`d3nexus:dev-implementation`) for the `{epic_slug}` epic, following `{skills_prefix}/dev-lifecycle/references/orchestration-roles.md`.
2. Read `{handoff_rel}` and English SSOT epic docs ({docs_summary}) first (author all internal orchestration, plans, code comments, and commits strictly in English).
3. Orchestrator boundary: NEVER read/edit `src/` or `tests/`, and NEVER run test suites or `run_task_checks.py` in the main session.
4. Compute waves via `python3 {skills_prefix}/dev-implementation/resources/scripts/compute_execution_order.py {epic_slug} --parallel`, monitor `{hb_cmd}`, and own every `manage_worker_pool.py` call (`init`, `sync --slot <1|2> --task <task_id> [--wave <k>] --status working|review`, `triage-fix`, `finalize-slot`, `merge`, `cleanup`).
5. Dispatch Role 2.3 Programmer subagents (`task-implementer`, `gate4-verifier`) via `python3 {scripts_prefix}/dev_config.py dispatch --persona programmer --mode write --prompt-file <file> --cwd <worktree> --log <log> --epic {epic_slug} --task <task_id> --slot <n> --require-json` (resolved: {prog_binding.cli}, model: {prog_binding.model_id}, effort: {prog_binding.effort}; a `gate4-verifier` runs without `--task` and `--slot`), dispatching a two-task wave with ONE `python3 {scripts_prefix}/dev_config.py dispatch-wave --persona programmer --mode write --jobs-file <wave.json> --epic {epic_slug} --wave <k> --require-json` so both run concurrently, and Role 2.1 AI Architect & Reviewer (`task-reviewer`) via `python3 {scripts_prefix}/dev_config.py dispatch --persona ai_architect_reviewer --mode read-only --prompt-file <file> --cwd <worktree> --log <log> --epic {epic_slug} --require-json` (resolved: {arch_binding.cli}, model: {arch_binding.model_id}, effort: {arch_binding.effort}) using briefs from `python3 {scripts_prefix}/resume_context.py --emit-prompt brief --brief-role <role> --epic {epic_slug}`, verify gating/SHAs independently, then run Cross-Model Review.{prompt_note}"""
    elif mode == "cross-review":
        return f"""{orch_banner}
You are acting as Role 2.2 Orchestrator (Model: {orch_binding.model_id}, Thinking/Effort: {orch_binding.effort}).
{kit_env_header}Startup command:
python3 {scripts_prefix}/resume_context.py --role orchestrator --epic {epic_slug}

MANDATORY TASKS & RULES:
1. Gate 4 has PASSED. Activate `d3nexus:cross-model-review` following `{skills_prefix}/dev-lifecycle/references/orchestration-roles.md`.
2. Run external review (`run_external_review.py run`, priority `Claude -> Codex -> Kiro -> Argon`, max 3 rounds) and `triage`. NEVER read/edit `src/` or `tests/` in the main session.
3. Choose `fast-track` (Role 2.3 `review-fixer` via `python3 {scripts_prefix}/dev_config.py dispatch --persona programmer --mode write --prompt-file <file> --cwd <worktree> --log <log> --epic {epic_slug} --allowed <glob> --require-json`, resolved: {prog_binding.cli}, model: {prog_binding.model_id}, effort: {prog_binding.effort}) or high-risk `fix-planner` (Role 2.1 AI Architect & Reviewer via `python3 {scripts_prefix}/dev_config.py dispatch --persona ai_architect_reviewer --mode read-only --prompt-file <file> --cwd <worktree> --log <log> --epic {epic_slug} --require-json`, resolved: {arch_binding.cli}, model: {arch_binding.model_id}, effort: {arch_binding.effort} -> `apply-plan` via `python3 {scripts_prefix}/dev_config.py dispatch --persona programmer --mode write --prompt-file <file> --cwd <worktree> --log <log> --epic {epic_slug} --allowed <glob> --require-json`; repeat `--allowed` for each file of the findings or of the plan) using `--emit-prompt brief --brief-role <role>`, scope-check `git diff --name-only`, and dispatch a fresh `gate4-verifier` on convergence.{prompt_note}"""
    elif mode == "finish":
        return f"""{orch_banner}
You are acting as Role 2.2 Orchestrator (Model: {orch_binding.model_id}, Thinking/Effort: {orch_binding.effort}).
{kit_env_header}Startup command:
python3 {scripts_prefix}/resume_context.py --role orchestrator --epic {epic_slug}

MANDATORY TASKS & RULES:
1. Activate `d3nexus:finishing-a-development-branch` for the `{epic_slug}` epic, following `{skills_prefix}/dev-lifecycle/references/orchestration-roles.md`.
2. Execute Pre-Finish Hook: `python3 {scripts_prefix}/resume_context.py --complete {epic_slug} "<milestone_summary>"`.
3. Dispatch Role 2.3 (`--brief-role stage4-integrator`) via `python3 {scripts_prefix}/dev_config.py dispatch --persona programmer --mode write --prompt-file <file> --cwd <worktree> --log <log> --epic {epic_slug} --require-json` (resolved: {prog_binding.cli}, model: {prog_binding.model_id}, effort: {prog_binding.effort}; `--emit-prompt brief --brief-role <role>`) if rebase/conflict resolution/`verify-tier` is needed, then land and clean up the worktree.
4. After the integrator returns `LANDED`, run `d3nexus obs-close-epic {target_dir} --base <base_branch>` from the primary checkout and relay its output; on `READY_FOR_PR`, print that command for Role 1.0.{prompt_note}"""
    elif mode == "assistant":
        return f"""{arch_banner}
You are acting as Role 2.1 AI Architect & Reviewer (Model: {arch_binding.model_id}, Thinking/Effort: {arch_binding.effort}).
{kit_env_header}Startup command:
python3 {scripts_prefix}/resume_context.py --role architect --epic {epic_slug}

MANDATORY TASKS & RULES:
1. Engage in technical discussion, root cause analysis (RCA), architecture design, and solution trade-off evaluation over English SSOT docs ({docs_summary}).
2. STRICTLY PROHIBITED from modifying production/test code or committing changes.
3. Persist discussion takeaways anytime via `python3 {scripts_prefix}/resume_context.py --state --role architect --epic {epic_slug} --decisions "<conclusions>"`.{prompt_note}"""
    elif mode == "brief":
        role_key = brief_role or ""
        if role_key not in _BRIEF_ROLE_CONTRACTS:
            return f"Unknown brief role: {role_key}"
        persona_key, dispatch_mode = _BRIEF_ROLE_PERSONA[role_key]
        binding = pc.resolve_persona(persona_key, project_root, real_home=real_home)
        headless_flags = (
            pc.resolve_headless_flags(binding.cli, project_root, real_home=real_home)
            if binding.cli == "claude"
            else None
        )
        dispatch_argv = shlex.join(
            _load_reviewer_sandbox().printed_command(
                pc.build_dispatch_argv(
                    binding, dispatch_mode, headless_flags=headless_flags
                ),
                dispatch_mode,
            )
        )
        is_agy_plan_ro = binding.cli == "agy" and role_key in (
            "task-reviewer",
            "fix-planner",
        )
        resolved_task_id = (
            task_id.strip()
            if isinstance(task_id, str)
            and task_id.strip()
            and task_id.strip() != "general"
            else "<task_id>"
        )
        evidence_rel = f".devtool/epic/{target_dir}/evidence/{resolved_task_id}.json"

        objective, schema = _BRIEF_ROLE_CONTRACTS[role_key]
        extra_block = ""
        if role_key == "task-reviewer" and review_pass == 1 and is_agy_plan_ro:
            objective = (
                "Perform a comprehensive Pass 1 static read-only audit by inspecting files directly "
                "(zero shell commands — `agy --sandbox --mode plan` forbids shell execution): "
                f"read `{evidence_rel}`, `{bdd_rel}`, task `## Definition of Done` `- [x]` checkboxes, "
                "HLD/API contracts, `Allowed files`, and changed source/test files for AST and Zero "
                "Fakery compliance as read-only Role 2.1 AI Architect & Reviewer; do NOT edit files, "
                "run shell commands, mark tasks done, or commit (Orchestrator finalizes via "
                "`finalize-slot`). Report all BLOCKER defects upfront (`category` in `BDD_VIOLATION`, "
                "`CONTRACT_SCHEMA_VIOLATION`, `RUNTIME_SAFETY`, `OWNERSHIP_ARCHITECTURE_VIOLATION`) "
                "to return `CHANGES_REQUESTED`; log minor refinements/style nits as "
                '`NON_BLOCKING_OBSERVATION` under `Observations (Non-Blocking)` / `"observations"` '
                'with `"verdict": "APPROVED"`. '
                + _RED_KIND_RULE
                + " "
                + _COLD_DIFF_RULE
            )
            extra_block = "\n\n" + _review_delta_line(
                target_dir,
                (delta_base or "").strip() or f"fork:epic/{epic_slug}",
                "the source and test files listed under `Allowed files` in the task spec",
            )
        elif role_key == "task-reviewer" and review_pass == 2:
            sha_ref = (pass1_tree_sha or "").strip() or "<pass1_tree_sha>"
            loaded_blockers = _load_pass1_blockers(blockers_file, project_root)
            if is_agy_plan_ro:
                objective = (
                    f"Run Pass 2 Delta-Only Verification using static read-only file inspection "
                    f"(zero shell commands — `agy --sandbox --mode plan` forbids shell execution) over "
                    f"the Fix Pass 1 delta in this brief's `REVIEW DELTA` section (`git diff {sha_ref}` "
                    f"against the slot's current tree), Pass 1 blockers, "
                    f"`{evidence_rel}`, `{bdd_rel}`, and task `## Definition of Done` `- [x]` "
                    "checkboxes as read-only Role 2.1 AI Architect & Reviewer; do NOT edit files, "
                    f"run shell commands, mark tasks done, or commit. {_COLD_DIFF_RULE}"
                )
            else:
                objective = (
                    f"Run Pass 2 Delta-Only Verification over the Fix Pass 1 diff (`git diff {sha_ref}`), "
                    "Pass 1 blockers, `run_task_checks.py status` (`done gate: PASS`), and "
                    "`check_bdd_traceability.py` as read-only Role 2.1 AI Architect & Reviewer; "
                    f"do NOT edit files, mark tasks done, or commit. {_COLD_DIFF_RULE}"
                )
            schema = (
                '{"task_id": "...", "pass": 2, "verdict": "APPROVED|CHANGES_REQUESTED", '
                '"head_sha": "...", "done_gate": "PASS|FAIL", "blockers": [...], "observations": [...]}'
            )
            blockers_section = (
                f"\nPass 1 blockers: {json.dumps(loaded_blockers, ensure_ascii=False)}"
                if loaded_blockers is not None
                else ""
            )
            inspect_rule = (
                f"- Inspect ONLY the Fix Pass 1 delta in the `REVIEW DELTA` section below "
                f"(`git diff {sha_ref}` / `pass1_tree_sha` against the slot's current tree), "
                f"Pass 1 blockers, `{evidence_rel}`, `{bdd_rel}`, and task `## Definition of Done` "
                "`- [x]` checkboxes via read-only file tools (zero shell commands — "
                "`agy --sandbox --mode plan` forbids shell execution).\n"
                if is_agy_plan_ro
                else f"- Inspect ONLY `git diff {sha_ref}` (`pass1_tree_sha`), Pass 1 blockers, "
                "`run_task_checks.py status`, and `check_bdd_traceability.py`.\n"
            )
            extra_block = (
                "\n\nPASS 2 DELTA-ONLY VERIFICATION RULES:\n"
                f"{inspect_rule}"
                "- Strictly forbidden: introducing new non-regression findings, new edge cases, "
                "or state-transition nitpicks in Pass 2.\n"
                "- Only direct syntax or runtime regressions introduced by Fix Pass 1 "
                '(`category: "DIRECT_REGRESSION"`) or unresolved Pass 1 blockers may appear in `blockers`.'
                f"{blockers_section}"
            )
            if is_agy_plan_ro:
                extra_block += "\n\n" + _review_delta_line(
                    target_dir,
                    (delta_base or pass1_tree_sha or "").strip(),
                    "the files and lines each Pass 1 blocker names",
                )
        elif role_key == "fix-planner":
            if is_agy_plan_ro:
                objective = (
                    "Perform static read-only root-cause analysis by inspecting files directly "
                    "(zero shell commands — `agy --sandbox --mode plan` forbids shell execution): "
                    f"read `{evidence_rel}`, `{bdd_rel}`, task `## Definition of Done` `- [x]` "
                    "checkboxes, and changed source/test files directly to draft the fix plan for "
                    "high-risk findings or halt criteria; do NOT edit files, run shell commands, or "
                    "commit — return the plan body in JSON so the Orchestrator writes "
                    "`fix_plan_round<N>.md` and commits. " + FIX_PLANNER_SECTIONS
                )
            if _load_full_auto_mode().is_full_auto_armed(project_root, epic_slug):
                schema = (
                    '{"round": 1, "status": "PLANNED|HARD_HALT", "halt_criteria": [...], '
                    '"autonomous_decisions": [{"trigger": "...", "reported_location": "...", '
                    '"symbol": "...", "category": "...", '
                    '"options": [{"id": "A", "summary": "...", "tradeoffs": "..."}, '
                    '{"id": "B", "summary": "...", "tradeoffs": "..."}], '
                    '"selected_option": "A|B|C", "rationale": "...", '
                    '"contract_gap_note": null}], '
                    '"plan_markdown": "..."}'
                )
                extra_block = (
                    "\n\nFULL AUTO MODE — ROLE 2.1 CIRCUIT-BREAKER ARBITER CONTRACT:\n"
                    "- Full Auto Mode is ARMED for this epic. Act as the Role 2.1 "
                    "(`ai_architect_reviewer`) Circuit-Breaker Arbiter.\n"
                    '- Return `"status": "PLANNED"` for resolvable trade-offs (`Debatable`, '
                    "`Not shown`, compliant `SHARED_CONTRACT_CONFLICT` adapters + `GAP/RFC` "
                    "notes, first-occurrence `FIX_LOOP` root-cause pivots, or post-Round-2 "
                    'convergence), or `"status": "HARD_HALT"` ONLY on Safety Floor conflicts '
                    "(`TIER1_CRITICAL_CONFLICT`, `PIVOT_EXHAUSTED_FIX_LOOP`, "
                    "`CYCLIC_OR_BROKEN_DAG`).\n"
                    "- Every entry in `autonomous_decisions` MUST evaluate 2–3 concrete "
                    "`options` (`id`, `summary`, `tradeoffs`), set `selected_option`, "
                    "provide a non-empty verbatim `rationale`, and populate `symbol` and/or "
                    "`category` so Role 2.2 can compute structural `pivot_key` without reading "
                    "`src/` or `tests/`."
                )

        if role_key == "task-implementer":
            extra_block += _saved_work_block(project_root, target_dir, resolved_task_id)
            found_epic = (
                None
                if epic_dir
                else _find_epic_dir(
                    [project_root, resolve_primary_repo_root(project_root)], epic_slug
                )
            )
            extra_block += _task_checks_block(
                project_root,
                epic_dir or (found_epic[1] if found_epic else epic_slug),
                resolved_task_id,
                skills_prefix,
            )
        elif role_key == "task-reviewer" and review_pass == 1:
            # In front: the review delta is attached right below the last line of the block.
            extra_block = _red_kind_line(project_root, evidence_rel) + extra_block

        if dispatch_mode == "write":
            extra_block += (
                "\n\nWORKER HYGIENE RULES:\n"
                "- NO PATTERN-KILL RULE: Bound subprocesses with `timeout <s> <cmd>` or kill "
                "only an exact recorded `$!` PID; NEVER run `pkill`, `killall`, or `ps | grep | kill` "
                "(avoids self-termination and sibling-slot kills).\n"
                "- CLEAN-TREE HYGIENE (`.vscode/settings.json`): Before pre-gate/final verification "
                "or returning completion, check `git status --porcelain`; if `.vscode/settings.json` "
                "was modified as a side effect during the run, restore it via "
                "`git checkout -- .vscode/settings.json`.\n"
                "- NO SHARED MEMORY: Do not write memory files or edit `MEMORY.md`. Put a finding "
                "that should outlive this task into the text above your JSON block; the "
                "Orchestrator decides after the review."
            )

        persona_label, banner, startup_role, boundaries = _PERSONA_DISPLAY[persona_key]
        if persona_key == "programmer":
            boundaries = _resolve_programmer_boundaries(
                project_root, target_dir, task_id
            )
        if is_agy_plan_ro:
            startup_section = (
                f"Startup context (static read-only — zero shell commands; "
                f"`agy --sandbox --mode plan` forbids shell execution; `--role {startup_role}`, "
                f"epic `{epic_slug}`):\n"
                f"Inspect `{evidence_rel}`, `{bdd_rel}`, task `## Definition of Done` `- [x]` "
                "checkboxes, and changed source/test files directly using read-only file tools."
            )
        else:
            startup_cmd = (
                f"d3nexus resume-context --role {startup_role} --epic {epic_slug}  "
                f'# or: python3 "$D3NEXUS_KIT/scripts/resume_context.py" --role {startup_role} --epic {epic_slug}'
                if is_satellite
                else f"python3 scripts/resume_context.py --role {startup_role} --epic {epic_slug}"
            )
            startup_section = f"{kit_env_header}Startup command:\n{startup_cmd}"
        return f"""{banner}
You are acting as {persona_label} (`{role_key}` | Model: {binding.model_id}, Thinking/Effort: {binding.effort}).
Dispatch argv: {dispatch_argv}
{startup_section}

SUBAGENT BRIEF & BOUNDARIES:
1. Objective: {objective}
2. Epic docs (English SSOT): {docs_summary}
3. Boundaries: {boundaries}
4. End your response with exactly one fenced `json` block matching:
```json
{schema}
```{extra_block}{prompt_note}"""
    else:
        return f"Unknown prompt mode: {mode}"


def emit_handoff_prompt(*args: Any, **kwargs: Any) -> None:
    """Print the prompt of `render_handoff_prompt`."""
    print(render_handoff_prompt(*args, **kwargs))


def update_zshrc_env(zshrc_path: Path, r_home: Path, ws_root: Path) -> None:
    if not zshrc_path.exists():
        zshrc_path.write_text("", encoding="utf-8")
    content = zshrc_path.read_text(encoding="utf-8")
    lines_to_add: list[str] = []
    if "REAL_HOME" not in content:
        lines_to_add.append(f'export REAL_HOME="{r_home}"')
    if "WORKSPACE_ROOT" not in content:
        lines_to_add.append(f'export WORKSPACE_ROOT="{ws_root}"')
    kit_root = Path(__file__).resolve().parents[1]
    m_kit = re.search(r'export\s+D3NEXUS_KIT="([^"]*)"', content)
    if m_kit:
        if m_kit.group(1) != str(kit_root):
            content = (
                content[: m_kit.start()]
                + f'export D3NEXUS_KIT="{kit_root}"'
                + content[m_kit.end() :]
            )
    else:
        lines_to_add.append(f'export D3NEXUS_KIT="{kit_root}"')
    if (
        'PATH="$D3NEXUS_KIT/bin:$PATH"' not in content
        and 'export PATH="$D3NEXUS_KIT/bin:$PATH"' not in content
    ):
        lines_to_add.append('export PATH="$D3NEXUS_KIT/bin:$PATH"')
    updated_kit = bool(m_kit and m_kit.group(1) != str(kit_root))
    if lines_to_add or updated_kit:
        prefix = ("\n".join(lines_to_add) + "\n") if lines_to_add else ""
        zshrc_path.write_text(prefix + content, encoding="utf-8")


def update_zshrc_history_and_aliases(zshrc_path: Path) -> None:
    content = zshrc_path.read_text(encoding="utf-8")
    if 'HISTFILE="$REAL_HOME/.zsh_history"' not in content:
        hist_block = (
            "\n# Shared real-time zsh history across accounts\n"
            'export HISTFILE="$REAL_HOME/.zsh_history"\n'
            "export HISTSIZE=50000\n"
            "export SAVEHIST=50000\n"
            "setopt INC_APPEND_HISTORY\n"
            "setopt SHARE_HISTORY\n"
            "setopt HIST_IGNORE_DUPS\n"
        )
        if "source $ZSH/oh-my-zsh.sh" in content:
            parts = content.split("source $ZSH/oh-my-zsh.sh", 1)
            content = parts[0] + "source $ZSH/oh-my-zsh.sh" + hist_block + parts[1]
        else:
            content += hist_block

    if "alias resume=" not in content:
        content += "\nalias resume='python3 $HOME/Projects/ai-agent-tools/scripts/resume_context.py'\n"
    if "alias save-context=" not in content:
        content += "alias save-context='python3 $HOME/Projects/ai-agent-tools/scripts/resume_context.py --complete'\n"
    zshrc_path.write_text(content, encoding="utf-8")


def update_zshrc_sync_items(zshrc_path: Path) -> None:
    content = zshrc_path.read_text(encoding="utf-8")
    m = (
        re.search(r"sync_items=\((.*?)\)", content, re.DOTALL)
        if "ag_run()" in content
        else None
    )
    if not m:
        return
    body = m.group(1)
    tokens = [
        t
        for ln in body.splitlines()
        if not ln.strip().startswith("#")
        for t in ln.split()
    ]
    missing = [
        k for k in ("AllProjects", "Projects", ".zsh_history") if k not in tokens
    ]
    if not missing:
        return
    suffix = (
        f"\n    {' '.join(missing)}\n  " if "\n" in body else f" {' '.join(missing)}"
    )
    new_decl = (
        f"sync_items=({body.rstrip() if chr(10) in body else body.strip()}{suffix})"
    )
    zshrc_path.write_text(
        content[: m.start()] + new_decl + content[m.end() :], encoding="utf-8"
    )


def merge_profile_history(
    prof_hist: Path, main_hist: Path, seen_cmds: set[str]
) -> None:
    if not prof_hist.exists():
        return
    if prof_hist.is_symlink():
        return
    raw_text = prof_hist.read_text(encoding="utf-8", errors="replace")
    prof_lines = [l.strip() for l in raw_text.splitlines() if l.strip()]
    new_lines = [l for l in prof_lines if l not in seen_cmds]
    if new_lines:
        with main_hist.open("a", encoding="utf-8") as f:
            for nl in new_lines:
                f.write(nl + "\n")
                seen_cmds.add(nl)
    prof_hist.unlink()
    prof_hist.symlink_to(main_hist)


def sync_profile_symlinks(prof: Path, main_hist: Path, ws_root: Path) -> None:
    prof_hist = prof / ".zsh_history"
    if not prof_hist.exists() and not prof_hist.is_symlink():
        prof_hist.symlink_to(main_hist)
    for name in ["Projects", "AllProjects"]:
        p_link = prof / name
        if not p_link.exists() and not p_link.is_symlink():
            p_link.symlink_to(ws_root)
        elif p_link.is_symlink() and p_link.resolve() != ws_root.resolve():
            p_link.unlink()
            p_link.symlink_to(ws_root)


def _real_home(real_home: str | Path | None = None) -> Path:
    """Host user's real HOME, derived (never hard-coded); strips /antigravity_homes/<profile> when inside a profile."""
    explicit = str(real_home).strip() if real_home is not None else ""
    home = explicit or os.environ.get("REAL_HOME") or str(Path.home())
    return (
        Path(home.split("/antigravity_homes")[0])
        if "/antigravity_homes" in home
        else Path(home)
    )


def sync_shell_env(
    real_home: Path | None = None,
    workspace_root: Path | None = None,
) -> dict[str, object]:
    r_home = real_home or _real_home()
    ws_root = workspace_root or _real_home() / "AllProjects"
    zshrc_path = r_home / ".zshrc"
    main_hist = r_home / ".zsh_history"

    update_zshrc_env(zshrc_path, r_home, ws_root)
    update_zshrc_history_and_aliases(zshrc_path)
    update_zshrc_sync_items(zshrc_path)

    projects_link = r_home / "Projects"
    if not projects_link.exists() and not projects_link.is_symlink():
        projects_link.symlink_to(ws_root)

    if not main_hist.exists():
        main_hist.write_text("", encoding="utf-8")
    main_text = main_hist.read_text(encoding="utf-8", errors="replace")
    seen_cmds = {l.strip() for l in main_text.splitlines() if l.strip()}

    synced_profiles: list[str] = []
    profiles_dir = r_home / "antigravity_homes"
    if profiles_dir.exists():
        for prof in sorted(profiles_dir.iterdir()):
            if (
                prof.is_dir()
                and not prof.is_symlink()
                and not prof.name.startswith(".")
                and not prof.name.startswith("-")
                and prof.name
                not in {
                    "Library",
                    "System",
                    "Shared",
                    "AllProjects",
                    "Projects",
                    "fvm",
                    "claude",
                    "codex",
                    "kiro",
                }
            ):
                merge_profile_history(prof / ".zsh_history", main_hist, seen_cmds)
                sync_profile_symlinks(prof, main_hist, ws_root)
                synced_profiles.append(prof.name)

    return {
        "real_home": str(r_home),
        "workspace_root": str(ws_root),
        "synced_profiles": synced_profiles,
    }


def _current_head_sha(cwd: Path) -> str:
    """Return full HEAD SHA for `cwd`, or empty string when unavailable."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return ""
    return res.stdout.strip() if res.returncode == 0 else ""


def _parse_task_id_epic_status(tf: Path) -> tuple[str, str, str]:
    """Read `(task_id, epic, status)` from task frontmatter without reading .vi.md."""
    lines = tf.read_text(encoding="utf-8", errors="replace").splitlines()[:25]
    task_id = tf.stem
    epic_val = ""
    status_val = "todo"
    for ln in lines:
        stripped = ln.strip()
        if stripped.startswith("id:"):
            task_id = stripped.split(":", 1)[1].strip().strip('"').strip("'") or task_id
        elif stripped.startswith("epic:"):
            epic_val = stripped.split(":", 1)[1].strip().strip('"').strip("'")
        elif stripped.startswith("status:"):
            status_val = stripped.split(":", 1)[1].strip().strip('"').strip("'").lower()
    return task_id, epic_val, status_val


def _collect_checkpoint_task_lists(
    target_root: Path,
    epic_slug: str,
    existing_hb: dict[str, Any],
) -> tuple[list[str], list[str]]:
    """Collect deduplicated `(tasks_done, tasks_in_flight)` for `epic_slug`."""
    epic_docs = _load_epic_docs()
    norm_epic = _normalize_epic(epic_slug)
    done_list: list[str] = []
    in_flight_list: list[str] = []

    def _scan(task_dir: Path, *, force_done: bool) -> None:
        if not task_dir.is_dir():
            return
        for tf in epic_docs.iter_task_files(task_dir):
            task_id, epic_val, status_val = _parse_task_id_epic_status(tf)
            if (
                norm_epic
                and norm_epic != "general"
                and _normalize_epic(epic_val) != norm_epic
            ):
                continue
            if force_done or status_val == "done":
                done_list.append(task_id)
            elif status_val in ("in-progress", "in_progress", "review"):
                in_flight_list.append(task_id)

    features_dir = target_root / ".devtool" / "features"
    _scan(features_dir, force_done=False)
    _scan(features_dir / "done", force_done=True)

    hb_active = existing_hb.get("active_tasks")
    if isinstance(hb_active, list):
        for t in hb_active:
            if str(t):
                in_flight_list.append(str(t))
    hb_slots = existing_hb.get("slots")
    if isinstance(hb_slots, dict):
        for slot_val in hb_slots.values():
            if not isinstance(slot_val, dict):
                continue
            slot_status = str(slot_val.get("status") or "").lower()
            task_id = str(slot_val.get("task_id") or "")
            if task_id and slot_status in (
                "working",
                "review",
                "in-progress",
                "in_progress",
            ):
                in_flight_list.append(task_id)

    tasks_done = list(dict.fromkeys(done_list))
    done_set = set(tasks_done)
    tasks_in_flight = [t for t in dict.fromkeys(in_flight_list) if t not in done_set]
    return tasks_done, tasks_in_flight


def record_checkpoint_event(
    target_root: Path,
    repo_root: Path,
    current_worktree: Path,
    title_target: Path,
    active_epic: str,
    *,
    event: str,
    next_step: str = "",
    role: str | None = None,
    repo: str | None = None,
    wave: int | None = None,
    real_home: str | None = None,
    sync_title: bool = True,
) -> dict[str, Any]:
    """Build and persist a structured checkpoint block and refresh Next Immediate Step."""
    devtool_dir = resolve_target_devtool_dir(target_root, repo)
    hb_root = devtool_dir.parent
    existing_hb = _state_envelope.read_epic_heartbeat(hb_root, active_epic)
    wave_val = wave if wave is not None else existing_hb.get("active_wave")
    if not (isinstance(wave_val, int) and not isinstance(wave_val, bool)):
        wave_val = None
    tasks_done, tasks_in_flight = _collect_checkpoint_task_lists(
        hb_root, active_epic, existing_hb
    )
    sha_target = (
        current_worktree
        if resolve_primary_repo_root(current_worktree).resolve() == hb_root.resolve()
        else hb_root
    )
    head_sha = _current_head_sha(sha_target)
    persona_name = normalize_role(role) if role else "orchestrator"

    pc = _load_persona_config()
    profile = detect_current_profile(title_target, real_home=real_home) or "default"
    real_home_path = Path(real_home) if real_home else None
    is_low_quota = (
        pc.low_quota_state(repo_root, profile, real_home=real_home_path) is not None
    )
    legacy_warnings = pc.detect_legacy_warnings(repo_root, real_home=real_home_path)

    checkpoint_payload: dict[str, Any] = {
        "event": event,
        "at": _state_envelope._utc_now_iso(),
        "persona": persona_name,
        "head_sha": head_sha,
        "wave": wave_val,
        "tasks_done": tasks_done,
        "tasks_in_flight": tasks_in_flight,
        "next_step": next_step,
        "turns_since_checkpoint": 0,
        "low_quota": is_low_quota,
    }
    if legacy_warnings:
        checkpoint_payload["warning"] = "; ".join(legacy_warnings)
    quota_snap = _cached_quota_snapshot(real_home)
    if quota_snap:
        checkpoint_payload["quota_snapshot"] = quota_snap

    stored = _state_envelope.update_epic_checkpoint(
        hb_root, active_epic, checkpoint_payload
    )

    ex_role, ex_decisions, ex_status, ex_next, ex_prompt = (
        _read_existing_epic_state_fields(devtool_dir, active_epic)
    )
    effective_next = next_step or ex_next or event
    state_role = normalize_role(role) if role else (ex_role or persona_name)
    write_epic_state(
        target_root,
        active_epic,
        decisions=ex_decisions,
        status=ex_status,
        next_step=effective_next,
        prompt=ex_prompt,
        role=state_role,
        repo=repo,
        refresh_heartbeat=False,
        clear_pending=False,
        sync_title=sync_title,
        active_wave=wave_val,
    )
    return stored


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI ArgumentParser for resume_context.py."""
    parser = argparse.ArgumentParser(
        description="Two-Tier Context Harvester & Multi-Epic Memory Tool"
    )
    parser.add_argument(
        "--workspace-root", type=str, help="Workspace root containing repositories"
    )
    parser.add_argument(
        "--real-home", type=str, help="Real home directory for shell environment sync"
    )
    parser.add_argument("--repo", type=str, help="Target repository name")
    parser.add_argument("--epic", type=str, help="Active epic slug")
    parser.add_argument(
        "--role",
        type=str,
        choices=list(ROLE_CHOICES),
        help="Active persona role (assistant maps to architect)",
    )
    parser.add_argument(
        "--tail", type=int, default=15, help="Number of activity log lines to show"
    )
    parser.add_argument(
        "--json", action="store_true", help="Output harvest in JSON format"
    )
    output_mode = parser.add_mutually_exclusive_group()
    output_mode.add_argument(
        "--compact",
        action="store_true",
        help="Emit epic-scoped compact context bounded to <= 4096 UTF-8 bytes (default)",
    )
    output_mode.add_argument(
        "--full",
        action="store_true",
        help="Print the complete multi-section harvest instead of the compact summary",
    )

    parser.add_argument(
        "--state", action="store_true", help="Record active epic state snapshot"
    )
    parser.add_argument(
        "--decisions", type=str, default="", help="Decisions text for --state"
    )
    parser.add_argument(
        "--status", type=str, default="", help="Status text for --state"
    )
    parser.add_argument(
        "--next", type=str, default="", help="Next immediate step for --state"
    )
    parser.add_argument(
        "--prompt", type=str, default="", help="Custom prompt or notes for --state"
    )
    parser.add_argument(
        "--keep-pending",
        action="store_true",
        help="Retain active pending decisions when recording --state",
    )

    parser.add_argument(
        "--log", action="store_true", help="Record programmer activity entry"
    )
    parser.add_argument(
        "--task",
        type=str,
        default="general",
        help="Task ID for --log or --emit-prompt brief",
    )
    parser.add_argument(
        "--request", type=str, default="", help="Request summary for --log"
    )
    parser.add_argument("--action", type=str, default="", help="Action taken for --log")
    parser.add_argument(
        "--note", type=str, default="None", help="Deviations or notes for --log"
    )

    parser.add_argument(
        "--complete", nargs="+", help="Complete feature: <slug> <summary>"
    )
    parser.add_argument(
        "--complete-standalone",
        nargs="+",
        help="Complete standalone superpowers plan/spec and append PROJECT_LEDGER milestone: <slug> <summary>",
    )
    parser.add_argument(
        "--close-obs",
        type=str,
        default=None,
        help="Comma-separated observation IDs to mark actioned and archive (e.g. 35,36,2080)",
    )
    parser.add_argument(
        "--obs-resolution",
        type=str,
        default=None,
        help="Explicit resolution text for --close-obs (defaults to --complete summary)",
    )
    parser.add_argument(
        "--checkpoint",
        type=str,
        choices=list(CHECKPOINT_EVENTS),
        help="Record a structured lifecycle checkpoint event",
    )
    parser.add_argument(
        "--complete-checkpoint",
        action="store_true",
        help=argparse.SUPPRESS,
    )

    parser.add_argument(
        "--emit-prompt",
        type=str,
        choices=[
            "principal-review",
            "implement",
            "cross-review",
            "finish",
            "assistant",
            "brief",
        ],
        help="Emit handoff prompt",
    )
    parser.add_argument(
        "--brief-role",
        type=str,
        choices=list(_BRIEF_ROLE_CONTRACTS.keys()),
        help="Subagent role for --emit-prompt brief",
    )
    parser.add_argument(
        "--review-pass",
        type=int,
        choices=[1, 2],
        default=1,
        help="Task-reviewer pass number (1: comprehensive audit, 2: delta-only verification)",
    )
    parser.add_argument(
        "--pass1-tree-sha",
        type=str,
        default=None,
        help="Pre-fix Pass 1 tree SHA for Pass 2 task-reviewer delta-only brief",
    )
    parser.add_argument(
        "--blockers-file",
        type=str,
        default=None,
        help="JSON file of Pass 1 blockers for Pass 2 task-reviewer delta-only brief",
    )
    parser.add_argument(
        "--epic-dir", type=str, help="Epic directory name for --emit-prompt"
    )

    parser.add_argument(
        "--sync-zshrc",
        action="store_true",
        help="Synchronize shell environment and history",
    )
    parser.add_argument(
        "--sync-title",
        action="store_true",
        help="Synchronize window.title and bar colors in .vscode/settings.json",
    )
    parser.add_argument(
        "--no-sync-title",
        action="store_true",
        help="Suppress .vscode/settings.json window.title synchronization (overrides --sync-title and implicit syncs)",
    )
    parser.add_argument(
        "--stage",
        type=str,
        default="",
        help="Stage or task override string for window title",
    )
    parser.add_argument(
        "--profile",
        type=str,
        default="",
        help="Profile / account ID override for window title (e.g. duvthinh403, danhdue)",
    )
    parser.add_argument(
        "--all-repos",
        action="store_true",
        help="Synchronize window.title and bar colors across all known repositories",
    )

    parser.add_argument(
        "--gate",
        type=int,
        choices=[1, 2, 3, 4, 5],
        help="Record gate approval (1..5)",
    )
    parser.add_argument(
        "--approved",
        type=str,
        default="",
        help="Approved scope description for --gate",
    )
    parser.add_argument(
        "--deviations",
        type=str,
        default="",
        help="Approved deviations or Spec Errata IDs for --gate",
    )
    parser.add_argument(
        "--by",
        type=str,
        default="developer",
        help="Approver identity for --gate",
    )
    parser.add_argument(
        "--check-gate",
        type=int,
        choices=[1, 2, 3, 4, 5],
        help="Check if gate (1..5) is approved for --epic",
    )
    parser.add_argument(
        "--revoke-gate",
        type=int,
        choices=[1, 2, 3, 4, 5],
        default=None,
        help="Withdraw a recorded gate approval (1..5) in GATE_LEDGER.md and gate_ledger.jsonl",
    )
    parser.add_argument(
        "--reason",
        type=str,
        default="",
        help="Withdrawal reason recorded for --revoke-gate",
    )
    parser.add_argument(
        "--confirm-text",
        type=str,
        default=None,
        help="Verbatim user confirmation reply checked against bare ambiguous replies on --gate 1",
    )
    parser.add_argument(
        "--detect-profile",
        action="store_true",
        help="Resolve and print the active profile identifier",
    )
    parser.add_argument(
        "--pending-decision",
        type=str,
        default=None,
        help="Record a pending Choice A human decision for --epic",
    )
    parser.add_argument(
        "--decision-kind",
        type=str,
        default="approval",
        help="Decision kind metadata for --pending-decision",
    )
    parser.add_argument(
        "--decision-id",
        type=str,
        default=None,
        help="Explicit decision identifier for --pending-decision or --clear-decision",
    )
    parser.add_argument(
        "--clear-decision",
        action="store_true",
        help="Clear pending Choice A decision for --epic (and optional --decision-id)",
    )
    parser.add_argument(
        "--wave",
        type=int,
        default=None,
        help="Active execution wave number for per-epic heartbeat updates",
    )
    return parser


def parse_args(
    argv: list[str] | None = None,
    parser: argparse.ArgumentParser | None = None,
) -> argparse.Namespace:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    normalized_args: list[str] = []
    has_complete = "--complete" in raw_args
    i = 0
    while i < len(raw_args):
        if (
            raw_args[i] == "--complete"
            and i + 1 < len(raw_args)
            and raw_args[i + 1] == "--checkpoint"
        ):
            normalized_args.extend(["--complete-checkpoint", "--complete"])
            i += 2
        elif (
            has_complete
            and raw_args[i] == "--checkpoint"
            and (i + 1 >= len(raw_args) or raw_args[i + 1] not in CHECKPOINT_EVENTS)
        ):
            normalized_args.append("--complete-checkpoint")
            i += 1
        else:
            normalized_args.append(raw_args[i])
            i += 1

    active_parser = parser or build_parser()
    return active_parser.parse_args(normalized_args)


def main() -> None:
    parser = build_parser()
    args = parse_args(parser=parser)
    workspace = resolve_workspace_root(args.workspace_root)
    primary_repo = resolve_primary_repo_root()
    current_worktree = resolve_current_worktree_root()
    active_repo = args.repo or (
        primary_repo.name if primary_repo != workspace else "workspace"
    )

    is_repo = (primary_repo / ".git").exists() or (primary_repo / ".devtool").exists()
    if args.workspace_root:
        target_root = resolve_workspace_root(args.workspace_root)
    elif args.repo:
        primary_parent = primary_repo.parent
        repo_candidate = primary_parent / args.repo
        if repo_candidate.exists():
            target_root = repo_candidate
        elif (workspace / args.repo).exists():
            target_root = workspace / args.repo
        else:
            target_root = primary_repo if is_repo else workspace
    elif is_repo:
        target_root = primary_repo
    else:
        target_root = workspace

    title_target = (
        resolve_workspace_root(args.workspace_root)
        if args.workspace_root
        else (target_root if args.repo else current_worktree)
    )
    ws_arg = Path(args.workspace_root).resolve() if args.workspace_root else None
    if args.repo:
        if ws_arg is not None and (ws_arg / args.repo).exists():
            repo_root = ws_arg / args.repo
        elif (primary_repo.parent / args.repo).exists():
            repo_root = primary_repo.parent / args.repo
        elif (workspace / args.repo).exists():
            repo_root = workspace / args.repo
        elif primary_repo.name == args.repo:
            repo_root = primary_repo
        else:
            repo_root = target_root
    elif ws_arg is not None:
        if (ws_arg / ".git").exists() or (ws_arg / ".devtool").exists():
            repo_root = ws_arg
        elif (current_worktree / ".git").exists() and current_worktree.parent == ws_arg:
            repo_root = current_worktree
        else:
            repo_root = ws_arg
    else:
        repo_root = target_root

    active_epic = args.epic or resolve_current_epic_slug(
        repo_root if args.repo else title_target
    )

    if args.detect_profile:
        print(detect_current_profile(title_target, real_home=args.real_home))
        return

    state_writing = bool(
        args.state
        or args.gate is not None
        or args.revoke_gate is not None
        or args.checkpoint
        or args.pending_decision is not None
        or args.clear_decision
    )
    if args.role:
        with contextlib.redirect_stdout(sys.stderr if state_writing else sys.stdout):
            print_role_banner(args.role)

    if args.emit_prompt:
        if args.emit_prompt == "brief" and not args.brief_role:
            parser.error("--brief-role is required when --emit-prompt brief is used")
        brief_task_id = (
            args.task.strip()
            if isinstance(args.task, str)
            and args.task.strip()
            and args.task.strip() != "general"
            else None
        )
        try:
            emit_handoff_prompt(
                args.emit_prompt,
                active_epic,
                args.epic_dir,
                args.prompt,
                root=repo_root,
                brief_role=args.brief_role,
                real_home=Path(args.real_home) if args.real_home else None,
                review_pass=args.review_pass,
                pass1_tree_sha=args.pass1_tree_sha,
                blockers_file=args.blockers_file,
                task_id=brief_task_id,
            )
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            sys.exit(2)
        return

    if args.sync_zshrc:
        r_home = Path(args.real_home) if args.real_home else None
        ws_root = Path(args.workspace_root) if args.workspace_root else None
        res = sync_shell_env(real_home=r_home, workspace_root=ws_root)
        print(f"Shell environment synchronized: {res}")
        return

    effective_sync_title = _should_sync_title(cli_no_sync=bool(args.no_sync_title))

    if args.sync_title:
        if not effective_sync_title:
            print(
                "Window title synchronization skipped (--no-sync-title or D3NEXUS_NO_SYNC_TITLE active)"
            )
            return
        if getattr(args, "all_repos", False):
            base_dir = (
                target_root.parent
                if (target_root.parent / "ai-agent-tools").exists()
                else _real_home() / "AllProjects"
            )
            for rname in REPOS:
                rpath = base_dir / rname
                if rpath.exists():
                    sync_window_title(
                        rpath,
                        epic_slug=active_epic,
                        stage_override=args.stage,
                        profile_override=args.profile or None,
                    )
                    print(
                        f"Window title and workspace bar colors synchronized for {rpath.name}"
                    )
            return
        sync_window_title(
            title_target,
            epic_slug=active_epic,
            stage_override=args.stage,
            profile_override=args.profile or None,
        )
        print(
            f"Window title and workspace bar colors synchronized for {title_target.name}"
        )
        return

    complete_tokens = args.complete or args.complete_standalone
    if complete_tokens:
        slug = complete_tokens[0]
        summary = (
            " ".join(complete_tokens[1:])
            if len(complete_tokens) > 1
            else "Completed feature and verified contracts."
        )
        is_checkpoint = bool(args.complete_checkpoint or args.checkpoint)
        wt_for_complete: Path | None = None
        if args.repo is None:
            cand_wt = (
                Path(args.workspace_root).resolve()
                if args.workspace_root is not None
                else current_worktree
            )
            if _is_linked_non_slot_worktree(
                cand_wt, resolve_primary_repo_root(cand_wt)
            ):
                wt_for_complete = cand_wt
        if args.close_obs and not is_checkpoint:
            obs_mod = _load_observation_log_tools()
            obs_log_dir = obs_mod.resolve_log_dir(
                cwd=target_root, allow_pinned_fallback=True
            )
            try:
                archived_obs = obs_mod.close_observations(
                    [args.close_obs],
                    resolution=(args.obs_resolution or summary),
                    log_dir=obs_log_dir,
                )
            except (FileNotFoundError, RuntimeError, ValueError) as exc:
                print(f"error: {exc}", file=sys.stderr)
                sys.exit(2)
            complete_feature_and_rotate(
                target_root,
                slug,
                summary,
                repo=args.repo,
                checkpoint=False,
                worktree_root=wt_for_complete,
                sync_title=effective_sync_title,
            )
            for arch_path in archived_obs:
                print(f"✅ Archived observation: {arch_path.name}")
            return
        complete_feature_and_rotate(
            target_root,
            slug,
            summary,
            repo=args.repo,
            checkpoint=is_checkpoint,
            worktree_root=wt_for_complete,
            sync_title=effective_sync_title,
        )
        return

    if args.close_obs:
        res_text = (args.obs_resolution or args.prompt or "").strip()
        if not res_text:
            parser.error(
                "--obs-resolution is required when --close-obs is used without --complete"
            )
        obs_mod = _load_observation_log_tools()
        obs_log_dir = obs_mod.resolve_log_dir(
            cwd=target_root, allow_pinned_fallback=True
        )
        try:
            archived_obs = obs_mod.close_observations(
                [args.close_obs],
                resolution=res_text,
                log_dir=obs_log_dir,
            )
        except (FileNotFoundError, RuntimeError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            sys.exit(2)
        for arch_path in archived_obs:
            print(f"✅ Archived observation: {arch_path.name}")
        return

    if args.checkpoint:
        record_checkpoint_event(
            target_root,
            repo_root,
            current_worktree,
            title_target,
            active_epic,
            event=args.checkpoint,
            next_step=args.next,
            role=args.role,
            repo=args.repo,
            wave=args.wave,
            real_home=args.real_home,
            sync_title=effective_sync_title,
        )
        print(f"Recorded checkpoint '{args.checkpoint}' for epic '{active_epic}'")
        return

    if args.clear_decision:
        _state_envelope.clear_pending_decision(
            target_root,
            active_epic,
            decision_id=(args.decision_id.strip() if args.decision_id else None),
        )
        _state_envelope.update_epic_heartbeat(
            target_root,
            active_epic,
            stage=args.status.strip() or "In progress: Resumed AUTO MODE",
            sub_step="resumed",
            last_event=args.next.strip() or "Human confirmed — resumed AUTO MODE",
        )
        print(f"Cleared pending decision for epic '{active_epic}'")
        return

    if args.pending_decision is not None:
        reason_text = args.pending_decision.strip()
        if not reason_text:
            print(
                "error: --pending-decision must be non-empty",
                file=sys.stderr,
            )
            sys.exit(2)
        _state_envelope.record_pending_decision(
            target_root,
            active_epic,
            reason_text,
            kind=(args.decision_kind.strip() or "approval"),
            decision_id=(args.decision_id.strip() if args.decision_id else None),
            stage=args.status.strip() or args.stage.strip(),
            worktree=current_worktree,
        )
        if args.wave is not None:
            _state_envelope.update_epic_heartbeat(
                target_root,
                active_epic,
                active_wave=args.wave,
                last_event=f"Pending decision recorded: {reason_text}",
            )
        print(f"Recorded pending decision for epic '{active_epic}'")
        return

    if args.state:
        cleared = write_epic_state(
            target_root,
            active_epic,
            decisions=args.decisions,
            status=args.status,
            next_step=args.next,
            prompt=args.prompt,
            role=normalize_role(args.role) if args.role else "programmer",
            repo=args.repo,
            clear_pending=not args.keep_pending,
            sync_title=effective_sync_title,
            active_wave=args.wave,
        )
        if cleared:
            print(
                f"Recorded state for epic '{active_epic}' (cleared pending decision; pass --keep-pending to retain)"
            )
        else:
            print(f"Recorded state for epic '{active_epic}'")
        return

    if args.wave is not None:
        _state_envelope.update_epic_heartbeat(
            target_root,
            active_epic,
            active_wave=args.wave,
            last_event=f"Active wave set to {args.wave}",
        )
        print(f"Updated active wave to {args.wave} for epic '{active_epic}'")
        return

    if args.log:
        append_activity_log(
            target_root,
            active_epic,
            active_repo,
            args.task,
            args.request,
            args.action,
            note=args.note,
        )
        return

    if args.revoke_gate is not None:
        wt_for_revoke = (
            current_worktree
            if (args.workspace_root is None and args.repo is None)
            else None
        )
        rev_rec = revoke_gate_approval(
            target_root,
            active_epic,
            args.revoke_gate,
            args.reason.strip() or args.deviations.strip(),
            by=args.by.strip() or "developer",
            repo=args.repo,
            worktree_root=wt_for_revoke,
        )
        print(
            f"Revoked Gate {args.revoke_gate} approval for epic '{active_epic}' at {rev_rec.get('commit')}"
        )
        return

    if args.gate is not None:
        if not args.approved.strip():
            print(
                "error: --approved must be non-empty when recording --gate",
                file=sys.stderr,
            )
            sys.exit(2)
        wt_for_gate = (
            current_worktree
            if (args.workspace_root is None and args.repo is None)
            else None
        )
        by_value = args.by.strip() or "developer"
        full_auto_validated = False
        if by_value.lower() == "full-auto":
            gate_root = resolve_target_devtool_dir(target_root, args.repo).parent
            ok_fa, err_fa = validate_full_auto_gate_approval(
                gate_root,
                active_epic,
                args.gate,
                args.approved.strip(),
                by_value,
                worktree_root=wt_for_gate,
            )
            if not ok_fa:
                print(f"error: {err_fa}", file=sys.stderr)
                sys.exit(2)
            full_auto_validated = True
        if args.gate == 1:
            ok_g1, err_g1 = validate_gate1_confirmation(
                args.confirm_text, args.approved.strip()
            )
            if not ok_g1:
                print(f"error: {err_g1}", file=sys.stderr)
                sys.exit(2)
        rec = record_gate_approval(
            target_root,
            active_epic,
            args.gate,
            args.approved.strip(),
            deviations=args.deviations.strip(),
            by=by_value,
            repo=args.repo,
            worktree_root=wt_for_gate,
            _full_auto_validated=full_auto_validated,
            real_home=args.real_home,
        )
        print(
            f"Recorded Gate {args.gate} approval for epic '{active_epic}' at {rec.get('commit')}"
        )
        return

    if args.check_gate is not None:
        wt_for_check = (
            current_worktree
            if (args.workspace_root is None and args.repo is None)
            else None
        )
        chk_rec = check_gate_approval(
            target_root,
            active_epic,
            args.check_gate,
            repo=args.repo,
            worktree_root=wt_for_check,
        )
        if chk_rec is not None:
            print(json.dumps(chk_rec))
            sys.exit(0)
        else:
            print(
                f"Gate {args.check_gate} is not yet recorded for epic '{active_epic}'",
                file=sys.stderr,
            )
            sys.exit(1)

    # Default: compact summary; --full (or --json) runs the complete harvest
    if args.compact or not (args.full or args.json):
        if not args.json:
            # Same side effects, in the same order, as the previous default harvest.
            migrate_harvest_storage(target_root)
            if effective_sync_title:
                sync_window_title(
                    title_target,
                    epic_slug=active_epic,
                    stage_override=args.stage or None,
                    profile_override=args.profile or None,
                )
        wt_for_compact: Path | None = None
        if (args.workspace_root is None and args.repo is None) or (
            resolve_primary_repo_root(current_worktree).resolve() == repo_root.resolve()
        ):
            wt_for_compact = current_worktree
        scoped_epic = args.epic or (active_epic if active_epic != "general" else None)
        if args.json:
            print(
                build_compact_json(
                    repo_root,
                    workspace_base=workspace,
                    worktree_root=wt_for_compact,
                    epic_slug=scoped_epic,
                    tail_lines=args.tail,
                )
            )
        else:
            compact_out = build_compact_context(
                repo_root,
                workspace_base=workspace,
                worktree_root=wt_for_compact,
                epic_slug=scoped_epic,
                tail_lines=args.tail,
            )
            if len(compact_out.encode("utf-8")) >= COMPACT_MAX_BYTES:
                compact_out = _truncate_utf8(compact_out, COMPACT_MAX_BYTES - 1)
            print(compact_out)
        return

    scan_root = target_root
    if args.json:
        harvest_json(scan_root, tail_lines=args.tail, epic_filter=args.epic)
        return

    scan_project_ledger(scan_root)
    scan_assistant_state(scan_root)
    approvals = scan_gate_ledger(scan_root, epic_slug=active_epic)
    if approvals:
        print_section("1.5. GATE APPROVALS (.devtool/GATE_LEDGER.md)")
        for a in approvals:
            ep = a.get("epic")
            g = a.get("gate")
            ap = a.get("approved")
            dev = a.get("deviations")
            dev_str = f" [deviations: {dev}]" if dev else ""
            print(f"  - Gate {g} ({ep}): {ap}{dev_str} (at {a.get('commit')})")
    scan_epic_checkpoints(scan_root)
    scan_activity_stream(scan_root, tail_lines=args.tail)
    scan_git_status(scan_root)
    scan_open_rfcs(scan_root)
    scan_active_tasks(scan_root, epic_filter=args.epic)
    if effective_sync_title:
        sync_window_title(
            title_target,
            epic_slug=active_epic,
            stage_override=args.stage or None,
            profile_override=args.profile or None,
        )


if __name__ == "__main__":
    main()
