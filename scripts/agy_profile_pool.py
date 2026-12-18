#!/usr/bin/env python3
"""Global Antigravity profile pool, exclusive lease management, and exhaustion reporting."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import errno
import fcntl
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
from types import ModuleType
from typing import TYPE_CHECKING, Any
import uuid

if TYPE_CHECKING:
    from persona_config import PersonaBinding

_SCRIPTS_DIR = Path(__file__).resolve().parent


def _load_module_by_path(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    if not path.is_file():
        raise RuntimeError(f"Required module file not found: {path}")
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to create module spec for {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return mod


_pc = _load_module_by_path("persona_config", _SCRIPTS_DIR / "persona_config.py")

POOL_SCHEMA_VERSION: int = 1
DEFAULT_LEASE_TTL_SECONDS: int = 180
DEFAULT_HEARTBEAT_SECONDS: int = 30
DEFAULT_EXHAUSTED_RECHECK_SECONDS: int = 600
DEFAULT_MAX_CONCURRENT: int = 2
QUOTA_CACHE_TTL_SECONDS: int = 120
DEFAULT_WEEKLY_SOFT_GUARD_FRACTION: float = 0.15
DEFAULT_WEEKLY_GUARD_EXEMPT_HOURS: float = 12.0
_ACTIVE_WINDOW_FRESH_THRESHOLD: float = 0.99

PROFILE_NAME_RE: re.Pattern[str] = re.compile(r"^[a-zA-Z0-9_-]+$")
_INELIGIBLE_ACCOUNT_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat, re.IGNORECASE)
    for pat in (
        r"eligibility check failed",
        r"not eligible for antigravity",
        r"verify your account.*to continue",
        r"service has been disabled in this account",
        r"violation of terms of service",
    )
)


def is_ineligible_account_error(text: str) -> bool:
    """Return True when runtime CLI output indicates an ineligible or disabled Antigravity account."""
    if not text:
        return False
    return any(pat.search(text) for pat in _INELIGIBLE_ACCOUNT_PATTERNS)


_ALLOWED_CONFIG_KEYS: frozenset[str] = frozenset(
    {
        "schema_version",
        "pool",
        "lease_ttl_seconds",
        "heartbeat_seconds",
        "exhausted_recheck_seconds",
        "agy_extra_args",
        "allow_concurrent_ag_run",
        "weekly_soft_guard_fraction",
    }
)
_ALLOWED_POOL_ENTRY_KEYS: frozenset[str] = frozenset(
    {"profile", "priority", "max_concurrent", "allow_concurrent_ag_run"}
)
_ALLOWED_ROLES: frozenset[str] = frozenset({"orchestrator", "runner"})
_NON_AGY_SWITCH_ORDER: tuple[str, ...] = ("codex", "kiro", "claude")
_QUOTA_WINDOW_KEYS: tuple[str, ...] = (
    "gemini5h",
    "geminiWeekly",
    "claude5h",
    "claudeWeekly",
    "argonWeekly",
)
ALLOWED_AGY_QUOTA_POOLS: frozenset[str] = frozenset(
    {"argonWeekly", "gemini5h", "claude5h"}
)
ALLOWED_SELECTION_STRATEGIES: frozenset[str] = frozenset({"pool_order", "max_headroom"})
DEFAULT_QUOTA_THRESHOLDS: dict[str, float] = {
    "5h_min_fraction": 0.15,
    "7d_min_fraction": 0.02,
    "agy_argon_min_fraction": 0.10,
}


class AgyPoolError(ValueError):
    """Raised when agy pool configuration or lease operations fail validation."""


@dataclass(frozen=True)
class QuotaVerdict:
    """Result of evaluating an agy quota payload against configured thresholds."""

    sufficient: bool
    failing: list[dict[str, Any]]


@dataclass(frozen=True)
class Acquisition:
    """Result of acquiring (or failing to acquire) an agy profile lease."""

    profile: str | None
    via_ag_run: bool
    owner_id: str
    skipped: dict[str, str]
    reason: str | None


def profiles_config_path(real_home: Path | str | None = None) -> Path:
    """Return path to global agy_profiles.json under REAL_HOME."""
    return _pc.get_real_home(real_home) / ".d3nexus" / "agy_profiles.json"


def leases_file_path(real_home: Path | str | None = None) -> Path:
    """Return path to global agy_profile_leases.json under REAL_HOME."""
    return _pc.get_real_home(real_home) / ".d3nexus" / "agy_profile_leases.json"


def detect_host_profile(env: Mapping[str, str] | None = None) -> str | None:
    """Return the Antigravity profile hosting the current process, or None."""
    env_map = os.environ if env is None else env
    agy_profile = str(env_map.get("AGY_PROFILE", "") or "").strip()
    if agy_profile:
        return agy_profile
    home_val = str(env_map.get("HOME", "") or "")
    if "/antigravity_homes/" in home_val:
        tail = home_val.split("/antigravity_homes/", 1)[1]
        candidate = tail.split("/", 1)[0].strip()
        if candidate:
            return candidate
    return None


def _coerce_now(now: datetime | None = None) -> datetime:
    current = now if now is not None else datetime.now(timezone.utc)
    if current.tzinfo is None:
        return current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_iso_or_raw(raw: Any) -> str:
    parsed = _parse_utc(raw)
    if parsed is not None:
        return _format_utc(parsed)
    return str(raw) if raw is not None else "unknown"


def _read_json_object(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AgyPoolError(f"Failed to read '{path}': {exc}") from exc
    if not isinstance(raw, dict):
        raise AgyPoolError(f"Configuration '{path}' must be a JSON object")
    return raw


def _with_file_lock(
    target_path: Path,
    callback: Callable[[], Any],
) -> Any:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = target_path.with_name(f"{target_path.name}.lock")
    with open(lock_path, "a", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            return callback()
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def _validate_positive_number(value: Any, key: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise AgyPoolError(
            f"Invalid '{key}' value '{value}'; expected a positive number"
        )
    return float(value)


def _validate_positive_int(value: Any, key: str) -> int:
    if type(value) is not int or value < 1:
        raise AgyPoolError(f"Invalid '{key}' value '{value}'; expected integer >= 1")
    return value


def _validate_non_negative_int(value: Any, key: str) -> int:
    if type(value) is not int or value < 0:
        raise AgyPoolError(f"Invalid '{key}' value '{value}'; expected integer >= 0")
    return value


def _validate_bool(value: Any, key: str) -> bool:
    if not isinstance(value, bool):
        raise AgyPoolError(f"Invalid '{key}' value '{value}'; expected boolean")
    return value


def _entry_allows_concurrent_ag_run(
    entry: Mapping[str, Any], cfg: Mapping[str, Any]
) -> bool:
    if "allow_concurrent_ag_run" in entry and isinstance(
        entry["allow_concurrent_ag_run"], bool
    ):
        return bool(entry["allow_concurrent_ag_run"])
    return bool(cfg.get("allow_concurrent_ag_run", False))


def validate_profile_name(name: Any) -> str:
    """Validate profile name format without touching filesystem."""
    if not isinstance(name, str) or not PROFILE_NAME_RE.fullmatch(name):
        raise AgyPoolError(
            f"Invalid profile name '{name}'; expected characters matching ^[a-zA-Z0-9_-]+$"
        )
    return name


def validate_profile_dir(name: str, real_home: Path | str | None = None) -> Path:
    """Verify profile exists as a real directory (not symlink) under antigravity_homes."""
    validate_profile_name(name)
    profile_dir = _pc.get_real_home(real_home) / "antigravity_homes" / name
    if profile_dir.is_symlink():
        raise AgyPoolError(
            f"Profile '{name}' directory '{profile_dir}' must not be a symlink"
        )
    if not profile_dir.is_dir():
        raise AgyPoolError(f"Profile '{name}' directory does not exist: {profile_dir}")
    return profile_dir


def _default_pool_config() -> dict[str, Any]:
    return {
        "schema_version": POOL_SCHEMA_VERSION,
        "pool": [],
        "lease_ttl_seconds": DEFAULT_LEASE_TTL_SECONDS,
        "heartbeat_seconds": DEFAULT_HEARTBEAT_SECONDS,
        "exhausted_recheck_seconds": DEFAULT_EXHAUSTED_RECHECK_SECONDS,
        "agy_extra_args": [],
    }


def validate_pool_config(raw: Any) -> dict[str, Any]:
    """Validate and normalize an agy_profiles.json mapping."""
    if not isinstance(raw, Mapping):
        raise AgyPoolError(
            f"Invalid agy_profiles.json root '{raw}'; expected JSON object"
        )

    unknown_top = set(raw) - _ALLOWED_CONFIG_KEYS
    if unknown_top:
        bad = min(unknown_top)
        raise AgyPoolError(f"Unknown key '{bad}' in agy_profiles.json")

    sv = raw.get("schema_version")
    if type(sv) is not int or sv != POOL_SCHEMA_VERSION:
        raise AgyPoolError(
            f"Unsupported schema_version '{sv}' in agy_profiles.json; expected {POOL_SCHEMA_VERSION}"
        )

    lease_ttl = _validate_positive_number(
        raw.get("lease_ttl_seconds", DEFAULT_LEASE_TTL_SECONDS),
        "lease_ttl_seconds",
    )
    heartbeat_sec = _validate_positive_number(
        raw.get("heartbeat_seconds", DEFAULT_HEARTBEAT_SECONDS),
        "heartbeat_seconds",
    )
    recheck_sec = _validate_positive_number(
        raw.get("exhausted_recheck_seconds", DEFAULT_EXHAUSTED_RECHECK_SECONDS),
        "exhausted_recheck_seconds",
    )

    extra_args_raw = raw.get("agy_extra_args", [])
    if not isinstance(extra_args_raw, list) or any(
        not isinstance(item, str) for item in extra_args_raw
    ):
        raise AgyPoolError(
            f"Invalid 'agy_extra_args' value '{extra_args_raw}'; expected list of strings"
        )

    top_allow_concurrent: bool | None = None
    if "allow_concurrent_ag_run" in raw and raw["allow_concurrent_ag_run"] is not None:
        top_allow_concurrent = _validate_bool(
            raw["allow_concurrent_ag_run"], "allow_concurrent_ag_run"
        )

    weekly_soft_guard: float | None = None
    if (
        "weekly_soft_guard_fraction" in raw
        and raw["weekly_soft_guard_fraction"] is not None
    ):
        raw_guard = raw["weekly_soft_guard_fraction"]
        if (
            isinstance(raw_guard, bool)
            or not isinstance(raw_guard, (int, float))
            or not (0.0 <= float(raw_guard) <= 1.0)
        ):
            raise AgyPoolError(
                f"Invalid 'weekly_soft_guard_fraction' value '{raw_guard}'; expected number in [0.0, 1.0]"
            )
        weekly_soft_guard = float(raw_guard)

    pool_raw = raw.get("pool", [])
    if not isinstance(pool_raw, list):
        raise AgyPoolError(f"Invalid 'pool' value '{pool_raw}'; expected list")

    seen_profiles: set[str] = set()
    normalized_pool: list[dict[str, Any]] = []
    for entry in pool_raw:
        if not isinstance(entry, Mapping):
            raise AgyPoolError(f"Invalid pool entry '{entry}'; expected object")
        unknown_entry = set(entry) - _ALLOWED_POOL_ENTRY_KEYS
        if unknown_entry:
            bad = min(unknown_entry)
            raise AgyPoolError(f"Unknown key '{bad}' in pool entry")
        profile_name = validate_profile_name(entry.get("profile"))
        if profile_name in seen_profiles:
            raise AgyPoolError(f"Duplicate profile '{profile_name}' in pool")
        seen_profiles.add(profile_name)
        priority = _validate_positive_int(entry.get("priority"), "priority")
        max_conc = _validate_non_negative_int(
            entry.get("max_concurrent", DEFAULT_MAX_CONCURRENT),
            "max_concurrent",
        )
        normalized_entry: dict[str, Any] = {
            "profile": profile_name,
            "priority": priority,
            "max_concurrent": max_conc,
        }
        if (
            "allow_concurrent_ag_run" in entry
            and entry["allow_concurrent_ag_run"] is not None
        ):
            normalized_entry["allow_concurrent_ag_run"] = _validate_bool(
                entry["allow_concurrent_ag_run"], "allow_concurrent_ag_run"
            )
        normalized_pool.append(normalized_entry)

    normalized_pool.sort(key=lambda item: (int(item["priority"]), str(item["profile"])))
    result: dict[str, Any] = {
        "schema_version": POOL_SCHEMA_VERSION,
        "pool": normalized_pool,
        "lease_ttl_seconds": int(lease_ttl) if lease_ttl.is_integer() else lease_ttl,
        "heartbeat_seconds": int(heartbeat_sec)
        if heartbeat_sec.is_integer()
        else heartbeat_sec,
        "exhausted_recheck_seconds": int(recheck_sec)
        if recheck_sec.is_integer()
        else recheck_sec,
        "agy_extra_args": list(extra_args_raw),
    }
    if top_allow_concurrent is not None:
        result["allow_concurrent_ag_run"] = top_allow_concurrent
    if weekly_soft_guard is not None:
        result["weekly_soft_guard_fraction"] = weekly_soft_guard
    return result


def load_pool_config(real_home: Path | str | None = None) -> dict[str, Any]:
    """Load and validate agy_profiles.json, returning empty defaults when absent."""
    path = profiles_config_path(real_home)
    raw = _read_json_object(path)
    if raw is None:
        return _default_pool_config()
    return validate_pool_config(raw)


def _empty_profile_record() -> dict[str, Any]:
    return {
        "leases": [],
        "exhausted_until": None,
        "exhausted_checked_at": None,
        "exhausted_reason": None,
        "bucket_exhausted": {},
        "quota": None,
    }


def _normalize_bucket_exhausted(raw_buckets: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(raw_buckets, Mapping):
        return {}
    normalized: dict[str, dict[str, Any]] = {}
    for bucket, entry in raw_buckets.items():
        if not isinstance(entry, Mapping):
            continue
        b_key = str(bucket).strip()
        if not b_key:
            continue
        normalized[b_key] = {
            "until": entry.get("until"),
            "checked_at": entry.get("checked_at"),
            "reason": entry.get("reason"),
        }
    return normalized


def _load_or_init_leases_doc(path: Path) -> dict[str, Any]:
    raw = _read_json_object(path)
    if raw is None:
        return {"schema_version": POOL_SCHEMA_VERSION, "profiles": {}}
    sv = raw.get("schema_version")
    if type(sv) is not int or sv != POOL_SCHEMA_VERSION:
        raise AgyPoolError(
            f"Unsupported schema_version '{sv}' in '{path}'; expected {POOL_SCHEMA_VERSION}"
        )
    profiles = raw.get("profiles", {})
    if not isinstance(profiles, dict):
        raise AgyPoolError(f"Invalid 'profiles' mapping in '{path}'")
    normalized_profiles: dict[str, dict[str, Any]] = {}
    for prof_name, rec in profiles.items():
        if not isinstance(rec, Mapping):
            continue
        leases = rec.get("leases", [])
        normalized_profiles[str(prof_name)] = {
            "leases": list(leases) if isinstance(leases, list) else [],
            "exhausted_until": rec.get("exhausted_until"),
            "exhausted_checked_at": rec.get("exhausted_checked_at"),
            "exhausted_reason": rec.get("exhausted_reason"),
            "bucket_exhausted": _normalize_bucket_exhausted(
                rec.get("bucket_exhausted")
            ),
            "quota": dict(rec["quota"])
            if isinstance(rec.get("quota"), Mapping)
            else None,
        }
    return {"schema_version": POOL_SCHEMA_VERSION, "profiles": normalized_profiles}


def _ensure_profile_record(leases_doc: dict[str, Any], profile: str) -> dict[str, Any]:
    profiles: dict[str, dict[str, Any]] = leases_doc.setdefault("profiles", {})
    rec = profiles.get(profile)
    if not isinstance(rec, dict):
        rec = _empty_profile_record()
        profiles[profile] = rec
    else:
        rec.setdefault("leases", [])
        rec.setdefault("exhausted_until", None)
        rec.setdefault("exhausted_checked_at", None)
        rec.setdefault("exhausted_reason", None)
        if not isinstance(rec.get("bucket_exhausted"), dict):
            rec["bucket_exhausted"] = _normalize_bucket_exhausted(
                rec.get("bucket_exhausted")
            )
        rec.setdefault("quota", None)
    return rec


def _pid_alive(pid: Any) -> bool:
    if type(pid) is not int or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError as exc:
        return exc.errno != errno.ESRCH
    return True


def _is_lease_stale(
    lease: Mapping[str, Any],
    *,
    now: datetime,
    lease_ttl_seconds: float,
    current_host: str,
) -> bool:
    hb_dt = _parse_utc(lease.get("heartbeat_at"))
    if hb_dt is None:
        return True
    if (now - hb_dt).total_seconds() > lease_ttl_seconds:
        return True
    return str(lease.get("host", "")) == current_host and not _pid_alive(
        lease.get("pid")
    )


def _purge_stale_leases(
    leases_doc: dict[str, Any],
    *,
    now: datetime,
    lease_ttl_seconds: float,
    current_host: str,
) -> bool:
    changed = False
    profiles = leases_doc.get("profiles", {})
    if not isinstance(profiles, dict):
        return False
    for rec in profiles.values():
        leases = rec.get("leases", [])
        if not isinstance(leases, list) or not leases:
            continue
        live = [
            lease
            for lease in leases
            if isinstance(lease, dict)
            and not _is_lease_stale(
                lease,
                now=now,
                lease_ttl_seconds=lease_ttl_seconds,
                current_host=current_host,
            )
        ]
        if len(live) != len(leases):
            rec["leases"] = live
            changed = True
    return changed


def _has_capacity(
    leases: Sequence[Mapping[str, Any]],
    *,
    is_host_profile: bool,
    max_concurrent: int,
    allow_concurrent_ag_run: bool = False,
) -> bool:
    if max_concurrent <= 0:
        return False
    if allow_concurrent_ag_run:
        return len(leases) < max_concurrent
    if is_host_profile:
        if any(lease.get("launch") == "ag_run" for lease in leases):
            return False
        direct_count = sum(1 for lease in leases if lease.get("launch") == "direct")
        return direct_count < max_concurrent
    return len(leases) == 0


def agy_quota_pool_for_model(model_id: str) -> str:
    """Return the agy quota pool ('claude5h', 'argonWeekly', or 'gemini5h') consumed by `model_id`."""
    low = str(model_id or "").strip().lower()
    if any(tok in low for tok in ("claude", "sonnet", "opus", "haiku", "gpt")):
        return "claude5h"
    if "argon" in low or ("orchestrator" in low and "g1-pro" in low):
        return "argonWeekly"
    return "gemini5h"


def _safe_window_info(
    payload: Mapping[str, Any] | None, key: str
) -> tuple[Mapping[str, Any] | None, float | None, bool]:
    """Null-safely extract (window_dict, finite_fraction_or_none, unavailable_bool)."""
    if not isinstance(payload, Mapping):
        return None, None, False
    win = payload.get(key)
    if not isinstance(win, Mapping):
        return None, None, False
    unavailable = bool(win.get("unavailable", False))
    raw_frac = win.get("fraction")
    if (
        raw_frac is not None
        and not isinstance(raw_frac, bool)
        and isinstance(raw_frac, (int, float))
    ):
        fval = float(raw_frac)
        if math.isfinite(fval):
            return win, fval, unavailable
    return win, None, unavailable


def agy_profile_offers_model(
    payload: Mapping[str, Any] | None, model_id: str
) -> tuple[bool, str]:
    """Check whether a profile's quota/discovery payload offers `model_id`."""
    clean_model = str(model_id or "").strip()
    if not clean_model or not isinstance(payload, Mapping) or not payload:
        return True, ""
    q_pool = agy_quota_pool_for_model(clean_model)
    if q_pool == "argonWeekly":
        _, _, argon_unavail = _safe_window_info(payload, "argonWeekly")
        if payload.get("hasArgon") is False or argon_unavail:
            return False, f"model {clean_model} not offered (Argon unavailable)"
    elif q_pool == "claude5h":
        _, _, cld_unavail = _safe_window_info(payload, "claude5h")
        if cld_unavail:
            return (
                False,
                f"model {clean_model} not offered (third-party bucket unavailable)",
            )
    avail = payload.get("availableModels")
    if isinstance(avail, list):
        normalized = {
            str(item).strip().lower()
            for item in avail
            if isinstance(item, str) and item.strip()
        }
        if normalized and clean_model.lower() not in normalized:
            return False, f"model {clean_model} not in availableModels"
    return True, ""


def _sanitize_quota_payload(
    payload: Mapping[str, Any] | None,
    *,
    fetched_at: datetime | None = None,
) -> dict[str, Any] | None:
    if not isinstance(payload, Mapping):
        return None
    clean: dict[str, Any] = {}
    if "status" in payload and payload["status"] is not None:
        clean["status"] = str(payload["status"])
    if isinstance(payload.get("hasArgon"), bool):
        clean["hasArgon"] = payload["hasArgon"]
    raw_models = payload.get("availableModels")
    if isinstance(raw_models, list):
        models_clean = [
            item.strip()
            for item in raw_models
            if isinstance(item, str) and item.strip()
        ]
        if models_clean:
            clean["availableModels"] = models_clean
    for key in _QUOTA_WINDOW_KEYS:
        pool_raw, fval, _ = _safe_window_info(payload, key)
        if pool_raw is None:
            continue
        pool_clean: dict[str, Any] = {}
        if fval is not None:
            pool_clean["fraction"] = fval
        if "resetTime" in pool_raw and pool_raw["resetTime"] is not None:
            pool_clean["resetTime"] = str(pool_raw["resetTime"])
        if isinstance(pool_raw.get("unavailable"), bool):
            pool_clean["unavailable"] = pool_raw["unavailable"]
        if isinstance(pool_raw.get("sharedPool"), bool):
            pool_clean["sharedPool"] = pool_raw["sharedPool"]
        if pool_clean:
            clean[key] = pool_clean
    if fetched_at is not None:
        clean["fetched_at"] = _format_utc(fetched_at)
    return clean if clean else None


def evaluate_agy_quota(
    payload: Mapping[str, Any],
    quota_pool: str,
    thresholds: Mapping[str, float],
) -> QuotaVerdict:
    """Judge an agy quota payload for gemini5h, claude5h, or argonWeekly."""
    if not payload:
        return QuotaVerdict(sufficient=True, failing=[])

    thresh_5h = float(
        thresholds.get("5h_min_fraction", DEFAULT_QUOTA_THRESHOLDS["5h_min_fraction"])
    )
    thresh_7d = float(
        thresholds.get("7d_min_fraction", DEFAULT_QUOTA_THRESHOLDS["7d_min_fraction"])
    )
    thresh_argon = float(
        thresholds.get(
            "agy_argon_min_fraction", DEFAULT_QUOTA_THRESHOLDS["agy_argon_min_fraction"]
        )
    )

    failing: list[dict[str, Any]] = []
    if quota_pool == "argonWeekly":
        argon_win, argon_frac, argon_unavail = _safe_window_info(payload, "argonWeekly")
        if argon_win is not None and (
            argon_unavail or (argon_frac is not None and argon_frac < thresh_argon)
        ):
            failing.append(
                {
                    "window": "argonWeekly",
                    "fraction": argon_frac,
                    "threshold": thresh_argon,
                    "reset_at": argon_win.get("resetTime"),
                }
            )
        if isinstance(argon_win, Mapping) and bool(argon_win.get("sharedPool")):
            gem_win, gem_frac, gem_unavail = _safe_window_info(payload, "gemini5h")
            if gem_win is not None and (
                gem_unavail or (gem_frac is not None and gem_frac < thresh_5h)
            ):
                failing.append(
                    {
                        "window": "5h",
                        "fraction": gem_frac,
                        "threshold": thresh_5h,
                        "reset_at": gem_win.get("resetTime"),
                    }
                )
        return QuotaVerdict(sufficient=not failing, failing=failing)

    if quota_pool == "claude5h":
        cld5_win, cld5_frac, cld5_unavail = _safe_window_info(payload, "claude5h")
        if cld5_win is not None and (
            cld5_unavail or (cld5_frac is not None and cld5_frac < thresh_5h)
        ):
            failing.append(
                {
                    "window": "5h",
                    "fraction": cld5_frac,
                    "threshold": thresh_5h,
                    "reset_at": cld5_win.get("resetTime"),
                }
            )
        # agy_quota.parse_quota_items() emits {"fraction": 1.0, "unavailable": True} placeholders on unpopulated gem_5h/weekly windows.
        cldw_win, cldw_frac, cldw_unavail = _safe_window_info(payload, "claudeWeekly")
        if cldw_win is not None and (
            (cldw_frac is not None and cldw_frac <= thresh_7d)
            or (cldw_frac is None and cldw_unavail)
        ):
            failing.append(
                {
                    "window": "weekly",
                    "fraction": cldw_frac,
                    "threshold": thresh_7d,
                    "reset_at": cldw_win.get("resetTime"),
                }
            )
        return QuotaVerdict(sufficient=not failing, failing=failing)

    g5_win, g5_frac, g5_unavail = _safe_window_info(payload, "gemini5h")
    if g5_win is not None and (
        (g5_frac is not None and g5_frac < thresh_5h)
        or (g5_frac is None and g5_unavail)
    ):
        failing.append(
            {
                "window": "5h",
                "fraction": g5_frac,
                "threshold": thresh_5h,
                "reset_at": g5_win.get("resetTime"),
            }
        )

    gw_win, gw_frac, gw_unavail = _safe_window_info(payload, "geminiWeekly")
    if gw_win is not None and (
        (gw_frac is not None and gw_frac <= thresh_7d)
        or (gw_frac is None and gw_unavail)
    ):
        failing.append(
            {
                "window": "weekly",
                "fraction": gw_frac,
                "threshold": thresh_7d,
                "reset_at": gw_win.get("resetTime"),
            }
        )

    return QuotaVerdict(sufficient=not failing, failing=failing)


def default_fetcher(profile: str) -> dict[str, Any]:
    """Load scripts/agy_quota.py by path and return sanitized dashboard-shaped quota."""
    quota_path = _SCRIPTS_DIR / "agy_quota.py"
    if not quota_path.is_file():
        return {}
    try:
        mod = _load_module_by_path("agy_quota", quota_path)
        raw = mod.fetch_quota_for_profile(profile)
        formatted = mod.format_profile_for_dashboard(profile, raw)
    except Exception:
        return {}
    return _sanitize_quota_payload(formatted) or {}


def default_resident_probe(profile: str) -> bool:
    """Return True when pgrep finds a running process for antigravity_homes/<profile>/."""
    try:
        proc = subprocess.run(
            ["pgrep", "-f", f"antigravity_homes/{profile}/"],
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode == 0
    except OSError:
        return False


def _normalize_owner(
    owner: Mapping[str, Any] | str,
    *,
    launch: str,
    now: datetime,
) -> dict[str, Any]:
    if isinstance(owner, str):
        owner_id = owner.strip() or uuid.uuid4().hex
        return {
            "owner_id": owner_id,
            "repo": "",
            "epic": owner_id,
            "task": "",
            "slot": None,
            "role": "orchestrator",
            "launch": launch,
            "pid": os.getpid(),
            "host": socket.gethostname(),
            "acquired_at": _format_utc(now),
            "heartbeat_at": _format_utc(now),
        }

    role = str(owner.get("role") or "orchestrator")
    if role not in _ALLOWED_ROLES:
        raise AgyPoolError(
            f"Invalid lease role '{role}'; expected 'orchestrator' or 'runner'"
        )
    owner_id = str(owner.get("owner_id") or "").strip() or uuid.uuid4().hex
    raw_pid = owner.get("pid")
    pid = (
        int(raw_pid)
        if isinstance(raw_pid, int) and not isinstance(raw_pid, bool)
        else os.getpid()
    )
    host = str(owner.get("host") or "").strip() or socket.gethostname()
    slot_val = owner.get("slot")
    ts = _format_utc(now)
    return {
        "owner_id": owner_id,
        "repo": str(owner.get("repo") or ""),
        "epic": str(owner.get("epic") or ""),
        "task": str(owner.get("task") or ""),
        "slot": slot_val,
        "role": role,
        "launch": launch,
        "pid": pid,
        "host": host,
        "acquired_at": ts,
        "heartbeat_at": ts,
    }


def _is_exhausted_skip(
    rec: Mapping[str, Any],
    *,
    now: datetime,
    recheck_seconds: float,
) -> tuple[bool, bool]:
    """Return (should_skip_as_exhausted, recheck_interval_elapsed)."""
    until_dt = _parse_utc(rec.get("exhausted_until"))
    if until_dt is None:
        return False, False
    if until_dt <= now:
        return False, True
    checked_dt = _parse_utc(rec.get("exhausted_checked_at"))
    if checked_dt is None:
        return True, False
    if (now - checked_dt).total_seconds() < recheck_seconds:
        return True, False
    return False, True


def _is_bucket_entry_exhausted(
    entry: Mapping[str, Any] | None,
    *,
    now: datetime,
    recheck_seconds: float,
) -> tuple[bool, bool]:
    """Return (should_skip_as_exhausted, recheck_interval_elapsed) for a bucket_exhausted entry."""
    if not isinstance(entry, Mapping):
        return False, False
    until_dt = _parse_utc(entry.get("until"))
    if until_dt is None:
        return False, False
    if until_dt <= now:
        return False, True
    checked_dt = _parse_utc(entry.get("checked_at"))
    if checked_dt is None:
        return True, False
    if (now - checked_dt).total_seconds() < recheck_seconds:
        return True, False
    return False, True


def _is_bucket_exhausted_skip(
    rec: Mapping[str, Any],
    quota_pool: str,
    *,
    now: datetime,
    recheck_seconds: float,
) -> tuple[bool, bool]:
    """Combine account-wide exhaustion with bucket-isolated claude5h cooldown."""
    top_skip, top_recheck = _is_exhausted_skip(
        rec, now=now, recheck_seconds=recheck_seconds
    )
    if top_skip:
        return True, False
    buckets = rec.get("bucket_exhausted")
    if quota_pool == "claude5h" and isinstance(buckets, Mapping):
        b_skip, b_recheck = _is_bucket_entry_exhausted(
            buckets.get("claude5h"), now=now, recheck_seconds=recheck_seconds
        )
        if b_skip:
            return True, False
        return False, (top_recheck or b_recheck)
    return False, top_recheck


def _active_exhausted_until(rec: Mapping[str, Any], quota_pool: str) -> Any:
    if quota_pool == "claude5h":
        buckets = rec.get("bucket_exhausted")
        if isinstance(buckets, Mapping):
            cld_entry = buckets.get("claude5h")
            if isinstance(cld_entry, Mapping) and cld_entry.get("until") is not None:
                return cld_entry.get("until")
    return rec.get("exhausted_until")


def _invalidate_cached_claude5h(
    rec: dict[str, Any], sanitized_quota: dict[str, Any] | None
) -> None:
    if sanitized_quota is not None:
        q_copy = dict(sanitized_quota)
        cld_win = q_copy.get("claude5h")
        if isinstance(cld_win, Mapping):
            cld_copy = dict(cld_win)
            cld_copy["fraction"] = 0.0
            q_copy["claude5h"] = cld_copy
        rec["quota"] = q_copy
        return
    existing = rec.get("quota")
    if isinstance(existing, Mapping) and isinstance(existing.get("claude5h"), Mapping):
        q_copy = dict(existing)
        cld_copy = dict(existing["claude5h"])
        cld_copy["fraction"] = 0.0
        q_copy["claude5h"] = cld_copy
        rec["quota"] = q_copy
    else:
        rec["quota"] = None


def _failing_reason_and_reset(
    failing: Sequence[Mapping[str, Any]],
    *,
    now: datetime,
    recheck_seconds: float,
) -> tuple[str, str]:
    windows = {str(item.get("window")) for item in failing}
    has_5h = "5h" in windows
    has_weekly = "weekly" in windows or "argonWeekly" in windows
    if has_5h and has_weekly:
        reason = "5h+weekly"
    elif has_weekly:
        reason = "weekly"
    else:
        reason = "5h"

    reset_dts = [
        parsed
        for item in failing
        if (parsed := _parse_utc(item.get("reset_at"))) is not None
    ]
    if reset_dts:
        until_dt = max(reset_dts)
    else:
        until_dt = now + timedelta(seconds=recheck_seconds)
    return reason, _format_utc(until_dt)


def _pool_failure_reason(
    pool: Sequence[Mapping[str, Any]], skipped: Mapping[str, str]
) -> str:
    if not pool:
        return "pool_empty"
    if any(reason in ("leased", "resident_process") for reason in skipped.values()):
        return "pool_busy"
    if any(reason == "model_not_offered" for reason in skipped.values()) and all(
        reason in ("model_not_offered", "excluded", "disabled")
        for reason in skipped.values()
    ):
        return "model_not_offered"
    return "pool_exhausted"


def _claim_tentative_lease(
    leases_path: Path,
    *,
    profile: str,
    lease_entry: dict[str, Any],
    is_host_profile: bool,
    max_concurrent: int,
    recheck_seconds: float,
    lease_ttl_seconds: float,
    current_host: str,
    now: datetime,
    dry_run: bool,
    allow_concurrent_ag_run: bool = False,
    quota_pool: str = "gemini5h",
) -> tuple[str | None, dict[str, Any] | None, bool]:
    """Purge stale leases and tentatively claim `profile` under lock; returns (skip_reason, cached_quota, recheck_due)."""

    def _op() -> tuple[str | None, dict[str, Any] | None, bool]:
        doc = _load_or_init_leases_doc(leases_path)
        purged = _purge_stale_leases(
            doc,
            now=now,
            lease_ttl_seconds=lease_ttl_seconds,
            current_host=current_host,
        )
        rec = _ensure_profile_record(doc, profile)
        if max_concurrent <= 0:
            if purged and not dry_run:
                _pc._atomic_write_json(leases_path, doc)
            return "disabled", None, False
        skip_exhausted, recheck_due = _is_bucket_exhausted_skip(
            rec,
            quota_pool,
            now=now,
            recheck_seconds=recheck_seconds,
        )
        if skip_exhausted:
            if purged and not dry_run:
                _pc._atomic_write_json(leases_path, doc)
            return "exhausted", None, False
        if not _has_capacity(
            rec["leases"],
            is_host_profile=is_host_profile,
            max_concurrent=max_concurrent,
            allow_concurrent_ag_run=allow_concurrent_ag_run,
        ):
            if purged and not dry_run:
                _pc._atomic_write_json(leases_path, doc)
            return "leased", None, False

        cached_quota = (
            dict(rec["quota"]) if isinstance(rec.get("quota"), Mapping) else None
        )
        if not dry_run:
            rec["leases"].append(lease_entry)
            _pc._atomic_write_json(leases_path, doc)
        return None, cached_quota, recheck_due

    return _with_file_lock(leases_path, _op)


def _finalize_claim(
    leases_path: Path,
    *,
    profile: str,
    owner_id: str,
    passed: bool,
    sanitized_quota: dict[str, Any] | None,
    exhausted_until: str | None,
    exhausted_reason: str | None,
    now: datetime,
    quota_pool: str = "gemini5h",
    skip_exhaustion_mark: bool = False,
) -> None:
    def _op() -> None:
        doc = _load_or_init_leases_doc(leases_path)
        rec = _ensure_profile_record(doc, profile)
        buckets = rec.setdefault("bucket_exhausted", {})
        if passed:
            buckets.pop(quota_pool, None)
            top_until_dt = _parse_utc(rec.get("exhausted_until"))
            if quota_pool != "claude5h" or (
                top_until_dt is not None and top_until_dt <= now
            ):
                rec["exhausted_until"] = None
                rec["exhausted_checked_at"] = None
                rec["exhausted_reason"] = None
            if sanitized_quota is not None:
                cld_entry = (
                    buckets.get("claude5h") if isinstance(buckets, Mapping) else None
                )
                cld_until = (
                    _parse_utc(cld_entry.get("until"))
                    if isinstance(cld_entry, Mapping)
                    else None
                )
                if cld_until is not None and cld_until > now:
                    _invalidate_cached_claude5h(rec, sanitized_quota)
                else:
                    rec["quota"] = sanitized_quota
        else:
            rec["leases"] = [
                lease
                for lease in rec["leases"]
                if not (
                    isinstance(lease, Mapping) and lease.get("owner_id") == owner_id
                )
            ]
            if skip_exhaustion_mark:
                if sanitized_quota is not None:
                    rec["quota"] = sanitized_quota
            elif quota_pool == "claude5h" and not (
                isinstance(exhausted_reason, str)
                and exhausted_reason.startswith("status:")
            ):
                buckets["claude5h"] = {
                    "until": exhausted_until,
                    "checked_at": _format_utc(now),
                    "reason": exhausted_reason or "quota:claude5h",
                }
                _invalidate_cached_claude5h(rec, sanitized_quota)
            else:
                rec["exhausted_until"] = exhausted_until
                rec["exhausted_checked_at"] = _format_utc(now)
                rec["exhausted_reason"] = exhausted_reason
                if sanitized_quota is not None:
                    rec["quota"] = sanitized_quota
        _pc._atomic_write_json(leases_path, doc)

    _with_file_lock(leases_path, _op)


def _persist_cached_quotas(
    leases_path: Path,
    updates: Mapping[str, dict[str, Any]],
    *,
    now: datetime | None = None,
) -> None:
    if not updates:
        return
    eff_now = now if now is not None else datetime.now(timezone.utc)

    def _op() -> None:
        doc = _load_or_init_leases_doc(leases_path)
        for prof_name, sanitized in updates.items():
            rec = _ensure_profile_record(doc, prof_name)
            buckets = rec.get("bucket_exhausted")
            cld_entry = (
                buckets.get("claude5h") if isinstance(buckets, Mapping) else None
            )
            cld_until = (
                _parse_utc(cld_entry.get("until"))
                if isinstance(cld_entry, Mapping)
                else None
            )
            if cld_until is not None and cld_until > eff_now:
                _invalidate_cached_claude5h(rec, sanitized)
            else:
                rec["quota"] = sanitized
        _pc._atomic_write_json(leases_path, doc)

    _with_file_lock(leases_path, _op)


def _snapshot_for_acquire(
    leases_path: Path,
    *,
    now: datetime,
    lease_ttl_seconds: float,
    current_host: str,
    dry_run: bool,
) -> dict[str, Any]:
    def _op() -> dict[str, Any]:
        doc = _load_or_init_leases_doc(leases_path)
        purged = _purge_stale_leases(
            doc,
            now=now,
            lease_ttl_seconds=lease_ttl_seconds,
            current_host=current_host,
        )
        if purged and not dry_run:
            _pc._atomic_write_json(leases_path, doc)
        return doc

    return _with_file_lock(leases_path, _op)


def _get_quota_for_candidate(
    profile: str,
    *,
    cached_quota: dict[str, Any] | None,
    recheck_due: bool,
    fetcher: Callable[[str], Mapping[str, Any]],
    now: datetime,
    exhausted_until: Any = None,
) -> tuple[Mapping[str, Any], bool]:
    until_dt = _parse_utc(exhausted_until)
    reset_elapsed = until_dt is not None and until_dt <= now
    if not recheck_due and not reset_elapsed and isinstance(cached_quota, Mapping):
        fetched_dt = _parse_utc(cached_quota.get("fetched_at"))
        if (
            fetched_dt is not None
            and (now - fetched_dt).total_seconds() < QUOTA_CACHE_TTL_SECONDS
        ):
            return cached_quota, True
    try:
        fresh = fetcher(profile)
        return (fresh if isinstance(fresh, Mapping) else {}), False
    except Exception:
        return {}, False


def _extract_cached_window(
    quota: Mapping[str, Any] | None,
    key: str,
) -> tuple[float | None, datetime | None]:
    window, frac, _ = _safe_window_info(quota, key)
    if window is None:
        return None, None
    reset_dt = _parse_utc(window.get("resetTime"))
    return frac, reset_dt


def _candidate_quota_sort_key(
    entry: Mapping[str, Any],
    *,
    snap_profiles: Mapping[str, Any],
    quota_pool: str,
    thresholds: Mapping[str, float],
    now: datetime,
    weekly_soft_guard: float,
) -> tuple[Any, ...]:
    """Build deterministic tie-breaking key inside the same priority for 5H staggering + weekly guard.

    Within each priority:
      1. Weekly guard tier: 0 = healthy weekly (or weekly resets <= 12h),
         1 = low weekly (< weekly_soft_guard and > 12h until weekly reset),
         2 = cached weekly already at/below hard floor.
      2. Window tier (gemini5h):
         0 = Active 5H window (resetTime > now and min_5h <= fraction < 0.99) -> Earliest resetTime first (EDF),
         1 = Fresh 5H window (resetTime <= now or fraction >= 0.99) -> Highest weekly fraction first,
         2 = Unknown cached quota -> Highest weekly fraction, then profile name A-Z,
         3 = Cached 5H already below hard min_5h while resetTime > now -> Earliest resetTime first.
    """
    profile = str(entry["profile"])
    priority = int(entry["priority"])
    rec = snap_profiles.get(profile)
    quota = rec.get("quota") if isinstance(rec, Mapping) else None
    exempt_delta = timedelta(hours=DEFAULT_WEEKLY_GUARD_EXEMPT_HOURS)

    if quota_pool == "argonWeekly":
        min_argon = float(
            thresholds.get(
                "agy_argon_min_fraction",
                DEFAULT_QUOTA_THRESHOLDS["agy_argon_min_fraction"],
            )
        )
        aw_frac, aw_reset = _extract_cached_window(quota, "argonWeekly")
        if aw_reset is not None and aw_reset <= now:
            eff_aw: float | None = 1.0
            aw_active = False
            aw_fresh = True
            aw_far = False
        else:
            eff_aw = aw_frac
            aw_active = (
                aw_reset is not None
                and aw_reset > now
                and eff_aw is not None
                and eff_aw < _ACTIVE_WINDOW_FRESH_THRESHOLD
            )
            aw_fresh = eff_aw is not None and eff_aw >= _ACTIVE_WINDOW_FRESH_THRESHOLD
            aw_far = aw_reset is None or (aw_reset - now) > exempt_delta

        if eff_aw is None:
            wk_tier = 0
        elif eff_aw < min_argon:
            wk_tier = 2
        elif eff_aw < weekly_soft_guard and aw_far:
            wk_tier = 1
        else:
            wk_tier = 0

        if aw_active and eff_aw is not None and eff_aw >= min_argon:
            win_tier = 0
            edf_ts = aw_reset.timestamp() if aw_reset is not None else float("inf")
        elif aw_fresh:
            win_tier = 1
            edf_ts = 0.0
        elif eff_aw is None:
            win_tier = 2
            edf_ts = 0.0
        else:
            win_tier = 3
            edf_ts = aw_reset.timestamp() if aw_reset is not None else float("inf")

        return (
            priority,
            wk_tier,
            win_tier,
            edf_ts,
            -(eff_aw if eff_aw is not None else -1.0),
            profile,
        )

    min_5h = float(
        thresholds.get("5h_min_fraction", DEFAULT_QUOTA_THRESHOLDS["5h_min_fraction"])
    )
    min_7d = float(
        thresholds.get("7d_min_fraction", DEFAULT_QUOTA_THRESHOLDS["7d_min_fraction"])
    )

    wk_key = "claudeWeekly" if quota_pool == "claude5h" else "geminiWeekly"
    w5_key = "claude5h" if quota_pool == "claude5h" else "gemini5h"

    wk_frac, wk_reset = _extract_cached_window(quota, wk_key)
    if wk_reset is not None and wk_reset <= now:
        eff_wk: float | None = 1.0
        wk_tier = 0
    elif wk_frac is None:
        eff_wk = None
        wk_tier = 0
    elif wk_frac <= min_7d:
        eff_wk = wk_frac
        wk_tier = 2
    else:
        eff_wk = wk_frac
        wk_far = wk_reset is None or (wk_reset - now) > exempt_delta
        wk_tier = 1 if (wk_frac < weekly_soft_guard and wk_far) else 0

    w5_frac, w5_reset = _extract_cached_window(quota, w5_key)
    if w5_reset is not None and w5_reset <= now:
        eff_5h: float | None = 1.0
        win_tier = 1
        edf_ts = 0.0
    elif (
        w5_reset is not None
        and w5_reset > now
        and w5_frac is not None
        and w5_frac < _ACTIVE_WINDOW_FRESH_THRESHOLD
    ):
        eff_5h = w5_frac
        win_tier = 0 if w5_frac >= min_5h else 3
        edf_ts = w5_reset.timestamp()
    elif w5_frac is not None and w5_frac >= _ACTIVE_WINDOW_FRESH_THRESHOLD:
        eff_5h = w5_frac
        win_tier = 1
        edf_ts = 0.0
    else:
        eff_5h = w5_frac
        win_tier = 2
        edf_ts = 0.0

    return (
        priority,
        wk_tier,
        win_tier,
        edf_ts,
        -(eff_wk if eff_wk is not None else -1.0),
        -(eff_5h if eff_5h is not None else -1.0),
        profile,
    )


def _order_pool_candidates(
    pool: Sequence[dict[str, Any]],
    *,
    snap_profiles: Mapping[str, Any],
    quota_pool: str,
    thresholds: Mapping[str, float],
    now: datetime,
    weekly_soft_guard: float = DEFAULT_WEEKLY_SOFT_GUARD_FRACTION,
) -> list[dict[str, Any]]:
    """Order candidates strictly by priority, then 2-group EDF + weekly soft-guard."""
    return sorted(
        pool,
        key=lambda entry: _candidate_quota_sort_key(
            entry,
            snap_profiles=snap_profiles,
            quota_pool=quota_pool,
            thresholds=thresholds,
            now=now,
            weekly_soft_guard=weekly_soft_guard,
        ),
    )


def _build_lease_entry(
    owner: Mapping[str, Any] | str,
    *,
    owner_id: str,
    launch: str,
    now: datetime,
) -> dict[str, Any]:
    owner_seed: Mapping[str, Any] | str
    if isinstance(owner, Mapping):
        owner_dict = dict(owner)
        owner_dict["owner_id"] = owner_id
        owner_seed = owner_dict
    else:
        owner_seed = owner_id
    return _normalize_owner(owner_seed, launch=launch, now=now)


def _evaluate_candidate_payload(
    payload: Mapping[str, Any],
    *,
    quota_pool: str,
    thresholds: Mapping[str, float],
    required_model: str | None,
    now: datetime,
    recheck_seconds: float,
) -> tuple[str | None, str | None, str | None, bool]:
    err_text = payload.get("error")
    if isinstance(err_text, str) and is_ineligible_account_error(err_text):
        return (
            "status:INELIGIBLE",
            _format_utc(now + timedelta(seconds=recheck_seconds)),
            "status:INELIGIBLE",
            False,
        )
    raw_status = payload.get("status")
    if isinstance(raw_status, str) and raw_status and raw_status != "ACTIVE":
        status_tag = f"status:{raw_status}"
        return (
            status_tag,
            _format_utc(now + timedelta(seconds=recheck_seconds)),
            status_tag,
            False,
        )
    if required_model is not None:
        offered, _ = agy_profile_offers_model(payload, required_model)
        if not offered:
            return "model_not_offered", None, None, True
    verdict = evaluate_agy_quota(payload, quota_pool, thresholds)
    if not verdict.sufficient:
        ex_reason, ex_until = _failing_reason_and_reset(
            verdict.failing,
            now=now,
            recheck_seconds=recheck_seconds,
        )
        return "quota", ex_until, ex_reason, False
    return None, None, None, False


def _attempt_acquire_max_headroom(
    owner: Mapping[str, Any] | str,
    *,
    cfg: Mapping[str, Any],
    leases_path: Path,
    host_profile: str | None,
    quota_pool: str,
    thresholds: Mapping[str, float],
    fetcher: Callable[[str], Mapping[str, Any]],
    resident_probe: Callable[[str], bool],
    now: datetime,
    current_host: str,
    owner_id: str,
    dry_run: bool,
    snap_profiles: Mapping[str, Any],
    excluded_set: set[str],
    required_model: str | None,
) -> tuple[Acquisition | None, dict[str, str]]:
    lease_ttl = float(cfg["lease_ttl_seconds"])
    recheck_sec = float(cfg["exhausted_recheck_seconds"])
    skipped: dict[str, str] = {}
    passing: list[
        tuple[int, int, float, int, dict[str, Any], dict[str, Any] | None]
    ] = []
    fresh_passing_quotas: dict[str, dict[str, Any]] = {}

    for pool_order_index, entry in enumerate(cfg["pool"]):
        profile = str(entry["profile"])
        if profile in excluded_set:
            skipped[profile] = "excluded"
            continue
        max_conc = int(entry["max_concurrent"])
        if max_conc <= 0:
            skipped[profile] = "disabled"
            continue
        allow_shared = _entry_allows_concurrent_ag_run(entry, cfg)
        is_host = host_profile is not None and profile == host_profile

        rec = snap_profiles.get(profile, _empty_profile_record())
        skip_exhausted, recheck_due = _is_bucket_exhausted_skip(
            rec, quota_pool, now=now, recheck_seconds=recheck_sec
        )
        if skip_exhausted:
            skipped[profile] = "exhausted"
            continue
        if not _has_capacity(
            rec.get("leases", []),
            is_host_profile=is_host,
            max_concurrent=max_conc,
            allow_concurrent_ag_run=allow_shared,
        ):
            skipped[profile] = "leased"
            continue
        if not is_host and not allow_shared and resident_probe(profile):
            skipped[profile] = "resident_process"
            continue

        cached_quota = (
            dict(rec["quota"]) if isinstance(rec.get("quota"), Mapping) else None
        )
        payload, from_cache = _get_quota_for_candidate(
            profile,
            cached_quota=cached_quota,
            recheck_due=recheck_due,
            fetcher=fetcher,
            now=now,
            exhausted_until=_active_exhausted_until(rec, quota_pool),
        )
        sanitized = (
            _sanitize_quota_payload(payload, fetched_at=now)
            if not from_cache and payload
            else None
        )

        skip_tag, ex_until, ex_reason, skip_ex_mark = _evaluate_candidate_payload(
            payload,
            quota_pool=quota_pool,
            thresholds=thresholds,
            required_model=required_model,
            now=now,
            recheck_seconds=recheck_sec,
        )
        if skip_tag is not None:
            skipped[profile] = skip_tag
            if not dry_run and (not skip_ex_mark or sanitized is not None):
                _finalize_claim(
                    leases_path,
                    profile=profile,
                    owner_id=owner_id,
                    passed=False,
                    sanitized_quota=sanitized,
                    exhausted_until=ex_until,
                    exhausted_reason=ex_reason,
                    now=now,
                    quota_pool=quota_pool,
                    skip_exhaustion_mark=skip_ex_mark,
                )
            continue

        priority = int(entry["priority"])
        _, frac_val, _ = _safe_window_info(payload, quota_pool)
        quota_is_none = 1 if (not payload or frac_val is None) else 0
        target_fraction = float(frac_val) if frac_val is not None else -1.0
        if sanitized is not None:
            fresh_passing_quotas[profile] = sanitized
        passing.append(
            (
                priority,
                quota_is_none,
                -target_fraction,
                pool_order_index,
                entry,
                sanitized,
            )
        )

    passing.sort(key=lambda item: (item[0], item[1], item[2], item[3]))

    for _prio, _q_none, _neg_frac, _order_idx, entry, sanitized in passing:
        profile = str(entry["profile"])
        max_conc = int(entry["max_concurrent"])
        allow_shared = _entry_allows_concurrent_ag_run(entry, cfg)
        is_host = host_profile is not None and profile == host_profile
        via_ag_run = not is_host
        launch = "direct" if is_host else "ag_run"
        lease_entry = _build_lease_entry(
            owner, owner_id=owner_id, launch=launch, now=now
        )

        claim_skip, _cached_q, _recheck_due = _claim_tentative_lease(
            leases_path,
            profile=profile,
            lease_entry=lease_entry,
            is_host_profile=is_host,
            max_concurrent=max_conc,
            recheck_seconds=recheck_sec,
            lease_ttl_seconds=lease_ttl,
            current_host=current_host,
            now=now,
            dry_run=dry_run,
            allow_concurrent_ag_run=allow_shared,
            quota_pool=quota_pool,
        )
        if claim_skip is not None:
            skipped[profile] = claim_skip
            continue

        if not dry_run:
            other_quotas = {
                k: v for k, v in fresh_passing_quotas.items() if k != profile
            }
            _persist_cached_quotas(leases_path, other_quotas, now=now)
            _finalize_claim(
                leases_path,
                profile=profile,
                owner_id=owner_id,
                passed=True,
                sanitized_quota=sanitized,
                exhausted_until=None,
                exhausted_reason=None,
                now=now,
                quota_pool=quota_pool,
            )
        return (
            Acquisition(
                profile=profile,
                via_ag_run=via_ag_run,
                owner_id=owner_id,
                skipped=skipped,
                reason=None,
            ),
            skipped,
        )

    if not dry_run and fresh_passing_quotas:
        _persist_cached_quotas(leases_path, fresh_passing_quotas, now=now)
    return None, skipped


def _attempt_acquire_once(
    owner: Mapping[str, Any] | str,
    *,
    cfg: Mapping[str, Any],
    leases_path: Path,
    host_profile: str | None,
    quota_pool: str,
    thresholds: Mapping[str, float],
    fetcher: Callable[[str], Mapping[str, Any]],
    resident_probe: Callable[[str], bool],
    now: datetime,
    current_host: str,
    owner_id: str,
    dry_run: bool,
    excluded_set: set[str] | None = None,
    required_model: str | None = None,
    selection_strategy: str = "pool_order",
) -> tuple[Acquisition | None, dict[str, str]]:
    lease_ttl = float(cfg["lease_ttl_seconds"])
    recheck_sec = float(cfg["exhausted_recheck_seconds"])
    weekly_soft_guard = float(
        cfg.get("weekly_soft_guard_fraction", DEFAULT_WEEKLY_SOFT_GUARD_FRACTION)
    )
    active_excluded = excluded_set if excluded_set is not None else set()

    snapshot = _snapshot_for_acquire(
        leases_path,
        now=now,
        lease_ttl_seconds=lease_ttl,
        current_host=current_host,
        dry_run=dry_run,
    )
    snap_profiles = snapshot.get("profiles", {})

    if selection_strategy == "max_headroom":
        return _attempt_acquire_max_headroom(
            owner,
            cfg=cfg,
            leases_path=leases_path,
            host_profile=host_profile,
            quota_pool=quota_pool,
            thresholds=thresholds,
            fetcher=fetcher,
            resident_probe=resident_probe,
            now=now,
            current_host=current_host,
            owner_id=owner_id,
            dry_run=dry_run,
            snap_profiles=snap_profiles,
            excluded_set=active_excluded,
            required_model=required_model,
        )

    skipped: dict[str, str] = {}
    pool: list[dict[str, Any]] = _order_pool_candidates(
        cfg["pool"],
        snap_profiles=snap_profiles,
        quota_pool=quota_pool,
        thresholds=thresholds,
        now=now,
        weekly_soft_guard=weekly_soft_guard,
    )

    for entry in pool:
        profile = str(entry["profile"])
        if profile in active_excluded:
            skipped[profile] = "excluded"
            continue
        max_conc = int(entry["max_concurrent"])
        if max_conc <= 0:
            skipped[profile] = "disabled"
            continue
        allow_shared = _entry_allows_concurrent_ag_run(entry, cfg)
        is_host = host_profile is not None and profile == host_profile
        via_ag_run = not is_host
        launch = "direct" if is_host else "ag_run"

        rec = snap_profiles.get(profile, _empty_profile_record())
        skip_exhausted, _ = _is_bucket_exhausted_skip(
            rec, quota_pool, now=now, recheck_seconds=recheck_sec
        )
        if skip_exhausted:
            skipped[profile] = "exhausted"
            continue
        if not _has_capacity(
            rec.get("leases", []),
            is_host_profile=is_host,
            max_concurrent=max_conc,
            allow_concurrent_ag_run=allow_shared,
        ):
            skipped[profile] = "leased"
            continue
        if not is_host and not allow_shared and resident_probe(profile):
            skipped[profile] = "resident_process"
            continue

        lease_entry = _build_lease_entry(
            owner, owner_id=owner_id, launch=launch, now=now
        )

        claim_skip, cached_quota, recheck_due = _claim_tentative_lease(
            leases_path,
            profile=profile,
            lease_entry=lease_entry,
            is_host_profile=is_host,
            max_concurrent=max_conc,
            recheck_seconds=recheck_sec,
            lease_ttl_seconds=lease_ttl,
            current_host=current_host,
            now=now,
            dry_run=dry_run,
            allow_concurrent_ag_run=allow_shared,
            quota_pool=quota_pool,
        )
        if claim_skip is not None:
            skipped[profile] = claim_skip
            continue

        payload, from_cache = _get_quota_for_candidate(
            profile,
            cached_quota=cached_quota,
            recheck_due=recheck_due,
            fetcher=fetcher,
            now=now,
            exhausted_until=_active_exhausted_until(rec, quota_pool),
        )
        sanitized = (
            _sanitize_quota_payload(payload, fetched_at=now)
            if not from_cache and payload
            else None
        )

        skip_tag, ex_until, ex_reason, skip_ex_mark = _evaluate_candidate_payload(
            payload,
            quota_pool=quota_pool,
            thresholds=thresholds,
            required_model=required_model,
            now=now,
            recheck_seconds=recheck_sec,
        )
        if skip_tag is not None:
            skipped[profile] = skip_tag
            if not dry_run:
                _finalize_claim(
                    leases_path,
                    profile=profile,
                    owner_id=owner_id,
                    passed=False,
                    sanitized_quota=sanitized,
                    exhausted_until=ex_until,
                    exhausted_reason=ex_reason,
                    now=now,
                    quota_pool=quota_pool,
                    skip_exhaustion_mark=skip_ex_mark,
                )
            continue

        if not dry_run:
            _finalize_claim(
                leases_path,
                profile=profile,
                owner_id=owner_id,
                passed=True,
                sanitized_quota=sanitized,
                exhausted_until=None,
                exhausted_reason=None,
                now=now,
                quota_pool=quota_pool,
            )
        return (
            Acquisition(
                profile=profile,
                via_ag_run=via_ag_run,
                owner_id=owner_id,
                skipped=skipped,
                reason=None,
            ),
            skipped,
        )

    return None, skipped


def acquire(
    owner: Mapping[str, Any] | str,
    *,
    real_home: Path | str | None = None,
    host_profile: str | None = None,
    quota_pool: str = "gemini5h",
    thresholds: Mapping[str, float] | None = None,
    fetcher: Callable[[str], Mapping[str, Any]] | None = None,
    resident_probe: Callable[[str], bool] | None = None,
    wait_seconds: float = 0,
    poll_seconds: float = 15,
    now: datetime | None = None,
    dry_run: bool = False,
    exclude_profiles: Collection[str] = (),
    required_model: str | None = None,
    selection_strategy: str = "pool_order",
) -> Acquisition:
    """Acquire the best usable agy profile lease under `selection_strategy`, or return skip details."""
    if quota_pool not in ALLOWED_AGY_QUOTA_POOLS:
        raise AgyPoolError(
            f"Invalid quota_pool '{quota_pool}'; expected one of {sorted(ALLOWED_AGY_QUOTA_POOLS)}"
        )
    if selection_strategy not in ALLOWED_SELECTION_STRATEGIES:
        raise AgyPoolError(
            f"Invalid selection_strategy '{selection_strategy}'; expected one of {sorted(ALLOWED_SELECTION_STRATEGIES)}"
        )
    owner_id = (
        str(owner.get("owner_id") or "").strip()
        if isinstance(owner, Mapping)
        else owner.strip()
    ) or uuid.uuid4().hex
    cfg = load_pool_config(real_home=real_home)
    if not cfg["pool"]:
        return Acquisition(
            profile=None,
            via_ag_run=False,
            owner_id=owner_id,
            skipped={},
            reason="pool_empty",
        )

    active_thresholds = (
        thresholds if thresholds is not None else DEFAULT_QUOTA_THRESHOLDS
    )
    active_fetcher = fetcher if fetcher is not None else default_fetcher
    active_probe = (
        resident_probe if resident_probe is not None else default_resident_probe
    )
    leases_path = leases_file_path(real_home)
    current_host = (
        str(owner.get("host") or "").strip() if isinstance(owner, Mapping) else ""
    ) or socket.gethostname()
    excluded_set = {
        str(item).strip()
        for item in exclude_profiles
        if isinstance(item, str) and item.strip()
    }
    clean_required_model = (
        required_model.strip()
        if isinstance(required_model, str) and required_model.strip()
        else None
    )

    deadline = time.monotonic() + max(0.0, float(wait_seconds))
    while True:
        current_now = _coerce_now(now)
        acq, skipped = _attempt_acquire_once(
            owner,
            cfg=cfg,
            leases_path=leases_path,
            host_profile=host_profile,
            quota_pool=quota_pool,
            thresholds=active_thresholds,
            fetcher=active_fetcher,
            resident_probe=active_probe,
            now=current_now,
            current_host=current_host,
            owner_id=owner_id,
            dry_run=dry_run,
            excluded_set=excluded_set,
            required_model=clean_required_model,
            selection_strategy=selection_strategy,
        )
        if acq is not None:
            return acq

        failure_reason = _pool_failure_reason(cfg["pool"], skipped)
        if (
            dry_run
            or failure_reason in ("pool_exhausted", "model_not_offered")
            or wait_seconds <= 0
        ):
            return Acquisition(
                profile=None,
                via_ag_run=False,
                owner_id=owner_id,
                skipped=skipped,
                reason=failure_reason,
            )

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return Acquisition(
                profile=None,
                via_ag_run=False,
                owner_id=owner_id,
                skipped=skipped,
                reason=failure_reason,
            )
        time.sleep(min(max(0.05, float(poll_seconds)), remaining))


def heartbeat(
    owner_id: str,
    *,
    real_home: Path | str | None = None,
    now: datetime | None = None,
) -> bool:
    """Refresh heartbeat_at for the lease matching `owner_id`."""
    current_now = _coerce_now(now)
    leases_path = leases_file_path(real_home)

    def _op() -> bool:
        if not leases_path.is_file():
            return False
        doc = _load_or_init_leases_doc(leases_path)
        updated = False
        ts = _format_utc(current_now)
        for rec in doc.get("profiles", {}).values():
            for lease in rec.get("leases", []):
                if isinstance(lease, dict) and lease.get("owner_id") == owner_id:
                    lease["heartbeat_at"] = ts
                    updated = True
        if updated:
            _pc._atomic_write_json(leases_path, doc)
        return updated

    return bool(_with_file_lock(leases_path, _op))


def release(
    owner_id: str,
    *,
    real_home: Path | str | None = None,
    now: datetime | None = None,
) -> bool:
    """Purge stale leases and release the lease belonging to `owner_id` (no-op if absent)."""
    current_now = _coerce_now(now)
    cfg = load_pool_config(real_home=real_home)
    lease_ttl = float(cfg["lease_ttl_seconds"])
    leases_path = leases_file_path(real_home)
    current_host = socket.gethostname()

    def _op() -> bool:
        if not leases_path.is_file():
            return False
        doc = _load_or_init_leases_doc(leases_path)
        purged = _purge_stale_leases(
            doc,
            now=current_now,
            lease_ttl_seconds=lease_ttl,
            current_host=current_host,
        )
        removed = False
        for rec in doc.get("profiles", {}).values():
            leases = rec.get("leases", [])
            kept = [
                lease
                for lease in leases
                if not (
                    isinstance(lease, Mapping) and lease.get("owner_id") == owner_id
                )
            ]
            if len(kept) != len(leases):
                rec["leases"] = kept
                removed = True
        if purged or removed:
            _pc._atomic_write_json(leases_path, doc)
        return removed

    return bool(_with_file_lock(leases_path, _op))


def mark_exhausted(
    profile: str,
    until: datetime | str | None = None,
    *,
    reason: str | None = None,
    quota: Mapping[str, Any] | None = None,
    real_home: Path | str | None = None,
    now: datetime | None = None,
    quota_pool: str | None = None,
) -> None:
    """Record exhaustion timestamp (and optional reason/quota) without touching leases."""
    validate_profile_name(profile)
    if quota_pool is not None and quota_pool not in ALLOWED_AGY_QUOTA_POOLS:
        raise AgyPoolError(
            f"Invalid quota_pool '{quota_pool}'; expected one of {sorted(ALLOWED_AGY_QUOTA_POOLS)}"
        )
    current_now = _coerce_now(now)
    cfg = load_pool_config(real_home=real_home)
    recheck_sec = float(cfg["exhausted_recheck_seconds"])

    if until is None:
        until_iso = _format_utc(current_now + timedelta(seconds=recheck_sec))
    elif isinstance(until, datetime):
        until_iso = _format_utc(until)
    else:
        until_iso = _normalize_iso_or_raw(until)

    leases_path = leases_file_path(real_home)
    is_status_failure = isinstance(reason, str) and reason.startswith("status:")

    def _op() -> None:
        doc = _load_or_init_leases_doc(leases_path)
        rec = _ensure_profile_record(doc, profile)
        if quota_pool == "claude5h" and not is_status_failure:
            buckets = rec.setdefault("bucket_exhausted", {})
            buckets["claude5h"] = {
                "until": until_iso,
                "checked_at": _format_utc(current_now),
                "reason": reason if reason is not None else "quota:claude5h",
            }
            sanitized_q = (
                _sanitize_quota_payload(quota, fetched_at=current_now)
                if quota is not None
                else None
            )
            _invalidate_cached_claude5h(rec, sanitized_q)
        else:
            rec["exhausted_until"] = until_iso
            rec["exhausted_checked_at"] = _format_utc(current_now)
            if reason is not None:
                rec["exhausted_reason"] = reason
            if quota is not None:
                rec["quota"] = _sanitize_quota_payload(quota, fetched_at=current_now)
        _pc._atomic_write_json(leases_path, doc)

    _with_file_lock(leases_path, _op)


def clear_exhausted(
    profile: str | None = None,
    *,
    real_home: Path | str | None = None,
) -> list[str]:
    """Clear exhaustion timestamps and cached quota without modifying active leases."""
    cfg = load_pool_config(real_home=real_home)
    pool_names = {entry["profile"] for entry in cfg["pool"]}
    leases_path = leases_file_path(real_home)

    def _op() -> list[str]:
        if not leases_path.is_file():
            if profile is not None and profile not in pool_names:
                raise AgyPoolError(f"Profile '{profile}' is not in the pool")
            return []
        doc = _load_or_init_leases_doc(leases_path)
        profiles_map = doc.get("profiles", {})
        if profile is not None:
            if profile not in pool_names and profile not in profiles_map:
                raise AgyPoolError(f"Profile '{profile}' is not in the pool")
            targets = [profile] if profile in profiles_map else []
        else:
            targets = list(profiles_map.keys())
        cleared: list[str] = []
        for target in targets:
            rec = profiles_map[target]
            rec["exhausted_until"] = None
            rec["exhausted_checked_at"] = None
            rec["exhausted_reason"] = None
            rec["bucket_exhausted"] = {}
            rec["quota"] = None
            cleared.append(target)
        _pc._atomic_write_json(leases_path, doc)
        return cleared

    return list(_with_file_lock(leases_path, _op))


def _format_lease_owner_desc(lease: Mapping[str, Any]) -> str:
    owner_id = str(lease.get("owner_id") or "unknown")
    parts = [
        str(part)
        for part in (lease.get("epic"), lease.get("task"))
        if isinstance(part, str) and part
    ]
    slot = lease.get("slot")
    if slot is not None:
        parts.append(f"slot {slot}")
    detail = "/".join(parts)
    return f"{owner_id} ({detail})" if detail else owner_id


def add_profile(
    name: str,
    *,
    priority: int = 1,
    max_concurrent: int = DEFAULT_MAX_CONCURRENT,
    allow_concurrent_ag_run: bool | None = None,
    real_home: Path | str | None = None,
) -> dict[str, Any]:
    """Validate and add a profile to global agy_profiles.json under lock."""
    validate_profile_dir(name, real_home=real_home)
    _validate_positive_int(priority, "priority")
    _validate_non_negative_int(max_concurrent, "max_concurrent")
    if allow_concurrent_ag_run is not None:
        _validate_bool(allow_concurrent_ag_run, "allow_concurrent_ag_run")
    cfg_path = profiles_config_path(real_home)

    def _op() -> dict[str, Any]:
        raw = _read_json_object(cfg_path)
        cfg = _default_pool_config() if raw is None else validate_pool_config(raw)
        if any(entry["profile"] == name for entry in cfg["pool"]):
            raise AgyPoolError(f"Profile '{name}' is already in the pool")
        entry: dict[str, Any] = {
            "profile": name,
            "priority": priority,
            "max_concurrent": max_concurrent,
        }
        if allow_concurrent_ag_run is not None:
            entry["allow_concurrent_ag_run"] = allow_concurrent_ag_run
        cfg["pool"].append(entry)
        validated = validate_pool_config(cfg)
        _pc._atomic_write_json(cfg_path, validated)
        return validated

    return dict(_with_file_lock(cfg_path, _op))


def update_profile(
    name: str | None = None,
    *,
    priority: int | None = None,
    max_concurrent: int | None = None,
    allow_concurrent_ag_run: bool | None = None,
    real_home: Path | str | None = None,
) -> dict[str, Any]:
    """Update pool-wide or per-profile settings in agy_profiles.json without disturbing live leases."""
    if name is not None:
        validate_profile_name(name)
    if priority is not None:
        _validate_positive_int(priority, "priority")
    if max_concurrent is not None:
        _validate_non_negative_int(max_concurrent, "max_concurrent")
    if allow_concurrent_ag_run is not None:
        _validate_bool(allow_concurrent_ag_run, "allow_concurrent_ag_run")
    cfg_path = profiles_config_path(real_home)

    def _op() -> dict[str, Any]:
        raw = _read_json_object(cfg_path)
        cfg = _default_pool_config() if raw is None else validate_pool_config(raw)
        if name is None:
            if priority is not None or max_concurrent is not None:
                raise AgyPoolError(
                    "Profile name is required when updating --priority or --max-concurrent"
                )
            if allow_concurrent_ag_run is None:
                raise AgyPoolError(
                    "Specify --allow-concurrent-ag-run or --exclusive when updating pool defaults"
                )
            cfg["allow_concurrent_ag_run"] = allow_concurrent_ag_run
        else:
            target = next(
                (entry for entry in cfg["pool"] if entry["profile"] == name), None
            )
            if target is None:
                raise AgyPoolError(f"Profile '{name}' is not in the pool")
            if priority is not None:
                target["priority"] = priority
            if max_concurrent is not None:
                target["max_concurrent"] = max_concurrent
            if allow_concurrent_ag_run is not None:
                target["allow_concurrent_ag_run"] = allow_concurrent_ag_run
        validated = validate_pool_config(cfg)
        _pc._atomic_write_json(cfg_path, validated)
        return validated

    return dict(_with_file_lock(cfg_path, _op))


def remove_profile(
    name: str,
    *,
    real_home: Path | str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Remove a profile from agy_profiles.json; refuses while any live lease exists."""
    validate_profile_name(name)
    current_now = _coerce_now(now)
    cfg_path = profiles_config_path(real_home)
    leases_path = leases_file_path(real_home)
    current_host = socket.gethostname()

    def _op_cfg() -> dict[str, Any]:
        raw = _read_json_object(cfg_path)
        cfg = _default_pool_config() if raw is None else validate_pool_config(raw)
        if not any(entry["profile"] == name for entry in cfg["pool"]):
            raise AgyPoolError(f"Profile '{name}' is not in the pool")
        lease_ttl = float(cfg["lease_ttl_seconds"])

        def _check_leases() -> None:
            if not leases_path.is_file():
                return
            doc = _load_or_init_leases_doc(leases_path)
            purged = _purge_stale_leases(
                doc,
                now=current_now,
                lease_ttl_seconds=lease_ttl,
                current_host=current_host,
            )
            if purged:
                _pc._atomic_write_json(leases_path, doc)
            live_leases = doc.get("profiles", {}).get(name, {}).get("leases", [])
            if live_leases:
                owners = ", ".join(
                    _format_lease_owner_desc(lease) for lease in live_leases
                )
                raise AgyPoolError(
                    f"Cannot remove profile '{name}': held by live lease(s) [{owners}]"
                )

        _with_file_lock(leases_path, _check_leases)
        cfg["pool"] = [entry for entry in cfg["pool"] if entry["profile"] != name]
        validated = validate_pool_config(cfg)
        _pc._atomic_write_json(cfg_path, validated)
        return validated

    return dict(_with_file_lock(cfg_path, _op_cfg))


def release_profile_leases(
    name: str,
    *,
    force: bool = False,
    real_home: Path | str | None = None,
    now: datetime | None = None,
) -> int:
    """Release leases for `name`, refusing live leases unless `force` is True."""
    validate_profile_name(name)
    current_now = _coerce_now(now)
    cfg = load_pool_config(real_home=real_home)
    lease_ttl = float(cfg["lease_ttl_seconds"])
    leases_path = leases_file_path(real_home)
    current_host = socket.gethostname()
    in_pool = any(entry["profile"] == name for entry in cfg["pool"])

    def _op() -> int:
        if not leases_path.is_file():
            if not in_pool:
                raise AgyPoolError(f"Profile '{name}' is not in the pool")
            return 0
        doc = _load_or_init_leases_doc(leases_path)
        purged = _purge_stale_leases(
            doc,
            now=current_now,
            lease_ttl_seconds=lease_ttl,
            current_host=current_host,
        )
        profiles_map = doc.get("profiles", {})
        if not in_pool and name not in profiles_map:
            if purged:
                _pc._atomic_write_json(leases_path, doc)
            raise AgyPoolError(f"Profile '{name}' is not in the pool")
        rec = profiles_map.get(name)
        live_leases = rec.get("leases", []) if isinstance(rec, dict) else []
        if not live_leases:
            if purged:
                _pc._atomic_write_json(leases_path, doc)
            return 0
        if not force:
            owners = ", ".join(_format_lease_owner_desc(lease) for lease in live_leases)
            raise AgyPoolError(
                f"Cannot release profile '{name}' without --force: held by {owners}"
            )
        count = len(live_leases)
        if isinstance(rec, dict):
            rec["leases"] = []
        _pc._atomic_write_json(leases_path, doc)
        return count

    return int(_with_file_lock(leases_path, _op))


def discover_agy_profiles(
    *,
    loader: Callable[[str, Path], ModuleType] | None = None,
) -> list[str]:
    """Return Antigravity profiles found by check-quota's discovery helper."""
    load_mod = loader if loader is not None else _load_module_by_path
    quota_path = _SCRIPTS_DIR / "agy_quota.py"
    try:
        mod = load_mod("agy_quota", quota_path)
    except (SyntaxError, TypeError) as exc:
        detail = str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__
        raise AgyPoolError(
            f"Cannot load {quota_path.name} (Python 3.10+ required): {exc.__class__.__name__}: {detail}"
        ) from exc
    except (ImportError, OSError, RuntimeError) as exc:
        detail = str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__
        raise AgyPoolError(f"Cannot load {quota_path.name}: {detail}") from exc
    return [str(name) for name in mod.get_all_profiles()]


def _resolve_non_pool_candidate(
    profile: str,
    pool_names: Sequence[str],
    discoverer: Callable[[], Sequence[str]] | None = None,
) -> None:
    find = discoverer if discoverer is not None else discover_agy_profiles
    discovered = [str(item) for item in find()]
    if profile not in discovered:
        candidates = sorted(set(discovered) - set(pool_names))
        pool_desc = ", ".join(pool_names) if pool_names else "empty"
        disc_desc = ", ".join(candidates) if candidates else "none"
        raise AgyPoolError(
            f"Profile '{profile}' is neither in the pool ({pool_desc}) "
            f"nor in discovered profiles ({disc_desc})"
        )


def _extract_window_fraction(payload: Mapping[str, Any], key: str) -> float | None:
    _, frac, _ = _safe_window_info(payload, key)
    return frac


def _payload_status_ok(payload: Mapping[str, Any]) -> bool:
    raw_status = payload.get("status")
    if isinstance(raw_status, str) and raw_status:
        return raw_status == "ACTIVE"
    if "success" in payload:
        return bool(payload.get("success"))
    return True


def probe_outside_pool(
    profile: str,
    *,
    fetcher: Callable[[str], Mapping[str, Any]] | None = None,
    discoverer: Callable[[], Sequence[str]] | None = None,
    resident_probe: Callable[[str], bool] | None = None,
    thresholds: Mapping[str, float] | Callable[[], Mapping[str, float]] | None = None,
    host_profile: str | None = None,
    real_home: Path | str | None = None,
) -> dict[str, Any]:
    """Probe one discoverable non-pool profile without modifying pool or lease files."""
    validate_profile_name(profile)
    cfg = load_pool_config(real_home=real_home)
    pool_names = [str(entry["profile"]) for entry in cfg["pool"]]
    _resolve_non_pool_candidate(profile, pool_names, discoverer)

    active_fetcher = fetcher if fetcher is not None else default_fetcher
    raw_payload = active_fetcher(profile)
    payload: Mapping[str, Any] = raw_payload if isinstance(raw_payload, Mapping) else {}

    active_probe = (
        resident_probe if resident_probe is not None else default_resident_probe
    )
    resident = bool(active_probe(profile))
    resolved_host = host_profile if host_profile is not None else detect_host_profile()
    is_host = resolved_host is not None and profile == resolved_host

    resolved_thresholds = thresholds() if callable(thresholds) else thresholds
    active_thresholds = dict(
        resolved_thresholds
        if resolved_thresholds is not None
        else DEFAULT_QUOTA_THRESHOLDS
    )
    has_windows = any(
        isinstance(payload.get(key), Mapping) for key in _QUOTA_WINDOW_KEYS
    )
    quota_unknown = (
        not payload
        or (payload.get("success") is False and not has_windows)
        or ("error" in payload and not has_windows)
    )
    status_ok = _payload_status_ok(payload)
    verdict = evaluate_agy_quota(payload, "gemini5h", active_thresholds)
    allow_top_shared = bool(cfg.get("allow_concurrent_ag_run", False))
    blocked_by_resident = resident and not is_host and not allow_top_shared
    usable = (
        (not quota_unknown)
        and status_ok
        and verdict.sufficient
        and (not blocked_by_resident)
    )
    raw_status = payload.get("status")
    status_text = (
        str(raw_status)
        if isinstance(raw_status, str) and raw_status
        else ("unknown" if quota_unknown else "ACTIVE")
    )
    return {
        "profile": profile,
        "in_pool": False,
        "status": status_text,
        "status_ok": status_ok,
        "quota_unknown": quota_unknown,
        "verdict": verdict,
        "thresholds": active_thresholds,
        "windows": {
            "5h": _extract_window_fraction(payload, "gemini5h"),
            "7d": _extract_window_fraction(payload, "geminiWeekly"),
        },
        "resident_process": resident,
        "is_host": is_host,
        "usable": usable,
    }


def probe_profiles(
    profile: str | None = None,
    *,
    fetcher: Callable[[str], Mapping[str, Any]] | None = None,
    discoverer: Callable[[], Sequence[str]] | None = None,
    real_home: Path | str | None = None,
    now: datetime | None = None,
) -> dict[str, dict[str, Any]]:
    """Call `fetcher` for `profile` (pool or discoverable) or all pool profiles."""
    current_now = _coerce_now(now)
    cfg = load_pool_config(real_home=real_home)
    pool_names = [str(entry["profile"]) for entry in cfg["pool"]]
    in_pool = True
    if profile is not None:
        validate_profile_name(profile)
        if profile not in pool_names:
            _resolve_non_pool_candidate(profile, pool_names, discoverer)
            in_pool = False
        targets = [profile]
    else:
        targets = pool_names

    active_fetcher = fetcher if fetcher is not None else default_fetcher
    probed: dict[str, dict[str, Any]] = {}
    for name in targets:
        payload = active_fetcher(name)
        sanitized = _sanitize_quota_payload(payload, fetched_at=current_now)
        probed[name] = sanitized or {}

    if targets and in_pool:
        leases_path = leases_file_path(real_home)

        def _store() -> None:
            doc = _load_or_init_leases_doc(leases_path)
            for name, sanitized in probed.items():
                rec = _ensure_profile_record(doc, name)
                if sanitized:
                    rec["quota"] = sanitized
            _pc._atomic_write_json(leases_path, doc)

        _with_file_lock(leases_path, _store)
    return probed


def sync_cached_quota(
    profile: str,
    payload: Mapping[str, Any] | None,
    *,
    thresholds: Mapping[str, float] | None = None,
    real_home: Path | str | None = None,
    now: datetime | None = None,
) -> bool:
    """Sync a refreshed Check Quota payload into agy_profile_leases.json for a pool profile."""
    if not isinstance(profile, str):
        return False
    clean_name = profile.strip()
    if (
        not clean_name
        or clean_name in ("claude", "codex", "kiro", "anthropic", "openai")
        or not PROFILE_NAME_RE.fullmatch(clean_name)
    ):
        return False
    if not isinstance(payload, Mapping):
        return False

    try:
        cfg = load_pool_config(real_home=real_home)
    except Exception:
        return False
    pool_names = {str(entry.get("profile") or "") for entry in cfg.get("pool", [])}
    if clean_name not in pool_names:
        return False

    current_now = _coerce_now(now)
    sanitized = _sanitize_quota_payload(payload, fetched_at=current_now)
    if not sanitized:
        return False

    active_thresholds = dict(
        thresholds if thresholds is not None else DEFAULT_QUOTA_THRESHOLDS
    )
    leases_path = leases_file_path(real_home)

    def _store() -> None:
        doc = _load_or_init_leases_doc(leases_path)
        rec = _ensure_profile_record(doc, clean_name)
        rec["quota"] = sanitized

        ex_until = rec.get("exhausted_until")
        ex_reason = str(rec.get("exhausted_reason") or "").strip()
        if (ex_until or ex_reason) and sanitized.get("status") == "ACTIVE":
            recovered = False
            if ex_reason == "argonWeekly":
                has_argon = isinstance(sanitized.get("argonWeekly"), Mapping)
                if has_argon:
                    recovered = (
                        evaluate_agy_quota(
                            sanitized, "argonWeekly", active_thresholds
                        ).sufficient
                        and evaluate_agy_quota(
                            sanitized, "gemini5h", active_thresholds
                        ).sufficient
                    )
            else:
                has_5h = isinstance(sanitized.get("gemini5h"), Mapping)
                has_7d = isinstance(sanitized.get("geminiWeekly"), Mapping)
                if (ex_reason == "weekly" and not has_7d) or (
                    ex_reason == "5h" and not has_5h
                ):
                    recovered = False
                elif has_5h or has_7d:
                    recovered = evaluate_agy_quota(
                        sanitized, "gemini5h", active_thresholds
                    ).sufficient
            if recovered:
                rec["exhausted_until"] = None
                rec["exhausted_checked_at"] = None
                rec["exhausted_reason"] = None

        buckets = rec.get("bucket_exhausted")
        if (
            isinstance(buckets, dict)
            and "claude5h" in buckets
            and sanitized.get("status") == "ACTIVE"
            and isinstance(sanitized.get("claude5h"), Mapping)
            and evaluate_agy_quota(sanitized, "claude5h", active_thresholds).sufficient
        ):
            buckets.pop("claude5h", None)

        _pc._atomic_write_json(leases_path, doc)

    _with_file_lock(leases_path, _store)
    return True


def pool_status(
    real_home: Path | str | None = None,
    *,
    now: datetime | None = None,
    host_profile: str | None = None,
) -> dict[str, Any]:
    """Return overall pool state, per-profile lease/exhaustion info, and earliest reset."""
    current_now = _coerce_now(now)
    cfg = load_pool_config(real_home=real_home)
    pool: list[dict[str, Any]] = list(cfg["pool"])
    if not pool:
        return {"state": "empty", "profiles": [], "earliest_reset": None}

    leases_path = leases_file_path(real_home)
    lease_ttl = float(cfg["lease_ttl_seconds"])
    current_host = socket.gethostname()
    resolved_host = host_profile if host_profile is not None else detect_host_profile()

    def _read_and_purge() -> dict[str, Any]:
        if not leases_path.is_file():
            return {"schema_version": POOL_SCHEMA_VERSION, "profiles": {}}
        doc = _load_or_init_leases_doc(leases_path)
        purged = _purge_stale_leases(
            doc,
            now=current_now,
            lease_ttl_seconds=lease_ttl,
            current_host=current_host,
        )
        if purged:
            _pc._atomic_write_json(leases_path, doc)
        return doc

    leases_doc = _with_file_lock(leases_path, _read_and_purge)
    profiles_map = leases_doc.get("profiles", {})

    entries: list[dict[str, Any]] = []
    future_resets: list[datetime] = []
    any_enabled = False
    all_exhausted = True
    any_non_exhausted_has_capacity = False

    for item in pool:
        p_name = str(item["profile"])
        max_conc = int(item["max_concurrent"])
        allow_shared = _entry_allows_concurrent_ag_run(item, cfg)
        rec = profiles_map.get(p_name, _empty_profile_record())
        raw_leases = [l for l in rec.get("leases", []) if isinstance(l, Mapping)]
        leased_by = [
            {
                "epic": str(lease.get("epic") or ""),
                "task": str(lease.get("task") or ""),
                "slot": lease.get("slot"),
                "role": str(lease.get("role") or ""),
                "repo": str(lease.get("repo") or ""),
            }
            for lease in raw_leases
        ]

        ex_until_raw = rec.get("exhausted_until")
        ex_until_dt = _parse_utc(ex_until_raw)
        is_exhausted = ex_until_dt is not None and ex_until_dt > current_now
        if max_conc > 0:
            any_enabled = True
            if is_exhausted and ex_until_dt is not None:
                future_resets.append(ex_until_dt)
            else:
                all_exhausted = False
                is_host = resolved_host is not None and p_name == resolved_host
                if _has_capacity(
                    raw_leases,
                    is_host_profile=is_host,
                    max_concurrent=max_conc,
                    allow_concurrent_ag_run=allow_shared,
                ):
                    any_non_exhausted_has_capacity = True

        status_entry: dict[str, Any] = {
            "profile": p_name,
            "priority": int(item["priority"]),
            "max_concurrent": max_conc,
            "leased_by": leased_by,
            "exhausted_until": ex_until_raw,
            "exhausted_reason": rec.get("exhausted_reason"),
            "quota": rec.get("quota"),
        }
        if allow_shared:
            status_entry["allow_concurrent_ag_run"] = True
        entries.append(status_entry)

    if not any_enabled:
        state = "disabled"
    elif all_exhausted:
        state = "exhausted"
    elif not any_non_exhausted_has_capacity:
        state = "busy"
    else:
        state = "ok"

    earliest_reset = _format_utc(min(future_resets)) if future_resets else None
    return {
        "state": state,
        "profiles": entries,
        "earliest_reset": earliest_reset,
    }


def _human_exhausted_reason(reason: Any) -> str:
    if reason == "5h":
        return "5-hour limit reached"
    if reason == "weekly":
        return "weekly limit reached"
    if reason == "5h+weekly":
        return "5-hour and weekly limits reached"
    if isinstance(reason, str) and reason.startswith("status:"):
        status_val = reason.split(":", 1)[1]
        return f"account status {status_val}"
    return "quota limit reached"


def exhaustion_report(
    status: Mapping[str, Any],
    *,
    catalogue: Mapping[str, Any],
    programmer_binding: PersonaBinding,
    which: Callable[[str], str | None] = shutil.which,
    fetcher: Callable[[str], Mapping[str, Any]] | None = None,
    wait_seconds: float = 0,
) -> list[str]:
    """Format actionable exhaustion or busy-pool recovery lines for Role 1.0."""
    _ = fetcher
    state = str(status.get("state") or "")
    profiles = list(status.get("profiles") or [])

    if state == "busy":
        wait_val = status.get("wait_seconds", wait_seconds)
        wait_display = (
            int(wait_val)
            if isinstance(wait_val, (int, float)) and float(wait_val).is_integer()
            else wait_val
        )
        lines = [
            f"Stopped: every agy profile stayed in use for {wait_display} seconds."
        ]
        for entry in profiles:
            p_name = str(entry.get("profile") or "")
            for holder in entry.get("leased_by") or []:
                epic = str(holder.get("epic") or "unknown")
                task = str(holder.get("task") or "unknown")
                slot = holder.get("slot")
                slot_str = str(slot) if slot is not None else "?"
                lines.append(f"- {p_name} is held by {epic}/{task}/slot {slot_str}")
        return lines

    lines = ["Stopped: all agy profiles are out of quota."]
    for entry in profiles:
        p_name = str(entry.get("profile") or "")
        reason_text = _human_exhausted_reason(entry.get("exhausted_reason"))
        reset_text = _normalize_iso_or_raw(entry.get("exhausted_until"))
        lines.append(f"- {p_name}: {reason_text} (resets {reset_text})")

    earliest_raw = status.get("earliest_reset")
    earliest_text = _normalize_iso_or_raw(earliest_raw) if earliest_raw else "unknown"
    lines.append(f"Earliest reset: {earliest_text}.")
    lines.append("Options:")
    lines.append(
        "- wait for the reset or top up the quota of a profile, "
        'then run "/d3nexus:dev-config profiles clear" and resume'
    )

    for cli in _NON_AGY_SWITCH_ORDER:
        match: tuple[str, Mapping[str, Any]] | None = None
        for alias, meta in catalogue.items():
            if isinstance(meta, Mapping) and meta.get("cli") == cli:
                match = (str(alias), meta)
                break
        if match is None:
            continue
        alias_name, meta = match
        efforts = [str(e) for e in meta.get("efforts", []) if isinstance(e, str)]
        if programmer_binding.effort in efforts:
            chosen_effort = programmer_binding.effort
        elif efforts:
            chosen_effort = efforts[-1]
        else:
            chosen_effort = programmer_binding.effort

        if cli == "kiro":
            cli_present = (which("kiro-cli") or which("kiro")) is not None
        else:
            cli_present = which(cli) is not None
        suffix = "" if cli_present else f' ("{cli}" CLI not on PATH)'
        lines.append(
            f"- switch the programmer: /d3nexus:dev-config set programmer {alias_name} {chosen_effort}{suffix}"
        )
    return lines
