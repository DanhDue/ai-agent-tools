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
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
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
MERGED_POSITIONS = ("approve", "concerns", "oppose")
CODE_REVIEW_LOG = "review_results.md"
PRINCIPAL_REVIEW_LOG = "principal_review.md"
REASON_SENTENCES = {
    "critic-concerns": (
        "A critic from another model family argues against this change; "
        "read its objection before the diff."
    ),
    "critic-missing": (
        "No critic covers this code tree; read the diff as the critic would."
    ),
}
REVIEW_REASON_SENTENCES = {
    "review-concerns": (
        "The cross-family Red-Team reviewer recorded concerns or opposition on this change; "
        "read its objection and Top-3 risks before the diff."
    ),
    "same-family-review": (
        "The latest completed review round ran on a same-family model; "
        "verify architectural assumptions independently before landing."
    ),
    "review-missing": (
        "No current Red-Team review record covers this code tree; "
        "read the diff as an adversarial reviewer would."
    ),
    **REASON_SENTENCES,
}
DIFF_EXCLUDES = (":(exclude).devtool/**", ":(exclude)*.vi.md")
NOT_FOUND = "(not found)"

_JSON_BLOCK = re.compile(
    r"^[ \t]*```json[ \t]*\r?\n(.*?)^[ \t]*```[ \t]*\r?$", re.MULTILINE | re.DOTALL
)
_FENCE_OPEN_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})(.*)$")
_ROUND_HEADING_RE = re.compile(r"^##\s*Round\s+(\d+)\b")
_SYSTEM_LEVEL2_HEADING_RE = re.compile(r"^##\s+Superseded\s+Rounds(?:\b|$)")
_META_LINE_RE = re.compile(r"^-\s+\*\*([^*]+)\*\*\s*:\s*(.*)$")
_TOP_RISKS_HEADING_RE = re.compile(r"^###\s+Red-Team Top-3 Risks\b", re.IGNORECASE)
_NUMBERED_ITEM_RE = re.compile(r"^\d+\.\s+(.+)$")
_RAW_OUTPUT_RE = re.compile(
    r"^(?:(?:#{1,6}\s+)|(?:\*\*)|(?:<details>\s*)?(?:<summary>\s*))?"
    r"raw\s+output(?:\*\*)?\s*(?::|\(|</summary>|$)",
    re.IGNORECASE,
)
_SEP_CELL_RE = re.compile(r"^:?-{1,}:?$")


@dataclass
class _ReviewRound:
    number: int
    meta: dict[str, str]
    top_risks: list[str]
    blocking_findings: int = 0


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


def design_families(
    root: Path, hld_text: str, *, real_home: Path | None = None
) -> tuple[list[str], list[str], str]:
    """The identifiers and families of the HLD's `Design model` line, else of the architect binding."""
    persona_config = design_risks.persona_config_module()
    try:
        models = persona_config.load_persona_config(root, real_home=real_home)["models"]
    except Exception:
        # an unreadable configuration leaves every identifier without a family
        models = {}
    identifiers = design_risks.parse_design_models(hld_text)
    source = "hld"
    if not identifiers:
        source = "binding"
        try:
            binding = persona_config.resolve_persona(
                "ai_architect_reviewer", root, real_home=real_home
            )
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


@dataclass(frozen=True)
class AuthorFamilies:
    """The design families of a change, the families that may not review it and where each one comes from."""

    identifiers: list[str]
    design_source: str
    design: list[str]
    excluded: list[str]
    sources: dict[str, list[str]]
    dropped: str | None

    def describe(self) -> str:
        """`<family> (<source>; <source>), <family> (<source>)`, in the order of `excluded`."""
        return ", ".join(
            f"{family} ({'; '.join(self.sources[family])})" for family in self.excluded
        )


def author_families(
    root: Path,
    hld_text: str,
    *,
    code_review: bool,
    reviewer_families: Collection[str | None] | None = None,
    real_home: Path | None = None,
) -> AuthorFamilies:
    """The families that may not review a design, or with `code_review` the code that is written for it.

    For code the programmer family joins the design families when a family of `reviewer_families` is outside of
    both; else it is `dropped`. Without `reviewer_families` the providers of `review.provider_priority` without
    `ollama` give them. A configuration that cannot be read leaves the design families alone.
    """
    identifiers, design, design_source = design_families(
        root, hld_text, real_home=real_home
    )
    persona_config = design_risks.persona_config_module()
    try:
        models = persona_config.load_persona_config(root, real_home=real_home)["models"]
    except Exception:
        models = {}
    label = "HLD Design model" if design_source == "hld" else "architect binding"
    sources: dict[str, list[str]] = {}
    for identifier in identifiers:
        family = persona_config.model_family_for(identifier, models)
        if family is not None:
            sources.setdefault(family, []).append(f"{label} {identifier}")
    excluded = list(design)
    dropped: str | None = None
    if code_review:
        try:
            binding = persona_config.resolve_persona(
                "programmer", root, real_home=real_home
            )
            programmer = persona_config.model_family_for(binding.model_id, models)
            if reviewer_families is None:
                review_cfg = persona_config.resolve_review_config(
                    root, real_home=real_home
                )
                reviewer_families = [
                    persona_config.model_family_for(
                        review_cfg.providers[name].model_id, models
                    )
                    for name in review_cfg.provider_priority
                    if name != "ollama" and name in review_cfg.providers
                ]
        except Exception:
            # unreadable persona/review configuration falls back cleanly to design families
            programmer = None
        if programmer is not None:
            source = f"programmer binding {binding.model_id}"
            if programmer in design:
                sources[programmer].append(source)
            elif any(
                other not in (None, programmer, *design)
                for other in reviewer_families or ()
            ):
                excluded.append(programmer)
                sources[programmer] = [source]
            else:
                dropped = programmer
    return AuthorFamilies(
        identifiers, design_source, design, excluded, sources, dropped
    )


def excluded_review_families(
    root: Path, hld_text: str, *, include_programmer: bool = True
) -> list[str]:
    """Design families plus programmer family when a distinct non-ollama review provider exists."""
    found = author_families(root, hld_text, code_review=include_programmer)
    if any(
        source.startswith("programmer binding ")
        for sources in found.sources.values()
        for source in sources
    ):
        return sorted(found.excluded)
    return found.excluded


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


def _read_review_log(root: Path, epic_dir: str, filename: str) -> str:
    path = _epic_path(root, epic_dir) / filename
    if path.is_file():
        return path.read_text(encoding="utf-8", errors="replace")
    try:
        return _git(root, "show", f"HEAD:.devtool/epic/{epic_dir}/{filename}").decode(
            "utf-8", "replace"
        )
    except RuntimeError:
        return ""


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


def _parse_table_row(
    stripped: str, severity_col: int | None
) -> tuple[int | None, bool]:
    cells = [cell.strip() for cell in stripped.strip("|").split("|")]
    if any(cells) and all(_SEP_CELL_RE.fullmatch(cell) for cell in cells if cell):
        return severity_col, False
    if severity_col is None:
        for idx, cell in enumerate(cells):
            if re.sub(r"[`*_]", "", cell).strip().lower() == "severity":
                return idx, False
        return None, False
    if severity_col < len(cells):
        sev = re.sub(r"[`*_\[\]]", "", cells[severity_col]).strip().lower()
        return severity_col, sev in ("critical", "important")
    return severity_col, False


def _parse_review_rounds(text: str) -> list[_ReviewRound]:
    rounds: list[_ReviewRound] = []
    current: _ReviewRound | None = None
    fence: tuple[str, int] | None = None
    in_raw = False
    sub_section: str | None = None
    severity_col: int | None = None
    for raw_line in text.splitlines():
        fence, skip = _update_fence(raw_line, fence)
        if skip:
            continue
        stripped = raw_line.strip()
        round_match = _ROUND_HEADING_RE.match(stripped)
        if round_match:
            in_raw = False
            sub_section = None
            severity_col = None
            current = _ReviewRound(
                number=int(round_match.group(1)), meta={}, top_risks=[]
            )
            rounds.append(current)
            continue
        if _SYSTEM_LEVEL2_HEADING_RE.match(stripped):
            in_raw = False
            sub_section = None
            severity_col = None
            current = None
            continue
        if current is None or in_raw:
            continue
        if _RAW_OUTPUT_RE.match(stripped):
            in_raw = True
            severity_col = None
            continue
        if stripped.startswith("|"):
            sub_section = "table"
            severity_col, blocking = _parse_table_row(stripped, severity_col)
            if blocking:
                current.blocking_findings += 1
            continue
        severity_col = None
        if stripped.startswith(("## ", "### ")):
            sub_section = (
                "top_risks" if _TOP_RISKS_HEADING_RE.match(stripped) else "other"
            )
            continue
        if sub_section == "top_risks":
            item_match = _NUMBERED_ITEM_RE.match(stripped)
            if item_match:
                current.top_risks.append(item_match.group(1).strip())
            continue
        if sub_section is None:
            meta_match = _META_LINE_RE.match(stripped)
            if meta_match:
                current.meta[meta_match.group(1).strip().lower()] = (
                    meta_match.group(2).strip()
                )
    return rounds


def _completed_rounds(root: Path, epic_dir: str, filename: str) -> list[_ReviewRound]:
    return [
        entry
        for entry in _parse_review_rounds(_read_review_log(root, epic_dir, filename))
        if entry.meta.get("status", "").strip().lower() == "completed"
    ]


def _resolve_commit(root: Path, ref: str) -> str | None:
    clean = ref.strip().strip("`").strip()
    if not clean or clean.startswith("-"):
        return None
    done = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "rev-parse",
            "--verify",
            "--quiet",
            f"{clean}^{{commit}}",
        ],
        capture_output=True,
        check=False,
    )
    if done.returncode != 0:
        return None
    resolved = done.stdout.decode("utf-8", "replace").strip()
    return resolved or None


def _normalize_position(raw: str) -> str:
    pos = raw.strip().strip("`").strip().lower()
    return "approve" if pos in ("no-objection", "no objection") else pos


def _derive_family(root: Path, meta: Mapping[str, str]) -> str:
    family_raw = meta.get("family", "").strip().strip("`").strip()
    if family_raw:
        return family_raw
    model_name = meta.get("model", "").strip().strip("`").strip()
    if not model_name:
        return "unknown"
    persona_config = design_risks.persona_config_module()
    try:
        models = persona_config.load_persona_config(root)["models"]
        family = persona_config.model_family_for(model_name, models)
        if family is None and " " in model_name:
            family = persona_config.model_family_for(model_name.split(" ", 1)[0], models)
    except Exception:
        family = None
    return str(family) if family else "unknown"


def _evaluate_consolidated_round(
    root: Path, epic_dir: str, latest: _ReviewRound
) -> tuple[str, list[str], list[str], _ReviewRound | None]:
    meta = latest.meta
    pos = _normalize_position(meta["position"])
    if pos not in MERGED_POSITIONS:
        return f"invalid — position '{pos}' is not valid", ["review-missing"], [], None
    round_sha = meta.get("sha", "").strip().strip("`").strip()
    resolved_sha = _resolve_commit(root, round_sha)
    if resolved_sha is None:
        return (
            f"invalid — round SHA '{round_sha}' not found",
            ["review-missing"],
            [],
            None,
        )
    head_fp = critic_tree_fingerprint(root, "HEAD")
    is_current = critic_tree_fingerprint(root, resolved_sha) == head_fp
    if not is_current and latest.blocking_findings == 0:
        post_sweep_sha = meta.get("post-sweep-sha", "").strip().strip("`").strip()
        resolved_sweep = _resolve_commit(root, post_sweep_sha)
        if (
            resolved_sweep is not None
            and critic_tree_fingerprint(root, resolved_sweep) == head_fp
        ):
            is_current = True
    if not is_current:
        return f"stale — recorded for SHA {round_sha[:12]}", ["review-missing"], [], None
    family_raw = _derive_family(root, meta)
    base_fam = family_raw.split(" ", 1)[0].strip().lower()
    excluded_fams = excluded_review_families(
        root, _hld_text(root, epic_dir), include_programmer=True
    )
    is_same = (
        ("same-family" in family_raw.lower())
        or (base_fam in ("", "unknown"))
        or (not excluded_fams)
        or (base_fam in excluded_fams)
    )
    provider = meta.get("cli", "").strip().strip("`").strip() or "unknown"
    objection = meta.get("strongest-objection", "").strip() or "none"
    codes: list[str] = []
    details: list[str] = []
    if pos in ("concerns", "oppose"):
        codes.append("review-concerns")
        details.append(f"strongest objection: {objection}")
    if is_same:
        codes.append("same-family-review")
    line = f"position={pos} provider={provider} family={family_raw} (current)"
    return line, codes, details, latest


def _review_outcome(
    root: Path, epic_dir: str, merge_base: str
) -> tuple[str, list[str], list[str], _ReviewRound | None, dict[str, Any] | None]:
    changed = production_paths_changed(root, merge_base)
    if not changed:
        line = f"not required — no production change in {merge_base[:12]}..HEAD"
        return line, [], [], None, None
    completed = _completed_rounds(root, epic_dir, CODE_REVIEW_LOG)
    if completed and "position" in completed[-1].meta:
        line, codes, details, valid_round = _evaluate_consolidated_round(
            root, epic_dir, completed[-1]
        )
        return line, codes, details, valid_round, None
    if completed or (_epic_path(root, epic_dir) / CODE_RECORD).is_file():
        line, code, details, record = _code_outcome(root, epic_dir, merge_base)
        return line, ([code] if code else []), details, None, record
    line = f"missing — required: {len(changed)} production paths changed"
    return line, ["review-missing"], [], None, None


def evaluate_review_record(
    root: Path, epic_dir: str, merge_base: str
) -> tuple[str, list[str], list[str]]:
    """`(line, reason_codes, detail_lines)` of the consolidated review record with legacy fallback."""
    line, codes, details, _, _ = _review_outcome(root, epic_dir, merge_base)
    return line, codes, details


def _assumption_text(assumptions: Sequence[Mapping[str, str]]) -> str:
    return (
        "; ".join(
            f"{item['assumption']} — breaks if wrong: {item['breaks_if_wrong']}"
            for item in assumptions
        )
        or "none"
    )


def _code_review_lines(
    line: str,
    consolidated: _ReviewRound | None,
    legacy_record: Mapping[str, Any] | None,
) -> list[str]:
    lines = [f"- Code review: {line}"]
    if consolidated is not None:
        pos = _normalize_position(consolidated.meta["position"])
        if pos != "approve":
            objection = (
                consolidated.meta.get("strongest-objection", "").strip() or "none"
            )
            risks = "; ".join(consolidated.top_risks[:3]) or "none"
            lines += [
                f"  - Strongest objection: {objection}",
                f"  - Top-3 risks: {risks}",
            ]
    elif legacy_record is not None and legacy_record["position"] != "no-objection":
        lines += [
            f"  - Strongest objection: {legacy_record['strongest_objection']}",
            f"  - Assumptions: {_assumption_text(legacy_record['assumptions_introduced'])}",
            f"  - Simpler alternative: {legacy_record['simpler_alternative']}",
            f"  - Stranger test: {legacy_record['would_a_stranger_understand']} — "
            f"{legacy_record['stranger_missing']}",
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


def _principal_review_lines(root: Path, epic_dir: str) -> list[str]:
    completed = _completed_rounds(root, epic_dir, PRINCIPAL_REVIEW_LOG)
    if completed and "position" in completed[-1].meta:
        latest = completed[-1]
        pos = _normalize_position(latest.meta["position"])
        if pos in MERGED_POSITIONS:
            cli = latest.meta.get("cli", "").strip().strip("`").strip() or "unknown"
            family = _derive_family(root, latest.meta)
            sha = latest.meta.get("sha", "").strip().strip("`").strip()
            sha12 = sha[:12] if sha else "unknown"
            lines = [
                f"- Principal review: position={pos} provider={cli} "
                f"family={family} at {sha12}"
            ]
            if pos != "approve":
                objection = latest.meta.get("strongest-objection", "").strip() or "none"
                lines.append(f"  - Strongest objection: {objection}")
                if latest.top_risks:
                    lines.append(
                        f"  - Top-3 risks: {'; '.join(latest.top_risks[:3])}"
                    )
            return lines
    design = read_design_record(root, epic_dir)
    return [_design_pass_line(design)] if design is not None else []


def render_gate5_block(root: Path, epic_dir: str, base: str) -> list[str]:
    """The Gate 5 lines: Red-Team code/principal reviews, reason sentences, and LCD titles."""
    merge_base = _git(root, "merge-base", base, "HEAD").decode().strip()
    line, codes, _, consolidated, legacy_record = _review_outcome(
        root, epic_dir, merge_base
    )
    lines = [
        "**Red-Team Review**",
        *_code_review_lines(line, consolidated, legacy_record),
        *_principal_review_lines(root, epic_dir),
    ]
    for code in codes:
        sentence = REVIEW_REASON_SENTENCES.get(code)
        if sentence is not None:
            lines.append(f"- {sentence}")
    lcds = design_risks.parse_lcds(_hld_text(root, epic_dir))
    lines += ["", "**Least-Confident Decisions**"]
    lines += [f"- LCD-{lcd.number}: {lcd.title}" for lcd in lcds] or [
        "- not declared (legacy HLD)"
    ]
    return lines
