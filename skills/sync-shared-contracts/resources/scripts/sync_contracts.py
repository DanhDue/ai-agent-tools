#!/usr/bin/env python3
"""Sync Shared Contracts CLI engine.

Automates continuous contract delta detection (check), requirements brief generation (brief),
and snapshot-bound / scope-bound watermark acknowledgement (ack) across Satellite and Hub repositories.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from datetime import datetime, timezone

try:
    from datetime import UTC
except ImportError:
    UTC = timezone.utc  # type: ignore[attr-defined]
from pathlib import Path
from string import Template
from typing import Any

CANONICAL_FILES = (
    "api_contract.md",
    "architecture_and_flow.md",
    "gaps_and_rfcs.md",
)

MAX_SYMLINK_HOPS = 10

SOURCE_EXTENSIONS = {
    ".py",
    ".rs",
    ".dart",
    ".kt",
    ".kts",
    ".swift",
    ".ts",
    ".tsx",
    ".js",
    ".go",
    ".java",
    ".yaml",
    ".yml",
    ".json",
}

EXCLUDED_DIRS = {
    ".git",
    ".worktrees",
    "shared-contracts",
    ".devtool",
    ".agents",
    "node_modules",
    "build",
    "dist",
    "target",
    ".dart_tool",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "data",
    "datasets",
    "models",
    "checkpoints",
    "logs",
    "coverage",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    "Pods",
    ".gradle",
    ".idea",
    "vendor",
}

_ROOT_ONLY_EXCLUDED_DIRS = frozenset(
    {"env", "data", "datasets", "models", "checkpoints", "logs"}
)
_ALWAYS_EXCLUDED_DIRS = frozenset(EXCLUDED_DIRS - _ROOT_ONLY_EXCLUDED_DIRS)

MAX_SCAN_FILE_BYTES = 2 * 1024 * 1024

PENDING_STATUSES = {"OPEN", "PROPOSED", "DRAFT", "IN REVIEW", "IN_REVIEW"}
ACTIVE_STATUSES = {"ACCEPTED", "APPROVED", "IMPLEMENTED"}
INACTIVE_STATUSES = {"SUPERSEDED", "REJECTED", "INACTIVE"}


class ContractFormatError(Exception):
    """Raised when a shared contract file cannot be recognized or parsed."""


class TopologyError(Exception):
    """Raised when shared-contracts topology is missing, broken, or cyclic."""


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_camel_case(snake_str: str) -> str:
    """Convert snake_case string to camelCase."""
    parts = snake_str.split("_")
    if len(parts) <= 1:
        return snake_str
    return parts[0] + "".join(p.capitalize() for p in parts[1:])


def normalize_rfc_status(status_raw: str) -> tuple[str, str]:
    """Normalize raw RFC / Gap status into ACTIONABLE_PENDING, ACKNOWLEDGED_ACTIVE, or INACTIVE."""
    cleaned = status_raw.strip().strip("`").strip().upper()
    cleaned = cleaned.replace("-", "_")
    if cleaned in PENDING_STATUSES:
        return "ACTIONABLE_PENDING", cleaned
    if cleaned in ACTIVE_STATUSES:
        return "ACKNOWLEDGED_ACTIVE", cleaned
    if cleaned in INACTIVE_STATUSES:
        return "INACTIVE", cleaned
    return "ACTIONABLE_PENDING", cleaned


def compile_glob(pattern: str) -> re.Pattern[str]:
    """Compile POSIX-normalized repository-relative glob into anchored regex."""
    pattern = pattern.strip()
    regex = ""
    index = 0
    length = len(pattern)
    while index < length:
        if pattern.startswith("/**", index) and index + 3 == length:
            regex += r"(?:/.*)?"
            index += 3
        elif pattern.startswith("**/", index):
            regex += r"(?:[^/]+/)*"
            index += 3
        elif pattern.startswith("**", index):
            regex += r".*"
            index += 2
        elif pattern[index] == "*":
            regex += r"[^/]*"
            index += 1
        elif pattern[index] == "?":
            regex += r"[^/]"
            index += 1
        else:
            regex += re.escape(pattern[index])
            index += 1
    return re.compile(rf"\A{regex}\Z")


def path_matches_domain(path: str, domain_cfg: dict[str, Any]) -> bool:
    """Check if normalized relative path belongs to domain config."""
    normalized = path.replace("\\", "/").lstrip("/")
    normalized = normalized.removeprefix("./")

    for excl in domain_cfg.get("exclude") or []:
        if compile_glob(excl).search(normalized):
            return False

    for inc in domain_cfg.get("paths") or []:
        if compile_glob(inc).search(normalized):
            return True

    return False


def validate_contract_map(data: Any) -> tuple[bool, str]:
    """Validate .agents/contract_map.json schema structure."""
    if not isinstance(data, dict):
        return False, "Root of contract_map.json must be a JSON object"
    if data.get("schema_version") != 1:
        return False, f"Expected schema_version 1, got {data.get('schema_version')}"
    base_ref = data.get("base_ref")
    if not isinstance(base_ref, str) or not base_ref.strip():
        return False, "base_ref must be a non-empty string"
    domains = data.get("domains")
    if not isinstance(domains, dict) or not domains:
        return False, "domains must be a non-empty object"

    for domain_name, domain_cfg in domains.items():
        if not isinstance(domain_name, str) or not domain_name.strip():
            return False, "Domain names must be non-empty strings"
        if not isinstance(domain_cfg, dict):
            return False, f"Domain configuration for '{domain_name}' must be an object"
        paths = domain_cfg.get("paths")
        if not isinstance(paths, list) or not paths:
            return False, f"Domain '{domain_name}' must have a non-empty list of paths"
        for p in paths:
            if not isinstance(p, str) or not p.strip():
                return False, f"Domain '{domain_name}' paths must be non-empty strings"
        exclude = domain_cfg.get("exclude")
        if exclude is not None:
            if not isinstance(exclude, list):
                return (
                    False,
                    f"Domain '{domain_name}' exclude must be a list of strings",
                )
            for e in exclude:
                if not isinstance(e, str) or not e.strip():
                    return (
                        False,
                        f"Domain '{domain_name}' exclude entries must be non-empty strings",
                    )

    waivers = data.get("waivers")
    if waivers is not None:
        if not isinstance(waivers, list):
            return False, "waivers must be a list of waiver objects"
        waiver_ids: set[str] = set()
        for idx, waiver in enumerate(waivers):
            if not isinstance(waiver, dict):
                return False, f"Waiver at index {idx} must be an object"
            wid = waiver.get("id")
            if not isinstance(wid, str) or not wid.strip():
                return False, f"Waiver at index {idx} must have a non-empty string 'id'"
            if wid in waiver_ids:
                return False, f"Duplicate waiver id '{wid}' at index {idx}"
            waiver_ids.add(wid)

            wdomain = waiver.get("domain")
            if not isinstance(wdomain, str) or wdomain not in domains:
                return (
                    False,
                    f"Waiver '{wid}' domain '{wdomain}' is not declared in domains",
                )

            wpaths = waiver.get("paths")
            if not isinstance(wpaths, list) or not wpaths:
                return False, f"Waiver '{wid}' must have a non-empty list of paths"
            for wp in wpaths:
                if not isinstance(wp, str) or not wp.strip():
                    return False, f"Waiver '{wid}' paths must be non-empty strings"

            wreason = waiver.get("reason")
            if not isinstance(wreason, str) or not wreason.strip():
                return False, f"Waiver '{wid}' must have a non-empty string 'reason'"

            wgap = waiver.get("gap")
            if wgap is not None and (not isinstance(wgap, str) or not wgap.strip()):
                return False, f"Waiver '{wid}' gap must be null or a non-empty string"

    return True, ""


def _merge_field_types(target: dict[str, str], incoming: dict[str, str]) -> None:
    """Merge inferred JSON field types without letting null ('unknown') clobber concrete types."""
    for path_key, inferred_type in incoming.items():
        existing = target.get(path_key)
        if existing is None or existing == "unknown" or inferred_type != "unknown":
            target[path_key] = inferred_type


def extract_json_fields(
    data: Any, prefix: str = ""
) -> tuple[list[str], dict[str, str]]:
    """Extract flat keys and dotted field paths with normalized JSON types from parsed JSON."""
    flat_keys: set[str] = set()
    dotted_fields: dict[str, str] = {}

    if isinstance(data, dict):
        for k, v in data.items():
            flat_keys.add(k)
            curr_path = f"{prefix}.{k}" if prefix else k
            if isinstance(v, bool):
                dotted_fields[curr_path] = "boolean"
            elif isinstance(v, int):
                dotted_fields[curr_path] = "integer"
            elif isinstance(v, float):
                dotted_fields[curr_path] = "number"
            elif isinstance(v, str):
                dotted_fields[curr_path] = "string"
            elif isinstance(v, list):
                dotted_fields[curr_path] = "array"
                for elem in v:
                    if isinstance(elem, dict):
                        child_keys, child_fields = extract_json_fields(elem, curr_path)
                        flat_keys.update(child_keys)
                        _merge_field_types(dotted_fields, child_fields)
            elif isinstance(v, dict):
                dotted_fields[curr_path] = "object"
                child_keys, child_fields = extract_json_fields(v, curr_path)
                flat_keys.update(child_keys)
                _merge_field_types(dotted_fields, child_fields)
            else:
                dotted_fields[curr_path] = "unknown"
    return sorted(flat_keys), dotted_fields


def parse_api_contract(content: str) -> dict[str, Any]:
    """Parse api_contract.md supporting both table and narrative formats."""
    # 1. Version extraction
    version = "1.0.0"
    m_comment = re.search(
        r"<!--.*?Version:\s*([0-9]+\.[0-9]+\.[0-9]+).*?-->",
        content,
        re.DOTALL | re.IGNORECASE,
    )
    if m_comment:
        version = m_comment.group(1)
    else:
        m_bullet = re.search(
            r"[-*]\s+\*\*Version\*\*:\s*[`']?([0-9]+\.[0-9]+\.[0-9]+)[`']?", content
        )
        if m_bullet:
            version = m_bullet.group(1)

    # 2. Authentication headers
    headers: set[str] = set()
    in_header_table = False
    for line in content.splitlines():
        line_s = line.strip()
        if re.search(r"^\|\s*Header\s*\|\s*Type\s*\|", line_s, re.IGNORECASE):
            in_header_table = True
            continue
        if in_header_table:
            if line_s.startswith(("|---", "|:--")):
                continue
            if line_s.startswith("|"):
                parts = [p.strip().strip("`") for p in line_s.split("|")[1:-1]]
                if parts and parts[0]:
                    headers.add(parts[0])
            else:
                in_header_table = False

    for m in re.finditer(
        r"(?:^|\n)([A-Za-z0-9_-]+Token|[A-Za-z0-9_-]+ID|Authorization|X-[A-Za-z0-9_-]+):",
        content,
    ):
        headers.add(m.group(1))

    # 3. Endpoints extraction
    endpoints: set[str] = set()
    in_endpoint_table = False
    for line in content.splitlines():
        line_s = line.strip()
        if re.search(
            r"^\|\s*Method\s*\|\s*(?:Endpoint|Path)\s*\|", line_s, re.IGNORECASE
        ):
            in_endpoint_table = True
            continue
        if in_endpoint_table:
            if line_s.startswith(("|---", "|:--")):
                continue
            if line_s.startswith("|"):
                parts = [p.strip().strip("`") for p in line_s.split("|")[1:-1]]
                if len(parts) >= 2 and parts[0] and parts[1]:
                    method = parts[0].upper()
                    path = parts[1]
                    if method in {
                        "GET",
                        "POST",
                        "PUT",
                        "DELETE",
                        "PATCH",
                        "HEAD",
                        "OPTIONS",
                    } and path.startswith("/"):
                        endpoints.add(f"{method} {path}")
            else:
                in_endpoint_table = False

    for m in re.finditer(
        r"###\s+.*?\(\s*(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)\s+([^\s\)]+)\s*\)",
        content,
    ):
        method = m.group(1).upper()
        path = m.group(2)
        if path.startswith("/"):
            endpoints.add(f"{method} {path}")

    blocks = re.split(r"\n(?=###?\s)", content)
    for block in blocks:
        method_match = re.search(
            r"[-*]\s+\*\*Method\*\*:\s*[`']?(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)[`']?",
            block,
            re.IGNORECASE,
        )
        path_match = re.search(r"[-*]\s+\*\*Path\*\*:\s*[`']?(/[^`'\s]+)[`']?", block)
        if method_match and path_match:
            endpoints.add(f"{method_match.group(1).upper()} {path_match.group(1)}")

    if not endpoints:
        raise ContractFormatError(
            "UNSUPPORTED_CONTRACT_FORMAT: zero recognizable endpoints found in api_contract.md"
        )

    # 4. JSON payload schemas
    payload_keys: set[str] = set()
    payload_fields: dict[str, str] = {}

    json_blocks = re.findall(r"```json\s*(.*?)\s*```", content, re.DOTALL)
    for j_text in json_blocks:
        sanitized = re.sub(r"\$([a-zA-Z0-9_]+)", r"\1", j_text)
        try:
            parsed_json = json.loads(sanitized)
            keys, fields = extract_json_fields(parsed_json)
            payload_keys.update(keys)
            _merge_field_types(payload_fields, fields)
        except json.JSONDecodeError:
            for k in re.findall(r'"([a-zA-Z0-9_]+)"\s*:', sanitized):
                payload_keys.add(k)

    return {
        "version": version,
        "headers": sorted(headers),
        "endpoints": sorted(endpoints),
        "payload_keys": sorted(payload_keys),
        "payload_fields": dict(sorted(payload_fields.items())),
    }


def parse_architecture_and_flow(content: str) -> dict[str, Any]:
    """Parse architecture_and_flow.md extracting canonical pipeline steps and state transitions."""
    steps: list[str] = []
    for line in content.splitlines():
        line_s = line.strip()
        m_step = re.match(r"^\d+\.\s+\*\*([^*]+)\*\*:", line_s)
        if m_step:
            steps.append(m_step.group(1).strip())
        else:
            m_hstep = re.match(r"^###?\s+Step\s+\d+:\s*(.*)", line_s, re.IGNORECASE)
            if m_hstep:
                steps.append(m_hstep.group(1).strip())

    transitions: list[str] = []
    for line in content.splitlines():
        line_s = line.strip()
        m_trans = re.search(
            r"([A-Za-z0-9_]+)\s*-->\s*([A-Za-z0-9_]+)(?::\s*(.*))?", line_s
        )
        if m_trans:
            src = m_trans.group(1)
            dst = m_trans.group(2)
            desc = f" ({m_trans.group(3).strip()})" if m_trans.group(3) else ""
            if src != "[*]" and dst != "[*]":
                transitions.append(f"{src} -> {dst}{desc}")

    return {
        "pipeline_steps": steps,
        "state_transitions": transitions,
    }


def parse_gaps_and_rfcs(content: str) -> dict[str, Any]:
    """Parse gaps_and_rfcs.md extracting RFC and Gap entries with normalized statuses."""
    rfcs: dict[str, dict[str, str]] = {}

    in_table = False
    status_idx = 3
    for line in content.splitlines():
        line_s = line.strip()
        if re.search(
            r"^\|\s*(?:(?:RFC|Gap)\s+)?ID\s*\|\s*Title\s*\|", line_s, re.IGNORECASE
        ):
            in_table = True
            hdr_cols = [p.strip().strip("`").lower() for p in line_s.split("|")[1:-1]]
            status_idx = next(
                (idx for idx, col in enumerate(hdr_cols) if "status" in col),
                3,
            )
            continue
        if in_table:
            if line_s.startswith(("|---", "|:--")):
                continue
            if line_s.startswith("|"):
                parts = [p.strip().strip("`") for p in line_s.split("|")[1:-1]]
                if len(parts) > status_idx and parts[0] and parts[1]:
                    rfc_id = parts[0]
                    title = parts[1]
                    raw_status = parts[status_idx]
                    norm_status, raw_norm = normalize_rfc_status(raw_status)
                    rfcs[rfc_id] = {
                        "status": norm_status,
                        "raw_status": raw_norm,
                        "title": title,
                    }
            else:
                in_table = False

    sections = re.split(r"\n(?=###?\s+(?:GAP|RFC)[-_A-Za-z0-9]+)", content)
    for sec in sections:
        header_match = re.search(
            r"^###?\s+((?:GAP|RFC)[-_A-Za-z0-9]+):\s*(.*)", sec.strip(), re.MULTILINE
        )
        if header_match:
            rfc_id = header_match.group(1).strip()
            title = header_match.group(2).strip()
            status_match = re.search(
                r"[-*]\s+\*\*Status\*\*:\s*[`']?([^`'\n]+)[`']?", sec, re.IGNORECASE
            )
            raw_status = status_match.group(1).strip() if status_match else "OPEN"
            norm_status, raw_norm = normalize_rfc_status(raw_status)
            rfcs[rfc_id] = {
                "status": norm_status,
                "raw_status": raw_norm,
                "title": title,
            }

    return {"rfcs": rfcs}


def compute_bytes_hash(data: bytes) -> str:
    """Compute sha256 checksum for raw bytes."""
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def compute_file_hash(path: Path) -> str:
    """Compute sha256 checksum for a file."""
    return compute_bytes_hash(path.read_bytes())


def compute_snapshot_id(file_hashes: dict[str, str]) -> str:
    """Compute composite snapshot_id from canonical file hashes."""
    combined = ":".join(file_hashes.get(fn, "") for fn in sorted(CANONICAL_FILES))
    digest = hashlib.sha256(combined.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def get_git_commit_sha(contract_dir: Path) -> str | None:
    """Get latest git commit affecting contract_dir, or None if git history is unavailable."""
    try:
        proc = subprocess.run(
            ["git", "log", "-1", "--format=%H", "--", "."],
            cwd=contract_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _git_show_bytes(hub_toplevel: Path, rev_spec: str) -> bytes | None:
    """Return raw committed blob bytes via `git show <rev_spec>`, or None on failure."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(hub_toplevel), "show", rev_spec],
            capture_output=True,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def _run_git_text(cwd: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    """Run a git command in `cwd` returning text CompletedProcess, or None on subprocess error."""
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def inspect_hub_git_state(contract_dir: Path) -> dict[str, Any]:
    """Inspect Hub git working-tree cleanliness and HEAD commit for canonical contract files."""
    not_in_git: dict[str, Any] = {
        "in_git": False,
        "hub_toplevel": None,
        "repo_rel_files": {},
        "dirty_files": [],
        "head_sha": None,
    }
    resolved_dir = contract_dir.resolve()
    if not resolved_dir.is_dir():
        return not_in_git

    proc_inside = _run_git_text(resolved_dir, "rev-parse", "--is-inside-work-tree")
    if (
        proc_inside is None
        or proc_inside.returncode != 0
        or proc_inside.stdout.strip().lower() != "true"
    ):
        return not_in_git

    proc_top = _run_git_text(resolved_dir, "rev-parse", "--show-toplevel")
    if proc_top is None or proc_top.returncode != 0 or not proc_top.stdout.strip():
        return not_in_git

    hub_toplevel = Path(proc_top.stdout.strip()).resolve()
    repo_rel_files: dict[str, str] = {}
    for fn in CANONICAL_FILES:
        fp = (resolved_dir / fn).resolve()
        if fp.is_file():
            try:
                repo_rel_files[fn] = fp.relative_to(hub_toplevel).as_posix()
            except ValueError:
                pass

    dirty_files: list[str] = []
    if repo_rel_files:
        proc_status = _run_git_text(
            hub_toplevel,
            "-c",
            "core.quotepath=false",
            "status",
            "--porcelain",
            "--untracked-files=all",
            "--",
            *repo_rel_files.values(),
        )
        if proc_status is not None and proc_status.returncode == 0:
            dirty_files = _extract_porcelain_paths(proc_status.stdout)
        else:
            dirty_files = list(repo_rel_files.values())

    proc_head = _run_git_text(hub_toplevel, "rev-parse", "--verify", "HEAD")
    head_sha = (
        proc_head.stdout.strip()
        if proc_head is not None
        and proc_head.returncode == 0
        and proc_head.stdout.strip()
        else None
    )

    return {
        "in_git": True,
        "hub_toplevel": hub_toplevel,
        "repo_rel_files": repo_rel_files,
        "dirty_files": dirty_files,
        "head_sha": head_sha,
    }


def check_hub_commit_reproducibility(
    contract_dir: Path,
    dom_data: dict[str, Any],
    live_hashes: dict[str, str],
    *,
    domain: str | None = None,
) -> list[str]:
    """Warn when acknowledged file_hashes match disk but are not reproducible from hub_commit_sha."""
    recorded_hashes = dom_data.get("file_hashes")
    if not isinstance(recorded_hashes, dict) or recorded_hashes != live_hashes:
        return []

    resolved_dir = contract_dir.resolve()
    domain_label = domain or resolved_dir.name
    recorded_sha_raw = dom_data.get("hub_commit_sha")
    recorded_sha = str(recorded_sha_raw).strip() if recorded_sha_raw else ""

    if not recorded_sha or recorded_sha == "uncommitted":
        return [
            f"WARNING: UNREPRODUCIBLE_HUB_PROOF: acknowledged hashes for '{domain_label}' "
            f"match working tree but not recorded hub_commit_sha '{recorded_sha or 'uncommitted'}'"
        ]

    hub_git = inspect_hub_git_state(resolved_dir)
    if not hub_git["in_git"] or hub_git["hub_toplevel"] is None:
        return []

    hub_toplevel: Path = hub_git["hub_toplevel"]
    repo_rel_files: dict[str, str] = hub_git["repo_rel_files"]
    mismatched: list[str] = []
    for fn in CANONICAL_FILES:
        rel_path = repo_rel_files.get(fn)
        if not rel_path:
            mismatched.append(fn)
            continue
        blob = _git_show_bytes(hub_toplevel, f"{recorded_sha}:{rel_path}")
        if blob is None or compute_bytes_hash(blob) != recorded_hashes.get(fn):
            mismatched.append(fn)

    if mismatched:
        return [
            f"WARNING: UNREPRODUCIBLE_HUB_PROOF: acknowledged hashes for '{domain_label}' "
            f"match working tree but not recorded hub_commit_sha '{recorded_sha}' "
            f"(mismatched: {', '.join(mismatched)})"
        ]
    return []


def find_primary_repo_root(worktree_root: Path) -> Path | None:
    """Locate primary git checkout root when invoked inside a git worktree."""
    git_entry = worktree_root / ".git"
    if git_entry.is_file():
        try:
            content = git_entry.read_text(encoding="utf-8").strip()
            m = re.match(r"^gitdir:\s*(.*)", content)
            if m:
                gitdir = Path(m.group(1).strip())
                if ".git" in gitdir.parts:
                    git_idx = gitdir.parts.index(".git")
                    return Path(*gitdir.parts[:git_idx])
        except OSError:
            pass

    for parent in [worktree_root] + list(worktree_root.parents):
        if parent.name == ".worktrees" and parent.parent.is_dir():
            return parent.parent

    return None


def resolve_topology(repo_root: Path, domain: str = "lyrics-sync") -> dict[str, Any]:
    """Resolve shared-contracts topology across Satellite symlinks, worktrees, and Hub physical mode."""
    shared_contracts = repo_root / "shared-contracts"

    if not shared_contracts.exists() and not shared_contracts.is_symlink():
        raise TopologyError(
            f"shared-contracts not found in {repo_root}. Initialize or link contracts with setup_contracts.py"
        )

    mode = "hub"
    contract_dir: Path | None = None

    if shared_contracts.is_symlink():
        mode = "satellite"
        curr = shared_contracts
        hops = 0
        visited: set[str] = set()
        while curr.is_symlink():
            hops += 1
            if hops > MAX_SYMLINK_HOPS:
                raise TopologyError(
                    f"Symbolic link loop detected: exceeded {MAX_SYMLINK_HOPS} hops resolving {shared_contracts}"
                )
            try:
                target_raw = os.readlink(curr)
            except OSError as err:
                raise TopologyError(f"Cannot read symlink {curr}: {err}") from err

            try:
                resolved_path = (curr.parent / target_raw).resolve()
            except RuntimeError as err:
                raise TopologyError(f"Symbolic link loop detected: {err}") from err
            if str(resolved_path) in visited:
                raise TopologyError(
                    f"Symbolic link loop detected: cycle at {resolved_path}"
                )
            visited.add(str(resolved_path))

            if resolved_path.is_symlink():
                curr = resolved_path
            else:
                break

        raw_target = os.readlink(shared_contracts)
        target_dir: Path | None = None
        direct_target = (repo_root / raw_target).resolve()
        if direct_target.is_dir():
            target_dir = direct_target
        else:
            primary_root = find_primary_repo_root(repo_root)
            if primary_root:
                fallback_target = (primary_root / raw_target).resolve()
                if fallback_target.is_dir():
                    target_dir = fallback_target
                else:
                    raise TopologyError(
                        f"Dangling symlink: {shared_contracts} -> {raw_target} does not resolve in {repo_root} or primary root {primary_root}"
                    )
            else:
                raise TopologyError(
                    f"Dangling symlink: {shared_contracts} -> {raw_target} does not resolve"
                )
        if (target_dir / domain).is_dir():
            contract_dir = (target_dir / domain).resolve()
        else:
            contract_dir = target_dir.resolve()
    else:
        mode = "hub"
        if (shared_contracts / domain).is_dir():
            contract_dir = (shared_contracts / domain).resolve()
        else:
            contract_dir = shared_contracts.resolve()

    if not contract_dir or not contract_dir.is_dir():
        raise TopologyError(f"Contract directory could not be resolved in {repo_root}")

    for fn in CANONICAL_FILES:
        fp = contract_dir / fn
        if not fp.is_file():
            raise TopologyError(
                f"Missing canonical contract file: {fn} in {contract_dir}"
            )

    api_text = (contract_dir / "api_contract.md").read_text(encoding="utf-8")
    try:
        parse_api_contract(api_text)
    except ContractFormatError as exc:
        raise TopologyError(str(exc)) from exc

    return {
        "mode": mode,
        "contract_dir": contract_dir,
        "domain": domain,
        "repo_root": repo_root,
    }


def resolve_default_domain(repo_root: Path, explicit_domain: str | None = None) -> str:
    """Resolve contract domain from CLI flag, single-domain config, symlink, or Hub layout."""
    if explicit_domain and explicit_domain.strip():
        return explicit_domain.strip()

    # 1. Check .agents/contract_map.json if unambiguous (single domain)
    map_domains: list[str] = []
    map_file = repo_root / ".agents" / "contract_map.json"
    if map_file.is_file():
        try:
            map_data = json.loads(map_file.read_text(encoding="utf-8"))
            if isinstance(map_data, dict) and isinstance(map_data.get("domains"), dict):
                map_domains = [str(k) for k in map_data["domains"] if str(k).strip()]
        except (json.JSONDecodeError, OSError):
            pass
    if len(map_domains) == 1:
        return map_domains[0]

    # 2. Check .agents/contract_sync.json if contract_map.json did not declare multiple domains
    if not map_domains:
        sync_file = repo_root / ".agents" / "contract_sync.json"
        if sync_file.is_file():
            try:
                sync_data = json.loads(sync_file.read_text(encoding="utf-8"))
                if isinstance(sync_data, dict) and isinstance(
                    sync_data.get("domains"), dict
                ):
                    sync_domains = [
                        str(k) for k in sync_data["domains"] if str(k).strip()
                    ]
                    if len(sync_domains) == 1:
                        return sync_domains[0]
            except (json.JSONDecodeError, OSError):
                pass

    # 3. Satellite shared-contracts symlink target directory or container subdirectories
    shared_contracts = repo_root / "shared-contracts"
    if shared_contracts.is_symlink():
        resolved_dir: Path | None = None
        raw_target = ""
        try:
            raw_target = os.readlink(shared_contracts)
            direct_target = (repo_root / raw_target).resolve()
            if direct_target.is_dir():
                resolved_dir = direct_target
            else:
                primary_root = find_primary_repo_root(repo_root)
                if primary_root:
                    fallback_target = (primary_root / raw_target).resolve()
                    if fallback_target.is_dir():
                        resolved_dir = fallback_target
        except (OSError, RuntimeError):
            resolved_dir = None

        if (
            resolved_dir is not None
            and not (resolved_dir / "api_contract.md").is_file()
        ):
            try:
                sub_domains = sorted(
                    p.name
                    for p in resolved_dir.iterdir()
                    if p.is_dir() and (p / "api_contract.md").is_file()
                )
            except OSError:
                sub_domains = []
            if len(sub_domains) == 1:
                return sub_domains[0]
            if len(sub_domains) > 1:
                raise TopologyError(
                    f"Multiple contract domains found ({', '.join(sub_domains)}); pass --domain <domain> explicitly"
                )

        if resolved_dir is not None or raw_target:
            cand_name = (
                resolved_dir.name
                if resolved_dir is not None
                else Path(raw_target.rstrip("/\\")).name
            )
            if cand_name and cand_name not in {"shared-contracts", ".", ".."}:
                return cand_name

    # 4. Physical Hub shared-contracts/<domain>/ subdirectories
    if shared_contracts.is_dir() and not shared_contracts.is_symlink():
        try:
            hub_domains = sorted(
                p.name
                for p in shared_contracts.iterdir()
                if p.is_dir() and (p / "api_contract.md").is_file()
            )
        except OSError:
            hub_domains = []
        if len(hub_domains) == 1:
            return hub_domains[0]
        if len(hub_domains) > 1:
            raise TopologyError(
                f"Multiple contract domains found ({', '.join(hub_domains)}); pass --domain <domain> explicitly"
            )

    return "lyrics-sync"


_HTTP_METHODS = frozenset({"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"})
_PARAM_TOKEN_RE = re.compile(r"\{[^}]+\}")
_INTERIOR_PARAM_RE = (
    r"(?:\$\{[^}/\r\n]+\}"
    r"|\{[^}/\r\n]*\}"
    r"|<[^>/\r\n]+>"
    r"|:[A-Za-z_][A-Za-z0-9_]*"
    r"|\$[A-Za-z_][A-Za-z0-9_]*"
    r"|%[sd]"
    r"|\(%[A-Za-z0-9_]+\)[sd]"
    r"|['\"`]\s*\+\s*[^/;\r\n]+?\s*\+\s*['\"`])"
)
_TRAILING_PARAM_RE = (
    r"(?:\$\{[^}/\r\n]+\}"
    r"|\{[^}/\r\n]*\}"
    r"|<[^>/\r\n]+>"
    r"|:[A-Za-z_][A-Za-z0-9_]*"
    r"|\$[A-Za-z_][A-Za-z0-9_]*"
    r"|%[sd]"
    r"|\(%[A-Za-z0-9_]+\)[sd]"
    r"|['\"`]\s*\+\s*[A-Za-z_][A-Za-z0-9_().]*)"
)
_ROUTE_END_RE = (
    r"(?!(?:\s*\+\s*['\"`]/)|/[A-Za-z0-9_${:<%])"
    r"(?=/['\"`?#\s,);]|['\"`?#\s,);]|$)"
)
_QUOTED_END_RE = r"(?=/['\"`?#]|['\"`?#])"

_HTTP_VERB_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"@(?:[A-Za-z_][A-Za-z0-9_]*\.)?(get|post|put|patch|delete|head|options)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"#\[\s*(get|post|put|patch|delete|head|options)\s*\(",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:[A-Za-z0-9_]*(?:dio|http|client|axios|api|router|requests|httpx|session)|app|routing)"
        r"\s*(?:\.|::)\s*(get|post|put|patch|delete|head|options)\s*(?:<[^>\r\n]+>)?\s*\(",
        re.IGNORECASE,
    ),
    re.compile(
        r"\broute\s*\([^,\r\n]+,\s*(?:[A-Za-z0-9_]+::)?(get|post|put|patch|delete|head|options)\s*\(",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bmethod\s*[:=]\s*['\"`](GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)['\"`]",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:HttpMethod|Method|RequestMethod)\s*\.\s*(get|post|put|patch|delete|head|options)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\brequest\s*\(\s*['\"`](GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)['\"`]",
        re.IGNORECASE,
    ),
)


def _extract_http_verbs(snippet: str) -> set[str]:
    """Extract unambiguous HTTP verbs mentioned in a code snippet or file."""
    verbs: set[str] = set()
    for pat in _HTTP_VERB_PATTERNS:
        for m in pat.finditer(snippet):
            verbs.add(m.group(1).upper())
    return verbs


def _build_ordered_segments_regex(parts: list[str]) -> str:
    pieces: list[str] = []
    last_idx = len(parts) - 1
    for idx, tok in enumerate(parts):
        if _PARAM_TOKEN_RE.fullmatch(tok):
            pieces.append(_INTERIOR_PARAM_RE if idx < last_idx else _TRAILING_PARAM_RE)
        else:
            pieces.append(re.escape(tok))
    return "/".join(pieces)


def _compile_endpoint_matcher(
    endpoint: str,
) -> tuple[
    str | None,
    list[re.Pattern[str]],
    list[tuple[re.Pattern[str], re.Pattern[str]]],
]:
    """Compile per-file contiguous and split-constant regexes for one contract endpoint."""
    stripped = endpoint.strip()
    method: str | None = None
    path = stripped
    if " " in stripped:
        first, rest = stripped.split(None, 1)
        if first.upper() in _HTTP_METHODS:
            method = first.upper()
            path = rest.strip()

    raw_parts = [seg for seg in path.strip("/").split("/") if seg]
    if not raw_parts:
        return method, [], []

    contiguous_patterns: list[re.Pattern[str]] = []
    full_body = _build_ordered_segments_regex(raw_parts)
    contiguous_patterns.append(
        re.compile(rf"(?:^|['\"`\s(=/])/?{full_body}{_ROUTE_END_RE}")
    )

    rel_parts: list[str] = []
    if (
        len(raw_parts) >= 3
        and raw_parts[0] == "api"
        and re.fullmatch(r"v\d+", raw_parts[1])
    ):
        rel_parts = raw_parts[2:]
    elif len(raw_parts) >= 2 and re.fullmatch(r"v\d+", raw_parts[0]):
        rel_parts = raw_parts[1:]

    if rel_parts and any(not _PARAM_TOKEN_RE.fullmatch(p) for p in rel_parts):
        rel_body = _build_ordered_segments_regex(rel_parts)
        if len(rel_parts) >= 2:
            rel_prefix = r"(?:['\"`]/?|\$\{[^}/\r\n]+\}/|\$[A-Za-z_][A-Za-z0-9_]*/)"
        else:
            rel_prefix = r"(?:['\"`]/|\$\{[^}/\r\n]+\}/|\$[A-Za-z_][A-Za-z0-9_]*/)"
        contiguous_patterns.append(
            re.compile(rf"{rel_prefix}{rel_body}{_ROUTE_END_RE}")
        )

    split_pairs: list[tuple[re.Pattern[str], re.Pattern[str]]] = []
    first_param_idx = next(
        (idx for idx, p in enumerate(raw_parts) if _PARAM_TOKEN_RE.fullmatch(p)),
        -1,
    )
    if first_param_idx >= 1:
        prefix_parts = raw_parts[:first_param_idx]
        from_param_parts = raw_parts[first_param_idx:]
        after_param_parts = raw_parts[first_param_idx + 1 :]
        prefix_esc = "/".join(re.escape(p) for p in prefix_parts)
        prefix_re = re.compile(rf"['\"`]/?{prefix_esc}/?['\"`]")
        subroute_body = _build_ordered_segments_regex(from_param_parts)
        split_pairs.append(
            (prefix_re, re.compile(rf"['\"`]/{subroute_body}{_QUOTED_END_RE}"))
        )
        if after_param_parts and any(
            not _PARAM_TOKEN_RE.fullmatch(p) for p in after_param_parts
        ):
            suffix_body = _build_ordered_segments_regex(after_param_parts)
            split_pairs.append(
                (prefix_re, re.compile(rf"['\"`]/{suffix_body}{_QUOTED_END_RE}"))
            )

    return method, contiguous_patterns, split_pairs


def _local_call_window(content: str, start: int, end: int) -> str:
    """Extract the enclosing statement, decorator, and unclosed call lines around a route match."""
    lines = content.splitlines()
    if not lines:
        return ""
    line_idx = content.count("\n", 0, start)
    end_line_idx = min(len(lines) - 1, content.count("\n", 0, end))

    win_start = line_idx
    probe = line_idx - 1
    while probe >= 0 and (line_idx - probe) <= 2:
        prev_s = lines[probe].strip()
        if not prev_s:
            probe -= 1
            continue
        if prev_s.startswith(("@", "#[")) or prev_s.endswith(
            ("(", ",", ".", "=", "=>")
        ):
            win_start = probe
            probe -= 1
        else:
            break

    win_end = end_line_idx
    snippet_so_far = "\n".join(lines[win_start : win_end + 1])
    open_parens = snippet_so_far.count("(") - snippet_so_far.count(")")
    while open_parens > 0 and win_end + 1 < len(lines) and (win_end - end_line_idx) < 4:
        win_end += 1
        open_parens += lines[win_end].count("(") - lines[win_end].count(")")

    return "\n".join(lines[win_start : win_end + 1])


def _endpoint_matches_in_file(
    content: str,
    target_method: str | None,
    contiguous_patterns: list[re.Pattern[str]],
    split_pairs: list[tuple[re.Pattern[str], re.Pattern[str]]],
    file_verbs: set[str],
) -> bool:
    """Return True if `content` (single file) matches the endpoint path and a compatible HTTP verb."""

    def _verb_ok(span: tuple[int, int]) -> bool:
        if target_method is None:
            return True
        local_verbs = _extract_http_verbs(_local_call_window(content, span[0], span[1]))
        if local_verbs:
            return target_method in local_verbs
        if not file_verbs:
            return True
        return target_method in file_verbs

    for pat in contiguous_patterns:
        for m in pat.finditer(content):
            if _verb_ok(m.span()):
                return True

    for prefix_re, suffix_re in split_pairs:
        if prefix_re.search(content):
            for m_suf in suffix_re.finditer(content):
                if _verb_ok(m_suf.span()):
                    return True

    return False


def _is_excluded_rel_parts(dir_parts: tuple[str, ...]) -> bool:
    """Return True if any directory segment is excluded (respecting root-only data/model dirs)."""
    if not dir_parts:
        return False
    if dir_parts[0] in _ROOT_ONLY_EXCLUDED_DIRS:
        return True
    return bool(_ALWAYS_EXCLUDED_DIRS & set(dir_parts))


def _iter_scannable_source_files(repo_root: Path) -> Iterator[Path]:
    """Yield scannable source files <= MAX_SCAN_FILE_BYTES via git ls-files -z (bounded os.walk fallback)."""
    root_resolved = repo_root.resolve()
    git_proc: subprocess.CompletedProcess[bytes] | None = None
    try:
        git_proc = subprocess.run(
            [
                "git",
                "-C",
                str(root_resolved),
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
            ],
            capture_output=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        git_proc = None

    if git_proc is not None and git_proc.returncode == 0:
        seen: set[str] = set()
        for raw_rel in git_proc.stdout.split(b"\0"):
            if not raw_rel:
                continue
            rel_str = raw_rel.decode("utf-8", errors="surrogateescape")
            if rel_str in seen:
                continue
            seen.add(rel_str)
            rel_path = Path(rel_str)
            if rel_path.suffix.lower() not in SOURCE_EXTENSIONS:
                continue
            if _is_excluded_rel_parts(rel_path.parts[:-1]):
                continue
            fp = root_resolved / rel_path
            try:
                st = fp.stat()
            except OSError:
                continue
            if not fp.is_file() or st.st_size > MAX_SCAN_FILE_BYTES:
                continue
            yield fp
        return

    for walk_root, dirs, files in os.walk(root_resolved):
        is_top = Path(walk_root) == root_resolved
        dirs[:] = [
            d
            for d in dirs
            if not d.startswith(".")
            and d not in _ALWAYS_EXCLUDED_DIRS
            and not (is_top and d in _ROOT_ONLY_EXCLUDED_DIRS)
        ]
        for file in files:
            if Path(file).suffix.lower() not in SOURCE_EXTENSIONS:
                continue
            fp = Path(walk_root) / file
            try:
                st = fp.stat()
            except OSError:
                continue
            if st.st_size > MAX_SCAN_FILE_BYTES:
                continue
            yield fp


def scan_target_codebase(
    repo_root: Path,
    endpoints: list[str],
    headers: list[str],
    payload_keys: list[str],
) -> dict[str, str]:
    """Scan target codebase source files to classify endpoints, headers, and keys as FOUND_IN_CODE or MISSING_IN_CODE."""
    compiled_endpoints = {ep: _compile_endpoint_matcher(ep) for ep in endpoints}
    unique_headers = set(headers)

    key_variants: dict[str, set[str]] = {}
    for k in payload_keys:
        variants = {k, to_camel_case(k)}
        key_variants[k] = variants

    found_endpoints: set[str] = set()
    found_headers: set[str] = set()
    found_keys: set[str] = set()

    if compiled_endpoints or unique_headers or key_variants:
        for fp in _iter_scannable_source_files(repo_root):
            try:
                content = fp.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            for h in unique_headers:
                if h not in found_headers and h in content:
                    found_headers.add(h)

            for orig_key, var_set in key_variants.items():
                if orig_key not in found_keys:
                    for var in var_set:
                        if var in content:
                            found_keys.add(orig_key)
                            break

            pending_eps = [ep for ep in compiled_endpoints if ep not in found_endpoints]
            if pending_eps:
                file_verbs = _extract_http_verbs(content)
                for ep in pending_eps:
                    method, contiguous_pats, split_pairs = compiled_endpoints[ep]
                    if _endpoint_matches_in_file(
                        content,
                        method,
                        contiguous_pats,
                        split_pairs,
                        file_verbs,
                    ):
                        found_endpoints.add(ep)

            if (
                len(found_endpoints) == len(compiled_endpoints)
                and len(found_headers) == len(unique_headers)
                and len(found_keys) == len(key_variants)
            ):
                break

    results: dict[str, str] = {}
    for ep in endpoints:
        results[ep] = "FOUND_IN_CODE" if ep in found_endpoints else "MISSING_IN_CODE"

    for h in headers:
        results[h] = "FOUND_IN_CODE" if h in found_headers else "MISSING_IN_CODE"

    for k in payload_keys:
        results[k] = "FOUND_IN_CODE" if k in found_keys else "MISSING_IN_CODE"

    return results


_HEX40_RE = re.compile(r"\b[0-9a-fA-F]{40}\b")
_SYNTHETIC_SHA_PREFIXES = (
    "0123456789abcdef",
    "deadbeef",
    "cafebabe",
    "a1b2c3d4e5f6",
)
_LIVE_WATERMARK_PATH_RE = re.compile(
    r"""(?:\.agents[/\\]contract_sync\.json|['"]\.agents['"]\s*(?:/|,)\s*['"]contract_sync\.json['"])"""
)
_TMP_FIXTURE_MARKERS = (
    "tmp_path",
    "tempfile",
    "TemporaryDirectory",
    "mkdtemp",
    "mkstemp",
)


def _is_synthetic_hex_sha(sha: str) -> bool:
    """Return True if a 40-hex string is a synthetic/placeholder fixture SHA."""
    s = sha.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{40}", s):
        return True
    if len(set(s)) <= 3:
        return True
    if s == s[:2] * 20 or s == s[:4] * 10 or s == s[:8] * 5:
        return True
    return any(s.startswith(prefix) for prefix in _SYNTHETIC_SHA_PREFIXES)


def _find_first_line(
    lines: list[str], needle: str, *, case_insensitive: bool = False
) -> int:
    """Return 1-based line number of first occurrence of needle, or 1 if not found."""
    target = needle.lower() if case_insensitive else needle
    for idx, line in enumerate(lines, start=1):
        hay = line.lower() if case_insensitive else line
        if target in hay:
            return idx
    return 1


def detect_watermark_pinning_tests(
    repo_root: Path,
    *,
    prev_hub_sha: str | None,
    new_hub_sha: str,
    prev_snapshot_id: str | None,
    new_snapshot_id: str,
) -> list[dict[str, Any]]:
    """Statically detect test files pinning replaced or hardcoded contract watermark values."""
    root_resolved = repo_root.resolve()
    prev_sha_norm = prev_hub_sha.strip().lower() if prev_hub_sha else None
    new_sha_norm = new_hub_sha.strip().lower() if new_hub_sha else ""

    has_real_prev_sha = bool(
        prev_sha_norm
        and re.fullmatch(r"[0-9a-f]{40}", prev_sha_norm)
        and not _is_synthetic_hex_sha(prev_sha_norm)
        and prev_sha_norm != new_sha_norm
    )
    has_real_new_sha = bool(
        new_sha_norm
        and re.fullmatch(r"[0-9a-f]{40}", new_sha_norm)
        and not _is_synthetic_hex_sha(new_sha_norm)
    )
    has_changed_snapshot = bool(
        prev_snapshot_id
        and prev_snapshot_id != new_snapshot_id
        and prev_snapshot_id.startswith("sha256:")
        and len(prev_snapshot_id) > 15
    )
    prev_prefix_re = (
        re.compile(rf"\b{re.escape(prev_sha_norm[:8])}[0-9a-f]{{0,32}}\b")
        if has_real_prev_sha and prev_sha_norm
        else None
    )

    matches: list[dict[str, Any]] = []
    for fp in _iter_scannable_source_files(root_resolved):
        try:
            rel = fp.relative_to(root_resolved).as_posix()
        except ValueError:
            continue
        rel_parts_lower = {part.lower() for part in Path(rel).parts}
        if "test" not in rel.lower() and not (
            rel_parts_lower & {"test", "tests", "__tests__"}
        ):
            continue

        try:
            content = fp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        lines = content.splitlines()
        content_lower = content.lower()
        has_watermark_token = (
            "contract_sync.json" in content or "hub_commit_sha" in content
        )
        has_live_watermark_path = bool(_LIVE_WATERMARK_PATH_RE.search(content))
        uses_tmp_fixture = any(marker in content for marker in _TMP_FIXTURE_MARKERS)
        has_new_sha = bool(has_real_new_sha and new_sha_norm in content_lower)
        has_new_snapshot = bool(new_snapshot_id and new_snapshot_id in content)

        non_synthetic_shas = [
            sha.lower()
            for sha in _HEX40_RE.findall(content)
            if not _is_synthetic_hex_sha(sha)
        ]

        # Condition 1 (confidence="high"): Live-Repo Watermark Pin
        if has_real_prev_sha and prev_sha_norm and not has_new_sha:
            if prev_sha_norm in content_lower:
                matches.append(
                    {
                        "path": rel,
                        "line": _find_first_line(
                            lines, prev_sha_norm, case_insensitive=True
                        ),
                        "confidence": "high",
                        "reason": f"pins replaced hub_commit_sha '{prev_sha_norm}'",
                    }
                )
                continue
            if (
                has_watermark_token
                and prev_prefix_re is not None
                and prev_prefix_re.search(content_lower)
            ):
                matches.append(
                    {
                        "path": rel,
                        "line": _find_first_line(
                            lines, prev_sha_norm[:8], case_insensitive=True
                        ),
                        "confidence": "high",
                        "reason": f"pins replaced hub_commit_sha prefix '{prev_sha_norm[:8]}'",
                    }
                )
                continue

        if (
            has_changed_snapshot
            and prev_snapshot_id
            and not has_new_snapshot
            and prev_snapshot_id in content
        ):
            matches.append(
                {
                    "path": rel,
                    "line": _find_first_line(lines, prev_snapshot_id),
                    "confidence": "high",
                    "reason": f"pins replaced snapshot_id '{prev_snapshot_id}'",
                }
            )
            continue

        if (
            has_live_watermark_path
            and non_synthetic_shas
            and not has_new_sha
            and not uses_tmp_fixture
        ):
            matches.append(
                {
                    "path": rel,
                    "line": _find_first_line(
                        lines, non_synthetic_shas[0], case_insensitive=True
                    ),
                    "confidence": "high",
                    "reason": (
                        "reads .agents/contract_sync.json with hardcoded 40-hex SHA "
                        "allow-list omitting new hub_commit_sha"
                    ),
                }
            )
            continue

        # Condition 2 (confidence="advisory"): Unbound Heuristic Allow-List Candidate
        if (
            has_watermark_token
            and non_synthetic_shas
            and not has_new_sha
            and not uses_tmp_fixture
        ):
            matches.append(
                {
                    "path": rel,
                    "line": _find_first_line(
                        lines, non_synthetic_shas[0], case_insensitive=True
                    ),
                    "confidence": "advisory",
                    "reason": (
                        "references contract_sync.json/hub_commit_sha alongside "
                        "hardcoded 40-hex SHA omitting new hub_commit_sha"
                    ),
                }
            )

    return sorted(matches, key=lambda m: (str(m["path"]), int(m["line"])))


def compute_semantic_delta(
    current_data: dict[str, Any],
    baseline_snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Compute semantic diff between current contract structures and baseline_snapshot."""
    cur_ep: set[str] = set(current_data.get("endpoints", []))
    base_ep: set[str] = set(baseline_snapshot.get("endpoints", []))
    added_ep = sorted(cur_ep - base_ep)
    removed_ep = sorted(base_ep - cur_ep)

    cur_keys: set[str] = set(current_data.get("payload_keys", []))
    base_keys: set[str] = set(baseline_snapshot.get("payload_keys", []))
    added_keys = sorted(cur_keys - base_keys)
    removed_keys = sorted(base_keys - cur_keys)

    cur_fields: dict[str, str] = current_data.get("payload_fields", {})
    base_fields: dict[str, str] = baseline_snapshot.get("payload_fields", {})

    modified_fields: list[str] = []
    for k, cur_type in cur_fields.items():
        if k in base_fields:
            base_type = base_fields[k]
            if base_type != cur_type:
                modified_fields.append(f"{k}: {base_type} -> {cur_type}")

    cur_steps: list[str] = current_data.get("pipeline_steps", [])
    base_steps: list[str] = baseline_snapshot.get("pipeline_steps", [])
    modified_steps: list[str] = []
    if cur_steps != base_steps:
        modified_steps = [
            f"Pipeline steps changed from {len(base_steps)} to {len(cur_steps)} step(s)"
        ]

    cur_rfcs: dict[str, dict[str, str]] = current_data.get("rfcs", {})
    base_rfcs: dict[str, dict[str, str]] = baseline_snapshot.get("rfcs", {})
    cur_rfc_ids = set(cur_rfcs.keys())
    base_rfc_ids = set(base_rfcs.keys())
    added_rfcs = sorted(cur_rfc_ids - base_rfc_ids)
    removed_rfcs = sorted(base_rfc_ids - cur_rfc_ids)
    modified_rfcs: list[str] = []
    for rfc_id in sorted(cur_rfc_ids & base_rfc_ids):
        cur_st = cur_rfcs[rfc_id].get("status")
        base_st = base_rfcs[rfc_id].get("status")
        if cur_st != base_st:
            modified_rfcs.append(f"{rfc_id}: {base_st} -> {cur_st}")

    return {
        "added_endpoints": added_ep,
        "removed_endpoints": removed_ep,
        "added_keys": added_keys,
        "removed_keys": removed_keys,
        "modified_field_types": modified_fields,
        "modified_pipeline_steps": modified_steps,
        "added_rfcs": added_rfcs,
        "removed_rfcs": removed_rfcs,
        "modified_rfcs": modified_rfcs,
    }


def load_sync_state(repo_root: Path) -> dict[str, Any]:
    """Load sync state from .agents/contract_sync.json, or return fresh schema template on missing/corrupt."""
    state_file = repo_root / ".agents" / "contract_sync.json"
    if not state_file.is_file():
        return {
            "schema_version": 1,
            "mode": "satellite",
            "domains": {},
        }
    try:
        content = state_file.read_text(encoding="utf-8")
        data = json.loads(content)
        if not isinstance(data, dict):
            raise TypeError("Root JSON must be object")
        return data
    except (json.JSONDecodeError, OSError, TypeError):
        print(
            f"Warning: malformed watermark file at {state_file}, falling back to initial state",
            file=sys.stderr,
        )
        return {
            "schema_version": 1,
            "mode": "satellite",
            "domains": {},
        }


def save_sync_state_atomic(repo_root: Path, state_data: dict[str, Any]) -> None:
    """Atomically write synchronization metadata into .agents/contract_sync.json using temporary file."""
    agents_dir = repo_root / ".agents"
    agents_dir.mkdir(parents=True, exist_ok=True)

    target_file = agents_dir / "contract_sync.json"
    json_bytes = (json.dumps(state_data, indent=2) + "\n").encode("utf-8")

    fd, tmp_path_str = tempfile.mkstemp(
        dir=agents_dir, prefix="contract_sync_", suffix=".tmp"
    )
    tmp_path = Path(tmp_path_str)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(json_bytes)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, target_file)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def render_brief(
    template_path: Path,
    domain: str,
    mode: str,
    sync_status: str,
    snapshot_id: str,
    previous_version: str,
    current_version: str,
    hub_commit_range: str,
    changed_files: list[str],
    endpoints: list[str],
    payload_keys: list[str],
    payload_fields: dict[str, str],
    pipeline_steps: list[str],
    rfcs: dict[str, dict[str, str]],
    heuristic_results: dict[str, str] | None = None,
) -> str:
    """Render canonical delta brief using string.Template."""
    if not template_path.is_file():
        raise FileNotFoundError(f"Template not found at {template_path}")

    template_content = template_path.read_text(encoding="utf-8")
    tmpl = Template(template_content)

    if changed_files:
        changed_summary = "\n".join(f"- `{f}`" for f in changed_files)
    else:
        changed_summary = "- _None (all canonical files identical)_"

    ep_lines: list[str] = []
    for ep in endpoints:
        status_tag = (
            f" — `{heuristic_results.get(ep, 'UNVERIFIED')}`"
            if heuristic_results
            else ""
        )
        ep_lines.append(f"- `{ep}`{status_tag}")
    endpoints_section = "\n".join(ep_lines) if ep_lines else "- _No endpoints declared_"

    pk_lines: list[str] = []
    for k in payload_keys:
        f_type = payload_fields.get(k, "any")
        status_tag = (
            f" — `{heuristic_results.get(k, 'UNVERIFIED')}`"
            if heuristic_results
            else ""
        )
        pk_lines.append(f"- `{k}` (`{f_type}`){status_tag}")
    payload_keys_section = (
        "\n".join(pk_lines) if pk_lines else "- _No payload fields declared_"
    )

    ps_lines: list[str] = [
        f"{i + 1}. **{step}**" for i, step in enumerate(pipeline_steps)
    ]
    pipeline_steps_section = (
        "\n".join(ps_lines) if ps_lines else "- _No pipeline steps declared_"
    )

    rfc_lines: list[str] = []
    for rfc_id, info in rfcs.items():
        rfc_lines.append(
            f"- **{rfc_id}**: {info.get('title', '')} [`{info.get('raw_status', '')}` -> `{info.get('status', '')}`]"
        )
    rfcs_section = (
        "\n".join(rfc_lines) if rfc_lines else "- _No active RFCs or gaps logged_"
    )

    rules = [
        "1. **dev-brainstorming (Stage 1)**: Ground spec on this brief's API & Schema Requirements without re-opening settled contracts.",
        "2. **dev-designer (Stage 2)**: If in Hub mode, enforce task_01 contract-first update followed by post-task_01 snapshot refresh; if in Satellite mode, treat shared-contracts as read-only.",
        f"3. **dev-implementation (Stage 3)**: Verify completion with `sync_contracts.py ack --snapshot {snapshot_id} [--rfc <ID> ... | --all-rfcs]` followed by `check --strict`.",
        "4. **finishing-a-development-branch (Stage 4)**: Archive completed epic artifacts into `.devtool/epic/<epic_slug>/` upon merge.",
    ]
    lifecycle_rules_section = "\n".join(rules)

    return tmpl.substitute(
        domain=domain,
        mode=mode,
        sync_status=sync_status,
        snapshot_id=snapshot_id,
        previous_version=previous_version,
        current_version=current_version,
        hub_commit_range=hub_commit_range,
        changed_files_summary=changed_summary,
        endpoints_section=endpoints_section,
        payload_keys_section=payload_keys_section,
        pipeline_steps_section=pipeline_steps_section,
        rfcs_section=rfcs_section,
        lifecycle_rules_section=lifecycle_rules_section,
    )


def evaluate_domain_sync(
    dom_data: dict[str, Any],
    snapshot_id: str,
    file_hashes: dict[str, str],
    api_data: dict[str, Any],
    arch_data: dict[str, Any],
    gaps_data: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate synchronization drift between on-disk contracts and persisted watermark."""
    prev_file_hashes = dom_data.get("file_hashes", {})
    changed_files = [
        fn for fn in CANONICAL_FILES if prev_file_hashes.get(fn) != file_hashes.get(fn)
    ]
    files_changed = bool(changed_files)

    baseline_snapshot = dom_data.get("baseline_snapshot", {})
    current_contract_snapshot = {
        "endpoints": api_data["endpoints"],
        "headers": api_data["headers"],
        "payload_keys": api_data["payload_keys"],
        "payload_fields": api_data["payload_fields"],
        "pipeline_steps": arch_data["pipeline_steps"],
        "rfcs": gaps_data["rfcs"],
    }
    semantic_deltas = compute_semantic_delta(
        current_contract_snapshot, baseline_snapshot
    )

    rfcs_dict = gaps_data.get("rfcs", {})
    contract_active_rfcs = {
        rfc_id
        for rfc_id, info in rfcs_dict.items()
        if info.get("status") in {"ACTIONABLE_PENDING", "ACKNOWLEDGED_ACTIVE"}
    }
    acknowledged_rfcs = set(dom_data.get("acknowledged_rfcs", []))
    pending_rfcs = sorted(contract_active_rfcs - acknowledged_rfcs)

    has_contract_drift = (
        snapshot_id != dom_data.get("snapshot_id")
        or files_changed
        or any(bool(v) for v in semantic_deltas.values())
    )
    has_pending_rfcs = bool(pending_rfcs)
    sync_status = (
        "DRIFT_DETECTED"
        if has_contract_drift
        else ("PENDING_RFCS" if has_pending_rfcs else "IN_SYNC")
    )

    return {
        "has_drift": has_contract_drift,
        "has_pending_rfcs": has_pending_rfcs,
        "files_in_sync": not has_contract_drift,
        "pending_rfc_count": len(pending_rfcs),
        "sync_status": sync_status,
        "changed_files": changed_files,
        "files_changed": files_changed,
        "semantic_deltas": semantic_deltas,
        "pending_rfcs": pending_rfcs,
        "acknowledged_rfcs": acknowledged_rfcs,
    }


def cmd_check(args: argparse.Namespace) -> int:
    """Execute check subcommand."""
    repo_root = Path(args.repo_root or os.getcwd()).resolve()
    strict = getattr(args, "strict", False)
    as_json = getattr(args, "json", False)
    target_rfcs = getattr(args, "rfc", None) or []

    try:
        domain = resolve_default_domain(repo_root, args.domain)
        topo = resolve_topology(repo_root, domain)
    except TopologyError as exc:
        msg = f"ERROR: {exc}"
        if as_json:
            print(json.dumps({"status": "ERROR", "error": msg}))
        else:
            print(msg, file=sys.stderr)
        return 1

    contract_dir = topo["contract_dir"]
    file_hashes: dict[str, str] = {}
    for fn in CANONICAL_FILES:
        file_hashes[fn] = compute_file_hash(contract_dir / fn)
    snapshot_id = compute_snapshot_id(file_hashes)

    try:
        api_data = parse_api_contract(
            (contract_dir / "api_contract.md").read_text(encoding="utf-8")
        )
        arch_data = parse_architecture_and_flow(
            (contract_dir / "architecture_and_flow.md").read_text(encoding="utf-8")
        )
        gaps_data = parse_gaps_and_rfcs(
            (contract_dir / "gaps_and_rfcs.md").read_text(encoding="utf-8")
        )
    except ContractFormatError as exc:
        msg = f"ERROR: {exc}"
        if as_json:
            print(json.dumps({"status": "ERROR", "error": msg}))
        else:
            print(msg, file=sys.stderr)
        return 1

    watermark_path = repo_root / ".agents" / "contract_sync.json"
    if not watermark_path.is_file():
        report: dict[str, Any] = {
            "status": "INITIAL_SYNC",
            "domain": domain,
            "snapshot_id": snapshot_id,
            "version": api_data["version"],
            "deltas": {
                "changed_files": list(CANONICAL_FILES),
                "endpoints": api_data["endpoints"],
                "payload_keys": api_data["payload_keys"],
                "payload_fields": api_data["payload_fields"],
                "pipeline_steps": arch_data["pipeline_steps"],
                "rfcs": gaps_data["rfcs"],
            },
        }
        if as_json:
            print(json.dumps(report, indent=2))
        else:
            print(f"Domain '{domain}' status: INITIAL_SYNC (watermark absent)")
            print(f"Snapshot ID: {snapshot_id}")
            print(f"Contract Version: {api_data['version']}")
            print(f"Unsynced files: {', '.join(CANONICAL_FILES)}")
        return 1 if strict else 0

    try:
        watermark = json.loads(watermark_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        if as_json:
            print(
                json.dumps(
                    {"status": "INITIAL_SYNC", "warning": "Corrupted watermark JSON"}
                )
            )
        else:
            print(
                "Warning: corrupted watermark JSON, falling back to INITIAL_SYNC",
                file=sys.stderr,
            )
        return 1 if strict else 0

    dom_data = watermark.get("domains", {}).get(domain)
    if not dom_data:
        if as_json:
            print(json.dumps({"status": "INITIAL_SYNC", "domain": domain}))
        else:
            print(
                f"Domain '{domain}' status: INITIAL_SYNC (domain absent from watermark)"
            )
        return 1 if strict else 0

    eval_res = evaluate_domain_sync(
        dom_data=dom_data,
        snapshot_id=snapshot_id,
        file_hashes=file_hashes,
        api_data=api_data,
        arch_data=arch_data,
        gaps_data=gaps_data,
    )
    files_changed = eval_res["files_changed"]
    semantic_deltas = eval_res["semantic_deltas"]
    pending_rfcs = eval_res["pending_rfcs"]
    acknowledged_rfcs = eval_res["acknowledged_rfcs"]
    has_drift = eval_res["has_drift"]
    has_pending_rfcs = eval_res["has_pending_rfcs"]
    files_in_sync = eval_res["files_in_sync"]
    pending_rfc_count = eval_res["pending_rfc_count"]
    sync_status = eval_res["sync_status"]

    repro_warnings = check_hub_commit_reproducibility(
        contract_dir, dom_data, file_hashes, domain=domain
    )
    for warning_msg in repro_warnings:
        print(warning_msg, file=sys.stderr)

    # Scoped RFC check
    if target_rfcs:
        ignore_out_of_scope = bool(getattr(args, "ignore_unacked_out_of_scope", False))
        snapshot_matches = snapshot_id == dom_data.get("snapshot_id")
        modified_rfc_ids = {
            entry.split(":", 1)[0].strip() for entry in semantic_deltas["modified_rfcs"]
        }
        base_rfcs = dom_data.get("baseline_snapshot", {}).get("rfcs", {})
        curr_rfcs = gaps_data.get("rfcs", {})
        rfcs_in_scope_valid = all(
            (
                rfc in acknowledged_rfcs
                and rfc not in pending_rfcs
                and rfc not in semantic_deltas["removed_rfcs"]
                and rfc not in modified_rfc_ids
                and (
                    rfc not in base_rfcs
                    or curr_rfcs.get(rfc, {}).get("title")
                    == base_rfcs.get(rfc, {}).get("title")
                )
            )
            for rfc in target_rfcs
        )
        if ignore_out_of_scope:
            concrete_type_breaks = [
                entry
                for entry in semantic_deltas["modified_field_types"]
                if " -> " not in entry
                or "unknown"
                not in {
                    part.strip() for part in entry.split(":", 1)[-1].split(" -> ", 1)
                }
            ]
            no_breaking_baseline_drift = (
                not semantic_deltas["removed_endpoints"]
                and not semantic_deltas["removed_keys"]
                and not concrete_type_breaks
            )
            scoped_in_sync = rfcs_in_scope_valid and no_breaking_baseline_drift
        else:
            scoped_in_sync = (
                snapshot_matches and rfcs_in_scope_valid and not files_changed
            )

        if as_json:
            out_scoped = {
                "status": "IN_SYNC" if scoped_in_sync else "DRIFT_DETECTED",
                "scoped_in_sync": scoped_in_sync,
                "domain": domain,
                "snapshot_id": snapshot_id,
                "target_rfcs": target_rfcs,
                "warnings": repro_warnings,
            }
            print(json.dumps(out_scoped, indent=2))
        else:
            status_str = "IN_SYNC" if scoped_in_sync else "DRIFT_DETECTED"
            print(f"Domain '{domain}' scoped check for {target_rfcs}: {status_str}")
        return 0 if scoped_in_sync else (1 if strict else 0)

    # Global check
    strict_failure_reason: str | None = (
        "contract_drift"
        if has_drift
        else ("pending_rfcs" if has_pending_rfcs else None)
    )
    if as_json:
        out: dict[str, Any] = {
            "status": sync_status,
            "domain": domain,
            "snapshot_id": snapshot_id,
            "has_drift": has_drift,
            "files_in_sync": files_in_sync,
            "pending_rfc_count": pending_rfc_count,
            "deltas": semantic_deltas,
            "pending_rfcs": pending_rfcs,
            "warnings": repro_warnings,
        }
        if strict:
            out["strict_failure_reason"] = strict_failure_reason
        print(json.dumps(out, indent=2))
    else:
        if sync_status == "PENDING_RFCS":
            entry_word = "entry" if pending_rfc_count == 1 else "entries"
            print(
                f"Domain '{domain}' status: PENDING_RFCS "
                f"(files match watermark; {pending_rfc_count} pending {entry_word})"
            )
        else:
            print(f"Domain '{domain}' status: {sync_status}")
        if strict and strict_failure_reason:
            print(f"Strict Failure Reason: {strict_failure_reason}")
        if pending_rfcs:
            print(f"Pending RFCs: {', '.join(pending_rfcs)}")
        if semantic_deltas["added_endpoints"]:
            print(f"Added Endpoints: {', '.join(semantic_deltas['added_endpoints'])}")
        if semantic_deltas["removed_endpoints"]:
            print(
                f"Removed Endpoints: {', '.join(semantic_deltas['removed_endpoints'])}"
            )
        if semantic_deltas["added_keys"]:
            print(f"Added Payload Keys: {', '.join(semantic_deltas['added_keys'])}")
        if semantic_deltas["removed_keys"]:
            print(f"Removed Payload Keys: {', '.join(semantic_deltas['removed_keys'])}")
        if semantic_deltas["modified_field_types"]:
            print(
                f"Modified Field Types: {', '.join(semantic_deltas['modified_field_types'])}"
            )
        if semantic_deltas["modified_pipeline_steps"]:
            print(
                f"Modified Pipeline Steps: {', '.join(semantic_deltas['modified_pipeline_steps'])}"
            )
        if semantic_deltas["added_rfcs"]:
            print(f"Added RFCs: {', '.join(semantic_deltas['added_rfcs'])}")
        if semantic_deltas["removed_rfcs"]:
            print(f"Removed RFCs: {', '.join(semantic_deltas['removed_rfcs'])}")
        if semantic_deltas["modified_rfcs"]:
            print(f"Modified RFCs: {', '.join(semantic_deltas['modified_rfcs'])}")

    return 1 if (strict and (has_drift or has_pending_rfcs)) else 0


def cmd_brief(args: argparse.Namespace) -> int:
    """Execute brief subcommand."""
    repo_root = Path(args.repo_root or os.getcwd()).resolve()

    try:
        domain = resolve_default_domain(repo_root, args.domain)
        topo = resolve_topology(repo_root, domain)
    except TopologyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    contract_dir = topo["contract_dir"]
    file_hashes: dict[str, str] = {}
    for fn in CANONICAL_FILES:
        file_hashes[fn] = compute_file_hash(contract_dir / fn)
    snapshot_id = compute_snapshot_id(file_hashes)

    try:
        api_data = parse_api_contract(
            (contract_dir / "api_contract.md").read_text(encoding="utf-8")
        )
        arch_data = parse_architecture_and_flow(
            (contract_dir / "architecture_and_flow.md").read_text(encoding="utf-8")
        )
        gaps_data = parse_gaps_and_rfcs(
            (contract_dir / "gaps_and_rfcs.md").read_text(encoding="utf-8")
        )
    except ContractFormatError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    sync_state = load_sync_state(repo_root)
    dom_data = sync_state.get("domains", {}).get(domain)

    if dom_data:
        eval_res = evaluate_domain_sync(
            dom_data=dom_data,
            snapshot_id=snapshot_id,
            file_hashes=file_hashes,
            api_data=api_data,
            arch_data=arch_data,
            gaps_data=gaps_data,
        )
        sync_status = eval_res["sync_status"]
        previous_version = dom_data.get("contract_version", "none")
        changed_files = eval_res["changed_files"]
        prev_commit = dom_data.get("hub_commit_sha", "HEAD")
        curr_commit = get_git_commit_sha(contract_dir) or "HEAD"
        if (
            prev_commit
            and curr_commit
            and prev_commit not in {"HEAD", "uncommitted"}
            and curr_commit not in {"HEAD", "uncommitted"}
            and prev_commit != curr_commit
        ):
            hub_commit_range = f"{prev_commit[:7]}..{curr_commit[:7]}"
        elif prev_commit and prev_commit not in {"HEAD", "uncommitted"}:
            hub_commit_range = prev_commit[:7]
        elif curr_commit and curr_commit not in {"HEAD", "uncommitted"}:
            hub_commit_range = curr_commit[:7]
        else:
            hub_commit_range = "HEAD"
    else:
        sync_status = "INITIAL_SYNC"
        previous_version = "none"
        hub_commit_range = "HEAD"
        changed_files = list(CANONICAL_FILES)

    heuristic_results = scan_target_codebase(
        repo_root=repo_root,
        endpoints=api_data["endpoints"],
        headers=api_data["headers"],
        payload_keys=api_data["payload_keys"],
    )

    template_path = (
        Path(__file__).parent.parent / "templates" / "contract_delta_brief.md.tmpl"
    )
    brief_md = render_brief(
        template_path=template_path,
        domain=domain,
        mode=topo["mode"],
        sync_status=sync_status,
        snapshot_id=snapshot_id,
        previous_version=previous_version,
        current_version=api_data["version"],
        hub_commit_range=hub_commit_range,
        changed_files=changed_files,
        endpoints=api_data["endpoints"],
        payload_keys=api_data["payload_keys"],
        payload_fields=api_data["payload_fields"],
        pipeline_steps=arch_data["pipeline_steps"],
        rfcs=gaps_data["rfcs"],
        heuristic_results=heuristic_results,
    )

    if args.output:
        out_path = Path(args.output).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(brief_md, encoding="utf-8")
        print(f"Requirements brief written to {out_path}")
    else:
        print(brief_md)

    return 0


_STANDARD_TRUNK_REFS: frozenset[str] = frozenset(
    {
        "develop",
        "main",
        "master",
        "origin/develop",
        "origin/main",
        "origin/master",
    }
)


def _git_stdout_sync(repo_root: Path, *args: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def _git_ref_commit_sync(repo_root: Path, ref: str) -> str | None:
    out = _git_stdout_sync(
        repo_root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"
    )
    return out if out else None


def _git_is_ancestor_sync(repo_root: Path, ancestor: str, descendant: str) -> bool:
    try:
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(repo_root),
                "merge-base",
                "--is-ancestor",
                ancestor,
                descendant,
            ],
            capture_output=True,
            check=False,
        )
    except (subprocess.SubprocessError, OSError):
        return False
    return proc.returncode == 0


def _nearest_trunk_sync(repo_root: Path) -> str | None:
    """Return the local trunk HEAD forked from most recently, or None when ambiguous."""
    head = _git_ref_commit_sync(repo_root, "HEAD")
    from_develop = _git_stdout_sync(
        repo_root, "merge-base", "refs/heads/develop", "HEAD"
    )
    from_main = _git_stdout_sync(repo_root, "merge-base", "refs/heads/main", "HEAD")
    if not from_develop or not from_main or head in (from_develop, from_main):
        return None
    if _git_is_ancestor_sync(repo_root, from_main, from_develop):
        return "develop"
    if _git_is_ancestor_sync(repo_root, from_develop, from_main):
        return "main"
    return None


def _resolve_trunk_fallback_base_ref(
    repo_root: Path,
) -> tuple[str | None, str | None]:
    """Mirror verify_polyglot_registry.resolve_default_base_ref steps 4-5."""
    sym_ref = _git_stdout_sync(
        repo_root, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD"
    )
    prefix = "refs/remotes/origin/"
    if sym_ref and sym_ref.startswith(prefix):
        branch = sym_ref[len(prefix) :].strip()
        if branch:
            remote_sha = _git_ref_commit_sync(
                repo_root, f"refs/remotes/origin/{branch}"
            )
            local_sha = _git_ref_commit_sync(repo_root, f"refs/heads/{branch}")
            if remote_sha and local_sha:
                if local_sha != remote_sha and _git_is_ancestor_sync(
                    repo_root, local_sha, remote_sha
                ):
                    return f"origin/{branch}", None
                return branch, None
            if remote_sha:
                return f"origin/{branch}", None
            if local_sha:
                return branch, None

    has_develop = _git_ref_commit_sync(repo_root, "refs/heads/develop") is not None
    has_main = _git_ref_commit_sync(repo_root, "refs/heads/main") is not None
    if has_develop and not has_main:
        return "develop", None
    if has_main and not has_develop:
        return "main", None
    if has_develop and has_main:
        nearest = _nearest_trunk_sync(repo_root)
        if nearest is not None:
            return nearest, None
        return (
            None,
            "Ambiguous default base_ref: both local 'develop' and 'main' branches exist "
            "without resolvable configured base_ref or origin/HEAD, and HEAD history "
            "does not show which trunk it forked from",
        )
    return (
        None,
        "Unable to resolve default base_ref: neither local 'develop' nor 'main' exists "
        "without resolvable configured base_ref or origin/HEAD",
    )


def _current_git_branch(repo_root: Path) -> str | None:
    """Return current short branch name, or None for non-git repos and detached HEAD."""
    return _git_stdout_sync(repo_root, "symbolic-ref", "--quiet", "--short", "HEAD")


def _get_protected_base_branches(repo_root: Path) -> set[str]:
    """Return base branch names guarded against unflagged ack execution."""
    bases = {"develop", "main"}
    map_file = repo_root / ".agents" / "contract_map.json"
    if map_file.is_file():
        try:
            map_data = json.loads(map_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            map_data = None
        if isinstance(map_data, dict):
            cfg_base = map_data.get("base_ref")
            if isinstance(cfg_base, str) and cfg_base.strip():
                bases.add(cfg_base.strip())
    return bases


def _find_stale_snapshot_references(
    repo_root: Path,
    prev_snapshot_id: str | None,
    new_snapshot_id: str,
) -> list[str]:
    """Scan tracked files for lingering references to prev_snapshot_id."""
    if not prev_snapshot_id or prev_snapshot_id == new_snapshot_id:
        return []
    try:
        proc = subprocess.run(
            ["git", "ls-files", "-z"],
            check=False,
            cwd=repo_root,
            capture_output=True,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if proc.returncode != 0:
        return []
    stale_paths: list[str] = []
    for raw in proc.stdout.decode("utf-8", errors="surrogateescape").split("\0"):
        if not raw:
            continue
        norm = raw.replace("\\", "/")
        if (
            norm == ".agents/contract_sync.json"
            or norm.startswith(".devtool/archive/")
            or norm.endswith(".log")
        ):
            continue
        full_path = repo_root / raw
        if not full_path.is_file():
            continue
        try:
            if full_path.stat().st_size > MAX_SCAN_FILE_BYTES:
                continue
            content = full_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if prev_snapshot_id in content:
            stale_paths.append(norm)
    return sorted(stale_paths)


def cmd_ack(args: argparse.Namespace) -> int:
    """Execute ack subcommand recording snapshot-and-scope-bound synchronization state."""
    repo_root = Path(args.repo_root or os.getcwd()).resolve()
    expected_snapshot = getattr(args, "snapshot", None)
    explicit_rfcs = set(getattr(args, "rfc", None) or [])
    all_rfcs = getattr(args, "all_rfcs", False)
    allow_uncommitted_hub = bool(getattr(args, "allow_uncommitted_hub", False))
    allow_on_base = bool(getattr(args, "allow_on_base", False))
    fail_on_pinned_tests = bool(getattr(args, "fail_on_pinned_tests", False))

    if not allow_on_base:
        current_branch = _current_git_branch(repo_root)
        if (
            current_branch is not None
            and current_branch in _get_protected_base_branches(repo_root)
        ):
            print(
                f"ERROR: BASE_BRANCH_ACK_REFUSED: Refusing to run 'ack' directly on base branch "
                f"'{current_branch}'. Acknowledge on a feature/landing branch, or pass "
                "--allow-on-base explicitly for Unit 0 contract landings.",
                file=sys.stderr,
            )
            return 1

    try:
        domain = resolve_default_domain(repo_root, args.domain)
        topo = resolve_topology(repo_root, domain)
    except TopologyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    contract_dir: Path = topo["contract_dir"]
    resolved_dir = contract_dir.resolve()
    hub_git = inspect_hub_git_state(contract_dir)

    try:
        disk_bytes: dict[str, bytes] = {
            fn: (resolved_dir / fn).read_bytes() for fn in CANONICAL_FILES
        }
    except OSError as exc:
        print(f"ERROR: Failed to read canonical contract file: {exc}", file=sys.stderr)
        return 1

    canonical_bytes: dict[str, bytes]
    hub_commit: str
    if hub_git["in_git"]:
        hub_toplevel: Path | None = hub_git["hub_toplevel"]
        head_sha: str | None = hub_git["head_sha"]
        dirty_files: list[str] = hub_git["dirty_files"]
        repo_rel_files: dict[str, str] = hub_git["repo_rel_files"]

        committed_bytes: dict[str, bytes] = {}
        mismatched_files: list[str] = []
        is_clean_committed = False
        if not dirty_files and head_sha is not None and hub_toplevel is not None:
            for fn in CANONICAL_FILES:
                rel_path = repo_rel_files.get(fn)
                blob = (
                    _git_show_bytes(hub_toplevel, f"{head_sha}:{rel_path}")
                    if rel_path
                    else None
                )
                if blob is not None and blob == disk_bytes[fn]:
                    committed_bytes[fn] = blob
                else:
                    mismatched_files.append(fn)
            is_clean_committed = len(committed_bytes) == len(CANONICAL_FILES)

        if is_clean_committed and head_sha is not None:
            canonical_bytes = committed_bytes
            hub_commit = head_sha
        elif not allow_uncommitted_hub:
            if head_sha is None:
                detail = (
                    f"Hub repository at {hub_toplevel} has no commits (unborn HEAD)"
                )
            elif dirty_files:
                detail = (
                    "uncommitted canonical contract file(s) in Hub: "
                    f"{', '.join(dirty_files)}"
                )
            else:
                detail = (
                    f"working-tree canonical contract file(s) differ from Hub HEAD {head_sha}: "
                    f"{', '.join(mismatched_files)}"
                )
            print(
                f"ERROR: UNCOMMITTED_HUB_CONTRACTS: {detail}. "
                "Commit contract edits in Hub first or pass --allow-uncommitted-hub.",
                file=sys.stderr,
            )
            return 1
        else:
            canonical_bytes = disk_bytes
            hub_commit = "uncommitted"
            print(
                f"WARNING: UNCOMMITTED_HUB_CONTRACTS: Proceeding with --allow-uncommitted-hub "
                f"for domain '{domain}'; recording hub_commit_sha='uncommitted'.",
                file=sys.stderr,
            )
    else:
        canonical_bytes = disk_bytes
        hub_commit = "uncommitted"

    file_hashes: dict[str, str] = {
        fn: compute_bytes_hash(canonical_bytes[fn]) for fn in CANONICAL_FILES
    }
    current_snapshot_id = compute_snapshot_id(file_hashes)

    # Snapshot Guard check
    if expected_snapshot and expected_snapshot != current_snapshot_id:
        print(
            f"ERROR: SNAPSHOT_MISMATCH: expected {expected_snapshot}, got {current_snapshot_id}",
            file=sys.stderr,
        )
        return 1

    try:
        api_data = parse_api_contract(
            canonical_bytes["api_contract.md"].decode("utf-8")
        )
        arch_data = parse_architecture_and_flow(
            canonical_bytes["architecture_and_flow.md"].decode("utf-8")
        )
        gaps_data = parse_gaps_and_rfcs(
            canonical_bytes["gaps_and_rfcs.md"].decode("utf-8")
        )
    except ContractFormatError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    # Load existing sync state to preserve other domains and prior RFCs
    sync_state = load_sync_state(repo_root)
    sync_state["schema_version"] = 1
    sync_state["mode"] = topo["mode"]
    domains: dict[str, Any] = sync_state.setdefault("domains", {})

    prev_domain_data = domains.get(domain, {})
    prev_hub_sha_raw = prev_domain_data.get("hub_commit_sha")
    prev_hub_sha = str(prev_hub_sha_raw) if prev_hub_sha_raw else None
    prev_snapshot_raw = prev_domain_data.get("snapshot_id")
    prev_snapshot_id = str(prev_snapshot_raw) if prev_snapshot_raw else None
    prev_ack_rfcs: set[str] = set(prev_domain_data.get("acknowledged_rfcs", []))

    # Identify all active RFC items in contract
    rfcs_dict = gaps_data.get("rfcs", {})
    contract_active_rfcs: set[str] = {
        rfc_id
        for rfc_id, info in rfcs_dict.items()
        if info.get("status") in {"ACTIONABLE_PENDING", "ACKNOWLEDGED_ACTIVE"}
    }

    if all_rfcs or not contract_active_rfcs:
        acknowledged_rfcs = sorted(contract_active_rfcs | prev_ack_rfcs)
        pending_rfcs: list[str] = []
    else:
        # Acknowledge previously acknowledged RFCs plus explicit selections
        newly_acked = prev_ack_rfcs | explicit_rfcs
        acknowledged_rfcs = sorted(contract_active_rfcs & newly_acked)
        pending_rfcs = sorted(contract_active_rfcs - newly_acked)

    baseline_snapshot = {
        "endpoints": api_data["endpoints"],
        "headers": api_data["headers"],
        "payload_keys": api_data["payload_keys"],
        "payload_fields": api_data["payload_fields"],
        "pipeline_steps": arch_data["pipeline_steps"],
        "rfcs": gaps_data["rfcs"],
    }

    domains[domain] = {
        "snapshot_id": current_snapshot_id,
        "hub_commit_sha": hub_commit,
        "contract_version": api_data["version"],
        "last_synced_at": utc_now_iso(),
        "file_hashes": file_hashes,
        "acknowledged_rfcs": acknowledged_rfcs,
        "pending_rfcs": pending_rfcs,
        "acknowledged_endpoints": api_data["endpoints"],
        "baseline_snapshot": baseline_snapshot,
    }

    save_sync_state_atomic(repo_root, sync_state)
    print(f"Watermark acknowledged for domain '{domain}' -> {current_snapshot_id}")

    stale_refs = _find_stale_snapshot_references(
        repo_root, prev_snapshot_id, current_snapshot_id
    )
    if stale_refs:
        print(
            "WARNING: STALE_SNAPSHOT_REFERENCES: "
            f"Tracked file(s) still reference replaced snapshot '{prev_snapshot_id}':",
            file=sys.stderr,
        )
        for rel_path in stale_refs:
            print(f"  - {rel_path}", file=sys.stderr)

    pinned_matches = detect_watermark_pinning_tests(
        repo_root,
        prev_hub_sha=prev_hub_sha,
        new_hub_sha=hub_commit,
        prev_snapshot_id=prev_snapshot_id,
        new_snapshot_id=current_snapshot_id,
    )
    if pinned_matches:
        print(
            "WARNING: WATERMARK_PINNING_TESTS_DETECTED: "
            "Test file(s) may pin prior contract watermark values:",
            file=sys.stderr,
        )
        for match in pinned_matches:
            print(
                f"  - {match['path']}:{match['line']} "
                f"[confidence={match['confidence']}] {match['reason']}",
                file=sys.stderr,
            )
        print(
            "  Remediation: update pinned test assertions so they do not hardcode "
            "transient hub_commit_sha or snapshot_id values.",
            file=sys.stderr,
        )
        if fail_on_pinned_tests and any(
            m["confidence"] == "high" for m in pinned_matches
        ):
            return 1

    return 0


PROTECTED_CONTRACT_PATHS = (
    "shared-contracts",
    ".agents/contract_map.json",
    ".agents/contract_sync.json",
)


def _extract_porcelain_paths(raw_output: str) -> list[str]:
    """Extract normalized repo-relative paths from `git status --porcelain` output."""
    paths: list[str] = []
    for raw_line in raw_output.splitlines():
        line = raw_line.rstrip("\r\n")
        if len(line) < 4:
            continue
        entry = line[3:].strip()
        candidates = entry.split(" -> ") if " -> " in entry else [entry]
        for candidate in candidates:
            cleaned = candidate.strip().strip('"').replace("\\", "/").rstrip("/")
            while cleaned.startswith("./"):
                cleaned = cleaned[2:]
            if cleaned and cleaned not in paths:
                paths.append(cleaned)
    return paths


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


def _strip_ide_title_metadata(raw: str) -> dict[str, Any] | None:
    """Parse JSON settings object and strip `window.title` plus IDE bar color keys."""
    try:
        obj = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    cleaned: dict[str, Any] = dict(obj)
    cleaned.pop("window.title", None)
    colors = cleaned.get("workbench.colorCustomizations")
    if isinstance(colors, dict):
        remaining = {k: v for k, v in colors.items() if k not in _IDE_TITLE_COLOR_KEYS}
        if remaining:
            cleaned["workbench.colorCustomizations"] = remaining
        else:
            cleaned.pop("workbench.colorCustomizations", None)
    return cleaned


def _is_benign_ide_title_settings_change(repo_root: Path) -> bool:
    """Return True when `.vscode/settings.json` differs from HEAD solely in IDE title/bar-color keys."""
    settings_path = repo_root / ".vscode" / "settings.json"
    try:
        current_raw = settings_path.read_text(encoding="utf-8")
    except OSError:
        return False
    head_proc = subprocess.run(
        ["git", "-C", str(repo_root), "show", "HEAD:.vscode/settings.json"],
        capture_output=True,
        text=True,
        check=False,
    )
    before = _strip_ide_title_metadata(
        head_proc.stdout if head_proc.returncode == 0 else "{}"
    )
    after = _strip_ide_title_metadata(current_raw)
    if before is None or after is None or before != after:
        return False
    idx_proc = subprocess.run(
        ["git", "-C", str(repo_root), "show", ":0:.vscode/settings.json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if idx_proc.returncode == 0:
        staged = _strip_ide_title_metadata(idx_proc.stdout)
        if staged is None or staged != before:
            return False
    return True


def _is_protected_contract_path(rel_path: str) -> bool:
    """Return True when rel_path targets shared-contracts or contract metadata files."""
    norm = rel_path.replace("\\", "/").strip().rstrip("/")
    while norm.startswith("./"):
        norm = norm[2:]
    return (
        norm == "shared-contracts"
        or norm.startswith("shared-contracts/")
        or norm in {".agents/contract_map.json", ".agents/contract_sync.json"}
    )


def cmd_diff_check(args: argparse.Namespace) -> int:
    """Audit diff between merge-base and HEAD against .agents/contract_map.json."""
    repo_root = (
        Path(args.repo_root).resolve() if args.repo_root else Path.cwd().resolve()
    )
    is_json = bool(args.json)

    def emit_blocked(
        blockers: list[str],
        mode: str | None = None,
        base_ref: str | None = None,
        merge_base: str | None = None,
        head_sha: str | None = None,
    ) -> int:
        if is_json:
            payload = {
                "status": "BLOCKED",
                "mode": mode,
                "base_ref": base_ref,
                "merge_base": merge_base,
                "head_sha": head_sha,
                "domains": [],
                "violations": [],
                "active_waivers": [],
                "blockers": blockers,
            }
            print(json.dumps(payload, indent=2))
        else:
            print("Status: BLOCKED")
            if mode:
                print(f"Mode: {mode}")
            print("Blockers:")
            for b in blockers:
                print(f"  - {b}")
        return 2

    # 1. Preconditions: Validate HEAD .agents/contract_map.json
    map_file = repo_root / ".agents" / "contract_map.json"
    if not map_file.is_file():
        return emit_blocked(["Missing .agents/contract_map.json at HEAD"])

    try:
        head_map_data = json.loads(map_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return emit_blocked(
            [f"Malformed JSON in .agents/contract_map.json at HEAD: {exc}"]
        )

    valid_map, map_err = validate_contract_map(head_map_data)
    if not valid_map:
        return emit_blocked(
            [f"Invalid .agents/contract_map.json schema at HEAD: {map_err}"]
        )

    head_domains: dict[str, Any] = head_map_data["domains"]

    # 2. Preconditions: Validate --domain filters
    if args.domain:
        for d in args.domain:
            if d not in head_domains:
                return emit_blocked(
                    [f"Unknown domain filter '{d}' not in contract_map.json domains"]
                )

    # 3. Preconditions: Check working-tree cleanliness (strict by default; scoped guard under --allow-dirty)
    allow_dirty = bool(getattr(args, "allow_dirty", False))
    proc_status = subprocess.run(
        [
            "git",
            "-c",
            "core.quotepath=false",
            "status",
            "--porcelain",
            "--untracked-files=no",
        ],
        check=False,
        cwd=repo_root,
        capture_output=True,
    )
    if proc_status.returncode != 0:
        return emit_blocked(
            [
                f"git status failed: {proc_status.stderr.decode(errors='replace').strip()}"
            ]
        )
    tracked_stdout = proc_status.stdout.decode(errors="replace")
    if not allow_dirty:
        if tracked_stdout.strip():
            dirty_lines: list[str] = []
            for raw_ln in tracked_stdout.splitlines():
                if not raw_ln.strip():
                    continue
                paths_for_line = _extract_porcelain_paths(raw_ln)
                if paths_for_line == [
                    ".vscode/settings.json"
                ] and _is_benign_ide_title_settings_change(repo_root):
                    continue
                dirty_lines.append(raw_ln.strip())
            if dirty_lines:
                return emit_blocked(
                    [
                        f"Working tree has tracked modifications: {', '.join(dirty_lines)}"
                    ]
                )
    else:
        proc_protected = subprocess.run(
            [
                "git",
                "-c",
                "core.quotepath=false",
                "status",
                "--porcelain",
                "--untracked-files=all",
                "--",
                *PROTECTED_CONTRACT_PATHS,
            ],
            check=False,
            cwd=repo_root,
            capture_output=True,
        )
        if proc_protected.returncode != 0:
            return emit_blocked(
                [
                    f"git status failed on protected contract paths: {proc_protected.stderr.decode(errors='replace').strip()}"
                ]
            )
        all_dirty_paths = _extract_porcelain_paths(tracked_stdout)
        for p in _extract_porcelain_paths(
            proc_protected.stdout.decode(errors="replace")
        ):
            if p not in all_dirty_paths:
                all_dirty_paths.append(p)
        protected_dirty = [p for p in all_dirty_paths if _is_protected_contract_path(p)]
        if protected_dirty:
            return emit_blocked(
                [
                    f"Working tree has dirty protected contract path(s) disallowed even with --allow-dirty: {', '.join(protected_dirty)}"
                ]
            )

    # 4. Preconditions: Determine effective_base_ref and resolve merge-base
    configured_base_ref: str = head_map_data["base_ref"]
    effective_base_ref: str = args.base_ref if args.base_ref else configured_base_ref

    proc_mb = subprocess.run(
        ["git", "merge-base", effective_base_ref, "HEAD"],
        check=False,
        cwd=repo_root,
        capture_output=True,
    )
    if (
        proc_mb.returncode != 0
        and not args.base_ref
        and configured_base_ref in _STANDARD_TRUNK_REFS
    ):
        fallback_ref, fallback_err = _resolve_trunk_fallback_base_ref(repo_root)
        if fallback_ref is not None:
            effective_base_ref = fallback_ref
            proc_mb = subprocess.run(
                ["git", "merge-base", effective_base_ref, "HEAD"],
                check=False,
                cwd=repo_root,
                capture_output=True,
            )
        elif fallback_err:
            return emit_blocked([fallback_err], base_ref=configured_base_ref)
    if proc_mb.returncode != 0:
        return emit_blocked(
            [
                f"Failed to find git merge-base for base-ref '{effective_base_ref}': {proc_mb.stderr.decode(errors='replace').strip()}"
            ],
            base_ref=effective_base_ref,
        )
    merge_base = proc_mb.stdout.decode().strip()

    proc_head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        check=False,
        cwd=repo_root,
        capture_output=True,
    )
    if proc_head.returncode != 0:
        return emit_blocked(
            [
                f"Failed to resolve git HEAD: {proc_head.stderr.decode(errors='replace').strip()}"
            ]
        )
    head_sha = proc_head.stdout.decode().strip()

    # 5. Preconditions: Topology resolution
    first_domain = next(iter(head_domains))
    try:
        topo = resolve_topology(repo_root, first_domain)
    except (TopologyError, ContractFormatError) as exc:
        return emit_blocked(
            [str(exc)],
            base_ref=effective_base_ref,
            merge_base=merge_base,
            head_sha=head_sha,
        )

    mode = topo["mode"]
    domain_contract_dirs: dict[str, Path] = {}

    if mode == "hub":
        for d in head_domains:
            try:
                d_topo = resolve_topology(repo_root, d)
                domain_contract_dirs[d] = d_topo["contract_dir"]
            except (TopologyError, ContractFormatError) as exc:
                return emit_blocked(
                    [str(exc)],
                    mode=mode,
                    base_ref=effective_base_ref,
                    merge_base=merge_base,
                    head_sha=head_sha,
                )
    elif mode == "satellite":
        for d in head_domains:
            try:
                d_topo = resolve_topology(repo_root, d)
            except (TopologyError, ContractFormatError) as exc:
                return emit_blocked(
                    [str(exc)],
                    mode=mode,
                    base_ref=effective_base_ref,
                    merge_base=merge_base,
                    head_sha=head_sha,
                )
            d_contract_dir = d_topo.get("contract_dir")
            linked_domain = d_contract_dir.name if d_contract_dir else ""
            if d != linked_domain or d_contract_dir is None:
                return emit_blocked(
                    [
                        f"Satellite contract_map.json domain '{d}' does not match linked shared-contracts domain '{linked_domain}'"
                    ],
                    mode=mode,
                    base_ref=effective_base_ref,
                    merge_base=merge_base,
                    head_sha=head_sha,
                )
            domain_contract_dirs[d] = d_contract_dir

    def _collect_satellite_repro_warnings(target_domains: list[str]) -> list[str]:
        if mode != "satellite":
            return []
        sync_file = repo_root / ".agents" / "contract_sync.json"
        if not sync_file.is_file():
            return []
        try:
            sync_data = json.loads(sync_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return []
        if not isinstance(sync_data, dict):
            return []
        sync_domains = sync_data.get("domains")
        if not isinstance(sync_domains, dict):
            return []

        collected: list[str] = []
        for dom_name in target_domains:
            dom_entry = sync_domains.get(dom_name)
            cdir = domain_contract_dirs.get(dom_name)
            if not isinstance(dom_entry, dict) or cdir is None:
                continue
            try:
                live_hashes = {
                    cname: compute_file_hash(cdir / cname) for cname in CANONICAL_FILES
                }
            except OSError:
                continue
            for warn in check_hub_commit_reproducibility(
                cdir, dom_entry, live_hashes, domain=dom_name
            ):
                if warn not in collected:
                    collected.append(warn)
        return collected

    # 6. Short-circuit PASS if M == HEAD
    evaluated_domains = (
        sorted(set(args.domain)) if args.domain else sorted(head_domains.keys())
    )
    if merge_base == head_sha:
        early_warnings = _collect_satellite_repro_warnings(evaluated_domains)
        for warning_msg in early_warnings:
            print(warning_msg, file=sys.stderr)
        early_report: list[dict[str, Any]] = [
            {"domain": d, "changed_files": [], "proof": "none"}
            for d in evaluated_domains
        ]
        if is_json:
            payload = {
                "status": "PASS",
                "mode": mode,
                "base_ref": effective_base_ref,
                "merge_base": merge_base,
                "head_sha": head_sha,
                "domains": early_report,
                "violations": [],
                "active_waivers": [],
                "blockers": [],
                "warnings": early_warnings,
            }
            print(json.dumps(payload, indent=2))
        else:
            print("Status: PASS")
            print(f"Mode: {mode}")
            print(f"Base ref: {effective_base_ref}")
            print("Domains:")
            for item in early_report:
                print(f"  - {item['domain']}: proof={item['proof']}")
        return 0

    # 7. Probe baseline contract_map.json at merge_base
    proc_ls_map = subprocess.run(
        [
            "git",
            "ls-tree",
            "-r",
            "--name-only",
            merge_base,
            "--",
            ".agents/contract_map.json",
        ],
        check=False,
        cwd=repo_root,
        capture_output=True,
    )
    if proc_ls_map.returncode != 0:
        return emit_blocked(
            [
                f"git ls-tree failed for baseline .agents/contract_map.json at {merge_base}: {proc_ls_map.stderr.decode(errors='replace').strip()}"
            ],
            mode=mode,
            base_ref=effective_base_ref,
            merge_base=merge_base,
            head_sha=head_sha,
        )

    baseline_domains: dict[str, Any] = {}
    baseline_waivers: dict[str, Any] = {}
    if proc_ls_map.stdout.strip():
        proc_show_map = subprocess.run(
            ["git", "show", f"{merge_base}:.agents/contract_map.json"],
            check=False,
            cwd=repo_root,
            capture_output=True,
        )
        if proc_show_map.returncode != 0:
            return emit_blocked(
                [
                    f"git show failed for baseline .agents/contract_map.json at {merge_base}: {proc_show_map.stderr.decode(errors='replace').strip()}"
                ],
                mode=mode,
                base_ref=effective_base_ref,
                merge_base=merge_base,
                head_sha=head_sha,
            )
        try:
            base_map_data = json.loads(proc_show_map.stdout.decode("utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            return emit_blocked(
                [
                    f"Malformed JSON in baseline .agents/contract_map.json at {merge_base}: {exc}"
                ],
                mode=mode,
                base_ref=effective_base_ref,
                merge_base=merge_base,
                head_sha=head_sha,
            )
        valid_base_map, base_map_err = validate_contract_map(base_map_data)
        if not valid_base_map:
            return emit_blocked(
                [
                    f"Invalid schema in baseline .agents/contract_map.json at {merge_base}: {base_map_err}"
                ],
                mode=mode,
                base_ref=effective_base_ref,
                merge_base=merge_base,
                head_sha=head_sha,
            )
        baseline_domains = base_map_data["domains"]
        for w in base_map_data.get("waivers") or []:
            baseline_waivers[w["id"]] = w

    violations: list[dict[str, str]] = []

    # 8. Check historical waiver immutability
    head_waivers: dict[str, Any] = {}
    for w in head_map_data.get("waivers") or []:
        head_waivers[w["id"]] = w

    invalid_waiver_ids: set[str] = set()

    for wid, w_base in baseline_waivers.items():
        if wid in head_waivers:
            w_head = head_waivers[wid]
            if (
                w_head["domain"] != w_base["domain"]
                or w_head["paths"] != w_base["paths"]
                or w_head["reason"] != w_base["reason"]
                or w_head.get("gap") != w_base.get("gap")
            ):
                invalid_waiver_ids.add(wid)
                violations.append(
                    {
                        "domain": str(w_head.get("domain", "")),
                        "path": ".agents/contract_map.json",
                        "reason": f"Illegal mutation of historical waiver '{wid}'",
                    }
                )

    newly_added_waivers = [
        w for wid, w in head_waivers.items() if wid not in baseline_waivers
    ]

    for w in newly_added_waivers:
        gap = w.get("gap")
        if gap is not None:
            wdomain = w["domain"]
            if mode == "hub":
                gaps_file = (
                    repo_root / "shared-contracts" / wdomain / "gaps_and_rfcs.md"
                )
            else:
                contract_dir_opt = domain_contract_dirs.get(wdomain) or topo.get(
                    "contract_dir"
                )
                gaps_file = (
                    (contract_dir_opt / "gaps_and_rfcs.md")
                    if contract_dir_opt
                    else (repo_root / "shared-contracts" / "gaps_and_rfcs.md")
                )
            if not gaps_file.is_file():
                invalid_waiver_ids.add(w["id"])
                violations.append(
                    {
                        "domain": str(wdomain),
                        "path": ".agents/contract_map.json",
                        "reason": f"Waiver '{w['id']}' cites gap '{gap}' but {gaps_file} does not exist",
                    }
                )
            else:
                try:
                    gaps_content = gaps_file.read_text(encoding="utf-8")
                    gaps_parsed = parse_gaps_and_rfcs(gaps_content)
                    rfcs_dict = gaps_parsed.get("rfcs", {})
                    if gap not in rfcs_dict:
                        invalid_waiver_ids.add(w["id"])
                        violations.append(
                            {
                                "domain": str(wdomain),
                                "path": ".agents/contract_map.json",
                                "reason": f"Waiver '{w['id']}' cites non-existent gap '{gap}'",
                            }
                        )
                    else:
                        norm_status = str(rfcs_dict[gap].get("status", ""))
                        raw_status = str(rfcs_dict[gap].get("raw_status", norm_status))
                        if norm_status not in (
                            "ACTIONABLE_PENDING",
                            "ACKNOWLEDGED_ACTIVE",
                        ):
                            invalid_waiver_ids.add(w["id"])
                            violations.append(
                                {
                                    "domain": str(wdomain),
                                    "path": ".agents/contract_map.json",
                                    "reason": f"Waiver '{w['id']}' cites INACTIVE gap '{gap}' (status: {raw_status})",
                                }
                            )
                except (ContractFormatError, OSError) as exc:
                    invalid_waiver_ids.add(w["id"])
                    violations.append(
                        {
                            "domain": str(wdomain),
                            "path": ".agents/contract_map.json",
                            "reason": f"Failed to parse gaps_and_rfcs.md for waiver '{w['id']}': {exc}",
                        }
                    )

    # 9. Extract changed files via git diff --no-ext-diff --no-renames --name-only -z M..HEAD
    proc_diff = subprocess.run(
        [
            "git",
            "diff",
            "--no-ext-diff",
            "--no-renames",
            "--name-only",
            "-z",
            f"{merge_base}..HEAD",
        ],
        check=False,
        cwd=repo_root,
        capture_output=True,
    )
    if proc_diff.returncode != 0:
        return emit_blocked(
            [f"git diff failed: {proc_diff.stderr.decode(errors='replace').strip()}"],
            mode=mode,
            base_ref=effective_base_ref,
            merge_base=merge_base,
            head_sha=head_sha,
        )

    raw_diff = proc_diff.stdout.decode("utf-8", errors="surrogateescape")
    changed_files = [f for f in raw_diff.split("\0") if f]

    # 10. Evaluate domains across union(HEAD, baseline)
    all_domains = sorted(set(head_domains) | set(baseline_domains))
    if args.domain:
        domains_to_evaluate = sorted(set(args.domain))
    else:
        domains_to_evaluate = all_domains

    # Check deleted baseline domains
    for d in sorted(set(baseline_domains) - set(head_domains)):
        if d in domains_to_evaluate:
            base_cfg = baseline_domains[d]
            matching_changed = [
                f for f in changed_files if path_matches_domain(f, base_cfg)
            ]
            if matching_changed:
                violations.append(
                    {
                        "domain": d,
                        "path": ".agents/contract_map.json",
                        "reason": f"Domain '{d}' was deleted at HEAD but has changed baseline-mapped files: {', '.join(matching_changed)}",
                    }
                )

    domains_report: list[dict[str, Any]] = []
    active_waivers: list[dict[str, Any]] = []

    for d in domains_to_evaluate:
        if d not in head_domains:
            continue

        head_cfg = head_domains[d]
        base_cfg = baseline_domains.get(d)
        changed_mapped: list[str] = []
        for f in changed_files:
            matched = False
            if path_matches_domain(f, head_cfg) or (
                base_cfg and path_matches_domain(f, base_cfg)
            ):
                matched = True
            if matched:
                changed_mapped.append(f)

        if not changed_mapped:
            domains_report.append({"domain": d, "changed_files": [], "proof": "none"})
            continue

        changed_mapped = sorted(set(changed_mapped))
        domain_covered = False
        domain_proof = "uncovered"

        if mode == "hub":
            prefix = f"shared-contracts/{d}/"
            canonical_edits = [
                f
                for f in changed_files
                if f
                in (
                    f"{prefix}api_contract.md",
                    f"{prefix}architecture_and_flow.md",
                    f"{prefix}gaps_and_rfcs.md",
                )
            ]
            if canonical_edits:
                domain_covered = True
                domain_proof = "contract_edit"
        elif mode == "satellite":
            proc_ls_sync = subprocess.run(
                [
                    "git",
                    "ls-tree",
                    "-r",
                    "--name-only",
                    merge_base,
                    "--",
                    ".agents/contract_sync.json",
                ],
                check=False,
                cwd=repo_root,
                capture_output=True,
            )
            if proc_ls_sync.returncode != 0:
                return emit_blocked(
                    [
                        f"git ls-tree failed for baseline contract_sync.json: {proc_ls_sync.stderr.decode(errors='replace').strip()}"
                    ],
                    mode=mode,
                    base_ref=effective_base_ref,
                    merge_base=merge_base,
                    head_sha=head_sha,
                )
            base_sync_domains: dict[str, Any] = {}
            if proc_ls_sync.stdout.strip():
                proc_show_sync = subprocess.run(
                    ["git", "show", f"{merge_base}:.agents/contract_sync.json"],
                    check=False,
                    cwd=repo_root,
                    capture_output=True,
                )
                if proc_show_sync.returncode != 0:
                    return emit_blocked(
                        [
                            f"git show failed for baseline contract_sync.json: {proc_show_sync.stderr.decode(errors='replace').strip()}"
                        ],
                        mode=mode,
                        base_ref=effective_base_ref,
                        merge_base=merge_base,
                        head_sha=head_sha,
                    )
                try:
                    base_sync_data = json.loads(proc_show_sync.stdout.decode("utf-8"))
                    base_sync_domains = base_sync_data.get("domains") or {}
                except (json.JSONDecodeError, OSError) as exc:
                    return emit_blocked(
                        [f"Malformed JSON in baseline contract_sync.json: {exc}"],
                        mode=mode,
                        base_ref=effective_base_ref,
                        merge_base=merge_base,
                        head_sha=head_sha,
                    )

            head_sync_file = repo_root / ".agents" / "contract_sync.json"
            if head_sync_file.is_file():
                try:
                    head_sync_data = json.loads(
                        head_sync_file.read_text(encoding="utf-8")
                    )
                    head_sync_domains = head_sync_data.get("domains") or {}
                except (json.JSONDecodeError, OSError) as exc:
                    return emit_blocked(
                        [f"Malformed JSON in HEAD contract_sync.json: {exc}"],
                        mode=mode,
                        base_ref=effective_base_ref,
                        merge_base=merge_base,
                        head_sha=head_sha,
                    )

                contract_dir_opt = domain_contract_dirs.get(d) or topo.get(
                    "contract_dir"
                )
                if not contract_dir_opt:
                    return emit_blocked(
                        ["Missing contract_dir in topology"],
                        mode=mode,
                        base_ref=effective_base_ref,
                        merge_base=merge_base,
                        head_sha=head_sha,
                    )
                try:
                    f_hashes: dict[str, str] = {}
                    for cname in CANONICAL_FILES:
                        cpath = contract_dir_opt / cname
                        if not cpath.is_file():
                            raise ContractFormatError(
                                f"Canonical file {cname} missing from {contract_dir_opt}"
                            )
                        f_hashes[cname] = compute_file_hash(cpath)
                    live_snapshot_id = compute_snapshot_id(f_hashes)
                except (ContractFormatError, OSError) as exc:
                    return emit_blocked(
                        [f"Failed to compute live snapshot_id: {exc}"],
                        mode=mode,
                        base_ref=effective_base_ref,
                        merge_base=merge_base,
                        head_sha=head_sha,
                    )

                head_d_info = head_sync_domains.get(d)
                base_d_info = base_sync_domains.get(d)

                if head_d_info:
                    was_added_or_updated = (base_d_info is None) or (
                        head_d_info != base_d_info
                    )
                    snapshot_matched = (
                        head_d_info.get("snapshot_id") == live_snapshot_id
                    )
                    if was_added_or_updated and snapshot_matched:
                        domain_covered = True
                        domain_proof = "ack"
                    elif (
                        base_d_info is not None
                        and head_d_info == base_d_info
                        and base_d_info.get("snapshot_id") == live_snapshot_id
                    ):
                        domain_covered = True
                        domain_proof = "pre_acknowledged_live_snapshot"

        if domain_covered:
            domains_report.append(
                {"domain": d, "changed_files": changed_mapped, "proof": domain_proof}
            )
        else:
            uncovered: list[str] = []
            matched_waivers_for_d: list[dict[str, Any]] = []
            for f in changed_mapped:
                covered_by_w = False
                for w in newly_added_waivers:
                    if w["domain"] == d:
                        for wp in w["paths"]:
                            if compile_glob(wp).search(f):
                                covered_by_w = True
                                if w not in matched_waivers_for_d:
                                    matched_waivers_for_d.append(w)
                                break
                    if covered_by_w:
                        break
                if not covered_by_w:
                    uncovered.append(f)

            has_invalid_waiver = any(
                w["id"] in invalid_waiver_ids for w in matched_waivers_for_d
            )
            if not uncovered and not has_invalid_waiver:
                domains_report.append(
                    {"domain": d, "changed_files": changed_mapped, "proof": "waiver"}
                )
                for w in matched_waivers_for_d:
                    w_item = {
                        "id": w["id"],
                        "domain": w["domain"],
                        "paths": w["paths"],
                        "reason": w["reason"],
                        "gap": w.get("gap"),
                    }
                    if w_item not in active_waivers:
                        active_waivers.append(w_item)
            else:
                domains_report.append(
                    {"domain": d, "changed_files": changed_mapped, "proof": "uncovered"}
                )
                for uf in uncovered:
                    violations.append(
                        {
                            "domain": d,
                            "path": uf,
                            "reason": f"Mapped file '{uf}' changed in domain '{d}' without canonical contract edit, fresh ack, or active waiver",
                        }
                    )

    diff_warnings = _collect_satellite_repro_warnings(
        [d for d in domains_to_evaluate if d in head_domains]
    )
    for warning_msg in diff_warnings:
        print(warning_msg, file=sys.stderr)

    status = "FAIL" if violations else "PASS"
    exit_code = 1 if violations else 0

    if is_json:
        payload = {
            "status": status,
            "mode": mode,
            "base_ref": effective_base_ref,
            "merge_base": merge_base,
            "head_sha": head_sha,
            "domains": domains_report,
            "violations": violations,
            "active_waivers": active_waivers,
            "blockers": [],
            "warnings": diff_warnings,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(f"Status: {status}")
        print(f"Mode: {mode}")
        print(f"Base ref: {effective_base_ref}")
        print("Domains:")
        for item in domains_report:
            print(
                f"  - {item['domain']}: proof={item['proof']} ({len(item['changed_files'])} changed files)"
            )
        if active_waivers:
            print("Active Waivers:")
            for w in active_waivers:
                print(
                    f"  - [{w['id']}] {w['domain']} ({', '.join(w['paths'])}): {w['reason']} (gap: {w.get('gap')})"
                )
        if violations:
            print("Violations:")
            for v in violations:
                print(f"  - [{v.get('domain', 'general')}] {v['path']}: {v['reason']}")

    return exit_code


def main(argv: list[str] | None = None) -> int:
    """CLI main entrypoint."""
    parser = argparse.ArgumentParser(description="Sync Shared Contracts CLI")
    subparsers = parser.add_subparsers(dest="command")

    p_check = subparsers.add_parser("check", help="Check contract drift")
    p_check.add_argument("--repo-root", type=str, help="Repository root path")
    p_check.add_argument(
        "--domain",
        type=str,
        default=None,
        help="Contract domain name (auto-detected when omitted)",
    )
    p_check.add_argument("--json", action="store_true", help="Emit JSON output")
    p_check.add_argument(
        "--strict", action="store_true", help="Exit 1 if drift detected"
    )
    p_check.add_argument(
        "--rfc",
        action="extend",
        nargs="+",
        help="Target RFC ID(s) for scoped check (multi-value or repeatable)",
    )
    p_check.add_argument(
        "--ignore-unacked-out-of-scope",
        action="store_true",
        help="Ignore unacknowledged out-of-scope Wave 0 additions during intermediate-wave scoped --rfc checks",
    )

    p_brief = subparsers.add_parser(
        "brief", help="Generate Contract Requirements Brief"
    )
    p_brief.add_argument("--repo-root", type=str, help="Repository root path")
    p_brief.add_argument(
        "--domain",
        type=str,
        default=None,
        help="Contract domain name (auto-detected when omitted)",
    )
    p_brief.add_argument("--output", type=str, help="Output markdown path")

    p_ack = subparsers.add_parser("ack", help="Acknowledge contract watermark")
    p_ack.add_argument("--repo-root", type=str, help="Repository root path")
    p_ack.add_argument(
        "--domain",
        type=str,
        default=None,
        help="Contract domain name (auto-detected when omitted)",
    )
    p_ack.add_argument("--snapshot", type=str, help="Expected snapshot ID")
    p_ack.add_argument(
        "--rfc",
        action="extend",
        nargs="+",
        help="RFC ID(s) to acknowledge (multi-value or repeatable)",
    )
    p_ack.add_argument("--all-rfcs", action="store_true", help="Acknowledge all RFCs")
    p_ack.add_argument(
        "--allow-uncommitted-hub",
        action="store_true",
        help="Allow acknowledging uncommitted Hub contracts (records hub_commit_sha='uncommitted')",
    )
    p_ack.add_argument(
        "--allow-on-base",
        action="store_true",
        help="Allow acknowledging contracts directly on a base branch (for Unit 0 contract landings)",
    )
    p_ack.add_argument(
        "--fail-on-pinned-tests",
        action="store_true",
        help="Exit 1 when high-confidence watermark-pinning tests are detected after ack",
    )

    p_diff = subparsers.add_parser(
        "diff-check",
        help="Audit diff between merge-base and HEAD against contract_map.json",
    )
    p_diff.add_argument("--repo-root", type=str, help="Repository root path")
    p_diff.add_argument("--base-ref", type=str, help="Base git reference")
    p_diff.add_argument("--domain", action="append", help="Contract domain filter")
    p_diff.add_argument("--json", action="store_true", help="Emit JSON output")
    p_diff.add_argument(
        "--allow-dirty",
        action="store_true",
        help="Allow dirty non-contract working-tree files while still blocking dirty protected contract paths",
    )

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 1

    if args.command == "check":
        return cmd_check(args)
    if args.command == "brief":
        return cmd_brief(args)
    if args.command == "ack":
        return cmd_ack(args)
    if args.command == "diff-check":
        return cmd_diff_check(args)

    return 1


if __name__ == "__main__":
    sys.exit(main())
