#!/usr/bin/env python3
"""Review of a finished epic through the Claude CLI, the Codex CLI, the Antigravity CLI (agy), the Kiro CLI (kiro-cli/kiro), or a model served by a local Ollama.

Usage:
  run_external_review.py run --epic-dir <epic_dir> --base <base_ref> [--kind principal|code|epic] [--auto-quota] [--cli claude|codex|agy|kiro [--model <name>]] [--timeout 1800] [--facts-timeout 300] [--diff-limit 1500]
  run_external_review.py run --epic-dir <epic_dir> --base <base_ref> --cli ollama --model <name> [--host <url>] [--num-ctx <tokens>] [--timeout 1800]
  run_external_review.py check --epic-dir <epic_dir>
  run_external_review.py triage --epic-dir <epic_dir> [--kind principal|code|epic]
  run_external_review.py record-decision --epic-dir <epic_dir> --round <N> --finding <N> --decision "<words>" [--require-epic-head]
  run_external_review.py review-report --epic-dir <epic_dir> --base <base_ref>  (alias: critic-report)

`run` exit codes: 0 a completed round without a Critical or Important finding; 1 a completed round with
one; 2 every other outcome, including CHANGES REQUIRED with no finding line (the round is recorded whenever
the reviewer ran); 3 (`EXIT_CANDIDATES_EXHAUSTED`) when `--auto-quota` exhausts all eligible `(provider, profile)`
candidates, or with `--strict-cross-family` all cross-family ones on a `load_bearing_paths` epic. `check` exit codes:
0 nothing undecided; 1 a Critical or Important finding of the latest completed round has no decision, or a
findings row cannot be read. `triage` prints the latest round as a skeleton to fill before acting on it, with
a comparison of every round; exit 0, or 2 with no round. `record-decision` writes a finding decision and
upserts `Post-Sweep-SHA` on minor sweeps; exit 0, or 2 on validation failure. `review-report` (`critic-report`
alias) renders the merged Red-Team review summary; exit 0, or 2 for a missing epic directory or a git or
configuration failure.

Retired under ADR 0002: `run --kind critic`, `critic-eligibility`, and `critic-decision` are retained only as
fail-fast stubs that exit 2 with migration guidance without calling any external provider.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
import contextlib
import copy
import errno
import fcntl
import glob
import importlib.util
import inspect
import json
import math
import os
import re
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, Overflow
from types import FrameType

try:
    from datetime import UTC
except ImportError:
    UTC = timezone.utc  # type: ignore[attr-defined]
from pathlib import Path
from string import Template
from typing import Any

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _epic_docs import (
    is_task_markdown,
    iter_task_files,
    resolve_design_specs,
    resolve_epic_doc,
)
import local_review
from check_bdd_traceability import load_scenarios
import critic_review
import proof_workspace
from result_reports import reference_pattern
from task_contract import (
    ContractError,
    git_run,
    parse_integration_results,
    parse_integration_result_specs,
    parse_verification,
)

PROMPT = SCRIPTS.parent.parent / "references" / "external-review-prompt.md"
RULES = SCRIPTS.parent.parent / "references" / "review-rules.md"
KINDS = ("code", "principal", "epic")
CRITIC_KIND = "critic"
NO_CRITIC_PROVIDER_LINE = "CRITIC_REVIEW: missing — no eligible provider"
CRITIC_EXHAUSTED_LINE = "CRITIC_REVIEW: missing — all candidates exhausted"
REVIEW_CONFIG_FILE = ".devtool/review_config.json"
REVIEW_RUNTIME_FILE = ".devtool/state/review_runtime.json"
_PERSONA_CONFIG_PATH = (
    Path(__file__).resolve().parents[4] / "scripts" / "persona_config.py"
)
_POOL_MODULE_PATH = (
    Path(__file__).resolve().parents[4] / "scripts" / "agy_profile_pool.py"
)
_AGY_QUOTA_PATH = Path(__file__).resolve().parents[4] / "scripts" / "agy_quota.py"
_BOOKKEEPING_PATH = (
    Path(__file__).resolve().parents[4] / "scripts" / "_bookkeeping_paths.py"
)
_FULL_AUTO_PATH = Path(__file__).resolve().parents[4] / "scripts" / "full_auto_mode.py"
EXIT_CANDIDATES_EXHAUSTED: int = 3
EXIT_DESIGN_CRITIC_OPPOSE: int = 4

_pool_override: Any = None
_quota_fetcher_override: Callable[..., Mapping[str, Any]] | None = None
_launcher_override: Callable[..., Any] | None = None
_preflight_override: Callable[[], int | bool] | None = None
_binary_resolver_override: Callable[[str], str | None] | None = None
_resident_probe_override: Callable[[str], bool] | None = None
_ag_run_preflight_cache: dict[str, tuple[bool, int]] = {}
THINKING_LEVELS = ("none", "light", "low", "medium", "high", "xhigh", "extra-high")
LEGACY_PROGRAMMER_MODELS = frozenset({"gemini-3.8-flash", "gemini-3.8-flash-high"})
DEFAULT_PROGRAMMER_MODEL = "gemini-4-hydrogen-xhigh"
DEFAULT_PROGRAMMER_THINKING = "xhigh"
PROVIDER_PRIORITY: tuple[str, ...] = ("claude", "codex", "kiro", "agy")
MAX_REVIEW_ROUNDS = 2
DEFERRED_EPIC_DOC_DECISION = "deferred: out-of-scope epic doc (§4.4)"
IMMUTABLE_EPIC_DOC_EXCLUDES = frozenset({"review_results.md", "principal_review.md"})
QUOTA_THRESHOLDS: dict[str, float] = {
    "5h_min_fraction": 0.15,
    "7d_min_fraction": 0.02,
    "kiro_min_fraction": 0.03,
    "kiro_min_credits": 15.0,
    "agy_argon_min_fraction": 0.10,
}
DEFAULT_REVIEW_CONFIG: dict[str, Any] = {
    "last_used_provider": "claude",
    "provider_priority": list(PROVIDER_PRIORITY),
    "max_rounds": MAX_REVIEW_ROUNDS,
    "max_principal_review_passes": MAX_REVIEW_ROUNDS,
    "max_cross_model_review_passes": MAX_REVIEW_ROUNDS,
    "quota_thresholds": dict(QUOTA_THRESHOLDS),
    "providers": {
        "claude": {
            "model": "opus",
            "effort": "high",
            "thinking_level": "high",
        },
        "codex": {
            "model": "gpt-6.1-sol",
            "effort": "high",
            "thinking_level": "high",
        },
        "kiro": {
            "model": "claude-opus-5.5",
            "effort": "high",
            "thinking_level": "high",
        },
        "agy": {
            "model": "gemini-4-argon-high",
            "effort": "high",
            "thinking_level": "high",
        },
        "ollama": {
            "model": "gemma4:31b-it-qat",
            "effort": "high",
            "thinking_level": "high",
            "host": "http://localhost:11434",
        },
        "assistant": {
            "model": "claude-opus-5-5-high",
            "thinking_level": "high",
        },
        "programmer": {
            "model": DEFAULT_PROGRAMMER_MODEL,
            "thinking_level": DEFAULT_PROGRAMMER_THINKING,
        },
    },
}


def _load_persona_config_module() -> Any:
    """Load scripts/persona_config.py relative to the installed plugin path."""
    target = _PERSONA_CONFIG_PATH.resolve()
    cached = sys.modules.get("persona_config")
    if cached is not None:
        cached_file = getattr(cached, "__file__", None)
        if cached_file and Path(cached_file).resolve() == target:
            return cached
    if not target.is_file():
        raise RuntimeError(f"persona_config.py not found at {target}")
    mod_name = (
        "persona_config"
        if "persona_config" not in sys.modules
        else "_d3nexus_persona_config"
    )
    cached_alt = sys.modules.get(mod_name)
    if cached_alt is not None:
        cached_alt_file = getattr(cached_alt, "__file__", None)
        if cached_alt_file and Path(cached_alt_file).resolve() == target:
            return cached_alt
    spec = importlib.util.spec_from_file_location(mod_name, target)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to create import spec for {target}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_agy_quota() -> Any:
    """Load scripts/agy_quota.py of the kit by its path."""
    spec = importlib.util.spec_from_file_location("agy_quota", _AGY_QUOTA_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to create import spec for {_AGY_QUOTA_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_reviewer_sandbox() -> Any:
    """Load scripts/reviewer_sandbox.py beside persona_config.py once; `sys.modules` keeps it, so a test can change it."""
    existing = sys.modules.get("reviewer_sandbox")
    if existing is not None:
        return existing
    target = _PERSONA_CONFIG_PATH.with_name("reviewer_sandbox.py")
    spec = importlib.util.spec_from_file_location("reviewer_sandbox", target)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to create import spec for {target}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["reviewer_sandbox"] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop("reviewer_sandbox", None)
        raise
    return mod


def _start_problem(provider: str, timeout: int) -> str | None:
    """Why a provider with enough quota must not start, or None when it may.

    A provider that the sandbox covers does not start where the sandbox cannot start. Beyond that, only a
    Claude login that ends within `timeout` seconds and cannot be renewed stops a start, and so does a login
    check that fails, named by its error type. A launcher that a test puts in place is never judged.
    """
    if _launcher_override is not None:
        return None
    box = _load_reviewer_sandbox()
    if provider not in box.COVERED:
        return None
    if (reason := box.unavailable_reason()) is not None:
        return str(reason)
    if provider != "claude":
        return None
    try:
        outlasts = _load_agy_quota().claude_login_outlasts(timeout)
    except Exception as exc:
        return f"login check failed: {type(exc).__name__}"
    return None if outlasts else "login ends during the review and could not be renewed"


def _load_full_auto_module() -> Any:
    """Load scripts/full_auto_mode.py relative to the installed plugin path."""
    target = _FULL_AUTO_PATH.resolve()
    cached = sys.modules.get("full_auto_mode")
    if cached is not None:
        cached_file = getattr(cached, "__file__", None)
        if cached_file and Path(cached_file).resolve() == target:
            return cached
    spec = importlib.util.spec_from_file_location("full_auto_mode", target)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to create import spec for {target}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["full_auto_mode"] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_pool_module() -> Any:
    """Load scripts/agy_profile_pool.py relative to the installed plugin path."""
    _load_persona_config_module()
    target = _POOL_MODULE_PATH.resolve()
    cached = sys.modules.get("agy_profile_pool")
    if cached is not None:
        cached_file = getattr(cached, "__file__", None)
        if cached_file and Path(cached_file).resolve() == target:
            return cached
    if not target.is_file():
        raise RuntimeError(f"agy_profile_pool.py not found at {target}")
    mod_name = (
        "agy_profile_pool"
        if "agy_profile_pool" not in sys.modules
        else "_d3nexus_agy_profile_pool"
    )
    cached_alt = sys.modules.get(mod_name)
    if cached_alt is not None:
        cached_alt_file = getattr(cached_alt, "__file__", None)
        if cached_alt_file and Path(cached_alt_file).resolve() == target:
            return cached_alt
    spec = importlib.util.spec_from_file_location(mod_name, target)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to create import spec for {target}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def upgrade_legacy_programmer_provider(pdata: dict[str, Any]) -> tuple[str, str]:
    """Upgrade legacy programmer model IDs in memory while preserving custom models."""
    raw_model = str(pdata.get("model") or "").strip()
    raw_level = str(pdata.get("thinking_level") or "").strip()
    if not raw_model or raw_model.lower() in LEGACY_PROGRAMMER_MODELS:
        return DEFAULT_PROGRAMMER_MODEL, DEFAULT_PROGRAMMER_THINKING
    return raw_model, (raw_level or DEFAULT_PROGRAMMER_THINKING)


def load_review_runtime(root: Path) -> dict[str, Any]:
    """Read isolated runtime review state from .devtool/state/review_runtime.json safely."""
    path = root / REVIEW_RUNTIME_FILE
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        return {}
    return dict(data) if isinstance(data, dict) else {}


def save_review_runtime(root: Path, data: dict[str, Any]) -> None:
    """Atomically write runtime review state to .devtool/state/review_runtime.json."""
    path = root / REVIEW_RUNTIME_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2) + "\n"
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = handle.name
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def _read_legacy_review_json(root: Path) -> dict[str, Any]:
    """Read legacy .devtool/review_config.json safely without modifying disk."""
    path = root / REVIEW_CONFIG_FILE
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        return {}
    return dict(data) if isinstance(data, dict) else {}


def load_review_config(
    root: Path,
    *,
    real_home: Path | str | None = None,
) -> dict[str, Any]:
    """Resolve layered external review config via persona_config without writing review_config.json."""
    pc = _load_persona_config_module()
    resolved = pc.resolve_review_config(root, real_home=real_home)
    legacy_raw = _read_legacy_review_json(root)
    runtime_data = load_review_runtime(root)

    runtime_provider = runtime_data.get("last_used_provider")
    legacy_provider = legacy_raw.get("last_used_provider")
    if isinstance(runtime_provider, str) and runtime_provider.strip():
        last_used_provider = runtime_provider.strip()
    elif isinstance(legacy_provider, str) and legacy_provider.strip():
        last_used_provider = legacy_provider.strip()
    else:
        last_used_provider = "claude"

    providers: dict[str, dict[str, Any]] = {}
    for cli_name, binding in resolved.providers.items():
        entry: dict[str, Any] = {
            "model": binding.model_id,
            "effort": binding.effort,
            "thinking_level": binding.effort,
        }
        if binding.host is not None:
            entry["host"] = binding.host
        if getattr(binding, "profile", None) is not None:
            entry["profile"] = binding.profile
        providers[cli_name] = entry

    legacy_providers = legacy_raw.get("providers")
    for compat_key in ("assistant", "programmer"):
        compat_entry = copy.deepcopy(DEFAULT_REVIEW_CONFIG["providers"][compat_key])
        if isinstance(legacy_providers, dict) and isinstance(
            legacy_providers.get(compat_key), dict
        ):
            compat_entry.update(legacy_providers[compat_key])
        if compat_key == "programmer":
            upgraded_model, upgraded_level = upgrade_legacy_programmer_provider(
                compat_entry
            )
            compat_entry["model"] = upgraded_model
            compat_entry["thinking_level"] = upgraded_level
        providers[compat_key] = compat_entry

    return {
        "last_used_provider": last_used_provider,
        "provider_priority": list(resolved.provider_priority),
        "max_rounds": resolved.limits.max_cross_model_review_passes,
        "max_principal_review_passes": resolved.limits.max_principal_review_passes,
        "max_cross_model_review_passes": resolved.limits.max_cross_model_review_passes,
        "quota_thresholds": dict(resolved.quota_thresholds),
        "providers": providers,
    }


def resolve_effective_max_rounds(
    root: Path,
    kind: str,
    cli_max_rounds: int | None = None,
    *,
    real_home: Path | str | None = None,
) -> int:
    """Return explicit CLI max_rounds override, else kind-specific limit from persona_config."""
    if cli_max_rounds is not None:
        return cli_max_rounds
    pc = _load_persona_config_module()
    resolved = pc.resolve_review_config(root, real_home=real_home)
    return int(resolved.max_rounds_for_kind(kind))


def save_review_config(root: Path, config: dict[str, Any]) -> None:
    path = root / REVIEW_CONFIG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.tmp")
    tmp_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    tmp_path.replace(path)


def update_sticky_review_config(
    root: Path, cli: str, model: str | None, thinking_level: str | None
) -> None:
    """Persist runtime last_used_provider into .devtool/state/review_runtime.json without mutating review_config.json."""
    _ = (model, thinking_level)
    try:
        save_review_runtime(
            root,
            {
                "last_used_provider": cli,
                "updated_at": datetime.now(UTC).isoformat(),
            },
        )
    except OSError:
        pass


def _safe_num(mapping: Any, key: str, default: float = 0.0) -> float:
    if not isinstance(mapping, Mapping):
        return default
    raw = mapping.get(key)
    if raw is None or isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return default
    val = float(raw)
    return val if math.isfinite(val) else default


def _safe_win(
    quota_data: Mapping[str, Any], key: str
) -> tuple[Mapping[str, Any] | None, float | None, bool]:
    win = quota_data.get(key)
    if not isinstance(win, Mapping):
        return None, None, False
    unavailable = bool(win.get("unavailable", False))
    raw = win.get("fraction")
    if raw is not None and not isinstance(raw, bool) and isinstance(raw, (int, float)):
        val = float(raw)
        if math.isfinite(val):
            return win, val, unavailable
    return win, None, unavailable


def _call_quota_fetcher(
    fetcher: Callable[..., Mapping[str, Any]],
    cli: str,
    profile: str | None = None,
) -> dict[str, Any]:
    if profile is not None:
        try:
            sig = inspect.signature(fetcher)
            params = list(sig.parameters.values())
            pos_count = sum(
                1
                for p in params
                if p.kind
                in (
                    inspect.Parameter.POSITIONAL_ONLY,
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                )
            )
            has_varargs = any(
                p.kind == inspect.Parameter.VAR_POSITIONAL for p in params
            )
            has_kw_profile = any(
                (p.name == "profile" and p.kind == inspect.Parameter.KEYWORD_ONLY)
                or p.kind == inspect.Parameter.VAR_KEYWORD
                for p in params
            )
        except (TypeError, ValueError):
            pos_count, has_varargs, has_kw_profile = 1, False, False
        if pos_count >= 2 or has_varargs:
            return dict(fetcher(cli, profile))
        if has_kw_profile:
            return dict(fetcher(cli, profile=profile))
    return dict(fetcher(cli))


_PLACEHOLDER_COUNTDOWN_LOWER: frozenset[str] = frozenset(
    {
        "cần đăng nhập",
        "không áp dụng",
        "sẵn sàng",
        "local cache",
        "anthropic live api",
        "phiên oauth hết hạn (401/403)",
        "low / med / high",
    }
)


def _format_quota_reset_hint(
    q_data: Mapping[str, Any], windows: Sequence[tuple[str, str]]
) -> str:
    """Format `, <label> resets=<resetTimeLocal> (<countdown>)` for each blocking `(label, bucket key)` window.

    The time at the top level stands in only for `5H` and `monthly`. A window without a time, and an
    empty list, say `reset unknown`.
    """

    def _clean_countdown(raw_cd: str, local_str: str) -> str:
        cleaned = raw_cd.strip().lstrip("⏱").strip()
        if not cleaned or cleaned.lower() in _PLACEHOLDER_COUNTDOWN_LOWER:
            return ""
        if local_str and f"({local_str})" in cleaned:
            cleaned = cleaned.replace(f"({local_str})", "").strip()
        return cleaned

    parts: list[str] = []
    for label, key in windows:
        bucket = q_data.get(key)
        if not isinstance(bucket, Mapping):
            bucket = {}
        reset_local = str(
            bucket.get("resetTimeLocal") or bucket.get("resetTime") or ""
        ).strip()
        countdown = _clean_countdown(str(bucket.get("countdown") or ""), reset_local)
        if not reset_local and not countdown and label in ("5H", "monthly"):
            reset_local = str(
                q_data.get("resetTimeLocal") or q_data.get("resetTime") or ""
            ).strip()
            countdown = _clean_countdown(
                str(q_data.get("remainingCountdown") or q_data.get("countdown") or ""),
                reset_local,
            )
        if reset_local and countdown:
            parts.append(f", {label} resets={reset_local} ({countdown})")
        elif reset_local or countdown:
            parts.append(f", {label} resets={reset_local or countdown}")
        else:
            parts.append(f", {label} reset unknown")
    return "".join(parts) or ", reset unknown"


def evaluate_provider_quota(
    cli: str,
    quota_data: Mapping[str, Any],
    *,
    thresholds: Mapping[str, float] | None = None,
    model_id: str | None = None,
) -> tuple[bool, str]:
    """Evaluate check-quota payload null-safely against provider and model-bucket thresholds."""
    if cli not in ("claude", "codex", "kiro", "agy"):
        return False, f"unsupported provider {cli}"
    if not quota_data:
        return True, "quota_unknown"

    eff_thresholds = dict(QUOTA_THRESHOLDS)
    if thresholds:
        eff_thresholds.update(thresholds)
    status = str(quota_data.get("status") or "")

    if cli in ("claude", "codex"):
        _, raw_5h, unavail_5h = _safe_win(quota_data, "gemini5h")
        _, raw_7d, unavail_7d = _safe_win(quota_data, "geminiWeekly")
        default_5h = 1.0 if status == "IDLE" else 0.0
        frac_5h = raw_5h if raw_5h is not None else default_5h
        thresh_5h = float(eff_thresholds["5h_min_fraction"])
        thresh_7d = float(eff_thresholds["7d_min_fraction"])
        status_ok = status in ("ACTIVE", "IDLE")
        ok_5h = not unavail_5h and frac_5h >= thresh_5h
        ok_7d = not unavail_7d and (raw_7d is None or raw_7d > thresh_7d)
        ok = status_ok and ok_5h and ok_7d
        pct_7d = f"{raw_7d * 100:.1f}%" if raw_7d is not None else "n/a"
        detail = f"5H={frac_5h * 100:.1f}%, 7D={pct_7d}, status={status}"
        if not ok:
            windows = []
            if not ok_5h:
                windows.append(("5H", "gemini5h"))
            if not ok_7d:
                windows.append(("7D", "geminiWeekly"))
            hint = _format_quota_reset_hint(quota_data, windows)
            if not status_ok:
                if status.upper().startswith("EXHAUSTED"):
                    detail = f"quota: {detail}{hint}"
                else:
                    detail = f"account status={status or 'UNKNOWN'}"
            elif not ok_5h:
                detail = f"quota: {detail} — below 5h_min_fraction {thresh_5h * 100:.1f}%{hint}"
            else:
                detail = f"quota: {detail} — below 7d_min_fraction {thresh_7d * 100:.1f}%{hint}"
        return ok, detail

    if cli == "kiro":
        cp_key = "creditsPool"
        cp_raw = quota_data.get(cp_key)
        if not isinstance(cp_raw, Mapping):
            cp_key = "gemini5h"
            cp_raw = quota_data.get(cp_key)
        cp = cp_raw if isinstance(cp_raw, Mapping) else {}
        frac = _safe_num(cp, "fraction", 0.0)
        limit = _safe_num(cp, "limit", 1000.0)
        remaining = _safe_num(cp, "remaining", frac * limit)
        min_frac = float(eff_thresholds["kiro_min_fraction"])
        min_credits = float(eff_thresholds["kiro_min_credits"])
        status_ok = status.startswith("ACTIVE")
        ok = status_ok and frac >= min_frac and remaining >= min_credits
        detail = f"monthly={frac * 100:.1f}% ({remaining:.1f} credits), status={status}"
        if not ok:
            empty = frac < min_frac or remaining < min_credits
            hint = _format_quota_reset_hint(
                quota_data, [("monthly", cp_key)] if empty else []
            )
            if not status_ok:
                if status.upper().startswith("EXHAUSTED"):
                    detail = f"quota: {detail}{hint}"
                else:
                    detail = f"account status={status or 'UNKNOWN'}"
            elif frac < min_frac:
                detail = f"quota: {detail} — below kiro_min_fraction {min_frac * 100:.1f}%{hint}"
            else:
                detail = (
                    f"quota: {detail} — below kiro_min_credits {min_credits:.1f}{hint}"
                )
        offered = quota_data.get("offeredModels")
        if (
            ok
            and model_id
            and isinstance(offered, list)
            and offered
            and model_id not in offered
        ):
            return False, f"model not offered: {model_id}"
        return ok, detail

    # cli == "agy"
    status_ok = status == "ACTIVE" or (not status and bool(quota_data.get("success")))
    if not status_ok and not status.upper().startswith("EXHAUSTED"):
        return False, f"account status={status or 'UNKNOWN'}"
    pool_mod = _pool_override if _pool_override is not None else _load_pool_module()
    eff_model = effective_model("agy", model_id)
    if status_ok:
        offered, offer_reason = pool_mod.agy_profile_offers_model(quota_data, eff_model)
        if not offered:
            return False, offer_reason
    q_pool = pool_mod.agy_quota_pool_for_model(eff_model)
    verdict = pool_mod.evaluate_agy_quota(quota_data, q_pool, eff_thresholds)
    failing = {str(item.get("window")) for item in verdict.failing}
    names = (
        {"5h": ("claude5h", "claude5h"), "weekly": ("claudeWeekly", "claudeWeekly")}
        if q_pool == "claude5h"
        else {
            "5h": ("5H", "gemini5h"),
            "weekly": ("7D", "geminiWeekly"),
            "argonWeekly": ("Argon", "argonWeekly"),
        }
    )
    windows = [names[n] for n in ("5h", "weekly", "argonWeekly") if n in failing]
    # The buckets alone: the time at the top level may belong to another model pool.
    hint = _format_quota_reset_hint(
        {key: quota_data.get(key) for _, key in windows}, windows
    )
    if not status_ok:
        return False, f"quota: status={status}{hint}"
    _, raw_5h, _ = _safe_win(quota_data, "gemini5h")
    _, raw_argon, _ = _safe_win(quota_data, "argonWeekly")
    _, raw_cld5h, _ = _safe_win(quota_data, "claude5h")
    if q_pool == "claude5h":
        c_pct = (raw_cld5h if raw_cld5h is not None else 0.0) * 100
        detail = f"claude5h={c_pct:.1f}%, status={status or 'ACTIVE'}"
    else:
        f5_pct = (raw_5h if raw_5h is not None else 0.0) * 100
        ar_pct = (raw_argon if raw_argon is not None else 0.0) * 100
        detail = f"5H={f5_pct:.1f}%, Argon={ar_pct:.1f}%, pool={q_pool}, status={status or 'ACTIVE'}"
    if not verdict.sufficient:
        detail = f"quota: {detail}{hint}"
    return verdict.sufficient, detail


def _default_quota_fetcher(
    cli: str,
    profile: str | None = None,
    *,
    real_home: Path | str | None = None,
) -> dict[str, Any]:
    if (
        os.environ.get("PYTEST_CURRENT_TEST")
        and not os.environ.get("REAL_HOME")
        and real_home is None
    ):
        return {}
    resolved_home = Path(_load_persona_config_module().get_real_home(real_home))
    if cli == "claude":
        if (
            not (resolved_home / ".claude.json").exists()
            and not (resolved_home / ".claude" / ".credentials.json").exists()
        ):
            return {}
    elif cli == "codex":
        if not (resolved_home / ".codex").exists():
            return {}
    elif cli == "kiro":
        if not any(
            (resolved_home / rel).exists()
            for rel in (".kiro", ".aws/sso/cache", ".local/share/kiro-cli")
        ):
            return {}
    elif cli == "agy":
        pool_mod = _pool_override if _pool_override is not None else _load_pool_module()
        eff_profile = (
            profile
            or pool_mod.detect_host_profile()
            or os.path.basename(os.environ.get("HOME", "danhdue"))
        )
        if (
            not (resolved_home / "antigravity_homes" / eff_profile).exists()
            and not (resolved_home / ".gemini" / "antigravity").exists()
        ):
            return {}
    else:
        return {}

    if not _AGY_QUOTA_PATH.is_file():
        return {}
    mod = _load_agy_quota()
    if cli == "claude":
        return dict(mod.fetch_claude_quota())
    if cli == "codex":
        return dict(mod.fetch_codex_quota())
    if cli == "kiro":
        return {**mod.fetch_kiro_quota(), "offeredModels": mod.fetch_kiro_models()}
    if cli == "agy":
        raw = mod.fetch_quota_for_profile(eff_profile)
        return dict(
            mod.format_profile_for_dashboard(eff_profile, raw)
            if raw.get("success")
            else raw
        )
    return {}


def select_provider_by_quota(
    quota_fetcher: Any = None,
    binary_resolver: Any = None,
    priority: list[str] | None = None,
    *,
    thresholds: dict[str, float] | None = None,
) -> tuple[str | None, list[str]]:
    """Select the highest-priority eligible provider via check-quota."""
    fetcher = quota_fetcher or _default_quota_fetcher
    resolver = binary_resolver or resolve_cli_binary
    diagnostics: list[str] = []
    order = priority if priority is not None else PROVIDER_PRIORITY
    for candidate in order:
        if not resolver(candidate):
            diagnostics.append(f"{candidate}: binary not found on PATH")
            continue
        try:
            data = fetcher(candidate)
        except Exception as exc:
            diagnostics.append(f"{candidate}: quota check error ({exc})")
            continue
        ok, detail = evaluate_provider_quota(candidate, data, thresholds=thresholds)
        diagnostics.append(f"{candidate}: {'ELIGIBLE' if ok else 'SKIPPED'} ({detail})")
        if ok:
            return candidate, diagnostics
    return None, diagnostics


def resolve_review_settings(
    root: Path,
    epic_dir: str | None,
    kind: str,
    cli_arg: str | None,
    model_arg: str | None,
    thinking_arg: str | None,
    auto_quota: bool = False,
    provider_priority_arg: list[str] | None = None,
    *,
    real_home: Path | str | None = None,
) -> tuple[str, str | None, str]:
    config = load_review_config(root, real_home=real_home)
    prev_cli = None
    prev_model = None
    prev_thinking = None
    if epic_dir:
        name, _ = review_file(kind)
        path = root / ".devtool" / "epic" / epic_dir / name
        if path.exists():
            rounds = rounds_in(path.read_text(encoding="utf-8"))
            if rounds:
                last_meta = round_meta(rounds[-1][1])
                prev_cli = last_meta.get("CLI")
                prev_model = last_meta.get("Model")
                prev_thinking = last_meta.get("Thinking")

    if cli_arg is None and auto_quota:
        effective_priority = provider_priority_arg or config.get("provider_priority")
        selected, diag = select_provider_by_quota(
            priority=effective_priority,
            thresholds=config.get("quota_thresholds"),
        )
        if selected:
            print(
                f"{CYAN}⚡ [check-quota]{RESET} Selected provider: {selected} ({'; '.join(diag)})",
                file=sys.stderr,
            )
            cli = selected
        else:
            cli = prev_cli or config.get("last_used_provider") or "claude"
    else:
        cli = cli_arg or prev_cli or config.get("last_used_provider") or "claude"

    if prev_cli != cli:
        prev_model = None
        prev_thinking = None

    provider_cfg = config.get("providers", {}).get(cli, {})
    default_model = (
        DEFAULT_REVIEW_CONFIG["providers"].get(cli, {}).get("model", "default")
    )
    if cli == "ollama" and not model_arg and not prev_model:
        model = None
    else:
        model = model_arg or prev_model or provider_cfg.get("model") or default_model

    default_thinking = (
        DEFAULT_REVIEW_CONFIG["providers"].get(cli, {}).get("thinking_level", "high")
    )
    thinking_level = (
        thinking_arg
        or prev_thinking
        or provider_cfg.get("thinking_level")
        or provider_cfg.get("effort")
        or default_thinking
    )
    if thinking_level not in THINKING_LEVELS:
        thinking_level = (
            default_thinking if default_thinking in THINKING_LEVELS else "high"
        )

    return cli, model, thinking_level


def principal_prompt_path() -> Path:
    standalone = (
        SCRIPTS.parent.parent.parent
        / "principal-review"
        / "references"
        / "principal-review-prompt.md"
    )
    if standalone.is_file():
        return standalone
    return SCRIPTS.parent.parent / "references" / "principal-review-prompt.md"


def principal_rules_path() -> Path:
    standalone = (
        SCRIPTS.parent.parent.parent
        / "principal-review"
        / "references"
        / "principal-review-rules.md"
    )
    if standalone.is_file():
        return standalone
    return SCRIPTS.parent.parent / "references" / "principal-review-rules.md"


def review_file(kind: str) -> tuple[str, str]:
    if kind == "principal":
        return ("principal_review.md", "Principal Review")
    return ("review_results.md", "Cross-Model Review")


def principal_artefact_lines(root: Path, epic_dir: str) -> str:
    epic_path = root / ".devtool" / "epic" / epic_dir
    lines: list[str] = []

    # 1. English design specs (*-design.md then *-design.en.md; never *.vi.md)
    for f in resolve_design_specs(epic_path):
        lines.append(f"- `.devtool/epic/{epic_dir}/{f.name}`")

    # 2. <epic_dir>.md / <epic_dir>.en.md (exclude *.vi.md)
    hld_doc = resolve_epic_doc(epic_path, epic_dir)
    if hld_doc is not None:
        line = f"- `.devtool/epic/{epic_dir}/{hld_doc.name}`"
        if line not in lines:
            lines.append(line)

    # 3. bdd_scenarios.md / bdd_scenarios.en.md (exclude *.vi.md)
    bdd_doc = resolve_epic_doc(epic_path, "bdd_scenarios")
    if bdd_doc is not None:
        line = f"- `.devtool/epic/{epic_dir}/{bdd_doc.name}`"
        if line not in lines:
            lines.append(line)

    # 4. every task_*.md, sorted (never *.vi.md)
    for t in iter_task_files(epic_path):
        if hld_doc is None or t != hld_doc:
            lines.append(f"- `.devtool/epic/{epic_dir}/{t.name}`")

    # 5. handoff.md when present
    handoff = epic_path / "handoff.md"
    if handoff.is_file():
        lines.append(f"- `.devtool/epic/{epic_dir}/handoff.md`")

    return "\n".join(lines)


# Tolerates optional markdown headings, bullet prefixes, backticks, and bold markers around Verdict (including FAIL -> CHANGES REQUIRED).
VERDICT = re.compile(
    r"^\s*(?:#+\s*|[-*+]\s*)?\*{0,2}`?Verdict(?:(?:\*{0,2}:)|(?::\*{0,2}))\s*\*{0,2}`?(PASS|CHANGES REQUIRED|FAIL)`?\*{0,2}\s*$",
    re.IGNORECASE,
)
POSITION_RE = re.compile(
    r"^\s*(?:#+\s*|[-*+]\s*)?\*{0,2}`?Position(?:(?:\*{0,2}:)|(?::\*{0,2}))\s*(.+?)\s*$",
    re.IGNORECASE,
)
STRONGEST_OBJECTION_RE = re.compile(
    r"^\s*(?:#+\s*|[-*+]\s*)?\*{0,2}`?Strongest[- ]Objection(?:(?:\*{0,2}:)|(?::\*{0,2}))\s*(.*?)\s*$",
    re.IGNORECASE,
)
TOP_RISKS_RE = re.compile(
    r"^\s*(?:#+\s*|[-*+]\s*)?\*{0,2}`?Top[- ]3[- ]Risks(?:(?:\*{0,2}:)|(?::\*{0,2}))\s*(.*?)\s*$",
    re.IGNORECASE,
)
_TOP_RISK_ITEM_RE = re.compile(r"^\s*(?:(?:\d+[.)])|[-*+])\s+(.+?)\s*$")
_TRAILING_PUNCT_RE = re.compile(r"[.,;!]+$")
_TRAILING_PAREN_RE = re.compile(r"\s*\([^()]*\)\s*$")
_TRAILING_POSITION_CLAUSE_RE = re.compile(
    r"(?:\s*(?:;|[—–])|\s+-\s+)(?:[^()]|\([^()]*\))*$"
)
_MERGED_POSITION_MAP: dict[str, str] = {
    "approve": "approve",
    "concerns": "concerns",
    "oppose": "oppose",
    "no-objection": "approve",
    "no objection": "approve",
}


def _normalize_verdict_token(raw: str) -> str:
    upper = raw.strip().upper()
    return "CHANGES REQUIRED" if upper == "FAIL" else upper


# Tolerates list numbering, bullets and ** around the severity, and —, –, - or : between location and problem.
FINDING = re.compile(
    r"^\s*(?:[-*+]|\d+[.)])?\s*\*{0,2}\[\*{0,2}(Critical|Important|Minor)\*{0,2}\]\*{0,2}\s*"
    r"(\S.*?)(?:\s+[—–-]|\s*:)\s+(\S.*)$",
    re.IGNORECASE,
)
# Strict unbracketed fallback requiring dotted file or known repo-rooted path with colon locator + Unicode dash.
FINDING_UNBRACKETED = re.compile(
    r"^\s*(?:[-*+]|\d+[.)])?\s*\*{0,2}(Critical|Important|Minor)\*{0,2}"
    r"(?:\s+[—–-]\s+|\s+)"
    r"((?:[A-Za-z0-9_./-]+\.[A-Za-z0-9_]+|(?:bin|scripts|skills|tests|rules|hooks)/[A-Za-z0-9_./-]+):[^\n—–]+?)"
    r"\s+[—–]\s+(\S.*)$",
    re.IGNORECASE,
)
# Only catch unparsed blocking tags when they appear on a list-like or tag-leading line to avoid prose false positives.
UNPARSED_BLOCKING = re.compile(
    r"^\s*(?:[-*+]|\d+[.)])?\s*\*{0,2}\[\*{0,2}(Critical|Important)\*{0,2}\]",
    re.IGNORECASE,
)
FINDING_ROW = re.compile(r"^\|\s*\d+\s*\|")
META_LINE = re.compile(r"^- \*\*(.+?)\*\*: (.*)$")
PASS_HEADER = re.compile(r"^### Pass (\d+): (.+)$")
NEXT_STEPS = (
    "To be written after verifying every finding: Fix commits, decisions, a confirmation round, "
    "then Gate 4 in full."
)
BLOCKING = ("Critical", "Important")
FIX_LOOP_TAG_RE = re.compile(r"\[(?:INCOMPLETE_FIX|NEW_REGRESSION)\]")
FENCE = re.compile(r"^(`{3,})")
_FENCE_OPEN_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})(.*)$")
_SYSTEM_LEVEL2_HEADING_RE = re.compile(r"^##\s+Superseded\s+Rounds(?:\b|$)")
_LEVEL2_HEADING_RE = re.compile(r"^##\s+\S")
_ACTIVE_ROUND_HEADING_RE = re.compile(r"^##\s*Round\s+(\d+)\b")
_SUPERSEDED_REV_HEADING_RE = re.compile(
    r"^### Revision (\d+) — Round \d+$", re.MULTILINE
)
_ROUND_SHA_META_RE = re.compile(
    r"^-\s+\*\*SHA\*\*:\s*`?([0-9a-fA-F]{7,40})`?(?:\s|$)", re.IGNORECASE
)
_SCOPE_DISCLAIMER_RE = re.compile(
    r"(?:verdict|pass|sign[- ]off)\s+(?:covers|applies\s+to)\s+(?:only\s+)?(?:that|this|the)\s+empty\s+(?:delta|diff)"
    r"|does\s+not\s+sign\s+off\s+(?:on\s+)?the\s+(?:architecture|design|epic|implementation)"
    r"|nothing\s+to\s+review\s+in\s+(?:an?\s+)?empty\s+(?:delta|diff)",
    re.IGNORECASE,
)

MAX_DIFF_LINES = 1500
MAX_DIFF_BYTES = 60_000

RED = "\033[1;31m"
GREEN = "\033[1;32m"
YELLOW = "\033[1;33m"
CYAN = "\033[1;36m"
RESET = "\033[0m"

EXCLUDES = (
    # 1. Common Locks, Build, Bilingual Companions & Devtool
    ":(exclude)*.lock",
    ":(exclude)*-lock.*",
    ":(exclude)*.lockfile",
    ":(exclude)**/Package.resolved",
    ":(exclude)build/**",
    ":(exclude).devtool/**",
    ":(exclude)*.vi.md",
    # 2. Flutter / Dart Codegen & FFI Bridge
    ":(exclude)*.g.dart",
    ":(exclude)*.freezed.dart",
    ":(exclude)*.gr.dart",
    ":(exclude)*.config.dart",
    ":(exclude)*.mocks.dart",
    ":(exclude)*.chopper.dart",
    ":(exclude)*.pigeon.*",
    ":(exclude)*frb_generated*",
    ":(exclude)**/l10n/app_localizations*.dart",
    # 3. iOS Native (Xcode metadata, assets & UI layout XML)
    ":(exclude)*.pbxproj",
    ":(exclude)*.xcworkspacedata",
    ":(exclude)*.xcscheme",
    ":(exclude)*.storyboard",
    ":(exclude)*.xib",
    ":(exclude)**/*.xcassets/**",
    ":(exclude)*.xcstrings",
    # 4. Android Native (Gradle wrapper & Baseline profiles)
    ":(exclude)gradlew",
    ":(exclude)gradlew.bat",
    ":(exclude)**/gradle/wrapper/**",
    ":(exclude)**/baseline-prof.txt",
    # 5. Rust & Python Generated / Snapshots
    ":(exclude)*.generated.*",
    ":(exclude)*_pb2.py",
    ":(exclude)*_pb2_grpc.py",
    ":(exclude)*_pb2.pyi",
    ":(exclude)**/.sqlx/**",
    ":(exclude)**/__snapshots__/**",
    ":(exclude)*.snap",
    ":(exclude)*.ambr",
    # 6. Minified Web Assets & Source Maps
    ":(exclude)*.min.js",
    ":(exclude)*.min.css",
    ":(exclude)*.map",
)


class PreconditionFailedError(Exception):
    """Raised when fact collection fails, preventing AI CLI invocation."""

    def __init__(self, gate: str, reason: str, details: str = "") -> None:
        super().__init__(f"{gate}: {reason}")
        self.gate = gate
        self.reason = reason
        self.details = details.strip()


def print_gate_banner(error: PreconditionFailedError, cli: str) -> None:
    """Print an unmistakable highlighted banner when a pre-check blocks AI invocation."""
    bar = "=" * 74
    lines = [
        f"\n{RED}{bar}{RESET}",
        f"{RED}🚨 [PRECONDITION BLOCKED] — {cli.upper()} CLI WAS NOT INVOKED (0 CREDITS USED){RESET}",
        f"{RED}{bar}{RESET}",
        f"{YELLOW}Failed Gate :{RESET} {error.gate}",
        f"{YELLOW}Reason      :{RESET} {error.reason}",
    ]
    if error.details:
        indented = "\n".join(f"  {line}" for line in error.details.splitlines()[-25:])
        lines.append(f"{YELLOW}Details (last 25 lines):{RESET}\n{indented}")
    lines.append(f"{RED}{bar}{RESET}\n")
    print("\n".join(lines), file=sys.stderr, flush=True)


def _bookkeeping() -> Any:
    """The kit's shared bookkeeping-path list (scripts/_bookkeeping_paths.py)."""
    cached = sys.modules.get("_bookkeeping_paths")
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(
        "_bookkeeping_paths", _BOOKKEEPING_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to create import spec for {_BOOKKEEPING_PATH}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_bookkeeping_paths"] = mod
    spec.loader.exec_module(mod)
    return mod


_EXEMPT_BUILD_AND_LOG_PREFIXES: tuple[str, ...] = (
    "build/reviews",
    "build/quality",
    ".devtool/logs",
)


def _is_exempt_review_status_path(
    rel_path: str, active_epic: str | None, bookkeeping: Any
) -> bool:
    """True when a porcelain status path is an exempt build, log, or bookkeeping path."""
    clean = rel_path.strip().rstrip("/")
    if clean in _EXEMPT_BUILD_AND_LOG_PREFIXES or clean.startswith(
        ("build/reviews/", "build/quality/", ".devtool/logs/")
    ):
        return True
    return bool(bookkeeping.is_bookkeeping_path(rel_path, active_epic))


def status_lines(root: Path, active_epic: str | None = None) -> list[str]:
    """`git status --porcelain -z --untracked-files=all` minus bookkeeping, log, and exempt build paths."""
    bookkeeping = _bookkeeping()
    raw = git_run(root, "status", "--porcelain", "-z", "--untracked-files=all").decode(
        "utf-8", "replace"
    )
    tokens = raw.split("\0")
    result: list[str] = []
    idx = 0
    while idx < len(tokens):
        record = tokens[idx]
        idx += 1
        if not record:
            continue
        status = record[:2]
        path = record[3:]
        paths: tuple[str, ...]
        if ("R" in status or "C" in status) and idx < len(tokens) and tokens[idx]:
            orig_path = tokens[idx]
            idx += 1
            paths = (path, orig_path)
            display = f"{status} {orig_path} -> {path}"
        else:
            paths = (path,)
            display = f"{status} {path}"
        if all(
            _is_exempt_review_status_path(p, active_epic, bookkeeping) for p in paths
        ):
            continue
        result.append(display)
    return result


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


def _is_benign_ide_title_settings_change(root: Path) -> bool:
    """True when `.vscode/settings.json` differs from HEAD solely in `window.title` / bar colors."""
    try:
        current_raw = (root / ".vscode" / "settings.json").read_text(encoding="utf-8")
    except OSError:
        return False
    head_proc = subprocess.run(
        ["git", "-C", str(root), "show", "HEAD:.vscode/settings.json"],
        capture_output=True,
        text=True,
        check=False,
    )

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
            rem = {k: v for k, v in colors.items() if k not in _IDE_TITLE_COLOR_KEYS}
            if rem:
                cleaned["workbench.colorCustomizations"] = rem
            else:
                cleaned.pop("workbench.colorCustomizations", None)
        return cleaned

    before = _strip(head_proc.stdout if head_proc.returncode == 0 else "{}")
    after = _strip(current_raw)
    return before is not None and after is not None and before == after


def blocking_changes(root: Path, active_epic: str | None = None) -> list[str]:
    """Uncommitted changes that must be committed or stashed before a review starts.

    A `window.title` / IDE bar-color-only edit of `.vscode/settings.json` or a monotonic
    append-only table-row edit of `.devtool/GATE_LEDGER.md` never blocks.
    """
    bookkeeping = _bookkeeping()
    gate_ledger_rel = str(
        getattr(bookkeeping, "GATE_LEDGER_REL_PATH", ".devtool/GATE_LEDGER.md")
    )
    vscode_ok: bool | None = None
    gate_ledger_ok: bool | None = None
    result: list[str] = []
    for line in status_lines(root, active_epic):
        rel = line[3:].strip().strip('"').replace("\\", "/")
        if rel == bookkeeping.VSCODE_SETTINGS:
            if vscode_ok is None:
                vscode_ok = bool(
                    bookkeeping.is_title_only_settings_change(root)
                    or _is_benign_ide_title_settings_change(root)
                )
            if vscode_ok:
                continue
        if rel == gate_ledger_rel and hasattr(
            bookkeeping, "is_append_only_gate_ledger_change"
        ):
            if gate_ledger_ok is None:
                gate_ledger_ok = bool(
                    bookkeeping.is_append_only_gate_ledger_change(root)
                )
            if gate_ledger_ok:
                continue
        result.append(line)
    return result


def head_of(root: Path) -> str:
    return git_run(root, "rev-parse", "HEAD").decode().strip()


def _build_child_env(
    command: list[str] | str,
    *,
    base_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    env = dict(base_env if base_env is not None else os.environ)
    env["D3NEXUS_HEADLESS"] = "1"
    env["D3NEXUS_EXTERNAL_REVIEW"] = "1"
    if isinstance(command, list):
        env = _load_persona_config_module().build_dispatch_env(command, env)
    return env


_WATCHDOG_POLL_SECONDS: float = 0.5
_MAX_WATCHDOG_KILLS: int = 2
_NESTED_WORKFLOW_CMD_RE = re.compile(
    r"\b(?:run_workflow|invoke_subagent)\b",
    re.IGNORECASE,
)
_NESTED_AGENT_CLI_RE = re.compile(
    r"(?:^|[\s/])(?:"
    r"agy\s+.*?(?:--model|--mode|--print|--prompt|-p\b)"
    r"|claude\s+.*?(?:-p\b|--print|--model|--permission-mode)"
    r"|codex\s+exec\b"
    r"|kiro(?:-cli)?\s+chat\b"
    r")",
)


def _list_process_table() -> list[tuple[int, int, str]]:
    try:
        proc = subprocess.run(
            ["ps", "-ax", "-o", "pid=,ppid=,command="],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    rows: list[tuple[int, int, str]] = []
    for line in proc.stdout.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3:
            continue
        with contextlib.suppress(ValueError):
            rows.append((int(parts[0]), int(parts[1]), parts[2]))
    return rows


def _collect_subtree_pids(
    start_pid: int, children_by_ppid: Mapping[int, list[int]]
) -> list[int]:
    order: list[int] = [start_pid]
    idx = 0
    while idx < len(order):
        curr = order[idx]
        idx += 1
        for child in children_by_ppid.get(curr, ()):
            if child not in order:
                order.append(child)
    return order


def _load_process_safety_module() -> Any | None:
    existing = sys.modules.get("_process_safety")
    if existing is not None:
        return existing
    ps_path = SCRIPTS.parents[3] / "scripts" / "_process_safety.py"
    if not ps_path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_process_safety", str(ps_path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_process_safety"] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_dispatch_answer_module() -> Any | None:
    existing = sys.modules.get("_dispatch_answer")
    if existing is not None:
        return existing
    answer_path = SCRIPTS.parents[3] / "scripts" / "_dispatch_answer.py"
    if not answer_path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_dispatch_answer", str(answer_path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_dispatch_answer"] = mod
    spec.loader.exec_module(mod)
    return mod


def _is_protected_cmd(cmd: str) -> bool:
    ps_mod = _load_process_safety_module()
    return bool(ps_mod is not None and ps_mod.is_protected_host_or_vm_process(cmd))


def _find_runaway_nested_pids(
    root_pid: int, ps_rows: Sequence[tuple[int, int, str]]
) -> list[int]:
    children_by_ppid: dict[int, list[int]] = {}
    cmd_by_pid: dict[int, str] = {}
    for pid, ppid, cmd in ps_rows:
        cmd_by_pid[pid] = cmd
        children_by_ppid.setdefault(ppid, []).append(pid)

    root_cmd = cmd_by_pid.get(root_pid, "")
    root_depth = 1 if _NESTED_AGENT_CLI_RE.search(root_cmd) else 0
    queue: list[tuple[int, int]] = [
        (child, root_depth) for child in children_by_ppid.get(root_pid, ())
    ]
    runaway_roots: list[int] = []
    seen: set[int] = {root_pid}

    while queue:
        pid, parent_agent_depth = queue.pop(0)
        if pid in seen:
            continue
        seen.add(pid)
        cmd = cmd_by_pid.get(pid, "")
        if _is_protected_cmd(cmd):
            continue
        is_agent_cli = bool(_NESTED_AGENT_CLI_RE.search(cmd))
        if _NESTED_WORKFLOW_CMD_RE.search(cmd) or (
            is_agent_cli and parent_agent_depth >= 1
        ):
            runaway_roots.append(pid)
            continue
        next_depth = parent_agent_depth + (1 if is_agent_cli else 0)
        for child in children_by_ppid.get(pid, ()):
            queue.append((child, next_depth))

    targets: list[int] = []
    for r_pid in runaway_roots:
        for sub_pid in reversed(_collect_subtree_pids(r_pid, children_by_ppid)):
            if sub_pid not in targets and not _is_protected_cmd(
                cmd_by_pid.get(sub_pid, "")
            ):
                targets.append(sub_pid)
    return targets


def _kill_pids_cleanly(pids: Sequence[int]) -> None:
    ps_mod = _load_process_safety_module()
    safe_pids = [
        pid for pid in pids if ps_mod is None or not ps_mod.is_protected_pid(pid)
    ]
    if not safe_pids:
        return
    for pid in safe_pids:
        with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
            os.kill(pid, signal.SIGTERM)
    time.sleep(0.05)
    for pid in safe_pids:
        with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
            os.kill(pid, signal.SIGKILL)


@contextlib.contextmanager
def _nested_agent_watchdog(
    process: subprocess.Popen[bytes], *, enabled: bool = True
) -> Any:
    if not enabled:
        yield
        return
    stop_event = threading.Event()
    killed_roots: set[int] = set()

    def _watch() -> None:
        poll_sec = max(0.02, float(_WATCHDOG_POLL_SECONDS))
        while process.poll() is None and not stop_event.wait(timeout=poll_sec):
            if process.poll() is not None:
                break
            targets = _find_runaway_nested_pids(process.pid, _list_process_table())
            new_targets = [p for p in targets if p not in killed_roots]
            if new_targets:
                killed_roots.update(new_targets)
                _kill_pids_cleanly(new_targets)
                if len(killed_roots) > _MAX_WATCHDOG_KILLS:
                    _terminate_process_group(process)
                    break

    watcher = threading.Thread(target=_watch, daemon=True)
    watcher.start()
    try:
        yield
    finally:
        stop_event.set()
        watcher.join(timeout=1.0)


def _pgid_is_alive(pgid: int) -> bool:
    """Return True when process group `pgid` has at least one live member."""
    if pgid <= 1:
        return False
    try:
        os.killpg(pgid, 0)
        return True
    except PermissionError:
        return True
    except (ProcessLookupError, OSError):
        return False


def _terminate_process_group(
    process: subprocess.Popen[Any], grace_sec: float = 1.0
) -> None:
    """Send SIGTERM to process group, poll until leader and all PG members exit, else SIGKILL."""
    try:
        pgid = os.getpgid(process.pid)
    except (ProcessLookupError, OSError):
        pgid = process.pid

    raw_args = getattr(process, "args", "")
    cmd_str = (
        " ".join(str(x) for x in raw_args)
        if isinstance(raw_args, (list, tuple))
        else str(raw_args or "")
    )
    ps_mod = _load_process_safety_module()
    if _is_protected_cmd(cmd_str) or (
        ps_mod is not None
        and (ps_mod.is_protected_pid(process.pid) or ps_mod.is_protected_pid(pgid))
    ):
        return
    if pgid <= 1 or pgid == os.getpgrp():
        with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
            process.terminate()
        with contextlib.suppress(subprocess.SubprocessError):
            process.wait(timeout=max(0.05, float(grace_sec)))
        if process.poll() is None:
            with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
                process.kill()
            with contextlib.suppress(subprocess.SubprocessError):
                process.wait(timeout=1.0)
        return

    if process.poll() is not None and not _pgid_is_alive(pgid):
        with contextlib.suppress(subprocess.SubprocessError):
            process.wait(timeout=0.5)
        return

    with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
        os.killpg(pgid, signal.SIGTERM)
    deadline = time.monotonic() + max(0.05, float(grace_sec))
    while time.monotonic() < deadline:
        if process.poll() is not None and not _pgid_is_alive(pgid):
            break
        time.sleep(0.02)

    if process.poll() is None or _pgid_is_alive(pgid):
        with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
            os.killpg(pgid, signal.SIGKILL)
        if process.poll() is None:
            with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
                process.kill()
        kill_deadline = time.monotonic() + 1.0
        while time.monotonic() < kill_deadline and _pgid_is_alive(pgid):
            with contextlib.suppress(subprocess.SubprocessError):
                process.poll()
            time.sleep(0.02)
    with contextlib.suppress(subprocess.SubprocessError):
        process.wait(timeout=2.0)


def _reap_child_process_group(process: subprocess.Popen[Any]) -> None:
    """Terminate and reap a managed child and its process group if still alive."""
    still_running = False
    with contextlib.suppress(Exception):
        still_running = process.poll() is None
    pg_alive = False
    pid = getattr(process, "pid", None)
    if isinstance(pid, int) and pid > 1:
        try:
            pgid = os.getpgid(pid)
        except (ProcessLookupError, OSError):
            pgid = pid
        if pgid > 1 and pgid != os.getpgrp():
            pg_alive = _pgid_is_alive(pgid)
    if still_running or pg_alive:
        with contextlib.suppress(Exception):
            _terminate_process_group(process)
        with contextlib.suppress(Exception):
            if process.poll() is None:
                process.wait(timeout=1.0)
        for stream_name in ("stdin", "stdout", "stderr"):
            stream = getattr(process, stream_name, None)
            if stream is not None and hasattr(stream, "close"):
                with contextlib.suppress(OSError, ValueError):
                    stream.close()


@contextlib.contextmanager
def _review_signal_teardown_guard(
    active_proc_holder: list[subprocess.Popen[Any] | None],
) -> Iterator[None]:
    """Convert SIGTERM/SIGHUP into SystemExit(128 + signum) after killing active child PGID."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    teardown_in_progress = False
    signals_to_guard: list[int] = [int(signal.SIGTERM)]
    sighup = getattr(signal, "SIGHUP", None)
    if isinstance(sighup, int):
        signals_to_guard.append(int(sighup))

    def _handler(signum: int, _frame: FrameType | None) -> None:
        nonlocal teardown_in_progress
        if teardown_in_progress:
            return
        teardown_in_progress = True
        proc_ref = active_proc_holder[0] if active_proc_holder else None
        if proc_ref is not None:
            with contextlib.suppress(Exception):
                _terminate_process_group(proc_ref)
        raise SystemExit(128 + signum)

    previous: dict[int, Any] = {}
    for sig in signals_to_guard:
        previous[sig] = signal.getsignal(sig)
        signal.signal(sig, _handler)
    try:
        yield
    finally:
        proc_ref = active_proc_holder[0] if active_proc_holder else None
        if proc_ref is not None:
            _reap_child_process_group(proc_ref)
            active_proc_holder[0] = None
        for sig, prev in previous.items():
            with contextlib.suppress(OSError, ValueError):
                signal.signal(sig, prev)


class ReviewTargetLockError(RuntimeError):
    """Raised when a per-target review lock cannot be acquired."""


def review_target_lock_path(source_root: Path, target_key: str) -> Path:
    """Canonical per-target lock file path shared by review runners and decision writers."""
    safe_key = re.sub(r"[^A-Za-z0-9_.-]+", "_", target_key).strip("_") or "default"
    if (source_root / ".devtool").is_dir():
        _ensure_git_exclude(
            source_root, ".devtool/state/locks", "/.devtool/state/locks/"
        )
        return source_root / ".devtool" / "state" / "locks" / f"review_{safe_key}.lock"
    _ensure_build_reviews_ignored(source_root)
    return source_root / "build" / "reviews" / f".lock_{safe_key}"


@contextlib.contextmanager
def review_target_lock(
    source_root: Path,
    target_key: str,
    *,
    blocking: bool = False,
    timeout_s: float = 30.0,
) -> Iterator[Path]:
    """Acquire an exclusive flock for `target_key` (non-blocking for runs, blocking for writers)."""
    lock_path = review_target_lock_path(source_root, target_key)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+", encoding="utf-8")
    acquired = False
    try:
        deadline = time.monotonic() + max(0.0, float(timeout_s))
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN):
                    raise
                if not blocking:
                    raise ReviewTargetLockError(
                        f"another external review is already running for target '{target_key}'"
                    ) from exc
                if time.monotonic() >= deadline:
                    raise ReviewTargetLockError(
                        f"timed out after {timeout_s:.1f}s waiting for review target lock '{target_key}'"
                    ) from exc
                time.sleep(0.05)
        with contextlib.suppress(OSError):
            handle.seek(0)
            handle.truncate()
            handle.write(f"pid={os.getpid()}\ntarget={target_key}\n")
            handle.flush()
        yield lock_path
    finally:
        if acquired:
            with contextlib.suppress(OSError):
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            handle.close()


def _has_real_pipes(proc: Any) -> bool:
    for stream in (getattr(proc, "stdout", None), getattr(proc, "stderr", None)):
        if stream is None or not hasattr(stream, "fileno"):
            return False
        try:
            fd = stream.fileno()
        except Exception:
            return False
        if not isinstance(fd, int) or fd < 0:
            return False
    return True


def _resolve_review_idle_timeout(idle_timeout: float | None) -> float | None:
    if idle_timeout is not None:
        val = float(idle_timeout)
        return val if val > 0 else None
    raw_env = os.environ.get("D3NEXUS_IDLE_TIMEOUT_SECONDS", "").strip()
    if not raw_env:
        return None
    try:
        parsed = float(raw_env)
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def _resolve_startup_idle_timeout(
    startup_idle_timeout: float | None,
    idle_timeout: float | None,
) -> float | None:
    val: float | None
    if startup_idle_timeout is not None:
        parsed = float(startup_idle_timeout)
        val = parsed if parsed > 0 else None
    else:
        raw_env = os.environ.get("D3NEXUS_STARTUP_IDLE_TIMEOUT_SECONDS", "").strip()
        if not raw_env:
            val = None
        else:
            try:
                parsed_env = float(raw_env)
                val = parsed_env if parsed_env > 0 else None
            except ValueError:
                val = None
    if val is None:
        return None
    if idle_timeout is not None and idle_timeout > 0:
        return min(float(idle_timeout), val)
    return val


def _parse_ps_cputime_seconds(raw: str) -> float | None:
    """Parse BSD/POSIX ps cputime (`M:SS.xx`, `HH:MM:SS`, `D-HH:MM:SS`) into seconds."""
    text = raw.strip()
    if not text:
        return None
    days = 0
    if "-" in text:
        day_part, text = text.split("-", 1)
        try:
            days = int(day_part)
        except ValueError:
            return None
        if days < 0:
            return None
    parts = text.split(":")
    try:
        if len(parts) == 2:
            mins = int(parts[0])
            secs = float(parts[1])
            if mins < 0 or secs < 0:
                return None
            return days * 86400.0 + mins * 60.0 + secs
        if len(parts) == 3:
            hours = int(parts[0])
            mins = int(parts[1])
            secs = float(parts[2])
            if hours < 0 or mins < 0 or secs < 0:
                return None
            return days * 86400.0 + hours * 3600.0 + mins * 60.0 + secs
    except ValueError:
        return None
    return None


def _probe_pgid_cputime(pgid: int) -> dict[int, float] | None:
    """Return `{pid: cputime_seconds}` snapshot for `pgid`, or None on non-zero/empty/error."""
    if pgid <= 1:
        return None
    try:
        proc = subprocess.run(
            ["ps", "-o", "pid=,cputime=", "-g", str(pgid)],
            capture_output=True,
            text=True,
            check=False,
            timeout=2.0,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            rows: dict[int, float] = {}
            for line in proc.stdout.splitlines():
                parts = line.strip().split(None, 1)
                if len(parts) == 2:
                    cpu_sec = _parse_ps_cputime_seconds(parts[1])
                    if cpu_sec is not None:
                        rows[int(parts[0])] = cpu_sec
            if rows:
                return rows
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    try:
        proc = subprocess.run(
            ["ps", "-axo", "pid=,pgid=,cputime="],
            capture_output=True,
            text=True,
            check=False,
            timeout=2.0,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        fallback_rows: dict[int, float] = {}
        for line in proc.stdout.splitlines():
            parts = line.strip().split(None, 2)
            if len(parts) == 3 and int(parts[1]) == pgid:
                cpu_sec = _parse_ps_cputime_seconds(parts[2])
                if cpu_sec is not None:
                    fallback_rows[int(parts[0])] = cpu_sec
        return fallback_rows if fallback_rows else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _dir_activity_snapshot(
    root_dir: Path, *, max_files: int = 128
) -> tuple[int, int, int]:
    """Return `(file_count, total_bytes, max_mtime_ns)` for `root_dir` up to depth 3."""
    try:
        max_ns = root_dir.stat().st_mtime_ns
    except OSError:
        return (0, 0, 0)
    file_count = 0
    total_bytes = 0
    visited = 0
    stack: list[tuple[Path, int]] = [(root_dir, 0)]
    while stack and visited < max_files:
        curr, depth = stack.pop()
        try:
            entries = list(curr.iterdir())
        except OSError:
            continue
        for entry in entries:
            if visited >= max_files:
                break
            try:
                st = entry.stat()
            except OSError:
                continue
            visited += 1
            max_ns = max(max_ns, st.st_mtime_ns)
            if stat.S_ISDIR(st.st_mode):
                if depth < 3:
                    stack.append((entry, depth + 1))
            elif stat.S_ISREG(st.st_mode):
                file_count += 1
                total_bytes += st.st_size
    return (file_count, total_bytes, max_ns)


def _dir_max_mtime_ns(root_dir: Path, *, max_files: int = 32) -> int:
    return _dir_activity_snapshot(root_dir, max_files=max_files)[2]


def _dir_contains_cwd_token(
    conv_dir: Path,
    cwd_tokens: tuple[bytes, ...],
    *,
    max_files: int = 24,
    max_bytes: int = 65536,
) -> bool:
    checked = 0
    stack: list[tuple[Path, int]] = [(conv_dir, 0)]
    while stack and checked < max_files:
        curr, depth = stack.pop()
        try:
            entries = list(curr.iterdir())
        except OSError:
            continue
        for entry in entries:
            if checked >= max_files:
                break
            if entry.is_dir():
                if depth < 3:
                    stack.append((entry, depth + 1))
                continue
            if not entry.is_file():
                continue
            checked += 1
            try:
                with entry.open("rb") as fh:
                    sample = fh.read(max_bytes)
            except OSError:
                continue
            if any(tok in sample for tok in cwd_tokens):
                return True
    return False


def _build_startup_liveness_probe(
    provider: str,
    profile: str,
    exec_cwd: Path,
    child_env: Mapping[str, str],
    real_home: Path,
) -> Callable[[subprocess.Popen[bytes]], Any] | None:
    """Return an invocation-attributed startup liveness probe for buffered claude/agy CLIs."""
    if provider not in ("claude", "agy"):
        return None
    resolved_cwd = exec_cwd.resolve()
    child_home = Path(child_env.get("HOME") or os.environ.get("HOME") or str(real_home))
    spawn_ns = time.time_ns() - 1_000_000_000
    ps_initialized = [False]
    ps_max_cpu_by_pid: dict[int, float] = {}
    cpu_ticks = [0]
    attributed_convs: set[Path] = set()

    claude_project_dirs: list[Path] = []
    if provider == "claude":
        for cwd_str in dict.fromkeys((str(resolved_cwd), str(exec_cwd))):
            encoded = re.sub(r"[^A-Za-z0-9]", "-", cwd_str)
            p_dir = child_home / ".claude" / "projects" / encoded
            if p_dir not in claude_project_dirs:
                claude_project_dirs.append(p_dir)

    agy_brain_roots: list[Path] = []
    cwd_tokens = tuple(
        dict.fromkeys(
            (str(resolved_cwd).encode("utf-8"), str(exec_cwd).encode("utf-8"))
        )
    )
    pre_spawn_convs: dict[Path, tuple[int, int, int]] = {}
    if provider == "agy":
        homes = [child_home]
        if profile and profile != "default":
            homes.append(real_home / "antigravity_homes" / profile)
        for h_dir in dict.fromkeys(homes):
            for rel in (".gemini/antigravity/brain", ".gemini/antigravity-cli/brain"):
                b_dir = h_dir / rel
                if b_dir not in agy_brain_roots:
                    agy_brain_roots.append(b_dir)
        for b_root in agy_brain_roots:
            if not b_root.is_dir():
                continue
            try:
                existing_dirs = [p for p in b_root.iterdir() if p.is_dir()]
            except OSError:
                continue
            for c_dir in existing_dirs:
                snap = _dir_activity_snapshot(c_dir, max_files=32)
                if snap[2] >= spawn_ns:
                    pre_spawn_convs[c_dir] = snap

    def _sample_claude_artifact() -> tuple[int, int, int]:
        sum_files = 0
        sum_bytes = 0
        max_mtime = 0
        for p_dir in claude_project_dirs:
            if p_dir.is_dir():
                f_cnt, b_cnt, m_ns = _dir_activity_snapshot(p_dir)
                sum_files += f_cnt
                sum_bytes += b_cnt
                max_mtime = max(max_mtime, m_ns)
        return (sum_files, sum_bytes, max_mtime)

    baseline_artifact = _sample_claude_artifact() if provider == "claude" else (0, 0, 0)

    def _probe(process: subprocess.Popen[bytes]) -> Any:
        try:
            pgid = os.getpgid(process.pid)
        except (ProcessLookupError, OSError):
            pgid = process.pid
        ps_sample = _probe_pgid_cputime(pgid)
        if ps_sample is not None:
            if not ps_initialized[0]:
                ps_max_cpu_by_pid.update(ps_sample)
                ps_initialized[0] = True
            else:
                progressed = any(
                    (pid in ps_max_cpu_by_pid and sec > ps_max_cpu_by_pid[pid])
                    or (pid not in ps_max_cpu_by_pid and sec > 0.0)
                    for pid, sec in ps_sample.items()
                )
                if progressed:
                    cpu_ticks[0] += 1
                for pid, sec in ps_sample.items():
                    prev_sec = ps_max_cpu_by_pid.get(pid, 0.0)
                    if sec > prev_sec or pid not in ps_max_cpu_by_pid:
                        ps_max_cpu_by_pid[pid] = sec

        if provider == "claude":
            artifact_snap = _sample_claude_artifact()
        else:
            sum_files = 0
            sum_bytes = 0
            max_mtime = 0
            for b_root in agy_brain_roots:
                if not b_root.is_dir():
                    continue
                try:
                    conv_dirs = [p for p in b_root.iterdir() if p.is_dir()]
                except OSError:
                    continue
                for c_dir in conv_dirs:
                    if c_dir not in attributed_convs:
                        cur_snap = _dir_activity_snapshot(c_dir, max_files=32)
                        pre_snap = pre_spawn_convs.get(c_dir)
                        if pre_snap is not None:
                            if cur_snap == pre_snap:
                                continue
                        elif cur_snap[2] < spawn_ns:
                            continue
                        if not _dir_contains_cwd_token(c_dir, cwd_tokens):
                            continue
                        attributed_convs.add(c_dir)
                    f_cnt, b_cnt, m_ns = _dir_activity_snapshot(c_dir)
                    sum_files += f_cnt
                    sum_bytes += b_cnt
                    max_mtime = max(max_mtime, m_ns)
            artifact_snap = (sum_files, sum_bytes, max_mtime)
        return (cpu_ticks[0], artifact_snap)

    class _Probe:
        initial_state: tuple[int, tuple[int, int, int]] = (0, baseline_artifact)

        def __call__(self, process: subprocess.Popen[bytes]) -> Any:
            return _probe(process)

    return _Probe()


def _execute_streaming(
    process: subprocess.Popen[bytes],
    timeout: int,
    prompt: str | None,
    idle_timeout: float | None,
    live_log_path: Path | None,
    *,
    startup_idle_timeout: float | None = None,
    liveness_probe: Callable[[subprocess.Popen[bytes]], Any] | None = None,
) -> tuple[int | None, str, str]:
    out_chunks: list[bytes] = []
    err_chunks: list[bytes] = []
    state_lock = threading.Lock()
    last_activity = [time.monotonic()]
    prompt_bytes = (prompt or "").encode("utf-8")

    log_handle = None
    if live_log_path is not None:
        try:
            live_log_path.parent.mkdir(parents=True, exist_ok=True)
            log_handle = live_log_path.open("wb")
        except OSError:
            log_handle = None

    def write_prompt() -> None:
        if process.stdin is None:
            return
        try:
            if prompt_bytes:
                process.stdin.write(prompt_bytes)
                process.stdin.flush()
        except OSError:
            pass
        finally:
            with contextlib.suppress(OSError):
                process.stdin.close()

    def read_stream(stream: Any, label: bytes, sink: list[bytes]) -> None:
        while True:
            try:
                chunk = (
                    stream.read1(4096)
                    if hasattr(stream, "read1")
                    else stream.read(4096)
                )
            except OSError:
                break
            if not chunk:
                break
            with state_lock:
                sink.append(chunk)
                last_activity[0] = time.monotonic()
                if log_handle is not None:
                    with contextlib.suppress(OSError):
                        log_handle.write(b"[" + label + b"] " + chunk)
                        log_handle.flush()

    writer = threading.Thread(target=write_prompt, daemon=True)
    out_reader = threading.Thread(
        target=read_stream, args=(process.stdout, b"STDOUT", out_chunks), daemon=True
    )
    err_reader = threading.Thread(
        target=read_stream, args=(process.stderr, b"STDERR", err_chunks), daemon=True
    )
    writer.start()
    out_reader.start()
    err_reader.start()

    start_time = time.monotonic()
    with state_lock:
        if not out_chunks and not err_chunks:
            last_activity[0] = start_time
    active_limits = [
        v for v in (idle_timeout, startup_idle_timeout) if v is not None and v > 0
    ]
    min_limit = min(active_limits) if active_limits else None
    poll_step = min(0.25, max(0.02, min_limit / 8.0)) if min_limit is not None else 0.25
    probe_interval = (
        min(5.0, max(0.05, startup_idle_timeout / 3.0))
        if startup_idle_timeout is not None and startup_idle_timeout > 0
        else 5.0
    )
    last_probe_time = start_time
    _unset = object()
    prev_probe: Any = None
    if (
        liveness_probe is not None
        and startup_idle_timeout is not None
        and startup_idle_timeout > 0
    ):
        init_state = getattr(liveness_probe, "initial_state", _unset)
        if init_state is not _unset:
            prev_probe = init_state
        else:
            with contextlib.suppress(Exception):
                prev_probe = liveness_probe(process)
            after_init = time.monotonic()
            with state_lock:
                if not out_chunks and not err_chunks:
                    last_activity[0] = after_init
            last_probe_time = after_init
    timed_out_reason: str | None = None
    completed_normally = False

    try:
        while process.poll() is None:
            now = time.monotonic()
            with state_lock:
                has_output = bool(out_chunks or err_chunks)
                idle_elapsed = now - last_activity[0]
            if timeout > 0 and (now - start_time) >= timeout:
                timed_out_reason = "timeout"
                _terminate_process_group(process)
                break
            if (
                not has_output
                and startup_idle_timeout is not None
                and startup_idle_timeout > 0
            ):
                if liveness_probe is not None and (
                    (now - last_probe_time) >= probe_interval
                    or idle_elapsed >= startup_idle_timeout
                ):
                    cur_probe = prev_probe
                    with contextlib.suppress(Exception):
                        cur_probe = liveness_probe(process)
                    after_probe = time.monotonic()
                    last_probe_time = after_probe
                    if cur_probe != prev_probe:
                        prev_probe = cur_probe
                        with state_lock:
                            last_activity[0] = max(last_activity[0], after_probe)
                    with state_lock:
                        has_output = bool(out_chunks or err_chunks)
                        idle_elapsed = after_probe - last_activity[0]
                    if has_output or process.poll() is not None:
                        continue
                if not has_output and idle_elapsed >= startup_idle_timeout:
                    timed_out_reason = f"startup_stall_timeout: no first output byte after {startup_idle_timeout:.1f}s"
                    if log_handle is not None:
                        with contextlib.suppress(OSError):
                            log_handle.write(f"[STDERR] {timed_out_reason}\n".encode())
                            log_handle.flush()
                    _terminate_process_group(process)
                    break
            elif (
                idle_timeout is not None
                and idle_timeout > 0
                and idle_elapsed >= idle_timeout
            ):
                timed_out_reason = f"idle_stall_timeout: no output for {idle_timeout}s"
                if log_handle is not None:
                    with contextlib.suppress(OSError):
                        log_handle.write(f"[STDERR] {timed_out_reason}\n".encode())
                        log_handle.flush()
                _terminate_process_group(process)
                break
            try:
                process.wait(timeout=poll_step)
            except subprocess.TimeoutExpired:
                pass

        writer.join(timeout=1.0)
        out_reader.join(timeout=2.0)
        err_reader.join(timeout=2.0)
        completed_normally = True
    finally:
        if not completed_normally:
            _reap_child_process_group(process)
        if log_handle is not None:
            with contextlib.suppress(OSError):
                log_handle.close()

    out_text = b"".join(out_chunks).decode("utf-8", "replace")
    err_text = b"".join(err_chunks).decode("utf-8", "replace")
    if timed_out_reason is not None:
        if timed_out_reason != "timeout":
            err_text = (
                f"{timed_out_reason}\n{err_text}" if err_text else timed_out_reason
            )
        return None, out_text, err_text
    return process.returncode, out_text, err_text


def execute(
    command: list[str] | str,
    root: Path,
    timeout: int,
    prompt: str | None = None,
    shell: bool = False,
    *,
    watch_nested_agents: bool = False,
    idle_timeout: float | None = None,
    live_log_path: Path | None = None,
    startup_idle_timeout: float | None = None,
    liveness_probe: Callable[[subprocess.Popen[bytes]], Any] | None = None,
    active_proc_holder: list[subprocess.Popen[Any] | None] | None = None,
    env: Mapping[str, str] | None = None,
    started: list[bool] | None = None,
) -> tuple[int | None, str, str]:
    """Run to completion in its own process group, so a timeout also ends the CLI's children.

    `started` gets an item once the program is running; a program that cannot be spawned adds none.
    """
    child_env = _build_child_env(command, base_env=env)
    cmd_name = command[0] if isinstance(command, list) and command else str(command)
    eff_idle = _resolve_review_idle_timeout(idle_timeout)
    eff_startup = _resolve_startup_idle_timeout(startup_idle_timeout, eff_idle)
    try:
        process = subprocess.Popen(
            command,
            cwd=root,
            shell=shell,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
            env=child_env,
        )
    except FileNotFoundError:
        return 127, "", f"CLI binary '{cmd_name}' not found on PATH"
    except OSError as exc:
        return 1, "", f"Failed to spawn process '{cmd_name}': {exc}"
    if started is not None:
        started.append(True)
    if active_proc_holder is not None:
        active_proc_holder[0] = process
    try:
        with _nested_agent_watchdog(process, enabled=watch_nested_agents):
            if _has_real_pipes(process) and (
                eff_idle is not None
                or eff_startup is not None
                or live_log_path is not None
            ):
                return _execute_streaming(
                    process,
                    timeout,
                    prompt,
                    eff_idle,
                    live_log_path,
                    startup_idle_timeout=eff_startup,
                    liveness_probe=liveness_probe,
                )
            try:
                out, err = process.communicate((prompt or "").encode(), timeout=timeout)
                code: int | None = process.returncode
            except subprocess.TimeoutExpired:
                _terminate_process_group(process)
                out, err = process.communicate()
                code = None
        return code, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
    finally:
        _reap_child_process_group(process)
        if active_proc_holder is not None and active_proc_holder[0] is process:
            active_proc_holder[0] = None


def run_gate(
    label: str,
    command: list[str] | str,
    root: Path,
    timeout: int,
    shell: bool = False,
    *,
    active_proc_holder: list[subprocess.Popen[Any] | None] | None = None,
    env: Mapping[str, str] | None = None,
) -> tuple[int, str, str]:
    """Execute a pre-check gate with real-time terminal feedback."""
    print(
        f"{CYAN}⏳ [Pre-check]{RESET} {label} ... ", end="", file=sys.stderr, flush=True
    )
    exec_kwargs: dict[str, Any] = {"shell": shell}
    if active_proc_holder is not None:
        exec_kwargs["active_proc_holder"] = active_proc_holder
    if env is not None:
        exec_kwargs["env"] = env
    code, out, err = execute(command, root, timeout, **exec_kwargs)
    combined = (out + err).rstrip()
    if code is None:
        print(f"{RED}❌ TIMEOUT ({timeout}s){RESET}", file=sys.stderr, flush=True)
        raise PreconditionFailedError(
            label, f"timed out after {timeout} seconds", combined
        )
    if code != 0:
        print(f"{RED}❌ FAILED (exit {code}){RESET}", file=sys.stderr, flush=True)
        raise PreconditionFailedError(label, f"failed with exit code {code}", combined)
    print(f"{GREEN}✅ PASS{RESET}", file=sys.stderr, flush=True)
    return code, out, err


def fact(label: str, code: int | None, out: str, err: str) -> str:
    if code == 0:
        return f"PASS: {label}\n"
    combined = f"{out.rstrip()}\n{err}" if out.strip() and err.strip() else (out + err)
    non_empty = [line for line in combined.splitlines() if line.strip()]
    tail = "\n".join(non_empty[-25:])
    status = code if code is not None else "timeout"
    return (
        f"$ {label}\nexit {status}\n{tail}\n" if tail else f"$ {label}\nexit {status}\n"
    )


def _format_audit_output(audit_code: int | None, audit_out: str, audit_err: str) -> str:
    """Format audit_epic.py output: keep PASS summary plus concise disclosure sections."""
    if audit_code != 0:
        return fact("audit_epic.py", audit_code, audit_out, audit_err)
    sections: list[str] = ["PASS: audit_epic.py"]
    current_header: str | None = None
    current_lines: list[str] = []

    def flush() -> None:
        if current_header is None:
            return
        non_empty = [ln.rstrip() for ln in current_lines if ln.strip()]
        if (
            current_header == "### Evidence"
            and non_empty
            and all(ln.endswith(": PASS") for ln in non_empty)
        ):
            sections.append(f"### Evidence: {len(non_empty)}/{len(non_empty)} PASS")
            return
        if len(non_empty) == 1 and non_empty[0] == "None":
            sections.append(f"{current_header}: None")
            return
        sections.append(current_header)
        sections.extend(non_empty or ["None"])

    for line in audit_out.splitlines():
        if line.startswith("### "):
            flush()
            current_header = line.strip()
            current_lines = []
        elif current_header is not None and not line.startswith("Result:"):
            current_lines.append(line)
    flush()
    return "\n".join(sections) + "\n"


_INTEGRATION_TEST_EXTENSIONS: tuple[str, ...] = (
    ".py",
    ".js",
    ".ts",
    ".mjs",
    ".dart",
    ".kt",
    ".swift",
    ".rs",
)


def _extract_skipped_live_targets(
    skipped_live_commands: Sequence[str],
) -> tuple[set[str], set[str]]:
    """Extract skipped test file names/paths and Cargo `--test <stem>` targets."""
    skipped_test_files: set[str] = set()
    skipped_cargo_stems: set[str] = set()
    for cmd in skipped_live_commands:
        try:
            tokens = shlex.split(cmd)
        except ValueError:
            tokens = cmd.split()
        idx = 0
        while idx < len(tokens):
            token = tokens[idx]
            base_token = token.split("::", 1)[0]
            if any(base_token.endswith(ext) for ext in _INTEGRATION_TEST_EXTENSIONS):
                norm_tok = base_token.replace("\\", "/").lstrip("./")
                skipped_test_files.add(Path(base_token).name)
                skipped_test_files.add(base_token)
                if norm_tok:
                    skipped_test_files.add(norm_tok)
            stem_candidate: str | None = None
            if token == "--test" and idx + 1 < len(tokens):
                next_tok = tokens[idx + 1]
                if not next_tok.startswith("-"):
                    stem_candidate = next_tok
                    idx += 1
            elif token.startswith("--test="):
                stem_candidate = token.split("=", 1)[1]
            if stem_candidate is not None:
                cleaned_stem = stem_candidate.strip()
                if any(
                    cleaned_stem.endswith(ext) for ext in _INTEGRATION_TEST_EXTENSIONS
                ):
                    norm_stem = cleaned_stem.replace("\\", "/").lstrip("./")
                    skipped_test_files.add(Path(cleaned_stem).name)
                    skipped_test_files.add(cleaned_stem)
                    if norm_stem:
                        skipped_test_files.add(norm_stem)
                elif (
                    cleaned_stem
                    and not cleaned_stem.startswith("-")
                    and "/" not in cleaned_stem
                    and "\\" not in cleaned_stem
                    and not any(ch in cleaned_stem for ch in ("*", "?", "[", "]"))
                ):
                    skipped_cargo_stems.add(cleaned_stem)
            idx += 1
    return skipped_test_files, skipped_cargo_stems


def _is_skipped_integration_test_file(
    file_path: Path,
    root: Path,
    root_dirs: Sequence[Path],
    skipped_test_files: set[str],
    skipped_cargo_stems: set[str],
) -> bool:
    """Return True if `file_path` is covered by a skipped live test file or Cargo `--test` target."""
    if file_path.name in skipped_test_files:
        return True
    with contextlib.suppress(ValueError):
        rel_repo = file_path.relative_to(root)
        if (
            str(rel_repo) in skipped_test_files
            or rel_repo.as_posix() in skipped_test_files
        ):
            return True
    if file_path.suffix == ".rs" and skipped_cargo_stems:
        rel_candidates: list[str] = []
        with contextlib.suppress(ValueError):
            rel_candidates.append(file_path.relative_to(root).as_posix())
        for r_dir in root_dirs:
            with contextlib.suppress(ValueError):
                rel_candidates.append(file_path.relative_to(r_dir).as_posix())
        for stem in skipped_cargo_stems:
            exact_matches = (
                f"{stem}.rs",
                f"tests/{stem}.rs",
                f"{stem}/main.rs",
                f"{stem}/mod.rs",
                f"tests/{stem}/main.rs",
                f"tests/{stem}/mod.rs",
            )
            nested_suffixes = (
                f"/tests/{stem}.rs",
                f"/tests/{stem}/main.rs",
                f"/tests/{stem}/mod.rs",
            )
            if any(
                rel in exact_matches or rel.endswith(nested_suffixes)
                for rel in rel_candidates
            ):
                return True
    return False


_SOURCE_REPORT_COMMIT_SKEW_SECONDS: float = 5.0
_REVIEW_METADATA_FILENAMES: frozenset[str] = frozenset(
    {
        "review_results.md",
        "principal_review.md",
        "critic_measurement.md",
        "critic_review.json",
        "critic_design.json",
    }
)
_FIX_PLAN_FILENAME_RE = re.compile(r"^fix_plan_.*\.md$")
_REPORT_OUTPUT_FLAG_RE = re.compile(
    r"(?:^|\s)(?:--junitxml|--junit-xml|--junit|--xml|--test-reporter-destination|"
    r"--report(?:-file|-path)?|--output(?:-file|-path)?|-o)(?:=|\s|$)",
    re.IGNORECASE,
)
_SHELL_OUTPUT_REDIRECT_RE = re.compile(
    r"(?:^|[\s;()&|])\d*>>?\s*(?!/dev/null(?:\s|$))(?!&\d)\S"
)
_REPORT_PRODUCING_RUNNERS: frozenset[str] = frozenset(
    {
        "pytest",
        "cargo",
        "flutter",
        "dart",
        "gradle",
        "gradlew",
        "xcodebuild",
        "vitest",
        "jest",
        "mvn",
        "mvnw",
        "dotnet",
    }
)


def _is_review_metadata_path(rel_path: str) -> bool:
    """Return True only for review/ledger metadata paths that do not alter code or tests."""
    norm = rel_path.strip().replace("\\", "/").lstrip("./")
    if not norm:
        return False
    if norm in (".devtool/GATE_LEDGER.md", ".devtool/PROJECT_LEDGER.md"):
        return True
    if norm.startswith(".devtool/state/"):
        return True
    parts = [p for p in norm.split("/") if p]
    if len(parts) == 4 and parts[0] == ".devtool" and parts[1] == "epic":
        fname = parts[3]
        return fname in _REVIEW_METADATA_FILENAMES or bool(
            _FIX_PLAN_FILENAME_RE.match(fname)
        )
    return False


def _report_freshness_baseline_ts(root: Path) -> float | None:
    """Return the committer timestamp of the latest non-review-metadata commit on HEAD."""
    res = subprocess.run(
        [
            "git",
            "-c",
            "core.quotepath=false",
            "log",
            "-n",
            "10",
            "--format=%x1e%ct",
            "--name-only",
            "HEAD",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return None
    fallback_head_ts: float | None = None
    for block in res.stdout.split("\x1e"):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        try:
            commit_ts = float(lines[0])
        except ValueError:
            continue
        if fallback_head_ts is None:
            fallback_head_ts = commit_ts
        changed_files = lines[1:]
        if not changed_files or any(
            not _is_review_metadata_path(p) for p in changed_files
        ):
            return commit_ts
    return fallback_head_ts


def _command_explicitly_targets_report(
    spec_command: str, report_tokens: Sequence[str]
) -> bool:
    """Return True when `spec_command` references a report path, output flag, redirect, or test runner."""
    cmd = spec_command.strip()
    if not cmd:
        return False
    if _REPORT_OUTPUT_FLAG_RE.search(cmd) or _SHELL_OUTPUT_REDIRECT_RE.search(cmd):
        return True
    try:
        argv = shlex.split(cmd)
    except ValueError:
        argv = cmd.split()
    for tok in argv:
        if Path(tok).name.lower() in _REPORT_PRODUCING_RUNNERS:
            return True
    for raw_token in report_tokens:
        cleaned = raw_token.strip("`").strip()
        if not cleaned:
            continue
        if cleaned in cmd:
            return True
        name = Path(cleaned).name
        if (
            name
            and "." in name
            and not any(ch in name for ch in ("*", "?", "["))
            and re.search(
                rf"(?<![A-Za-z0-9_.-]){re.escape(name)}(?![A-Za-z0-9_.-])", cmd
            )
        ):
            return True
    return False


def _resolve_report_path(
    raw: str,
    snap_root: Path,
    source_root: Path | None = None,
    *,
    spec_command: str = "",
    baseline_commit_ts: float | None = None,
) -> str:
    """Resolve a report path in `snap_root`, falling back read-only to fresh `source_root` artifacts only when allowed.

    1. Reports present inside `snap_root` always take precedence over `source_root`.
    2. Commands that explicitly target an output path, report flag, shell redirect, or real
       test runner must produce their report inside `snap_root` (no `source_root` fallback).
    3. Pre-seeded `source_root` artifacts for no-op/stub commands (e.g. `true`, `python3 tool.py int`)
       are accepted read-only only when non-symlinked inside `source_root` and fresh relative to
       the snapshot's latest non-review-metadata commit timestamp.
    """
    cleaned = raw.strip("`")
    if not cleaned:
        return cleaned
    if _expand_snapshot_report_files(snap_root, cleaned):
        return cleaned
    if source_root is None or Path(cleaned).is_absolute():
        return cleaned
    try:
        if source_root.resolve() == snap_root.resolve():
            return cleaned
    except OSError:
        return cleaned
    if spec_command and _command_explicitly_targets_report(spec_command, [cleaned]):
        return cleaned
    src_files = _expand_snapshot_report_files(source_root, cleaned)
    if not src_files:
        return cleaned
    resolved_src_root = source_root.resolve()
    if any(
        not _is_strictly_inside_without_symlinks(p, source_root)
        and not _is_strictly_inside_without_symlinks(p, resolved_src_root)
        for p in src_files
    ):
        return cleaned
    if baseline_commit_ts is None:
        baseline_commit_ts = _report_freshness_baseline_ts(snap_root)
    if baseline_commit_ts is None:
        return cleaned
    min_fresh_mtime = baseline_commit_ts - _SOURCE_REPORT_COMMIT_SKEW_SECONDS
    for src_file in src_files:
        try:
            st = src_file.stat()
        except OSError:
            return cleaned
        if st.st_mtime < min_fresh_mtime:
            return cleaned
    return str(source_root / cleaned)


def _expand_snapshot_report_files(root: Path, report_token: str) -> list[Path]:
    """Expand a report path or glob pattern strictly relative to `root`."""
    cleaned = report_token.strip("`")
    if not cleaned:
        return []
    target = Path(cleaned) if Path(cleaned).is_absolute() else (root / cleaned)
    if target.is_file():
        return [target]
    return sorted(
        Path(match)
        for match in glob.glob(str(target), recursive=True)
        if Path(match).is_file()
    )


def _is_git_tracked_file(root: Path, path: Path) -> bool:
    """Return True if `path` is tracked in git inside `root`."""
    try:
        rel = path.relative_to(root).as_posix()
    except ValueError:
        return False
    res = subprocess.run(
        ["git", "ls-files", "--error-unmatch", "--", rel],
        cwd=root,
        capture_output=True,
        check=False,
    )
    return res.returncode == 0


def _is_strictly_inside_without_symlinks(path: Path, root: Path) -> bool:
    """Return True if `path` lies inside `root` and no path component below `root` is a symlink."""
    try:
        rel_parts = path.relative_to(root).parts
    except ValueError:
        return False
    cur = root
    for part in rel_parts:
        if part == "..":
            return False
        cur = cur / part
        if cur.is_symlink():
            return False
    return True


def _snapshot_untracked_report_files(
    root: Path,
    report_tokens: Sequence[str],
    *,
    detached: bool,
) -> dict[Path, tuple[int, int, int, int]]:
    """Prepare report targets before running an integration command to prevent stale untracked reuse.

    Inside a detached snapshot, unlinks pre-existing untracked report files that are not under
    symlinked cache mounts. For any remaining pre-existing untracked report files, records their
    `(st_mtime_ns, st_ctime_ns, st_size, st_ino)` fingerprint so post-run validation can reject
    unchanged stale artifacts. Tracked candidate-committed files are preserved read-only.
    """
    pre_untracked: dict[Path, tuple[int, int, int, int]] = {}
    for token in report_tokens:
        for file_path in _expand_snapshot_report_files(root, token):
            if _is_git_tracked_file(root, file_path):
                continue
            if detached and _is_strictly_inside_without_symlinks(file_path, root):
                with contextlib.suppress(OSError):
                    file_path.unlink()
                    continue
            with contextlib.suppress(OSError):
                st = file_path.stat()
                pre_untracked[file_path] = (
                    st.st_mtime_ns,
                    st.st_ctime_ns,
                    st.st_size,
                    st.st_ino,
                )
    return pre_untracked


def _verify_integration_report_freshness(
    root: Path,
    spec_command: str,
    report_tokens: Sequence[str],
    pre_untracked: Mapping[Path, tuple[int, int, int, int]],
    *,
    require_present: bool,
    source_root: Path | None = None,
    baseline_commit_ts: float | None = None,
) -> None:
    """Ensure declared integration reports are either tracked in HEAD or freshly created/updated."""
    for token in report_tokens:
        cleaned = token.strip("`")
        if not cleaned:
            continue
        post_files = _expand_snapshot_report_files(root, cleaned)
        if not post_files:
            if require_present:
                resolved = _resolve_report_path(
                    cleaned,
                    root,
                    source_root,
                    spec_command=spec_command,
                    baseline_commit_ts=baseline_commit_ts,
                )
                if resolved != cleaned:
                    continue
                raise PreconditionFailedError(
                    f"Integration report: {cleaned}",
                    f"command `{spec_command}` exited 0 without producing `{cleaned}` in snapshot root",
                    "",
                )
            continue
        has_fresh_or_tracked = False
        for file_path in post_files:
            if file_path not in pre_untracked:
                has_fresh_or_tracked = True
                break
            try:
                st = file_path.stat()
                cur_sig = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino)
            except OSError:
                continue
            if cur_sig != pre_untracked[file_path]:
                has_fresh_or_tracked = True
                break
        if not has_fresh_or_tracked:
            raise PreconditionFailedError(
                f"Integration report: {cleaned}",
                f"stale pre-existing untracked report `{cleaned}` was not created or updated by `{spec_command}`",
                "",
            )


_TIER_C2_RE = re.compile(r"#\s*tier:\s*C2\b", re.IGNORECASE)
_PRECHECK_ENV_KEY_RE = re.compile(
    r"(?:^|_)(?:DB|DATABASE|POSTGRES|REDIS|PORT|HOST|URL|DSN)(?:_|$)",
    re.IGNORECASE,
)
_PRECHECK_PLAINTEXT_KEYS: frozenset[str] = frozenset({"PORT", "HOST"})
_PRECHECK_PLAINTEXT_SUFFIXES: tuple[str, ...] = ("_PORT", "_HOST")


def _call_run_gate(
    label: str,
    command: list[str] | str,
    root: Path,
    timeout: int,
    *,
    shell: bool = False,
    active_proc_holder: list[subprocess.Popen[Any] | None] | None = None,
    env: Mapping[str, str] | None = None,
) -> tuple[int, str, str]:
    """Call run_gate while staying compatible with minimal test monkeypatches."""
    kwargs: dict[str, Any] = {}
    if shell:
        kwargs["shell"] = True
    params: Mapping[str, inspect.Parameter]
    try:
        params = inspect.signature(run_gate).parameters
        has_var_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
    except (TypeError, ValueError):
        params = {}
        has_var_kw = True
    if active_proc_holder is not None and (
        has_var_kw or "active_proc_holder" in params
    ):
        kwargs["active_proc_holder"] = active_proc_holder
    if env is not None and (has_var_kw or "env" in params):
        kwargs["env"] = env
    return run_gate(label, command, root, timeout, **kwargs)


def _call_collect_facts(
    root: Path,
    epic_dir: str,
    base: str,
    hld_text: str,
    timeout: int,
    *,
    active_proc_holder: list[subprocess.Popen[Any] | None] | None = None,
    source_root: Path | None = None,
) -> tuple[str, str]:
    """Call collect_facts while staying compatible with minimal test monkeypatches."""
    kwargs: dict[str, Any] = {}
    params: Mapping[str, inspect.Parameter]
    try:
        params = inspect.signature(collect_facts).parameters
        has_var_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
    except (TypeError, ValueError):
        params = {}
        has_var_kw = True
    if active_proc_holder is not None and (
        has_var_kw or "active_proc_holder" in params
    ):
        kwargs["active_proc_holder"] = active_proc_holder
    if source_root is not None and (has_var_kw or "source_root" in params):
        kwargs["source_root"] = source_root
    return collect_facts(root, epic_dir, base, hld_text, timeout, **kwargs)


def _build_effective_precheck_env(
    root: Path,
    command: str | None = None,
) -> dict[str, str]:
    """Build effective pre-check env layering run_task_checks.kit_env with caller os.environ."""
    caller_kit = (os.environ.get("D3NEXUS_KIT") or "").strip()
    kit_root = Path(__file__).resolve().parents[4]
    try:
        import run_task_checks as _rtc

        effective = dict(_rtc.kit_env(root, command))
    except Exception:
        effective = dict(os.environ)
        effective["D3NEXUS_KIT"] = str(kit_root)
        bin_dir = str(kit_root / "bin")
        cur_path = effective.get("PATH", "")
        effective["PATH"] = f"{bin_dir}{os.pathsep}{cur_path}" if cur_path else bin_dir
    if caller_kit:
        effective["D3NEXUS_KIT"] = caller_kit
    elif not (effective.get("D3NEXUS_KIT") or "").strip():
        effective["D3NEXUS_KIT"] = str(kit_root)
    bin_dir = str(kit_root / "bin")
    path_parts = [p for p in effective.get("PATH", "").split(os.pathsep) if p]
    if bin_dir not in path_parts:
        cur_path = effective.get("PATH", "")
        effective["PATH"] = f"{bin_dir}{os.pathsep}{cur_path}" if cur_path else bin_dir
    return effective


def _format_effective_precheck_env(env: Mapping[str, str]) -> str:
    """Format DB/port env vars for stderr disclosure, allowlisting only plain PORT/HOST values."""
    items: list[str] = []
    for key in sorted(env):
        val = env.get(key, "")
        if not val or not _PRECHECK_ENV_KEY_RE.search(key):
            continue
        upper = key.upper()
        is_allowlisted = upper in _PRECHECK_PLAINTEXT_KEYS or upper.endswith(
            _PRECHECK_PLAINTEXT_SUFFIXES
        )
        if is_allowlisted and "://" not in val and "@" not in val:
            items.append(f"{key}={val}")
        else:
            items.append(f"{key}=<set>")
    return ", ".join(items) if items else "(none)"


_SCRIPT_TARGET_EXTS: tuple[str, ...] = (
    ".py",
    ".js",
    ".cjs",
    ".mjs",
    ".ts",
    ".tsx",
    ".sh",
    ".zsh",
    ".bash",
    ".xml",
    ".json",
    ".go",
    ".rs",
    ".kt",
    ".kts",
    ".dart",
    ".swift",
)


def _normalize_target_token(token: str) -> str:
    cleaned = token.strip().strip("\"'").split("::", 1)[0]
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned.rstrip("/")


def _extract_command_targets(command: str) -> set[str]:
    """Extract normalized path/script targets from a shell command string."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    targets: set[str] = set()
    skip_next = False
    for tok in tokens:
        if skip_next:
            skip_next = False
            continue
        if tok in ("-c", "-m", "-e", "--eval"):
            skip_next = True
            continue
        if tok.startswith("-") or "=" in tok:
            continue
        if any(ch.isspace() for ch in tok) or tok in (
            "&&",
            "||",
            ";",
            "|",
            ">",
            ">>",
        ):
            continue
        norm = _normalize_target_token(tok)
        if not norm:
            continue
        if "/" in norm or norm.endswith(_SCRIPT_TARGET_EXTS):
            targets.add(norm)
    return targets


def _task_row_matches_specs(
    row: Any,
    spec_commands: set[str],
    spec_reports: set[str],
    spec_targets: set[str],
) -> bool:
    """True when a task Verification row overlaps an executed non-live HLD spec."""
    norm_cmd = " ".join(row.command.split())
    if norm_cmd in spec_commands:
        return True
    row_report = getattr(getattr(row, "expect", None), "results", None)
    if row_report and _normalize_target_token(row_report) in spec_reports:
        return True
    row_targets = _extract_command_targets(row.command)
    return any(
        r_tgt == s_tgt or r_tgt.startswith(s_tgt + "/")
        for r_tgt in row_targets
        for s_tgt in spec_targets
    )


def _collect_required_task_needs(
    root: Path,
    epic_dir: str,
    specs: Sequence[Any],
) -> list[str]:
    """Return deduplicated Needs vars for executed non-live specs and matching task rows.

    Skips `MEASURE`, `C2`, and `live`-exclusive variables plus unexecuted task rows whose
    command/target/report do not overlap any non-live HLD `Integration results:` spec.
    """
    non_live_specs = [s for s in specs if not getattr(s, "live", False)]
    if not non_live_specs:
        return []
    live_needs = {var for s in specs if getattr(s, "live", False) for var in s.needs}
    non_live_needs = {var for s in non_live_specs for var in s.needs}
    live_exclusive = live_needs - non_live_needs
    spec_commands = {" ".join(s.command.split()) for s in non_live_specs if s.command}
    spec_reports = {
        _normalize_target_token(tok)
        for s in non_live_specs
        if getattr(s, "report", "")
        for tok in s.report.split()
    }
    spec_targets: set[str] = set()
    for s in non_live_specs:
        spec_targets.update(_extract_command_targets(s.command))

    required: list[str] = []
    seen: set[str] = set()
    for var in (v for s in non_live_specs for v in s.needs):
        if var in live_exclusive or var in seen:
            continue
        seen.add(var)
        required.append(var)

    epic_folder = root / ".devtool" / "epic" / epic_dir
    task_files = iter_task_files(epic_folder)
    if not task_files:
        return required
    for task_path in task_files:
        try:
            task_text = task_path.read_text(encoding="utf-8")
            rows, _ = parse_verification(task_text)
        except (OSError, UnicodeError, ContractError):
            continue
        for row in rows:
            if (
                not row.needs
                or row.phase == "MEASURE"
                or _TIER_C2_RE.search(row.command)
            ):
                continue
            if not _task_row_matches_specs(
                row, spec_commands, spec_reports, spec_targets
            ):
                continue
            for var in row.needs:
                if var in live_exclusive or var in seen:
                    continue
                seen.add(var)
                required.append(var)
    return required


def collect_facts(
    root: Path,
    epic_dir: str,
    base: str,
    hld_text: str,
    timeout: int,
    *,
    active_proc_holder: list[subprocess.Popen[Any] | None] | None = None,
    source_root: Path | None = None,
) -> tuple[str, str]:
    audit = [
        sys.executable,
        str(SCRIPTS / "audit_epic.py"),
        "--epic-dir",
        epic_dir,
        "--base",
        base,
        "--critic-not-due",
    ]
    audit_code, audit_out, audit_err = _call_run_gate(
        "audit_epic.py",
        audit,
        root,
        timeout,
        active_proc_holder=active_proc_holder,
    )
    audit_output = _format_audit_output(audit_code, audit_out, audit_err)
    results: list[str] = []
    reports: list[tuple[str, str]] = []
    skipped_live_commands: list[str] = []

    specs = parse_integration_result_specs(hld_text)
    if specs:
        effective_env = _build_effective_precheck_env(root)
        print(
            f"info: [Pre-check env] effective: {_format_effective_precheck_env(effective_env)}",
            file=sys.stderr,
        )
        required_task_needs = _collect_required_task_needs(root, epic_dir, specs)
        missing_task_needs = [
            v for v in required_task_needs if not effective_env.get(v)
        ]
        if missing_task_needs:
            raise PreconditionFailedError(
                "Task Verification Needs",
                f"missing required task Needs env variable(s): {', '.join(missing_task_needs)}",
            )
    roots_match = re.search(r"^Integration test roots:\s*(.+)$", hld_text, re.MULTILINE)
    is_detached_snapshot = (
        source_root is not None and source_root.resolve() != root.resolve()
    )
    cached_baseline_ts: list[float | None] = []

    def _get_baseline_commit_ts() -> float | None:
        if not cached_baseline_ts:
            cached_baseline_ts.append(_report_freshness_baseline_ts(root))
        return cached_baseline_ts[0]

    for spec in specs:
        spec_env = _build_effective_precheck_env(root, spec.command)
        if spec.needs:
            missing = [v for v in spec.needs if not spec_env.get(v)]
            if missing:
                if spec.live:
                    results.append(
                        f"$ {spec.command}\nSKIPPED (missing env: {', '.join(missing)})\n"
                    )
                    skipped_live_commands.append(spec.command)
                    continue
                raise PreconditionFailedError(
                    f"Integration: {spec.command}",
                    f"missing required Needs env variable(s): {', '.join(missing)}",
                    "",
                )
        spec_report_tokens = spec.report.split() if spec.report else []
        pre_untracked = (
            _snapshot_untracked_report_files(
                root, spec_report_tokens, detached=is_detached_snapshot
            )
            if spec_report_tokens
            else {}
        )
        cmd_code, cmd_out, cmd_err = _call_run_gate(
            f"Integration: {spec.command}",
            spec.command,
            root,
            timeout,
            shell=True,
            active_proc_holder=active_proc_holder,
            env=spec_env,
        )
        if spec_report_tokens:
            _verify_integration_report_freshness(
                root,
                spec.command,
                spec_report_tokens,
                pre_untracked,
                require_present=is_detached_snapshot and roots_match is None,
                source_root=source_root,
                baseline_commit_ts=(
                    _get_baseline_commit_ts()
                    if is_detached_snapshot and roots_match is None
                    else None
                ),
            )
        results.append(fact(spec.command, cmd_code, cmd_out, cmd_err))
        if spec.report:
            reports.extend((tok, spec.command) for tok in spec_report_tokens)

    roots = roots_match
    if roots:
        roots_list = [r.strip("`") for r in roots.group(1).strip().split()]
        scenarios_file = resolve_epic_doc(
            root / ".devtool" / "epic" / epic_dir, "bdd_scenarios"
        ) or (root / ".devtool" / "epic" / epic_dir / "bdd_scenarios.md")

        if skipped_live_commands:
            # 1. Static check across 100% of scenarios without --results
            check_static = [
                sys.executable,
                str(SCRIPTS / "check_bdd_traceability.py"),
                "tests",
                "--scenarios",
                str(scenarios_file),
                "--roots",
                *roots_list,
            ]
            chk_code, chk_out, chk_err = _call_run_gate(
                "check_bdd_traceability.py tests (static)",
                check_static,
                root,
                timeout,
                active_proc_holder=active_proc_holder,
            )
            results.append(
                fact(shlex.join(check_static[1:]), chk_code, chk_out, chk_err)
            )

            # 2. Results check across executed reports
            baseline_ts = _get_baseline_commit_ts() if is_detached_snapshot else None
            results_paths = [
                _resolve_report_path(
                    r,
                    root,
                    source_root,
                    spec_command=cmd,
                    baseline_commit_ts=baseline_ts,
                )
                for r, cmd in reports
            ]
            if results_paths:
                all_ids: list[str] = []
                if scenarios_file.is_file():
                    try:
                        all_ids, _ = load_scenarios(scenarios_file)
                    except Exception:
                        all_ids = []

                skipped_test_files, skipped_cargo_stems = _extract_skipped_live_targets(
                    skipped_live_commands
                )

                root_dirs: list[Path] = []
                files_in_roots: list[Path] = []
                for r in roots_list:
                    r_path = root / r
                    if r_path.is_dir():
                        root_dirs.append(r_path)
                        for p in r_path.rglob("*"):
                            if p.is_file() and any(
                                p.name.endswith(ext)
                                for ext in _INTEGRATION_TEST_EXTENSIONS
                            ):
                                files_in_roots.append(p)
                    elif r_path.is_file() and any(
                        r_path.name.endswith(ext)
                        for ext in _INTEGRATION_TEST_EXTENSIONS
                    ):
                        files_in_roots.append(r_path)

                non_skipped_ids: list[str] = []
                for identifier in all_ids:
                    pattern = reference_pattern(identifier)
                    mentioning_files: list[Path] = []
                    for f in files_in_roots:
                        try:
                            content = f.read_text(encoding="utf-8", errors="ignore")
                            if pattern.search(content):
                                mentioning_files.append(f)
                        except OSError:
                            pass

                    if mentioning_files and all(
                        _is_skipped_integration_test_file(
                            f,
                            root,
                            root_dirs,
                            skipped_test_files,
                            skipped_cargo_stems,
                        )
                        for f in mentioning_files
                    ):
                        continue
                    non_skipped_ids.append(identifier)

                if non_skipped_ids:
                    check_results = [
                        sys.executable,
                        str(SCRIPTS / "check_bdd_traceability.py"),
                        "tests",
                        "--scenarios",
                        str(scenarios_file),
                        "--roots",
                        *roots_list,
                        "--ids",
                        *non_skipped_ids,
                        "--results",
                        *results_paths,
                    ]
                    res_code, res_out, res_err = _call_run_gate(
                        "check_bdd_traceability.py tests (results)",
                        check_results,
                        root,
                        timeout,
                        active_proc_holder=active_proc_holder,
                    )
                    results.append(
                        fact(shlex.join(check_results[1:]), res_code, res_out, res_err)
                    )
        elif reports:
            baseline_ts = _get_baseline_commit_ts() if is_detached_snapshot else None
            results_paths = [
                _resolve_report_path(
                    r,
                    root,
                    source_root,
                    spec_command=cmd,
                    baseline_commit_ts=baseline_ts,
                )
                for r, cmd in reports
            ]
            check = [
                sys.executable,
                str(SCRIPTS / "check_bdd_traceability.py"),
                "tests",
                "--scenarios",
                str(scenarios_file),
                "--roots",
                *roots_list,
                "--results",
                *results_paths,
            ]
            chk_code, chk_out, chk_err = _call_run_gate(
                "check_bdd_traceability.py",
                check,
                root,
                timeout,
                active_proc_holder=active_proc_holder,
            )
            results.append(fact(shlex.join(check[1:]), chk_code, chk_out, chk_err))

    py_quality_path = root / ".agents" / "quality" / "python-quality.json"
    if py_quality_path.is_file():
        try:
            q_cfg = json.loads(py_quality_path.read_text(encoding="utf-8"))
            caps = q_cfg.get("capabilities", {}) if isinstance(q_cfg, dict) else {}
            for cap_name in ("anti_stub", "importlinter_coverage", "self_probe"):
                cap = caps.get(cap_name)
                if (
                    isinstance(cap, dict)
                    and isinstance(cap.get("command"), str)
                    and cap["command"].strip()
                ):
                    c_cmd = cap["command"].strip()
                    c_code, c_out, c_err = _call_run_gate(
                        f"Quality pre-check ({cap_name})",
                        c_cmd,
                        root,
                        timeout,
                        shell=True,
                        active_proc_holder=active_proc_holder,
                    )
                    audit_output += "\n" + fact(c_cmd, c_code, c_out, c_err)
        except (json.JSONDecodeError, OSError):
            pass

    return audit_output, "\n".join(results) or "No Integration results declared.\n"


def artefact_lines(root: Path, epic_dir: str) -> str:
    folder = root / ".devtool" / "epic" / epic_dir
    names = sorted(p.name for p in folder.glob("*.md") if not p.name.endswith(".vi.md"))
    hld_doc = resolve_epic_doc(folder, epic_dir)
    bdd_doc = resolve_epic_doc(folder, "bdd_scenarios")
    resolved_specs = [p.name for p in resolve_design_specs(folder)]
    excluded = set(resolved_specs) | {
        p.name for p in (hld_doc, bdd_doc) if p is not None
    }
    other_spec = [
        n
        for n in names
        if n not in excluded
        and not n.startswith(
            (
                "task_",
                "bdd_",
                epic_dir,
                "review_results",
                "principal_review",
                "fix_plan_round",
            )
        )
    ]
    core_docs = [
        hld_doc.name if hld_doc is not None else f"{epic_dir}.md",
        bdd_doc.name if bdd_doc is not None else "bdd_scenarios.md",
    ]
    paths = (
        resolved_specs
        + other_spec
        + core_docs
        + [
            n
            for n in names
            if is_task_markdown(n) and (hld_doc is None or n != hld_doc.name)
        ]
        + ["evidence/"]
    )
    return "\n".join(f"- `.devtool/epic/{epic_dir}/{p}`" for p in paths)


def _extract_diff_hunk_headers(filtered_diff: str) -> list[str]:
    prefixes = (
        "diff --git ",
        "new file mode ",
        "deleted file mode ",
        "rename from ",
        "rename to ",
        "--- ",
        "+++ ",
        "@@ ",
    )
    return [line for line in filtered_diff.splitlines() if line.startswith(prefixes)]


_AGY_PLAN_MODE_STATIC_NOTE = (
    "In plan-only / no-shell sandboxes (`agy --sandbox --mode plan`), "
    "perform equivalent read-only static file reads and AST/control-flow trace checks "
    "instead of running shell commands."
)


def _render_diff_payload(
    full_stat: str,
    filtered_diff: str,
    inspect_spec: str,
    empty_stat_label: str,
    max_lines: int = MAX_DIFF_LINES,
    max_bytes: int = MAX_DIFF_BYTES,
    *,
    provider: str | None = None,
) -> str:
    stat_fence = fence_for(full_stat)
    stat_block = (
        f"Full file change summary (`git diff --stat`, including locks/codegen):\n\n"
        f"{stat_fence}text\n{full_stat or empty_stat_label}\n{stat_fence}\n\n"
    )
    if not filtered_diff:
        if provider == "agy":
            return (
                stat_block
                + f"No non-excluded source code changes to inline. {_AGY_PLAN_MODE_STATIC_NOTE}"
            )
        return stat_block + "No non-excluded source code changes to inline."

    line_count = len(filtered_diff.splitlines())
    byte_size = len(filtered_diff.encode("utf-8"))
    if line_count <= max_lines and byte_size <= max_bytes:
        diff_fence = fence_for(filtered_diff)
        inline_guidance = (
            _AGY_PLAN_MODE_STATIC_NOTE
            if provider == "agy"
            else "Do NOT run `git diff` again unless you need to inspect an excluded file"
        )
        return (
            stat_block
            + f"The complete source diff ({line_count} lines, {byte_size // 1024} KB, lock, generated, and noisy metadata/asset files excluded) "
            f"is inlined below. {inline_guidance}:\n\n"
            f"{diff_fence}diff\n{filtered_diff}\n{diff_fence}"
        )

    if provider == "agy":
        note = (
            f"The source diff is large ({line_count} lines, {byte_size // 1024} KB > inline budget). "
            f"Showing `--stat` and file/`@@` hunk headers. {_AGY_PLAN_MODE_STATIC_NOTE}"
        )
    else:
        note = (
            f"The source diff is large ({line_count} lines, {byte_size // 1024} KB > inline budget). "
            f"Showing `--stat` and file/`@@` hunk headers; inspect specific target files via `git diff {inspect_spec} -- <path>` as needed."
        )
    headers = _extract_diff_hunk_headers(filtered_diff)
    if not headers:
        return stat_block + note

    hunk_fence = fence_for("\n".join(headers))
    prefix = f"{stat_block}{note}\n\n{hunk_fence}diff\n"
    suffix = f"\n{hunk_fence}"
    if len((prefix + suffix).encode("utf-8")) > max_bytes and full_stat:
        stat_lines = full_stat.splitlines()
        while len(stat_lines) > 1:
            stat_lines = stat_lines[:-1]
            candidate_stat = "\n".join([*stat_lines, "... (stat truncated)"])
            stat_block = (
                f"Full file change summary (`git diff --stat`, including locks/codegen):\n\n"
                f"{stat_fence}text\n{candidate_stat}\n{stat_fence}\n\n"
            )
            prefix = f"{stat_block}{note}\n\n{hunk_fence}diff\n"
            if len((prefix + suffix).encode("utf-8")) <= max_bytes:
                break

    budget = max(0, max_bytes - len((prefix + suffix).encode("utf-8")))
    kept: list[str] = []
    used = 0
    trunc_marker = "# ... (hunk headers truncated to budget)"
    marker_bytes = len((trunc_marker + "\n").encode("utf-8"))
    for line in headers:
        line_bytes = len((line + "\n").encode("utf-8"))
        if used + line_bytes > budget:
            while kept and (budget - used) < marker_bytes:
                popped = kept.pop()
                used -= len((popped + "\n").encode("utf-8"))
            if (budget - used) >= marker_bytes and kept:
                kept.append(trunc_marker)
            break
        kept.append(line)
        used += line_bytes
    if not kept:
        return (
            (stat_block + note)[:max_bytes]
            if len((stat_block + note).encode("utf-8")) > max_bytes
            else (stat_block + note)
        )
    return prefix + "\n".join(kept) + suffix


def build_diff_section(
    root: Path,
    base: str,
    sha: str,
    max_lines: int = MAX_DIFF_LINES,
    max_bytes: int = MAX_DIFF_BYTES,
    *,
    provider: str | None = None,
) -> str:
    """Hybrid inlining: always show full --stat; inline filtered diff if within size budget."""
    full_stat = (
        git_run(
            root,
            "diff",
            "--stat",
            f"{base}...{sha}",
            "--",
            ".",
            ":(exclude).devtool/**",
            ":(exclude)*.vi.md",
        )
        .decode("utf-8", "replace")
        .strip()
    )
    filtered_diff = (
        git_run(root, "diff", "-U5", f"{base}...{sha}", "--", ".", *EXCLUDES)
        .decode("utf-8", "replace")
        .strip()
    )
    return _render_diff_payload(
        full_stat,
        filtered_diff,
        f"{base}...{sha}",
        "(no changes outside .devtool/)",
        max_lines=max_lines,
        max_bytes=max_bytes,
        provider=provider,
    )


def diff_range(
    root: Path,
    base: str,
    commits: str | None = None,
    *,
    provider: str | None = None,
) -> tuple[str, str]:
    """Extract commit log and diff section for an arbitrary base and commit range."""
    commit_spec = commits if commits else f"{base}...HEAD"
    log = (
        git_run(root, "log", "--oneline", commit_spec)
        .decode("utf-8", "replace")
        .strip()
    )
    full_stat = (
        git_run(root, "diff", "--stat", commit_spec, "--", ".", ":(exclude)*.vi.md")
        .decode("utf-8", "replace")
        .strip()
    )
    filtered_diff = (
        git_run(root, "diff", "-U5", commit_spec, "--", ".", *EXCLUDES)
        .decode("utf-8", "replace")
        .strip()
    )
    diff_section = _render_diff_payload(
        full_stat,
        filtered_diff,
        commit_spec,
        "(no changes)",
        provider=provider,
    )
    return log, diff_section


def effective_model(cli: str, model: str | None) -> str:
    if model:
        return model
    return str(DEFAULT_REVIEW_CONFIG["providers"].get(cli, {}).get("model", "default"))


def effective_thinking_level(cli: str, thinking_level: str | None) -> str:
    if thinking_level and thinking_level in THINKING_LEVELS:
        return thinking_level
    return str(
        DEFAULT_REVIEW_CONFIG["providers"].get(cli, {}).get("thinking_level", "high")
    )


def resolve_cli_binary(cli: str) -> str | None:
    if cli == "kiro":
        return shutil.which("kiro-cli") or shutil.which("kiro")
    return shutil.which(cli)


_AGY_EFFORT_SUFFIX_RE = re.compile(
    r"-(?:light|low|medium|high|xhigh|extra-high)$",
    re.IGNORECASE,
)


def _agy_effort_args(model_name: str, thinking_level: str | None) -> list[str]:
    effort = (thinking_level or "").strip()
    if not effort or effort.lower() == "none":
        return []
    if _AGY_EFFORT_SUFFIX_RE.search(model_name):
        return []
    if effort.lower() == "extra-high":
        effort = "xhigh"
    return ["--effort", effort]


def _has_settings_arg(extra_args: Sequence[str]) -> bool:
    return any(
        arg == "--settings" or arg.startswith("--settings=") for arg in extra_args
    )


def _agy_settings_args(extra_args: Sequence[str] = ()) -> list[str]:
    if _has_settings_arg(extra_args):
        return []
    return [
        "--settings",
        str(_load_persona_config_module().AGY_READ_ONLY_PLAN_SETTINGS_JSON),
    ]


def cli_command(
    cli: str,
    model: str | None,
    thinking_level: str | None = None,
    *,
    include_agy_settings: bool = True,
) -> list[str]:
    extra = ["--model", model] if model else []
    if cli == "claude":
        claude_model = model
        if claude_model:
            low = claude_model.lower()
            if "opus" in low:
                claude_model = "opus"
            elif "sonnet" in low:
                claude_model = "sonnet"
            elif "haiku" in low:
                claude_model = "haiku"
        extra = ["--model", claude_model] if claude_model else []
        cmd = ["claude", "-p", "--dangerously-skip-permissions"]
        if thinking_level and thinking_level != "none":
            effort_map = {
                "light": "low",
                "low": "low",
                "medium": "medium",
                "high": "high",
                "xhigh": "xhigh",
                "extra-high": "xhigh",
            }
            effort = effort_map.get(thinking_level.lower(), "high")
            cmd.extend(["--effort", effort])
        cmd.extend(extra)
        return cmd
    if cli == "kiro":
        binary = (
            "kiro-cli"
            if shutil.which("kiro-cli") or not shutil.which("kiro")
            else "kiro"
        )
        cmd = [
            binary,
            "chat",
            "--no-interactive",
            "--trust-all-tools",
            "--wrap",
            "never",
        ]
        if thinking_level and thinking_level != "none":
            effort_map = {
                "light": "low",
                "low": "low",
                "medium": "medium",
                "high": "high",
                "xhigh": "xhigh",
                "extra-high": "xhigh",
            }
            effort = effort_map.get(thinking_level.lower(), "high")
            cmd.extend(["--effort", effort])
        cmd.extend(extra)
        return cmd
    if cli == "agy":
        model_name = effective_model(cli, model)
        return [
            "agy",
            "--sandbox",
            "--mode",
            "plan",
            "--model",
            model_name,
            *_agy_effort_args(model_name, thinking_level),
            *(_agy_settings_args() if include_agy_settings else []),
        ]
    # codex
    cmd = ["codex", "exec", "--sandbox", "read-only"]
    if thinking_level:
        effort_map = {
            "light": "low",
            "low": "low",
            "medium": "medium",
            "high": "high",
            "xhigh": "extra-high",
            "extra-high": "extra-high",
            "none": "none",
        }
        effort = effort_map.get(thinking_level.lower(), thinking_level)
        cmd.extend(["-c", f"model_reasoning_effort={effort}"])
    cmd.extend([*extra, "-"])
    return cmd


def format_findings_summary(
    findings: list[tuple[str, str, str]] | list[list[str]],
) -> str:
    crits = sum(1 for f in findings if (f[0] if len(f) == 3 else f[1]) == "Critical")
    importants = sum(
        1 for f in findings if (f[0] if len(f) == 3 else f[1]) == "Important"
    )
    minors = sum(1 for f in findings if (f[0] if len(f) == 3 else f[1]) == "Minor")
    parts = []
    if crits > 0:
        parts.append(f"{crits} Critical")
    if importants > 0:
        parts.append(f"{importants} Important")
    if not parts and minors > 0:
        parts.append(f"{minors} Minor")
    if not parts:
        return "0 findings"
    total = crits + importants + minors
    return ", ".join(parts) + (" finding" if total == 1 else " findings")


def format_triage_header(
    title: str,
    sha: str,
    cli: str,
    model: str,
    thinking_level: str,
    verdict: str,
    findings: list[tuple[str, str, str]] | list[list[str]],
    *,
    profile: str | None = None,
) -> list[str]:
    cli_display = {
        "claude": "Claude",
        "codex": "Codex",
        "agy": "agy",
        "kiro": "Kiro",
        "ollama": "Ollama",
    }.get(cli, cli.capitalize())
    thinking_display = (
        thinking_level.replace("-", " ").title() if thinking_level else "High"
    )
    summary = format_findings_summary(findings)
    verdict_display = verdict.upper() if verdict else "NONE"
    header = [
        title,
        "",
        f"• Candidate SHA: {sha}",
        f"• Reviewer: {cli_display} ( {model} )",
    ]
    if profile:
        header.append(f"• Profile: {profile}")
    header.extend(
        [
            f"• Thinking Level: {thinking_display}",
            f"• Verdict: {verdict_display} ({summary})",
        ]
    )
    return header


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\r", "").replace("\n", " ").strip()


def fence_for(text: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    return "`" * max(3, longest + 1)


def _advance_fence(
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


def _strip_fenced_code_blocks(text: str) -> str:
    """Return text with all CommonMark fenced code block lines removed."""
    out: list[str] = []
    fence: tuple[str, int] | None = None
    for line in text.splitlines():
        fence, inside = _advance_fence(line, fence)
        if not inside:
            out.append(line)
    return "\n".join(out)


def rounds_in(text: str) -> list[tuple[int, list[str]]]:
    """Split review_results.md into (number, lines) rounds, ignoring headings inside fenced raw output."""
    rounds: list[tuple[int, list[str]]] = []
    fence: tuple[str, int] | None = None
    in_active_round = False
    for line in text.splitlines():
        fence, inside_fence = _advance_fence(line, fence)
        if not inside_fence:
            stripped = line.strip()
            if heading := _ACTIVE_ROUND_HEADING_RE.match(stripped):
                rounds.append((int(heading.group(1)), []))
                in_active_round = True
                continue
            if _LEVEL2_HEADING_RE.match(stripped):
                in_active_round = False
                continue
        if in_active_round and rounds:
            rounds[-1][1].append(line)
    return rounds


def archive_superseded_rounds(review_file: Path) -> int:
    """Archive active `## Round <M>` sections into top-of-file `## Superseded Rounds` atomically.

    Computes `K = max(existing_revs, default=0) + 1` after stripping fenced code blocks.
    Returns the number of archived rounds (0 when file is absent or has zero active rounds).
    """
    if not review_file.exists():
        return 0
    text = review_file.read_text(encoding="utf-8")
    if not rounds_in(text):
        return 0

    unfenced = _strip_fenced_code_blocks(text)
    existing_revs = [
        int(m.group(1)) for m in _SUPERSEDED_REV_HEADING_RE.finditer(unfenced)
    ]
    next_rev = max(existing_revs, default=0) + 1
    archived_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    preamble_lines: list[str] = []
    superseded_body_lines: list[str] = []
    other_lines: list[str] = []  # other sections, with their line ends
    extracted_rounds: list[tuple[int, list[str]]] = []
    section = "preamble"
    fence: tuple[str, int] | None = None

    for raw_line in text.splitlines(keepends=True):
        line = raw_line.splitlines()[0]
        fence, inside_fence = _advance_fence(line, fence)
        if not inside_fence:
            stripped = line.strip()
            if heading := _ACTIVE_ROUND_HEADING_RE.match(stripped):
                extracted_rounds.append((int(heading.group(1)), []))
                section = "round"
                continue
            if _SYSTEM_LEVEL2_HEADING_RE.match(stripped):
                section = "superseded"
                continue
            if section != "preamble" and _LEVEL2_HEADING_RE.match(stripped):
                section = "other"
        if section == "preamble":
            preamble_lines.append(line)
        elif section == "superseded":
            superseded_body_lines.append(line)
        elif section == "other":
            other_lines.append(raw_line)
        else:
            extracted_rounds[-1][1].append(line)

    if not extracted_rounds:
        return 0

    while preamble_lines and not preamble_lines[-1].strip():
        preamble_lines.pop()
    while superseded_body_lines and not superseded_body_lines[0].strip():
        superseded_body_lines.pop(0)
    while superseded_body_lines and not superseded_body_lines[-1].strip():
        superseded_body_lines.pop()

    archived_blocks: list[str] = []
    for round_num, round_lines in extracted_rounds:
        trimmed = list(round_lines)
        while trimmed and not trimmed[0].strip():
            trimmed.pop(0)
        while trimmed and not trimmed[-1].strip():
            trimmed.pop()
        entry_lines = [
            f"### Revision {next_rev} — Round {round_num}",
            "",
            f"- **Archived-At**: {archived_at} (superseded by --new-revision)",
            *trimmed,
        ]
        archived_blocks.append("\n".join(entry_lines))

    sections: list[str] = []
    if preamble_lines:
        sections.append("\n".join(preamble_lines))
    superseded_parts: list[str] = ["## Superseded Rounds"]
    if superseded_body_lines:
        superseded_parts.append("\n".join(superseded_body_lines))
    superseded_parts.extend(archived_blocks)
    sections.append("\n\n".join(superseded_parts))
    if other_lines:
        sections.append("".join(other_lines).rstrip("\r\n"))
    new_text = "\n\n".join(sections) + "\n"

    fd, tmp_name = tempfile.mkstemp(
        dir=str(review_file.parent),
        prefix=f".{review_file.name}.",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(new_text)
            fh.flush()
        os.replace(tmp_path, review_file)
    except Exception:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise
    return len(extracted_rounds)


def split_row(line: str) -> list[str]:
    return [
        c.strip().replace("\\|", "|")
        for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]
    ]


def metadata(lines: list[str]) -> list[str]:
    """A round's own lines: its fields and findings table, never its raw output."""
    return lines[: lines.index("Raw output:")] if "Raw output:" in lines else lines


def table_findings(lines: list[str]) -> list[tuple[str, list[str]]]:
    """(line, cells) for every findings row, `| <number> |` onwards, well formed or not."""
    return [
        (line, split_row(line)) for line in metadata(lines) if FINDING_ROW.match(line)
    ]


_TABLE_SEPARATOR_RE = re.compile(r"^\s*\|(?:\s*:?-{2,}:?\s*\|)+\s*$")


def _finding_dedup_key(item: tuple[str, str, str]) -> tuple[str, str, str]:
    sev, loc, prob = item
    norm_sev = sev.strip().lower()
    norm_loc = re.sub(r"\s+", " ", loc.strip().strip("`")).lower()
    norm_prob = re.sub(r"\s+", " ", prob.strip()).lower()
    return (norm_sev, norm_loc, norm_prob)


def _deduplicate_findings(
    items: Sequence[tuple[str, str, str]],
) -> list[tuple[str, str, str]]:
    seen: set[tuple[str, str, str]] = set()
    unique: list[tuple[str, str, str]] = []
    for item in items:
        key = _finding_dedup_key(item)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def _parse_markdown_table_findings(
    out: str,
) -> tuple[list[tuple[str, str, str]], set[int]]:
    """Parse header-keyed Markdown finding tables (e.g. 5-col or 6-col with Tag / Proposed action)."""
    lines = out.splitlines()
    parsed: list[tuple[str, str, str]] = []
    consumed_lines: set[int] = set()
    fence = ""
    fence_lang = ""
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        if f_match := FENCE.match(line):
            marker = f_match.group(1)
            if fence:
                if line.rstrip() == fence:
                    fence = ""
                    fence_lang = ""
                idx += 1
                continue
            fence = marker
            fence_lang = line[len(marker) :].strip().lower()
            idx += 1
            continue
        if fence and fence_lang not in ("", "markdown", "md"):
            idx += 1
            continue

        stripped = line.strip()
        if (
            stripped.startswith("|")
            and stripped.endswith("|")
            and idx + 1 < len(lines)
            and _TABLE_SEPARATOR_RE.match(lines[idx + 1])
        ):
            headers = [
                re.sub(r"[*`]+", "", c).strip().lower() for c in split_row(stripped)
            ]
            sev_idx = next((i for i, h in enumerate(headers) if h == "severity"), None)
            loc_idx = next(
                (
                    i
                    for i, h in enumerate(headers)
                    if h in ("location", "file", "artefact", "artifact", "path")
                ),
                None,
            )
            prob_idx = next(
                (
                    i
                    for i, h in enumerate(headers)
                    if h in ("problem", "finding", "issue", "description")
                ),
                None,
            )
            prop_idx = next(
                (
                    i
                    for i, h in enumerate(headers)
                    if h in ("proposed action", "proposed", "fix", "suggestion")
                ),
                None,
            )
            if sev_idx is not None and loc_idx is not None and prob_idx is not None:
                consumed_lines.update({idx, idx + 1})
                idx += 2
                while idx < len(lines):
                    rline = lines[idx].strip()
                    if not (rline.startswith("|") and rline.endswith("|")):
                        break
                    consumed_lines.add(idx)
                    cells = split_row(rline)
                    if max(sev_idx, loc_idx, prob_idx) < len(cells):
                        raw_sev = re.sub(r"[*\[\]`]+", "", cells[sev_idx]).strip()
                        if raw_sev.lower() in ("critical", "important", "minor"):
                            sev = raw_sev.capitalize()
                            loc = cells[loc_idx].strip().strip("`") or "unparsed"
                            prob = cells[prob_idx].strip()
                            if prop_idx is not None and prop_idx < len(cells):
                                prop_val = cells[prop_idx].strip()
                                if (
                                    prop_val
                                    and prop_val
                                    not in ("?", "-", "—", "N/A", "n/a", "none", "None")
                                    and "proposed:" not in prob.lower()
                                ):
                                    prob = f"{prob.rstrip('.')}. Proposed: {prop_val}"
                            if prob:
                                parsed.append((sev, loc, prob))
                    idx += 1
                continue
        idx += 1
    return parsed, consumed_lines


def parse_findings(out: str, verdict: str | None = None) -> list[tuple[str, str, str]]:
    """Each finding line/table row as deduplicated (severity, location, problem)."""
    table_items, consumed = _parse_markdown_table_findings(out)
    findings: list[tuple[str, str, str]] = list(table_items)
    fence: tuple[str, int] | None = None
    for idx, line in enumerate(out.splitlines()):
        fence, in_fence = _advance_fence(line, fence)
        if idx in consumed:
            continue
        if match := FINDING.match(line):
            sev, loc, problem = match.groups()
            findings.append((sev.capitalize(), loc, problem))
        elif not in_fence and (umatch := FINDING_UNBRACKETED.match(line)):
            sev, loc, problem = umatch.groups()
            findings.append((sev.capitalize(), loc.strip(), problem.strip()))
        elif blocking := UNPARSED_BLOCKING.search(line):
            if verdict == "PASS" and not findings:
                continue
            findings.append((blocking.group(1).capitalize(), "unparsed", line.strip()))
    return _deduplicate_findings(findings)


def _iter_unmasked_lines(text: str) -> list[str]:
    """Return lines outside fenced backtick code blocks."""
    result: list[str] = []
    fence = ""
    for line in text.splitlines():
        stripped_left = line.lstrip()
        f_match = FENCE.match(stripped_left)
        if fence:
            if (
                f_match
                and len(f_match.group(1)) >= len(fence)
                and stripped_left.strip() == f_match.group(1)
            ):
                fence = ""
            continue
        if f_match:
            fence = f_match.group(1)
            continue
        result.append(line)
    return result


def _is_template_placeholder(value: str) -> bool:
    low = value.strip().lower()
    return (
        (low.startswith("<") and low.endswith(">"))
        or "<one concise sentence" in low
        or "<highest-risk" in low
        or "<second risk" in low
        or "<third risk" in low
    )


def _normalize_position_token(raw_rhs: str) -> str | None:
    """Strip markdown wrappers, trailing punctuation/parentheticals, and trailing clauses; map to approve/concerns/oppose."""
    token = raw_rhs.strip()
    while True:
        prev = token
        token = token.strip().strip("*`'\"").strip()
        token = _TRAILING_PUNCT_RE.sub("", token).strip()
        token = _TRAILING_PAREN_RE.sub("", token).strip()
        if token == prev:
            token = _TRAILING_POSITION_CLAUSE_RE.sub("", token).strip()
        if token == prev:
            break
    collapsed = re.sub(r"\s+", " ", token).strip().lower()
    return _MERGED_POSITION_MAP.get(collapsed)


def _extract_top_risks(lines: Sequence[str]) -> list[str]:
    """Extract the last non-template Top-3-Risks list (up to 3 items) from unmasked lines."""
    last_risks: list[str] = []
    idx = 0
    total = len(lines)
    while idx < total:
        top_m = TOP_RISKS_RE.match(lines[idx])
        if not top_m:
            idx += 1
            continue
        block_items: list[str] = []
        inline = top_m.group(1).strip()
        if inline and not _is_template_placeholder(inline):
            cleaned_inline = re.sub(r"\s+", " ", inline.strip("*`'\"")).strip()
            if cleaned_inline:
                block_items.append(
                    "none" if cleaned_inline.lower() == "none" else cleaned_inline
                )
        j = idx + 1
        while j < total and len(block_items) < 3:
            ln = lines[j]
            if not ln.strip():
                if block_items:
                    break
                j += 1
                continue
            if (
                VERDICT.match(ln)
                or POSITION_RE.match(ln)
                or STRONGEST_OBJECTION_RE.match(ln)
                or TOP_RISKS_RE.match(ln)
                or FINDING.match(ln)
                or UNPARSED_BLOCKING.match(ln)
                or ln.lstrip().startswith(("#", "|"))
            ):
                break
            item_m = _TOP_RISK_ITEM_RE.match(ln)
            if not item_m:
                break
            item_text = re.sub(r"\s+", " ", item_m.group(1).strip())
            if item_text and not _is_template_placeholder(item_text):
                block_items.append("none" if item_text.lower() == "none" else item_text)
            j += 1
        if block_items:
            last_risks = block_items[:3]
        idx = j
    return last_risks


def parse_merged_verdict(
    out: str,
    verdict: str | None,
    findings: Sequence[tuple[str, str, str]],
) -> tuple[dict[str, Any] | None, str]:
    """Parse Position, Strongest-Objection, and Top-3-Risks outside fenced blocks."""
    unmasked = _iter_unmasked_lines(out)
    explicit_positions: list[str] = []
    explicit_objections: list[str] = []
    for line in unmasked:
        if pos_m := POSITION_RE.match(line):
            raw_pos = pos_m.group(1).strip()
            if "|" not in raw_pos:
                explicit_positions.append(raw_pos)
        elif obj_m := STRONGEST_OBJECTION_RE.match(line):
            raw_obj = obj_m.group(1).strip()
            if raw_obj and not _is_template_placeholder(raw_obj):
                explicit_objections.append(raw_obj)

    if explicit_positions:
        raw_token = explicit_positions[-1]
        norm_pos = _normalize_position_token(raw_token)
        if norm_pos is None:
            return (
                None,
                f"invalid Position '{raw_token}'; expected approve, concerns, or oppose",
            )
        position = norm_pos
    elif verdict is None:
        return None, "missing Verdict"
    else:
        position = "concerns" if (findings or verdict != "PASS") else "approve"

    upgraded_from_approve = False
    if position == "approve" and any(sev in BLOCKING for sev, _, _ in findings):
        position = "concerns"
        upgraded_from_approve = True

    sev_order = {"Critical": 0, "Important": 1, "Minor": 2}
    ordered_findings = sorted(findings, key=lambda item: sev_order.get(item[0], 3))

    if explicit_objections:
        raw_last_obj = re.sub(r"\s+", " ", explicit_objections[-1]).strip()
        cleaned_obj = raw_last_obj.strip("*`").strip()
        if (
            upgraded_from_approve
            and cleaned_obj.lower() in ("", "none", "n/a", "-", "—")
            and ordered_findings
        ):
            _sev, loc, prob = ordered_findings[0]
            strongest_objection = re.sub(r"\s+", " ", f"{loc} — {prob}").strip()
        elif position == "approve" and cleaned_obj.lower() in (
            "",
            "none",
            "n/a",
            "-",
            "—",
        ):
            strongest_objection = "none"
        else:
            strongest_objection = cleaned_obj or "none"
    elif position == "approve":
        strongest_objection = "none"
    elif ordered_findings:
        _sev, loc, prob = ordered_findings[0]
        strongest_objection = re.sub(r"\s+", " ", f"{loc} — {prob}").strip()
    else:
        strongest_objection = "none"

    extracted_risks = _extract_top_risks(unmasked)
    if extracted_risks:
        top_risks = extracted_risks[:3]
    elif position == "approve":
        top_risks = ["none"]
    elif ordered_findings:
        top_risks = [
            re.sub(r"\s+", " ", f"{sev}: {loc} — {prob}").strip()
            for sev, loc, prob in ordered_findings[:3]
        ]
    elif strongest_objection != "none":
        top_risks = [strongest_objection]
    else:
        top_risks = ["none"]

    return (
        {
            "position": position,
            "strongest_objection": strongest_objection,
            "top_risks": top_risks,
        },
        "",
    )


def _is_condensed_summary_line(line: str) -> bool:
    if VERDICT.match(line):
        return True
    if pos_m := POSITION_RE.match(line):
        return "|" not in pos_m.group(1)
    if obj_m := STRONGEST_OBJECTION_RE.match(line):
        raw_obj = obj_m.group(1).strip()
        return bool(raw_obj) and not _is_template_placeholder(raw_obj)
    return False


def _condense_round_output(output: str) -> str:
    """Keep pass headers, positions, strongest objections, verdicts, first --- error --- lines, timeout notices, and brief non-verdict excerpts."""
    blocks: list[tuple[str | None, list[str]]] = []
    for line in output.splitlines():
        if PASS_HEADER.match(line):
            blocks.append((line, []))
        elif blocks:
            blocks[-1][1].append(line)
        else:
            blocks.append((None, [line]))

    parts: list[str] = []
    for header, block_lines in blocks:
        timeout_prefixes = (
            "--- timed out after ",
            "--- startup_stall_timeout:",
            "--- idle_stall_timeout:",
        )
        timeout_lines = [ln for ln in block_lines if ln.startswith(timeout_prefixes)]
        if "--- stderr ---" in block_lines:
            stdout_lines = block_lines[: block_lines.index("--- stderr ---")]
        else:
            stdout_lines = [
                ln for ln in block_lines if not ln.startswith(timeout_prefixes)
            ]

        unmasked_stdout = _iter_unmasked_lines("\n".join(stdout_lines))
        verdict_lines = [ln for ln in unmasked_stdout if _is_condensed_summary_line(ln)]
        error_lines: list[str] = []
        if "--- error ---" in stdout_lines:
            idx = stdout_lines.index("--- error ---")
            after = [ln.strip() for ln in stdout_lines[idx + 1 :] if ln.strip()]
            error_lines = ["--- error ---", *(after[:1])]

        kept: list[str] = []
        if header:
            kept.append(header)
        if verdict_lines or error_lines or timeout_lines:
            kept.extend(verdict_lines)
            kept.extend(error_lines)
            kept.extend(timeout_lines)
        else:
            non_empty = [ln for ln in stdout_lines if ln.strip()]
            kept.extend(non_empty[-5:])
        if kept:
            parts.append("\n".join(kept))
    return "\n\n".join(parts)


def render_round(
    number: int,
    meta: dict[str, str],
    findings: list[tuple[str, str, str]],
    output: str,
    *,
    root: Path | None = None,
    epic_dir: str | None = None,
    kind: str = "code",
    sha: str | None = None,
    top_risks: Sequence[str] | None = None,
) -> str:
    render_meta = dict(meta)
    if root is not None or epic_dir is not None:
        base_root = root if root is not None else Path.cwd()
        epic_name = epic_dir or "review"
        sha7 = (sha or meta.get("SHA", "") or "unknown")[:7]
        raw_log_rel = f"build/reviews/{epic_name}_{kind}_round{number}_{sha7}.raw.log"
        raw_log_path = base_root / raw_log_rel
        raw_log_path.parent.mkdir(parents=True, exist_ok=True)
        raw_log_path.write_text(output.rstrip("\n") + "\n", encoding="utf-8")
        render_meta.setdefault("Raw log", f"`{raw_log_rel}`")

    condensed = _condense_round_output(output)
    head = "".join(f"- **{key}**: {value}\n" for key, value in render_meta.items())
    cleaned_risks = [
        re.sub(r"\s+", " ", str(risk).strip())
        for risk in (top_risks or ())
        if str(risk).strip()
    ][:3]
    risks_block = ""
    if cleaned_risks:
        risk_lines = "\n".join(
            f"{idx}. {risk}" for idx, risk in enumerate(cleaned_risks, 1)
        )
        risks_block = f"### Red-Team Top-3 Risks\n\n{risk_lines}\n\n"
    table = "| # | Severity | Location | Problem | Decision |\n|---|----------|----------|---------|----------|\n"
    table += "".join(
        f"| {i} | {sev} | {cell(loc)} | {cell(problem)} |  |\n"
        for i, (sev, loc, problem) in enumerate(findings, 1)
    )
    fence = fence_for(condensed)
    return f"## Round {number}\n\n{head}\n{risks_block}{table}\nRaw output:\n\n{fence}text\n{condensed.rstrip()}\n{fence}\n"


@dataclass(frozen=True)
class AttemptClassification:
    kind: str
    category: str | None
    verdict: str | None
    findings: list[tuple[str, str, str]]
    reason: str
    reset_hint: str | None = None


_QUOTA_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat, re.IGNORECASE)
    for pat in (
        r"RESOURCE_EXHAUSTED",
        r"\b(?:HTTP|code)\s*429\b",
        r"\b429\b.*(?:Too Many Requests|quota|exhausted|rate)",
        r"Individual quota reached",
        r"Third-party quota reached",
        r"quota\s+(?:exceeded|exhausted|reached)",
        r"rate\s*limit\s*/\s*quota",
        r"AGY_ERROR:.*(?:rate\s*limit|quota|exhausted|429|capacity|limit)",
        r"You've hit your usage limit",
        r"\busage limit\b",
        r"\bhit your limit\b",
        r"rate_limit_error",
        r"rate.?limit(?:ed)?\s+exceeded",
        r"credit balance is too low",
        r"insufficient[_ ]quota",
        r"insufficient credits",
        r"monthly credit limit",
        r"billing_hard_limit_reached",
    )
)
_DISABLED_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat, re.IGNORECASE)
    for pat in (
        r"PERMISSION_DENIED.*(?:disabled|Terms of Service)",
        r"service has been disabled in this account",
        r"violation of Terms of Service",
        r"submit an appeal",
        r"account.*(?:disabled|suspended|deactivated)",
        r"eligibility check failed",
        r"not eligible for antigravity",
        r"AGY_ERROR:.*(?:disabled|suspended|terms of service|not eligible|eligibility)",
    )
)
_AUTH_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat, re.IGNORECASE)
    for pat in (
        r"\b401\b.*unauthori[sz]ed",
        r"API Error:\s*40[13]\b",
        r"failed to authenticate",
        r"oauth\s+(?:token|session)\s+(?:has\s+)?expired",
        r"(?:oauth|session|token|credential|auth)[^\n]*could not be refreshed",
        r"AGY_ERROR:.*(?:auth|login|oauth|token|unauthori[sz]ed|sign\s*in)",
        r"not authenticated",
        r"not logged in",
        r"login required",
        r"please (?:log|sign) in",
        r"Please run /login",
        r"Run 'kiro-cli login'",
        r"Invalid API key",
        r"authentication[ _]failed",
        r"verify your account.*to continue",
    )
)
_MODEL_UNAVAILABLE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat, re.IGNORECASE)
    for pat in (
        r"invalid model selection",
        r"is not recognized as a known model",
        r"model\s+.*?(?:not found|does not exist|is not supported|not available|is not available)",
        r"AGY_ERROR:.*(?:invalid model|unknown model|model[^.\n]*(?:not found|does not exist|unsupported|not supported|unavailable|not available|not offered)|not offered)",
        r"issue with the selected model",
        r"unknown model",
    )
)
_STRUCTURED_ERROR_BANNER_RE = re.compile(
    r"^\s*(?:AGY_ERROR:|Error:\s*Failed to authenticate|API Error:\s*40[13]\b)",
    re.IGNORECASE,
)
_LAUNCHER_BINARY_NOT_FOUND_RE = re.compile(
    r"^CLI binary '[^']+' not found on PATH",
    re.IGNORECASE | re.MULTILINE,
)
_RESET_HINT_RE = re.compile(
    r"\b(resets?\s+(?:in|at|on)\s+[^\n.;,)]+|try again (?:at|in|after)\s+[^\n.;,)]+)",
    re.IGNORECASE,
)


def _extract_reset_hint(text: str) -> str | None:
    match = _RESET_HINT_RE.search(text)
    if not match:
        return None
    return match.group(1).strip()


def _parse_reset_until(reset_hint: str | None) -> datetime | None:
    if not reset_hint:
        return None
    low = reset_hint.strip()
    iso_cand = re.sub(
        r"^(?:resets?\s+(?:at|on)|try again (?:at|after))\s+",
        "",
        low,
        flags=re.IGNORECASE,
    ).strip()
    if iso_cand:
        norm_iso = iso_cand[:-1] + "+00:00" if iso_cand.endswith("Z") else iso_cand
        with contextlib.suppress(ValueError):
            dt = datetime.fromisoformat(norm_iso)
            return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    rel_match = re.search(
        r"\bin\s+(?:(?P<h>\d+)\s*h)?\s*(?:(?P<m>\d+)\s*m)?\s*(?:(?P<s>\d+)\s*s)?\b",
        low,
        re.IGNORECASE,
    )
    if rel_match and any(rel_match.group(k) for k in ("h", "m", "s")):
        hours = int(rel_match.group("h") or 0)
        minutes = int(rel_match.group("m") or 0)
        seconds = int(rel_match.group("s") or 0)
        delta = timedelta(hours=hours, minutes=minutes, seconds=seconds)
        if delta.total_seconds() > 0:
            return datetime.now(UTC) + delta
    return None


def _match_unusable_stream(
    text: str, code: int | None, *, has_transcript: bool = False
) -> tuple[str, str, str | None] | None:
    non_empty = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not has_transcript and (
        code == 127 or _LAUNCHER_BINARY_NOT_FOUND_RE.search(text)
    ):
        snippet = (
            non_empty[0][:200] if non_empty else "exit code 127 (command not found)"
        )
        return "binary_missing", snippet, None
    tables: tuple[tuple[str, tuple[re.Pattern[str], ...]], ...] = (
        ("disabled", _DISABLED_PATTERNS),
        ("auth", _AUTH_PATTERNS),
        ("model_not_offered", _MODEL_UNAVAILABLE_PATTERNS),
        ("quota", _QUOTA_PATTERNS),
    )
    for category, patterns in tables:
        for pat in patterns:
            for ln in non_empty:
                if pat.search(ln):
                    return category, ln[:200], _extract_reset_hint(text)
            if pat.search(text):
                snippet = non_empty[0][:200] if non_empty else pat.pattern
                return category, snippet, _extract_reset_hint(text)
    return None


def classify_review_attempt(
    code: int | None,
    out: str,
    err: str,
    changed: Sequence[str],
    provider: str = "agy",
) -> AttemptClassification:
    """Classify an external CLI review attempt using strict structural precedence.

    `provider` is the CLI that produced the attempt. The refusal marker is agy's own text, so only
    an `agy` attempt that quotes it is a refusal; a caller that names no provider gets that reading.
    """
    if changed:
        paths = ", ".join(
            line[3:].strip() if len(line) > 3 and line != "HEAD" else line
            for line in changed
        )
        return AttemptClassification(
            "tree_modified", None, None, [], f"tree modified ({paths})"
        )
    if code is None:
        stall_reason = "timed out"
        for ln in err.splitlines():
            clean_ln = ln.strip()
            if clean_ln.startswith(("startup_stall_timeout:", "idle_stall_timeout:")):
                stall_reason = clean_ln
                break
        return AttemptClassification("timeout", None, None, [], stall_reason)

    lines = out.splitlines()
    marks = [
        (index, _normalize_verdict_token(m.group(1)))
        for index, line in enumerate(lines)
        if (m := VERDICT.match(line))
    ]
    verdict = marks[-1][1] if marks else None
    findings = parse_findings(out, verdict)

    if (
        code == 0
        and verdict is not None
        and not (verdict == "CHANGES REQUIRED" and not findings)
    ):
        if verdict == "PASS" and not findings and _SCOPE_DISCLAIMER_RE.search(out):
            return AttemptClassification(
                "unparseable_verdict",
                None,
                "PASS",
                [],
                "scope-disclaiming PASS on empty delta",
            )
        parsed_merged, merged_err = parse_merged_verdict(out, verdict, findings)
        if parsed_merged is None:
            return AttemptClassification(
                "unparseable_verdict",
                None,
                verdict,
                [],
                merged_err,
            )
        return AttemptClassification("verdict", None, verdict, findings, "completed")

    if verdict == "CHANGES REQUIRED" and not findings:
        return AttemptClassification(
            "unparseable_verdict",
            None,
            verdict,
            [],
            "CHANGES REQUIRED with 0 parsed findings",
        )

    has_transcript = bool(out.strip())
    err_match = _match_unusable_stream(err, code, has_transcript=has_transcript)
    if err_match is not None:
        cat, reason, hint = err_match
        return AttemptClassification("profile_unusable", cat, None, [], reason, hint)

    if verdict is None and not findings:
        banner_lines = [
            ln.strip()
            for ln in out.splitlines()
            if _STRUCTURED_ERROR_BANNER_RE.match(ln)
        ]
        if banner_lines:
            banner_match = _match_unusable_stream(
                "\n".join(banner_lines), code, has_transcript=False
            )
            if banner_match is not None:
                cat, reason, hint = banner_match
                return AttemptClassification(
                    "profile_unusable", cat, None, [], reason, hint
                )

    non_empty_out = [ln for ln in out.splitlines() if ln.strip()]
    if (
        code != 0
        and verdict is None
        and not findings
        and len(non_empty_out) <= 8
        and len(out.encode("utf-8")) <= 1024
    ):
        out_match = _match_unusable_stream(out, code, has_transcript=False)
        if out_match is not None:
            cat, reason, hint = out_match
            return AttemptClassification(
                "profile_unusable", cat, None, [], reason, hint
            )

    dispatch_answer = _load_dispatch_answer_module()
    if (
        provider == "agy"
        and verdict is None
        and dispatch_answer is not None
        and dispatch_answer.refusal_line(out, err)
    ):
        return AttemptClassification(
            "permission_denied_plan_mode",
            None,
            None,
            [],
            "agy refused a tool in plan mode",
        )

    fallback_reason = (
        f"exit code {code} without valid verdict"
        if code != 0
        else "completed exit 0 output missing Verdict line"
    )
    return AttemptClassification("bad_review", None, None, [], fallback_reason)


def _ensure_git_exclude(root: Path, rel_path: str, rule: str) -> None:
    target = root / rel_path
    clean_env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    }
    chk = subprocess.run(
        ["git", "check-ignore", "-q", str(target)],
        cwd=root,
        env=clean_env,
        capture_output=True,
        check=False,
    )
    if chk.returncode == 0:
        return
    try:
        excl_rel = (
            git_run(root, "rev-parse", "--git-path", "info/exclude")
            .decode("utf-8", "replace")
            .strip()
        )
        excl_path = Path(excl_rel) if Path(excl_rel).is_absolute() else root / excl_rel
        excl_path.parent.mkdir(parents=True, exist_ok=True)
        existing = excl_path.read_text(encoding="utf-8") if excl_path.is_file() else ""
        if rule not in existing.splitlines():
            sep = "" if (not existing or existing.endswith("\n")) else "\n"
            excl_path.write_text(f"{existing}{sep}{rule}\n", encoding="utf-8")
    except (ContractError, OSError):
        pass


def _ensure_build_reviews_ignored(root: Path) -> None:
    _ensure_git_exclude(root, "build/reviews", "/build/reviews/")


def _write_attempt_raw_log(
    root: Path,
    target_slug: str,
    kind: str,
    attempt_num: int,
    cli: str,
    profile: str,
    sha: str,
    out: str,
    err: str,
    code: int | None,
    timeout: int,
    status_note: str,
) -> Path:
    _ensure_build_reviews_ignored(root)
    safe_target = re.sub(r"[^a-zA-Z0-9._-]+", "_", target_slug).strip("_") or "review"
    safe_profile = re.sub(r"[^a-zA-Z0-9._-]+", "_", profile).strip("_") or "default"
    sha7 = (sha or "unknown")[:7]
    eff_attempt = max(1, int(attempt_num))
    while True:
        rel_path = f"build/reviews/{safe_target}_{kind}_attempt{eff_attempt}_{cli}_{safe_profile}_{sha7}.raw.log"
        log_path = root / rel_path
        if not log_path.exists():
            break
        eff_attempt += 1
    log_path.parent.mkdir(parents=True, exist_ok=True)
    parts: list[str] = [
        "\n".join(
            [
                f"# Review Attempt {eff_attempt}",
                f"cli: {cli}",
                f"profile: {profile}",
                f"sha: {sha}",
                f"exit_code: {code if code is not None else 'timeout'}",
                f"status: {status_note}",
                "",
            ]
        )
    ]
    if out:
        parts.append(out.rstrip("\n"))
    if err.strip():
        parts.append(f"--- stderr ---\n{err.rstrip()}")
    if code is None:
        stall_line = next(
            (
                ln.strip()
                for ln in err.splitlines()
                if ln.strip().startswith(
                    ("startup_stall_timeout:", "idle_stall_timeout:")
                )
            ),
            None,
        )
        if stall_line:
            parts.append(f"--- {stall_line} ---")
        else:
            parts.append(f"--- timed out after {timeout} seconds ---")
    log_path.write_text("\n".join(parts).rstrip("\n") + "\n", encoding="utf-8")
    return log_path


def _run_ag_run_preflight(real_home: Path) -> bool:
    if _preflight_override is not None:
        res = _preflight_override()
        return res if isinstance(res, bool) else int(res) == 0
    cache_key = str(real_home.resolve())
    cached = _ag_run_preflight_cache.get(cache_key)
    if cached is not None:
        return cached[0]
    child_env = dict(os.environ, REAL_HOME=str(real_home))
    try:
        proc = subprocess.run(
            ["zsh", "-ic", "typeset -f _ag_link_ok _ag_rel_link ag_run >/dev/null"],
            env=child_env,
            capture_output=True,
            text=True,
            check=False,
        )
        ok_res = (proc.returncode == 0, proc.returncode)
    except OSError:
        ok_res = (False, 127)
    _ag_run_preflight_cache[cache_key] = ok_res
    return ok_res[0]


def _install_sigterm_forwarder(
    holder: list[subprocess.Popen[bytes] | None],
) -> tuple[bool, Any]:
    if threading.current_thread() is not threading.main_thread():
        return False, None

    def _handler(signum: int, _frame: FrameType | None) -> None:
        proc_ref = holder[0]
        if proc_ref is not None and proc_ref.poll() is None:
            with contextlib.suppress(ProcessLookupError, OSError):
                os.killpg(proc_ref.pid, signal.SIGTERM)
            with contextlib.suppress(OSError):
                proc_ref.terminate()
        raise SystemExit(128 + signum)

    prev = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, _handler)
    return True, prev


def _run_with_lease_heartbeat(
    pool_mod: Any,
    *,
    owner_id: str | None,
    real_home: Path,
    heartbeat_seconds: float,
    fn: Callable[[], tuple[int | None, str, str]],
) -> tuple[int | None, str, str]:
    if owner_id is None:
        return fn()
    with contextlib.suppress(Exception):
        pool_mod.heartbeat(owner_id, real_home=real_home)
    stop_event = threading.Event()
    interval = max(0.05, float(heartbeat_seconds))

    def _loop() -> None:
        while not stop_event.wait(timeout=interval):
            with contextlib.suppress(Exception):
                pool_mod.heartbeat(owner_id, real_home=real_home)

    hb_thread = threading.Thread(target=_loop, daemon=True)
    hb_thread.start()
    try:
        return fn()
    finally:
        stop_event.set()
        hb_thread.join(timeout=2.0)


def _coerce_launcher_output(raw: Any) -> tuple[int | None, str, str]:
    if isinstance(raw, subprocess.CompletedProcess):
        return int(raw.returncode), str(raw.stdout or ""), str(raw.stderr or "")
    rc, out, err = raw
    return (None if rc is None else int(rc)), str(out or ""), str(err or "")


def _spawn_managed_process(
    cmd: list[str],
    *,
    root: Path,
    env: dict[str, str],
    timeout: int,
    prompt: str,
    idle_timeout: float | None = None,
    live_log_path: Path | None = None,
    startup_idle_timeout: float | None = None,
    liveness_probe: Callable[[subprocess.Popen[bytes]], Any] | None = None,
    active_proc_holder: list[subprocess.Popen[Any] | None] | None = None,
) -> tuple[int | None, str, str]:
    local_holder: list[subprocess.Popen[Any] | None] = [None]
    holder = active_proc_holder if active_proc_holder is not None else local_holder
    eff_idle = _resolve_review_idle_timeout(idle_timeout)
    eff_startup = _resolve_startup_idle_timeout(startup_idle_timeout, eff_idle)
    guard_cm: contextlib.AbstractContextManager[Any] = (
        contextlib.nullcontext()
        if active_proc_holder is not None
        else _review_signal_teardown_guard(holder)
    )
    with guard_cm:
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=root,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
                env=env,
            )
        except FileNotFoundError:
            return 127, "", f"CLI binary '{cmd[0]}' not found on PATH"
        except OSError as exc:
            return 1, "", f"Failed to spawn process '{cmd[0]}': {exc}"
        holder[0] = proc
        try:
            with _nested_agent_watchdog(proc, enabled=True):
                if _has_real_pipes(proc) and (
                    eff_idle is not None
                    or eff_startup is not None
                    or live_log_path is not None
                ):
                    return _execute_streaming(
                        proc,
                        timeout,
                        prompt,
                        eff_idle,
                        live_log_path,
                        startup_idle_timeout=eff_startup,
                        liveness_probe=liveness_probe,
                    )
                try:
                    out, err = proc.communicate(prompt.encode("utf-8"), timeout=timeout)
                    code: int | None = proc.returncode
                except subprocess.TimeoutExpired:
                    _terminate_process_group(proc)
                    out, err = proc.communicate()
                    code = None
            return code, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
        finally:
            _reap_child_process_group(proc)
            if holder[0] is proc:
                holder[0] = None


def _execute_candidate(
    *,
    provider: str,
    profile: str,
    model_id: str,
    thinking_level: str,
    via_ag_run: bool,
    owner_id: str | None,
    pool_mod: Any,
    pool_cfg: Mapping[str, Any] | None,
    real_home: Path,
    root: Path,
    timeout: int,
    prompt: str,
    idle_timeout: float | None = None,
    live_log_path: Path | None = None,
    startup_idle_timeout: float | None = None,
    active_proc_holder: list[subprocess.Popen[Any] | None] | None = None,
    started: list[bool] | None = None,
) -> tuple[int | None, str, str, str | None]:
    """Execute one candidate `(provider, profile)` attempt, returning `(code, out, err, skip_reason)`.

    `started` gets an item when a reviewer program was started under the sandbox or a launcher; a sandbox that
    was unavailable or a program that was missing leaves it empty.
    """
    dispatch_answer = _load_dispatch_answer_module() if provider == "agy" else None
    if dispatch_answer is not None:
        prompt = dispatch_answer.AGY_READ_ONLY_RULE + "\n\n" + prompt
    extra_args = list(pool_cfg.get("agy_extra_args", [])) if pool_cfg else []
    hb_seconds = float(pool_cfg.get("heartbeat_seconds", 30)) if pool_cfg else 30.0

    try:
        if via_ag_run:
            if not _run_ag_run_preflight(real_home):
                return None, "", "", "ag_run shell helpers missing"
            agy_effort = (
                []
                if "--effort" in extra_args
                else _agy_effort_args(model_id, thinking_level)
            )
            agy_settings = _agy_settings_args(extra_args)
            cmd = [
                "zsh",
                "-ic",
                'ag_run "$0" cli "$@"',
                profile,
                "--sandbox",
                "--mode",
                "plan",
                "--model",
                model_id,
                *agy_effort,
                *agy_settings,
                *extra_args,
            ]
            child_env = dict(
                os.environ,
                REAL_HOME=str(real_home),
                D3NEXUS_HEADLESS="1",
                D3NEXUS_EXTERNAL_REVIEW="1",
            )
        elif provider == "agy":
            eff_thinking = None if "--effort" in extra_args else thinking_level
            cmd = [
                *cli_command(
                    "agy",
                    model_id,
                    eff_thinking,
                    include_agy_settings=not _has_settings_arg(extra_args),
                ),
                *extra_args,
            ]
            child_env = _build_child_env(cmd)
        else:
            cmd = cli_command(provider, model_id, thinking_level)
            child_env = _build_child_env(cmd)

        if _launcher_override is not None:
            if started is not None:
                started.append(True)
            code, out, err = _run_with_lease_heartbeat(
                pool_mod,
                owner_id=owner_id,
                real_home=real_home,
                heartbeat_seconds=hb_seconds,
                fn=lambda: _coerce_launcher_output(
                    _launcher_override(
                        cmd,
                        cwd=root,
                        env=child_env,
                        stdin_text=prompt,
                        profile=profile,
                        via_ag_run=via_ag_run,
                        timeout=timeout,
                    )
                ),
            )
            return code, out, err, None

        liveness_probe = _build_startup_liveness_probe(
            provider, profile, root, child_env, real_home
        )

        if not via_ag_run and owner_id is None:
            box = _load_reviewer_sandbox()
            start: contextlib.AbstractContextManager[Any] = (
                box.sandboxed(
                    cmd,
                    child_env,
                    copy=root
                    if (root / proof_workspace.REVIEW_WORKTREE_MARKER).is_file()
                    else None,
                )
                if provider in box.COVERED
                else contextlib.nullcontext((cmd, None))
            )
            try:
                with start as (line, sandbox_env):
                    code, out, err = execute(
                        line,
                        root,
                        timeout,
                        prompt,
                        watch_nested_agents=True,
                        idle_timeout=idle_timeout,
                        live_log_path=live_log_path,
                        startup_idle_timeout=startup_idle_timeout,
                        liveness_probe=liveness_probe,
                        active_proc_holder=active_proc_holder,
                        started=started,
                        **({} if sandbox_env is None else {"env": sandbox_env}),
                    )
            except box.SandboxUnavailable as exc:
                return 127, "", str(exc), None
            return code, out, err, None

        code, out, err = _run_with_lease_heartbeat(
            pool_mod,
            owner_id=owner_id,
            real_home=real_home,
            heartbeat_seconds=hb_seconds,
            fn=lambda: _spawn_managed_process(
                cmd,
                root=root,
                env=child_env,
                timeout=timeout,
                prompt=prompt,
                idle_timeout=idle_timeout,
                live_log_path=live_log_path,
                startup_idle_timeout=startup_idle_timeout,
                liveness_probe=liveness_probe,
                active_proc_holder=active_proc_holder,
            ),
        )
        return code, out, err, None
    finally:
        if live_log_path is not None:
            with contextlib.suppress(OSError):
                live_log_path.unlink(missing_ok=True)
        if owner_id is not None:
            with contextlib.suppress(Exception):
                pool_mod.release(owner_id, real_home=real_home)


def _resolve_catalogue_entry(
    root: Path,
    real_home: Path,
    cli: str,
    model_arg: str,
    effort: str = "high",
) -> tuple[str, str]:
    trimmed = model_arg.strip()
    if not trimmed:
        return model_arg, effort
    with contextlib.suppress(Exception):
        pc = _load_persona_config_module()
        cat = pc.load_persona_config(root, real_home=real_home).get("models", {})
        entry = cat.get(trimmed)
        if (
            isinstance(entry, Mapping)
            and entry.get("cli") == cli
            and isinstance(entry.get("id"), str)
            and entry["id"]
        ):
            raw_efforts = entry.get("efforts")
            efforts = (
                [str(item) for item in raw_efforts]
                if isinstance(raw_efforts, (list, tuple)) and raw_efforts
                else []
            )
            if efforts:
                if effort in efforts:
                    chosen_effort = effort
                elif "none" not in efforts:
                    chosen_effort = efforts[-1]
                else:
                    chosen_effort = "none"
            else:
                chosen_effort = effort
            template_id = str(entry["id"])
            if "{effort}" in template_id:
                return template_id.format(effort=chosen_effort), chosen_effort
            return template_id, chosen_effort
    return model_arg, effort


def _resolve_model_alias(
    root: Path,
    real_home: Path,
    cli: str,
    model_arg: str,
    effort: str = "high",
) -> str:
    model_id, _ = _resolve_catalogue_entry(root, real_home, cli, model_arg, effort)
    return model_id


def _family_for_model(
    resolved_model: str,
    raw_model: str,
    models: Mapping[str, Any],
    pc: Any,
) -> str | None:
    fam = pc.model_family_for(resolved_model, models)
    if fam is None and resolved_model != raw_model:
        fam = pc.model_family_for(raw_model, models)
    return str(fam) if fam is not None else None


def _resolve_provider_model_and_thinking(
    root: Path,
    real_home: Path,
    prov: str,
    config: Mapping[str, Any],
    thinking_arg: str | None = None,
) -> tuple[str, str, str]:
    p_cfg = config.get("providers", {}).get(prov, {})
    def_model = str(
        DEFAULT_REVIEW_CONFIG["providers"].get(prov, {}).get("model", "default")
    )
    raw_model = str(p_cfg.get("model") or def_model)
    def_think = str(
        DEFAULT_REVIEW_CONFIG["providers"].get(prov, {}).get("thinking_level", "high")
    )
    t_lvl = str(
        thinking_arg or p_cfg.get("thinking_level") or p_cfg.get("effort") or def_think
    )
    if t_lvl not in THINKING_LEVELS:
        t_lvl = def_think if def_think in THINKING_LEVELS else "high"
    resolved_model, t_lvl = _resolve_catalogue_entry(
        root, real_home, prov, raw_model, t_lvl
    )
    return raw_model, resolved_model, t_lvl


def _excluded_author_families(
    root: Path,
    epic_dir: str | None,
    kind: str,
    order: Sequence[str],
    config: Mapping[str, Any],
    real_home: Path,
) -> critic_review.AuthorFamilies:
    """The families that may not review `kind` of the epic, judged with the providers of `order`."""
    pc = _load_persona_config_module()
    try:
        models = pc.load_persona_config(root, real_home=real_home)["models"]
    except Exception:
        models = {}

    hld_doc = (
        resolve_epic_doc(root / ".devtool" / "epic" / epic_dir, epic_dir)
        if epic_dir
        else None
    )
    hld_text = (
        hld_doc.read_text(encoding="utf-8", errors="replace")
        if hld_doc is not None
        else ""
    )

    code_review = kind in ("code", "epic")
    reviewer_families: list[str | None] = []
    for prov in order if code_review else ():
        if prov == "ollama":
            continue
        raw_model, resolved_model, _ = _resolve_provider_model_and_thinking(
            root, real_home, prov, config
        )
        reviewer_families.append(
            _family_for_model(resolved_model, raw_model, models, pc)
        )
    return critic_review.author_families(
        root,
        hld_text,
        code_review=code_review,
        reviewer_families=reviewer_families,
        real_home=real_home,
    )


def _author_families_of(
    args: argparse.Namespace,
) -> critic_review.AuthorFamilies | None:
    """The author families that the candidate resolution of this run stored, or None."""
    partition = getattr(args, "_candidate_partition", None)
    return partition.get("author_families") if isinstance(partition, Mapping) else None


def _exhaustion_list(args: argparse.Namespace, ledger: Sequence[str]) -> list[str]:
    """The printed list of exit code 3: the excluded families first, then the candidates with their reasons."""
    authors = _author_families_of(args)
    if authors is None or not authors.excluded:
        return list(ledger)
    return [f"excluded families: {authors.describe()}", *ledger]


def is_load_bearing_epic(
    root: Path,
    epic_dir: str | None,
    base: str,
    doc_path: str | None = None,
) -> bool:
    """Return True if the epic or doc touches `.agents/config/charter.json` `load_bearing_paths`."""
    import audit_epic
    import design_risks
    import task_contract

    charter_mod = design_risks.project_charter_module()
    try:
        head_charter = charter_mod.load_charter(root, "HEAD")
    except charter_mod.CharterError as err:
        raise ContractError(f"charter: {err}") from err

    merge_base: str | None = None
    base_sha = ""
    base_charter: Any = None
    base_exists = False
    if base and not base.startswith("-"):
        with contextlib.suppress(ContractError):
            resolved_base = (
                git_run(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
                .decode("utf-8", "replace")
                .strip()
            )
            if resolved_base:
                mb_val = (
                    git_run(root, "merge-base", resolved_base, "HEAD")
                    .decode("utf-8", "replace")
                    .strip()
                )
                if mb_val:
                    base_sha = resolved_base
                    merge_base = mb_val

    if merge_base is not None:
        _lb_items, lb_paths = audit_epic.audit_load_bearing(
            root, merge_base, audit_epic.load_commits(root, base_sha)
        )
        if lb_paths:
            return True
        try:
            base_charter = charter_mod.load_charter(root, merge_base)
            base_exists = base_charter is not None
        except charter_mod.CharterError:
            base_charter = None
            try:
                git_run(
                    root, "cat-file", "-e", f"{merge_base}:{charter_mod.CHARTER_PATH}"
                )
                base_exists = True
            except ContractError:
                base_exists = False

    if head_charter is None and not base_exists:
        return False

    if doc_path:
        norm_doc = doc_path
        p_doc = Path(doc_path)
        if p_doc.is_absolute():
            with contextlib.suppress(ValueError):
                norm_doc = p_doc.resolve().relative_to(root.resolve()).as_posix()
        while norm_doc.startswith("./"):
            norm_doc = norm_doc[2:]
        if (
            charter_mod.is_load_bearing(norm_doc, head_charter)
            or charter_mod.is_load_bearing(norm_doc, base_charter)
            or norm_doc == charter_mod.CHARTER_PATH
        ):
            return True

    if epic_dir:
        epic_folder = root / ".devtool" / "epic" / epic_dir
        if epic_folder.is_dir():
            task_files = sorted(
                p
                for p in epic_folder.glob("task_*.md")
                if not p.name.endswith(".vi.md")
            )
            if task_files:
                tracked = [
                    ln
                    for ln in git_run(root, "ls-files")
                    .decode("utf-8", "replace")
                    .splitlines()
                    if ln
                ]
                for task_file in task_files:
                    text = task_file.read_text(encoding="utf-8", errors="replace")
                    entries = [
                        (entry.pattern, entry.new)
                        for entry in task_contract.parse_allowed_files(text)
                    ]
                    if not entries:
                        continue
                    if (
                        charter_mod.first_load_bearing(entries, tracked, head_charter)
                        is not None
                        or charter_mod.first_load_bearing(
                            entries, tracked, base_charter
                        )
                        is not None
                        or any(
                            pat.lstrip("./") == charter_mod.CHARTER_PATH
                            or pat == charter_mod.CHARTER_PATH
                            for pat, _ in entries
                        )
                    ):
                        return True
    return False


def _resolve_candidate_providers(
    root: Path,
    args: argparse.Namespace,
    kind: str,
    real_home: Path,
) -> tuple[list[tuple[str, str, str]], dict[str, float]]:
    cached = getattr(args, "_resolved_candidates", None)
    if cached is not None:
        return cached  # type: ignore[no-any-return]

    config = load_review_config(root, real_home=real_home)
    thresholds = dict(config.get("quota_thresholds") or QUOTA_THRESHOLDS)
    pc = _load_persona_config_module()
    try:
        models = pc.load_persona_config(root, real_home=real_home)["models"]
    except Exception:
        models = {}

    prev_cli: str | None = None
    prev_model: str | None = None
    prev_thinking: str | None = None
    epic_dir = getattr(args, "epic_dir", None)
    if epic_dir:
        name, _ = review_file(kind)
        path = root / ".devtool" / "epic" / epic_dir / name
        if path.exists():
            rounds = rounds_in(path.read_text(encoding="utf-8"))
            completed_rounds = [
                (n, lines)
                for n, lines in rounds
                if "- **Status**: completed" in metadata(lines)
            ]
            target_rounds = completed_rounds or rounds
            if target_rounds:
                last_meta = round_meta(target_rounds[-1][1])
                prev_cli = last_meta.get("CLI")
                prev_model = last_meta.get("Model")
                prev_thinking = last_meta.get("Thinking")

    auto_quota = bool(getattr(args, "auto_quota", False))
    raw_cli = getattr(args, "cli", None)
    raw_model = getattr(args, "model", None)
    thinking_arg = getattr(args, "thinking_level", None)

    if auto_quota:
        raw_priority = getattr(args, "provider_priority", None)
        parsed_priority = (
            [p.strip() for p in raw_priority.split(",") if p.strip()]
            if isinstance(raw_priority, str) and raw_priority.strip()
            else None
        )
        order = (
            parsed_priority
            or config.get("provider_priority")
            or list(PROVIDER_PRIORITY)
        )
        authors = _excluded_author_families(
            root, epic_dir, kind, order, config, real_home
        )
        excluded_fams = authors.excluded
        cross_entries: list[tuple[str, str, str, str]] = []
        same_entries: list[tuple[str, str, str, str]] = []
        unknown_skips: list[str] = []
        deferred_notes: list[tuple[int, str]] = []
        for idx, prov in enumerate(order):
            if prov == "ollama":
                continue
            raw_m, resolved_model, t_lvl = _resolve_provider_model_and_thinking(
                root, real_home, prov, config, thinking_arg
            )
            fam = _family_for_model(resolved_model, raw_m, models, pc)
            if fam is None:
                unknown_skips.append(
                    f"{prov}/default: SKIPPED (model '{resolved_model}' has unknown model family)"
                )
            elif not excluded_fams:
                same_entries.append((prov, resolved_model, t_lvl, fam))
                deferred_notes.append(
                    (idx, f"{prov}: deferred (author design family is unknown)")
                )
            elif fam in excluded_fams:
                same_entries.append((prov, resolved_model, t_lvl, fam))
                deferred_notes.append(
                    (idx, f"{prov}: deferred (shares excluded family '{fam}')")
                )
            else:
                cross_entries.append((prov, resolved_model, t_lvl, fam))
        args._candidate_partition = {
            "cross_entries": cross_entries,
            "same_entries": same_entries,
            "unknown_skips": unknown_skips,
            "deferred_notes": deferred_notes,
            "design_fams": authors.design,
            "excluded_fams": excluded_fams,
            "author_families": authors,
            "order": list(order),
            "explicit_cli": False,
        }
        candidates = [
            (prov, m_id, t_lvl)
            for prov, m_id, t_lvl, _fam in (*cross_entries, *same_entries)
        ]
        return candidates, thresholds

    single_cli = str(
        raw_cli or prev_cli or config.get("last_used_provider") or "claude"
    )
    if prev_cli != single_cli:
        prev_model = None
        prev_thinking = None
    p_cfg = config.get("providers", {}).get(single_cli, {})
    def_model = (
        DEFAULT_REVIEW_CONFIG["providers"].get(single_cli, {}).get("model", "default")
    )
    def_think = (
        DEFAULT_REVIEW_CONFIG["providers"]
        .get(single_cli, {})
        .get("thinking_level", "high")
    )
    t_lvl = str(
        thinking_arg
        or prev_thinking
        or p_cfg.get("thinking_level")
        or p_cfg.get("effort")
        or def_think
    )
    if t_lvl not in THINKING_LEVELS:
        t_lvl = def_think if def_think in THINKING_LEVELS else "high"
    base_model = (
        str(raw_model)
        if raw_model
        else str(prev_model or p_cfg.get("model") or def_model)
    )
    resolved_model, t_lvl = _resolve_catalogue_entry(
        root, real_home, single_cli, base_model, t_lvl
    )
    cfg_order = list(config.get("provider_priority") or PROVIDER_PRIORITY)
    authors = _excluded_author_families(
        root, epic_dir, kind, cfg_order, config, real_home
    )
    single_fam = _family_for_model(resolved_model, base_model, models, pc) or "unknown"
    args._candidate_partition = {
        "cross_entries": [(single_cli, resolved_model, t_lvl, single_fam)],
        "same_entries": [],
        "unknown_skips": [],
        "deferred_notes": [],
        "design_fams": authors.design,
        "excluded_fams": authors.excluded,
        "author_families": authors,
        "order": [single_cli],
        "explicit_cli": True,
    }
    return [(single_cli, resolved_model, t_lvl)], thresholds


def _atomic_write_text(target: Path, content: str) -> None:
    """Atomically write UTF-8 text via temp file in target.parent + os.replace()."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise


def _append_developer_note(prompt: str, developer_note: str | None) -> str:
    """Append a Developer Special Instructions block once when developer_note is non-empty."""
    note = (developer_note or "").strip()
    if not note:
        return prompt
    block = f"\n\n## Developer Special Instructions\n\n{note}\n"
    if block in prompt or prompt.startswith(
        f"## Developer Special Instructions\n\n{note}\n"
    ):
        return prompt
    return f"{prompt}{block}"


def _stream_adhoc_verdict(
    *,
    root: Path,
    sha: str,
    title_prefix: str,
    provider: str,
    profile: str,
    model_id: str,
    thinking_level: str,
    verdict: str,
    findings: list[tuple[str, str, str]],
    target_slug: str = "adhoc",
    kind: str = "code",
    out: str = "",
    err: str = "",
    position: str | None = None,
    strongest_objection: str | None = None,
    top_risks: Sequence[str] | None = None,
    skipped_ledger: Sequence[str] = (),
) -> int:
    cli_display = {
        "claude": "Claude",
        "codex": "Codex",
        "agy": "agy",
        "kiro": "Kiro",
        "ollama": "Ollama",
    }.get(provider, provider.capitalize())
    parsed_fallback: dict[str, Any] | None = None
    if (position is None or strongest_objection is None or top_risks is None) and out:
        parsed_fallback, _ = parse_merged_verdict(out, verdict, findings)
    eff_position = (
        position
        or (str(parsed_fallback["position"]) if parsed_fallback is not None else None)
        or ("concerns" if (findings or verdict != "PASS") else "approve")
    )
    raw_obj = (
        strongest_objection
        if strongest_objection is not None
        else (
            str(parsed_fallback["strongest_objection"])
            if parsed_fallback is not None
            else "none"
        )
    )
    eff_objection = re.sub(r"\s+", " ", raw_obj.strip()) or "none"
    eff_risks = (
        list(top_risks)
        if top_risks is not None
        else (
            list(parsed_fallback["top_risks"])
            if parsed_fallback is not None
            else ["none"]
        )
    ) or ["none"]

    eff_model = effective_model(provider, model_id)
    eff_thinking = effective_thinking_level(provider, thinking_level)
    triage_out = format_triage_header(
        f"{title_prefix} ({cli_display})",
        sha,
        provider,
        eff_model,
        eff_thinking,
        verdict,
        findings,
        profile=profile,
    )
    triage_out += [
        "",
        "## Phase A — Red-Team Stance",
        "",
        f"- Position: {eff_position}",
        f"- Strongest-Objection: {eff_objection}",
        "- Top-3-Risks:",
        *(f"  {i}. {risk}" for i, risk in enumerate(eff_risks, 1)),
    ]
    if skipped_ledger:
        triage_out += [
            "",
            "## Skipped Candidates",
            "",
            *(f"- {entry}" for entry in skipped_ledger),
        ]
    if findings:
        triage_out += [
            "",
            "## Findings",
            "",
            "| # | Severity | Location | Problem | Assessment | Evidence | Proposed action |",
            "|---|----------|----------|---------|------------|----------|-----------------|",
            *(
                f"| {i} | {sev} | {cell(loc)} | {cell(problem)} | ? | ? | ? |"
                for i, (sev, loc, problem) in enumerate(findings, 1)
            ),
        ]
    else:
        triage_out += ["", "## Findings", "", "None."]
    triage_out += ["", "## Next Steps", "", NEXT_STEPS]

    _ensure_build_reviews_ignored(root)
    safe_slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", target_slug).strip("_") or "adhoc"
    safe_kind = re.sub(r"[^a-zA-Z0-9._-]+", "_", kind).strip("_") or "code"
    sha7 = (sha or "unknown")[:7]
    utc_ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    base_stem = f"{safe_slug}_{safe_kind}_adhoc_{sha7}_{utc_ts}_p{os.getpid()}"
    reviews_dir = root / "build" / "reviews"
    stem = base_stem
    seq = 2
    while (reviews_dir / f"{stem}.raw.log").exists() or (
        reviews_dir / f"{stem}.md"
    ).exists():
        stem = f"{base_stem}_{seq}"
        seq += 1

    raw_log_path = reviews_dir / f"{stem}.raw.log"
    triage_md_path = reviews_dir / f"{stem}.md"
    raw_parts: list[str] = [
        "\n".join(
            [
                f"# Ad-Hoc Review ({title_prefix})",
                f"cli: {provider}",
                f"profile: {profile}",
                f"model: {eff_model}",
                f"thinking: {eff_thinking}",
                f"sha: {sha}",
                f"verdict: {verdict}",
                f"position: {eff_position}",
                f"strongest_objection: {eff_objection}",
                "",
            ]
        )
    ]
    if out:
        raw_parts.append(out.rstrip("\n"))
    if err.strip():
        raw_parts.append(f"--- stderr ---\n{err.rstrip()}")
    _atomic_write_text(raw_log_path, "\n".join(raw_parts).rstrip("\n") + "\n")
    _atomic_write_text(triage_md_path, "\n".join(triage_out) + "\n")

    rel_raw = raw_log_path.relative_to(root).as_posix()
    rel_md = triage_md_path.relative_to(root).as_posix()
    print(
        "\n".join(
            [
                *triage_out,
                "",
                f"Saved raw review log: {rel_raw}",
                f"Saved triage report: {rel_md}",
            ]
        )
    )
    update_sticky_review_config(root, provider, model_id, thinking_level)
    return 1 if any(sev in BLOCKING for sev, _, _ in findings) else 0


_STDERR_PROFILE_PATH_RE = re.compile(r"(/antigravity_homes/)([^/\s:\"']+)")
_STDERR_BEARER_RE = re.compile(r"(?i)\b(bearer\s+)[^\s\"']+")
_STDERR_KV_SECRET_RE = re.compile(
    r"(?i)(\b[A-Za-z0-9_]*(?:TOKEN|SECRET|PASSWORD|PASSPHRASE|API_KEY|ACCESS_KEY|PRIVATE_KEY|CREDENTIALS|DATABASE_URL|DSN)\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_STDERR_SECRET_TOKEN_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{12,}|github_pat_[A-Za-z0-9_]{12,}|AIza[0-9A-Za-z_-]{16,}|AKIA[0-9A-Z]{12,}|xox[baprs]-[A-Za-z0-9-]{10,})\b"
)


def _detect_real_home() -> Path:
    raw = os.environ.get("REAL_HOME")
    if raw:
        return Path(raw)
    home_str = str(Path.home())
    if "/antigravity_homes/" in home_str:
        return Path(home_str.split("/antigravity_homes/", 1)[0])
    return Path(home_str)


def _redact_stderr_tail(
    err: str,
    *,
    max_lines: int = 8,
    max_chars: int = 800,
) -> str:
    """Return trailing non-empty stderr lines with profile names and secret tokens redacted."""
    non_empty = [ln.rstrip() for ln in err.splitlines() if ln.strip()]
    if not non_empty:
        return ""
    tail = "\n".join(non_empty[-max_lines:])
    tail = _STDERR_PROFILE_PATH_RE.sub(r"\1<profile>", tail)
    profiles_dir = _detect_real_home() / "antigravity_homes"
    try:
        prof_names = sorted(
            (
                entry.name
                for entry in profiles_dir.iterdir()
                if entry.is_dir() and len(entry.name) >= 5 and entry.name != "default"
            ),
            key=len,
            reverse=True,
        )
    except OSError:
        prof_names = []
    if prof_names:
        prof_re = re.compile(r"\b(?:" + "|".join(map(re.escape, prof_names)) + r")\b")
        tail = prof_re.sub("<profile>", tail)
    tail = _STDERR_BEARER_RE.sub(r"\1<redacted>", tail)
    tail = _STDERR_KV_SECRET_RE.sub(r"\1<redacted>", tail)
    tail = _STDERR_SECRET_TOKEN_RE.sub("<redacted>", tail)
    if len(tail) > max_chars:
        tail = tail[-max_chars:]
    return tail


def _print_stderr_tail(err: str) -> None:
    tail = _redact_stderr_tail(err)
    if not tail:
        return
    print("  stderr tail:", file=sys.stderr)
    for ln in tail.splitlines():
        print(f"    {ln}", file=sys.stderr)


def _handle_stopping_defect(
    cls: AttemptClassification,
    *,
    root: Path,
    target_slug: str,
    kind: str,
    attempt_num: int,
    provider: str,
    profile: str,
    sha: str,
    out: str,
    err: str,
    code: int | None,
    timeout: int,
) -> int:
    status_note = f"{cls.kind}: {cls.reason}"
    if cls.kind == "tree_modified":
        status_note = f"discarded: {cls.reason}"
    _write_attempt_raw_log(
        root,
        target_slug,
        kind,
        attempt_num,
        provider,
        profile,
        sha,
        out,
        err,
        code,
        timeout,
        status_note,
    )
    if cls.kind == "tree_modified":
        print(f"error: reviewer modified working tree ({cls.reason})", file=sys.stderr)
    elif cls.kind == "timeout":
        if cls.reason and cls.reason != "timed out":
            print(
                f"error: reviewer {provider}/{profile} timed out ({cls.reason})",
                file=sys.stderr,
            )
        else:
            print(
                f"error: reviewer {provider}/{profile} timed out after {timeout} seconds",
                file=sys.stderr,
            )
    elif cls.kind == "unparseable_verdict":
        print(
            f"error: reviewer {provider}/{profile} returned {cls.reason}",
            file=sys.stderr,
        )
    else:
        print(
            f"error: reviewer {provider}/{profile} produced no valid verdict ({cls.reason})",
            file=sys.stderr,
        )
        if cls.kind == "bad_review":
            _print_stderr_tail(err)
    return 2


def _format_runtime_ledger_line(
    provider: str, profile: str, cls: AttemptClassification
) -> str:
    cat = cls.category or "unusable"
    hint_sfx = (
        f"; {cls.reset_hint}"
        if cls.reset_hint and cls.reset_hint.lower() not in cls.reason.lower()
        else ""
    )
    return f"{provider}/{profile}: FAILED at runtime ({cat}: {cls.reason}{hint_sfx})"


_POOL_ENTRY_RE = re.compile(r"agy/([^:\s]+)")


def _pool_entry_reason(entry: str) -> str:
    start, end = entry.find("("), entry.rfind(")")
    if start < 0 or end <= start:
        return "other"
    words: list[str] = []
    for word in entry[start + 1 : end].split(":", 1)[0].split():
        if any(ch.isdigit() for ch in word):
            break
        words.append(word)
    return " ".join(words).strip().lower() or "other"


def summarise_skipped_ledger(entries: Sequence[str]) -> str:
    """Join the entries, with every `agy` pool profile counted under its reason."""
    items: list[str] = []
    reasons: Counter[str] = Counter()
    for entry in entries:
        match = _POOL_ENTRY_RE.match(entry)
        if match is not None and match.group(1) != "default":
            reasons[_pool_entry_reason(entry)] += 1
        else:
            items.append(entry)
    if reasons:
        total = sum(reasons.values())
        parts = ", ".join(
            f"{count} {reason}"
            for reason, count in sorted(reasons.items(), key=lambda r: (-r[1], r[0]))
        )
        noun = "profile" if total == 1 else "profiles"
        items.append(f"{total} agy pool {noun} ({parts})")
    return "; ".join(items)


def record_profile_label(provider: str, profile: str | None) -> str:
    """The `Profile` value of a tracked review record: `pool` or `default`, never a name."""
    return (
        "pool" if provider == "agy" and profile and profile != "default" else "default"
    )


def write_candidate_log(
    root: Path, kind: str, profile: str | None, ledger: Sequence[str]
) -> Path:
    """Write the profile that ran and the full candidate list to the git-ignored `build/reviews/`."""
    _ensure_build_reviews_ignored(root)
    directory = root / "build" / "reviews"
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = directory / f"{kind}_{stamp}_{os.getpid()}.candidates.log"
    lines = [f"Profile: {profile or 'default'}", *ledger]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _make_agy_pool_fetcher(
    quota_fetcher: Callable[..., Mapping[str, Any]],
    cache: dict[str, dict[str, Any]],
    preflight_quota_cache: dict[tuple[str, str | None], dict[str, Any]] | None = None,
) -> Callable[[str], Mapping[str, Any]]:
    def _fetch(profile_name: str) -> Mapping[str, Any]:
        if (
            preflight_quota_cache is not None
            and ("agy", profile_name) in preflight_quota_cache
        ):
            data = preflight_quota_cache.pop(("agy", profile_name))
        else:
            data = _call_quota_fetcher(quota_fetcher, "agy", profile_name)
        cache[profile_name] = data
        return data

    return _fetch


def _preflight_has_eligible_candidate(
    *,
    root: Path,
    args: argparse.Namespace,
    kind: str,
    real_home: Path,
    quota_cache: dict[tuple[str, str | None], dict[str, Any]],
    base_sha: str | None = None,
) -> tuple[bool, list[str], bool]:
    """Fast preflight before prechecks/worktree creation; short-circuits on first eligible candidate.

    It changes no file of the repository, but its login check may renew a stored Claude login.
    """
    providers, thresholds = _resolve_candidate_providers(root, args, kind, real_home)
    pool_mod = _pool_override if _pool_override is not None else _load_pool_module()
    quota_fetcher = (
        _quota_fetcher_override
        if _quota_fetcher_override is not None
        else _default_quota_fetcher
    )
    binary_resolver = (
        _binary_resolver_override
        if _binary_resolver_override is not None
        else resolve_cli_binary
    )
    resident_probe = (
        _resident_probe_override
        if _resident_probe_override is not None
        else getattr(pool_mod, "default_resident_probe", lambda _p: False)
    )

    active_epic = getattr(args, "epic_dir", None)
    auto_quota = bool(getattr(args, "auto_quota", False))
    cli_pinned_profile = (str(getattr(args, "profile", "") or "").strip()) or None
    cfg_agy_profile: str | None = None
    if cli_pinned_profile is None:
        cfg_agy_entry = (
            load_review_config(root, real_home=real_home)
            .get("providers", {})
            .get("agy", {})
        )
        raw_cfg_prof = cfg_agy_entry.get("profile")
        if isinstance(raw_cfg_prof, str) and raw_cfg_prof.strip():
            cfg_agy_profile = raw_cfg_prof.strip()

    partition = getattr(args, "_candidate_partition", None)
    if isinstance(partition, Mapping):
        cross_entries: list[tuple[str, str, str, str]] = list(
            partition.get("cross_entries") or []
        )
        same_entries: list[tuple[str, str, str, str]] = list(
            partition.get("same_entries") or []
        )
        unknown_skips: list[str] = list(partition.get("unknown_skips") or [])
        explicit_cli = bool(partition.get("explicit_cli", not auto_quota))
    else:
        cross_entries = [(p, m, t, "unknown") for p, m, t in providers]
        same_entries = []
        unknown_skips = []
        explicit_cli = not auto_quota

    ledger: list[str] = list(unknown_skips)

    def _cached_fetch(provider: str, profile: str | None = None) -> dict[str, Any]:
        key = (provider, profile)
        if key not in quota_cache:
            quota_cache[key] = _call_quota_fetcher(quota_fetcher, provider, profile)
        return quota_cache[key]

    def _entry_is_eligible(provider: str, model_id: str) -> bool:
        if not binary_resolver(provider):
            ledger.append(f"{provider}/default: SKIPPED (binary not found on PATH)")
            return False

        if provider != "agy":
            try:
                q_data = _cached_fetch(provider, None)
            except Exception as exc:
                ledger.append(f"{provider}/default: SKIPPED (quota check error: {exc})")
                return False
            ok, detail = evaluate_provider_quota(
                provider, q_data, thresholds=thresholds, model_id=model_id
            )
            problem = _start_problem(provider, args.timeout) if ok else None
            if ok and problem is None:
                return True
            ledger.append(f"{provider}/default: SKIPPED ({problem or detail})")
            return False

        pool_cfg = pool_mod.load_pool_config(real_home=real_home)
        host_prof = pool_mod.detect_host_profile()
        q_pool = pool_mod.agy_quota_pool_for_model(model_id)
        pool_entries = pool_cfg.get("pool") or []
        all_pool_names = {str(e["profile"]) for e in pool_entries}
        use_pool = bool(pool_entries) and (
            cli_pinned_profile is None or cli_pinned_profile in all_pool_names
        )

        if not use_pool:
            explicit_prof = cli_pinned_profile or cfg_agy_profile
            prof = explicit_prof or host_prof or "default"
            try:
                q_data = _cached_fetch("agy", prof)
            except Exception as exc:
                ledger.append(f"agy/{prof}: SKIPPED (quota check error: {exc})")
                return False
            ok, detail = evaluate_provider_quota(
                "agy", q_data, thresholds=thresholds, model_id=model_id
            )
            if ok:
                return True
            ledger.append(f"agy/{prof}: SKIPPED ({detail})")
            return False

        snap_profiles: Mapping[str, Any] = {}
        leases_path = pool_mod.leases_file_path(real_home)
        if leases_path.is_file():
            try:
                raw_doc = json.loads(leases_path.read_text(encoding="utf-8"))
                if isinstance(raw_doc, dict):
                    purge_fn = getattr(pool_mod, "_purge_stale_leases", None)
                    if callable(purge_fn):
                        purge_fn(
                            raw_doc,
                            now=datetime.now(UTC),
                            lease_ttl_seconds=float(
                                pool_cfg.get("lease_ttl_seconds", 180)
                            ),
                            current_host=socket.gethostname(),
                        )
                    if isinstance(raw_doc.get("profiles"), Mapping):
                        snap_profiles = raw_doc["profiles"]
            except (OSError, json.JSONDecodeError, ValueError):
                snap_profiles = {}

        if cli_pinned_profile is not None:
            ordered_entries = [
                e for e in pool_entries if str(e["profile"]) == cli_pinned_profile
            ]
        elif cfg_agy_profile is not None and cfg_agy_profile in all_pool_names:
            ordered_entries = [
                *[e for e in pool_entries if str(e["profile"]) == cfg_agy_profile],
                *[e for e in pool_entries if str(e["profile"]) != cfg_agy_profile],
            ]
        else:
            ordered_entries = list(pool_entries)

        now_utc = datetime.now(UTC)
        recheck_sec = float(pool_cfg.get("exhausted_recheck_seconds", 600))
        bucket_ex_fn = getattr(pool_mod, "_is_bucket_exhausted_skip", None)
        has_cap_fn = getattr(pool_mod, "_has_capacity", None)
        allow_shared_fn = getattr(pool_mod, "_entry_allows_concurrent_ag_run", None)

        for entry in ordered_entries:
            prof = str(entry["profile"])
            max_conc = int(entry.get("max_concurrent", 1))
            if max_conc <= 0:
                ledger.append(f"agy/{prof}: SKIPPED (disabled)")
                continue
            allow_shared = (
                bool(allow_shared_fn(entry, pool_cfg))
                if callable(allow_shared_fn)
                else False
            )
            is_host = host_prof is not None and prof == host_prof
            rec = snap_profiles.get(prof)
            rec_map: Mapping[str, Any] = rec if isinstance(rec, Mapping) else {}
            if callable(bucket_ex_fn):
                skip_ex, _ = bucket_ex_fn(
                    rec_map, q_pool, now=now_utc, recheck_seconds=recheck_sec
                )
                if skip_ex:
                    ledger.append(f"agy/{prof}: SKIPPED (exhausted)")
                    continue
            if callable(has_cap_fn):
                if not has_cap_fn(
                    rec_map.get("leases", []),
                    is_host_profile=is_host,
                    max_concurrent=max_conc,
                    allow_concurrent_ag_run=allow_shared,
                ):
                    ledger.append(f"agy/{prof}: SKIPPED (leased)")
                    continue
            if not is_host and not allow_shared and resident_probe(prof):
                ledger.append(f"agy/{prof}: SKIPPED (resident_process)")
                continue
            try:
                q_data = _cached_fetch("agy", prof)
            except Exception as exc:
                ledger.append(f"agy/{prof}: SKIPPED (quota check error: {exc})")
                continue
            ok, detail = evaluate_provider_quota(
                "agy", q_data, thresholds=thresholds, model_id=model_id
            )
            if ok:
                return True
            ledger.append(f"agy/{prof}: SKIPPED ({detail})")
        return False

    for provider, model_id, _t_lvl, _fam in cross_entries:
        if _entry_is_eligible(provider, model_id):
            return True, [], False

    if auto_quota and not explicit_cli:
        if bool(getattr(args, "strict_cross_family", False)) and is_load_bearing_epic(
            root,
            active_epic,
            base_sha or str(getattr(args, "base", "") or ""),
            getattr(args, "doc", None),
        ):
            for prov, _m_id, _t_lvl, fam in same_entries:
                ledger.append(
                    f"{prov}/default: SKIPPED (same-family '{fam}' fallback forbidden on load-bearing epic)"
                )
            return False, ledger, True
        for provider, model_id, _t_lvl, _fam in same_entries:
            if _entry_is_eligible(provider, model_id):
                return True, [], False

    return False, ledger, False


def _secrets_note(removed: int | None, cache_mounts: Sequence[str]) -> str:
    """The text of the `Secrets` line of a record: what left the review copy by name, and what the strip did not search.

    The places are the names of the copied cache folders, without the names that the strip knows; no file name
    and no value of a secret stands in it.
    """
    if removed is None:
        return "none copied"
    box = _load_reviewer_sandbox()
    places = sorted(
        mount
        for mount in cache_mounts
        if not any(box.is_secret_name(part) for part in Path(mount).parts)
    )
    unsearched = ", ".join([*places, "files and output of the checks"])
    return f"{removed} removed by name; not searched: {unsearched}"


def _run_with_candidate_exhaustion(
    *,
    root: Path,
    args: argparse.Namespace,
    sha: str,
    kind: str,
    target_slug: str,
    build_prompt: Callable[[str, str], str],
    extra_round_meta: dict[str, str] | None = None,
    pass_label: str = "review",
    adhoc_title_prefix: str | None = None,
    classify: Callable[[int | None, str, str, Sequence[str]], AttemptClassification]
    | None = None,
    finish: Callable[..., int] | None = None,
    continue_on_defect: bool = False,
    exec_root: Path | None = None,
    cache_mounts: tuple[str, ...] = (),
    active_proc_holder: list[subprocess.Popen[Any] | None] | None = None,
    preflight_quota_cache: dict[tuple[str, str | None], dict[str, Any]] | None = None,
    base_sha: str | None = None,
    removed_secrets: int | None = None,
) -> int:
    real_home = Path(_load_persona_config_module().get_real_home())
    providers, thresholds = _resolve_candidate_providers(root, args, kind, real_home)
    pool_mod = _pool_override if _pool_override is not None else _load_pool_module()
    quota_fetcher = (
        _quota_fetcher_override
        if _quota_fetcher_override is not None
        else _default_quota_fetcher
    )
    binary_resolver = (
        _binary_resolver_override
        if _binary_resolver_override is not None
        else resolve_cli_binary
    )

    exec_cwd = exec_root if exec_root is not None else root
    is_detached = exec_cwd.resolve() != root.resolve()
    local_proc_holder: list[subprocess.Popen[Any] | None] = [None]
    proc_holder = (
        active_proc_holder if active_proc_holder is not None else local_proc_holder
    )
    active_epic = getattr(args, "epic_dir", None)
    auto_quota = bool(getattr(args, "auto_quota", False))
    cli_pinned_profile = (str(getattr(args, "profile", "") or "").strip()) or None
    cfg_agy_profile: str | None = None
    if cli_pinned_profile is None:
        cfg_agy_entry = (
            load_review_config(root, real_home=real_home)
            .get("providers", {})
            .get("agy", {})
        )
        raw_cfg_prof = cfg_agy_entry.get("profile")
        if isinstance(raw_cfg_prof, str) and raw_cfg_prof.strip():
            cfg_agy_profile = raw_cfg_prof.strip()
    max_rounds = getattr(args, "max_rounds", None) or resolve_effective_max_rounds(
        root, kind, None
    )
    partition = getattr(args, "_candidate_partition", None)
    if isinstance(partition, Mapping):
        cross_entries: list[tuple[str, str, str, str]] = list(
            partition.get("cross_entries") or []
        )
        same_entries: list[tuple[str, str, str, str]] = list(
            partition.get("same_entries") or []
        )
        unknown_skips: list[str] = list(partition.get("unknown_skips") or [])
        deferred_notes: list[tuple[int, str]] = list(
            partition.get("deferred_notes") or []
        )
        excluded_fams: list[str] = list(partition.get("excluded_fams") or [])
        orig_order: list[str] = list(partition.get("order") or [])
        explicit_cli = bool(partition.get("explicit_cli", not auto_quota))
    else:
        cross_entries = [(p, m, t, "unknown") for p, m, t in providers]
        same_entries = []
        unknown_skips = []
        deferred_notes = []
        excluded_fams = []
        orig_order = [p for p, _, _ in providers]
        explicit_cli = not auto_quota

    ledger: list[str] = list(unknown_skips)
    authors = _author_families_of(args)
    verdict_routing_meta: dict[str, str] = {}
    skipped_full: list[str] = []
    attempt_num = 0
    copy_used = False

    def _renew_used_copy() -> None:
        """Replace the review copy that a sandboxed reviewer without a verdict used, before the next one starts.

        What that reviewer left in a cache or in an ignored file shows no change, and `git clean` keeps it, so the
        copy is replaced and not cleaned: same path, new caches, new strip.
        """
        nonlocal copy_used, removed_secrets, cache_mounts
        if not copy_used:
            return
        try:
            cache_mounts = proof_workspace.renew_review_worktree(
                root, exec_cwd, sha, seed_caches=removed_secrets is not None
            )
            if removed_secrets is not None:
                removed_secrets = _load_reviewer_sandbox().remove_secrets(exec_cwd)
        except (OSError, subprocess.CalledProcessError, RuntimeError) as exc:
            raise proof_workspace.ProofBlocked(
                f"no fresh copy for the next reviewer: {type(exc).__name__}"
            ) from exc
        copy_used = False

    def _fetch_quota_cached(
        provider: str, profile: str | None = None
    ) -> dict[str, Any]:
        if (
            preflight_quota_cache is not None
            and (provider, profile) in preflight_quota_cache
        ):
            return preflight_quota_cache.pop((provider, profile))
        return _call_quota_fetcher(quota_fetcher, provider, profile)

    def _make_live_log_path(attempt_idx: int, provider: str, profile: str) -> Path:
        _ensure_build_reviews_ignored(root)
        safe_slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", target_slug).strip("_") or "review"
        safe_prof = re.sub(r"[^A-Za-z0-9_.-]+", "_", profile).strip("_") or "default"
        live_dir = root / "build" / "reviews"
        live_dir.mkdir(parents=True, exist_ok=True)
        return (
            live_dir
            / f"{safe_slug}_{kind}_attempt{attempt_idx}_{provider}_{safe_prof}_{sha[:7]}_p{os.getpid()}.live.log"
        )

    def _timeout_detail(cls: AttemptClassification) -> str:
        if cls.reason and cls.reason != "timed out":
            return cls.reason
        return f"timed out after {args.timeout}s"

    def _runtime_failure_detail(cls: AttemptClassification) -> str:
        return _timeout_detail(cls) if cls.kind == "timeout" else cls.reason

    def _handle_tree_modified_rotation(
        provider: str,
        prof_label: str,
        out: str,
        err: str,
        code: int | None,
        cls: AttemptClassification,
    ) -> None:
        _write_attempt_raw_log(
            root,
            target_slug,
            kind,
            attempt_num,
            provider,
            prof_label,
            sha,
            out,
            err,
            code,
            args.timeout,
            f"discarded: {cls.reason}",
        )
        if is_detached:
            proof_workspace.reset_detached_worktree(exec_cwd, sha, cache_mounts)
        tree_paths = cls.reason.removeprefix("tree modified").strip().strip("()")
        tree_detail = f"tree modified: {tree_paths}" if tree_paths else "tree modified"
        ledger.append(f"{provider}/{prof_label}: SKIPPED ({tree_detail})")

    def _finish_verdict(
        provider: str,
        profile: str,
        model_id: str,
        thinking_level: str,
        code: int | None,
        out: str,
        err: str,
        prompt: str,
        cls: AttemptClassification,
    ) -> int:
        args.cli = provider
        args.model = model_id
        args.thinking_level = thinking_level
        if adhoc_title_prefix is not None:
            parsed_merged, _ = parse_merged_verdict(
                out, cls.verdict or "PASS", cls.findings
            )
            pos_val = (
                str(parsed_merged["position"])
                if parsed_merged is not None
                else ("concerns" if cls.findings else "approve")
            )
            obj_val = (
                re.sub(
                    r"\s+",
                    " ",
                    str(parsed_merged["strongest_objection"]).strip(),
                )
                or "none"
                if parsed_merged is not None
                else "none"
            )
            risks_val = (
                list(parsed_merged["top_risks"])
                if parsed_merged is not None
                else ["none"]
            )
            skipped_items = list(skipped_full) if skipped_full else list(ledger)
            return _stream_adhoc_verdict(
                root=root,
                sha=sha,
                title_prefix=adhoc_title_prefix,
                provider=provider,
                profile=profile,
                model_id=model_id,
                thinking_level=thinking_level,
                verdict=cls.verdict or "PASS",
                findings=cls.findings,
                target_slug=target_slug,
                kind=kind,
                out=out,
                err=err,
                position=pos_val,
                strongest_objection=obj_val,
                top_risks=risks_val,
                skipped_ledger=skipped_items,
            )
        merged_extra = {
            "Profile": record_profile_label(provider, profile),
            **verdict_routing_meta,
            **(extra_round_meta or {}),
        }
        with contextlib.suppress(OSError):
            write_candidate_log(root, kind, profile, skipped_full or ledger)
        return record_round(
            root,
            args,
            sha,
            [Pass(pass_label, code, out, err, prompt)],
            [],
            merged_extra,
        )

    def classify_attempt(
        code: int | None,
        out: str,
        err: str,
        changed: Sequence[str],
        provider: str,
    ) -> AttemptClassification:
        # A hook is built for one candidate and knows its provider.
        if classify is not None:
            return classify(code, out, err, changed)
        return classify_review_attempt(code, out, err, changed, provider=provider)

    finish_attempt = finish or _finish_verdict

    def _populate_verdict_meta(
        provider: str, family: str, *, is_same_family_fallback: bool
    ) -> None:
        verdict_routing_meta.clear()
        if explicit_cli:
            fam_val = (
                f"{family} (same-family)"
                if (family in excluded_fams or family == "unknown")
                else family
            )
            skipped_items = list(ledger)
        elif is_same_family_fallback:
            fam_val = f"{family} (same-family fallback)"
            skipped_items = list(ledger)
        else:
            fam_val = family
            winner_idx = (
                orig_order.index(provider)
                if provider in orig_order
                else len(orig_order)
            )
            earlier_deferred = [
                note for idx, note in deferred_notes if idx < winner_idx
            ]
            skipped_items = [*earlier_deferred, *ledger]
        verdict_routing_meta["Family"] = fam_val
        verdict_routing_meta["Sandbox"] = _load_reviewer_sandbox().record(
            provider, os.environ
        )
        verdict_routing_meta["Secrets"] = _secrets_note(removed_secrets, cache_mounts)
        skipped_full[:] = skipped_items
        if skipped_items:
            verdict_routing_meta["Skipped"] = summarise_skipped_ledger(skipped_items)

    def _stop_or_continue(
        cls: AttemptClassification,
        *,
        provider: str,
        profile: str,
        out: str,
        err: str,
        code: int | None,
    ) -> int:
        if continue_on_defect and cls.kind != "tree_modified":
            _write_attempt_raw_log(
                root,
                target_slug,
                kind,
                attempt_num,
                provider,
                profile,
                sha,
                out,
                err,
                code,
                args.timeout,
                f"rejected ({cls.kind}: {cls.reason})",
            )
            print(
                f"reviewer {provider}/{profile} gave no usable reply ({cls.reason})",
                file=sys.stderr,
            )
            if cls.kind == "bad_review":
                _print_stderr_tail(err)
            return EXIT_CANDIDATES_EXHAUSTED
        return _handle_stopping_defect(
            cls,
            root=root,
            target_slug=target_slug,
            kind=kind,
            attempt_num=attempt_num,
            provider=provider,
            profile=profile,
            sha=sha,
            out=out,
            err=err,
            code=code,
            timeout=args.timeout,
        )

    warned_chosen: list[str] = []

    def _warn_chosen_reviewer(provider: str, family: str) -> None:
        """Before the first start of a reviewer of `--cli` or of the last round: say that its family may not review."""
        if warned_chosen:
            return
        if explicit_cli and authors is not None and family in excluded_fams:
            warned_chosen.append(provider)
            # Only a review of an epic writes a record that could name the family.
            recorded = (
                "; the review is recorded as (same-family)"
                if adhoc_title_prefix is None
                else ""
            )
            print(
                f"warning: {provider} is of the excluded family {family} "
                f"({'; '.join(authors.sources[family])}){recorded}",
                file=sys.stderr,
            )

    def _try_candidate_entry(
        provider: str,
        model_id: str,
        thinking_level: str,
        family: str,
        *,
        is_same_family_fallback: bool,
    ) -> int | None:
        nonlocal attempt_num, copy_used
        if not binary_resolver(provider):
            ledger.append(f"{provider}/default: SKIPPED (binary not found on PATH)")
            return None

        if provider != "agy":
            try:
                q_data = _fetch_quota_cached(provider, None)
            except Exception as exc:
                ledger.append(f"{provider}/default: SKIPPED (quota check error: {exc})")
                return None
            ok, detail = evaluate_provider_quota(
                provider, q_data, thresholds=thresholds, model_id=model_id
            )
            if not ok:
                ledger.append(f"{provider}/default: SKIPPED ({detail})")
                return None
            problem = _start_problem(provider, args.timeout)
            if problem is not None:
                ledger.append(f"{provider}/default: SKIPPED ({problem})")
                return None

            if is_same_family_fallback:
                print(
                    f"warning: all cross-family review candidates exhausted; "
                    f"falling back to same-family {provider}/default ({family})",
                    file=sys.stderr,
                )
            _warn_chosen_reviewer(provider, family)

            attempt_num += 1
            args.cli = provider
            args.model = model_id
            args.thinking_level = thinking_level
            _renew_used_copy()
            if active_epic:
                _emit_review_heartbeat(
                    root,
                    active_epic,
                    kind=kind,
                    phase="reviewing",
                    round_num=_completed_rounds_count(root, active_epic, kind) + 1,
                    max_rounds=max_rounds,
                    cli=provider,
                    model=effective_model(provider, model_id),
                )
            prompt = build_prompt(provider, model_id)
            before = status_lines(exec_cwd, active_epic)
            before_vscode = snapshot_vscode_settings(exec_cwd)
            live_log_path = _make_live_log_path(attempt_num, provider, "default")
            started: list[bool] = []
            code, out, err, _skip = _execute_candidate(
                provider=provider,
                profile="default",
                model_id=model_id,
                thinking_level=thinking_level,
                via_ag_run=False,
                owner_id=None,
                pool_mod=pool_mod,
                pool_cfg=None,
                real_home=real_home,
                root=exec_cwd,
                timeout=args.timeout,
                prompt=prompt,
                idle_timeout=getattr(args, "idle_timeout", None),
                live_log_path=live_log_path,
                startup_idle_timeout=getattr(args, "startup_idle_timeout", None),
                active_proc_holder=proc_holder,
                started=started,
            )
            copy_used = (
                bool(started)
                and is_detached
                and provider in _load_reviewer_sandbox().COVERED
                and (exec_cwd / proof_workspace.REVIEW_WORKTREE_MARKER).is_file()
            )
            changed = tree_changes(
                exec_cwd,
                before,
                sha,
                before_vscode_settings=before_vscode,
                active_epic=active_epic,
            )
            cls = classify_attempt(code, out, err, changed, provider)
            if cls.kind == "verdict":
                _populate_verdict_meta(
                    provider, family, is_same_family_fallback=is_same_family_fallback
                )
                return finish_attempt(
                    provider,
                    "default",
                    model_id,
                    thinking_level,
                    code,
                    out,
                    err,
                    prompt,
                    cls,
                )
            if cls.kind == "tree_modified" and auto_quota:
                _handle_tree_modified_rotation(provider, "default", out, err, code, cls)
                return None
            if cls.kind == "profile_unusable":
                _write_attempt_raw_log(
                    root,
                    target_slug,
                    kind,
                    attempt_num,
                    provider,
                    "default",
                    sha,
                    out,
                    err,
                    code,
                    args.timeout,
                    f"profile_unusable ({cls.category}: {cls.reason})",
                )
                ledger.append(_format_runtime_ledger_line(provider, "default", cls))
                return None
            if cls.kind in ("timeout", "permission_denied_plan_mode") and auto_quota:
                t_detail = _runtime_failure_detail(cls)
                _write_attempt_raw_log(
                    root,
                    target_slug,
                    kind,
                    attempt_num,
                    provider,
                    "default",
                    sha,
                    out,
                    err,
                    code,
                    args.timeout,
                    f"{cls.kind}: {t_detail}",
                )
                ledger.append(
                    f"{provider}/default: FAILED at runtime ({cls.kind}: {t_detail})"
                )
                return None
            return _stop_or_continue(
                cls,
                provider=provider,
                profile="default",
                out=out,
                err=err,
                code=code,
            )

        # provider == "agy"
        pool_cfg = pool_mod.load_pool_config(real_home=real_home)
        host_prof = pool_mod.detect_host_profile()
        q_pool = pool_mod.agy_quota_pool_for_model(model_id)

        pool_entries = pool_cfg.get("pool") or []
        all_pool_names = {str(e["profile"]) for e in pool_entries}
        use_pool_for_agy = bool(pool_entries) and (
            cli_pinned_profile is None or cli_pinned_profile in all_pool_names
        )

        if use_pool_for_agy:
            tried_agy_profiles: set[str] = set()
            recorded_agy_skips: set[str] = set()
            fetched_agy_quotas: dict[str, dict[str, Any]] = {}
            agy_fetcher = _make_agy_pool_fetcher(
                quota_fetcher, fetched_agy_quotas, preflight_quota_cache
            )
            preferred_tried = False
            while True:
                attempt_owner_id = f"review-{os.getpid()}-{uuid.uuid4().hex[:12]}"
                owner = {
                    "owner_id": attempt_owner_id,
                    "repo": root.name,
                    "epic": active_epic or target_slug,
                    "task": f"{kind}-review",
                    "role": "orchestrator",
                }
                preferring_cfg_now = False
                if cli_pinned_profile is not None:
                    eff_excluded = (
                        all_pool_names - {cli_pinned_profile}
                    ) | tried_agy_profiles
                elif (
                    not preferred_tried
                    and cfg_agy_profile is not None
                    and cfg_agy_profile in all_pool_names
                    and cfg_agy_profile not in tried_agy_profiles
                ):
                    preferring_cfg_now = True
                    eff_excluded = (
                        all_pool_names - {cfg_agy_profile}
                    ) | tried_agy_profiles
                else:
                    eff_excluded = set(tried_agy_profiles)

                need_release = True
                try:
                    acq = pool_mod.acquire(
                        owner,
                        real_home=real_home,
                        host_profile=host_prof,
                        quota_pool=q_pool,
                        thresholds=thresholds,
                        fetcher=agy_fetcher,
                        resident_probe=_resident_probe_override,
                        wait_seconds=0,
                        exclude_profiles=eff_excluded,
                        required_model=model_id,
                        selection_strategy="max_headroom",
                    )
                    for s_prof, s_why in acq.skipped.items():
                        if s_why == "excluded" or s_prof in recorded_agy_skips:
                            continue
                        recorded_agy_skips.add(s_prof)
                        if s_why == "model_not_offered":
                            _, offer_msg = pool_mod.agy_profile_offers_model(
                                fetched_agy_quotas.get(s_prof), model_id
                            )
                            skip_detail = offer_msg or f"model {model_id} not offered"
                        elif s_why == "quota" and s_prof in fetched_agy_quotas:
                            _, q_detail = evaluate_provider_quota(
                                "agy",
                                fetched_agy_quotas[s_prof],
                                thresholds=thresholds,
                                model_id=model_id,
                            )
                            skip_detail = (
                                q_detail
                                if q_detail.startswith("quota:")
                                else f"quota: {q_detail}"
                            )
                        else:
                            skip_detail = s_why
                        ledger.append(f"agy/{s_prof}: SKIPPED ({skip_detail})")

                    if acq.profile is None:
                        need_release = False
                        if preferring_cfg_now and cfg_agy_profile is not None:
                            preferred_tried = True
                            tried_agy_profiles.add(cfg_agy_profile)
                            continue
                        break
                    if preferring_cfg_now:
                        preferred_tried = True

                    prof = str(acq.profile)
                    if is_same_family_fallback:
                        print(
                            f"warning: all cross-family review candidates exhausted; "
                            f"falling back to same-family agy/{prof} ({family})",
                            file=sys.stderr,
                        )
                    _warn_chosen_reviewer("agy", family)
                    args.cli = "agy"
                    args.model = model_id
                    args.thinking_level = thinking_level
                    _renew_used_copy()
                    if active_epic:
                        _emit_review_heartbeat(
                            root,
                            active_epic,
                            kind=kind,
                            phase="reviewing",
                            round_num=_completed_rounds_count(root, active_epic, kind)
                            + 1,
                            max_rounds=max_rounds,
                            cli="agy",
                            model=effective_model("agy", model_id),
                        )
                    prompt = build_prompt("agy", model_id)
                    before = status_lines(exec_cwd, active_epic)
                    before_vscode = snapshot_vscode_settings(exec_cwd)
                    live_log_path = _make_live_log_path(attempt_num + 1, "agy", prof)
                    code, out, err, preflight_skip = _execute_candidate(
                        provider="agy",
                        profile=prof,
                        model_id=model_id,
                        thinking_level=thinking_level,
                        via_ag_run=bool(acq.via_ag_run),
                        owner_id=acq.owner_id,
                        pool_mod=pool_mod,
                        pool_cfg=pool_cfg,
                        real_home=real_home,
                        root=exec_cwd,
                        timeout=args.timeout,
                        prompt=prompt,
                        idle_timeout=getattr(args, "idle_timeout", None),
                        live_log_path=live_log_path,
                        startup_idle_timeout=getattr(
                            args, "startup_idle_timeout", None
                        ),
                        active_proc_holder=proc_holder,
                    )
                    need_release = False
                finally:
                    if need_release:
                        with contextlib.suppress(Exception):
                            pool_mod.release(attempt_owner_id, real_home=real_home)

                if preflight_skip is not None:
                    tried_agy_profiles.add(prof)
                    recorded_agy_skips.add(prof)
                    ledger.append(f"agy/{prof}: SKIPPED ({preflight_skip})")
                    continue

                attempt_num += 1
                changed = tree_changes(
                    exec_cwd,
                    before,
                    sha,
                    before_vscode_settings=before_vscode,
                    active_epic=active_epic,
                )
                cls = classify_attempt(code, out, err, changed, "agy")
                if cls.kind == "verdict":
                    _populate_verdict_meta(
                        "agy", family, is_same_family_fallback=is_same_family_fallback
                    )
                    return finish_attempt(
                        "agy",
                        prof,
                        model_id,
                        thinking_level,
                        code,
                        out,
                        err,
                        prompt,
                        cls,
                    )
                if cls.kind == "tree_modified" and auto_quota:
                    tried_agy_profiles.add(prof)
                    recorded_agy_skips.add(prof)
                    _handle_tree_modified_rotation("agy", prof, out, err, code, cls)
                    continue
                if cls.kind == "profile_unusable":
                    tried_agy_profiles.add(prof)
                    recorded_agy_skips.add(prof)
                    _write_attempt_raw_log(
                        root,
                        target_slug,
                        kind,
                        attempt_num,
                        "agy",
                        prof,
                        sha,
                        out,
                        err,
                        code,
                        args.timeout,
                        f"profile_unusable ({cls.category}: {cls.reason})",
                    )
                    ledger.append(_format_runtime_ledger_line("agy", prof, cls))
                    if cls.category == "quota":
                        pool_mod.mark_exhausted(
                            prof,
                            until=_parse_reset_until(cls.reset_hint),
                            reason=f"quota:{q_pool}",
                            real_home=real_home,
                            quota_pool=q_pool,
                        )
                    elif cls.category == "disabled":
                        pool_mod.mark_exhausted(
                            prof,
                            reason="status:DISABLED",
                            real_home=real_home,
                        )
                    elif cls.category == "auth":
                        pool_mod.mark_exhausted(
                            prof,
                            reason="status:AUTH_NEEDED",
                            real_home=real_home,
                        )
                    elif cls.category == "binary_missing":
                        break
                    continue
                if (
                    cls.kind in ("timeout", "permission_denied_plan_mode")
                    and auto_quota
                ):
                    tried_agy_profiles.add(prof)
                    recorded_agy_skips.add(prof)
                    t_detail = _runtime_failure_detail(cls)
                    _write_attempt_raw_log(
                        root,
                        target_slug,
                        kind,
                        attempt_num,
                        "agy",
                        prof,
                        sha,
                        out,
                        err,
                        code,
                        args.timeout,
                        f"{cls.kind}: {t_detail}",
                    )
                    ledger.append(
                        f"agy/{prof}: FAILED at runtime ({cls.kind}: {t_detail})"
                    )
                    continue
                return _stop_or_continue(
                    cls,
                    provider="agy",
                    profile=prof,
                    out=out,
                    err=err,
                    code=code,
                )
            return None

        explicit_prof = cli_pinned_profile or cfg_agy_profile
        prof = explicit_prof or host_prof or "default"
        use_ag_run = bool(explicit_prof and prof not in (host_prof, "default"))
        try:
            q_data = _fetch_quota_cached("agy", prof)
        except Exception as exc:
            ledger.append(f"agy/{prof}: SKIPPED (quota check error: {exc})")
            return None
        ok, detail = evaluate_provider_quota(
            "agy", q_data, thresholds=thresholds, model_id=model_id
        )
        if not ok:
            ledger.append(f"agy/{prof}: SKIPPED ({detail})")
            return None

        if is_same_family_fallback:
            print(
                f"warning: all cross-family review candidates exhausted; "
                f"falling back to same-family agy/{prof} ({family})",
                file=sys.stderr,
            )
        _warn_chosen_reviewer("agy", family)

        attempt_num += 1
        args.cli = "agy"
        args.model = model_id
        args.thinking_level = thinking_level
        _renew_used_copy()
        if active_epic:
            _emit_review_heartbeat(
                root,
                active_epic,
                kind=kind,
                phase="reviewing",
                round_num=_completed_rounds_count(root, active_epic, kind) + 1,
                max_rounds=max_rounds,
                cli="agy",
                model=effective_model("agy", model_id),
            )
        prompt = build_prompt("agy", model_id)
        before = status_lines(exec_cwd, active_epic)
        before_vscode = snapshot_vscode_settings(exec_cwd)
        live_log_path = _make_live_log_path(attempt_num, "agy", prof)
        code, out, err, preflight_skip = _execute_candidate(
            provider="agy",
            profile=prof,
            model_id=model_id,
            thinking_level=thinking_level,
            via_ag_run=use_ag_run,
            owner_id=None,
            pool_mod=pool_mod,
            pool_cfg=pool_cfg,
            real_home=real_home,
            root=exec_cwd,
            timeout=args.timeout,
            prompt=prompt,
            idle_timeout=getattr(args, "idle_timeout", None),
            live_log_path=live_log_path,
            startup_idle_timeout=getattr(args, "startup_idle_timeout", None),
            active_proc_holder=proc_holder,
        )
        if preflight_skip is not None:
            ledger.append(f"agy/{prof}: SKIPPED ({preflight_skip})")
            return None
        changed = tree_changes(
            exec_cwd,
            before,
            sha,
            before_vscode_settings=before_vscode,
            active_epic=active_epic,
        )
        cls = classify_attempt(code, out, err, changed, "agy")
        if cls.kind == "verdict":
            _populate_verdict_meta(
                "agy", family, is_same_family_fallback=is_same_family_fallback
            )
            return finish_attempt(
                "agy",
                prof,
                model_id,
                thinking_level,
                code,
                out,
                err,
                prompt,
                cls,
            )
        if cls.kind == "tree_modified" and auto_quota:
            _handle_tree_modified_rotation("agy", prof, out, err, code, cls)
            return None
        if cls.kind == "profile_unusable":
            _write_attempt_raw_log(
                root,
                target_slug,
                kind,
                attempt_num,
                "agy",
                prof,
                sha,
                out,
                err,
                code,
                args.timeout,
                f"profile_unusable ({cls.category}: {cls.reason})",
            )
            ledger.append(_format_runtime_ledger_line("agy", prof, cls))
            return None
        if cls.kind in ("timeout", "permission_denied_plan_mode") and auto_quota:
            t_detail = _runtime_failure_detail(cls)
            _write_attempt_raw_log(
                root,
                target_slug,
                kind,
                attempt_num,
                "agy",
                prof,
                sha,
                out,
                err,
                code,
                args.timeout,
                f"{cls.kind}: {t_detail}",
            )
            ledger.append(f"agy/{prof}: FAILED at runtime ({cls.kind}: {t_detail})")
            return None
        return _stop_or_continue(
            cls,
            provider="agy",
            profile=prof,
            out=out,
            err=err,
            code=code,
        )

    guard_cm: contextlib.AbstractContextManager[Any] = (
        contextlib.nullcontext()
        if active_proc_holder is not None
        else _review_signal_teardown_guard(proc_holder)
    )
    with guard_cm:
        for provider, model_id, thinking_level, family in cross_entries:
            rc = _try_candidate_entry(
                provider,
                model_id,
                thinking_level,
                family,
                is_same_family_fallback=False,
            )
            if rc is not None:
                return rc

        if auto_quota and not explicit_cli:
            if bool(
                getattr(args, "strict_cross_family", False)
            ) and is_load_bearing_epic(
                exec_cwd,
                active_epic,
                base_sha or str(getattr(args, "base", "") or ""),
                getattr(args, "doc", None),
            ):
                for prov, _m_id, _t_lvl, fam in same_entries:
                    ledger.append(
                        f"{prov}/default: SKIPPED (same-family '{fam}' fallback forbidden on load-bearing epic)"
                    )
                print(
                    "error: all cross-family review provider/profile candidates exhausted on load-bearing epic (same-family fallback forbidden):",
                    file=sys.stderr,
                )
                for item in _exhaustion_list(args, ledger):
                    print(f"  - {item}", file=sys.stderr)
                return EXIT_CANDIDATES_EXHAUSTED
            if same_entries and is_load_bearing_epic(
                exec_cwd,
                active_epic,
                base_sha or str(getattr(args, "base", "") or ""),
                getattr(args, "doc", None),
            ):
                print(
                    "warning: all cross-family review candidates exhausted on load-bearing epic; "
                    "falling back to same-family provider (pass --strict-cross-family to fail closed)",
                    file=sys.stderr,
                )
            for provider, model_id, thinking_level, family in same_entries:
                rc = _try_candidate_entry(
                    provider,
                    model_id,
                    thinking_level,
                    family,
                    is_same_family_fallback=True,
                )
                if rc is not None:
                    return rc

    print(
        "notice: this critic candidate produced no record:"
        if continue_on_defect
        else "error: all review provider/profile candidates exhausted (0 verdicts produced):",
        file=sys.stderr,
    )
    for item in ledger if continue_on_defect else _exhaustion_list(args, ledger):
        print(f"  - {item}", file=sys.stderr)
    return EXIT_CANDIDATES_EXHAUSTED


def _resolve_commit_ref(
    root: Path,
    ref: str,
    *,
    default_head_sha: str | None = None,
) -> str:
    """Resolve a git ref/rev expression to an immutable 40-char commit SHA."""
    token = ref.strip()
    if default_head_sha and token.startswith("HEAD"):
        if len(token) == 4 or token[4] in ("^", "~", "@"):
            token = f"{default_head_sha}{token[4:]}"
    try:
        return (
            git_run(root, "rev-parse", "--verify", f"{token}^{{commit}}")
            .decode("utf-8", "replace")
            .strip()
        )
    except ContractError:
        return (
            git_run(root, "rev-parse", "--verify", token)
            .decode("utf-8", "replace")
            .strip()
        )


def _resolve_immutable_commit_spec(
    root: Path,
    base_sha: str,
    sha: str,
    commits: str | None = None,
) -> str:
    """Resolve a `--base` / `--commits` range into immutable 40-char SHA endpoints."""
    if not commits:
        return f"{base_sha}...{sha}"
    raw = commits.strip()
    if "..." in raw:
        left, right = raw.split("...", 1)
        left_sha = _resolve_commit_ref(
            root, left.strip() or "HEAD", default_head_sha=sha
        )
        right_sha = _resolve_commit_ref(
            root, right.strip() or "HEAD", default_head_sha=sha
        )
        return f"{left_sha}...{right_sha}"
    if ".." in raw:
        left, right = raw.split("..", 1)
        left_sha = _resolve_commit_ref(
            root, left.strip() or "HEAD", default_head_sha=sha
        )
        right_sha = _resolve_commit_ref(
            root, right.strip() or "HEAD", default_head_sha=sha
        )
        return f"{left_sha}..{right_sha}"
    return _resolve_commit_ref(root, raw, default_head_sha=sha)


def _resolve_standalone_doc_path(
    snap_root: Path,
    doc_arg: str,
    *,
    source_root: Path | None = None,
) -> tuple[Path, bool, str]:
    """Map `--doc` into `snap_root` when repo-local; otherwise return the external path.

    Returns `(target_path, is_repo_local, display_label)`.
    """
    resolved_src = (source_root if source_root is not None else snap_root).resolve()
    raw_path = Path(doc_arg)
    candidate_in_src = (
        raw_path.resolve()
        if raw_path.is_absolute()
        else (resolved_src / raw_path).resolve()
    )
    try:
        rel_doc = candidate_in_src.relative_to(resolved_src)
    except ValueError:
        return candidate_in_src, False, doc_arg
    return snap_root / rel_doc, True, rel_doc.as_posix()


def _validate_standalone_doc(
    root: Path,
    doc_arg: str,
    *,
    source_root: Path | None = None,
) -> tuple[Path, str] | None:
    doc_path, is_repo_local, _label = _resolve_standalone_doc_path(
        root, doc_arg, source_root=source_root
    )
    if is_repo_local and not root.is_dir():
        print(
            f"error: document snapshot root does not exist: {doc_arg}",
            file=sys.stderr,
        )
        return None
    if not doc_path.is_file():
        print(f"error: document path not found: {doc_arg}", file=sys.stderr)
        return None
    content = doc_path.read_text(encoding="utf-8")
    if not content.strip() or not re.search(r"^#+\s+\S+", content, re.MULTILINE):
        print(
            f"error: document has invalid structure or missing headings: {doc_arg}",
            file=sys.stderr,
        )
        return None
    return doc_path, content


def run_principal_doc(
    root: Path,
    args: argparse.Namespace,
    sha: str,
    *,
    snapshot_root: Path | None = None,
    cache_mounts: tuple[str, ...] = (),
    active_proc_holder: list[subprocess.Popen[Any] | None] | None = None,
    preflight_quota_cache: dict[tuple[str, str | None], dict[str, Any]] | None = None,
    base_sha: str | None = None,
    doc_snapshot: tuple[Path, str] | None = None,
) -> int:
    snap_root = snapshot_root if snapshot_root is not None else root
    _mapped_path, is_repo_local, display_label = _resolve_standalone_doc_path(
        snap_root, args.doc, source_root=root
    )
    if is_repo_local:
        validated = _validate_standalone_doc(snap_root, args.doc, source_root=root)
        if validated is None:
            return 2
        _doc_path, content = validated
    elif doc_snapshot is not None:
        _doc_path, content = doc_snapshot
    else:
        validated = _validate_standalone_doc(snap_root, args.doc, source_root=root)
        if validated is None:
            return 2
        _doc_path, content = validated

    eff_base_sha = base_sha or _resolve_commit_ref(
        snap_root, args.base, default_head_sha=sha
    )
    readiness_output = "N/A (Ad-hoc review of standalone document)"
    template_text = principal_prompt_path().read_text(encoding="utf-8")
    rules_text = principal_rules_path().read_text(encoding="utf-8").strip()
    dev_note = getattr(args, "developer_note", None)

    @contextlib.contextmanager
    def _external_doc_snapshot_cm() -> Iterator[str]:
        if is_repo_local:
            yield f"- `{display_label}`\n\nDocument content:\n\n```markdown\n{content}\n```"
            return
        with tempfile.TemporaryDirectory(prefix="d3nexus-doc-snap-") as tmp_dir:
            snap_file = Path(tmp_dir) / (_doc_path.name or "document.md")
            snap_file.write_text(content, encoding="utf-8")
            with contextlib.suppress(OSError):
                os.chmod(snap_file, 0o444)
            try:
                yield (
                    f"- `{snap_file}` (snapshot of `{args.doc}`)\n\n"
                    f"Document content:\n\n```markdown\n{content}\n```"
                )
            finally:
                with contextlib.suppress(OSError):
                    os.chmod(snap_file, 0o600)

    with _external_doc_snapshot_cm() as artefacts:

        def _build_prompt(_provider: str, _model_id: str) -> str:
            rendered = Template(template_text).safe_substitute(
                rules=rules_text,
                sha=sha,
                base=args.base,
                base_sha=eff_base_sha,
                epic_dir=display_label if is_repo_local else args.doc,
                artefacts=artefacts,
                readiness_output=readiness_output,
            )
            return _append_developer_note(rendered, dev_note)

        return _run_with_candidate_exhaustion(
            root=root,
            args=args,
            sha=sha,
            kind="principal",
            target_slug=Path(args.doc).stem or "doc",
            build_prompt=_build_prompt,
            pass_label="principal",
            adhoc_title_prefix=f"Principal Review Triage: {args.doc}",
            exec_root=snap_root,
            cache_mounts=cache_mounts,
            active_proc_holder=active_proc_holder,
            preflight_quota_cache=preflight_quota_cache,
            base_sha=eff_base_sha,
        )


_DELTA_UNSET: Any = object()


@dataclass(frozen=True)
class _DeltaInputs:
    completed: list[tuple[int, list[str]]]
    number: int
    lines: list[str]
    prev_sha: str
    diff: str
    source: str
    diff_over_limit: bool = False
    diff_command: str = ""
    diff_lines: int = 0
    diff_limit: int = MAX_DIFF_LINES


def _precompute_delta_inputs(
    root: Path,
    args: argparse.Namespace,
    sha: str,
    kind: str = "principal",
    *,
    history_root: Path | None = None,
) -> _DeltaInputs | None:
    if getattr(args, "full", False):
        return None
    name, _ = review_file(kind)
    hist_root = history_root if history_root is not None else root
    path = hist_root / ".devtool" / "epic" / args.epic_dir / name
    if not path.exists():
        return None
    all_rounds = rounds_in(path.read_text(encoding="utf-8"))
    completed = [
        (n, lines)
        for n, lines in all_rounds
        if "- **Status**: completed" in metadata(lines)
    ]
    if not completed:
        return None
    number, lines = completed[-1]
    prev_sha = round_meta(lines).get("SHA", "")
    if not prev_sha or prev_sha == sha:
        return None
    epic = f".devtool/epic/{args.epic_dir}"
    records = [
        f":(exclude){epic}/{n}" for n in ("principal_review.md", "review_results.md")
    ]
    try:
        if kind == "principal":
            outside = re.findall(
                r"`([^`]+)`", principal_artefact_lines(root, args.epic_dir)
            )
            paths = [epic, *dict.fromkeys(p for p in outside if not p.startswith(epic))]
            diff_args = [
                "diff",
                "-U5",
                f"{prev_sha}..{sha}",
                "--",
                *paths,
                *records,
                ":(exclude)*.vi.md",
            ]
            diff = git_run(root, *diff_args).decode("utf-8", "replace").strip()
        else:
            diff_args = [
                "diff",
                "-U5",
                f"{prev_sha}..{sha}",
                "--",
                ".",
                *EXCLUDES,
                *records,
            ]
            diff = git_run(root, *diff_args).decode("utf-8", "replace").strip()
            if not diff:
                diff_args = [
                    "diff",
                    "-U5",
                    f"{prev_sha}..{sha}",
                    "--",
                    ".",
                    *records,
                    ":(exclude)*.vi.md",
                ]
                diff = git_run(root, *diff_args).decode("utf-8", "replace").strip()
        source = (
            git_run(
                root,
                "diff",
                "--stat",
                f"{prev_sha}..{sha}",
                "--",
                ".",
                ":(exclude).devtool/**",
                ":(exclude)*.vi.md",
            )
            .decode("utf-8", "replace")
            .strip()
        )
    except ContractError:
        return None
    if not diff:
        return None
    diff_limit = int(getattr(args, "diff_limit", MAX_DIFF_LINES))
    diff_line_count = len(diff.splitlines())
    diff_over_limit = diff_line_count > diff_limit
    diff_cmd = "git " + " ".join(shlex.quote(arg) for arg in diff_args)
    if diff_over_limit:
        print(
            f"warning: revision diff exceeds --diff-limit ({diff_line_count} > {diff_limit} lines); "
            f"inline diff omitted, retaining round {number} findings and decisions",
            file=sys.stderr,
        )
    return _DeltaInputs(
        completed=completed,
        number=number,
        lines=lines,
        prev_sha=prev_sha,
        diff="" if diff_over_limit else diff,
        source=source,
        diff_over_limit=diff_over_limit,
        diff_command=diff_cmd,
        diff_lines=diff_line_count,
        diff_limit=diff_limit,
    )


def delta_round_context(
    root: Path,
    args: argparse.Namespace,
    sha: str,
    kind: str = "principal",
    *,
    cli: str | None = None,
    model: str | None = None,
    _precomputed: Any = _DELTA_UNSET,
    history_root: Path | None = None,
) -> tuple[str, dict[str, str]]:
    """Round >= 2 prompt block: the previous round's findings and decisions plus the revision diff since it.

    Round 1 (or --full) returns ("", {}) so a full-modules/full-scope audit runs first.
    Round 2 narrows scope to Delta Verification (prev_sha..sha) and prohibits new Minor findings on untouched files.
    Round 3+ enters Convergence Mode (Blocker-Only: incomplete fixes or new Critical/Important regressions in prev_sha..sha).
    When the revision diff exceeds `--diff-limit`, prior findings/decisions and shared-context ledgers remain,
    only the inline diff is omitted in favor of the runnable `git diff` command, and Scope becomes
    `"full (diff over the limit)"`.
    """
    resolved_inputs = (
        _precompute_delta_inputs(root, args, sha, kind=kind, history_root=history_root)
        if _precomputed is _DELTA_UNSET
        else _precomputed
    )
    if resolved_inputs is None:
        return "", {}
    completed = resolved_inputs.completed
    number = resolved_inputs.number
    lines = resolved_inputs.lines
    prev_sha = resolved_inputs.prev_sha
    diff = resolved_inputs.diff
    source = resolved_inputs.source
    diff_over_limit = resolved_inputs.diff_over_limit

    next_round = len(completed) + 1
    prev_meta = round_meta(lines)
    prev_cli = prev_meta.get("CLI", "claude")
    prev_model = prev_meta.get("Model", "default")
    curr_cli = cli or getattr(args, "cli", None) or prev_cli
    curr_model = effective_model(
        curr_cli, model if model is not None else getattr(args, "model", None)
    )

    table = [
        "| # | Severity | Location | Problem | Decision |",
        "|---|---|---|---|---|",
    ]
    table += [
        "| " + " | ".join(cell(c)[:400] for c in row) + " |"
        for row in finding_rows(lines)
    ]

    earlier_ledger_blocks: list[str] = []
    fixed_registry_lines: list[str] = []
    for r_num, r_lines in completed:
        for row in finding_rows(r_lines):
            if len(row) >= 5 and row[4].strip().lower().startswith("fixed in"):
                fixed_registry_lines.append(
                    f"- `{row[2].strip()}` (Round {r_num} #{row[0].strip()}, `{row[1].strip()}`): "
                    f"{cell(row[3])[:180]} -> `{row[4].strip()}`"
                )
    if len(completed) > 1:
        for r_num, r_lines in completed[:-1]:
            r_meta = round_meta(r_lines)
            r_rows = finding_rows(r_lines)
            if not r_rows:
                continue
            r_table = [
                "| # | Severity | Location | Problem | Decision |",
                "|---|---|---|---|---|",
            ]
            r_table += [
                "| " + " | ".join(cell(c)[:300] for c in row) + " |" for row in r_rows
            ]
            earlier_ledger_blocks.append(
                f"#### Round {r_num} ({r_meta.get('CLI', '?')} / {r_meta.get('Model', '?')} at `{r_meta.get('SHA', '?')[:7]}`)\n\n"
                + "\n".join(r_table)
            )

    provider_note = (
        "You are taking over from a different model family. "
        if curr_cli != prev_cli
        else "You are running in a new stateless session following a prior review round. "
    )
    handoff_block = (
        "### Cross-Provider Handoff & Anti-Ping-Pong Guardrail\n\n"
        f"- **Previous Reviewer**: `{prev_cli}` (`{prev_model}`) at `{prev_sha[:7]}`\n"
        f"- **Current Reviewer**: `{curr_cli}` (`{curr_model}`) at `{sha[:7]}`\n"
        f"- **Shared Context Continuity & Anti-Ping-Pong Rule**: {provider_note}"
        "Strictly honor all `dismissed: <rationale>` / `deferred: <rationale>` decisions and `fixed in <sha>` resolutions recorded in the "
        "Shared Context Ledger below. Do NOT ask to revert or rewrite a prior round's accepted fix (zero solution ping-pong) "
        "unless it introduces an objective runtime defect or violates a frozen contract in the approved HLD / "
        "`bdd_scenarios.md` (legacy `bdd_scenarios.en.md`) / `Decisions Already Made`.\n\n"
    )
    fixed_registry_block = (
        "### Previously Fixed Locations Registry (Verify-Then-Close)\n\n"
        + "\n".join(fixed_registry_lines)
        + "\n\n"
        if fixed_registry_lines
        else ""
    )

    stat_fence = fence_for(source)
    if diff_over_limit:
        header_block = (
            f"## Round Scope: Full Review (diff over limit, Round {next_round})\n\n"
            f"Round {number} reviewed `{prev_sha}`. The revision diff exceeds `--diff-limit` "
            f"({resolved_inputs.diff_lines} > {resolved_inputs.diff_limit} lines), so inline diff "
            f"content is omitted; Round {number} findings and decisions are retained below.\n\n"
        )
        scope_meta = {"Scope": "full (diff over the limit)"}
        cmd_fence = fence_for(resolved_inputs.diff_command)
        diff_block = (
            f"Revision diff omitted ({resolved_inputs.diff_lines} lines > `--diff-limit` "
            f"{resolved_inputs.diff_limit}). Run the command below to inspect it:\n\n"
            f"{cmd_fence}sh\n{resolved_inputs.diff_command}\n{cmd_fence}\n\n"
        )
    elif next_round >= 3:
        fence = fence_for(diff)
        header_block = (
            f"## Round Scope: Convergence Mode (Round {next_round})\n\n"
            f"You are in Round 3+ Convergence Mode. ONLY report (a) incomplete fixes from previous rounds, or "
            f"(b) NEW Critical/Important regressions directly introduced by the latest fix commit "
            f"(`{prev_sha[:12]}..{sha[:12]}`). DO NOT report new Minor/stylistic findings on untouched code.\n\n"
        )
        scope_meta = {"Scope": f"convergence from round {number} ({prev_sha[:7]})"}
        diff_block = f"{fence}diff\n{diff}\n{fence}\n\n"
    else:
        fence = fence_for(diff)
        header_block = (
            f"## Round Scope: Delta Review (Round {next_round})\n\n"
            f"Round {number} reviewed `{prev_sha}`. The developer triaged it and revised the code/artefacts since. "
            "Do NOT re-derive the whole design or re-audit untouched modules from scratch. "
            "DO NOT report new Minor/stylistic findings on untouched code or artefacts.\n\n"
        )
        scope_meta = {"Scope": f"delta from round {number} ({prev_sha[:7]})"}
        diff_block = f"{fence}diff\n{diff}\n{fence}\n\n"

    earlier_section = (
        "### Earlier Rounds Shared Context Ledger (Cumulative Memory)\n\n"
        + "\n\n".join(earlier_ledger_blocks)
        + "\n\n"
        if earlier_ledger_blocks
        else ""
    )

    block = (
        header_block
        + handoff_block
        + fixed_registry_block
        + "1. **Approved-Design Anchoring**: Every verification and finding MUST be anchored strictly to the approved HLD "
        "(`.devtool/epic/<epic_dir>/<epic_dir>.md`, legacy `<epic_dir>.en.md`), `bdd_scenarios.md` (legacy `bdd_scenarios.en.md`), and `Decisions Already Made` in `task_*.md`.\n"
        "2. **Verify-Then-Close on Fixed Locations**: For each finding below marked `fixed in <sha>`, verify whether the revision "
        f"resolves the original defect at `{sha}`. If resolved, **close it silently (PASS)** — do NOT propose alternative "
        "implementations or secondary refactors on that fix.\n"
        "3. **Diff-Hunk Isolation on Fixed Files (No Late Drip-Feed)**: On any file listed in `Previously Fixed Locations Registry`, "
        "do NOT report pre-existing issues on untouched functions or lines outside the `prev_sha..sha` diff hunks. You may only "
        "report a finding on a previously fixed file if (a) `[INCOMPLETE_FIX]` the original defect remains unresolved, or "
        "(b) `[NEW_REGRESSION]` the modified lines in `prev_sha..sha` directly introduce a new Critical/Important bug; say what the same input did at `prev_sha`.\n"
        "4. **Shared-State & Sibling-Reader/Writer Symmetry Rule**: Whenever a Round 1 fix modifies a shared file format, "
        "ledger, lock protocol, environment variable, schema, or interface port, inspect sibling readers, writers, and "
        "callers of that shared resource across the repository (lifting Diff-Hunk Isolation strictly for symmetry "
        "verification of the Round 1 fix) to verify no cross-module drift, read-only sandbox failure, or concurrency "
        "regression was introduced.\n"
        "5. Do not re-raise a finding marked `dismissed:` or `deferred:` unless the source contradicts its rationale.\n"
        "6. The revision diff below is the primary scope: review the new and edited text/code, and every artefact "
        "or source symbol that text/code references or must stay consistent with (P1, P2, P5, P7). Read an "
        "unchanged file only to verify such a reference.\n"
        "7. Everything else was reviewed in round "
        f"{number}. Skip it, and DO NOT report new Minor findings on untouched code.\n\n"
        + earlier_section
        + f"### Round {number} findings and decisions ({prev_cli} / {prev_model})\n\n"
        + "\n".join(table)
        + "\n\n"
        + f"### Revision diff since round {number} (`{prev_sha[:12]}..{sha[:12]}`)\n\n"
        + diff_block
        + f"Source files changed since round {number} (stat only):\n\n"
        f"{stat_fence}text\n{source or '(none outside .devtool/)'}\n{stat_fence}\n\n"
        "Output format reminder (end your response with these exact lines):\n"
        "Verdict: PASS | CHANGES REQUIRED\n"
        "[Critical|Important|Minor] <file>:<line> — <problem>. Proposed: <fix>\n"
    )
    return block, scope_meta


def _completed_rounds_count(root: Path, epic_dir: str | None, kind: str) -> int:
    if not epic_dir:
        return 0
    name, _ = review_file(kind)
    path = root / ".devtool" / "epic" / epic_dir / name
    if not path.exists():
        return 0
    return sum(
        1
        for _n, lines in rounds_in(path.read_text(encoding="utf-8"))
        if "- **Status**: completed" in metadata(lines)
    )


def _has_passing_receipt(root: Path) -> bool:
    """True when build/quality/gate4_receipt.json is a PASS epic receipt bound to HEAD."""
    try:
        receipt = json.loads(
            (root / "build" / "quality" / "gate4_receipt.json").read_text(
                encoding="utf-8"
            )
        )
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    return (
        isinstance(receipt, dict)
        and receipt.get("status") == "PASS"
        and receipt.get("profile") == "epic"
        and receipt.get("repository_sha") == head_of(root)
    )


def _derive_epic_parent_base(
    root: Path, epic_dir: str, fallback_sha: str
) -> tuple[str, bool]:
    """Derive the pre-epic parent commit SHA for `.devtool/epic/<epic_dir>` safely via git_run."""
    try:
        log_out = git_run(
            root,
            "log",
            "--reverse",
            "--format=%H",
            "--",
            f".devtool/epic/{epic_dir}",
        ).decode("utf-8", errors="replace")
        first_commit = next(
            (ln.strip() for ln in log_out.splitlines() if ln.strip()), ""
        )
        if not first_commit:
            return (fallback_sha, False)
        parent_sha = (
            git_run(root, "rev-parse", "--verify", f"{first_commit}^")
            .decode("utf-8", errors="replace")
            .strip()
        )
        if parent_sha and parent_sha != fallback_sha:
            return (parent_sha, True)
        return (fallback_sha, False)
    except ContractError:
        return (fallback_sha, False)


def _warn_if_base_equals_head(
    root: Path,
    base: str,
    sha: str,
    commits: str | None = None,
    *,
    base_label: str | None = None,
) -> str:
    if commits:
        return ""
    try:
        base_sha = _resolve_commit_ref(root, base, default_head_sha=sha)
    except ContractError:
        return ""
    if base_sha == sha:
        label = base_label or base
        print(
            f"{YELLOW}warning:{RESET} --base ({label}) resolves to candidate HEAD ({sha[:7]}); "
            "branch diff is empty — instructing reviewer to audit listed artefacts non-interactively.",
            file=sys.stderr,
        )
        return (
            "\n\n> **Non-Interactive Empty-Diff Notice**: `--base` resolves to `HEAD` (`0` branch diff lines). "
            "This session is strictly non-interactive — do NOT ask which commit range to review. "
            "Audit the listed artefacts directly at `$sha` and end with `Verdict: PASS` or `Verdict: CHANGES REQUIRED`.\n"
        )
    return ""


def run_principal(
    root: Path,
    args: argparse.Namespace,
    sha: str,
    *,
    snapshot_root: Path | None = None,
    cache_mounts: tuple[str, ...] = (),
    active_proc_holder: list[subprocess.Popen[Any] | None] | None = None,
    preflight_quota_cache: dict[tuple[str, str | None], dict[str, Any]] | None = None,
    base_sha: str | None = None,
    doc_snapshot: tuple[Path, str] | None = None,
) -> int:
    if getattr(args, "doc", None):
        return run_principal_doc(
            root,
            args,
            sha,
            snapshot_root=snapshot_root,
            cache_mounts=cache_mounts,
            active_proc_holder=active_proc_holder,
            preflight_quota_cache=preflight_quota_cache,
            base_sha=base_sha,
            doc_snapshot=doc_snapshot,
        )

    snap_root = snapshot_root if snapshot_root is not None else root
    real_home = Path(_load_persona_config_module().get_real_home())
    providers, _ = _resolve_candidate_providers(root, args, "principal", real_home)
    banner_cli = (
        providers[0][0] if providers else (getattr(args, "cli", None) or "claude")
    )

    facts_timeout = getattr(args, "facts_timeout", 300)
    check_cmd = [
        sys.executable,
        str(SCRIPTS / "check_epic_readiness.py"),
        args.epic_dir,
    ]
    try:
        _code, out, _err = run_gate(
            "check_epic_readiness.py",
            check_cmd,
            snap_root,
            facts_timeout,
            active_proc_holder=active_proc_holder,
        )
    except PreconditionFailedError as error:
        print_gate_banner(error, banner_cli)
        return 2

    if getattr(args, "new_revision", False) and getattr(args, "epic_dir", None):
        source_pr_file = (
            root / ".devtool" / "epic" / args.epic_dir / "principal_review.md"
        )
        archive_superseded_rounds(source_pr_file)

    eff_base_sha = base_sha or _resolve_commit_ref(
        snap_root, args.base, default_head_sha=sha
    )
    effective_base = eff_base_sha
    derived_base = False
    if eff_base_sha == sha:
        effective_base, derived_base = _derive_epic_parent_base(
            snap_root, args.epic_dir, eff_base_sha
        )
        if derived_base:
            print(
                f"info: --base '{args.base}' resolves to HEAD ({sha[:7]}); "
                f"auto-derived pre-epic base {effective_base[:7]} from earliest "
                f".devtool/epic/{args.epic_dir}/ commit",
                file=sys.stderr,
            )
    empty_diff_note = (
        ""
        if derived_base
        else _warn_if_base_equals_head(
            snap_root, eff_base_sha, sha, base_label=args.base
        )
    )
    readiness_output = out.rstrip()
    delta_inputs = _precompute_delta_inputs(
        snap_root, args, sha, kind="principal", history_root=root
    )
    _, scope = delta_round_context(
        snap_root,
        args,
        sha,
        kind="principal",
        _precomputed=delta_inputs,
        history_root=root,
    )
    if scope:
        print(
            f"{scope['Scope']}: reviewing the revision, not the whole epic (--full to review everything)",
            file=sys.stderr,
        )

    template_text = principal_prompt_path().read_text(encoding="utf-8")
    rules_text = principal_rules_path().read_text(encoding="utf-8").strip()
    artefacts_text = principal_artefact_lines(snap_root, args.epic_dir)
    dev_note = getattr(args, "developer_note", None)

    epic_stat = ""
    epic_diff = ""
    diff_limit = getattr(args, "diff_limit", MAX_DIFF_LINES)
    if derived_base:
        epic_rel = f".devtool/epic/{args.epic_dir}"
        records = [
            f":(exclude){epic_rel}/{n}"
            for n in ("principal_review.md", "review_results.md")
        ]
        outside = re.findall(r"`([^`]+)`", artefacts_text)
        diff_paths = [
            epic_rel,
            *dict.fromkeys(p for p in outside if not p.startswith(epic_rel)),
        ]
        try:
            epic_stat = (
                git_run(
                    snap_root,
                    "diff",
                    "--stat",
                    f"{effective_base}..{sha}",
                    "--",
                    *diff_paths,
                    *records,
                    ":(exclude)*.vi.md",
                )
                .decode("utf-8", "replace")
                .strip()
            )
            epic_diff = (
                git_run(
                    snap_root,
                    "diff",
                    "-U5",
                    f"{effective_base}..{sha}",
                    "--",
                    *diff_paths,
                    *records,
                    ":(exclude)*.vi.md",
                )
                .decode("utf-8", "replace")
                .strip()
            )
        except ContractError:
            epic_stat = ""
            epic_diff = ""

    def _build_prompt(provider: str, model_id: str) -> str:
        r_ctx, _ = delta_round_context(
            snap_root,
            args,
            sha,
            kind="principal",
            cli=provider,
            model=model_id,
            _precomputed=delta_inputs,
            history_root=root,
        )
        rendered = Template(template_text).safe_substitute(
            rules=rules_text,
            sha=sha,
            base=args.base,
            base_sha=effective_base,
            epic_dir=f".devtool/epic/{args.epic_dir}",
            artefacts=artefacts_text,
            readiness_output=readiness_output,
            round_context=r_ctx,
        )
        is_delta_principal = bool(
            r_ctx
            and not getattr(args, "full", False)
            and not (delta_inputs is not None and delta_inputs.diff_over_limit)
        )
        if derived_base and (epic_diff or epic_stat) and not is_delta_principal:
            epic_diff_section = _render_diff_payload(
                epic_stat,
                epic_diff,
                f"{effective_base}..{sha}",
                "(no epic artefact changes)",
                max_lines=diff_limit,
                provider=provider,
            )
            rendered += (
                f"\n\n## Epic Artefact Diff (`{effective_base[:12]}..{sha[:12]}`)\n\n"
                f"{epic_diff_section}\n"
            )
        if empty_diff_note:
            rendered += empty_diff_note
        return _append_developer_note(rendered, dev_note)

    return _run_with_candidate_exhaustion(
        root=root,
        args=args,
        sha=sha,
        kind="principal",
        target_slug=args.epic_dir,
        build_prompt=_build_prompt,
        extra_round_meta={"Kind": "principal", **scope},
        pass_label="principal",
        exec_root=snap_root,
        cache_mounts=cache_mounts,
        active_proc_holder=active_proc_holder,
        preflight_quota_cache=preflight_quota_cache,
        base_sha=effective_base,
    )


def run_adhoc_code(
    root: Path,
    args: argparse.Namespace,
    sha: str,
    *,
    snapshot_root: Path | None = None,
    cache_mounts: tuple[str, ...] = (),
    active_proc_holder: list[subprocess.Popen[Any] | None] | None = None,
    preflight_quota_cache: dict[tuple[str, str | None], dict[str, Any]] | None = None,
    base_sha: str | None = None,
    resolved_commits: str | None = None,
) -> int:
    snap_root = snapshot_root if snapshot_root is not None else root
    raw_commits = getattr(args, "commits", None)
    eff_base_sha = base_sha
    if not eff_base_sha:
        if raw_commits:
            with contextlib.suppress(ContractError):
                eff_base_sha = _resolve_commit_ref(
                    snap_root, args.base, default_head_sha=sha
                )
        else:
            eff_base_sha = _resolve_commit_ref(
                snap_root, args.base, default_head_sha=sha
            )
    commit_spec = resolved_commits or _resolve_immutable_commit_spec(
        snap_root, eff_base_sha or args.base, sha, raw_commits
    )
    empty_diff_note = _warn_if_base_equals_head(
        snap_root,
        eff_base_sha or args.base,
        sha,
        raw_commits,
        base_label=args.base,
    )
    log = (
        git_run(snap_root, "log", "--oneline", commit_spec)
        .decode("utf-8", "replace")
        .strip()
    )
    adhoc_stat = (
        git_run(
            snap_root, "diff", "--stat", commit_spec, "--", ".", ":(exclude)*.vi.md"
        )
        .decode("utf-8", "replace")
        .strip()
    )
    adhoc_diff = (
        git_run(snap_root, "diff", "-U5", commit_spec, "--", ".", *EXCLUDES)
        .decode("utf-8", "replace")
        .strip()
    )
    template_text = PROMPT.read_text(encoding="utf-8")
    rules_text = RULES.read_text(encoding="utf-8").strip()
    dev_note = getattr(args, "developer_note", None)

    def _build_prompt(provider: str, _model_id: str) -> str:
        diff_section = _render_diff_payload(
            adhoc_stat,
            adhoc_diff,
            commit_spec,
            "(no changes)",
            provider=provider,
        )
        rendered = Template(template_text).safe_substitute(
            rules=rules_text,
            sha=sha,
            base=eff_base_sha or args.base,
            epic_dir=f"Ad-hoc diff review ({commit_spec})",
            artefacts=f"- Commit range: `{commit_spec}`",
            audit_output=f"Commit log ({commit_spec}):\n{log or '(no commits)'}",
            results_output="N/A (Ad-hoc review of branch diff)",
            round_context="",
            diff_section=diff_section,
        )
        if empty_diff_note:
            rendered += empty_diff_note
        return _append_developer_note(rendered, dev_note)

    return _run_with_candidate_exhaustion(
        root=root,
        args=args,
        sha=sha,
        kind=getattr(args, "kind", "code"),
        target_slug="adhoc",
        build_prompt=_build_prompt,
        pass_label="review",
        adhoc_title_prefix=f"Cross-Model Review Triage: {commit_spec}",
        exec_root=snap_root,
        cache_mounts=cache_mounts,
        active_proc_holder=active_proc_holder,
        preflight_quota_cache=preflight_quota_cache,
        base_sha=eff_base_sha,
    )


def run(args: argparse.Namespace) -> int:
    kind = getattr(args, "kind", "code")
    auto_quota = bool(getattr(args, "auto_quota", False))
    new_rev = bool(getattr(args, "new_revision", False))
    if new_rev and not getattr(args, "epic_dir", None):
        raise ContractError("--new-revision requires --epic-dir")
    raw_cli = getattr(args, "cli", None)
    raw_model = getattr(args, "model", None)
    raw_profile = getattr(args, "profile", None)

    if raw_profile is not None:
        pool_mod_chk = (
            _pool_override if _pool_override is not None else _load_pool_module()
        )
        try:
            clean_prof = pool_mod_chk.validate_profile_name(raw_profile.strip())
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        args.profile = clean_prof
        if raw_cli is not None and raw_cli != "agy":
            print(
                f"error: --profile is only supported with --cli agy, not '{raw_cli}'",
                file=sys.stderr,
            )
            return 2
        if raw_cli is None and not auto_quota:
            raw_cli = "agy"
            args.cli = "agy"

    if auto_quota and raw_cli is not None:
        print(
            "error: --auto-quota and --cli are mutually exclusive; pass either --auto-quota or --cli <provider>",
            file=sys.stderr,
        )
        return 2
    if auto_quota and raw_model is not None:
        print(
            "error: --model cannot be combined with --auto-quota; pass --cli <provider> --model <name> or configure per-provider models via 'dev-config review set'",
            file=sys.stderr,
        )
        return 2

    root = Path(git_run(Path.cwd(), "rev-parse", "--show-toplevel").decode().strip())
    real_home = Path(_load_persona_config_module().get_real_home())

    if not auto_quota and raw_cli == "ollama":
        if kind == "principal":
            print(
                "--kind principal supports --cli claude, codex, or agy (and kiro)",
                file=sys.stderr,
            )
            return 2
        cli, model, thinking_level = resolve_review_settings(
            root=root,
            epic_dir=getattr(args, "epic_dir", None),
            kind=kind,
            cli_arg=raw_cli,
            model_arg=raw_model,
            thinking_arg=getattr(args, "thinking_level", None),
            auto_quota=False,
            real_home=real_home,
        )
        args.cli = cli
        args.model = model
        args.thinking_level = thinking_level
        if not args.model:
            print("--cli ollama needs --model", file=sys.stderr)
            return 2
    else:
        candidates, thresholds = _resolve_candidate_providers(
            root, args, kind, real_home
        )
        if not auto_quota and candidates and candidates[0][0] == "ollama":
            if kind == "principal":
                print(
                    "--kind principal supports --cli claude, codex, or agy (and kiro)",
                    file=sys.stderr,
                )
                return 2
            args.cli = "ollama"
            args.model = raw_model or candidates[0][1]
            args.thinking_level = candidates[0][2]
            if not args.model:
                print("--cli ollama needs --model", file=sys.stderr)
                return 2
        else:
            args._resolved_candidates = (candidates, thresholds)
            if candidates:
                args.cli = candidates[0][0]
                args.model = candidates[0][1]
                args.thinking_level = candidates[0][2]

    banner_cli = getattr(args, "cli", None) or "claude"

    dirty = blocking_changes(root, getattr(args, "epic_dir", None))
    if dirty:
        print(
            "commit or stash your changes before a review:\n"
            + "\n".join(f"  - {entry}" for entry in dirty)
            + "\nIf those changes belong to another session, run the review from a "
            "clean linked worktree at HEAD "
            "(git worktree add <path> --detach HEAD).",
            file=sys.stderr,
        )
        return 2

    external_doc_snapshot: tuple[Path, str] | None = None
    if kind == "principal" and getattr(args, "doc", None):
        _doc_target, _is_repo_local_doc, _doc_rel_label = _resolve_standalone_doc_path(
            root, args.doc, source_root=root
        )
        validated_doc = _validate_standalone_doc(root, args.doc, source_root=root)
        if validated_doc is None:
            return 2
        if _is_repo_local_doc:
            cat_res = subprocess.run(
                ["git", "cat-file", "-e", f"HEAD:{_doc_rel_label}"],
                cwd=root,
                capture_output=True,
                check=False,
            )
            if cat_res.returncode != 0:
                print(
                    f"error: document path not committed at HEAD (not in snapshot): {args.doc}",
                    file=sys.stderr,
                )
                return 2
        else:
            external_doc_snapshot = validated_doc

    target_slug = (
        str(args.epic_dir)
        if getattr(args, "epic_dir", None)
        else (Path(args.doc).stem or "doc" if getattr(args, "doc", None) else "adhoc")
    )
    target_key = (
        f"{args.epic_dir}:{kind}"
        if getattr(args, "epic_dir", None)
        else (
            f"doc:{target_slug}:{kind}"
            if getattr(args, "doc", None)
            else f"adhoc:{kind}"
        )
    )

    try:
        with review_target_lock(root, target_key, blocking=False):
            if (
                kind == "code"
                and getattr(args, "epic_dir", None)
                and not getattr(args, "no_receipt_check", False)
                and (root / ".agents" / "quality" / "check_quality.json").is_file()
                and (new_rev or _completed_rounds_count(root, args.epic_dir, kind) == 0)
                and not _has_passing_receipt(root)
            ):
                print(
                    "no passing epic quality receipt for HEAD; run "
                    "`python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py "
                    ".agents/quality/check_quality.json --profile epic --execute "
                    f"--base-ref {getattr(args, 'base', None) or '<base>'}`, "
                    "or pass --no-receipt-check",
                    file=sys.stderr,
                )
                return 2
            max_rounds = resolve_effective_max_rounds(
                root, kind, getattr(args, "max_rounds", None)
            )
            args.max_rounds = max_rounds
            if (
                getattr(args, "epic_dir", None)
                and not getattr(args, "force", False)
                and not new_rev
            ):
                completed_count = _completed_rounds_count(root, args.epic_dir, kind)
                if completed_count >= max_rounds:
                    print_gate_banner(
                        PreconditionFailedError(
                            "Max review rounds",
                            f"Max review rounds ({max_rounds}) reached; Circuit Breaker halted for human architect",
                        ),
                        banner_cli,
                    )
                    return 2
            sha = head_of(root)
            raw_commits = getattr(args, "commits", None)
            base_sha: str | None = None
            if raw_commits:
                with contextlib.suppress(ContractError):
                    base_sha = _resolve_commit_ref(
                        root, args.base, default_head_sha=sha
                    )
                resolved_commits: str | None = _resolve_immutable_commit_spec(
                    root, base_sha or args.base, sha, raw_commits
                )
            else:
                base_sha = _resolve_commit_ref(root, args.base, default_head_sha=sha)
                resolved_commits = None
            eff_base_sha = base_sha or args.base

            is_ollama_only = getattr(args, "cli", None) == "ollama" and not auto_quota
            preflight_quota_cache: dict[tuple[str, str | None], dict[str, Any]] = {}
            if not is_ollama_only:
                authors = _author_families_of(args)
                if authors is not None and authors.dropped:
                    print(
                        f"note: the programmer family {authors.dropped} is not excluded, "
                        "because no provider of the priority with a known family "
                        "would be left to review",
                        file=sys.stderr,
                    )
                has_eligible, preflight_ledger, lb_blocked = (
                    _preflight_has_eligible_candidate(
                        root=root,
                        args=args,
                        kind=kind,
                        real_home=real_home,
                        quota_cache=preflight_quota_cache,
                        base_sha=base_sha,
                    )
                )
                if not has_eligible:
                    print(
                        (
                            "error: all cross-family review provider/profile candidates exhausted on load-bearing epic (same-family fallback forbidden):"
                            if lb_blocked
                            else "error: all review provider/profile candidates exhausted (0 verdicts produced):"
                        ),
                        file=sys.stderr,
                    )
                    for item in _exhaustion_list(args, preflight_ledger):
                        print(f"  - {item}", file=sys.stderr)
                    return EXIT_CANDIDATES_EXHAUSTED

            if new_rev and getattr(args, "epic_dir", None):
                rev_name, _ = review_file(kind)
                source_review_file = (
                    root / ".devtool" / "epic" / args.epic_dir / rev_name
                )
                archived = archive_superseded_rounds(source_review_file)
                if archived > 0:
                    print(
                        f"info: --new-revision archived {archived} active round(s) "
                        f"into '## Superseded Rounds' in {source_review_file.relative_to(root)}",
                        file=sys.stderr,
                    )
                if not getattr(args, "force", False):
                    completed_count = _completed_rounds_count(root, args.epic_dir, kind)
                    if completed_count >= max_rounds:
                        print_gate_banner(
                            PreconditionFailedError(
                                "Max review rounds",
                                f"Max review rounds ({max_rounds}) reached; Circuit Breaker halted for human architect",
                            ),
                            banner_cli,
                        )
                        return 2

            active_proc_holder: list[subprocess.Popen[Any] | None] = [None]
            seed_caches = bool(getattr(args, "epic_dir", None) and kind != "principal")
            try:
                with (
                    _review_signal_teardown_guard(active_proc_holder),
                    proof_workspace.review_worktree(
                        root, target_slug, sha=sha, seed_caches=seed_caches
                    ) as review_wt,
                ):
                    snap_root = review_wt.path
                    if kind == "principal":
                        return run_principal(
                            root,
                            args,
                            sha,
                            snapshot_root=snap_root,
                            cache_mounts=review_wt.cache_mounts,
                            active_proc_holder=active_proc_holder,
                            preflight_quota_cache=preflight_quota_cache,
                            base_sha=base_sha,
                            doc_snapshot=external_doc_snapshot,
                        )

                    if not args.epic_dir:
                        if is_ollama_only:
                            try:
                                model_ctx = local_review.probe(args.host, args.model)
                            except local_review.LocalReviewError as error:
                                print_gate_banner(
                                    PreconditionFailedError("Ollama probe", str(error)),
                                    args.cli,
                                )
                                return 2
                            return run_local(
                                root,
                                args,
                                sha,
                                "",
                                "",
                                model_ctx,
                                snapshot_root=snap_root,
                                base_sha=base_sha,
                                resolved_commits=resolved_commits,
                            )
                        return run_adhoc_code(
                            root,
                            args,
                            sha,
                            snapshot_root=snap_root,
                            cache_mounts=review_wt.cache_mounts,
                            active_proc_holder=active_proc_holder,
                            preflight_quota_cache=preflight_quota_cache,
                            base_sha=base_sha,
                            resolved_commits=resolved_commits,
                        )

                    model_ctx = None
                    if is_ollama_only:
                        try:
                            model_ctx = local_review.probe(args.host, args.model)
                        except local_review.LocalReviewError as error:
                            print_gate_banner(
                                PreconditionFailedError("Ollama probe", str(error)),
                                args.cli,
                            )
                            return 2
                    epic_folder = snap_root / ".devtool" / "epic" / args.epic_dir
                    hld_doc = resolve_epic_doc(epic_folder, args.epic_dir)
                    if hld_doc is None:
                        print_gate_banner(
                            PreconditionFailedError(
                                "HLD lookup", f"HLD not found under {epic_folder}"
                            ),
                            banner_cli,
                        )
                        return 2
                    hld_text = hld_doc.read_text(encoding="utf-8")
                    try:
                        facts_timeout = getattr(args, "facts_timeout", 300)
                        audit_output, results_output = _call_collect_facts(
                            snap_root,
                            args.epic_dir,
                            eff_base_sha,
                            hld_text,
                            facts_timeout,
                            active_proc_holder=active_proc_holder,
                            source_root=root,
                        )
                    except PreconditionFailedError as error:
                        print_gate_banner(error, banner_cli)
                        return 2
                    try:
                        removed_secrets = _load_reviewer_sandbox().remove_secrets(
                            snap_root
                        )
                    except (OSError, subprocess.CalledProcessError) as error:
                        print_gate_banner(
                            PreconditionFailedError(
                                "Secret files",
                                "a listed file could not be removed from the review copy: "
                                f"{type(error).__name__}",
                            ),
                            banner_cli,
                        )
                        return 2
                    if is_ollama_only:
                        return run_local(
                            root,
                            args,
                            sha,
                            audit_output,
                            results_output,
                            model_ctx,
                            snapshot_root=snap_root,
                            base_sha=eff_base_sha,
                        )

                    diff_limit = getattr(args, "diff_limit", MAX_DIFF_LINES)
                    empty_diff_note = _warn_if_base_equals_head(
                        snap_root, eff_base_sha, sha, base_label=args.base
                    )
                    delta_inputs = _precompute_delta_inputs(
                        snap_root, args, sha, kind="code", history_root=root
                    )
                    round_context_initial, scope = delta_round_context(
                        snap_root,
                        args,
                        sha,
                        kind="code",
                        _precomputed=delta_inputs,
                        history_root=root,
                    )
                    if scope and scope["Scope"] != "full (diff over the limit)":
                        print(
                            f"{scope['Scope']}: reviewing the revision delta, not the full epic diff (--full to review everything)",
                            file=sys.stderr,
                        )
                    code_stat = ""
                    code_diff = ""
                    is_delta_code = bool(
                        round_context_initial
                        and not getattr(args, "full", False)
                        and not (
                            delta_inputs is not None and delta_inputs.diff_over_limit
                        )
                    )
                    immutable_diff_range = f"{eff_base_sha}...{sha}"
                    if is_delta_code:
                        stat_short = (
                            git_run(
                                snap_root,
                                "diff",
                                "--shortstat",
                                immutable_diff_range,
                                "--",
                                ".",
                                ":(exclude).devtool/**",
                                ":(exclude)*.vi.md",
                            )
                            .decode("utf-8", "replace")
                            .strip()
                        )
                        delta_diff_section = (
                            f"Cumulative branch diff (`git diff --stat {immutable_diff_range}`): "
                            f"{stat_short or '0 files changed'} "
                            "(full base diff omitted in delta round; review `prev_sha..sha` above or pass `--full`)."
                        )
                    else:
                        delta_diff_section = ""
                        code_stat = (
                            git_run(
                                snap_root,
                                "diff",
                                "--stat",
                                immutable_diff_range,
                                "--",
                                ".",
                                ":(exclude).devtool/**",
                                ":(exclude)*.vi.md",
                            )
                            .decode("utf-8", "replace")
                            .strip()
                        )
                        code_diff = (
                            git_run(
                                snap_root,
                                "diff",
                                "-U5",
                                immutable_diff_range,
                                "--",
                                ".",
                                *EXCLUDES,
                            )
                            .decode("utf-8", "replace")
                            .strip()
                        )

                    template_text = PROMPT.read_text(encoding="utf-8")
                    rules_text = RULES.read_text(encoding="utf-8").strip()
                    artefacts_text = artefact_lines(snap_root, args.epic_dir)
                    audit_clean = audit_output.rstrip()
                    results_clean = results_output.rstrip()
                    dev_note = getattr(args, "developer_note", None)

                    def _build_code_prompt(provider: str, model_id: str) -> str:
                        r_ctx, _ = delta_round_context(
                            snap_root,
                            args,
                            sha,
                            kind="code",
                            cli=provider,
                            model=model_id,
                            _precomputed=delta_inputs,
                            history_root=root,
                        )
                        eff_diff_section = (
                            delta_diff_section
                            if is_delta_code
                            else _render_diff_payload(
                                code_stat,
                                code_diff,
                                immutable_diff_range,
                                "(no changes outside .devtool/)",
                                max_lines=diff_limit,
                                provider=provider,
                            )
                        )
                        rendered = Template(template_text).safe_substitute(
                            rules=rules_text,
                            sha=sha,
                            base=eff_base_sha,
                            epic_dir=f".devtool/epic/{args.epic_dir}",
                            artefacts=artefacts_text,
                            audit_output=audit_clean,
                            results_output=results_clean,
                            round_context=r_ctx,
                            diff_section=eff_diff_section,
                        )
                        if empty_diff_note:
                            rendered += empty_diff_note
                        return _append_developer_note(rendered, dev_note)

                    return _run_with_candidate_exhaustion(
                        root=root,
                        args=args,
                        sha=sha,
                        kind=kind,
                        target_slug=args.epic_dir,
                        build_prompt=_build_code_prompt,
                        extra_round_meta=scope,
                        pass_label="review",
                        exec_root=snap_root,
                        cache_mounts=review_wt.cache_mounts,
                        active_proc_holder=active_proc_holder,
                        preflight_quota_cache=preflight_quota_cache,
                        base_sha=eff_base_sha,
                        removed_secrets=removed_secrets,
                    )
            except proof_workspace.ProofBlocked as exc:
                print(
                    f"error: detached review worktree blocked: {exc.reason}",
                    file=sys.stderr,
                )
                return 2
    except ReviewTargetLockError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _quota_accepts(
    provider: str,
    model_id: str,
    thresholds: Mapping[str, float],
    quota_fetcher: Callable[..., Mapping[str, Any]],
    profile: str | None = None,
) -> bool:
    """The walker's quota test of one provider: a read that raises or a quota below its thresholds is a no."""
    try:
        quota = _call_quota_fetcher(quota_fetcher, provider, profile)
    except Exception:
        return False
    return evaluate_provider_quota(
        provider, quota, thresholds=thresholds, model_id=model_id
    )[0]


def _agy_would_launch(
    root: Path,
    args: argparse.Namespace,
    real_home: Path,
    model_id: str,
    thresholds: Mapping[str, float],
    quota_fetcher: Callable[..., Mapping[str, Any]],
    pool_mod: Any,
) -> bool:
    """The walker's test of `agy` for an unpinned review: the pool when it has entries, else one profile."""
    pool_cfg = pool_mod.load_pool_config(real_home=real_home)
    host_profile = pool_mod.detect_host_profile()
    if pool_cfg.get("pool"):
        owner = {
            "repo": root.name,
            "epic": args.epic_dir,
            "task": "principal-review",
            "role": "orchestrator",
        }
        acquisition = pool_mod.acquire(
            owner,
            real_home=real_home,
            host_profile=host_profile,
            quota_pool=pool_mod.agy_quota_pool_for_model(model_id),
            thresholds=thresholds,
            fetcher=_make_agy_pool_fetcher(quota_fetcher, {}),
            resident_probe=_resident_probe_override,
            wait_seconds=0,
            dry_run=True,
            required_model=model_id,
            selection_strategy="max_headroom",
        )
        return bool(acquisition.profile is not None)
    agy_entry = (
        load_review_config(root, real_home=real_home)
        .get("providers", {})
        .get("agy", {})
    )
    configured = agy_entry.get("profile")
    if not (isinstance(configured, str) and configured.strip()):
        configured = None
    profile = (configured.strip() if configured else None) or host_profile or "default"
    return _quota_accepts("agy", model_id, thresholds, quota_fetcher, profile)


def first_review_provider(
    root: Path,
    args: argparse.Namespace,
    real_home: Path,
    *,
    quota_fetcher: Callable[..., Mapping[str, Any]],
    binary_resolver: Callable[[str], str | None],
    pool_mod: Any,
) -> str | None:
    """The provider an unpinned `--auto-quota` Principal Review would launch first, or None.

    A prediction at call time. It walks the candidates of the review in order and applies the walker's
    own tests; for `agy` with pool entries that is `acquire(dry_run=True)`, which takes no lease and
    leaves the leases file unchanged."""
    probe = argparse.Namespace(
        auto_quota=True, provider_priority=None, thinking_level=None, epic_dir=None
    )
    providers, thresholds = _resolve_candidate_providers(
        root, probe, "principal", real_home
    )
    for provider, model_id, _thinking in providers:
        if not binary_resolver(provider):
            continue
        if provider == "agy":
            launches = _agy_would_launch(
                root, args, real_home, model_id, thresholds, quota_fetcher, pool_mod
            )
        else:
            launches = _quota_accepts(provider, model_id, thresholds, quota_fetcher)
        if launches:
            return provider
    return None


def _review_hooks() -> tuple[
    Callable[..., Mapping[str, Any]], Callable[[str], str | None], Any
]:
    """The quota fetcher, binary resolver and agy pool of the review walker, overrides included."""
    return (
        _quota_fetcher_override
        if _quota_fetcher_override is not None
        else _default_quota_fetcher,
        _binary_resolver_override
        if _binary_resolver_override is not None
        else resolve_cli_binary,
        _pool_override if _pool_override is not None else _load_pool_module(),
    )


@dataclass(frozen=True)
class CriticEligibility:
    """The critic candidates of an epic, the notices of the walk and the design they must differ from."""

    candidates: list[Any]
    notices: list[str]
    design_models: list[str]
    design_family: list[str]
    design_model_source: str
    explicit: bool


def _critic_eligibility(root: Path, args: argparse.Namespace) -> CriticEligibility:
    """The configuration read behind `critic-eligibility` and the critic pass; it calls no provider.

    The code target reads no quota and no pool. The design target with a derived order reads both, to
    leave out the provider the Principal Review would pick first."""
    pc = _load_persona_config_module()
    real_home = Path(pc.get_real_home())
    hld_doc = resolve_epic_doc(
        root / ".devtool" / "epic" / args.epic_dir, args.epic_dir
    )
    hld_text = hld_doc.read_text(encoding="utf-8", errors="replace") if hld_doc else ""
    identifiers, families, source = critic_review.design_families(root, hld_text)
    review_cfg = pc.resolve_review_config(root, real_home=real_home)
    models = pc.load_persona_config(root, real_home=real_home)["models"]
    excluded: str | None = None
    if args.target == "design" and not review_cfg.critic_priority:
        quota_fetcher, binary_resolver, pool_mod = _review_hooks()
        excluded = first_review_provider(
            root,
            args,
            real_home,
            quota_fetcher=quota_fetcher,
            binary_resolver=binary_resolver,
            pool_mod=pool_mod,
        )
    candidates, notices = pc.critic_candidates(
        review_cfg, models, families, exclude_provider=excluded
    )
    return CriticEligibility(
        candidates,
        notices,
        identifiers,
        families,
        source,
        bool(review_cfg.critic_priority),
    )


def _critic_entry(candidate: Any) -> str:
    """`<provider>` or `agy:<profile>`, as `review.critic_priority` writes an entry."""
    if candidate.profile:
        return f"{candidate.provider}:{candidate.profile}"
    return str(candidate.provider)


def _critic_review_line(record: Mapping[str, Any]) -> str:
    bound = (
        f"design={record['design_sha'][:12]}"
        if record["target"] == "design"
        else f"code_tree={record['code_tree_sha'][:12]}"
    )
    return (
        f"CRITIC_REVIEW: position={record['position']} provider={record['provider']} "
        f"family={record['family']} {bound}"
    )


def _fail_closed(
    command: Callable[[argparse.Namespace], int],
) -> Callable[[argparse.Namespace], int]:
    """Turn a git or configuration failure of a critic command into exit code 2 and no record."""

    def guarded(args: argparse.Namespace) -> int:
        try:
            return command(args)
        except (RuntimeError, ValueError) as error:
            print(f"error: {error}", file=sys.stderr)
            return 2

    return guarded


def _missing_epic_dir(root: Path, epic_dir: str) -> str | None:
    """The refusal for an epic directory that does not exist, else None."""
    epic_path = root / ".devtool" / "epic" / epic_dir
    return None if epic_path.is_dir() else f"epic directory not found: {epic_path}"


_RETIRED_CRITIC_ERROR = (
    "error: standalone --kind critic (and critic-eligibility / critic-decision) "
    "is retired under ADR 0002; Red-Team critique and cross-family routing now "
    "run inside --kind principal and --kind code (use 'review-report' for the "
    "Gate 5 summary)."
)


def _retired_critic_cmd(_args: argparse.Namespace) -> int:
    """Reject retired standalone critic CLI subcommands with exit 2 and ADR 0002 guidance."""
    print(_RETIRED_CRITIC_ERROR, file=sys.stderr)
    return 2


def critic_eligibility(args: argparse.Namespace) -> int:
    """Retired under ADR 0002; delegates to `_retired_critic_cmd`."""
    return _retired_critic_cmd(args)


@_fail_closed
def review_report(args: argparse.Namespace) -> int:
    """Print the Gate 5 Red-Team Review & Least-Confident Decisions block."""
    root = Path(git_run(Path.cwd(), "rev-parse", "--show-toplevel").decode().strip())
    missing = _missing_epic_dir(root, args.epic_dir)
    if missing:
        print(f"error: {missing}", file=sys.stderr)
        return 2
    print("\n".join(critic_review.render_gate5_block(root, args.epic_dir, args.base)))
    return 0


critic_report = review_report


def _critic_usage_error(args: argparse.Namespace, root: Path) -> str | None:
    missing = _missing_epic_dir(root, args.epic_dir)
    if missing:
        return missing
    if args.model:
        return "--model is not supported with --kind critic; set it with 'dev-config review set'"
    if args.profile and args.cli != "agy":
        return "--profile is only supported with --cli agy"
    return None


def _critic_candidates_to_try(
    args: argparse.Namespace,
    eligibility: CriticEligibility,
    pool_mod: Any,
    real_home: Path,
) -> list[Any]:
    """The eligible candidates that `--cli` and `--profile` leave and the agy pool can serve."""
    candidates = list(eligibility.candidates)
    if args.cli:
        chosen = [c for c in candidates if c.provider == args.cli]
        if args.profile:
            allowed = [c for c in chosen if c.profile in (None, args.profile)]
            if chosen and not allowed:
                print(
                    f"{args.cli}:{args.profile} skipped: the critic priority does not "
                    f"list profile '{args.profile}'",
                    file=sys.stderr,
                )
            chosen = [replace(c, profile=args.profile) for c in allowed]
        candidates = chosen[:1]
    pool: set[str] | None = None
    servable = []
    for candidate in candidates:
        if candidate.provider == "agy" and candidate.profile:
            if pool is None:
                pool_cfg = pool_mod.load_pool_config(real_home=real_home)
                pool = {str(entry["profile"]) for entry in pool_cfg.get("pool") or []}
            if candidate.profile not in pool:
                print(
                    f"{_critic_entry(candidate)} skipped: profile "
                    f"'{candidate.profile}' is not in the agy pool",
                    file=sys.stderr,
                )
                continue
        servable.append(candidate)
    return servable


def _critic_hooks(
    root: Path,
    epic_dir: str,
    sha: str,
    candidate: Any,
    eligibility: CriticEligibility,
    target: str,
) -> tuple[
    Callable[[int | None, str, str, Sequence[str]], AttemptClassification],
    Callable[..., int],
]:
    """The `classify` and `finish` arguments of the candidate loop for one critic candidate."""
    reply: dict[str, Any] = {}

    def classify(
        code: int | None, out: str, err: str, changed: Sequence[str]
    ) -> AttemptClassification:
        cls = classify_review_attempt(
            code, out, err, changed, provider=candidate.provider
        )
        if cls.kind in ("tree_modified", "timeout"):
            return cls
        parsed, reason = critic_review.parse_reply(out, sha)
        if parsed is not None and code == 0:
            reply.update(parsed)
            return AttemptClassification("verdict", None, None, [], "completed")
        if cls.kind in ("profile_unusable", "permission_denied_plan_mode"):
            return cls
        return AttemptClassification(
            "bad_review", None, None, [], reason or f"exit code {code}"
        )

    def finish(provider: str, profile: str, *_attempt: Any) -> int:
        design = target == "design"
        record = critic_review.build_record(
            reply,
            target=target,
            bound_sha=critic_review.design_fingerprint(root, epic_dir)
            if design
            else critic_review.critic_tree_fingerprint(root),
            head_sha=sha,
            candidate=candidate,
            profile=profile,
            design_models=eligibility.design_models,
            design_family=eligibility.design_family,
            design_model_source=eligibility.design_model_source,
        )
        name = critic_review.DESIGN_RECORD if design else critic_review.CODE_RECORD
        path = root / ".devtool" / "epic" / epic_dir / name
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print(_critic_review_line(record))
        return 0

    return classify, finish


def _critic_walk(root: Path, args: argparse.Namespace, target: str) -> int:
    """One call per eligible candidate until one records; exit 3 and a `missing` line when none does."""
    eligibility = _critic_eligibility(root, args)
    for notice in eligibility.notices:
        print(notice, file=sys.stderr)
    real_home = Path(_load_persona_config_module().get_real_home())
    pool_mod = _pool_override if _pool_override is not None else _load_pool_module()
    candidates = _critic_candidates_to_try(args, eligibility, pool_mod, real_home)
    if not candidates:
        print(NO_CRITIC_PROVIDER_LINE)
        return EXIT_CANDIDATES_EXHAUSTED

    sha = head_of(root)
    prompt = critic_review.render_prompt(
        target,
        sha=sha,
        base=args.base,
        epic_dir=args.epic_dir,
        root=root,
        diff_limit=args.diff_limit,
    )
    args.max_rounds = 1
    for candidate in candidates:
        classify, finish = _critic_hooks(
            root, args.epic_dir, sha, candidate, eligibility, target
        )
        # the loop overwrites cli, model and thinking_level: give each candidate a copy
        attempt = copy.copy(args)
        attempt.profile = candidate.profile
        # the single-provider walk of `--auto-quota` resolves the model and the thinking level
        probe = argparse.Namespace(
            auto_quota=True,
            provider_priority=candidate.provider,
            thinking_level=args.thinking_level,
            epic_dir=None,
        )
        attempt._resolved_candidates = _resolve_candidate_providers(
            root, probe, CRITIC_KIND, real_home
        )
        code = _run_with_candidate_exhaustion(
            root=root,
            args=attempt,
            sha=sha,
            kind=CRITIC_KIND,
            target_slug=args.epic_dir,
            build_prompt=lambda provider, model_id: prompt,
            classify=classify,
            finish=finish,
            continue_on_defect=True,
        )
        if code != EXIT_CANDIDATES_EXHAUSTED:
            return code
    print(CRITIC_EXHAUSTED_LINE)
    return EXIT_CANDIDATES_EXHAUSTED


def _overrule_words(record: Mapping[str, Any], design_sha: str) -> str:
    """The words of the record's overrule for this design; empty when it holds none, was given for another design or has blank words."""
    overrule = record.get("overrule")
    if not isinstance(overrule, Mapping) or overrule.get("design_sha") != design_sha:
        return ""
    words = overrule.get("words")
    return words if isinstance(words, str) and words.strip() else ""


def _apply_design_outcome(root: Path, epic_dir: str, design_sha: str, code: int) -> int:
    """Under armed Full Auto Mode give the design pass its consequence; exit 4 when the critic opposes.

    A record bound to another design is not an outcome of this pass, so the position is then None."""
    full_auto = _load_full_auto_module()
    if not full_auto.is_full_auto_armed(root, epic_dir):
        return code
    record = critic_review.read_design_record(root, epic_dir)
    current: Mapping[str, Any] = (
        record if record is not None and record["design_sha"] == design_sha else {}
    )
    outcome = full_auto.apply_design_critic_outcome(
        root,
        epic_dir,
        position=current.get("position"),
        provider=current.get("provider"),
        design_sha=design_sha,
        strongest_objection=current.get("strongest_objection", ""),
        overruled=bool(_overrule_words(current, design_sha)),
    )
    if outcome["action"] != "halt":
        return code
    print(
        f"DESIGN_CRITIC_OPPOSE: provider={current['provider']} "
        f"family={current['family']} design={design_sha[:12]}"
    )
    return EXIT_DESIGN_CRITIC_OPPOSE


def _run_design_critic(root: Path, args: argparse.Namespace) -> int:
    """The pass on the HLD and the BDD suite: reuse a record of this design or call a provider.

    Only a reuse or a record (exit 0) and no record (exit 3: no eligible provider or every candidate
    spent) have a Full Auto consequence; a stop of the walk (exit 2: a usage error, or a reviewer that
    modified the working tree or moved HEAD) applies nothing. A reviewer that times out or gives no
    usable reply passes the pass to the next candidate."""
    design_sha = critic_review.design_fingerprint(root, args.epic_dir)
    record = critic_review.read_design_record(root, args.epic_dir)
    if record is not None and record["design_sha"] == design_sha and not args.force:
        print(_critic_review_line(record))
        code = 0
    else:
        code = _critic_walk(root, args, "design")
    if code not in (0, EXIT_CANDIDATES_EXHAUSTED):
        return code
    return _apply_design_outcome(root, args.epic_dir, design_sha, code)


def run_critic(args: argparse.Namespace) -> int:
    """Retired under ADR 0002; delegates to `_retired_critic_cmd`."""
    return _retired_critic_cmd(args)


def critic_decision(args: argparse.Namespace) -> int:
    """Retired under ADR 0002; delegates to `_retired_critic_cmd`."""
    return _retired_critic_cmd(args)


def live_log_dir(root: Path, epic_dir: str) -> Path:
    """Where each pass streams its output: build/local-review/<epic_dir> when Git ignores it, else the Git directory.

    Either place leaves `git status` untouched, so the logs never trip the tree-modified check."""
    visible = root / "build" / "local-review" / epic_dir
    if (
        subprocess.run(
            ["git", "check-ignore", "-q", str(visible)], cwd=root, check=False
        ).returncode
        == 0
    ):
        return visible
    return (
        root
        / git_run(root, "rev-parse", "--git-path", f"local-review/{epic_dir}")
        .decode()
        .strip()
    )


def run_local(
    root: Path,
    args: argparse.Namespace,
    sha: str,
    audit_output: str,
    results_output: str,
    model_ctx: int | None,
    *,
    snapshot_root: Path | None = None,
    base_sha: str | None = None,
    resolved_commits: str | None = None,
) -> int:
    """Fit every slice before the first call, then review them one at a time; the first failed pass ends the run."""
    snap_root = snapshot_root if snapshot_root is not None else root
    ctx = args.num_ctx or model_ctx or local_review.DEFAULT_NUM_CTX
    dev_note = getattr(args, "developer_note", None)
    note_suffix = _append_developer_note("", dev_note)
    note_tokens = local_review.estimate_tokens(note_suffix) if note_suffix else 0
    raw_commits = getattr(args, "commits", None)
    eff_base_sha = base_sha
    if not eff_base_sha:
        if raw_commits:
            with contextlib.suppress(ContractError):
                eff_base_sha = _resolve_commit_ref(
                    snap_root, args.base, default_head_sha=sha
                )
        else:
            eff_base_sha = _resolve_commit_ref(
                snap_root, args.base, default_head_sha=sha
            )

    if not getattr(args, "epic_dir", None):
        commit_spec = resolved_commits or _resolve_immutable_commit_spec(
            snap_root, eff_base_sha or args.base, sha, raw_commits
        )
        empty_diff_note = _warn_if_base_equals_head(
            snap_root,
            eff_base_sha or args.base,
            sha,
            raw_commits,
            base_label=args.base,
        )
        log, diff_section = diff_range(
            snap_root, eff_base_sha or args.base, commit_spec
        )
        template_text = PROMPT.read_text(encoding="utf-8")
        rules_text = RULES.read_text(encoding="utf-8").strip()
        user_prompt = Template(template_text).safe_substitute(
            rules=rules_text,
            sha=sha,
            base=eff_base_sha or args.base,
            epic_dir=f"Ad-hoc diff review ({commit_spec})",
            artefacts=f"- Commit range: `{commit_spec}`",
            audit_output=f"Commit log ({commit_spec}):\n{log or '(no commits)'}",
            results_output="N/A (Ad-hoc review of branch diff)",
            round_context="",
            diff_section=diff_section,
        )
        if empty_diff_note:
            user_prompt += empty_diff_note
        user_prompt = _append_developer_note(user_prompt, dev_note)
        system_prompt = (
            "You are an independent read-only code reviewer. "
            "End your response with Position:, Strongest-Objection:, Top-3-Risks:, "
            "and Verdict: PASS | CHANGES REQUIRED."
        )
        prompt_tokens = local_review.estimate_tokens(
            system_prompt
        ) + local_review.estimate_tokens(user_prompt)
        options = local_review.chat_options(model_ctx, args.num_ctx, prompt_tokens)
        logs = live_log_dir(root, "adhoc")
        logs.mkdir(parents=True, exist_ok=True)
        print(f"{CYAN}Live logs:{RESET} {logs}", file=sys.stderr, flush=True)
        before = status_lines(snap_root, None)
        before_vscode = snapshot_vscode_settings(snap_root)
        reply = local_review.chat(
            args.host,
            args.model,
            system_prompt,
            user_prompt,
            options,
            args.timeout,
            logs / "1-adhoc.log",
        )
        changed = tree_changes(
            snap_root,
            before,
            sha,
            before_vscode_settings=before_vscode,
            active_epic=None,
        )
        if changed:
            print(
                f"error: reviewer modified working tree ({', '.join(changed)})",
                file=sys.stderr,
            )
            return 2
        if reply.error is not None or reply.done_reason != "stop":
            _write_attempt_raw_log(
                root,
                "adhoc",
                getattr(args, "kind", "code"),
                1,
                "ollama",
                "default",
                sha,
                reply.content,
                reply.error or f"done_reason {reply.done_reason}",
                1 if reply.error else None,
                args.timeout,
                reply.error or f"done_reason {reply.done_reason}",
            )
            return 2
        cls = classify_review_attempt(0, reply.content, "", [], provider="ollama")
        if cls.kind != "verdict" or cls.verdict is None:
            reason = f"{cls.kind}: {cls.reason}" if cls.reason else cls.kind
            _write_attempt_raw_log(
                root,
                "adhoc",
                getattr(args, "kind", "code"),
                1,
                "ollama",
                "default",
                sha,
                reply.content,
                "",
                0,
                args.timeout,
                reason,
            )
            print(
                f"error: local ad-hoc review rejected ({reason})",
                file=sys.stderr,
            )
            return 2
        verdict = cls.verdict
        findings = _deduplicate_findings(cls.findings)
        parsed_merged, merged_err = parse_merged_verdict(
            reply.content, verdict, findings
        )
        if parsed_merged is None:
            reason = f"unparseable_verdict: {merged_err or 'invalid merged verdict'}"
            _write_attempt_raw_log(
                root,
                "adhoc",
                getattr(args, "kind", "code"),
                1,
                "ollama",
                "default",
                sha,
                reply.content,
                "",
                0,
                args.timeout,
                reason,
            )
            print(
                f"error: local ad-hoc review rejected ({reason})",
                file=sys.stderr,
            )
            return 2
        pos_val = str(parsed_merged["position"])
        obj_val = (
            re.sub(r"\s+", " ", str(parsed_merged["strongest_objection"]).strip())
            or "none"
        )
        risks_val = list(parsed_merged["top_risks"])
        return _stream_adhoc_verdict(
            root=root,
            sha=sha,
            title_prefix=f"Cross-Model Review Triage: {commit_spec}",
            provider="ollama",
            profile="default",
            model_id=str(args.model or ""),
            thinking_level=str(getattr(args, "thinking_level", None) or "high"),
            verdict=verdict,
            findings=findings,
            target_slug="adhoc",
            kind=getattr(args, "kind", "code"),
            out=reply.content,
            err=reply.error or "",
            position=pos_val,
            strongest_objection=obj_val,
            top_risks=risks_val,
            skipped_ledger=(),
        )

    planned: list[tuple[local_review.Slice, str]] = []
    try:
        for slice_ in local_review.build_slices(
            snap_root,
            args.epic_dir,
            eff_base_sha or args.base,
            sha,
            audit_output,
            results_output,
            EXCLUDES,
        ):
            system = local_review.render_system(slice_)
            budget = (
                int(ctx * local_review.PROMPT_SHARE)
                - local_review.estimate_tokens(system)
                - note_tokens
            )
            planned.append((local_review.fit(slice_, budget), system))
    except local_review.LocalReviewError as error:
        print_gate_banner(
            PreconditionFailedError("Context budget", str(error)), args.cli
        )
        return 2
    logs = live_log_dir(root, args.epic_dir)
    logs.mkdir(parents=True, exist_ok=True)
    print(f"{CYAN}Live logs:{RESET} {logs}", file=sys.stderr, flush=True)
    before = status_lines(snap_root, args.epic_dir)
    before_vscode = snapshot_vscode_settings(snap_root)
    passes: list[Pass] = []
    for number, (slice_, system) in enumerate(planned, 1):
        user = _append_developer_note(local_review.render_user(slice_), dev_note)
        prompt_tokens = local_review.estimate_tokens(
            system
        ) + local_review.estimate_tokens(user)
        options = local_review.chat_options(model_ctx, args.num_ctx, prompt_tokens)
        print(
            f"{CYAN}⏳ [Pass {number}/{len(planned)}]{RESET} {slice_.label} ... ",
            end="",
            file=sys.stderr,
            flush=True,
        )
        started = time.monotonic()
        reply = local_review.chat(
            args.host,
            args.model,
            system,
            user,
            options,
            args.timeout,
            logs / f"{number}-{slice_.label}.log",
        )
        code = (
            0
            if reply.error is None
            else None
            if reply.error.startswith("timed out")
            else 1
        )
        passes.append(
            Pass(
                slice_.label,
                code,
                reply.content,
                reply.error or "",
                user,
                slice_.omitted,
                reply.done_reason,
            )
        )
        if reply.error is not None or reply.done_reason != "stop":
            print(
                f"{RED}❌ {reply.error or f'done_reason {reply.done_reason}'}{RESET}",
                file=sys.stderr,
                flush=True,
            )
            break
        print(
            f"{GREEN}✅ {round(time.monotonic() - started)}s{RESET}",
            file=sys.stderr,
            flush=True,
        )
    changed = tree_changes(
        snap_root,
        before,
        sha,
        before_vscode_settings=before_vscode,
        active_epic=args.epic_dir,
    )
    return record_round(
        root,
        args,
        sha,
        passes,
        changed,
        {"Passes": str(len(planned)), "Context": str(ctx)},
    )


@dataclass(frozen=True)
class VsCodeSettingsSnapshot:
    existed: bool
    raw_bytes: bytes | None
    vscode_dir_existed: bool


def snapshot_vscode_settings(root: Path) -> VsCodeSettingsSnapshot:
    """Capture raw bytes and directory presence of `.vscode/settings.json` before review."""
    vscode_dir = root / ".vscode"
    settings_path = vscode_dir / "settings.json"
    existed = settings_path.is_file()
    raw_bytes = settings_path.read_bytes() if existed else None
    return VsCodeSettingsSnapshot(
        existed=existed,
        raw_bytes=raw_bytes,
        vscode_dir_existed=vscode_dir.exists(),
    )


def _reject_nonstandard_json_constant(token: str) -> Any:
    """Reject non-standard JSON constants such as NaN and Infinity."""
    raise ValueError(f"non-standard JSON constant: {token}")


def _parse_strict_json_decimal(token: str) -> Decimal:
    """Parse JSON floating/exponent literals losslessly into finite Decimal values."""
    try:
        value = Decimal(token)
    except (InvalidOperation, Overflow) as exc:
        raise ValueError(f"invalid JSON decimal number: {token}") from exc
    if not value.is_finite():
        raise ValueError(f"non-finite JSON number: {token}")
    return value


def _parse_strict_json_object(raw: bytes) -> dict[str, Any] | None:
    """Decode UTF-8 JSON strictly as a top-level object using lossless Decimal floats."""
    try:
        parsed = json.loads(
            raw.decode("utf-8"),
            parse_float=_parse_strict_json_decimal,
            parse_constant=_reject_nonstandard_json_constant,
        )
    except (UnicodeDecodeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _json_strict_equal(a: Any, b: Any) -> bool:
    """Recursively compare parsed JSON values with exact runtime type matching."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        if set(a.keys()) != set(b.keys()):
            return False
        return all(_json_strict_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        if len(a) != len(b):
            return False
        return all(_json_strict_equal(x, y) for x, y in zip(a, b))
    return bool(a == b)


def restore_benign_vscode_window_title(
    root: Path, snapshot: VsCodeSettingsSnapshot
) -> bool:
    """Restore `.vscode/settings.json` on disk when only `window.title` changed benignly."""
    vscode_dir = root / ".vscode"
    settings_path = vscode_dir / "settings.json"
    cur_bytes = settings_path.read_bytes() if settings_path.is_file() else None
    if cur_bytes == snapshot.raw_bytes:
        return False
    if cur_bytes is None or settings_path.is_symlink():
        return False
    cur_obj = _parse_strict_json_object(cur_bytes)
    if cur_obj is None:
        return False
    if "window.title" in cur_obj and not isinstance(cur_obj["window.title"], str):
        return False
    if snapshot.existed:
        if snapshot.raw_bytes is None:
            return False
        prev_obj = _parse_strict_json_object(snapshot.raw_bytes)
        if prev_obj is None:
            return False
        cur_rest = {k: v for k, v in cur_obj.items() if k != "window.title"}
        prev_rest = {k: v for k, v in prev_obj.items() if k != "window.title"}
        if not _json_strict_equal(cur_rest, prev_rest):
            return False
        settings_path.write_bytes(snapshot.raw_bytes)
        return True
    if not (set(cur_obj.keys()) <= {"window.title"}):
        return False
    settings_path.unlink()
    if (
        not snapshot.vscode_dir_existed
        and vscode_dir.is_dir()
        and not any(vscode_dir.iterdir())
    ):
        vscode_dir.rmdir()
    return True


@dataclass(frozen=True)
class Pass:
    label: str
    code: int | None  # 0 transport success, None timeout, otherwise failure
    out: str  # the text the parser reads
    err: str
    shown: str  # what the reviewer was shown
    omitted: tuple[str, ...] = ()
    done_reason: str | None = None


def tree_changes(
    root: Path,
    before: list[str],
    sha: str,
    before_vscode_settings: VsCodeSettingsSnapshot | None = None,
    active_epic: str | None = None,
) -> list[str]:
    """Status lines that appeared or vanished since `before`, led by HEAD when it moved."""
    head_moved = head_of(root) != sha
    if before_vscode_settings is not None and not head_moved:
        restore_benign_vscode_window_title(root, before_vscode_settings)
    changed = sorted(set(status_lines(root, active_epic)) ^ set(before))
    if head_moved:
        changed.insert(0, "HEAD")
    return changed


def path_of(location: str) -> str:
    """The file a finding points at: its location before the first colon, without backticks."""
    return location.split(":", 1)[0].strip().strip("`")


def _is_immutable_epic_doc_location(location: str, epic_dir: str | None = None) -> bool:
    """Return True when location points to an immutable epic artefact under .devtool/epic/."""
    raw = path_of(location).replace("\\", "/").strip()
    while raw.startswith("./"):
        raw = raw[2:]
    if not raw or raw.endswith("/"):
        return False
    if ".." in Path(raw).parts:
        return False
    clean_epic = epic_dir.strip("/") if epic_dir else ""
    prefix = f".devtool/epic/{clean_epic}/" if clean_epic else ".devtool/epic/"
    if not raw.startswith(prefix):
        return False
    name = Path(raw).name
    return bool(name) and name not in IMMUTABLE_EPIC_DOC_EXCLUDES


def _is_auto_deferred_epic_minor(
    cells: list[str], kind: str = "code", epic_dir: str | None = None
) -> bool:
    """Return True strictly for code-review Minor rows targeting immutable .devtool/epic/ docs."""
    if kind != "code" or len(cells) < 5 or cells[1] != "Minor":
        return False
    decision = cells[4].strip()
    return _is_immutable_epic_doc_location(cells[2], epic_dir) and decision in (
        "",
        DEFERRED_EPIC_DOC_DECISION,
    )


def annotate(finding: tuple[str, str, str], shown: str) -> tuple[str, str, str]:
    """Mark a blocking finding whose location path the reviewer was never shown; its severity stays."""
    sev, loc, problem = finding
    if sev in BLOCKING and loc != "unparsed" and path_of(loc) not in shown:
        problem += " (location not shown to reviewer)"
    return sev, loc, problem


def pass_output(item: Pass, number: int, args: argparse.Namespace) -> str:
    if args.cli == "ollama":
        return f"### Pass {number}: {item.label}\n\n{item.out}" + (
            f"\n--- error ---\n{item.err}" if item.err.strip() else ""
        )
    output = item.out + (f"\n--- stderr ---\n{item.err}" if item.err.strip() else "")
    if item.code is None:
        output += f"\n--- timed out after {args.timeout} seconds ---\n"
    return output


def record_round(
    root: Path,
    args: argparse.Namespace,
    sha: str,
    passes: list[Pass],
    changed: list[str],
    extra: dict[str, str],
) -> int:
    """Append one round to review_results.md from every pass of a review; return the run's exit code."""
    local = args.cli == "ollama"
    verdicts: list[str | None] = []
    findings: list[tuple[str, str, str]] = []
    parsed_merged_items: list[dict[str, Any]] = []
    complete = True
    for item in passes:
        lines = item.out.splitlines()
        marks = [
            (index, _normalize_verdict_token(m.group(1)))
            for index, line in enumerate(lines)
            if (m := VERDICT.match(line))
        ]
        verdict = marks[-1][1] if marks else None
        if (
            local
        ):  # a draft line in the Analysis above the verdict block is never a finding
            block = "\n".join(lines[marks[-1][0] :]) if marks else ""
            found = [
                annotate(finding, item.shown)
                for finding in parse_findings(block, verdict)
            ]
        else:
            found = parse_findings(item.out, verdict)
        verdicts.append(verdict)
        findings.extend(found)
        parsed_item: dict[str, Any] | None = None
        if verdict is not None:
            parsed_item, _merged_err = parse_merged_verdict(item.out, verdict, found)
            if parsed_item is not None:
                parsed_merged_items.append(parsed_item)
        complete = (
            complete
            and item.code == 0
            and verdict is not None
            and parsed_item is not None
            and not (verdict == "CHANGES REQUIRED" and not found)
            and (not local or item.done_reason == "stop")
        )
    findings = _deduplicate_findings(findings)
    if changed:
        status = f"discarded: tree modified ({', '.join(line[3:] if line != 'HEAD' else line for line in changed)})"
    else:
        status = "completed" if complete else "no verdict"
    if "CHANGES REQUIRED" in verdicts:
        verdict_text = "CHANGES REQUIRED"
    else:
        verdict_text = "PASS" if verdicts and None not in verdicts else "none"
    merged_top_risks: list[str] | None = None
    merged_position: str | None = None
    merged_objection: str | None = None
    if status == "completed" and parsed_merged_items:
        if len(passes) == 1:
            single_parsed, _ = parse_merged_verdict(
                passes[0].out, verdict_text, findings
            )
            if single_parsed is not None:
                merged_position = str(single_parsed["position"])
                merged_objection = (
                    re.sub(
                        r"\s+", " ", str(single_parsed["strongest_objection"]).strip()
                    )
                    or "none"
                )
                merged_top_risks = list(single_parsed["top_risks"])
        else:
            pos_rank = {"approve": 0, "concerns": 1, "oppose": 2}
            merged_position = max(
                (str(p["position"]) for p in parsed_merged_items),
                key=lambda p: pos_rank.get(p, 0),
            )
            if merged_position == "approve" and any(
                sev in BLOCKING for sev, _, _ in findings
            ):
                merged_position = "concerns"
            non_empty_objs = [
                re.sub(r"\s+", " ", str(p["strongest_objection"]).strip())
                for p in parsed_merged_items
                if str(p["strongest_objection"]).strip().lower() not in ("", "none")
            ]
            merged_objection = non_empty_objs[0] if non_empty_objs else "none"
            combined_risks: list[str] = []
            for p in parsed_merged_items:
                for risk in p["top_risks"]:
                    clean_r = re.sub(r"\s+", " ", str(risk).strip())
                    if (
                        clean_r
                        and clean_r.lower() != "none"
                        and clean_r not in combined_risks
                    ):
                        combined_risks.append(clean_r)
            merged_top_risks = combined_risks[:3] if combined_risks else ["none"]
    name, title = review_file(getattr(args, "kind", "code"))
    path = root / ".devtool" / "epic" / args.epic_dir / name
    existing = (
        path.read_text(encoding="utf-8")
        if path.exists()
        else f"# {title}: {args.epic_dir}\n"
    )
    round_num = len(rounds_in(existing)) + 1
    extra_copy = dict(extra)
    profile_val = extra_copy.pop("Profile", None)
    meta: dict[str, str] = {
        "Date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "SHA": sha,
        "Base": args.base,
        "CLI": args.cli,
    }
    if profile_val:
        meta["Profile"] = profile_val
    meta.update(
        {
            "Model": effective_model(args.cli, args.model),
            "Thinking": effective_thinking_level(
                args.cli, getattr(args, "thinking_level", None)
            ),
            "Status": status,
            "Verdict": verdict_text,
            **extra_copy,
        }
    )
    if merged_position is not None:
        meta["Position"] = merged_position
        meta["Strongest-Objection"] = merged_objection or "none"
    if omitted := "; ".join(
        f"{item.label}: {', '.join(item.omitted)}" for item in passes if item.omitted
    ):
        meta["Omitted"] = omitted
    output = "\n\n".join(
        pass_output(item, number, args) for number, item in enumerate(passes, 1)
    )
    rendered = render_round(
        round_num,
        meta,
        findings,
        output,
        root=root,
        epic_dir=args.epic_dir,
        kind=getattr(args, "kind", "code"),
        sha=sha,
        top_risks=merged_top_risks,
    )
    text = existing.rstrip("\n") + "\n\n" + rendered
    path.write_text(text, encoding="utf-8")
    update_sticky_review_config(
        root,
        args.cli,
        getattr(args, "model", None),
        getattr(args, "thinking_level", None),
    )
    crit_c = sum(1 for sev, _, _ in findings if sev == "Critical")
    imp_c = sum(1 for sev, _, _ in findings if sev == "Important")
    min_c = sum(1 for sev, _, _ in findings if sev == "Minor")
    kind_val = getattr(args, "kind", "code")
    eff_max_rounds = resolve_effective_max_rounds(
        root, kind_val, getattr(args, "max_rounds", None)
    )
    _emit_review_heartbeat(
        root,
        args.epic_dir,
        kind=kind_val,
        phase="triage",
        round_num=round_num,
        max_rounds=eff_max_rounds,
        cli=args.cli,
        model=effective_model(args.cli, getattr(args, "model", None)),
        verdict=verdict_text,
        critical=crit_c,
        important=imp_c,
        minor=min_c,
        sha=sha,
    )
    header = format_triage_header(
        f"Round {round_num}: {status} ({path.relative_to(root)})",
        sha,
        args.cli,
        effective_model(args.cli, getattr(args, "model", None)),
        effective_thinking_level(args.cli, getattr(args, "thinking_level", None)),
        verdict_text,
        findings,
        profile=profile_val,
    )
    print("\n".join(header))
    if status != "completed":
        print(f"- **Status**: {status}")
        return 2
    return 1 if any(sev in BLOCKING for sev, _, _ in findings) else 0


def check(args: argparse.Namespace) -> int:
    root = Path(git_run(Path.cwd(), "rev-parse", "--show-toplevel").decode().strip())
    name, _ = review_file(getattr(args, "kind", "code"))
    path = root / ".devtool" / "epic" / args.epic_dir / name
    if not path.exists():
        return 0
    completed = [
        (n, lines)
        for n, lines in rounds_in(path.read_text(encoding="utf-8"))
        if "- **Status**: completed" in metadata(lines)
    ]
    undecided = []
    for line, cells in table_findings(completed[-1][1]) if completed else []:
        if len(cells) != 5:
            undecided.append(f"undecided: unreadable findings row: {line.strip()}")
        elif cells[1] in BLOCKING and not cells[4].startswith(
            ("fixed in ", "dismissed: ", "deferred (human-approved:")
        ):
            undecided.append(f"undecided: #{cells[0]} {cells[1]} {cells[2]}")
    if undecided:
        print("\n".join(undecided))
    return 1 if undecided else 0


def _verify_epic_head_for_decision(
    root: Path, epic_dir: str, kind: str, decision_text: str
) -> str | None:
    head_sha = head_of(root)
    changed_files = [
        ln.strip()
        for ln in git_run(
            root, "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD"
        )
        .decode("utf-8", "replace")
        .splitlines()
        if ln.strip()
    ]
    review_records = {
        f".devtool/epic/{epic_dir}/review_results.md",
        f".devtool/epic/{epic_dir}/principal_review.md",
    }
    substantive = [f for f in changed_files if f not in review_records]
    if kind == "principal":
        epic_prefix = f".devtool/epic/{epic_dir}/"
        if not any(
            f.startswith((epic_prefix, ".devtool/features/")) for f in substantive
        ):
            return (
                f"HEAD ({head_sha[:7]}) did not touch {epic_prefix} or .devtool/features/ "
                "(commit document revisions before recording decisions)"
            )
    elif not substantive:
        return (
            f"HEAD ({head_sha[:7]}) touched no code or epic files outside review records "
            "(commit fixes before recording decisions)"
        )

    low_dec = decision_text.strip()
    if low_dec.startswith("fixed in ") and low_dec != "fixed in HEAD":
        sha_tok = low_dec[len("fixed in ") :].split()[0].strip()
        if not head_sha.startswith(sha_tok):
            try:
                resolved_tok = (
                    git_run(root, "rev-parse", "--verify", sha_tok).decode().strip()
                )
            except ContractError:
                resolved_tok = ""
            if resolved_tok != head_sha:
                return f"decision SHA '{sha_tok}' does not match HEAD ({head_sha[:7]})"
    return None


def _upsert_round_meta_line(
    lines: list[str],
    target_round: int,
    key: str,
    value: str,
) -> list[str]:
    """Insert or replace `- **<key>**: <value>` inside Round <target_round>'s metadata header."""
    fence: tuple[str, int] | None = None
    current_round: int | None = None
    in_header = False
    round_heading_idx: int | None = None
    last_meta_idx: int | None = None
    existing_key_idx: int | None = None
    prefix = f"- **{key}**:"

    for idx, line in enumerate(lines):
        fence, inside_fence = _advance_fence(line, fence)
        if inside_fence:
            continue
        stripped = line.strip()
        if heading := _ACTIVE_ROUND_HEADING_RE.match(stripped):
            current_round = int(heading.group(1))
            in_header = current_round == target_round
            if in_header:
                round_heading_idx = idx
            continue
        if _LEVEL2_HEADING_RE.match(stripped):
            current_round = None
            in_header = False
            continue
        if not in_header:
            continue
        if (
            line == "Raw output:"
            or line.startswith("### ")
            or line.lstrip().startswith("|")
        ):
            in_header = False
            continue
        if META_LINE.match(line):
            last_meta_idx = idx
            if line.startswith(prefix):
                existing_key_idx = idx

    new_line = f"- **{key}**: {value}"
    result = list(lines)
    if existing_key_idx is not None:
        result[existing_key_idx] = new_line
    elif last_meta_idx is not None:
        result.insert(last_meta_idx + 1, new_line)
    elif round_heading_idx is not None:
        result.insert(round_heading_idx + 1, "")
        result.insert(round_heading_idx + 2, new_line)
    return result


def _active_round_identity_in_text(
    text: str, target_round: int
) -> tuple[int, str | None]:
    """Return `(superseded_revision_count, round_sha)` for active `## Round <target_round>`."""
    fence: tuple[str, int] | None = None
    in_superseded = False
    in_target_header = False
    max_rev = 0
    round_sha: str | None = None
    for line in text.splitlines():
        fence, inside_fence = _advance_fence(line, fence)
        if inside_fence:
            continue
        stripped = line.strip()
        if heading := _ACTIVE_ROUND_HEADING_RE.match(stripped):
            in_superseded = False
            in_target_header = int(heading.group(1)) == target_round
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


def _validate_round_identity_in_text(
    text: str,
    target_round: int,
    expected_revision: int | None,
    expected_round_sha: str | None,
) -> None:
    """Raise ContractError if active round identity does not match expected revision/SHA."""
    if expected_revision is None and expected_round_sha is None:
        return
    if expected_revision is not None and (
        isinstance(expected_revision, bool)
        or not isinstance(expected_revision, int)
        or expected_revision < 0
    ):
        raise ContractError(
            f"invalid --expected-revision '{expected_revision}'; must be a non-negative integer"
        )
    norm_exp_sha: str | None = None
    if expected_round_sha is not None:
        cleaned = str(expected_round_sha).strip().strip("`").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{7,40}", cleaned):
            raise ContractError(
                f"invalid --expected-round-sha '{expected_round_sha}'; "
                "expected 7-40 hex characters"
            )
        norm_exp_sha = cleaned

    curr_rev, curr_sha = _active_round_identity_in_text(text, target_round)
    if expected_revision is not None and curr_rev != expected_revision:
        raise ContractError(
            f"stale record-decision for Round {target_round}: "
            f"superseded revision changed ({expected_revision} -> {curr_rev})"
        )
    if norm_exp_sha is not None:
        if not curr_sha:
            raise ContractError(
                f"stale record-decision for Round {target_round}: "
                f"active Round {target_round} SHA missing (expected {norm_exp_sha[:12]})"
            )
        if not (curr_sha.startswith(norm_exp_sha) or norm_exp_sha.startswith(curr_sha)):
            raise ContractError(
                f"stale record-decision for Round {target_round}: "
                f"active Round {target_round} SHA changed "
                f"({norm_exp_sha[:12]} -> {curr_sha[:12]})"
            )


def record_decision_cmd(args: argparse.Namespace) -> int:
    """Structurally rewrite Decision cell(s) of Round N without breaking 5-column Markdown rows."""
    root = Path(git_run(Path.cwd(), "rev-parse", "--show-toplevel").decode().strip())
    kind = getattr(args, "kind", "code")
    name, _ = review_file(kind)
    path = root / ".devtool" / "epic" / args.epic_dir / name
    expected_round_sha = getattr(args, "expected_round_sha", None)
    expected_revision = getattr(args, "expected_revision", None)
    try:
        with review_target_lock(root, f"{args.epic_dir}:{kind}", blocking=True):
            return _record_decision_locked(
                root,
                args,
                kind,
                path,
                expected_round_sha=expected_round_sha,
                expected_revision=expected_revision,
            )
    except ReviewTargetLockError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _record_decision_locked(
    root: Path,
    args: argparse.Namespace,
    kind: str,
    path: Path,
    *,
    expected_round_sha: str | None = None,
    expected_revision: int | None = None,
) -> int:
    if not path.is_file():
        print(f"error: review file not found: {path}", file=sys.stderr)
        return 2

    raw_decision = str(args.decision or "").strip()
    if not raw_decision or "\n" in raw_decision or "\r" in raw_decision:
        print(
            "error: --decision must be a non-empty single-line string", file=sys.stderr
        )
        return 2

    if getattr(args, "require_epic_head", False):
        head_err = _verify_epic_head_for_decision(
            root, args.epic_dir, kind, raw_decision
        )
        if head_err is not None:
            print(f"error: {head_err}", file=sys.stderr)
            return 2

    final_decision = (
        f"fixed in {head_of(root)[:7]}"
        if raw_decision == "fixed in HEAD"
        else raw_decision
    )

    finding_spec = str(args.finding or "").strip()
    target_all = finding_spec.lower() == "all"
    target_ids: set[str] = set()
    if not target_all:
        for tok in finding_spec.split(","):
            clean_tok = tok.strip().lstrip("#")
            if not clean_tok.isdigit() or int(clean_tok) < 1:
                print(
                    f"error: invalid --finding '{args.finding}'; expected positive integer(s) or 'all'",
                    file=sys.stderr,
                )
                return 2
            target_ids.add(str(int(clean_tok)))
        if not target_ids:
            print("error: --finding must specify at least one finding", file=sys.stderr)
            return 2

    original_text = path.read_text(encoding="utf-8")
    lines = original_text.splitlines()
    target_round = int(args.round)

    eff_expected_round_sha = (
        expected_round_sha
        if expected_round_sha is not None
        else getattr(args, "expected_round_sha", None)
    )
    eff_expected_revision = (
        expected_revision
        if expected_revision is not None
        else getattr(args, "expected_revision", None)
    )
    _validate_round_identity_in_text(
        original_text,
        target_round,
        eff_expected_revision,
        eff_expected_round_sha,
    )

    fence: tuple[str, int] | None = None
    current_round: int | None = None
    in_raw_output = False
    round_found = False
    matched_ids: set[str] = set()
    updated_lines: list[str] = []

    for line in lines:
        fence, inside_fence = _advance_fence(line, fence)
        if inside_fence:
            updated_lines.append(line)
            continue
        stripped = line.strip()
        if heading := _ACTIVE_ROUND_HEADING_RE.match(stripped):
            current_round = int(heading.group(1))
            in_raw_output = False
            if current_round == target_round:
                round_found = True
            updated_lines.append(line)
            continue
        if _LEVEL2_HEADING_RE.match(stripped):
            current_round = None
            in_raw_output = False
            updated_lines.append(line)
            continue
        if current_round == target_round and stripped == "Raw output:":
            in_raw_output = True
            updated_lines.append(line)
            continue

        if (
            current_round == target_round
            and not in_raw_output
            and FINDING_ROW.match(line)
        ):
            cells = split_row(line)
            if len(cells) != 5:
                print(
                    f"error: unreadable findings row in Round {target_round}: {line}",
                    file=sys.stderr,
                )
                return 2
            row_id = cells[0].strip()
            if target_all or row_id in target_ids:
                new_line = (
                    f"| {row_id} | {cells[1]} | {cell(cells[2])} "
                    f"| {cell(cells[3])} | {cell(final_decision)} |"
                )
                re_split = split_row(new_line)
                if len(re_split) != 5 or re_split[:4] != cells[:4]:
                    print(
                        f"error: structural verification failed on rewritten row #{row_id}",
                        file=sys.stderr,
                    )
                    return 2
                matched_ids.add(row_id)
                updated_lines.append(new_line)
                continue
        updated_lines.append(line)

    if not round_found:
        print(
            f"error: Round {target_round} not found in {path.relative_to(root)}",
            file=sys.stderr,
        )
        return 2
    if not target_all:
        missing = sorted(target_ids - matched_ids, key=int)
        if missing:
            print(
                f"error: finding(s) {', '.join('#' + m for m in missing)} not found in Round {target_round}",
                file=sys.stderr,
            )
            return 2

    new_text = "\n".join(updated_lines) + ("\n" if original_text.endswith("\n") else "")
    parsed_rounds = dict(rounds_in(new_text))
    if target_round not in parsed_rounds:
        print("error: structural round check failed after rewrite", file=sys.stderr)
        return 2
    target_findings = table_findings(parsed_rounds[target_round])
    if (
        kind in ("code", "epic")
        and final_decision.lower().startswith("fixed in ")
        and not any(
            cells[1] in BLOCKING for _, cells in target_findings if len(cells) == 5
        )
    ):
        if raw_decision == "fixed in HEAD":
            resolved_fix_sha = head_of(root)
        else:
            sha_tok = final_decision[len("fixed in ") :].split()[0].strip()
            try:
                resolved_fix_sha = (
                    git_run(root, "rev-parse", "--verify", f"{sha_tok}^{{commit}}")
                    .decode()
                    .strip()
                )
            except ContractError:
                resolved_fix_sha = sha_tok
        if resolved_fix_sha:
            updated_lines = _upsert_round_meta_line(
                updated_lines, target_round, "Post-Sweep-SHA", resolved_fix_sha
            )
            new_text = "\n".join(updated_lines) + (
                "\n" if original_text.endswith("\n") else ""
            )
            parsed_rounds = dict(rounds_in(new_text))
            if target_round not in parsed_rounds:
                print(
                    "error: structural round check failed after Post-Sweep-SHA upsert",
                    file=sys.stderr,
                )
                return 2
    for check_line, check_cells in table_findings(parsed_rounds[target_round]):
        if len(check_cells) != 5:
            print(
                f"error: structural row check failed after rewrite: {check_line}",
                file=sys.stderr,
            )
            return 2

    tmp_path = path.with_name(f".{path.name}.tmp")
    tmp_path.write_text(new_text, encoding="utf-8")
    os.replace(tmp_path, path)
    print(
        f"Recorded decision for {len(matched_ids)} finding(s) in Round {target_round} ({path.relative_to(root)})."
    )
    return 0


def round_meta(lines: list[str]) -> dict[str, str]:
    """A round's `- **Key**: value` fields."""
    return {
        m.group(1): m.group(2)
        for line in metadata(lines)
        if (m := META_LINE.match(line))
    }


def round_output(lines: list[str]) -> str:
    """The fenced raw output of a round, without its fence."""
    body = lines[lines.index("Raw output:") + 1 :] if "Raw output:" in lines else []
    fences = [
        (index, match.group(1))
        for index, line in enumerate(body)
        if (match := FENCE.match(line))
    ]
    if not fences:
        return ""
    start, fence = fences[0]
    end = next(
        (i for i in range(start + 1, len(body)) if body[i].rstrip() == fence), len(body)
    )
    return "\n".join(body[start + 1 : end])


def round_passes(output: str) -> list[tuple[str, str, str]]:
    """(pass, verdict, error) for each `### Pass` block, or one `review` pass when there is none."""
    blocks: list[tuple[str, list[str]]] = []
    for line in output.splitlines():
        if header := PASS_HEADER.match(line):
            blocks.append((f"{header.group(1)} {header.group(2)}", []))
        elif blocks:
            blocks[-1][1].append(line)
    rows = []
    for name, lines in blocks or [("review", output.splitlines())]:
        verdicts = [
            _normalize_verdict_token(m.group(1))
            for line in lines
            if (m := VERDICT.match(line))
        ]
        after = (
            lines[lines.index("--- error ---") + 1 :]
            if "--- error ---" in lines
            else []
        )
        rows.append(
            (
                name,
                verdicts[-1] if verdicts else "none",
                after[0].strip() if after else "—",
            )
        )
    return rows


def finding_rows(lines: list[str]) -> list[list[str]]:
    return [cells for _, cells in table_findings(lines) if len(cells) == 5]


def comparison_row(number: int, lines: list[str]) -> str:
    meta, rows = round_meta(lines), finding_rows(lines)
    counts = [
        sum(cells[1] == severity for cells in rows)
        for severity in ("Critical", "Important", "Minor")
    ]
    fixed = sum(cells[4].startswith("fixed in ") for cells in rows)
    dismissed = sum(cells[4].startswith("dismissed: ") for cells in rows)
    undecided = sum(
        cells[1] in BLOCKING and not cells[4].startswith(("fixed in ", "dismissed: "))
        for cells in rows
    )
    values = [
        str(number),
        f"{meta.get('CLI', '?')} / {meta.get('Model', '?')}",
        meta.get("SHA", "?")[:7],
        meta.get("Status", "?"),
        meta.get("Verdict", "?"),
        *map(str, [*counts, fixed, dismissed, undecided]),
    ]
    return "| " + " | ".join(cell(value) for value in values) + " |"


def since_lines(previous: list[list[str]], latest: list[list[str]]) -> list[str]:
    """What became of the previous round's blocking or fixed findings, compared by file path."""
    lines = []
    for cells in previous:
        fixed = cells[4].startswith("fixed in ")
        if cells[1] not in BLOCKING and not fixed:
            continue
        again = [f"#{row[0]}" for row in latest if path_of(row[2]) == path_of(cells[2])]
        if again:
            lines.append(
                f"- {cells[2]}: re-reported at the same path ({', '.join(again)})"
                + (" — check the fix" if fixed else "")
            )
        else:
            lines.append(f"- {cells[2]}: not re-reported")
    return lines or ["No blocking or fixed finding in the previous round."]


HIGH_RISK_KEYWORDS = (
    "security",
    "race",
    "deadlock",
    "corrupt",
    "rollback",
    "contract",
    "shared-contracts",
    "unbound",
    "notimplementederror",
    "_stub",
    "leak",
    "crash",
    "injection",
    "signature",
)


SHARED_CONTRACT_MARKERS = (
    "shared-contracts/",
    "api_contract.md",
    "architecture_and_flow.md",
    "gaps_and_rfcs.md",
    "contract_sync.json",
)
_ANCHORED_SHARED_CONTRACT_RE = re.compile(
    r"(?:^|/|[\"'`\s(\[])(?:"
    r"shared-contracts/"
    r"|api_contract\.md\b"
    r"|architecture_and_flow\.md\b"
    r"|gaps_and_rfcs\.md\b"
    r"|contract_sync\.json\b"
    r")",
    re.IGNORECASE,
)
_CONTRACT_ID_RE = re.compile(r"\b(?:CW|RFC|GAP)-\d+\b", re.IGNORECASE)
_CONTRACT_SUBPATH_RE = re.compile(
    r"(?:^|/|[\"'`\s(\[])(shared-contracts/[A-Za-z0-9_./-]*)",
    re.IGNORECASE,
)
_CONTRACT_FILE_RE = re.compile(
    r"\b(api_contract\.md|architecture_and_flow\.md|gaps_and_rfcs\.md|contract_sync\.json)\b",
    re.IGNORECASE,
)
_NEGATED_SCOPE_RE = re.compile(
    r"\b(?:out[- ]of[- ]scope|do not touch|must not touch|forbidden|none|n/a|not in shared-contracts)\b",
    re.IGNORECASE,
)


def is_shared_contract_conflict(row: list[str]) -> bool:
    """Return True when a finding directly impacts canonical shared-contracts/ paths or files."""
    combined = f"{row[2]} {row[3]}"
    return bool(_ANCHORED_SHARED_CONTRACT_RE.search(combined))


def _load_approved_contract_scope(
    root: Path | None, epic_dir: str | None
) -> tuple[set[str], set[str], set[str]]:
    """Collect approved CW-*/RFC-*/GAP-* IDs, shared-contracts/ prefixes, and contract files from Spec/HLD."""
    if root is None or not epic_dir:
        return set(), set(), set()
    epic_folder = root / ".devtool" / "epic" / epic_dir
    candidate_docs: list[Path] = []
    if epic_folder.is_dir():
        candidate_docs.extend(resolve_design_specs(epic_folder))
        hld_doc = resolve_epic_doc(epic_folder, epic_dir)
        if hld_doc is not None:
            candidate_docs.append(hld_doc)
        hld_alt = epic_folder / "hld.md"
        if hld_alt.is_file() and hld_alt not in candidate_docs:
            candidate_docs.append(hld_alt)
        handoff = epic_folder / "handoff.md"
        if handoff.is_file():
            candidate_docs.append(handoff)

    specs_dir = root / "docs" / "superpowers" / "specs"
    slug_variants = {epic_dir.lower(), epic_dir.lower().replace("_", "-")}
    if specs_dir.is_dir():
        for sp in sorted(specs_dir.glob("*.md")):
            if sp.name.endswith(".vi.md"):
                continue
            low_name = sp.name.lower()
            if any(sv in low_name for sv in slug_variants) and sp not in candidate_docs:
                candidate_docs.append(sp)

    # Follow explicit docs/superpowers/specs/*.md links inside HLD/handoff (excluding *.vi.md)
    for doc in list(candidate_docs):
        with contextlib.suppress(OSError):
            txt = doc.read_text(encoding="utf-8", errors="ignore")
            for rel_match in re.findall(
                r"(docs/superpowers/specs/[A-Za-z0-9_.-]+\.md)", txt
            ):
                if rel_match.endswith(".vi.md"):
                    continue
                linked = root / rel_match
                if linked.is_file() and linked not in candidate_docs:
                    candidate_docs.append(linked)

    approved_ids: set[str] = set()
    approved_prefixes: set[str] = set()
    approved_files: set[str] = set()

    for doc in candidate_docs:
        if doc.name.endswith(".vi.md"):
            continue
        try:
            content = doc.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        in_contract_section = False
        for raw_line in content.splitlines():
            stripped = raw_line.strip()
            if stripped.startswith("## "):
                sec_low = stripped.lower()
                in_contract_section = any(
                    kw in sec_low
                    for kw in (
                        "shared contract",
                        "contract watch",
                        "contract impact",
                        "cw-",
                    )
                )
                continue
            has_cw = bool(re.search(r"\bCW-\d+\b", stripped, re.IGNORECASE))
            if not (in_contract_section or has_cw):
                continue
            if _NEGATED_SCOPE_RE.search(stripped):
                continue
            for cid in _CONTRACT_ID_RE.findall(stripped):
                approved_ids.add(cid.upper())
            for spath in _CONTRACT_SUBPATH_RE.findall(stripped):
                norm_p = spath.strip().strip("`'\").,:;").lower()
                if norm_p:
                    approved_prefixes.add(norm_p)
            for cfile in _CONTRACT_FILE_RE.findall(stripped):
                approved_files.add(cfile.lower())

    return approved_ids, approved_prefixes, approved_files


def _is_contract_finding_exempt(
    row: list[str],
    approved_ids: set[str],
    approved_prefixes: set[str],
    approved_files: set[str],
) -> bool:
    if not (approved_ids or approved_prefixes or approved_files):
        return False
    combined = f"{row[2]} {row[3]}"
    if re.search(r"\bnot in shared-contracts/", combined, re.IGNORECASE):
        return False
    row_ids = {cid.upper() for cid in _CONTRACT_ID_RE.findall(combined)}
    if row_ids and row_ids <= approved_ids:
        return True
    row_paths = [
        m.strip().strip("`'\").,:;").lower()
        for m in _CONTRACT_SUBPATH_RE.findall(combined)
    ]
    if row_paths and all(
        any(
            rp == ap
            or rp.startswith(ap.rstrip("/") + "/")
            or ap.startswith(rp.rstrip("/") + "/")
            for ap in approved_prefixes
        )
        for rp in row_paths
    ):
        return True
    row_files = {f.lower() for f in _CONTRACT_FILE_RE.findall(combined)}
    return bool(not row_paths and row_files and row_files <= approved_files)


def _finding_risk_sort_key(row: list[str]) -> tuple[int, int, int, int, int]:
    """Rank findings by (severity_rank, is_not_shared_contract, is_non_prod_path, missing_high_risk_keyword, original_index)."""
    sev_rank = {"Critical": 0, "Important": 1, "Minor": 2}.get(row[1], 3)
    combined_low = f"{row[2]} {row[3]}".lower()
    not_contract = (
        0
        if (
            is_shared_contract_conflict(row)
            or re.search(r"(?:^|\s)shared-contracts(?:\s|/|$)", combined_low)
        )
        else 1
    )
    loc = row[2].lower()
    prob = row[3].lower()
    is_non_prod = (
        0
        if (
            loc.startswith("src/")
            or "shared-contracts" in loc
            or "bdd_scenarios" in loc
        )
        else 1
    )
    has_risk_kw = 0 if any(kw in prob or kw in loc for kw in HIGH_RISK_KEYWORDS) else 1
    try:
        idx = int(row[0])
    except ValueError:
        idx = 999
    return (sev_rank, not_contract, is_non_prod, has_risk_kw, idx)


PROPOSED_ACTION_MARKER = re.compile(
    r"(?:^|(?:[.;—]|\n)\s*)\b(?:Proposed(?:\s+action)?|Fix|Suggestion|Đề xuất):\s*",
    re.IGNORECASE,
)


def _extract_proposed_action(text: str) -> tuple[str, str]:
    """Split inline proposal clause outside backtick code spans into (problem_text, proposed_action)."""
    masked = re.sub(r"`[^`]*`", lambda m: " " * len(m.group(0)), text)
    matches = list(PROPOSED_ACTION_MARKER.finditer(masked))
    if not matches:
        return text.strip(), ""
    last = matches[-1]
    proposed_action = text[last.end() :].strip()
    if not proposed_action:
        return text.strip(), ""
    return text[: last.start()].strip(), proposed_action


def _triage_problem_and_action(raw_problem: str) -> tuple[str, str]:
    problem_text, proposed_action = _extract_proposed_action(raw_problem)
    return cell(problem_text or raw_problem), (
        cell(proposed_action) if proposed_action else "?"
    )


def top_risk_findings_section(
    latest: list[list[str]],
    limit: int = 3,
    *,
    kind: str = "code",
    epic_dir: str | None = None,
) -> list[str]:
    """Filter and rank the Top 3 highest-risk findings for executive reporting and design-anchored fixing."""
    if not latest:
        return [
            f"## Top {limit} Highest-Risk Findings (Executive Report)",
            "",
            "None.",
        ]
    ranked = sorted(latest, key=_finding_risk_sort_key)[:limit]
    lines = [f"## Top {limit} Highest-Risk Findings (Executive Report)"]
    if len(latest) > len(ranked):
        lines.append(f"showing {len(ranked)} of {len(latest)} findings")
    lines += [
        "",
        "> **Strict Approved-Design Anchoring & Forward-Alignment Rule**: Tier 1 (User-approved Spec `*-design.md` [legacy `*-design.en.md`] & HLD `<epic_dir>.md` [legacy `<epic_dir>.en.md`]) "
        "takes precedence over legacy `shared-contracts/` and legacy `src/` code. When Tier 1 intentionally changes steps/enums/schemas "
        "(e.g. 7 steps -> 5 steps) but `shared-contracts/` or `src/` still holds legacy values, NEVER propose reverting Tier 1 to the old design; "
        "always propose **Forward Alignment** (update `shared-contracts/` + `sync_contracts.py ack` and add affected `src/` files to task `Allowed files`).",
        "",
        "| Rank | # | Severity | Location | Problem | Design Anchor (HLD / BDD / Decisions Already Made) | Proposed action |",
        "|------|---|----------|----------|---------|----------------------------------------------------|-----------------|",
    ]
    for rank, cells in enumerate(ranked, 1):
        problem_cell, action_cell = _triage_problem_and_action(cells[3])
        if (
            kind == "code"
            and cells[1] == "Minor"
            and _is_immutable_epic_doc_location(cells[2], epic_dir)
        ):
            action_cell = cell(DEFERRED_EPIC_DOC_DECISION)
        lines.append(
            f"| #{rank} | {cells[0]} | {cells[1]} | {cell(cells[2])} | {problem_cell} | ? | {action_cell} |"
        )
    return lines


def auto_triage_section(
    number: int,
    rounds: list[tuple[int, list[str]]],
    latest: list[list[str]],
    max_rounds: int = MAX_REVIEW_ROUNDS,
    kind: str = "code",
    epic_dir: str | None = None,
    *,
    root: Path | None = None,
    round_status: str | None = None,
    round_verdict: str | None = None,
) -> list[str]:
    """Severity-Tiered Auto-Triage Gate & Circuit Breaker evaluation for the latest round."""
    inferred_meta = round_meta(rounds[-1][1]) if rounds and rounds[-1][1] else {}
    eff_status = (
        round_status
        if round_status is not None
        else inferred_meta.get("Status", "completed")
    )
    eff_verdict_raw = (
        round_verdict
        if round_verdict is not None
        else inferred_meta.get("Verdict", "PASS")
    )
    eff_verdict = (
        _normalize_verdict_token(eff_verdict_raw) if eff_verdict_raw else "none"
    )
    if eff_status != "completed" or eff_verdict not in {"PASS", "CHANGES REQUIRED"}:
        return [
            "## Auto-Triage Gate",
            "",
            "- **Action**: REVIEW_INCOMPLETE_RERUN",
            f"- **Round**: {number} / {max_rounds}",
            (
                f"- **Directive**: Round {number} did not complete cleanly "
                f"(Status: `{eff_status or 'unknown'}`, Verdict: `{eff_verdict_raw or 'none'}`). "
                "Do NOT treat 0 findings as PASS or advance stages — re-run `run_external_review.py run` "
                "to record a completed round with a valid Verdict first."
            ),
        ]

    blocking_rows = [cells for cells in latest if cells[1] in BLOCKING]
    critical_rows = [cells for cells in latest if cells[1] == "Critical"]
    important_rows = [cells for cells in latest if cells[1] == "Important"]
    minor_rows = [cells for cells in latest if cells[1] == "Minor"]
    auto_deferred_minors = [
        cells
        for cells in minor_rows
        if _is_auto_deferred_epic_minor(cells, kind=kind, epic_dir=epic_dir)
    ]
    actionable_minors = [
        cells
        for cells in minor_rows
        if not _is_auto_deferred_epic_minor(cells, kind=kind, epic_dir=epic_dir)
    ]
    app_ids, app_prefixes, app_files = _load_approved_contract_scope(root, epic_dir)
    contract_conflict_rows = [
        cells
        for cells in blocking_rows
        if is_shared_contract_conflict(cells)
        and not _is_contract_finding_exempt(cells, app_ids, app_prefixes, app_files)
    ]
    fix_loop_paths: list[str] = []
    fix_loop_rows: list[tuple[str, str]] = []
    if len(rounds) >= 2 and blocking_rows:
        prev_fixed_paths = {
            path_of(prev[2])
            for prev in finding_rows(rounds[-2][1])
            if prev[4].startswith("fixed in ")
        }
        for row in blocking_rows:
            p = path_of(row[2])
            if p and p in prev_fixed_paths and FIX_LOOP_TAG_RE.search(row[3]):
                fix_loop_rows.append((row[0], p))
                if p not in fix_loop_paths:
                    fix_loop_paths.append(p)

    eff_pos_raw = inferred_meta.get("Position", "").strip().lower()
    eff_pos = _MERGED_POSITION_MAP.get(eff_pos_raw, eff_pos_raw)
    eff_obj = inferred_meta.get("Strongest-Objection", "").strip()
    oppose_hard_halt = eff_pos == "oppose" and len(critical_rows) >= 1
    full_auto_armed = False
    if root is not None and epic_dir:
        with contextlib.suppress(Exception):
            fam_mod = _load_full_auto_module()
            full_auto_armed = bool(fam_mod.is_full_auto_armed(root, epic_dir))

    if not blocking_rows:
        if actionable_minors:
            action = "AUTO_PASS_FINAL_MINOR_SWEEP"
            deferred_note = (
                f" ({len(auto_deferred_minors)} out-of-scope `.devtool/epic/` Minor item(s) auto-deferred under §4.4)"
                if auto_deferred_minors
                else ""
            )
            reason = (
                f"0 Critical and 0 Important findings ({len(actionable_minors)} Minor){deferred_note}. "
                "Fix valid Minor items once (strictly anchored to approved HLD/BDD/Task contracts), run local quality gate green, "
                "and finish stage immediately without calling external reviewer again."
            )
        else:
            action = "AUTO_PASS_CLEAN"
            reason = (
                f"0 Critical, 0 Important, and 0 actionable Minor findings "
                f"({len(auto_deferred_minors)} out-of-scope `.devtool/epic/` Minor finding(s) auto-deferred as "
                f"`{DEFERRED_EPIC_DOC_DECISION}` under §4.4). Stage review passed cleanly."
                if auto_deferred_minors
                else "0 findings. Stage review passed cleanly."
            )
    elif contract_conflict_rows:
        ids = ", ".join(f"#{r[0]}" for r in contract_conflict_rows)
        action = "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)"
        reason = (
            f"Shared-contract conflict detected in finding(s) {ids}: directly impacts `shared-contracts/` "
            "(`api_contract.md` / `architecture_and_flow.md` / `gaps_and_rfcs.md`). "
            "STOP IMMEDIATELY — do NOT auto-fix, do NOT revert user-approved HLD steps/schemas to legacy contracts, "
            "and do NOT continue autonomous execution. Report Top 3 Highest-Risk Findings to Human Architect immediately."
        )
    elif fix_loop_paths:
        action = "CIRCUIT_BREAKER_HALT (FIX_LOOP)"
        reason = (
            f"Fix Loop detected across consecutive rounds on {', '.join(fix_loop_paths)}. "
            "STOP IMMEDIATELY — halt auto-pilot and escalate Top 3 Highest-Risk Findings to Human Architect."
        )
    elif full_auto_armed and oppose_hard_halt:
        ids = ", ".join(f"#{r[0]}" for r in critical_rows)
        action = "CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)"
        reason = (
            f"External reviewer recorded Position: oppose with {len(critical_rows)} Critical finding(s) ({ids}) "
            f"under armed Full Auto Mode (Strongest-Objection: {eff_obj or 'none'}). "
            "STOP IMMEDIATELY — disarm Full Auto Mode and escalate Top 3 Highest-Risk Findings to Human Architect."
        )
    elif number >= max_rounds and critical_rows:
        ids = ", ".join(f"#{r[0]}" for r in critical_rows)
        action = "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)"
        reason = (
            f"After {number}/{max_rounds} review rounds, {len(critical_rows)} Critical finding(s) ({ids}) still remain unresolved. "
            "STOP IMMEDIATELY — do NOT continue autonomous execution; report Top 3 Highest-Risk Findings to Human Architect."
        )
    elif number >= max_rounds:
        ids = ", ".join(f"#{r[0]}" for r in important_rows)
        action = "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"
        reason = (
            f"After {number}/{max_rounds} review rounds, {len(important_rows)} Important blocker(s) ({ids}) still remain unresolved. "
            "STOP IMMEDIATELY — do NOT auto-pass open Important blockers or open an unforced Round 3; "
            "report Top 3 Highest-Risk Findings to Human Architect."
        )
    else:
        action = "AUTO_FIX_ELIGIBLE"
        reason = (
            f"Round {number}/{max_rounds} has {len(blocking_rows)} Critical/Important finding(s) and no Fix Loop or shared-contract conflict. "
            "Verify against source and approved design (Spec, HLD, bdd_scenarios.md / legacy bdd_scenarios.en.md, Decisions Already Made): "
            "if Valid (and zero CRITICAL_CONFLICT or Debatable trade-offs), in AUTO MODE (Gate 2 Triển khai (tự động) or lifecycle_runner.py; "
            "await developer confirmation only in standalone interactive mode or if project rules require it) auto-record decisions, "
            "revise docs in Role 2.1 AI Architect & Reviewer (or fix code in Role 2.3 Programmer), run local quality gate, "
            "and advance to next review round."
        )
    lines = [
        "## Auto-Triage Gate",
        "",
        f"- **Action**: {action}",
        f"- **Round**: {number} / {max_rounds}",
        f"- **Directive**: {reason}",
    ]
    if action == "CIRCUIT_BREAKER_HALT (FIX_LOOP)":
        counted = ", ".join(f"#{n} ({p})" for n, p in fix_loop_rows)
        lines.append(f"- **Fix-loop findings**: {counted}")
    if eff_pos:
        lines.append(f"- **Position**: {eff_pos}")
        lines.append(f"- **Strongest-Objection**: {eff_obj or 'none'}")
        lines.append(f"- **Oppose-Hard-Halt**: {'yes' if oppose_hard_halt else 'no'}")
    return lines


def triage(args: argparse.Namespace) -> int:
    """Print the latest round as a skeleton to fill, verify and present before any action on its findings."""
    root = Path(git_run(Path.cwd(), "rev-parse", "--show-toplevel").decode().strip())
    kind = getattr(args, "kind", "code")
    name, _ = review_file(kind)
    path = root / ".devtool" / "epic" / args.epic_dir / name
    rounds = rounds_in(path.read_text(encoding="utf-8")) if path.exists() else []
    if not rounds:
        print(f"no review round recorded for {args.epic_dir}", file=sys.stderr)
        return 2
    number, lines = rounds[-1]
    meta = round_meta(lines)
    cli = meta.get("CLI", "claude")
    title = f"# Review Triage: {args.epic_dir}, Round {number}"
    latest = finding_rows(lines)
    header = format_triage_header(
        title,
        meta.get("SHA", "?"),
        cli,
        meta.get("Model", "?"),
        meta.get("Thinking", "high"),
        meta.get("Verdict", "none"),
        latest,
        profile=meta.get("Profile"),
    )
    if meta.get("Status") and meta.get("Status") != "completed":
        header.append(f"- **Status**: {meta.get('Status')}")
    out = [
        *header,
        "",
        *top_risk_findings_section(latest, limit=3, kind=kind, epic_dir=args.epic_dir),
        "",
        "## Passes",
        "",
        "| Pass | Verdict | Error |",
        "|------|---------|-------|",
        *(
            f"| {cell(name)} | {verdict} | {cell(error)} |"
            for name, verdict, error in round_passes(round_output(lines))
        ),
        "",
        "## Findings",
        "",
    ]
    if latest:
        triage_rows = []
        for cells in latest:
            problem_cell, action_cell = _triage_problem_and_action(cells[3])
            if (
                kind == "code"
                and cells[1] == "Minor"
                and _is_immutable_epic_doc_location(cells[2], args.epic_dir)
            ):
                action_cell = cell(DEFERRED_EPIC_DOC_DECISION)
            triage_rows.append(
                f"| {cells[0]} | {cells[1]} | {cell(cells[2])} | {problem_cell} | ? | ? | {action_cell} |"
            )
        out += [
            "| # | Severity | Location | Problem | Assessment | Evidence | Proposed action |",
            "|---|----------|----------|---------|------------|----------|-----------------|",
            *triage_rows,
        ]
    else:
        out.append("None.")
    out += [
        "",
        "## Round Comparison",
        "",
        "| Round | CLI / Model | SHA | Status | Verdict | Critical | Important | Minor | Fixed | Dismissed | Undecided |",
        "|-------|-------------|-----|--------|---------|----------|-----------|-------|-------|-----------|-----------|",
        *(comparison_row(n, round_lines) for n, round_lines in rounds),
        "",
    ]
    if len(rounds) > 1:
        out += [
            f"## Since Round {rounds[-2][0]}",
            "",
            *since_lines(finding_rows(rounds[-2][1]), latest),
        ]
    else:
        out += ["## Since the Previous Round", "", "No earlier round."]
    max_rounds = resolve_effective_max_rounds(
        root, kind, getattr(args, "max_rounds", None)
    )
    triage_lines = auto_triage_section(
        number,
        rounds,
        latest,
        max_rounds,
        kind=kind,
        epic_dir=args.epic_dir,
        root=root,
        round_status=meta.get("Status", ""),
        round_verdict=meta.get("Verdict", ""),
    )
    out += ["", *triage_lines]
    action_val = ""
    for tline in triage_lines:
        if tline.startswith("- **Action**:"):
            action_val = tline.split(":", 1)[1].strip()
            break
    crit_c = sum(1 for r in latest if len(r) > 1 and r[1] == "Critical")
    imp_c = sum(1 for r in latest if len(r) > 1 and r[1] == "Important")
    min_c = sum(1 for r in latest if len(r) > 1 and r[1] == "Minor")
    _emit_review_heartbeat(
        root,
        args.epic_dir,
        kind=kind,
        phase="triage",
        round_num=number,
        max_rounds=max_rounds,
        cli=cli,
        model=meta.get("Model", "?"),
        verdict=meta.get("Verdict", "none"),
        critical=crit_c,
        important=imp_c,
        minor=min_c,
        action=action_val,
        sha=meta.get("SHA", ""),
    )
    next_steps = (
        "To be written after verifying every finding against source and approved Spec/HLD: "
        "auto-apply Valid doc revisions + record decisions in both Interactive and Autonomous modes "
        "(halt ONLY on Circuit Breaker, CRITICAL_CONFLICT, or Debatable trade-off), "
        "run check_epic_readiness.py, and advance to next review round (package after convergence)."
        if kind == "principal"
        else NEXT_STEPS
    )
    out += ["", "## Next Steps", "", next_steps]
    print("\n".join(out))
    return 2 if action_val == "REVIEW_INCOMPLETE_RERUN" else 0


def _emit_review_heartbeat(
    root: Path,
    epic_dir: str | None,
    *,
    kind: str = "code",
    phase: str = "reviewing",
    round_num: int = 1,
    max_rounds: int = MAX_REVIEW_ROUNDS,
    cli: str = "",
    model: str = "",
    verdict: str = "",
    critical: int = 0,
    important: int = 0,
    minor: int = 0,
    action: str = "",
    detail: str = "",
    sha: str = "",
    head_sha: str = "",
) -> None:
    if not epic_dir or kind == CRITIC_KIND:
        return
    try:
        scripts_dir = root / "scripts"
        if not scripts_dir.is_dir():
            scripts_dir = Path(__file__).resolve().parents[4] / "scripts"
        if str(scripts_dir) not in sys.path:
            sys.path.insert(0, str(scripts_dir))
        import _state_envelope

        kind_norm = "principal" if kind == "principal" else "code"
        kind_label = (
            "Principal Review" if kind_norm == "principal" else "Cross-Model Review"
        )
        stage_label = (
            "Stage 2 (Principal Review)"
            if kind_norm == "principal"
            else "Stage 3 Phase 4 (Review)"
        )

        existing_hb: dict[str, Any] = {}
        for candidate in (
            root / ".devtool" / "state" / f"{epic_dir}.heartbeat.json",
            root
            / ".devtool"
            / "state"
            / f"{epic_dir.replace('_', '-')}.heartbeat.json",
        ):
            if candidate.is_file():
                existing_hb = _state_envelope.read_json_safe(candidate, {})
                if existing_hb:
                    break
        prev_rev = existing_hb.get("review_state")
        prev_dict: dict[str, Any] = dict(prev_rev) if isinstance(prev_rev, dict) else {}
        prev_kind = prev_dict.get("kind")
        prev_round = (
            int(prev_dict.get("round") or 0)
            if str(prev_dict.get("round") or "").isdigit()
            else 0
        )
        target_round = (
            int(round_num)
            if round_num
            else (prev_round if prev_kind == kind_norm and prev_round > 0 else 1)
        )
        if prev_kind != kind_norm or target_round != prev_round or phase == "reviewing":
            rev_dict: dict[str, Any] = {
                "kind": kind_norm,
                "round": target_round,
                "max_rounds": int(
                    max_rounds or prev_dict.get("max_rounds") or MAX_REVIEW_ROUNDS
                ),
            }
            if cli or prev_dict.get("cli"):
                rev_dict["cli"] = cli or prev_dict.get("cli")
            if model or prev_dict.get("model"):
                rev_dict["model"] = model or prev_dict.get("model")
        else:
            rev_dict = dict(prev_dict)
            rev_dict["kind"] = kind_norm
            rev_dict["round"] = target_round
            rev_dict["max_rounds"] = int(
                max_rounds or rev_dict.get("max_rounds") or MAX_REVIEW_ROUNDS
            )
            if cli:
                rev_dict["cli"] = cli
            if model:
                rev_dict["model"] = model
        rev_dict["phase"] = phase
        if verdict:
            rev_dict["verdict"] = verdict
        if phase == "triage" or critical or important or minor:
            rev_dict["critical"] = int(critical)
            rev_dict["important"] = int(important)
            rev_dict["minor"] = int(minor)
        if action:
            rev_dict["action"] = action
        if sha:
            rev_dict["sha"] = sha
        if head_sha:
            rev_dict["head_sha"] = head_sha

        eff_round = rev_dict.get("round", 1)
        eff_max = rev_dict.get("max_rounds", MAX_REVIEW_ROUNDS)
        eff_cli = rev_dict.get("cli", "reviewer")
        eff_model = rev_dict.get("model", "")
        cli_model = f"{eff_cli} ({eff_model})" if eff_model else eff_cli

        if phase == "reviewing":
            sub_detail = detail or f"Round {eff_round}/{eff_max}: {cli_model} reviewing"
            event_msg = (
                f"{kind_label} Round {eff_round}/{eff_max}: {cli_model} reviewing..."
            )
        elif phase == "triage":
            v_str = rev_dict.get("verdict", "")
            act_str = rev_dict.get("action", "")
            counts_str = f"{rev_dict.get('critical', 0)}C/{rev_dict.get('important', 0)}I/{rev_dict.get('minor', 0)}M"
            suffix = (
                f" -> {v_str} ({counts_str}" + (f" · {act_str})" if act_str else ")")
                if v_str
                else ""
            )
            sub_detail = (
                detail or f"Round {eff_round}/{eff_max}: Lập bảng triage{suffix}"
            )
            event_msg = (
                f"{kind_label} Round {eff_round}/{eff_max}: Lập bảng triage{suffix}"
            )
        elif phase == "fixing":
            sub_detail = detail or f"Round {eff_round}/{eff_max}: Fix findings"
            event_msg = f"{kind_label} Round {eff_round}/{eff_max}: Fix findings" + (
                f" ({detail})" if detail else ""
            )
        elif phase == "verifying":
            sub_detail = detail or f"Round {eff_round}/{eff_max}: Verifying fixes"
            event_msg = f"{kind_label} Round {eff_round}/{eff_max}: Verifying" + (
                f" ({detail})" if detail else ""
            )
        else:
            sub_detail = detail or f"Round {eff_round}/{eff_max}: {phase}"
            event_msg = f"{kind_label} Round {eff_round}/{eff_max}: {phase}"

        rev_dict["label"] = sub_detail
        extra_dirs = _state_envelope.resolve_shared_devtool_dirs(root)
        _state_envelope.update_epic_heartbeat(
            root,
            epic_dir,
            stage=stage_label,
            sub_step=phase,
            sub_step_detail=sub_detail,
            review_state=rev_dict,
            last_event=event_msg,
            extra_devtool_dirs=extra_dirs,
        )
        is_active_phase = phase in (
            "reviewing",
            "fixing",
            "verifying",
            "converged",
        ) or (
            phase == "triage"
            and not str(action or "").startswith("CIRCUIT_BREAKER_HALT")
        )
        if is_active_phase:
            _state_envelope.clear_pending_decision(
                root, epic_dir, extra_devtool_dirs=extra_dirs
            )
            alt_slug = epic_dir.replace("_", "-")
            if alt_slug != epic_dir:
                _state_envelope.clear_pending_decision(
                    root, alt_slug, extra_devtool_dirs=extra_dirs
                )
    except Exception:  # noqa: BLE001
        return


def status_cmd(args: argparse.Namespace) -> int:
    """Update review micro-step phase (reviewing, triage, fixing, verifying, converged) in epic heartbeat."""
    root = Path(git_run(Path.cwd(), "rev-parse", "--show-toplevel").decode().strip())
    kind = getattr(args, "kind", "code")
    round_num = getattr(args, "round", None) or 0
    if not round_num:
        name, _ = review_file(kind)
        path = root / ".devtool" / "epic" / args.epic_dir / name
        rounds = rounds_in(path.read_text(encoding="utf-8")) if path.exists() else []
        round_num = rounds[-1][0] if rounds else 1
    max_rounds = resolve_effective_max_rounds(
        root, kind, getattr(args, "max_rounds", None)
    )
    _emit_review_heartbeat(
        root,
        args.epic_dir,
        kind=kind,
        phase=args.phase,
        round_num=round_num,
        max_rounds=max_rounds,
        detail=getattr(args, "detail", "") or "",
        head_sha=head_of(root),
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    modes = parser.add_subparsers(dest="mode", required=True)
    runner = modes.add_parser(
        "run", help="have the CLI review the epic and record a round"
    )
    runner.add_argument("--kind", choices=(*KINDS, CRITIC_KIND), default="code")
    runner.add_argument("--epic-dir")
    runner.add_argument(
        "--target",
        choices=("code", "design"),
        default="code",
        help="with --kind critic, what the pass reads: the code change or the HLD and the BDD suite",
    )
    runner.add_argument("--doc")
    runner.add_argument("--base", required=True)
    runner.add_argument(
        "--cli", choices=("claude", "codex", "ollama", "agy", "kiro"), default=None
    )
    runner.add_argument("--model")
    runner.add_argument("--thinking-level", choices=THINKING_LEVELS, default=None)
    runner.add_argument("--host", default=local_review.host_from_env())
    runner.add_argument("--num-ctx", type=int, default=None)
    runner.add_argument("--timeout", type=int, default=1800)
    runner.add_argument(
        "--idle-timeout",
        type=float,
        default=900.0,
        help="abort stalled review CLI after N seconds with zero output (0 disables; default: 900)",
    )
    runner.add_argument(
        "--startup-idle-timeout",
        type=float,
        default=180.0,
        help="abort review CLI after N seconds with zero first-byte output or liveness delta (0 disables; default: 180)",
    )
    runner.add_argument("--facts-timeout", type=int, default=300)
    runner.add_argument("--diff-limit", type=int, default=MAX_DIFF_LINES)
    runner.add_argument("--commits")
    runner.add_argument("--developer-note")
    runner.add_argument(
        "--max-rounds",
        type=int,
        default=None,
        help="maximum completed review rounds before Circuit Breaker halts (default: per-kind config)",
    )
    runner.add_argument(
        "--force",
        action="store_true",
        help="override the max-rounds Circuit Breaker limit when explicitly requested; "
        "with --kind critic, call a provider although a current record exists",
    )
    runner.add_argument(
        "--no-receipt-check",
        action="store_true",
        help="review a code round 1 SHA that has no passing epic quality receipt",
    )
    runner.add_argument(
        "--auto-quota",
        action="store_true",
        help="auto-select provider priority using check-quota thresholds",
    )
    runner.add_argument(
        "--provider-priority",
        type=str,
        default=None,
        help="comma-separated provider priority order for --auto-quota (e.g. codex,claude,kiro,agy)",
    )
    runner.add_argument(
        "--profile",
        type=str,
        default=None,
        help="explicit agy profile name to pin for review",
    )
    runner.add_argument(
        "--full",
        action="store_true",
        help="review every artefact/diff even when an earlier round exists (default: delta)",
    )
    runner.add_argument(
        "--new-revision",
        action="store_true",
        help="archive existing review rounds under '## Superseded Rounds' and start a fresh Round 1",
    )
    runner.add_argument(
        "--strict-cross-family",
        action="store_true",
        help="fail closed with exit 3 on load-bearing epics when all cross-family candidates are exhausted (default: warn and fall back to any available same-family provider)",
    )
    checker = modes.add_parser(
        "check", help="list undecided blocking findings of the latest completed round"
    )
    checker.add_argument("--kind", choices=KINDS, default="code")
    checker.add_argument("--epic-dir", required=True)
    triager = modes.add_parser(
        "triage",
        help="print the latest round as a skeleton to fill before acting on it",
    )
    triager.add_argument("--kind", choices=KINDS, default="code")
    triager.add_argument("--epic-dir", required=True)
    triager.add_argument("--max-rounds", type=int, default=None)
    decider = modes.add_parser(
        "record-decision",
        aliases=["record-decisions"],
        help="structurally rewrite Decision cell(s) of Round N without breaking Markdown columns",
    )
    decider.add_argument("--kind", choices=KINDS, default="code")
    decider.add_argument("--epic-dir", required=True)
    decider.add_argument("--round", type=int, required=True)
    decider.add_argument("--finding", required=True)
    decider.add_argument("--decision", required=True)
    decider.add_argument(
        "--require-epic-head",
        action="store_true",
        help="verify HEAD touched code/epic artefacts (and matches fixed-in SHA) before writing",
    )
    decider.add_argument(
        "--expected-round-sha",
        default=None,
        help="require active Round N's recorded SHA to match this hex prefix (>=7 chars) under the lock",
    )
    decider.add_argument(
        "--expected-revision",
        type=int,
        default=None,
        help="require the file's superseded revision count to match this integer under the lock",
    )
    eligibility_parser = modes.add_parser(
        "critic-eligibility",
        help="print the providers eligible for the critic pass without calling any",
    )
    eligibility_parser.add_argument("--epic-dir", required=True)
    eligibility_parser.add_argument(
        "--target",
        choices=("code", "design"),
        default="code",
        help="with design, leave out the provider the Principal Review would pick first (reads quota)",
    )
    overrule_parser = modes.add_parser(
        "critic-decision",
        help="record Role 1.0's overrule of a design oppose in critic_design.json",
    )
    overrule_parser.add_argument("--epic-dir", required=True)
    overrule_parser.add_argument("--decision", required=True)
    report_parser = modes.add_parser(
        "review-report",
        aliases=["critic-report"],
        help="print the Gate 5 Red-Team Review and Least-Confident Decisions block",
    )
    report_parser.add_argument("--epic-dir", required=True)
    report_parser.add_argument("--base", required=True)
    status_parser = modes.add_parser(
        "status", help="update review micro-step phase in epic heartbeat"
    )
    status_parser.add_argument("--kind", choices=KINDS, default="code")
    status_parser.add_argument("--epic-dir", required=True)
    status_parser.add_argument(
        "--phase",
        choices=("reviewing", "triage", "fixing", "verifying", "converged"),
        required=True,
    )
    status_parser.add_argument("--round", type=int, default=None)
    status_parser.add_argument("--max-rounds", type=int, default=None)
    status_parser.add_argument("--detail", type=str, default="")
    args = parser.parse_args(argv)

    if args.mode == "run":
        if getattr(args, "new_revision", False) and not args.epic_dir:
            print("error: --new-revision requires --epic-dir", file=sys.stderr)
            return 2
        if args.target == "design" and args.kind != CRITIC_KIND:
            print("error: --target design requires --kind critic", file=sys.stderr)
            return 2
        if args.doc:
            if getattr(args, "kind", "code") != "principal":
                print("error: --doc requires --kind principal", file=sys.stderr)
                return 2
            if args.epic_dir:
                print(
                    "error: specify either --epic-dir or --doc, not both",
                    file=sys.stderr,
                )
                return 2
        elif not args.epic_dir and getattr(args, "kind", "code") == "principal":
            print(
                "error: one of --epic-dir or --doc is required for principal review",
                file=sys.stderr,
            )
            return 2
        elif not args.epic_dir and args.kind == CRITIC_KIND:
            return _retired_critic_cmd(args)

    try:
        if args.mode == "run" and args.kind == CRITIC_KIND:
            return _retired_critic_cmd(args)
        return {
            "run": run,
            "critic-eligibility": _retired_critic_cmd,
            "critic-decision": _retired_critic_cmd,
            "review-report": review_report,
            "critic-report": review_report,
            "check": check,
            "triage": triage,
            "record-decision": record_decision_cmd,
            "record-decisions": record_decision_cmd,
            "status": status_cmd,
        }[args.mode](args)
    except (ContractError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
