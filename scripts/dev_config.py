#!/usr/bin/env python3
"""CLI for layered persona model configuration, low-quota mode, and quota gate."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator, Mapping, Sequence
import contextlib
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import functools
import importlib.util
import inspect
import json
import os
from pathlib import Path
import shlex
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from types import FrameType, ModuleType
from typing import TYPE_CHECKING, Any, NoReturn

if TYPE_CHECKING:
    from persona_config import PersonaBinding

_SCRIPTS_DIR = Path(__file__).resolve().parent


def _load_module_by_path(
    name: str, path: Path, *, extra_sys_path: Path | None = None
) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    if not path.is_file():
        raise RuntimeError(f"Required module file not found: {path}")
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to create module spec for {path}")
    mod = importlib.util.module_from_spec(spec)
    inserted = False
    if extra_sys_path is not None and str(extra_sys_path) not in sys.path:
        sys.path.insert(0, str(extra_sys_path))
        inserted = True
    try:
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(name, None)
        raise
    finally:
        if inserted:
            try:
                sys.path.remove(str(extra_sys_path))
            except ValueError:
                pass
    return mod


_pc = _load_module_by_path("persona_config", _SCRIPTS_DIR / "persona_config.py")
_pool = _load_module_by_path("agy_profile_pool", _SCRIPTS_DIR / "agy_profile_pool.py")
_dispatch = _load_module_by_path("agy_dispatch", _SCRIPTS_DIR / "agy_dispatch.py")
_wr = _load_module_by_path("_worker_records", _SCRIPTS_DIR / "_worker_records.py")
_box = _load_module_by_path("reviewer_sandbox", _SCRIPTS_DIR / "reviewer_sandbox.py")
PERSONAS: tuple[str, ...] = _pc.PERSONAS
ALLOWED_CLIS: frozenset[str] = _pc.ALLOWED_CLIS
PersonaConfigError = _pc.PersonaConfigError
AgyPoolError = _pool.AgyPoolError

_SUBCOMMANDS = frozenset(
    {
        "status",
        "models",
        "preset",
        "set",
        "reset",
        "low-quota",
        "checkpoint",
        "limits",
        "review",
        "quota-check",
        "resolve",
        "profiles",
        "dispatch",
        "dispatch-wave",
    }
)
PROVIDER_PRESETS: dict[str, str] = {
    "agy": "default",
    "claude": "all-claude",
    "codex": "all-codex",
}
_POOL_KEYS = ("gemini5h", "argonWeekly", "geminiWeekly", "creditsPool")
_LIMIT_KEY_MAP: dict[str, str] = {
    "task": "max_task_review_passes",
    "fix": "max_fix_passes",
    "principal": "max_principal_review_passes",
    "cross-model": "max_cross_model_review_passes",
}
_ALL_LIMIT_KEYS: tuple[str, ...] = (
    "max_task_review_passes",
    "max_fix_passes",
    "max_principal_review_passes",
    "max_cross_model_review_passes",
)
_THRESHOLD_FLAG_MAP: tuple[tuple[str, str], ...] = (
    ("five_h", "5h_min_fraction"),
    ("seven_d", "7d_min_fraction"),
    ("kiro_frac", "kiro_min_fraction"),
    ("kiro_credits", "kiro_min_credits"),
    ("argon", "agy_argon_min_fraction"),
)


class _DevConfigParser(argparse.ArgumentParser):
    """ArgumentParser subclass that exits with code 1 on usage errors."""

    def error(self, message: str) -> NoReturn:
        print(f"Error: {message}", file=sys.stderr)
        raise SystemExit(1)


def _detect_profile(project_root: Path, *, real_home: Path | str | None = None) -> str:
    resume_mod = _load_module_by_path(
        "resume_context", _SCRIPTS_DIR / "resume_context.py"
    )
    resolved_home = _pc.get_real_home(real_home)
    profile = str(
        resume_mod.detect_current_profile(project_root, real_home=resolved_home) or ""
    ).strip()
    return profile or os.environ.get("USER", "").strip() or "default"


def _load_external_review_module() -> ModuleType:
    review_path = (
        _SCRIPTS_DIR.parent
        / "skills"
        / "dev-implementation"
        / "resources"
        / "scripts"
        / "run_external_review.py"
    )
    return _load_module_by_path(
        "run_external_review",
        review_path,
        extra_sys_path=review_path.parent,
    )


def _load_critic_review_module() -> ModuleType:
    critic_path = (
        _SCRIPTS_DIR.parent
        / "skills"
        / "dev-implementation"
        / "resources"
        / "scripts"
        / "critic_review.py"
    )
    return _load_module_by_path(
        "critic_review", critic_path, extra_sys_path=critic_path.parent
    )


def _load_wave_disk_module() -> ModuleType:
    wave_disk_path = (
        _SCRIPTS_DIR.parent
        / "skills"
        / "dev-implementation"
        / "resources"
        / "scripts"
        / "wave_disk.py"
    )
    return _load_module_by_path(
        "wave_disk", wave_disk_path, extra_sys_path=wave_disk_path.parent
    )


def _load_quota_thresholds(
    project_root: Path,
    review_mod: ModuleType | None = None,
    *,
    real_home: Path | str | None = None,
) -> dict[str, float]:
    _ = review_mod
    return dict(
        _pc.resolve_review_config(project_root, real_home=real_home).quota_thresholds
    )


def _read_json_mapping(path: Path) -> Mapping[str, Any]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, Mapping) else {}


def _read_last_used_provider(project_root: Path) -> str:
    for rel in (
        Path(".devtool") / "state" / "review_runtime.json",
        Path(".devtool") / "review_config.json",
    ):
        data = _read_json_mapping(project_root / rel)
        val = data.get("last_used_provider")
        if isinstance(val, str) and val.strip():
            return val.strip()
    return "claude"


def _serialize_review_config(
    project_root: Path,
    review_cfg: Any,
) -> dict[str, Any]:
    providers_payload: dict[str, Any] = {}
    for cli, binding in review_cfg.providers.items():
        entry: dict[str, Any] = {
            "model": binding.model,
            "model_id": binding.model_id,
            "effort": binding.effort,
            "source": binding.source,
        }
        if binding.host is not None:
            entry["host"] = binding.host
        if getattr(binding, "profile", None) is not None:
            entry["profile"] = binding.profile
        providers_payload[cli] = entry
    return {
        "provider_priority": list(review_cfg.provider_priority),
        "providers": providers_payload,
        "quota_thresholds": dict(review_cfg.quota_thresholds),
        "last_used_provider": _read_last_used_provider(project_root),
        "sources": dict(review_cfg.sources),
    }


def _print_review_summary(project_root: Path, review_cfg: Any) -> None:
    prio_str = ", ".join(review_cfg.provider_priority)
    prio_src = review_cfg.sources["provider_priority"]
    last_used = _read_last_used_provider(project_root)
    print(f"External review priority: {prio_str} ({prio_src}) | last_used={last_used}")
    print(
        f"{'Provider':<10} {'Model':<22} {'Resolved ID':<26} {'Effort':<10} "
        f"{'Host':<24} {'Source'}"
    )
    for cli in _pc.REVIEW_PROVIDERS:
        b = review_cfg.providers[cli]
        host_str = b.host or "-"
        print(
            f"{cli:<10} {b.model:<22} {b.model_id:<26} {b.effort:<10} "
            f"{host_str:<24} {b.source}"
        )


def _cross_family_review_state(
    review_cfg: Any, models: Mapping[str, Any], design_alias: str
) -> dict[str, Any]:
    family = _pc.model_family_for(design_alias, models)
    return _cross_family_state_of(review_cfg, models, [family] if family else [])


def _cross_family_state_of(
    review_cfg: Any, models: Mapping[str, Any], design_families: Sequence[str]
) -> dict[str, Any]:
    return {
        "design_family": ", ".join(design_families) or "unknown",
        "eligible": _cross_family_eligible(review_cfg, models, design_families),
        "provider_priority": list(review_cfg.provider_priority),
        "source": review_cfg.sources["provider_priority"],
    }


def _cross_family_eligible(
    review_cfg: Any, models: Mapping[str, Any], excluded: Sequence[str]
) -> list[str]:
    cross_candidates, _, _ = _pc.cross_family_review_candidates(
        review_cfg, models, excluded
    )
    return [
        c.provider if c.profile is None else f"{c.provider}:{c.profile}"
        for c in cross_candidates
    ]


def _excluded_entries(authors: Any) -> list[dict[str, Any]]:
    return [
        {"family": family, "sources": list(authors.sources[family])}
        for family in authors.excluded
    ]


def _print_epic_families(design: Any, code: Any, code_eligible: Sequence[str]) -> None:
    label = "HLD Design model" if design.design_source == "hld" else "architect binding"
    unknown = f"none (no known family for {label} {', '.join(design.identifiers)})"
    print(f"Excluded families: {design.describe() or unknown}")
    if len(code.excluded) > len(design.excluded):
        print(
            f"Code review: excluded families: {code.describe()}; "
            f"eligible: {', '.join(code_eligible) or 'none'}"
        )
    if code.dropped:
        print(
            f"the programmer family {code.dropped} is not excluded, "
            "because no provider of the priority with a known family "
            "would be left to review"
        )


def _priority_has_known_family(review_cfg: Any, models: Mapping[str, Any]) -> bool:
    # With no excluded family, every provider with a known family is listed as same-family.
    return bool(_pc.cross_family_review_candidates(review_cfg, models, [])[1])


def _cross_family_review_warnings(
    cross_family_review: Mapping[str, Any], *, priority_has_known_family: bool = True
) -> list[str]:
    if not cross_family_review["eligible"]:
        if not priority_has_known_family:
            return [
                "Cross-family review: no provider in review.provider_priority has a known "
                "model family, so --auto-quota finds no reviewer and stops with exit 3."
            ]
        family = cross_family_review["design_family"]
        if family == "unknown":
            return [
                "Cross-family review: the design model has no known family, so no "
                "provider counts as cross-family for a design review."
            ]
        return [
            "Cross-family review: no provider in review.provider_priority is known to be "
            f"outside the '{family}' design model family; a load-bearing epic falls back to a "
            "same-family reviewer with a warning, and --strict-cross-family makes it "
            "stop with exit 3 instead."
        ]
    return []


def _print_cross_family_review_line(cross_family_review: Mapping[str, Any]) -> None:
    family = cross_family_review["design_family"]
    prio = ", ".join(cross_family_review["provider_priority"])
    if not cross_family_review["eligible"]:
        print(
            f"Cross-family review eligible: none "
            f"(design family: {family}; priority: {prio}) "
            "— no provider outside the design family"
        )
        return
    eligible = ", ".join(cross_family_review["eligible"])
    print(
        f"Cross-family review eligible: {eligible} "
        f"(design family: {family}; priority: {prio})"
    )


def _warn_project_masks_global_limits(
    project_root: Path,
    updates: Mapping[str, int],
) -> None:
    proj_data = _read_json_mapping(_pc.project_config_path(project_root))
    for key, new_val in updates.items():
        if key in proj_data:
            print(
                f"Warning: project override in .agents/config/personas.json masks "
                f"global {key} ({new_val}) with {proj_data[key]}.",
                file=sys.stderr,
            )


def _warn_project_masks_global_review(
    project_root: Path,
    *,
    priority: bool = False,
    provider: str | None = None,
    threshold_keys: Sequence[str] = (),
) -> None:
    proj_data = _read_json_mapping(_pc.project_config_path(project_root))
    proj_review = proj_data.get("review")
    if not isinstance(proj_review, Mapping):
        return
    if priority and "provider_priority" in proj_review:
        print(
            "Warning: project override in .agents/config/personas.json masks "
            f"global review.provider_priority with {proj_review['provider_priority']}.",
            file=sys.stderr,
        )
    if provider is not None:
        proj_provs = proj_review.get("providers")
        if isinstance(proj_provs, Mapping) and provider in proj_provs:
            print(
                "Warning: project override in .agents/config/personas.json masks "
                f"global review.providers.{provider}.",
                file=sys.stderr,
            )
    if threshold_keys:
        proj_th = proj_review.get("quota_thresholds")
        if isinstance(proj_th, Mapping):
            for key in threshold_keys:
                if key in proj_th:
                    print(
                        "Warning: project override in .agents/config/personas.json masks "
                        f"global review.quota_thresholds.{key} with {proj_th[key]}.",
                        file=sys.stderr,
                    )


def _prune_empty_review(layer: dict[str, Any]) -> None:
    review = layer.get("review")
    if not isinstance(review, dict):
        return
    for subkey in ("providers", "quota_thresholds"):
        subval = review.get(subkey)
        if isinstance(subval, dict) and not subval:
            review.pop(subkey, None)
    if not review:
        layer.pop("review", None)


def _agy_status_ok(payload: Mapping[str, Any]) -> bool:
    if "status" in payload or "success" in payload:
        status = str(payload.get("status", ""))
        return status == "ACTIVE" or bool(payload.get("success"))
    return True


def _evaluate_binding_quota(
    binding: PersonaBinding,
    payload: Mapping[str, Any],
    thresholds: Mapping[str, float],
) -> tuple[bool, str, str | None]:
    has_pool = any(isinstance(payload.get(k), Mapping) for k in _POOL_KEYS)
    if (
        not payload
        or (payload.get("success") is False and not has_pool)
        or ("error" in payload and not has_pool)
    ):
        return True, "", "quota_unknown"

    pool = _pc.quota_pool_for(binding)
    if pool == "argonWeekly":
        verdict = _pool.evaluate_agy_quota(payload, "argonWeekly", thresholds)
        argon = payload.get("argonWeekly")
        frac = (
            float(argon.get("fraction", 0.0))
            if isinstance(argon, Mapping) and argon.get("fraction") is not None
            else 0.0
        )
        ok = _agy_status_ok(payload) and verdict.sufficient
        return ok, f"Argon={frac * 100:.1f}%", None

    if pool == "gemini5h":
        verdict = _pool.evaluate_agy_quota(payload, "gemini5h", thresholds)
        g5h = payload.get("gemini5h")
        frac_5h = (
            float(g5h.get("fraction", 0.0))
            if isinstance(g5h, Mapping) and g5h.get("fraction") is not None
            else 0.0
        )
        g7d = payload.get("geminiWeekly")
        ok = _agy_status_ok(payload) and verdict.sufficient
        if isinstance(g7d, Mapping) and g7d.get("fraction") is not None:
            frac_7d = float(g7d["fraction"])
            return ok, f"5H={frac_5h * 100:.1f}% 7D={frac_7d * 100:.1f}%", None
        return ok, f"5H={frac_5h * 100:.1f}%", None

    status = str(payload.get("status", ""))
    if binding.cli in ("claude", "codex"):
        g5h = payload.get("gemini5h")
        g7d = payload.get("geminiWeekly")
        raw_5h = g5h.get("fraction") if isinstance(g5h, Mapping) else None
        frac_5h = (
            float(raw_5h) if raw_5h is not None else (1.0 if status == "IDLE" else 0.0)
        )
        unavail_5h = bool(isinstance(g5h, Mapping) and g5h.get("unavailable"))
        ok_5h = (not unavail_5h) and frac_5h >= thresholds["5h_min_fraction"]

        raw_7d = g7d.get("fraction") if isinstance(g7d, Mapping) else None
        unavail_7d = bool(isinstance(g7d, Mapping) and g7d.get("unavailable"))
        if unavail_7d:
            ok_7d = False
            seven_d_str = "unavailable"
        elif raw_7d is not None:
            frac_7d = float(raw_7d)
            ok_7d = frac_7d > thresholds["7d_min_fraction"]
            seven_d_str = f"{frac_7d * 100:.1f}%"
        else:
            ok_7d = True
            seven_d_str = "n/a"

        status_ok = status in ("ACTIVE", "IDLE") or (
            not status and bool(payload.get("success"))
        )
        ok = status_ok and ok_5h and ok_7d
        return (
            ok,
            f"5H={frac_5h * 100:.1f}%, 7D={seven_d_str}, status={status or 'ACTIVE'}",
            None,
        )

    if binding.cli == "kiro":
        cp_raw = payload.get("creditsPool") or payload.get("gemini5h")
        cp = cp_raw if isinstance(cp_raw, Mapping) else {}
        raw_frac = cp.get("fraction")
        raw_limit = cp.get("limit")
        raw_rem = cp.get("remaining")
        frac = float(raw_frac) if raw_frac is not None else 0.0
        limit = float(raw_limit) if raw_limit is not None else 1000.0
        remaining = float(raw_rem) if raw_rem is not None else frac * limit
        ok = (
            status.startswith("ACTIVE")
            and frac >= thresholds["kiro_min_fraction"]
            and remaining >= thresholds["kiro_min_credits"]
        )
        offered = payload.get("offeredModels")
        if (
            ok
            and isinstance(offered, list)
            and offered
            and binding.model_id not in offered
        ):
            return False, f"model not offered: {binding.model_id}", None
        return (
            ok,
            f"monthly={frac * 100:.1f}% ({remaining:.1f} credits), status={status}",
            None,
        )

    return True, "", "quota_unknown"


def _validate_persona_name(persona: str) -> None:
    if persona not in PERSONAS:
        raise PersonaConfigError(
            f"Unknown persona '{persona}'; expected one of {', '.join(PERSONAS)}"
        )


def _validate_scope(scope: str) -> None:
    if scope not in ("global", "project"):
        raise PersonaConfigError(
            f"Invalid scope '{scope}'; expected 'global' or 'project'"
        )


def cmd_status(
    project_root: Path,
    *,
    json_output: bool = False,
    real_home: Path | None = None,
) -> int:
    """Display resolved persona bindings, presets, turn budget, low-quota state, and warnings."""
    cfg = _pc.load_persona_config(project_root, real_home=real_home)
    bindings = _pc.resolve_all_personas(project_root, real_home=real_home)
    profile = _detect_profile(project_root, real_home=real_home)
    lq_state = _pc.low_quota_state(project_root, profile, real_home=real_home)
    base_turns = int(
        cfg["checkpoint_policy"]["max_orchestrator_turns_before_checkpoint"]
    )
    eff_turns = _pc.effective_turn_budget(project_root, profile, real_home=real_home)
    review_cfg = _pc.resolve_review_config(project_root, real_home=real_home)
    limits = review_cfg.limits
    review_payload = _serialize_review_config(project_root, review_cfg)

    warnings = _pc.detect_legacy_warnings(project_root, real_home=real_home)
    personas_payload: dict[str, Any] = {}
    for persona, binding in bindings.items():
        on_path = _pc.resolve_cli_binary(binding.cli) is not None
        if not on_path:
            warnings.append(
                f"CLI '{binding.cli}' for persona '{persona}' "
                f"(model '{binding.alias}') was not found on PATH."
            )
        entry = asdict(binding)
        entry["cli_on_path"] = on_path
        personas_payload[persona] = entry

    cross_family_review = _cross_family_review_state(
        review_cfg, cfg["models"], bindings["ai_architect_reviewer"].alias
    )
    warnings.extend(
        _cross_family_review_warnings(
            cross_family_review,
            priority_has_known_family=_priority_has_known_family(
                review_cfg, cfg["models"]
            ),
        )
    )

    payload: dict[str, Any] = {
        "schema_version": cfg["schema_version"],
        "active_preset": cfg["active_preset"],
        "presets": list(cfg["presets"].keys()),
        "profile": profile,
        "turn_budget": {"base": base_turns, "effective": eff_turns},
        "task_review_limits": {
            "max_task_review_passes": limits.max_task_review_passes,
            "max_fix_passes": limits.max_fix_passes,
        },
        "review_limits": asdict(limits),
        "review": review_payload,
        "cross_family_review": cross_family_review,
        "critic": {**cross_family_review, "order_source": "provider_priority"},
        "low_quota": lq_state,
        "personas": personas_payload,
        "warnings": warnings,
    }
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    print(
        f"Active preset: {cfg['active_preset']} (presets: {', '.join(payload['presets'])})"
    )
    print(f"Profile: {profile} | Turn budget: {eff_turns} (base {base_turns})")
    print(
        "Review limits: "
        f"max_task_review_passes={limits.max_task_review_passes} "
        f"({limits.sources['max_task_review_passes']}), "
        f"max_fix_passes={limits.max_fix_passes} "
        f"({limits.sources['max_fix_passes']}), "
        f"max_principal_review_passes={limits.max_principal_review_passes} "
        f"({limits.sources['max_principal_review_passes']}), "
        f"max_cross_model_review_passes={limits.max_cross_model_review_passes} "
        f"({limits.sources['max_cross_model_review_passes']})"
    )
    if lq_state:
        print(f"Low-quota mode: ON (expires_at={lq_state.get('expires_at', 'none')})")
    else:
        print("Low-quota mode: OFF")
    print()
    print(
        f"{'Persona':<24} {'CLI':<7} {'Model ID':<28} {'Effort':<8} "
        f"{'Fallback':<15} {'Sources'}"
    )
    for persona in PERSONAS:
        b = bindings[persona]
        src_str = f"model={b.sources['model']}, effort={b.sources['effort']}"
        cli_tag = b.cli if personas_payload[persona]["cli_on_path"] else f"{b.cli}(!)"
        fb = b.fallback_alias or "-"
        print(
            f"{persona:<24} {cli_tag:<7} {b.model_id:<28} {b.effort:<8} {fb:<15} {src_str}"
        )
    print()
    _print_review_summary(project_root, review_cfg)
    _print_cross_family_review_line(cross_family_review)
    if warnings:
        print("\nWarnings:")
        for w in warnings:
            print(f"  - {w}")
    return 0


def cmd_models(
    project_root: Path,
    *,
    persona: str | None = None,
    json_output: bool = False,
    fetcher: Callable[[str], dict[str, Any]] | None = None,
    real_home: Path | None = None,
) -> int:
    """List the merged model catalogue with resolved IDs, PATH availability, and active users."""
    if persona is not None:
        _validate_persona_name(persona)
    cfg = _pc.load_persona_config(project_root, real_home=real_home)
    bindings = _pc.resolve_all_personas(project_root, real_home=real_home)

    usage_by_alias: dict[str, list[str]] = {}
    for p_name in PERSONAS:
        usage_by_alias.setdefault(bindings[p_name].alias, []).append(p_name)

    quota_cache: dict[str, dict[str, Any]] = {}
    thresholds: dict[str, float] | None = None
    if fetcher is not None:
        thresholds = _load_quota_thresholds(project_root, real_home=real_home)

    current_alias = bindings[persona].alias if persona else None
    aliases = list(cfg["models"].keys())
    if current_alias and current_alias in aliases:
        aliases.remove(current_alias)
        aliases.insert(0, current_alias)

    entries: list[dict[str, Any]] = []
    for alias in aliases:
        m = cfg["models"][alias]
        efforts = list(m["efforts"])
        resolved_ids = {eff: str(m["id"]).replace("{effort}", eff) for eff in efforts}
        pool = _pc.derive_quota_pool(m, alias)
        cli = str(m["cli"])
        on_path = _pc.resolve_cli_binary(cli) is not None
        quota_line: str | None = None
        if fetcher is not None and thresholds is not None:
            if cli not in quota_cache:
                try:
                    quota_cache[cli] = dict(fetcher(cli) or {})
                except Exception:
                    quota_cache[cli] = {}
            probe = _pc.PersonaBinding(
                persona=persona or "programmer",
                alias=alias,
                cli=cli,
                model_id=resolved_ids[efforts[0]],
                effort=efforts[0],
                quota_pool=pool,
                fallback_alias=None,
                sources={},
            )
            _, q_line, warn = _evaluate_binding_quota(
                probe, quota_cache[cli], thresholds
            )
            quota_line = q_line or warn
        entries.append(
            {
                "alias": alias,
                "cli": cli,
                "id": m["id"],
                "efforts": efforts,
                "resolved_ids": resolved_ids,
                "quota_pool": pool,
                "cli_on_path": on_path,
                "used_by": usage_by_alias.get(alias, []),
                "quota_line": quota_line,
                "family": _pc.model_family_for(alias, cfg["models"]) or "unknown",
            }
        )

    payload: dict[str, Any] = {"models": entries}
    if persona is not None:
        payload["persona"] = persona
        payload["current_alias"] = current_alias
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    used_width = max([len("Used By")] + [len(",".join(e["used_by"])) for e in entries])
    print(
        f"{'Alias':<16} {'CLI':<7} {'PATH':<6} {'Pool':<12} {'Efforts':<22} "
        f"{'Used By':<{used_width}} Family"
    )
    for e in entries:
        eff_str = ",".join(e["efforts"])
        used_str = ",".join(e["used_by"]) or "-"
        path_str = "yes" if e["cli_on_path"] else "no"
        print(
            f"{e['alias']:<16} {e['cli']:<7} {path_str:<6} {e['quota_pool']:<12} "
            f"{eff_str:<22} {used_str:<{used_width}} {e['family']}"
        )
    for e in entries:
        if e["family"] == "unknown":
            print(
                f"Warning: model '{e['alias']}' has no known family; "
                "set one with 'models add' --family."
            )
    return 0


def cmd_models_add(
    project_root: Path,
    *,
    alias: str,
    cli: str,
    model_id: str,
    efforts_raw: str,
    quota_pool: str | None = None,
    scope: str = "global",
    real_home: Path | None = None,
    family: str | None = None,
) -> int:
    """Add or replace a model alias in the target layer."""
    _validate_scope(scope)
    if cli not in ALLOWED_CLIS:
        raise PersonaConfigError(
            f"Unsupported cli '{cli}'; allowed: {', '.join(sorted(ALLOWED_CLIS))}"
        )
    efforts = [item.strip() for item in efforts_raw.split(",") if item.strip()]
    if not efforts:
        raise PersonaConfigError(
            f"Invalid efforts '{efforts_raw}'; must list at least one effort"
        )
    entry: dict[str, Any] = {"cli": cli, "id": model_id, "efforts": efforts}
    if quota_pool is not None:
        entry["quota_pool"] = quota_pool
    if family is not None:
        entry["family"] = family
    _pc.derive_quota_pool(entry, alias)

    def _mutate(layer: dict[str, Any]) -> None:
        models = layer.setdefault("models", {})
        if not isinstance(models, dict):
            raise PersonaConfigError("Invalid 'models' section; expected JSON object")
        models[alias] = entry

    _pc.locked_update_layer(project_root, scope, _mutate, real_home=real_home)
    print(f"Added model '{alias}' ({cli}: {model_id}) in {scope} scope.")
    return 0


def _find_alias_references(cfg: Mapping[str, Any], alias: str) -> list[str]:
    refs: list[str] = []
    for preset_name, preset_map in cfg.get("presets", {}).items():
        if not isinstance(preset_map, Mapping):
            continue
        for persona_name, binding in preset_map.items():
            if not isinstance(binding, Mapping):
                continue
            if binding.get("model") == alias:
                refs.append(f"presets.{preset_name}.{persona_name}.model")
            if binding.get("fallback_model") == alias:
                refs.append(f"presets.{preset_name}.{persona_name}.fallback_model")
    for persona_name, ov in cfg.get("overrides", {}).items():
        if not isinstance(ov, Mapping):
            continue
        if ov.get("model") == alias:
            refs.append(f"overrides.{persona_name}.model")
        if ov.get("fallback_model") == alias:
            refs.append(f"overrides.{persona_name}.fallback_model")
    review = cfg.get("review")
    if isinstance(review, Mapping):
        providers = review.get("providers")
        if isinstance(providers, Mapping):
            for provider_name, entry in providers.items():
                if not isinstance(entry, Mapping):
                    continue
                if entry.get("model") == alias:
                    refs.append(f"review.providers.{provider_name}.model")
    return refs


def cmd_models_remove(
    project_root: Path,
    *,
    alias: str,
    scope: str = "global",
    real_home: Path | None = None,
) -> int:
    """Remove a model alias from the target layer if nothing in merged config references it."""
    _validate_scope(scope)
    merged = _pc.load_persona_config(project_root, real_home=real_home)
    refs = _find_alias_references(merged, alias)
    if refs:
        raise PersonaConfigError(
            f"Cannot remove model alias '{alias}': referenced by {', '.join(refs)}"
        )

    def _mutate(layer: dict[str, Any]) -> None:
        models = layer.get("models")
        if not isinstance(models, dict) or alias not in models:
            raise PersonaConfigError(
                f"Model alias '{alias}' is not defined in the {scope} layer"
            )
        models.pop(alias)

    _pc.locked_update_layer(project_root, scope, _mutate, real_home=real_home)
    print(f"Removed model '{alias}' from {scope} scope.")
    return 0


def _write_active_preset(
    project_root: Path,
    *,
    name: str,
    scope: str,
    real_home: Path | None = None,
) -> dict[str, Any]:
    _validate_scope(scope)

    def _mutate(layer: dict[str, Any]) -> None:
        layer["active_preset"] = name

    merged: dict[str, Any] = _pc.locked_update_layer(
        project_root,
        scope,
        _mutate,
        real_home=real_home,
    )
    return merged


def _masked_layer_for_binding(
    binding: PersonaBinding,
    expected_alias: str,
    expected_effort: str,
    fallback_layer: str,
) -> str | None:
    differing_layers: list[str] = []
    if binding.alias != expected_alias:
        differing_layers.append(binding.sources.get("model", fallback_layer))
    if binding.effort != expected_effort:
        differing_layers.append(binding.sources.get("effort", fallback_layer))
    if not differing_layers:
        return None
    rank = _pc._LAYER_RANK
    return max(differing_layers, key=lambda layer: int(rank.get(layer, -1)))


def cmd_preset(
    project_root: Path,
    *,
    name: str,
    scope: str = "global",
    real_home: Path | None = None,
) -> int:
    """Set active_preset in the global or project layer."""
    _write_active_preset(project_root, name=name, scope=scope, real_home=real_home)
    if scope == "global":
        proj_path = _pc.project_config_path(project_root)
        if proj_path.is_file():
            try:
                proj_data = json.loads(proj_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                proj_data = {}
            if isinstance(proj_data, Mapping):
                if "active_preset" in proj_data and proj_data["active_preset"] != name:
                    print(
                        f"Warning: project layer masks global preset '{name}' with "
                        f"'{proj_data['active_preset']}'.",
                        file=sys.stderr,
                    )
                elif proj_data.get("overrides"):
                    masked = ", ".join(sorted(proj_data["overrides"]))
                    print(
                        f"Warning: project overrides ({masked}) remain active over "
                        f"global preset '{name}'.",
                        file=sys.stderr,
                    )
    print(f"Set active_preset to '{name}' in {scope} scope.")
    return 0


def cmd_provider(
    project_root: Path,
    *,
    provider: str,
    scope: str = "global",
    real_home: Path | None = None,
) -> int:
    """Apply the mapped preset for a provider shortcut and print resulting bindings."""
    preset_name = PROVIDER_PRESETS.get(provider)
    if preset_name is None:
        allowed = ", ".join(PROVIDER_PRESETS)
        raise PersonaConfigError(
            f"Unknown provider '{provider}'; expected one of {allowed}"
        )
    merged = _write_active_preset(
        project_root,
        name=preset_name,
        scope=scope,
        real_home=real_home,
    )
    bindings = _pc.resolve_all_personas(project_root, real_home=real_home)
    preset_bindings = merged["presets"][preset_name]

    print(f"active_preset: {preset_name} ({scope})")
    for persona in PERSONAS:
        b = bindings[persona]
        print(f"{persona}: {b.cli} {b.model_id} {b.effort}")
        expected = preset_bindings[persona]
        mask_layer = _masked_layer_for_binding(
            b,
            str(expected["model"]),
            str(expected["effort"]),
            scope,
        )
        if mask_layer is not None:
            print(
                f"warning: {persona} is still bound to {b.alias} {b.effort} by the "
                f'{mask_layer} layer; run "dev_config.py reset {persona} --scope {mask_layer}"',
                file=sys.stderr,
            )
    return 0


def _resolve_catalogue_alias(
    models: Mapping[str, Any],
    value: str,
    effort: str,
    provider: str | None,
) -> str:
    """Map an alias or a model id (with `{effort}` expanded) to one catalogue alias."""
    if value in models:
        return value
    matches = [
        str(alias)
        for alias, entry in models.items()
        if (provider is None or entry["cli"] == provider)
        and str(entry["id"]).replace("{effort}", effort) == value
    ]
    if not matches:
        raise PersonaConfigError(
            f"Unknown model '{value}'; use a catalogue alias or model id, "
            "or add one with 'models add'"
        )
    if len(matches) > 1:
        raise PersonaConfigError(
            f"Model '{value}' matches several catalogue entries ({', '.join(matches)}); "
            "name one alias"
        )
    return matches[0]


def _is_effortless_target(
    models: Mapping[str, Any],
    raw_model: str,
    provider: str | None,
) -> bool:
    """Return True when raw_model resolves uniquely to a model with efforts == ['none']."""
    if raw_model in models:
        return list(models[raw_model].get("efforts", [])) == ["none"]
    matches = [
        entry
        for entry in models.values()
        if (provider is None or entry.get("cli") == provider)
        and str(entry.get("id", "")) == raw_model
    ]
    return len(matches) == 1 and list(matches[0].get("efforts", [])) == ["none"]


def _resolve_set_request(
    project_root: Path,
    *,
    model: str | None,
    effort: str | None,
    provider: str | None,
    flag_model: str | None,
    flag_effort: str | None,
    real_home: Path | None,
) -> tuple[str, str]:
    """Turn the `set` arguments into a checked (alias, effort) pair."""
    flagged = flag_model is not None or flag_effort is not None
    if flagged and (model is not None or effort is not None):
        raise PersonaConfigError(
            "Cannot mix the positional MODEL EFFORT form with --model/--effort; use one form"
        )
    if provider is not None and provider not in ALLOWED_CLIS:
        raise PersonaConfigError(
            f"Unknown provider '{provider}'; expected one of {', '.join(sorted(ALLOWED_CLIS))}"
        )

    models: Mapping[str, Any] | None = None
    inferred_effortless = False
    if flagged:
        if flag_model is None:
            raise PersonaConfigError(
                "--model and --effort are both required when using flags"
            )
        if flag_effort is None:
            models = _pc.load_persona_config(project_root, real_home=real_home)[
                "models"
            ]
            if not _is_effortless_target(models, flag_model, provider):
                raise PersonaConfigError(
                    "--model and --effort are both required when using flags"
                )
            flag_effort = "none"
            inferred_effortless = True
        model, effort = flag_model, flag_effort
    elif model is None:
        raise PersonaConfigError(
            "the following arguments are required: model, effort "
            "(or use --model and --effort)"
        )
    elif effort is None:
        models = _pc.load_persona_config(project_root, real_home=real_home)["models"]
        if not _is_effortless_target(models, model, provider):
            raise PersonaConfigError(
                "the following arguments are required: model, effort "
                "(or use --model and --effort)"
            )
        effort = "none"
        inferred_effortless = True

    if not flagged and provider is None and not inferred_effortless:
        return model, effort

    if models is None:
        models = _pc.load_persona_config(project_root, real_home=real_home)["models"]
    alias = _resolve_catalogue_alias(models, model, effort, provider)
    entry = models[alias]
    if provider is not None and entry["cli"] != provider:
        raise PersonaConfigError(f"{model} is not a {provider} model")
    allowed_efforts = list(entry["efforts"])
    if effort not in allowed_efforts:
        raise PersonaConfigError(
            f"Unsupported effort '{effort}' for model '{alias}'; "
            f"allowed: {', '.join(allowed_efforts)}"
        )
    return alias, effort


def cmd_set(
    project_root: Path,
    *,
    persona: str,
    model: str | None = None,
    effort: str | None = None,
    fallback: str | None = None,
    scope: str = "global",
    real_home: Path | None = None,
    provider: str | None = None,
    flag_model: str | None = None,
    flag_effort: str | None = None,
) -> int:
    """Set the persona override (model, effort, and optional fallback) in a scope."""
    _validate_scope(scope)
    _validate_persona_name(persona)
    alias, resolved_effort = _resolve_set_request(
        project_root,
        model=model,
        effort=effort,
        provider=provider,
        flag_model=flag_model,
        flag_effort=flag_effort,
        real_home=real_home,
    )

    def _mutate(layer: dict[str, Any]) -> None:
        overrides = layer.setdefault("overrides", {})
        if not isinstance(overrides, dict):
            raise PersonaConfigError(
                "Invalid 'overrides' section; expected JSON object"
            )
        entry: dict[str, Any] = {"model": alias, "effort": resolved_effort}
        if fallback is not None:
            entry["fallback_model"] = fallback
        overrides[persona] = entry

    _pc.locked_update_layer(project_root, scope, _mutate, real_home=real_home)
    print(f"Set {persona} -> {alias} ({resolved_effort}) in {scope} scope.")
    return 0


def cmd_reset(
    project_root: Path,
    *,
    persona: str | None = None,
    scope: str = "global",
    real_home: Path | None = None,
) -> int:
    """Clear one persona override or all overrides in target scope."""
    _validate_scope(scope)
    if persona is not None:
        _validate_persona_name(persona)

    def _mutate(layer: dict[str, Any]) -> None:
        if persona is None:
            layer["overrides"] = {}
            return
        overrides = layer.get("overrides")
        if isinstance(overrides, dict):
            overrides.pop(persona, None)

    _pc.locked_update_layer(project_root, scope, _mutate, real_home=real_home)
    target = persona if persona is not None else "all personas"
    print(f"Reset overrides for {target} in {scope} scope.")
    return 0


def cmd_low_quota(
    project_root: Path,
    action: str,
    *,
    hours: float = _pc.DEFAULT_LOW_QUOTA_HOURS,
    profile: str | None = None,
    now: datetime | None = None,
    real_home: Path | None = None,
) -> int:
    """Enable or disable profile-scoped low-quota mode in the global configuration layer."""
    if action not in ("on", "off"):
        raise PersonaConfigError(
            f"Invalid low-quota action '{action}'; expected 'on' or 'off'"
        )
    if action == "on" and hours <= 0:
        raise PersonaConfigError(f"Invalid --for duration '{hours}'; must be positive")

    resolved_profile = (
        profile.strip()
        if isinstance(profile, str) and profile.strip()
        else _detect_profile(project_root, real_home=real_home)
    )
    current_now = now if now is not None else datetime.now(timezone.utc)
    if current_now.tzinfo is None:
        current_now = current_now.replace(tzinfo=timezone.utc)
    else:
        current_now = current_now.astimezone(timezone.utc)

    def _mutate(layer: dict[str, Any]) -> None:
        low_quota = layer.setdefault("low_quota", {})
        if not isinstance(low_quota, dict):
            raise PersonaConfigError(
                "Invalid 'low_quota' section; expected JSON object"
            )
        if action == "on":
            expires_dt = current_now + timedelta(hours=hours)
            low_quota[resolved_profile] = {
                "enabled": True,
                "expires_at": expires_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        else:
            low_quota.pop(resolved_profile, None)

    _pc.locked_update_layer(project_root, "global", _mutate, real_home=real_home)
    if action == "on":
        print(f"Enabled low-quota mode for profile '{resolved_profile}' for {hours}h.")
    else:
        print(f"Disabled low-quota mode for profile '{resolved_profile}'.")
    return 0


def cmd_checkpoint(
    project_root: Path,
    *,
    turns: int,
    scope: str = "global",
    real_home: Path | None = None,
) -> int:
    """Set max_orchestrator_turns_before_checkpoint in target scope."""
    _validate_scope(scope)
    if turns < 1:
        raise PersonaConfigError(
            f"Invalid checkpoint turns '{turns}'; must be a positive integer"
        )

    def _mutate(layer: dict[str, Any]) -> None:
        policy = layer.setdefault("checkpoint_policy", {})
        if not isinstance(policy, dict):
            raise PersonaConfigError(
                "Invalid 'checkpoint_policy' section; expected JSON object"
            )
        policy["max_orchestrator_turns_before_checkpoint"] = turns

    _pc.locked_update_layer(project_root, scope, _mutate, real_home=real_home)
    print(f"Set max_orchestrator_turns_before_checkpoint={turns} in {scope} scope.")
    return 0


def cmd_limits(
    project_root: Path,
    *,
    task_review: int | None = None,
    fix: int | None = None,
    principal_review: int | None = None,
    cross_model_review: int | None = None,
    json_output: bool = False,
    scope: str = "global",
    real_home: Path | None = None,
) -> int:
    """Display or update the four independent pass limits."""
    updates: dict[str, int] = {}
    if task_review is not None:
        if type(task_review) is not int or task_review < 1:
            raise PersonaConfigError(
                f"Invalid max_task_review_passes '{task_review}'; "
                "must be a positive integer"
            )
        updates["max_task_review_passes"] = task_review
    if fix is not None:
        if type(fix) is not int or fix < 0:
            raise PersonaConfigError(
                f"Invalid max_fix_passes '{fix}'; must be a non-negative integer"
            )
        updates["max_fix_passes"] = fix
    if principal_review is not None:
        if type(principal_review) is not int or principal_review < 1:
            raise PersonaConfigError(
                f"Invalid max_principal_review_passes '{principal_review}'; "
                "must be a positive integer"
            )
        updates["max_principal_review_passes"] = principal_review
    if cross_model_review is not None:
        if type(cross_model_review) is not int or cross_model_review < 1:
            raise PersonaConfigError(
                f"Invalid max_cross_model_review_passes '{cross_model_review}'; "
                "must be a positive integer"
            )
        updates["max_cross_model_review_passes"] = cross_model_review

    if updates:
        if json_output:
            raise PersonaConfigError("Cannot combine --json with limit update flags")
        _validate_scope(scope)

        def _mutate(layer: dict[str, Any]) -> None:
            for key, val in updates.items():
                layer[key] = val

        _pc.locked_update_layer(project_root, scope, _mutate, real_home=real_home)
        if scope == "global":
            _warn_project_masks_global_limits(project_root, updates)
        summary = ", ".join(f"{k}={v}" for k, v in updates.items())
        print(f"Updated limits ({summary}) in {scope} scope.")
        return 0

    limits = _pc.resolve_review_limits(project_root, real_home=real_home)
    if json_output:
        print(json.dumps(asdict(limits), indent=2))
        return 0
    print("Pass limits:")
    for key in _ALL_LIMIT_KEYS:
        val = getattr(limits, key)
        src = limits.sources[key]
        print(f"  {key:<31} {val} ({src})")
    return 0


def cmd_limits_reset(
    project_root: Path,
    *,
    target: str = "all",
    scope: str = "global",
    real_home: Path | None = None,
) -> int:
    """Reset one or all pass limits in the target scope."""
    _validate_scope(scope)
    normalized = target or "all"
    if normalized != "all" and normalized not in _LIMIT_KEY_MAP:
        allowed = ", ".join((*_LIMIT_KEY_MAP, "all"))
        raise PersonaConfigError(
            f"Unknown limits reset target '{normalized}'; expected one of {allowed}"
        )
    keys = _ALL_LIMIT_KEYS if normalized == "all" else (_LIMIT_KEY_MAP[normalized],)
    target_path = _pc.config_path_for_scope(project_root, scope, real_home=real_home)
    if target_path.is_file():

        def _mutate(layer: dict[str, Any]) -> None:
            for key in keys:
                layer.pop(key, None)

        _pc.locked_update_layer(project_root, scope, _mutate, real_home=real_home)
    print(f"Reset limits ({normalized}) in {scope} scope.")
    return 0


def cmd_review_status(
    project_root: Path,
    *,
    json_output: bool = False,
    epic: str | None = None,
    real_home: Path | None = None,
) -> int:
    """Show resolved external review priority, providers, quota thresholds, and warnings.

    With `epic`, a folder below `.devtool/epic/`, the families come from its HLD and are listed with their sources.
    """
    critic = _load_critic_review_module()
    hld_text = ""
    if epic is not None:
        name = epic.rstrip("/")
        folder = project_root / ".devtool" / "epic" / name
        if name in ("", ".", "..") or "/" in name or not folder.is_dir():
            raise PersonaConfigError(f"no epic folder .devtool/epic/{epic}")
        hld_text = critic._hld_text(project_root, name)
    review_cfg = _pc.resolve_review_config(project_root, real_home=real_home)
    warnings = _pc.detect_legacy_warnings(project_root, real_home=real_home)
    payload = _serialize_review_config(project_root, review_cfg)
    payload["limits"] = asdict(review_cfg.limits)
    models = _pc.load_persona_config(project_root, real_home=real_home)["models"]
    design = critic.author_families(
        project_root, hld_text, code_review=False, real_home=real_home
    )
    cross_family_review = _cross_family_state_of(review_cfg, models, design.design)
    warnings.extend(
        _cross_family_review_warnings(
            cross_family_review,
            priority_has_known_family=_priority_has_known_family(review_cfg, models),
        )
    )
    payload["cross_family_review"] = cross_family_review
    if epic is not None:
        code = critic.author_families(
            project_root, hld_text, code_review=True, real_home=real_home
        )
        code_eligible = _cross_family_eligible(review_cfg, models, code.excluded)
        payload["cross_family_review"] = {
            **cross_family_review,
            "design_family_source": design.design_source,
            "excluded_families": _excluded_entries(design),
            "code_review": {
                "excluded_families": _excluded_entries(code),
                "eligible": code_eligible,
                "dropped_family": code.dropped,
            },
        }
    payload["critic"] = {**cross_family_review, "order_source": "provider_priority"}
    payload["warnings"] = warnings
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0

    _print_review_summary(project_root, review_cfg)
    _print_cross_family_review_line(cross_family_review)
    if epic is None:
        print(
            "design family from the architect binding; use --epic <epic_dir> for an epic"
        )
    else:
        _print_epic_families(design, code, code_eligible)
    print("\nQuota thresholds:")
    for key, val in review_cfg.quota_thresholds.items():
        src = review_cfg.sources.get(f"quota_thresholds.{key}", "kit")
        print(f"  {key:<24} {val} ({src})")
    if warnings:
        print("\nWarnings:")
        for w in warnings:
            print(f"  - {w}")
    return 0


def cmd_review_priority(
    project_root: Path,
    *,
    providers: Sequence[str],
    scope: str = "global",
    real_home: Path | None = None,
) -> int:
    """Update shared external review provider_priority in target scope."""
    _validate_scope(scope)
    items = [
        item.strip() for raw in providers for item in raw.split(",") if item.strip()
    ]
    validated = _pc._validate_review_priority(items)

    def _mutate(layer: dict[str, Any]) -> None:
        review = layer.setdefault("review", {})
        if not isinstance(review, dict):
            raise PersonaConfigError("Invalid 'review' section; expected JSON object")
        review["provider_priority"] = list(validated)

    _pc.locked_update_layer(project_root, scope, _mutate, real_home=real_home)
    if scope == "global":
        _warn_project_masks_global_review(project_root, priority=True)
    print(f"Set review.provider_priority={list(validated)} in {scope} scope.")
    return 0


def cmd_review_critic_priority(
    project_root: Path,
    *,
    entries: Sequence[str],
    reset: bool = False,
    scope: str = "global",
    real_home: Path | None = None,
) -> int:
    """Clear deprecated review.critic_priority (--reset) or fail closed with exit 2 (ADR 0002)."""
    _validate_scope(scope)
    if reset:
        if entries:
            print(
                "error: cannot combine critic-priority entries with --reset",
                file=sys.stderr,
            )
            return 2
        target_path = _pc.config_path_for_scope(
            project_root, scope, real_home=real_home
        )
        if target_path.is_file():

            def _clear(layer: dict[str, Any]) -> None:
                review = layer.get("review")
                if isinstance(review, dict):
                    review.pop("critic_priority", None)
                _prune_empty_review(layer)

            _pc.locked_update_layer(project_root, scope, _clear, real_home=real_home)
        print(f"Reset review.critic_priority in {scope} scope.")
        return 0
    print(
        "error: 'review.critic_priority' is retired under ADR 0002; cross-family routing "
        "partitions 'review.provider_priority' automatically. Configure priority with "
        "'dev-config review priority <providers>' or remove stale keys with "
        "'dev-config review critic-priority --reset'.",
        file=sys.stderr,
    )
    return 2


def _resolve_review_set_effort(
    project_root: Path,
    *,
    provider: str,
    model: str,
    effort: str | None,
    models: Mapping[str, Any],
    real_home: Path | None,
) -> str:
    if effort is not None and effort not in _pc.REVIEW_THINKING_LEVELS:
        raise PersonaConfigError(
            f"Invalid effort '{effort}' for review provider '{provider}'; "
            f"allowed: {', '.join(_pc.REVIEW_THINKING_LEVELS)}"
        )
    if model in models:
        alias_entry = models[model]
        alias_cli = str(alias_entry["cli"])
        if alias_cli != provider:
            raise PersonaConfigError(
                f"Review provider '{provider}' cannot use model alias '{model}' "
                f"(belongs to cli '{alias_cli}', expected '{provider}')"
            )
        alias_efforts = list(alias_entry["efforts"])
        if alias_efforts == ["none"]:
            if effort is not None and effort != "none":
                raise PersonaConfigError(
                    f"Unsupported effort '{effort}' for fixed-effort model alias "
                    f"'{model}'; allowed: none"
                )
            resolved_effort = "none"
        elif effort is not None:
            resolved_effort = effort
        else:
            current_eff = (
                _pc.resolve_review_config(project_root, real_home=real_home)
                .providers[provider]
                .effort
            )
            if current_eff in alias_efforts:
                resolved_effort = current_eff
            elif "high" in alias_efforts:
                resolved_effort = "high"
            else:
                resolved_effort = str(alias_efforts[0])
        _pc._resolve_review_provider_model(provider, model, resolved_effort, models)
        return resolved_effort

    if effort is not None:
        return effort
    return str(
        _pc.resolve_review_config(project_root, real_home=real_home)
        .providers[provider]
        .effort
    )


def cmd_review_set(
    project_root: Path,
    *,
    provider: str,
    model: str | None = None,
    effort: str | None = None,
    host: str | None = None,
    profile: str | None = None,
    scope: str = "global",
    real_home: Path | None = None,
) -> int:
    """Set model, effort, optional Ollama host, or optional agy profile for an external review provider."""
    _validate_scope(scope)
    if provider not in _pc.REVIEW_PROVIDERS:
        raise PersonaConfigError(
            f"Unknown review provider '{provider}'; "
            f"allowed: {', '.join(_pc.REVIEW_PROVIDERS)}"
        )
    if profile is not None:
        if provider != "agy":
            raise PersonaConfigError(
                f"--profile is only allowed for review provider 'agy', not '{provider}'"
            )
        _pc._validate_profile_name(profile.strip(), "review.providers.agy.profile")

    if model is None:
        if provider == "agy" and profile is not None:
            curr_agy = _pc.resolve_review_config(
                project_root, real_home=real_home
            ).providers["agy"]
            trimmed_model = curr_agy.model
            if effort is None:
                effort = curr_agy.effort
        else:
            raise PersonaConfigError(
                f"--model is required for review provider '{provider}'"
            )
    else:
        trimmed_model = model.strip()
        if not trimmed_model:
            raise PersonaConfigError(
                f"Invalid model '{model}' for review provider '{provider}'; "
                "must be a non-empty string"
            )
    if host is not None:
        if provider != "ollama":
            raise PersonaConfigError(
                f"--host is only allowed for review provider 'ollama', not '{provider}'"
            )
        if not _pc._is_valid_ollama_host(host):
            raise PersonaConfigError(
                f"Invalid host '{host}' in review.providers.ollama.host; "
                "must start with http:// or https://"
            )

    merged = _pc.load_persona_config(project_root, real_home=real_home)
    resolved_effort = _resolve_review_set_effort(
        project_root,
        provider=provider,
        model=trimmed_model,
        effort=effort,
        models=merged["models"],
        real_home=real_home,
    )

    def _mutate(layer: dict[str, Any]) -> None:
        review = layer.setdefault("review", {})
        if not isinstance(review, dict):
            raise PersonaConfigError("Invalid 'review' section; expected JSON object")
        providers = review.setdefault("providers", {})
        if not isinstance(providers, dict):
            raise PersonaConfigError(
                "Invalid 'review.providers' section; expected JSON object"
            )
        existing = providers.get(provider)
        entry: dict[str, Any] = {"model": trimmed_model, "effort": resolved_effort}
        if provider == "ollama":
            if host is not None:
                entry["host"] = host.strip()
            elif isinstance(existing, Mapping) and "host" in existing:
                entry["host"] = existing["host"]
        if provider == "agy":
            if profile is not None:
                entry["profile"] = profile.strip()
            elif isinstance(existing, Mapping) and "profile" in existing:
                entry["profile"] = existing["profile"]
        providers[provider] = entry

    _pc.locked_update_layer(project_root, scope, _mutate, real_home=real_home)
    if scope == "global":
        _warn_project_masks_global_review(project_root, provider=provider)
    host_suffix = f" host={host.strip()}" if host is not None else ""
    prof_suffix = f" profile={profile.strip()}" if profile is not None else ""
    print(
        f"Set review.providers.{provider} -> {trimmed_model} "
        f"(effort={resolved_effort}{host_suffix}{prof_suffix}) in {scope} scope."
    )
    return 0


def cmd_review_thresholds(
    project_root: Path,
    *,
    five_h: float | None = None,
    seven_d: float | None = None,
    kiro_frac: float | None = None,
    kiro_credits: float | None = None,
    argon: float | None = None,
    scope: str = "global",
    real_home: Path | None = None,
) -> int:
    """Update external review and dispatch quota thresholds in target scope."""
    _validate_scope(scope)
    raw_values = {
        "five_h": five_h,
        "seven_d": seven_d,
        "kiro_frac": kiro_frac,
        "kiro_credits": kiro_credits,
        "argon": argon,
    }
    updates = {
        key: raw_values[arg_name]
        for arg_name, key in _THRESHOLD_FLAG_MAP
        if raw_values[arg_name] is not None
    }
    if not updates:
        raise PersonaConfigError(
            "Specify at least one threshold flag "
            "(--5h, --7d, --kiro-frac, --kiro-credits, --argon)"
        )
    validated = _pc._validate_review_quota_thresholds(updates)

    def _mutate(layer: dict[str, Any]) -> None:
        review = layer.setdefault("review", {})
        if not isinstance(review, dict):
            raise PersonaConfigError("Invalid 'review' section; expected JSON object")
        thresholds = review.setdefault("quota_thresholds", {})
        if not isinstance(thresholds, dict):
            raise PersonaConfigError(
                "Invalid 'review.quota_thresholds' section; expected JSON object"
            )
        thresholds.update(validated)

    _pc.locked_update_layer(project_root, scope, _mutate, real_home=real_home)
    if scope == "global":
        _warn_project_masks_global_review(
            project_root, threshold_keys=tuple(validated.keys())
        )
    summary = ", ".join(f"{k}={v}" for k, v in validated.items())
    print(f"Updated review.quota_thresholds ({summary}) in {scope} scope.")
    return 0


def cmd_review_reset(
    project_root: Path,
    *,
    target: str = "all",
    scope: str = "global",
    real_home: Path | None = None,
) -> int:
    """Reset targeted external review overrides in a scope and prune empty dicts."""
    _validate_scope(scope)
    normalized = target or "all"
    valid_targets = (
        "priority",
        "providers",
        *_pc.REVIEW_PROVIDERS,
        "thresholds",
        "all",
    )
    if normalized not in valid_targets:
        raise PersonaConfigError(
            f"Unknown review reset target '{normalized}'; "
            f"expected one of {', '.join(valid_targets)}"
        )

    target_path = _pc.config_path_for_scope(project_root, scope, real_home=real_home)
    if target_path.is_file():

        def _mutate(layer: dict[str, Any]) -> None:
            if normalized == "all":
                layer.pop("review", None)
                return
            review = layer.get("review")
            if not isinstance(review, dict):
                return
            if normalized == "priority":
                review.pop("provider_priority", None)
            elif normalized == "providers":
                review.pop("providers", None)
            elif normalized == "thresholds":
                review.pop("quota_thresholds", None)
            else:
                provs = review.get("providers")
                if isinstance(provs, dict):
                    provs.pop(normalized, None)
            _prune_empty_review(layer)

        _pc.locked_update_layer(project_root, scope, _mutate, real_home=real_home)
    print(f"Reset review ({normalized}) in {scope} scope.")
    return 0


def _check_agy_pool_quota(
    project_root: Path,
    binding: PersonaBinding,
    thresholds: Mapping[str, float],
    *,
    fetcher: Callable[[str], dict[str, Any]] | None,
    resident_probe: Callable[[str], bool] | None,
    real_home: Path | None,
) -> tuple[bool, str, str | None, dict[str, str]]:
    pool_fetcher = fetcher if fetcher is not None else _pool.default_fetcher
    fetched_by_profile: dict[str, dict[str, Any]] = {}

    def _tracking_fetcher(profile: str) -> dict[str, Any]:
        data = dict(pool_fetcher(profile) or {})
        fetched_by_profile[profile] = data
        return data

    acq = _pool.acquire(
        {
            "repo": project_root.name,
            "epic": "quota-check",
            "task": binding.persona,
            "role": "orchestrator",
        },
        real_home=real_home,
        host_profile=_pool.detect_host_profile(),
        quota_pool=_pc.quota_pool_for(binding),
        thresholds=thresholds,
        fetcher=_tracking_fetcher,
        resident_probe=resident_probe,
        wait_seconds=0,
        dry_run=True,
        required_model=binding.model_id,
    )
    if acq.profile is not None:
        chosen = fetched_by_profile.get(acq.profile)
        if chosen is None:
            st = _pool.pool_status(real_home=real_home)
            for item in st.get("profiles", []):
                if item.get("profile") == acq.profile and isinstance(
                    item.get("quota"), Mapping
                ):
                    chosen = dict(item["quota"])
                    break
        if chosen is not None:
            _, q_line, warn = _evaluate_binding_quota(binding, chosen, thresholds)
            resets = _extract_quota_resets(binding, chosen)
            detail = (
                f"profile={acq.profile} ({q_line})"
                if q_line
                else f"profile={acq.profile}"
            )
            return True, detail, warn, resets
        return True, f"profile={acq.profile}", None, {}

    skip_desc = ", ".join(f"{k}:{v}" for k, v in acq.skipped.items())
    detail = f"{acq.reason} ({skip_desc})" if skip_desc else str(acq.reason)
    return False, detail, None, {}


_RESET_FIELD_KEYS: tuple[str, ...] = (
    "resets_at",
    "resetTime",
    "reset_time",
    "reset_after_seconds",
)


def _format_unix_utc_iso(ts: int) -> str | None:
    if ts <= 0:
        return None
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
    except (OSError, OverflowError, ValueError):
        return None


def _format_relative_seconds(seconds: float) -> str | None:
    whole = int(seconds)
    if whole <= 0:
        return None
    hours, rem = divmod(whole, 3600)
    mins = rem // 60
    if hours > 0:
        return f"{hours}h{mins}m"
    if mins > 0:
        return f"{mins}m"
    return f"{whole}s"


def _format_reset_value(raw: Any, *, is_relative_seconds: bool = False) -> str | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        if not text.isdigit():
            return text
        num = float(int(text))
    elif isinstance(raw, (int, float)):
        num = float(raw)
    else:
        return None
    if num <= 0:
        return None
    if not is_relative_seconds and num > 1_000_000_000:
        return _format_unix_utc_iso(int(num))
    return _format_relative_seconds(num)


def _extract_bucket_reset(bucket: Mapping[str, Any]) -> str | None:
    for key in _RESET_FIELD_KEYS:
        formatted = _format_reset_value(
            bucket.get(key),
            is_relative_seconds=(key == "reset_after_seconds"),
        )
        if formatted is not None:
            return formatted
    return None


def _extract_quota_resets(
    binding: PersonaBinding, quota_data: Mapping[str, Any]
) -> dict[str, str]:
    """Extract compact 5h and 7d reset timestamps or countdowns from a quota payload."""
    if not isinstance(quota_data, Mapping) or not quota_data:
        return {}
    pool = _pc.quota_pool_for(binding)
    if binding.cli == "claude":
        five_h_buckets: tuple[str, ...] = (
            "claude5h",
            "gemini5h",
            "five_hour",
            "five_h",
        )
        seven_d_buckets: tuple[str, ...] = (
            "claudeWeekly",
            "geminiWeekly",
            "weekly",
            "primary_window",
            "argonWeekly",
        )
    elif pool == "gemini5h":
        five_h_buckets = ("gemini5h", "claude5h", "five_hour", "five_h")
        seven_d_buckets = (
            "geminiWeekly",
            "argonWeekly",
            "claudeWeekly",
            "weekly",
            "primary_window",
        )
    else:
        five_h_buckets = ("gemini5h", "claude5h", "five_hour", "five_h")
        seven_d_buckets = (
            "argonWeekly",
            "geminiWeekly",
            "claudeWeekly",
            "weekly",
            "primary_window",
        )

    resets: dict[str, str] = {}
    val_5h: str | None = None
    for bucket_key in five_h_buckets:
        bucket = quota_data.get(bucket_key)
        if isinstance(bucket, Mapping):
            val_5h = _extract_bucket_reset(bucket)
            if val_5h is not None:
                break
    if val_5h is None:
        val_5h = _format_reset_value(quota_data.get("reset_5h"))
    if val_5h is not None:
        resets["5h"] = val_5h

    val_7d: str | None = None
    for bucket_key in seven_d_buckets:
        bucket = quota_data.get(bucket_key)
        if isinstance(bucket, Mapping):
            val_7d = _extract_bucket_reset(bucket)
            if val_7d is not None:
                break
    if val_7d is None:
        val_7d = _format_reset_value(quota_data.get("reset_weekly"))
    if val_7d is not None:
        resets["7d"] = val_7d

    return resets


def extract_cached_quota_snapshot(
    real_home: Path | None = None,
) -> dict[str, Any] | None:
    """Read cached quota telemetry read-only from `<real_home>/.devtool/state/.session_store.db`."""
    if real_home is not None:
        eff_home = Path(real_home)
    else:
        env_rh = os.environ.get("REAL_HOME", "").strip()
        if env_rh:
            eff_home = Path(
                env_rh.split("/antigravity_homes")[0]
                if "/antigravity_homes" in env_rh
                else env_rh
            )
        else:
            eff_home = _pc.get_real_home()

    db_path = eff_home / ".devtool" / "state" / ".session_store.db"
    if not db_path.is_file():
        return None

    con: sqlite3.Connection | None = None
    try:
        uri = f"{db_path.resolve().as_uri()}?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=0.05)
        cur = con.execute(
            "SELECT profile_hash, reset_5h, reset_weekly, fraction_5h, last_checked, is_active "
            "FROM session_store ORDER BY is_active DESC, last_checked DESC;"
        )
        rows = cur.fetchall()
    except (sqlite3.Error, OSError, ValueError):
        return None
    finally:
        if con is not None:
            with contextlib.suppress(sqlite3.Error):
                con.close()

    if not rows:
        return None

    try:
        fractions = [float(r[3]) for r in rows]
        reset_5h = int(rows[0][1])
        reset_weekly = int(rows[0][2])
        last_checked = int(rows[0][4])
    except (TypeError, ValueError):
        return None

    resets: dict[str, str] = {}
    iso_5h = _format_unix_utc_iso(reset_5h)
    if iso_5h is not None:
        resets["5h"] = iso_5h
    iso_7d = _format_unix_utc_iso(reset_weekly)
    if iso_7d is not None:
        resets["7d"] = iso_7d

    return {
        "records": len(rows),
        "active_records": sum(1 for r in rows if r[5]),
        "max_fraction_5h": round(max(fractions), 4),
        "min_fraction_5h": round(min(fractions), 4),
        "reset_5h": reset_5h,
        "reset_weekly": reset_weekly,
        "last_checked": last_checked,
        "resets": resets,
    }


def cmd_quota_check(
    project_root: Path,
    *,
    personas: Sequence[str] | None = None,
    json_output: bool = False,
    fetcher: Callable[[str], dict[str, Any]] | None = None,
    real_home: Path | None = None,
    resident_probe: Callable[[str], bool] | None = None,
) -> int:
    """Check quota sufficiency for resolved personas against quota_thresholds."""
    target_personas = tuple(personas) if personas is not None else PERSONAS
    for persona in target_personas:
        _validate_persona_name(persona)

    review_mod = _load_external_review_module()
    thresholds = _load_quota_thresholds(project_root, review_mod, real_home=real_home)
    if fetcher is not None:
        active_fetcher: Callable[[str], Mapping[str, Any]] = fetcher
    else:
        default_fn = review_mod._default_quota_fetcher
        try:
            sig = inspect.signature(default_fn)
            has_real_home = "real_home" in sig.parameters
        except (TypeError, ValueError):
            has_real_home = False
        active_fetcher = (
            functools.partial(default_fn, real_home=real_home)
            if has_real_home and real_home is not None
            else default_fn
        )
    pool_cfg = _pool.load_pool_config(real_home=real_home)
    has_pool = bool(pool_cfg["pool"])

    quota_cache: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []
    for persona in target_personas:
        binding = _pc.resolve_persona(persona, project_root, real_home=real_home)
        account: str | None = None
        if binding.cli == "agy" and has_pool:
            ok, quota_line, warning, resets = _check_agy_pool_quota(
                project_root,
                binding,
                thresholds,
                fetcher=fetcher,
                resident_probe=resident_probe,
                real_home=real_home,
            )
        else:
            if binding.cli not in quota_cache:
                try:
                    quota_cache[binding.cli] = dict(active_fetcher(binding.cli) or {})
                except Exception:
                    quota_cache[binding.cli] = {}
            cached = quota_cache[binding.cli]
            raw_acct = cached.get("email") or cached.get("account")
            if isinstance(raw_acct, str) and raw_acct.strip():
                account = raw_acct.strip()
            ok, quota_line, warning = _evaluate_binding_quota(
                binding,
                cached,
                thresholds,
            )
            resets = _extract_quota_resets(binding, cached)
        entry: dict[str, Any] = {
            "persona": persona,
            "cli": binding.cli,
            "alias": binding.alias,
            "sufficient": ok,
            "quota_line": quota_line,
            "resets": resets,
            "warning": warning,
        }
        if account is not None:
            entry["account"] = account
        results.append(entry)

    overall_sufficient = all(item["sufficient"] for item in results)
    examined_providers = sorted(
        {str(item["cli"]) for item in results if item.get("warning") != "quota_unknown"}
    )
    unexamined_providers = sorted(set(_pc.ALLOWED_CLIS) - set(examined_providers))
    if json_output:
        print(
            json.dumps(
                {
                    "sufficient": overall_sufficient,
                    "personas": results,
                    "examined_providers": examined_providers,
                    "unexamined_providers": unexamined_providers,
                },
                indent=2,
            )
        )
    else:
        for item in results:
            state = "OK" if item["sufficient"] else "INSUFFICIENT"
            detail = item["quota_line"] or item["warning"] or ""
            resets_map = item.get("resets")
            if isinstance(resets_map, Mapping) and resets_map:
                reset_parts = ", ".join(
                    f"{k.upper()}={v}" for k, v in resets_map.items()
                )
                detail = (
                    f"{detail}; resets: {reset_parts}"
                    if detail
                    else f"resets: {reset_parts}"
                )
            print(
                f"{item['persona']} ({item['cli']}/{item['alias']}): {state} [{detail}]"
            )
    return 0 if overall_sufficient else 2


def cmd_quota_check_review(
    project_root: Path,
    *,
    json_output: bool = False,
    real_home: Path | None = None,
) -> int:
    """Say for each provider of the review priority whether a review could start with it now.

    The answer comes from the preflight of the review runner, so like the start of a review it may
    renew a stored Claude login. Exit code 0 when at least one provider can run, else 2.
    """
    review_mod = _load_external_review_module()
    home = Path(_pc.get_real_home(real_home))
    config = review_mod.load_review_config(project_root, real_home=home)
    quota_cache: dict[tuple[str, str | None], dict[str, Any]] = {}
    providers: list[dict[str, Any]] = []
    for provider in config["provider_priority"]:
        args = argparse.Namespace(
            auto_quota=True,
            provider_priority=provider,
            cli=None,
            model=None,
            profile=None,
            thinking_level=None,
            epic_dir=None,
            doc=None,
            base=None,
            timeout=1800,
            strict_cross_family=False,
        )
        sufficient, ledger, _ = review_mod._preflight_has_eligible_candidate(
            root=project_root,
            args=args,
            kind="principal",
            real_home=home,
            quota_cache=quota_cache,
        )
        reasons: list[str] = []
        for entry in ledger:
            # Only the reason: the start of an entry can name a pool profile.
            reason = entry.partition("SKIPPED (")[2].removesuffix(")")
            # The text of a failed `agy` check is free and can hold a path with a profile name.
            if provider == "agy" and reason.startswith("quota check error"):
                reason = "quota check error"
            reasons.append(reason)
        providers.append(
            {
                "provider": provider,
                "sufficient": sufficient,
                "detail": "; ".join(dict.fromkeys(reasons)),
            }
        )
    overall = any(item["sufficient"] for item in providers)
    if json_output:
        print(json.dumps({"sufficient": overall, "providers": providers}, indent=2))
    else:
        for item in providers:
            state = "OK" if item["sufficient"] else f"INSUFFICIENT [{item['detail']}]"
            print(f"{item['provider']}: {state}")
    return 0 if overall else 2


def cmd_resolve(
    project_root: Path,
    *,
    persona: str,
    fmt: str = "json",
    mode: str = "write",
    real_home: Path | None = None,
) -> int:
    """Resolve one persona binding as JSON or shell-joined dispatch argv."""
    _validate_persona_name(persona)
    if fmt not in ("json", "argv"):
        raise PersonaConfigError(f"Invalid format '{fmt}'; expected 'json' or 'argv'")
    if mode not in ("read-only", "write"):
        raise PersonaConfigError(
            f"Invalid mode '{mode}'; expected 'read-only' or 'write'"
        )

    binding = _pc.resolve_persona(persona, project_root, real_home=real_home)
    headless_flags = (
        _pc.resolve_headless_flags(binding.cli, project_root, real_home=real_home)
        if binding.cli == "claude"
        else None
    )
    argv = _pc.build_dispatch_argv(binding, mode, headless_flags=headless_flags)
    if fmt == "argv":
        print(shlex.join(_box.printed_command(argv, mode)))
        return 0
    payload = asdict(binding)
    payload["argv"] = argv
    print(json.dumps(payload, indent=2))
    return 0


def cmd_profiles_list(
    project_root: Path,
    *,
    json_output: bool = False,
    real_home: Path | None = None,
) -> int:
    """List agy pool profiles, live leases, exhaustion state, and cached quota."""
    _ = project_root
    status = _pool.pool_status(real_home=real_home)
    if json_output:
        print(json.dumps(status, indent=2))
        return 0
    print(
        f"Pool state: {status['state']} (earliest_reset: {status['earliest_reset'] or 'none'})"
    )
    if not status["profiles"]:
        print("No profiles configured in agy pool.")
        return 0
    for entry in status["profiles"]:
        leases = entry["leased_by"]
        lease_str = (
            ", ".join(f"{l['epic']}/{l['task']}/slot {l['slot']}" for l in leases)
            if leases
            else "free"
        )
        ex_str = (
            "disabled"
            if int(entry["max_concurrent"]) <= 0
            else (
                f"exhausted({entry['exhausted_reason']} until {entry['exhausted_until']})"
                if entry["exhausted_until"]
                else "ok"
            )
        )
        shared_str = (
            ", allow_concurrent_ag_run=true"
            if entry.get("allow_concurrent_ag_run")
            else ""
        )
        print(
            f"  {entry['profile']} (priority={entry['priority']}, max_concurrent={entry['max_concurrent']}{shared_str}): "
            f"leases=[{lease_str}] status={ex_str}"
        )
    return 0


def cmd_profiles_add(
    project_root: Path,
    *,
    name: str,
    priority: int = 1,
    max_concurrent: int = _pool.DEFAULT_MAX_CONCURRENT,
    allow_concurrent_ag_run: bool | None = None,
    real_home: Path | None = None,
) -> int:
    """Add an existing isolated Antigravity profile directory to the global pool."""
    _ = project_root
    _pool.add_profile(
        name,
        priority=priority,
        max_concurrent=max_concurrent,
        allow_concurrent_ag_run=allow_concurrent_ag_run,
        real_home=real_home,
    )
    suffix = (
        f", allow_concurrent_ag_run={str(allow_concurrent_ag_run).lower()}"
        if allow_concurrent_ag_run is not None
        else ""
    )
    print(
        f"Added profile '{name}' (priority={priority}, max_concurrent={max_concurrent}{suffix})."
    )
    return 0


def cmd_profiles_set(
    project_root: Path,
    *,
    name: str | None = None,
    priority: int | None = None,
    max_concurrent: int | None = None,
    allow_concurrent_ag_run: bool | None = None,
    real_home: Path | None = None,
) -> int:
    """Update pool-wide or per-profile settings (priority, max_concurrent, cross-host concurrency)."""
    _ = project_root
    _pool.update_profile(
        name,
        priority=priority,
        max_concurrent=max_concurrent,
        allow_concurrent_ag_run=allow_concurrent_ag_run,
        real_home=real_home,
    )
    target = f"profile '{name}'" if name is not None else "pool default"
    parts: list[str] = []
    if priority is not None:
        parts.append(f"priority={priority}")
    if max_concurrent is not None:
        parts.append(f"max_concurrent={max_concurrent}")
    if allow_concurrent_ag_run is not None:
        parts.append(f"allow_concurrent_ag_run={str(allow_concurrent_ag_run).lower()}")
    detail = f" ({', '.join(parts)})" if parts else ""
    print(f"Updated {target}{detail}.")
    return 0


def cmd_profiles_remove(
    project_root: Path,
    *,
    name: str,
    real_home: Path | None = None,
) -> int:
    """Remove a profile from the global pool (refuses while a live lease is held)."""
    _ = project_root
    _pool.remove_profile(name, real_home=real_home)
    print(f"Removed profile '{name}' from pool.")
    return 0


def cmd_profiles_release(
    project_root: Path,
    *,
    name: str,
    force: bool = False,
    real_home: Path | None = None,
) -> int:
    """Release leases held on `name`, requiring --force when live leases exist."""
    _ = project_root
    released = _pool.release_profile_leases(name, force=force, real_home=real_home)
    print(f"Released {released} lease(s) on profile '{name}'.")
    return 0


def cmd_profiles_clear(
    project_root: Path,
    *,
    name: str | None = None,
    real_home: Path | None = None,
) -> int:
    """Clear exhaustion timestamps and cached quota for one or all pool profiles."""
    _ = project_root
    cleared = _pool.clear_exhausted(name, real_home=real_home)
    target = name if name is not None else f"{len(cleared)} profile(s)"
    print(f"Cleared exhaustion state for {target}.")
    return 0


def _discover_agy_profiles(
    *,
    loader: Callable[[str, Path], ModuleType] | None = None,
) -> list[str]:
    """Return the Antigravity profiles found by the discovery behind the check-quota skill."""
    load_mod = loader if loader is not None else _load_module_by_path
    return _pool.discover_agy_profiles(loader=load_mod)


def cmd_profiles_discover(
    project_root: Path,
    *,
    json_output: bool = False,
    discoverer: Callable[[], Sequence[str]] | None = None,
    host_profile: str | None = None,
    real_home: Path | None = None,
) -> int:
    """List discovered profiles that are not in the pool, without fetching quota or writing files."""
    _ = project_root
    find = discoverer if discoverer is not None else _discover_agy_profiles
    host = host_profile if host_profile is not None else _pool.detect_host_profile()
    in_pool = [
        str(item["profile"])
        for item in _pool.load_pool_config(real_home=real_home)["pool"]
    ]
    candidates = sorted({str(name) for name in find()} - set(in_pool))
    entries = [{"profile": name, "host": name == host} for name in candidates]
    if json_output:
        payload = {
            "candidates": entries,
            "in_pool": in_pool,
            "source": "agy_quota.get_all_profiles",
        }
        print(json.dumps(payload, indent=2))
        return 0
    if not entries:
        print("No profiles to add: every discovered profile is already in the pool.")
        return 0
    for item in entries:
        print(f"  {item['profile']}{' (host)' if item['host'] else ''}")
    print("Next steps:")
    print("  profiles probe <name>   check the quota of one candidate")
    print("  profiles add <name>     add the candidate to the pool")
    return 0


def _format_window_pct(fraction: float | None) -> str:
    return f"{fraction * 100:.1f}%" if fraction is not None else "unknown"


def _print_outside_pool_probe(result: Mapping[str, Any]) -> None:
    thresholds = result["thresholds"]
    verdict = result["verdict"]
    t_5h = thresholds["5h_min_fraction"] * 100
    t_7d = thresholds["7d_min_fraction"] * 100
    w_5h = _format_window_pct(result["windows"]["5h"])
    w_7d = _format_window_pct(result["windows"]["7d"])

    if result["quota_unknown"]:
        quota_state = "unknown (quota_unknown)"
    elif not verdict.sufficient:
        fail_parts = [
            f"{item['window']} {item['fraction'] * 100:.1f}% vs {item['threshold'] * 100:.1f}%"
            for item in verdict.failing
        ]
        quota_state = f"fail ({', '.join(fail_parts)})"
    elif not result["status_ok"]:
        quota_state = f"fail (status={result['status']})"
    else:
        quota_state = "pass"

    print(f"Probed '{result['profile']}' (not in the pool): status={result['status']}")
    print(
        f"  Quota: 5H={w_5h} (>= {t_5h:.1f}%), 7D={w_7d} (> {t_7d:.1f}%) -> {quota_state}"
    )
    if result["resident_process"]:
        res_text = (
            "yes (host profile)"
            if result["is_host"]
            else "yes (held by a running process)"
        )
    else:
        res_text = "no"
    print(f"  Resident process: {res_text}")
    if result["usable"]:
        print("  Verdict: usable")
        print(f"  Next step: /d3nexus:dev-config profiles add {result['profile']}")
        return
    reasons: list[str] = []
    if result["quota_unknown"]:
        reasons.append("quota unknown")
    if not result["status_ok"]:
        reasons.append(f"status={result['status']}")
    if not verdict.sufficient:
        reasons.append(
            ", ".join(f"{item['window']} below floor" for item in verdict.failing)
        )
    if result["resident_process"] and not result["is_host"]:
        reasons.append("held by resident process")
    print(f"  Verdict: not usable ({'; '.join(reasons)})")


def cmd_profiles_probe(
    project_root: Path,
    *,
    name: str | None = None,
    fetcher: Callable[[str], Mapping[str, Any]] | None = None,
    discoverer: Callable[[], Sequence[str]] | None = None,
    resident_probe: Callable[[str], bool] | None = None,
    host_profile: str | None = None,
    real_home: Path | None = None,
) -> int:
    """Probe pool profile(s) (refreshing cache) or test one discovered profile outside the pool."""
    if name is not None:
        _pool.validate_profile_name(name)
        cfg = _pool.load_pool_config(real_home=real_home)
        pool_names = [str(entry["profile"]) for entry in cfg["pool"]]
        if name not in pool_names:
            find = discoverer if discoverer is not None else _discover_agy_profiles
            result = _pool.probe_outside_pool(
                name,
                fetcher=fetcher,
                discoverer=find,
                resident_probe=resident_probe,
                thresholds=lambda: _load_quota_thresholds(
                    project_root, real_home=real_home
                ),
                host_profile=host_profile,
                real_home=real_home,
            )
            _print_outside_pool_probe(result)
            return 0

    probed = _pool.probe_profiles(name, fetcher=fetcher, real_home=real_home)
    for prof_name, quota in probed.items():
        status_val = quota.get("status", "unknown") if quota else "unknown"
        print(f"Probed '{prof_name}': status={status_val}")
    return 0


_DISPATCH_ROLES: tuple[str, ...] = ("orchestrator", "runner")


def _validate_dispatch_options(persona: str, mode: str, role: str, wait: float) -> None:
    _validate_persona_name(persona)
    if mode not in ("write", "read-only"):
        raise PersonaConfigError(
            f"Invalid mode '{mode}'; expected 'write' or 'read-only'"
        )
    if role not in _DISPATCH_ROLES:
        raise AgyPoolError(
            f"Invalid role '{role}'; expected 'orchestrator' or 'runner'"
        )
    if wait < 0:
        raise AgyPoolError(f"Invalid --wait '{wait}'; must be >= 0")


def cmd_dispatch(
    project_root: Path,
    *,
    persona: str,
    mode: str = "write",
    prompt_file: Path,
    cwd: Path,
    log: Path,
    epic: str | None = None,
    task: str | None = None,
    slot: int | None = None,
    role: str = "orchestrator",
    wait: float = 0.0,
    timeout_seconds: float | None = None,
    idle_timeout_seconds: float | None = None,
    min_free_disk_gb: float | None = None,
    real_home: Path | None = None,
    fetcher: Callable[[str], Mapping[str, Any]] | None = None,
    resident_probe: Callable[[str], bool] | None = None,
    launcher: Callable[..., Any] | None = None,
    preflight: Callable[[], int | bool] | None = None,
    extra_env: Mapping[str, str] | None = None,
    require_json: bool = False,
    allowed: Sequence[str] = (),
) -> int:
    """Resolve persona binding, dispatch through agy pool (or directly for other CLIs), and print JSON."""
    _validate_dispatch_options(persona, mode, role, wait)
    if not prompt_file.is_file():
        raise AgyPoolError(f"Prompt file does not exist: {prompt_file}")
    if not cwd.is_dir():
        raise AgyPoolError(f"Working directory does not exist: {cwd}")

    binding = _pc.resolve_persona(persona, project_root, real_home=real_home)
    guard = (
        _wr.checkout_guard(cwd, real_home=real_home)
        if mode == "write"
        else contextlib.nullcontext()
    )
    try:
        with guard:
            log.parent.mkdir(parents=True, exist_ok=True)
            return _run_dispatch(
                binding,
                mode,
                prompt_file=prompt_file,
                cwd=cwd,
                log=log,
                epic=epic,
                task=task,
                slot=slot,
                role=role,
                wait=wait,
                timeout_seconds=timeout_seconds,
                idle_timeout_seconds=idle_timeout_seconds,
                min_free_disk_gb=min_free_disk_gb,
                real_home=real_home,
                fetcher=fetcher,
                resident_probe=resident_probe,
                launcher=launcher,
                preflight=preflight,
                extra_env=extra_env,
                require_json=require_json,
                allowed=allowed,
            )
    except _wr.CheckoutBusy as exc:
        print(
            json.dumps(
                {
                    "status": "slot_busy",
                    "cwd": str(cwd.resolve()),
                    "reason": str(exc),
                },
                indent=2,
            )
        )
        return 1


def cmd_dispatch_print_env(cwd: Path, env_format: str = "json") -> int:
    """Print the worker env `dispatch` would launch with, as sorted JSON or `export` lines (#2100)."""
    if not cwd.is_dir():
        raise AgyPoolError(f"Working directory does not exist: {cwd}")
    env = _dispatch._isolate_launch_env(cwd, dict(os.environ))
    if env_format == "shell":
        for key in sorted(k for k in env if k.isidentifier()):
            print(f"export {key}={shlex.quote(env[key])}")
    else:
        print(json.dumps(env, indent=2, sort_keys=True))
    return 0


def _run_dispatch(
    binding: Any,
    mode: str,
    *,
    prompt_file: Path,
    cwd: Path,
    log: Path,
    epic: str | None,
    task: str | None,
    slot: int | None,
    role: str,
    wait: float,
    timeout_seconds: float | None = None,
    idle_timeout_seconds: float | None = None,
    min_free_disk_gb: float | None = None,
    real_home: Path | None = None,
    fetcher: Callable[[str], Mapping[str, Any]] | None,
    resident_probe: Callable[[str], bool] | None,
    launcher: Callable[..., Any] | None,
    preflight: Callable[[], int | bool] | None,
    extra_env: Mapping[str, str] | None,
    require_json: bool = False,
    allowed: Sequence[str] = (),
) -> int:
    owner = {
        "repo": cwd.resolve().name,
        "epic": epic or "",
        "task": task or "",
        "slot": slot,
        "role": role,
        "pid": os.getpid(),
        "host": socket.gethostname(),
    }
    res = _dispatch.run_on_pool(
        binding,
        mode,
        prompt_file=prompt_file,
        cwd=cwd,
        log=log,
        owner=owner,
        real_home=real_home,
        extra_env=extra_env,
        wait_seconds=wait,
        timeout_seconds=timeout_seconds,
        idle_timeout_seconds=idle_timeout_seconds,
        min_free_disk_gb=min_free_disk_gb,
        launcher=launcher,
        fetcher=fetcher,
        resident_probe=resident_probe,
        preflight=preflight,
        require_json=require_json,
        allowed=allowed,
    )
    print(json.dumps(asdict(res), indent=2))
    if res.status == "ok":
        return 0
    if res.status in ("no_profile", "quota_midrun"):
        return 2
    return 1


@dataclass(frozen=True)
class _WaveJob:
    """One validated item of a dispatch-wave jobs file."""

    slot: int
    task: str
    prompt_file: str
    cwd: str
    log: str


@dataclass
class _WaveChild:
    """One child `dispatch` process of a wave and what it produced."""

    job: _WaveJob
    proc: Any = None
    started_at: str | None = None
    started_mono: float = 0.0
    ended_at: str | None = None
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""


_WAVE_JOB_TEXT_KEYS = ("task", "prompt_file", "cwd", "log")
_WAVE_STDERR_TAIL_LINES = 20
_WAVE_STDERR_TAIL_CHARS = 2000
_WAVE_SERIAL_REASON = (
    "agy direct mode (empty profile pool): concurrent launches on one host profile fail"
)


def _wave_job_from_item(index: int, item: Any) -> _WaveJob:
    if not isinstance(item, dict):
        raise AgyPoolError(f"Jobs file item {index} must be a JSON object")
    slot = item.get("slot")
    if isinstance(slot, bool) or not isinstance(slot, int) or slot < 1:
        raise AgyPoolError(f"Jobs file item {index}: 'slot' must be an integer >= 1")
    for key in _WAVE_JOB_TEXT_KEYS:
        value = item.get(key)
        if not isinstance(value, str) or not value.strip():
            raise AgyPoolError(
                f"Jobs file item {index}: '{key}' must be a non-empty string"
            )
    return _WaveJob(
        slot=slot,
        task=item["task"],
        prompt_file=item["prompt_file"],
        cwd=item["cwd"],
        log=item["log"],
    )


def _reject_repeats(label: str, values: Sequence[Any]) -> None:
    seen: set[Any] = set()
    for value in values:
        if value in seen:
            raise AgyPoolError(f"Jobs file repeats {label} '{value}'")
        seen.add(value)


def _load_wave_jobs(jobs_file: Path) -> list[_WaveJob]:
    """Read and fully validate a jobs file; return its jobs ordered by slot."""
    try:
        raw = json.loads(jobs_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise AgyPoolError(f"Cannot read jobs file {jobs_file}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise AgyPoolError(f"Jobs file {jobs_file} is not valid JSON: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise AgyPoolError("Jobs file must be a non-empty JSON array")
    jobs = [_wave_job_from_item(index, item) for index, item in enumerate(raw)]
    _reject_repeats("slot", [job.slot for job in jobs])
    _reject_repeats("cwd", [os.path.realpath(job.cwd) for job in jobs])
    _reject_repeats("log", [os.path.realpath(job.log) for job in jobs])
    for job in jobs:
        if not Path(job.prompt_file).is_file():
            raise AgyPoolError(f"prompt_file does not exist: {job.prompt_file}")
        if not Path(job.cwd).is_dir():
            raise AgyPoolError(f"cwd is not a directory: {job.cwd}")
    return sorted(jobs, key=lambda job: job.slot)


def _wave_child_argv(
    project_root: Path | None,
    job: _WaveJob,
    *,
    persona: str,
    mode: str,
    epic: str | None,
    role: str,
    wait: float,
    timeout_seconds: float | None = None,
    idle_timeout_seconds: float | None = None,
    min_free_disk_gb: float | None = None,
    require_json: bool = False,
    allowed: Sequence[str] = (),
) -> list[str]:
    """Build the argv of the existing `dispatch` subcommand for one job.

    `--project-root` is forwarded only when the caller gave one; without it `dispatch`
    reads the persona layers from the job's own `--cwd`.
    """
    argv = [sys.executable, str(_SCRIPTS_DIR / "dev_config.py")]
    if project_root is not None:
        argv += ["--project-root", str(project_root)]
    argv += [
        "dispatch",
        "--persona",
        persona,
        "--mode",
        mode,
        "--prompt-file",
        job.prompt_file,
        "--cwd",
        job.cwd,
        "--log",
        job.log,
    ]
    if epic is not None:
        argv += ["--epic", epic]
    argv += [
        "--task",
        job.task,
        "--slot",
        str(job.slot),
        "--role",
        role,
        "--wait",
        str(wait),
    ]
    if timeout_seconds is not None:
        argv += ["--timeout", str(timeout_seconds)]
    if idle_timeout_seconds is not None:
        argv += ["--idle-timeout", str(idle_timeout_seconds)]
    if min_free_disk_gb is not None:
        argv += ["--min-free-disk", str(min_free_disk_gb)]
    if require_json:
        argv.append("--require-json")
    for pattern in allowed:
        argv.append(f"--allowed={pattern}")  # one argument: a leading `-` is no option
    return argv


def _spawn_wave_child(argv: Sequence[str]) -> subprocess.Popen[str]:
    return subprocess.Popen(
        list(argv),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )


def _wave_concurrency(
    project_root: Path | None,
    jobs: Sequence[_WaveJob],
    persona: str,
    real_home: Path | None,
) -> tuple[str, str | None]:
    """Return ("parallel", None), or ("serial", reason) when direct agy cannot run two launches.

    Each job's persona is resolved from the root its child will use: the explicit
    `project_root`, else the job's own cwd (as plain `dispatch` does).
    """
    uses_agy = any(
        _pc.resolve_persona(
            persona,
            project_root if project_root is not None else Path(job.cwd).resolve(),
            real_home=real_home,
        ).cli
        == "agy"
        for job in jobs
    )
    if uses_agy and not _pool.load_pool_config(real_home=real_home)["pool"]:
        return "serial", _WAVE_SERIAL_REASON
    return "parallel", None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _announce_wave_child(child: _WaveChild) -> None:
    """Write the one line that says a slot's worker has ended, so the caller can act before the wave does.

    The line is advisory: a stderr that cannot be written to never fails the wave.
    """
    status = "launch_failed"
    if child.proc is not None:
        result = _parse_child_result(child.stdout)
        raw = result.get("status") if result else None
        status = raw if isinstance(raw, str) and raw else "unknown"
    elapsed = int(time.monotonic() - child.started_mono)
    line = (
        f"[dispatch-wave] slot={child.job.slot} task={child.job.task} "
        f"exit={child.exit_code} status={status} elapsed={elapsed}s log={child.job.log}\n"
    )
    with contextlib.suppress(OSError, ValueError):
        sys.stderr.write(line)
        sys.stderr.flush()


def _start_wave_child(
    child: _WaveChild,
    argv: Sequence[str],
    spawn: Callable[[Sequence[str]], Any],
    stop: threading.Event,
) -> None:
    child.started_at = _utc_now()
    child.started_mono = time.monotonic()
    try:
        child.proc = spawn(argv)
    except OSError as exc:
        child.ended_at = _utc_now()
        child.exit_code = 1
        child.stderr = f"Failed to launch dispatch: {exc}"
        _announce_wave_child(child)
        return
    if stop.is_set():  # a signal landed while this child was being spawned
        child.proc.terminate()


def _reap_wave_child(child: _WaveChild) -> None:
    if child.proc is None:
        return
    out, err = child.proc.communicate()
    child.ended_at = _utc_now()
    child.exit_code = int(child.proc.returncode or 0)
    child.stdout, child.stderr = str(out or ""), str(err or "")
    _announce_wave_child(child)


@contextlib.contextmanager
def _forward_termination(
    children: Sequence[_WaveChild], stop: threading.Event
) -> Iterator[None]:
    """On SIGINT/SIGTERM, flag the wave as stopped and SIGTERM every live child."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def handler(signum: int, _frame: FrameType | None) -> None:
        stop.set()
        for child in children:
            if child.proc is not None and child.proc.poll() is None:
                with contextlib.suppress(OSError):
                    child.proc.terminate()

    previous = {
        sig: signal.signal(sig, handler) for sig in (signal.SIGINT, signal.SIGTERM)
    }
    try:
        yield
    finally:
        for sig, old in previous.items():
            signal.signal(sig, old if old is not None else signal.SIG_DFL)


def _run_wave_children(
    children: Sequence[_WaveChild],
    argv_for: Callable[[_WaveJob], list[str]],
    *,
    parallel: bool,
    spawn: Callable[[Sequence[str]], Any],
) -> bool:
    """Run every child, all started before any is waited on when `parallel`; True if interrupted."""
    stop = threading.Event()
    reapers: list[threading.Thread] = []
    with _forward_termination(children, stop):
        for child in children:
            if stop.is_set():
                break
            _start_wave_child(child, argv_for(child.job), spawn, stop)
            if parallel:
                reaper = threading.Thread(
                    target=_reap_wave_child, args=(child,), daemon=True
                )
                reaper.start()
                reapers.append(reaper)
            else:
                _reap_wave_child(child)
        for reaper in reapers:
            reaper.join()
    return stop.is_set()


def _parse_child_result(stdout: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(stdout)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _wave_child_report(child: _WaveChild) -> dict[str, Any]:
    tail = "\n".join(child.stderr.splitlines()[-_WAVE_STDERR_TAIL_LINES:])
    return {
        "slot": child.job.slot,
        "task": child.job.task,
        "exit_code": child.exit_code,
        "started_at": child.started_at,
        "ended_at": child.ended_at,
        "result": _parse_child_result(child.stdout),
        "stderr_tail": tail[-_WAVE_STDERR_TAIL_CHARS:],
    }


def _wave_exit_code(children: Sequence[_WaveChild], interrupted: bool) -> int:
    codes = [child.exit_code for child in children]
    if not interrupted and all(code == 0 for code in codes):
        return 0
    return 2 if 2 in codes else 1


def cmd_dispatch_wave(
    project_root: Path | None,
    *,
    persona: str,
    mode: str = "write",
    jobs_file: Path,
    epic: str | None = None,
    wave: int | None = None,
    role: str = "orchestrator",
    wait: float = 0.0,
    timeout_seconds: float | None = None,
    idle_timeout_seconds: float | None = None,
    min_free_disk_gb: float | None = None,
    real_home: Path | None = None,
    spawn: Callable[[Sequence[str]], Any] | None = None,
    require_json: bool = False,
    allowed: Sequence[str] = (),
) -> int:
    """Run the jobs of one wave as child `dispatch` processes at the same time and print one JSON report.

    `project_root` is the caller's explicit `--project-root` or None (each job then resolves
    its persona from its own cwd, exactly like `dispatch`). Exit 0 when every child exits 0,
    2 when any exits 2 (quota), otherwise 1.
    """
    _validate_dispatch_options(persona, mode, role, wait)
    jobs = _load_wave_jobs(jobs_file)
    concurrency, reason = _wave_concurrency(project_root, jobs, persona, real_home)
    if mode == "write":
        disk = _load_wave_disk_module().check_wave_disk([Path(job.cwd) for job in jobs])
        if disk.status == "BLOCK":
            print(
                json.dumps(
                    {
                        "epic": epic,
                        "wave": wave,
                        "status": "low_disk",
                        "reason": disk.message,
                        "results": [],
                    },
                    indent=2,
                )
            )
            return 1
        if disk.status == "WARN":
            print(disk.message, file=sys.stderr)

    children = [_WaveChild(job) for job in jobs]
    started = time.monotonic()
    interrupted = _run_wave_children(
        children,
        lambda job: _wave_child_argv(
            project_root,
            job,
            persona=persona,
            mode=mode,
            epic=epic,
            role=role,
            wait=wait,
            timeout_seconds=timeout_seconds,
            idle_timeout_seconds=idle_timeout_seconds,
            min_free_disk_gb=min_free_disk_gb,
            require_json=require_json,
            allowed=allowed,
        ),
        parallel=concurrency == "parallel",
        spawn=spawn or _spawn_wave_child,
    )
    launched = [child for child in children if child.started_at is not None]
    print(
        json.dumps(
            {
                "epic": epic,
                "wave": wave,
                "concurrency": concurrency,
                "concurrency_reason": reason,
                "interrupted": interrupted,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "results": [_wave_child_report(child) for child in launched],
            },
            indent=2,
        )
    )
    return _wave_exit_code(launched, interrupted)


def _normalize_argv(argv: Sequence[str]) -> list[str]:
    tokens = list(argv)
    normalized: list[str] = []
    has_subcommand = False
    skip_next = False
    for tok in tokens:
        if skip_next:
            normalized.append(tok)
            skip_next = False
            continue
        if tok == "--provider":
            normalized.append(tok)
            skip_next = True
            continue
        if tok in _SUBCOMMANDS:
            has_subcommand = True
        if tok == "--models":
            normalized.append("models")
        elif tok == "--low-quota":
            normalized.append("low-quota")
        else:
            normalized.append(tok)
    return tokens if has_subcommand else normalized


def _add_top_level_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--project-root",
        type=Path,
        default=None,
        help="Repository root (defaults to current working directory).",
    )
    parser.add_argument(
        "--provider",
        default=None,
        help="Bind all personas to one provider's preset (agy, claude, codex).",
    )
    parser.add_argument(
        "--scope",
        default=argparse.SUPPRESS,
        help="Target configuration layer ('global' or 'project'; default: global).",
    )


def _build_parser() -> _DevConfigParser:
    parser = _DevConfigParser(prog="dev_config.py")
    _add_top_level_options(parser)
    sub = parser.add_subparsers(
        dest="command", required=False, parser_class=_DevConfigParser
    )

    p_status = sub.add_parser(
        "status", help="Show resolved persona bindings and warnings."
    )
    p_status.add_argument("--json", action="store_true")

    p_models = sub.add_parser("models", help="Inspect or modify the model catalogue.")
    p_models.add_argument("--persona", default=None)
    p_models.add_argument("--json", action="store_true")
    models_sub = p_models.add_subparsers(
        dest="models_action", parser_class=_DevConfigParser
    )

    p_madd = models_sub.add_parser("add", help="Add or replace a model alias.")
    p_madd.add_argument("alias")
    p_madd.add_argument("--cli", required=True)
    p_madd.add_argument("--id", required=True, dest="model_id")
    p_madd.add_argument("--efforts", default="none")
    p_madd.add_argument("--quota-pool", default=None)
    p_madd.add_argument("--family", default=None)
    p_madd.add_argument("--scope", default=argparse.SUPPRESS)

    p_mrm = models_sub.add_parser("remove", help="Remove a model alias from a layer.")
    p_mrm.add_argument("alias")
    p_mrm.add_argument("--scope", default=argparse.SUPPRESS)

    p_preset = sub.add_parser("preset", help="Select active preset.")
    p_preset.add_argument("name")
    p_preset.add_argument("--scope", default=argparse.SUPPRESS)

    p_set = sub.add_parser("set", help="Override a persona model and effort.")
    p_set.add_argument("persona")
    p_set.add_argument("model", nargs="?", default=None)
    p_set.add_argument("effort", nargs="?", default=None)
    p_set.add_argument("--provider", dest="set_provider", default=None)
    p_set.add_argument("--model", dest="flag_model", default=None)
    p_set.add_argument("--effort", dest="flag_effort", default=None)
    p_set.add_argument("--fallback", default=None)
    p_set.add_argument("--scope", default=argparse.SUPPRESS)

    p_reset = sub.add_parser("reset", help="Clear persona overrides.")
    p_reset.add_argument("persona", nargs="?", default=None)
    p_reset.add_argument("--scope", default=argparse.SUPPRESS)

    p_lq = sub.add_parser("low-quota", help="Toggle profile-scoped low-quota mode.")
    p_lq.add_argument("action")
    p_lq.add_argument(
        "--for", dest="hours", type=float, default=_pc.DEFAULT_LOW_QUOTA_HOURS
    )
    p_lq.add_argument("--profile", default=None)

    p_cp = sub.add_parser(
        "checkpoint", help="Configure turn budget between checkpoints."
    )
    p_cp.add_argument("--turns", type=int, required=True)
    p_cp.add_argument("--scope", default=argparse.SUPPRESS)

    p_limits = sub.add_parser("limits", help="Inspect, update, or reset pass limits.")
    p_limits.add_argument("--json", action="store_true")
    p_limits.add_argument("--task-review", type=int, default=None)
    p_limits.add_argument("--fix", type=int, default=None)
    p_limits.add_argument("--principal-review", type=int, default=None)
    p_limits.add_argument("--cross-model-review", type=int, default=None)
    p_limits.add_argument("--scope", default=argparse.SUPPRESS)
    limits_sub = p_limits.add_subparsers(
        dest="limits_action", parser_class=_DevConfigParser
    )
    p_lreset = limits_sub.add_parser("reset", help="Reset pass limits in a scope.")
    p_lreset.add_argument("limits_target", nargs="?", default="all")
    p_lreset.add_argument("--scope", default=argparse.SUPPRESS)

    p_review = sub.add_parser(
        "review", help="Inspect or configure external review settings."
    )
    p_review.add_argument("--json", action="store_true")
    p_review.add_argument(
        "--epic", default=None, help="Epic folder below .devtool/epic/."
    )
    review_sub = p_review.add_subparsers(
        dest="review_action", parser_class=_DevConfigParser
    )

    p_rstatus = review_sub.add_parser(
        "status", help="Show resolved external review settings."
    )
    p_rstatus.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    p_rstatus.add_argument(
        "--epic", default=argparse.SUPPRESS, help="Epic folder below .devtool/epic/."
    )

    p_rprio = review_sub.add_parser(
        "priority", help="Set shared external review provider priority."
    )
    p_rprio.add_argument("review_providers", nargs="+")
    p_rprio.add_argument("--scope", default=argparse.SUPPRESS)

    p_rcrit = review_sub.add_parser(
        "critic-priority",
        help="Retired under ADR 0002; only --reset is supported to clear legacy review.critic_priority.",
    )
    p_rcrit.add_argument("critic_entries", nargs="*")
    p_rcrit.add_argument("--reset", dest="critic_reset", action="store_true")
    p_rcrit.add_argument("--scope", default=argparse.SUPPRESS)

    p_rset = review_sub.add_parser(
        "set",
        help="Set model, effort, Ollama host, or agy profile for a review provider.",
    )
    p_rset.add_argument("review_provider")
    p_rset.add_argument("--model", dest="review_model", default=None)
    p_rset.add_argument("--effort", dest="review_effort", default=None)
    p_rset.add_argument("--host", dest="review_host", default=None)
    p_rset.add_argument("--profile", dest="review_profile", default=None)
    p_rset.add_argument("--scope", default=argparse.SUPPRESS)

    p_rth = review_sub.add_parser(
        "thresholds", help="Set external review and dispatch quota thresholds."
    )
    p_rth.add_argument("--5h", dest="five_h", type=float, default=None)
    p_rth.add_argument("--7d", dest="seven_d", type=float, default=None)
    p_rth.add_argument("--kiro-frac", dest="kiro_frac", type=float, default=None)
    p_rth.add_argument("--kiro-credits", dest="kiro_credits", type=float, default=None)
    p_rth.add_argument("--argon", dest="argon", type=float, default=None)
    p_rth.add_argument("--scope", default=argparse.SUPPRESS)

    p_rreset = review_sub.add_parser(
        "reset", help="Reset external review overrides in a scope."
    )
    p_rreset.add_argument("review_target", nargs="?", default="all")
    p_rreset.add_argument("--scope", default=argparse.SUPPRESS)

    p_qc = sub.add_parser("quota-check", help="Evaluate quota gate for personas.")
    p_qc.add_argument("--personas", default=None)
    p_qc.add_argument("--json", action="store_true")
    p_qc.add_argument(
        "--review",
        action="store_true",
        help=(
            "Check the providers of review.provider_priority instead of the personas. "
            "Like the start of a review, it may renew a stored Claude login that is about to end."
        ),
    )

    p_res = sub.add_parser("resolve", help="Resolve persona binding or dispatch argv.")
    p_res.add_argument("persona")
    p_res.add_argument("--format", dest="fmt", default="json")
    p_res.add_argument("--mode", default="write")

    p_profiles = sub.add_parser(
        "profiles", help="Manage the global agy profile pool and leases."
    )
    profiles_sub = p_profiles.add_subparsers(
        dest="profiles_action",
        parser_class=_DevConfigParser,
    )
    p_plist = profiles_sub.add_parser(
        "list", help="List pool profiles, leases, and exhaustion state."
    )
    p_plist.add_argument("--json", action="store_true")

    p_padd = profiles_sub.add_parser(
        "add", help="Add an Antigravity profile to the pool."
    )
    p_padd.add_argument("name")
    p_padd.add_argument("--priority", type=int, default=1)
    p_padd.add_argument(
        "--max-concurrent", type=int, default=_pool.DEFAULT_MAX_CONCURRENT
    )
    p_padd.add_argument(
        "--allow-concurrent-ag-run",
        "--shared",
        dest="allow_concurrent_ag_run",
        action="store_true",
        default=None,
        help="Allow up to max_concurrent leases and IDE coexistence from any host profile.",
    )

    p_pset = profiles_sub.add_parser(
        "set",
        help="Update a pool profile or pool default (--all) without disturbing live leases.",
    )
    p_pset.add_argument("name", nargs="?", default=None)
    p_pset.add_argument("--all", dest="update_all", action="store_true")
    p_pset.add_argument("--priority", type=int, default=None)
    p_pset.add_argument("--max-concurrent", type=int, default=None)
    p_pset_mode = p_pset.add_mutually_exclusive_group()
    p_pset_mode.add_argument(
        "--allow-concurrent-ag-run",
        "--shared",
        dest="allow_concurrent_ag_run",
        action="store_true",
        default=None,
        help="Allow concurrent ag_run CLI leases alongside IDE across all host profiles.",
    )
    p_pset_mode.add_argument(
        "--exclusive",
        dest="allow_concurrent_ag_run",
        action="store_false",
        help="Require exclusive single-lease ag_run with resident process guard.",
    )

    p_prm = profiles_sub.add_parser("remove", help="Remove a profile from the pool.")
    p_prm.add_argument("name")

    p_prel = profiles_sub.add_parser(
        "release", help="Release leases held on a profile."
    )
    p_prel.add_argument("name")
    p_prel.add_argument("--force", action="store_true")

    p_pclr = profiles_sub.add_parser(
        "clear", help="Clear exhaustion state for a profile or all."
    )
    p_pclr.add_argument("name", nargs="?", default=None)

    p_pprb = profiles_sub.add_parser(
        "probe",
        help="Probe pool profiles (refresh cache) or test one discovered profile outside the pool.",
    )
    p_pprb.add_argument(
        "name",
        nargs="?",
        default=None,
        help="Optional pool or discovered profile name.",
    )

    p_pdisc = profiles_sub.add_parser(
        "discover", help="List discovered profiles that could be added to the pool."
    )
    p_pdisc.add_argument("--json", action="store_true")

    p_disp = sub.add_parser(
        "dispatch", help="Dispatch a persona task through the agy pool."
    )
    p_disp.add_argument("--persona")
    p_disp.add_argument("--mode", default="write")
    p_disp.add_argument("--prompt-file", type=Path)
    p_disp.add_argument("--cwd", type=Path)
    p_disp.add_argument("--log", type=Path)
    p_disp.add_argument("--epic", default=None)
    p_disp.add_argument("--task", default=None)
    p_disp.add_argument("--slot", type=int, default=None)
    p_disp.add_argument(
        "--role",
        default="orchestrator",
        choices=_DISPATCH_ROLES,
        help="Caller governance role (default: orchestrator)",
    )
    p_disp.add_argument(
        "--print-env",
        action="store_true",
        help=(
            "Print the isolated worker environment a dispatch would launch with "
            "and exit; --persona, --prompt-file and --log become optional and "
            "--cwd defaults to the current directory."
        ),
    )
    p_disp.add_argument(
        "--env-format",
        choices=("json", "shell"),
        default="json",
        help="Output format for --print-env (default: json).",
    )
    p_disp.add_argument(
        "--wait",
        type=float,
        default=0.0,
        help=(
            "Maximum seconds to wait for an available agy pool profile lease or "
            "direct-agy host lock (queue wait only; does NOT limit worker execution "
            "runtime — use --timeout for execution time)."
        ),
    )
    p_disp.add_argument(
        "--timeout",
        dest="timeout_seconds",
        type=float,
        default=None,
        help="Optional wall-clock timeout in seconds for the dispatched child.",
    )
    p_disp.add_argument(
        "--idle-timeout",
        dest="idle_timeout_seconds",
        type=float,
        default=None,
        help="Optional idle-stall timeout in seconds (0 disables; defaults to D3NEXUS_IDLE_TIMEOUT_SECONDS).",
    )
    p_disp.add_argument(
        "--min-free-disk",
        dest="min_free_disk_gb",
        type=float,
        default=None,
        help=(
            "Minimum free disk space in GiB required before and during worker "
            "execution (0 disables; defaults to D3NEXUS_DISPATCH_MIN_FREE_DISK_GB)."
        ),
    )
    p_disp.add_argument(
        "--require-json",
        action="store_true",
        help="An answer without a JSON object is reported as `no_summary`.",
    )
    p_disp.add_argument(
        "--allowed",
        action="append",
        metavar="GLOB",
        help=(
            "A path or glob that a write-mode worker may change; repeat it for more. "
            "It replaces the Allowed files of the task file."
        ),
    )

    p_wave = sub.add_parser(
        "dispatch-wave",
        help="Dispatch every job of one wave at the same time (child dispatch processes).",
    )
    p_wave.add_argument("--persona", required=True)
    p_wave.add_argument("--mode", default="write")
    p_wave.add_argument("--jobs-file", type=Path, required=True)
    p_wave.add_argument("--epic", default=None)
    p_wave.add_argument("--wave", type=int, default=None)
    p_wave.add_argument(
        "--role",
        default="orchestrator",
        choices=_DISPATCH_ROLES,
        help="Caller governance role (default: orchestrator)",
    )
    p_wave.add_argument(
        "--wait",
        type=float,
        default=0.0,
        help=(
            "Maximum seconds to wait for an available agy pool profile lease or "
            "direct-agy host lock forwarded to each child dispatch (queue wait only; "
            "does NOT limit worker execution runtime — use --timeout for execution time)."
        ),
    )
    p_wave.add_argument(
        "--timeout",
        dest="timeout_seconds",
        type=float,
        default=None,
        help="Optional wall-clock timeout in seconds forwarded to each child dispatch.",
    )
    p_wave.add_argument(
        "--idle-timeout",
        dest="idle_timeout_seconds",
        type=float,
        default=None,
        help="Optional idle-stall timeout in seconds forwarded to each child dispatch.",
    )
    p_wave.add_argument(
        "--min-free-disk",
        dest="min_free_disk_gb",
        type=float,
        default=None,
        help=(
            "Minimum free disk space in GiB forwarded to each child dispatch "
            "(0 disables; defaults to D3NEXUS_DISPATCH_MIN_FREE_DISK_GB)."
        ),
    )
    p_wave.add_argument(
        "--require-json",
        action="store_true",
        help="An answer without a JSON object is reported as `no_summary`.",
    )
    p_wave.add_argument(
        "--allowed",
        action="append",
        metavar="GLOB",
        help=(
            "A path or glob that a write-mode worker may change; repeat it for more. "
            "It replaces the Allowed files of the task file."
        ),
    )

    return parser


def _dispatch_args(args: argparse.Namespace, project_root: Path) -> int:
    cmd = args.command
    if getattr(args, "provider", None) is not None:
        if cmd is not None:
            raise PersonaConfigError(
                f"Cannot combine --provider with subcommand '{cmd}'"
            )
        return cmd_provider(
            project_root,
            provider=args.provider,
            scope=getattr(args, "scope", "global"),
        )

    scope = getattr(args, "scope", "global")
    limits_has_flags = cmd == "limits" and any(
        getattr(args, field, None) is not None
        for field in ("task_review", "fix", "principal_review", "cross_model_review")
    )
    limits_mutating = cmd == "limits" and (
        args.limits_action == "reset" or limits_has_flags
    )
    review_mutating = cmd == "review" and args.review_action in (
        "priority",
        "critic-priority",
        "set",
        "thresholds",
        "reset",
    )
    scoped = (
        cmd in ("preset", "set", "reset", "checkpoint")
        or (cmd == "models" and args.models_action in ("add", "remove"))
        or limits_mutating
        or review_mutating
    )
    if hasattr(args, "scope") and not scoped:
        raise PersonaConfigError(f"Subcommand '{cmd}' does not accept --scope")

    if cmd == "status":
        return cmd_status(project_root, json_output=bool(args.json))
    if cmd == "models":
        if args.models_action == "add":
            return cmd_models_add(
                project_root,
                alias=args.alias,
                cli=args.cli,
                model_id=args.model_id,
                efforts_raw=args.efforts,
                quota_pool=args.quota_pool,
                scope=scope,
                family=args.family,
            )
        if args.models_action == "remove":
            return cmd_models_remove(project_root, alias=args.alias, scope=scope)
        return cmd_models(
            project_root, persona=args.persona, json_output=bool(args.json)
        )
    if cmd == "preset":
        return cmd_preset(project_root, name=args.name, scope=scope)
    if cmd == "set":
        return cmd_set(
            project_root,
            persona=args.persona,
            model=args.model,
            effort=args.effort,
            fallback=args.fallback,
            scope=scope,
            provider=args.set_provider,
            flag_model=args.flag_model,
            flag_effort=args.flag_effort,
        )
    if cmd == "reset":
        return cmd_reset(project_root, persona=args.persona, scope=scope)
    if cmd == "low-quota":
        return cmd_low_quota(
            project_root,
            args.action,
            hours=args.hours,
            profile=args.profile,
        )
    if cmd == "checkpoint":
        return cmd_checkpoint(project_root, turns=args.turns, scope=scope)
    if cmd == "limits":
        if args.limits_action == "reset":
            if limits_has_flags:
                raise PersonaConfigError(
                    "Cannot combine limit update flags with 'limits reset'"
                )
            return cmd_limits_reset(
                project_root,
                target=args.limits_target,
                scope=scope,
            )
        return cmd_limits(
            project_root,
            task_review=args.task_review,
            fix=args.fix,
            principal_review=args.principal_review,
            cross_model_review=args.cross_model_review,
            json_output=bool(args.json),
            scope=scope,
        )
    if cmd == "review":
        action = args.review_action
        if action in (None, "status"):
            return cmd_review_status(
                project_root,
                json_output=bool(getattr(args, "json", False)),
                epic=getattr(args, "epic", None),
            )
        if action == "priority":
            return cmd_review_priority(
                project_root,
                providers=args.review_providers,
                scope=scope,
            )
        if action == "critic-priority":
            return cmd_review_critic_priority(
                project_root,
                entries=args.critic_entries,
                reset=args.critic_reset,
                scope=scope,
            )
        if action == "set":
            return cmd_review_set(
                project_root,
                provider=args.review_provider,
                model=args.review_model,
                effort=args.review_effort,
                host=args.review_host,
                profile=args.review_profile,
                scope=scope,
            )
        if action == "thresholds":
            return cmd_review_thresholds(
                project_root,
                five_h=args.five_h,
                seven_d=args.seven_d,
                kiro_frac=args.kiro_frac,
                kiro_credits=args.kiro_credits,
                argon=args.argon,
                scope=scope,
            )
        if action == "reset":
            return cmd_review_reset(
                project_root,
                target=args.review_target,
                scope=scope,
            )
        raise PersonaConfigError(f"Unknown review action '{action}'")
    if cmd == "quota-check":
        if args.review:
            if args.personas is not None:
                raise PersonaConfigError("--review cannot be combined with --personas")
            return cmd_quota_check_review(project_root, json_output=bool(args.json))
        parsed_personas: tuple[str, ...] | None = None
        if args.personas is not None:
            items = tuple(p.strip() for p in args.personas.split(",") if p.strip())
            if not items:
                raise PersonaConfigError(f"Invalid --personas '{args.personas}'")
            parsed_personas = items
        return cmd_quota_check(
            project_root,
            personas=parsed_personas,
            json_output=bool(args.json),
        )
    if cmd == "resolve":
        return cmd_resolve(
            project_root, persona=args.persona, fmt=args.fmt, mode=args.mode
        )
    if cmd == "profiles":
        action = args.profiles_action
        if action in (None, "list"):
            return cmd_profiles_list(
                project_root,
                json_output=bool(getattr(args, "json", False)),
            )
        if action == "add":
            return cmd_profiles_add(
                project_root,
                name=args.name,
                priority=args.priority,
                max_concurrent=args.max_concurrent,
                allow_concurrent_ag_run=args.allow_concurrent_ag_run,
            )
        if action == "set":
            if bool(getattr(args, "update_all", False)) and args.name is not None:
                raise AgyPoolError(
                    "Cannot pass both a profile name and --all to 'profiles set'"
                )
            if not bool(getattr(args, "update_all", False)) and args.name is None:
                raise AgyPoolError("Specify a profile name or --all for 'profiles set'")
            return cmd_profiles_set(
                project_root,
                name=None if bool(getattr(args, "update_all", False)) else args.name,
                priority=args.priority,
                max_concurrent=args.max_concurrent,
                allow_concurrent_ag_run=args.allow_concurrent_ag_run,
            )
        if action == "remove":
            return cmd_profiles_remove(project_root, name=args.name)
        if action == "release":
            return cmd_profiles_release(
                project_root, name=args.name, force=bool(args.force)
            )
        if action == "clear":
            return cmd_profiles_clear(project_root, name=args.name)
        if action == "probe":
            return cmd_profiles_probe(project_root, name=args.name)
        if action == "discover":
            return cmd_profiles_discover(project_root, json_output=bool(args.json))
        raise AgyPoolError(f"Unknown profiles action '{action}'")
    if cmd == "dispatch":
        if args.print_env:
            return cmd_dispatch_print_env(args.cwd or Path.cwd(), args.env_format)
        return cmd_dispatch(
            project_root,
            persona=args.persona,
            mode=args.mode,
            prompt_file=args.prompt_file,
            cwd=args.cwd,
            log=args.log,
            epic=args.epic,
            task=args.task,
            slot=args.slot,
            role=args.role,
            wait=args.wait,
            timeout_seconds=args.timeout_seconds,
            idle_timeout_seconds=args.idle_timeout_seconds,
            min_free_disk_gb=args.min_free_disk_gb,
            require_json=args.require_json,
            allowed=tuple(args.allowed or ()),
        )
    if cmd == "dispatch-wave":
        return cmd_dispatch_wave(
            args.project_root.resolve() if args.project_root is not None else None,
            persona=args.persona,
            mode=args.mode,
            jobs_file=args.jobs_file,
            epic=args.epic,
            wave=args.wave,
            role=args.role,
            wait=args.wait,
            timeout_seconds=args.timeout_seconds,
            idle_timeout_seconds=args.idle_timeout_seconds,
            min_free_disk_gb=args.min_free_disk_gb,
            require_json=args.require_json,
            allowed=tuple(args.allowed or ()),
        )
    raise PersonaConfigError(f"Unknown command '{cmd}'")


def _dispatch_provider_shortcut(
    normalized: Sequence[str],
    parser: _DevConfigParser,
) -> int:
    top_parser = _DevConfigParser(prog="dev_config.py", add_help=False)
    _add_top_level_options(top_parser)
    top_args, rest = top_parser.parse_known_args(normalized)
    if rest:
        subcmd = next((tok for tok in rest if tok in _SUBCOMMANDS), None)
        if subcmd is not None:
            raise PersonaConfigError(
                f"Cannot combine --provider with subcommand '{subcmd}'"
            )
        parser.error(f"unrecognized arguments: {' '.join(rest)}")
    if top_args.provider is None:
        parser.error("a subcommand or --provider is required")
    project_root = (top_args.project_root or Path.cwd()).resolve()
    return cmd_provider(
        project_root,
        provider=top_args.provider,
        scope=getattr(top_args, "scope", "global"),
    )


def _has_top_level_provider(tokens: Sequence[str]) -> bool:
    """Return True when `--provider` is the top-level shortcut and not an option of `set`."""
    scan = list(tokens)
    skip_next = False
    for idx, tok in enumerate(scan):
        if skip_next:
            skip_next = False
            continue
        if tok in ("--provider", "--project-root", "--scope"):
            skip_next = True
            continue
        if tok == "set":
            scan = scan[:idx]
            break
    return any(tok == "--provider" or tok.startswith("--provider=") for tok in scan)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    raw = sys.argv[1:] if argv is None else argv
    normalized = _normalize_argv(raw)
    parser = _build_parser()
    has_help = any(tok in ("-h", "--help") for tok in normalized)
    has_provider = _has_top_level_provider(normalized)
    try:
        if has_provider and not has_help:
            return _dispatch_provider_shortcut(normalized, parser)

        args = parser.parse_args(normalized)
        if args.provider is None and args.command is None:
            parser.error("a subcommand or --provider is required")
        if args.command == "dispatch" and not args.print_env:
            missing = [
                flag
                for flag, value in (
                    ("--persona", args.persona),
                    ("--prompt-file", args.prompt_file),
                    ("--cwd", args.cwd),
                    ("--log", args.log),
                )
                if value is None
            ]
            if missing:
                parser.error(
                    "the following arguments are required: " + ", ".join(missing)
                )
        if args.project_root is not None:
            project_root = args.project_root.resolve()
        elif args.command == "dispatch" and getattr(args, "cwd", None) is not None:
            project_root = args.cwd.resolve()
        else:
            project_root = Path.cwd().resolve()
        return _dispatch_args(args, project_root)
    except (PersonaConfigError, AgyPoolError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
