#!/usr/bin/env python3
"""Pre-edit Impact and Conflict Checker Engine.

Analyzes potential blast radius, upstream git divergence, cross-platform bridge
contracts, and test coverage before source code modifications occur.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        ".dart_tool",
        "build",
        ".build",
        ".gradle",
        "dist",
        ".worktrees",
        "coverage",
        "target",
        ".venv",
        "venv",
        ".astro",
        ".next",
        "__pycache__",
    }
)

_CALLER_SCAN_EXTS: frozenset[str] = frozenset(
    {
        ".dart",
        ".kt",
        ".java",
        ".swift",
        ".ts",
        ".js",
        ".py",
        ".kts",
        ".rs",
        ".astro",
        ".tsx",
        ".jsx",
        ".mjs",
        ".cjs",
    }
)

_TEST_SCAN_EXTS: frozenset[str] = _CALLER_SCAN_EXTS | {".sh", ".bash", ".go", ".rb"}

_JS_TS_TEST_EXTS: tuple[str, ...] = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
_COMPATIBLE_TEST_EXTS: dict[str, tuple[str, ...]] = {
    ".astro": _JS_TS_TEST_EXTS,
    ".tsx": _JS_TS_TEST_EXTS,
    ".jsx": _JS_TS_TEST_EXTS,
    ".ts": _JS_TS_TEST_EXTS,
    ".js": _JS_TS_TEST_EXTS,
    ".mjs": _JS_TS_TEST_EXTS,
    ".cjs": _JS_TS_TEST_EXTS,
}

MANIFEST_FILENAMES: frozenset[str] = frozenset(
    {"pubspec.yaml", "Cargo.toml", "package.json", "pnpm-workspace.yaml"}
)

_MANIFEST_PARITY_MARKERS: tuple[str, ...] = (
    "workspace",
    "members",
    "packages",
    "kFirstPartyPackages",
    "loadYaml",
    "tomllib",
    "workspaces",
)

_CONTRACT_GATE_TAG = (
    "[EPIC_BOUNDARY_CONTRACT_GATE — route to final contract-ack task REGRESSION only]"
)

_GENERIC_ENTRYPOINT_STEMS: frozenset[str] = frozenset(
    {"lib", "mod", "index", "__init__", "main"}
)
_GENERIC_CONTAINER_DIRS: frozenset[str] = frozenset(
    {"src", "lib", "crates", "packages", "features", "test", "tests", "__tests__"}
)
_CONTENT_FALLBACK_EXCLUDED_STEMS: frozenset[str] = frozenset(
    {"__init__", "main", "index", "utils", "common"}
)
_HOT_SHARED_DOC_EXACT_PATHS: frozenset[str] = frozenset(
    {
        "CHANGELOG.md",
        ".devtool/GATE_LEDGER.md",
        ".devtool/PROJECT_LEDGER.md",
        ".agents/contract_sync.json",
    }
)


@dataclass
class DivergenceResult:
    has_divergence: bool = False
    base_ref: str = ""
    base_mode: str = "branch"
    merge_base: str = ""
    divergent_commits: list[dict[str, str]] = field(default_factory=list)
    dirty_files: list[str] = field(default_factory=list)
    classified_files: dict[str, str] = field(default_factory=dict)


@dataclass
class ImpactReport:
    files: list[str] = field(default_factory=list)
    symbols: list[str] = field(default_factory=list)
    divergence: DivergenceResult | None = None
    callers: dict[str, list[int]] = field(default_factory=dict)
    bridges: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    coverage: dict[str, dict[str, Any]] = field(default_factory=dict)
    contract_gate_tests: list[str] = field(default_factory=list)
    manifest_parity_tests: list[str] = field(default_factory=list)


def resolve_base_ref(repo: Path, candidate: str | None = None) -> str:
    """Resolve the nearest base reference (e.g. develop, main, origin/develop)."""
    if candidate:
        return candidate
    for ref in ("develop", "origin/develop", "main", "origin/main"):
        res = subprocess.run(
            ["git", "rev-parse", "--verify", ref],
            cwd=repo,
            capture_output=True,
            text=True,
        )
        if res.returncode == 0:
            return ref
    return "HEAD"


def _resolve_base_mode(repo: Path, resolved_base: str) -> str:
    """Classify resolved_base as 'pinned' (raw commit SHA) or 'branch' (ref/HEAD)."""
    if not resolved_base or resolved_base == "HEAD":
        return "branch"
    for ref in (
        resolved_base,
        f"refs/heads/{resolved_base}",
        f"refs/remotes/{resolved_base}",
        f"refs/tags/{resolved_base}",
    ):
        ref_res = subprocess.run(
            ["git", "show-ref", "--verify", "--quiet", ref],
            cwd=repo,
            capture_output=True,
            text=True,
        )
        if ref_res.returncode == 0:
            return "branch"
    commit_res = subprocess.run(
        ["git", "rev-parse", "--verify", f"{resolved_base}^{{commit}}"],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    if commit_res.returncode == 0:
        return "pinned"
    return "branch"


def _classify_divergent_file(file_path: str) -> str:
    """Classify a divergent file path as 'hot_shared_doc' or 'code'."""
    norm = PurePosixPath(file_path.replace("\\", "/")).as_posix()
    if (
        norm.startswith("docs/planning/")
        or norm in _HOT_SHARED_DOC_EXACT_PATHS
        or fnmatch.fnmatchcase(PurePosixPath(norm).name, "*contract_brief*.md")
    ):
        return "hot_shared_doc"
    return "code"


def check_upstream_divergence(
    repo: Path, files: list[str], base_ref: str | None = None
) -> DivergenceResult:
    """Check if upstream base_ref has unmerged commits touching target files."""
    resolved_base = resolve_base_ref(repo, base_ref)
    result = DivergenceResult(
        base_ref=resolved_base,
        base_mode=_resolve_base_mode(repo, resolved_base),
    )

    mb_res = subprocess.run(
        ["git", "merge-base", "HEAD", resolved_base],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    if mb_res.returncode != 0:
        return result

    merge_base = mb_res.stdout.strip()
    result.merge_base = merge_base

    for file_path in files:
        # Check git log between merge-base and base_ref for this file
        log_res = subprocess.run(
            [
                "git",
                "log",
                "--format=%H|%an|%ad|%s",
                f"{merge_base}..{resolved_base}",
                "--",
                file_path,
            ],
            cwd=repo,
            capture_output=True,
            text=True,
        )
        if log_res.returncode == 0 and log_res.stdout.strip():
            file_diverged = False
            for line in log_res.stdout.strip().splitlines():
                parts = line.split("|", 3)
                if len(parts) == 4:
                    file_diverged = True
                    result.divergent_commits.append(
                        {
                            "hash": parts[0][:8],
                            "author": parts[1],
                            "date": parts[2],
                            "subject": parts[3],
                            "file": file_path,
                        }
                    )
            if file_diverged:
                result.classified_files[file_path] = _classify_divergent_file(file_path)

        # Check dirty worktree status
        status_res = subprocess.run(
            ["git", "status", "--porcelain", "--", file_path],
            cwd=repo,
            capture_output=True,
            text=True,
        )
        if status_res.returncode == 0 and status_res.stdout.strip():
            result.dirty_files.append(file_path)

    if result.divergent_commits:
        result.has_divergence = True

    return result


def check_downstream_callers(
    root: Path,
    symbols: list[str],
    search_files: list[Path] | None = None,
) -> dict[str, list[int]]:
    """Scan the repository for downstream callers, imports, and references to symbols."""
    callers: dict[str, list[int]] = {}
    if not symbols:
        return callers

    patterns = [re.compile(rf"\b{re.escape(s)}\b") for s in symbols]
    search_rel_paths = {str(p.resolve()) for p in (search_files or [])}

    for current_dir, dirs, filenames in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _IGNORED_DIRS and not d.startswith(".")]
        for filename in filenames:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in _CALLER_SCAN_EXTS:
                continue

            file_path = Path(current_dir) / filename
            if str(file_path.resolve()) in search_rel_paths:
                continue

            rel_path = file_path.relative_to(root).as_posix()

            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue

            matched_lines: list[int] = []
            for line_idx, line in enumerate(content.splitlines(), start=1):
                for pat in patterns:
                    if pat.search(line):
                        matched_lines.append(line_idx)
                        break

            if matched_lines:
                callers[rel_path] = matched_lines

    return callers


def check_bridge_contracts(
    root: Path, files: list[Path]
) -> dict[str, dict[str, list[str]]]:
    """Inspect Flutter files for MethodChannel strings and locate native counterparts."""
    bridges: dict[str, dict[str, list[str]]] = {}
    channel_re = re.compile(
        r"""MethodChannel\s*\(\s*['"]([a-zA-Z0-9_\./\-]+)['"]\s*\)"""
    )

    detected_channels: set[str] = set()
    for file_path in files:
        if not file_path.is_file():
            continue
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        for match in channel_re.finditer(text):
            detected_channels.add(match.group(1))

    if not detected_channels:
        return bridges

    # Search android/ and ios/ directories for matching channel names
    for channel in detected_channels:
        bridges[channel] = {"android": [], "ios": []}
        pattern = re.compile(re.escape(channel))

        # Search android
        android_dir = root / "android"
        if android_dir.is_dir():
            for curr, _, files_in_dir in os.walk(android_dir):
                for fname in files_in_dir:
                    if fname.endswith((".kt", ".java")):
                        fp = Path(curr) / fname
                        try:
                            if pattern.search(
                                fp.read_text(encoding="utf-8", errors="ignore")
                            ):
                                bridges[channel]["android"].append(
                                    str(fp.relative_to(root))
                                )
                        except OSError:
                            continue

        # Search ios
        ios_dir = root / "ios"
        if ios_dir.is_dir():
            for curr, _, files_in_dir in os.walk(ios_dir):
                for fname in files_in_dir:
                    if fname.endswith((".swift", ".m", ".h")):
                        fp = Path(curr) / fname
                        try:
                            if pattern.search(
                                fp.read_text(encoding="utf-8", errors="ignore")
                            ):
                                bridges[channel]["ios"].append(
                                    str(fp.relative_to(root))
                                )
                        except OSError:
                            continue

    return bridges


def _is_in_test_dir(rel_parts: tuple[str, ...]) -> bool:
    """Return True if any directory segment indicates a test directory."""
    dirs = rel_parts[:-1]
    for idx, seg in enumerate(dirs):
        low = seg.lower()
        if low in {"test", "tests", "__tests__"}:
            return True
        if (
            idx >= 2
            and dirs[idx - 2].lower() in {"packages", "features"}
            and low.startswith("test")
        ):
            return True
    return False


def _is_test_path(rel_path: str) -> bool:
    """Return True when rel_path is a test filename or resides inside a test directory."""
    path = Path(rel_path)
    filename_low = path.name.lower()
    if "test" in filename_low or ".spec." in filename_low:
        return True
    return _is_in_test_dir(path.parts)


def _is_contract_diff_check_test(rel_path: str, content: str) -> bool:
    """Return True if a test file invokes sync_contracts.py diff-check."""
    if not _is_test_path(rel_path):
        return False
    return "sync_contracts.py" in content and "diff-check" in content


def discover_contract_gate_tests(root: Path) -> dict[str, list[int]]:
    """Discover repository test suites invoking `sync_contracts.py diff-check`."""
    gate_hits: dict[str, list[int]] = {}
    for current_dir, dirs, filenames in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _IGNORED_DIRS and not d.startswith(".")]
        for filename in filenames:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in _TEST_SCAN_EXTS:
                continue
            file_path = Path(current_dir) / filename
            rel_path = file_path.relative_to(root).as_posix()
            if not _is_test_path(rel_path):
                continue
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if not _is_contract_diff_check_test(rel_path, content):
                continue
            matched_lines = [
                idx
                for idx, line in enumerate(content.splitlines(), start=1)
                if "sync_contracts.py" in line or "diff-check" in line
            ]
            gate_hits[rel_path] = matched_lines or [1]
    return {k: gate_hits[k] for k in sorted(gate_hits)}


def _discover_manifest_parity_details(
    root: Path, manifest_files: list[Path]
) -> tuple[dict[str, list[int]], dict[str, list[str]]]:
    """Scan test suites for workspace-manifest parity coverage and group matches by manifest."""
    target_manifests = [mf for mf in manifest_files if mf.name in MANIFEST_FILENAMES]
    if not target_manifests:
        return {}, {}

    manifest_names = sorted({mf.name for mf in target_manifests})
    target_resolved = {str(mf.resolve()) for mf in target_manifests}
    parity_hits: dict[str, list[int]] = {}
    by_manifest: dict[str, list[str]] = {name: [] for name in manifest_names}

    for current_dir, dirs, filenames in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _IGNORED_DIRS and not d.startswith(".")]
        for filename in filenames:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in _TEST_SCAN_EXTS:
                continue
            file_path = Path(current_dir) / filename
            if str(file_path.resolve()) in target_resolved:
                continue
            rel_path = file_path.relative_to(root).as_posix()
            if not _is_test_path(rel_path):
                continue
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            matched_names = [name for name in manifest_names if name in content]
            if not matched_names:
                continue
            if not any(marker in content for marker in _MANIFEST_PARITY_MARKERS):
                continue
            matched_lines = [
                idx
                for idx, line in enumerate(content.splitlines(), start=1)
                if any(name in line for name in matched_names)
            ]
            parity_hits[rel_path] = matched_lines or [1]
            for name in matched_names:
                by_manifest[name].append(rel_path)

    sorted_hits = {k: parity_hits[k] for k in sorted(parity_hits)}
    sorted_by_manifest = {name: sorted(paths) for name, paths in by_manifest.items()}
    return sorted_hits, sorted_by_manifest


def discover_manifest_parity_tests(
    root: Path, manifest_files: list[Path]
) -> dict[str, list[int]]:
    """Discover repository test suites validating workspace manifest parity."""
    hits, _ = _discover_manifest_parity_details(root, manifest_files)
    return hits


def _derive_target_stems(root: Path, src_file: Path) -> list[str]:
    """Derive primary or owning module/crate stems for test pairing."""
    stem = src_file.stem
    if stem not in _GENERIC_ENTRYPOINT_STEMS:
        return [stem] if len(stem) >= 2 else []

    if src_file.parent == root:
        return []

    owner_dir = src_file.parent
    if (
        owner_dir.name.lower() in {"src", "lib"}
        and owner_dir.parent != root
        and owner_dir.parent != owner_dir
    ):
        owner_dir = owner_dir.parent

    owner = owner_dir.name
    if len(owner) < 2 or owner.lower() in _GENERIC_CONTAINER_DIRS:
        return []

    stems = [owner]
    underscored = owner.replace("-", "_")
    if underscored != owner:
        stems.append(underscored)
    return stems


def _direct_test_candidates(
    root: Path,
    src_file: Path,
    rel: Path,
    stems: list[str],
    compat_exts: tuple[str, ...],
) -> list[Path]:
    """Build direct co-located and conventional root-relative test candidate paths."""
    candidates: list[Path] = []
    sub_parent = (
        Path(*rel.parts[1:-1])
        if len(rel.parts) > 1 and rel.parts[0] in {"lib", "src"}
        else None
    )

    colocated_stems = [src_file.stem, *stems]
    seen_coloc: set[str] = set()
    for c_stem in colocated_stems:
        if len(c_stem) < 2 or c_stem in seen_coloc:
            continue
        seen_coloc.add(c_stem)
        for cext in compat_exts:
            candidates.extend(
                [
                    src_file.parent / f"{c_stem}.test{cext}",
                    src_file.parent / f"{c_stem}.spec{cext}",
                    src_file.parent / f"test_{c_stem}{cext}",
                    src_file.parent / f"{c_stem}_test{cext}",
                    src_file.parent / "__tests__" / f"{c_stem}.test{cext}",
                    src_file.parent / "__tests__" / f"{c_stem}.spec{cext}",
                    src_file.parent / "__tests__" / f"{c_stem}{cext}",
                ]
            )

    for s in stems:
        for cext in compat_exts:
            if sub_parent is not None:
                candidates.extend(
                    [
                        root / "test" / sub_parent / f"{s}_test{cext}",
                        root / "tests" / sub_parent / f"test_{s}{cext}",
                        root / "tests" / sub_parent / f"{s}.test{cext}",
                        root / "tests" / sub_parent / f"{s}.spec{cext}",
                    ]
                )
            candidates.extend(
                [
                    root / "test" / rel.parent / f"{s}_test{cext}",
                    root / "test" / f"{s}_test{cext}",
                    root / "test" / f"{s}.test{cext}",
                    root / "test" / f"{s}.spec{cext}",
                    root / "tests" / rel.parent / f"test_{s}{cext}",
                    root / "tests" / rel.parent / f"{s}.test{cext}",
                    root / "tests" / rel.parent / f"{s}.spec{cext}",
                    root / "tests" / f"test_{s}{cext}",
                    root / "tests" / f"{s}_test{cext}",
                    root / "tests" / f"{s}.test{cext}",
                    root / "tests" / f"{s}.spec{cext}",
                    root / "tests" / "unit" / f"test_{s}{cext}",
                    root / "tests" / "integration" / f"test_{s}{cext}",
                    root / "src" / "test" / "java" / rel.parent / f"{s}Test{cext}",
                    root / "Tests" / f"{s}Tests{cext}",
                ]
            )
    return candidates


def _collect_candidate_test_files(
    root: Path, src_file: Path, compat_exts: tuple[str, ...]
) -> list[Path]:
    """Collect sorted test candidate files matching compatible extensions under root."""
    ext_set = {e.lower() for e in compat_exts}
    src_resolved = src_file.resolve()
    found: list[tuple[str, Path]] = []
    for current_dir, dirs, filenames in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _IGNORED_DIRS and not d.startswith(".")]
        for filename in filenames:
            if os.path.splitext(filename)[1].lower() not in ext_set:
                continue
            cand = Path(current_dir) / filename
            if cand == src_file or cand.resolve() == src_resolved:
                continue
            rel_posix = cand.relative_to(root).as_posix()
            if not _is_test_path(rel_posix):
                continue
            found.append((rel_posix, cand))
    found.sort(key=lambda item: item[0])
    return [cand for _, cand in found]


def _matches_conventional_test_filename(tf: Path, stem: str) -> bool:
    """Return True if tf has a conventional test filename for stem."""
    tf_stem = tf.stem
    if tf_stem in {
        f"test_{stem}",
        f"{stem}_test",
        f"{stem}.test",
        f"{stem}.spec",
        f"{stem}Test",
        f"{stem}Tests",
    }:
        return True
    return tf.parent.name == "__tests__" and tf_stem == stem


def _matches_content_for_stem(content: str, stem: str) -> bool:
    """Match stem in test content using import-only rules for 2-3 char stems."""
    if len(stem) <= 3:
        import_pat = re.compile(
            rf"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:use|mod|import|from)\b.*\b{re.escape(stem)}\b"
            rf"|^\s*(?!//|#)[^\n]*\brequire\(\s*['\"][^'\"]*\b{re.escape(stem)}\b"
        )
        return any(import_pat.search(line) for line in content.splitlines())
    return bool(re.search(rf"\b{re.escape(stem)}\b", content))


def _has_inline_rust_tests(src_file: Path) -> bool:
    """Return True if a Rust source file contains an active #[cfg(test)] attribute."""
    if src_file.suffix.lower() != ".rs" or not src_file.is_file():
        return False
    try:
        src_text = src_file.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    uncommented = re.sub(r"//[^\n]*", "", src_text)
    uncommented = re.sub(r"/\*.*?\*/", "", uncommented, flags=re.DOTALL)
    return bool(re.search(r"#\s*\[\s*cfg\s*\(\s*test\s*\)\s*\]", uncommented))


def find_paired_test(root: Path, src_file: Path) -> Path | None:
    """Locate the conventional unit or integration test file for a source file."""
    rel = src_file.relative_to(root)
    ext = src_file.suffix
    compat_exts = _COMPATIBLE_TEST_EXTS.get(ext.lower(), (ext,))
    target_stems = _derive_target_stems(root, src_file)

    for cand in _direct_test_candidates(root, src_file, rel, target_stems, compat_exts):
        if cand.is_file() and cand != src_file:
            return cand

    candidate_tests = _collect_candidate_test_files(root, src_file, compat_exts)

    # 1. Check conventional test filenames first across all candidate test files (len >= 2)
    for stem in target_stems:
        for tf in candidate_tests:
            if _matches_conventional_test_filename(tf, stem):
                return tf

    # 2. Broader filename matches for stems of length >= 4 (e.g. crate integration suites)
    for stem in target_stems:
        if len(stem) < 4:
            continue
        for tf in candidate_tests:
            tf_stem = tf.stem
            tf_rel_parts = tf.relative_to(root).parts
            if tf_stem.startswith(f"test_{stem}"):
                return tf
            if stem in tf_stem and (
                "test" in tf_stem.lower() or "spec" in tf_stem.lower()
            ):
                return tf
            if stem in tf.name and _is_in_test_dir(tf_rel_parts):
                return tf

    # 3. Content fallback inside test directories (import-scoped for 2-3 char stems)
    for stem in target_stems:
        if len(stem) < 2 or stem in _CONTENT_FALLBACK_EXCLUDED_STEMS:
            continue
        for tf in candidate_tests:
            if not _is_in_test_dir(tf.relative_to(root).parts):
                continue
            try:
                txt = tf.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if _matches_content_for_stem(txt, stem):
                return tf

    # 4. Inline Rust #[cfg(test)] fallback
    if _has_inline_rust_tests(src_file):
        return src_file

    return None


def parse_coverage_json_for_file(
    cov_json_path: Path, src_file: Path, root: Path
) -> float | None:
    """Parse Python coverage.json to find coverage percentage for a specific source file."""
    if not cov_json_path.is_file():
        return None
    try:
        data = json.loads(cov_json_path.read_text(encoding="utf-8"))
        files_map = data.get("files", {})
        rel_str = str(src_file.relative_to(root))
        for k, v in files_map.items():
            if k == rel_str or k.endswith(rel_str) or Path(k).name == src_file.name:
                summary = v.get("summary", {})
                pct = summary.get("percent_covered")
                if isinstance(pct, (int, float)):
                    return round(float(pct), 1)
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        return None
    return None


def parse_lcov_for_file(lcov_path: Path, src_file: Path) -> float | None:
    """Parse lcov.info to find coverage percentage for a specific source file."""
    if not lcov_path.is_file():
        return None

    src_name = src_file.name
    try:
        content = lcov_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return None

    in_target = False
    lines_found = 0
    lines_hit = 0

    for line in content.splitlines():
        if line.startswith("SF:"):
            file_in_lcov = line[3:].strip()
            lines_found = 0
            lines_hit = 0
            in_target = (
                file_in_lcov.endswith(str(src_file))
                or Path(file_in_lcov).name == src_name
            )
        elif in_target:
            if line.startswith("LF:"):
                lines_found = int(line[3:].strip())
            elif line.startswith("LH:"):
                lines_hit = int(line[3:].strip())
            elif line.startswith("end_of_record"):
                if lines_found > 0:
                    return round((lines_hit / lines_found) * 100.0, 1)
                return 0.0

    return None


def check_test_coverage(root: Path, files: list[Path]) -> dict[str, dict[str, Any]]:
    """Perform Test Impact Analysis (TIA) and baseline test coverage auditing."""
    coverage_results: dict[str, dict[str, Any]] = {}
    lcov_candidates = [
        root / "coverage" / "lcov.info",
        root / "lcov.info",
        root / "build" / "reports" / "jacoco" / "test" / "jacocoTestReport.xml",
    ]
    lcov_file = next((f for f in lcov_candidates if f.is_file()), None)
    cov_json_candidates = [
        root / "coverage.json",
        root / "build" / "coverage.json",
    ]
    cov_json_file = next((f for f in cov_json_candidates if f.is_file()), None)

    for src_file in files:
        if not src_file.is_file():
            continue
        rel_key = src_file.relative_to(root).as_posix()
        test_file = find_paired_test(root, src_file)

        cov_percent = 0.0
        cov_state = "NO_PAIRED_TEST_NO_REPORT"
        parsed_cov = None
        if lcov_file:
            parsed_cov = parse_lcov_for_file(lcov_file, src_file)
        if parsed_cov is None and cov_json_file:
            parsed_cov = parse_coverage_json_for_file(cov_json_file, src_file, root)

        if parsed_cov is not None:
            cov_percent = parsed_cov
            cov_state = "MEASURED"
        elif test_file is not None:
            cov_percent = 80.0 if not (lcov_file or cov_json_file) else 50.0
            cov_state = "TESTS_PRESENT_NO_REPORT"

        # Check for error handling in source code
        untested_error_paths: list[str] = []
        try:
            content = src_file.read_text(encoding="utf-8", errors="ignore")
            if re.search(r"\bcatch\b|\bonError\b|\bfailure\b", content, re.IGNORECASE):
                if test_file:
                    test_content = test_file.read_text(
                        encoding="utf-8", errors="ignore"
                    )
                    if not re.search(
                        r"throws|error|exception|failure|raises",
                        test_content,
                        re.IGNORECASE,
                    ):
                        untested_error_paths.append(
                            "Unhandled catch/error scenario in test suite"
                        )
                else:
                    untested_error_paths.append(
                        "File has exception handling but zero test coverage"
                    )
        except OSError:
            untested_error_paths = []

        coverage_results[rel_key] = {
            "has_test_file": test_file is not None,
            "test_file": test_file.relative_to(root).as_posix() if test_file else None,
            "coverage_percent": cov_percent,
            "coverage_state": cov_state,
            "untested_error_paths": untested_error_paths,
        }

    return coverage_results


def run_impact_analysis(
    root: Path,
    files: list[str],
    symbols: list[str],
    base_ref: str | None = None,
) -> ImpactReport:
    """Execute full 4-layer impact analysis pipeline."""
    target_paths = [root / f for f in files]

    divergence = check_upstream_divergence(root, files, base_ref=base_ref)
    callers = check_downstream_callers(root, symbols, search_files=target_paths)
    bridges = check_bridge_contracts(root, target_paths)
    coverage = check_test_coverage(root, target_paths)

    contract_gate_hits = discover_contract_gate_tests(root)
    contract_gate_tests = sorted(contract_gate_hits.keys())

    manifest_paths = [
        p for p in target_paths if p.is_file() and p.name in MANIFEST_FILENAMES
    ]
    manifest_hits, manifest_by_name = _discover_manifest_parity_details(
        root, manifest_paths
    )
    manifest_parity_tests = sorted(manifest_hits.keys())
    for test_rel, line_nums in manifest_hits.items():
        if test_rel in callers:
            callers[test_rel] = sorted(set(callers[test_rel]) | set(line_nums))
        else:
            callers[test_rel] = list(line_nums)

    for mf in manifest_paths:
        rel_key = mf.relative_to(root).as_posix()
        matched_tests = manifest_by_name.get(mf.name, [])
        if (
            rel_key in coverage
            and matched_tests
            and not coverage[rel_key]["has_test_file"]
        ):
            coverage[rel_key]["has_test_file"] = True
            coverage[rel_key]["test_file"] = matched_tests[0]
            if coverage[rel_key].get("coverage_state") == "NO_PAIRED_TEST_NO_REPORT":
                coverage[rel_key]["coverage_state"] = "TESTS_PRESENT_NO_REPORT"
                coverage[rel_key]["coverage_percent"] = 80.0
            coverage[rel_key]["untested_error_paths"] = [
                note
                for note in coverage[rel_key]["untested_error_paths"]
                if "zero test coverage" not in note
            ]

    return ImpactReport(
        files=files,
        symbols=symbols,
        divergence=divergence,
        callers=callers,
        bridges=bridges,
        coverage=coverage,
        contract_gate_tests=contract_gate_tests,
        manifest_parity_tests=manifest_parity_tests,
    )


def format_markdown_report(report: ImpactReport) -> str:
    """Format impact report into readable GitHub-flavored Markdown."""
    lines: list[str] = [
        "# Impact Analysis Diagnostic Report",
        "",
        "## 1. Upstream Git Conflict Analysis",
    ]

    div = report.divergence
    if div and div.has_divergence:
        lines.append(
            f"**Status**: 🔴 **DIVERGENCE DETECTED** (against `{div.base_ref}`, `base_mode`: `{div.base_mode}`)"
        )
        lines.append("")
        lines.append("| Commit | Author | Date | Subject | File | Class |")
        lines.append("|---|---|---|---|---|---|")
        for c in div.divergent_commits:
            file_class = div.classified_files.get(
                c["file"], _classify_divergent_file(c["file"])
            )
            lines.append(
                f"| `{c['hash']}` | {c['author']} | {c['date']} | {c['subject']} | `{c['file']}` | `{file_class}` |"
            )
        lines.append("")
        lines.append(
            "> [!CAUTION]\n> Upstream unmerged commits detected. Rebase branch before modifying target files."
        )
    elif div:
        lines.append(
            f"**Status**: 🟢 **CLEAN** (Zero unmerged commits against `{div.base_ref}`, `base_mode`: `{div.base_mode}`)"
        )
    else:
        lines.append("**Status**: 🟢 **CLEAN** (Zero unmerged commits against `base`)")

    if div and div.dirty_files:
        lines.append("")
        lines.append(
            f"**Dirty Worktree**: ⚠️ Uncommitted changes in: {', '.join(f'`{f}`' for f in div.dirty_files)}"
        )

    lines.append("")
    lines.append("## 2. Downstream Callers & Blast Radius")
    gate_set = set(report.contract_gate_tests)
    if report.callers:
        lines.append(f"Found {len(report.callers)} downstream caller files:")
        lines.append("")
        lines.append("| Caller File | Reference Lines |")
        lines.append("|---|---|")
        for f, l_nums in report.callers.items():
            gate_suffix = f" {_CONTRACT_GATE_TAG}" if f in gate_set else ""
            lines.append(
                f"| `{f}`{gate_suffix} | Lines: {', '.join(map(str, l_nums[:8]))} |"
            )
    else:
        lines.append("No downstream callers or external dependencies detected.")

    if report.contract_gate_tests:
        lines.append("")
        lines.append("### Contract Diff-Check Gate Suites")
        for gate_file in report.contract_gate_tests:
            lines.append(f"- `{gate_file}` — {_CONTRACT_GATE_TAG}")

    if report.manifest_parity_tests:
        lines.append("")
        lines.append("### Manifest Parity Suites")
        for parity_file in report.manifest_parity_tests:
            lines.append(f"- `{parity_file}`")

    lines.append("")
    lines.append("## 3. Cross-Platform Bridge Contracts")
    if report.bridges:
        for ch, native_files in report.bridges.items():
            lines.append(f"### Channel: `{ch}`")
            android_list = native_files.get("android", [])
            ios_list = native_files.get("ios", [])
            lines.append(
                f"- **Android**: {', '.join(f'`{f}`' for f in android_list) if android_list else 'None'}"
            )
            lines.append(
                f"- **iOS**: {', '.join(f'`{f}`' for f in ios_list) if ios_list else 'None'}"
            )
    else:
        lines.append("No active `MethodChannel` or Native bridges detected.")

    lines.append("")
    lines.append("## 4. Coverage Safety Net & Test Impact")
    for f, cov_data in report.coverage.items():
        cov_val = cov_data["coverage_percent"]
        cov_state = cov_data.get(
            "coverage_state",
            "MEASURED" if cov_data["has_test_file"] else "NO_PAIRED_TEST_NO_REPORT",
        )
        cov_icon = "🟢" if cov_val >= 80.0 else ("🟡" if cov_val > 0 else "🔴")
        if cov_state == "TESTS_PRESENT_NO_REPORT":
            lines.append(
                f"### File: `{f}` ({cov_icon} {cov_val}% Estimated — Paired Test Present, No Coverage Artifact on Disk)"
            )
        elif cov_state == "NO_PAIRED_TEST_NO_REPORT":
            lines.append(
                f"### File: `{f}` ({cov_icon} Unknown Coverage — No Paired/Nested Test Found, No Coverage Report)"
            )
        else:
            lines.append(f"### File: `{f}` ({cov_icon} {cov_val}% Measured Coverage)")
        if cov_data["has_test_file"]:
            lines.append(f"- **Paired Test**: `{cov_data['test_file']}`")
        elif cov_state == "NO_PAIRED_TEST_NO_REPORT":
            lines.append(
                "- **Paired Test**: ⚠️ **UNPROTECTED CODE (Unknown Coverage — No Paired/Nested Test Found, No Coverage Report)** - No test file found!"
            )
        else:
            lines.append(
                f"- **Paired Test**: ⚠️ **UNPROTECTED CODE ({cov_val}% Measured Coverage)** - No test file found!"
            )
        if cov_data["untested_error_paths"]:
            for err_note in cov_data["untested_error_paths"]:
                lines.append(f"- ⚠️ **Missing Logic Alert**: {err_note}")

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Check pre-edit code impact, blast radius, bridge contracts, and git divergence."
    )
    parser.add_argument(
        "--files", nargs="+", default=[], help="Target files to analyze"
    )
    parser.add_argument(
        "--symbols",
        nargs="+",
        default=[],
        help="Target class or function symbols to trace",
    )
    parser.add_argument(
        "--base-ref", default=None, help="Base git reference (e.g. develop, main)"
    )
    parser.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help="Output report format",
    )

    args = parser.parse_args()
    repo_root = Path.cwd()

    report = run_impact_analysis(
        root=repo_root,
        files=args.files,
        symbols=args.symbols,
        base_ref=args.base_ref,
    )

    if args.format == "json":
        data = asdict(report)
        print(json.dumps(data, indent=2))
    else:
        print(format_markdown_report(report))

    # Determine exit code: 1 if high-risk divergence or unprotected code, 0 otherwise
    has_critical_issue = False
    if report.divergence and report.divergence.has_divergence:
        has_critical_issue = True
    for cov in report.coverage.values():
        if not cov["has_test_file"] or cov["coverage_percent"] < 50.0:
            has_critical_issue = True

    if has_critical_issue:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
