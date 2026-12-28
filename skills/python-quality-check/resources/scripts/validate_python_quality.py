"""Validator for Python quality capability configuration (.agents/quality/python-quality.json)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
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


def _finding(code: str, message: str, **extra: Any) -> dict[str, Any]:
    f = {"code": code, "message": message}
    f.update(extra)
    return f


def _validate_test_suite_capabilities(
    value: Any, capabilities: dict[str, Any]
) -> list[dict[str, Any]]:
    """One finding when the field is no list of distinct names of existing capabilities."""
    problems: list[str] = []
    if not isinstance(value, list):
        problems.append(f"must be a list of capability names, not {value!r}")
    else:
        unknown: list[Any] = []
        twice: list[Any] = []
        for index, name in enumerate(value):
            if (
                not (isinstance(name, str) and name in capabilities)
                and name not in unknown
            ):
                unknown.append(name)
            if name in value[:index] and name not in twice:
                twice.append(name)
        if unknown:
            problems.append(f"has no capability named {', '.join(map(repr, unknown))}")
        if twice:
            problems.append(f"lists {', '.join(map(repr, twice))} twice")
    if not problems:
        return []
    existing = ", ".join(sorted(capabilities))
    return [
        _finding(
            "invalid_test_suite_capabilities",
            f"Optional 'test_suite_capabilities' {' and '.join(problems)}; capabilities that exist: {existing}",
            field="test_suite_capabilities",
        )
    ]


def validate_python_config(
    config: dict[str, Any],
    requested_profile: str = "pr",
) -> dict[str, Any]:
    """Validate Python project capability manifest and check readiness for requested profile."""
    findings: list[dict[str, Any]] = []

    if config.get("schema_version") != 1:
        findings.append(
            _finding(
                "unsupported_version",
                f"Unsupported schema_version '{config.get('schema_version')}', expected 1",
            )
        )

    findings.extend(validate_additive_provider_fields(config))

    if "bootstrap" in config:
        bootstrap = config["bootstrap"]
        if not (
            isinstance(bootstrap, list)
            and len(bootstrap) > 0
            and all(
                isinstance(cmd, list)
                and len(cmd) > 0
                and all(isinstance(arg, str) and bool(arg.strip()) for arg in cmd)
                for cmd in bootstrap
            )
        ):
            findings.append(
                _finding(
                    "invalid_bootstrap_format",
                    "Optional 'bootstrap' field must be a non-empty array of non-empty string argument arrays",
                )
            )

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

    if "test_suite_capabilities" in config:
        findings.extend(
            _validate_test_suite_capabilities(
                config["test_suite_capabilities"], capabilities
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

        if (
            requested_profile == "epic"
            and "architecture" not in capabilities
            and "boundaries" not in capabilities
        ):
            findings.append(
                _finding(
                    "missing_architecture_authority",
                    "Epic profile requires an authoritative architecture or boundaries command in capabilities",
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


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate Python quality capability manifest."
    )
    parser.add_argument(
        "config_file", help="Path to .agents/quality/python-quality.json"
    )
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
            res = validate_python_config(data, args.profile)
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
            "python-quality",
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
