#!/usr/bin/env python3
"""Chosen-profile model discovery across agy, claude, codex, and persona binding persistence."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import contextlib
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
from types import ModuleType
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
_SCAN_LOCK = threading.Lock()
_RESERVED_NON_PROFILES: frozenset[str] = frozenset(
    {
        "Library",
        "System",
        "Shared",
        "AllProjects",
        "Projects",
        "fvm",
        "claude",
        "codex",
        "kiro",
        "anthropic",
        "openai",
        ".gemini",
        ".antigravity",
        ".antigravity-ide",
        "bin",
        "etc",
        "var",
        "tmp",
        "opt",
        ".Trash",
    }
)
_ROGUE_RUNTIME_DIRS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (".gemini", ("antigravity", "antigravity-cli", "antigravity-ide")),
    (".antigravity", ("antigravity", "antigravity-cli", "antigravity-ide")),
)

_CLAUDE_DISPLAY_RE: re.Pattern[str] = re.compile(
    r"^Claude\s+(Opus|Sonnet|Haiku|Fable)\s+(\d+(?:\.\d+)?)$",
    re.IGNORECASE,
)
_CLAUDE_FAMILY_ALIASES: frozenset[str] = frozenset({"opus", "sonnet", "haiku", "fable"})
_EFFORT_ORDER: tuple[str, ...] = ("low", "medium", "high", "xhigh", "max")
_CLAUDE_VERSIONED_ID_RE: re.Pattern[str] = re.compile(
    r"^claude-(opus|sonnet|haiku|fable|mythos)-(\d+)(?:-(\d{1,2}))?(?!\d)"
)
_AGY_VARIANT_RE: re.Pattern[str] = re.compile(
    r"^(.+)-(low|medium|high|xhigh)$",
    re.IGNORECASE,
)


def _load_module_by_path(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(str(existing.__file__)).resolve() == path.resolve():
                return existing
        except OSError:
            pass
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


_pc: Any = _load_module_by_path("persona_config", _SCRIPTS_DIR / "persona_config.py")
_pool: Any = _load_module_by_path(
    "agy_profile_pool", _SCRIPTS_DIR / "agy_profile_pool.py"
)


def normalize_claude_model_name(raw_name: str) -> str:
    """Normalize 'Claude <Family> <X.Y>' display strings dynamically to 'claude-<family>-<x>-<y>'."""
    text = str(raw_name or "").strip()
    if not text:
        return ""
    match = _CLAUDE_DISPLAY_RE.fullmatch(text)
    if match:
        family = match.group(1).lower()
        version = match.group(2).replace(".", "-")
        return f"claude-{family}-{version}"
    if text.lower() in _CLAUDE_FAMILY_ALIASES:
        return text.lower()
    return text


def dashboard_prefs_path(real_home: Path | str | None = None) -> Path:
    """Return path to ~/.d3nexus/tasks_dashboard_prefs.json."""
    return _pc.get_real_home(real_home) / ".d3nexus" / "tasks_dashboard_prefs.json"


def load_dashboard_prefs(real_home: Path | str | None = None) -> dict[str, Any]:
    """Load Tasks Dashboard user preferences cleanly (returns empty dict on missing/corrupt)."""
    path = dashboard_prefs_path(real_home)
    if not path.is_file():
        return {}
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
        return dict(parsed) if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def save_dashboard_prefs(
    prefs: Mapping[str, Any], real_home: Path | str | None = None
) -> Path:
    """Atomically persist Tasks Dashboard preferences under ~/.d3nexus/."""
    path = dashboard_prefs_path(real_home)
    path.parent.mkdir(parents=True, exist_ok=True)
    _pc._atomic_write_json(path, dict(prefs))
    return path


def _quota_dashboard_html_path() -> Path | None:
    cand = (
        _SCRIPTS_DIR.parent
        / "skills"
        / "check-quota"
        / "resources"
        / "dashboard"
        / "quota_dashboard.html"
    )
    return cand if cand.is_file() else None


def read_cached_quota_profiles() -> dict[str, dict[str, Any]]:
    """Read PROFILES_DATA JSON from quota_dashboard.html without network calls or mutations."""
    html_path = _quota_dashboard_html_path()
    if html_path is None:
        return {}
    try:
        content = html_path.read_text(encoding="utf-8")
        marker = "const PROFILES_DATA ="
        end_marker = "\n};"
        idx1 = content.find(marker)
        if idx1 == -1:
            return {}
        idx2 = content.find(end_marker, idx1)
        if idx2 == -1:
            return {}
        raw_json = content[idx1 + len(marker) : idx2 + len(end_marker)].strip()
        if raw_json.endswith(";"):
            raw_json = raw_json[:-1].strip()
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict):
            return {
                str(k): dict(v)
                for k, v in parsed.items()
                if isinstance(k, str) and isinstance(v, dict)
            }
    except Exception:
        return {}
    return {}


def list_selectable_agy_profiles(
    real_home: Path | str | None = None,
) -> list[str]:
    """Return valid non-symlink, non-disabled Antigravity profile directories under REAL_HOME/antigravity_homes."""
    r_home = _pc.get_real_home(real_home)
    homes_dir = r_home / "antigravity_homes"
    if not homes_dir.is_dir():
        return []
    found: list[str] = []
    for entry in sorted(homes_dir.iterdir(), key=lambda p: p.name):
        if (
            entry.name.startswith(".")
            or entry.name.startswith("-")
            or entry.name in _RESERVED_NON_PROFILES
            or entry.is_symlink()
            or not entry.is_dir()
        ):
            continue
        if not _pool.PROFILE_NAME_RE.fullmatch(entry.name):
            continue
        if (entry / ".gemini" / "antigravity" / "tos_disabled.json").is_file():
            continue
        found.append(entry.name)
    return found


def choose_default_agy_profile(
    real_home: Path | str | None = None,
    *,
    cached_profiles: Mapping[str, Mapping[str, Any]] | None = None,
    available_profiles: Sequence[str] | None = None,
) -> str:
    """Pick the persisted agy scan profile, else richest active cached profile, else host/first."""
    profiles = (
        list(available_profiles)
        if available_profiles is not None
        else list_selectable_agy_profiles(real_home)
    )
    if not profiles:
        return ""
    profile_set = set(profiles)
    prefs = load_dashboard_prefs(real_home)
    saved = str(prefs.get("agy_model_scan_profile") or "").strip()
    if saved and saved in profile_set:
        return saved

    cache = (
        cached_profiles if cached_profiles is not None else read_cached_quota_profiles()
    )
    pool_names: set[str] = set()
    with contextlib.suppress(Exception):
        cfg = _pool.load_pool_config(real_home=real_home)
        pool_names = {str(e.get("profile") or "") for e in cfg.get("pool", [])}

    best_name = ""
    best_score = (-1, -1, -1)
    for name in profiles:
        entry = cache.get(name) if isinstance(cache, Mapping) else None
        if not isinstance(entry, Mapping):
            continue
        models = entry.get("availableModels")
        model_count = len(models) if isinstance(models, list) else 0
        is_active = 1 if str(entry.get("status") or "").upper() == "ACTIVE" else 0
        in_pool = 1 if name in pool_names else 0
        score = (is_active, in_pool, model_count)
        if score > best_score and model_count > 0:
            best_score = score
            best_name = name
    if best_name:
        return best_name

    host = _pool.detect_host_profile()
    if host and host in profile_set:
        return host
    return profiles[0]


def _validate_profile_scan_isolation(profile_dir: Path, profile: str) -> None:
    """Enforce profile isolation boundaries before running live CLI commands."""
    if profile in _RESERVED_NON_PROFILES:
        raise RuntimeError(f"'{profile}' is a reserved non-profile directory")
    tos_marker = profile_dir / ".gemini" / "antigravity" / "tos_disabled.json"
    if tos_marker.is_file():
        raise RuntimeError(
            f"Profile '{profile}' is disabled (ToS appeal required); skipping live scan"
        )
    if profile == "danhdue":
        return

    for parent_rel, runtime_names in _ROGUE_RUNTIME_DIRS:
        parent_dir = profile_dir / parent_rel
        for name in runtime_names:
            cand = parent_dir / name
            if cand.is_symlink():
                raise RuntimeError(
                    f"Profile '{profile}' fails runtime symlink isolation: {cand}"
                )
            if cand.is_dir():
                with contextlib.suppress(OSError):
                    for sub in cand.iterdir():
                        if sub.is_symlink():
                            target = os.readlink(sub)
                            if (
                                "/.gemini/antigravity" in target
                                or "/.antigravity/antigravity" in target
                            ):
                                raise RuntimeError(
                                    f"Profile '{profile}' fails nested runtime symlink isolation: {sub}"
                                )

    plist_path = profile_dir / "Library" / "Preferences" / "com.apple.security.plist"
    if plist_path.is_file():
        with contextlib.suppress(OSError):
            cnt = plist_path.read_text(encoding="utf-8", errors="ignore")
            if (
                "/Library/Keychains/login.keychain" in cnt
                and "~/Library/Keychains" not in cnt
            ) or ("DefaultKeychain" in cnt and "login.keychain" in cnt):
                raise RuntimeError(
                    f"Profile '{profile}' fails Keychain search-list isolation (host login.keychain leak)"
                )


def _default_agy_scanner(
    profile: str,
    *,
    real_home: Path | str | None = None,
    update_cache: bool = True,
) -> list[str]:
    """Run live `agy models` for the single selected profile with strict Keychain/profile isolation."""
    profile_dir = _pool.validate_profile_dir(profile, real_home=real_home)
    _validate_profile_scan_isolation(profile_dir, profile)

    quota_path = _SCRIPTS_DIR / "agy_quota.py"
    if not quota_path.is_file():
        raise RuntimeError("scripts/agy_quota.py not found")
    quota_mod: Any = _load_module_by_path("agy_quota", quota_path)

    r_home = _pc.get_real_home(real_home)
    with _SCAN_LOCK:
        old_real_home = getattr(quota_mod, "REAL_HOME", None)
        try:
            quota_mod.REAL_HOME = str(r_home)
            quota_mod.wait_for_launch_lock()
            if not quota_mod.check_profile_auth_token(profile):
                raise RuntimeError(
                    f"Profile '{profile}' is not authenticated for live agy models scan"
                )
            quota_mod.wait_for_launch_lock()
            env = quota_mod.build_profile_cli_env(profile)
            with tempfile.TemporaryDirectory(
                prefix=f"agy_models_{profile}_"
            ) as tmp_cwd:
                stdout = quota_mod._query_agy_models_stdout(env, tmp_cwd)
            if stdout is None:
                raise RuntimeError(
                    f"Live 'agy models' scan failed for profile '{profile}'"
                )
            parsed_ids = quota_mod.parse_agy_models_output(stdout)
            parsed_catalog = quota_mod.parse_agy_models_catalog(stdout)
            if update_cache and parsed_ids and str(old_real_home or "") == str(r_home):
                existing = quota_mod._peek_cached_profile(profile)
                if isinstance(existing, dict) and existing:
                    updated = dict(existing)
                    updated["availableModels"] = list(parsed_ids)
                    updated["modelCatalog"] = list(parsed_catalog)
                    updated["modelsFetchedAt"] = datetime.now(timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    )
                    quota_mod.update_cached_profile(profile, updated)
            return [str(m) for m in parsed_ids if str(m).strip()]
        finally:
            if old_real_home is not None:
                quota_mod.REAL_HOME = old_real_home


def _default_claude_scanner(real_home: Path | str | None = None) -> list[str]:
    """Read Claude models from host ~/.claude.json & .credentials.json without touching OS Keychain."""
    r_home = _pc.get_real_home(real_home)
    quota_path = _SCRIPTS_DIR / "agy_quota.py"
    if not quota_path.is_file():
        return []
    quota_mod = _load_module_by_path("agy_quota", quota_path)

    file_hints: dict[str, str] = {}
    cred_file = r_home / ".claude" / ".credentials.json"
    if cred_file.is_file():
        with contextlib.suppress(Exception):
            c_json = json.loads(cred_file.read_text(encoding="utf-8"))
            if isinstance(c_json, Mapping):
                file_hints = quota_mod._extract_non_secret_claude_oauth_fields(
                    c_json.get("claudeAiOauth"), "credentials_file"
                )

    oauth_acc: dict[str, Any] = {}
    util_data: dict[str, Any] = {}
    claude_json_path = r_home / ".claude.json"
    if claude_json_path.is_file():
        with contextlib.suppress(Exception):
            c_data = json.loads(claude_json_path.read_text(encoding="utf-8"))
            if isinstance(c_data, Mapping):
                if isinstance(c_data.get("oauthAccount"), Mapping):
                    oauth_acc = dict(c_data["oauthAccount"])
                cuu = c_data.get("cachedUsageUtilization")
                if isinstance(cuu, Mapping) and isinstance(
                    cuu.get("utilization"), Mapping
                ):
                    util_data = dict(cuu["utilization"])

    if not file_hints and not oauth_acc and not util_data:
        return []
    norm = quota_mod.normalize_claude_account(
        file_hints, oauth_acc, util_data, is_live=False
    )
    models = norm.get("availableModels") if isinstance(norm, Mapping) else None
    if isinstance(models, list):
        return [str(m) for m in models if str(m).strip()]
    return []


def _default_codex_scanner(real_home: Path | str | None = None) -> list[str]:
    """Read Codex models from host ~/.codex caches/auth without touching OS Keychain."""
    r_home = _pc.get_real_home(real_home)
    cached_items = _read_codex_models_cache(r_home)
    found = [str(item["id"]) for item in cached_items if item.get("id")]
    quota_path = _SCRIPTS_DIR / "agy_quota.py"
    if quota_path.is_file():
        auth_json_path = r_home / ".codex" / "auth.json"
        if auth_json_path.is_file():
            with contextlib.suppress(Exception):
                quota_mod = _load_module_by_path("agy_quota", quota_path)
                auth_data = json.loads(auth_json_path.read_text(encoding="utf-8"))
                if isinstance(auth_data, dict):
                    norm = quota_mod.normalize_codex_account({}, auth_data)
                    for m in norm.get("availableModels") or []:
                        mid = str(m).strip()
                        if mid and mid not in found:
                            found.append(mid)
    return found


def _sort_efforts(efforts: Sequence[str]) -> list[str]:
    order_map = {name: idx for idx, name in enumerate(_EFFORT_ORDER)}
    unique = list(dict.fromkeys(str(e).strip() for e in efforts if str(e).strip()))
    return sorted(unique, key=lambda e: (order_map.get(e, 999), e))


def _derive_quota_pool(cli: str, model_id: str) -> str:
    if cli != "agy":
        return "provider"
    low = model_id.lower()
    if "argon" in low or ("orchestrator" in low and "g1-pro" in low):
        return "argonWeekly"
    return "gemini5h"


def _group_agy_scanned_models(
    raw_ids: Sequence[str],
    catalogue_models: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Group `<base>-<effort>` variants into `{effort}` templates when >= 2 variants or template exists."""
    template_bases = {
        str(entry.get("id") or "")[: -len("-{effort}")]
        for entry in catalogue_models.values()
        if str(entry.get("cli") or "") == "agy"
        and str(entry.get("id") or "").endswith("-{effort}")
    }

    buckets: dict[str, list[tuple[str, str]]] = {}
    passthrough: list[str] = []
    for raw in raw_ids:
        mid = str(raw).strip()
        if not mid:
            continue
        match = _AGY_VARIANT_RE.fullmatch(mid)
        if match:
            base = match.group(1)
            eff = match.group(2).lower()
            buckets.setdefault(base, []).append((eff, mid))
        else:
            passthrough.append(mid)

    items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for base, variants in buckets.items():
        if len(variants) >= 2 or base in template_bases:
            template_id = f"{base}-{{effort}}"
            if template_id not in seen_ids:
                seen_ids.add(template_id)
                effs = _sort_efforts([eff for eff, _ in variants])
                items.append(
                    {
                        "id": template_id,
                        "label": base,
                        "efforts": effs,
                        "quota_pool": _derive_quota_pool("agy", template_id),
                    }
                )
        else:
            for _eff, literal_id in variants:
                if literal_id not in seen_ids:
                    seen_ids.add(literal_id)
                    items.append(
                        {
                            "id": literal_id,
                            "label": literal_id,
                            "efforts": ["none"],
                            "quota_pool": _derive_quota_pool("agy", literal_id),
                        }
                    )

    for literal_id in passthrough:
        if literal_id not in seen_ids:
            seen_ids.add(literal_id)
            items.append(
                {
                    "id": literal_id,
                    "label": literal_id,
                    "efforts": ["none"],
                    "quota_pool": _derive_quota_pool("agy", literal_id),
                }
            )
    return items


def _read_codex_models_cache(
    real_home: Path | str | None = None,
) -> list[dict[str, Any]]:
    r_home = _pc.get_real_home(real_home)
    cache_path = r_home / ".codex" / "models_cache.json"
    if not cache_path.is_file():
        return []
    try:
        parsed = json.loads(cache_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    raw_models = parsed.get("models") if isinstance(parsed, dict) else None
    if not isinstance(raw_models, list):
        return []

    out: list[dict[str, Any]] = []
    for entry in raw_models:
        if not isinstance(entry, Mapping):
            continue
        if str(entry.get("visibility") or "").strip().lower() == "hide":
            continue
        slug = str(entry.get("slug") or "").strip()
        if not slug:
            continue
        raw_levels = entry.get("supported_reasoning_levels")
        efforts: list[str] = []
        if isinstance(raw_levels, list):
            for lvl in raw_levels:
                if isinstance(lvl, Mapping):
                    eff = str(lvl.get("effort") or "").strip()
                    if eff and eff != "none" and eff not in efforts:
                        efforts.append(eff)
        if not efforts:
            efforts = ["low", "medium", "high"]
        out.append(
            {
                "id": slug,
                "label": str(entry.get("display_name") or slug),
                "efforts": efforts,
                "quota_pool": "provider",
            }
        )
    return out


def _read_claude_local_models(real_home: Path | str | None = None) -> list[str]:
    r_home = _pc.get_real_home(real_home)
    settings_path = r_home / ".claude" / "settings.json"
    found: list[str] = []
    if settings_path.is_file():
        with contextlib.suppress(Exception):
            data = json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(data, Mapping):
                active = str(data.get("model") or "").strip()
                if active:
                    found.append(normalize_claude_model_name(active))
    return found


def _default_claude_efforts(model_id: str) -> list[str]:
    """Levels `claude --effort` accepts for model_id; bare aliases (opus, sonnet) are current models."""
    match = _CLAUDE_VERSIONED_ID_RE.match(model_id.lower())
    if not match:
        return list(_EFFORT_ORDER)
    version = (int(match.group(2)), int(match.group(3) or 0))
    if version >= (4, 7):
        return list(_EFFORT_ORDER)
    if version == (4, 6):
        return ["low", "medium", "high", "max"]
    if match.group(1) == "opus" and version == (4, 5):
        return ["low", "medium", "high"]
    return ["none"]


def _merge_cli_entries(
    cli: str,
    scanned_items: Sequence[Mapping[str, Any]],
    catalogue_models: Mapping[str, Mapping[str, Any]],
    *,
    scan_source: str,
) -> list[dict[str, Any]]:
    merged_by_id: dict[str, dict[str, Any]] = {}

    for alias, cat_entry in catalogue_models.items():
        if str(cat_entry.get("cli") or "") != cli:
            continue
        model_id = str(cat_entry.get("id") or "").strip()
        if not model_id:
            continue
        efforts = [str(e) for e in (cat_entry.get("efforts") or []) if str(e).strip()]
        if cli == "claude":
            supported = _default_claude_efforts(model_id)
            if efforts and efforts != ["none"] and supported != ["none"]:
                efforts = _sort_efforts([*efforts, *supported])
        merged_by_id[model_id] = {
            "alias": alias,
            "cli": cli,
            "id": model_id,
            "label": alias,
            "efforts": efforts or ["none"],
            "quota_pool": _pc.derive_quota_pool(cat_entry, alias),
            "source": "catalogue",
            "in_catalogue": True,
        }

    for item in scanned_items:
        model_id = str(item.get("id") or "").strip()
        if not model_id:
            continue
        efforts = [str(e) for e in (item.get("efforts") or []) if str(e).strip()]
        if not efforts:
            efforts = ["none"]
        if model_id in merged_by_id:
            existing = merged_by_id[model_id]
            if existing["efforts"] != ["none"] and efforts != ["none"]:
                combined = list(dict.fromkeys([*existing["efforts"], *efforts]))
                existing["efforts"] = (
                    _sort_efforts(combined) if cli == "agy" else combined
                )
            existing["source"] = scan_source
        else:
            merged_by_id[model_id] = {
                "alias": _sanitize_alias_candidate(model_id),
                "cli": cli,
                "id": model_id,
                "label": str(item.get("label") or model_id),
                "efforts": efforts,
                "quota_pool": str(
                    item.get("quota_pool") or _derive_quota_pool(cli, model_id)
                ),
                "source": scan_source,
                "in_catalogue": False,
            }

    return sorted(
        merged_by_id.values(),
        key=lambda e: (0 if e["in_catalogue"] else 1, e["label"].lower(), e["id"]),
    )


def _sanitize_alias_candidate(model_id: str) -> str:
    cleaned = model_id.replace("-{effort}", "").replace("{effort}", "")
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", cleaned).strip("-._")
    return cleaned or "custom-model"


def discover_available_models(
    project_root: Path,
    *,
    agy_profile: str | None = None,
    live_scan: bool = False,
    real_home: Path | str | None = None,
    cached_profiles: Mapping[str, Mapping[str, Any]] | None = None,
    agy_scanner: Callable[[str], Sequence[str]] | None = None,
    claude_scanner: Callable[[], Sequence[str]] | None = None,
    codex_scanner: Callable[[], Sequence[str]] | None = None,
) -> dict[str, Any]:
    """Discover available models for a chosen agy profile, claude, codex, and kiro fallback."""
    cfg = _pc.load_persona_config(project_root, real_home=real_home)
    catalogue_models: Mapping[str, Mapping[str, Any]] = cfg.get("models", {})
    selectable_profiles = list_selectable_agy_profiles(real_home)
    cache = (
        dict(cached_profiles)
        if cached_profiles is not None
        else read_cached_quota_profiles()
    )

    chosen_profile = (agy_profile or "").strip()
    if live_scan:
        if not chosen_profile:
            chosen_profile = choose_default_agy_profile(
                real_home,
                cached_profiles=cache,
                available_profiles=selectable_profiles,
            )
        if not chosen_profile:
            raise ValueError("No valid Antigravity profile available to scan")
        _pool.validate_profile_dir(chosen_profile, real_home=real_home)
        prefs = load_dashboard_prefs(real_home)
        prefs["agy_model_scan_profile"] = chosen_profile
        save_dashboard_prefs(prefs, real_home)
    else:
        if chosen_profile:
            _pool.validate_profile_dir(chosen_profile, real_home=real_home)
        else:
            chosen_profile = choose_default_agy_profile(
                real_home,
                cached_profiles=cache,
                available_profiles=selectable_profiles,
            )

    cli_status: dict[str, dict[str, Any]] = {}

    # 1. Agy (strictly scoped to chosen_profile)
    agy_raw: list[str] = []
    agy_source = "cache"
    if chosen_profile and isinstance(cache.get(chosen_profile), Mapping):
        cached_list = cache[chosen_profile].get("availableModels")
        if isinstance(cached_list, list):
            agy_raw = [str(m) for m in cached_list if str(m).strip()]

    if live_scan and chosen_profile:
        try:
            live_agy = (
                list(agy_scanner(chosen_profile))
                if agy_scanner is not None
                else _default_agy_scanner(chosen_profile, real_home=real_home)
            )
            if live_agy:
                agy_raw = live_agy
                agy_source = "live"
                cli_status["agy"] = {"status": "ok", "profile": chosen_profile}
            else:
                cli_status["agy"] = {
                    "status": "fallback",
                    "profile": chosen_profile,
                    "warning": "No live models returned; using cached/catalogue fallback",
                }
        except Exception as exc:
            cli_status["agy"] = {
                "status": "fallback",
                "profile": chosen_profile,
                "warning": str(exc),
            }
    else:
        cli_status["agy"] = {
            "status": "ok" if agy_raw else "fallback",
            "profile": chosen_profile,
        }
        if not agy_raw:
            agy_source = "catalogue"

    agy_grouped = _group_agy_scanned_models(agy_raw, catalogue_models)

    # 2. Claude (Check Quota cache + local settings + optional live scan with dynamic regex)
    claude_raw: list[str] = []
    claude_source = "cache"
    cached_claude = cache.get("claude")
    if isinstance(cached_claude, Mapping) and isinstance(
        cached_claude.get("availableModels"), list
    ):
        claude_raw.extend(str(m) for m in cached_claude["availableModels"])
    claude_raw.extend(_read_claude_local_models(real_home))

    if live_scan:
        try:
            live_claude = (
                list(claude_scanner())
                if claude_scanner is not None
                else _default_claude_scanner(real_home)
            )
            if live_claude:
                claude_raw = [*live_claude, *claude_raw]
                claude_source = "live"
                cli_status["claude"] = {"status": "ok"}
            else:
                cli_status["claude"] = {
                    "status": "fallback",
                    "warning": "No live Claude models returned; using cached/catalogue fallback",
                }
        except Exception as exc:
            cli_status["claude"] = {"status": "fallback", "warning": str(exc)}
    else:
        cli_status["claude"] = {"status": "ok" if claude_raw else "fallback"}
        if not claude_raw:
            claude_source = "catalogue"

    claude_items: list[dict[str, Any]] = []
    seen_claude: set[str] = set()
    for raw_c in claude_raw:
        norm_id = normalize_claude_model_name(raw_c)
        if not norm_id or norm_id in seen_claude:
            continue
        seen_claude.add(norm_id)
        claude_items.append(
            {
                "id": norm_id,
                "label": norm_id,
                "efforts": _default_claude_efforts(norm_id),
                "quota_pool": "provider",
            }
        )

    # 3. Codex (~/.codex/models_cache.json + Check Quota cache + optional live scan)
    codex_items = _read_codex_models_cache(real_home)
    codex_source = "cache" if codex_items else "catalogue"
    seen_codex = {item["id"] for item in codex_items}
    cached_codex = cache.get("codex")
    if isinstance(cached_codex, Mapping) and isinstance(
        cached_codex.get("availableModels"), list
    ):
        for raw_x in cached_codex["availableModels"]:
            x_id = str(raw_x).strip()
            if x_id and x_id not in seen_codex:
                seen_codex.add(x_id)
                codex_items.append(
                    {
                        "id": x_id,
                        "label": x_id,
                        "efforts": ["medium", "high", "xhigh"],
                        "quota_pool": "provider",
                    }
                )
                codex_source = "cache"

    if live_scan:
        try:
            live_codex = (
                list(codex_scanner())
                if codex_scanner is not None
                else _default_codex_scanner(real_home)
            )
            for raw_x in live_codex:
                x_id = str(raw_x).strip()
                if x_id and x_id not in seen_codex:
                    seen_codex.add(x_id)
                    codex_items.append(
                        {
                            "id": x_id,
                            "label": x_id,
                            "efforts": ["medium", "high", "xhigh"],
                            "quota_pool": "provider",
                        }
                    )
            if codex_items or live_codex:
                codex_source = "live" if live_codex else "cache"
                cli_status["codex"] = {"status": "ok"}
            else:
                cli_status["codex"] = {
                    "status": "fallback",
                    "warning": "No Codex models discovered; using catalogue fallback",
                }
        except Exception as exc:
            cli_status["codex"] = {"status": "fallback", "warning": str(exc)}
    else:
        cli_status["codex"] = {"status": "ok" if codex_items else "fallback"}

    models_by_cli = {
        "agy": _merge_cli_entries(
            "agy", agy_grouped, catalogue_models, scan_source=agy_source
        ),
        "claude": _merge_cli_entries(
            "claude", claude_items, catalogue_models, scan_source=claude_source
        ),
        "codex": _merge_cli_entries(
            "codex", codex_items, catalogue_models, scan_source=codex_source
        ),
        "kiro": _merge_cli_entries(
            "kiro", (), catalogue_models, scan_source="catalogue"
        ),
    }

    return {
        "status": "ok",
        "agy_profile": chosen_profile,
        "agy_profiles_available": selectable_profiles,
        "models_by_cli": models_by_cli,
        "cli_status": cli_status,
        "scanned_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def _find_matching_catalogue_alias(
    models: Mapping[str, Mapping[str, Any]],
    cli: str,
    model_id: str,
    effort: str,
    preferred_alias: str | None = None,
) -> str | None:
    if preferred_alias and preferred_alias in models:
        entry = models[preferred_alias]
        if str(entry.get("cli") or "") == cli:
            tpl = str(entry.get("id") or "")
            if tpl == model_id or (
                "{effort}" in tpl and tpl.replace("{effort}", effort) == model_id
            ):
                return preferred_alias
    for alias, entry in models.items():
        if str(entry.get("cli") or "") != cli:
            continue
        tpl = str(entry.get("id") or "")
        if tpl == model_id:
            return str(alias)
        if "{effort}" in tpl and tpl.replace("{effort}", effort) == model_id:
            return str(alias)
    return None


def _catalogued_under_other_cli(
    models: Mapping[str, Mapping[str, Any]], cli: str, model_id: str
) -> str | None:
    """Return the cli of a catalogue entry for another provider that already names model_id."""
    for entry in models.values():
        other = str(entry.get("cli") or "")
        if other == cli:
            continue
        tpl = str(entry.get("id") or "")
        if tpl == model_id or any(
            tpl.replace("{effort}", str(e)) == model_id
            for e in (entry.get("efforts") or [])
            if "{effort}" in tpl
        ):
            return other
    return None


def _unique_alias(
    models: Mapping[str, Mapping[str, Any]],
    cli: str,
    model_id: str,
    preferred_alias: str | None = None,
) -> str:
    base = (
        _sanitize_alias_candidate(preferred_alias)
        if preferred_alias
        else _sanitize_alias_candidate(model_id)
    )
    if base not in models:
        return base
    prefixed = _sanitize_alias_candidate(f"{cli}-{base}")
    if prefixed not in models:
        return prefixed
    idx = 2
    while f"{prefixed}-{idx}" in models:
        idx += 1
    return f"{prefixed}-{idx}"


def update_persona_binding(
    project_root: Path,
    *,
    persona: str,
    cli: str,
    model_id: str,
    effort: str,
    efforts: Sequence[str] | None = None,
    alias: str | None = None,
    scope: str = "global",
    real_home: Path | str | None = None,
) -> dict[str, Any]:
    """Update a persona binding in global or project scope, auto-registering new models."""
    clean_persona = str(persona or "").strip()
    if clean_persona not in _pc.PERSONAS:
        raise ValueError(
            f"Invalid persona '{clean_persona}'; expected one of {', '.join(_pc.PERSONAS)}"
        )
    clean_cli = str(cli or "").strip()
    if clean_cli not in _pc.ALLOWED_CLIS:
        raise ValueError(
            f"Unsupported cli '{clean_cli}'; expected one of {', '.join(sorted(_pc.ALLOWED_CLIS))}"
        )
    clean_scope = str(scope or "global").strip()
    if clean_scope not in ("global", "project"):
        raise ValueError(
            f"Invalid scope '{clean_scope}'; expected 'global' or 'project'"
        )
    clean_model_id = str(model_id or "").strip()
    if not clean_model_id:
        raise ValueError("Missing required field: model_id")
    clean_effort = str(effort or "").strip() or "none"
    if clean_scope == "project" and not Path(project_root).is_dir():
        raise ValueError(f"Project root directory not found: {project_root}")

    before_cfg = _pc.load_persona_config(project_root, real_home=real_home)
    before_binding = _pc.resolve_persona(
        clean_persona, project_root, real_home=real_home
    )

    def _mutator(layer: dict[str, Any]) -> None:
        merged_models: dict[str, Any] = {
            **dict(before_cfg.get("models", {})),
            **(
                dict(layer["models"])
                if isinstance(layer.get("models"), Mapping)
                else {}
            ),
        }
        matched_alias = _find_matching_catalogue_alias(
            merged_models,
            clean_cli,
            clean_model_id,
            clean_effort,
            preferred_alias=alias.strip() if isinstance(alias, str) else None,
        )

        resolved_effort = clean_effort
        if matched_alias is not None:
            existing_entry = dict(merged_models[matched_alias])
            existing_efforts = [
                str(e) for e in existing_entry.get("efforts", []) if str(e).strip()
            ]
            if existing_efforts == ["none"]:
                resolved_effort = "none"
            elif clean_effort not in existing_efforts:
                if clean_effort == "none":
                    resolved_effort = existing_efforts[0]
                else:
                    extended = [*existing_efforts, clean_effort]
                    layer_models = layer.setdefault("models", {})
                    if not isinstance(layer_models, dict):
                        raise _pc.PersonaConfigError(
                            "Invalid 'models' section in persona config"
                        )
                    updated_model = dict(existing_entry)
                    updated_model["efforts"] = extended
                    layer_models[matched_alias] = updated_model
            target_alias = matched_alias
        else:
            owner_cli = _catalogued_under_other_cli(
                merged_models, clean_cli, clean_model_id
            )
            if owner_cli is not None:
                raise ValueError(
                    f"Model '{clean_model_id}' belongs to cli '{owner_cli}', "
                    f"not '{clean_cli}'"
                )
            target_alias = _unique_alias(
                merged_models,
                clean_cli,
                clean_model_id,
                preferred_alias=alias.strip() if isinstance(alias, str) else None,
            )
            cleaned_efforts = [
                str(e).strip()
                for e in (efforts or [])
                if isinstance(e, str) and str(e).strip()
            ]
            if "{effort}" in clean_model_id:
                cleaned_efforts = [e for e in cleaned_efforts if e != "none"]
                if resolved_effort == "none":
                    resolved_effort = (
                        cleaned_efforts[0] if cleaned_efforts else "medium"
                    )
                if resolved_effort not in cleaned_efforts:
                    cleaned_efforts.append(resolved_effort)
            elif resolved_effort == "none":
                cleaned_efforts = ["none"]
            else:
                cleaned_efforts = [e for e in cleaned_efforts if e != "none"]
                if resolved_effort not in cleaned_efforts:
                    cleaned_efforts.append(resolved_effort)

            layer_models = layer.setdefault("models", {})
            if not isinstance(layer_models, dict):
                raise _pc.PersonaConfigError(
                    "Invalid 'models' section in persona config"
                )
            layer_models[target_alias] = {
                "cli": clean_cli,
                "id": clean_model_id,
                "efforts": cleaned_efforts,
                "quota_pool": _derive_quota_pool(clean_cli, clean_model_id),
            }

        overrides = layer.setdefault("overrides", {})
        if not isinstance(overrides, dict):
            raise _pc.PersonaConfigError(
                "Invalid 'overrides' section in persona config"
            )
        raw_prev = overrides.get(clean_persona)
        prev_override: Mapping[str, Any] = (
            raw_prev if isinstance(raw_prev, Mapping) else {}
        )
        new_override: dict[str, Any] = {
            "model": target_alias,
            "effort": resolved_effort,
        }
        preserved_fallback = (
            prev_override.get("fallback_model") or before_binding.fallback_alias
        )
        if preserved_fallback and preserved_fallback != target_alias:
            new_override["fallback_model"] = preserved_fallback
        overrides[clean_persona] = new_override

    _pc.locked_update_layer(project_root, clean_scope, _mutator, real_home=real_home)
    resolved_all = _pc.resolve_all_personas(project_root, real_home=real_home)
    bindings_payload = [
        {
            "persona": str(b.persona),
            "alias": str(b.alias),
            "cli": str(b.cli),
            "model_id": str(b.model_id),
            "effort": str(b.effort),
            "fallback_alias": b.fallback_alias,
            "sources": dict(b.sources),
        }
        for b in resolved_all.values()
    ]

    warning: str | None = None
    if clean_scope == "global":
        proj_path = _pc.project_config_path(project_root)
        proj_data = _pc._read_layer_json(proj_path)
        proj_overrides = (
            proj_data.get("overrides") if isinstance(proj_data, Mapping) else None
        )
        if isinstance(proj_overrides, Mapping) and clean_persona in proj_overrides:
            warning = (
                f"Saved global override for '{clean_persona}', but project override "
                "(.agents/config/personas.json) takes precedence for this repository."
            )

    out: dict[str, Any] = {
        "status": "ok",
        "persona": clean_persona,
        "scope": clean_scope,
        "persona_bindings": bindings_payload,
    }
    if warning is not None:
        out["warning"] = warning
    return out
