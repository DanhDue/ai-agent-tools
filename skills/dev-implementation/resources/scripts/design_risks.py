#!/usr/bin/env python3
"""Design-risk parsers, readiness rule R9 and the DESIGN_RISKS block.

An HLD names its change kind, its design model, three least-confident decisions and, for a
migration or refactor, the behaviour oracle that proves behaviour is unchanged. `evaluate`
turns that text and the task mirrors into R9 findings and the block that
`check_epic_readiness.py` prints before its `Result:` line.
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, cast

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _stack_lifecycle_registry as slr
import compute_execution_order as ceo
import task_contract as tc

KIT_ROOT = SCRIPTS_DIR.parents[3]
PERSONA_CONFIG_PATH = KIT_ROOT / "scripts" / "persona_config.py"
PROJECT_CHARTER_PATH = KIT_ROOT / "scripts" / "project_charter.py"
OBSERVATION_LOG_TOOLS_PATH = KIT_ROOT / "scripts" / "observation_log_tools.py"
CODE_IMPACT_PATH = (
    KIT_ROOT
    / "skills"
    / "impact-analysis"
    / "resources"
    / "scripts"
    / "check_code_impact.py"
)

CHANGE_KINDS = ("feature", "migration", "refactor")
ORACLE_KINDS = ("migration", "refactor")
LEGACY_NOTE = "legacy HLD — design-risk sections not required"
LEGACY_BLOCK = "DESIGN_RISKS: legacy"
ORACLE_FIELDS = (
    ("Oracle", "oracle"),
    ("Oracle tasks", "oracle tasks"),
    ("Pinned by", "pinned by"),
)

RiskFinding = tuple[str, str]

_BULLET = re.compile(r"^- \*\*([^*]+)\*\*:[ \t]*(.*)$")
_LCD_HEADING = re.compile(r"^### +LCD-(\d+):[ \t]*(.*?)\s*$")
_CODE_SPAN = re.compile(r"`([^`]+)`")
_TASK_FILE = re.compile(r"`([^`]+\.md)`|\]\(([^)\s]+\.md)\)")
_NONE = re.compile(r"^none\b", re.IGNORECASE)
_NONE_REASON = re.compile(r"^none\s*[—–-]+\s*\S", re.IGNORECASE)
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_COMMENT = re.compile(r" {0,3}<!--")


@dataclass(frozen=True)
class Lcd:
    number: int
    title: str
    assumption: str
    if_wrong: str
    tasks: tuple[str, ...]  # task stems; empty when "none — <reason>"


def prose_flags(lines: Sequence[str]) -> list[bool]:
    """Per line, True outside fenced code blocks and HTML comments, so an example is never read as a declaration.

    As in CommonMark, a fence or a comment opens only on a line indented by at most three spaces,
    and a backtick run followed by another backtick on the same line is an inline code span.
    """
    flags: list[bool] = []
    fence = ""
    in_comment = False
    for line in lines:
        marker = _FENCE.match(line)
        if in_comment:
            in_comment = "-->" not in line
            flags.append(False)
        elif fence:
            if (
                marker
                and marker.group(1)[0] == fence[0]
                and len(marker.group(1)) >= len(fence)
                and not marker.group(2).strip()
            ):
                fence = ""
            flags.append(False)
        elif marker and not (marker.group(1)[0] == "`" and "`" in marker.group(2)):
            fence = marker.group(1)
            flags.append(False)
        elif _COMMENT.match(line):
            in_comment = "-->" not in line.lstrip()[4:]
            flags.append(False)
        else:
            flags.append(True)
    return flags


def _prose_lines(hld_text: str) -> list[str]:
    """The lines of `hld_text`, with every line inside a fenced block or an HTML comment emptied."""
    lines = hld_text.splitlines()
    return [line if prose else "" for line, prose in zip(lines, prose_flags(lines))]


def _meta_value(hld_text: str, label: str) -> str | None:
    prose = "\n".join(_prose_lines(hld_text))
    match = re.search(rf"^- \*\*{label}\*\*:[ \t]*(.*)$", prose, re.MULTILINE)
    return match.group(1).replace("`", "").strip() if match else None


def parse_change_kind(hld_text: str) -> str | None:
    """The lower-case value of the `Change kind` Meta Data line; None when the line is absent."""
    value = _meta_value(hld_text, "Change kind")
    return value.lower() if value is not None else None


def parse_design_models(hld_text: str) -> list[str]:
    """The identifiers of the `Design model` Meta Data line; empty when absent or blank."""
    value = _meta_value(hld_text, "Design model") or ""
    return [token.strip() for token in value.split(",") if token.strip()]


def _section(hld_text: str, heading: str) -> list[str] | None:
    """The lines of `## <heading>` up to the next `## ` heading; None when it is absent."""
    lines = _prose_lines(hld_text)
    for index, line in enumerate(lines):
        if line.rstrip() == f"## {heading}":
            body: list[str] = []
            for following in lines[index + 1 :]:
                if following.startswith("## "):
                    break
                body.append(following)
            return body
    return None


def _bullets(lines: Iterable[str]) -> dict[str, str]:
    """`- **<Label>**: value` bullets by lower-case label; a value runs to the next bullet or heading."""
    values: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in lines:
        match = _BULLET.match(line)
        if match:
            current = [match.group(2)]
            values.setdefault(match.group(1).strip().lower(), current)
        elif line.startswith(("- ", "#")):
            current = None
        elif current is not None:
            current.append(line)
    return {
        label: " ".join(part.strip() for part in parts if part.strip())
        for label, parts in values.items()
    }


def _task_stems(value: str) -> tuple[str, ...]:
    """Task stems named by code spans or Markdown links; none for a `none — <reason>` value."""
    if _NONE.match(value.strip()):
        return ()
    names = (match.group(1) or match.group(2) for match in _TASK_FILE.finditer(value))
    return tuple(dict.fromkeys(Path(name).stem for name in names))


def _code_spans(value: str) -> list[str]:
    return [span.strip() for span in _CODE_SPAN.findall(value) if span.strip()]


@dataclass(frozen=True)
class _LcdBlock:
    number: int
    title: str
    fields: Mapping[str, str]


def _lcd_blocks(hld_text: str) -> list[_LcdBlock]:
    body = _section(hld_text, "Least-Confident Decisions") or []
    heads: list[tuple[int, str]] = []
    chunks: list[list[str]] = []
    for line in body:
        match = _LCD_HEADING.match(line)
        if match:
            heads.append((int(match.group(1)), match.group(2)))
            chunks.append([])
        elif line.startswith("#"):
            heads.append((0, ""))
            chunks.append([])
        elif chunks:
            chunks[-1].append(line)
    return [
        _LcdBlock(number, title, _bullets(chunk))
        for (number, title), chunk in zip(heads, chunks)
        if number
    ]


def parse_lcds(hld_text: str) -> list[Lcd]:
    """The `### LCD-<n>: <title>` entries of `## Least-Confident Decisions`, in document order."""
    return [
        Lcd(
            number=block.number,
            title=block.title,
            assumption=block.fields.get("assumption", ""),
            if_wrong=block.fields.get("if wrong", ""),
            tasks=_task_stems(block.fields.get("tasks", "")),
        )
        for block in _lcd_blocks(hld_text)
    ]


def parse_oracle(hld_text: str) -> dict[str, str] | None:
    """The fields of `## Behaviour Oracle` by label; None when the section is absent."""
    body = _section(hld_text, "Behaviour Oracle")
    if body is None:
        return None
    fields = _bullets(body)
    return {label: fields.get(key, "") for label, key in ORACLE_FIELDS}


def _strip_comment(value: str) -> str:
    quote = ""
    for index, char in enumerate(value):
        if quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char == "#":
            return value[:index].strip()
    return value.strip()


def _frontmatter(text: str) -> tuple[str, set[str]]:
    """`(review_tier, labels)` from task frontmatter: inline list, block list or one value."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return "", set()
    review_tier = ""
    labels: set[str] = set()
    in_labels = False
    for raw in lines[1:]:
        stripped = raw.strip()
        if stripped == "---":
            break
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("review_tier:"):
            in_labels = False
            review_tier = _strip_comment(stripped.split(":", 1)[1]).strip("'\"").lower()
        elif stripped.startswith("labels:"):
            value = _strip_comment(stripped.split(":", 1)[1])
            in_labels = not value
            inline = (
                value[1:-1].split(",")
                if value.startswith("[") and value.endswith("]")
                else [value]
            )
            labels.update(
                tok.strip().strip("'\"").lower()
                for tok in inline
                if tok.strip().strip("'\"")
            )
        elif in_labels and stripped.startswith("- "):
            labels.add(_strip_comment(stripped[2:]).strip("'\"").lower())
        elif not raw.startswith((" ", "\t")):
            in_labels = False
    return review_tier, labels


def _allowed_existing(text: str) -> list[str]:
    """`Allowed files` entries of a task that are not marked `(new)`, read by `task_contract.parse_allowed_files`."""
    return [entry.pattern for entry in tc.parse_allowed_files(text) if not entry.new]


_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


def tracked_files(root: Path) -> list[str]:
    """List tracked repository paths via `git ls-files -z`, raising `RuntimeError` on failure."""
    env: dict[str, str] | None = None
    if any(name in os.environ for name in _AMBIENT_GIT_VARS):
        env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    try:
        if env is None:
            done = subprocess.run(
                ["git", "-C", str(root), "ls-files", "-z"],
                capture_output=True,
                text=True,
                check=False,
            )
        else:
            done = subprocess.run(
                ["git", "-C", str(root), "ls-files", "-z"],
                capture_output=True,
                text=True,
                check=False,
                env=env,
            )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"cannot list tracked files: {exc}") from exc
    if done.returncode != 0:
        raw = (done.stderr or "").strip() or (done.stdout or "").strip()
        lines = [line.strip() for line in raw.splitlines() if line.strip()]
        detail = (
            lines[-1] if lines else f"git ls-files exited with code {done.returncode}"
        )
        raise RuntimeError(f"cannot list tracked files: {detail}")
    return [path for path in done.stdout.split("\0") if path]


def _tracked_files(root: Path) -> list[str]:
    try:
        return tracked_files(root)
    except RuntimeError:
        return []


def _resolve(entry: str, tracked: Sequence[str]) -> list[str]:
    """The tracked paths an `Allowed files` entry names, literally, as a directory or as a glob."""
    path = entry.removeprefix("./")
    if any(char in path for char in "*?["):
        matcher = project_charter_module().path_matches
        return [name for name in tracked if matcher(path, name)]
    prefix = path.rstrip("/") + "/"
    return [name for name in tracked if name == path or name.startswith(prefix)]


def _production_files(
    root: Path, mirrors: Mapping[str, str], tracked: Sequence[str]
) -> dict[str, list[str]]:
    """Per task, the tracked files classified as production by the charter that it may edit."""
    project_charter = project_charter_module()
    charter = project_charter.load_charter(root)
    test_globs = slr.test_path_globs(root)
    files: dict[str, list[str]] = {}
    for stem, text in mirrors.items():
        found = {
            name
            for entry in _allowed_existing(text)
            for name in _resolve(entry, tracked)
            if project_charter.is_production_path(
                name, charter, lambda path: slr.is_test_path(path, test_globs)
            )
        }
        files[stem] = sorted(found)
    return files


def _blocked_by(mirrors: Mapping[str, str]) -> dict[str, set[str]] | None:
    """Transitive blockers per task; None when the dependency graph has a cycle."""
    direct = {
        stem: set(ceo.parse_blockers(ceo.parse_dependencies_section(text)))
        for stem, text in mirrors.items()
    }
    closure: dict[str, set[str]] = {}
    for stem, blockers in direct.items():
        seen: set[str] = set()
        pending = list(blockers)
        while pending:
            current = pending.pop()
            if current not in seen:
                seen.add(current)
                pending.extend(direct.get(current, ()))
        closure[stem] = seen
    if any(stem in seen for stem, seen in closure.items()):
        return None
    return closure


def _kind_findings(kind: str | None) -> list[RiskFinding]:
    if kind is None:
        return [("FAIL", 'Meta Data line "- **Change kind**:" is missing')]
    if kind not in CHANGE_KINDS:
        return [
            ("FAIL", f"Change kind '{kind}' is not one of {', '.join(CHANGE_KINDS)}")
        ]
    return []


def _model_findings(
    identifiers: Sequence[str], models: Mapping[str, Any]
) -> list[RiskFinding]:
    if not identifiers:
        return [("FAIL", 'Meta Data line "- **Design model**:" is missing')]
    family_for = persona_config_module().model_family_for
    return [
        ("FAIL", f"Design model '{identifier}' maps to no model family")
        for identifier in identifiers
        if family_for(identifier, models) is None
    ]


def _entry_findings(block: _LcdBlock, mirrors: Mapping[str, str]) -> list[RiskFinding]:
    number = block.number
    findings: list[RiskFinding] = []
    for label, key in (("Assumption", "assumption"), ("If wrong", "if wrong")):
        if not block.fields.get(key):
            findings.append(("FAIL", f"LCD-{number}: field '{label}' is empty"))
    value = block.fields.get("tasks", "")
    stems = _task_stems(value)
    if not stems and not _NONE_REASON.match(value.strip()):
        findings.append(("FAIL", f"LCD-{number}: field 'Tasks' is empty"))
    token = re.compile(rf"(?<![A-Za-z0-9_])LCD-{number}(?![0-9])")
    for stem in stems:
        text = mirrors.get(stem)
        if text is None:
            findings.append(("FAIL", f"LCD-{number}: task {stem} does not exist"))
            continue
        if _frontmatter(text)[0] != "full":
            findings.append(
                ("FAIL", f'LCD-{number}: task {stem} is not review_tier "full"')
            )
        if not token.search(text):
            findings.append(
                ("FAIL", f"LCD-{number}: task {stem} does not mention LCD-{number}")
            )
    return findings


def _lcd_findings(hld_text: str, mirrors: Mapping[str, str]) -> list[RiskFinding]:
    blocks = _lcd_blocks(hld_text)
    numbers = [block.number for block in blocks]
    findings: list[RiskFinding] = []
    if numbers != [1, 2, 3]:
        found = ", ".join(f"LCD-{n}" for n in numbers) or "none"
        findings.append(
            (
                "FAIL",
                "Least-Confident Decisions must hold exactly LCD-1, LCD-2, LCD-3 "
                f"(found: {found})",
            )
        )
    for block in blocks:
        findings.extend(_entry_findings(block, mirrors))
    return findings


def _pinned_findings(paths: Sequence[str], tracked: Sequence[str]) -> list[RiskFinding]:
    known = set(tracked)
    findings: list[RiskFinding] = []
    for path in paths:
        name = path.removeprefix("./")
        prefix = name.rstrip("/") + "/"
        if name not in known and not any(item.startswith(prefix) for item in tracked):
            findings.append(
                ("FAIL", f"Behaviour Oracle: pinned path {path} does not exist")
            )
    return findings


def _oracle_task_findings(
    stems: Sequence[str], mirrors: Mapping[str, str]
) -> list[RiskFinding]:
    findings: list[RiskFinding] = []
    for stem in stems:
        if stem not in mirrors:
            findings.append(("FAIL", f"Behaviour Oracle: task {stem} does not exist"))
        elif "oracle" not in _frontmatter(mirrors[stem])[1]:
            findings.append(
                ("FAIL", f"Behaviour Oracle: task {stem} lacks the label 'oracle'")
            )
    return findings


def _ordering_findings(
    oracle_stems: Sequence[str],
    mirrors: Mapping[str, str],
    production: Mapping[str, Sequence[str]],
) -> list[RiskFinding]:
    closure = _blocked_by(mirrors)
    if closure is None or not oracle_stems:
        return []
    return [
        (
            "FAIL",
            f"{stem} edits existing production code and is not blocked by "
            f"oracle task {oracle}",
        )
        for stem in mirrors
        if stem not in oracle_stems and production.get(stem)
        for oracle in oracle_stems
        if oracle not in closure[stem]
    ]


def _oracle_findings(
    kind: str,
    hld_text: str,
    mirrors: Mapping[str, str],
    production: Mapping[str, Sequence[str]],
    tracked: Sequence[str],
) -> tuple[list[RiskFinding], str]:
    """The oracle findings of a migration or refactor and the `oracle=` value of the block."""
    oracle = parse_oracle(hld_text)
    if oracle is None:
        return [
            ("FAIL", f"Behaviour Oracle section is missing for a {kind} epic")
        ], "n/a"
    pinned = _code_spans(oracle["Pinned by"])
    stems = _task_stems(oracle["Oracle tasks"])
    existing_suite = bool(_NONE.match(oracle["Oracle tasks"].strip()))
    empty = {
        "Oracle": not oracle["Oracle"],
        "Oracle tasks": not stems and not existing_suite,
        "Pinned by": not pinned,
    }
    findings: list[RiskFinding] = [
        ("FAIL", f"Behaviour Oracle: field '{label}' is empty")
        for label, _ in ORACLE_FIELDS
        if empty[label]
    ]
    findings += _oracle_task_findings(stems, mirrors)
    if existing_suite:
        findings += _pinned_findings(pinned, tracked)
    findings += _ordering_findings(stems, mirrors, production)
    return findings, "existing-suite" if existing_suite else ",".join(stems)


def _load_module(path: Path, alias: str) -> ModuleType:
    """Import `path` once under `alias`, reusing a module of the same file already imported."""
    target = path.resolve()
    for name in (path.stem, alias):
        cached = sys.modules.get(name)
        if (
            cached is not None
            and Path(getattr(cached, "__file__", None) or "").resolve() == target
        ):
            return cached
    spec = importlib.util.spec_from_file_location(alias, target)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {target}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[alias] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[alias]
        raise
    return module


def persona_config_module() -> ModuleType:
    """`scripts/persona_config.py` of the kit, loaded by path."""
    return _load_module(PERSONA_CONFIG_PATH, "_dtrp_persona_config")


def project_charter_module() -> ModuleType:
    """`scripts/project_charter.py` of the kit, loaded by path."""
    return _load_module(PROJECT_CHARTER_PATH, "_pcb_project_charter")


def observation_log_module() -> ModuleType:
    """`scripts/observation_log_tools.py` of the kit, loaded by path."""
    return _load_module(OBSERVATION_LOG_TOOLS_PATH, "_ocl_observation_log_tools")


DOC_SUFFIXES: tuple[str, ...] = cast(
    "tuple[str, ...]", project_charter_module().DOC_SUFFIXES
)


def load_find_paired_test() -> Callable[[Path, Path], Path | None]:
    """`find_paired_test` of `check_code_impact.py`, loaded by path."""
    module = _load_module(CODE_IMPACT_PATH, "_dtrp_check_code_impact")
    return cast("Callable[[Path, Path], Path | None]", module.find_paired_test)


def _unpinned(
    root: Path, production: Mapping[str, Sequence[str]]
) -> tuple[list[RiskFinding], str]:
    """One WARN per existing production file with no paired test, and the `unpinned=` value."""
    files = sorted({name for names in production.values() for name in names})
    try:
        find_paired_test = load_find_paired_test()
        missing = [
            name for name in files if find_paired_test(root, root / name) is None
        ]
    except Exception:
        # the helper is optional: any load or call failure degrades to a warning
        return [("WARN", "unpinned list unavailable")], "?"
    return [("WARN", f"unpinned: {name}") for name in missing], str(len(missing))


def _block(
    kind: str,
    identifiers: Sequence[str],
    lcds: Sequence[Lcd],
    oracle: str,
    unpinned: str,
) -> list[str]:
    head = (
        f"DESIGN_RISKS: kind={kind} design_model={','.join(identifiers)} "
        f"lcd={len(lcds)} oracle={oracle} unpinned={unpinned}"
    )
    return [head] + [
        f"LCD-{lcd.number}: {lcd.title} [{', '.join(lcd.tasks) or 'none'}]"
        for lcd in lcds
    ]


def evaluate(
    root: Path,
    hld_text: str,
    tasks: Mapping[Path, str],
    *,
    packaged: bool,
    models: Mapping[str, Any],
) -> tuple[list[RiskFinding], list[str]]:
    """R9 findings `(severity, message)` and the DESIGN_RISKS block, empty when a finding is FAIL."""
    kind = parse_change_kind(hld_text)
    if kind is None and packaged:
        return [("NOTE", LEGACY_NOTE)], [LEGACY_BLOCK]
    mirrors = {path.stem: text for path, text in tasks.items()}
    identifiers = parse_design_models(hld_text)
    findings = (
        _kind_findings(kind)
        + _model_findings(identifiers, models)
        + _lcd_findings(hld_text, mirrors)
    )
    oracle, unpinned = "n/a", "n/a"
    if kind in ORACLE_KINDS:
        tracked = _tracked_files(root)
        project_charter = project_charter_module()
        try:
            production = _production_files(root, mirrors, tracked)
        except project_charter.CharterError as error:
            findings.append(("FAIL", f"charter: {error}"))
        else:
            oracle_findings, oracle = _oracle_findings(
                kind, hld_text, mirrors, production, tracked
            )
            code_production = {
                stem: [
                    name for name in names if not name.lower().endswith(DOC_SUFFIXES)
                ]
                for stem, names in production.items()
            }
            unpinned_findings, unpinned = _unpinned(root, code_production)
            findings += oracle_findings + unpinned_findings
    if kind is None or any(severity == "FAIL" for severity, _ in findings):
        return findings, []
    return findings, _block(kind, identifiers, parse_lcds(hld_text), oracle, unpinned)
