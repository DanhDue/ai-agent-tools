#!/usr/bin/env python3
"""The critic pass without a provider: prompt, reply parser, records, outcome and the Gate 5 block.

The critic argues against a finished change. This module renders its prompt, validates its
reply, builds and reads the two records (`critic_review.json` for the code, `critic_design.json`
for the design) and prints the Gate 5 block. It never calls a provider and never commits.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from string import Template
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _epic_docs
import _stack_lifecycle_registry as slr
import design_risks

POSITIONS = ("no-objection", "concerns", "oppose")
CODE_RECORD = "critic_review.json"
DESIGN_RECORD = "critic_design.json"
SCHEMA_VERSION = 1
PROMPT_PATH = SCRIPTS_DIR.parents[1] / "references" / "critic-review-prompt.md"
KANBAN_HEADING = "## Kanban Tasks Breakdown"
REPLY_FIELDS = (
    "candidate_sha",
    "position",
    "strongest_objection",
    "assumptions_introduced",
    "maintainability_cost",
    "simpler_alternative",
    "would_a_stranger_understand",
    "stranger_missing",
)
REASON_SENTENCES = {
    "critic-concerns": (
        "A critic from another model family argues against this change; "
        "read its objection before the diff."
    ),
    "critic-missing": (
        "No critic covers this code tree; read the diff as the critic would."
    ),
}
DIFF_EXCLUDES = (":(exclude).devtool/**", ":(exclude)*.vi.md")
NOT_FOUND = "(not found)"

_JSON_BLOCK = re.compile(
    r"^[ \t]*```json[ \t]*\r?\n(.*?)^[ \t]*```[ \t]*\r?$", re.MULTILINE | re.DOTALL
)


def _git(root: Path, *args: str) -> bytes:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, check=False
    )
    if done.returncode != 0:
        detail = done.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {detail}")
    return done.stdout


def _epic_path(root: Path, epic_dir: str) -> Path:
    return root / ".devtool" / "epic" / epic_dir


def _read_text(path: Path | None) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path else ""


def _hld_text(root: Path, epic_dir: str) -> str:
    return _read_text(_epic_docs.resolve_epic_doc(_epic_path(root, epic_dir), epic_dir))


def design_families(root: Path, hld_text: str) -> tuple[list[str], list[str], str]:
    """The identifiers and families of the HLD's `Design model` line, else of the architect binding."""
    persona_config = design_risks.persona_config_module()
    try:
        models = persona_config.load_persona_config(root)["models"]
    except Exception:
        # an unreadable configuration leaves every identifier without a family
        models = {}
    identifiers = design_risks.parse_design_models(hld_text)
    source = "hld"
    if not identifiers:
        source = "binding"
        try:
            binding = persona_config.resolve_persona("ai_architect_reviewer", root)
            identifiers = [binding.model_id]
        except Exception:
            # no binding means no known design family, so no provider is eligible
            identifiers = []
    families: list[str] = []
    for identifier in identifiers:
        family = persona_config.model_family_for(identifier, models)
        if family is not None and family not in families:
            families.append(family)
    return identifiers, families, source


def production_paths_changed(root: Path, merge_base: str) -> list[str]:
    """Changed, added and deleted paths, a rename counting as both, classified as production by the charter."""
    listing = _git(
        root, "diff", "--name-only", "--no-renames", "-z", merge_base, "HEAD"
    )
    project_charter = design_risks.project_charter_module()
    try:
        charter = project_charter.load_charter(root, "HEAD")
    except project_charter.CharterError as error:
        raise RuntimeError(f"charter: {error}") from error
    test_globs = slr.test_path_globs(root)
    return sorted(
        name
        for name in listing.decode("utf-8", "replace").split("\0")
        if name
        and project_charter.is_production_path(
            name, charter, lambda path: slr.is_test_path(path, test_globs)
        )
    )


def critic_tree_fingerprint(root: Path, ref: str = "HEAD") -> str:
    """SHA-256 over the tree of `ref` outside `.devtool/` and `*.vi.md`: the tree the critic's diff covers."""
    digest = hashlib.sha256()
    entries: list[tuple[bytes, bytes]] = []
    for entry in _git(root, "ls-tree", "-r", "-z", ref).split(b"\0"):
        path = entry.partition(b"\t")[2]
        if entry and not path.startswith(b".devtool/") and not path.endswith(b".vi.md"):
            entries.append((path, entry))
    for _, entry in sorted(entries):
        digest.update(entry + b"\0")
    return digest.hexdigest()


def _without_section(text: str, heading: str) -> str:
    """`text` without the lines from `heading` up to, not including, the next `## ` line.

    A line inside a fenced block or an HTML comment is never a heading."""
    lines = re.findall(r"[^\n]*\n|[^\n]+", text)
    kept: list[str] = []
    skipping = False
    for line, prose in zip(lines, design_risks.prose_flags(lines)):
        if prose and skipping and line.startswith("## "):
            skipping = False
        if prose and line.rstrip() == heading:
            skipping = True
        if not skipping:
            kept.append(line)
    return "".join(kept)


def design_fingerprint(root: Path, epic_dir: str) -> str:
    """SHA-256 of the HLD without its Kanban section, a zero byte and the BDD suite, from the working tree."""
    epic_path = _epic_path(root, epic_dir)
    hld = _hld_text(root, epic_dir)
    bdd = _epic_docs.resolve_epic_doc(epic_path, "bdd_scenarios")
    digest = hashlib.sha256()
    digest.update(_without_section(hld, KANBAN_HEADING).encode("utf-8") if hld else b"")
    digest.update(b"\0")
    digest.update(bdd.read_bytes() if bdd else b"")
    return digest.hexdigest()


def _wrong_type(name: str) -> str:
    return f"field '{name}' is missing or has the wrong type"


def _is_text(value: Any) -> bool:
    return isinstance(value, str)


def _assumptions_valid(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(item, Mapping)
        and isinstance(item.get("assumption"), str)
        and bool(item["assumption"].strip())
        and isinstance(item.get("breaks_if_wrong"), str)
        for item in value
    )


def validate_reply(reply: Any) -> str:
    """An empty string for a valid reply, else the first reason it is not."""
    if not isinstance(reply, Mapping):
        return "json block is not an object"
    position = reply.get("position")
    if position not in POSITIONS:
        return f"position '{position}' is not valid"
    objection = reply.get("strongest_objection")
    if not isinstance(objection, str) or not objection.strip():
        return "strongest_objection is empty"
    candidate_sha = reply.get("candidate_sha")
    if not isinstance(candidate_sha, str) or not candidate_sha:
        return _wrong_type("candidate_sha")
    if not _assumptions_valid(reply.get("assumptions_introduced")):
        return _wrong_type("assumptions_introduced")
    for name in ("maintainability_cost", "simpler_alternative"):
        if not _is_text(reply.get(name)):
            return _wrong_type(name)
    if not _is_text(reply.get("stranger_missing")):
        return _wrong_type("stranger_missing")
    if reply.get("would_a_stranger_understand") not in ("yes", "no"):
        return _wrong_type("would_a_stranger_understand")
    return ""


def _is_text_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def validate_record(record: Any, target: str) -> str:
    """An empty string for a record of `target` that a renderer may show, else the first reason."""
    if not isinstance(record, Mapping):
        return "record is not an object"
    reason = validate_reply(record)
    if reason:
        return reason
    version = record.get("schema_version")
    if version != SCHEMA_VERSION or isinstance(version, bool):
        return f"schema_version is not {SCHEMA_VERSION}"
    if record.get("target") != target:
        return f"target is not {target}"
    bound = "code_tree_sha" if target == "code" else "design_sha"
    for name in ("provider", "profile", "model", "family", "head_sha", bound):
        value = record.get(name)
        if not isinstance(value, str) or not value:
            return _wrong_type(name)
    for name in ("design_model", "design_family"):
        if not _is_text_list(record.get(name)):
            return _wrong_type(name)
    return ""


def parse_reply(out: str, expected_sha: str) -> tuple[dict[str, Any] | None, str]:
    """The last fenced `json` block of `out` as a valid reply for `expected_sha`, else `(None, reason)`."""
    blocks = _JSON_BLOCK.findall(out)
    if not blocks:
        return None, "no json block"
    try:
        reply = json.loads(blocks[-1])
    except (ValueError, RecursionError):
        return None, "json block is not valid JSON"
    reason = validate_reply(reply)
    if reason:
        return None, reason
    candidate_sha = reply["candidate_sha"]
    is_head = candidate_sha == expected_sha or (
        len(candidate_sha) >= 7 and expected_sha.startswith(candidate_sha)
    )
    if not is_head:
        return None, f"candidate_sha {candidate_sha} is not HEAD"
    return dict(reply), ""


def build_record(
    reply: Mapping[str, Any],
    *,
    target: str,
    bound_sha: str,
    head_sha: str,
    candidate: Any,
    profile: str,
    design_models: Sequence[str],
    design_family: Sequence[str],
    design_model_source: str,
) -> dict[str, Any]:
    """The record of a valid reply: its eight fields plus the bindings of the run."""
    bound = "code_tree_sha" if target == "code" else "design_sha"
    return {
        **{name: reply.get(name) for name in REPLY_FIELDS},
        "schema_version": SCHEMA_VERSION,
        "target": target,
        bound: bound_sha,
        "head_sha": head_sha,
        "provider": candidate.provider,
        "model": candidate.model_id,
        "family": candidate.family,
        "profile": profile,
        "design_model": list(design_models),
        "design_family": list(design_family),
        "design_model_source": design_model_source,
        "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def _fence_for(text: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    return "`" * max(3, longest + 1)


def _diff_block(root: Path, base: str, sha: str, diff_limit: int | None) -> str:
    spec = f"{base}...{sha}"
    scope = ("--", ".", *DIFF_EXCLUDES)
    diff = _git(root, "diff", spec, *scope).decode("utf-8", "replace").rstrip("\n")
    if not diff:
        body = "(no changes outside .devtool/)"
    elif diff_limit is not None and len(diff.splitlines()) > diff_limit:
        stat = _git(root, "diff", "--stat", spec, *scope)
        command = f"git diff {spec} -- . ':(exclude).devtool/**' ':(exclude)*.vi.md'"
        body = (
            f"{stat.decode('utf-8', 'replace').rstrip()}\n\n"
            f"The diff is longer than {diff_limit} lines. Read it with:\n{command}"
        )
    else:
        body = diff
    fence = _fence_for(body)
    return f"{fence}diff\n{body}\n{fence}"


def _relative(root: Path, path: Path | None) -> str:
    return path.relative_to(root).as_posix() if path else NOT_FOUND


def render_prompt(
    target: str,
    *,
    sha: str,
    base: str,
    epic_dir: str,
    root: Path,
    diff_limit: int | None = None,
) -> str:
    """The critic prompt for `target`: the diff for the code, the document paths for the design."""
    epic_path = _epic_path(root, epic_dir)
    specs = _epic_docs.resolve_design_specs(epic_path)
    artefacts = [
        f"- Design spec: `{_relative(root, specs[0] if specs else None)}`",
        f"- High-level design: `{_relative(root, _epic_docs.resolve_epic_doc(epic_path, epic_dir))}`",
    ]
    if target == "design":
        bdd = _epic_docs.resolve_epic_doc(epic_path, "bdd_scenarios")
        subject = "\n".join(
            ["Read these paths, relative to the repository root:", ""]
            + artefacts
            + [f"- BDD scenarios: `{_relative(root, bdd)}`"]
        )
    else:
        subject = "\n".join(
            ["Read these paths, relative to the repository root:", ""]
            + artefacts
            + [
                "",
                f"The change (`git diff {base}...{sha}`, `.devtool/` and `*.vi.md` excluded):",
                "",
                _diff_block(root, base, sha, diff_limit),
            ]
        )
    return Template(PROMPT_PATH.read_text(encoding="utf-8")).safe_substitute(
        target=target,
        sha=sha,
        base=base,
        epic_dir=f".devtool/epic/{epic_dir}",
        subject=subject,
    )


def _read_record(path: Path, target: str) -> tuple[dict[str, Any] | None, str]:
    """The record at `path` when `validate_record` accepts it, else `(None, reason)`."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None, "record is unreadable or not JSON"
    reason = validate_record(record, target)
    return (None, reason) if reason else (record, "")


def _code_outcome(
    root: Path, epic_dir: str, merge_base: str
) -> tuple[str, str | None, list[str], dict[str, Any] | None]:
    changed = production_paths_changed(root, merge_base)
    if not changed:
        line = f"not required — no production change in {merge_base[:12]}..HEAD"
        return line, None, [], None
    path = _epic_path(root, epic_dir) / CODE_RECORD
    if not path.is_file():
        line = f"missing — required: {len(changed)} production paths changed"
        return line, "critic-missing", [], None
    record, reason = _read_record(path, "code")
    if record is None:
        return f"invalid — {reason}", "critic-missing", [], None
    families = design_families(root, _hld_text(root, epic_dir))[1]
    if record["family"] in families:
        reason = f"family '{record['family']}' is a design family"
        return f"invalid — {reason}", "critic-missing", [], None
    if record["code_tree_sha"] != critic_tree_fingerprint(root):
        line = f"stale — recorded for code tree {record['code_tree_sha'][:12]}"
        return line, "critic-missing", [], None
    line = (
        f"position={record['position']} provider={record['provider']} "
        f"family={record['family']} (current)"
    )
    if record["position"] == "no-objection":
        return line, None, [], record
    objection = f"strongest objection: {record['strongest_objection']}"
    return line, "critic-concerns", [objection], record


def evaluate_code_record(
    root: Path, epic_dir: str, merge_base: str
) -> tuple[str, str | None, list[str]]:
    """`(line, reason_code, detail_lines)` of the code critic record against the tree at HEAD."""
    line, reason_code, details, _ = _code_outcome(root, epic_dir, merge_base)
    return line, reason_code, details


def read_design_record(root: Path, epic_dir: str) -> dict[str, Any] | None:
    """The design record when `validate_record` accepts it; None when absent, unreadable or rejected."""
    path = _epic_path(root, epic_dir) / DESIGN_RECORD
    return _read_record(path, "design")[0] if path.is_file() else None


def _assumption_text(assumptions: Sequence[Mapping[str, str]]) -> str:
    return (
        "; ".join(
            f"{item['assumption']} — breaks if wrong: {item['breaks_if_wrong']}"
            for item in assumptions
        )
        or "none"
    )


def _code_pass_lines(line: str, record: Mapping[str, Any] | None) -> list[str]:
    lines = [f"- Code pass: {line}"]
    if record is not None and record["position"] != "no-objection":
        lines += [
            f"  - Strongest objection: {record['strongest_objection']}",
            f"  - Assumptions: {_assumption_text(record['assumptions_introduced'])}",
            f"  - Simpler alternative: {record['simpler_alternative']}",
            f"  - Stranger test: {record['would_a_stranger_understand']} — "
            f"{record['stranger_missing']}",
        ]
    return lines


def _design_pass_line(record: Mapping[str, Any]) -> str:
    line = (
        f"- Design pass: position={record['position']} provider={record['provider']} "
        f"family={record['family']} at {record['candidate_sha'][:12]}"
    )
    overrule = record.get("overrule")
    words = overrule.get("words") if isinstance(overrule, Mapping) else None
    if (
        record["position"] == "oppose"
        and isinstance(overrule, Mapping)
        and overrule.get("design_sha") == record["design_sha"]
        and isinstance(words, str)
        and words.strip()
    ):
        line += f' — overruled by Role 1.0: "{words}"'
    return line


def render_gate5_block(root: Path, epic_dir: str, base: str) -> list[str]:
    """The Gate 5 lines: the critic passes, one sentence per reason code and the LCD titles."""
    merge_base = _git(root, "merge-base", base, "HEAD").decode().strip()
    line, reason_code, _, record = _code_outcome(root, epic_dir, merge_base)
    lines = ["**Critic**", *_code_pass_lines(line, record)]
    design = read_design_record(root, epic_dir)
    if design is not None:
        lines.append(_design_pass_line(design))
    if reason_code is not None:
        lines.append(f"- {REASON_SENTENCES[reason_code]}")
    lcds = design_risks.parse_lcds(_hld_text(root, epic_dir))
    lines += ["", "**Least-Confident Decisions**"]
    lines += [f"- LCD-{lcd.number}: {lcd.title}" for lcd in lcds] or [
        "- not declared (legacy HLD)"
    ]
    return lines
