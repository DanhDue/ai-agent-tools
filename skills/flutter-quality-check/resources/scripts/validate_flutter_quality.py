"""Validator and runner helpers for the Flutter quality capability configuration (.agents/quality/flutter-quality.json)."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

_QC_SCRIPTS_DIR = (
    Path(__file__).resolve().parents[3] / "quality_check" / "resources" / "scripts"
)
if str(_QC_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_QC_SCRIPTS_DIR))

from _provider_manifest_common import (  # type: ignore[import-not-found]  # noqa: E402
    DEFAULT_MIN_FREE_DISK_GB,
    DEFAULT_PROFRAW_MIN_AGE_SECONDS,
    check_free_disk_headroom,
    format_validator_cli_output,
    sweep_stale_profraw,
    validate_additive_provider_fields,
    validate_dual_floor_coverage,
    validate_mobile_test_closure_hygiene,
)

DEFAULT_STALE_WITHOUT_LSOF_SECONDS = 3600.0


def _finding(code: str, message: str, **extra: Any) -> dict[str, Any]:
    f = {"code": code, "message": message}
    f.update(extra)
    return f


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


def _is_flutter_test_capability(cap_name: str, cmd: Sequence[str]) -> bool:
    if cap_name == "test" or cap_name.startswith("test_"):
        return True
    if cap_name == "coverage":
        return any(
            token in arg.lower()
            for arg in cmd
            for token in ("test", "flutter", "melos")
        )
    return any(arg == "test" for arg in cmd)


def reap_orphaned_flutter_test_tmpdir(
    tmp_dir: Path | None = None,
    *,
    min_age_seconds: float = 30.0,
) -> list[Path]:
    """Reap stale, closed flutter_tools.*/flutter_test_* directories inside per-profile TMPDIR."""
    if tmp_dir is not None:
        base_tmp = Path(tmp_dir)
    else:
        env_tmp = os.environ.get("TMPDIR", "").strip()
        base_tmp = Path(env_tmp) if env_tmp else Path(tempfile.gettempdir())

    if not base_tmp.exists() or not base_tmp.is_dir():
        return []

    try:
        entries = sorted(base_tmp.iterdir(), key=lambda p: p.name)
    except OSError:
        return []

    lsof_bin = shutil.which("lsof")
    now = time.time()
    reaped: list[Path] = []

    for entry in entries:
        if not entry.name.startswith("flutter_tools.") or len(entry.name) <= len(
            "flutter_tools."
        ):
            continue
        if entry.is_symlink() or not entry.is_dir():
            continue

        try:
            children = list(entry.iterdir())
        except OSError:
            continue

        # Safety filter 1: only touch flutter_tools.* bundles holding at least one flutter_test_* child
        test_children = [c for c in children if c.name.startswith("flutter_test_")]
        if not test_children:
            continue

        # Safety filter 2a: skip recently modified directories or test children
        try:
            mtimes = [entry.stat(follow_symlinks=False).st_mtime]
            for child in test_children:
                mtimes.append(child.stat(follow_symlinks=False).st_mtime)
        except OSError:
            continue

        age_seconds = now - max(mtimes)
        if age_seconds < min_age_seconds:
            continue

        # Safety filter 2b: verify zero open file descriptors via lsof +D
        if lsof_bin is not None:
            try:
                proc = subprocess.run(
                    [lsof_bin, "+D", str(entry)],
                    capture_output=True,
                    text=True,
                    timeout=3.0,
                    check=False,
                )
            except (subprocess.SubprocessError, OSError):
                continue

            # Keep if lsof exited 0 or printed any open descriptor row (macOS non-root lsof can exit 1 with stdout)
            if proc.returncode == 0 or proc.stdout.strip():
                continue
            # Skip safely if lsof reported an error
            if proc.returncode != 1 or proc.stderr.strip():
                continue
        else:
            if age_seconds < max(min_age_seconds, DEFAULT_STALE_WITHOUT_LSOF_SECONDS):
                continue

        shutil.rmtree(entry, ignore_errors=True)
        if not entry.exists():
            reaped.append(entry)

    return reaped


def validate_flutter_config(
    config: dict[str, Any],
    requested_profile: str = "pr",
) -> dict[str, Any]:
    """Validate Flutter project capability manifest and check readiness for the requested profile."""
    findings: list[dict[str, Any]] = []

    if config.get("schema_version") != 1:
        findings.append(
            _finding(
                "unsupported_version",
                f"Unsupported schema_version '{config.get('schema_version')}', expected 1",
            )
        )

    findings.extend(validate_additive_provider_fields(config))
    findings.extend(validate_mobile_test_closure_hygiene(config))

    capabilities = config.get("capabilities", {})
    if not isinstance(capabilities, dict):
        findings.append(
            _finding("missing_capabilities", "Missing or invalid 'capabilities' object")
        )
        return {"status": "BLOCKED", "findings": findings}

    if len(capabilities) == 0:
        findings.append(_finding("empty_capabilities", "Capabilities object is empty"))

    for cap_name, cap_val in capabilities.items():
        if cap_name == "coverage":
            if not isinstance(cap_val, dict):
                findings.append(
                    _finding(
                        "invalid_coverage_config",
                        "Coverage capability must be an object",
                        capability=cap_name,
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
                profile=requested_profile,
            )
        )
    elif not isinstance(profile_caps, list):
        findings.append(
            _finding(
                "invalid_profile_format",
                f"Profile '{requested_profile}' must be an array of capability names",
                profile=requested_profile,
            )
        )
    else:
        if len(profile_caps) == 0:
            findings.append(
                _finding(
                    "empty_profile_selection",
                    f"Profile '{requested_profile}' has empty capability selection",
                    profile=requested_profile,
                )
            )
        for cap in profile_caps:
            if cap not in capabilities:
                findings.append(
                    _finding(
                        "missing_capability_definition",
                        f"Profile '{requested_profile}' requires capability '{cap}', which is not defined in capabilities",
                        capability=cap,
                    )
                )

        if requested_profile == "epic":
            for req_cap in ("boundaries", "test", "coverage"):
                if req_cap not in profile_caps:
                    findings.append(
                        _finding(
                            "missing_epic_capability",
                            f"Epic profile requires '{req_cap}' capability in profile selection",
                            capability=req_cap,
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


def _run_ffi_bindings_preflight(
    root_path: Path,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any] | None:
    """Invoke `scripts/ensure_bindings_flutter.sh` when present; return a blocker finding on failure."""
    root_path = root_path.resolve()
    script_path = root_path / "scripts" / "ensure_bindings_flutter.sh"
    if not script_path.is_file():
        return None
    try:
        proc = subprocess.run(
            ["bash", str(script_path)],
            cwd=str(root_path),
            capture_output=True,
            text=True,
            env=dict(env) if env is not None else None,
            check=False,
        )
    except OSError as exc:
        return _finding(
            "ffi_bindings_preflight_failed",
            f"Failed to execute scripts/ensure_bindings_flutter.sh: {exc}",
        )
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip()
        msg = (
            f"scripts/ensure_bindings_flutter.sh failed with exit code {proc.returncode}"
            + (f": {detail}" if detail else "")
        )
        return _finding("ffi_bindings_preflight_failed", msg)
    return None


def run_preflight(
    repo_root: Path | str,
    *,
    min_free_gb: float = DEFAULT_MIN_FREE_DISK_GB,
    sweep_profraw: bool = True,
) -> dict[str, Any]:
    """Run Flutter disk-headroom, stale *.profraw, and FFI bindings preflight checks."""
    root_path = Path(repo_root).resolve()
    swept = [str(p) for p in sweep_stale_profraw(root_path)] if sweep_profraw else []
    findings: list[dict[str, Any]] = []
    disk_finding = check_free_disk_headroom(root_path, min_free_gb=min_free_gb)
    if disk_finding is not None:
        findings.append(disk_finding)
    ffi_finding = _run_ffi_bindings_preflight(root_path)
    if ffi_finding is not None:
        findings.append(ffi_finding)
    return {
        "status": "BLOCKED" if findings else "PASS",
        "findings": findings,
        "swept_profraw": swept,
    }


def _resolve_repo_root(config_path: Path, explicit_root: str | None) -> Path:
    if explicit_root:
        return Path(explicit_root).resolve()
    resolved = config_path.resolve()
    if resolved.parent.name == "quality" and resolved.parent.parent.name == ".agents":
        return resolved.parents[2]
    return resolved.parent


def _resolve_min_free_gb(
    min_free_gb: float | None,
    env: Mapping[str, str],
) -> float | None:
    if min_free_gb is not None:
        return min_free_gb
    raw = (env.get("D3NEXUS_DISK_MIN_GB") or "").strip()
    if not raw:
        return None
    try:
        parsed = float(raw)
    except ValueError:
        return None
    if not math.isfinite(parsed) or parsed <= 0.0:
        return None
    return parsed


def run_capabilities(
    config: dict[str, Any],
    profile: str,
    repository_sha: str,
    repo_root: Path | str,
    base_ref: str = "main",
    provider_id: str = "flutter-core",
    skills_dir: Path | str | None = None,
    log_dir: Path | str | None = None,
    env: Mapping[str, str] | None = None,
    min_reap_age_seconds: float = 30.0,
    min_free_gb: float | None = None,
) -> dict[str, Any]:
    """Execute Flutter capabilities for the requested profile and return a Provider Result Contract v1 document."""
    start_time = time.time()
    root_path = Path(repo_root).resolve()
    validation = validate_flutter_config(config, requested_profile=profile)
    actual_started_head = _get_git_head(root_path)
    head_to_use = actual_started_head or repository_sha

    if validation["status"] == "BLOCKED":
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
            "duration": round(time.time() - start_time, 3),
            "blockers": validation["findings"],
            "warnings": [],
        }

    resolved_skills_dir = (
        Path(skills_dir).resolve()
        if skills_dir
        else Path(__file__).resolve().parents[3]
    )
    resolved_log_dir = (
        Path(log_dir)
        if log_dir is not None
        else (root_path / "build" / "quality" / provider_id)
    )
    resolved_log_dir.mkdir(parents=True, exist_ok=True)

    blockers: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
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
    caps_to_run: list[str] = config.get("profiles", {}).get(profile, [])
    child_env = dict(os.environ if env is None else env)
    raw_tmp = child_env.get("TMPDIR", "").strip()
    effective_tmp: Path | None = Path(raw_tmp) if raw_tmp else None
    effective_min_free_gb = _resolve_min_free_gb(min_free_gb, child_env)
    ffi_preflight_done = False

    for cap_name in caps_to_run:
        cap_val = capabilities.get(cap_name)
        cmd = cap_val.get("command", []) if isinstance(cap_val, dict) else cap_val
        substituted_cmd = [
            arg.replace("{skills_dir}", str(resolved_skills_dir)).replace(
                "{base_ref}", base_ref
            )
            for arg in cmd
        ]

        is_test_cap = _is_flutter_test_capability(cap_name, substituted_cmd)
        needs_ffi_preflight = is_test_cap or cap_name == "coverage"
        if is_test_cap:
            reap_orphaned_flutter_test_tmpdir(
                effective_tmp, min_age_seconds=min_reap_age_seconds
            )
            sweep_stale_profraw(
                root_path, min_age_seconds=DEFAULT_PROFRAW_MIN_AGE_SECONDS
            )

        check_start = time.time()
        log_file = resolved_log_dir / f"{cap_name}.log"
        check_status = "PASS"
        summary = f"Capability '{cap_name}' passed"
        check_duration = 0.0
        disk_blocked = False
        ffi_blocked = False

        if is_test_cap and effective_min_free_gb is not None:
            disk_finding = check_free_disk_headroom(
                root_path, min_free_gb=effective_min_free_gb
            )
            if disk_finding is not None:
                disk_blocked = True
                check_duration = round(time.time() - check_start, 3)
                check_status = "BLOCKED"
                summary = str(disk_finding["message"])
                log_file.write_text(
                    f"$ {' '.join(substituted_cmd)}\nBLOCKED: {summary}\n",
                    encoding="utf-8",
                )
                blockers.append({**disk_finding, "capability": cap_name})

        if not disk_blocked and needs_ffi_preflight and not ffi_preflight_done:
            ffi_preflight_done = True
            ffi_finding = _run_ffi_bindings_preflight(root_path, env=child_env)
            if ffi_finding is not None:
                ffi_blocked = True
                check_duration = round(time.time() - check_start, 3)
                check_status = "BLOCKED"
                summary = str(ffi_finding["message"])
                log_file.write_text(
                    f"$ bash {root_path / 'scripts' / 'ensure_bindings_flutter.sh'}\nBLOCKED: {summary}\n",
                    encoding="utf-8",
                )
                blockers.append({**ffi_finding, "capability": cap_name})

        if not disk_blocked and not ffi_blocked:
            try:
                try:
                    res = subprocess.run(
                        substituted_cmd,
                        cwd=str(root_path),
                        capture_output=True,
                        text=True,
                        env=child_env,
                        check=False,
                    )
                    check_duration = round(time.time() - check_start, 3)
                    log_file.write_text(
                        f"$ {' '.join(substituted_cmd)}\n"
                        f"[exit_code: {res.returncode}]\n"
                        f"--- STDOUT ---\n{res.stdout}\n"
                        f"--- STDERR ---\n{res.stderr}\n",
                        encoding="utf-8",
                    )
                    if "contract" in cap_name:
                        if res.returncode == 0:
                            check_status = "PASS"
                        elif res.returncode == 2:
                            check_status = "BLOCKED"
                            summary = f"Capability '{cap_name}' blocked: {res.stderr.strip() or res.stdout.strip()}"
                        else:
                            check_status = "FAIL"
                            summary = f"Capability '{cap_name}' failed: {res.stderr.strip() or res.stdout.strip()}"
                    elif res.returncode != 0:
                        check_status = "FAIL"
                        summary = (
                            f"Capability '{cap_name}' failed with exit code {res.returncode}: "
                            f"{res.stderr.strip() or res.stdout.strip()}"
                        )
                except (FileNotFoundError, PermissionError) as exc:
                    check_duration = round(time.time() - check_start, 3)
                    check_status = "BLOCKED"
                    summary = f"Binary execution blocker for '{cap_name}': {exc}"
                    log_file.write_text(
                        f"$ {' '.join(substituted_cmd)}\nERROR: {summary}\n",
                        encoding="utf-8",
                    )
                    blockers.append(
                        _finding(
                            "binary_execution_blocker",
                            summary,
                            capability=cap_name,
                        )
                    )
            finally:
                if is_test_cap:
                    reap_orphaned_flutter_test_tmpdir(
                        effective_tmp, min_age_seconds=min_reap_age_seconds
                    )
                    sweep_stale_profraw(
                        root_path, min_age_seconds=DEFAULT_PROFRAW_MIN_AGE_SECONDS
                    )

        evidence_id = f"{cap_name}-evidence"
        try:
            rel_log_path = str(log_file.relative_to(root_path))
        except ValueError:
            rel_log_path = str(log_file)

        checks.append(
            {
                "id": cap_name,
                "category": "coverage" if cap_name == "coverage" else "quality-check",
                "status": check_status,
                "source": " ".join(substituted_cmd),
                "duration": check_duration,
                "summary": summary,
                "evidence_refs": [evidence_id],
            }
        )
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

        if disk_blocked or ffi_blocked:
            break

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

    return {
        "provider_id": provider_id,
        "contract_version": 1,
        "profile": profile,
        "repository_sha": repository_sha,
        "status": overall_status,
        "checks": checks,
        "coverage": {},
        "evidence": evidence,
        "started_head": actual_started_head or repository_sha,
        "finished_head": actual_finished_head or repository_sha,
        "duration": round(time.time() - start_time, 3),
        "blockers": blockers,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate Flutter quality capability manifest."
    )
    parser.add_argument(
        "config_file", help="Path to .agents/quality/flutter-quality.json"
    )
    parser.add_argument(
        "--profile",
        default="pr",
        help="Requested profile (pr, epic, scheduled, release)",
    )
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="Run disk-headroom and stale *.profraw preflight checks",
    )
    parser.add_argument(
        "--repo-root",
        default=None,
        help="Repository root for --preflight (defaults to config file repository root)",
    )
    parser.add_argument(
        "--verbose", action="store_true", help="Expand capability breakdown on PASS"
    )
    parser.add_argument(
        "--json", dest="as_json", action="store_true", help="Emit full JSON output"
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
            res = validate_flutter_config(data, args.profile)
        except json.JSONDecodeError as err:
            res = {
                "status": "BLOCKED",
                "findings": [_finding("invalid_json", f"JSON parsing failed: {err}")],
            }

    if args.preflight:
        preflight_res = run_preflight(_resolve_repo_root(config_path, args.repo_root))
        merged_findings = sorted(
            [*res["findings"], *preflight_res["findings"]],
            key=lambda f: (
                f.get("code", ""),
                f.get("capability", ""),
                f.get("field", ""),
                f.get("message", ""),
            ),
        )
        res = {
            "status": (
                "BLOCKED"
                if res["status"] == "BLOCKED" or preflight_res["status"] == "BLOCKED"
                else "PASS"
            ),
            "findings": merged_findings,
            "swept_profraw": preflight_res["swept_profraw"],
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
            "flutter-quality",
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
