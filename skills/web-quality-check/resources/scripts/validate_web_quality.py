"""Validator and execution runner for Web quality capability configuration (.agents/quality/web-quality.json)."""

from __future__ import annotations

import argparse
import contextlib
import importlib
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

_QC_SCRIPTS_DIR = (
    Path(__file__).resolve().parents[3] / "quality_check" / "resources" / "scripts"
)
if str(_QC_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_QC_SCRIPTS_DIR))

from _host_heavy_semaphore import (  # type: ignore[import-not-found]  # noqa: E402
    HeavySlotAbortedError,
    HostBusyError,
    HostLoadGate,
    acquire_heavy_capability_slot,
    classify_host_pressure_sigkill,
    is_heavy_capability,
    is_lock_dir_already_held,
    resolve_heavy_slot_count,
    resolve_host_load_gate,
    resolve_lock_dir,
)
from _provider_manifest_common import (  # type: ignore[import-not-found]  # noqa: E402
    format_validator_cli_output,
    should_skip_after_failure,
    validate_additive_provider_fields,
    validate_dual_floor_coverage,
)
from validate_quality_contract import (  # type: ignore[import-not-found]  # noqa: E402
    VALID_NOT_APPLICABLE_CODES,
)

VALID_PROFILES = {"pr", "epic", "scheduled", "release"}
MANDATORY_PR_CAPABILITIES = {"type_check", "lint", "test_unit"}
MANDATORY_EPIC_CAPABILITIES = {"type_check", "lint", "test_unit", "test_e2e"}
_HOST_GATE_ENV_KEYS: tuple[str, ...] = (
    "D3NEXUS_HOST_MEMORY_GATE",
    "D3NEXUS_HOST_LOAD_MAX",
    "D3NEXUS_HOST_LOAD_WAIT",
)


def _resolve_outer_host_load_gate(
    host_memory_gate: int | None = None,
    host_load_max: float | None = None,
) -> HostLoadGate | None:
    if host_memory_gate is None and host_load_max is None:
        return resolve_host_load_gate()
    gate_env = dict(os.environ)
    if host_memory_gate is not None:
        gate_env["D3NEXUS_HOST_MEMORY_GATE"] = str(host_memory_gate)
    if host_load_max is not None:
        gate_env["D3NEXUS_HOST_LOAD_MAX"] = str(host_load_max)
    return resolve_host_load_gate(gate_env)


def _format_host_busy_summary(cap_name: str, busy: HostBusyError) -> str:
    waited = round(busy.waited_seconds)
    if getattr(busy, "kind", "load_ratio") == "memory_pressure":
        return (
            f"host_busy: {cap_name} not evaluated; {busy.reason} after waiting "
            f"{waited}s; macOS memory pressure does not decay by waiting — "
            "stop after 1 blocked run and ask Role 1.0 to free memory or approve "
            "--host-memory-gate 4"
        )
    return (
        f"host_busy: {cap_name} not evaluated; {busy.reason} after waiting "
        f"{waited}s; retry when the host is idle"
    )


def _parse_not_applicable_output(raw_output: str) -> tuple[bool, str, str]:
    body = raw_output
    marker = "--- OUTPUT ---\n"
    if marker in body:
        body = body.split(marker, 1)[1]
    stripped = body.strip()
    if not stripped:
        return False, "", ""
    if stripped.startswith("{"):
        try:
            parsed = json.loads(stripped)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict) and parsed.get("status") == "NOT_APPLICABLE":
            na_obj = parsed.get("not_applicable_reason")
            code = "scope_unmodified"
            detail = ""
            if isinstance(na_obj, dict):
                raw_code = str(na_obj.get("code") or "").strip()
                if raw_code in VALID_NOT_APPLICABLE_CODES:
                    code = raw_code
                detail = str(na_obj.get("detail") or "").strip()
            if not detail:
                detail = "0 measurable lines in scope"
            return True, code, detail
    first_line = stripped.splitlines()[0].strip()
    if first_line.startswith("NOT_APPLICABLE:"):
        detail = first_line[len("NOT_APPLICABLE:") :].strip() or first_line
        return True, "scope_unmodified", detail
    return False, "", ""


def _finding(code: str, message: str, **extra: Any) -> dict[str, Any]:
    f = {"code": code, "message": message}
    f.update(extra)
    return f


def _load_capability_cache() -> Any:
    """Import _capability_cache from the quality_check scripts; None means no cache."""
    if not (_QC_SCRIPTS_DIR / "_capability_cache.py").is_file():
        return None
    try:
        return importlib.import_module("_capability_cache")
    except Exception:  # noqa: BLE001
        return None


def _get_git_head(repo_path: Path) -> str:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_path),
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0:
            return res.stdout.strip()
    except (subprocess.SubprocessError, OSError):
        pass
    return ""


def validate_manifest(
    config: dict[str, Any],
    requested_profile: str = "pr",
    repo_root: Path | str | None = None,
    require_watchdog_evidence: bool = False,
) -> dict[str, Any]:
    """Validate Web quality capability manifest and check readiness for requested profile."""
    findings: list[dict[str, Any]] = []

    if config.get("schema_version") != 1:
        findings.append(
            _finding(
                "unsupported_version",
                f"Unsupported schema_version '{config.get('schema_version')}', expected 1",
            )
        )

    findings.extend(validate_additive_provider_fields(config))

    capabilities = config.get("capabilities", {})
    if not isinstance(capabilities, dict):
        findings.append(
            _finding("missing_capabilities", "Missing or invalid 'capabilities' object")
        )
        return {"status": "BLOCKED", "findings": findings}

    for cap_name, cap_val in capabilities.items():
        if cap_name == "coverage":
            if not isinstance(cap_val, dict):
                findings.append(
                    _finding(
                        "invalid_coverage_config",
                        "Coverage capability must be an object",
                    )
                )
                continue
            cmd = cap_val.get("command")
            if not isinstance(cmd, list) or not all(
                isinstance(arg, str) for arg in cmd
            ):
                findings.append(
                    _finding(
                        "invalid_command_format",
                        f"Coverage command for '{cap_name}' must be an array of string arguments",
                        capability=cap_name,
                    )
                )
            elif len(cmd) == 0:
                findings.append(
                    _finding(
                        "command_array_empty",
                        f"Coverage command for '{cap_name}' is empty []",
                        capability=cap_name,
                    )
                )
            threshold = cap_val.get("threshold")
            if (
                isinstance(threshold, bool)
                or not isinstance(threshold, (int, float))
                or threshold < 0
                or threshold > 1.0
            ):
                findings.append(
                    _finding(
                        "invalid_coverage_threshold",
                        "Coverage threshold must be between 0.0 and 1.0",
                        capability=cap_name,
                    )
                )
            findings.extend(validate_dual_floor_coverage(cap_val, capability=cap_name))
        else:
            if not isinstance(cap_val, list) or not all(
                isinstance(arg, str) for arg in cap_val
            ):
                findings.append(
                    _finding(
                        "invalid_command_format",
                        f"Capability command for '{cap_name}' must be an array of string arguments, not a string or shell command",
                        capability=cap_name,
                    )
                )
            elif len(cap_val) == 0:
                findings.append(
                    _finding(
                        "command_array_empty",
                        f"Capability command for '{cap_name}' is empty []",
                        capability=cap_name,
                    )
                )

    profiles = config.get("profiles", {})
    if not isinstance(profiles, dict):
        findings.append(
            _finding("missing_profiles", "Missing or invalid 'profiles' object")
        )
        return {"status": "BLOCKED", "findings": findings}

    profile_caps = profiles.get(requested_profile)
    if profile_caps is None:
        findings.append(
            _finding(
                "profile_not_configured",
                f"Requested profile '{requested_profile}' is not configured in profiles",
            )
        )
    elif not isinstance(profile_caps, list):
        findings.append(
            _finding(
                "invalid_profile_format",
                f"Profile '{requested_profile}' must be an array of capability names",
            )
        )
    else:
        for cap in profile_caps:
            if cap not in capabilities:
                findings.append(
                    _finding(
                        "missing_capability_definition",
                        f"Profile '{requested_profile}' requires capability '{cap}', which is not defined in capabilities",
                        capability=cap,
                    )
                )

        if requested_profile == "pr":
            for mandatory in sorted(MANDATORY_PR_CAPABILITIES):
                if mandatory not in capabilities:
                    findings.append(
                        _finding(
                            "missing_mandatory_capability",
                            f"Profile '{requested_profile}' mandates capability '{mandatory}' in capabilities",
                            capability=mandatory,
                        )
                    )
                elif mandatory not in profile_caps:
                    findings.append(
                        _finding(
                            "missing_profile_capability",
                            f"Profile '{requested_profile}' mandates capability '{mandatory}' in its profile array",
                            capability=mandatory,
                        )
                    )

        if requested_profile in ("epic", "release"):
            for mandatory in sorted(MANDATORY_EPIC_CAPABILITIES):
                if mandatory not in capabilities:
                    findings.append(
                        _finding(
                            "missing_mandatory_capability",
                            f"Profile '{requested_profile}' mandates capability '{mandatory}' in capabilities",
                            capability=mandatory,
                        )
                    )
                elif mandatory not in profile_caps:
                    findings.append(
                        _finding(
                            "missing_profile_capability",
                            f"Profile '{requested_profile}' mandates capability '{mandatory}' in its profile array",
                            capability=mandatory,
                        )
                    )

            if require_watchdog_evidence and repo_root is not None:
                root_path = Path(repo_root)
                evidence_file = root_path / "build" / "test-results" / "playwright.xml"
                if not evidence_file.is_file():
                    findings.append(
                        _finding(
                            "missing_watchdog_evidence",
                            f"Profile '{requested_profile}' requires Playwright watchdog evidence artifact at '{evidence_file}'",
                            location=str(evidence_file),
                        )
                    )

    return {
        "status": "BLOCKED" if findings else "PASS",
        "findings": sorted(
            findings,
            key=lambda f: (
                f.get("code", ""),
                f.get("capability", ""),
                f.get("field", ""),
                f.get("message", ""),
            ),
        ),
    }


def validate_web_config(
    config: dict[str, Any],
    requested_profile: str = "pr",
    repo_root: Path | str | None = None,
) -> dict[str, Any]:
    """Compatibility alias for validate_manifest."""
    return validate_manifest(config, requested_profile, repo_root)


def _resolve_category(cap_name: str) -> str:
    if "type" in cap_name:
        return "type-check"
    if "lint" in cap_name:
        return "lint"
    if "unit" in cap_name:
        return "unit-test"
    if "e2e" in cap_name or "playwright" in cap_name:
        return "e2e-test"
    if "contract" in cap_name:
        return "contract"
    if "ui" in cap_name or "review" in cap_name:
        return "ui-review"
    if "coverage" in cap_name:
        return "coverage"
    return "quality-check"


def run_capabilities(
    config: dict[str, Any],
    profile: str,
    repository_sha: str,
    repo_root: Path | str,
    base_ref: str = "main",
    provider_id: str = "web-quality",
    skills_dir: Path | str | None = None,
    check_watchdog_evidence: bool = True,
    log_dir: Path | str | None = None,
    proc_hooks: dict[str, Any] | None = None,
    host_slot_count: int | None = None,
    fail_fast: bool = True,
    use_cache: bool = True,
    host_memory_gate: int | None = None,
    host_load_max: float | None = None,
) -> dict[str, Any]:
    """Execute capabilities for the requested profile and return a Provider Result Contract v1 document."""
    start_time = time.time()
    root_path = Path(repo_root).resolve()

    manifest_validation = validate_manifest(
        config,
        requested_profile=profile,
        repo_root=root_path,
        require_watchdog_evidence=False,
    )

    resolved_skills_dir = (
        Path(skills_dir).resolve()
        if skills_dir
        else Path(__file__).resolve().parent.parent.parent.parent
    )

    if manifest_validation["status"] == "BLOCKED":
        duration = round(time.time() - start_time, 3)
        init_blockers: list[dict[str, Any]] = manifest_validation["findings"]
        actual_head = _get_git_head(root_path)
        head_to_use = actual_head or repository_sha
        return {
            "provider_id": provider_id,
            "contract_version": 1,
            "profile": profile,
            "repository_sha": repository_sha,
            "status": "BLOCKED",
            "checks": [],
            "coverage": {},
            "evidence": [],
            "started_head": head_to_use,
            "finished_head": head_to_use,
            "duration": duration,
            "blockers": init_blockers,
            "warnings": [],
        }

    actual_started_head = _get_git_head(root_path)
    blockers: list[dict[str, Any]] = []
    overall_status = "PASS"

    if actual_started_head and repository_sha and repository_sha != actual_started_head:
        blockers.append(
            _finding(
                "repository_sha_mismatch",
                f"Requested repository SHA '{repository_sha}' does not match actual Git HEAD '{actual_started_head}'",
            )
        )
        overall_status = "FAIL"

    capabilities = config.get("capabilities", {})
    profiles = config.get("profiles", {})
    caps_to_run: list[str] = profiles.get(profile, [])

    checks: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    resolved_log_dir = (
        Path(log_dir)
        if log_dir is not None
        else (root_path / "build" / "quality" / "web")
    )
    resolved_log_dir.mkdir(parents=True, exist_ok=True)

    on_capability_start_hook = (
        proc_hooks.get("on_capability_start") if proc_hooks is not None else None
    )
    on_capability_result_hook = (
        proc_hooks.get("on_capability_result") if proc_hooks is not None else None
    )
    on_capability_complete_hook = (
        proc_hooks.get("on_capability_complete") if proc_hooks is not None else None
    )
    prior_statuses: list[str] = []
    first_failed = ""
    skipping = False
    cache_entries = config.get("capability_cache")
    if not isinstance(cache_entries, dict):
        cache_entries = {}
    cache_mod: Any = _load_capability_cache() if cache_entries else None

    for cap_name in caps_to_run:
        cap_val = capabilities.get(cap_name)
        if cap_name == "coverage":
            cmd = cap_val.get("command", [])
        else:
            cmd = cap_val

        substituted_cmd: list[str] = []
        for arg in cmd:
            arg_sub = arg.replace("{skills_dir}", str(resolved_skills_dir)).replace(
                "{base_ref}", base_ref
            )
            substituted_cmd.append(arg_sub)

        check_start = time.time()
        check_status = "PASS"
        wait_stats: dict[str, float] = {}
        summary = f"Capability '{cap_name}' passed"
        na_reason_dict: dict[str, str] | None = None
        log_file = resolved_log_dir / f"{cap_name}.log"

        if on_capability_start_hook is not None:
            on_capability_start_hook(cap_name)

        heavy = is_heavy_capability(cap_name, config)
        is_aborted_hook = (
            proc_hooks.get("is_aborted") if proc_hooks is not None else None
        )
        # An aborted run reports every capability as aborted, never as skipped.
        aborted = is_aborted_hook is not None and is_aborted_hook()
        skipping = not aborted and should_skip_after_failure(
            cap_is_heavy=heavy,
            prior_statuses=prior_statuses,
            profile=profile,
            fail_fast=fail_fast,
            already_skipping=skipping,
        )
        cache_entry = cache_entries.get(cap_name)
        cache_outcome: dict[str, Any] | None = None
        uses_base_ref = any("{base_ref}" in arg for arg in cmd)
        head_before_run = ""
        closure_clean_before_run = False
        key_before_run: str | None = None
        if (
            cache_mod is not None
            and isinstance(cache_entry, dict)
            and not skipping
            and not aborted
        ):
            head_before_run = _get_git_head(root_path)
            closure_clean_before_run = cache_mod.closure_is_clean(
                root_path, cache_entry
            )
            if use_cache:
                cache_outcome = cache_mod.lookup(
                    root_path,
                    provider_id,
                    cap_name,
                    cache_entry,
                    substituted_cmd,
                    base_ref,
                    profile,
                    uses_base_ref=uses_base_ref,
                )
            else:
                cache_outcome = {
                    "hit": False,
                    "reason": "cache_disabled",
                    "head_sha": "",
                    "duration": 0.0,
                }
        if skipping:
            check_status = "BLOCKED"
            check_duration = 0.0
            summary = f"skipped_after_failure: {first_failed}"
            log_file.write_text(
                f"$ {' '.join(substituted_cmd)}\nSKIPPED: {first_failed} failed\n",
                encoding="utf-8",
            )
            blockers.append(
                _finding(
                    "skipped_after_failure",
                    f"{cap_name}: skipped after {first_failed} failed",
                    capability=cap_name,
                )
            )
        elif cache_outcome is not None and cache_outcome["hit"]:
            check_duration = cache_outcome["duration"]
            summary = f"cache_hit: reused PASS from {cache_outcome['head_sha']}"
            log_file.write_text(
                f"$ {' '.join(substituted_cmd)}\n"
                f"CACHE HIT: reused PASS from {cache_outcome['head_sha']}\n",
                encoding="utf-8",
            )
        else:
            if cache_outcome is not None and closure_clean_before_run:
                key_before_run = cache_mod.compute_key(
                    root_path,
                    cache_entry,
                    substituted_cmd,
                    base_ref,
                    uses_base_ref=uses_base_ref,
                )
            resolved_lock_dir = resolve_lock_dir()
            if heavy:
                if host_slot_count is not None:
                    effective_slots = (
                        0
                        if is_lock_dir_already_held(resolved_lock_dir)
                        else max(0, int(host_slot_count))
                    )
                else:
                    effective_slots = resolve_heavy_slot_count(
                        lock_dir=resolved_lock_dir
                    )
            else:
                effective_slots = 0

            on_wait_tick_hook = (
                proc_hooks.get("on_wait_tick") if proc_hooks is not None else None
            )
            on_slot_acquired_hook = (
                proc_hooks.get("on_slot_acquired") if proc_hooks is not None else None
            )
            on_load_wait_tick_hook = (
                proc_hooks.get("on_load_wait_tick") if proc_hooks is not None else None
            )
            hb_interval = (
                float(proc_hooks.get("heartbeat_interval", 15.0))
                if proc_hooks is not None
                else 15.0
            )
            slot_cm: contextlib.AbstractContextManager[int | None] = (
                acquire_heavy_capability_slot(
                    slot_count=effective_slots,
                    lock_dir=resolved_lock_dir,
                    provider_id=provider_id,
                    capability=cap_name,
                    repo_root=root_path,
                    poll_interval=min(0.25, hb_interval),
                    heartbeat_interval=hb_interval,
                    is_aborted=is_aborted_hook,
                    on_wait_tick=on_wait_tick_hook,
                    load_gate=_resolve_outer_host_load_gate(
                        host_memory_gate, host_load_max
                    ),
                    on_load_wait_tick=on_load_wait_tick_hook,
                    wait_stats=wait_stats,
                )
                if effective_slots > 0
                else contextlib.nullcontext(None)
            )

            child_pid: int | None = None
            child_pgid: int | None = None
            try:
                with slot_cm as slot_idx:
                    if on_slot_acquired_hook is not None:
                        on_slot_acquired_hook()
                    child_env = dict(os.environ)
                    for host_key in _HOST_GATE_ENV_KEYS:
                        child_env.pop(host_key, None)
                    if slot_idx is not None:
                        child_env["D3NEXUS_HEAVY_SLOT_HELD_DIR"] = str(
                            resolved_lock_dir.resolve()
                        )
                    if proc_hooks is not None:
                        proc: subprocess.Popen[Any] | None = None
                        unwound = False
                        is_aborted = proc_hooks["is_aborted"]
                        register_proc = proc_hooks["register_proc"]
                        unregister_proc = proc_hooks["unregister_proc"]
                        terminate_group = proc_hooks["terminate_group"]
                        returncode = 0
                        aborted_run = False
                        try:
                            with log_file.open("w", encoding="utf-8") as log_fh:
                                log_fh.write(
                                    f"$ {' '.join(substituted_cmd)}\n--- OUTPUT ---\n"
                                )
                                log_fh.flush()
                                proc = subprocess.Popen(
                                    substituted_cmd,
                                    cwd=str(root_path),
                                    stdout=log_fh,
                                    stderr=subprocess.STDOUT,
                                    env=child_env,
                                    start_new_session=True,
                                )
                                child_pid = proc.pid
                                child_pgid = proc.pid
                                if not register_proc(proc):
                                    terminate_group(proc)
                                    aborted_run = True
                                    returncode = -15
                                else:
                                    while True:
                                        if is_aborted():
                                            terminate_group(proc)
                                            aborted_run = True
                                            returncode = (
                                                proc.returncode
                                                if proc.returncode is not None
                                                else -15
                                            )
                                            break
                                        try:
                                            returncode = proc.wait(timeout=0.1)
                                            break
                                        except subprocess.TimeoutExpired:
                                            continue
                        except BaseException:
                            unwound = True
                            raise
                        finally:
                            if proc is not None and not unwound and not is_aborted():
                                unregister_proc(proc)
                        check_end = time.time()
                        check_duration = round(check_end - check_start, 3)
                        output_text = log_file.read_text(encoding="utf-8")
                        res_returncode = returncode
                        stdout_text = output_text
                        stderr_text = ""
                        if aborted_run or is_aborted():
                            check_status = "FAIL"
                            summary = f"Capability '{cap_name}' aborted by signal"
                            res_returncode = returncode or -15
                    else:
                        res = subprocess.run(
                            substituted_cmd,
                            cwd=str(root_path),
                            capture_output=True,
                            text=True,
                            env=child_env,
                            check=False,
                        )
                        check_end = time.time()
                        check_duration = round(check_end - check_start, 3)
                        log_content = (
                            f"$ {' '.join(substituted_cmd)}\n"
                            f"[exit_code: {res.returncode}]\n"
                            f"--- STDOUT ---\n{res.stdout}\n"
                            f"--- STDERR ---\n{res.stderr}\n"
                        )
                        log_file.write_text(log_content, encoding="utf-8")
                        res_returncode = res.returncode
                        stdout_text = res.stdout
                        stderr_text = res.stderr

                if check_status != "FAIL":
                    if res_returncode == 75:
                        check_status = "BLOCKED"
                        summary = (
                            f"host_busy: {cap_name} exited 75 (EX_TEMPFAIL); "
                            "host busy or deferred — retry when the host is idle"
                        )
                        blockers.append(
                            _finding("host_busy", summary, capability=cap_name)
                        )
                    elif "contract" in cap_name:
                        if res_returncode == 0:
                            check_status = "PASS"
                        elif res_returncode == 2:
                            check_status = "BLOCKED"
                            summary = f"Capability '{cap_name}' blocked: {stderr_text.strip() or stdout_text.strip()}"
                        else:
                            sigkill_match = classify_host_pressure_sigkill(
                                returncode=res_returncode,
                                log_text=f"{stdout_text}\n{stderr_text}",
                                repo_root=root_path,
                                started_epoch=check_start,
                                finished_epoch=check_end,
                                child_pid=child_pid,
                                child_pgid=child_pgid,
                                command=substituted_cmd,
                            )
                            if sigkill_match is not None:
                                check_status = "BLOCKED"
                                match_code = str(
                                    sigkill_match.get("code") or "host_low_swap_disk"
                                )
                                summary = str(
                                    sigkill_match.get("message")
                                    or f"{match_code}: {cap_name} terminated by SIGKILL"
                                )
                                blockers.append(
                                    _finding(match_code, summary, capability=cap_name)
                                )
                            else:
                                check_status = "FAIL"
                                summary = f"Capability '{cap_name}' failed: {stderr_text.strip() or stdout_text.strip()}"
                    else:
                        if res_returncode != 0:
                            sigkill_match = classify_host_pressure_sigkill(
                                returncode=res_returncode,
                                log_text=f"{stdout_text}\n{stderr_text}",
                                repo_root=root_path,
                                started_epoch=check_start,
                                finished_epoch=check_end,
                                child_pid=child_pid,
                                child_pgid=child_pgid,
                                command=substituted_cmd,
                            )
                            if sigkill_match is not None:
                                check_status = "BLOCKED"
                                match_code = str(
                                    sigkill_match.get("code") or "host_low_swap_disk"
                                )
                                summary = str(
                                    sigkill_match.get("message")
                                    or f"{match_code}: {cap_name} terminated by SIGKILL"
                                )
                                blockers.append(
                                    _finding(match_code, summary, capability=cap_name)
                                )
                            else:
                                check_status = "FAIL"
                                summary = f"Capability '{cap_name}' failed with exit code {res_returncode}: {stderr_text.strip() or stdout_text.strip()}"
                        elif (
                            cap_name == "ui_review"
                            and "UI Review: NOT_APPLICABLE" in stdout_text
                        ):
                            check_status = "NOT_APPLICABLE"
                            summary = stdout_text.strip()
                            na_reason_dict = {
                                "code": "scope_unmodified",
                                "detail": summary,
                            }
                        else:
                            is_na, na_code, na_detail = _parse_not_applicable_output(
                                stdout_text
                            )
                            if is_na:
                                check_status = "NOT_APPLICABLE"
                                summary = f"NOT_APPLICABLE: {na_detail}"
                                na_reason_dict = {
                                    "code": na_code,
                                    "detail": na_detail,
                                }

            except HeavySlotAbortedError:
                check_duration = round(time.time() - check_start, 3)
                check_status = "FAIL"
                summary = f"{cap_name}: aborted by signal"
                log_file.write_text(
                    f"$ {' '.join(substituted_cmd)}\nERROR: {summary}\n",
                    encoding="utf-8",
                )
            except HostBusyError as busy:
                check_duration = round(time.time() - check_start, 3)
                check_status = "BLOCKED"
                summary = _format_host_busy_summary(cap_name, busy)
                log_file.write_text(
                    f"$ {' '.join(substituted_cmd)}\nHOST BUSY: {summary}\n",
                    encoding="utf-8",
                )
                blockers.append(_finding("host_busy", summary, capability=cap_name))
            except (FileNotFoundError, PermissionError) as e:
                check_duration = round(time.time() - check_start, 3)
                check_status = "BLOCKED"
                summary = (
                    f"Binary execution blocker for '{cap_name}': executable not found or inaccessible in PATH. "
                    f"Remediation: ensure required tools (e.g. node, npm, astro, playwright) are installed. Details: {e}"
                )
                log_content = f"$ {' '.join(substituted_cmd)}\nERROR: {summary}\n"
                log_file.write_text(log_content, encoding="utf-8")
                blockers.append(
                    _finding(
                        "binary_execution_blocker",
                        summary,
                        capability=cap_name,
                        command=substituted_cmd,
                    )
                )

        if cache_outcome is not None and not cache_outcome["hit"]:
            if (
                check_status == "PASS"
                and key_before_run is not None
                and _get_git_head(root_path) == head_before_run
            ):
                cache_mod.store(
                    root_path,
                    provider_id,
                    cap_name,
                    cache_entry,
                    substituted_cmd,
                    base_ref,
                    check_duration,
                    uses_base_ref=uses_base_ref,
                    expected_key=key_before_run,
                )
            if cache_outcome["reason"] == "dirty_closure":
                summary += " cache_skipped: dirty_closure"

        evidence_id = f"{cap_name}-evidence"
        rel_log_path = str(log_file.relative_to(root_path))
        check_entry: dict[str, Any] = {
            "id": cap_name,
            "category": _resolve_category(cap_name),
            "status": check_status,
            "source": " ".join(substituted_cmd),
            "duration": check_duration,
            "summary": summary,
            "evidence_refs": [evidence_id],
            **wait_stats,
        }
        if check_status == "NOT_APPLICABLE":
            check_entry["not_applicable_reason"] = na_reason_dict or {
                "code": "scope_unmodified",
                "detail": summary,
            }
        checks.append(check_entry)
        evidence.append(
            {
                "id": evidence_id,
                "type": "command",
                "source": " ".join(substituted_cmd),
                "location": rel_log_path,
            }
        )

        if check_status == "FAIL":
            overall_status = "FAIL"
        elif check_status == "BLOCKED" and overall_status != "FAIL":
            overall_status = "BLOCKED"

        if not skipping:
            prior_statuses.append(check_status)
            if not first_failed and check_status in ("FAIL", "BLOCKED"):
                first_failed = cap_name
        if on_capability_result_hook is not None:
            cache_hit = cache_outcome is not None and cache_outcome["hit"]
            reason = "cache_hit" if cache_hit else ""
            if check_status == "BLOCKED":
                named = blockers[-1] if blockers else {}
                reason = (
                    str(named["code"])
                    if named.get("capability") == cap_name
                    else "capability_blocked"
                )
            on_capability_result_hook(
                cap_name, check_status, 0.0 if cache_hit else check_duration, reason
            )
        if on_capability_complete_hook is not None:
            on_capability_complete_hook(
                cap_name,
                "passed" if check_status in ("PASS", "NOT_APPLICABLE") else "failed",
                check_duration,
                wait_stats,
            )

    # For epic and release profiles, check watchdog evidence artifact if requested
    if profile in ("epic", "release") and check_watchdog_evidence:
        evidence_file = root_path / "build" / "test-results" / "playwright.xml"
        if not evidence_file.is_file():
            blockers.append(
                _finding(
                    "missing_watchdog_evidence",
                    f"Profile '{profile}' mandates Playwright watchdog evidence artifact at '{evidence_file}'",
                    location=str(evidence_file),
                )
            )
            if overall_status != "FAIL":
                overall_status = "BLOCKED"
        else:
            try:
                # 1. Freshness check: artifact must not be stale from an earlier run
                file_mtime = evidence_file.stat().st_mtime
                if file_mtime < (start_time - 15.0):
                    blockers.append(
                        _finding(
                            "stale_watchdog_evidence",
                            f"Playwright XML artifact at '{evidence_file}' is stale (mtime {file_mtime} < run start {start_time})",
                            location=str(evidence_file),
                        )
                    )
                    if overall_status != "FAIL":
                        overall_status = "BLOCKED"

                tree = ET.parse(evidence_file)
                root_el = tree.getroot()
                suites = (
                    [root_el]
                    if root_el.tag == "testsuite"
                    else list(root_el.findall(".//testsuite"))
                )
                if not suites and root_el.tag != "testsuites":
                    suites = [root_el]

                # 2. Executed test cases verification
                testcases = list(root_el.findall(".//testcase"))
                if not testcases:
                    blockers.append(
                        _finding(
                            "empty_watchdog_evidence",
                            f"Playwright XML evidence at '{evidence_file}' reports 0 testcase elements",
                            location=str(evidence_file),
                        )
                    )
                    if overall_status != "FAIL":
                        overall_status = "BLOCKED"
                else:
                    executed_testcases = [
                        tc for tc in testcases if tc.find("skipped") is None
                    ]
                    if not executed_testcases:
                        blockers.append(
                            _finding(
                                "skipped_watchdog_suite",
                                f"Playwright XML evidence at '{evidence_file}' has {len(testcases)} testcase(s) but all were skipped",
                                location=str(evidence_file),
                            )
                        )
                        if overall_status != "FAIL":
                            overall_status = "BLOCKED"

                    # 3. Positive watchdog structured receipt verification
                    receipt_file = evidence_file.parent / "watchdog-receipt.json"
                    receipt_data: dict[str, Any] | None = None
                    if receipt_file.is_file():
                        receipt_mtime = receipt_file.stat().st_mtime
                        if receipt_mtime >= (start_time - 15.0):
                            try:
                                receipt_data = json.loads(
                                    receipt_file.read_text(encoding="utf-8")
                                )
                            except (json.JSONDecodeError, OSError):
                                pass

                    if not receipt_data:
                        # Check for embedded XML property: <property name="watchdog_receipt" value="..."/>
                        for prop in root_el.findall(".//property"):
                            if prop.attrib.get("name") in (
                                "watchdog_receipt",
                                "watchdog-receipt",
                            ):
                                try:
                                    receipt_data = json.loads(
                                        prop.attrib.get("value", "{}")
                                    )
                                    break
                                except json.JSONDecodeError:
                                    pass

                    if not receipt_data:
                        blockers.append(
                            _finding(
                                "missing_watchdog_receipt",
                                f"E2E test run at '{evidence_file}' lacks a valid, fresh structured watchdog receipt ('build/test-results/watchdog-receipt.json' or embedded <property name='watchdog_receipt'/>). Ordinary testcase names cannot establish watchdog attachment.",
                                location=str(evidence_file),
                            )
                        )
                        if overall_status != "FAIL":
                            overall_status = "BLOCKED"
                    else:
                        status_val = str(receipt_data.get("status", "")).upper()
                        defects = receipt_data.get(
                            "captured_defects", len(receipt_data.get("errors", []))
                        )
                        if status_val != "PASS" or defects > 0:
                            blockers.append(
                                _finding(
                                    "watchdog_defects_detected",
                                    f"Watchdog receipt reports {defects} defect(s): {receipt_data.get('errors', [])}",
                                    location=str(
                                        receipt_file
                                        if receipt_file.is_file()
                                        else evidence_file
                                    ),
                                )
                            )
                            overall_status = "FAIL"

                failures = 0
                errors = 0
                for s in suites:
                    try:
                        failures += int(s.attrib.get("failures", 0))
                    except (ValueError, TypeError):
                        pass
                    try:
                        errors += int(s.attrib.get("errors", 0))
                    except (ValueError, TypeError):
                        pass

                failures = max(failures, len(root_el.findall(".//failure")))
                errors = max(errors, len(root_el.findall(".//error")))

                if failures > 0 or errors > 0:
                    blockers.append(
                        _finding(
                            "failed_watchdog_tests",
                            f"Playwright XML evidence at '{evidence_file}' reports {failures} failure(s) and {errors} error(s)",
                            location=str(evidence_file),
                        )
                    )
                    overall_status = "FAIL"
            except (ET.ParseError, OSError) as err:
                blockers.append(
                    _finding(
                        "malformed_watchdog_evidence",
                        f"Playwright XML artifact at '{evidence_file}' is malformed: {err}",
                        location=str(evidence_file),
                    )
                )
                if overall_status != "FAIL":
                    overall_status = "BLOCKED"

    actual_finished_head = _get_git_head(root_path)
    if (
        actual_started_head
        and actual_finished_head
        and actual_finished_head != actual_started_head
    ):
        blockers.append(
            _finding(
                "git_head_drift",
                f"Git HEAD changed during execution from '{actual_started_head}' to '{actual_finished_head}'",
            )
        )
        overall_status = "FAIL"

    if (
        overall_status == "PASS"
        and checks
        and all(c.get("status") == "NOT_APPLICABLE" for c in checks)
    ):
        overall_status = "NOT_APPLICABLE"
        first_rel_log = next(
            (
                str(ev.get("location"))
                for ev in evidence
                if isinstance(ev, dict) and ev.get("location")
            ),
            f"build/quality/{provider_id}/applicability.log",
        )
        evidence.append(
            {
                "id": f"{provider_id}-applicability",
                "type": "applicability",
                "source": "scope_unmodified",
                "location": first_rel_log,
            }
        )

    started_head = actual_started_head or repository_sha
    finished_head = actual_finished_head or repository_sha
    total_duration = round(time.time() - start_time, 3)

    return {
        "provider_id": provider_id,
        "contract_version": 1,
        "profile": profile,
        "repository_sha": repository_sha,
        "status": overall_status,
        "checks": checks,
        "coverage": {},
        "evidence": evidence,
        "started_head": started_head,
        "finished_head": finished_head,
        "duration": total_duration,
        "blockers": blockers,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate Web quality capability manifest."
    )
    parser.add_argument("config_file", help="Path to .agents/quality/web-quality.json")
    parser.add_argument(
        "--profile",
        default="pr",
        help="Requested profile (pr, epic, scheduled, release)",
    )
    parser.add_argument("--repo-root", default=".", help="Repository root directory")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Expand capability breakdown on PASS",
    )
    parser.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Emit full JSON output",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help=(
            "Accepted for flag parity; this entry point only validates the manifest and "
            "never reads the capability cache, so the flag has no effect here. The bypass "
            "takes effect through verify_polyglot_registry.py --no-cache, which passes "
            "use_cache=False to run_capabilities"
        ),
    )

    args = parser.parse_args()
    config_path = Path(args.config_file)
    data: dict[str, Any] = {}
    if not config_path.is_file():
        res: dict[str, Any] = {
            "status": "BLOCKED",
            "findings": [
                _finding(
                    "config_file_not_found",
                    f"Capability manifest '{args.config_file}' not found",
                )
            ],
        }
    else:
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
            res = validate_manifest(data, args.profile, repo_root=args.repo_root)
        except json.JSONDecodeError as err:
            res = {
                "status": "BLOCKED",
                "findings": [_finding("invalid_json", f"JSON parsing failed: {err}")],
            }

    profiles_obj = data.get("profiles") if isinstance(data, dict) else None
    profile_caps = (
        profiles_obj.get(args.profile) if isinstance(profiles_obj, dict) else None
    )
    details = [str(c) for c in profile_caps] if isinstance(profile_caps, list) else None
    item_count = (
        len(profile_caps)
        if isinstance(profile_caps, list)
        else (
            len(data.get("capabilities", {}))
            if isinstance(data.get("capabilities"), dict)
            else 0
        )
    )
    print(
        format_validator_cli_output(
            "web-quality",
            args.profile,
            res,
            verbose=bool(args.verbose),
            as_json=bool(args.as_json),
            item_count=item_count,
            item_label="caps",
            details=details,
        )
    )
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
