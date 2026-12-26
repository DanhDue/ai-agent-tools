#!/usr/bin/env python3
"""Read-only post-merge Comprehension Drift and ADR 0002 threshold advisor.

Standard library only (plus sibling `project_charter`). Never mutates repository
files, git state, charters, or exclusive locks, and skips `*.vi.md` unconditionally.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
elif sys.path[0] != str(_SCRIPTS_DIR):
    sys.path.remove(str(_SCRIPTS_DIR))
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _state_envelope
import project_charter

DEFAULT_MAX_EPICS = 10
DEFAULT_DRIFT_THRESHOLD = 3
UNBACKED_OPPOSE_RATE_THRESHOLD = 0.20

_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
_TEST_DIRS = frozenset(
    {
        "tests",
        "test",
        "__tests__",
        "integration_test",
        "androidtest",
        "testfixtures",
    }
)
_LEDGER_ENTRY_RE = re.compile(
    r"^\s*-\s+\*\*\[(\d{4}-\d{2}-\d{2})\]\s+`([^`]+)`\*\*\s*:"
)
_MERGE_EPIC_FALLBACK_RE = re.compile(r"\bMerge\s+epic/([A-Za-z0-9_.-]+)")
_SLOT_SUFFIX_RE = re.compile(r"-slot-\d+$")
_FENCE_OPEN_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})(.*)$")
_ROUND_HEADING_RE = re.compile(r"^##\s+Round\s+(\d+)\b")
_POSITION_LINE_RE = re.compile(r"^-\s+\*\*Position\*\*:\s*(\S+)")
_STATUS_LINE_RE = re.compile(r"^-\s+\*\*Status\*\*:\s*(\S+)")
_RAW_OUTPUT_RE = re.compile(
    r"^(?:(?:#{1,6}\s+)|(?:\*\*)|(?:<details>\s*)?(?:<summary>\s*))?"
    r"raw\s+output(?:\*\*)?\s*(?::|\(|</summary>|$)",
    re.IGNORECASE,
)
_FINDING_ROW_RE = re.compile(
    r"^\|\s*\d+\s*\|\s*[*`]*(Critical|Important|Minor)[*`]*\s*\|", re.IGNORECASE
)
_FRONTMATTER_TIER_RE = re.compile(
    r"^review_tier\s*:\s*['\"]?([A-Za-z0-9_-]+)['\"]?\s*$", re.MULTILINE
)


@dataclass(frozen=True)
class DriftHotspot:
    path: str
    epics_touched: int
    doc_updates: int
    epics: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReviewTelemetry:
    epics_sampled: int
    avg_code_rounds: float
    unbacked_oppose_count: int
    unbacked_oppose_rate: float
    round2_new_regressions: int
    principal_epics_sampled: int = 0
    avg_principal_rounds: float = 0.0
    total_tasks: int = 0
    full_review_tasks: int = 0
    non_blocking_observations: int = 0
    first_pass_reviews: int = 0
    first_pass_approved: int = 0
    first_pass_blockers: int = 0


@dataclass(frozen=True)
class Recommendation:
    action: str
    area: str
    detail: str


@dataclass
class _ParsedRound:
    number: int
    status: str | None = None
    position: str | None = None
    critical_count: int = 0
    round2_new_regressions: int = 0


def _is_vi_md(path: str | Path) -> bool:
    return str(path).lower().endswith(".vi.md")


def _normalize_rel_path(raw: str) -> str:
    norm = raw.strip().replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def _is_test_path(path: str) -> bool:
    norm = _normalize_rel_path(path)
    if not norm:
        return False
    posix = PurePosixPath(norm)
    if any(part.lower() in _TEST_DIRS for part in posix.parts[:-1]):
        return True
    name = posix.name
    stem = posix.stem
    return (
        name.startswith("test_")
        or stem.endswith("_test")
        or ".test." in name
        or ".spec." in name
        or name.endswith(("Test.kt", "Test.java", "Tests.swift"))
    )


def _is_drift_doc_path(path: str) -> bool:
    norm = _normalize_rel_path(path)
    if not norm or _is_vi_md(norm) or norm.startswith(".devtool/"):
        return False
    if norm == "README.md":
        return True
    return norm.startswith("docs/") and not norm.startswith("docs/superpowers/")


def _read_text_ro(path: Path) -> str:
    if _is_vi_md(path) or not path.is_file():
        return ""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def _git_lines(root: Path, *args: str) -> list[str]:
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    done = subprocess.run(
        ["git", "-C", str(root), "-c", "core.quotepath=false", *args],
        env=env,
        capture_output=True,
        check=False,
    )
    if done.returncode != 0:
        return []
    text = done.stdout.decode("utf-8", errors="replace")
    return [line for line in text.splitlines() if line]


def _parse_ledger_slugs(root: Path, max_epics: int) -> list[str]:
    text = _read_text_ro(root / ".devtool" / "PROJECT_LEDGER.md")
    if not text:
        return []
    entries: list[tuple[str, int, str]] = []
    for idx, line in enumerate(text.splitlines()):
        match = _LEDGER_ENTRY_RE.match(line)
        if match:
            date_str, slug = match.group(1), match.group(2).strip()
            if slug and not _is_vi_md(slug):
                entries.append((date_str, idx, slug))
    if not entries:
        return []
    entries.sort(key=lambda item: (item[0], item[1]))
    deduped: list[str] = []
    seen: set[str] = set()
    for _, _, slug in reversed(entries):
        if slug not in seen:
            seen.add(slug)
            deduped.append(slug)
    deduped.reverse()
    return deduped[-max_epics:]


def _list_commits(root: Path) -> list[tuple[str, bool, str]]:
    commits: list[tuple[str, bool, str]] = []
    for line in _git_lines(root, "log", "--format=%H%x1f%P%x1f%s"):
        parts = line.split("\x1f", 2)
        if len(parts) != 3:
            continue
        sha, parents, subject = parts
        commits.append((sha, len(parents.split()) >= 2, subject))
    return commits


def _commit_matches_slug(subject: str, slug: str) -> bool:
    upper_subject = subject.upper()
    tags = {
        f"[{slug.upper()}]",
        f"[{slug.replace('-', '_').upper()}]",
        f"[{slug.replace('_', '-').upper()}]",
    }
    if any(tag in upper_subject for tag in tags):
        return True
    merge_pattern = re.compile(
        rf"\bMerge\s+(?:branch\s+['\"]?)?epic/{re.escape(slug)}(?=$|[\s'\":.,;)])"
    )
    return merge_pattern.search(subject) is not None


def _discover_epic_commits(
    root: Path, max_epics: int
) -> list[tuple[str, list[tuple[str, bool]]]]:
    ledger_slugs = _parse_ledger_slugs(root, max_epics)
    if ledger_slugs:
        commits = _list_commits(root)
        result: list[tuple[str, list[tuple[str, bool]]]] = []
        for slug in ledger_slugs:
            matched = [
                (sha, is_merge)
                for sha, is_merge, subject in commits
                if _commit_matches_slug(subject, slug)
            ]
            result.append((slug, matched))
        return result

    by_slug: dict[str, list[tuple[str, bool]]] = {}
    ordered_slugs: list[str] = []
    for line in _git_lines(root, "log", "--merges", "--format=%H%x1f%s"):
        parts = line.split("\x1f", 1)
        if len(parts) != 2:
            continue
        sha, subject = parts
        match = _MERGE_EPIC_FALLBACK_RE.search(subject)
        if match is None:
            continue
        slug = match.group(1).strip().rstrip(".,:;)")
        if not slug or _SLOT_SUFFIX_RE.search(slug) or _is_vi_md(slug):
            continue
        if slug not in by_slug:
            if len(ordered_slugs) >= max_epics:
                continue
            ordered_slugs.append(slug)
            by_slug[slug] = []
        by_slug[slug].append((sha, True))
    return [(slug, by_slug[slug]) for slug in ordered_slugs]


def _commit_changed_paths(root: Path, sha: str, is_merge: bool) -> list[str]:
    if is_merge:
        raw_paths = _git_lines(root, "diff", "--name-only", f"{sha}^1", sha)
    else:
        raw_paths = _git_lines(
            root, "diff-tree", "--root", "--no-commit-id", "--name-only", "-r", sha
        )
    paths: list[str] = []
    for raw in raw_paths:
        norm = _normalize_rel_path(raw)
        if norm and not _is_vi_md(norm):
            paths.append(norm)
    return paths


def _compute_drift_hotspots(
    root: Path,
    epic_commits: Sequence[tuple[str, list[tuple[str, bool]]]],
    drift_threshold: int,
) -> list[DriftHotspot]:
    try:
        charter = project_charter.load_charter(root)
    except project_charter.CharterError:
        charter = None

    epic_has_doc: dict[str, bool] = {}
    path_epics: dict[str, set[str]] = {}

    for slug, commits in epic_commits:
        changed: set[str] = set()
        for sha, is_merge in commits:
            changed.update(_commit_changed_paths(root, sha, is_merge))
        epic_has_doc[slug] = any(_is_drift_doc_path(p) for p in changed)
        for path in changed:
            if _is_vi_md(path) or path.startswith(".devtool/"):
                continue
            if project_charter.is_production_path(path, charter, _is_test_path):
                path_epics.setdefault(path, set()).add(slug)

    hotspots: list[DriftHotspot] = []
    for path, touching in path_epics.items():
        if len(touching) < drift_threshold:
            continue
        doc_updates = sum(1 for slug in touching if epic_has_doc.get(slug, False))
        if doc_updates == 0:
            hotspots.append(
                DriftHotspot(
                    path=path,
                    epics_touched=len(touching),
                    doc_updates=doc_updates,
                    epics=tuple(sorted(touching)),
                )
            )
    hotspots.sort(key=lambda item: (-item.epics_touched, item.path))
    return hotspots


def _update_fence(
    raw_line: str, fence: tuple[str, int] | None
) -> tuple[tuple[str, int] | None, bool]:
    if fence is not None:
        ch, length = fence
        if re.match(rf"^[ ]{{0,3}}{re.escape(ch)}{{{length},}}[ \t]*$", raw_line):
            return None, True
        return fence, True
    match = _FENCE_OPEN_RE.match(raw_line)
    if match:
        marker, rest = match.group(1), match.group(2)
        if marker[0] != "`" or "`" not in rest:
            return (marker[0], len(marker)), True
    return None, False


def _normalize_token(raw: str) -> str:
    cleaned = raw.strip().strip("`*'\"").strip().lower()
    if cleaned == "no-objection":
        return "approve"
    return cleaned


def _parse_review_file(path: Path) -> list[_ParsedRound]:
    text = _read_text_ro(path)
    if not text:
        return []

    rounds: list[_ParsedRound] = []
    current: _ParsedRound | None = None
    fence: tuple[str, int] | None = None
    in_raw = False

    for raw_line in text.splitlines():
        fence, inside_fence = _update_fence(raw_line, fence)
        if inside_fence:
            continue
        stripped = raw_line.strip()
        if stripped.startswith("## "):
            in_raw = False
            round_match = _ROUND_HEADING_RE.match(stripped)
            if round_match:
                current = _ParsedRound(number=int(round_match.group(1)))
                rounds.append(current)
            else:
                current = None
            continue
        if current is None or in_raw:
            continue
        if _RAW_OUTPUT_RE.match(stripped):
            in_raw = True
            continue
        if current.status is None:
            status_match = _STATUS_LINE_RE.match(stripped)
            if status_match:
                current.status = _normalize_token(status_match.group(1))
                continue
        if current.position is None:
            pos_match = _POSITION_LINE_RE.match(stripped)
            if pos_match:
                current.position = _normalize_token(pos_match.group(1))
                continue
        row_match = _FINDING_ROW_RE.match(stripped)
        if row_match:
            severity = row_match.group(1).lower()
            if severity == "critical":
                current.critical_count += 1
            if current.number >= 2 and "[NEW_REGRESSION]" in stripped.upper():
                current.round2_new_regressions += 1

    return [
        entry for entry in rounds if entry.status is None or entry.status == "completed"
    ]


def _is_non_blocking_observation(record: Any) -> bool:
    if isinstance(record, str):
        return "non_blocking_observation" in record.lower()
    if isinstance(record, list):
        return any(_is_non_blocking_observation(item) for item in record)
    if isinstance(record, dict):
        return any(_is_non_blocking_observation(val) for val in record.values())
    return False


def _parse_task_review_tier(path: Path) -> str:
    text = _read_text_ro(path)
    if not text.startswith("---"):
        return "standard"
    parts = text.split("\n---", 1)
    if len(parts) < 2:
        return "standard"
    match = _FRONTMATTER_TIER_RE.search(parts[0])
    return match.group(1).strip().lower() if match else "standard"


def _count_non_blocking_audit_notes(audit_path: Path) -> int:
    text = _read_text_ro(audit_path)
    if not text:
        return 0
    count = 0
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            record = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and isinstance(record.get("observations"), list):
            count += len(record["observations"])
        elif _is_non_blocking_observation(record):
            count += 1
    return count


def _first_pass_reviews(root: Path, epic_slug: str) -> list[dict[str, Any]]:
    """The first-pass `task-reviewer` verdicts in the dispatch ledger of one epic."""
    reviews: list[dict[str, Any]] = []
    for variant in _state_envelope.epic_slug_variants(epic_slug):
        ledger = root / ".devtool" / "logs" / f"dispatch_{variant}.jsonl"
        for line in _read_text_ro(ledger).splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            review = record.get("review") if isinstance(record, dict) else None
            if (
                isinstance(review, dict)
                and review.get("verdict") in ("APPROVED", "CHANGES_REQUESTED")
                and str(review.get("pass", 1)) == "1"
            ):
                reviews.append(review)
    return reviews


def _resolve_epic_dirs(
    root: Path, analyzed_slugs: Sequence[str], max_epics: int
) -> list[Path]:
    epic_root = root / ".devtool" / "epic"
    if not epic_root.is_dir():
        return []
    if analyzed_slugs:
        matched: list[Path] = []
        seen: set[Path] = set()
        for slug in analyzed_slugs:
            if _is_vi_md(slug):
                continue
            direct = epic_root / slug
            candidate: Path | None = None
            if direct.is_dir():
                candidate = direct
            else:
                alt_slug = slug.replace("-", "_")
                if alt_slug != slug:
                    underscored = epic_root / alt_slug
                    if not _is_vi_md(underscored) and underscored.is_dir():
                        candidate = underscored
            if candidate is not None and candidate not in seen:
                seen.add(candidate)
                matched.append(candidate)
        if matched:
            return matched
    try:
        candidates = sorted(
            child
            for child in epic_root.iterdir()
            if not _is_vi_md(child) and child.is_dir()
        )
    except OSError:
        return []
    return candidates[:max_epics]


def _collect_telemetry(
    root: Path, analyzed_slugs: Sequence[str], max_epics: int
) -> ReviewTelemetry:
    epic_dirs = _resolve_epic_dirs(root, analyzed_slugs, max_epics)
    adr0002_epics = 0
    total_code_rounds = 0
    unbacked_oppose_count = 0
    unbacked_oppose_epics = 0
    round2_new_regressions = 0

    principal_epics_sampled = 0
    total_principal_rounds = 0

    total_tasks = 0
    full_review_tasks = 0
    non_blocking_observations = 0
    first_pass: list[dict[str, Any]] = []

    for epic_dir in epic_dirs:
        first_pass += _first_pass_reviews(root, epic_dir.name)
        code_rounds = [
            r
            for r in _parse_review_file(epic_dir / "review_results.md")
            if r.position is not None
        ]
        if code_rounds:
            adr0002_epics += 1
            total_code_rounds += len(code_rounds)
            epic_unbacked = sum(
                1
                for r in code_rounds
                if r.position == "oppose" and r.critical_count == 0
            )
            unbacked_oppose_count += epic_unbacked
            if epic_unbacked > 0:
                unbacked_oppose_epics += 1
            round2_new_regressions += sum(r.round2_new_regressions for r in code_rounds)

        principal_rounds = [
            r
            for r in _parse_review_file(epic_dir / "principal_review.md")
            if r.position is not None
        ]
        if principal_rounds:
            principal_epics_sampled += 1
            total_principal_rounds += len(principal_rounds)

        try:
            children = sorted(epic_dir.iterdir())
        except OSError:
            children = []
        for child in children:
            if _is_vi_md(child):
                continue
            if (
                child.name.startswith("task_")
                and child.name.endswith(".md")
                and child.is_file()
            ):
                total_tasks += 1
                if _parse_task_review_tier(child) == "full":
                    full_review_tasks += 1

        non_blocking_observations += _count_non_blocking_audit_notes(
            epic_dir / "review_audit_notes.jsonl"
        )

    avg_code_rounds = (
        round(total_code_rounds / adr0002_epics, 2) if adr0002_epics > 0 else 0.0
    )
    unbacked_oppose_rate = (
        round(unbacked_oppose_epics / adr0002_epics, 4) if adr0002_epics > 0 else 0.0
    )
    avg_principal_rounds = (
        round(total_principal_rounds / principal_epics_sampled, 2)
        if principal_epics_sampled > 0
        else 0.0
    )

    return ReviewTelemetry(
        epics_sampled=adr0002_epics,
        avg_code_rounds=avg_code_rounds,
        unbacked_oppose_count=unbacked_oppose_count,
        unbacked_oppose_rate=unbacked_oppose_rate,
        round2_new_regressions=round2_new_regressions,
        principal_epics_sampled=principal_epics_sampled,
        avg_principal_rounds=avg_principal_rounds,
        total_tasks=total_tasks,
        full_review_tasks=full_review_tasks,
        non_blocking_observations=non_blocking_observations,
        first_pass_reviews=len(first_pass),
        first_pass_approved=sum(r["verdict"] == "APPROVED" for r in first_pass),
        first_pass_blockers=sum(int(r.get("blockers") or 0) for r in first_pass),
    )


def _build_recommendations(
    hotspots: Sequence[DriftHotspot],
    telemetry: ReviewTelemetry,
    *,
    epics_analyzed: int = 0,
) -> list[Recommendation]:
    recommendations: list[Recommendation] = []
    for hotspot in hotspots:
        recommendations.append(
            Recommendation(
                action="TIGHTEN",
                area="comprehension_drift",
                detail=(
                    f"{hotspot.path} changed in {hotspot.epics_touched} epics "
                    "with 0 docs/README updates"
                ),
            )
        )
    if telemetry.unbacked_oppose_rate > UNBACKED_OPPOSE_RATE_THRESHOLD:
        recommendations.append(
            Recommendation(
                action="TIGHTEN",
                area="unbacked_oppose_rate",
                detail=(
                    f"unbacked_oppose_rate is {telemetry.unbacked_oppose_rate:.1%} "
                    f"({telemetry.unbacked_oppose_count} unbacked oppose round(s) "
                    f"across {telemetry.epics_sampled} sampled epics), exceeding 20% threshold"
                ),
            )
        )
    if telemetry.round2_new_regressions > 0:
        recommendations.append(
            Recommendation(
                action="TIGHTEN",
                area="round2_new_regressions",
                detail=(
                    f"{telemetry.round2_new_regressions} Round 2+ [NEW_REGRESSION] "
                    "finding(s) detected across sampled epics"
                ),
            )
        )
    if (
        epics_analyzed >= 3
        and not hotspots
        and not recommendations
        and telemetry.epics_sampled >= 2
        and telemetry.avg_code_rounds <= 2.0
        and telemetry.round2_new_regressions == 0
        and telemetry.unbacked_oppose_count == 0
        and telemetry.total_tasks >= 4
        and (telemetry.full_review_tasks / telemetry.total_tasks) >= 0.75
    ):
        ratio = telemetry.full_review_tasks / telemetry.total_tasks
        recommendations.append(
            Recommendation(
                action="LOOSEN",
                area="task_review_tier",
                detail=(
                    f"{telemetry.full_review_tasks}/{telemetry.total_tasks} tasks ({ratio:.0%}) "
                    f"used full review across {telemetry.epics_sampled} clean sampled epics "
                    f"(avg_code_rounds={telemetry.avg_code_rounds:.2f}, 0 regressions, "
                    "0 unbacked opposes); consider standard tier for low-risk tasks"
                ),
            )
        )
    return recommendations


def run_tune(
    root: Path,
    *,
    max_epics: int = DEFAULT_MAX_EPICS,
    drift_threshold: int = DEFAULT_DRIFT_THRESHOLD,
) -> tuple[int, dict[str, Any]]:
    """Run read-only Comprehension Drift and ADR 0002 telemetry analysis."""
    if max_epics < 1:
        return 2, {"status": "error", "error": "--epics must be >= 1"}
    if drift_threshold < 1:
        return 2, {"status": "error", "error": "--drift-threshold must be >= 1"}
    if not root.exists() or not root.is_dir():
        return 2, {
            "status": "error",
            "error": f"repository path does not exist or is not a directory: {root}",
        }

    resolved_root = root.resolve()
    epic_commits = _discover_epic_commits(resolved_root, max_epics)
    analyzed_slugs = [slug for slug, _ in epic_commits]
    epics_analyzed = len(analyzed_slugs)

    hotspots = _compute_drift_hotspots(resolved_root, epic_commits, drift_threshold)
    telemetry = _collect_telemetry(resolved_root, analyzed_slugs, max_epics)
    recommendations = _build_recommendations(
        hotspots, telemetry, epics_analyzed=epics_analyzed
    )

    has_tighten = any(rec.action == "TIGHTEN" for rec in recommendations)
    has_loosen = any(rec.action == "LOOSEN" for rec in recommendations)
    status = "attention" if (hotspots or has_tighten) else "ok"
    stance = "TIGHTEN" if has_tighten else ("LOOSEN" if has_loosen else "HOLD")
    summary = (
        f"TUNE: status={status} epics_analyzed={epics_analyzed} "
        f"drift_hotspots={len(hotspots)} recommendations={len(recommendations)}"
    )
    full_review_ratio = (
        round(telemetry.full_review_tasks / telemetry.total_tasks, 4)
        if telemetry.total_tasks > 0
        else 0.0
    )

    report: dict[str, Any] = {
        "status": status,
        "epics_analyzed": epics_analyzed,
        "analyzed_epics": analyzed_slugs,
        "drift_threshold": drift_threshold,
        "drift_hotspots": [
            {
                "path": item.path,
                "epics_touched": item.epics_touched,
                "doc_updates": item.doc_updates,
                "epics": list(item.epics),
            }
            for item in hotspots
        ],
        "review_telemetry": {
            "epics_sampled": telemetry.epics_sampled,
            "avg_code_rounds": telemetry.avg_code_rounds,
            "unbacked_oppose_count": telemetry.unbacked_oppose_count,
            "unbacked_oppose_rate": telemetry.unbacked_oppose_rate,
            "round2_new_regressions": telemetry.round2_new_regressions,
            "principal_epics_sampled": telemetry.principal_epics_sampled,
            "avg_principal_rounds": telemetry.avg_principal_rounds,
        },
        "task_reviewer": {
            "total_tasks": telemetry.total_tasks,
            "full_review_tasks": telemetry.full_review_tasks,
            "full_review_ratio": full_review_ratio,
            "non_blocking_observations": telemetry.non_blocking_observations,
            "first_pass_reviews": telemetry.first_pass_reviews,
            "first_pass_approved": telemetry.first_pass_approved,
            "first_pass_blockers": telemetry.first_pass_blockers,
        },
        "recommendations": [
            {
                "action": rec.action,
                "area": rec.area,
                "detail": rec.detail,
            }
            for rec in recommendations
        ],
        "stance": stance,
        "summary": summary,
    }
    return 0, report


def _format_text_report(report: Mapping[str, Any]) -> str:
    lines = [
        "# Lifecycle Tune Report",
        "",
        f"- **Epics Analyzed**: {report['epics_analyzed']}",
        f"- **Drift Threshold**: {report['drift_threshold']}",
        "",
        "## Comprehension Drift",
    ]
    hotspots: list[dict[str, Any]] = report["drift_hotspots"]
    if hotspots:
        for item in hotspots:
            lines.append(
                f"- `{item['path']}`: epics_touched={item['epics_touched']} "
                f"doc_updates={item['doc_updates']}"
            )
    else:
        lines.append("- None")

    tel: dict[str, Any] = report["review_telemetry"]
    lines += [
        "",
        "## ADR 0002 Review Telemetry",
        f"- epics_sampled: {tel['epics_sampled']}",
        f"- avg_code_rounds: {tel['avg_code_rounds']}",
        f"- unbacked_oppose_count: {tel['unbacked_oppose_count']}",
        f"- unbacked_oppose_rate: {tel['unbacked_oppose_rate']}",
        f"- round2_new_regressions: {tel['round2_new_regressions']}",
    ]
    if tel["principal_epics_sampled"] > 0:
        lines.append(
            f"- principal_epics_sampled: {tel['principal_epics_sampled']} "
            f"(avg_principal_rounds={tel['avg_principal_rounds']})"
        )

    tr: dict[str, Any] = report["task_reviewer"]
    lines += [
        "",
        "## Task-Reviewer Signal",
        f"- total_tasks: {tr['total_tasks']}",
        f"- full_review_tasks: {tr['full_review_tasks']}",
        f"- non_blocking_observations: {tr['non_blocking_observations']}",
        f"- first_pass_reviews: {tr['first_pass_reviews']}"
        + (
            f" (approved={tr['first_pass_approved']}, blockers={tr['first_pass_blockers']})"
            if tr["first_pass_reviews"]
            else ""
        ),
        "",
        "## Recommendations",
    ]
    recs: list[dict[str, Any]] = report["recommendations"]
    if recs:
        for rec in recs:
            lines.append(f"- [{rec['action']}] {rec['area']}: {rec['detail']}")
    elif report["epics_analyzed"] > 0:
        lines.append("- [HOLD] All monitored thresholds are within target bounds")
    else:
        lines.append("- None")

    lines += ["", str(report["summary"])]
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tune_lifecycle.py",
        description=(
            "Read-only post-merge Comprehension Drift, ADR 0002 telemetry, "
            "and task-reviewer threshold advisor."
        ),
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="Path to the target repository (default: current directory).",
    )
    parser.add_argument(
        "--epics",
        type=int,
        default=DEFAULT_MAX_EPICS,
        help=f"Maximum recent epics to analyze (default: {DEFAULT_MAX_EPICS}, must be >= 1).",
    )
    parser.add_argument(
        "--drift-threshold",
        type=int,
        default=DEFAULT_DRIFT_THRESHOLD,
        help=(
            "Minimum distinct epics modifying a production file with 0 doc updates "
            f"to flag Comprehension Drift (default: {DEFAULT_DRIFT_THRESHOLD}, must be >= 1)."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON instead of markdown text.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    rc, report = run_tune(
        Path(args.repo),
        max_epics=args.epics,
        drift_threshold=args.drift_threshold,
    )
    if rc != 0:
        print(f"error: {report.get('error', 'invalid arguments')}", file=sys.stderr)
        return rc
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(_format_text_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
