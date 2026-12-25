"""Validator and runner helpers for the Rust quality capability configuration (.agents/quality/rust-quality.json)."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any

_QC_SCRIPTS_DIR = (
    Path(__file__).resolve().parents[3] / "quality_check" / "resources" / "scripts"
)
if str(_QC_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_QC_SCRIPTS_DIR))

from _provider_manifest_common import (  # type: ignore[import-not-found]  # noqa: E402
    format_validator_cli_output,
    validate_additive_provider_fields,
    validate_dual_floor_coverage,
)

DEFAULT_LLVM_COV_MIN_FREE_BYTES = 10 * 1024**3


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


def _resolve_min_free_bytes(
    env: Mapping[str, str],
    min_free_bytes: int | None,
) -> int:
    if min_free_bytes is not None:
        return max(0, int(min_free_bytes))
    raw_val = env.get("D3NEXUS_LLVM_COV_MIN_FREE_BYTES", "").strip()
    if raw_val:
        try:
            return max(0, int(raw_val))
        except ValueError:
            pass
    return DEFAULT_LLVM_COV_MIN_FREE_BYTES


def _is_llvm_cov_capability(cap_name: str, cmd: Sequence[str]) -> bool:
    if cap_name == "coverage":
        return True
    return any("llvm-cov" in arg for arg in cmd)


def maybe_prune_incremental_cache_for_coverage(
    work_dir: Path,
    env: Mapping[str, str] | None = None,
    *,
    min_free_bytes: int | None = None,
) -> dict[str, Any]:
    """Prune Cargo incremental caches before llvm-cov when free disk headroom is below threshold."""
    root = Path(work_dir).resolve()
    effective_env: Mapping[str, str] = os.environ if env is None else env
    threshold = _resolve_min_free_bytes(effective_env, min_free_bytes)

    raw_target = effective_env.get("CARGO_TARGET_DIR", "").strip()
    if raw_target:
        target_candidate = Path(raw_target)
        target_dir = (
            target_candidate
            if target_candidate.is_absolute()
            else (root / target_candidate)
        )
    else:
        target_dir = root / "target"

    probe_dir = target_dir
    while not probe_dir.exists() and probe_dir != probe_dir.parent:
        probe_dir = probe_dir.parent
    if not probe_dir.exists():
        probe_dir = root

    free_bytes = shutil.disk_usage(probe_dir).free
    low_headroom = free_bytes < threshold
    pruned_paths: list[str] = []

    if low_headroom and not target_dir.is_symlink():
        resolved_target = target_dir.resolve()
        for rel_parts in (
            ("debug", "incremental"),
            ("llvm-cov-target", "debug", "incremental"),
        ):
            curr = target_dir
            has_symlink = False
            for part in rel_parts:
                curr = curr / part
                if curr.is_symlink():
                    has_symlink = True
                    break
            if has_symlink or not curr.is_dir():
                continue
            try:
                curr.resolve().relative_to(resolved_target)
            except ValueError:
                continue
            shutil.rmtree(curr, ignore_errors=True)
            if not curr.exists():
                pruned_paths.append(str(curr))

    note = ""
    if low_headroom:
        if pruned_paths:
            note = (
                f"Low disk headroom ({free_bytes} B free < {threshold} B threshold); "
                f"pruned Rust incremental cache: {', '.join(pruned_paths)}"
            )
        else:
            note = (
                f"Low disk headroom ({free_bytes} B free < {threshold} B threshold); "
                "no Rust incremental cache directories present to prune"
            )

    return {
        "pruned": len(pruned_paths) > 0,
        "low_headroom": low_headroom,
        "free_bytes": free_bytes,
        "threshold_bytes": threshold,
        "target_dir": str(target_dir),
        "pruned_paths": pruned_paths,
        "note": note,
    }


def validate_rust_config(
    config: dict[str, Any],
    requested_profile: str = "pr",
) -> dict[str, Any]:
    """Validate Rust project capability manifest and check readiness for the requested profile."""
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

        if requested_profile == "epic" and "architecture" not in capabilities:
            findings.append(
                _finding(
                    "missing_architecture_authority",
                    "Epic profile requires an authoritative project xtask architecture command in capabilities",
                    capability="architecture",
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


def run_capabilities(
    config: dict[str, Any],
    profile: str,
    repository_sha: str,
    repo_root: Path | str,
    base_ref: str = "main",
    provider_id: str = "rust-core",
    skills_dir: Path | str | None = None,
    log_dir: Path | str | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Execute Rust capabilities for the requested profile and return a Provider Result Contract v1 document."""
    start_time = time.time()
    root_path = Path(repo_root).resolve()
    validation = validate_rust_config(config, requested_profile=profile)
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

    for cap_name in caps_to_run:
        cap_val = capabilities.get(cap_name)
        cmd = cap_val.get("command", []) if isinstance(cap_val, dict) else cap_val
        substituted_cmd = [
            arg.replace("{skills_dir}", str(resolved_skills_dir)).replace(
                "{base_ref}", base_ref
            )
            for arg in cmd
        ]

        prune_note = ""
        if _is_llvm_cov_capability(cap_name, substituted_cmd):
            prune_info = maybe_prune_incremental_cache_for_coverage(
                root_path, env=child_env
            )
            if prune_info["pruned"] and prune_info["note"]:
                prune_note = prune_info["note"]
                warnings.append(
                    _finding(
                        "incremental_cache_pruned",
                        prune_note,
                        capability=cap_name,
                    )
                )

        check_start = time.time()
        log_file = resolved_log_dir / f"{cap_name}.log"
        check_status = "PASS"
        summary = f"Capability '{cap_name}' passed"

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
            note_header = f"[pre-check] {prune_note}\n" if prune_note else ""
            log_file.write_text(
                f"$ {' '.join(substituted_cmd)}\n"
                f"{note_header}"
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


def build_cache_hint(config_path: Path) -> str:
    """Return a warning when the Cargo workspace of the manifest lacks the shared compile mode."""
    root = config_path.resolve().parent.parent.parent
    if not (root / "Cargo.toml").is_file():
        return ""
    scripts_dir = str(Path(__file__).resolve().parents[4] / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        from _worktree_storage import (  # type: ignore[import-not-found]
            cargo_config_incremental,
        )
    except ImportError:
        return ""
    if cargo_config_incremental(root) is False:
        return ""
    return (
        "WARN: rust-build-cache: .cargo/config.toml does not set `[build] incremental = false`; "
        "see skills/rust-quality-check/references/rust-build-cache.md"
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate Rust quality capability manifest."
    )
    parser.add_argument("config_file", help="Path to .agents/quality/rust-quality.json")
    parser.add_argument(
        "--profile",
        default="pr",
        help="Requested profile (pr, epic, scheduled, release)",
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
            res = validate_rust_config(data, args.profile)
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
            "rust-quality",
            args.profile,
            res,
            verbose=bool(args.verbose),
            as_json=bool(args.as_json),
            item_count=item_count,
            item_label="caps",
            details=details,
        )
    )
    if res["status"] == "PASS" and (hint := build_cache_hint(config_path)):
        print(hint, file=sys.stderr)
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
