#!/usr/bin/env python3
"""Autonomous Lifecycle Runner: Headless state machine orchestrator for multi-actor development lifecycles."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, Sequence
import contextlib
import copy
import fcntl
import fnmatch
import importlib.util
import inspect
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys

_REAL_SUBPROCESS_POPEN = subprocess.Popen
_REAL_SUBPROCESS_RUN = subprocess.run
# Start of the line resume_context writes when an agy review brief will get its delta at dispatch.
_REVIEW_DELTA_MARK = "REVIEW DELTA (epic `"
import tempfile
import threading
import time
from concurrent.futures import (
    FIRST_COMPLETED,
    Future,
    ThreadPoolExecutor,
    wait as wait_futures,
)
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any


KIT_ROOT = Path(__file__).resolve().parents[4]
for _kit_script_dir in (
    str(KIT_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"),
    str(KIT_ROOT / "scripts"),
):
    if _kit_script_dir not in sys.path:
        sys.path.insert(0, _kit_script_dir)

import project_charter  # noqa: E402
from _task_review_policy import HIGH_RISK_LABELS, needs_task_review  # noqa: E402
from agy_dispatch import inject_worktree_kit_env  # noqa: E402

REVIEW_MIN_IDLE_TIMEOUT_SECONDS: float = 1800.0
# Longest wait for output still buffered after a dispatch's process tree was torn down.
TEARDOWN_DRAIN_SECONDS: float = 2.0
DEFAULT_PROGRAMMER_MODEL = "gemini-4-hydrogen-xhigh"
DEFAULT_PROGRAMMER_EFFORT = "xhigh"
LEGACY_PROGRAMMER_MODELS = frozenset({"gemini-3.8-flash", "gemini-3.8-flash-high"})
EXTRA_EFFORT_ALIASES = frozenset({"extra", "extra-high", "extra_high", "xhigh"})
HALT_CRITERIA: tuple[str, ...] = (
    "CRITICAL_CONFLICT",
    "Debatable",
    "SHARED_CONTRACT_CONFLICT",
    "FIX_LOOP",
    "MAX_ROUNDS_CRITICAL_REMAINING",
    "MAX_ROUNDS_BLOCKERS_REMAINING",
    "REVIEW_OPPOSE_CRITICAL",
)
HARD_HALT_SAFETY_FLOOR_CODES: frozenset[str] = frozenset(
    {
        "TIER1_CRITICAL_CONFLICT",
        "PIVOT_EXHAUSTED_FIX_LOOP",
        "TTL_EXPIRED",
        "INFRA_QUOTA_OR_MODEL_STOP",
        "CYCLIC_OR_BROKEN_DAG",
        "DESIGN_CRITIC_OPPOSE",
        "REVIEW_OPPOSE_CRITICAL",
    }
)
_HIGH_RISK_LABELS: frozenset[str] = HIGH_RISK_LABELS
_SYSTEM_LEVEL2_HEADING_RE = re.compile(r"^##\s+Superseded\s+Rounds(?:\b|$)")
_LEVEL2_HEADING_RE = re.compile(r"^##\s+\S")
_ACTIVE_ROUND_HEADING_RE = re.compile(r"^##\s*Round\s+(\d+)\b")
_SUPERSEDED_REV_HEADING_RE = re.compile(r"^### Revision (\d+) — Round \d+$")
_ROUND_SHA_META_RE = re.compile(
    r"^-\s+\*\*SHA\*\*:\s*`?([0-9a-fA-F]{7,40})`?", re.IGNORECASE
)
_FENCE_OPEN_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})(.*)$")


def _advance_markdown_fence(
    raw_line: str, fence: tuple[str, int] | None
) -> tuple[tuple[str, int] | None, bool]:
    """Track CommonMark backtick/tilde code fences; return `(next_fence, is_fence_or_inside)`."""
    if fence is not None:
        ch, length = fence
        if re.match(rf"^[ ]{{0,3}}{re.escape(ch)}{{{length},}}[ \t]*$", raw_line):
            return None, True
        return fence, True
    match = _FENCE_OPEN_RE.match(raw_line)
    if match:
        marker, rest = match.group(1), match.group(2)
        if marker[0] != "`" or "`" not in rest:
            return (marker[0], len(marker)), True
    return None, False


def _strip_markdown_fences(text: str) -> str:
    """Return text with all CommonMark fenced code block lines removed."""
    out: list[str] = []
    fence: tuple[str, int] | None = None
    for line in text.splitlines():
        fence, inside = _advance_markdown_fence(line, fence)
        if not inside:
            out.append(line)
    return "\n".join(out)


def _capture_active_round_identity(
    review_file: Path, round_num: int
) -> tuple[int, str | None]:
    """Capture `(superseded_revision_count, round_sha)` for active `## Round <round_num>`.

    `superseded_revision_count` is the max `K` across unfenced `### Revision K — Round M`
    headings under `## Superseded Rounds` (0 if none). `round_sha` is the lowercase
    `- **SHA**:` metadata value of active `## Round <round_num>` (or None if absent).
    """
    if not review_file.is_file():
        return 0, None
    content = review_file.read_text(encoding="utf-8")
    fence: tuple[str, int] | None = None
    in_superseded = False
    in_target_header = False
    max_rev = 0
    round_sha: str | None = None
    for line in content.splitlines():
        fence, inside_fence = _advance_markdown_fence(line, fence)
        if inside_fence:
            continue
        stripped = line.strip()
        if heading := _ACTIVE_ROUND_HEADING_RE.match(stripped):
            in_superseded = False
            in_target_header = int(heading.group(1)) == round_num
            continue
        if _SYSTEM_LEVEL2_HEADING_RE.match(stripped):
            in_superseded = True
            in_target_header = False
            continue
        if in_superseded:
            if rev_m := _SUPERSEDED_REV_HEADING_RE.match(stripped):
                max_rev = max(max_rev, int(rev_m.group(1)))
            continue
        if in_target_header:
            if stripped.startswith(("Raw output:", "## ", "### ", "|")):
                in_target_header = False
                continue
            if round_sha is None and (sha_m := _ROUND_SHA_META_RE.match(stripped)):
                round_sha = sha_m.group(1).strip().lower()
    return max_rev, round_sha


def _active_round_identity_matches(
    review_file: Path,
    round_num: int,
    expected_revision: int | None,
    expected_round_sha: str | None,
) -> tuple[bool, str]:
    """Validate that live `review_file` still matches captured `(expected_revision, expected_round_sha)`."""
    if expected_revision is None and not expected_round_sha:
        return True, ""
    curr_rev, curr_sha = _capture_active_round_identity(review_file, round_num)
    if expected_revision is not None and curr_rev != expected_revision:
        return (
            False,
            f"superseded revision changed ({expected_revision} -> {curr_rev})",
        )
    if expected_round_sha:
        exp_low = expected_round_sha.strip().lower()
        if not curr_sha:
            return (
                False,
                f"active Round {round_num} SHA missing (expected {exp_low[:12]})",
            )
        if not (curr_sha.startswith(exp_low) or exp_low.startswith(curr_sha)):
            return (
                False,
                f"active Round {round_num} SHA changed ({exp_low[:12]} -> {curr_sha[:12]})",
            )
    return True, ""


def _call_with_round_identity(
    fn: Any,
    *args: Any,
    expected_revision: int | None = None,
    expected_round_sha: str | None = None,
    **kwargs: Any,
) -> Any:
    """Call a decision writer, forwarding revision-identity kwargs when accepted."""
    target = fn.side_effect if callable(getattr(fn, "side_effect", None)) else fn
    params: Mapping[str, inspect.Parameter]
    try:
        params = inspect.signature(target).parameters
        has_var_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
    except (TypeError, ValueError):
        params = {}
        has_var_kw = True
    call_kw = dict(kwargs)
    if expected_revision is not None and (has_var_kw or "expected_revision" in params):
        call_kw["expected_revision"] = expected_revision
    if expected_round_sha is not None and (
        has_var_kw or "expected_round_sha" in params
    ):
        call_kw["expected_round_sha"] = expected_round_sha
    return fn(*args, **call_kw)


def _load_external_review_module() -> Any:
    ext_scripts = str(
        KIT_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
    )
    if ext_scripts not in sys.path:
        sys.path.insert(0, ext_scripts)
    import run_external_review  # type: ignore[import-not-found]

    return run_external_review


def _effective_review_idle_timeout(idle_timeout: float | None) -> float:
    """Return 1800s when omitted (None), 0 when disabled (<=0), else max(value, 1800s)."""
    if idle_timeout is None:
        return REVIEW_MIN_IDLE_TIMEOUT_SECONDS
    if idle_timeout <= 0:
        return 0
    return max(float(idle_timeout), REVIEW_MIN_IDLE_TIMEOUT_SECONDS)


def _kit_subprocess_env(sync_script: Path | None = None) -> dict[str, str] | None:
    """Scope PYTHONPATH for child kit scripts without leaking kit scripts into non-kit repos."""
    existing_pp = os.environ.get("PYTHONPATH")
    if not existing_pp:
        return None
    local_scripts: Path | None
    if sync_script is not None:
        resolved_sync = sync_script.resolve()
        local_scripts = (
            resolved_sync.parents[4] / "scripts"
            if len(resolved_sync.parents) > 4
            else None
        )
    else:
        local_scripts = KIT_ROOT / "scripts"

    if local_scripts is not None and (local_scripts / "resume_context.py").is_file():
        target = str(local_scripts)
        parts = [p for p in existing_pp.split(os.pathsep) if p and p != target]
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join([target, *parts])
        return env

    raw_parts = [p for p in existing_pp.split(os.pathsep) if p]
    kept_parts = [
        part
        for part in raw_parts
        if not (
            (Path(part) / "resume_context.py").is_file()
            or (Path(part) / "_state_envelope.py").is_file()
        )
    ]
    if len(kept_parts) == len(raw_parts):
        return None
    env = dict(os.environ)
    if kept_parts:
        env["PYTHONPATH"] = os.pathsep.join(kept_parts)
    else:
        env.pop("PYTHONPATH", None)
    return env


BACK_PRESSURE_RECOVERY = (
    "To continue: finish an epic of the queue, or run "
    '"d3nexus back-pressure --epic <slug> --release --confirm-text <words>"; '
    "then re-arm Full Auto Mode if it was armed and run the runner again."
)
BACK_PRESSURE_ERROR_RECOVERY = (
    "To continue: repair the charter or the gate ledger named above; "
    "then re-arm Full Auto Mode if it was armed and run the runner again."
)
_GATE_LEDGER_SYNC_FAILED_REASON = (
    "Gate 4 passed but could not be recorded in the gate ledger; "
    "record it with resume_context.py --gate 4 and run the runner again."
)
_MODULE_LOAD_LOCK = threading.Lock()


def _load_kit_module(name: str, rel_path: str) -> Any:
    """Load a sibling kit Python module by path, reusing sys.modules when present."""
    with _MODULE_LOAD_LOCK:
        existing = sys.modules.get(name)
        if existing is not None:
            return existing
        target = KIT_ROOT / rel_path
        if not target.is_file():
            raise RuntimeError(f"Required kit module not found: {target}")
        spec = importlib.util.spec_from_file_location(name, str(target))
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Failed to create module spec for {target}")
        mod = importlib.util.module_from_spec(spec)
        parent_str = str(target.parent)
        inserted = False
        if parent_str not in sys.path:
            sys.path.insert(0, parent_str)
            inserted = True
        try:
            sys.modules[name] = mod
            spec.loader.exec_module(mod)
        except Exception:
            sys.modules.pop(name, None)
            raise
        finally:
            if inserted:
                with contextlib.suppress(ValueError):
                    sys.path.remove(parent_str)
        return mod


def _persona_config() -> Any:
    return _load_kit_module("persona_config", "scripts/persona_config.py")


def _dev_config() -> Any:
    return _load_kit_module("dev_config", "scripts/dev_config.py")


def _back_pressure() -> Any:
    return _load_kit_module("back_pressure", "scripts/back_pressure.py")


def _agy_dispatch() -> Any:
    return _load_kit_module("agy_dispatch", "scripts/agy_dispatch.py")


def _agy_pool() -> Any:
    return _load_kit_module("agy_profile_pool", "scripts/agy_profile_pool.py")


def _state_envelope() -> Any:
    return _load_kit_module("_state_envelope", "scripts/_state_envelope.py")


def _dispatch_answer() -> Any:
    return _load_kit_module("_dispatch_answer", "scripts/_dispatch_answer.py")


def _resume_context() -> Any:
    return _load_kit_module("resume_context", "scripts/resume_context.py")


def _epic_docs() -> Any:
    return _load_kit_module(
        "_epic_docs", "skills/dev-implementation/resources/scripts/_epic_docs.py"
    )


def _manage_worker_pool() -> Any:
    return _load_kit_module(
        "manage_worker_pool",
        "skills/dev-implementation/resources/scripts/manage_worker_pool.py",
    )


def _verify_polyglot_registry() -> Any:
    return _load_kit_module(
        "verify_polyglot_registry",
        "skills/quality_check/resources/scripts/verify_polyglot_registry.py",
    )


def _base_gate() -> Any:
    return _load_kit_module(
        "base_gate", "skills/quality_check/resources/scripts/base_gate.py"
    )


def _worktree_storage() -> Any:
    return _load_kit_module("_worktree_storage", "scripts/_worktree_storage.py")


def _process_safety() -> Any:
    return _load_kit_module("_process_safety", "scripts/_process_safety.py")


def _worker_records() -> Any:
    return _load_kit_module("_worker_records", "scripts/_worker_records.py")


def _wave_disk() -> Any:
    return _load_kit_module(
        "wave_disk", "skills/dev-implementation/resources/scripts/wave_disk.py"
    )


def _accepts_keyword(func: Any, name: str) -> bool:
    """True when `func` takes the keyword `name`, by name or through `**kwargs`; a stand-in that cannot be inspected does not."""
    try:
        params = inspect.signature(func).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        p.name == name or p.kind == inspect.Parameter.VAR_KEYWORD for p in params
    )


def _load_full_auto_module() -> Any:
    return _load_kit_module("full_auto_mode", "scripts/full_auto_mode.py")


def _sync_task_status() -> Any:
    return _load_kit_module(
        "sync_task_status",
        "skills/dev-implementation/resources/scripts/sync_task_status.py",
    )


def _task_contract() -> Any:
    return _load_kit_module(
        "task_contract",
        "skills/dev-implementation/resources/scripts/task_contract.py",
    )


def _bookkeeping_paths() -> Any:
    return _load_kit_module("_bookkeeping_paths", "scripts/_bookkeeping_paths.py")


def _critic_review() -> Any:
    return _load_kit_module(
        "critic_review",
        "skills/dev-implementation/resources/scripts/critic_review.py",
    )


def _critic_gate5_block(root: Path, epic_dir: str, base: str) -> list[str]:
    """The Gate 5 Red-Team Review block; when git cannot answer, the lines of a missing review."""
    critic = _critic_review()
    try:
        return list(critic.render_gate5_block(root, epic_dir, base))
    except (OSError, RuntimeError) as exc:
        return [
            "**Red-Team Review**",
            f"- Code review: unavailable — {' '.join(str(exc).split())}",
            f"- {critic.REVIEW_REASON_SENTENCES['review-missing']}",
        ]


def _load_bearing_gate5_lines(root: Path) -> list[str] | None:
    """Load-bearing path lines from a current `epic_audit.json` under `root`, or None if absent/stale."""
    try:
        data = json.loads(
            (root / "build" / "quality" / "epic_audit.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    try:
        tree = _verify_polyglot_registry().compute_code_tree_fingerprint(root)
    except (OSError, RuntimeError):
        return None
    if data.get("code_tree_sha") != tree:
        return None

    raw_paths = data.get("load_bearing")
    lines: list[str] = []
    if (
        isinstance(raw_paths, list)
        and raw_paths
        and all(isinstance(path, str) for path in raw_paths)
    ):
        lines.append(
            "This epic changed load-bearing paths; read these diffs line by line:"
        )
        lines.extend(f"- {path}" for path in sorted(raw_paths))

    receipt_head = data.get("head_sha")
    if isinstance(receipt_head, str) and receipt_head.strip():
        expected_head = receipt_head.strip()
        try:
            rev = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            rev = None
        if rev is not None and rev.returncode == 0:
            current_head = rev.stdout.strip()
            if current_head and current_head != expected_head:
                lines.append(
                    f"Load-bearing paths: commits after the audit at {expected_head[:8]} are not listed"
                )
    return lines


def _fast_primary_root_hint(root: Path) -> Path:
    """Resolve primary repo root without spawning git subprocesses (safe under mocked subprocess.run)."""
    resolved = root.resolve()
    for candidate in (resolved, *resolved.parents):
        dot_git = candidate / ".git"
        if dot_git.is_dir():
            return candidate
        if dot_git.is_file():
            try:
                text = dot_git.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                text = ""
            if text.startswith("gitdir:"):
                raw_gitdir = text.split(":", 1)[1].strip()
                gitdir = Path(raw_gitdir)
                gitdir = (
                    gitdir.resolve()
                    if gitdir.is_absolute()
                    else (candidate / gitdir).resolve()
                )
                commondir_file = gitdir / "commondir"
                if commondir_file.is_file():
                    try:
                        rel_common = commondir_file.read_text(
                            encoding="utf-8", errors="replace"
                        ).strip()
                        common = (gitdir / rel_common).resolve()
                        if common.name == ".git":
                            return common.parent
                    except OSError:
                        pass
                if (
                    gitdir.parent.name == "worktrees"
                    and gitdir.parent.parent.name == ".git"
                ):
                    return gitdir.parent.parent.parent
            break
    for candidate in (resolved, *resolved.parents):
        if candidate.name == ".worktrees" and candidate != resolved:
            return candidate.parent
    return resolved


def _has_full_auto_state_file(root: Path) -> bool:
    """Fast zero-subprocess check for whether full_auto_mode.json exists on disk."""
    primary = _fast_primary_root_hint(root)
    return (primary / ".devtool" / "state" / "full_auto_mode.json").is_file() or (
        root / ".devtool" / "state" / "full_auto_mode.json"
    ).is_file()


def _normalize_allowed_pattern(raw: str) -> str:
    return raw.strip().strip("`'\"").replace("\\", "/").strip("/")


def _allowed_files_overlap(files_a: Sequence[str], files_b: Sequence[str]) -> bool:
    """Return True when two tasks' Allowed files share an exact, prefix, or glob match."""
    norm_a = [
        _normalize_allowed_pattern(p) for p in files_a if _normalize_allowed_pattern(p)
    ]
    norm_b = [
        _normalize_allowed_pattern(p) for p in files_b if _normalize_allowed_pattern(p)
    ]
    if not norm_a or not norm_b:
        return False
    for pa in norm_a:
        for pb in norm_b:
            if pa == pb:
                return True
            if pa.startswith(f"{pb}/") or pb.startswith(f"{pa}/"):
                return True
            if any(ch in pa for ch in "*?[") and fnmatch.fnmatchcase(pb, pa):
                return True
            if any(ch in pb for ch in "*?[") and fnmatch.fnmatchcase(pa, pb):
                return True
    return False


def _extract_deviations_from_summary(summary: Mapping[str, Any] | None) -> list[str]:
    """Return non-empty deviations_from_task strings from a task-implementer summary JSON."""
    if not isinstance(summary, Mapping):
        return []
    raw = summary.get("deviations_from_task")
    if isinstance(raw, str):
        cleaned = raw.strip()
        return [cleaned] if cleaned else []
    if isinstance(raw, Sequence):
        return [str(item).strip() for item in raw if str(item).strip()]
    return []


def normalize_agy_effort(raw: str) -> str:
    """Normalize reasoning effort aliases ('extra', 'extra-high', 'xhigh') for agy CLI."""
    cleaned = raw.strip().lower()
    if not cleaned or cleaned in EXTRA_EFFORT_ALIASES:
        return "xhigh"
    return cleaned


def build_agy_command(model: str, effort: str, mode: str = "auto") -> list[str]:
    """Construct canonical agy CLI invocation args with CLI-scoped effort handling."""
    eff_args = _persona_config().agy_effort_args(model, normalize_agy_effort(effort))
    return [
        "agy",
        "--model",
        model,
        *eff_args,
        "--mode",
        mode,
    ]


def _extract_last_fenced_json(text: str) -> dict[str, Any] | None:
    """Return the parsed JSON object from the last fenced ```json block, or None."""
    if not text:
        return None
    blocks = re.findall(
        r"```json\s*\n?(.*?)\n?```", text, flags=re.DOTALL | re.IGNORECASE
    )
    if not blocks:
        return None
    try:
        parsed = json.loads(blocks[-1].strip(), strict=False)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _gate4_status_text(receipt: dict[str, Any]) -> str:
    """`<status> (gate4_complete=<true|false>)` for a current `gate4_receipt.json`."""
    complete = str(receipt.get("gate4_complete") is True).lower()
    return f"{receipt.get('status') or 'UNKNOWN'} (gate4_complete={complete})"


def _negative_proof_text(receipt: dict[str, Any]) -> str:
    """`<status> (proven=<n>, ...)` for a current `negative_proof.json`."""
    rows = receipt.get("rows")
    statuses = (
        [row.get("status") for row in rows if isinstance(row, dict)]
        if isinstance(rows, list)
        else []
    )
    counts = ", ".join(
        f"{name.lower()}={statuses.count(name)}"
        for name in ("PROVEN", "NOT_PROVEN", "UNPROVABLE", "BLOCKED", "EXEMPT")
    )
    return f"{receipt.get('status') or 'UNKNOWN'} ({counts})"


def _strip_yaml_inline_comment(value: str) -> str:
    """Strip an unquoted trailing `# ...` YAML comment while preserving quoted `#` characters."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(value):
        if escaped:
            escaped = False
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            continue
        if in_single:
            if ch == "'":
                in_single = False
            continue
        if ch == '"':
            in_double = True
        elif ch == "'":
            in_single = True
        elif ch == "#":
            return value[:idx].strip()
    return value.strip()


def _parse_task_frontmatter(task_file: Path | None) -> tuple[str, set[str]]:
    """Extract (review_tier, labels) from task markdown YAML frontmatter."""
    if task_file is None or not task_file.is_file():
        return "", set()
    try:
        lines = task_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return "", set()
    if not lines or lines[0].strip() != "---":
        return "", set()
    fm_lines: list[str] = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        fm_lines.append(line)

    review_tier = ""
    labels: set[str] = set()
    in_labels = False
    for raw in fm_lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("review_tier:"):
            in_labels = False
            raw_val = _strip_yaml_inline_comment(stripped.split(":", 1)[1])
            review_tier = raw_val.strip("'\"").lower()
            continue
        if stripped.startswith("labels:"):
            val = _strip_yaml_inline_comment(stripped.split(":", 1)[1])
            if val.startswith("[") and val.endswith("]"):
                in_labels = False
                for item in val[1:-1].split(","):
                    tok = item.strip().strip("'\"")
                    if tok:
                        labels.add(tok.lower())
            elif not val:
                in_labels = True
            else:
                in_labels = False
                tok = val.strip("'\"").lower()
                if tok:
                    labels.add(tok)
            continue
        if in_labels and stripped.startswith("- "):
            tok = _strip_yaml_inline_comment(stripped[2:]).strip("'\"").lower()
            if tok:
                labels.add(tok)
            continue
        if not raw.startswith((" ", "\t")):
            in_labels = False
    return review_tier, labels


def _is_non_test_module(rel_path: str) -> bool:
    """Return True when `rel_path` denotes a non-test implementation module."""
    norm = rel_path.strip().strip('"').replace("\\", "/")
    if not norm:
        return False
    if norm.startswith((".devtool/", "build/", ".git/")):
        return False
    parts = [p for p in norm.split("/") if p]
    if any(part in ("tests", "test", "__tests__") for part in parts):
        return False
    name = Path(norm).name.lower()
    return not (name.startswith("test_") or "_test." in name or ".test." in name)


def _tail_lines(text: str, limit: int = 25) -> str:
    """Keep at most the trailing `limit` non-empty lines for concise error summaries."""
    if limit <= 0 or not text:
        return ""
    non_empty = [line for line in text.splitlines() if line.strip()]
    if not non_empty:
        return ""
    return "\n".join(non_empty[-limit:])


class StageName(str, Enum):
    """Lifecycle runner state machine stage names."""

    INITIALIZED = "initialized"
    PRINCIPAL_REVIEW = "principal_review"
    AWAITING_PRINCIPAL_CONFIRMATION = "awaiting_principal_confirmation"
    IMPLEMENTATION = "implementation"
    CROSS_MODEL_REVIEW = "cross_model_review"
    AWAITING_FINISH = "awaiting_finish"
    COMPLETED = "completed"
    HALTED = "halted"


@dataclass
class RunnerConfig:
    """Configuration settings for the Autonomous Lifecycle Runner."""

    programmer_model: str | None = None
    programmer_effort: str | None = None
    config_programmer_model: str | None = None
    config_programmer_effort: str | None = None
    architect_model: str | None = None
    architect_effort: str | None = None
    config_architect_model: str | None = None
    config_architect_effort: str | None = None
    assistant_model: str | None = None
    assistant_effort: str | None = None
    real_home: Path | None = None
    timeout_seconds: int = 1800
    idle_timeout_seconds: float | None = 600.0
    max_review_rounds: int | None = None
    max_principal_review_rounds: int | None = None
    max_cross_model_review_rounds: int | None = None
    provider_priority: list[str] | None = None
    base_branch: str = "main"
    base_branch_explicit: bool = False

    def __post_init__(self) -> None:
        if self.base_branch != "main":
            self.base_branch_explicit = True

    def resolve_binding(self, persona: str, root: Path | None = None) -> Any:
        """Resolve PersonaBinding via CLI > --config > persona_config (project > global > kit)."""
        project_root = root if root is not None else Path.cwd()
        pc = _persona_config()

        if persona == "programmer":
            cli_model, cfg_model = self.programmer_model, self.config_programmer_model
            cli_effort, cfg_effort = (
                self.programmer_effort,
                self.config_programmer_effort,
            )
        elif persona == "ai_architect_reviewer":
            cli_model = self.architect_model or self.assistant_model
            cfg_model = self.config_architect_model
            cli_effort = self.architect_effort or self.assistant_effort
            cfg_effort = self.config_architect_effort
        else:
            cli_model = cfg_model = cli_effort = cfg_effort = None

        raw_model = next(
            (
                m.strip()
                for m in (cli_model, cfg_model)
                if isinstance(m, str) and m.strip()
            ),
            None,
        )
        raw_effort = next(
            (
                e.strip()
                for e in (cli_effort, cfg_effort)
                if isinstance(e, str) and e.strip()
            ),
            None,
        )
        norm_effort = (
            normalize_agy_effort(raw_effort) if raw_effort is not None else None
        )

        cfg = pc.load_persona_config(project_root, real_home=self.real_home)
        base_binding = pc.resolve_persona(
            persona, project_root, real_home=self.real_home
        )
        if raw_model is None and norm_effort is None:
            return base_binding

        models: Mapping[str, Any] = cfg["models"]
        if raw_model is None:
            assert norm_effort is not None
            return pc.resolve_persona(
                persona,
                project_root,
                cli_overrides={"effort": norm_effort},
                real_home=self.real_home,
            )

        if raw_model in models:
            allowed = list(models[raw_model]["efforts"])
            chosen_effort = (
                norm_effort
                if norm_effort is not None
                else (
                    base_binding.effort
                    if base_binding.effort in allowed
                    else allowed[-1]
                )
            )
            return pc.resolve_persona(
                persona,
                project_root,
                cli_overrides={"model": raw_model, "effort": chosen_effort},
                real_home=self.real_home,
            )

        # Check if raw_model matches a catalogue model id (exact or template)
        for alias, entry in models.items():
            template = str(entry["id"])
            efforts = list(entry["efforts"])
            if "{effort}" in template:
                pattern = re.escape(template).replace(
                    r"\{effort\}", r"([A-Za-z0-9_-]+)"
                )
                match = re.fullmatch(pattern, raw_model)
                if match is not None:
                    raw_matched = match.group(1)
                    matched_eff = (
                        raw_matched
                        if raw_matched in efforts
                        else normalize_agy_effort(raw_matched)
                    )
                    chosen_effort = (
                        matched_eff
                        if matched_eff not in efforts
                        else (norm_effort or matched_eff)
                    )
                    return pc.resolve_persona(
                        persona,
                        project_root,
                        cli_overrides={"model": alias, "effort": chosen_effort},
                        real_home=self.real_home,
                    )
            elif template == raw_model:
                chosen_effort = norm_effort or (
                    base_binding.effort
                    if base_binding.effort in efforts
                    else efforts[-1]
                )
                return pc.resolve_persona(
                    persona,
                    project_root,
                    cli_overrides={"model": alias, "effort": chosen_effort},
                    real_home=self.real_home,
                )

        # Fallback kept strictly for uncatalogued custom raw model IDs (e.g. legacy/test IDs)

        sources = dict(base_binding.sources)
        sources["model"] = "cli"
        if norm_effort is not None:
            sources["effort"] = "cli"
        return pc.PersonaBinding(
            persona=persona,
            alias=raw_model,
            cli=base_binding.cli,
            model_id=raw_model,
            effort=norm_effort or base_binding.effort,
            quota_pool=base_binding.quota_pool,
            fallback_alias=base_binding.fallback_alias,
            sources=sources,
        )

    def resolve_programmer_model(self, root: Path | None = None) -> str:
        """Resolve Programmer model ID via RunnerConfig -> persona_config precedence."""
        return str(self.resolve_binding("programmer", root).model_id)

    def resolve_programmer_effort(self, root: Path | None = None) -> str:
        """Resolve Programmer reasoning effort via RunnerConfig -> persona_config precedence."""
        return str(self.resolve_binding("programmer", root).effort)

    def resolve_assistant_model(self, root: Path | None = None) -> str:
        """Resolve AI Architect & Reviewer model ID via RunnerConfig -> persona_config precedence."""
        return str(self.resolve_binding("ai_architect_reviewer", root).model_id)


@dataclass
class PipelineState:
    """Persistent state tracking epic execution progress."""

    epic_slug: str
    active_stage: str = StageName.INITIALIZED.value
    principal_round: int = 0
    cross_model_round: int = 0
    principal_extra_round_pending: bool = False
    cross_model_extra_round_pending: bool = False
    last_commit_sha: str | None = None
    last_verdict: str | None = None
    halt_reason: str | None = None
    last_error: str | None = None
    task_order: list[str] = field(default_factory=list)
    completed_tasks: list[str] = field(default_factory=list)
    back_pressure_checked: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Convert state to dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PipelineState:
        """Construct state from dictionary."""
        return cls(
            epic_slug=data.get("epic_slug", ""),
            active_stage=data.get("active_stage", StageName.INITIALIZED.value),
            principal_round=int(data.get("principal_round", 0)),
            cross_model_round=int(data.get("cross_model_round", 0)),
            principal_extra_round_pending=bool(
                data.get("principal_extra_round_pending", False)
            ),
            cross_model_extra_round_pending=bool(
                data.get("cross_model_extra_round_pending", False)
            ),
            last_commit_sha=data.get("last_commit_sha"),
            last_verdict=data.get("last_verdict"),
            halt_reason=data.get("halt_reason"),
            last_error=data.get("last_error"),
            task_order=list(data.get("task_order", [])),
            completed_tasks=list(data.get("completed_tasks", [])),
            back_pressure_checked=bool(data.get("back_pressure_checked", False)),
        )


def _extract_attempt_output_from_log(log_path: Path) -> str:
    """Extract stdout/stderr captured for the latest attempt in an agy_dispatch log."""
    if not log_path.is_file():
        return ""
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    start_idx: int | None = None
    for idx, line in enumerate(lines):
        if line.startswith("dispatch-profile: "):
            start_idx = idx + 1
    if start_idx is None:
        return "\n".join(lines)
    collected: list[str] = []
    for line in lines[start_idx:]:
        if line.startswith("agy-profile="):
            break
        collected.append(line)
    return "\n".join(collected)


def _exception_detail(exc: BaseException) -> str:
    """`Type: message`, or the bare type name when the message is empty."""
    text = str(exc).strip()
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def _decode_stream(value: str | bytes | None) -> str:
    """Captured output as text; `TimeoutExpired` carries bytes even for a text-mode process."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _append_line(text: str, line: str) -> str:
    """`text` with `line` appended on its own line."""
    return f"{text.rstrip()}\n{line}" if text.strip() else line


def _mode_from_args(args: Sequence[str]) -> str:
    """`read-only` when the launch arguments ask for a sandbox or plan mode, else `write`."""
    if "--sandbox" in args or "plan" in args or "read-only" in args:
        return "read-only"
    return "write"


class ModelDispatcher:
    """Supervises and dispatches headless model processes in isolated process groups."""

    def __init__(
        self,
        worktree_dir: Path,
        timeout_seconds: int = 1800,
        *,
        idle_timeout_seconds: float | None = 600.0,
        real_home: Path | None = None,
        pool_dispatcher: Any = None,
    ) -> None:
        self.worktree_dir = worktree_dir
        self.timeout_seconds = timeout_seconds
        self.idle_timeout_seconds = idle_timeout_seconds
        self.real_home = real_home
        self.pool_dispatcher: Any = (
            pool_dispatcher
            if pool_dispatcher is not None
            else _agy_dispatch().run_on_pool
        )
        self._ctx_local = threading.local()
        self.last_dispatch_result: Any = None

    def set_dispatch_context(
        self,
        *,
        binding: Any,
        mode: str,
        owner: dict[str, Any],
        log_path: Path | None = None,
    ) -> None:
        """Bind persona metadata on the current thread for the next dispatch call."""
        self._ctx_local.context = {
            "binding": binding,
            "mode": mode,
            "owner": dict(owner),
            "log_path": log_path,
        }

    def clear_dispatch_context(self) -> None:
        """Clear thread-local persona dispatch metadata."""
        self._ctx_local.context = None

    def consume_last_dispatch_result(self) -> Any:
        """Return and clear the DispatchResult produced by the last dispatch on this thread."""
        res = getattr(self._ctx_local, "last_result", None)
        self._ctx_local.last_result = None
        return res

    def _resolve_pool_metadata(
        self, cli: str, args: list[str]
    ) -> tuple[Any, str, dict[str, Any], Path | None]:
        ctx = getattr(self._ctx_local, "context", None)
        explicit_log: Path | None = (
            Path(ctx["log_path"])
            if isinstance(ctx, dict) and ctx.get("log_path") is not None
            else None
        )
        if (
            isinstance(ctx, dict)
            and "binding" in ctx
            and "mode" in ctx
            and "owner" in ctx
        ):
            return (
                ctx["binding"],
                str(ctx["mode"]),
                dict(ctx["owner"]),
                explicit_log,
            )
        pc = _persona_config()
        mode = _mode_from_args(args)
        model_id = (
            args[args.index("--model") + 1]
            if "--model" in args and args.index("--model") + 1 < len(args)
            else DEFAULT_PROGRAMMER_MODEL
        )
        effort = (
            args[args.index("--effort") + 1]
            if "--effort" in args and args.index("--effort") + 1 < len(args)
            else DEFAULT_PROGRAMMER_EFFORT
        )
        quota_pool = pc.derive_quota_pool({"cli": cli, "id": model_id}, model_id)
        binding = pc.PersonaBinding(
            persona="programmer",
            alias=model_id,
            cli=cli,
            model_id=model_id,
            effort=effort,
            quota_pool=quota_pool,
            fallback_alias=None,
            sources={"model": "cli", "effort": "cli"},
        )
        owner = {
            "repo": self.worktree_dir.name,
            "epic": "",
            "task": "",
            "slot": None,
            "role": "runner",
        }
        return binding, mode, owner, explicit_log

    def probe_model(self, cli: str, model: str) -> tuple[bool, str]:
        """Verify model capabilities via headless CLI before state initialization."""
        resolved_cli = (
            "kiro-cli"
            if cli == "kiro" and (shutil.which("kiro-cli") or not shutil.which("kiro"))
            else cli
        )
        if resolved_cli == "agy":
            cmd = [resolved_cli, "models"]
        else:
            cmd = [resolved_cli, "--version"]
        try:
            res = subprocess.run(
                cmd,
                cwd=self.worktree_dir,
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                err = (
                    res.stderr.strip()
                    or res.stdout.strip()
                    or f"Exit code {res.returncode}"
                )
                return False, err

            if resolved_cli == "agy":
                clean_target = model.strip().lower()
                clean_output = res.stdout.lower()
                if (
                    clean_target in clean_output
                    or "model probe successful" in clean_output
                    or any(clean_target in line for line in clean_output.splitlines())
                ):
                    return True, "OK"
                return False, f"Model '{model}' is not supported by agy."

            return True, "OK"
        except FileNotFoundError:
            return False, f"CLI binary '{resolved_cli}' not found on PATH"
        except Exception as exc:
            return False, f"Probing exception: {exc}"

    def _dispatch_via_pool(
        self, cli: str, args: list[str], prompt: str
    ) -> tuple[int, str, str]:
        pc = _persona_config()
        resolved_home = pc.get_real_home(self.real_home)
        binding, mode, owner, explicit_log = self._resolve_pool_metadata(cli, args)
        with tempfile.TemporaryDirectory(prefix="d3_pool_disp_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            prompt_path = tmp_path / "prompt.txt"
            prompt_path.write_text(prompt, encoding="utf-8")
            log_path = (
                explicit_log
                if explicit_log is not None
                else (tmp_path / "dispatch.log")
            )
            log_path.parent.mkdir(parents=True, exist_ok=True)
            call_kwargs: dict[str, Any] = {
                "prompt_file": prompt_path,
                "cwd": self.worktree_dir,
                "log": log_path,
                "owner": owner,
                "real_home": resolved_home,
                "timeout_seconds": self.timeout_seconds,
            }
            try:
                sig = inspect.signature(self.pool_dispatcher)
                accepts_idle = "idle_timeout_seconds" in sig.parameters or any(
                    p.kind == inspect.Parameter.VAR_KEYWORD
                    for p in sig.parameters.values()
                )
            except (TypeError, ValueError):
                accepts_idle = False
            if accepts_idle:
                call_kwargs["idle_timeout_seconds"] = self.idle_timeout_seconds

            res = self.pool_dispatcher(binding, mode, **call_kwargs)
            self._ctx_local.last_result = res
            self.last_dispatch_result = res
            status = str(getattr(res, "status", ""))
            report = list(getattr(res, "report", []) or [])
            reason = getattr(res, "reason", None)
            rc = int(getattr(res, "exit_code", 0))
            log_output = _extract_attempt_output_from_log(log_path)

        if status == "ok":
            return 0, log_output, ""
        if status == "task_failure":
            if reason == "idle_stall_timeout":
                stall_err = (
                    "\n".join(report)
                    if report
                    else (
                        log_output.strip()
                        or f"idle_stall_timeout: process produced no output for {self.idle_timeout_seconds}s"
                    )
                )
                if "idle_stall_timeout" not in stall_err:
                    stall_err = f"idle_stall_timeout: {stall_err}"
                return (rc or 124), log_output, stall_err
            if reason == "timeout":
                timeout_err = (
                    "\n".join(report)
                    if report
                    else (
                        log_output.strip()
                        or f"Process timeout: execution timed out after {self.timeout_seconds}s"
                    )
                )
                return (rc or 1), log_output, timeout_err
            return (rc or 1), log_output, ("\n".join(report) if report else "")
        if status == "quota_midrun":
            return (rc or 1), log_output, "quota_midrun"
        if status in ("model_unavailable", "preflight_failed"):
            err_msg = "\n".join(report) if report else str(reason or status)
            return (rc or 1), "", err_msg
        if status == "no_profile":
            err_msg = "\n".join(report) if report else str(reason or "no_profile")
            return (rc or 2), "", err_msg
        return (rc or 1), log_output, "\n".join(report) if report else str(reason or "")

    @staticmethod
    def _terminate_pgid_safely(proc: subprocess.Popen[str]) -> None:
        pgid = proc.pid
        is_mock = type(proc).__module__.startswith("unittest.mock")
        if is_mock:
            with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
                os.killpg(pgid, signal.SIGTERM)
            alive = True
            start_time = time.monotonic()
            while time.monotonic() - start_time < 1.0:
                if proc.poll() is not None:
                    alive = False
                    break
                time.sleep(0.05)
            if alive:
                with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
                    os.killpg(pgid, signal.SIGKILL)
            return
        if isinstance(pgid, int) and pgid > 1:
            _process_safety().terminate_process_tree(pgid, grace_seconds=1.0)
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                proc.wait(timeout=0.5)

    @staticmethod
    def _drain_after_teardown(
        proc: subprocess.Popen[str],
        first_timeout: subprocess.TimeoutExpired | None,
    ) -> tuple[str, str]:
        """Return what the torn-down tree wrote to both pipes, waiting at most `TEARDOWN_DRAIN_SECONDS`.

        `communicate()` keeps what it already read, so this returns everything from the start. A
        descendant that escaped the reaper can hold the pipes open; the second timeout then yields
        the output read so far, and the pipes are closed.
        """
        out: str | bytes | None
        err: str | bytes | None
        try:
            out, err = proc.communicate(timeout=TEARDOWN_DRAIN_SECONDS)
        except subprocess.TimeoutExpired as exc:
            out, err = exc.output, exc.stderr
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    with contextlib.suppress(OSError, ValueError):
                        pipe.close()
        except Exception:
            out, err = (
                (first_timeout.output, first_timeout.stderr)
                if first_timeout is not None
                else (None, None)
            )
        return _decode_stream(out), _decode_stream(err)

    @staticmethod
    def _write_direct_dispatch_log(
        log_path: Path | None,
        *,
        cli: str,
        cmd: Sequence[str],
        returncode: int,
        stdout: str,
        stderr: str,
    ) -> None:
        """Persist stdout, stderr, and exit metadata when ctx['log_path'] is set on direct CLI branches."""
        if log_path is None:
            return
        try:
            target = Path(log_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            lines = [
                f"dispatch-cli: {cli}",
                f"dispatch-argv: {shlex.join(cmd)}",
                "=== STDOUT ===",
                stdout.rstrip("\n"),
                "=== STDERR ===",
                stderr.rstrip("\n"),
                f"exit_code={returncode}",
            ]
            target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError:
            pass

    def dispatch(self, cli: str, args: list[str], prompt: str) -> tuple[int, str, str]:
        """Dispatch a headless process; a write-mode run holds the checkout lock, which ends orphans first."""
        records = _worker_records()
        ctx = getattr(self._ctx_local, "context", None)
        mode = (
            str(ctx["mode"])
            if isinstance(ctx, dict) and "mode" in ctx
            else _mode_from_args(args)
        )
        try:
            if mode == "write":
                with records.checkout_guard(
                    self.worktree_dir, real_home=self.real_home
                ):
                    return self._dispatch_scoped(cli, args, prompt)
            return self._dispatch_judged(cli, args, prompt)
        except records.CheckoutBusy as exc:
            return 1, "", f"slot_busy: {exc}"
        finally:
            records.remove_ended_record(getattr(self._ctx_local, "record", None))
            self._ctx_local.record = None

    def _dispatch_scoped(
        self, cli: str, args: list[str], prompt: str
    ) -> tuple[int, str, str]:
        """Run a write-mode launch between two tree snapshots and hold the changes to the task's Allowed files.

        A pool result was checked by `run_on_pool`; nothing is reverted here either.
        """
        agy = _agy_dispatch()
        ctx = getattr(self._ctx_local, "context", None)
        ctx = ctx if isinstance(ctx, dict) else {}
        plan, note = agy.plan_scope_check(
            Path(self.worktree_dir), ctx.get("owner"), (), ctx.get("log_path")
        )
        rc, stdout, stderr = self._dispatch_judged(cli, args, prompt)
        if getattr(self._ctx_local, "last_result", None) is not None:
            return rc, stdout, stderr
        scope, note, outside = agy.judge_scope(plan, note)
        if scope == "not_checked":
            print(f"[lifecycle-runner] scope not checked: {note}", file=sys.stderr)
        if scope != "violation":
            return rc, stdout, stderr
        earlier = stderr.rstrip().splitlines() if stderr.strip() else []
        report = agy.scope_report(outside, earlier, run_failed=rc != 0)
        return (rc or 1), stdout, "\n".join(report)

    def _dispatch_judged(
        self, cli: str, args: list[str], prompt: str
    ) -> tuple[int, str, str]:
        """Run the launch, and fail one that exited 0 without an answer (a pool result is already judged)."""
        rc, stdout, stderr = self._dispatch_direct(cli, args, prompt)
        if rc != 0 or getattr(self._ctx_local, "last_result", None) is not None:
            return rc, stdout, stderr
        answer = _dispatch_answer()
        status, reason = answer.classify_answer(stdout, stderr)
        if reason is None:
            return rc, stdout, stderr
        report = answer.failure_report(status, reason, f"{stdout}\n{stderr}")
        return 1, stdout, "\n".join(report)

    def _record_worker(self, proc: Any, ctx: object) -> None:
        """Write the record of a started worker; `dispatch` removes it. Called inside the `try` that ends the tree."""
        owner = ctx.get("owner") if isinstance(ctx, dict) else None
        self._ctx_local.record = _worker_records().write_record(
            proc.pid,
            cwd=self.worktree_dir,
            owner=owner if isinstance(owner, Mapping) else {},
            real_home=self.real_home,
        )

    def _dispatch_direct(
        self, cli: str, args: list[str], prompt: str
    ) -> tuple[int, str, str]:
        """Dispatch headless process with pool routing, dispatch env, process group isolation, and timeout supervision."""
        self._ctx_local.last_result = None
        self._ctx_local.record = None
        self.last_dispatch_result = None

        pc = _persona_config()
        if cli == "agy":
            resolved_home = pc.get_real_home(self.real_home)
            pool_cfg = _agy_pool().load_pool_config(real_home=resolved_home)
            popen_is_mocked = subprocess.Popen is not _REAL_SUBPROCESS_POPEN or type(
                subprocess.Popen
            ).__module__.startswith("unittest.mock")
            if pool_cfg.get("pool") or not popen_is_mocked:
                return self._dispatch_via_pool(cli, args, prompt)

        ctx = getattr(self._ctx_local, "context", None)
        direct_log_path: Path | None = (
            Path(ctx["log_path"])
            if isinstance(ctx, dict) and ctx.get("log_path") is not None
            else None
        )

        cmd = [cli] + args
        launch_env = pc.build_dispatch_env(cmd, os.environ)
        if self.worktree_dir:
            launch_env = inject_worktree_kit_env(launch_env, Path(self.worktree_dir))
        mode = (
            str(ctx["mode"])
            if isinstance(ctx, dict) and "mode" in ctx
            else _mode_from_args(args)
        )
        agy = _agy_dispatch()
        try:
            with agy.read_only_box(mode, cmd, launch_env) as (run_cmd, run_env):
                return self._run_direct(
                    cli, run_cmd, run_env, prompt, ctx, direct_log_path
                )
        except agy.SandboxUnavailable as exc:
            err_msg = str(exc)
            self._write_direct_dispatch_log(
                direct_log_path,
                cli=cli,
                cmd=cmd,
                returncode=1,
                stdout="",
                stderr=err_msg,
            )
            return 1, "", err_msg

    def _run_direct(
        self,
        cli: str,
        cmd: list[str],
        launch_env: dict[str, str],
        prompt: str,
        ctx: object,
        direct_log_path: Path | None,
    ) -> tuple[int, str, str]:
        """Start `cmd` as a supervised process group, feed it `prompt`, and return its exit code, output and error text."""
        agy = _agy_dispatch()
        try:
            proc = agy.spawn_supervised(
                lambda: subprocess.Popen(
                    cmd,
                    cwd=self.worktree_dir,
                    env=launch_env,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    start_new_session=True,
                )
            )
        except agy.WorkerSpawnRefused as exc:
            # This process is stopping on a signal: a cancelled task, not an unavailable model.
            err_msg = str(exc)
            self._write_direct_dispatch_log(
                direct_log_path,
                cli=cli,
                cmd=cmd,
                returncode=130,
                stdout="",
                stderr=err_msg,
            )
            return 130, "", err_msg
        except FileNotFoundError:
            err_msg = f"CLI binary '{cli}' not found on PATH"
            self._write_direct_dispatch_log(
                direct_log_path,
                cli=cli,
                cmd=cmd,
                returncode=1,
                stdout="",
                stderr=err_msg,
            )
            return 1, "", err_msg
        except Exception as exc:
            err_msg = f"Failed to spawn process: {exc}"
            self._write_direct_dispatch_log(
                direct_log_path,
                cli=cli,
                cmd=cmd,
                returncode=1,
                stdout="",
                stderr=err_msg,
            )
            return 1, "", err_msg

        is_mock_proc = type(proc).__module__.startswith("unittest.mock")
        eff_idle = (
            float(self.idle_timeout_seconds)
            if self.idle_timeout_seconds is not None and self.idle_timeout_seconds > 0
            else None
        )
        if is_mock_proc or eff_idle is None:
            try:
                if not is_mock_proc:
                    self._record_worker(proc, ctx)
                stdout, stderr = proc.communicate(
                    input=prompt, timeout=self.timeout_seconds
                )
                rc = int(proc.returncode or 0)
                self._write_direct_dispatch_log(
                    direct_log_path,
                    cli=cli,
                    cmd=cmd,
                    returncode=rc,
                    stdout=stdout or "",
                    stderr=stderr or "",
                )
                return rc, stdout, stderr
            except subprocess.TimeoutExpired as exc:
                self._terminate_pgid_safely(proc)
                out, err = self._drain_after_teardown(proc, exc)
                err = _append_line(
                    err,
                    f"Process timeout: execution timed out after {self.timeout_seconds}s",
                )
                self._write_direct_dispatch_log(
                    direct_log_path,
                    cli=cli,
                    cmd=cmd,
                    returncode=124,
                    stdout=out,
                    stderr=err,
                )
                return 124, out, err
            except BaseException as exc:
                # An error, Ctrl-C or SystemExit while waiting: end the tree and keep what it wrote.
                with contextlib.suppress(Exception):
                    self._terminate_pgid_safely(proc)
                out, err = self._drain_after_teardown(proc, None)
                err = _append_line(
                    err, f"Process execution error: {_exception_detail(exc)}"
                )
                self._write_direct_dispatch_log(
                    direct_log_path,
                    cli=cli,
                    cmd=cmd,
                    returncode=1,
                    stdout=out,
                    stderr=err,
                )
                if not isinstance(exc, Exception):
                    raise
                return 1, out, err

        out_chunks: list[str] = []
        err_chunks: list[str] = []
        readers: list[threading.Thread] = []
        try:
            self._record_worker(proc, ctx)
            if proc.stdin is not None:
                with contextlib.suppress(BrokenPipeError, OSError):
                    if prompt:
                        proc.stdin.write(prompt)
                    proc.stdin.close()

            last_activity = [time.monotonic()]

            def _drain(pipe: Any, sink: list[str]) -> None:
                if pipe is None:
                    return
                try:
                    for line in iter(pipe.readline, ""):
                        last_activity[0] = time.monotonic()
                        sink.append(line)
                except (OSError, ValueError):
                    pass
                finally:
                    with contextlib.suppress(OSError, ValueError):
                        pipe.close()

            t_out = threading.Thread(
                target=_drain, args=(proc.stdout, out_chunks), daemon=True
            )
            t_err = threading.Thread(
                target=_drain, args=(proc.stderr, err_chunks), daemon=True
            )
            t_out.start()
            readers.append(t_out)
            t_err.start()
            readers.append(t_err)

            started = time.monotonic()
            poll_step = max(0.01, min(0.05, eff_idle / 4.0))
            timed_out_reason: str | None = None
            while proc.poll() is None:
                now = time.monotonic()
                if self.timeout_seconds and (now - started) >= self.timeout_seconds:
                    timed_out_reason = f"Process timeout: execution timed out after {self.timeout_seconds}s"
                    break
                if (now - last_activity[0]) >= eff_idle:
                    timed_out_reason = f"idle_stall_timeout: process produced no output for {eff_idle:.1f}s"
                    break
                time.sleep(poll_step)

            if timed_out_reason is not None:
                self._terminate_pgid_safely(proc)
                t_out.join(timeout=1.0)
                t_err.join(timeout=1.0)
                partial_out = "".join(out_chunks)
                partial_err = "".join(err_chunks)
                combined_err = (
                    f"{partial_err}\n{timed_out_reason}".strip()
                    if partial_err
                    else timed_out_reason
                )
                self._write_direct_dispatch_log(
                    direct_log_path,
                    cli=cli,
                    cmd=cmd,
                    returncode=124,
                    stdout=partial_out,
                    stderr=combined_err,
                )
                return 124, partial_out, combined_err

            t_out.join(timeout=2.0)
            t_err.join(timeout=2.0)
            final_rc = int(proc.returncode or 0)
            final_out = "".join(out_chunks)
            final_err = "".join(err_chunks)
            self._write_direct_dispatch_log(
                direct_log_path,
                cli=cli,
                cmd=cmd,
                returncode=final_rc,
                stdout=final_out,
                stderr=final_err,
            )
            return final_rc, final_out, final_err
        except BaseException as exc:
            # An error, Ctrl-C or SystemExit while waiting: end the tree and keep what it wrote.
            with contextlib.suppress(Exception):
                self._terminate_pgid_safely(proc)
            for reader in readers:
                reader.join(timeout=1.0)
            partial_out = "".join(out_chunks)
            partial_err = _append_line(
                "".join(err_chunks),
                f"Process execution error: {_exception_detail(exc)}",
            )
            self._write_direct_dispatch_log(
                direct_log_path,
                cli=cli,
                cmd=cmd,
                returncode=1,
                stdout=partial_out,
                stderr=partial_err,
            )
            if not isinstance(exc, Exception):
                raise
            return 1, partial_out, partial_err


@dataclass(frozen=True)
class _SlotOutcome:
    """How one pool worker ended; `error` is re-raised after every slot is recorded."""

    slot_idx: int
    task_slug: str
    ok: bool
    error: BaseException | None = None


class LifecycleRunner:
    """Main state machine orchestrator for autonomous epic execution."""

    def __init__(
        self,
        root: Path,
        epic_slug: str,
        config: RunnerConfig | None = None,
    ) -> None:
        self.root = root
        self.epic_slug = epic_slug
        self.config = config or RunnerConfig()
        self.dispatcher = ModelDispatcher(
            worktree_dir=self.root,
            timeout_seconds=self.config.timeout_seconds,
            idle_timeout_seconds=self.config.idle_timeout_seconds,
            real_home=self.config.real_home,
        )
        self.quota_gate: Any = _dev_config().cmd_quota_check
        self.back_pressure_eval: Any = _back_pressure().evaluate
        self.base_gate_run: Any = _base_gate().run_gate
        self.checkpoint_writer: Any = _state_envelope().update_epic_checkpoint
        self._turns_since_budget_checkpoint: int = 0
        self._checkpoint_lock = threading.Lock()
        self._state_file_lock = threading.Lock()
        self._pending_audit_notes: dict[str, list[dict[str, Any]]] = {}
        self._audit_notes_lock = threading.Lock()
        self._halted_by_stop: bool = False
        self._pending_quota_warning: str | None = None
        self._round_decision_ids: dict[int, list[str]] = {}
        self._last_fix_commit_sha: str = ""
        self.state = self.load_or_init_state()

    @property
    def pool_dispatcher(self) -> Any:
        """Delegate pool_dispatcher access to the underlying ModelDispatcher."""
        return self.dispatcher.pool_dispatcher

    @pool_dispatcher.setter
    def pool_dispatcher(self, value: Any) -> None:
        self.dispatcher.pool_dispatcher = value

    def _detect_profile(self) -> str:
        resolved_home = _persona_config().get_real_home(self.config.real_home)
        profile = str(
            _resume_context().detect_current_profile(self.root, real_home=resolved_home)
            or ""
        ).strip()
        return profile or os.environ.get("USER", "").strip() or "default"

    def _is_low_quota_active(self) -> bool:
        profile = self._detect_profile()
        return (
            _persona_config().low_quota_state(
                self.root, profile, real_home=self.config.real_home
            )
            is not None
        )

    def _effective_turn_budget(self) -> int:
        profile = self._detect_profile()
        return int(
            _persona_config().effective_turn_budget(
                self.root, profile, real_home=self.config.real_home
            )
        )

    def _git_head_sha(self, target: Path | None = None) -> str:
        cwd = target or self.root
        if not self._is_git_repo(cwd):
            return ""
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        )
        return res.stdout.strip() if res.returncode == 0 else ""

    def _write_checkpoint(
        self,
        event: str,
        *,
        persona: str = "orchestrator",
        wave: int | None = None,
        tasks_in_flight: Sequence[str] | None = None,
        next_step: str = "",
        turns_since_checkpoint: int | None = None,
        warning: str | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> None:
        turns_val = (
            self._turns_since_budget_checkpoint
            if turns_since_checkpoint is None
            else turns_since_checkpoint
        )
        payload: dict[str, Any] = {
            "event": event,
            "at": _state_envelope()._utc_now_iso(),
            "persona": persona,
            "head_sha": self._git_head_sha(),
            "wave": wave,
            "tasks_done": list(self.state.completed_tasks),
            "tasks_in_flight": list(tasks_in_flight or []),
            "next_step": next_step,
            "turns_since_checkpoint": turns_val,
            "low_quota": self._is_low_quota_active(),
        }
        effective_warning = warning or self._pending_quota_warning
        if effective_warning:
            payload["warning"] = effective_warning
            self._pending_quota_warning = None
        if extra:
            for key in ("brief_role", "model", "effort"):
                val = extra.get(key)
                if isinstance(val, str) and val.strip():
                    payload[key] = val.strip()
        self.checkpoint_writer(self.root, self.epic_slug, payload)

    def _is_raw_full_auto_armed(self) -> bool:
        """Pure raw-membership check ignoring TTL expiry; zero-subprocess when disarmed."""
        if not _has_full_auto_state_file(self.root):
            return False
        fam = _load_full_auto_module()
        return bool(fam.is_raw_armed_for_epic(self.root, self.epic_slug))

    def _is_full_auto_armed(self) -> bool:
        """Pure armed + TTL check for this epic; zero-subprocess when disarmed."""
        if not _has_full_auto_state_file(self.root):
            return False
        fam = _load_full_auto_module()
        return bool(fam.is_full_auto_armed(self.root, self.epic_slug))

    def _check_full_auto_ttl_or_halt(self) -> bool:
        """Check Full Auto TTL BEFORE armed branching; halt cleanly on TTL_EXPIRED."""
        if not self._is_raw_full_auto_armed():
            return False
        fam = _load_full_auto_module()
        expired_halted, halt_info = fam.enforce_ttl_or_halt(self.root, self.epic_slug)
        if not expired_halted:
            return False
        msg = str((halt_info or {}).get("message") or "TTL_EXPIRED")
        primary_root = fam.resolve_primary_repo_root(self.root)
        if primary_root != self.root.resolve():
            with contextlib.suppress(Exception):
                _state_envelope().record_pending_decision(
                    self.root,
                    self.epic_slug,
                    msg,
                    kind="blocker",
                    stage="full_auto_ttl_expired",
                    worktree=self.root,
                )
        self.state.active_stage = StageName.HALTED.value
        self.state.halt_reason = "TTL_EXPIRED"
        self.state.last_error = msg
        self._halted_by_stop = True
        self.save_state()
        print(f"\n🛑 TTL_EXPIRED: {msg}\n")
        return True

    def _refresh_full_auto_armed_or_halt(self) -> tuple[bool, bool]:
        """Re-check Full Auto TTL and live armed authorization after long subprocesses."""
        if self._check_full_auto_ttl_or_halt():
            return True, False
        return False, self._is_full_auto_armed()

    def _halt_on_mid_review_disarm(
        self,
        stage_label: str,
        round_num: int,
        *,
        halt_code: str | None = None,
    ) -> None:
        """Halt cleanly when Full Auto Mode is disarmed mid-round without overwriting disarmed_reason."""
        self._halt_with_decision(
            halt_reason=halt_code or "FULL_AUTO_DISARMED",
            checkpoint_event="runner_halted",
            decision_kind="blocker",
            decision_reason=(
                f"Full Auto Mode was disarmed during {stage_label} round {round_num}; "
                "stopped before autonomous arbitration or fixes."
            ),
        )

    def _has_pending_arbiter_extra_round(self, kind: str, max_rounds: int) -> bool:
        """Return True when a post-Round-`max_rounds` Arbiter extra verification pass is pending."""
        is_principal = kind == "principal"
        round_attr = "principal_round" if is_principal else "cross_model_round"
        pending_attr = (
            "principal_extra_round_pending"
            if is_principal
            else "cross_model_extra_round_pending"
        )
        stage_name = "principal_review" if is_principal else "cross_model_review"

        if int(getattr(self.state, round_attr, 0)) != max_rounds:
            return False
        if not self._is_full_auto_armed():
            return False
        if self._recorded_review_rounds(kind) > max_rounds:
            return False
        if bool(getattr(self.state, pending_attr, False)):
            return True

        fam = _load_full_auto_module()
        raw_fam = fam.read_full_auto_state(self.root)
        norm_slug = fam.normalize_epic_slug(self.epic_slug)
        used_map = raw_fam.get("arbiter_extra_round_used")
        if not (isinstance(used_map, Mapping) and bool(used_map.get(norm_slug))):
            return False

        primary_root = fam.resolve_primary_repo_root(self.root)
        ledger_path = (
            primary_root
            / ".devtool"
            / "state"
            / f"full_auto_decisions.{norm_slug}.jsonl"
        )
        if ledger_path.is_file():
            with contextlib.suppress(OSError):
                for raw_line in ledger_path.read_text(encoding="utf-8").splitlines():
                    stripped = raw_line.strip()
                    if not stripped:
                        continue
                    try:
                        rec = json.loads(stripped)
                    except ValueError:
                        continue
                    if not isinstance(rec, Mapping):
                        continue
                    try:
                        rec_round = int(rec.get("round") or 0)
                    except (TypeError, ValueError):
                        continue
                    if (
                        str(rec.get("stage") or "").strip() == stage_name
                        and rec_round == max_rounds
                        and str(rec.get("applied_commit_sha") or "").strip()
                    ):
                        return True

        review_filename = "principal_review.md" if is_principal else "review_results.md"
        review_file = self.root / ".devtool" / "epic" / self.epic_slug / review_filename
        if review_file.is_file():
            with contextlib.suppress(OSError):
                review_text = review_file.read_text(encoding="utf-8")
                in_target_round = False
                for line in _strip_markdown_fences(review_text).splitlines():
                    stripped = line.strip()
                    if heading := _ACTIVE_ROUND_HEADING_RE.match(stripped):
                        in_target_round = int(heading.group(1)) == max_rounds
                    elif _LEVEL2_HEADING_RE.match(stripped):
                        in_target_round = False
                    elif in_target_round and "fixed in " in stripped.lower():
                        return True

        plan_filename, _ = self._fix_plan_artifact_for_stage(
            "principal_review" if is_principal else "cross_model_review",
            max_rounds,
            armed=True,
        )
        plan_file = self.root / ".devtool" / "epic" / self.epic_slug / plan_filename
        return bool(
            plan_file.is_file() and getattr(self.state, "last_verdict", "") != "FAILED"
        )

    def _set_pending_arbiter_extra_round(self, kind: str, pending: bool) -> None:
        """Persist pending state for the single post-max-rounds Arbiter verification pass."""
        attr = (
            "principal_extra_round_pending"
            if kind == "principal"
            else "cross_model_extra_round_pending"
        )
        setattr(self.state, attr, bool(pending))
        self.save_state()

    def _hard_halt_full_auto(
        self,
        halt_code: str,
        detail: str,
        *,
        raw_criteria: Sequence[str] = (),
        checkpoint_event: str = "full_auto_hard_halt",
    ) -> None:
        """Disarm Full Auto Mode, append partial-queue recovery report, record blocker, and halt."""
        cand = halt_code.strip().upper()
        if cand in HARD_HALT_SAFETY_FLOOR_CODES:
            safe_code = cand
        elif (
            "FIX_LOOP" in cand
            or "MAX_ROUNDS_CRITICAL_REMAINING" in cand
            or "MAX_ROUNDS_BLOCKERS_REMAINING" in cand
        ):
            safe_code = "PIVOT_EXHAUSTED_FIX_LOOP"
        elif "INCOMPARABLE_PREREQ_CONFLICT" in cand or "CYCLIC" in cand:
            safe_code = "CYCLIC_OR_BROKEN_DAG"
        else:
            safe_code = "TIER1_CRITICAL_CONFLICT"

        raw_tokens = [str(c).strip() for c in raw_criteria if str(c).strip()] or (
            [halt_code.strip()] if halt_code.strip() else []
        )
        effective_detail = (
            f"[Arbiter criteria: {', '.join(raw_tokens)}] {detail}"
            if raw_tokens and raw_tokens != [safe_code]
            else detail
        )
        self._halt_with_decision(
            halt_reason=safe_code,
            checkpoint_event=checkpoint_event,
            decision_kind="blocker",
            decision_reason=effective_detail,
        )

    def _maybe_complete_full_auto_epic(
        self,
        *,
        stacked_child: str | None = None,
        stacked_base: str | None = None,
    ) -> bool:
        """Enforce TTL before recording Gate 4 completion; return False when halted on TTL expiry."""
        if self._check_full_auto_ttl_or_halt():
            return False
        if not self._is_full_auto_armed():
            return True
        fam = _load_full_auto_module()
        fam.complete_epic(
            self.root,
            self.epic_slug,
            stacked_child=stacked_child,
            stacked_base=stacked_base,
        )
        return True

    def _bind_round_arbiter_decisions_sha(self, round_num: int) -> None:
        """Bind fix commit SHA onto Role 2.1 Arbiter decisions logged during `round_num`."""
        decision_ids = self._round_decision_ids.pop(round_num, [])
        if not decision_ids:
            return
        fix_sha = self._git_head_sha(self.root) or self._last_fix_commit_sha
        if not fix_sha:
            return
        fam = _load_full_auto_module()
        for dec_id in decision_ids:
            fam.bind_decision_sha(self.root, self.epic_slug, dec_id, fix_sha)

    def _cleanup_armed_on_exception(self, exc: BaseException) -> None:
        """Perform scoped armed Full Auto cleanup on unhandled exceptional exits before re-raising."""
        if isinstance(exc, SystemExit) and exc.code in (0, None):
            return
        halt_code = (
            getattr(self.state, "halt_reason", None) or "RUNNER_UNHANDLED_EXCEPTION"
        )
        detail = (
            getattr(self.state, "last_error", None)
            or f"Unhandled {type(exc).__name__}: {exc}"
        )
        try:
            if self._check_full_auto_ttl_or_halt():
                return
            if self._is_raw_full_auto_armed():
                self._halt_with_decision(
                    halt_reason=halt_code,
                    checkpoint_event="runner_halted",
                    decision_kind="blocker",
                    decision_reason=detail,
                )
        except Exception:
            with contextlib.suppress(Exception):
                if self._is_raw_full_auto_armed():
                    _load_full_auto_module().disarm_full_auto(
                        self.root, reason=halt_code
                    )

    def _ensure_armed_failure_disarmed(self, rc: int) -> int:
        """Top-level post-exit safety net disarming any non-zero targeted exit."""
        if rc == 0:
            return rc
        if self._check_full_auto_ttl_or_halt():
            return rc
        if self._is_raw_full_auto_armed():
            self._halt_with_decision(
                halt_reason=self.state.halt_reason or "RUNNER_STEP_FAILED",
                checkpoint_event="runner_halted",
                decision_kind="blocker",
                decision_reason=self.state.last_error
                or "Lifecycle runner step exited non-zero",
            )
        return rc

    def _halt_with_decision(
        self,
        *,
        halt_reason: str,
        checkpoint_event: str,
        decision_kind: str,
        decision_reason: str,
        persona: str = "orchestrator",
        wave: int | None = None,
        tasks_in_flight: Sequence[str] | None = None,
    ) -> None:
        effective_reason = decision_reason
        if self._is_raw_full_auto_armed():
            fam = _load_full_auto_module()
            fam.disarm_full_auto(self.root, reason=halt_reason)
            partial_report = fam.render_decisions_report(
                self.root, include_partial_recovery=True
            ).strip()
            if partial_report and partial_report not in effective_reason:
                effective_reason = f"{effective_reason}\n\n{partial_report}"

        self._write_checkpoint(
            checkpoint_event,
            persona=persona,
            wave=wave,
            tasks_in_flight=tasks_in_flight,
            next_step=halt_reason,
        )
        _state_envelope().record_pending_decision(
            self.root,
            self.epic_slug,
            effective_reason,
            kind=decision_kind,
            stage=self.state.active_stage,
            worktree=self.root,
        )
        self.state.active_stage = StageName.HALTED.value
        self.state.halt_reason = halt_reason
        self.state.last_error = effective_reason
        self._halted_by_stop = True
        self.save_state()
        print(f"\n🛑 {halt_reason}: {effective_reason}\n")

    def _fallback_command_hint(self, persona: str, binding: Any) -> str:
        fallback_alias = getattr(binding, "fallback_alias", None)
        if not fallback_alias:
            return f"/d3nexus:dev-config set {persona} <model> <effort>"
        pc = _persona_config()
        chosen_effort = str(binding.effort)
        try:
            cfg = pc.load_persona_config(self.root, real_home=self.config.real_home)
            meta = cfg.get("models", {}).get(fallback_alias, {})
            efforts = [str(e) for e in meta.get("efforts", []) if isinstance(e, str)]
            if efforts and chosen_effort not in efforts:
                chosen_effort = efforts[-1]
        except (OSError, ValueError, KeyError, TypeError, pc.PersonaConfigError):
            chosen_effort = str(binding.effort)
        return f"/d3nexus:dev-config set {persona} {fallback_alias} {chosen_effort}"

    def _invoke_quota_gate(self, personas: tuple[str, ...]) -> tuple[Any, str]:
        gate_fn = self.quota_gate
        is_default_gate = False
        try:
            is_default_gate = (
                getattr(gate_fn, "__name__", "") == "cmd_quota_check"
                and Path(inspect.getfile(gate_fn)).resolve()
                == (KIT_ROOT / "scripts" / "dev_config.py").resolve()
            )
        except (TypeError, OSError):
            is_default_gate = False

        if is_default_gate:
            cmd = [
                sys.executable,
                str(KIT_ROOT / "scripts" / "dev_config.py"),
                "--project-root",
                str(self.root),
                "quota-check",
                "--json",
            ]
            if personas:
                cmd.extend(["--personas", ",".join(personas)])
            env = dict(os.environ)
            if self.config.real_home is not None:
                env["HOME"] = str(self.config.real_home)
                env["REAL_HOME"] = str(self.config.real_home)
            try:
                proc = _REAL_SUBPROCESS_RUN(
                    cmd,
                    cwd=self.root,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=120,
                )
            except subprocess.TimeoutExpired as exc:
                return 124, f"quota-check timed out after {exc.timeout}s"
            except (OSError, subprocess.SubprocessError) as exc:
                return 2, str(exc)
            return proc.returncode, (
                proc.stdout if proc.stdout.strip() else proc.stderr
            )

        kwargs: dict[str, Any] = {}
        try:
            sig = inspect.signature(gate_fn)
            params = sig.parameters
            accepts_var_kw = any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
            )
            if accepts_var_kw or "personas" in params:
                kwargs["personas"] = personas
            if accepts_var_kw or "json_output" in params:
                kwargs["json_output"] = True
            if accepts_var_kw or "real_home" in params:
                kwargs["real_home"] = self.config.real_home
            accepts_pos = any(
                p.kind
                in (
                    inspect.Parameter.POSITIONAL_ONLY,
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    inspect.Parameter.VAR_POSITIONAL,
                )
                for p in params.values()
            )
        except (TypeError, ValueError):
            accepts_pos = True
            kwargs = {
                "personas": personas,
                "json_output": True,
                "real_home": self.config.real_home,
            }

        if accepts_pos:
            raw_res = gate_fn(self.root, **kwargs)
        else:
            raw_res = gate_fn(**kwargs)
        return raw_res, ""

    def _run_quota_gate(
        self, personas: tuple[str, ...], *, wave: int | None = None
    ) -> bool:
        raw_res, captured = self._invoke_quota_gate(personas)
        extra_detail = ""
        if type(raw_res) is bool:
            sufficient = raw_res
        elif isinstance(raw_res, int):
            sufficient = raw_res == 0
        elif isinstance(raw_res, tuple):
            sufficient = bool(raw_res[0])
            if len(raw_res) > 1:
                extra_detail = str(raw_res[1])
        elif isinstance(raw_res, Mapping):
            sufficient = bool(raw_res.get("sufficient", True))
        else:
            sufficient = bool(raw_res)

        warnings_list: list[str] = []
        insufficient_lines: list[str] = []
        payload: Any = None
        if isinstance(raw_res, Mapping):
            payload = raw_res
        elif captured.strip():
            try:
                payload = json.loads(captured)
            except json.JSONDecodeError:
                payload = None
        if isinstance(payload, Mapping):
            for item in payload.get("personas", []):
                if not isinstance(item, Mapping):
                    continue
                warn = item.get("warning")
                if isinstance(warn, str) and warn.strip():
                    warnings_list.append(warn.strip())
                if not item.get("sufficient", True):
                    p_name = str(item.get("persona") or "")
                    cli_name = str(item.get("cli") or "")
                    alias = str(item.get("alias") or "")
                    q_line = str(item.get("quota_line") or "insufficient")
                    insufficient_lines.append(
                        f"{p_name} ({cli_name}/{alias}): {q_line}"
                    )

        if warnings_list:
            self._pending_quota_warning = "; ".join(warnings_list)

        if sufficient:
            return True

        if raw_res == 124:
            timeout_reason = (
                captured.strip() or f"quota-check timed out for {', '.join(personas)}."
            )
            self._halt_with_decision(
                halt_reason="QUOTA_CHECK_TIMEOUT",
                checkpoint_event="runner_halted",
                decision_kind="blocker",
                decision_reason=timeout_reason,
                wave=wave,
            )
            return False

        if insufficient_lines:
            reason = (
                "Quota insufficient: "
                + "; ".join(insufficient_lines)
                + ". Recover via profile switch or /d3nexus:dev-config preset <name>."
            )
        elif extra_detail:
            reason = extra_detail
        elif captured.strip():
            reason = captured.strip()
        else:
            reason = f"Quota insufficient for {', '.join(personas)}."

        self._halt_with_decision(
            halt_reason="QUOTA_LOW",
            checkpoint_event="quota_low",
            decision_kind="quota",
            decision_reason=reason,
            wave=wave,
        )
        return False

    def _check_low_quota_stop(
        self, *, wave: int | None = None, context: str = "before wave"
    ) -> bool:
        if not self._is_low_quota_active():
            return False
        self._halt_with_decision(
            halt_reason="LOW_QUOTA_STOP",
            checkpoint_event="low_quota_stop",
            decision_kind="blocker",
            decision_reason=(
                f"Low-quota mode enabled ({context}); stopped safely at checkpoint."
            ),
            wave=wave,
        )
        return True

    def _halt_low_disk(
        self, budget: Any, *, wave: int | None = None, context: str
    ) -> None:
        self._halt_with_decision(
            halt_reason="LOW_DISK_SPACE",
            checkpoint_event="low_disk_space",
            decision_kind="blocker",
            decision_reason=f"{budget.message} ({context})",
            wave=wave,
        )

    def _check_disk_budget_stop(
        self,
        *,
        wave: int | None = None,
        context: str = "before worker pool init",
        slots: Sequence[Path] = (),
    ) -> bool:
        budget = (
            _wave_disk().check_wave_disk(slots)
            if slots
            else _worktree_storage().check_disk_budget(self.root)
        )
        if budget.status == "WARN":
            print(f"⚠️ {budget.message}")
            return False
        if budget.status == "BLOCK":
            self._halt_low_disk(budget, wave=wave, context=context)
            return True
        return False

    def _dispatch_persona(
        self,
        persona: str,
        mode: str,
        prompt: str,
        *,
        brief_role: str = "",
        task_id: str = "",
        slot: int | None = None,
        wave: int | None = None,
        dispatcher: ModelDispatcher | None = None,
        log_path: Path | None = None,
        allow_quota_midrun_retry: bool = True,
    ) -> tuple[int, str, str, bool]:
        """Dispatch a persona binding with pool routing, failure classification, checkpoints, and turn budget."""
        pc = _persona_config()
        binding = self.config.resolve_binding(persona, self.root)
        cmd = pc.build_dispatch_argv(binding, mode)
        active_dispatcher = dispatcher or self.dispatcher
        max_attempts = 2 if allow_quota_midrun_retry else 1

        for attempt_idx in range(max_attempts):
            with self._checkpoint_lock:
                if (
                    self._halted_by_stop
                    or self.state.active_stage == StageName.HALTED.value
                ):
                    return 1, "", self.state.halt_reason or "halted", False

            owner = {
                "repo": self.root.name,
                "epic": self.epic_slug,
                "task": task_id or brief_role,
                "slot": slot,
                "role": "runner",
            }
            if isinstance(active_dispatcher, ModelDispatcher):
                active_dispatcher.set_dispatch_context(
                    binding=binding,
                    mode=mode,
                    owner=owner,
                    log_path=log_path,
                )
            try:
                exit_code, stdout, stderr = active_dispatcher.dispatch(
                    cli=cmd[0],
                    args=cmd[1:],
                    prompt=prompt,
                )
            finally:
                if isinstance(active_dispatcher, ModelDispatcher):
                    active_dispatcher.clear_dispatch_context()

            dispatch_res = (
                active_dispatcher.consume_last_dispatch_result()
                if isinstance(active_dispatcher, ModelDispatcher)
                else None
            )

            with self._checkpoint_lock:
                already_halted = (
                    self._halted_by_stop
                    or self.state.active_stage == StageName.HALTED.value
                )
                res_status = (
                    str(getattr(dispatch_res, "status", ""))
                    if dispatch_res is not None
                    else ""
                )
                profile_used = (
                    getattr(dispatch_res, "profile_used", None)
                    if dispatch_res is not None
                    else None
                )
                is_no_profile = dispatch_res is not None and res_status == "no_profile"
                direct_cls = (
                    pc.classify_dispatch_failure(exit_code, stdout, stderr)
                    if dispatch_res is None
                    # A scope violation is a task failure, whatever the earlier stderr says.
                    and not stderr.startswith("scope_violation: ")
                    else ""
                )
                is_auth_expired = (
                    dispatch_res is not None and res_status == "auth_expired"
                ) or direct_cls == "auth_expired"
                is_model_unavail = (
                    dispatch_res is not None
                    and res_status
                    in ("model_unavailable", "preflight_failed", "auth_expired")
                ) or direct_cls in ("model_unavailable", "auth_expired")

                if already_halted and (is_no_profile or is_model_unavail):
                    return exit_code, stdout, stderr, False

                self._turns_since_budget_checkpoint += 1

                if not already_halted and is_no_profile:
                    report_lines = list(getattr(dispatch_res, "report", []) or [])
                    reason_text = (
                        "\n".join(report_lines)
                        if report_lines
                        else str(getattr(dispatch_res, "reason", None) or "no_profile")
                    )
                    print(reason_text)
                    self._halt_with_decision(
                        halt_reason="QUOTA_LOW",
                        checkpoint_event="quota_low",
                        decision_kind="quota",
                        decision_reason=reason_text,
                        persona=persona,
                        wave=wave,
                        tasks_in_flight=[task_id] if task_id else None,
                    )
                    return exit_code, stdout, stderr, False

                if not already_halted and is_model_unavail:
                    if is_auth_expired:
                        dispatch_reason = (
                            str(getattr(dispatch_res, "reason", "") or "").strip()
                            if dispatch_res is not None
                            else ""
                        )
                        detail = (
                            dispatch_reason
                            or _tail_lines(stderr, 10)
                            or _tail_lines(stdout, 10)
                            or f"exit={exit_code}"
                        )
                        reason_text = (
                            f"{persona} authentication expired ({binding.alias}): "
                            f"{detail}. Re-authenticate before resuming."
                        )
                    else:
                        hint_cmd = self._fallback_command_hint(persona, binding)
                        detail = _tail_lines(stderr, 10) or f"exit={exit_code}"
                        reason_text = (
                            f"{persona} model '{binding.alias}' unavailable ({detail}). "
                            f"Fallback: {hint_cmd}"
                        )
                    self._halt_with_decision(
                        halt_reason="MODEL_UNAVAILABLE",
                        checkpoint_event="model_unavailable",
                        decision_kind="blocker",
                        decision_reason=reason_text,
                        persona=persona,
                        wave=wave,
                        tasks_in_flight=[task_id] if task_id else None,
                    )
                    return exit_code, stdout, stderr, False

                profile_part = f" profile={profile_used}" if profile_used else ""
                role_label = brief_role or persona
                target_label = task_id or "epic"
                self._write_checkpoint(
                    "subagent_returned",
                    persona=persona,
                    wave=wave,
                    tasks_in_flight=[task_id] if task_id else None,
                    next_step=f"{role_label}:{target_label}{profile_part}",
                    extra={
                        "brief_role": brief_role,
                        "model": str(getattr(binding, "model_id", "") or ""),
                        "effort": str(getattr(binding, "effort", "") or ""),
                    },
                )
                budget = self._effective_turn_budget()
                if self._turns_since_budget_checkpoint >= budget:
                    self._write_checkpoint(
                        "turn_budget",
                        persona="orchestrator",
                        wave=wave,
                        tasks_in_flight=[task_id] if task_id else None,
                        next_step=f"Turn budget ({budget}) reached",
                        turns_since_checkpoint=0,
                    )
                    self._turns_since_budget_checkpoint = 0

                if already_halted:
                    ret_code = (
                        (exit_code or 1)
                        if dispatch_res is not None and res_status == "quota_midrun"
                        else exit_code
                    )
                    return ret_code, stdout, stderr, False

                if dispatch_res is not None and res_status == "quota_midrun":
                    if attempt_idx == 0 and allow_quota_midrun_retry:
                        continue
                    return (exit_code or 1), stdout, stderr, False

                return exit_code, stdout, stderr, True

        return 1, "", "quota_midrun retry exhausted", False

    def state_file(self) -> Path:
        """Return the absolute path to the persistent state JSON file."""
        return self.root / ".devtool" / "state" / f"{self.epic_slug}.pipeline.json"

    def load_or_init_state(self) -> PipelineState:
        """Load persistent pipeline state from disk or initialize fresh state."""
        path = self.state_file()
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self.state = PipelineState.from_dict(data)
                    return self.state
            except (json.JSONDecodeError, OSError):
                pass
        self.state = PipelineState(epic_slug=self.epic_slug)
        return self.state

    def save_state(self) -> None:
        """Atomically persist pipeline state with fcntl file locking."""
        path = self.state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_name(f"{path.name}.tmp")

        # Worker threads and the scheduler thread both save; one shared tmp file allows one writer.
        with self._state_file_lock:
            data_str = json.dumps(self.state.to_dict(), indent=2) + "\n"
            with open(tmp_path, "w", encoding="utf-8") as f:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX)
                try:
                    f.write(data_str)
                    f.flush()
                    os.fsync(f.fileno())
                finally:
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)

            tmp_path.replace(path)

    def sync_gate_ledger(
        self,
        gate_num: int,
        approved_text: str,
        by: str = "lifecycle_runner",
    ) -> bool:
        """Record gate milestone approval in .devtool/GATE_LEDGER.md via resume_context.py."""
        script = self.root / "scripts" / "resume_context.py"
        if script.is_file():
            cmd = [
                sys.executable,
                str(script),
                "--gate",
                str(gate_num),
                "--epic",
                self.epic_slug,
                "--approved",
                approved_text,
                "--by",
                by,
            ]
            res = subprocess.run(cmd, cwd=self.root, capture_output=True, check=False)
            return res.returncode == 0
        return self._sync_gate_ledger_fallback(gate_num, approved_text, by)

    def _sync_gate_ledger_fallback(
        self,
        gate_num: int,
        approved_text: str,
        by: str,
    ) -> bool:
        """Append one gate entry to the primary JSONL ledger when no local resume_context.py exists."""
        commit_sha = "unknown"
        try:
            rev_res = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=self.root,
                capture_output=True,
                text=True,
                check=False,
            )
            if rev_res.returncode == 0 and rev_res.stdout.strip():
                commit_sha = rev_res.stdout.strip()
        except OSError:
            commit_sha = "unknown"

        entry: dict[str, object] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "epic": self.epic_slug,
            "gate": int(gate_num),
            "commit": commit_sha,
            "approved": approved_text,
            "deviations": "",
            "by": by,
        }
        try:
            primary_root = _load_full_auto_module().resolve_primary_repo_root(self.root)
            devtool_dir = primary_root / ".devtool"
            rc_mod = _resume_context()
            with rc_mod.gate_ledger_lock(devtool_dir) as handle:
                rc_mod.hydrate_gate_ledger_jsonl_if_needed(devtool_dir)
                raw_jsonl = rc_mod._read_locked_jsonl_text(handle)
                rc_mod._append_jsonl_entries_locked(handle, raw_jsonl, [entry])
            return True
        except OSError:
            return False

    def _base_gate_stop(self) -> bool:
        """Test the base before Wave 1; True means go on. A red check without an owner halts, a base that cannot be read never does."""
        base_gate = _base_gate()
        try:
            state = self.base_gate_run(self.root, self.config.base_branch)
        except (RuntimeError, OSError) as error:
            state = base_gate.BaseState("unknown", detail=str(error))
        try:
            hld_text, task_stems = base_gate.epic_texts(self.root, self.epic_slug)
        except (RuntimeError, OSError):
            hld_text, task_stems = "", []
        line, problems = base_gate.judge(state, hld_text, task_stems)
        print(line)
        if not problems:
            if self.state.halt_reason == "BASE_GATE_RED":
                self.state.halt_reason = None
                self.state.last_error = None
                _state_envelope().clear_pending_decision(self.root, self.epic_slug)
                self.save_state()
            return True
        self._halt_with_decision(
            halt_reason="BASE_GATE_RED",
            checkpoint_event="runner_halted",
            decision_kind="blocker",
            decision_reason="\n".join([line, *problems]),
        )
        self.state.active_stage = StageName.IMPLEMENTATION.value
        self.save_state()
        return False

    def _back_pressure_gate(self) -> bool:
        """Run the back-pressure check once per epic before Stage 3 begins."""
        if self.state.back_pressure_checked:
            return True
        try:
            primary_root = _load_full_auto_module().resolve_primary_repo_root(self.root)
            result = self.back_pressure_eval(primary_root, self.epic_slug)
        except Exception as exc:
            self._halt_with_decision(
                halt_reason="BACK_PRESSURE_STOP",
                checkpoint_event="runner_halted",
                decision_kind="blocker",
                decision_reason=f"{exc}\n{BACK_PRESSURE_ERROR_RECOVERY}",
            )
            self.state.active_stage = StageName.IMPLEMENTATION.value
            self.save_state()
            return False

        line_attr = getattr(result, "line", "")
        line = str(line_attr() if callable(line_attr) else line_attr)
        status = str(getattr(result, "status", "") or "")
        error = str(getattr(result, "error", "") or "")
        released = bool(getattr(result, "released", False))

        should_halt = status not in ("ok", "warn") or (
            self.state.halt_reason == "BACK_PRESSURE_STOP"
            and status == "warn"
            and not released
        )
        if should_halt:
            parts = [line]
            if error:
                parts.append(f"error: {error}")
                parts.append(BACK_PRESSURE_ERROR_RECOVERY)
            else:
                parts.append(BACK_PRESSURE_RECOVERY)
            self._halt_with_decision(
                halt_reason="BACK_PRESSURE_STOP",
                checkpoint_event="runner_halted",
                decision_kind="blocker",
                decision_reason="\n".join(parts),
            )
            self.state.active_stage = StageName.IMPLEMENTATION.value
            self.save_state()
            return False

        print(line)
        self.state.back_pressure_checked = True
        if self.state.halt_reason == "BACK_PRESSURE_STOP":
            self.state.halt_reason = None
            self.state.last_error = None
            _state_envelope().clear_pending_decision(self.root, self.epic_slug)
        self.save_state()
        return True

    def run(
        self,
        resume: bool = False,
        confirm_fixes: bool = False,
        reject_fixes: bool = False,
        reset_stage: str | None = None,
        dry_run: bool = False,
        suppress_intermediate_finish: bool = False,
    ) -> int:
        """Execute autonomous pipeline state transitions."""
        try:
            rc = self._run_stages(
                resume=resume,
                confirm_fixes=confirm_fixes,
                reject_fixes=reject_fixes,
                reset_stage=reset_stage,
                dry_run=dry_run,
                suppress_intermediate_finish=suppress_intermediate_finish,
            )
        except BaseException as exc:
            if not dry_run:
                self._cleanup_armed_on_exception(exc)
            raise
        if dry_run:
            return rc
        return self._ensure_armed_failure_disarmed(rc)

    def _run_stages(
        self,
        *,
        resume: bool = False,
        confirm_fixes: bool = False,
        reject_fixes: bool = False,
        reset_stage: str | None = None,
        dry_run: bool = False,
        suppress_intermediate_finish: bool = False,
    ) -> int:
        """Internal stage transition driver wrapped by `_ensure_armed_failure_disarmed`."""
        if reset_stage:
            self.state.active_stage = reset_stage
            self.save_state()

        if self.state.active_stage == StageName.INITIALIZED.value:
            if not dry_run:
                if self._check_full_auto_ttl_or_halt():
                    return 1
                prog_binding = self.config.resolve_binding("programmer", self.root)
                probe_cli = _persona_config().build_dispatch_argv(
                    prog_binding, "write"
                )[0]
                ok, err = self.dispatcher.probe_model(probe_cli, prog_binding.model_id)
                if not ok:
                    if self._check_full_auto_ttl_or_halt():
                        return 1
                    if self._is_raw_full_auto_armed():
                        self._halt_with_decision(
                            halt_reason="MODEL_UNAVAILABLE",
                            checkpoint_event="model_unavailable",
                            decision_kind="blocker",
                            decision_reason=f"Programmer probe failed: {err}",
                        )
                        return 1
                    self.state.last_error = f"Programmer probe failed: {err}"
                    self.save_state()
                    return 1
            self.state.active_stage = StageName.PRINCIPAL_REVIEW.value
            self.save_state()

        if self.state.active_stage == StageName.PRINCIPAL_REVIEW.value:
            if dry_run:
                print("[DRY-RUN] Would execute Stage 2 Principal Review")
            else:
                if self._check_full_auto_ttl_or_halt():
                    return 1
                ok = self.step_principal_review()
                if not ok:
                    return 1
                if self.state.active_stage in (
                    StageName.HALTED.value,
                    StageName.AWAITING_PRINCIPAL_CONFIRMATION.value,
                ):
                    return 1

        if self.state.active_stage == StageName.AWAITING_PRINCIPAL_CONFIRMATION.value:
            if confirm_fixes:
                with contextlib.suppress(Exception):
                    env = _state_envelope()
                    env.clear_pending_decision(self.root, self.epic_slug)
                    env.update_epic_heartbeat(
                        self.root,
                        self.epic_slug,
                        stage="In progress: Principal Review",
                        sub_step="resumed",
                        last_event="Human confirmed fixes — resumed AUTO MODE",
                    )
                self.state.active_stage = StageName.PRINCIPAL_REVIEW.value
                self.save_state()
                ok = self.step_principal_review()
                if not ok:
                    return 1
            elif reject_fixes:
                self.state.active_stage = StageName.HALTED.value
                self.state.halt_reason = (
                    "Human Architect rejected Principal Review fixes"
                )
                self.save_state()
                return 1
            else:
                print(
                    "Awaiting Human confirmation for Principal Review fixes. Pass --confirm-fixes or --reject-fixes."
                )
                return 0

        if self.state.active_stage == StageName.IMPLEMENTATION.value:
            if dry_run:
                print("[DRY-RUN] Would execute Stage 3 Implementation")
            else:
                if self._check_full_auto_ttl_or_halt():
                    return 1
                if not (self._back_pressure_gate() and self._base_gate_stop()):
                    return 1
                ok = self.step_implementation()
                if not ok:
                    return 1
                if self.state.active_stage == StageName.IMPLEMENTATION.value:
                    if self._check_full_auto_ttl_or_halt():
                        return 1
                    gate4_ok, _ = self.run_gate4(pre_review=True)
                    if not gate4_ok:
                        return 1
                self.state.active_stage = StageName.CROSS_MODEL_REVIEW.value
                self.save_state()

        if self.state.active_stage == StageName.CROSS_MODEL_REVIEW.value:
            if dry_run:
                print("[DRY-RUN] Would execute Stage 3 Cross-Model Review")
            else:
                if self._check_full_auto_ttl_or_halt():
                    return 1
                ok = self.step_cross_model_review()
                if not ok:
                    return 1

        if self.state.active_stage == StageName.AWAITING_FINISH.value:
            if not dry_run and not self._maybe_complete_full_auto_epic():
                return 1
            if not suppress_intermediate_finish:
                report = self.render_final_executive_report()
                print(report)
                print("\n" + "=" * 70)
                print(
                    "🏁 Stage 3 completed. All tasks verified and Gate 4 PASS bound to candidate SHA."
                )
                print(
                    "Candidate readiness for Gate 5 recorded in .devtool/state/<epic>.pipeline.json."
                )
                print(
                    "Proceed to /finishing-a-development-branch to merge to local base branch."
                )
                print("=" * 70 + "\n")
            return 0

        if self.state.active_stage == StageName.HALTED.value:
            print(f"🛑 Pipeline halted: {self.state.halt_reason}")
            return 1

        return 0

    @staticmethod
    def _tail_lines(text: str, limit: int = 25) -> str:
        """Keep at most the trailing `limit` non-empty lines for concise error reporting."""
        return _tail_lines(text, limit)

    def _resolve_script(self, rel_under_skills: str) -> Path | None:
        """Resolve a kit helper script from self.root first, falling back to kit tree."""
        local = self.root / "skills" / rel_under_skills
        if local.is_file():
            return local
        kit = Path(__file__).resolve().parents[3] / rel_under_skills
        if kit.is_file():
            return kit
        return None

    def _load_pool_module(self) -> Any:
        """Dynamically load manage_worker_pool.py module."""
        pool_path = self._resolve_script(
            "dev-implementation/resources/scripts/manage_worker_pool.py"
        )
        if pool_path is None:
            return None
        spec = importlib.util.spec_from_file_location("manage_worker_pool", pool_path)
        if spec is None or spec.loader is None:
            return None
        _worktree_storage()
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def _is_git_repo(self, path: Path | None = None) -> bool:
        """Return True if path (default self.root) is inside a valid git worktree."""
        target = path or self.root
        if not target.is_dir():
            return False
        res = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=target,
            capture_output=True,
            text=True,
            check=False,
        )
        return res.returncode == 0 and res.stdout.strip().lower() == "true"

    def resolve_gate3_order(self) -> list[str]:
        """Auto-calculate Gate 3 task execution order via compute_execution_order.py."""
        script = self._resolve_script(
            "dev-implementation/resources/scripts/compute_execution_order.py"
        )
        if script is None:
            return []
        cmd = [sys.executable, str(script), self.epic_slug]
        res = subprocess.run(
            cmd,
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            return []

        lines = res.stdout.splitlines()
        order: list[str] = []
        in_order_section = False
        task_re = re.compile(r"^\s*\d+\.\s+([a-zA-Z0-9_\-]+)\s+-")

        for line in lines:
            if "Flattened sequential order:" in line:
                in_order_section = True
                continue
            if in_order_section:
                match = task_re.search(line)
                if match:
                    order.append(match.group(1))
                elif line.strip() and not line.startswith(" "):
                    break

        if order:
            self.state.task_order = order
            self.sync_gate_ledger(
                3,
                f"Topological execution order computed and confirmed: {' -> '.join(order)}",
            )
            self.save_state()

        return order

    def _find_task_file(self, task_slug: str, root: Path | None = None) -> Path | None:
        """Locate the task markdown file across known directories."""
        base = root or self.root
        candidates = [
            base / ".devtool" / "features" / f"{task_slug}.md",
            base / ".devtool" / "features" / "done" / f"{task_slug}.md",
            base / ".devtool" / "epic" / self.epic_slug / f"{task_slug}.md",
        ]
        for c in candidates:
            if c.is_file():
                return c
        return None

    def _extract_task_targets(self, task_content: str) -> list[str]:
        """Extract target file paths and optional (Lstart-Lend) line ranges from task markdown."""
        targets_by_path: dict[str, str] = {}
        in_relevant = False
        in_allowed_yaml = False
        line_range_re = re.compile(
            r"`([^`]+)`(?:\s*\((L?\d+(?:\s*[-–]\s*L?\d+)?)\))?|\b([A-Za-z0-9_./-]+\.[A-Za-z0-9]+)\s*\((L?\d+(?:\s*[-–]\s*L?\d+)?)\)"
        )

        for raw_line in task_content.splitlines():
            stripped = raw_line.strip()
            if stripped.startswith("## "):
                heading = stripped[3:].strip().lower()
                in_relevant = any(
                    key in heading
                    for key in ("files", "impact analysis", "blast radius")
                )
                in_allowed_yaml = False
                continue

            if stripped == "Allowed files:":
                in_allowed_yaml = True
                continue

            if in_allowed_yaml and not stripped.startswith("-") and stripped:
                in_allowed_yaml = False

            if not (in_relevant or in_allowed_yaml):
                continue

            for match in line_range_re.finditer(raw_line):
                path_tok = (match.group(1) or match.group(3) or "").strip()
                range_tok = (match.group(2) or match.group(4) or "").strip()
                if (
                    not path_tok
                    or " " in path_tok
                    or path_tok.startswith("-")
                    or not (
                        "/" in path_tok
                        or re.search(r"\.[A-Za-z][A-Za-z0-9]{0,7}$", path_tok)
                    )
                ):
                    continue
                if range_tok and not range_tok.startswith("L"):
                    range_tok = f"L{range_tok}"
                if path_tok not in targets_by_path or range_tok:
                    targets_by_path[path_tok] = (
                        f"{path_tok} ({range_tok})" if range_tok else path_tok
                    )

        return list(targets_by_path.values())

    def _resolve_epic_anchor_rels(self, exec_root: Path) -> list[str]:
        """Resolve English-only epic artefact paths relative to exec_root/self.root."""
        ed = _epic_docs()
        anchors: list[str] = []
        seen: set[str] = set()
        for base in dict.fromkeys([exec_root, self.root]):
            epic_dir = base / ".devtool" / "epic" / self.epic_slug
            if not epic_dir.is_dir():
                continue
            for stem in ("handoff", self.epic_slug, "hld", "bdd_scenarios"):
                doc = ed.resolve_epic_doc(epic_dir, stem)
                if doc is None or doc.name.endswith(".vi.md"):
                    continue
                rel = f".devtool/epic/{self.epic_slug}/{doc.name}"
                if rel not in seen:
                    seen.add(rel)
                    anchors.append(rel)
            for spec_doc in ed.resolve_design_specs(epic_dir):
                if spec_doc.name.endswith(".vi.md"):
                    continue
                rel = f".devtool/epic/{self.epic_slug}/{spec_doc.name}"
                if rel not in seen:
                    seen.add(rel)
                    anchors.append(rel)
        return anchors

    def _render_role_contract_brief(
        self,
        brief_role: str,
        exec_root: Path,
        *,
        review_pass: int = 1,
        pass1_tree_sha: str | None = None,
        task_id: str | None = None,
        delta_base: str | None = None,
    ) -> str:
        """Render canonical persona contract brief via resume_context.render_handoff_prompt."""
        effective_pass = 2 if review_pass >= 2 else 1
        try:
            rc_mod = _resume_context()
            call_kwargs: dict[str, Any] = {
                "epic_dir": self.epic_slug,
                "root": exec_root,
                "brief_role": brief_role,
                "real_home": self.config.real_home,
                "review_pass": effective_pass,
                "pass1_tree_sha": pass1_tree_sha,
            }
            try:
                sig = inspect.signature(rc_mod.render_handoff_prompt)
                accepts_any = any(
                    p.kind == inspect.Parameter.VAR_KEYWORD
                    for p in sig.parameters.values()
                )
                if "task_id" in sig.parameters or accepts_any:
                    call_kwargs["task_id"] = task_id
                if "delta_base" in sig.parameters or accepts_any:
                    call_kwargs["delta_base"] = delta_base
            except (TypeError, ValueError):
                pass
            text = rc_mod.render_handoff_prompt(
                "brief",
                self.epic_slug,
                **call_kwargs,
            )
        except Exception:
            if brief_role == "task-implementer":
                return (
                    "[PERSONA: Role 2.3 Programmer — Senior TDD Software Engineer]\n"
                    f"Task contract (`task-implementer`, task `{task_id or '<task_id>'}`): "
                    "Execute strict TDD (`run_task_checks.py red` -> `run_task_checks.py verify`), "
                    "tick every non-`(Gate 5)` `- [x]` in `## Definition of Done` with brief "
                    "mechanical result notes, confirm `run_task_checks.py status` prints "
                    "`done gate: PASS`, and end with one fenced `json` summary block."
                )
            return ""
        return text.strip()

    def _build_task_prompt(
        self,
        task_slug: str,
        task_file: Path | None,
        exec_root: Path,
    ) -> str:
        """Build a concise path-only Zero-Fluff prompt referencing targeted files and anchors."""
        target_refs: list[str] = []
        task_rel = f".devtool/features/{task_slug}.md"
        if task_file is not None:
            try:
                task_rel = str(task_file.relative_to(exec_root))
            except ValueError:
                try:
                    task_rel = str(task_file.relative_to(self.root))
                except ValueError:
                    task_rel = str(task_file)
            try:
                target_refs = self._extract_task_targets(
                    task_file.read_text(encoding="utf-8")
                )
            except OSError:
                target_refs = []
        epic_task_rel = f".devtool/epic/{self.epic_slug}/{task_slug}.md"
        if any(
            (base / epic_task_rel).is_file()
            for base in dict.fromkeys([exec_root, self.root])
        ):
            task_rel = epic_task_rel

        existing_anchors = self._resolve_epic_anchor_rels(exec_root)
        role_header = self._render_role_contract_brief(
            "task-implementer", exec_root, task_id=task_slug
        )

        lines: list[str] = []
        if role_header:
            lines.append(role_header)
            lines.append("")
        lines.extend(
            [
                f"Implement task `{task_slug}` inside workspace `{exec_root}` using strict TDD (`task-implementer`).",
                f"- Task spec path (read directly bounded): `{task_rel}`",
            ]
        )
        if existing_anchors:
            lines.append("- Design/BDD anchors (paths only):")
            for anchor in existing_anchors:
                lines.append(f"  - `{anchor}`")
        if target_refs:
            lines.append(
                "- Target files & line ranges (read bounded <=150 lines per call):"
            )
            for ref in target_refs:
                lines.append(f"  - `{ref}`")
        lines.extend(
            [
                "- Task contract & verification: Follow Red-Green-Refactor TDD — run "
                f"`run_task_checks.py red {task_rel}` before production edits and "
                f"`run_task_checks.py verify {task_rel}` after final edits, tick every "
                "non-`(Gate 5)` `- [ ]` in `## Definition of Done` to `- [x]` with a brief "
                "mechanical result note, confirm `run_task_checks.py status` prints "
                "`done gate: PASS`, and end your response with one fenced `json` summary "
                "(`task_id`, `slot`, `status`, `head_sha`, `verify`, `changed_files`, "
                "`non_test_modules_changed`, `review_tier`, `labels`, `deviations_from_task`, `finalized`).",
                "- Constraints: Modify ONLY this task's Allowed files. Do not invoke d3nexus:task-observer.",
                "- Output cap (Zero-Fluff): Reply ONLY with modified file paths, pass/fail test counts, and blocking errors (preserve required Gate/verdict/finding lines).",
            ]
        )
        return "\n".join(lines) + "\n"

    def _changed_files_for_gating(
        self,
        exec_root: Path,
        pre_task_sha: str,
        impl_head_sha: str,
        summary: Mapping[str, Any] | None,
    ) -> list[str]:
        """Collect changed file paths via git diff (or working tree / summary fallback)."""
        if self._is_git_repo(exec_root):
            paths: list[str] = []
            diff_ok = False
            if impl_head_sha:
                valid_res = subprocess.run(
                    ["git", "cat-file", "-e", f"{impl_head_sha}^{{commit}}"],
                    cwd=exec_root,
                    capture_output=True,
                    check=False,
                )
                if valid_res.returncode == 0:
                    base_ref = ""
                    if pre_task_sha:
                        if pre_task_sha != impl_head_sha:
                            base_ref = pre_task_sha
                    else:
                        base_check = subprocess.run(
                            [
                                "git",
                                "rev-parse",
                                "--verify",
                                "--quiet",
                                self.config.base_branch,
                            ],
                            cwd=exec_root,
                            capture_output=True,
                            check=False,
                        )
                        if base_check.returncode == 0:
                            base_ref = self.config.base_branch
                    if base_ref:
                        diff_res = subprocess.run(
                            [
                                "git",
                                "diff",
                                "--name-only",
                                f"{base_ref}..{impl_head_sha}",
                            ],
                            cwd=exec_root,
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        if diff_res.returncode == 0:
                            paths.extend(
                                ln.strip()
                                for ln in diff_res.stdout.splitlines()
                                if ln.strip()
                            )
                            diff_ok = True
                    elif pre_task_sha == impl_head_sha:
                        diff_ok = True
            st_res = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=exec_root,
                capture_output=True,
                text=True,
                check=False,
            )
            if st_res.returncode == 0:
                for line in st_res.stdout.splitlines():
                    if len(line) >= 4:
                        rel = line[3:].strip().split(" -> ")[-1].strip('"')
                        if rel and rel not in paths:
                            paths.append(rel)
            if diff_ok or paths:
                return paths

        if isinstance(summary, Mapping) and isinstance(
            summary.get("changed_files"), list
        ):
            return [str(p) for p in summary["changed_files"] if str(p).strip()]
        return []

    def _task_requires_architect_review(
        self,
        task_file: Path | None,
        exec_root: Path,
        pre_task_sha: str,
        impl_head_sha: str,
        summary: Mapping[str, Any] | None,
    ) -> bool:
        """Recompute selective review gating from task frontmatter, deviations, and git diff."""
        review_tier, labels = _parse_task_frontmatter(task_file)
        changed = self._changed_files_for_gating(
            exec_root, pre_task_sha, impl_head_sha, summary
        )
        try:
            charter = project_charter.load_charter(exec_root)
        except project_charter.CharterError:
            charter = None
        return needs_task_review(
            review_tier=review_tier,
            labels=labels,
            changed_paths=changed,
            deviations_from_task=_extract_deviations_from_summary(summary),
            charter=charter,
            is_test=lambda p: not _is_non_test_module(p),
        )

    def _build_task_reviewer_prompt(
        self,
        task_slug: str,
        task_file: Path | None,
        exec_root: Path,
        impl_head_sha: str,
        review_pass: int = 1,
        pass1_tree_sha: str | None = None,
        pass1_blockers: Sequence[Mapping[str, Any]] | None = None,
        deviations: Sequence[str] | None = None,
        pre_task_sha: str | None = None,
    ) -> str:
        """Build read-only Role 2.1 task-reviewer brief for Pass 1 or Pass 2 Delta-Only audit."""
        task_rel = f".devtool/features/{task_slug}.md"
        if task_file is not None:
            try:
                task_rel = str(task_file.relative_to(exec_root))
            except ValueError:
                task_rel = str(task_file)
        anchors = self._resolve_epic_anchor_rels(exec_root)
        anchor_text = ", ".join(anchors) if anchors else "(none)"
        role_header = self._render_role_contract_brief(
            "task-reviewer",
            exec_root,
            review_pass=review_pass,
            pass1_tree_sha=pass1_tree_sha,
            task_id=task_slug,
            delta_base=(pass1_tree_sha if review_pass >= 2 else pre_task_sha) or None,
        )
        header_prefix = f"{role_header}\n\n" if role_header else ""
        deviations_line = (
            f"- Reported deviations_from_task (verify against HLD/BDD/task spec): "
            f"{json.dumps(list(deviations), ensure_ascii=False)}\n"
            if deviations
            else ""
        )
        reviewer_cli = getattr(
            self.config.resolve_binding("ai_architect_reviewer", self.root),
            "cli",
            "",
        )
        agy_plan_guard = (
            f"- {_dispatch_answer().AGY_READ_ONLY_RULE} Inspect ONLY the attached REVIEW "
            "DELTA, `.devtool/epic/*/evidence/<task_id>.json`, and files via read_file/grep.\n"
            if reviewer_cli == "agy"
            else ""
        )
        common = (
            f"{header_prefix}"
            f"You are Role 2.1 AI Architect & Reviewer (`task-reviewer`, read-only).\n"
            f"Review task `{task_slug}` in `{exec_root}` at candidate head_sha `{impl_head_sha}` "
            f"(Pass {review_pass}).\n"
            f"- Task spec: `{task_rel}`\n"
            f"- English SSOT epic docs: {anchor_text}\n"
            f"{deviations_line}"
            f"- Boundaries: Read-only. Do NOT edit files, mark tasks done, or commit.\n"
            f"{agy_plan_guard}"
        )
        if review_pass >= 2:
            sha_ref = (pass1_tree_sha or "").strip() or "<pass1_tree_sha>"
            blockers_json = json.dumps(
                [dict(item) for item in (pass1_blockers or ())],
                ensure_ascii=False,
            )
            if reviewer_cli != "agy":
                scope = (
                    f"`git diff {sha_ref}`, Pass 1 blockers, `run_task_checks.py status`, "
                    "and `check_bdd_traceability.py`"
                )
            elif _REVIEW_DELTA_MARK in role_header:
                scope = (
                    f"the `REVIEW DELTA` section above (`git diff {sha_ref}` against the "
                    "slot's current tree) and Pass 1 blockers"
                )
            else:
                scope = (
                    "Pass 1 blockers, by reading the files they name (no delta is attached, "
                    f"and `git diff {sha_ref}` cannot run in agy plan mode)"
                )
            return (
                f"{common}"
                f"- Scope: Delta-Only Verification — inspect ONLY {scope}.\n"
                f"- Strict Rule: Do NOT introduce new non-regression findings, new edge cases, "
                f"or style nitpicks in Pass 2. Only unresolved Pass 1 blockers or direct regressions "
                f"introduced by Fix Pass 1 (`DIRECT_REGRESSION`) may appear in `blockers`.\n"
                f"- Pass 1 blockers: {blockers_json}\n"
                f'- End with fenced json: `{{"task_id": "{task_slug}", "pass": {review_pass}, '
                f'"verdict": "APPROVED|CHANGES_REQUESTED", "head_sha": "{impl_head_sha}", '
                f'"done_gate": "PASS|FAIL", "blockers": [], "observations": []}}`\n'
            )
        return (
            f"{common}"
            f"- Severity Rubric (Blocker-Only): Report `BLOCKER` defects (`BDD_VIOLATION`, "
            f"`CONTRACT_SCHEMA_VIOLATION`, `RUNTIME_SAFETY`, `OWNERSHIP_ARCHITECTURE_VIOLATION`) "
            f"in `blockers` to return `CHANGES_REQUESTED`. Log minor refinements/style nits as "
            f'`NON_BLOCKING_OBSERVATION` in `observations` with `"verdict": "APPROVED"` '
            f"(legacy `PASS`/`FAIL` remains accepted).\n"
            f'- End with fenced json: `{{"task_id": "{task_slug}", "pass": 1, '
            f'"verdict": "APPROVED|CHANGES_REQUESTED", "head_sha": "{impl_head_sha}", '
            f'"done_gate": "PASS|FAIL", "blockers": [], "observations": []}}`\n'
        )

    def _resolve_task_review_bounds(self) -> tuple[int, int, int]:
        """Return (max_review_passes, max_fix_passes, max_attempts) from persona_config."""
        pc = _persona_config()
        if self.config.real_home is not None:
            max_review_passes, max_fix_passes = pc.resolve_task_review_limits(
                self.root, real_home=self.config.real_home
            )
        else:
            max_review_passes, max_fix_passes = pc.resolve_task_review_limits(self.root)
        max_attempts = max(1, min(int(max_review_passes), int(max_fix_passes) + 1))
        return int(max_review_passes), int(max_fix_passes), max_attempts

    def _resolve_external_review_bounds(self, stage: str) -> int:
        """Return the effective review round cap for 'principal' or cross-model review."""
        if stage in ("principal", StageName.PRINCIPAL_REVIEW.value):
            if self.config.max_principal_review_rounds is not None:
                return int(self.config.max_principal_review_rounds)
            if self.config.max_review_rounds is not None:
                return int(self.config.max_review_rounds)
            limits = _persona_config().resolve_review_limits(
                self.root, real_home=self.config.real_home
            )
            return int(limits.max_principal_review_passes)

        if self.config.max_cross_model_review_rounds is not None:
            return int(self.config.max_cross_model_review_rounds)
        if self.config.max_review_rounds is not None:
            return int(self.config.max_review_rounds)
        limits = _persona_config().resolve_review_limits(
            self.root, real_home=self.config.real_home
        )
        return int(limits.max_cross_model_review_passes)

    def _resolve_review_provider_priority(self) -> list[str]:
        """Return explicit RunnerConfig provider_priority or layered persona_config priority."""
        if self.config.provider_priority:
            return list(self.config.provider_priority)
        review_cfg = _persona_config().resolve_review_config(
            self.root, real_home=self.config.real_home
        )
        return list(review_cfg.provider_priority)

    def _record_or_queue_review_audit_note(
        self,
        task_slug: str,
        exec_root: Path,
        worktree_dir: Path | None,
        entry: dict[str, Any],
    ) -> None:
        """Write and commit an audit note on exec_root directly, or queue for post-merge flush."""
        if worktree_dir is None:
            _manage_worker_pool().append_review_audit_note(
                self.root,
                exec_root,
                self.epic_slug,
                self.epic_slug,
                task_slug,
                entry,
                commit=self._is_git_repo(exec_root),
            )
            return
        with self._audit_notes_lock:
            self._pending_audit_notes.setdefault(task_slug, []).append(entry)

    def _evaluate_task_reviewer_output(
        self,
        task_slug: str,
        impl_head_sha: str,
        rev_code: int,
        rev_out: str,
        rev_err: str,
    ) -> dict[str, Any]:
        """Normalize Role 2.1 task-reviewer stdout and enforce fail-closed mechanical checks."""
        rev_summary = _extract_last_fenced_json(rev_out)
        normalized = (
            _manage_worker_pool().normalize_task_review_payload(rev_summary)
            if rev_summary is not None
            else None
        )
        rev_valid = bool(normalized is not None and normalized.get("valid"))
        rev_verdict = (
            str(normalized.get("verdict") or "").strip().upper()
            if normalized is not None
            else "UNPARSEABLE"
        ) or "UNPARSEABLE"
        rev_sha = str(
            (normalized.get("head_sha") if normalized is not None else None)
            or (rev_summary.get("head_sha") if rev_summary is not None else None)
            or ""
        ).strip()
        rev_done_gate = (
            str(normalized.get("done_gate") or "").strip().upper()
            if normalized is not None
            else ""
        )
        raw_task_id = rev_summary.get("task_id") if rev_summary is not None else None
        rev_task_id_present = raw_task_id is not None
        rev_task_id = str(raw_task_id or "").strip() if rev_task_id_present else ""
        task_id_ok = (not rev_task_id_present) or (rev_task_id == task_slug)

        mechanical_ok = (
            rev_code == 0
            and rev_summary is not None
            and rev_valid
            and rev_done_gate == "PASS"
            and task_id_ok
            and bool(impl_head_sha)
            and rev_sha == impl_head_sha
        )
        blockers: list[dict[str, Any]] = (
            list(normalized.get("blockers") or []) if normalized is not None else []
        )
        observations: list[Any] = (
            list(normalized.get("observations") or []) if normalized is not None else []
        )
        coerced = bool(
            normalized is not None and normalized.get("coerced_from_non_blocking")
        )
        findings_payload: Any = None
        if blockers:
            findings_payload = blockers
        elif rev_summary is not None and rev_summary.get("findings") is not None:
            findings_payload = rev_summary.get("findings")
        findings_text = (
            json.dumps(findings_payload, ensure_ascii=False)
            if findings_payload is not None
            else _tail_lines(rev_err or rev_out, 10)
        )
        combined_raw = f"{rev_out or ''}\n{rev_err or ''}"
        permission_denied_plan_mode = rev_summary is None and bool(
            _dispatch_answer().refusal_line(rev_out or "", rev_err or "")
        )
        if permission_denied_plan_mode:
            retry_note = (
                f"Architect task-reviewer hit permission_denied_plan_mode for head_sha "
                f"'{impl_head_sha}' (agy --sandbox --mode plan auto-denied a tool call with "
                f"empty stdout; details={_tail_lines(combined_raw, 4)})."
            )
        else:
            retry_note = (
                f"Architect task-reviewer did not PASS for head_sha '{impl_head_sha}' "
                f"(verdict={rev_verdict or 'UNPARSEABLE'}, done_gate={rev_done_gate or 'missing'}, "
                f"task_id={rev_task_id or 'none'}, reviewer_sha={rev_sha or 'none'}, "
                f"blockers={findings_text})."
            )
        return {
            "mechanical_ok": mechanical_ok,
            "verdict": rev_verdict,
            "blockers": blockers,
            "observations": observations,
            "coerced": coerced,
            "permission_denied_plan_mode": permission_denied_plan_mode,
            "retry_note": retry_note,
            "usable": rev_summary is not None,
        }

    def _finalize_task_done(
        self,
        task_slug: str,
        exec_root: Path,
        sync_script: Path,
        *,
        commit_title: str,
    ) -> bool:
        """Mark task done via sync_task_status.py and commit changes inside exec_root."""
        if exec_root != self.root and self._is_git_repo(exec_root):
            # A slot that lost its worktree mid-task: git there answers for the enclosing checkout.
            try:
                _manage_worker_pool()._require_own_worktree(exec_root)
            except RuntimeError as exc:
                self.state.last_error = str(exc)
                return False
        if sync_script.is_file():
            sync_kwargs: dict[str, Any] = {
                "cwd": exec_root,
                "capture_output": True,
                "text": True,
                "check": False,
            }
            sync_env = _kit_subprocess_env(sync_script)
            if sync_env is not None:
                sync_kwargs["env"] = sync_env
            sync_res = subprocess.run(
                [sys.executable, "-B", str(sync_script), "task", task_slug, "done"],
                **sync_kwargs,
            )
            if sync_res.returncode != 0:
                raw_err = sync_res.stderr or sync_res.stdout or ""
                if isinstance(raw_err, bytes):
                    raw_err = raw_err.decode("utf-8", errors="replace")
                detail = _tail_lines(str(raw_err), 10) or f"exit={sync_res.returncode}"
                self.state.last_error = (
                    f"sync_task_status failed for {task_slug}: {detail}"
                )
                return False

        if self._is_git_repo(exec_root):
            status_res = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=exec_root,
                capture_output=True,
                text=True,
                check=False,
            )
            if status_res.returncode == 0 and status_res.stdout.strip():
                add_res = subprocess.run(
                    ["git", "add", "-A"],
                    cwd=exec_root,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if add_res.returncode != 0:
                    return False
                commit_res = subprocess.run(
                    ["git", "commit", "-m", commit_title],
                    cwd=exec_root,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if commit_res.returncode != 0:
                    return False
        return True

    def _execute_single_task(
        self,
        task_slug: str,
        worktree_dir: Path | None = None,
        dispatcher: ModelDispatcher | None = None,
        *,
        slot: int | None = None,
        wave: int | None = None,
    ) -> bool:
        """Dispatch headless programmer subprocess for a single task inside `worktree_dir`."""
        exec_root = worktree_dir or self.root
        task_file = self._find_task_file(
            task_slug, root=exec_root
        ) or self._find_task_file(task_slug, root=self.root)
        base_prompt = self._build_task_prompt(task_slug, task_file, exec_root)
        sync_script = (
            exec_root
            / "skills"
            / "dev-implementation"
            / "resources"
            / "scripts"
            / "sync_task_status.py"
        )
        if worktree_dir is None and sync_script.is_file():
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(sync_script),
                    "task",
                    task_slug,
                    "in-progress",
                ],
                cwd=exec_root,
                capture_output=True,
                check=False,
            )

        pre_task_sha = self._git_head_sha(exec_root)
        log_dir = self.root / ".devtool" / "logs" / "tasks"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / f"{task_slug}.log"
        if worktree_dir is not None:
            with self._audit_notes_lock:
                self._pending_audit_notes.pop(task_slug, None)

        _, _, max_attempts = self._resolve_task_review_bounds()
        retry_note = ""
        pass1_tree_sha: str | None = None
        pass1_blockers: list[dict[str, Any]] = []
        pass1_observations: list[Any] = []

        for attempt_idx in range(max_attempts):
            review_pass = attempt_idx + 1
            prompt = (
                base_prompt
                if not retry_note
                else f"{base_prompt}\nReviewer feedback to address:\n{retry_note}\n"
            )
            exit_code, stdout, stderr, disp_ok = self._dispatch_persona(
                "programmer",
                "write",
                prompt,
                brief_role="task-implementer",
                task_id=task_slug,
                slot=slot,
                wave=wave,
                dispatcher=dispatcher,
                log_path=log_dir / f"{task_slug}.pool.log",
            )
            try:
                log_file.write_text(
                    f"=== STDOUT ===\n{stdout}\n=== STDERR ===\n{stderr}\n",
                    encoding="utf-8",
                )
            except OSError:
                pass

            if not disp_ok or exit_code != 0:
                if (
                    disp_ok
                    and exit_code != 0
                    and not self._halted_by_stop
                    and self.state.active_stage != StageName.HALTED.value
                ):
                    detail = _tail_lines(stderr or stdout, 10).strip()
                    if detail:
                        self.state.last_error = detail
                return False

            impl_summary = _extract_last_fenced_json(stdout)
            if impl_summary is not None:
                impl_status = str(impl_summary.get("status") or "").strip().upper()
                if impl_status and impl_status not in {
                    "DONE",
                    "PASS",
                    "READY_FOR_REVIEW",
                }:
                    self.state.last_error = (
                        f"Task {task_slug} returned status '{impl_status}'"
                    )
                    return False
                if "verify" in impl_summary:
                    impl_verify = str(impl_summary.get("verify") or "").strip().upper()
                    if impl_verify != "PASS":
                        self.state.last_error = f"Task {task_slug} returned verify '{impl_verify or 'missing'}'"
                        return False
                impl_head_sha = str(impl_summary.get("head_sha") or "").strip()
                if self._is_git_repo(exec_root):
                    real_head = self._git_head_sha(exec_root)
                    if real_head and impl_head_sha != real_head:
                        self.state.last_error = (
                            f"Task {task_slug} reported head_sha '{impl_head_sha or 'missing'}' "
                            f"!= HEAD '{real_head}'"
                        )
                        return False
            else:
                impl_head_sha = ""
            if not impl_head_sha and self._is_git_repo(exec_root):
                impl_head_sha = self._git_head_sha(exec_root)

            needs_review = self._task_requires_architect_review(
                task_file, exec_root, pre_task_sha, impl_head_sha, impl_summary
            )
            if not needs_review:
                return self._finalize_task_done(
                    task_slug,
                    exec_root,
                    sync_script,
                    commit_title=f"[{self.epic_slug.upper()}] Execute {task_slug}",
                )

            deviations = _extract_deviations_from_summary(impl_summary)
            rev_prompt = self._build_task_reviewer_prompt(
                task_slug,
                task_file,
                exec_root,
                impl_head_sha,
                review_pass=review_pass,
                pass1_tree_sha=pass1_tree_sha,
                pass1_blockers=pass1_blockers,
                deviations=deviations or None,
                pre_task_sha=pre_task_sha,
            )
            retry_log = log_dir / f"{task_slug}.review.retry.log"
            for rev_log in (log_dir / f"{task_slug}.review.log", retry_log):
                rev_code, rev_out, rev_err, rev_disp_ok = self._dispatch_persona(
                    "ai_architect_reviewer",
                    "read-only",
                    rev_prompt,
                    brief_role="task-reviewer",
                    task_id=task_slug,
                    slot=slot,
                    wave=wave,
                    dispatcher=dispatcher,
                    log_path=rev_log,
                )
                if not rev_disp_ok:
                    return False

                eval_res = self._evaluate_task_reviewer_output(
                    task_slug, impl_head_sha, rev_code, rev_out, rev_err
                )
                if eval_res["usable"]:
                    break
                if rev_log == retry_log:
                    if not self._halted_by_stop:
                        self.state.last_error = (
                            f"Task {task_slug} failed Architect task-reviewer verification: "
                            f"{eval_res['retry_note']}"
                        )
                    return False
                why = (
                    "permission_denied_plan_mode"
                    if eval_res["permission_denied_plan_mode"]
                    else "no JSON verdict"
                )
                print(
                    f"[lifecycle-runner] {task_slug}: task-reviewer gave no usable review ({why}); asking it again"
                )
            mechanical_ok = bool(eval_res["mechanical_ok"])
            rev_verdict = str(eval_res["verdict"])
            blockers: list[dict[str, Any]] = eval_res["blockers"]
            observations: list[Any] = eval_res["observations"]
            coerced = bool(eval_res["coerced"])

            if mechanical_ok and rev_verdict == "APPROVED":
                if not self._finalize_task_done(
                    task_slug,
                    exec_root,
                    sync_script,
                    commit_title=(
                        f"[{self.epic_slug.upper()}] Mark {task_slug} done after Architect review"
                    ),
                ):
                    return False
                merged_observations: list[Any]
                if review_pass >= 2 and pass1_observations:
                    combine_fn = getattr(
                        _manage_worker_pool(), "_combine_dedup_observations", None
                    )
                    if callable(combine_fn):
                        merged_observations = list(
                            combine_fn(
                                task_slug,
                                pass1_observations,
                                observations,
                                mode="pass2-complete",
                            )
                        )
                    else:
                        merged_observations = [*pass1_observations, *observations]
                else:
                    merged_observations = list(observations)
                if merged_observations or coerced:
                    event_name = (
                        "coerced_non_blocking_approval"
                        if coerced
                        else f"pass{review_pass}_observations"
                    )
                    self._record_or_queue_review_audit_note(
                        task_slug,
                        exec_root,
                        worktree_dir,
                        {
                            "event": event_name,
                            "task_id": task_slug,
                            "review_pass": review_pass,
                            "head_sha": impl_head_sha,
                            "coerced_from_non_blocking": coerced,
                            "observations": merged_observations,
                        },
                    )
                return True

            if mechanical_ok and review_pass >= max_attempts and review_pass >= 2:
                if not self._finalize_task_done(
                    task_slug,
                    exec_root,
                    sync_script,
                    commit_title=(
                        f"[{self.epic_slug.upper()}] Mark {task_slug} done after Architect review"
                    ),
                ):
                    return False
                residual_obs: list[Any]
                if pass1_observations:
                    combine_fn = getattr(
                        _manage_worker_pool(), "_combine_dedup_observations", None
                    )
                    if callable(combine_fn):
                        residual_obs = list(
                            combine_fn(
                                task_slug,
                                pass1_observations,
                                observations,
                                mode="pass2-complete",
                            )
                        )
                    else:
                        residual_obs = [*pass1_observations, *observations]
                else:
                    residual_obs = list(observations)
                residual_entry: dict[str, Any] = {
                    "event": "pass2_residual_logged_on_cap",
                    "task_id": task_slug,
                    "head_sha": impl_head_sha,
                    "blockers": blockers,
                }
                if residual_obs:
                    residual_entry["observations"] = residual_obs
                self._record_or_queue_review_audit_note(
                    task_slug,
                    exec_root,
                    worktree_dir,
                    residual_entry,
                )
                return True

            if review_pass < max_attempts:
                if review_pass == 1 and self._is_git_repo(exec_root):
                    pass1_tree_sha = _manage_worker_pool().capture_slot_tree_sha(
                        exec_root, self.epic_slug
                    )
                if blockers:
                    pass1_blockers = blockers
                if review_pass == 1 and observations:
                    pass1_observations = list(observations)
            retry_note = str(eval_res["retry_note"])

        if not self._halted_by_stop:
            detail = f": {retry_note}" if retry_note else ""
            self.state.last_error = (
                f"Task {task_slug} failed Architect task-reviewer verification{detail}"
            )
        return False

    def _has_domain_or_critical_conflict(self, text: str) -> bool:
        """Check if review triage indicates critical risks or business/domain conflicts."""
        markers = [
            "domain conflict",
            "business requirement conflict",
            "critical risk",
            "shared_contract_conflict",
            "conflict with shared-contracts",
        ]
        low = text.lower()
        return any(m in low for m in markers)

    def _apply_minor_fixes(
        self,
        round_num: int,
        *,
        expected_revision: int | None = None,
        expected_round_sha: str | None = None,
    ) -> bool:
        """Apply minor review revisions and commit changes."""
        file = self.root / ".devtool" / "epic" / self.epic_slug / "principal_review.md"
        if expected_revision is None and expected_round_sha is None and file.is_file():
            expected_revision, expected_round_sha = _capture_active_round_identity(
                file, round_num
            )
        prompt = (
            f"You are the AI Architect & Reviewer (Role 2.1). Apply minor revisions for Principal Review round {round_num}.\n"
            f"Update the architectural specifications in .devtool/epic/{self.epic_slug}/ to address all minor review findings.\n"
        )
        _, _, _, disp_ok = self._dispatch_persona(
            "ai_architect_reviewer",
            "write",
            prompt,
            brief_role="principal-reviser",
        )
        if not disp_ok:
            return False
        # 1. Commit technical revision edits first
        status_res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if status_res.returncode == 0 and status_res.stdout.strip():
            subprocess.run(["git", "add", "-A"], cwd=self.root, check=False)
            commit_title = f"[{self.epic_slug.upper()}] Apply minor Principal Review revisions round {round_num}"
            subprocess.run(
                ["git", "commit", "-m", commit_title],
                cwd=self.root,
                capture_output=True,
                check=False,
            )

        # 2. Record decision cells citing the fix commit SHA
        rev_res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        sha_short = rev_res.stdout.strip()[:7] if rev_res.returncode == 0 else "unknown"

        rer_mod = _load_external_review_module()
        try:
            with rer_mod.review_target_lock(
                self.root, f"{self.epic_slug}:principal", blocking=True
            ):
                ok_identity, stale_reason = _active_round_identity_matches(
                    file, round_num, expected_revision, expected_round_sha
                )
                if not ok_identity:
                    msg = (
                        f"Stale Principal Review decision write rejected for round {round_num}: "
                        f"{stale_reason}"
                    )
                    self.state.last_error = msg
                    print(f"warning: {msg}", file=sys.stderr)
                    return False
                if file.is_file():
                    content = file.read_text(encoding="utf-8")
                    lines = content.splitlines()
                    in_target_round = False
                    in_raw_output = False
                    fence: tuple[str, int] | None = None
                    new_lines: list[str] = []
                    for line in lines:
                        fence, inside_fence = _advance_markdown_fence(line, fence)
                        stripped = line.strip()
                        if not inside_fence:
                            if heading := _ACTIVE_ROUND_HEADING_RE.match(stripped):
                                in_target_round = int(heading.group(1)) == round_num
                                in_raw_output = False
                            elif _LEVEL2_HEADING_RE.match(stripped):
                                in_target_round = False
                                in_raw_output = False
                        if in_target_round and not inside_fence:
                            if stripped.startswith("Raw output:"):
                                in_raw_output = True
                            if not in_raw_output and re.match(r"^\|\s*\d+\s*\|", line):
                                parts = line.split("|")
                                if len(parts) >= 6:
                                    current_dec = parts[-2].strip()
                                    if not current_dec.startswith(
                                        ("fixed in ", "dismissed: ")
                                    ):
                                        parts[-2] = f" fixed in {sha_short} "
                                        line = "|".join(parts)
                        new_lines.append(line)
                    file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

                # 3. Commit review decisions separately
                dec_status = subprocess.run(
                    ["git", "status", "--porcelain"],
                    cwd=self.root,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if dec_status.returncode == 0 and dec_status.stdout.strip():
                    subprocess.run(
                        ["git", "add", str(file)], cwd=self.root, check=False
                    )
                    commit_title = f"[{self.epic_slug.upper()}] Record Principal Review decisions for round {round_num}"
                    subprocess.run(
                        ["git", "commit", "-m", commit_title],
                        cwd=self.root,
                        capture_output=True,
                        check=False,
                    )
        except rer_mod.ReviewTargetLockError as exc:
            self.state.last_error = str(exc)
            self.save_state()
            print(f"warning: {exc}", file=sys.stderr)
            return False
        return True

    def _apply_aligned_fixes(
        self,
        round_num: int,
        plan_text: str = "",
        *,
        expected_revision: int | None = None,
        expected_round_sha: str | None = None,
    ) -> bool:
        """Apply aligned technical revisions and commit changes."""
        file = self.root / ".devtool" / "epic" / self.epic_slug / "principal_review.md"
        if expected_revision is None and expected_round_sha is None and file.is_file():
            expected_revision, expected_round_sha = _capture_active_round_identity(
                file, round_num
            )
        prompt = (
            f"You are the AI Architect & Reviewer (Role 2.1). Apply aligned technical revisions for Principal Review round {round_num}.\n"
            f"Update the architectural specifications in .devtool/epic/{self.epic_slug}/ to align with verified findings.\n"
        )
        if plan_text.strip():
            prompt += f"\nApproved Arbiter Fix Plan:\n{plan_text.strip()}\n"
        _, _, _, disp_ok = self._dispatch_persona(
            "ai_architect_reviewer",
            "write",
            prompt,
            brief_role="principal-reviser",
        )
        if not disp_ok:
            return False
        # 1. Commit aligned revision edits first
        status_res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if status_res.returncode == 0 and status_res.stdout.strip():
            subprocess.run(["git", "add", "-A"], cwd=self.root, check=False)
            commit_title = f"[{self.epic_slug.upper()}] Apply aligned Principal Review revisions round {round_num}"
            subprocess.run(
                ["git", "commit", "-m", commit_title],
                cwd=self.root,
                capture_output=True,
                check=False,
            )

        self._bind_round_arbiter_decisions_sha(round_num)

        # 2. Record decision cells citing the fix commit SHA
        rev_res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        sha_short = rev_res.stdout.strip()[:7] if rev_res.returncode == 0 else "unknown"

        rer_mod = _load_external_review_module()
        try:
            with rer_mod.review_target_lock(
                self.root, f"{self.epic_slug}:principal", blocking=True
            ):
                ok_identity, stale_reason = _active_round_identity_matches(
                    file, round_num, expected_revision, expected_round_sha
                )
                if not ok_identity:
                    msg = (
                        f"Stale Principal Review decision write rejected for round {round_num}: "
                        f"{stale_reason}"
                    )
                    self.state.last_error = msg
                    print(f"warning: {msg}", file=sys.stderr)
                    return False
                if file.is_file():
                    content = file.read_text(encoding="utf-8")
                    lines = content.splitlines()
                    in_target_round = False
                    in_raw_output = False
                    fence: tuple[str, int] | None = None
                    new_lines: list[str] = []
                    for line in lines:
                        fence, inside_fence = _advance_markdown_fence(line, fence)
                        stripped = line.strip()
                        if not inside_fence:
                            if heading := _ACTIVE_ROUND_HEADING_RE.match(stripped):
                                in_target_round = int(heading.group(1)) == round_num
                                in_raw_output = False
                            elif _LEVEL2_HEADING_RE.match(stripped):
                                in_target_round = False
                                in_raw_output = False
                        if in_target_round and not inside_fence:
                            if stripped.startswith("Raw output:"):
                                in_raw_output = True
                            if not in_raw_output and re.match(r"^\|\s*\d+\s*\|", line):
                                parts = line.split("|")
                                if len(parts) >= 6:
                                    current_dec = parts[-2].strip()
                                    if not current_dec.startswith(
                                        ("fixed in ", "dismissed: ")
                                    ):
                                        parts[-2] = f" fixed in {sha_short} "
                                        line = "|".join(parts)
                        new_lines.append(line)
                    file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

                # 3. Commit review decisions separately
                dec_status = subprocess.run(
                    ["git", "status", "--porcelain"],
                    cwd=self.root,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if dec_status.returncode == 0 and dec_status.stdout.strip():
                    subprocess.run(
                        ["git", "add", str(file)], cwd=self.root, check=False
                    )
                    commit_title = f"[{self.epic_slug.upper()}] Record Principal Review decisions for round {round_num}"
                    subprocess.run(
                        ["git", "commit", "-m", commit_title],
                        cwd=self.root,
                        capture_output=True,
                        check=False,
                    )
        except rer_mod.ReviewTargetLockError as exc:
            self.state.last_error = str(exc)
            self.save_state()
            print(f"warning: {exc}", file=sys.stderr)
            return False
        return True

    def _run_package_epic_revise(self) -> bool:
        """Run initial package_epic.py <epic> or --revise when handoff.md exists, and commit."""
        pkg_script = (
            self.root
            / "skills"
            / "dev-implementation"
            / "resources"
            / "scripts"
            / "package_epic.py"
        )
        if pkg_script.is_file():
            handoff_file = (
                self.root / ".devtool" / "epic" / self.epic_slug / "handoff.md"
            )
            cmd = [sys.executable, str(pkg_script), self.epic_slug]
            if handoff_file.is_file():
                cmd.extend(["--revise", "--reason", "Revise after Principal Review"])
            subprocess.run(cmd, cwd=self.root, capture_output=True, check=False)
        status_res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if status_res.returncode == 0 and status_res.stdout.strip():
            subprocess.run(["git", "add", "-A"], cwd=self.root, check=False)
            commit_title = (
                f"[{self.epic_slug.upper()}] Re-anchor epic packaging and revisions"
            )
            subprocess.run(
                ["git", "commit", "-m", commit_title],
                cwd=self.root,
                capture_output=True,
                check=False,
            )
        return True

    def evaluate_circuit_breakers(
        self,
        stage: str,
        round_num: int,
        triage_stdout: str = "",
    ) -> str | None:
        """Evaluate circuit breaker triggers across review rounds."""
        max_rounds = self._resolve_external_review_bounds(stage)
        content = triage_stdout
        if not content:
            review_script = (
                self.root
                / "skills"
                / "dev-implementation"
                / "resources"
                / "scripts"
                / "run_external_review.py"
            )
            if review_script.is_file():
                triage_cmd = [
                    sys.executable,
                    str(review_script),
                    "triage",
                    "--kind",
                    stage,
                    "--epic-dir",
                    self.epic_slug,
                    "--max-rounds",
                    str(max_rounds),
                ]
                res = subprocess.run(
                    triage_cmd,
                    cwd=self.root,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                content = res.stdout

        if "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)" in content:
            return "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)"
        if "CIRCUIT_BREAKER_HALT (FIX_LOOP)" in content:
            return "CIRCUIT_BREAKER_HALT (FIX_LOOP)"
        if "CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)" in content:
            return "CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)"
        if "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)" in content:
            return "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)"
        if "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)" in content:
            return "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"

        action_match = re.search(
            r"^-\s+\*\*Action\*\*:\s*([^\n]+)", content, re.MULTILINE
        )
        action = action_match.group(1).strip() if action_match else ""
        if action.startswith("CIRCUIT_BREAKER_HALT"):
            return action
        if round_num >= max_rounds and action not in (
            "AUTO_PASS_CLEAN",
            "AUTO_PASS_FINAL_MINOR_SWEEP",
        ):
            findings = self._extract_review_findings(
                stage, round_num, content, armed_mode=False
            )
            if any(
                item.get("severity", "").strip().lower() == "critical"
                for item in findings
            ):
                return "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)"
            if any(
                item.get("severity", "").strip().lower() == "important"
                for item in findings
            ):
                return "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"
            if not findings:
                if re.search(r"\b[1-9]\d*\s+Critical\b", content):
                    return "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)"
                if re.search(r"\b[1-9]\d*\s+Important\b", content):
                    return "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"
        return None

    def _evaluate_armed_circuit_breaker(
        self,
        stage: str,
        round_num: int,
        triage_stdout: str = "",
    ) -> str | None:
        """Evaluate armed circuit breakers from parsed triage Action and open blocking findings."""
        max_rounds = self._resolve_external_review_bounds(stage)
        content = triage_stdout
        if not content:
            review_script = self._resolve_kit_script(
                "skills/dev-implementation/resources/scripts/run_external_review.py"
            )
            if review_script.is_file():
                triage_cmd = [
                    sys.executable,
                    str(review_script),
                    "triage",
                    "--kind",
                    stage,
                    "--epic-dir",
                    self.epic_slug,
                    "--max-rounds",
                    str(max_rounds),
                ]
                res = subprocess.run(
                    triage_cmd,
                    cwd=self.root,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                content = res.stdout

        action_match = re.search(
            r"^-\s+\*\*Action\*\*:\s*([^\n]+)", content, re.MULTILINE
        )
        action = action_match.group(1).strip() if action_match else ""
        if action.startswith("CIRCUIT_BREAKER_HALT"):
            return action
        if round_num >= max_rounds and action not in (
            "AUTO_PASS_CLEAN",
            "AUTO_PASS_FINAL_MINOR_SWEEP",
        ):
            findings = self._extract_review_findings(
                stage, round_num, content, armed_mode=True
            )
            if any(
                item.get("severity", "").strip().lower() == "critical"
                for item in findings
            ):
                return "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)"
            if any(
                item.get("severity", "").strip().lower() == "important"
                for item in findings
            ):
                return "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"
            if not findings:
                if re.search(r"\b[1-9]\d*\s+Critical\b", content):
                    return "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)"
                if re.search(r"\b[1-9]\d*\s+Important\b", content):
                    return "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"
        return None

    def _read_round_metadata(self, kind: str, round_num: int) -> dict[str, str]:
        """Read `- **Key**: value` metadata for `## Round <round_num>` from the review markdown log."""
        filename = "principal_review.md" if kind == "principal" else "review_results.md"
        review_file = self.root / ".devtool" / "epic" / self.epic_slug / filename
        if not review_file.is_file():
            return {}
        try:
            text = review_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return {}
        meta: dict[str, str] = {}
        in_target_header = False
        fence: tuple[str, int] | None = None
        for raw_line in text.splitlines():
            stripped = raw_line.strip()
            fence, in_fence = _advance_markdown_fence(raw_line, fence)
            if in_fence:
                continue
            if heading := _ACTIVE_ROUND_HEADING_RE.match(stripped):
                in_target_header = int(heading.group(1)) == round_num
                continue
            if _LEVEL2_HEADING_RE.match(stripped):
                in_target_header = False
                continue
            if not in_target_header:
                continue
            if stripped.startswith(("Raw output:", "### ", "|")):
                in_target_header = False
                continue
            meta_match = re.match(r"^-\s+\*\*([^*]+)\*\*\s*:\s*(.*)$", stripped)
            if meta_match:
                meta[meta_match.group(1).strip().lower()] = meta_match.group(2).strip()
        return meta

    def _extract_review_round_position(
        self,
        kind: str,
        round_num: int,
        triage_stdout: str,
    ) -> dict[str, Any]:
        """Extract merged Red-Team Position, Strongest-Objection, CLI, SHA, and Critical count."""
        meta = self._read_round_metadata(kind, round_num)

        def _triage_field(pattern: str) -> str:
            match = re.search(pattern, triage_stdout, re.MULTILINE)
            return match.group(1).strip() if match else ""

        raw_pos = meta.get("position") or _triage_field(
            r"^-\s+\*\*Position\*\*:\s*([^\n]+)"
        )
        pos = raw_pos.strip().strip("`").strip().lower()
        if pos in ("no-objection", "no objection"):
            pos = "approve"

        objection = (
            meta.get("strongest-objection")
            or _triage_field(r"^-\s+\*\*Strongest-Objection\*\*:\s*([^\n]+)")
        ).strip()
        provider = (
            meta.get("cli")
            or _triage_field(r"^-\s+\*\*CLI\*\*:\s*([^\n]+)")
            or _triage_field(r"^[•-]\s*Reviewer:\s*([A-Za-z0-9_.-]+)")
        ).strip().strip("`").strip().lower() or "unknown"
        sha = (
            (
                meta.get("sha")
                or _triage_field(r"^-\s+\*\*SHA\*\*:\s*([^\n]+)")
                or _triage_field(r"^[•-]\s*Candidate SHA:\s*([0-9a-fA-F]+)")
                or self._git_head_sha(self.root)
                or "unknown"
            )
            .strip()
            .strip("`")
            .strip()
        )

        findings = self._extract_review_findings(
            kind, round_num, triage_stdout, armed_mode=True
        )
        critical_count = sum(
            1
            for item in findings
            if item.get("severity", "").strip().lower() == "critical"
        )
        if critical_count == 0 and (
            re.search(
                r"^-\s+\*\*Oppose-Hard-Halt\*\*:\s*yes\b",
                triage_stdout,
                re.MULTILINE | re.IGNORECASE,
            )
            or (not findings and re.search(r"\b[1-9]\d*\s+Critical\b", triage_stdout))
        ):
            critical_count = 1

        return {
            "position": pos,
            "strongest_objection": objection,
            "provider": provider,
            "sha": sha,
            "critical_count": critical_count,
        }

    def _handle_armed_review_position(
        self,
        kind: str,
        round_num: int,
        cb: str | None,
        triage_stdout: str,
    ) -> bool:
        """Apply Anti-False-Oppose Guard under armed Full Auto; return True if hard-halted."""
        pos_info = self._extract_review_round_position(kind, round_num, triage_stdout)
        pos = str(pos_info["position"])
        critical_count = int(pos_info["critical_count"])
        if cb == "CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)" or (
            pos == "oppose" and critical_count >= 1
        ):
            stage_label = (
                "Principal Review" if kind == "principal" else "Cross-Model Review"
            )
            crit_n = max(1, critical_count)
            obj = str(pos_info["strongest_objection"] or "none")
            detail = (
                f"External Red-Team reviewer ({pos_info['provider']}) recorded "
                f"Position: oppose with {crit_n} Critical finding(s) in {stage_label} "
                f"round {round_num}. Strongest objection: {obj}."
            )
            self._hard_halt_full_auto(
                "REVIEW_OPPOSE_CRITICAL",
                detail,
                checkpoint_event="full_auto_review_oppose_critical",
            )
            return True
        if pos in ("oppose", "concerns") and critical_count == 0:
            _load_full_auto_module().apply_review_position_outcome(
                self.root,
                self.epic_slug,
                kind=kind,
                round_num=round_num,
                sha=str(pos_info["sha"]),
                position=pos,
                critical_count=0,
                provider=str(pos_info["provider"]),
                strongest_objection=str(pos_info["strongest_objection"]),
            )
        return False

    def prompt_human_principal_fixes(self, triage_summary: str) -> bool:
        """Prompt Human Architect for confirmation when critical/contract conflicts occur."""
        print("\n" + "=" * 70)
        print(
            "⚠️ [HUMAN CHECKPOINT] Principal Review requires confirmation for critical or domain conflicts:"
        )
        print(triage_summary)
        print("=" * 70 + "\n")
        if sys.stdin.isatty():
            try:
                ans = (
                    input("Confirm and proceed with proposed fixes? [y/N]: ")
                    .strip()
                    .lower()
                )
                return ans in ("y", "yes")
            except (EOFError, KeyboardInterrupt):
                return False
        return False

    def step_principal_review(self) -> bool:
        """Execute Stage 2 Principal Review automation with selective human stop."""
        self.state.active_stage = StageName.PRINCIPAL_REVIEW.value
        if self._check_full_auto_ttl_or_halt():
            return False
        review_script = (
            self.root
            / "skills"
            / "dev-implementation"
            / "resources"
            / "scripts"
            / "run_external_review.py"
        )

        max_rounds = self._resolve_external_review_bounds("principal")
        in_arbiter_extra_round = self._has_pending_arbiter_extra_round(
            "principal", max_rounds
        )
        effective_max_rounds = max_rounds + 1 if in_arbiter_extra_round else max_rounds
        priority = self._resolve_review_provider_priority()

        while self.state.principal_round < effective_max_rounds:
            halted, was_armed = self._refresh_full_auto_armed_or_halt()
            if halted:
                return False
            self.state.principal_round += 1
            round_num = self.state.principal_round
            self.save_state()

            cmd = [
                sys.executable,
                str(review_script),
                "run",
                "--kind",
                "principal",
                "--epic-dir",
                self.epic_slug,
                "--base",
                self.config.base_branch,
                "--auto-quota",
                "--max-rounds",
                str(max_rounds),
            ]
            if in_arbiter_extra_round:
                cmd.append("--force")
            review_idle = _effective_review_idle_timeout(
                self.config.idle_timeout_seconds
            )
            cmd.extend(
                ["--idle-timeout", "0" if review_idle <= 0 else str(review_idle)]
            )
            if priority:
                cmd.extend(["--provider-priority", ",".join(priority)])
            rounds_before = self._recorded_review_rounds("principal")
            review_env = inject_worktree_kit_env(os.environ, self.root)
            review_res = subprocess.run(
                cmd,
                cwd=self.root,
                env=review_env,
                capture_output=True,
                text=True,
                check=False,
            )
            if self._handle_review_run_failure("principal", review_res, rounds_before):
                return False
            if in_arbiter_extra_round and round_num > max_rounds:
                self._set_pending_arbiter_extra_round("principal", False)

            triage_cmd = [
                sys.executable,
                str(review_script),
                "triage",
                "--kind",
                "principal",
                "--epic-dir",
                self.epic_slug,
                "--max-rounds",
                str(max_rounds),
            ]
            triage_res = subprocess.run(
                triage_cmd, cwd=self.root, capture_output=True, text=True, check=False
            )
            triage_stdout = triage_res.stdout
            pr_artifact = (
                self.root / ".devtool" / "epic" / self.epic_slug / "principal_review.md"
            )
            pr_expected_rev, pr_expected_sha = (
                _capture_active_round_identity(pr_artifact, round_num)
                if pr_artifact.is_file()
                else (None, None)
            )
            halted, is_armed = self._refresh_full_auto_armed_or_halt()
            if halted:
                return False

            cb = (
                self._evaluate_armed_circuit_breaker(
                    "principal", round_num, triage_stdout=triage_stdout
                )
                if (is_armed or was_armed or in_arbiter_extra_round)
                else self.evaluate_circuit_breakers(
                    "principal", round_num, triage_stdout=triage_stdout
                )
            )
            if is_armed and self._handle_armed_review_position(
                "principal", round_num, cb, triage_stdout
            ):
                return False
            if cb:
                if not is_armed:
                    if was_armed or in_arbiter_extra_round:
                        self._halt_on_mid_review_disarm(
                            "principal_review", round_num, halt_code=cb
                        )
                        return False
                    self.state.active_stage = StageName.HALTED.value
                    self.state.halt_reason = cb
                    self.save_state()
                    print(f"\n🛑 {cb}\n")
                    return False

                fam = _load_full_auto_module()
                if in_arbiter_extra_round or round_num > max_rounds:
                    self._hard_halt_full_auto(
                        "PIVOT_EXHAUSTED_FIX_LOOP",
                        f"Principal Review circuit breaker ({cb}) persisted after post-Round-{max_rounds} Arbiter Convergence Pass (Round {round_num}).",
                    )
                    return False
                if round_num >= max_rounds:
                    if not fam.consume_arbiter_extra_round(self.root, self.epic_slug):
                        self._hard_halt_full_auto(
                            "PIVOT_EXHAUSTED_FIX_LOOP",
                            f"Critical Principal Review finding(s) persisted after post-Round-{max_rounds} Arbiter Convergence Pass (Round {round_num}, {cb}).",
                        )
                        return False
                    effective_max_rounds = max_rounds + 1
                    in_arbiter_extra_round = True

                plan_status, criteria, plan_md = self._draft_fix_plan(
                    round_num,
                    triage_stdout,
                    full_auto_arbiter=True,
                    stage_name="principal_review",
                    circuit_breaker_trigger=cb,
                )
                if plan_status == "HALTED":
                    return False
                if plan_status in {"HARD_HALT", "ESCALATE"}:
                    halt_code = criteria[0] if criteria else "TIER1_CRITICAL_CONFLICT"
                    self._hard_halt_full_auto(
                        halt_code,
                        plan_md
                        or f"Role 2.1 Arbiter hard-halted Principal Review round {round_num} ({cb}).",
                        raw_criteria=criteria,
                    )
                    return False

                halted, still_armed = self._refresh_full_auto_armed_or_halt()
                if halted:
                    return False
                if not still_armed:
                    self._halt_on_mid_review_disarm(
                        "principal_review", round_num, halt_code=cb
                    )
                    return False

                self._emit_review_phase_status("principal", "fixing", round_num)
                if not _call_with_round_identity(
                    self._apply_aligned_fixes,
                    round_num,
                    plan_text=plan_md,
                    expected_revision=pr_expected_rev,
                    expected_round_sha=pr_expected_sha,
                ):
                    self.save_state()
                    return False
                if in_arbiter_extra_round and round_num == max_rounds:
                    self._set_pending_arbiter_extra_round("principal", True)
                self._emit_review_phase_status("principal", "verifying", round_num)
                continue

            action_match = re.search(r"-\s+\*\*Action\*\*:\s*([^\n]+)", triage_stdout)
            action = action_match.group(1).strip() if action_match else ""

            if action == "AUTO_PASS_CLEAN":
                if in_arbiter_extra_round and not is_armed:
                    self._halt_on_mid_review_disarm("principal_review", round_num)
                    return False
                print("AUTO_PASS_CLEAN: 0 findings")
                self._run_package_epic_revise()
                self.state.active_stage = StageName.IMPLEMENTATION.value
                self.save_state()
                return True

            if action == "AUTO_PASS_FINAL_MINOR_SWEEP":
                halted, is_armed = self._refresh_full_auto_armed_or_halt()
                if halted:
                    return False
                if (was_armed or in_arbiter_extra_round) and not is_armed:
                    self._halt_on_mid_review_disarm("principal_review", round_num)
                    return False
                print(
                    "AUTO_PASS_FINAL_MINOR_SWEEP: 0 Critical and 0 Important findings"
                )
                if not _call_with_round_identity(
                    self._apply_minor_fixes,
                    round_num,
                    expected_revision=pr_expected_rev,
                    expected_round_sha=pr_expected_sha,
                ):
                    self.save_state()
                    return False
                self._run_package_epic_revise()
                self.state.active_stage = StageName.IMPLEMENTATION.value
                self.save_state()
                return True

            if action == "AUTO_PASS_FINAL_SWEEP":
                halted, is_armed = self._refresh_full_auto_armed_or_halt()
                if halted:
                    return False
                if (was_armed or in_arbiter_extra_round) and not is_armed:
                    self._halt_on_mid_review_disarm("principal_review", round_num)
                    return False
                print("AUTO_PASS_FINAL_SWEEP: Final review round sweep")
                self._emit_review_phase_status("principal", "fixing", round_num)
                if not _call_with_round_identity(
                    self._apply_aligned_fixes,
                    round_num,
                    expected_revision=pr_expected_rev,
                    expected_round_sha=pr_expected_sha,
                ):
                    self.save_state()
                    return False
                self._emit_review_phase_status("principal", "verifying", round_num)
                self._run_package_epic_revise()
                self.state.active_stage = StageName.IMPLEMENTATION.value
                self.save_state()
                return True

            if action == "AUTO_FIX_ELIGIBLE":
                halted, is_armed = self._refresh_full_auto_armed_or_halt()
                if halted:
                    return False
                if (was_armed or in_arbiter_extra_round) and not is_armed:
                    self._halt_on_mid_review_disarm("principal_review", round_num)
                    return False
                arbiter_plan = ""
                if self._has_domain_or_critical_conflict(triage_stdout):
                    if is_armed:
                        plan_status, criteria, plan_md = self._draft_fix_plan(
                            round_num,
                            triage_stdout,
                            full_auto_arbiter=True,
                            stage_name="principal_review",
                            circuit_breaker_trigger="DOMAIN_OR_CRITICAL_CONFLICT",
                        )
                        if plan_status == "HALTED":
                            return False
                        if plan_status in {"HARD_HALT", "ESCALATE"}:
                            halt_code = (
                                criteria[0] if criteria else "TIER1_CRITICAL_CONFLICT"
                            )
                            self._hard_halt_full_auto(
                                halt_code,
                                plan_md
                                or f"Role 2.1 Arbiter hard-halted Principal Review conflict in round {round_num}.",
                                raw_criteria=criteria,
                            )
                            return False
                        arbiter_plan = plan_md
                    else:
                        proposal_file = (
                            self.root
                            / ".devtool"
                            / "epic"
                            / self.epic_slug
                            / f"principal_fix_proposal_round{round_num}.md"
                        )
                        proposal_file.parent.mkdir(parents=True, exist_ok=True)
                        proposal_file.write_text(triage_stdout, encoding="utf-8")
                        self.state.active_stage = (
                            StageName.AWAITING_PRINCIPAL_CONFIRMATION.value
                        )
                        self.save_state()
                        confirmed = self.prompt_human_principal_fixes(triage_stdout)
                        if not confirmed:
                            return False
                        self.state.active_stage = StageName.PRINCIPAL_REVIEW.value
                        self.save_state()

                halted, still_armed = self._refresh_full_auto_armed_or_halt()
                if halted:
                    return False
                if (was_armed or in_arbiter_extra_round) and not still_armed:
                    self._halt_on_mid_review_disarm("principal_review", round_num)
                    return False
                self._emit_review_phase_status("principal", "fixing", round_num)
                if not _call_with_round_identity(
                    self._apply_aligned_fixes,
                    round_num,
                    plan_text=arbiter_plan,
                    expected_revision=pr_expected_rev,
                    expected_round_sha=pr_expected_sha,
                ):
                    self.save_state()
                    return False
                self._emit_review_phase_status("principal", "verifying", round_num)

        if self._is_raw_full_auto_armed() or in_arbiter_extra_round:
            self._hard_halt_full_auto(
                "PIVOT_EXHAUSTED_FIX_LOOP",
                f"Principal Review exhausted max rounds ({effective_max_rounds}) with unresolved Critical findings.",
            )
            return False

        self.state.active_stage = StageName.HALTED.value
        self.state.halt_reason = "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)"
        self.save_state()
        return False

    def _compute_parallel_batches(self) -> list[list[str]]:
        """Compute DAG wave batches via compute_execution_order.py --parallel --json."""
        script = self._resolve_script(
            "dev-implementation/resources/scripts/compute_execution_order.py"
        )
        if script is not None:
            cmd = [
                sys.executable,
                str(script),
                self.epic_slug,
                "--parallel",
                "--pool-size",
                "2",
                "--json",
            ]
            res = subprocess.run(
                cmd, cwd=self.root, capture_output=True, text=True, check=False
            )
            if res.returncode == 0 and res.stdout.strip():
                try:
                    payload = json.loads(res.stdout)
                    parallel_batches = payload.get("parallel_batches", [])
                    batches: list[list[str]] = []
                    for layer in parallel_batches:
                        if isinstance(layer, list):
                            for batch in layer:
                                if isinstance(batch, list) and batch:
                                    batches.append([str(t) for t in batch])
                    if batches:
                        flat = [t for batch in batches for t in batch]
                        if not self.state.task_order:
                            self.state.task_order = flat
                            self.sync_gate_ledger(
                                3,
                                f"Topological execution order computed and confirmed: {' -> '.join(flat)}",
                            )
                            self.save_state()
                        return batches
                except (json.JSONDecodeError, TypeError, ValueError):
                    pass

        if not self.state.task_order:
            self.resolve_gate3_order()
        return [[t] for t in self.state.task_order]

    def _resolve_epic_base_ref(self, repo_root: Path, epic_wt: Path) -> str:
        """Resolve git base ref for pool slot creation and wave sync."""
        epic_branch = f"epic/{self.epic_slug}"
        verify_epic = subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", epic_branch],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if verify_epic.returncode == 0:
            return epic_branch
        head_res = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=epic_wt if epic_wt.is_dir() else repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        branch = head_res.stdout.strip() if head_res.returncode == 0 else ""
        if branch and branch != "HEAD":
            return branch
        return "HEAD"

    def _load_dag_plan(
        self,
    ) -> tuple[list[str], dict[str, dict[str, Any]]] | None:
        """Load full topological task order and per-task dependency/allowed_files metadata."""
        script = self._resolve_script(
            "dev-implementation/resources/scripts/compute_execution_order.py"
        )
        if script is None:
            return None
        cmd = [
            sys.executable,
            str(script),
            self.epic_slug,
            "--parallel",
            "--pool-size",
            "2",
            "--json",
        ]
        res = subprocess.run(
            cmd, cwd=self.root, capture_output=True, text=True, check=False
        )
        if res.returncode != 0 or not res.stdout.strip():
            return None
        try:
            payload = json.loads(res.stdout)
        except json.JSONDecodeError:
            return None
        raw_tasks = payload.get("tasks")
        raw_layers = payload.get("layers")
        if not isinstance(raw_tasks, Mapping) or not raw_tasks:
            return None

        ordered: list[str] = []
        if isinstance(raw_layers, list):
            for layer in raw_layers:
                if isinstance(layer, list):
                    for tid in layer:
                        s_tid = str(tid)
                        if s_tid in raw_tasks and s_tid not in ordered:
                            ordered.append(s_tid)
        for tid in raw_tasks:
            s_tid = str(tid)
            if s_tid not in ordered:
                ordered.append(s_tid)
        if not ordered:
            return None

        if not self.state.task_order:
            self.state.task_order = list(ordered)
            self.sync_gate_ledger(
                3,
                f"Topological execution order computed and confirmed: {' -> '.join(ordered)}",
            )
            self.save_state()

        tasks_meta: dict[str, dict[str, Any]] = {}
        for tid in ordered:
            meta = raw_tasks.get(tid, {})
            if not isinstance(meta, Mapping):
                meta = {}
            tasks_meta[tid] = {
                "status": str(meta.get("status") or "todo"),
                "blockers": [str(b) for b in (meta.get("blockers") or []) if str(b)],
                "allowed_files": [
                    str(f) for f in (meta.get("allowed_files") or []) if str(f)
                ],
            }
        return ordered, tasks_meta

    def _sync_slot_idle(
        self,
        pool_mod: Any,
        repo_root: Path,
        slot_idx: int,
        epic_branch: str,
        *,
        reset_worktree: bool,
        status: str = "idle",
        task_id: str | None = None,
    ) -> None:
        """Mark a pool slot idle/failed, preserving dirty worktree state on failure when reset_worktree=False."""
        kwargs: dict[str, Any] = {
            "slot": slot_idx,
            "base_ref": epic_branch,
            "status": status,
        }
        try:
            sig = inspect.signature(pool_mod.sync_slot)
            has_varkw = any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
            )
            if "reset_worktree" in sig.parameters or has_varkw:
                kwargs["reset_worktree"] = reset_worktree
            if task_id is not None and ("task_id" in sig.parameters or has_varkw):
                kwargs["task_id"] = task_id
        except (TypeError, ValueError):
            kwargs["reset_worktree"] = reset_worktree
            if task_id is not None:
                kwargs["task_id"] = task_id
        if _accepts_keyword(pool_mod.sync_slot, "real_home"):
            kwargs["real_home"] = self.config.real_home
        pool_mod.sync_slot(
            repo_root,
            self.epic_slug,
            self.epic_slug,
            **kwargs,
        )

    def _record_task_failure_error(
        self,
        task_slug: str,
        slot_path: Path | None = None,
        *,
        detail: str | None = None,
    ) -> None:
        """Record task failure in self.state.last_error while preserving prior specific diagnostics and slot path."""
        prior = (self.state.last_error or "").strip()
        if detail and detail not in prior:
            prior = f"{prior}; {detail}" if prior else detail
        prefix = f"Task execution failed: {task_slug}"
        if prior and not prior.startswith(prefix):
            msg = f"{prefix} — {prior}"
        elif prior:
            msg = prior
        else:
            msg = prefix
        if slot_path is not None and str(slot_path) not in msg:
            msg = f"{msg}; slot preserved: {slot_path}"
        self.state.last_error = msg
        self.save_state()

    def _find_preserved_failed_slot(
        self,
        pool_mod: Any,
        repo_root: Path,
        epic_branch: str,
        pool_size: int,
    ) -> tuple[int, Path, str | None, str | None] | None:
        """Return `(slot_idx, slot_path, task_id, state_note)` for a slot `init_slots` must not reset.

        A slot may be reset only when its heartbeat entry records a resettable status or it holds
        no dirty or unmerged work. An unreadable heartbeat or a missing or invalid entry counts as
        unknown; `state_note` says why the slot's state is unknown.
        """
        slots_reader = getattr(pool_mod, "_active_tasks_from_heartbeat", None)
        if not callable(slots_reader):
            return None
        read_note: str | None = None
        try:
            existing_slots: Any = slots_reader(repo_root, self.epic_slug)
        except Exception as exc:
            existing_slots = {}
            read_note = f"heartbeat unreadable: {exc}"
        if not isinstance(existing_slots, Mapping):
            existing_slots = {}
        dirty_checker = getattr(pool_mod, "_slot_has_dirty_or_unmerged_work", None)
        for slot_idx in range(1, pool_size + 1):
            raw_entry = existing_slots.get(f"slot-{slot_idx}") or existing_slots.get(
                str(slot_idx)
            )
            state_note: str | None = None
            if isinstance(raw_entry, Mapping):
                slot_status = str(raw_entry.get("status") or "").strip().lower()
                preserved_flag = bool(raw_entry.get("preserved_failed", False))
                if (
                    slot_status in ("idle", "working", "review", "initializing")
                    and not preserved_flag
                ):
                    continue
                if slot_status != "failed" and not preserved_flag:
                    state_note = f"invalid heartbeat status {slot_status!r}"
            else:
                state_note = read_note or "no heartbeat entry"
            slot_path = pool_mod.get_slot_path(repo_root, self.epic_slug, slot_idx)
            if not slot_path.is_dir():
                continue
            if (
                state_note is not None
                and _worktree_storage().ghost_reason(slot_path) is not None
            ):
                continue
            if callable(dirty_checker):
                has_work = bool(dirty_checker(slot_path, epic_branch))
            else:
                st = subprocess.run(
                    ["git", "status", "--porcelain"],
                    cwd=slot_path,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                has_work = st.returncode != 0 or bool(st.stdout.strip())
            if has_work:
                raw_tid = (
                    raw_entry.get("task_id") if isinstance(raw_entry, Mapping) else None
                )
                tid = str(raw_tid).strip() if raw_tid else None
                return slot_idx, slot_path, tid, state_note
        return None

    def _halt_on_preserved_failed_slot(
        self,
        slot_idx: int,
        slot_path: Path,
        failed_task_id: str | None,
        state_note: str | None = None,
    ) -> None:
        """Preserve existing diagnostics and record SLOT_PRESERVED_FAILED before init_slots can wipe a dirty slot."""
        prior = (self.state.last_error or "").strip()
        slot_note = f"SLOT_PRESERVED_FAILED: slot {slot_idx} preserved: {slot_path}"
        if state_note:
            slot_note = f"{slot_note} ({state_note})"
        if prior:
            if str(slot_path) not in prior:
                self.state.last_error = f"{prior}; {slot_note}"
            elif "SLOT_PRESERVED_FAILED" not in prior:
                self.state.last_error = f"{prior} ({slot_note})"
        else:
            label = failed_task_id or self.epic_slug
            self.state.last_error = f"Task execution failed: {label} — {slot_note}"
        self.save_state()

    def _init_pool_slots(
        self,
        pool_mod: Any,
        repo_root: Path,
        epic_wt: Path,
        epic_branch: str,
        pool_size: int,
    ) -> bool:
        """Initialise pool slots unless one holds work to preserve or is in use; return False after recording why."""
        try:
            sweep = getattr(pool_mod, "sweep_slot_orphans", None)
            if callable(sweep):
                sweep(
                    repo_root,
                    self.epic_slug,
                    pool_size,
                    real_home=self.config.real_home,
                )
            preserved = self._find_preserved_failed_slot(
                pool_mod, repo_root, epic_branch, pool_size
            )
            if preserved is not None:
                self._halt_on_preserved_failed_slot(*preserved)
                return False
            init_kwargs: dict[str, Any] = {}
            if _accepts_keyword(pool_mod.init_slots, "real_home"):
                init_kwargs["real_home"] = self.config.real_home
            pool_mod.init_slots(
                repo_root,
                self.epic_slug,
                self.epic_slug,
                pool_size=pool_size,
                base_ref=epic_branch,
                epic_worktree_root=epic_wt,
                **init_kwargs,
            )
        except _worktree_storage().DiskBudgetError as exc:
            self._halt_low_disk(exc.budget, context="during worker pool init")
            return False
        except RuntimeError as exc:
            if getattr(exc, "code", None) not in ("SLOT_PRESERVED_FAILED", "SLOT_BUSY"):
                raise
            prior = (self.state.last_error or "").strip()
            self.state.last_error = f"{prior}; {exc}" if prior else str(exc)
            self.save_state()
            return False
        return True

    def _make_slot_dispatcher(self, slot_path: Path) -> ModelDispatcher:
        """Construct a slot-bound ModelDispatcher unless instance dispatcher was monkeypatched."""
        if (
            not isinstance(self.dispatcher, ModelDispatcher)
            or "dispatch" in self.dispatcher.__dict__
        ):
            return self.dispatcher
        return ModelDispatcher(
            worktree_dir=slot_path,
            timeout_seconds=self.config.timeout_seconds,
            idle_timeout_seconds=self.config.idle_timeout_seconds,
            real_home=self.dispatcher.real_home,
            pool_dispatcher=self.dispatcher.pool_dispatcher,
        )

    def _wave_personas(self, batch: Sequence[str]) -> tuple[str, ...]:
        """Return persona bindings required before executing a wave."""
        for task_slug in batch:
            task_file = self._find_task_file(task_slug)
            review_tier, labels = _parse_task_frontmatter(task_file)
            if needs_task_review(
                review_tier=review_tier,
                labels=labels,
                changed_paths=(),
            ):
                return ("orchestrator", "programmer", "ai_architect_reviewer")
        return ("orchestrator", "programmer")

    def _sync_slot_for_task(
        self,
        pool_mod: Any,
        repo_root: Path,
        slot_idx: int,
        base_ref: str,
        task_id: str,
        wave: int | None,
    ) -> bool:
        """Reset a slot for `task_id` and stamp it with this runner's pid.

        The pid marks the `working` status as one whose writer can die mid-task, so a later
        reset or `init` judges the slot by its real git state instead of trusting the status.
        """
        kwargs: dict[str, Any] = {
            "slot": slot_idx,
            "base_ref": base_ref,
            "task_id": task_id,
            "active_wave": wave,
            "status": "working",
        }
        try:
            sig = inspect.signature(pool_mod.sync_slot)
            accepts_pid = "runner_pid" in sig.parameters or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
            )
        except (TypeError, ValueError):
            accepts_pid = False
        if accepts_pid:
            kwargs["runner_pid"] = os.getpid()
        if _accepts_keyword(pool_mod.sync_slot, "real_home"):
            kwargs["real_home"] = self.config.real_home
        return pool_mod.sync_slot(repo_root, self.epic_slug, self.epic_slug, **kwargs)

    def _run_task_in_slot(
        self,
        pool_mod: Any,
        repo_root: Path,
        slot_idx: int,
        task_slug: str,
        wave: int | None,
    ) -> _SlotOutcome:
        """Run one task in its pool slot; any exception, even KeyboardInterrupt or SystemExit, becomes the outcome.

        The scheduler records every slot first and re-raises the exception afterwards.
        """
        try:
            slot_path = pool_mod.get_slot_path(repo_root, self.epic_slug, slot_idx)
            ok = self._execute_single_task(
                task_slug,
                worktree_dir=slot_path,
                dispatcher=self._make_slot_dispatcher(slot_path),
                slot=slot_idx,
                wave=wave,
            )
        except BaseException as exc:
            return _SlotOutcome(slot_idx, task_slug, False, exc)
        return _SlotOutcome(slot_idx, task_slug, bool(ok))

    def _settle_slot_outcome(
        self,
        pool_mod: Any,
        repo_root: Path,
        epic_wt: Path,
        epic_branch: str,
        outcome: _SlotOutcome,
        *,
        wave: int | None,
        merge_lock: threading.Lock,
    ) -> bool:
        """Record one finished slot: merge a success, or mark the slot failed and keep its work.

        Return True only when the task merged; every other path leaves the slot `failed`.
        """
        slot_idx, task_slug = outcome.slot_idx, outcome.task_slug
        slot_path = pool_mod.get_slot_path(repo_root, self.epic_slug, slot_idx)
        if outcome.ok:
            with merge_lock:
                merged = pool_mod.merge_slot(
                    repo_root,
                    self.epic_slug,
                    self.epic_slug,
                    slot=slot_idx,
                    task_id=task_slug,
                    epic_worktree_root=epic_wt,
                    active_wave=wave,
                )
                with self._audit_notes_lock:
                    pending_notes = self._pending_audit_notes.pop(task_slug, [])
                if merged and pending_notes:
                    append_fn = (
                        getattr(pool_mod, "append_review_audit_note", None)
                        or _manage_worker_pool().append_review_audit_note
                    )
                    for audit_entry in pending_notes:
                        append_fn(
                            repo_root,
                            epic_wt,
                            self.epic_slug,
                            self.epic_slug,
                            task_slug,
                            audit_entry,
                            commit=True,
                        )
            if merged:
                if task_slug not in self.state.completed_tasks:
                    self.state.completed_tasks.append(task_slug)
                self.save_state()
                return True
            self._sync_slot_idle(
                pool_mod,
                repo_root,
                slot_idx,
                epic_branch,
                reset_worktree=False,
                status="failed",
                task_id=task_slug,
            )
            self.state.last_error = (
                f"Slot {slot_idx} merge failed for task {task_slug}; "
                f"slot preserved: {slot_path}"
            )
            self.save_state()
            return False
        with self._audit_notes_lock:
            self._pending_audit_notes.pop(task_slug, None)
        self._sync_slot_idle(
            pool_mod,
            repo_root,
            slot_idx,
            epic_branch,
            reset_worktree=False,
            status="failed",
            task_id=task_slug,
        )
        if (
            not self._halted_by_stop
            and self.state.active_stage != StageName.HALTED.value
        ):
            self._record_task_failure_error(
                task_slug,
                slot_path=slot_path,
                detail=(
                    f"{task_slug} raised {_exception_detail(outcome.error)}"
                    if outcome.error is not None
                    else None
                ),
            )
        return False

    def _run_pool_batch(
        self,
        pool_mod: Any,
        repo_root: Path,
        epic_wt: Path,
        epic_branch: str,
        pending_batch: list[str],
        wave_num: int | None = None,
    ) -> bool:
        """Execute one DAG wave batch across isolated pool slots and serialize merges.

        Every worker is awaited and recorded before this returns or re-raises: successes merge,
        and failed, raising or interrupted workers leave their slot `failed` with its work kept.
        """
        for slot_idx, task_slug in enumerate(pending_batch, start=1):
            try:
                synced_ok = self._sync_slot_for_task(
                    pool_mod, repo_root, slot_idx, epic_branch, task_slug, wave_num
                )
            except Exception as exc:
                slot_path = pool_mod.get_slot_path(repo_root, self.epic_slug, slot_idx)
                prior = (self.state.last_error or "").strip()
                detail = str(exc)
                if prior and prior not in detail:
                    self.state.last_error = (
                        f"{prior}; {detail}; slot preserved: {slot_path}"
                    )
                else:
                    self.state.last_error = f"{detail}; slot preserved: {slot_path}"
                self.save_state()
                return False
            if not synced_ok:
                self.state.last_error = (
                    f"Failed to sync pool slot {slot_idx} to {epic_branch}"
                )
                self.save_state()
                return False

        outcomes: list[_SlotOutcome] = []
        interrupt: BaseException | None = None
        if len(pending_batch) == 1:
            outcomes.append(
                self._run_task_in_slot(
                    pool_mod, repo_root, 1, pending_batch[0], wave_num
                )
            )
        else:
            executor = ThreadPoolExecutor(max_workers=len(pending_batch))
            try:
                futures = [
                    executor.submit(
                        self._run_task_in_slot,
                        pool_mod,
                        repo_root,
                        idx,
                        task_slug,
                        wave_num,
                    )
                    for idx, task_slug in enumerate(pending_batch, start=1)
                ]
                try:
                    wait_futures(futures)
                except BaseException as exc:
                    # Ctrl-C or SystemExit while waiting: await every worker so each slot is
                    # recorded. Under main() the stop signal has already ended their trees.
                    interrupt = exc
                    wait_futures(futures)
                outcomes = [future.result() for future in futures]
            finally:
                executor.shutdown(wait=True)

        merge_lock = threading.Lock()
        all_merged = True
        settle_error: Exception | None = None
        # Failed slots are marked before any merge, so a crash during a merge cannot leave one resettable.
        for outcome in sorted(outcomes, key=lambda item: (item.ok, item.slot_idx)):
            try:
                merged = self._settle_slot_outcome(
                    pool_mod,
                    repo_root,
                    epic_wt,
                    epic_branch,
                    outcome,
                    wave=wave_num,
                    merge_lock=merge_lock,
                )
            except Exception as exc:
                merged = False
                settle_error = settle_error or exc
            all_merged = all_merged and merged
        worker_error = next(
            (
                item.error
                for item in sorted(outcomes, key=lambda item: item.slot_idx)
                if item.error is not None
            ),
            None,
        )
        raised = interrupt or worker_error or settle_error
        if raised is not None:
            raise raised
        return all_merged

    def _run_dag_ready_queue_pool(
        self,
        pool_mod: Any,
        repo_root: Path,
        epic_wt: Path,
        epic_branch: str,
        ordered_ids: list[str],
        tasks_meta: dict[str, dict[str, Any]],
        pool_size: int = 2,
    ) -> bool:
        """Schedule ready non-overlapping DAG tasks onto idle pool slots without rigid wave barriers."""
        completed: set[str] = set(self.state.completed_tasks)
        for tid, meta in tasks_meta.items():
            if str(meta.get("status", "")).lower() == "done":
                completed.add(tid)
                if tid not in self.state.completed_tasks:
                    self.state.completed_tasks.append(tid)

        remaining = [tid for tid in ordered_ids if tid not in completed]
        if not remaining:
            return True

        merge_lock = threading.Lock()
        in_flight: dict[int, tuple[Future[_SlotOutcome], str, list[str], int]] = {}
        wave_num = 0
        wave_expected: dict[int, set[str]] = {}
        wave_done: dict[int, list[str]] = {}
        stop_new_launches = False
        failed = False
        first_error: BaseException | None = None

        executor = ThreadPoolExecutor(max_workers=pool_size)
        try:
            while remaining or in_flight:
                if not stop_new_launches and remaining:
                    free_slots = [
                        s for s in range(1, pool_size + 1) if s not in in_flight
                    ]
                    ready_batch: list[tuple[int, str]] = []
                    active_files: list[list[str]] = [
                        files for _, _, files, _ in in_flight.values()
                    ]
                    chosen_ids: set[str] = set()
                    for slot_idx in free_slots:
                        picked: str | None = None
                        for tid in remaining:
                            if tid in chosen_ids:
                                continue
                            meta = tasks_meta.get(tid, {})
                            blockers = meta.get("blockers", [])
                            if not all(b in completed for b in blockers):
                                continue
                            cand_files = meta.get("allowed_files", [])
                            if any(
                                _allowed_files_overlap(cand_files, other_files)
                                for other_files in active_files
                            ):
                                continue
                            picked = tid
                            active_files.append(cand_files)
                            chosen_ids.add(tid)
                            break
                        if picked is not None:
                            ready_batch.append((slot_idx, picked))

                    if ready_batch:
                        cand_wave = wave_num + 1
                        batch_tids = [tid for _, tid in ready_batch]
                        gate_ok = True
                        if (
                            self._check_full_auto_ttl_or_halt()
                            or self._check_disk_budget_stop(
                                wave=cand_wave,
                                context=f"before wave {cand_wave}",
                                slots=[
                                    pool_mod.get_slot_path(
                                        repo_root, self.epic_slug, slot_idx
                                    )
                                    for slot_idx, _tid in ready_batch
                                ],
                            )
                            or self._check_low_quota_stop(
                                wave=cand_wave, context=f"before wave {cand_wave}"
                            )
                            or not self._run_quota_gate(
                                self._wave_personas(batch_tids), wave=cand_wave
                            )
                            or self._check_low_quota_stop(
                                wave=cand_wave, context=f"before wave {cand_wave}"
                            )
                        ):
                            gate_ok = False

                        if not gate_ok:
                            failed = True
                            stop_new_launches = True
                            if not in_flight:
                                return False
                        else:
                            wave_num = cand_wave
                            wave_expected[wave_num] = set(batch_tids)
                            wave_done[wave_num] = []
                            current_base_ref = self._resolve_epic_base_ref(
                                repo_root, epic_wt
                            )
                            synced_batch: list[tuple[int, str]] = []
                            for slot_idx, tid in ready_batch:
                                try:
                                    synced_ok = self._sync_slot_for_task(
                                        pool_mod,
                                        repo_root,
                                        slot_idx,
                                        current_base_ref,
                                        tid,
                                        wave_num,
                                    )
                                except Exception as exc:
                                    slot_path = pool_mod.get_slot_path(
                                        repo_root, self.epic_slug, slot_idx
                                    )
                                    prior = (self.state.last_error or "").strip()
                                    detail = str(exc)
                                    if prior and prior not in detail:
                                        self.state.last_error = f"{prior}; {detail}; slot preserved: {slot_path}"
                                    else:
                                        self.state.last_error = (
                                            f"{detail}; slot preserved: {slot_path}"
                                        )
                                    self.save_state()
                                    failed = True
                                    stop_new_launches = True
                                    break
                                if not synced_ok:
                                    self.state.last_error = f"Failed to sync pool slot {slot_idx} to {current_base_ref}"
                                    self.save_state()
                                    failed = True
                                    stop_new_launches = True
                                    break
                                synced_batch.append((slot_idx, tid))
                            if not failed:
                                for slot_idx, tid in synced_batch:
                                    remaining.remove(tid)
                                    fut = executor.submit(
                                        self._run_task_in_slot,
                                        pool_mod,
                                        repo_root,
                                        slot_idx,
                                        tid,
                                        wave_num,
                                    )
                                    in_flight[slot_idx] = (
                                        fut,
                                        tid,
                                        tasks_meta.get(tid, {}).get(
                                            "allowed_files", []
                                        ),
                                        wave_num,
                                    )
                    elif not in_flight:
                        self.state.last_error = f"Unresolvable task dependencies among: {', '.join(remaining)}"
                        self.save_state()
                        return False

                if not in_flight:
                    break

                done_futs, _ = wait_futures(
                    [entry[0] for entry in in_flight.values()],
                    return_when=FIRST_COMPLETED,
                )
                finished_slots = sorted(
                    slot_idx
                    for slot_idx, entry in list(in_flight.items())
                    if entry[0] in done_futs
                )
                for slot_idx in finished_slots:
                    fut, task_slug, _, task_wave = in_flight.pop(slot_idx)
                    outcome = fut.result()
                    if outcome.error is not None and first_error is None:
                        first_error = outcome.error
                    try:
                        merged = self._settle_slot_outcome(
                            pool_mod,
                            repo_root,
                            epic_wt,
                            epic_branch,
                            outcome,
                            wave=task_wave,
                            merge_lock=merge_lock,
                        )
                    except Exception as exc:
                        merged = False
                        if first_error is None:
                            first_error = exc
                    if not merged:
                        failed = True
                        stop_new_launches = True
                        continue

                    completed.add(task_slug)
                    epic_branch = self._resolve_epic_base_ref(repo_root, epic_wt)

                    wave_done.setdefault(task_wave, []).append(task_slug)
                    if set(wave_done[task_wave]) == wave_expected.get(task_wave, set()):
                        merged_list = wave_done[task_wave]
                        self._write_checkpoint(
                            "wave_merged",
                            persona="orchestrator",
                            wave=task_wave,
                            next_step=f"Wave {task_wave} merged: {', '.join(merged_list)}",
                        )
                        if (
                            not in_flight
                            and remaining
                            and self._check_low_quota_stop(
                                wave=task_wave,
                                context=f"after wave {task_wave} merged",
                            )
                        ):
                            failed = True
                            stop_new_launches = True

                # If low-quota was enabled mid-wave, finish draining in_flight and halt before remaining tasks
                if (
                    not stop_new_launches
                    and not in_flight
                    and remaining
                    and self._check_low_quota_stop(
                        wave=wave_num,
                        context=f"after wave {wave_num} merged",
                    )
                ):
                    failed = True
                    stop_new_launches = True
        except BaseException:
            # Ctrl-C, SystemExit or an error on this thread: record every in-flight worker before
            # the exception leaves. Under main() a stop signal has already ended their trees.
            for slot_idx in sorted(in_flight):
                fut, _, _, task_wave = in_flight[slot_idx]
                with contextlib.suppress(Exception):
                    self._settle_slot_outcome(
                        pool_mod,
                        repo_root,
                        epic_wt,
                        epic_branch,
                        fut.result(),
                        wave=task_wave,
                        merge_lock=merge_lock,
                    )
            raise
        finally:
            executor.shutdown(wait=True)

        if first_error is not None:
            raise first_error
        return not failed and not remaining

    def step_implementation(self) -> bool:
        """Execute Stage 3 autonomous task execution loop with pool isolation in git repos."""
        self.state.active_stage = StageName.IMPLEMENTATION.value
        if self._check_full_auto_ttl_or_halt():
            return False
        use_pool = (
            self._is_git_repo(self.root) and "_execute_single_task" not in self.__dict__
        )
        pool_mod = self._load_pool_module() if use_pool else None

        if pool_mod is None:
            if not self.state.task_order:
                order = self.resolve_gate3_order()
                if not order:
                    self.state.last_error = "Failed to resolve Gate 3 execution order"
                    self.save_state()
                    return False

            pending_seq = [
                t for t in self.state.task_order if t not in self.state.completed_tasks
            ]
            for wave_num, task_slug in enumerate(pending_seq, start=1):
                if self._check_full_auto_ttl_or_halt():
                    return False
                if self._check_low_quota_stop(
                    wave=wave_num, context=f"before task {task_slug}"
                ):
                    return False
                if not self._run_quota_gate(
                    self._wave_personas([task_slug]), wave=wave_num
                ):
                    return False
                if self._check_low_quota_stop(
                    wave=wave_num, context=f"before task {task_slug}"
                ):
                    return False

                success = self._execute_single_task(task_slug)
                if not success:
                    if (
                        not self._halted_by_stop
                        and self.state.active_stage != StageName.HALTED.value
                    ):
                        self._record_task_failure_error(task_slug)
                    return False

                if task_slug not in self.state.completed_tasks:
                    self.state.completed_tasks.append(task_slug)
                self.save_state()
                self._write_checkpoint(
                    "wave_merged",
                    persona="orchestrator",
                    wave=wave_num,
                    next_step=f"Wave {wave_num} merged: {task_slug}",
                )
                if self._check_low_quota_stop(
                    wave=wave_num, context=f"after task {task_slug}"
                ):
                    return False

            return True

        use_dag_queue = (
            "_compute_parallel_batches" not in self.__dict__
            and "_run_pool_batch" not in self.__dict__
        )
        dag_plan = self._load_dag_plan() if use_dag_queue else None
        if dag_plan is not None:
            ordered_ids, tasks_meta = dag_plan
            pending_ids = [
                tid
                for tid in ordered_ids
                if tid not in self.state.completed_tasks
                and str(tasks_meta.get(tid, {}).get("status", "")).lower() != "done"
            ]
            if not pending_ids:
                return True
            repo_root, resolved_wt = pool_mod.resolve_pool_roots(
                self.root, self.epic_slug
            )
            epic_wt = resolved_wt if resolved_wt.is_dir() else self.root
            epic_branch = self._resolve_epic_base_ref(repo_root, epic_wt)
            pool_size = 2
            if self._check_disk_budget_stop():
                return False
            if not self._init_pool_slots(
                pool_mod, repo_root, epic_wt, epic_branch, pool_size
            ):
                return False
            try:
                return self._run_dag_ready_queue_pool(
                    pool_mod,
                    repo_root,
                    epic_wt,
                    epic_branch,
                    ordered_ids,
                    tasks_meta,
                    pool_size=pool_size,
                )
            finally:
                pool_mod.cleanup_slots(
                    repo_root,
                    self.epic_slug,
                    self.epic_slug,
                    pool_size=pool_size,
                )

        batches = self._compute_parallel_batches()
        if not batches:
            self.state.last_error = "Failed to resolve Gate 3 execution order"
            self.save_state()
            return False

        pending_batches = [
            (wave_idx, [t for t in batch if t not in self.state.completed_tasks])
            for wave_idx, batch in enumerate(batches, start=1)
        ]
        pending_batches = [(wave_idx, b) for wave_idx, b in pending_batches if b]
        if not pending_batches:
            return True

        repo_root, resolved_wt = pool_mod.resolve_pool_roots(self.root, self.epic_slug)
        epic_wt = resolved_wt if resolved_wt.is_dir() else self.root
        epic_branch = self._resolve_epic_base_ref(repo_root, epic_wt)
        pool_size = max(2, max((len(b) for _, b in pending_batches), default=2))

        if self._check_disk_budget_stop():
            return False

        if not self._init_pool_slots(
            pool_mod, repo_root, epic_wt, epic_branch, pool_size
        ):
            return False
        try:
            for wave_num, pending_batch in pending_batches:
                if self._check_full_auto_ttl_or_halt():
                    return False
                if self._check_disk_budget_stop(
                    wave=wave_num,
                    context=f"before wave {wave_num}",
                    slots=[
                        pool_mod.get_slot_path(repo_root, self.epic_slug, slot_idx)
                        for slot_idx in range(1, len(pending_batch) + 1)
                    ],
                ):
                    return False
                if self._check_low_quota_stop(
                    wave=wave_num, context=f"before wave {wave_num}"
                ):
                    return False
                if not self._run_quota_gate(
                    self._wave_personas(pending_batch), wave=wave_num
                ):
                    return False
                if self._check_low_quota_stop(
                    wave=wave_num, context=f"before wave {wave_num}"
                ):
                    return False

                if not self._run_pool_batch(
                    pool_mod,
                    repo_root,
                    epic_wt,
                    epic_branch,
                    pending_batch,
                    wave_num=wave_num,
                ):
                    return False

                self._write_checkpoint(
                    "wave_merged",
                    persona="orchestrator",
                    wave=wave_num,
                    next_step=f"Wave {wave_num} merged: {', '.join(pending_batch)}",
                )
                if self._check_low_quota_stop(
                    wave=wave_num, context=f"after wave {wave_num} merged"
                ):
                    return False
        finally:
            pool_mod.cleanup_slots(
                repo_root,
                self.epic_slug,
                self.epic_slug,
                pool_size=pool_size,
            )

        return True

    def _critic_merge_base(self) -> str:
        """The merge base of the base branch and `HEAD`; a failed git call raises `RuntimeError`."""
        done = subprocess.run(
            ["git", "merge-base", self.config.base_branch, "HEAD"],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode != 0 or not done.stdout.strip():
            detail = (done.stderr or "").strip() or f"exit {done.returncode}"
            raise RuntimeError(
                f"git merge-base {self.config.base_branch} HEAD failed: {detail}"
            )
        return str(done.stdout.strip())

    def _review_reason_codes(self) -> list[str]:
        """The live Red-Team review reason codes at `HEAD`; a failed evaluation counts as `review-missing`."""
        try:
            return list(
                _critic_review().evaluate_review_record(
                    self.root, self.epic_slug, self._critic_merge_base()
                )[1]
            )
        except (OSError, RuntimeError):
            return ["review-missing"]

    def _run_critic_step(self) -> bool:
        """Retired under ADR 0002; Red-Team critique runs inside Principal and Cross-Model Reviews."""
        return True

    def _build_gate4_verifier_prompt(
        self, attempt_num: int, pre_review: bool = False
    ) -> str:
        """Build the Role 2.3 gate4-verifier brief carrying Gate 4 commands verbatim."""
        ed = _epic_docs()
        epic_dir = self.root / ".devtool" / "epic" / self.epic_slug
        hld_doc = ed.resolve_epic_doc(epic_dir, self.epic_slug) or ed.resolve_epic_doc(
            epic_dir, "hld"
        )
        scenarios_doc = ed.resolve_epic_doc(epic_dir, "bdd_scenarios")

        hld_integ_cmds: list[str] = []
        hld_report_paths: list[str] = []
        if hld_doc is not None and hld_doc.is_file():
            try:
                for line in hld_doc.read_text(encoding="utf-8").splitlines():
                    if line.startswith("Integration results:"):
                        cmd_part = line[len("Integration results:") :].strip()
                        if "->" in cmd_part:
                            cmd_str, rhs = cmd_part.split("->", 1)
                            cmd_str = cmd_str.strip()
                            for tok in re.split(r"[\s,]+", rhs.strip()):
                                cleaned = tok.strip("`'\"")
                                if not cleaned:
                                    continue
                                low = cleaned.lower()
                                if (
                                    "/" in cleaned
                                    or "*" in cleaned
                                    or low.endswith((".xml", ".json"))
                                ):
                                    if cleaned not in hld_report_paths:
                                        hld_report_paths.append(cleaned)
                        else:
                            cmd_str = cmd_part
                        if cmd_str:
                            hld_integ_cmds.append(cmd_str)
            except OSError:
                pass

        scenarios_rel = (
            f".devtool/epic/{self.epic_slug}/{scenarios_doc.name}"
            if scenarios_doc is not None
            else f".devtool/epic/{self.epic_slug}/bdd_scenarios.md"
        )
        results_opt = (
            f" --results {' '.join(hld_report_paths)}" if hld_report_paths else ""
        )
        bdd_cmd = (
            f"python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py "
            f"tests --roots tests --scenarios {scenarios_rel}{results_opt}"
        )

        critic_flag = " --critic-not-due" if pre_review else ""
        lines = [
            f"You are Role 2.3 Programmer (`gate4-verifier`, attempt {attempt_num}) inside `{self.root}`.",
            "Execute the complete Stage 3 Gate 4 verification sequence without modifying source or test files (commit only any generated smoke checklist so the working tree is clean):",
            f"1. `python3 skills/dev-implementation/resources/scripts/generate_smoke_checklist.py --epic-dir {self.epic_slug}`",
            f"2. `python3 skills/dev-implementation/resources/scripts/run_external_review.py check --epic-dir {self.epic_slug} --kind code`",
            f"3a. `d3nexus prove-tests --epic-dir {self.epic_slug} --base {self.config.base_branch}`",
            f"3b. `python3 skills/dev-implementation/resources/scripts/audit_epic.py --epic-dir {self.epic_slug} --base {self.config.base_branch} --require-proof{critic_flag}`",
        ]
        if hld_integ_cmds:
            for icmd in hld_integ_cmds:
                lines.append(f"4a. HLD Integration results command: `{icmd}`")
        else:
            lines.append(
                "4a. Execute any `Integration results:` command declared in the epic HLD."
            )
        has_quality_registry = (
            self.root / ".agents" / "quality" / "check_quality.json"
        ).is_file()
        if has_quality_registry:
            step5_line = (
                "5. `python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py "
                f".agents/quality/check_quality.json --profile epic --execute --base-ref {self.config.base_branch}`"
            )
            report_line = (
                'Report `"quality_check_report": "build/quality/gate4_receipt.json"`.'
            )
        else:
            step5_line = "5. `bash scripts/verify.sh --quiet`"
            report_line = ""
        lines.extend(
            [
                f"4b. `{bdd_cmd}`",
                step5_line,
                "Ensure `git status --porcelain` is empty and report `candidate_sha` equal to `git rev-parse HEAD`.",
                "Quote the `NEGATIVE_PROOF:`, `HUMAN_READ_REQUIRED:` and `EPIC_AUDIT:` lines of steps 3a and 3b verbatim in your result.",
            ]
        )
        if report_line:
            lines.append(report_line)
        lines.append(
            'End your response with one fenced `json` block: `{"candidate_sha": "...", "verdict": "PASS|FAIL", "audit_exit": 0, "quality_check_report": "...", "failures": []}`'
        )
        return "\n".join(lines) + "\n"

    def _validate_gate4_report(
        self, raw_report: Any, candidate_sha: str
    ) -> tuple[bool, str]:
        """Validate Gate 4 quality_check_report, checking SHA binding when path-like."""
        if not isinstance(raw_report, str) or not raw_report.strip():
            return False, "quality_check_report=missing"
        report_val = raw_report.strip()
        if report_val.lower() == "fail":
            return False, "quality_check_report='fail'"
        looks_like_path = "/" in report_val or report_val.lower().endswith(
            (".json", ".md", ".xml")
        )
        if not looks_like_path:
            return True, ""
        report_path = Path(report_val)
        if not report_path.is_absolute():
            report_path = self.root / report_path
        if not report_path.is_file():
            return False, f"quality_check_report missing: {report_val}"
        try:
            content = report_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False, f"quality_check_report unreadable: {report_val}"
        if not candidate_sha or candidate_sha not in content:
            return False, f"quality_check_report unbound to SHA {candidate_sha}"
        return True, ""

    def run_gate4(self, pre_review: bool = False) -> tuple[bool, str]:
        """Execute Stage 3 Gate 4 via a fresh Role 2.3 gate4-verifier with SHA and clean-tree checks.

        With `pre_review` this is the Pre-Review Gate: the same steps, the receipt gets
        `pre_review_complete` instead of `gate4_complete`, and there is no ledger entry.
        """
        max_attempts = max(4, self._resolve_external_review_bounds("code") + 1)
        prev_checks: set[str] = set()
        last_detail = "Gate 4 verification failed"

        for attempt_idx in range(max_attempts):
            prompt = self._build_gate4_verifier_prompt(attempt_idx + 1, pre_review)
            exit_code, stdout, stderr, disp_ok = self._dispatch_persona(
                "programmer",
                "write",
                prompt,
                brief_role="gate4-verifier",
                task_id="gate4",
            )
            if not disp_ok:
                return False, self.state.halt_reason or last_detail

            summary = _extract_last_fenced_json(stdout)
            verdict = (
                str(summary.get("verdict") or "").strip().upper()
                if summary is not None
                else ("PASS" if exit_code == 0 and not stdout.strip() else "FAIL")
            )
            if exit_code == 0 and summary is not None and verdict == "PASS":
                candidate_sha = str(summary.get("candidate_sha") or "").strip()
                if self._is_git_repo(self.root):
                    head_sha = self._git_head_sha(self.root)
                    st_res = subprocess.run(
                        ["git", "status", "--porcelain"],
                        cwd=self.root,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    clean_tree = st_res.returncode == 0 and not st_res.stdout.strip()
                else:
                    head_sha = candidate_sha or "HEAD"
                    clean_tree = True

                reasons: list[str] = []
                if not candidate_sha or candidate_sha != head_sha:
                    reasons.append(
                        f"candidate_sha={candidate_sha or 'missing'} != head={head_sha or 'unknown'}"
                    )
                if not clean_tree:
                    reasons.append("clean_tree=False")
                audit_exit = summary.get("audit_exit")
                if (
                    isinstance(audit_exit, bool)
                    or not isinstance(audit_exit, int)
                    or audit_exit != 0
                ):
                    reasons.append(f"audit_exit={audit_exit!r}")
                raw_failures = summary.get("failures")
                if not isinstance(raw_failures, list) or any(
                    str(item).strip() for item in raw_failures
                ):
                    reasons.append(f"failures={raw_failures!r}")
                report_ok, report_reason = self._validate_gate4_report(
                    summary.get("quality_check_report"), candidate_sha
                )
                if not report_ok:
                    reasons.append(report_reason)

                if not reasons:
                    receipt_file = (
                        self.root / "build" / "quality" / "gate4_receipt.json"
                    )
                    if receipt_file.is_file():
                        vpr = _verify_polyglot_registry()
                        mark_res = vpr.mark_gate4_complete_on_receipt(
                            self.root,
                            sha=candidate_sha,
                            base_ref=self.config.base_branch,
                            require_negative_proof=True,
                            pre_review=pre_review,
                        )
                        if mark_res.get("status") != "PASS":
                            last_detail = (
                                "Gate 4 receipt certification rejected ("
                                + str(
                                    mark_res.get("reason")
                                    or "mark_gate4_complete_failed"
                                )
                                + ")"
                            )
                            continue
                    self.state.last_commit_sha = candidate_sha
                    if pre_review:
                        self.state.last_verdict = (
                            f"Pre-Review Gate PASS ({candidate_sha[:7]})"
                        )
                        self.save_state()
                        return True, "Pre-Review Gate PASS"
                    if not self.sync_gate_ledger(
                        4,
                        f"Gate 4 verification passed for candidate SHA {candidate_sha}",
                    ):
                        self._halt_with_decision(
                            halt_reason="GATE_LEDGER_SYNC_FAILED",
                            checkpoint_event="runner_halted",
                            decision_kind="blocker",
                            decision_reason=_GATE_LEDGER_SYNC_FAILED_REASON,
                        )
                        return False, "GATE_LEDGER_SYNC_FAILED"
                    self.save_state()
                    return True, "Gate 4 PASS"

                last_detail = (
                    "Gate 4 candidate verification rejected ("
                    + ", ".join(reasons)
                    + ")"
                )
                continue

            raw_failures = summary.get("failures") if summary is not None else None
            failure_lines = (
                [str(item) for item in raw_failures if str(item).strip()]
                if isinstance(raw_failures, list)
                else []
            )
            raw_err = (
                "\n".join(failure_lines)
                or stderr.strip()
                or stdout.strip()
                or f"exit code {exit_code}"
            )
            err = self._tail_lines(raw_err, 25) or raw_err
            last_detail = f"Gate 4 verification failed: {err}"
            if attempt_idx == max_attempts - 1:
                break

            curr_checks = {
                (
                    item.split(":", 1)[0].strip().lower()
                    if ":" in item
                    else item.strip().lower()
                )
                for item in (failure_lines or [err])
                if item.strip()
            }
            repeated = bool(prev_checks & curr_checks)
            prev_checks = curr_checks
            if repeated:
                if self._check_full_auto_ttl_or_halt():
                    return False, self.state.halt_reason or "TTL_EXPIRED"
                armed_arbiter = self._is_full_auto_armed()
                plan_status, criteria, plan_md = self._draft_fix_plan(
                    attempt_idx + 1,
                    last_detail,
                    full_auto_arbiter=armed_arbiter,
                    stage_name="gate4",
                    circuit_breaker_trigger="FIX_LOOP" if armed_arbiter else None,
                )
                if plan_status == "HALTED":
                    return False, self.state.halt_reason or last_detail
                if plan_status == "HARD_HALT":
                    self._hard_halt_full_auto(
                        criteria[0] if criteria else "TIER1_CRITICAL_CONFLICT",
                        plan_md or last_detail,
                        raw_criteria=criteria,
                    )
                    return False, self.state.halt_reason or last_detail
                if plan_status == "ESCALATE":
                    self._escalate_fix_plan(attempt_idx + 1, criteria)
                    return False, self.state.halt_reason or last_detail
                fixer_ok = self._apply_code_fixes(
                    attempt_idx + 1,
                    plan_text=plan_md,
                    mode="apply-plan",
                )
                if fixer_ok and armed_arbiter:
                    self._bind_round_arbiter_decisions_sha(attempt_idx + 1)
            else:
                fixer_ok = self._apply_code_fixes(
                    attempt_idx + 1,
                    plan_text=last_detail,
                    mode="fast-track",
                )
            if not fixer_ok:
                return False, self.state.last_error or last_detail

        self.state.last_error = last_detail
        self.save_state()
        return False, last_detail

    def run_intermediate_check(self) -> tuple[bool, str]:
        """Execute fast scoped checks during intermediate review-remediation rounds.

        Enforces Scoped Tests Protocol:
        - Only fast static checks and review decisions check.
        - Strictly forbids full Gate 4, repo-wide pytest discoveries, and Playwright E2E suites.
        - Full regression and machine acceptance run strictly at Final Convergence Gate.
        """
        review_script = (
            self.root
            / "skills"
            / "dev-implementation"
            / "resources"
            / "scripts"
            / "run_external_review.py"
        )
        if review_script.is_file():
            chk_res = subprocess.run(
                [
                    sys.executable,
                    str(review_script),
                    "check",
                    "--epic-dir",
                    self.epic_slug,
                    "--kind",
                    "code",
                ],
                cwd=self.root,
                capture_output=True,
                text=True,
                check=False,
            )
            if chk_res.returncode != 0:
                raw_err = (
                    chk_res.stderr.strip()
                    or chk_res.stdout.strip()
                    or f"exit code {chk_res.returncode}"
                )
                err = self._tail_lines(raw_err, 25) or raw_err
                return False, f"Review decisions check failed: {err}"
        return True, "Intermediate scoped check PASS"

    @staticmethod
    def _extract_arbiter_conflict_proof(
        summary: Mapping[str, Any] | None, stdout: str
    ) -> str:
        """Extract Role 2.1 conflict proof text from Arbiter JSON or preceding narrative."""
        if isinstance(summary, Mapping):
            for key in ("conflict_proof", "rationale", "reason", "detail"):
                val = summary.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
        if stdout:
            stripped = re.sub(
                r"```json\s*\n?.*?\n?```", "", stdout, flags=re.DOTALL | re.IGNORECASE
            ).strip()
            if stripped:
                return _tail_lines(stripped, 15) or stripped
        return ""

    @staticmethod
    def _fix_plan_artifact_for_stage(
        stage_name: str,
        round_num: int,
        *,
        armed: bool = False,
    ) -> tuple[str, str]:
        """Return stage-scoped `(filename, commit_label)` when armed, or baseline naming when disarmed."""
        if not armed:
            return (
                f"fix_plan_round{round_num}.md",
                f"Cross-Model Review round {round_num}",
            )
        norm_stage = stage_name.strip().lower()
        if norm_stage in {"principal", "principal_review"}:
            return (
                f"fix_plan_round{round_num}_principal.md",
                f"Principal Review round {round_num}",
            )
        if norm_stage == "gate4":
            return (
                f"fix_plan_round{round_num}_gate4.md",
                f"Gate 4 round {round_num}",
            )
        return (
            f"fix_plan_round{round_num}.md",
            f"Cross-Model Review round {round_num}",
        )

    def _draft_fix_plan(
        self,
        round_num: int,
        triage_stdout: str,
        *,
        full_auto_arbiter: bool = False,
        stage_name: str = "cross_model_review",
        circuit_breaker_trigger: str | None = None,
    ) -> tuple[str, list[str], str]:
        """Dispatch Role 2.1 fix-planner (read-only) and persist stage-scoped fix_plan_round<N>*.md when PLANNED."""
        epic_dir = self.root / ".devtool" / "epic" / self.epic_slug
        use_armed_naming = bool(full_auto_arbiter or self._is_full_auto_armed())
        plan_filename, stage_label = self._fix_plan_artifact_for_stage(
            stage_name, round_num, armed=use_armed_naming
        )
        plan_file = epic_dir / plan_filename
        anchors = self._resolve_epic_anchor_rels(self.root)
        anchor_text = ", ".join(anchors) if anchors else "(none)"
        criteria_list = ", ".join(HALT_CRITERIA)
        plan_sections = _resume_context().FIX_PLANNER_SECTIONS
        if full_auto_arbiter:
            trigger_line = (
                f"- Trigger: {circuit_breaker_trigger}\n"
                if circuit_breaker_trigger
                else ""
            )
            prompt = (
                f"You are Role 2.1 AI Architect & Reviewer (`fix-planner`, Circuit-Breaker Arbiter, read-only) "
                f"for {stage_name} Round {round_num} [FULL-AUTO MODE].\n"
                f"- Epic docs (English SSOT): {anchor_text}\n"
                f"{trigger_line}"
                f"- Hard-Halt Safety Floor: TIER1_CRITICAL_CONFLICT (unresolvable Spec/HLD or read-only shared-contracts/ break), "
                f"PIVOT_EXHAUSTED_FIX_LOOP, CYCLIC_OR_BROKEN_DAG.\n"
                f"- Arbitration Rule: For soft Circuit Breakers (Debatable, Not shown, compliant SHARED_CONTRACT_CONFLICT adapter + GAP/RFC note, "
                f"first-occurrence FIX_LOOP root-cause pivot, or post-Round-2 convergence), evaluate 2-3 concrete options, choose `selected_option`, "
                f"provide verbatim `rationale`, and supply structural `symbol` and/or `category` (mandatory for FIX_LOOP).\n"
                f"- Mandatory Plan Sections: {plan_sections}\n"
                f"- Boundaries: Read-only. Do NOT edit files or commit.\n"
                f"Triage Findings:\n\n{triage_stdout}\n\n"
                f"End your response with one fenced `json` block:\n"
                f'`{{"round": {round_num}, "status": "PLANNED|HARD_HALT", "halt_criteria": [], '
                f'"conflict_proof": "", "autonomous_decisions": [{{"trigger": "...", "reported_location": "path:line", '
                f'"symbol": "symbol_name", "category": "CATEGORY", "options": [{{"id": "A", "summary": "...", "tradeoffs": "..."}}, '
                f'{{"id": "B", "summary": "...", "tradeoffs": "..."}}], "selected_option": "B", "rationale": "...", '
                f'"contract_gap_note": null}}], "plan_markdown": "..."}}`\n'
            )
        else:
            prompt = (
                f"You are Role 2.1 AI Architect & Reviewer (`fix-planner`, read-only) for Cross-Model Review Round {round_num}.\n"
                f"- Epic docs (English SSOT): {anchor_text}\n"
                f"- Halt criteria: {criteria_list}\n"
                f"- Mandatory Plan Sections: {plan_sections}\n"
                f"- Boundaries: Read-only. Do NOT edit files or commit.\n"
                f"Triage Findings:\n\n{triage_stdout}\n\n"
                f"End your response with one fenced `json` block: "
                f'`{{"round": {round_num}, "status": "PLANNED|ESCALATE", "halt_criteria": [], "plan_markdown": "..."}}`\n'
            )
        if full_auto_arbiter:
            halted, still_armed = self._refresh_full_auto_armed_or_halt()
            if halted:
                return "HALTED", [], ""
            if not still_armed:
                self._halt_on_mid_review_disarm(
                    stage_name, round_num, halt_code=circuit_breaker_trigger
                )
                return "HALTED", ["FULL_AUTO_DISARMED"], ""

        exit_code, stdout, _stderr, disp_ok = self._dispatch_persona(
            "ai_architect_reviewer",
            "read-only",
            prompt,
            brief_role="fix-planner",
            task_id=f"fix-plan-round-{round_num}",
        )
        if not disp_ok:
            return "HALTED", [], ""

        if full_auto_arbiter:
            halted, still_armed = self._refresh_full_auto_armed_or_halt()
            if halted:
                return "HALTED", [], ""
            if not still_armed:
                self._halt_on_mid_review_disarm(
                    stage_name, round_num, halt_code=circuit_breaker_trigger
                )
                return "HALTED", ["FULL_AUTO_DISARMED"], ""

        summary = _extract_last_fenced_json(stdout)
        if exit_code != 0 or summary is None:
            if full_auto_arbiter:
                proof = (
                    self._extract_arbiter_conflict_proof(None, stdout)
                    or f"Role 2.1 Arbiter returned unparseable output in round {round_num}."
                )
                return "HARD_HALT", ["UNPARSEABLE"], proof
            return "ESCALATE", ["UNPARSEABLE"], ""

        raw_round = summary.get("round")
        raw_status = summary.get("status")
        status = raw_status.strip().upper() if isinstance(raw_status, str) else ""
        raw_criteria = summary.get("halt_criteria")
        criteria = (
            [str(c).strip() for c in raw_criteria if str(c).strip()]
            if isinstance(raw_criteria, list)
            else []
        )
        raw_plan = summary.get("plan_markdown")
        plan_markdown = raw_plan if isinstance(raw_plan, str) else ""

        if full_auto_arbiter:
            if status in {"HARD_HALT", "ESCALATE"}:
                proof = (
                    self._extract_arbiter_conflict_proof(summary, stdout)
                    or f"Role 2.1 Arbiter requested {status} in round {round_num}."
                )
                return "HARD_HALT", (criteria or ["TIER1_CRITICAL_CONFLICT"]), proof

            raw_decisions = summary.get("autonomous_decisions")
            schema_ok = (
                isinstance(raw_round, int)
                and not isinstance(raw_round, bool)
                and status == "PLANNED"
                and isinstance(raw_criteria, list)
                and not criteria
                and isinstance(raw_plan, str)
                and bool(plan_markdown.strip())
                and isinstance(raw_decisions, list)
                and len(raw_decisions) >= 1
            )
            if not schema_ok:
                proof = (
                    self._extract_arbiter_conflict_proof(summary, stdout)
                    or f"Role 2.1 Arbiter returned incomplete PLANNED contract in round {round_num} (requires non-empty autonomous_decisions and plan_markdown)."
                )
                return "HARD_HALT", (criteria or ["INVALID_ARBITER_PAYLOAD"]), proof

            fam = _load_full_auto_module()
            arch_binding = self.config.resolve_binding(
                "ai_architect_reviewer", self.root
            )
            arch_model = (
                str(getattr(arch_binding, "model_id", "") or "").strip() or None
            )
            norm_slug = fam.normalize_epic_slug(self.epic_slug)
            is_fix_loop_cb = "FIX_LOOP" in str(circuit_breaker_trigger or "").upper()
            prepared: list[tuple[dict[str, Any], str | None]] = []

            assert isinstance(raw_decisions, list)
            for entry in raw_decisions:
                if not isinstance(entry, Mapping):
                    return (
                        "HARD_HALT",
                        ["INVALID_ARBITER_PAYLOAD"],
                        "Role 2.1 Arbiter autonomous_decisions entry must be a JSON object.",
                    )
                dec_trigger = str(
                    entry.get("trigger")
                    or circuit_breaker_trigger
                    or "ARBITER_DECISION"
                ).strip()
                upper_trig = dec_trigger.upper()
                if "FIX_LOOP" in upper_trig or (
                    is_fix_loop_cb
                    and (
                        "INCOMPLETE_FIX" in upper_trig or "NEW_REGRESSION" in upper_trig
                    )
                ):
                    dec_trigger = "FIX_LOOP"
                elif "SHARED_CONTRACT_CONFLICT" in upper_trig:
                    dec_trigger = "SHARED_CONTRACT_CONFLICT"
                elif "MAX_ROUNDS_CRITICAL_REMAINING" in upper_trig:
                    dec_trigger = "MAX_ROUNDS_CRITICAL_REMAINING"

                persona_raw = entry.get("decided_by_persona")
                persona_val = (
                    str(persona_raw).strip()
                    if persona_raw is not None
                    else "ai_architect_reviewer"
                )
                model_val = (
                    str(entry.get("decided_by_model") or "").strip() or arch_model
                )
                payload: dict[str, Any] = {
                    "stage": str(entry.get("stage") or stage_name).strip()
                    or stage_name,
                    "round": round_num,
                    "trigger": dec_trigger,
                    "reported_location": str(
                        entry.get("reported_location") or ""
                    ).strip(),
                    "symbol": entry.get("symbol"),
                    "category": entry.get("category"),
                    "pivot_key": entry.get("pivot_key"),
                    "decided_by_persona": persona_val,
                    "decided_by_model": model_val,
                    "options": entry.get("options"),
                    "selected_option": entry.get("selected_option"),
                    "rationale": entry.get("rationale"),
                    "contract_gap_note": entry.get("contract_gap_note"),
                }
                try:
                    fam._validate_and_normalize_decision_payload(norm_slug, payload)
                except (ValueError, TypeError) as exc:
                    return (
                        "HARD_HALT",
                        ["INVALID_ARBITER_PAYLOAD"],
                        f"Invalid Role 2.1 Arbiter decision payload: {exc}",
                    )

                pkey: str | None = None
                if dec_trigger == "FIX_LOOP":
                    pkey = fam.canonicalize_decision_pivot_key(
                        norm_slug,
                        payload["stage"],
                        trigger=dec_trigger,
                        reported_location=payload["reported_location"],
                        symbol=payload["symbol"],
                        category=payload["category"],
                        explicit_pivot=payload.get("pivot_key"),
                    )
                prepared.append((payload, pkey))

            if is_fix_loop_cb and not any(
                payload["trigger"] == "FIX_LOOP" and pkey is not None
                for payload, pkey in prepared
            ):
                return (
                    "HARD_HALT",
                    ["INVALID_ARBITER_PAYLOAD"],
                    (
                        f"Role 2.1 Arbiter response for mechanical FIX_LOOP circuit breaker "
                        f"in round {round_num} must include at least one FIX_LOOP decision entry "
                        "for +1 pivot-cap enforcement."
                    ),
                )

            for _payload, pkey in prepared:
                if pkey is not None:
                    allowed, current_count = fam.record_pivot_attempt(self.root, pkey)
                    if not allowed:
                        detail = (
                            f"PIVOT_EXHAUSTED_FIX_LOOP: structural pivot_key '{pkey}' already "
                            f"exhausted its +1 Root-Cause Pivot cap (count={current_count}) in round {round_num}."
                        )
                        self._hard_halt_full_auto("PIVOT_EXHAUSTED_FIX_LOOP", detail)
                        return "HALTED", ["PIVOT_EXHAUSTED_FIX_LOOP"], detail

            try:
                accepts_cap_flag = (
                    "enforce_pivot_cap"
                    in inspect.signature(fam.log_decision).parameters
                )
            except (TypeError, ValueError):
                accepts_cap_flag = False
            log_kwargs: dict[str, Any] = (
                {"enforce_pivot_cap": False} if accepts_cap_flag else {}
            )
            decision_ids: list[str] = []
            for payload, _ in prepared:
                rec = fam.log_decision(self.root, self.epic_slug, payload, **log_kwargs)
                dec_id = str(rec.get("decision_id") or "").strip()
                if dec_id:
                    decision_ids.append(dec_id)
            self._round_decision_ids[round_num] = decision_ids

            epic_dir.mkdir(parents=True, exist_ok=True)
            body = (
                plan_markdown if plan_markdown.endswith("\n") else f"{plan_markdown}\n"
            )
            plan_file.write_text(body, encoding="utf-8")
            if self._is_git_repo(self.root):
                subprocess.run(
                    ["git", "add", str(plan_file)],
                    cwd=self.root,
                    capture_output=True,
                    check=False,
                )
                commit_title = (
                    f"[{self.epic_slug.upper()}] Add fix plan for {stage_label}"
                )
                subprocess.run(
                    ["git", "commit", "-m", commit_title],
                    cwd=self.root,
                    capture_output=True,
                    check=False,
                )
            return "PLANNED", [], plan_markdown

        schema_ok = (
            isinstance(raw_round, int)
            and not isinstance(raw_round, bool)
            and status in {"PLANNED", "ESCALATE"}
            and isinstance(raw_criteria, list)
            and isinstance(raw_plan, str)
        )
        if (
            schema_ok
            and status == "PLANNED"
            and not criteria
            and bool(plan_markdown.strip())
        ):
            epic_dir.mkdir(parents=True, exist_ok=True)
            body = (
                plan_markdown if plan_markdown.endswith("\n") else f"{plan_markdown}\n"
            )
            plan_file.write_text(body, encoding="utf-8")
            if self._is_git_repo(self.root):
                subprocess.run(
                    ["git", "add", str(plan_file)],
                    cwd=self.root,
                    capture_output=True,
                    check=False,
                )
                commit_title = (
                    f"[{self.epic_slug.upper()}] Add fix plan for {stage_label}"
                )
                subprocess.run(
                    ["git", "commit", "-m", commit_title],
                    cwd=self.root,
                    capture_output=True,
                    check=False,
                )
            return "PLANNED", [], plan_markdown

        if not criteria:
            criteria = (
                ["CRITICAL_CONFLICT"] if status == "ESCALATE" else ["UNPARSEABLE"]
            )
        return "ESCALATE", criteria, ""

    def _escalate_fix_plan(self, round_num: int, criteria: list[str]) -> None:
        """Record FIX_PLAN_ESCALATE blocker pending decision and halt pipeline."""
        criteria_str = ", ".join(criteria) if criteria else "UNPARSEABLE"
        reason = f"FIX_PLAN_ESCALATE ({criteria_str}): high-risk fix plan escalated in round {round_num}."
        _state_envelope().record_pending_decision(
            self.root,
            self.epic_slug,
            reason,
            kind="blocker",
            stage=self.state.active_stage,
            worktree=self.root,
        )
        self.state.active_stage = StageName.HALTED.value
        self.state.halt_reason = "FIX_PLAN_ESCALATE"
        self.state.last_verdict = "ESCALATE"
        self.state.last_error = reason
        self._halted_by_stop = True
        self.save_state()
        print(f"\n🛑 FIX_PLAN_ESCALATE ({criteria_str})\n")

    def _run_scoped_tests(
        self,
        findings: list[dict[str, str]] | None = None,
    ) -> tuple[bool, str]:
        """Run fast syntax and targeted unit checks covering modified modules."""
        candidate_py: list[Path] = []
        if findings:
            for item in findings:
                raw_target = item.get("target", "").strip().strip("`")
                rel_path = re.split(r"[:#]", raw_target, maxsplit=1)[0].strip()
                if rel_path.endswith(".py"):
                    p = self.root / rel_path
                    if p.is_file() and p not in candidate_py:
                        candidate_py.append(p)

        if self._is_git_repo(self.root):
            status_res = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=self.root,
                capture_output=True,
                text=True,
                check=False,
            )
            if status_res.returncode == 0:
                for line in status_res.stdout.splitlines():
                    if len(line) >= 4:
                        rel = line[3:].strip().split(" -> ")[-1]
                        if rel.endswith(".py"):
                            p = self.root / rel
                            if p.is_file() and p not in candidate_py:
                                candidate_py.append(p)

        if candidate_py:
            comp_res = subprocess.run(
                [sys.executable, "-m", "py_compile", *[str(p) for p in candidate_py]],
                cwd=self.root,
                capture_output=True,
                text=True,
                check=False,
            )
            if comp_res.returncode != 0:
                raw_err = (
                    comp_res.stderr.strip()
                    or comp_res.stdout.strip()
                    or "py_compile failed"
                )
                return False, _tail_lines(raw_err, 25) or raw_err

        matched_tests: list[Path] = []
        tests_dir = self.root / "tests"
        if tests_dir.is_dir() and candidate_py:
            for py_path in candidate_py:
                if py_path.name.startswith("test_"):
                    if py_path not in matched_tests:
                        matched_tests.append(py_path)
                    continue
                t_file = tests_dir / f"test_{py_path.stem}.py"
                if t_file.is_file() and t_file not in matched_tests:
                    matched_tests.append(t_file)

        if matched_tests:
            test_res = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "--tb=short",
                    *[str(t) for t in matched_tests],
                ],
                cwd=self.root,
                capture_output=True,
                text=True,
                check=False,
            )
            if test_res.returncode != 0:
                raw_err = (
                    test_res.stderr.strip()
                    or test_res.stdout.strip()
                    or "scoped pytest failed"
                )
                return False, _tail_lines(raw_err, 25) or raw_err

        return True, "Scoped checks PASS"

    def _emit_review_phase_status(self, kind: str, phase: str, round_num: int) -> None:
        """Emit mechanical review phase telemetry via run_external_review._emit_review_heartbeat."""
        try:
            if not (self.root / ".devtool" / "state").is_dir():
                return
            ext_scripts = (
                Path(__file__).resolve().parents[4]
                / "skills"
                / "dev-implementation"
                / "resources"
                / "scripts"
            )
            if str(ext_scripts) not in sys.path:
                sys.path.insert(0, str(ext_scripts))
            import run_external_review  # type: ignore[import-not-found]

            resolved_kind = "principal" if kind == "principal" else "code"
            run_external_review._emit_review_heartbeat(
                self.root,
                self.epic_slug,
                kind=resolved_kind,
                phase=phase,
                round_num=round_num,
                max_rounds=self._resolve_external_review_bounds(resolved_kind),
            )
        except Exception:  # noqa: BLE001
            return

    def _apply_code_fixes(
        self,
        round_num: int,
        plan_text: str = "",
        findings: list[dict[str, str]] | None = None,
        review_artifact: Path | None = None,
        mode: str | None = None,
    ) -> bool:
        """Apply verified code fixes aligned to HLD/BDD/specs, run scoped tests, and commit."""
        ed = _epic_docs()
        epic_dir = self.root / ".devtool" / "epic" / self.epic_slug
        anchor_candidates: list[Path] = []
        if epic_dir.is_dir():
            for stem in (self.epic_slug, "hld", "bdd_scenarios"):
                doc = ed.resolve_epic_doc(epic_dir, stem)
                if doc is not None and not doc.name.endswith(".vi.md"):
                    anchor_candidates.append(doc)
            for spec_doc in ed.resolve_design_specs(epic_dir):
                if not spec_doc.name.endswith(".vi.md"):
                    anchor_candidates.append(spec_doc)
        rev_art = review_artifact or (epic_dir / "review_results.md")
        if rev_art.is_file() and rev_art not in anchor_candidates:
            anchor_candidates.append(rev_art)
        fixer_mode = mode or ("apply-plan" if plan_text.strip() else "fast-track")
        plan_path = epic_dir / f"fix_plan_round{round_num}.md"
        if (
            fixer_mode == "apply-plan"
            and plan_path.is_file()
            and plan_path not in anchor_candidates
        ):
            anchor_candidates.append(plan_path)

        anchors: list[str] = []
        seen_anchors: set[str] = set()
        for candidate in anchor_candidates:
            if candidate.is_file() and not candidate.name.endswith(".vi.md"):
                try:
                    rel_str = str(candidate.relative_to(self.root))
                except ValueError:
                    rel_str = str(candidate)
                if rel_str not in seen_anchors:
                    seen_anchors.add(rel_str)
                    anchors.append(rel_str)

        role_header = self._render_role_contract_brief("review-fixer", self.root)
        if role_header:
            role_header = role_header.replace(
                '"fast-track|apply-plan"', f'"{fixer_mode}"'
            ).replace(
                "in `fast-track` or `apply-plan` (from Orchestrator-written `fix_plan_round<N>.md`) mode",
                f"in `{fixer_mode}` mode",
            )
        prompt_parts: list[str] = []
        if role_header:
            prompt_parts.append(role_header)
            prompt_parts.append("")
        prompt_parts.append(
            f"You are Role 2.3 Programmer (`review-fixer`, mode `{fixer_mode}`). Implement verified fixes for Round {round_num}.",
        )
        if anchors:
            prompt_parts.append(
                "Design/BDD/Review anchor paths (read bounded as needed):"
            )
            prompt_parts.extend(f"- `{a}`" for a in anchors)
        if findings:
            prompt_parts.append("Verified Findings:")
            for item in findings:
                fid = item.get("id", "-")
                sev = item.get("severity", "Unknown")
                tgt = item.get("target", "")
                prob = item.get("problem", "")
                prompt_parts.append(f"- [{fid}] ({sev}) `{tgt}`: {prob}")
        if plan_text.strip():
            prompt_parts.append(f"Approved Fix Plan:\n{plan_text.strip()}")
        prompt_parts.append(
            "Constraints: Strict TDD. Do not invoke d3nexus:task-observer."
        )
        prompt_parts.append(
            "Output cap (Zero-Fluff): Reply ONLY with modified file paths, pass/fail test counts, and blocking errors."
        )
        prompt = "\n".join(prompt_parts) + "\n"

        self._emit_review_phase_status("code", "fixing", round_num)
        exit_code, stdout, stderr, disp_ok = self._dispatch_persona(
            "programmer",
            "write",
            prompt,
            brief_role="review-fixer",
            task_id=f"review-round-{round_num}",
        )
        if not disp_ok:
            return False
        if exit_code != 0:
            raw_err = stderr.strip() or stdout.strip() or f"exit code {exit_code}"
            self.state.last_error = f"Code fix dispatch failed in round {round_num}: {_tail_lines(raw_err, 25) or raw_err}"
            return False

        self._last_fix_commit_sha = ""
        fix_summary = _extract_last_fenced_json(stdout)
        if isinstance(fix_summary, Mapping):
            for sha_key in ("fix_sha", "applied_commit_sha", "commit_sha"):
                sha_val = fix_summary.get(sha_key)
                if isinstance(sha_val, str) and sha_val.strip():
                    self._last_fix_commit_sha = sha_val.strip()
                    break
            if not self._last_fix_commit_sha:
                fix_shas = fix_summary.get("fix_shas")
                if isinstance(fix_shas, list) and fix_shas:
                    last_sha = str(fix_shas[-1]).strip()
                    if last_sha:
                        self._last_fix_commit_sha = last_sha

        self._emit_review_phase_status("code", "verifying", round_num)
        scoped_ok, scoped_msg = self._run_scoped_tests(findings=findings)
        if not scoped_ok:
            self.state.last_error = (
                f"Scoped tests failed after round {round_num} fixes: {scoped_msg}"
            )
            return False

        if self._is_git_repo(self.root):
            status_res = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=self.root,
                capture_output=True,
                text=True,
                check=False,
            )
            if status_res.returncode == 0 and status_res.stdout.strip():
                add_res = subprocess.run(
                    ["git", "add", "-A"],
                    cwd=self.root,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if add_res.returncode != 0:
                    return False
                commit_title = f"[{self.epic_slug.upper()}] Apply code fixes for Cross-Model Review round {round_num}"
                commit_res = subprocess.run(
                    ["git", "commit", "-m", commit_title],
                    cwd=self.root,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if commit_res.returncode != 0:
                    return False
        return True

    @staticmethod
    def _upsert_post_sweep_sha(
        lines: list[str], target_round: int, full_head_sha: str
    ) -> list[str]:
        """Insert or update `- **Post-Sweep-SHA**: <sha>` right after `- **SHA**:` in `## Round <target_round>`."""
        fence: tuple[str, int] | None = None
        in_header = False
        sha_idx: int | None = None
        existing_idx: int | None = None
        last_meta_idx: int | None = None
        heading_idx: int | None = None

        for idx, line in enumerate(lines):
            fence, inside_fence = _advance_markdown_fence(line, fence)
            if inside_fence:
                continue
            stripped = line.strip()
            if heading := _ACTIVE_ROUND_HEADING_RE.match(stripped):
                in_header = int(heading.group(1)) == target_round
                if in_header:
                    heading_idx = idx
                continue
            if _LEVEL2_HEADING_RE.match(stripped):
                in_header = False
                continue
            if not in_header:
                continue
            if stripped.startswith(("Raw output:", "## ", "### ", "|")):
                in_header = False
                continue
            meta_match = re.match(r"^-\s+\*\*([^*]+)\*\*\s*:", stripped)
            if meta_match:
                last_meta_idx = idx
                key = meta_match.group(1).strip().lower()
                if key == "sha":
                    sha_idx = idx
                elif key == "post-sweep-sha":
                    existing_idx = idx

        new_line = f"- **Post-Sweep-SHA**: {full_head_sha}"
        updated = list(lines)
        if existing_idx is not None:
            updated[existing_idx] = new_line
        elif sha_idx is not None:
            updated.insert(sha_idx + 1, new_line)
        elif last_meta_idx is not None:
            updated.insert(last_meta_idx + 1, new_line)
        elif heading_idx is not None:
            updated.insert(heading_idx + 1, "")
            updated.insert(heading_idx + 2, new_line)
        return updated

    def _record_review_decisions(
        self,
        round_num: int,
        *,
        expected_revision: int | None = None,
        expected_round_sha: str | None = None,
    ) -> bool:
        """Record review decision cells, upsert Post-Sweep-SHA on minor sweeps, and commit decisions."""
        file = self.root / ".devtool" / "epic" / self.epic_slug / "review_results.md"
        rer_mod = _load_external_review_module()
        try:
            with rer_mod.review_target_lock(
                self.root, f"{self.epic_slug}:code", blocking=True
            ):
                ok_identity, stale_reason = _active_round_identity_matches(
                    file, round_num, expected_revision, expected_round_sha
                )
                if not ok_identity:
                    msg = (
                        f"Stale Cross-Model Review decision write rejected for round {round_num}: "
                        f"{stale_reason}"
                    )
                    self.state.last_error = msg
                    print(f"warning: {msg}", file=sys.stderr)
                    return False
                if file.is_file():
                    content = file.read_text(encoding="utf-8")
                    rev_res = subprocess.run(
                        ["git", "rev-parse", "HEAD"],
                        cwd=self.root,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    full_head_sha = (
                        rev_res.stdout.strip() if rev_res.returncode == 0 else ""
                    )
                    sha_short = full_head_sha[:7] if full_head_sha else "unknown"
                    lines = content.splitlines()
                    in_target_round = False
                    in_raw_output = False
                    fence: tuple[str, int] | None = None
                    wrote_fix = False
                    has_blocking = False
                    new_lines: list[str] = []
                    for line in lines:
                        fence, inside_fence = _advance_markdown_fence(line, fence)
                        stripped = line.strip()
                        if not inside_fence:
                            if heading := _ACTIVE_ROUND_HEADING_RE.match(stripped):
                                in_target_round = int(heading.group(1)) == round_num
                                in_raw_output = False
                            elif _LEVEL2_HEADING_RE.match(stripped):
                                in_target_round = False
                                in_raw_output = False
                        if in_target_round and not inside_fence:
                            if stripped.startswith("Raw output:"):
                                in_raw_output = True
                            if not in_raw_output and re.match(
                                r"^\|\s*(?:\d+|[A-Za-z]+-\d+)\s*\|", line
                            ):
                                parts = line.split("|")
                                if len(parts) >= 6:
                                    sev = (
                                        re.sub(r"[`*_\[\]]", "", parts[2])
                                        .strip()
                                        .lower()
                                    )
                                    if sev in ("critical", "important"):
                                        has_blocking = True
                                    current_dec = parts[-2].strip()
                                    if not current_dec.startswith(
                                        ("fixed in ", "dismissed: ")
                                    ):
                                        parts[-2] = f" fixed in {sha_short} "
                                        line = "|".join(parts)
                                        wrote_fix = True
                        new_lines.append(line)
                    if wrote_fix and not has_blocking and full_head_sha:
                        new_lines = self._upsert_post_sweep_sha(
                            new_lines, round_num, full_head_sha
                        )
                    file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

                if self._is_git_repo(self.root):
                    status_res = subprocess.run(
                        ["git", "status", "--porcelain"],
                        cwd=self.root,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if status_res.returncode == 0 and status_res.stdout.strip():
                        subprocess.run(["git", "add", "-A"], cwd=self.root, check=False)
                        commit_title = f"[{self.epic_slug.upper()}] Record review decisions for round {round_num}"
                        subprocess.run(
                            ["git", "commit", "-m", commit_title],
                            cwd=self.root,
                            capture_output=True,
                            check=False,
                        )
        except rer_mod.ReviewTargetLockError as exc:
            self.state.last_error = str(exc)
            self.save_state()
            print(f"warning: {exc}", file=sys.stderr)
            return False
        return True

    def _commit_clean_review_artifact(self, round_num: int) -> bool:
        """Commit only review_results.md on AUTO_PASS_CLEAN so fast-path Gate 4 rebind sees a clean tree."""
        review_rel = f".devtool/epic/{self.epic_slug}/review_results.md"
        review_file = self.root / review_rel
        if not review_file.is_file():
            return True
        resolved_root = self.root.resolve()
        if not any(
            (p / ".git").exists() for p in (resolved_root, *resolved_root.parents)
        ):
            return True

        status_res = subprocess.run(
            ["git", "status", "--porcelain", "-uall", "--", review_rel],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if status_res.returncode != 0 or not status_res.stdout.strip():
            return True

        add_res = subprocess.run(
            ["git", "add", "--", review_rel],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if add_res.returncode != 0:
            detail = (add_res.stderr or add_res.stdout or "").strip()
            self.state.last_error = f"Failed to stage {review_rel} for round {round_num}: {detail or f'exit {add_res.returncode}'}"
            return False

        commit_title = (
            f"[{self.epic_slug.upper()}] Record cross-model review round {round_num}"
        )
        commit_res = subprocess.run(
            ["git", "commit", "-m", commit_title, "--", review_rel],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if commit_res.returncode != 0:
            detail = (commit_res.stderr or commit_res.stdout or "").strip()
            self.state.last_error = f"Failed to commit {review_rel} for round {round_num}: {detail or f'exit {commit_res.returncode}'}"
            return False
        return True

    def _parse_finding_rows(
        self,
        markdown_text: str,
        stage_label: str,
        target_round: int | None = None,
        *,
        armed_triage: bool = False,
    ) -> list[dict[str, str]]:
        """Parse finding rows from review markdown while ignoring fenced Raw output (and non-finding tables when armed)."""
        findings: list[dict[str, str]] = []
        current_round_num: int | None = None
        current_round_label = "Round 1"
        current_sha = ""
        fence: tuple[str, int] | None = None
        in_raw_output = False
        skip_non_finding_section = False
        outside_round = False  # in a section behind a round

        non_finding_heading_re = re.compile(
            r"^##\s+(?:Round\s+Comparison|Passes|Top\s+\d+\s+Highest-Risk\s+Findings)\b",
            re.IGNORECASE,
        )
        sha_re = re.compile(
            r"(?:Candidate\s+)?SHA\s*:\s*`?([0-9a-fA-F]{7,40})`?", re.IGNORECASE
        )
        header_skip = (
            {"id", "#", "finding", "item", "rank", "round", "pass"}
            if armed_triage
            else {"id", "#", "finding", "item"}
        )

        for raw_line in markdown_text.splitlines():
            stripped = raw_line.strip()
            fence, in_fence = _advance_markdown_fence(raw_line, fence)

            if not in_fence:
                r_match = _ACTIVE_ROUND_HEADING_RE.match(stripped)
                if r_match:
                    current_round_num = int(r_match.group(1))
                    current_round_label = f"Round {current_round_num}"
                    current_sha = ""
                    in_raw_output = False
                    skip_non_finding_section = False
                    outside_round = False
                    continue
                if current_round_num is not None and _LEVEL2_HEADING_RE.match(stripped):
                    outside_round = True
                    continue

                if armed_triage and not in_raw_output and re.match(r"^##\s+", stripped):
                    skip_non_finding_section = bool(
                        non_finding_heading_re.match(stripped)
                    )
                    continue

            if stripped.startswith("Raw output:"):
                in_raw_output = True
                continue

            if in_fence or in_raw_output or skip_non_finding_section or outside_round:
                continue

            if target_round is not None and current_round_num != target_round:
                continue

            sha_match = sha_re.search(stripped)
            if sha_match:
                current_sha = sha_match.group(1)[:7]
                continue

            if not (stripped.startswith("|") and stripped.endswith("|")):
                continue
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if len(cells) < 4:
                continue
            if all(re.fullmatch(r"[:\-\s]+", c or "-") for c in cells):
                continue
            if cells[0].lower() in header_skip:
                continue

            fid = cells[0]
            sev = "Important"
            target = ""
            problem = ""
            status = cells[-1]

            if len(cells) >= 5 and cells[1].lower() in {
                "critical",
                "important",
                "minor",
            }:
                sev = cells[1].capitalize()
                target = cells[2].strip("`")
                problem = cells[3]
                if armed_triage and len(cells) == 7:
                    proposed_action = cells[6]
                    status = (
                        proposed_action
                        if proposed_action.strip().lower().startswith("deferred:")
                        else "Open"
                    )
            elif cells[2].lower() in {"critical", "important", "minor"}:
                sev = cells[2].capitalize()
                target = cells[1].strip("`")
                problem = cells[3] if len(cells) > 4 else cells[1]
            else:
                sev = cells[1] if len(cells) > 1 else "Important"
                target = cells[2].strip("`") if len(cells) > 2 else ""
                problem = cells[3] if len(cells) > 3 else ""

            findings.append(
                {
                    "id": fid,
                    "stage": stage_label,
                    "round": current_round_label,
                    "round_num": str(current_round_num or 1),
                    "sha": current_sha,
                    "severity": sev,
                    "target": target,
                    "problem": problem,
                    "status": status,
                }
            )

        return findings

    def _extract_review_findings(
        self,
        kind: str,
        round_num: int,
        triage_stdout: str,
        *,
        armed_mode: bool | None = None,
    ) -> list[dict[str, str]]:
        """Extract open review findings for `round_num` from review artifact and triage output."""
        use_armed = (
            self._is_full_auto_armed() if armed_mode is None else bool(armed_mode)
        )
        findings: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        seen_ids: set[str] = set()
        closed_ids: set[str] = set()
        closed_keys: set[tuple[str, str]] = set()
        closed_prefixes = (
            ("fixed", "dismissed", "deferred", "resolved", "closed")
            if use_armed
            else ("fixed", "dismissed", "resolved", "closed")
        )

        is_principal = kind == "principal"
        stage_label = "Principal" if is_principal else "Cross-Model"
        review_filename = "principal_review.md" if is_principal else "review_results.md"
        review_file = self.root / ".devtool" / "epic" / self.epic_slug / review_filename
        if review_file.is_file():
            try:
                parsed = self._parse_finding_rows(
                    review_file.read_text(encoding="utf-8"),
                    stage_label=stage_label,
                    target_round=round_num,
                    armed_triage=use_armed,
                )
                for item in parsed:
                    fid = item.get("id", "").strip()
                    key = (item.get("target", ""), item.get("problem", ""))
                    st = item.get("status", "").strip().lower()
                    if st.startswith(closed_prefixes):
                        if use_armed:
                            if fid:
                                closed_ids.add(fid)
                            closed_keys.add(key)
                        continue
                    if key not in seen:
                        seen.add(key)
                        if use_armed and fid:
                            seen_ids.add(fid)
                        findings.append(item)
            except OSError:
                pass

        if triage_stdout.strip():
            parsed_triage = self._parse_finding_rows(
                triage_stdout,
                stage_label=stage_label,
                target_round=None,
                armed_triage=use_armed,
            )
            for item in parsed_triage:
                fid = item.get("id", "").strip()
                key = (item.get("target", ""), item.get("problem", ""))
                st = item.get("status", "").strip().lower()
                if st.startswith(closed_prefixes):
                    continue
                if use_armed:
                    if (
                        (fid and (fid in closed_ids or fid in seen_ids))
                        or key in closed_keys
                        or key in seen
                    ):
                        continue
                    seen.add(key)
                    if fid:
                        seen_ids.add(fid)
                    findings.append(item)
                elif key not in seen:
                    seen.add(key)
                    findings.append(item)

        return findings

    def _extract_cross_model_findings(
        self,
        round_num: int,
        triage_stdout: str,
        *,
        armed_mode: bool | None = None,
    ) -> list[dict[str, str]]:
        """Extract open Cross-Model findings for `round_num` from review_results.md and triage output."""
        return self._extract_review_findings(
            "code", round_num, triage_stdout, armed_mode=armed_mode
        )

    def _can_fast_track_code_findings(
        self,
        findings: list[dict[str, str]],
        triage_stdout: str,
    ) -> bool:
        """Return True only when all open findings verify cleanly against real non-contract source files."""
        if not findings:
            return False

        escalation_markers = (
            "shared-contracts",
            "shared_contracts",
            "critical_conflict",
            "shared_contract_conflict",
            "debatable",
            "ambiguous",
            "architectural state transition",
            "trade-off",
            "tradeoff",
            "not shown",
            "false positive",
        )
        triage_lower = triage_stdout.lower()
        if any(marker in triage_lower for marker in escalation_markers):
            return False

        for item in findings:
            sev = item.get("severity", "").strip().lower()
            if sev not in {"important", "minor"}:
                return False

            combined = " ".join(
                [
                    item.get("target", ""),
                    item.get("problem", ""),
                    item.get("status", ""),
                ]
            ).lower()
            if any(marker in combined for marker in escalation_markers):
                return False

            raw_target = item.get("target", "").strip().strip("`")
            if not raw_target:
                return False
            path_part = re.split(r"[:#]", raw_target, maxsplit=1)[0].strip()
            line_part = (
                raw_target[len(path_part) + 1 :].strip()
                if len(raw_target) > len(path_part)
                else ""
            )

            if (
                not path_part
                or path_part.endswith(".md")
                or path_part.startswith(
                    (".devtool/", "shared-contracts/", "shared_contracts/")
                )
            ):
                return False

            target_path = self.root / path_part
            if not target_path.is_file():
                return False

            line_num_match = re.match(r"^L?(\d+)", line_part)
            if line_num_match:
                line_num = int(line_num_match.group(1))
                try:
                    total_lines = len(
                        target_path.read_text(encoding="utf-8").splitlines()
                    )
                except OSError:
                    return False
                if line_num < 1 or line_num > total_lines:
                    return False

        return True

    def _resolve_kit_script(self, rel_path: str) -> Path:
        """Resolve a kit script from self.root first, falling back to KIT_ROOT."""
        local = self.root / rel_path
        if local.is_file():
            return local
        return KIT_ROOT / rel_path

    def _try_fast_path_gate4_rebind(self) -> tuple[bool, str]:
        """Attempt the Gate 4 fast-path receipt re-bind when the code tree is unchanged.

        The review check and the audit run before the re-bind (for a receipt that is only marked before
        the review, inside `finalize_pre_review_receipt`), so it takes as long as they do, not under 2 s.
        """
        receipt_file = self.root / "build" / "quality" / "gate4_receipt.json"
        if not receipt_file.is_file():
            return False, "missing_receipt"
        try:
            raw_receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False, "corrupt_receipt"
        if not isinstance(raw_receipt, dict) or raw_receipt.get("status") != "PASS":
            return False, "gate4_incomplete"
        if raw_receipt.get("gate4_complete") is not True:
            finalized = _verify_polyglot_registry().finalize_pre_review_receipt(
                self.root,
                epic_dir=self.epic_slug,
                base_ref=self.config.base_branch,
            )
            if finalized.get("status") == "PASS":
                return True, str(finalized.get("repository_sha") or "")
            return False, str(finalized.get("reason") or "rebind_ineligible")

        review_script = self._resolve_kit_script(
            "skills/dev-implementation/resources/scripts/run_external_review.py"
        )
        audit_script = self._resolve_kit_script(
            "skills/dev-implementation/resources/scripts/audit_epic.py"
        )
        if not review_script.is_file() or not audit_script.is_file():
            return False, "missing_gate4_check_scripts"

        check_res = subprocess.run(
            [
                sys.executable,
                str(review_script),
                "check",
                "--epic-dir",
                self.epic_slug,
                "--kind",
                "code",
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if check_res.returncode != 0:
            return False, f"review_check_failed: exit {check_res.returncode}"

        audit_res = subprocess.run(
            [
                sys.executable,
                str(audit_script),
                "--epic-dir",
                self.epic_slug,
                "--base",
                self.config.base_branch,
                "--require-proof",
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if audit_res.returncode != 0:
            return False, f"audit_epic_failed: exit {audit_res.returncode}"

        vpr = _verify_polyglot_registry()
        rebind_res = vpr.rebind_gate4_receipt_if_code_unchanged(
            self.root,
            profile="epic",
            base_ref=self.config.base_branch,
            require_negative_proof=True,
        )
        if rebind_res.get("status") != "PASS" or not rebind_res.get("rebound"):
            return False, str(rebind_res.get("reason") or "rebind_ineligible")

        head_sha = str(rebind_res.get("repository_sha") or "").strip() or (
            self._git_head_sha(self.root)
        )
        return True, head_sha

    def _complete_post_review_gate4(self) -> bool:
        """Complete post-review Gate 4 via fast-path receipt rebind when eligible, else full run_gate4."""
        if self._check_full_auto_ttl_or_halt():
            return False
        fast_ok, detail = self._try_fast_path_gate4_rebind()
        if fast_ok:
            if self._check_full_auto_ttl_or_halt():
                return False
            head_sha = detail or self._git_head_sha(self.root)
            self.state.last_commit_sha = head_sha
            if not self.sync_gate_ledger(
                4,
                f"Gate 4 fast-path receipt re-bound for SHA {head_sha}",
            ):
                self._halt_with_decision(
                    halt_reason="GATE_LEDGER_SYNC_FAILED",
                    checkpoint_event="runner_halted",
                    decision_kind="blocker",
                    decision_reason=_GATE_LEDGER_SYNC_FAILED_REASON,
                )
                return False
            self.state.active_stage = StageName.AWAITING_FINISH.value
            self.save_state()
            return self._maybe_complete_full_auto_epic()
        gate4_ok, _ = self.run_gate4()
        if gate4_ok:
            if self._check_full_auto_ttl_or_halt():
                return False
            self.state.active_stage = StageName.AWAITING_FINISH.value
            self.save_state()
            return self._maybe_complete_full_auto_epic()
        return False

    def _recorded_review_rounds(self, kind: str) -> int:
        """Count active rounds recorded in principal_review.md or review_results.md (ignoring fenced blocks)."""
        review = (
            self.root
            / ".devtool"
            / "epic"
            / self.epic_slug
            / ("principal_review.md" if kind == "principal" else "review_results.md")
        )
        if not review.is_file():
            return 0
        unfenced = _strip_markdown_fences(review.read_text(encoding="utf-8"))
        return sum(
            1
            for line in unfenced.splitlines()
            if _ACTIVE_ROUND_HEADING_RE.match(line.strip())
        )

    def _recorded_code_rounds(self) -> int:
        """Count the rounds recorded in the epic's review_results.md."""
        return self._recorded_review_rounds("code")

    def _handle_review_run_failure(
        self,
        kind: str,
        review_res: subprocess.CompletedProcess[str],
        rounds_before: int,
    ) -> bool:
        """Return True and halt cleanly when `run_external_review.py run` did not complete a round."""
        rc = review_res.returncode
        review_file = (
            self.root
            / ".devtool"
            / "epic"
            / self.epic_slug
            / ("principal_review.md" if kind == "principal" else "review_results.md")
        )
        no_new_round = (
            review_file.is_file()
            and self._recorded_review_rounds(kind) <= rounds_before
        )
        if rc == 0 or (rc == 1 and not no_new_round):
            return False

        if kind == "principal":
            self.state.principal_round = max(0, self.state.principal_round - 1)
        else:
            self.state.cross_model_round = max(0, self.state.cross_model_round - 1)

        stderr_lines = [
            line.strip()
            for line in (review_res.stderr or "").splitlines()
            if line.strip()
        ]
        exhausted_idx = next(
            (
                idx
                for idx, line in enumerate(stderr_lines)
                if "all review provider/profile candidates exhausted" in line.lower()
            ),
            None,
        )
        kept_lines = (
            stderr_lines[exhausted_idx:]
            if exhausted_idx is not None
            else stderr_lines[-12:]
        )
        detail = "\n".join(kept_lines) if kept_lines else f"review run exited {rc}"
        if rc == 3:
            has_quota = bool(
                re.search(
                    r"\bquota\b(?!\s+check\s+error)"
                    r"|5h_min_fraction|7d_min_fraction|agy_argon_min_fraction|kiro_min"
                    r"|SKIPPED\s*\(\s*exhausted\s*\)"
                    r"|status[=:]EXHAUSTED"
                    r"|SKIPPED\s*\([^\n]*(?:monthly=|claude5h=|Argon=)[^\n]*status=ACTIVE",
                    review_res.stderr or "",
                    re.IGNORECASE,
                )
            )
            self._halt_with_decision(
                halt_reason="REVIEW_PROVIDERS_EXHAUSTED",
                checkpoint_event="quota_low" if has_quota else "model_unavailable",
                decision_kind="quota" if has_quota else "blocker",
                decision_reason=f"All external review provider/profile pairs exhausted:\n{detail}",
            )
            return True

        self._halt_with_decision(
            halt_reason="REVIEW_EXECUTION_FAILED",
            checkpoint_event="model_unavailable",
            decision_kind="blocker",
            decision_reason=f"External review failed before verdict (exit {rc}): {detail}",
        )
        return True

    def step_cross_model_review(self) -> bool:
        """Execute Stage 3 Cross-Model Review loop with risk-routed fix planning."""
        self.state.active_stage = StageName.CROSS_MODEL_REVIEW.value
        if self._check_full_auto_ttl_or_halt():
            return False
        review_script = self._resolve_kit_script(
            "skills/dev-implementation/resources/scripts/run_external_review.py"
        )

        max_rounds = self._resolve_external_review_bounds("code")
        in_arbiter_extra_round = self._has_pending_arbiter_extra_round(
            "code", max_rounds
        )
        effective_max_rounds = max_rounds + 1 if in_arbiter_extra_round else max_rounds
        priority = self._resolve_review_provider_priority()

        while self.state.cross_model_round < effective_max_rounds:
            halted, was_armed = self._refresh_full_auto_armed_or_halt()
            if halted:
                return False
            self.state.cross_model_round += 1
            round_num = self.state.cross_model_round
            self.save_state()

            cmd = [
                sys.executable,
                str(review_script),
                "run",
                "--kind",
                "code",
                "--epic-dir",
                self.epic_slug,
                "--base",
                self.config.base_branch,
                "--auto-quota",
                "--max-rounds",
                str(max_rounds),
            ]
            if in_arbiter_extra_round:
                cmd.append("--force")
            review_idle = _effective_review_idle_timeout(
                self.config.idle_timeout_seconds
            )
            cmd.extend(
                ["--idle-timeout", "0" if review_idle <= 0 else str(review_idle)]
            )
            if priority:
                cmd.extend(["--provider-priority", ",".join(priority)])
            rounds_before = self._recorded_review_rounds("code")
            review_env = inject_worktree_kit_env(os.environ, self.root)
            review_res = subprocess.run(
                cmd,
                cwd=self.root,
                env=review_env,
                capture_output=True,
                text=True,
                check=False,
            )
            if self._handle_review_run_failure("code", review_res, rounds_before):
                return False
            if in_arbiter_extra_round and round_num > max_rounds:
                self._set_pending_arbiter_extra_round("code", False)

            triage_cmd = [
                sys.executable,
                str(review_script),
                "triage",
                "--kind",
                "code",
                "--epic-dir",
                self.epic_slug,
                "--max-rounds",
                str(max_rounds),
            ]
            triage_res = subprocess.run(
                triage_cmd, cwd=self.root, capture_output=True, text=True, check=False
            )
            triage_stdout = triage_res.stdout
            halted, is_armed = self._refresh_full_auto_armed_or_halt()
            if halted:
                return False

            cb = (
                self._evaluate_armed_circuit_breaker(
                    "code", round_num, triage_stdout=triage_stdout
                )
                if (is_armed or was_armed or in_arbiter_extra_round)
                else self.evaluate_circuit_breakers(
                    "code", round_num, triage_stdout=triage_stdout
                )
            )
            if is_armed and self._handle_armed_review_position(
                "code", round_num, cb, triage_stdout
            ):
                return False
            review_artifact = (
                self.root / ".devtool" / "epic" / self.epic_slug / "review_results.md"
            )
            code_expected_rev, code_expected_sha = (
                _capture_active_round_identity(review_artifact, round_num)
                if review_artifact.is_file()
                else (None, None)
            )
            if cb:
                if not is_armed:
                    if was_armed or in_arbiter_extra_round:
                        self._halt_on_mid_review_disarm(
                            "cross_model_review", round_num, halt_code=cb
                        )
                        return False
                    self.state.active_stage = StageName.HALTED.value
                    self.state.halt_reason = cb
                    self.save_state()
                    print(f"\n🛑 {cb}\n")
                    return False

                fam = _load_full_auto_module()
                if in_arbiter_extra_round or round_num > max_rounds:
                    self._hard_halt_full_auto(
                        "PIVOT_EXHAUSTED_FIX_LOOP",
                        f"Cross-Model Review circuit breaker ({cb}) persisted after post-Round-{max_rounds} Arbiter Convergence Pass (Round {round_num}).",
                    )
                    return False
                if round_num >= max_rounds:
                    if not fam.consume_arbiter_extra_round(self.root, self.epic_slug):
                        self._hard_halt_full_auto(
                            "PIVOT_EXHAUSTED_FIX_LOOP",
                            f"Critical finding(s) persisted after post-Round-{max_rounds} Arbiter Convergence Pass (Round {round_num}, {cb}).",
                        )
                        return False
                    effective_max_rounds = max_rounds + 1
                    in_arbiter_extra_round = True

                findings = self._extract_cross_model_findings(
                    round_num, triage_stdout, armed_mode=True
                )
                if not self._run_quota_gate(
                    ("orchestrator", "programmer", "ai_architect_reviewer")
                ):
                    return False

                plan_status, criteria, plan_md = self._draft_fix_plan(
                    round_num,
                    triage_stdout,
                    full_auto_arbiter=True,
                    stage_name="cross_model_review",
                    circuit_breaker_trigger=cb,
                )
                if plan_status == "HALTED":
                    return False
                if plan_status in {"HARD_HALT", "ESCALATE"}:
                    halt_code = criteria[0] if criteria else "TIER1_CRITICAL_CONFLICT"
                    self._hard_halt_full_auto(
                        halt_code,
                        plan_md
                        or f"Role 2.1 Arbiter hard-halted Cross-Model Review round {round_num} ({cb}).",
                        raw_criteria=criteria,
                    )
                    return False

                halted, still_armed = self._refresh_full_auto_armed_or_halt()
                if halted:
                    return False
                if not still_armed:
                    self._halt_on_mid_review_disarm(
                        "cross_model_review", round_num, halt_code=cb
                    )
                    return False

                self.state.last_verdict = "PLANNED"
                self.save_state()
                applied = self._apply_code_fixes(
                    round_num,
                    plan_text=plan_md,
                    findings=findings or None,
                    review_artifact=review_artifact
                    if review_artifact.is_file()
                    else None,
                    mode="apply-plan",
                )
                if not applied:
                    self.save_state()
                    return False

                self._bind_round_arbiter_decisions_sha(round_num)
                if (
                    _call_with_round_identity(
                        self._record_review_decisions,
                        round_num,
                        expected_revision=code_expected_rev,
                        expected_round_sha=code_expected_sha,
                    )
                    is False
                ):
                    self.save_state()
                    return False

                scoped_ok, msg = self.run_intermediate_check()
                if not scoped_ok:
                    self.state.last_error = f"Intermediate scoped check failed after round {round_num} fixes: {msg}"
                    self.save_state()
                    return False

                if in_arbiter_extra_round and round_num == max_rounds:
                    self._set_pending_arbiter_extra_round("code", True)

                continue

            action_match = re.search(r"-\s+\*\*Action\*\*:\s*([^\n]+)", triage_stdout)
            action = action_match.group(1).strip() if action_match else ""

            if action == "AUTO_PASS_CLEAN":
                if in_arbiter_extra_round and not is_armed:
                    self._halt_on_mid_review_disarm("cross_model_review", round_num)
                    return False
                print("AUTO_PASS_CLEAN: 0 findings. Finalizing Gate 4...")
                if not self._commit_clean_review_artifact(round_num):
                    self.save_state()
                    return False
                return self._complete_post_review_gate4()

            findings = self._extract_cross_model_findings(
                round_num,
                triage_stdout,
                armed_mode=bool(is_armed or in_arbiter_extra_round),
            )
            if (
                in_arbiter_extra_round
                and round_num > max_rounds
                and any(
                    item.get("severity", "").strip().lower()
                    in {"critical", "important"}
                    for item in findings
                )
            ):
                self._hard_halt_full_auto(
                    "PIVOT_EXHAUSTED_FIX_LOOP",
                    f"Blocking finding(s) persisted in post-Round-{max_rounds} Arbiter Convergence Pass (Round {round_num}).",
                )
                return False

            if action == "AUTO_PASS_FINAL_MINOR_SWEEP":
                halted, is_armed = self._refresh_full_auto_armed_or_halt()
                if halted:
                    return False
                if (was_armed or in_arbiter_extra_round) and not is_armed:
                    self._halt_on_mid_review_disarm("cross_model_review", round_num)
                    return False
                print(
                    "AUTO_PASS_FINAL_MINOR_SWEEP: Sweeping minor findings in single pass..."
                )
                if not self._run_quota_gate(("orchestrator", "programmer")):
                    return False
                halted, still_armed = self._refresh_full_auto_armed_or_halt()
                if halted:
                    return False
                if (was_armed or in_arbiter_extra_round) and not still_armed:
                    self._halt_on_mid_review_disarm("cross_model_review", round_num)
                    return False
                if not self._apply_code_fixes(
                    round_num,
                    findings=findings or None,
                    review_artifact=review_artifact
                    if review_artifact.is_file()
                    else None,
                    mode="fast-track",
                ):
                    self.save_state()
                    return False
                if (
                    _call_with_round_identity(
                        self._record_review_decisions,
                        round_num,
                        expected_revision=code_expected_rev,
                        expected_round_sha=code_expected_sha,
                    )
                    is False
                ):
                    self.save_state()
                    return False
                return self._complete_post_review_gate4()

            if action == "AUTO_PASS_FINAL_SWEEP":
                halted, is_armed = self._refresh_full_auto_armed_or_halt()
                if halted:
                    return False
                if (was_armed or in_arbiter_extra_round) and not is_armed:
                    self._halt_on_mid_review_disarm("cross_model_review", round_num)
                    return False
                print("AUTO_PASS_FINAL_SWEEP: Final review round sweep...")
                if not self._run_quota_gate(("orchestrator", "programmer")):
                    return False
                halted, still_armed = self._refresh_full_auto_armed_or_halt()
                if halted:
                    return False
                if (was_armed or in_arbiter_extra_round) and not still_armed:
                    self._halt_on_mid_review_disarm("cross_model_review", round_num)
                    return False
                if not self._apply_code_fixes(
                    round_num,
                    findings=findings or None,
                    review_artifact=review_artifact
                    if review_artifact.is_file()
                    else None,
                    mode="fast-track",
                ):
                    self.save_state()
                    return False
                if (
                    _call_with_round_identity(
                        self._record_review_decisions,
                        round_num,
                        expected_revision=code_expected_rev,
                        expected_round_sha=code_expected_sha,
                    )
                    is False
                ):
                    self.save_state()
                    return False
                return self._complete_post_review_gate4()

            if action == "AUTO_FIX_ELIGIBLE":
                halted, is_armed = self._refresh_full_auto_armed_or_halt()
                if halted:
                    return False
                if (was_armed or in_arbiter_extra_round) and not is_armed:
                    self._halt_on_mid_review_disarm("cross_model_review", round_num)
                    return False
                fast_track = self._can_fast_track_code_findings(findings, triage_stdout)
                gate_personas = (
                    ("orchestrator", "programmer")
                    if fast_track
                    else ("orchestrator", "programmer", "ai_architect_reviewer")
                )
                if not self._run_quota_gate(gate_personas):
                    return False

                if fast_track:
                    halted, still_armed = self._refresh_full_auto_armed_or_halt()
                    if halted:
                        return False
                    if (was_armed or in_arbiter_extra_round) and not still_armed:
                        self._halt_on_mid_review_disarm("cross_model_review", round_num)
                        return False
                    applied = self._apply_code_fixes(
                        round_num,
                        findings=findings,
                        review_artifact=review_artifact
                        if review_artifact.is_file()
                        else None,
                        mode="fast-track",
                    )
                else:
                    plan_status, criteria, plan_md = self._draft_fix_plan(
                        round_num,
                        triage_stdout,
                        full_auto_arbiter=is_armed,
                        stage_name="cross_model_review",
                    )
                    if plan_status == "HALTED":
                        return False
                    if plan_status == "HARD_HALT":
                        halt_code = (
                            criteria[0] if criteria else "TIER1_CRITICAL_CONFLICT"
                        )
                        self._hard_halt_full_auto(
                            halt_code,
                            plan_md
                            or f"Role 2.1 Arbiter hard-halted Cross-Model Review round {round_num}.",
                            raw_criteria=criteria,
                        )
                        return False
                    if plan_status == "ESCALATE":
                        self._escalate_fix_plan(round_num, criteria)
                        return False

                    halted, still_armed = self._refresh_full_auto_armed_or_halt()
                    if halted:
                        return False
                    if (was_armed or in_arbiter_extra_round) and not still_armed:
                        self._halt_on_mid_review_disarm("cross_model_review", round_num)
                        return False

                    self.state.last_verdict = "PLANNED"
                    self.save_state()
                    applied = self._apply_code_fixes(
                        round_num,
                        plan_text=plan_md,
                        findings=findings or None,
                        review_artifact=review_artifact
                        if review_artifact.is_file()
                        else None,
                        mode="apply-plan",
                    )

                if not applied:
                    self.save_state()
                    return False

                if is_armed and not fast_track:
                    self._bind_round_arbiter_decisions_sha(round_num)
                if (
                    _call_with_round_identity(
                        self._record_review_decisions,
                        round_num,
                        expected_revision=code_expected_rev,
                        expected_round_sha=code_expected_sha,
                    )
                    is False
                ):
                    self.save_state()
                    return False

                # Run intermediate scoped verification (reserve full Gate 4 for final convergence)
                scoped_ok, msg = self.run_intermediate_check()
                if not scoped_ok:
                    self.state.last_error = f"Intermediate scoped check failed after round {round_num} fixes: {msg}"
                    self.save_state()
                    return False

        if self._is_raw_full_auto_armed() or in_arbiter_extra_round:
            self._hard_halt_full_auto(
                "PIVOT_EXHAUSTED_FIX_LOOP",
                f"Cross-Model Review exhausted max rounds ({effective_max_rounds}) with unresolved Critical findings.",
            )
            return False

        self.state.active_stage = StageName.HALTED.value
        self.state.halt_reason = "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)"
        self.save_state()
        return False

    def _collect_report_findings(self) -> list[dict[str, str]]:
        """Collect real findings across principal_review.md and review_results.md ranked by risk."""
        epic_dir = self.root / ".devtool" / "epic" / self.epic_slug
        collected: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()

        for filename, stage_label in (
            ("review_results.md", "Cross-Model"),
            ("principal_review.md", "Principal"),
        ):
            artifact = epic_dir / filename
            if not artifact.is_file():
                continue
            try:
                parsed = self._parse_finding_rows(
                    artifact.read_text(encoding="utf-8"),
                    stage_label=stage_label,
                    target_round=None,
                    armed_triage=self._is_full_auto_armed(),
                )
            except OSError:
                continue
            for item in parsed:
                key = (item.get("target", ""), item.get("problem", ""))
                if key not in seen:
                    seen.add(key)
                    collected.append(item)

        sev_rank = {"critical": 0, "important": 1, "minor": 2}
        risk_keywords = (
            "shared-contracts",
            "security",
            "race",
            "concurrency",
            "worktree",
            "crash",
            "null",
            "lease",
            "timeout",
            "corruption",
            "auth",
        )

        def sort_key(item: dict[str, str]) -> tuple[int, int, int, int]:
            sev = item.get("severity", "").strip().lower()
            s_rank = sev_rank.get(sev, 3)
            st = item.get("status", "").strip().lower()
            open_rank = 0 if st in {"", "open", "pending"} else 1
            prob_lower = (
                item.get("problem", "") + " " + item.get("target", "")
            ).lower()
            kw_rank = 0 if any(kw in prob_lower for kw in risk_keywords) else 1
            r_num = int(item.get("round_num", "1") or "1")
            return (s_rank, open_rank, kw_rank, -r_num)

        return sorted(collected, key=sort_key)

    def _render_full_auto_decisions_section(self) -> str:
        """Render Full Auto Mode autonomous decisions section when state or ledger exists."""
        primary = _fast_primary_root_hint(self.root)
        fam = _load_full_auto_module()
        norm_slug = fam.normalize_epic_slug(self.epic_slug)
        ledger_exists = bool(
            norm_slug
            and (
                primary
                / ".devtool"
                / "state"
                / f"full_auto_decisions.{norm_slug}.jsonl"
            ).is_file()
        )
        if not _has_full_auto_state_file(self.root) and not ledger_exists:
            return ""
        raw_state = fam.read_full_auto_state(self.root)
        targets = {
            fam.normalize_epic_slug(str(t))
            for t in (raw_state.get("target_epics") or [])
            if str(t).strip()
        }
        completed = {
            fam.normalize_epic_slug(str(c))
            for c in (raw_state.get("completed_epics") or [])
            if str(c).strip()
        }
        if (
            not ledger_exists
            and norm_slug not in targets
            and norm_slug not in completed
        ):
            return ""
        return str(
            fam.render_decisions_report(
                self.root,
                epics=[self.epic_slug],
                include_partial_recovery=False,
            )
        ).strip()

    def _read_quality_receipt(self, name: str) -> tuple[str, dict[str, Any]]:
        """State and content of `build/quality/<name>`; the content is empty unless the state is `current`.

        `absent`: the file is missing, unreadable or not a JSON object. `current`: its `code_tree_sha`
        equals the code-tree fingerprint at HEAD, which the runner's own ledger commit leaves alone.
        `stale`: any other receipt, including one whose fingerprint cannot be compared.
        """
        try:
            data = json.loads(
                (self.root / "build" / "quality" / name).read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            return "absent", {}
        if not isinstance(data, dict):
            return "absent", {}
        try:
            tree = _verify_polyglot_registry().compute_code_tree_fingerprint(self.root)
        except (OSError, RuntimeError):
            return "stale", {}
        if data.get("code_tree_sha") != tree:
            return "stale", {}
        return "current", data

    def _receipt_status_text(
        self, name: str, describe: Callable[[dict[str, Any]], str]
    ) -> str:
        """`describe(receipt)` for a current receipt, else `UNKNOWN (no receipt)` or `UNKNOWN (stale receipt)`."""
        state, receipt = self._read_quality_receipt(name)
        if state == "current":
            return describe(receipt)
        return f"UNKNOWN ({'stale' if state == 'stale' else 'no'} receipt)"

    def _human_read_line(self) -> str:
        """The `HUMAN_READ_REQUIRED:` line of a current `epic_audit.json`, else the missing-receipt form.

        The review codes are the ones the record at `HEAD` gives, never the receipt's: a receipt written
        with `--critic-not-due` / `--review-not-due` holds none, and a `docs/**` commit can leave it
        current while the record goes stale.
        """
        _, audit = self._read_quality_receipt("epic_audit.json")
        human, reasons = audit.get("human_read"), audit.get("reasons")
        if not (
            isinstance(human, bool)
            and isinstance(reasons, list)
            and all(isinstance(code, str) for code in reasons)
        ):
            return "HUMAN_READ_REQUIRED: yes reasons=audit-receipt-missing"
        stale_review_codes = {
            "review-concerns",
            "same-family-review",
            "review-missing",
            "critic-concerns",
            "critic-missing",
        }
        codes = [code for code in reasons if code not in stale_review_codes]
        for review_code in self._review_reason_codes():
            if review_code not in codes:
                codes.append(review_code)
        return f"HUMAN_READ_REQUIRED: {'yes' if human or codes else 'no'} reasons={','.join(codes) or 'none'}"

    def _observations_addressed_line(self) -> str:
        """The `OBSERVATIONS_ADDRESSED:` line of a current `epic_audit.json`, else the unknown form."""
        state, audit = self._read_quality_receipt("epic_audit.json")
        value = audit.get("observations_addressed") if state == "current" else None
        unknown = "OBSERVATIONS_ADDRESSED: unknown (no current audit receipt)"
        if not isinstance(value, dict):
            return unknown
        resolved, partial = value.get("resolved"), value.get("partial")
        if not (
            isinstance(resolved, list)
            and isinstance(partial, list)
            and all(
                isinstance(obs_id, int) and not isinstance(obs_id, bool)
                for obs_id in (*resolved, *partial)
            )
        ):
            return unknown
        text = {
            "missing": "section missing",
            "malformed": "malformed",
            "none": "none declared",
            "declared": (
                f"resolved={','.join(map(str, resolved)) or 'none'} "
                f"partial={','.join(map(str, partial)) or 'none'}"
            ),
        }.get(str(value.get("state")))
        return unknown if text is None else f"OBSERVATIONS_ADDRESSED: {text}"

    def render_final_executive_report(self) -> str:
        """Render final executive markdown report synthesizing real findings across all rounds."""
        candidate_sha = self.state.last_commit_sha or ""
        if not candidate_sha and self._is_git_repo(self.root):
            rev_res = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=self.root,
                capture_output=True,
                text=True,
                check=False,
            )
            if rev_res.returncode == 0 and rev_res.stdout.strip():
                candidate_sha = rev_res.stdout.strip()
        if not candidate_sha:
            candidate_sha = "HEAD"

        principal_max_rounds = self._resolve_external_review_bounds("principal")
        cross_model_max_rounds = self._resolve_external_review_bounds("code")
        all_findings = self._collect_report_findings()
        top_findings = all_findings[:3]
        gate4_text = self._receipt_status_text("gate4_receipt.json", _gate4_status_text)
        proof_text = self._receipt_status_text(
            "negative_proof.json", _negative_proof_text
        )
        lines = [
            f"# Executive Review Report: Epic '{self.epic_slug}'",
            "",
            self._human_read_line(),
            *(_load_bearing_gate5_lines(self.root) or []),
            "",
            *_critic_gate5_block(self.root, self.epic_slug, self.config.base_branch),
            "",
            self._observations_addressed_line(),
            "",
            "## Review Lifecycle Summary",
            f"- **Principal Review Rounds**: {self.state.principal_round} / {principal_max_rounds}",
            f"- **Cross-Model Review Rounds**: {self.state.cross_model_round} / {cross_model_max_rounds}",
            f"- **Candidate SHA**: `{candidate_sha}`",
            f"- **Gate 4 Status**: {gate4_text}",
            f"- **Negative Proof**: {proof_text}",
            f"- **Completed Tasks ({len(self.state.completed_tasks)})**: {', '.join(self.state.completed_tasks)}",
            "",
            "## Top 3 Highest-Risk Findings (Synthesized Across All Rounds)",
        ]
        if len(all_findings) > len(top_findings):
            lines.append(f"showing {len(top_findings)} of {len(all_findings)} findings")
        lines += [
            "",
            "| # | Round | Area / Path | Risk / Severity | Resolution / Status |",
            "|---|-------|-------------|-----------------|---------------------|",
        ]

        if top_findings:
            for idx, item in enumerate(top_findings, start=1):
                r_label = (
                    f"{item.get('stage', 'Review')} {item.get('round', 'Round 1')}"
                )
                area = item.get("target") or item.get("id") or "Repository"
                fid = item.get("id", "").strip()
                if fid and fid not in area:
                    area = f"{fid}: {area}"
                sev = item.get("severity", "Important")
                prob = item.get("problem", "").replace("|", "/")
                risk_col = f"{sev} ({prob})" if prob else sev
                status = item.get("status") or "Open"
                sha = item.get("sha", "")
                if sha and sha not in status:
                    status = f"{status} (Candidate `{sha}`)"
                lines.append(f"| {idx} | {r_label} | {area} | {risk_col} | {status} |")
        else:
            lines.append(
                "| 1 | All Rounds | Reviewed Epic & Repository Artifacts | 0 Open High-Risk Findings | Gate 4 Verified |"
            )

        fam_decisions = self._render_full_auto_decisions_section()
        if fam_decisions:
            lines.extend(["", fam_decisions])

        lines.extend(
            [
                "",
                "## Gate 5 Candidate Readiness",
                "- Pipeline State: `AWAITING_FINISH`",
                "- Next Action: Proceed to `/finishing-a-development-branch` to review, squash/merge to local base branch, and archive epic.",
            ]
        )
        return "\n".join(lines)


def _resolve_epic_dir_for_queue(primary_root: Path, raw_ident: str) -> tuple[str, str]:
    """Resolve `(epic_dir_name, normalized_slug)` under `<primary_root>/.devtool/epic/`."""
    fam = _load_full_auto_module()
    cleaned = raw_ident.strip()
    norm_slug = fam.normalize_epic_slug(cleaned)
    epic_base = primary_root / ".devtool" / "epic"
    candidates = [
        cleaned,
        cleaned.replace("-", "_"),
        cleaned.replace("_", "-"),
        norm_slug,
        norm_slug.replace("-", "_"),
    ]
    for cand in candidates:
        if cand and (epic_base / cand).is_dir():
            return cand, norm_slug
    with contextlib.suppress(Exception):
        resolved = _sync_task_status().find_epic_dir_for_slug(primary_root, cleaned)
        if resolved and (epic_base / resolved).is_dir():
            return str(resolved), norm_slug
    return cleaned, norm_slug


def _hld_status_is_done(primary_root: Path, epic_dir_name: str) -> bool:
    """Return True when an epic's HLD metadata explicitly declares `- **Status**: Done`."""
    hld_path = _epic_docs().resolve_epic_doc(
        primary_root / ".devtool" / "epic" / epic_dir_name, epic_dir_name
    )
    if hld_path is None or not hld_path.is_file():
        return False
    try:
        text = hld_path.read_text(encoding="utf-8")
    except OSError:
        return False
    match = re.search(r"^-\s*\*\*Status\*\*:\s*(.+)$", text, re.MULTILINE)
    if not match:
        return False
    return match.group(1).strip().strip("`").strip('"').lower().startswith("done")


def _topological_order_queue_epics(
    primary_root: Path, raw_epics: Sequence[str]
) -> tuple[list[dict[str, Any]], str | None]:
    """Topologically order queued epics by HLD `Depends on epic`, preserving input tie-break."""
    tc = _task_contract()
    ed = _epic_docs()

    items_by_norm: dict[str, dict[str, Any]] = {}
    input_order: list[str] = []
    for raw in raw_epics:
        text = str(raw).strip()
        if not text:
            continue
        epic_dir, norm_slug = _resolve_epic_dir_for_queue(primary_root, text)
        if not norm_slug:
            return [], f"Invalid epic slug in queue: {raw!r}"
        if norm_slug in items_by_norm:
            continue
        hld_path = ed.resolve_epic_doc(
            primary_root / ".devtool" / "epic" / epic_dir, epic_dir
        )
        hld_text = ""
        if hld_path is not None and hld_path.is_file():
            with contextlib.suppress(OSError):
                hld_text = hld_path.read_text(encoding="utf-8")
        raw_deps = tc.parse_depends_on_epics(hld_text) if hld_text else []
        dep_entries: list[tuple[str, str]] = []
        for dep in raw_deps:
            dep_dir, dep_norm = _resolve_epic_dir_for_queue(primary_root, dep)
            if dep_norm == norm_slug:
                return [], f"Depends on epic self-cycle detected on '{norm_slug}'"
            if dep_norm and all(d[1] != dep_norm for d in dep_entries):
                dep_entries.append((dep_dir, dep_norm))
        items_by_norm[norm_slug] = {
            "norm_slug": norm_slug,
            "epic_dir": epic_dir,
            "deps": dep_entries,
        }
        input_order.append(norm_slug)

    # Kahn's algorithm restricted to in-queue edges, preserving input order on ties
    in_degree: dict[str, int] = {slug: 0 for slug in input_order}
    dependents: dict[str, list[str]] = {slug: [] for slug in input_order}
    for slug in input_order:
        for _dep_dir, dep_norm in items_by_norm[slug]["deps"]:
            if dep_norm in items_by_norm:
                in_degree[slug] += 1
                dependents[dep_norm].append(slug)

    ordered: list[dict[str, Any]] = []
    remaining = list(input_order)
    while remaining:
        ready = [s for s in remaining if in_degree[s] == 0]
        if not ready:
            return (
                [],
                f"CYCLIC_OR_BROKEN_DAG: dependency cycle among {', '.join(remaining)}",
            )
        picked = ready[0]
        remaining.remove(picked)
        ordered.append(items_by_norm[picked])
        for child in dependents[picked]:
            in_degree[child] -= 1

    # Also check external HLD dependency graph for cycles via task_contract
    for item in ordered:
        hld_path = ed.resolve_epic_doc(
            primary_root / ".devtool" / "epic" / item["epic_dir"], item["epic_dir"]
        )
        if hld_path is not None and hld_path.is_file():
            _, dep_errors = tc.resolve_prerequisite_epic_dirs(
                primary_root,
                hld_path.read_text(encoding="utf-8"),
                item["epic_dir"],
            )
            cycle_errs = [e for e in dep_errors if "cycle" in e.lower()]
            if cycle_errs:
                return [], f"CYCLIC_OR_BROKEN_DAG: {'; '.join(cycle_errs)}"

    return ordered, None


def _verify_prereq_worktree_certified_fallback(
    primary_root: Path,
    epic_dir_name: str,
    target_slug: str,
    prereq_dirs: Sequence[str],
) -> list[str]:
    """Fallback Gate 4 worktree certification verifier when sync_task_status lacks allow_gate4_worktree."""
    fam = _load_full_auto_module()
    sts = _sync_task_status()
    bp = _bookkeeping_paths()
    blockers: list[str] = []

    for p_dir in prereq_dirs:
        if _hld_status_is_done(primary_root, p_dir):
            continue
        expired, _ = fam.enforce_ttl_or_halt(primary_root, target_slug)
        if expired or not fam.is_full_auto_armed(primary_root, target_slug):
            blockers.append(
                f"prerequisite epic '{p_dir}' is not Done or Gate-4-certified"
            )
            continue

        allowed_branch_refs = {
            f"refs/heads/epic/{v}"
            for v in (p_dir, p_dir.replace("_", "-"), p_dir.replace("-", "_"))
            if v
        }
        wt_path: Path | None = None
        wt_branch_ref = ""
        for variant in (p_dir, p_dir.replace("_", "-"), p_dir.replace("-", "_")):
            cand = primary_root / ".worktrees" / variant
            if not cand.is_dir():
                continue
            sym_res = subprocess.run(
                ["git", "-C", str(cand), "symbolic-ref", "-q", "HEAD"],
                capture_output=True,
                text=True,
                check=False,
            )
            branch_ref = sym_res.stdout.strip() if sym_res.returncode == 0 else ""
            if branch_ref in allowed_branch_refs:
                wt_path = cand
                wt_branch_ref = branch_ref
                break
        if wt_path is None:
            blockers.append(
                f"prerequisite epic '{p_dir}' is not Done or Gate-4-certified"
            )
            continue

        p_tasks = sts.task_files_in(wt_path / ".devtool" / "epic" / p_dir)
        tasks_ok = bool(p_tasks) and all(
            sts.parse_frontmatter(t.read_text(encoding="utf-8")).get("status") == "done"
            for t in p_tasks
        )
        receipt_path = wt_path / "build" / "quality" / "gate4_receipt.json"
        receipt_ok = False
        if tasks_ok and receipt_path.is_file():
            try:
                rdata = json.loads(receipt_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                rdata = None
            head_res = subprocess.run(
                ["git", "-C", str(wt_path), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                check=False,
            )
            wt_head = head_res.stdout.strip() if head_res.returncode == 0 else ""
            branch_head_res = subprocess.run(
                [
                    "git",
                    "-C",
                    str(wt_path),
                    "rev-parse",
                    "--verify",
                    f"{wt_branch_ref}^{{commit}}",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            branch_head = (
                branch_head_res.stdout.strip()
                if branch_head_res.returncode == 0
                else ""
            )
            status_res = subprocess.run(
                ["git", "-C", str(wt_path), "status", "--porcelain"],
                capture_output=True,
                text=True,
                check=False,
            )
            dirty_non_bookkeeping = False
            if status_res.returncode == 0:
                for line in status_res.stdout.splitlines():
                    if len(line) >= 4:
                        rel = line[3:].strip().split(" -> ")[-1]
                        if not bp.is_bookkeeping_path(rel, active_epic=p_dir):
                            dirty_non_bookkeeping = True
                            break
            if (
                isinstance(rdata, dict)
                and rdata.get("gate4_complete") is True
                and str(rdata.get("status") or "").strip().upper() == "PASS"
                and str(rdata.get("profile") or "").strip().lower() == "epic"
                and bool(wt_head)
                and branch_head == wt_head
                and str(rdata.get("repository_sha") or "").strip() == wt_head
                and not dirty_non_bookkeeping
            ):
                receipt_ok = True

        if not receipt_ok:
            blockers.append(
                f"prerequisite epic '{p_dir}' is not Done or Gate-4-certified"
            )
    return blockers


def _check_queue_prereqs(
    primary_root: Path,
    epic_dir_name: str,
    norm_slug: str,
    prereq_dirs: Sequence[str],
) -> list[str]:
    """Verify stacked prerequisites via sync_task_status(allow_gate4_worktree=True) or fallback."""
    if not prereq_dirs:
        return []
    sts = _sync_task_status()
    fn = sts.check_epic_prerequisites
    try:
        sig = inspect.signature(fn)
        has_flag = "allow_gate4_worktree" in sig.parameters
    except (TypeError, ValueError):
        has_flag = False
    if has_flag:
        return list(fn(primary_root, epic_dir_name, allow_gate4_worktree=True))
    return _verify_prereq_worktree_certified_fallback(
        primary_root, epic_dir_name, norm_slug, prereq_dirs
    )


def _halt_queue_with_recovery(
    primary_root: Path,
    epic_slug: str,
    halt_code: str,
    detail: str,
    *,
    queued_epics: Sequence[str] = (),
) -> int:
    """Disarm Full Auto queue cleanly on coordinator halt and record partial recovery."""
    fam = _load_full_auto_module()
    effective_detail = detail
    raw_candidates = queued_epics if queued_epics else (epic_slug,)
    candidate_slugs: list[str] = []
    for raw_slug in raw_candidates:
        norm = fam.normalize_epic_slug(str(raw_slug))
        if norm and norm not in candidate_slugs:
            candidate_slugs.append(norm)
    if any(fam.is_raw_armed_for_epic(primary_root, slug) for slug in candidate_slugs):
        fam.disarm_full_auto(primary_root, reason=halt_code)
        partial = fam.render_decisions_report(
            primary_root, include_partial_recovery=True
        ).strip()
        if partial and partial not in effective_detail:
            effective_detail = f"{effective_detail}\n\n{partial}"
    env = _state_envelope()
    env.update_epic_checkpoint(
        primary_root,
        epic_slug,
        {
            "event": "full_auto_queue_halted",
            "persona": "orchestrator",
            "next_step": halt_code,
        },
    )
    env.record_pending_decision(
        primary_root,
        epic_slug,
        effective_detail,
        kind="blocker",
        stage="full_auto_queue",
        worktree=primary_root,
    )
    print(f"\n🛑 {halt_code}: {effective_detail}\n")
    return 1


def render_unified_gate5_report(
    primary_root: Path,
    summaries: Sequence[Mapping[str, Any]],
    *,
    base_branch: str,
) -> str:
    """Render one Unified Gate 5 Executive Report covering an entire Full Auto multi-epic queue."""
    fam = _load_full_auto_module()
    landing_chain = " -> ".join(f"epic/{item['norm_slug']}" for item in summaries)
    lines = [
        "# Unified Gate 5 Executive Report (Full Auto Queue)",
        "",
        "## Topological Landing Order",
        f"- **Landing Order**: `{landing_chain}`",
        f"- **Target Base Branch**: `{base_branch}` (unmerged; zero pushes)",
        "",
        "| Order | Epic | Branch | Stacked Base | Candidate SHA | Gate 4 Status |",
        "|-------|------|--------|--------------|---------------|---------------|",
    ]
    for idx, item in enumerate(summaries, start=1):
        lines.append(
            f"| {idx} | `{item['norm_slug']}` | `epic/{item['norm_slug']}` | "
            f"`{item['base_ref']}` | `{item['candidate_sha']}` | PASS |"
        )

    lines.extend(
        [
            "",
            "## Per-Epic Highest-Risk Findings",
            "",
            "| Epic | Round | Area / Path | Risk / Severity | Resolution / Status |",
            "|------|-------|-------------|-----------------|---------------------|",
        ]
    )
    any_finding = False
    for item in summaries:
        for finding in item.get("findings") or []:
            any_finding = True
            r_label = (
                f"{finding.get('stage', 'Review')} {finding.get('round', 'Round 1')}"
            )
            area = finding.get("target") or finding.get("id") or "Repository"
            sev = finding.get("severity", "Important")
            prob = str(finding.get("problem", "")).replace("|", "/")
            risk_col = f"{sev} ({prob})" if prob else sev
            status = finding.get("status") or "Resolved"
            lines.append(
                f"| `{item['norm_slug']}` | {r_label} | {area} | {risk_col} | {status} |"
            )
    if not any_finding:
        lines.append(
            "| All Epics | All Rounds | Reviewed Epic Artifacts | 0 Open High-Risk Findings | Gate 4 Verified |"
        )

    lines.extend(["", "## Red-Team Review Positions and Least-Confident Decisions"])
    for item in summaries:
        epic_root = Path(str(item.get("worktree") or primary_root))
        lines.extend(["", f"**{item['norm_slug']}**", ""])
        lines.extend(
            _critic_gate5_block(
                epic_root,
                str(item.get("epic_dir") or item["norm_slug"]),
                str(item.get("base_ref") or base_branch),
            )
        )
        lb_lines = _load_bearing_gate5_lines(epic_root)
        if lb_lines is None:
            lines.append("Load-bearing paths: unknown (no current audit receipt)")
        else:
            lines.extend(lb_lines)

    decisions_md = fam.render_decisions_report(
        primary_root,
        epics=[str(item["norm_slug"]) for item in summaries],
        include_partial_recovery=False,
    ).strip()
    if decisions_md:
        lines.extend(["", decisions_md])

    lines.extend(
        [
            "",
            "## Gate 5 Candidate Readiness",
            "- Full Auto Mode: `DISARMED` (`gate5_reached`)",
            f"- Next Action: Land `{landing_chain}` locally into `{base_branch}` via `/finishing-a-development-branch` after Human Architect Gate 5 sign-off.",
        ]
    )
    return "\n".join(lines)


def run_full_auto_queue(
    root: Path,
    epics: Sequence[str],
    config: RunnerConfig | None = None,
    *,
    resume: bool = False,
    confirm_fixes: bool = False,
    reject_fixes: bool = False,
    reset_stage: str | None = None,
    dry_run: bool = False,
    runner_factory: Callable[..., LifecycleRunner] | None = None,
) -> int:
    """Coordinate a Full Auto multi-epic queue in topological order with stacked base resolution."""
    fam = _load_full_auto_module()
    primary_root = fam.resolve_primary_repo_root(root)
    cfg = copy.deepcopy(config) if config is not None else RunnerConfig()

    raw_list = [str(e).strip() for e in epics if str(e).strip()]
    if not raw_list:
        print("🛑 CYCLIC_OR_BROKEN_DAG: No epics supplied to --epics queue.")
        return 1

    if dry_run:
        ordered_items, order_err = _topological_order_queue_epics(
            primary_root, raw_list
        )
        if order_err or not ordered_items:
            print(
                f"\n🛑 CYCLIC_OR_BROKEN_DAG: {order_err or 'Empty topological epic queue'}\n"
            )
            return 1
        raw_state = fam.read_full_auto_state(primary_root)
        queue_base = (
            str(cfg.base_branch or raw_state.get("base_branch") or "main").strip()
            if (config is not None and cfg.base_branch_explicit)
            else str(raw_state.get("base_branch") or cfg.base_branch or "main").strip()
        )
        print("\n[DRY-RUN] Full Auto Queue Execution Plan")
        print(f"- Target Base Branch: {queue_base}")
        for idx, item in enumerate(ordered_items, start=1):
            norm_slug = str(item["norm_slug"])
            epic_dir_name = str(item["epic_dir"])
            deps: list[tuple[str, str]] = list(item["deps"])
            unlanded_deps = [
                dep_norm
                for dep_dir, dep_norm in deps
                if not _hld_status_is_done(primary_root, dep_dir)
            ]
            if not unlanded_deps:
                planned_base = queue_base
            elif len(unlanded_deps) == 1:
                planned_base = f"epic/{unlanded_deps[0]}"
            else:
                planned_base = f"epic/{norm_slug}-base"
            planned_wt = primary_root / ".worktrees" / epic_dir_name
            print(
                f"  {idx}. {norm_slug} (epic_dir={epic_dir_name}) | "
                f"branch=epic/{norm_slug} | base={planned_base} | "
                f"worktree={planned_wt}"
            )
        print()
        return 0

    current_slug = fam.normalize_epic_slug(raw_list[0]) or "full-auto"
    queued_candidates: list[str] = list(raw_list)
    try:
        ordered_items, order_err = _topological_order_queue_epics(
            primary_root, raw_list
        )
        if order_err or not ordered_items:
            return _halt_queue_with_recovery(
                primary_root,
                current_slug,
                "CYCLIC_OR_BROKEN_DAG",
                order_err or "Empty topological epic queue",
                queued_epics=raw_list,
            )

        queued_norms = [str(it["norm_slug"]) for it in ordered_items]
        queued_candidates = list(queued_norms)

        for q_slug in queued_norms:
            current_slug = q_slug
            expired_halted, halt_info = fam.enforce_ttl_or_halt(primary_root, q_slug)
            if expired_halted:
                msg = str((halt_info or {}).get("message") or "TTL_EXPIRED")
                print(f"\n🛑 TTL_EXPIRED: {msg}\n")
                return 1
            if not fam.is_full_auto_armed(primary_root, q_slug):
                return _halt_queue_with_recovery(
                    primary_root,
                    q_slug,
                    "FULL_AUTO_NOT_ARMED",
                    (
                        f"Full Auto Mode is not armed for queued epic '{q_slug}'. "
                        "Arm with `/full-auto-on` targeting this epic queue before running `--epics`."
                    ),
                    queued_epics=queued_norms,
                )

        raw_state = fam.read_full_auto_state(primary_root)
        armed_targets = [
            fam.normalize_epic_slug(str(t))
            for t in (raw_state.get("target_epics") or [])
            if fam.normalize_epic_slug(str(t))
        ]
        done_set = {
            fam.normalize_epic_slug(str(c))
            for c in (raw_state.get("completed_epics") or [])
            if fam.normalize_epic_slug(str(c))
        }
        queued_set = set(queued_norms)
        missing_remaining = [
            t for t in armed_targets if t not in done_set and t not in queued_set
        ]
        if missing_remaining:
            return _halt_queue_with_recovery(
                primary_root,
                queued_norms[0],
                "INCOMPLETE_TARGET_QUEUE",
                (
                    f"Queued --epics {queued_norms} does not cover remaining armed "
                    f"target_epics {missing_remaining}; pass all remaining target epics "
                    "or re-arm /full-auto-on for the intended scope."
                ),
                queued_epics=queued_norms,
            )

        queue_base = (
            str(cfg.base_branch or raw_state.get("base_branch") or "main").strip()
            if (config is not None and cfg.base_branch_explicit)
            else str(raw_state.get("base_branch") or cfg.base_branch or "main").strip()
        )
        is_git = (primary_root / ".git").exists()
        factory = runner_factory or LifecycleRunner
        summaries: list[dict[str, Any]] = []

        for item in ordered_items:
            norm_slug = str(item["norm_slug"])
            current_slug = norm_slug
            epic_dir_name = str(item["epic_dir"])
            deps = list(item["deps"])

            expired_halted, halt_info = fam.enforce_ttl_or_halt(primary_root, norm_slug)
            if expired_halted:
                msg = str((halt_info or {}).get("message") or "TTL_EXPIRED")
                print(f"\n🛑 TTL_EXPIRED: {msg}\n")
                return 1
            if not fam.is_full_auto_armed(primary_root, norm_slug):
                return _halt_queue_with_recovery(
                    primary_root,
                    norm_slug,
                    "FULL_AUTO_NOT_ARMED",
                    (
                        f"Full Auto Mode is not armed for queued epic '{norm_slug}'. "
                        "Arm with `/full-auto-on` targeting this epic queue before running `--epics`."
                    ),
                    queued_epics=queued_norms,
                )

            prereq_dirs = [d[0] for d in deps]
            if prereq_dirs:
                blockers = _check_queue_prereqs(
                    primary_root, epic_dir_name, norm_slug, prereq_dirs
                )
                if blockers:
                    return _halt_queue_with_recovery(
                        primary_root,
                        norm_slug,
                        "CYCLIC_OR_BROKEN_DAG",
                        "Unmet stacked prerequisites: " + "; ".join(blockers),
                        queued_epics=queued_norms,
                    )

            epic_base_ref = queue_base
            prereq_branches: list[str] = []
            prereq_norms_unlanded: list[str] = []
            if is_git and deps:
                for dep_dir, dep_norm in deps:
                    if _hld_status_is_done(primary_root, dep_dir):
                        continue
                    chosen_ref: str | None = None
                    for cand_ref in (f"epic/{dep_norm}", f"epic/{dep_dir}"):
                        chk = subprocess.run(
                            [
                                "git",
                                "-C",
                                str(primary_root),
                                "rev-parse",
                                "--verify",
                                "--quiet",
                                f"{cand_ref}^{{commit}}",
                            ],
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        if chk.returncode == 0:
                            chosen_ref = cand_ref
                            break
                    if chosen_ref is None:
                        return _halt_queue_with_recovery(
                            primary_root,
                            norm_slug,
                            "CYCLIC_OR_BROKEN_DAG",
                            f"Prerequisite branch for '{dep_norm}' not found for stacked child '{norm_slug}'.",
                            queued_epics=queued_norms,
                        )
                    if chosen_ref not in prereq_branches:
                        prereq_branches.append(chosen_ref)
                    if dep_norm not in prereq_norms_unlanded:
                        prereq_norms_unlanded.append(dep_norm)

                if prereq_branches:
                    resolved_base, conflict_err = fam.resolve_stacked_base_for_epic(
                        primary_root, norm_slug, prereq_branches
                    )
                    if conflict_err or not resolved_base:
                        return _halt_queue_with_recovery(
                            primary_root,
                            norm_slug,
                            "CYCLIC_OR_BROKEN_DAG",
                            conflict_err
                            or f"Failed to resolve stacked base for '{norm_slug}'.",
                            queued_epics=queued_norms,
                        )
                    for p_ref in prereq_branches:
                        anc = subprocess.run(
                            [
                                "git",
                                "-C",
                                str(primary_root),
                                "merge-base",
                                "--is-ancestor",
                                p_ref,
                                resolved_base,
                            ],
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        if anc.returncode != 0:
                            return _halt_queue_with_recovery(
                                primary_root,
                                norm_slug,
                                "CYCLIC_OR_BROKEN_DAG",
                                f"Ancestry verification failed: '{p_ref}' is not an ancestor of '{resolved_base}'.",
                                queued_epics=queued_norms,
                            )
                    epic_base_ref = resolved_base
                    if prereq_norms_unlanded:
                        expired_halted, halt_info = fam.enforce_ttl_or_halt(
                            primary_root, norm_slug
                        )
                        if expired_halted:
                            msg = str((halt_info or {}).get("message") or "TTL_EXPIRED")
                            print(f"\n🛑 TTL_EXPIRED: {msg}\n")
                            return 1
                        if fam.is_full_auto_armed(primary_root, norm_slug):
                            with contextlib.suppress(ValueError):
                                fam.complete_epic(
                                    primary_root,
                                    prereq_norms_unlanded[-1],
                                    stacked_child=norm_slug,
                                    stacked_base=epic_base_ref,
                                )

            wt_path = primary_root
            epic_branch = f"epic/{norm_slug}"
            if is_git:
                wt_path = primary_root / ".worktrees" / epic_dir_name
                if not wt_path.is_dir():
                    wt_path.parent.mkdir(parents=True, exist_ok=True)
                    branch_exists = (
                        subprocess.run(
                            [
                                "git",
                                "-C",
                                str(primary_root),
                                "rev-parse",
                                "--verify",
                                "--quiet",
                                f"refs/heads/{epic_branch}",
                            ],
                            capture_output=True,
                            text=True,
                            check=False,
                        ).returncode
                        == 0
                    )
                    add_cmd = (
                        [
                            "git",
                            "-C",
                            str(primary_root),
                            "worktree",
                            "add",
                            str(wt_path),
                            epic_branch,
                        ]
                        if branch_exists
                        else [
                            "git",
                            "-C",
                            str(primary_root),
                            "worktree",
                            "add",
                            str(wt_path),
                            "-b",
                            epic_branch,
                            epic_base_ref,
                        ]
                    )
                    add_res = subprocess.run(
                        add_cmd, capture_output=True, text=True, check=False
                    )
                    if add_res.returncode != 0:
                        detail = (add_res.stderr or add_res.stdout).strip()
                        return _halt_queue_with_recovery(
                            primary_root,
                            norm_slug,
                            "CYCLIC_OR_BROKEN_DAG",
                            f"Failed creating stacked worktree {wt_path}: {detail}",
                            queued_epics=queued_norms,
                        )
                for p_ref in prereq_branches:
                    anc = subprocess.run(
                        [
                            "git",
                            "-C",
                            str(primary_root),
                            "merge-base",
                            "--is-ancestor",
                            p_ref,
                            epic_branch,
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if anc.returncode != 0:
                        return _halt_queue_with_recovery(
                            primary_root,
                            norm_slug,
                            "CYCLIC_OR_BROKEN_DAG",
                            f"Stacked worktree branch '{epic_branch}' does not contain prerequisite '{p_ref}'.",
                            queued_epics=queued_norms,
                        )

            epic_cfg = copy.deepcopy(cfg)
            epic_cfg.base_branch = epic_base_ref
            runner = factory(root=wt_path, epic_slug=epic_dir_name, config=epic_cfg)
            rc = runner.run(
                resume=resume,
                confirm_fixes=confirm_fixes,
                reject_fixes=reject_fixes,
                reset_stage=reset_stage,
                dry_run=False,
                suppress_intermediate_finish=True,
            )
            if rc != 0:
                return rc
            if runner.state.active_stage not in (
                StageName.AWAITING_FINISH.value,
                StageName.COMPLETED.value,
            ):
                return _halt_queue_with_recovery(
                    primary_root,
                    norm_slug,
                    "EPIC_NOT_GATE4_COMPLETE",
                    (
                        f"Queued epic '{norm_slug}' returned exit 0 in stage "
                        f"'{runner.state.active_stage}' instead of Gate-4-verified "
                        "awaiting_finish/completed."
                    ),
                    queued_epics=queued_norms,
                )

            post_state = fam.read_full_auto_state(primary_root)
            post_completed = {
                fam.normalize_epic_slug(str(c))
                for c in (post_state.get("completed_epics") or [])
                if fam.normalize_epic_slug(str(c))
            }
            if norm_slug not in post_completed:
                expired_halted, halt_info = fam.enforce_ttl_or_halt(
                    primary_root, norm_slug
                )
                if expired_halted:
                    msg = str((halt_info or {}).get("message") or "TTL_EXPIRED")
                    print(f"\n🛑 TTL_EXPIRED: {msg}\n")
                    return 1
                if not fam.is_full_auto_armed(primary_root, norm_slug):
                    return _halt_queue_with_recovery(
                        primary_root,
                        norm_slug,
                        "FULL_AUTO_NOT_ARMED",
                        (
                            f"Full Auto Mode was disarmed before completing epic "
                            f"'{norm_slug}'."
                        ),
                        queued_epics=queued_norms,
                    )
                fam.complete_epic(primary_root, norm_slug)

            candidate_sha = (
                runner.state.last_commit_sha or runner._git_head_sha(wt_path) or "HEAD"
            )
            summaries.append(
                {
                    "norm_slug": norm_slug,
                    "epic_dir": epic_dir_name,
                    "worktree": str(wt_path),
                    "base_ref": epic_base_ref,
                    "candidate_sha": candidate_sha,
                    "findings": runner._collect_report_findings()[:3],
                }
            )

        for q_slug in queued_norms:
            expired_halted, halt_info = fam.enforce_ttl_or_halt(primary_root, q_slug)
            if expired_halted:
                msg = str((halt_info or {}).get("message") or "TTL_EXPIRED")
                print(f"\n🛑 TTL_EXPIRED: {msg}\n")
                return 1

        final_state = fam.read_full_auto_state(primary_root)
        final_targets = [
            fam.normalize_epic_slug(str(t))
            for t in (final_state.get("target_epics") or [])
            if fam.normalize_epic_slug(str(t))
        ]
        final_completed = {
            fam.normalize_epic_slug(str(c))
            for c in (final_state.get("completed_epics") or [])
            if fam.normalize_epic_slug(str(c))
        }
        if (
            not final_targets
            or not (set(final_targets) <= final_completed)
            or not (set(queued_norms) <= final_completed)
            or final_state.get("armed") is not False
            or final_state.get("disarmed_reason") != "gate5_reached"
        ):
            return _halt_queue_with_recovery(
                primary_root,
                queued_norms[-1],
                "QUEUE_COMPLETION_UNVERIFIED",
                (
                    f"Cannot emit Unified Gate 5 report: armed={final_state.get('armed')!r}, "
                    f"disarmed_reason={final_state.get('disarmed_reason')!r}, "
                    f"target_epics={final_targets!r}, completed_epics={sorted(final_completed)!r}."
                ),
                queued_epics=queued_norms,
            )

        unified = render_unified_gate5_report(
            primary_root, summaries, base_branch=queue_base
        )
        print(unified)
        print("\n" + "=" * 70)
        print("🏁 Unified Gate 5 Ready: All queued epics verified with Gate 4 PASS.")
        print(
            "Full Auto Mode auto-disarmed (gate5_reached). Base branch remains unmerged (zero pushes)."
        )
        print(
            "Proceed to /finishing-a-development-branch in topological order to merge locally."
        )
        print("=" * 70 + "\n")
        return 0
    except BaseException as exc:
        if not (isinstance(exc, SystemExit) and exc.code in (0, None)):
            norm_cands = [
                fam.normalize_epic_slug(str(s))
                for s in queued_candidates
                if fam.normalize_epic_slug(str(s))
            ]
            with contextlib.suppress(Exception):
                if any(fam.is_raw_armed_for_epic(primary_root, s) for s in norm_cands):
                    expired, _ = fam.enforce_ttl_or_halt(primary_root, current_slug)
                    if not expired:
                        try:
                            _halt_queue_with_recovery(
                                primary_root,
                                current_slug,
                                "RUNNER_UNHANDLED_EXCEPTION",
                                f"Unhandled {type(exc).__name__} in Full Auto queue: {exc}",
                                queued_epics=norm_cands,
                            )
                        except Exception:
                            with contextlib.suppress(Exception):
                                fam.disarm_full_auto(
                                    primary_root, reason="RUNNER_UNHANDLED_EXCEPTION"
                                )
        raise


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for autonomous lifecycle runner."""
    parser = argparse.ArgumentParser(description="Autonomous Lifecycle Runner CLI")
    epic_group = parser.add_mutually_exclusive_group(required=True)
    epic_group.add_argument("--epic", default=None, help="Epic slug identifier")
    epic_group.add_argument(
        "--epics",
        default=None,
        help="Comma-separated epic slugs for Full Auto multi-epic queue execution",
    )
    parser.add_argument(
        "--resume", action="store_true", help="Resume from interrupted state"
    )
    parser.add_argument("--config", type=Path, default=None, help="Path to config JSON")
    parser.add_argument(
        "--root", type=Path, default=Path.cwd(), help="Workspace root directory"
    )
    parser.add_argument(
        "--reset-stage",
        choices=[s.value for s in StageName],
        default=None,
        help="Reset to specific stage",
    )
    parser.add_argument(
        "--confirm-fixes", action="store_true", help="Confirm Principal Review fixes"
    )
    parser.add_argument(
        "--reject-fixes", action="store_true", help="Reject Principal Review fixes"
    )
    parser.add_argument(
        "--base",
        default=None,
        help="Base branch name (default: armed full-auto base for --epics, else main)",
    )
    parser.add_argument(
        "--programmer-model", default=None, help="CLI override model for Programmer"
    )
    parser.add_argument(
        "--programmer-effort",
        default=None,
        help="CLI override reasoning effort for Programmer",
    )
    parser.add_argument(
        "--architect-model",
        "--assistant-model",
        dest="architect_model",
        default=None,
        help="CLI override model for AI Architect & Reviewer (--assistant-model alias)",
    )
    parser.add_argument(
        "--max-rounds",
        type=int,
        default=None,
        help="CLI override maximum review rounds for external reviews",
    )
    parser.add_argument(
        "--idle-timeout",
        type=float,
        default=None,
        help="Idle-stall timeout in seconds (0 disables; default: 600)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate execution without running subprocesses",
    )
    args = parser.parse_args(argv)
    if args.max_rounds is not None and args.max_rounds < 1:
        parser.error("--max-rounds must be >= 1")

    explicit_base = args.base is not None
    cfg = RunnerConfig(
        programmer_model=args.programmer_model,
        programmer_effort=args.programmer_effort,
        architect_model=args.architect_model,
        max_review_rounds=args.max_rounds,
        base_branch=(args.base if explicit_base else "main"),
        base_branch_explicit=explicit_base,
    )
    if args.idle_timeout is not None:
        cfg.idle_timeout_seconds = args.idle_timeout if args.idle_timeout > 0 else None
    if args.config and args.config.is_file():
        try:
            cdata = json.loads(args.config.read_text(encoding="utf-8"))
            if "programmer_model" in cdata and isinstance(
                cdata["programmer_model"], str
            ):
                cfg.config_programmer_model = cdata["programmer_model"]
            if "programmer_effort" in cdata and isinstance(
                cdata["programmer_effort"], str
            ):
                cfg.config_programmer_effort = cdata["programmer_effort"]
            elif "thinking_level" in cdata and isinstance(cdata["thinking_level"], str):
                cfg.config_programmer_effort = cdata["thinking_level"]
            arch_cfg_model = cdata.get("architect_model", cdata.get("assistant_model"))
            if isinstance(arch_cfg_model, str):
                cfg.config_architect_model = arch_cfg_model
            arch_cfg_effort = cdata.get(
                "architect_effort", cdata.get("assistant_effort")
            )
            if isinstance(arch_cfg_effort, str):
                cfg.config_architect_effort = arch_cfg_effort
            if "timeout_seconds" in cdata:
                cfg.timeout_seconds = int(cdata["timeout_seconds"])
            if args.idle_timeout is None and "idle_timeout_seconds" in cdata:
                raw_idle = cdata["idle_timeout_seconds"]
                cfg.idle_timeout_seconds = (
                    float(raw_idle)
                    if raw_idle is not None and float(raw_idle) > 0
                    else None
                )
            if args.max_rounds is None:
                if (
                    "max_review_rounds" in cdata
                    and cdata["max_review_rounds"] is not None
                ):
                    cfg.max_review_rounds = int(cdata["max_review_rounds"])
                if (
                    "max_principal_review_rounds" in cdata
                    and cdata["max_principal_review_rounds"] is not None
                ):
                    cfg.max_principal_review_rounds = int(
                        cdata["max_principal_review_rounds"]
                    )
                if (
                    "max_cross_model_review_rounds" in cdata
                    and cdata["max_cross_model_review_rounds"] is not None
                ):
                    cfg.max_cross_model_review_rounds = int(
                        cdata["max_cross_model_review_rounds"]
                    )
            if "provider_priority" in cdata and cdata["provider_priority"] is not None:
                cfg.provider_priority = list(cdata["provider_priority"])
            if (
                not explicit_base
                and "base_branch" in cdata
                and isinstance(cdata["base_branch"], str)
            ):
                cfg.base_branch = cdata["base_branch"]
                cfg.base_branch_explicit = True
        except (json.JSONDecodeError, OSError):
            pass

    # Worker threads cannot install signal handlers. Own SIGTERM, SIGHUP and SIGINT here, on
    # the main thread, so a stop ends every dispatched worker tree before the process exits.
    with _agy_dispatch().supervise_worker_signals():
        if args.epics:
            epic_list = [part.strip() for part in args.epics.split(",") if part.strip()]
            if not epic_list:
                parser.error("--epics requires at least one non-empty epic slug")
            return run_full_auto_queue(
                root=args.root,
                epics=epic_list,
                config=cfg,
                resume=args.resume,
                confirm_fixes=args.confirm_fixes,
                reject_fixes=args.reject_fixes,
                reset_stage=args.reset_stage,
                dry_run=args.dry_run,
            )

        runner = LifecycleRunner(root=args.root, epic_slug=args.epic, config=cfg)
        return runner.run(
            resume=args.resume,
            confirm_fixes=args.confirm_fixes,
            reject_fixes=args.reject_fixes,
            reset_stage=args.reset_stage,
            dry_run=args.dry_run,
        )


if __name__ == "__main__":
    sys.exit(main())
