#!/usr/bin/env python3
"""Check that every epic BDD scenario is assigned to a task and covered by an integration test.

Usage:
  check_bdd_traceability.py plan  --scenarios <bdd_scenarios.md> --tasks <task_*.md ...> [--strict-bilingual]
  check_bdd_traceability.py tests --scenarios <bdd_scenarios.md> --roots <dir ...> [--ids <ID ...>]
                                  [--results <report file|dir|glob ...>] [--strict-bilingual]

Exit codes: 0 all covered; 1 traceability failure; 2 usage error.
"""

from __future__ import annotations

import argparse
import contextlib
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from _epic_docs import resolve_epic_doc
from result_reports import (
    ReportError,
    belongs,
    is_tier_c_scenario,
    is_valid_integration_provenance,
    load_reports,
    reference_pattern,
    verdicts,
)

ID_SHAPE = re.compile(r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-[0-9]+")
SCENARIO_KEYWORDS = (
    "Scenario Outline",
    "Scenario Template",
    "Scenario",
    "Example",
    "Khung tình huống",
    "Khung kịch bản",
    "Tình huống",
    "Kịch bản",
)
SCENARIO_LINE = re.compile(
    r"^\s*(?:"
    + "|".join(re.escape(keyword) for keyword in SCENARIO_KEYWORDS)
    + r")\s*:\s*(.*)$"
)
LEADING_TAG = re.compile(r"^\[([^\]]*)\]")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*(\S*)")
COVERS_LINE = re.compile(r"^\s*(?:[-*]\s+)?\**Covers\**\s*:\**\s*(.*)$")
ID_TOKEN = re.compile(r"(?<![A-Za-z0-9-])" + ID_SHAPE.pattern + r"(?![A-Za-z0-9])")


class UsageError(Exception):
    """Missing input: exit 2."""


def read_text(path: Path) -> str:
    """Read a scenario document or task file; anything but UTF-8 is a usage error."""
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise UsageError(f"{path} is not valid UTF-8") from None


def scenario_ids(path: Path) -> tuple[list[str], list[str]]:
    """Identifiers in document order, and the problems found, for one scenario document."""
    ids: list[str] = []
    problems: list[str] = []
    fence_marker: str | None = None
    in_gherkin = False
    for number, line in enumerate(read_text(path).splitlines(), start=1):
        fence = FENCE.match(line)
        if fence and fence_marker is None:
            fence_marker, in_gherkin = (
                fence.group(1),
                fence.group(2).lower() == "gherkin",
            )
            continue
        if (
            fence
            and fence_marker is not None
            and fence.group(1)[0] == fence_marker[0]
            and len(fence.group(1)) >= len(fence_marker)
            and not fence.group(2)
        ):
            fence_marker, in_gherkin = None, False
            continue
        match = SCENARIO_LINE.match(line) if in_gherkin else None
        if not match:
            continue
        tag = LEADING_TAG.match(match.group(1).strip())
        if not tag:
            problems.append(f"{path}:{number}: scenario has no identifier")
        elif not ID_SHAPE.fullmatch(tag.group(1)):
            problems.append(f"{path}:{number}: malformed identifier [{tag.group(1)}]")
        elif tag.group(1) in ids:
            problems.append(f"{path}:{number}: duplicate identifier {tag.group(1)}")
        else:
            ids.append(tag.group(1))
    return ids, problems


def parse_scenario_tiers(text: str) -> dict[str, str]:
    """Map scenario ID to its optional second bracket tag inside gherkin fences."""
    tiers: dict[str, str] = {}
    fence_marker: str | None = None
    in_gherkin = False
    for line in text.splitlines():
        fence = FENCE.match(line)
        if fence and fence_marker is None:
            fence_marker, in_gherkin = (
                fence.group(1),
                fence.group(2).lower() == "gherkin",
            )
            continue
        if (
            fence
            and fence_marker is not None
            and fence.group(1)[0] == fence_marker[0]
            and len(fence.group(1)) >= len(fence_marker)
            and not fence.group(2)
        ):
            fence_marker, in_gherkin = None, False
            continue
        match = SCENARIO_LINE.match(line) if in_gherkin else None
        if not match:
            continue
        rest = match.group(1).strip()
        tag = LEADING_TAG.match(rest)
        if not tag or not ID_SHAPE.fullmatch(tag.group(1)):
            continue
        after = rest[tag.end() :].strip()
        tier_tag = LEADING_TAG.match(after)
        tiers[tag.group(1)] = tier_tag.group(1).strip() if tier_tag else ""
    return tiers


def scenario_tiers(path: Path) -> dict[str, str]:
    """Read scenario tier metadata from a scenario document."""
    return parse_scenario_tiers(read_text(path))


def load_scenarios(
    path: Path, *, strict_bilingual: bool = False
) -> tuple[list[str], list[str]]:
    """Validate the English scenario document; ``strict_bilingual`` is a deprecated no-op."""
    _ = strict_bilingual
    if not path.is_file():
        raise UsageError(f"scenario document not found: {path}")
    ids, problems = scenario_ids(path)
    if not ids and not problems:
        problems.append(f"{path}: no scenarios found inside gherkin fences")
    return ids, problems


def iter_unfenced_lines(text: str) -> Iterator[tuple[int, str]]:
    """Yield `(1-based line_number, raw_line)` for lines outside ``` / ~~~ fenced code blocks."""
    fence_char = ""
    fence_len = 0
    for idx, line in enumerate(text.splitlines(), start=1):
        m = FENCE.match(line)
        if m:
            ticks, info = m.group(1), m.group(2).strip()
            if not fence_char:
                fence_char = ticks[0]
                fence_len = len(ticks)
                continue
            if ticks[0] == fence_char and len(ticks) >= fence_len and not info:
                fence_char = ""
                fence_len = 0
                continue
        if not fence_char:
            yield idx, line


def extract_covers_ids(text: str) -> list[str]:
    """Identifiers named on every unfenced Covers: line, deduplicated in first-seen order."""
    seen: dict[str, None] = {}
    for _line_no, line in iter_unfenced_lines(text):
        match = COVERS_LINE.match(line)
        if match:
            for sc_id in ID_TOKEN.findall(match.group(1)):
                seen.setdefault(sc_id, None)
    return list(seen.keys())


def covers_of(path: Path) -> list[str]:
    """Identifiers named on every unfenced Covers: line of one task file, deduplicated in order."""
    return extract_covers_ids(read_text(path))


def check_plan(
    ids: list[str], task_paths: list[Path]
) -> tuple[dict[str, list[str]], list[str]]:
    coverage: dict[str, list[str]] = {identifier: [] for identifier in ids}
    problems: list[str] = []
    for path in task_paths:
        if not path.is_file():
            raise UsageError(f"task file not found: {path}")
        for identifier in covers_of(path):
            if identifier not in coverage:
                problems.append(f"{path}: Covers names unknown identifier {identifier}")
            elif path.name not in coverage[identifier]:
                coverage[identifier].append(path.name)
    for identifier, owners in coverage.items():
        if len(owners) > 1:
            problems.append(
                f"{identifier} is on the Covers lines of {', '.join(owners[:-1])} and {owners[-1]}"
            )
    return coverage, problems


def stale_pattern(ids: list[str]) -> re.Pattern[str]:
    """Uppercase hyphenated tokens shaped like this document's identifiers: same prefix, same segment count."""
    shapes = sorted(
        {(identifier.split("-")[0], identifier.count("-")) for identifier in ids}
    )
    alternatives = "|".join(
        re.escape(prefix) + "(?:-[A-Z0-9]+)" * (hyphens - 1) + "-[0-9]+"
        for prefix, hyphens in shapes
    )
    return re.compile(r"(?<![A-Za-z0-9-])(?:" + alternatives + r")(?![A-Za-z0-9-])")


def listed_files(root: Path) -> list[Path] | None:
    """Files git lists under root — tracked, plus untracked but not ignored — or None outside git."""
    try:
        listed = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "ls-files",
                "--cached",
                "--others",
                "--exclude-standard",
                "-z",
            ],
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return [
        root / name
        for name in listed.stdout.decode("utf-8", "surrogateescape").split("\0")
        if name
    ]


def integration_files(roots: list[Path]) -> tuple[list[Path], list[str]]:
    existing = [root for root in roots if root.is_dir()]
    warnings = [
        f"warning: integration test root not found, skipped: {root}"
        for root in roots
        if not root.is_dir()
    ]
    if not existing:
        raise UsageError(
            "none of the integration test roots exists: " + ", ".join(map(str, roots))
        )
    files: list[Path] = []
    for root in existing:
        listed = listed_files(root)
        candidates = sorted(listed) if listed is not None else sorted(root.rglob("*"))
        files.extend(
            path
            for path in candidates
            if path.is_file() and path.suffix.lower() != ".md"
        )
    return files, warnings


def check_tests(
    ids: list[str], selected: list[str], roots: list[Path], check_stale: bool
) -> tuple[dict[str, list[str]], list[str], list[str]]:
    patterns = {identifier: reference_pattern(identifier) for identifier in selected}
    coverage: dict[str, list[str]] = {identifier: [] for identifier in selected}
    stale = stale_pattern(ids)
    known = set(ids)
    problems: list[str] = []
    files, warnings = integration_files(roots)
    for path in files:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(lines, start=1):
            for identifier, pattern in patterns.items():
                if pattern.search(line):
                    coverage[identifier].append(f"{path}:{number}")
            if check_stale:
                problems.extend(
                    f"{path}:{number}: stale reference {token}"
                    for token in stale.findall(line)
                    if token not in known
                )
    return coverage, problems, warnings


def split_values(values: list[str] | None) -> list[str]:
    """Accept space- or comma-separated values, as copied from an HLD or Covers: line."""
    return [
        item
        for value in values or []
        for part in value.split(",")
        for item in part.split()
        if item
    ]


def report(
    coverage: dict[str, list[str]], problems: list[str], warnings: list[str]
) -> int:
    width = max((len(identifier) for identifier in coverage), default=0)
    for identifier, places in coverage.items():
        print(
            f"{identifier.ljust(width)}    {', '.join(places) if places else '(none)'}"
        )
    for warning in warnings:
        print(warning, file=sys.stderr)
    for problem in problems:
        print(problem)
    covered = sum(1 for places in coverage.values() if places)
    failed = bool(problems) or covered < len(coverage)
    print(f"Result: {covered}/{len(coverage)} covered — {'FAIL' if failed else 'PASS'}")
    return 1 if failed else 0


_FLUTTER_VARIANT_SUFFIX = re.compile(r"\s*\(variant:\s*[^)]*\)\s*$")
_RUST_PARAM_SUFFIX = re.compile(r"(?:::case_\d+(?:_[^:]*)?|::_\d+(?:_[^:]*)?)$")


def _normalize_case_name(name: str) -> str:
    """Strip parametrization suffixes (pytest/JUnit/Dart `[...]`, Flutter `(variant: ...)`, Rust `::case_N`/`::_N`)."""
    normalized = name.strip()
    while normalized:
        updated = _FLUTTER_VARIANT_SUFFIX.sub("", normalized).rstrip()
        if updated and updated != normalized:
            normalized = updated
            continue
        updated = _RUST_PARAM_SUFFIX.sub("", normalized).rstrip()
        if updated and updated != normalized:
            normalized = updated
            continue
        if normalized.endswith("]"):
            depth = 0
            open_idx = -1
            for idx in range(len(normalized) - 1, -1, -1):
                ch = normalized[idx]
                if ch == "]":
                    depth += 1
                elif ch == "[":
                    depth -= 1
                    if depth == 0:
                        open_idx = idx
                        break
            if open_idx > 0:
                inner = normalized[open_idx + 1 : -1].strip()
                prefix = normalized[:open_idx].rstrip()
                # Preserve a whitespace-separated trailing scenario ID tag (e.g. Dart "handles x [DEMO-HP-01]").
                if prefix and not (
                    normalized[open_idx - 1].isspace() and ID_SHAPE.fullmatch(inner)
                ):
                    normalized = prefix
                    continue
        break
    return normalized


def report_results(
    ids: list[str],
    selected: list[str],
    roots: list[Path],
    results: list[str],
    check_stale: bool,
    unknown: list[str],
    *,
    scenario_metadata: dict[str, str] | None = None,
) -> int:
    """Coverage proven by test results: each selected identifier needs a unique passed case."""
    cases = load_reports(results, Path.cwd())
    _, problems, warnings = check_tests(ids, [], roots, check_stale)
    if check_stale:
        stale, known = stale_pattern(ids), set(ids)
        problems.extend(
            f"{case.name}: stale reference {token}"
            for case in cases
            for token in stale.findall(f"{case.name} {case.classname}")
            if token not in known
        )
    for identifier in selected:
        own = [case for case in cases if belongs(case, identifier)]
        distinct_cases = list(
            dict.fromkeys((c.classname, _normalize_case_name(c.name)) for c in own)
        )
        if len(distinct_cases) > 1:
            labels = ", ".join(
                f"{cls}::{name}" if cls else name for cls, name in distinct_cases
            )
            problems.append(
                f"{identifier}: duplicate scenario ID tagged on {len(distinct_cases)} distinct test cases ({labels})"
            )
        if is_tier_c_scenario(identifier, scenario_metadata):
            invalid = [
                c
                for c in own
                if c.status == "passed"
                and not is_valid_integration_provenance(c, identifier)
            ]
            if invalid:
                bad_cls = ", ".join(
                    dict.fromkeys(c.classname or "(empty)" for c in invalid)
                )
                problems.append(
                    f"{identifier}: Tier C scenario hit lacks integration provenance ({bad_cls})"
                )
    judged = verdicts(selected, cases, scenario_metadata=scenario_metadata)
    width = max((len(identifier) for identifier in judged), default=0)
    for identifier, (passed, detail) in judged.items():
        print(f"{identifier.ljust(width)}    {'PASS' if passed else 'FAIL'} {detail}")
    for warning in warnings:
        print(warning, file=sys.stderr)
    problems = unknown + problems
    for problem in problems:
        print(problem)
    covered = sum(1 for passed, _ in judged.values() if passed)
    failed = bool(problems) or covered < len(judged)
    print(f"Result: {covered}/{len(judged)} covered — {'FAIL' if failed else 'PASS'}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    modes = parser.add_subparsers(dest="mode", required=True)
    plan = modes.add_parser(
        "plan", help="every scenario is assigned to exactly one task"
    )
    plan.add_argument("--scenarios", required=True, type=Path)
    plan.add_argument("--tasks", required=True, nargs="+", type=Path)
    plan.add_argument(
        "--strict-bilingual",
        action="store_true",
        help="deprecated no-op (ignored)",
    )
    tests = modes.add_parser(
        "tests", help="every scenario has at least one integration test"
    )
    tests.add_argument("--scenarios", required=True, type=Path)
    tests.add_argument("--roots", required=True, nargs="+")
    tests.add_argument("--ids", nargs="+")
    tests.add_argument("--results", nargs="+")
    tests.add_argument(
        "--strict-bilingual",
        action="store_true",
        help="deprecated no-op (ignored)",
    )
    args = parser.parse_args(argv)
    if args.strict_bilingual:
        print("warning: --strict-bilingual is deprecated and ignored", file=sys.stderr)
    scenarios_path = args.scenarios
    if scenarios_path.name.endswith(".vi.md") or (
        not scenarios_path.is_file()
        and scenarios_path.name in ("bdd_scenarios.md", "bdd_scenarios.en.md")
    ):
        resolved_scenarios = resolve_epic_doc(scenarios_path.parent, "bdd_scenarios")
        if resolved_scenarios is not None:
            scenarios_path = resolved_scenarios
    try:
        ids, problems = load_scenarios(scenarios_path)
        if problems:
            print("\n".join(problems))
            print("Result: scenario document invalid — FAIL")
            return 1
        if args.mode == "plan":
            coverage, problems = check_plan(ids, args.tasks)
            rc = report(coverage, problems, [])
        else:
            roots = [Path(value) for value in split_values(args.roots)]
            selected = split_values(args.ids) or ids
            unknown = [
                f"--ids names unknown identifier {identifier}"
                for identifier in selected
                if identifier not in ids
            ]
            known_selected = [
                identifier for identifier in selected if identifier in ids
            ]
            if args.results:
                tiers = scenario_tiers(scenarios_path)
                rc = report_results(
                    ids,
                    known_selected,
                    roots,
                    split_values(args.results),
                    not args.ids,
                    unknown,
                    scenario_metadata=tiers,
                )
            else:
                coverage, problems, warnings = check_tests(
                    ids, known_selected, roots, not args.ids
                )
                rc = report(coverage, unknown + problems, warnings)
        with contextlib.suppress(Exception):
            scen_path = Path(args.scenarios).resolve()
            if scen_path.parent.parent.name == "epic":
                epic_slug = scen_path.parent.name
                repo_root = scen_path.parent.parent.parent.parent
                if (repo_root / ".devtool" / "state").is_dir():
                    kit_scripts = Path(__file__).resolve().parents[4] / "scripts"
                    if str(kit_scripts) not in sys.path:
                        sys.path.insert(0, str(kit_scripts))
                    import _state_envelope

                    verdict = "PASS" if rc == 0 else "FAIL"
                    _state_envelope.update_epic_heartbeat(
                        repo_root,
                        epic_slug,
                        sub_step=f"bdd_{args.mode}",
                        sub_step_detail=f"BDD Traceability ({args.mode}): {verdict}",
                        last_event=f"check_bdd_traceability {args.mode} -> {verdict}",
                    )
        return rc
    except (UsageError, ReportError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
