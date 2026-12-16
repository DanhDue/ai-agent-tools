#!/usr/bin/env python3
"""Sub-2-second pre-flight health check (`d3nexus doctor`) for repositories.

Standard library only plus sibling modules in `scripts/`. Evaluates five local,
read-only checks (`charter`, `quality_manifests`, `workspace_hygiene`,
`base_branch`, `review_and_quota`) without mutating the working tree or making
network calls by default (`--live-quota` opts into live quota probing).
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_KIT_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_KIT_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_KIT_SCRIPTS_DIR))

import _bookkeeping_paths  # noqa: E402
import back_pressure  # noqa: E402
import dev_config  # noqa: E402
import persona_config  # noqa: E402
import project_charter  # noqa: E402

_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
_ANGLE_PLACEHOLDER_RE: re.Pattern[str] = re.compile(r"<[A-Z][A-Z0-9_-]*>")
_LEADING_PLACEHOLDER_RE: re.Pattern[str] = re.compile(
    r"^\s*(?:TODO|TBD|CHANGEME)(?=\s|:|$)", re.IGNORECASE
)
_DEFAULT_CACHED_QUOTA_THRESHOLD: float = 0.10
_STATUS_TAGS: dict[str, str] = {"ok": "OK", "warn": "WARN", "fail": "FAIL"}
_AUXILIARY_QUALITY_FILES: frozenset[str] = frozenset(
    {
        "standards_catalog.json",
        "coverage_floors.json",
        "semver-baseline.json",
        "relocation_shims.json",
    }
)


def _format_check_line(name: str, status: str, detail: str) -> str:
    tag = _STATUS_TAGS.get(status, status.upper())
    return f"[{tag}] {name}: {detail}"


@dataclass(frozen=True)
class CheckResult:
    """Structured outcome for a single `doctor.py` pre-flight check."""

    name: str
    status: str
    detail: str
    warnings: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize this check result into a JSON-compatible dictionary."""
        return {
            "name": self.name,
            "status": self.status,
            "detail": self.detail,
            "warnings": list(self.warnings),
            "errors": list(self.errors),
            "data": dict(self.data),
        }

    def text_line(self) -> str:
        """Render the single-line human-readable status summary."""
        return _format_check_line(self.name, self.status, self.detail)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    return subprocess.run(
        ["git", "-C", str(root), *args],
        env=env,
        capture_output=True,
        check=False,
    )


def _resolve_real_home(real_home: Path | None) -> Path:
    if real_home is not None:
        return Path(real_home).expanduser()
    env_rh = os.environ.get("REAL_HOME", "").strip()
    if env_rh:
        if "/antigravity_homes" in env_rh:
            return Path(env_rh.split("/antigravity_homes", 1)[0])
        return Path(env_rh).expanduser()
    return persona_config.get_real_home()


def _resolve_base_ref(root: Path, explicit_base: str | None) -> str:
    if explicit_base is not None:
        stripped = explicit_base.strip()
        if not stripped:
            raise ValueError("--base must be a non-empty git ref")
        return stripped
    for branch in ("develop", "main"):
        res = _git(root, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}")
        if res.returncode == 0:
            return branch
    return "HEAD"


def _tracked_files(root: Path) -> list[str]:
    res = _git(root, "ls-files", "-z")
    if res.returncode != 0 or not res.stdout:
        return []
    return [
        entry.removeprefix("./")
        for entry in res.stdout.decode("utf-8", errors="replace").split("\0")
        if entry
    ]


def _check_charter(
    root: Path,
) -> tuple[CheckResult, project_charter.Charter | None, str]:
    try:
        charter = project_charter.load_charter(root)
    except project_charter.CharterError as exc:
        msg = f"invalid charter: {exc}"
        return (
            CheckResult(
                name="charter",
                status="fail",
                detail=msg,
                errors=(str(exc),),
                data={"present": True, "tier": "invalid"},
            ),
            None,
            "invalid",
        )

    if charter is None:
        msg = "charter absent (using lenient defaults)"
        return (
            CheckResult(
                name="charter",
                status="warn",
                detail=msg,
                warnings=(msg,),
                data={"present": False, "tier": "none"},
            ),
            None,
            "none",
        )

    tracked = _tracked_files(root)
    warnings: list[str] = []
    unmatched_lb: list[str] = []
    unmatched_bd: list[str] = []
    for glob in charter.load_bearing_paths:
        if not any(project_charter.path_matches(glob, rel) for rel in tracked):
            unmatched_lb.append(glob)
            warnings.append(f"load_bearing_paths glob matches 0 tracked files: {glob}")
    for glob in charter.behaviour_doc_paths:
        if not any(project_charter.path_matches(glob, rel) for rel in tracked):
            unmatched_bd.append(glob)
            warnings.append(f"behaviour_doc_paths glob matches 0 tracked files: {glob}")

    data: dict[str, Any] = {
        "present": True,
        "tier": charter.tier,
        "load_bearing_paths": list(charter.load_bearing_paths),
        "behaviour_doc_paths": list(charter.behaviour_doc_paths),
        "max_epics_awaiting_finish": charter.max_epics_awaiting_finish,
        "unmatched_load_bearing_paths": unmatched_lb,
        "unmatched_behaviour_doc_paths": unmatched_bd,
    }
    if warnings:
        unmatched_all = [*unmatched_lb, *unmatched_bd]
        return (
            CheckResult(
                name="charter",
                status="warn",
                detail=(
                    f"tier={charter.tier}; {len(warnings)} unmatched glob(s): "
                    f"{', '.join(unmatched_all)}"
                ),
                warnings=tuple(warnings),
                data=data,
            ),
            charter,
            charter.tier,
        )

    return (
        CheckResult(
            name="charter",
            status="ok",
            detail=(
                f"tier={charter.tier} "
                f"(load_bearing_paths={len(charter.load_bearing_paths)}, "
                f"behaviour_doc_paths={len(charter.behaviour_doc_paths)}, "
                f"max_awaiting={charter.max_epics_awaiting_finish})"
            ),
            data=data,
        ),
        charter,
        charter.tier,
    )


def _find_placeholder(val: str, *, check_leading: bool = True) -> str | None:
    angle = _ANGLE_PLACEHOLDER_RE.search(val)
    if angle is not None:
        return angle.group(0)
    if check_leading:
        leading = _LEADING_PLACEHOLDER_RE.match(val)
        if leading is not None:
            return leading.group(0).strip()
    return None


def _scan_placeholders(
    value: Any,
    path_label: str,
    fname: str,
    errors: list[str],
    *,
    check_leading: bool = True,
) -> None:
    if isinstance(value, str):
        placeholder = _find_placeholder(value, check_leading=check_leading)
        if placeholder is not None:
            errors.append(
                f"{fname}: unresolved placeholder '{placeholder}' in {path_label}"
            )
    elif isinstance(value, list):
        is_argv = path_label.startswith("capabilities.") and all(
            isinstance(item, str) for item in value
        )
        for idx, item in enumerate(value):
            _scan_placeholders(
                item,
                f"{path_label}[{idx}]",
                fname,
                errors,
                check_leading=check_leading and (not is_argv or idx == 0),
            )
    elif isinstance(value, dict):
        for key, item in value.items():
            _scan_placeholders(
                item,
                f"{path_label}.{key}",
                fname,
                errors,
                check_leading=check_leading,
            )


def _validate_manifest_file(manifest_path: Path) -> list[str]:
    fname = manifest_path.name
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"{fname}: invalid JSON ({exc})"]

    if not isinstance(data, dict):
        return [f"{fname}: manifest root must be a JSON object"]

    errors: list[str] = []
    if fname == "check_quality.json":
        if not isinstance(data.get("providers"), list):
            errors.append(f"{fname}: missing or invalid 'providers' list")
        return errors
    if fname == "standards_catalog.json":
        has_standards = isinstance(data.get("standards"), list)
        has_rules = isinstance(data.get("rules"), (list, dict))
        if (
            ("standards" in data and not has_standards)
            or ("rules" in data and not has_rules)
            or (not has_standards and not has_rules)
        ):
            errors.append(
                f"{fname}: missing or invalid 'standards' list or 'rules' collection"
            )
        return errors
    if fname in _AUXILIARY_QUALITY_FILES:
        return errors

    caps = data.get("capabilities")
    profs = data.get("profiles")
    if "capabilities" in data and not isinstance(caps, dict):
        errors.append(f"{fname}: 'capabilities' must be a JSON object")
    if "profiles" in data and not isinstance(profs, dict):
        errors.append(f"{fname}: 'profiles' must be a JSON object")
    if not isinstance(caps, dict) and not isinstance(profs, dict):
        errors.append(f"{fname}: requires 'capabilities' or 'profiles' object")

    if "heavy_capabilities" in data:
        heavy = data["heavy_capabilities"]
        if not isinstance(heavy, list) or any(
            not isinstance(item, str) or not item.strip() for item in heavy
        ):
            errors.append(
                f"{fname}: 'heavy_capabilities' must be a list of non-empty strings"
            )

    if isinstance(caps, dict):
        _scan_placeholders(caps, "capabilities", fname, errors)
    if isinstance(profs, dict):
        _scan_placeholders(profs, "profiles", fname, errors)
    return errors


def _check_quality_manifests(root: Path) -> CheckResult:
    quality_dir = root / ".agents" / "quality"
    if not quality_dir.is_dir():
        msg = ".agents/quality directory missing"
        return CheckResult(
            name="quality_manifests",
            status="warn",
            detail=msg,
            warnings=(msg,),
            data={"manifests": []},
        )

    manifest_files = sorted(p for p in quality_dir.glob("*.json") if p.is_file())
    if not manifest_files:
        msg = "no *.json manifests found in .agents/quality"
        return CheckResult(
            name="quality_manifests",
            status="warn",
            detail=msg,
            warnings=(msg,),
            data={"manifests": []},
        )

    errors: list[str] = []
    for manifest_path in manifest_files:
        errors.extend(_validate_manifest_file(manifest_path))

    names = [p.name for p in manifest_files]
    if errors:
        return CheckResult(
            name="quality_manifests",
            status="fail",
            detail="; ".join(errors),
            errors=tuple(errors),
            data={"manifests": names},
        )
    if all(name in _AUXILIARY_QUALITY_FILES for name in names):
        msg = (
            "no provider manifests or check_quality.json found in .agents/quality "
            f"(only auxiliary files: {', '.join(names)})"
        )
        return CheckResult(
            name="quality_manifests",
            status="warn",
            detail=msg,
            warnings=(msg,),
            data={"manifests": names},
        )
    return CheckResult(
        name="quality_manifests",
        status="ok",
        detail=f"{len(names)} manifest(s) valid ({', '.join(names)})",
        data={"manifests": names},
    )


def _registered_worktrees(root: Path) -> set[Path] | None:
    res = _git(root, "worktree", "list", "--porcelain")
    if res.returncode != 0:
        return None
    registered: set[Path] = set()
    for line in res.stdout.decode("utf-8", errors="replace").splitlines():
        if line.startswith("worktree "):
            raw_path = line[len("worktree ") :].strip()
            if raw_path:
                registered.add(Path(raw_path).resolve())
    return registered


def _check_workspace_hygiene(root: Path) -> CheckResult:
    warnings: list[str] = []
    orphans: list[str] = []
    stale_states: list[str] = []

    worktrees_dir = root / ".worktrees"
    if worktrees_dir.is_dir():
        registered = _registered_worktrees(root)
        if registered is not None:
            for child in sorted(worktrees_dir.iterdir()):
                if child.is_symlink():
                    continue
                if child.is_dir() and child.resolve() not in registered:
                    orphans.append(child.name)
                    warnings.append(f"orphan worktree directory: {child.name}")

    state_dir = root / ".devtool" / "state"
    if state_dir.is_dir():
        for md_file in sorted(state_dir.glob("*.md")):
            if md_file.name.lower().endswith(".vi.md"):
                continue
            try:
                landed = back_pressure.has_landed(root, md_file.stem)
            except (OSError, UnicodeDecodeError):
                landed = False
            if landed:
                stale_states.append(md_file.name)
                warnings.append(f"stale Done state ghost: {md_file.name}")

    data = {"orphan_worktrees": orphans, "stale_state_files": stale_states}
    if warnings:
        return CheckResult(
            name="workspace_hygiene",
            status="warn",
            detail="; ".join(warnings),
            warnings=tuple(warnings),
            data=data,
        )
    return CheckResult(
        name="workspace_hygiene",
        status="ok",
        detail="0 orphan worktrees, 0 stale Done state files",
        data=data,
    )


def _dirty_tracked_files(root: Path) -> list[str]:
    res = _git(root, "status", "--porcelain", "-z", "-uno")
    if res.returncode != 0 or not res.stdout:
        return []

    tokens = res.stdout.decode("utf-8", errors="replace").split("\0")
    dirty: list[str] = []
    title_only_vscode: bool | None = None
    idx = 0
    while idx < len(tokens):
        entry = tokens[idx]
        idx += 1
        if len(entry) < 4:
            continue
        xy = entry[:2]
        rel_path = entry[3:].replace("\\", "/").removeprefix("./")
        if "R" in xy or "C" in xy:
            idx += 1
        if _bookkeeping_paths.is_bookkeeping_path(rel_path):
            continue
        if rel_path == _bookkeeping_paths.VSCODE_SETTINGS:
            if title_only_vscode is None:
                title_only_vscode = _bookkeeping_paths.is_title_only_settings_change(
                    root
                )
            if title_only_vscode:
                continue
        dirty.append(rel_path)
    return dirty


def _check_base_branch(root: Path, base_ref: str) -> CheckResult:
    errors: list[str] = []
    warnings: list[str] = []

    rev = _git(root, "rev-parse", "--verify", "--quiet", f"{base_ref}^{{commit}}")
    base_resolved = rev.returncode == 0
    base_sha = (
        rev.stdout.decode("utf-8", errors="replace").strip() if base_resolved else ""
    )
    if not base_resolved:
        errors.append(f"base ref '{base_ref}' does not resolve to a commit")

    ev = back_pressure.evaluate(root, "")
    if ev.error:
        errors.append(f"back-pressure error: {ev.error}")
    elif ev.status == "stop":
        epics = ", ".join(ev.awaiting) if ev.awaiting else "none"
        errors.append(
            f"back-pressure stop on tier={ev.tier} "
            f"({len(ev.awaiting)}/{ev.limit} awaiting: {epics})"
        )
    elif ev.status == "warn":
        epics = ", ".join(ev.awaiting) if ev.awaiting else "none"
        warnings.append(
            f"back-pressure warn on tier={ev.tier} "
            f"({len(ev.awaiting)}/{ev.limit} awaiting: {epics})"
        )

    head_rev = _git(root, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    head_sha = (
        head_rev.stdout.decode("utf-8", errors="replace").strip()
        if head_rev.returncode == 0
        else ""
    )
    on_base_checkout = bool(base_sha and head_sha and head_sha == base_sha)

    dirty_files = _dirty_tracked_files(root)
    if dirty_files:
        dirty_scope = "on base checkout" if on_base_checkout else "in current checkout"
        warnings.append(f"dirty tracked files {dirty_scope}: {', '.join(dirty_files)}")

    data: dict[str, Any] = {
        "base_ref": base_ref,
        "base_resolved": base_resolved,
        "back_pressure": {
            "status": ev.status,
            "awaiting": list(ev.awaiting),
            "limit": ev.limit,
            "tier": ev.tier,
            "released": ev.released,
            "error": ev.error,
        },
        "dirty_files": dirty_files,
    }
    if errors:
        return CheckResult(
            name="base_branch",
            status="fail",
            detail="; ".join([*errors, *warnings]),
            warnings=tuple(warnings),
            errors=tuple(errors),
            data=data,
        )
    if warnings:
        return CheckResult(
            name="base_branch",
            status="warn",
            detail="; ".join(warnings),
            warnings=tuple(warnings),
            data=data,
        )
    return CheckResult(
        name="base_branch",
        status="ok",
        detail=(
            f"base={base_ref} clean; "
            f"back_pressure={ev.status} ({len(ev.awaiting)}/{ev.limit})"
        ),
        data=data,
    )


def _format_resets_suffix(resets: Any) -> str:
    if not isinstance(resets, Mapping) or not resets:
        return ""
    parts = [f"{str(k).upper()}={v}" for k, v in resets.items() if v]
    return f" (resets: {', '.join(parts)})" if parts else ""


def _evaluate_quota(
    root: Path,
    *,
    live_quota: bool,
    threshold: float,
    real_home: Path,
) -> tuple[str, list[str], dict[str, Any] | None]:
    warnings: list[str] = []
    if live_quota:
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = dev_config.cmd_quota_check(
                    root, json_output=True, real_home=real_home
                )
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"live quota probe failed: {exc}")
            return "live quota probe failed", warnings, None
        raw_out = buf.getvalue().strip()
        live_payload: dict[str, Any] | None = None
        if raw_out:
            try:
                parsed = json.loads(raw_out)
                if isinstance(parsed, dict):
                    live_payload = parsed
            except json.JSONDecodeError:
                live_payload = None
        if rc != 0 or (live_payload is not None and not live_payload.get("sufficient")):
            warnings.append("live quota check reports insufficient quota")
            return "live quota insufficient", warnings, live_payload
        return "live quota ok", warnings, live_payload

    snapshot = dev_config.extract_cached_quota_snapshot(real_home=real_home)
    if snapshot is None:
        return "quota cache empty; pass --live-quota to probe", warnings, None

    max_frac = float(snapshot.get("max_fraction_5h", 0.0))
    reset_suffix = _format_resets_suffix(snapshot.get("resets"))
    if max_frac < threshold:
        warnings.append(
            f"cached quota low (max_fraction_5h={max_frac:.2f} < {threshold:.2f})"
            f"{reset_suffix}"
        )
    return f"cached 5H={max_frac * 100:.0f}%{reset_suffix}", warnings, snapshot


def _check_review_and_quota(
    root: Path,
    charter: project_charter.Charter | None,
    *,
    live_quota: bool,
    real_home: Path,
) -> CheckResult:
    try:
        merged = persona_config.load_persona_config(root, real_home=real_home)
        architect_binding = persona_config.resolve_persona(
            "ai_architect_reviewer", root, real_home=real_home
        )
        review_cfg = persona_config.resolve_review_config(root, real_home=real_home)
        models = merged["models"]
        architect_family = persona_config.model_family_for(
            architect_binding.alias, models
        ) or persona_config.model_family_for(architect_binding.model_id, models)
        excluded = [architect_family] if architect_family else []
        cross_family, same_family, notices = (
            persona_config.cross_family_review_candidates(review_cfg, models, excluded)
        )
    except persona_config.PersonaConfigError as exc:
        msg = f"invalid persona/review config: {exc}"
        return CheckResult(
            name="review_and_quota",
            status="fail",
            detail=msg,
            errors=(str(exc),),
            data={"quota_mode": "live" if live_quota else "cached"},
        )

    errors: list[str] = []
    warnings: list[str] = []
    has_load_bearing = charter is not None and len(charter.load_bearing_paths) > 0
    if len(cross_family) == 0:
        msg = (
            "0 cross-family review providers for ai_architect_reviewer "
            f"family '{architect_family or 'unknown'}'"
        )
        if has_load_bearing:
            errors.append(f"{msg} on load-bearing repository")
        else:
            warnings.append(msg)

    threshold = float(
        review_cfg.quota_thresholds.get(
            "agy_argon_min_fraction", _DEFAULT_CACHED_QUOTA_THRESHOLD
        )
    )
    quota_note, quota_warnings, quota_data = _evaluate_quota(
        root, live_quota=live_quota, threshold=threshold, real_home=real_home
    )
    warnings.extend(quota_warnings)

    cross_providers = [c.provider for c in cross_family]
    data: dict[str, Any] = {
        "architect_family": architect_family,
        "cross_family_providers": cross_providers,
        "same_family_providers": [c.provider for c in same_family],
        "notices": notices,
        "quota_mode": "live" if live_quota else "cached",
        "quota_threshold": threshold,
        "quota_snapshot": quota_data,
    }
    if errors:
        return CheckResult(
            name="review_and_quota",
            status="fail",
            detail="; ".join([*errors, *warnings]),
            warnings=tuple(warnings),
            errors=tuple(errors),
            data=data,
        )
    if warnings:
        return CheckResult(
            name="review_and_quota",
            status="warn",
            detail="; ".join(warnings),
            warnings=tuple(warnings),
            data=data,
        )
    return CheckResult(
        name="review_and_quota",
        status="ok",
        detail=(
            f"cross_family={','.join(cross_providers)} "
            f"(architect={architect_family or 'unknown'}); {quota_note}"
        ),
        data=data,
    )


def run_doctor(
    root: Path,
    *,
    base_ref: str | None = None,
    live_quota: bool = False,
    real_home: Path | None = None,
) -> tuple[int, dict[str, Any]]:
    """Run all five pre-flight health checks and return `(exit_code, report)`."""
    start = time.monotonic()
    repo = Path(root).resolve()
    if not repo.is_dir():
        raise ValueError(f"repository path does not exist: {repo}")
    resolved_base = _resolve_base_ref(repo, base_ref)
    eff_real_home = _resolve_real_home(real_home)

    charter_res, charter_obj, tier = _check_charter(repo)
    quality_res = _check_quality_manifests(repo)
    hygiene_res = _check_workspace_hygiene(repo)
    base_res = _check_base_branch(repo, resolved_base)
    review_res = _check_review_and_quota(
        repo, charter_obj, live_quota=live_quota, real_home=eff_real_home
    )

    checks = (charter_res, quality_res, hygiene_res, base_res, review_res)
    passed = sum(1 for item in checks if item.status == "ok")
    warned = sum(1 for item in checks if item.status == "warn")
    failed = sum(1 for item in checks if item.status == "fail")
    overall = "fail" if failed >= 1 else ("warn" if warned >= 1 else "ok")
    verdict = (
        f"DOCTOR: status={overall} passed={passed} warned={warned} "
        f"failed={failed} tier={tier} base={resolved_base}"
    )

    report: dict[str, Any] = {
        "status": overall,
        "passed": passed,
        "warned": warned,
        "failed": failed,
        "tier": tier,
        "base": resolved_base,
        "repo": str(repo),
        "elapsed_seconds": round(time.monotonic() - start, 4),
        "verdict": verdict,
        "checks": {item.name: item.to_dict() for item in checks},
    }
    return (1 if failed >= 1 else 0), report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run fast local pre-flight repository health checks."
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="Path to the repository root (default: current directory).",
    )
    parser.add_argument(
        "--base",
        default=None,
        help="Base git ref to validate (auto-detects develop -> main -> HEAD).",
    )
    parser.add_argument(
        "--live-quota",
        action="store_true",
        help="Run live dev_config quota-check instead of reading cached quota.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON output instead of human-readable text.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `d3nexus doctor`."""
    args = _build_parser().parse_args(argv)
    if not isinstance(args.repo, str) or not args.repo.strip():
        sys.stderr.write("error: --repo must be a non-empty directory path\n")
        return 2
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        sys.stderr.write(f"error: repository path does not exist: {repo}\n")
        return 2
    if args.base is not None and not args.base.strip():
        sys.stderr.write("error: --base must be a non-empty git ref\n")
        return 2

    try:
        exit_code, report = run_doctor(
            repo,
            base_ref=args.base,
            live_quota=bool(args.live_quota),
        )
    except ValueError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for check_data in report["checks"].values():
            print(
                _format_check_line(
                    str(check_data["name"]),
                    str(check_data["status"]),
                    str(check_data["detail"]),
                )
            )
        print(report["verdict"])
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
