"""Shared additive v1 quality manifest validation and compact CLI output helpers.

Used by validate_quality_contract.py and all 6 stack provider validators
(flutter, rust, web, python, android, ios) to enforce uniform additive v1
contract validation and compact single-line PASS CLI output with Python 3
stdlib only.
"""

from __future__ import annotations

from collections.abc import Sequence
import json
import math
import os
import re
import shutil
import stat
import time
from pathlib import Path, PurePosixPath
from typing import Any

ALLOWED_PROFILES: tuple[str, ...] = ("pr", "epic", "scheduled", "release")
FAIL_FAST_PROFILES: frozenset[str] = frozenset({"pr", "epic"})
POOL_MOUNT_MODES: tuple[str, ...] = ("symlink", "cow_copy")
POOL_MOUNT_ENTRY_KEYS: frozenset[str] = frozenset({"path", "mode", "optional"})
FORBIDDEN_SYMLINK_POOL_MOUNT_SEGMENTS: frozenset[str] = frozenset(
    {".gradle", ".build", "build", ".dart_tool", "target"}
)
DEFAULT_MIN_FREE_DISK_GB: float = 12.0
DEFAULT_PROFRAW_MIN_AGE_SECONDS: float = 30.0
_BYTES_PER_GIB: int = 1024**3
_PROFRAW_PRUNE_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".worktrees",
        "node_modules",
        "target",
        "build",
        ".dart_tool",
        "Pods",
        "DerivedData",
    }
)
_NON_HERMETIC_TEST_CLOSURE_PREFIXES: frozenset[str] = frozenset({"docs", ".devtool"})
TRIAGE_SURFACE_CATEGORIES: tuple[str, ...] = (
    "signature",
    "api_wire",
    "persistence",
    "concurrency",
    "test_weakening",
)
UNIFIED_CAPABILITIES: tuple[str, ...] = (
    "anti_stub",
    "security",
    "security_deps",
    "pr_diff_audit",
    "workspace_audit",
    "pr_impact",
    "workspace_impact",
    "license",
)
EXTENSION_PATTERN = re.compile(r"^\.[a-z0-9]+$")
CAPABILITY_NAME_PATTERN = re.compile(r"^[a-z0-9_]+$")
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")

TASK_TIER_B_LIST_KEYS: tuple[str, ...] = (
    "format_prefixes",
    "lint_prefixes",
    "typecheck_prefixes",
    "boundary_prefixes",
    "boundary_triggers",
)
TASK_TIER_B_ALLOWED_KEYS: frozenset[str] = frozenset(
    (*TASK_TIER_B_LIST_KEYS, "require_all_allowed_files_in_format")
)
COVERAGE_PATH_KEYS: tuple[str, ...] = ("lcov_path", "report_path", "profdata_path")
CAPABILITY_CACHE_KEYS: frozenset[str] = frozenset(
    {"closure", "artifacts", "required_outputs", "key_commands"}
)
_VALIDATOR_SCHEMA_BY_LABEL: dict[str, str] = {
    "registry": "skills/quality_check/resources/schemas/check-quality.schema.json",
    "result": "skills/quality_check/resources/schemas/provider-result.schema.json",
    "android-quality": (
        "skills/android-quality-check/resources/schemas/android-quality.schema.json"
    ),
    "flutter-quality": (
        "skills/flutter-quality-check/resources/schemas/flutter-quality.schema.json"
    ),
    "ios-quality": "skills/ios-quality-check/resources/schemas/ios-quality.schema.json",
    "python-quality": (
        "skills/python-quality-check/resources/schemas/python-quality.schema.json"
    ),
    "rust-quality": (
        "skills/rust-quality-check/resources/schemas/rust-quality.schema.json"
    ),
    "web-quality": "skills/web-quality-check/resources/schemas/web-quality.schema.json",
}
TEST_ROUTING_GLOB_KEYS: tuple[str, ...] = (
    "canonical_test_globs",
    "forbidden_test_globs",
    "paired_source_globs",
    "lcov_unit_test_globs",
)
TEST_ROUTING_KEYS: tuple[str, ...] = (
    *TEST_ROUTING_GLOB_KEYS,
    "cache_bust_extensions",
)


def _finding(code: str, message: str, **extra: Any) -> dict[str, Any]:
    finding: dict[str, Any] = {"code": code, "message": message}
    finding.update(extra)
    return finding


def is_safe_relative_path(raw: Any) -> bool:
    """Return True if raw is a non-empty relative path without '..' traversal."""
    if not isinstance(raw, str):
        return False
    stripped = raw.strip()
    if not stripped or "\x00" in stripped:
        return False
    if stripped.startswith(("/", "\\")) or _WINDOWS_DRIVE_RE.match(stripped):
        return False
    if Path(stripped).is_absolute() or PurePosixPath(stripped).is_absolute():
        return False
    segments = re.split(r"[/\\]+", stripped)
    return ".." not in segments


def should_skip_after_failure(
    *,
    cap_is_heavy: bool,
    prior_statuses: Sequence[str],
    profile: str,
    fail_fast: bool,
    already_skipping: bool,
) -> bool:
    """Return True when a capability must be skipped because an earlier one of its provider failed.

    The first heavy capability reached after a FAIL or BLOCKED capability starts the
    skipping; once it has started every later capability of the provider is skipped.
    """
    if already_skipping:
        return True
    return (
        fail_fast
        and profile in FAIL_FAST_PROFILES
        and cap_is_heavy
        and any(status in ("FAIL", "BLOCKED") for status in prior_statuses)
    )


def validate_pool_mounts(pool_mounts: Any) -> list[dict[str, Any]]:
    """Validate optional top-level 'pool_mounts' array in check_quality.json."""
    findings: list[dict[str, Any]] = []
    if not isinstance(pool_mounts, list):
        findings.append(
            _finding(
                "invalid_pool_mounts_format",
                "Optional 'pool_mounts' must be an array of {path, mode, optional} objects",
                field="pool_mounts",
            )
        )
        return findings

    for idx, entry in enumerate(pool_mounts):
        if not isinstance(entry, dict):
            findings.append(
                _finding(
                    "invalid_pool_mounts_format",
                    f"pool_mounts[{idx}] must be an object with 'path' and 'mode'",
                    field=f"pool_mounts[{idx}]",
                )
            )
            continue

        for key in sorted(entry.keys()):
            if key not in POOL_MOUNT_ENTRY_KEYS:
                findings.append(
                    _finding(
                        "unknown_field",
                        f"Unknown field '{key}' in pool_mounts[{idx}]",
                        field=f"pool_mounts[{idx}].{key}",
                    )
                )

        mount_path = entry.get("path")
        if not is_safe_relative_path(mount_path):
            findings.append(
                _finding(
                    "invalid_pool_mount_path",
                    f"pool_mounts[{idx}].path '{mount_path}' must be a non-empty relative path without '..' traversal",
                    field=f"pool_mounts[{idx}].path",
                )
            )

        mount_mode = entry.get("mode")
        if not isinstance(mount_mode, str) or mount_mode not in POOL_MOUNT_MODES:
            findings.append(
                _finding(
                    "invalid_pool_mount_mode",
                    f"pool_mounts[{idx}].mode '{mount_mode}' must be one of {list(POOL_MOUNT_MODES)}",
                    field=f"pool_mounts[{idx}].mode",
                )
            )
        elif (
            mount_mode == "symlink"
            and isinstance(mount_path, str)
            and is_safe_relative_path(mount_path)
        ):
            segments = [seg for seg in re.split(r"[/\\]+", mount_path.strip()) if seg]
            forbidden = [
                seg for seg in segments if seg in FORBIDDEN_SYMLINK_POOL_MOUNT_SEGMENTS
            ]
            if forbidden:
                findings.append(
                    _finding(
                        "forbidden_symlink_pool_mount",
                        (
                            f"pool_mounts[{idx}] cannot use mode 'symlink' on mutable "
                            f"build/lock/coverage directory '{mount_path}' "
                            f"(matched segment '{forbidden[0]}'); use mode 'cow_copy' instead"
                        ),
                        field=f"pool_mounts[{idx}].mode",
                    )
                )

        if "optional" in entry and not isinstance(entry["optional"], bool):
            findings.append(
                _finding(
                    "invalid_pool_mount_optional",
                    f"pool_mounts[{idx}].optional must be a boolean",
                    field=f"pool_mounts[{idx}].optional",
                )
            )

    return findings


def _is_symlink_safe(path: Path) -> bool:
    try:
        return path.is_symlink()
    except OSError:
        return True


def check_free_disk_headroom(
    path: Path | str,
    *,
    min_free_gb: float = DEFAULT_MIN_FREE_DISK_GB,
) -> dict[str, Any] | None:
    """Return a 'low_disk_space' finding when free disk space at path is below min_free_gb."""
    if (
        isinstance(min_free_gb, bool)
        or not isinstance(min_free_gb, (int, float))
        or not math.isfinite(min_free_gb)
        or min_free_gb <= 0.0
    ):
        return None

    probe = Path(os.path.abspath(str(path)))
    while not probe.exists():
        parent = probe.parent
        if parent == probe:
            break
        probe = parent

    try:
        usage = shutil.disk_usage(probe)
    except OSError:
        return None

    free_bytes = int(usage.free)
    if free_bytes >= min_free_gb * _BYTES_PER_GIB:
        return None

    free_gb = free_bytes / float(_BYTES_PER_GIB)
    return _finding(
        "low_disk_space",
        (
            f"Free disk space at '{probe}' is {free_gb:.2f} GiB, "
            f"below required {min_free_gb:g} GiB minimum headroom; "
            "reclaim space before running mobile quality checks"
        ),
        free_gb=round(free_gb, 3),
        min_free_gb=float(min_free_gb),
        location=str(probe),
    )


def _unlink_if_stale_profraw(
    entry: Path,
    now: float,
    min_age_seconds: float,
) -> bool:
    try:
        if entry.is_symlink():
            return False
        st = entry.lstat()
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode) or now - st.st_mtime < min_age_seconds:
        return False
    try:
        entry.unlink()
    except OSError:
        return False
    return True


def sweep_stale_profraw(
    root: Path | str,
    *,
    min_age_seconds: float = DEFAULT_PROFRAW_MIN_AGE_SECONDS,
    search_dirs: Sequence[Path] | None = None,
) -> list[Path]:
    """Delete aged non-symlink regular *.profraw files while skipping pruned build trees."""
    root_path = Path(root)
    effective_min_age = max(0.0, float(min_age_seconds))
    now = time.time()
    candidates = (
        [Path(d) if Path(d).is_absolute() else root_path / d for d in search_dirs]
        if search_dirs is not None
        else [root_path]
    )
    removed: list[Path] = []

    for base_dir in candidates:
        try:
            if base_dir.is_symlink() or not base_dir.is_dir():
                continue
        except OSError:
            continue

        for dirpath, dirnames, filenames in os.walk(
            base_dir,
            topdown=True,
            onerror=lambda _err: None,
            followlinks=False,
        ):
            current = Path(dirpath)
            dirnames[:] = sorted(
                d
                for d in dirnames
                if d not in _PROFRAW_PRUNE_DIRS and not _is_symlink_safe(current / d)
            )
            for filename in sorted(filenames):
                if not filename.endswith(".profraw"):
                    continue
                entry = current / filename
                if _unlink_if_stale_profraw(entry, now, effective_min_age):
                    removed.append(entry)

    return removed


def validate_mobile_test_closure_hygiene(
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    """Reject non-hermetic 'docs' or '.devtool' prefixes inside capability_cache.test.closure."""
    cache = config.get("capability_cache")
    if not isinstance(cache, dict):
        return []
    test_entry = cache.get("test")
    if not isinstance(test_entry, dict):
        return []
    closure = test_entry.get("closure")
    if not isinstance(closure, list):
        return []

    findings: list[dict[str, Any]] = []
    for idx, raw_path in enumerate(closure):
        if not isinstance(raw_path, str) or not is_safe_relative_path(raw_path):
            continue
        segments = [
            seg for seg in re.split(r"[/\\]+", raw_path.strip()) if seg and seg != "."
        ]
        if segments and segments[0] in _NON_HERMETIC_TEST_CLOSURE_PREFIXES:
            findings.append(
                _finding(
                    "non_hermetic_test_closure",
                    (
                        f"capability_cache.test.closure[{idx}] '{raw_path}' includes "
                        f"non-hermetic documentation/ledger prefix '{segments[0]}'; "
                        "exclude 'docs' and '.devtool' from test cache closures"
                    ),
                    capability="test",
                    field=f"capability_cache.test.closure[{idx}]",
                )
            )
    return findings


def validate_dual_floor_coverage(
    coverage_val: Any,
    *,
    capability: str = "coverage",
) -> list[dict[str, Any]]:
    """Validate optional additive dual-floor fields inside capabilities.coverage."""
    if not isinstance(coverage_val, dict):
        return []

    findings: list[dict[str, Any]] = []

    for fraction_key in ("min_package_coverage", "min_diff_coverage"):
        if fraction_key in coverage_val:
            val = coverage_val[fraction_key]
            if (
                isinstance(val, bool)
                or not isinstance(val, (int, float))
                or val < 0
                or val > 1.0
            ):
                findings.append(
                    _finding(
                        "invalid_coverage_threshold",
                        f"Coverage '{fraction_key}' must be a number between 0.0 and 1.0",
                        capability=capability,
                        field=f"coverage.{fraction_key}",
                    )
                )

    if "exclude_package_floor" in coverage_val:
        excl = coverage_val["exclude_package_floor"]
        if not isinstance(excl, list) or not all(
            isinstance(item, str) and bool(item.strip()) for item in excl
        ):
            findings.append(
                _finding(
                    "invalid_coverage_config",
                    "Coverage 'exclude_package_floor' must be an array of non-empty strings",
                    capability=capability,
                    field="coverage.exclude_package_floor",
                )
            )

    for str_key in ("diff_base", *COVERAGE_PATH_KEYS):
        if str_key in coverage_val:
            sval = coverage_val[str_key]
            if not isinstance(sval, str) or not sval.strip():
                findings.append(
                    _finding(
                        "invalid_coverage_config",
                        f"Coverage '{str_key}' must be a non-empty string",
                        capability=capability,
                        field=f"coverage.{str_key}",
                    )
                )

    if "package_floors" in coverage_val:
        pf_val = coverage_val["package_floors"]
        if not is_safe_relative_path(pf_val):
            findings.append(
                _finding(
                    "invalid_coverage_config",
                    f"Coverage 'package_floors' path '{pf_val}' must be a non-empty relative path without '..' traversal",
                    capability=capability,
                    field="coverage.package_floors",
                )
            )

    return findings


def _validate_capability_cache(cache: Any, capabilities: Any) -> list[dict[str, Any]]:
    """Validate the optional top-level 'capability_cache' declaration against the declared capabilities."""
    if not isinstance(cache, dict):
        return [
            _finding(
                "invalid_capability_cache",
                "Optional 'capability_cache' must be an object mapping capability names to cache entries",
                field="capability_cache",
            )
        ]
    declared = capabilities if isinstance(capabilities, dict) else {}
    findings: list[dict[str, Any]] = []

    def invalid(message: str, field: str) -> None:
        findings.append(_finding("invalid_capability_cache", message, field=field))

    for cap_name, entry in cache.items():
        field = f"capability_cache.{cap_name}"
        if cap_name not in declared:
            invalid(f"'{cap_name}' does not name a declared capability", field)
        if not isinstance(entry, dict):
            invalid(f"'{cap_name}' must be an object", field)
            continue
        for unknown in sorted(set(entry) - CAPABILITY_CACHE_KEYS):
            invalid(f"'{cap_name}' has unknown key '{unknown}'", f"{field}.{unknown}")
        for key, required in (
            ("closure", True),
            ("artifacts", False),
            ("required_outputs", False),
        ):
            paths = entry.get(key, None if required else [])
            if not isinstance(paths, list) or (required and not paths):
                kind = "a non-empty" if required else "an"
                invalid(
                    f"'{cap_name}.{key}' must be {kind} array of relative paths",
                    f"{field}.{key}",
                )
                continue
            for idx, path in enumerate(paths):
                if not is_safe_relative_path(path):
                    invalid(
                        f"{key}[{idx}] '{path}' must be a non-empty relative path without '..' traversal",
                        f"{field}.{key}[{idx}]",
                    )
                elif key in ("closure", "required_outputs") and (
                    any(char in path for char in "*?[") or path.lstrip().startswith(":")
                ):
                    target_kind = (
                        "a tracked file or directory"
                        if key == "closure"
                        else "a concrete file or directory"
                    )
                    invalid(
                        f"{key}[{idx}] '{path}' must name {target_kind}, not a glob or pathspec",
                        f"{field}.{key}[{idx}]",
                    )
        key_commands = entry.get("key_commands", [])
        if not isinstance(key_commands, list):
            invalid(
                f"'{cap_name}.key_commands' must be an array", f"{field}.key_commands"
            )
            key_commands = []
        for idx, argv in enumerate(key_commands):
            if (
                not isinstance(argv, list)
                or not argv
                or not all(isinstance(arg, str) for arg in argv)
            ):
                invalid(
                    f"key_commands[{idx}] must be a non-empty array of strings",
                    f"{field}.key_commands[{idx}]",
                )
    return findings


def validate_additive_provider_fields(config: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate optional additive v1 top-level keys on any stack provider manifest."""
    findings: list[dict[str, Any]] = []

    if "standards_catalog" in config:
        catalog_path = config["standards_catalog"]
        if not is_safe_relative_path(catalog_path):
            findings.append(
                _finding(
                    "invalid_standards_catalog_path",
                    f"Optional 'standards_catalog' path '{catalog_path}' must be a non-empty relative path without '..' traversal",
                    field="standards_catalog",
                )
            )

    if "extensions" in config:
        exts = config["extensions"]
        if (
            not isinstance(exts, list)
            or len(exts) == 0
            or not all(
                isinstance(ext, str) and bool(EXTENSION_PATTERN.match(ext))
                for ext in exts
            )
        ):
            findings.append(
                _finding(
                    "invalid_extensions",
                    "Optional 'extensions' must be a non-empty array of lowercase dot-prefixed extensions matching ^\\.[a-z0-9]+$",
                    field="extensions",
                )
            )

    if "task_tier_b" in config:
        ttb = config["task_tier_b"]
        if not isinstance(ttb, dict):
            findings.append(
                _finding(
                    "invalid_task_tier_b",
                    "Optional 'task_tier_b' must be an object",
                    field="task_tier_b",
                )
            )
        else:
            for key in sorted(ttb.keys()):
                if key not in TASK_TIER_B_ALLOWED_KEYS:
                    findings.append(
                        _finding(
                            "invalid_task_tier_b",
                            f"Unknown field '{key}' in 'task_tier_b'",
                            field=f"task_tier_b.{key}",
                        )
                    )
            for list_key in TASK_TIER_B_LIST_KEYS:
                if list_key in ttb:
                    val = ttb[list_key]
                    if not isinstance(val, list) or not all(
                        isinstance(item, str) and bool(item.strip()) for item in val
                    ):
                        findings.append(
                            _finding(
                                "invalid_task_tier_b",
                                f"task_tier_b.{list_key} must be an array of non-empty strings",
                                field=f"task_tier_b.{list_key}",
                            )
                        )
            if "require_all_allowed_files_in_format" in ttb and not isinstance(
                ttb["require_all_allowed_files_in_format"], bool
            ):
                findings.append(
                    _finding(
                        "invalid_task_tier_b",
                        "task_tier_b.require_all_allowed_files_in_format must be a boolean",
                        field="task_tier_b.require_all_allowed_files_in_format",
                    )
                )

    if "triage_surfaces" in config:
        surfaces = config["triage_surfaces"]
        if not isinstance(surfaces, dict):
            findings.append(
                _finding(
                    "invalid_triage_surfaces_format",
                    "Optional 'triage_surfaces' must be an object mapping category names to regex string arrays",
                    field="triage_surfaces",
                )
            )
        else:
            for category in sorted(surfaces.keys()):
                if category not in TRIAGE_SURFACE_CATEGORIES:
                    findings.append(
                        _finding(
                            "unknown_triage_surface_category",
                            f"Unknown triage_surfaces category '{category}'; allowed: {', '.join(TRIAGE_SURFACE_CATEGORIES)}",
                            field=f"triage_surfaces.{category}",
                        )
                    )
                    continue
                patterns = surfaces[category]
                if not isinstance(patterns, list):
                    findings.append(
                        _finding(
                            "invalid_triage_surfaces_format",
                            f"triage_surfaces.{category} must be an array of regex strings",
                            field=f"triage_surfaces.{category}",
                        )
                    )
                    continue
                for idx, pattern in enumerate(patterns):
                    if not isinstance(pattern, str) or not pattern:
                        findings.append(
                            _finding(
                                "invalid_triage_surface_regex",
                                f"triage_surfaces.{category}[{idx}] must be a non-empty regex string",
                                field=f"triage_surfaces.{category}[{idx}]",
                            )
                        )
                        continue
                    try:
                        re.compile(pattern)
                    except re.error as err:
                        findings.append(
                            _finding(
                                "invalid_triage_surface_regex",
                                f"Invalid regex in triage_surfaces.{category}[{idx}] ('{pattern}'): {err}",
                                field=f"triage_surfaces.{category}[{idx}]",
                            )
                        )

    if "test_routing" in config:
        routing = config["test_routing"]
        if not isinstance(routing, dict):
            findings.append(
                _finding(
                    "invalid_test_routing",
                    "Optional 'test_routing' must be an object",
                    field="test_routing",
                )
            )
        else:
            allowed_routing_keys = frozenset(TEST_ROUTING_KEYS)
            for key in sorted(routing.keys()):
                if key not in allowed_routing_keys:
                    findings.append(
                        _finding(
                            "invalid_test_routing",
                            f"Unknown field '{key}' in 'test_routing'; allowed: {', '.join(TEST_ROUTING_KEYS)}",
                            field=f"test_routing.{key}",
                        )
                    )
                    continue
                val = routing[key]
                if not isinstance(val, list) or len(val) == 0:
                    findings.append(
                        _finding(
                            "invalid_test_routing",
                            f"test_routing.{key} must be a non-empty array of strings",
                            field=f"test_routing.{key}",
                        )
                    )
                    continue
                if key == "cache_bust_extensions":
                    for idx, ext in enumerate(val):
                        if not isinstance(ext, str) or not EXTENSION_PATTERN.match(ext):
                            findings.append(
                                _finding(
                                    "invalid_test_routing",
                                    f"test_routing.cache_bust_extensions[{idx}] must be a lowercase dot-prefixed extension matching ^\\.[a-z0-9]+$",
                                    field=f"test_routing.cache_bust_extensions[{idx}]",
                                )
                            )
                else:
                    for idx, glob_pat in enumerate(val):
                        if not is_safe_relative_path(glob_pat):
                            findings.append(
                                _finding(
                                    "invalid_test_routing",
                                    f"test_routing.{key}[{idx}] '{glob_pat}' must be a non-empty relative glob without '..' traversal",
                                    field=f"test_routing.{key}[{idx}]",
                                )
                            )

    if "proof_keep_globs" in config:
        keep_globs = config["proof_keep_globs"]
        if (
            not isinstance(keep_globs, list)
            or len(keep_globs) == 0
            or not all(isinstance(glob, str) and bool(glob) for glob in keep_globs)
        ):
            findings.append(
                _finding(
                    "invalid_proof_keep_globs",
                    "Optional 'proof_keep_globs' must be a non-empty array of non-empty strings",
                    field="proof_keep_globs",
                )
            )

    if "run_before_review" in config:
        run_before_review = config["run_before_review"]
        if not isinstance(run_before_review, list):
            findings.append(
                _finding(
                    "invalid_run_before_review",
                    "Optional 'run_before_review' must be an array of declared capability name strings matching ^[a-z0-9_]+$",
                    field="run_before_review",
                )
            )
        else:
            raw_caps = config.get("capabilities")
            declared_caps = raw_caps if isinstance(raw_caps, dict) else {}
            seen_rbr: set[str] = set()
            for idx, cap_name in enumerate(run_before_review):
                if (
                    isinstance(cap_name, bool)
                    or not isinstance(cap_name, str)
                    or not CAPABILITY_NAME_PATTERN.match(cap_name)
                ):
                    findings.append(
                        _finding(
                            "invalid_run_before_review",
                            f"run_before_review[{idx}] '{cap_name}' must be a non-empty capability name matching ^[a-z0-9_]+$",
                            field=f"run_before_review[{idx}]",
                        )
                    )
                elif cap_name not in declared_caps:
                    findings.append(
                        _finding(
                            "invalid_run_before_review",
                            f"run_before_review[{idx}] '{cap_name}' does not name a declared capability",
                            field=f"run_before_review[{idx}]",
                        )
                    )
                elif cap_name in seen_rbr:
                    findings.append(
                        _finding(
                            "invalid_run_before_review",
                            f"run_before_review[{idx}] '{cap_name}' is duplicated",
                            field=f"run_before_review[{idx}]",
                        )
                    )
                else:
                    seen_rbr.add(cap_name)

    if "heavy_capabilities" in config:
        heavy_caps = config["heavy_capabilities"]
        if not isinstance(heavy_caps, list):
            findings.append(
                _finding(
                    "invalid_heavy_capabilities",
                    "Optional 'heavy_capabilities' must be an array of capability name strings matching ^[a-z0-9_]+$",
                    field="heavy_capabilities",
                )
            )
        else:
            for idx, cap_name in enumerate(heavy_caps):
                if not isinstance(cap_name, str) or not CAPABILITY_NAME_PATTERN.match(
                    cap_name
                ):
                    findings.append(
                        _finding(
                            "invalid_heavy_capabilities",
                            f"heavy_capabilities[{idx}] '{cap_name}' must be a non-empty capability name matching ^[a-z0-9_]+$",
                            field=f"heavy_capabilities[{idx}]",
                        )
                    )

    if "capability_cache" in config:
        findings.extend(
            _validate_capability_cache(
                config["capability_cache"], config.get("capabilities")
            )
        )

    return findings


def read_kit_provenance(schema_path: Path | str | None = None) -> dict[str, str]:
    """Read installed kit name/version from plugin.json and optional relative schema path."""
    kit_root = Path(__file__).resolve().parents[4]
    name = "d3nexus"
    version = "unknown"
    plugin_file = kit_root / "plugin.json"
    try:
        raw = json.loads(plugin_file.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw_name = raw.get("name")
            if isinstance(raw_name, str) and raw_name.strip():
                name = raw_name.strip()
            raw_version = raw.get("version")
            if isinstance(raw_version, str) and raw_version.strip():
                version = raw_version.strip()
    except (OSError, ValueError):
        pass

    provenance: dict[str, str] = {
        "name": name,
        "version": version,
        "kit_root": str(kit_root),
    }
    if schema_path is not None:
        raw_schema = str(schema_path).strip()
        if raw_schema:
            candidate = Path(raw_schema)
            if candidate.is_absolute():
                try:
                    rel_schema = candidate.resolve().relative_to(kit_root).as_posix()
                except ValueError:
                    rel_schema = candidate.as_posix()
            else:
                rel_schema = candidate.as_posix()
            provenance["schema"] = rel_schema
    return provenance


def _resolve_result_provenance(
    label: str,
    result: dict[str, Any],
    schema_path: Path | str | None = None,
) -> dict[str, str]:
    resolved_schema = (
        schema_path
        if schema_path is not None
        else _VALIDATOR_SCHEMA_BY_LABEL.get(label)
    )
    existing = result.get("kit_provenance")
    if isinstance(existing, dict):
        prov = {str(k): str(v) for k, v in existing.items()}
        if "schema" not in prov and resolved_schema is not None:
            computed = read_kit_provenance(resolved_schema)
            if "schema" in computed:
                prov["schema"] = computed["schema"]
        return prov
    return read_kit_provenance(resolved_schema)


def format_validator_cli_output(
    label: str,
    profile: str | None,
    result: dict[str, Any],
    *,
    verbose: bool = False,
    as_json: bool = False,
    item_count: int | None = None,
    item_label: str = "caps",
    details: list[str] | None = None,
    schema_path: Path | str | None = None,
) -> str:
    """Format validator CLI stdout according to the compact 1-line PASS contract."""
    status = str(result.get("status", "BLOCKED"))
    if as_json:
        if status != "PASS":
            enriched = dict(result)
            enriched["kit_provenance"] = _resolve_result_provenance(
                label, result, schema_path
            )
            return json.dumps(enriched, indent=2)
        return json.dumps(result, indent=2)

    raw_findings = result.get("findings")
    findings: list[dict[str, Any]] = (
        raw_findings if isinstance(raw_findings, list) else []
    )

    meta_parts: list[str] = []
    if profile:
        meta_parts.append(f"profile={profile}")
    if item_count is not None:
        meta_parts.append(f"{item_label}={item_count}")
    if status != "PASS":
        meta_parts.append(f"findings={len(findings)}")
    meta_suffix = f" ({', '.join(meta_parts)})" if meta_parts else ""
    prov_suffix = ""
    if status != "PASS":
        prov = _resolve_result_provenance(label, result, schema_path)
        kit_name = prov.get("name", "d3nexus")
        kit_version = prov.get("version", "unknown")
        schema_rel = prov.get("schema")
        if schema_rel:
            prov_suffix = f" [kit={kit_name}@{kit_version}, schema={schema_rel}]"
        else:
            prov_suffix = f" [kit={kit_name}@{kit_version}]"
    summary = f"{status}: {label}{meta_suffix}{prov_suffix}"

    if status == "PASS" and not verbose:
        return summary

    lines = [summary]
    if status != "PASS":
        for finding in findings:
            code = finding.get("code", "unknown")
            message = finding.get("message", "")
            ctx_parts = [
                f"{key}={finding[key]}"
                for key in ("provider_id", "capability", "field", "profile", "location")
                if finding.get(key)
            ]
            ctx = f" [{', '.join(ctx_parts)}]" if ctx_parts else ""
            lines.append(f"  - {code}: {message}{ctx}")
    elif details:
        for item in details:
            lines.append(f"  - {item}")
    else:
        lines.append("  findings: 0")

    return "\n".join(lines)
