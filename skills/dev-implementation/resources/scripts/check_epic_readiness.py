#!/usr/bin/env python3
"""Check epic readiness before implementation or review.

Usage:
    check_epic_readiness.py <epic_dir> [--baseline] [--row-timeout 600] [--strict-bilingual]
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Sibling modules
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _epic_docs import iter_task_files, resolve_design_specs, resolve_epic_doc
import _stack_lifecycle_registry as registry
import check_bdd_traceability as cb
import check_task_contract as ctc
import design_risks
import resolve_task_quality_plan as rtqp
import run_task_checks as rtc
import sync_task_status as sts
import task_contract as tc
from slug_utils import sanitize_slug
from task_contract import (
    extract_candidate_api_routes,
    find_cross_wave_interface_test_warnings,
    find_malformed_integration_results_lines,
    is_line_anchor_token,
)

try:
    from replay_task_text import replay_epic_in_worktree, verify_task_edit_anchors
except ImportError:
    replay_epic_in_worktree = None  # type: ignore[assignment]
    verify_task_edit_anchors = None  # type: ignore[assignment]

LINTER_PATH = (
    SCRIPTS_DIR.parents[2]
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)


# Design-check warnings that describe the host and not the design. Readiness does not relay
# them, so its result is the same on every machine. Keep this list short.
HOST_ONLY_DESIGN_WARNING_SUFFIXES = ("not found on PATH",)


@dataclass(frozen=True)
class Finding:
    check: str  # "R1" ... "R8", "R5b", "R7b"
    severity: str  # "FAIL", "WARN", "SKIP", or "NOTE"
    message: str


@dataclass(frozen=True)
class Context:
    root: Path
    epic_dir: str
    epic_slug: str
    hld_text: str
    tasks: dict[Path, str]
    results: list[str]
    roots: list[str]
    baseline: bool = False
    row_timeout: int = 600
    replay: bool = False
    replay_worktree: Path | None = None
    strict_bilingual: bool = False
    post_design: bool = False
    reanchoring: bool = False


def load_context(
    root: Path,
    epic_dir: str,
    *,
    baseline: bool = False,
    row_timeout: int = 600,
    replay: bool = False,
    replay_worktree: Path | None = None,
    strict_bilingual: bool = False,
    reanchoring: bool = False,
) -> Context:
    epic_path = root / ".devtool" / "epic" / epic_dir
    hld_path = resolve_epic_doc(epic_path, epic_dir)
    if hld_path is None:
        raise FileNotFoundError(f"HLD not found in {epic_path}")
    hld_text = hld_path.read_text(encoding="utf-8")

    task_paths = iter_task_files(epic_path)
    tasks: dict[Path, str] = {p: p.read_text(encoding="utf-8") for p in task_paths}

    epic_slug = epic_dir
    for text in tasks.values():
        m = re.search(r'^epic:\s*"?([^"\n]+)"?', text, re.MULTILINE)
        if m:
            epic_slug = m.group(1).strip()
            break

    results = tc.parse_integration_results(hld_text)
    roots = tc.parse_integration_test_roots(hld_text)

    return Context(
        root=root,
        epic_dir=epic_dir,
        epic_slug=epic_slug,
        hld_text=hld_text,
        tasks=tasks,
        results=results,
        roots=roots,
        baseline=baseline,
        row_timeout=row_timeout,
        replay=replay,
        replay_worktree=replay_worktree,
        strict_bilingual=strict_bilingual,
        reanchoring=reanchoring,
    )


def get_last_non_empty_line(*outputs: str) -> str:
    combined = "\n".join(outputs)
    lines = [ln.strip() for ln in combined.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def get_document_failure(*outputs: str) -> str:
    """The check_document.py summary line, led by its first FAIL finding when it printed one."""
    summary = get_last_non_empty_line(*outputs)
    findings = (ln.strip() for out in outputs for ln in out.splitlines())
    first = next((ln for ln in findings if ln.startswith("FAIL ")), "")
    return f"{first} ({summary})" if first else summary


def get_design_problems(stdout: str) -> list[str]:
    """The problem lines of the design check: those above its closing lines."""
    problems: list[str] = []
    for line in stdout.splitlines():
        if line.startswith(("Implicit protected paths:", "Result:")):
            return problems
        if line.strip():
            problems.append(line.strip())
    return []


def get_command_from_root(cmd: Sequence[str], root: Path) -> list[str]:
    """`cmd` as a reader repeats it in `root`: `python3`, paths inside it relative."""
    prefix = f"{root}{os.sep}"
    return ["python3", *(arg.removeprefix(prefix) for arg in cmd[1:])]


def sub_check_failure(
    stdout: str, stderr: str, problems: Sequence[str], command: Sequence[str]
) -> str:
    """The text of a failed sub-check: the first problem, their number, the command."""
    if problems:
        noun = "problem" if len(problems) == 1 else "problems"
        text = f"{len(problems)} {noun}; first: {problems[0]}"
    else:
        text = (
            get_last_non_empty_line(stdout)
            or get_last_non_empty_line(stderr)
            or "no output"
        )
    return f"{text}; all: {shlex.join(command)}"


def get_cards_without_epic_file_note(ctx: Context) -> str:
    """The tail of the task mirror count message: the cards that readiness counted too much."""
    slug = sanitize_slug(ctx.epic_slug)
    cards = sts.cards_without_epic_file(
        ctx.root, ctx.epic_dir, {slug} if slug else set()
    )
    if not cards:
        return ""
    names = [card.name for card in cards]
    shown = ", ".join(names[:3])
    if len(names) > 3:
        shown += f" and {len(names) - 3} more"
    return (
        f"; without an epic file: {shown} (give each card another epic label, "
        "move it into the epic, or delete it when it is the copy of a renamed task)"
    )


def check_preflight(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    task_paths_str = [str(p) for p in ctx.tasks]
    epic_path = ctx.root / ".devtool" / "epic" / ctx.epic_dir

    # 1. compute_execution_order.py <epic_slug>
    cmd1 = [
        sys.executable,
        str(SCRIPTS_DIR / "compute_execution_order.py"),
        ctx.epic_slug,
    ]
    res1 = subprocess.run(
        cmd1,
        check=False,
        cwd=ctx.root,
        capture_output=True,
        text=True,
        env=rtc.kit_env(),
    )
    if res1.returncode != 0:
        command = get_command_from_root(cmd1, ctx.root)
        detail = sub_check_failure(res1.stdout, res1.stderr, [], command)
        findings.append(Finding("R1", "FAIL", f"compute_execution_order.py: {detail}"))
    else:
        m_match = re.search(r"(\d+)\s+matched", res1.stdout)
        if m_match:
            m = int(m_match.group(1))
            if m != len(ctx.tasks):
                message = f"task mirror count: {m} matched, {len(ctx.tasks)} in the epic directory"
                message += get_cards_without_epic_file_note(ctx)
                findings.append(Finding("R1", "FAIL", message))

    # 2. check_bdd_traceability.py plan (in-process so read-only checks never mutate epic heartbeat)
    bdd_path = resolve_epic_doc(epic_path, "bdd_scenarios") or (
        epic_path / "bdd_scenarios.md"
    )
    bdd_buf = io.StringIO()
    bdd_problems: list[str] = []
    bdd_rc = 0
    try:
        with contextlib.redirect_stdout(bdd_buf):
            scen_ids, scen_problems = cb.load_scenarios(bdd_path)
            if scen_problems:
                bdd_problems, bdd_rc = scen_problems, 1
            else:
                coverage, plan_problems = cb.check_plan(
                    scen_ids, list(ctx.tasks.keys())
                )
                bdd_rc = cb.report(coverage, plan_problems, [])
                uncovered = [
                    f"{sc_id}: no task covers it"
                    for sc_id, owners in coverage.items()
                    if not owners
                ]
                bdd_problems = uncovered + plan_problems
    except (cb.UsageError, cb.ReportError) as err:
        bdd_buf.write(f"error: {err}\n")
        bdd_rc = 2
    if bdd_rc != 0:
        cmd2 = [
            sys.executable,
            str(SCRIPTS_DIR / "check_bdd_traceability.py"),
            "plan",
            "--scenarios",
            str(bdd_path),
            "--tasks",
            *task_paths_str,
        ]
        command = get_command_from_root(cmd2, ctx.root)
        detail = sub_check_failure(bdd_buf.getvalue(), "", bdd_problems, command)
        findings.append(
            Finding("R1", "FAIL", f"check_bdd_traceability.py plan: {detail}")
        )

    # 3. check_task_contract.py --design
    hld_path = resolve_epic_doc(epic_path, ctx.epic_dir) or (
        epic_path / f"{ctx.epic_dir}.md"
    )
    cmd3 = [
        sys.executable,
        str(SCRIPTS_DIR / "check_task_contract.py"),
        "--design",
    ]
    if ctx.post_design:
        cmd3.append("--allow-existing-done-new")
    cmd3.extend(
        [
            "--hld",
            str(hld_path),
            "--tasks",
            *task_paths_str,
        ]
    )
    res3 = subprocess.run(
        cmd3,
        check=False,
        cwd=ctx.root,
        capture_output=True,
        text=True,
        env=rtc.kit_env(),
    )
    if res3.returncode != 0:
        problems = get_design_problems(res3.stdout)
        command = get_command_from_root(cmd3, ctx.root)
        detail = sub_check_failure(res3.stdout, res3.stderr, problems, command)
        findings.append(
            Finding("R1", "FAIL", f"check_task_contract.py --design: {detail}")
        )
    # Relay every warning of the design check unless it is listed as host-only: a filter that
    # names the warnings to keep would drop each warning the checker gains later (obs 2508).
    for raw_line in res3.stderr.splitlines():
        line = raw_line.strip()
        if line.startswith("warning: ") and not line.endswith(
            HOST_ONLY_DESIGN_WARNING_SUFFIXES
        ):
            findings.append(
                Finding("R1", "WARN", f"check_task_contract.py --design: {line}")
            )

    # 4. check_document.py (English SSOT documents only; never *.vi.md)
    doc_candidates: list[Path] = []
    for candidate in (
        resolve_epic_doc(epic_path, ctx.epic_dir),
        resolve_epic_doc(epic_path, "bdd_scenarios"),
        *resolve_design_specs(epic_path),
    ):
        if candidate is not None and candidate not in doc_candidates:
            doc_candidates.append(candidate)
    doc_files = sorted(doc_candidates)
    doc_flags = ["--require-toc", "--check-tracked-links"]
    if doc_files:
        cmd_doc1 = [
            sys.executable,
            str(LINTER_PATH),
            *doc_flags,
            *[str(f) for f in doc_files],
        ]
        res_doc1 = subprocess.run(
            cmd_doc1,
            check=False,
            cwd=ctx.root,
            capture_output=True,
            text=True,
            env=rtc.kit_env(),
        )
        if res_doc1.returncode != 0:
            last_line = get_document_failure(res_doc1.stdout, res_doc1.stderr)
            findings.append(Finding("R1", "FAIL", f"check_document.py: {last_line}"))

    handoff_file = epic_path / "handoff.md"
    if handoff_file.is_file():
        cmd_handoff = [
            sys.executable,
            str(LINTER_PATH),
            "--require-toc",
            "--check-tracked-links",
            str(handoff_file),
        ]
        res_handoff = subprocess.run(
            cmd_handoff,
            check=False,
            cwd=ctx.root,
            capture_output=True,
            text=True,
            env=rtc.kit_env(),
        )
        if res_handoff.returncode != 0:
            last_line = get_document_failure(res_handoff.stdout, res_handoff.stderr)
            findings.append(Finding("R1", "FAIL", f"check_document.py: {last_line}"))

    if task_paths_str:
        cmd_tasks = [
            sys.executable,
            str(LINTER_PATH),
            "--check-tracked-links",
            *task_paths_str,
        ]
        res_tasks = subprocess.run(
            cmd_tasks,
            check=False,
            cwd=ctx.root,
            capture_output=True,
            text=True,
            env=rtc.kit_env(),
        )
        if res_tasks.returncode != 0:
            last_line = get_document_failure(res_tasks.stdout, res_tasks.stderr)
            findings.append(Finding("R1", "FAIL", f"check_document.py: {last_line}"))

    # 5. Unconditional R1 contract_map.json & pr_impact lockstep readiness gates
    findings.extend(_check_contract_map_coverage(ctx))
    findings.extend(_check_pr_impact_lockstep(ctx))

    return findings


_CONTRACT_MAP_EXEMPT_RE = re.compile(
    r"(?:contract[-_ ]?map(?:\.json)?|contract[-_ ]?sync(?:\.json)?)"
    r".{0,80}\b(?:exempt(?:ion|ed)?|waiv(?:ed|er))\b"
    r"|\b(?:exempt(?:ion|ed)?|waiv(?:ed|er))\b"
    r".{0,80}(?:contract[-_ ]?map(?:\.json)?|contract[-_ ]?sync(?:\.json)?)",
    re.IGNORECASE,
)
_NO_EXEMPT_RE = re.compile(
    r"\bno\s+(?:contract[-_ ]?map\s+)?(?:exempt(?:ion)?|waiv(?:er)?)\b",
    re.IGNORECASE,
)


def _collect_epic_allowed_files(ctx: Context) -> list[str]:
    """Collect deduplicated, sorted planned Allowed files across all tasks in `ctx`."""
    planned: set[str] = set()
    for task_text in ctx.tasks.values():
        for entry in tc.parse_allowed_files(task_text):
            norm = entry.pattern.strip().replace("\\", "/").removeprefix("./")
            if norm:
                planned.add(norm)
    return sorted(planned)


_ALL_DOMAINS_EXEMPT_RE = re.compile(r"\ball\s+domains\b", re.IGNORECASE)
_CONTRACT_MAP_TRIGGER_TOKEN_RE = re.compile(
    r"\b(?:contract[-_ ]?map(?:\.json)?|contract[-_ ]?sync(?:\.json)?)\b",
    re.IGNORECASE,
)


def _hld_declares_contract_map_exemption(hld_text: str, domain: str) -> bool:
    """Return True when the HLD explicitly declares a contract_map exemption or waiver for `domain`."""
    domain_clean = domain.strip()
    domain_re = (
        re.compile(
            rf"(?<![A-Za-z0-9_-]){re.escape(domain_clean)}(?![A-Za-z0-9_-])",
            re.IGNORECASE,
        )
        if domain_clean
        else None
    )
    for _lineno, line in tc.iter_unfenced_lines(hld_text):
        stripped = line.strip()
        if not stripped or _NO_EXEMPT_RE.search(stripped):
            continue
        match = _CONTRACT_MAP_EXEMPT_RE.search(stripped)
        if match is None:
            continue
        colon_match = re.match(r"^[\s*_`]*:(.*)$", stripped[match.end() :])
        if colon_match is not None:
            after_colon = colon_match.group(1).strip()
        else:
            after_colon = _CONTRACT_MAP_TRIGGER_TOKEN_RE.sub(
                " ", stripped[match.start() :]
            ).strip()
        if after_colon.lower().rstrip(".") in ("", "none", "n/a", "-"):
            continue
        if _ALL_DOMAINS_EXEMPT_RE.search(after_colon) or (
            domain_re is not None and domain_re.search(after_colon)
        ):
            return True
    return False


def _check_contract_map_coverage(ctx: Context) -> list[Finding]:
    """Unconditional R1 gate: require ack carrier or HLD exemption when Allowed files hit contract_map.json."""
    cm_path = ctx.root / ".agents" / "contract_map.json"
    if not cm_path.is_file():
        return []
    planned_files = _collect_epic_allowed_files(ctx)
    if not planned_files:
        return []
    try:
        hits = rtqp._resolve_contract_map_hits(ctx.root, planned_files)
    except rtqp.QualityPlanError as err:
        return [Finding("R1", "FAIL", f"contract_map.json: {err}")]

    findings: list[Finding] = []
    for hit in hits:
        carrier_owned = hit.ack_owned or any(
            rtqp._path_matches_pattern(fp, carrier)
            for fp in planned_files
            for carrier in (".agents/contract_sync.json", ".agents/contract_map.json")
        )
        if carrier_owned or _hld_declares_contract_map_exemption(
            ctx.hld_text, hit.domain
        ):
            continue
        findings.append(
            Finding(
                "R1",
                "FAIL",
                f"contract_map.json domain '{hit.domain}' matched by "
                f"{', '.join(hit.matched_files)} requires '{hit.ack_carrier}' or "
                "'.agents/contract_map.json' in task Allowed files "
                "(or an explicit contract_map exemption in HLD)",
            )
        )
    return findings


def _extract_non_goals_text(hld_text: str) -> str:
    """Return the HLD Non-Goals section text (level 2 or level 3 heading)."""
    sec = tc.section(hld_text, "Non-Goals")
    if sec:
        return sec
    m = re.search(
        r"^###\s+Non-Goals\s*\n(.*?)(?=^#{2,3}\s+|\Z)",
        hld_text,
        re.MULTILINE | re.DOTALL,
    )
    return m.group(1) if m else ""


def _check_pr_impact_lockstep(ctx: Context) -> list[Finding]:
    """Unconditional R1 gate: reject pr_impact lockstep triggers lacking planned counterpart files."""
    planned_files = _collect_epic_allowed_files(ctx)
    if not planned_files:
        return []

    findings: list[Finding] = []
    quality_dir = ctx.root / ".agents" / "quality"
    raw_manifests: dict[str, dict[str, Any]] = {}
    if quality_dir.is_dir():
        for mpath in sorted(quality_dir.glob("*-quality.json")):
            data, err = registry._read_json_dict(mpath)
            if err is not None or data is None:
                findings.append(
                    Finding(
                        "R1",
                        "FAIL",
                        f"pr_impact: malformed {mpath.name}: {err}",
                    )
                )
                continue
            sid = mpath.name.removesuffix("-quality.json")
            raw_manifests[sid] = data

    try:
        hits = rtqp._resolve_pr_impact_hits(ctx.root, planned_files, raw_manifests)
    except rtqp.QualityPlanError as err:
        findings.append(Finding("R1", "FAIL", f"pr_impact: {err}"))
        return findings

    non_goals = _extract_non_goals_text(ctx.hld_text)
    for hit in hits:
        in_non_goals = False
        if non_goals:
            for cp in hit.missing_counterparts:
                literal_prefix = re.split(r"[*?\[\]]", cp, maxsplit=1)[0].rstrip("/")
                if cp in non_goals or (literal_prefix and literal_prefix in non_goals):
                    in_non_goals = True
                    break
        ng_note = " (counterpart listed in HLD Non-Goals)" if in_non_goals else ""
        findings.append(
            Finding(
                "R1",
                "FAIL",
                f"pr_impact lockstep rule '{hit.rule_id}' ({hit.source}) triggered by "
                f"{', '.join(hit.matched_files)} has no planned Allowed file matching "
                f"counterpart(s) {', '.join(hit.missing_counterparts)}{ng_note}",
            )
        )
    return findings


def check_task_mirrors(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    features_dir = ctx.root / ".devtool" / "features"
    done_dir = features_dir / "done"

    for task_path, epic_text in ctx.tasks.items():
        name = task_path.name
        mirror_path = features_dir / name
        if not mirror_path.is_file():
            mirror_path = done_dir / name
        if not mirror_path.is_file():
            findings.append(
                Finding("R2", "FAIL", f"{name}: no mirror in .devtool/features/")
            )
            continue

        mirror_text = mirror_path.read_text(encoding="utf-8")
        prefix = (
            f"](../../epic/{ctx.epic_dir}/"
            if mirror_path.parent == done_dir
            else f"](../epic/{ctx.epic_dir}/"
        )
        norm_mirror = mirror_text.replace(prefix, "](")

        if norm_mirror != epic_text:
            epic_lines = epic_text.splitlines()
            mirror_lines = norm_mirror.splitlines()
            max_len = max(len(epic_lines), len(mirror_lines))
            diff_line_idx = -1
            epic_line_content = ""
            mirror_line_content = ""
            for i in range(max_len):
                el = epic_lines[i] if i < len(epic_lines) else ""
                ml = mirror_lines[i] if i < len(mirror_lines) else ""
                if el != ml:
                    diff_line_idx = i + 1
                    epic_line_content = el
                    mirror_line_content = ml
                    break
            diff_msg = (
                f"{name}: line {diff_line_idx}: {epic_line_content}"
                if not mirror_line_content
                else (
                    f"{name}: line {diff_line_idx}: {epic_line_content} != {mirror_line_content}"
                    if epic_line_content
                    else f"{name}: line {diff_line_idx}: {mirror_line_content}"
                )
            )
            findings.append(Finding("R2", "FAIL", diff_msg))

    return findings


def extract_scenario_blocks(text: str) -> dict[str, list[str]]:
    blocks: dict[str, list[str]] = {}
    in_gherkin = False
    fence_marker: str | None = None
    current_id: str | None = None
    current_lines: list[str] = []

    for line in text.splitlines():
        fence_match = cb.FENCE.match(line)
        if fence_match and fence_marker is None:
            fence_marker = fence_match.group(1)
            in_gherkin = fence_match.group(2).lower() == "gherkin"
            if not in_gherkin and current_id is not None:
                blocks[current_id] = current_lines
                current_id = None
                current_lines = []
            continue
        if (
            fence_match
            and fence_marker
            and fence_match.group(1)[0] == fence_marker[0]
            and len(fence_match.group(1)) >= len(fence_marker)
            and not fence_match.group(2)
        ):
            fence_marker = None
            in_gherkin = False
            if current_id is not None:
                blocks[current_id] = current_lines
                current_id = None
                current_lines = []
            continue

        if not in_gherkin:
            continue

        sc_match = cb.SCENARIO_LINE.match(line)
        if sc_match:
            if current_id is not None:
                blocks[current_id] = current_lines
                current_lines = []
            rest = sc_match.group(1).strip()
            id_match = cb.ID_SHAPE.search(rest)
            if id_match:
                current_id = id_match.group(0)
                current_lines = [line.rstrip()]
            else:
                current_id = None
        elif current_id is not None:
            if not line.strip():
                blocks[current_id] = current_lines
                current_id = None
                current_lines = []
            else:
                current_lines.append(line.rstrip())

    if current_id is not None:
        blocks[current_id] = current_lines

    return blocks


def check_bdd_scenarios(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    epic_path = ctx.root / ".devtool" / "epic" / ctx.epic_dir
    bdd_path = resolve_epic_doc(epic_path, "bdd_scenarios")
    if bdd_path is None or not bdd_path.is_file():
        return findings

    canonical_blocks = extract_scenario_blocks(bdd_path.read_text(encoding="utf-8"))

    for task_path, task_text in ctx.tasks.items():
        task_blocks = extract_scenario_blocks(task_text)
        for sc_id, t_lines in task_blocks.items():
            if sc_id in canonical_blocks and t_lines != canonical_blocks[sc_id]:
                findings.append(
                    Finding(
                        "R3",
                        "FAIL",
                        f"{task_path.name}: {sc_id} differs from {bdd_path.name}",
                    )
                )

    return findings


def check_tier_tags(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    bdd_path = resolve_epic_doc(
        ctx.root / ".devtool" / "epic" / ctx.epic_dir, "bdd_scenarios"
    )
    if bdd_path is None or not bdd_path.is_file():
        return findings

    in_gherkin = False
    fence_marker: str | None = None
    for line in bdd_path.read_text(encoding="utf-8").splitlines():
        fence_match = cb.FENCE.match(line)
        if fence_match and fence_marker is None:
            fence_marker = fence_match.group(1)
            in_gherkin = fence_match.group(2).lower() == "gherkin"
            continue
        if (
            fence_match
            and fence_marker
            and fence_match.group(1)[0] == fence_marker[0]
            and len(fence_match.group(1)) >= len(fence_marker)
            and not fence_match.group(2)
        ):
            fence_marker = None
            in_gherkin = False
            continue

        if not in_gherkin:
            continue

        sc_match = cb.SCENARIO_LINE.match(line)
        if not sc_match:
            continue

        rest = sc_match.group(1).strip()
        tags = re.findall(r"\[([^\]]+)\]", rest)
        if not tags:
            continue
        sc_id = tags[0].strip()
        tier_tag = tags[1].strip() if len(tags) > 1 else "none"

        if tier_tag not in ("Tier A - Unit", "Tier C - Integration"):
            findings.append(Finding("R4", "FAIL", f'{sc_id}: tier tag "{tier_tag}"'))

    return findings


ROUTE_TEMPLATE_TOKEN_RE = re.compile(
    r"\{[a-zA-Z0-9_]+\}|<[a-zA-Z0-9_]+>|:[a-zA-Z0-9_]+"
)
ROUTE_IN_CONTENT_RE = re.compile(r"(?:https?://[^\s\"'`]+)?/api/[\w\-/{}.:<>=]+")


def route_matches_codebase(route: str, tracked_contents: list[str]) -> bool:
    """Return True if route appears literally in any tracked file or matches a route template."""
    clean_route = route.rstrip("/")
    for content in tracked_contents:
        if clean_route in content:
            return True

    api_idx = clean_route.find("/api/")
    route_path = clean_route[api_idx:] if api_idx != -1 else clean_route
    for content in tracked_contents:
        if route_path in content:
            return True

    for content in tracked_contents:
        for m in ROUTE_IN_CONTENT_RE.finditer(content):
            candidate = m.group(0).rstrip("/")
            cand_api_idx = candidate.find("/api/")
            candidate_path = (
                candidate[cand_api_idx:] if cand_api_idx != -1 else candidate
            )

            for cand in (candidate, candidate_path):
                if ROUTE_TEMPLATE_TOKEN_RE.search(candidate_path):
                    parts: list[str] = []
                    last = 0
                    for pm in ROUTE_TEMPLATE_TOKEN_RE.finditer(cand):
                        parts.append(re.escape(cand[last : pm.start()]))
                        parts.append(r"[^/\s\"'`]+")
                        last = pm.end()
                    parts.append(re.escape(cand[last:]))
                    pattern_str = "".join(parts)
                    try:
                        pat = re.compile(f"^{pattern_str}$")
                        if pat.match(clean_route) or pat.match(route_path):
                            return True
                    except re.error:
                        pass
    return False


def _is_task_done(task_text: str) -> bool:
    if not task_text.startswith("---"):
        return False
    fm = task_text.split("\n---", 1)[0]
    return bool(re.search(r'^status:\s*["\']?done["\']?\s*$', fm, re.MULTILINE))


def check_grounding(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    ordered_by_stem = sorted(ctx.tasks.keys(), key=lambda p: p.stem)
    ancestors = ctc._blocked_ancestors(ctx.tasks, ordered_by_stem)
    ordered_tasks = sorted(
        ctx.tasks.items(), key=lambda item: ctc._task_order_key(item[0], item[1])
    )
    new_by_stem = {
        p.stem: {ap.pattern for ap in tc.parse_allowed_files(txt) if ap.new}
        for p, txt in ctx.tasks.items()
    }

    # --- R5: Static Anchor Verification ---
    prior_modified: set[str] = set()
    if verify_task_edit_anchors is None:
        findings.append(
            Finding(
                "R5",
                "FAIL",
                "replay_task_text.verify_task_edit_anchors could not be imported",
            )
        )
    else:
        for task_path, task_text in ordered_tasks:
            if _is_task_done(task_text):
                prior_modified.update(
                    ap.pattern for ap in tc.parse_allowed_files(task_text)
                )
                continue
            task_prior = set(prior_modified) | {
                pat
                for anc_stem in ancestors.get(task_path.stem, set())
                for pat in new_by_stem.get(anc_stem, set())
            }
            anchor_errors = verify_task_edit_anchors(
                ctx.root, task_path, task_text, task_prior
            )
            prior_modified.update(task_prior)
            prior_modified.update(new_by_stem.get(task_path.stem, set()))
            for err in anchor_errors:
                findings.append(Finding("R5", "FAIL", err))

    # --- R5: Symbol Grounding ---
    prereq_dirs, _ = tc.resolve_prerequisite_epic_dirs(
        ctx.root, ctx.hld_text, ctx.epic_dir
    )
    prereq_files, prereq_symbols = tc.collect_prerequisite_artifacts(
        ctx.root, prereq_dirs
    )
    target_header_re = re.compile(
        r"^\s*-\s*\*\*(?:Target Files & Symbols|Target files and symbols)\*\*:\s*(.*)$",
        re.IGNORECASE,
    )
    sub_bullet_re = re.compile(r"^\s*-\s+`([^`]+)`:\s*(.*)$")
    token_re = re.compile(r"`([^`]+)`")
    ident_re = re.compile(r"^[A-Za-z_][\w.]*(?:\(\))?$")

    for task_path, task_text in ctx.tasks.items():
        if _is_task_done(task_text):
            continue
        impact_body = tc.section(task_text, "Impact Analysis & Blast Radius")
        if not impact_body:
            for heading in (
                "Impact Analysis & Blast Radius",
                "Impact analysis & blast radius",
                "Impact Analysis and Blast Radius",
            ):
                impact_body = tc.section(task_text, heading)
                if impact_body:
                    break
        if not impact_body:
            continue

        allowed_files = tc.parse_allowed_files(task_text)
        new_patterns = {ap.pattern for ap in allowed_files if ap.new}
        ancestor_new_patterns = {
            pat
            for anc_stem in ancestors.get(task_path.stem, set())
            for pat in new_by_stem.get(anc_stem, set())
        }

        in_target_symbols = False
        target_lines: list[str] = []
        for line in impact_body.splitlines():
            if target_header_re.match(line):
                in_target_symbols = True
                continue
            if in_target_symbols:
                if re.match(r"^\s*-\s+\*\*", line) or (
                    line.startswith("- ") and not line.startswith("  - ")
                ):
                    break
                target_lines.append(line)

        for line in target_lines:
            sub_m = sub_bullet_re.match(line)
            if not sub_m:
                continue
            path_str = sub_m.group(1).strip()
            rest = sub_m.group(2)

            full_path = ctx.root / path_str
            is_file = full_path.is_file()
            in_new_patterns = path_str in new_patterns
            in_ancestor_new = any(
                tc.path_matches(p, path_str) or p == path_str
                for p in ancestor_new_patterns
            )
            in_prereq_files = any(tc.path_matches(p, path_str) for p in prereq_files)

            if in_new_patterns or (in_ancestor_new and not is_file):
                continue
            if not is_file and not in_prereq_files:
                continue

            file_text = ""
            if is_file:
                try:
                    file_text = full_path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue

            for span_m in token_re.finditer(rest):
                token_raw = span_m.group(1).strip()
                if is_line_anchor_token(token_raw):
                    continue
                if not ident_re.match(token_raw):
                    continue
                prefix = rest[: span_m.start()]
                if re.search(r"\bnew\s+$", prefix):
                    continue

                clean_name = token_raw.removesuffix("()")
                name = clean_name.split(".")[-1]
                if not is_file and in_prereq_files:
                    if name not in prereq_symbols.get(path_str, set()):
                        findings.append(
                            Finding(
                                "R5",
                                "FAIL",
                                f"{task_path.name}: {name} not in {path_str} (prerequisite symbol missing)",
                            )
                        )
                elif is_file:
                    if name not in file_text:
                        if name not in prereq_symbols.get(path_str, set()):
                            findings.append(
                                Finding(
                                    "R5",
                                    "FAIL",
                                    f"{task_path.name}: {name} not in {path_str}",
                                )
                            )

    # --- R5: Cross-Wave Ancestor (new) Test & Interface/Constructor Check (#2281) ---
    for warn_msg in find_cross_wave_interface_test_warnings(
        ordered_tasks,
        ancestors,
        tc.parse_allowed_files,
        tc.section,
        ctc._is_test_path,
        tc.path_matches,
    ):
        findings.append(Finding("R5", "WARN", warn_msg))

    # --- R5b: Route Grounding (WARN) ---
    routes_to_check: list[str] = []
    texts_to_scan = list(ctx.tasks.values()) + [ctx.hld_text]

    for text in texts_to_scan:
        for r in extract_candidate_api_routes(text):
            if r not in routes_to_check:
                routes_to_check.append(r)

    if routes_to_check:
        try:
            ls_proc = subprocess.run(
                ["git", "ls-files"],
                check=False,
                cwd=ctx.root,
                capture_output=True,
                text=True,
            )
            files_list = [
                ctx.root / p
                for p in ls_proc.stdout.splitlines()
                if not p.startswith((".devtool/", "docs/")) and not p.endswith(".md")
            ]
        except OSError:
            files_list = []

        tracked_contents: list[str] = []
        for f in files_list:
            if f.is_file():
                try:
                    tracked_contents.append(
                        f.read_text(encoding="utf-8", errors="ignore")
                    )
                except OSError:
                    pass

        for route in routes_to_check:
            if not route_matches_codebase(route, tracked_contents):
                findings.append(
                    Finding("R5b", "WARN", f"{route}: not found in tracked source")
                )

    return findings


SPEC_ID_RE = re.compile(r"\b(?:REQ|AC)-\d+\b")
SPEC_TABLE_UNMAPPED = {"", "—", "-"}
QUIET_SCRIPT_RE = re.compile(
    r"prints nothing|silent on success|no stdout on success", re.IGNORECASE
)
NEW_SYMBOL_RE = re.compile(r"\bnew\s+`([A-Za-z_][\w.]*)(?:\(\))?`")
MIN_SYMBOL_LENGTH = 5


def _unmapped_spec_requirements(hld_text: str) -> list[str]:
    """Requirement cells of `## Spec Requirements` rows whose scenario/task cell is empty."""
    body = tc.section(hld_text, "Spec Requirements")
    if body is None:
        return []
    table = [ln for ln in body.splitlines() if ln.lstrip().startswith("|")]
    if len(table) < 3:
        return []
    header = [cell.lower() for cell in tc.split_cells(table[0])]
    columns = [
        i
        for i, cell in enumerate(header)
        if i > 0 and ("scenario" in cell or "task" in cell)
    ] or [len(header) - 1]
    unmapped: list[str] = []
    for line in table[2:]:
        cells = tc.split_cells(line)
        name = cells[0].strip("`* ")
        if len(cells) < 2 or all(
            cells[min(column, len(cells) - 1)].strip("`* ") in SPEC_TABLE_UNMAPPED
            for column in columns
        ):
            unmapped.append(name)
    return unmapped


def _check_spec_clause_traceability(ctx: Context) -> list[Finding]:
    """R6: explicit spec IDs no task references (WARN) and HLD requirement rows naming no task (FAIL)."""
    findings: list[Finding] = []
    epic_path = ctx.root / ".devtool" / "epic" / ctx.epic_dir
    for spec in resolve_design_specs(epic_path):
        spec_ids = dict.fromkeys(SPEC_ID_RE.findall(spec.read_text(encoding="utf-8")))
        for spec_id in spec_ids:
            pattern = re.compile(rf"\b{re.escape(spec_id)}\b")
            if not any(pattern.search(text) for text in ctx.tasks.values()):
                findings.append(
                    Finding(
                        "R6", "WARN", f"{spec.name}: {spec_id} is referenced by no task"
                    )
                )
    for name in _unmapped_spec_requirements(ctx.hld_text):
        findings.append(
            Finding(
                "R6",
                "FAIL",
                f"HLD Spec Requirements row {name} names no scenario or task",
            )
        )
    return findings


def _new_paths_by_task(ctx: Context) -> dict[str, list[str]]:
    return {
        path.stem: [ap.pattern for ap in tc.parse_allowed_files(text) if ap.new]
        for path, text in ctx.tasks.items()
    }


def _new_symbols_by_task(ctx: Context) -> dict[str, set[str]]:
    """Symbols a task's Impact Analysis marks with the word `new` before a code span."""
    symbols: dict[str, set[str]] = {}
    for path, text in ctx.tasks.items():
        impact = tc.section(text, "Impact Analysis & Blast Radius") or ""
        symbols[path.stem] = {
            name
            for name in NEW_SYMBOL_RE.findall(impact)
            if len(name.split(".")[-1]) >= MIN_SYMBOL_LENGTH
        }
    return symbols


def _covered_scenario_text(ctx: Context, task_path: Path, task_text: str) -> str:
    """The gherkin of a task's embedded scenarios plus the canonical blocks of its Covers IDs."""
    blocks = extract_scenario_blocks(task_text)
    bdd_path = resolve_epic_doc(
        ctx.root / ".devtool" / "epic" / ctx.epic_dir, "bdd_scenarios"
    )
    if bdd_path is not None:
        canonical = extract_scenario_blocks(bdd_path.read_text(encoding="utf-8"))
        for sc_id in cb.covers_of(task_path):
            blocks.setdefault(sc_id, canonical.get(sc_id, []))
    return "\n".join(line for lines in blocks.values() for line in lines)


def _scenario_paths(text: str) -> list[str]:
    tokens = re.split(r"[\s\"'`,;()<>\[\]]+", text)
    paths = [tok.rstrip(".:") for tok in tokens if "/" in tok]
    return [p for p in paths if p and not p.endswith("/") and "://" not in p]


def _later_owner(path: str, own: list[str], later: dict[str, list[str]]) -> str | None:
    """The task in `later` that owns `path` as (new), unless the checked task owns it too."""
    if path.endswith("/") or any(tc.path_matches(pat, path) for pat in own):
        return None
    return next(
        (
            owner
            for owner, patterns in later.items()
            if any(tc.path_matches(pat, path) for pat in patterns)
        ),
        None,
    )


def _check_wave_order_inversion(ctx: Context) -> list[Finding]:
    """R6: a task's rows or covered scenarios use a (new) path of a task that is not its ancestor."""
    findings: list[Finding] = []
    ancestors = ctc._blocked_ancestors(
        ctx.tasks, sorted(ctx.tasks, key=lambda p: p.stem)
    )
    new_paths = _new_paths_by_task(ctx)
    new_symbols = _new_symbols_by_task(ctx)
    names = {p.stem: p.name for p in ctx.tasks}
    done = {p.stem for p, text in ctx.tasks.items() if _is_task_done(text)}

    for task_path, task_text in ctx.tasks.items():
        stem = task_path.stem
        if stem in done:
            continue
        reachable = ancestors.get(stem, set()) | {stem}
        later = {
            owner: patterns
            for owner, patterns in new_paths.items()
            if owner not in reachable and owner not in done
        }
        try:
            rows, _ = tc.parse_verification(task_text)
        except tc.ContractError:
            rows = []
        scenarios = _covered_scenario_text(ctx, task_path, task_text)
        references = [
            (f"{names[stem]}:{row.id}", path)
            for row in rows
            for path in ctc.command_paths(row.command)[0]
        ]
        references += [
            (f"{names[stem]}: covered scenario", path)
            for path in _scenario_paths(scenarios)
        ]
        for where, path in dict.fromkeys(references):
            owner = _later_owner(path, new_paths.get(stem, []), later)
            if owner is not None:
                findings.append(
                    Finding(
                        "R6",
                        "FAIL",
                        f"{where}: {path} is (new) in {names[owner]}, which is not an ancestor of {names[stem]} (wave-order inversion)",
                    )
                )

        for owner, symbols in new_symbols.items():
            if stem not in ancestors.get(owner, set()) or owner in done:
                continue
            for symbol in sorted(symbols - new_symbols.get(stem, set())):
                if re.search(rf"\b{re.escape(symbol.split('.')[-1])}\b", scenarios):
                    findings.append(
                        Finding(
                            "R6",
                            "WARN",
                            f"{names[stem]}: covered scenario references {symbol}, which is new in downstream task {names[owner]}",
                        )
                    )
    return findings


def _check_quiet_script_stdout(ctx: Context) -> list[Finding]:
    """R6: a row expects stdout from a (new) script whose producer task says it prints nothing."""
    findings: list[Finding] = []
    new_paths = _new_paths_by_task(ctx)
    quiet = {
        path.stem: scripts
        for path, text in ctx.tasks.items()
        if QUIET_SCRIPT_RE.search(text)
        and (scripts := [p for p in new_paths[path.stem] if not ctc._is_test_path(p)])
    }
    names = {p.stem: p.name for p in ctx.tasks}
    for task_path, task_text in ctx.tasks.items():
        try:
            rows, _ = tc.parse_verification(task_text)
        except tc.ContractError:
            continue
        for row in rows:
            if row.expect.exit_code != 0 or not row.expect.contains:
                continue
            row_paths = ctc.command_paths(row.command)[0]
            for producer, patterns in quiet.items():
                if producer == task_path.stem:
                    continue
                script = next(
                    (
                        pat
                        for pat in patterns
                        if pat in row.command
                        or any(tc.path_matches(pat, p) for p in row_paths)
                    ),
                    None,
                )
                if script is not None:
                    contains = ", ".join(f'"{c}"' for c in row.expect.contains)
                    findings.append(
                        Finding(
                            "R6",
                            "WARN",
                            f"{task_path.name}:{row.id}: stdout mismatch, {script} (new in {names[producer]}) prints nothing on success but Expect needs {contains}",
                        )
                    )
    return findings


def check_gate4_coverage(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    for bad_ir in find_malformed_integration_results_lines(ctx.hld_text):
        findings.append(
            Finding("R6", "FAIL", f"Malformed Integration results directive: {bad_ir}")
        )

    results_tokens_list: list[list[str]] = []
    for cmd in ctx.results:
        try:
            results_tokens_list.append(shlex.split(cmd))
        except ValueError:
            results_tokens_list.append(cmd.split())

    for task_path, task_text in ctx.tasks.items():
        covers = cb.covers_of(task_path)
        try:
            rows, _ = tc.parse_verification(task_text)
        except tc.ContractError:
            continue

        tier_c_rows = [r for r in rows if r.phase == "TIER-C"]
        if covers and not tier_c_rows:
            findings.append(
                Finding("R6", "FAIL", f"{task_path.name}: Covers without a TIER-C row")
            )
            continue

        for r in tier_c_rows:
            try:
                tokens = shlex.split(r.command)
            except ValueError:
                tokens = r.command.split()

            for t in tokens:
                if not any(t.startswith(root) for root in ctx.roots):
                    continue

                covered = False
                for res_toks in results_tokens_list:
                    if t in res_toks:
                        covered = True
                        break
                    if any(rt.endswith("/") and t.startswith(rt) for rt in res_toks):
                        covered = True
                        break

                if not covered:
                    findings.append(
                        Finding(
                            "R6",
                            "FAIL",
                            f"{task_path.name}:{r.id}: {t} is in no Integration results command",
                        )
                    )

    findings.extend(_check_spec_clause_traceability(ctx))
    findings.extend(_check_wave_order_inversion(ctx))
    findings.extend(_check_quiet_script_stdout(ctx))
    return findings


def _check_observations_addressed(
    ctx: Context, normalized_hld_status: str, has_handoff: bool
) -> list[Finding]:
    """R7: the `## Observations Addressed` table of a current HLD, checked against the observation log."""
    if design_risks.parse_change_kind(ctx.hld_text) is None and has_handoff:
        return []
    log_tools = design_risks.observation_log_module()
    addressed = log_tools.parse_observations_addressed(ctx.hld_text)
    prefix = "observations addressed:"
    if not addressed.declared:
        return [
            Finding(
                "R7",
                "WARN",
                f"{prefix} the HLD has no `## Observations Addressed` section",
            )
        ]
    if addressed.errors:
        return [
            Finding("R7", "FAIL", f"{prefix} {error}") for error in addressed.errors
        ]
    resolved = sorted(addressed.resolved)
    partial = sorted(obs_id for obs_id, _ in addressed.partial)
    if not resolved and not partial:
        return []
    log_dir = log_tools.pinned_log_dir()
    if log_dir is None:
        return [
            Finding(
                "R7", "NOTE", f"{prefix} observation log not found; ids not checked"
            )
        ]
    findings: list[Finding] = []
    for obs_id in (*resolved, *partial):
        state = log_tools.observation_state(log_dir, obs_id)
        if state == "missing":
            findings.append(
                Finding(
                    "R7",
                    "FAIL",
                    f"{prefix} #{obs_id:04d} is not in the observation log",
                )
            )
        elif state == "archived" and not normalized_hld_status.lower().startswith(
            "done"
        ):
            findings.append(
                Finding("R7", "WARN", f"{prefix} #{obs_id:04d} is already archived")
            )
    return findings


def check_metadata(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    epic_path = ctx.root / ".devtool" / "epic" / ctx.epic_dir
    handoff_file = epic_path / "handoff.md"
    has_handoff = handoff_file.is_file()

    prereq_dirs, prereq_errors = tc.resolve_prerequisite_epic_dirs(
        ctx.root, ctx.hld_text, ctx.epic_dir
    )
    for err in prereq_errors:
        findings.append(Finding("R7", "FAIL", err))

    try:
        tc.parse_spec_errata(ctx.hld_text)
    except tc.ContractError as err:
        findings.append(Finding("R7", "FAIL", str(err)))
        return findings

    status_match = re.search(r"^- \*\*Status\*\*:\s*(.*)$", ctx.hld_text, re.MULTILINE)
    hld_status = status_match.group(1).strip() if status_match else ""
    normalized_hld_status = re.sub(r"[*_`]+", "", hld_status).strip()

    if hld_status.startswith("Packaged") and not has_handoff:
        findings.append(
            Finding(
                "R7", "FAIL", "Status starts with Packaged but handoff.md is missing"
            )
        )
    elif not has_handoff and not ctx.baseline:
        valid_initial_prefixes = (
            "Draft",
            "Design",
            "Proposed",
            "Planning",
            "Planned",
            "Queued",
            "Todo",
            "Backlog",
            "Ready",
            "Inception",
            "Unstarted",
            "In Progress",
            "Done",
            "Completed",
        )
        initial_pattern = re.compile(
            r"^(?:"
            + "|".join(re.escape(p) for p in valid_initial_prefixes)
            + r")(?:\b|$)",
            re.IGNORECASE,
        )
        if not normalized_hld_status or not initial_pattern.match(
            normalized_hld_status
        ):
            findings.append(
                Finding(
                    "R7",
                    "FAIL",
                    "Initial Status before packaging must start with a valid token "
                    "(Draft, Design, Proposed, Planning, Planned, Queued, Todo, "
                    "Backlog, Ready, Inception, Unstarted, In Progress, Done, or Completed)"
                    f"; got '{hld_status or '<missing>'}'",
                )
            )

    if has_handoff:
        valid_prefixes = ("Packaged", "In Progress", "Done")
        if not any(hld_status.startswith(prefix) for prefix in valid_prefixes):
            findings.append(
                Finding("R7", "FAIL", f"handoff.md exists but Status is '{hld_status}'")
            )

        handoff_text = handoff_file.read_text(encoding="utf-8")
        design_commit_match = re.search(
            r"^- \*\*Design commit\*\*:\s*`?([^`\n]+)`?", handoff_text, re.MULTILINE
        )
        if design_commit_match:
            design_commit = design_commit_match.group(1).strip()
            if design_commit != "uncommitted" and not ctx.reanchoring:
                check_ancestor = subprocess.run(
                    ["git", "merge-base", "--is-ancestor", design_commit, "HEAD"],
                    check=False,
                    cwd=ctx.root,
                    capture_output=True,
                )
                if check_ancestor.returncode != 0:
                    findings.append(
                        Finding(
                            "R7",
                            "FAIL",
                            f"handoff.md Design commit `{design_commit}` is not an ancestor of HEAD",
                        )
                    )
        else:
            findings.append(
                Finding("R7", "FAIL", "handoff.md is missing 'Design commit' line")
            )

    findings.extend(
        _check_observations_addressed(ctx, normalized_hld_status, has_handoff)
    )

    for task_path, task_text in ctx.tasks.items():
        epic_m = re.search(r'^epic:\s*"?([^"\n]+)"?', task_text, re.MULTILINE)
        t_epic = epic_m.group(1).strip() if epic_m else ""
        if t_epic != ctx.epic_slug:
            findings.append(
                Finding(
                    "R7",
                    "FAIL",
                    f"{task_path.name}: epic '{t_epic}' differs from '{ctx.epic_slug}'",
                )
            )

        status_m = re.search(r'^status:\s*"?([^"\n]+)"?', task_text, re.MULTILINE)
        t_status = status_m.group(1).strip() if status_m else ""
        if t_status not in sts.TASK_STATUSES:
            findings.append(
                Finding(
                    "R7",
                    "FAIL",
                    f"{task_path.name}: status '{t_status}' not in TASK_STATUSES",
                )
            )

    spec_files = resolve_design_specs(epic_path)
    if spec_files:
        spec_text = spec_files[0].read_text(encoding="utf-8")
        spec_status_m = re.search(
            r"^- \*\*Status\*\*:\s*(.*)$", spec_text, re.MULTILINE
        )
        if spec_status_m:
            spec_status = spec_status_m.group(1).strip()
            draft_pattern = re.compile(
                r"draft|awaiting|under .*review|bản nháp|chờ duyệt", re.IGNORECASE
            )
            if draft_pattern.search(spec_status):
                findings.append(Finding("R7b", "WARN", f"spec status: {spec_status}"))

    return findings


def _dirty_paths_outside_devtool(porcelain: str) -> list[str]:
    """Dirty paths of `git status --porcelain` outside `.devtool/`; a rename counts both ends."""
    outside: list[str] = []
    for line in porcelain.splitlines():
        if not line.strip():
            continue
        for path in line[3:].split(" -> "):
            clean = path.strip().strip('"')
            if not clean.startswith(".devtool/"):
                outside.append(clean)
    return outside


def _baseline_worker_env(root: Path) -> dict[str, str]:
    """The environment a dispatched worker gets (agy_dispatch launch isolation), else the kit env."""
    module = sys.modules.get("agy_dispatch")
    try:
        if module is None:
            module_path = rtc.KIT_ROOT / "scripts" / "agy_dispatch.py"
            spec = importlib.util.spec_from_file_location("agy_dispatch", module_path)
            if spec is None or spec.loader is None:
                raise ImportError(f"cannot load {module_path}")
            module = importlib.util.module_from_spec(spec)
            sys.modules["agy_dispatch"] = module
            try:
                spec.loader.exec_module(module)
            except Exception:
                sys.modules.pop("agy_dispatch", None)
                raise
        isolated: dict[str, str] = module._isolate_launch_env(root, dict(os.environ))
        return isolated
    except Exception:
        return rtc.kit_env()


@contextlib.contextmanager
def _worker_environ(root: Path) -> Iterator[None]:
    """Merge the worker env into `os.environ` for one baseline row, then restore the prior one.

    `rtc.run_command` builds its child env from `os.environ`, so its command-specific isolation,
    state lock, heavy slot and timeout cleanup stay untouched.
    """
    prior = dict(os.environ)
    os.environ.update(_baseline_worker_env(root))
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(prior)


def check_baseline(ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    if ctx.replay:
        if replay_epic_in_worktree is None:
            findings.append(
                Finding(
                    "R8",
                    "FAIL",
                    "replay_task_text.replay_epic_in_worktree could not be imported",
                )
            )
        else:
            if ctx.replay_worktree is not None:
                replay_code, msgs = replay_epic_in_worktree(
                    ctx.root,
                    ctx.epic_dir,
                    timeout=ctx.row_timeout,
                    replay_worktree=ctx.replay_worktree,
                )
            else:
                replay_code, msgs = replay_epic_in_worktree(
                    ctx.root,
                    ctx.epic_dir,
                    timeout=ctx.row_timeout,
                )
            for msg in msgs:
                if msg.startswith("NOTE:"):
                    findings.append(Finding("R8", "NOTE", msg[len("NOTE:") :].strip()))
            msgs = [msg for msg in msgs if not msg.startswith("NOTE:")]
            if replay_code != 0:
                for msg in msgs:
                    findings.append(Finding("R8", "FAIL", msg))
            elif any(
                msg == "R8 SKIP (environment)" or msg.startswith("SKIP_ENV:")
                for msg in msgs
            ):
                env_details = [
                    msg[len("SKIP_ENV:") :].strip()
                    for msg in msgs
                    if msg.startswith("SKIP_ENV:")
                ]
                if env_details:
                    for detail in env_details:
                        findings.append(
                            Finding("R8", "SKIP", f"(environment) {detail}")
                        )
                else:
                    findings.append(Finding("R8", "SKIP", "(environment)"))
                for msg in msgs:
                    if msg.startswith("SKIP:"):
                        findings.append(Finding("R8", "NOTE", msg))
            elif msgs and all(msg.startswith("SKIP:") for msg in msgs):
                all_skipped_sentinels = {
                    "SKIP: no literal test-creation directives for (new) test files",
                    "SKIP: no literal patch directives in epic tasks",
                }
                all_skipped = any(msg in all_skipped_sentinels for msg in msgs) or len(
                    msgs
                ) >= len(ctx.tasks)
                for msg in msgs:
                    if all_skipped:
                        reason = msg[len("SKIP:") :].strip()
                        formatted = (
                            f"({reason})"
                            if msg in all_skipped_sentinels
                            or not reason.startswith("task_")
                            else reason
                        )
                        findings.append(Finding("R8", "SKIP", formatted))
                    else:
                        findings.append(Finding("R8", "NOTE", msg))

    if not ctx.baseline:
        return findings

    status_proc = subprocess.run(
        ["git", "status", "--porcelain"],
        check=False,
        cwd=ctx.root,
        capture_output=True,
        text=True,
    )
    if _dirty_paths_outside_devtool(status_proc.stdout):
        findings.append(Finding("R8", "WARN", "baseline skipped: dirty tree"))
        return findings

    new_paths: set[str] = set()
    for t_text in ctx.tasks.values():
        for ap in tc.parse_allowed_files(t_text):
            if ap.new:
                new_paths.add(ap.pattern)

    for task_path, task_text in ctx.tasks.items():
        try:
            rows, _ = tc.parse_verification(task_text)
        except tc.ContractError:
            continue

        for row in rows:
            if row.phase not in ("GREEN", "REGRESSION", "TIER-B"):
                continue

            command_paths = ctc.command_paths(row.command)[0]
            if any(
                np in row.command or any(tc.path_matches(np, p) for p in command_paths)
                for np in new_paths
            ):
                continue

            with _worker_environ(ctx.root):
                code, raw_output = rtc.run_command(
                    row.command, ctx.root, ctx.row_timeout
                )
            if code is None:
                findings.append(
                    Finding(
                        "R8",
                        "WARN",
                        f"{task_path.stem}:{row.id} timeout after {ctx.row_timeout}s",
                    )
                )
            else:
                out_text = raw_output.decode("utf-8", errors="replace")
                mis = rtc.mismatch(row, code, out_text)
                if mis is not None:
                    findings.append(
                        Finding("R8", "WARN", f"{task_path.stem}:{row.id} {mis}")
                    )

    return findings


def check_design_risks(ctx: Context) -> list[Finding]:
    """R9: the design-risk sections of the HLD; the DESIGN_RISKS block rides as `BLOCK` findings."""
    epic_path = ctx.root / ".devtool" / "epic" / ctx.epic_dir
    packaged = (epic_path / "handoff.md").is_file()
    try:
        persona_config = design_risks.persona_config_module()
        models = persona_config.load_persona_config(ctx.root)["models"]
    except Exception:
        models = {}
    raw, block = design_risks.evaluate(
        ctx.root, ctx.hld_text, ctx.tasks, packaged=packaged, models=models
    )
    findings = [Finding("R9", severity, message) for severity, message in raw]
    findings.extend(Finding("R9", "BLOCK", line) for line in block)
    return findings


def check_charter(ctx: Context) -> list[Finding]:
    """R10: charter validity, summary, stale globs, and review_tier for load-bearing tasks."""
    charter_mod = design_risks.project_charter_module()
    try:
        charter = charter_mod.load_charter(ctx.root)
    except charter_mod.CharterError as error:
        return [Finding("R10", "FAIL", f"charter: {error}")]
    if charter is None:
        return [Finding("R10", "NOTE", "charter: absent")]

    findings: list[Finding] = [Finding("R10", "NOTE", charter_mod.summary(charter))]
    try:
        tracked = design_risks.tracked_files(ctx.root)
    except RuntimeError as error:
        findings.append(Finding("R10", "FAIL", f"charter: {error}"))
        return findings
    for glob in (*charter.load_bearing_paths, *charter.behaviour_doc_paths):
        if not any(charter_mod.path_matches(glob, path) for path in tracked):
            findings.append(
                Finding("R10", "WARN", f"charter: glob matches no tracked file: {glob}")
            )
    for task_path, task_text in sorted(
        ctx.tasks.items(), key=lambda item: item[0].stem
    ):
        if _is_task_done(task_text):
            continue
        entries = [
            (entry.pattern, entry.new) for entry in tc.parse_allowed_files(task_text)
        ]
        load_bearing_path = charter_mod.first_load_bearing(entries, tracked, charter)
        if load_bearing_path is None:
            continue
        review_tier, _ = design_risks._frontmatter(task_text)
        if review_tier != "full":
            findings.append(
                Finding(
                    "R10",
                    "FAIL",
                    f'{task_path.stem}: may edit load-bearing path {load_bearing_path} and is not review_tier "full"',
                )
            )
    return findings


def base_gate_module() -> Any:
    """`base_gate.py` of the quality_check skill, found beside this skill."""
    scripts = str(SCRIPTS_DIR.parents[2] / "quality_check" / "resources" / "scripts")
    if scripts not in sys.path:
        sys.path.append(scripts)
    return importlib.import_module("base_gate")


def check_base_gate(ctx: Context) -> list[Finding]:
    """R11: the stored result of the base; it reads the store and never runs a check."""
    base_gate = base_gate_module()
    try:
        base = base_gate.resolve_base(ctx.root, None)
        state = base_gate.read_state(ctx.root, base)
    except (RuntimeError, OSError) as error:
        state = base_gate.BaseState("unknown", detail=str(error))
    line, problems = base_gate.judge(state, ctx.hld_text, [p.stem for p in ctx.tasks])
    return [
        Finding("R11", "NOTE", line),
        *(Finding("R11", "FAIL", problem) for problem in problems),
    ]


CHECKS: tuple[tuple[str, Callable[[Context], list[Finding]]], ...] = (
    ("R1", check_preflight),
    ("R2", check_task_mirrors),
    ("R3", check_bdd_scenarios),
    ("R4", check_tier_tags),
    ("R5", check_grounding),
    ("R6", check_gate4_coverage),
    ("R7", check_metadata),
    ("R8", check_baseline),
    ("R9", check_design_risks),
    ("R10", check_charter),
    ("R11", check_base_gate),
)


def run_checks(
    ctx: Context,
    *,
    baseline: bool = False,
    row_timeout: int = 600,
    replay: bool = False,
    replay_worktree: Path | None = None,
    strict_bilingual: bool | None = None,
    post_design: bool | None = None,
    reanchoring: bool | None = None,
) -> list[Finding]:
    active_ctx = Context(
        root=ctx.root,
        epic_dir=ctx.epic_dir,
        epic_slug=ctx.epic_slug,
        hld_text=ctx.hld_text,
        tasks=ctx.tasks,
        results=ctx.results,
        roots=ctx.roots,
        baseline=baseline,
        row_timeout=row_timeout,
        replay=replay or ctx.replay,
        replay_worktree=ctx.replay_worktree
        if replay_worktree is None
        else replay_worktree,
        strict_bilingual=ctx.strict_bilingual
        if strict_bilingual is None
        else strict_bilingual,
        post_design=ctx.post_design if post_design is None else post_design,
        reanchoring=ctx.reanchoring if reanchoring is None else reanchoring,
    )
    findings: list[Finding] = []
    for _check_id, check_fn in CHECKS:
        findings.extend(check_fn(active_ctx))
    return findings


def render_report(ctx: Context, findings: list[Finding]) -> str:
    lines: list[str] = [
        f"Epic: {ctx.epic_dir} ({ctx.epic_slug}), {len(ctx.tasks)} tasks"
    ]

    by_check: dict[str, list[Finding]] = {}
    for f in findings:
        by_check.setdefault(f.check, []).append(f)

    for check_id in ("R1", "R2", "R3", "R4", "R5", "R6", "R7"):
        check_findings = by_check.get(check_id, [])
        has_fail = any(f.severity == "FAIL" for f in check_findings)
        if not has_fail:
            lines.append(f"{check_id} PASS")
        for f in check_findings:
            lines.append(f"{f.check} {f.severity} {f.message}")

        if check_id == "R5":
            for f in by_check.get("R5b", []):
                lines.append(f"{f.check} {f.severity} {f.message}")
        elif check_id == "R7":
            for f in by_check.get("R7b", []):
                lines.append(f"{f.check} {f.severity} {f.message}")

    if not ctx.baseline and not ctx.replay:
        lines.append("R8 SKIP")
    else:
        r8_findings = by_check.get("R8", [])
        has_fail = any(f.severity == "FAIL" for f in r8_findings)
        has_warn = any(f.severity == "WARN" for f in r8_findings)
        has_skip = any(f.severity == "SKIP" for f in r8_findings)
        if not has_fail and not has_warn and not has_skip:
            lines.append("R8 PASS")
        for f in r8_findings:
            lines.append(f"{f.check} {f.severity} {f.message}".rstrip())

    r9_findings = by_check.get("R9", [])
    if not any(f.severity == "FAIL" for f in r9_findings):
        lines.append("R9 PASS")
    for f in r9_findings:
        if f.severity != "BLOCK":
            lines.append(f"{f.check} {f.severity} {f.message}")

    r10_findings = by_check.get("R10", [])
    if not any(f.severity == "FAIL" for f in r10_findings):
        lines.append("R10 PASS")
    for f in r10_findings:
        lines.append(f"{f.check} {f.severity} {f.message}")

    r11_findings = by_check.get("R11", [])
    if not any(f.severity == "FAIL" for f in r11_findings):
        lines.append("R11 PASS")
    for f in r11_findings:
        lines.append(f"{f.check} {f.severity} {f.message}")

    lines.extend(f.message for f in r9_findings if f.severity == "BLOCK")

    fail_count = sum(1 for f in findings if f.severity == "FAIL")
    warn_count = sum(1 for f in findings if f.severity == "WARN")
    verdict = "PASS" if fail_count == 0 else "FAIL"
    lines.append(f"Result: {fail_count} FAIL, {warn_count} WARN — {verdict}")

    return "\n".join(lines)


def _is_epic_done(root: Path, epic_dir: str) -> bool:
    hld_file = resolve_epic_doc(root / ".devtool" / "epic" / epic_dir, epic_dir)
    if hld_file is not None and hld_file.is_file():
        try:
            text = hld_file.read_text(encoding="utf-8")
            m = re.search(r"^-\s*\*\*Status\*\*:\s*(.*)$", text, re.MULTILINE)
            if m and m.group(1).strip().startswith("Done"):
                return True
        except OSError:
            pass
    tasks_dir = root / ".devtool" / "epic" / epic_dir
    if tasks_dir.is_dir():
        task_files = iter_task_files(tasks_dir)
        if task_files:
            all_done = True
            for tf in task_files:
                try:
                    t_text = tf.read_text(encoding="utf-8")
                    st = re.search(r"^status:\s*\"?([^\s\"]+)\"?", t_text, re.MULTILINE)
                    if not st or st.group(1).lower() != "done":
                        all_done = False
                        break
                except OSError:
                    all_done = False
                    break
            if all_done:
                return True
    return False


def replay_with_prerequisites(
    root: Path,
    epic_dir: str,
    row_timeout: int = 600,
    replay_worktree: Path | None = None,
) -> list[str]:
    """Replay unfinished prerequisite epics in topological order before replaying epic_dir."""
    hld_file = resolve_epic_doc(root / ".devtool" / "epic" / epic_dir, epic_dir)
    hld_text = (
        hld_file.read_text(encoding="utf-8")
        if hld_file is not None and hld_file.is_file()
        else ""
    )
    prereq_dirs, errors = tc.resolve_prerequisite_epic_dirs(root, hld_text, epic_dir)
    if errors:
        return errors

    replay_fn = globals().get("replay_epic_in_worktree")
    if replay_fn is None:
        return [
            "replay_task_text.py is unavailable; merge execution-and-verification-infrastructure first"
        ]

    active_prereqs = [d for d in prereq_dirs if not _is_epic_done(root, d)]
    all_epics_to_replay = [*active_prereqs, epic_dir]

    for d in all_epics_to_replay:
        wt_arg = replay_worktree if d == epic_dir else None
        if wt_arg is not None:
            code, msgs = replay_fn(root, d, timeout=row_timeout, replay_worktree=wt_arg)
        else:
            code, msgs = replay_fn(root, d, timeout=row_timeout)
        if code != 0:
            return msgs or [f"Replay of epic '{d}' failed with exit code {code}"]

    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check epic readiness before implementation or review."
    )
    parser.add_argument("epic_dir", help="Epic directory name under .devtool/epic/")
    parser.add_argument(
        "--baseline",
        action="store_true",
        help="Run baseline GREEN and TIER-B verification rows",
    )
    parser.add_argument(
        "--replay",
        action="store_true",
        help="Replay epic tasks in an isolated worktree and verify rows",
    )
    parser.add_argument(
        "--replay-worktree",
        type=Path,
        default=None,
        help="Existing pre-bootstrapped git worktree at matching HEAD to run --replay inside without deleting it",
    )
    parser.add_argument(
        "--post-design",
        action="store_true",
        help="Allow already-existing (new) artifacts owned by done/review/in-progress tasks during Stage 3 revision",
    )
    parser.add_argument(
        "--reanchoring",
        action="store_true",
        help="Skip R7 Design commit ancestor check while package_epic.py --revise re-anchors handoff.md",
    )
    parser.add_argument(
        "--replay-prereqs",
        action="store_true",
        help="Replay unfinished prerequisite epics in topological order before replaying epic",
    )
    parser.add_argument(
        "--row-timeout",
        type=int,
        default=600,
        help="Timeout in seconds for each baseline row",
    )
    parser.add_argument(
        "--strict-bilingual",
        action="store_true",
        help="Deprecated no-op (ignored)",
    )

    args = parser.parse_args(argv)
    if args.strict_bilingual:
        sys.stderr.write("warning: --strict-bilingual is deprecated and ignored\n")

    try:
        root_str = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        root = Path(root_str).resolve()
    except (subprocess.CalledProcessError, OSError):
        sys.stderr.write("error: not in a git repository\n")
        return 2

    epic_path = root / ".devtool" / "epic" / args.epic_dir
    if not epic_path.is_dir():
        sys.stderr.write(f"error: {epic_path} does not exist\n")
        return 2

    hld_path = resolve_epic_doc(epic_path, args.epic_dir)
    if hld_path is None:
        sys.stderr.write(f"error: {epic_path / f'{args.epic_dir}.md'} does not exist\n")
        return 2

    if args.replay_prereqs:
        errs = replay_with_prerequisites(
            root,
            args.epic_dir,
            row_timeout=args.row_timeout,
            replay_worktree=args.replay_worktree,
        )
        if errs:
            for err in errs:
                sys.stderr.write(f"error: {err}\n")
            return 1
        return 0

    effective_replay = args.replay or args.replay_worktree is not None
    ctx = load_context(
        root,
        args.epic_dir,
        baseline=args.baseline,
        row_timeout=args.row_timeout,
        replay=effective_replay,
        replay_worktree=args.replay_worktree,
        strict_bilingual=args.strict_bilingual,
        reanchoring=args.reanchoring,
    )
    findings = run_checks(
        ctx,
        baseline=args.baseline,
        row_timeout=args.row_timeout,
        replay=effective_replay,
        replay_worktree=args.replay_worktree,
        strict_bilingual=args.strict_bilingual,
        post_design=args.post_design,
        reanchoring=args.reanchoring,
    )
    report = render_report(ctx, findings)
    print(report)

    return 1 if any(f.severity == "FAIL" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
