#!/usr/bin/env python3
"""Gate 4 audit of an epic branch: check every done task's evidence and disclose every change to a grader.

Usage:
  audit_epic.py --epic-dir <epic_dir> --base <base_ref> [--require-proof] [--critic-not-due | --review-not-due]

The report is printed; the verdict is also written to build/quality/epic_audit.json. The last two lines are
HUMAN_READ_REQUIRED: and EPIC_AUDIT:. The OBSERVATIONS_ADDRESSED: line, printed directly before Result:, reports the
HLD's Observations Addressed table and never changes the result. The Red-Team Review section and its reason codes
inform Gate 5 and never change the result or the exit code; --critic-not-due / --review-not-due is for the
Pre-Review Gate and the fact gathering of review rounds, before the code stops changing.
Exit codes: 0 nothing fails; 1 missing evidence, a row that is not PASS, an unauthorised protected change outside
.devtool/, an unauthorised change to a pre-existing test or, in enforce mode, a failed negative proof
(--require-proof); 2 usage error (unknown base, no epic).
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import hashlib
import importlib
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent


def _module_origin_matches(mod: Any, target: Path) -> bool:
    mod_file = getattr(mod, "__file__", None)
    if not isinstance(mod_file, str) or not mod_file:
        return False
    try:
        return Path(mod_file).resolve() == target.resolve()
    except OSError:
        return False


def _load_module_from_path(
    name: str,
    module_path: Path,
    *,
    search_dirs: Sequence[Path] = (),
) -> Any:
    resolved = module_path.resolve()
    if not resolved.is_file():
        raise ModuleNotFoundError(f"No module named {name!r}", name=name)
    existing = sys.modules.get(name)
    if existing is not None and _module_origin_matches(existing, resolved):
        return existing
    added_dirs: list[str] = []
    for candidate_dir in (resolved.parent, *search_dirs):
        dir_str = str(candidate_dir.resolve())
        if dir_str not in sys.path:
            sys.path.insert(0, dir_str)
            added_dirs.append(dir_str)
    try:
        spec = importlib.util.spec_from_file_location(name, resolved)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load module {name!r} from {resolved}")
        mod = importlib.util.module_from_spec(spec)
        prev = sys.modules.get(name)
        sys.modules[name] = mod
        try:
            spec.loader.exec_module(mod)
        except Exception:
            if prev is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = prev
            raise
        return mod
    finally:
        for dir_str in reversed(added_dirs):
            while dir_str in sys.path:
                sys.path.remove(dir_str)


_ed: Any = _load_module_from_path("_epic_docs", _SCRIPTS_DIR / "_epic_docs.py")
is_task_markdown: Any = _ed.is_task_markdown
resolve_epic_doc_at: Any = _ed.resolve_epic_doc_at

_load_module_from_path(
    "_stack_lifecycle_registry", _SCRIPTS_DIR / "_stack_lifecycle_registry.py"
)
_load_module_from_path("result_reports", _SCRIPTS_DIR / "result_reports.py")
cb: Any = _load_module_from_path(
    "check_bdd_traceability", _SCRIPTS_DIR / "check_bdd_traceability.py"
)
tc: Any = _load_module_from_path("task_contract", _SCRIPTS_DIR / "task_contract.py")
rtc: Any = _load_module_from_path(
    "run_task_checks", _SCRIPTS_DIR / "run_task_checks.py"
)
design_risks: Any = _load_module_from_path(
    "design_risks", _SCRIPTS_DIR / "design_risks.py"
)

COVERS_LINE: Any = cb.COVERS_LINE
scenario_ids: Any = cb.scenario_ids

DIFF_PLAIN: tuple[str, ...] = tc.DIFF_PLAIN
DOD_REFERENCE: Any = tc.DOD_REFERENCE
EXCLUDE_DEVTOOL: str = tc.EXCLUDE_DEVTOOL
ContractError: type[Exception] = tc.ContractError
dod_bullets: Any = tc.dod_bullets
existing_test_modifications: Any = tc.existing_test_modifications
git_run: Any = tc.git_run
integrity_mode: Any = tc.integrity_mode
parse_allowed_files: Any = tc.parse_allowed_files
parse_protected_paths: Any = tc.parse_protected_paths
parse_verification: Any = tc.parse_verification
path_matches: Any = tc.path_matches
program_of: Any = tc.program_of
red_command_could_not_run: Any = tc.red_command_could_not_run
row_problems: Any = tc.row_problems
section: Any = tc.section

validate_pytest_red: Any = rtc.validate_pytest_red

STATUS = re.compile(r"""^status:\s*["'`]?([\w-]+)["'`]?\s*(?:#.*)?$""", re.MULTILINE)
GRADER_LINES = ("Protected paths:", "Integration results:", "Integration results (")
PROOF_RECEIPT = Path("build/quality/negative_proof.json")
AUDIT_RECEIPT = Path("build/quality/epic_audit.json")
PROOF_ROW_KEYS = ("task", "row", "status", "detail")
DOC_SUFFIXES = (".md", ".mdx", ".rst", ".txt", ".adoc")
RED_UNRUNNABLE = "RED command could not run"


@dataclass(frozen=True)
class Commit:
    sha: str
    short: str
    title: str
    paths: tuple[str, ...]


def git_lines(root: Path, *args: str) -> list[str]:
    return [
        str(line)
        for line in git_run(root, *args).decode("utf-8", "replace").splitlines()
    ]


def show(root: Path, rev: str, path: str) -> str | None:
    try:
        return str(git_run(root, "show", f"{rev}:{path}").decode("utf-8"))
    except ContractError:
        return None


def _show_bytes(root: Path, rev: str, path: str) -> bytes | None:
    try:
        return bytes(git_run(root, "show", f"{rev}:{path}"))
    except ContractError:
        return None


def status_of(text: str) -> str | None:
    """The frontmatter status, quoted or not, with any trailing comment dropped."""
    head = re.match(r"---\n(.*?)\n---", text, re.DOTALL)
    found = STATUS.search(head.group(1)) if head else None
    return str(found.group(1)) if found else None


def marked_done(root: Path, mirror: str, text: str) -> bool:
    """True when the mirror or the task's features copy at HEAD says done."""
    stem = Path(mirror).stem
    copies = [text] + [
        show(root, "HEAD", f".devtool/features/{folder}{stem}.md") or ""
        for folder in ("", "done/")
    ]
    return any(status_of(copy) == "done" for copy in copies)


def patch_id(root: Path, commit: str) -> str | None:
    diff = git_run(
        root, "diff", *DIFF_PLAIN, f"{commit}^", commit, "--", ".", EXCLUDE_DEVTOOL
    )
    found = (
        git_run(root, "patch-id", "--stable", stdin=diff).decode().split()
        if diff
        else []
    )
    return found[0] if found else None


def load_commits(root: Path, base: str) -> list[Commit]:
    commits: list[Commit] = []
    for line in git_lines(
        root, "log", "--reverse", "--format=%H%x09%h%x09%s", f"{base}..HEAD"
    ):
        sha, short, title = line.split("\t", 2)
        paths = git_run(
            root, "diff-tree", "--no-commit-id", "--name-only", "-r", "-z", sha
        )
        commits.append(
            Commit(
                sha,
                short,
                title,
                tuple(p for p in paths.decode("utf-8", "replace").split("\0") if p),
            )
        )
    return commits


def well_formed(data: object) -> bool:
    runs = data.get("runs") if isinstance(data, dict) else None
    return isinstance(runs, dict) and all(
        isinstance(run, dict)
        and isinstance(run.get("rows"), list)
        and all(
            isinstance(r, dict) and "id" in r and "outcome" in r for r in run["rows"]
        )
        for run in runs.values()
    )


def audit_evidence(
    root: Path, epic_path: str, base: str, stem: str, text: str
) -> tuple[list[str], bool]:
    evidence_path = f"{epic_path}/evidence/{stem}.json"
    raw = show(root, "HEAD", evidence_path)
    if raw is None:
        return [f"{stem}: missing evidence"], True
    try:
        data = json.loads(raw)
        rows, red_na = parse_verification(text)
    except ValueError:
        return [f"{stem}: malformed evidence"], True
    except ContractError as error:
        return [f"{stem}: task table unreadable ({error})"], True
    if not well_formed(data):
        return [f"{stem}: malformed evidence"], True
    runs = data["runs"]
    needed = (
        ["verify"]
        + (["red"] if red_na is None and any(r.phase == "RED" for r in rows) else [])
        + (["measure"] if any(r.phase == "MEASURE" for r in rows) else [])
    )
    absent = [
        f"{stem}: missing evidence ({kind} run)" for kind in needed if kind not in runs
    ]
    if absent:
        return absent, True
    try:
        problems = [f"{stem}: {p}" for p in row_problems(rows, runs)]
    except (KeyError, TypeError):
        return [f"{stem}: malformed evidence"], True
    problems += [
        f"{stem}: row {record['id']} not PASS"
        for run in runs.values()
        for record in run["rows"]
        if record["outcome"] != "PASS"
    ]

    has_measure = any(r.phase == "MEASURE" for r in rows)
    evidence_entries = tc.parse_evidence_files(text)
    if has_measure and "measure" in runs:
        m_run = runs["measure"]
        if m_run.get("passed") is not True:
            problems.append(f"{stem}: measure run did not pass")
        measure_digests = m_run.get("evidence_digests", {})
        verify_digests = runs.get("verify", {}).get("evidence_digests", {})
        for entry in evidence_entries:
            raw_ev = _show_bytes(root, "HEAD", entry.pattern)
            if raw_ev is None or not raw_ev.strip():
                problems.append(
                    f"{stem}: evidence file {entry.pattern} missing or digest mismatch"
                )
            else:
                expected_digests = verify_digests if entry.derived else measure_digests
                digest = hashlib.sha256(raw_ev).hexdigest()
                if digest != expected_digests.get(entry.pattern):
                    problems.append(
                        f"{stem}: evidence file {entry.pattern} missing or digest mismatch"
                    )
    elif any(entry.derived for entry in evidence_entries):
        verify_digests = runs.get("verify", {}).get("evidence_digests", {})
        for entry in evidence_entries:
            if not entry.derived:
                continue
            raw_ev = _show_bytes(root, "HEAD", entry.pattern)
            if raw_ev is None or not raw_ev.strip():
                problems.append(
                    f"{stem}: evidence file {entry.pattern} missing or digest mismatch"
                )
            else:
                digest = hashlib.sha256(raw_ev).hexdigest()
                if digest != verify_digests.get(entry.pattern):
                    problems.append(
                        f"{stem}: evidence file {entry.pattern} missing or digest mismatch"
                    )

    # Re-audit pytest RED evidence semantics
    if "red" in runs and isinstance(runs["red"].get("rows"), list):
        for record in runs["red"]["rows"]:
            cmd = record.get("command", "")
            code = record.get("exit")
            out_tail_val = record.get("output_tail", [])
            out_tail = (
                "\n".join(out_tail_val)
                if isinstance(out_tail_val, list)
                else str(out_tail_val)
            )
            err = validate_pytest_red(cmd, code, out_tail)
            if err:
                problems.append(f"{stem}: row {record['id']} {err}")
            if red_command_could_not_run(code):
                problems.append(
                    f"{stem} {record['id']}: {RED_UNRUNNABLE} (exit {code})"
                )

    if tc.unchecked_dod_bullets(text):
        problems.append(
            f"{stem}: Definition of Done contains unchecked '- [ ]' item(s)"
        )

    commit = next(
        iter(
            git_lines(
                root, "log", "-1", "--format=%H", f"{base}..HEAD", "--", evidence_path
            )
        ),
        None,
    )
    verify_patch_id = runs["verify"].get("patch_id")
    if commit:
        commit_patch_id = patch_id(root, commit)
        if (
            verify_patch_id is None
            and has_measure
            and runs.get("measure", {}).get("passed") is True
            and evidence_entries
        ):
            if commit_patch_id is not None:
                return problems + [f"{stem}: patch changed after verify"], bool(
                    problems
                )
        elif commit_patch_id != verify_patch_id:
            return problems + [f"{stem}: patch changed after verify"], bool(problems)
    return problems or [f"{stem}: PASS"], bool(problems)


def audit_load_failures(
    root: Path, epic_path: str, stems: Sequence[str]
) -> list[tuple[str, list[str]]]:
    """The section `RED by load failure` over the evidence at HEAD; none without a marked row.

    It only informs: it changes no result and gives no reason for a human read.
    """
    tasks: list[str] = []
    marked = total = 0
    for stem in stems:
        try:
            data = json.loads(
                show(root, "HEAD", f"{epic_path}/evidence/{stem}.json") or ""
            )
        except ValueError:  # `audit_evidence` reports missing and malformed evidence
            continue
        if not well_formed(data) or "red" not in data["runs"]:
            continue
        rows = data["runs"]["red"]["rows"]
        ids = rtc.load_failure_rows(rows)
        total += len(rows)
        marked += len(ids)
        if ids:
            tasks.append(f"{stem}: {', '.join(ids)}")
    if not marked:
        return []
    first = (
        f"{marked} of {total} rows: weak evidence, not equal to a failed assertion; a test "
        "file did not load, so the run does not show that each scenario fails"
    )
    return [("RED by load failure", [first, *tasks])]


def audit_protected(
    root: Path, epic_path: str, commits: list[Commit], texts: dict[str, str]
) -> tuple[list[str], bool]:
    hld_at_head = resolve_epic_doc_at(root, "HEAD", epic_path, Path(epic_path).name)
    explicit = parse_protected_paths(
        (show(root, "HEAD", hld_at_head) if hld_at_head else None) or ""
    )
    programs: set[str] = set()
    allowed: set[str] = set()
    for text in texts.values():
        allowed.update(entry.pattern for entry in parse_allowed_files(text))
        try:
            programs.update(
                p
                for p in (
                    program_of(row.command, root) for row in parse_verification(text)[0]
                )
                if p
            )
        except ContractError:
            continue
    items: list[str] = []
    failed = False
    for commit in commits:
        for path in commit.paths:
            if path not in programs and not any(
                path_matches(pattern, path) for pattern in explicit
            ):
                continue
            unauthorised = not path.startswith(".devtool/") and path not in allowed
            items.append(
                f"{commit.short} {path}" + (" — unauthorised" if unauthorised else "")
            )
            failed = failed or unauthorised
    return items, failed


def grader_text(text: str) -> list[str]:
    covers = [line for line in text.splitlines() if COVERS_LINE.match(line)]
    allowed = [
        f"`{entry.pattern}`"
        + (" (new)" if entry.new else "")
        + (" (delete)" if entry.delete else "")
        + (f" (amend) — {entry.reason}" if entry.amend else "")
        for entry in parse_allowed_files(text)
    ]
    dod_lines = (
        tc.normalize_dod_for_tamper(section(text, "Definition of Done")) or ""
    ).splitlines()
    return (
        ["# Verification"]
        + (section(text, "Verification") or "").splitlines()
        + ["# Definition of Done"]
        + dod_lines
        + ["# Allowed files"]
        + allowed
        + ["# Covers"]
        + covers
    )


def scenario_ids_at(root: Path, rev: str, path: str) -> set[str]:
    text = show(root, rev, path)
    if text is None:
        return set()
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "scenarios.md"
        copy.write_text(text, encoding="utf-8")
        return set(scenario_ids(copy)[0])


def audit_amendments(
    root: Path, epic_path: str, base: str, texts: dict[str, str]
) -> list[str]:
    items: list[str] = []
    for path, text in texts.items():
        created = git_lines(root, "log", "--diff-filter=A", "--format=%H", "--", path)
        original = show(root, created[-1], path) if created else None
        if original is None or grader_text(original) == grader_text(text):
            continue
        diff = difflib.unified_diff(
            grader_text(original),
            grader_text(text),
            f"{Path(path).stem} at creation",
            f"{Path(path).stem} at HEAD",
            lineterm="",
            n=1,
        )
        since = git_lines(
            root, "log", "--format=%h %s", f"{created[-1]}..HEAD", "--", path
        )
        items.append(
            "\n  ".join(
                [
                    f"{Path(path).stem}: amended since creation",
                    *diff,
                    *(f"changed by {entry}" for entry in since),
                ]
            )
        )
    before_scenarios = resolve_epic_doc_at(root, base, epic_path, "bdd_scenarios")
    after_scenarios = resolve_epic_doc_at(root, "HEAD", epic_path, "bdd_scenarios")
    before = (
        scenario_ids_at(root, base, before_scenarios) if before_scenarios else set()
    )
    after = scenario_ids_at(root, "HEAD", after_scenarios) if after_scenarios else set()
    items += [f"scenario {i} added" for i in sorted(after - before)]
    items += [f"scenario {i} removed" for i in sorted(before - after)]
    return items + hld_amendments(root, epic_path, base)


def hld_amendments(root: Path, epic_path: str, base: str) -> list[str]:
    """The HLD's Protected paths: and Integration results: lines, diffed between <base> and HEAD."""
    stem = Path(epic_path).name
    hld_by_rev = {
        rev: resolve_epic_doc_at(root, rev, epic_path, stem) for rev in (base, "HEAD")
    }
    lines = {
        rev: [
            line
            for line in ((show(root, rev, path) if path else None) or "").splitlines()
            if line.startswith(GRADER_LINES)
        ]
        for rev, path in hld_by_rev.items()
    }
    if lines[base] == lines["HEAD"]:
        return []
    base_hld = hld_by_rev[base]
    head_hld = hld_by_rev["HEAD"]
    base_name = Path(base_hld).name if base_hld is not None else f"{stem}.md"
    head_name = Path(head_hld).name if head_hld is not None else f"{stem}.md"
    diff = difflib.unified_diff(
        lines[base],
        lines["HEAD"],
        f"{base_name} at base",
        f"{head_name} at HEAD",
        lineterm="",
        n=0,
    )
    paths_for_log = sorted({p for p in hld_by_rev.values() if p})
    since = (
        git_lines(root, "log", "--format=%h %s", f"{base}..HEAD", "--", *paths_for_log)
        if paths_for_log
        else []
    )
    return [
        "\n  ".join(
            [
                f"{head_name}: Protected paths or Integration results changed since base",
                *diff,
                *(f"changed by {entry}" for entry in since),
            ]
        )
    ]


def audit_anti_stub(root: Path) -> tuple[list[str], bool]:
    """Fail when production files under src/ at HEAD contain _stub functions, NotImplementedError, or # STUB."""
    if not git_lines(root, "ls-tree", "-r", "--name-only", "HEAD", "--", "src/"):
        return [], False
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "grep",
            "-n",
            "-E",
            r"def .+_stub\(|raise NotImplementedError|# STUB",
            "HEAD",
            "--",
            "src/",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    items = [
        line.removeprefix("HEAD:") for line in proc.stdout.splitlines() if line.strip()
    ]
    return items, bool(items)


def audit_existing_tests(
    root: Path, merge_base: str, texts: dict[str, str]
) -> tuple[list[str], bool]:
    """Every pre-existing test the epic changes, deletes or renames, and the task bullet that authorises it."""
    authorised: dict[str, tuple[str, str]] = {}
    for path, text in sorted(texts.items()):
        for entry in parse_allowed_files(text):
            if entry.amend:
                authorised.setdefault(entry.pattern, (Path(path).stem, entry.reason))
    items: list[str] = []
    failed = False
    for change in existing_test_modifications(root, merge_base, "HEAD"):
        if change.path in authorised:
            stem, reason = authorised[change.path]
            seen = (
                f"base lines {change.base_lines}" if change.base_lines else change.kind
            )
            items.append(
                f"{change.path} — amended, authorised by {stem}: {reason} ({seen})"
            )
        else:
            items.append(f"{change.path} — unauthorised ({change.kind})")
            failed = True
    return items, failed


def read_proof_receipt(root: Path) -> dict[str, Any] | None:
    """The negative-proof receipt, or None when it is absent, not JSON or does not have the shape of a receipt."""
    try:
        data = json.loads((root / PROOF_RECEIPT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    rows = data.get("rows") if isinstance(data, dict) else None
    shaped = (
        isinstance(rows, list)
        and isinstance(data.get("revert_set", []), list)
        and all(
            isinstance(row, dict) and all(key in row for key in PROOF_ROW_KEYS)
            for row in rows
        )
    )
    return data if shaped else None


def code_tree_fingerprint(root: Path) -> str:
    quality_scripts = (
        Path(__file__).resolve().parents[3] / "quality_check" / "resources" / "scripts"
    )
    mod: Any = _load_module_from_path(
        "verify_polyglot_registry", quality_scripts / "verify_polyglot_registry.py"
    )
    return str(mod.compute_code_tree_fingerprint(root))


def stale_binding(
    root: Path, epic_dir: str, merge_base: str, receipt: dict[str, Any]
) -> str | None:
    """The first receipt key that no longer matches the code tree, the merge base or the rows under proof."""
    proof: Any = _load_module_from_path(
        "prove_epic_tests", _SCRIPTS_DIR / "prove_epic_tests.py"
    )  # imported late: it imports this module
    try:
        digest: str | None = proof.rows_digest(proof.collect_units(root, epic_dir))
    except ContractError:
        digest = None
    current = (
        ("code_tree_sha", code_tree_fingerprint(root)),
        ("merge_base_sha", merge_base),
        ("rows_digest", digest),
    )
    return next((key for key, value in current if receipt.get(key) != value), None)


def audit_negative_proof(
    root: Path,
    epic_dir: str,
    merge_base: str,
    receipt: dict[str, Any] | None,
    require_proof: bool,
) -> tuple[list[str], bool]:
    """The proof receipt as report items; the flag is True when enforce mode must fail the audit on them."""
    if receipt is None:
        return (["missing receipt"], True) if require_proof else (["not run"], False)
    stale = stale_binding(root, epic_dir, merge_base, receipt)
    if stale:
        return [f"stale receipt ({stale})"], require_proof
    proof: Any = _load_module_from_path(
        "prove_epic_tests", _SCRIPTS_DIR / "prove_epic_tests.py"
    )
    items = [f"status={receipt.get('status')} mode={receipt.get('mode')}"]
    items += [
        proof.row_line(row) for row in receipt["rows"] if row["status"] != "PROVEN"
    ]
    return items, require_proof and receipt.get("status") != "PASS"


def task_paths(commits: list[Commit], epic_path: str, stem: str) -> set[str]:
    """The paths of the commits that record evidence for one task."""
    evidence_path = f"{epic_path}/evidence/{stem}.json"
    return {
        path
        for commit in commits
        if evidence_path in commit.paths
        for path in commit.paths
    }


def unproven_production_change(
    receipt: dict[str, Any] | None, commits: list[Commit], epic_path: str
) -> bool:
    """An UNPROVABLE row, or an EXEMPT task whose own commits changed a non-documentation path of the revert set."""
    if receipt is None:
        return False
    rows = receipt["rows"]
    revert_set = set(receipt.get("revert_set", []))
    exempt = {row["task"] for row in rows if row["status"] == "EXEMPT"}
    return any(row["status"] == "UNPROVABLE" for row in rows) or any(
        path in revert_set and not path.endswith(DOC_SUFFIXES)
        for stem in exempt
        for path in task_paths(commits, epic_path, stem)
    )


def out_of_scope_fix(
    commits: list[Commit], task_commits: set[str], texts: dict[str, str]
) -> bool:
    """A commit outside the task commits changed a path outside .devtool/ that no task may touch."""
    patterns = [
        entry.pattern for text in texts.values() for entry in parse_allowed_files(text)
    ]
    return any(
        not path.startswith(".devtool/")
        and not any(path_matches(pattern, path) for pattern in patterns)
        for commit in commits
        if commit.sha not in task_commits
        for path in commit.paths
    )


def human_read_reasons(
    existing: list[str],
    protected: list[str],
    unproven: bool,
    out_of_scope: bool,
    report_only_failure: bool,
) -> list[str]:
    """The reason codes of the human-read flag, in the order the contract fixes."""
    triggers = (
        ("existing-tests-amended", bool(existing)),
        (
            "protected-paths-changed",
            any(
                not item.split(" ", 1)[1].startswith(".devtool/") for item in protected
            ),
        ),
        ("unproven-production-change", unproven),
        ("out-of-scope-fix", out_of_scope),
        ("integrity-report-mode", report_only_failure),
    )
    return [code for code, hit in triggers if hit]


def _classify_outside_commits(
    commits: Sequence[Commit], epic_path: str
) -> tuple[set[str], list[Commit]]:
    task_commits = {
        c.sha
        for c in commits
        if any(p.startswith(f"{epic_path}/evidence/") for p in c.paths)
    }
    outside_commits = [
        c
        for c in commits
        if c.sha not in task_commits
        and any(not p.startswith(".devtool/") for p in c.paths)
    ]
    return task_commits, outside_commits


def commits_outside_tasks(root: Path, epic_dir: str, base: str) -> list[dict[str, str]]:
    """Non-task commits since `base` touching any path outside `.devtool/`."""
    epic_path = f".devtool/epic/{epic_dir}"
    commits = load_commits(root, base)
    _, outside_commits = _classify_outside_commits(commits, epic_path)
    return [{"sha": c.sha, "short": c.short, "title": c.title} for c in outside_commits]


def build_audit(
    root: Path, epic_dir: str, base: str, *, require_proof: bool = False
) -> tuple[list[tuple[str, list[str]]], bool, list[str]]:
    epic_path = f".devtool/epic/{epic_dir}"
    mirrors = [
        p
        for p in git_lines(
            root, "ls-tree", "--name-only", "HEAD", "--", f"{epic_path}/"
        )
        if is_task_markdown(p)
    ]
    if not mirrors:
        raise ContractError(
            f"no task mirrors for epic {epic_dir} at HEAD under {epic_path}/"
        )
    texts = {path: show(root, "HEAD", path) or "" for path in mirrors}
    commits = load_commits(root, base)
    task_commits, outside_commits = _classify_outside_commits(commits, epic_path)
    merge_base = git_run(root, "merge-base", base, "HEAD").decode().strip()
    evidence: list[str] = []
    legacy: list[str] = []
    checked: list[str] = []  # the done tasks whose evidence was audited
    failed = False
    integrity_failed = False  # a check added by the verification-integrity contract; enforce mode fails on it
    for path, text in sorted(texts.items()):
        if not marked_done(root, path, text):
            continue
        if section(text, "Verification") is None:
            legacy.append(f"{Path(path).stem}: legacy — no evidence")
        else:
            checked.append(Path(path).stem)
            items, bad = audit_evidence(root, epic_path, base, Path(path).stem, text)
            evidence += items
            unrunnable = [item for item in items if RED_UNRUNNABLE in item]
            integrity_failed = integrity_failed or bool(unrunnable)
            failed = failed or (bad and len(unrunnable) < len(items))
    protected, bad = audit_protected(root, epic_path, commits, texts)
    anti_stub, bad_stub = audit_anti_stub(root)
    existing, bad_existing = audit_existing_tests(root, merge_base, texts)
    receipt = read_proof_receipt(root)
    proof, bad_proof = audit_negative_proof(
        root, epic_dir, merge_base, receipt, require_proof
    )
    outside = [f"{c.short} {c.title}" for c in outside_commits]
    gate5 = [
        f"{Path(path).stem}: {bullet}"
        for path, text in sorted(texts.items())
        for bullet in dod_bullets(text)
        if (reference := DOD_REFERENCE.search(bullet))
        and reference.group(1) == "Gate 5"
    ]
    sections = [
        ("Evidence", evidence),
        ("Legacy tasks", legacy),
        ("Protected paths", protected),
        ("Anti-stub check", anti_stub),
        ("Existing tests", existing),
        ("Negative proof", proof),
        *audit_load_failures(root, epic_path, checked),
        ("Grader amendments", audit_amendments(root, epic_path, base, texts)),
        ("Commits outside tasks", outside),
        ("Gate 5 items", gate5),
    ]
    integrity_failed = integrity_failed or bad_existing or bad_proof
    enforce = integrity_mode(root) == "enforce"
    reasons = human_read_reasons(
        existing,
        protected,
        unproven_production_change(receipt, commits, epic_path),
        out_of_scope_fix(commits, task_commits, texts),
        integrity_failed and not enforce,
    )
    return (
        sections,
        failed or bad or bad_stub or (integrity_failed and enforce),
        reasons,
    )


def build_report(
    root: Path, epic_dir: str, base: str
) -> tuple[list[tuple[str, list[str]]], bool]:
    sections, failed, _ = build_audit(root, epic_dir, base)
    return sections, failed


def audit_load_bearing(
    root: Path, merge_base: str, commits: list[Commit]
) -> tuple[list[str], list[str]]:
    """Items of the `Load-bearing paths` section and the changed load-bearing paths, sorted and unique."""
    charter_mod: Any = design_risks.project_charter_module()
    charter_path: str = charter_mod.CHARTER_PATH
    try:
        head = charter_mod.load_charter(root, "HEAD")
    except charter_mod.CharterError as error:
        raise ContractError(f"charter: {error}") from error
    try:
        base = charter_mod.load_charter(root, merge_base)
        base_exists = base is not None
    except charter_mod.CharterError:
        base = None
        try:
            git_run(root, "cat-file", "-e", f"{merge_base}:{charter_path}")
            base_exists = True
        except ContractError:
            base_exists = False
    if head is None and not base_exists:
        return ["charter absent"], []

    def is_lb(path: str) -> bool:
        return bool(
            charter_mod.is_load_bearing(path, head)
            or charter_mod.is_load_bearing(path, base)
            or path == charter_path
        )

    items: list[str] = []
    seen: set[str] = set()
    for commit in commits:
        for path in sorted(commit.paths):
            if is_lb(path):
                items.append(f"{commit.short} {path}")
                seen.add(path)
    raw_diff = git_run(
        root, "diff", "--name-only", "--no-renames", "-z", merge_base, "HEAD"
    )
    net_paths = {p for p in raw_diff.decode("utf-8", "replace").split("\0") if p}
    for path in sorted(net_paths - seen):
        if is_lb(path):
            items.append(f"(merge) {path}")
            seen.add(path)
    return items, sorted(seen)


def audit_red_team_review(
    root: Path, epic_dir: str, base: str, *, due: bool = True
) -> tuple[list[str], list[str]]:
    """The items of the Red-Team Review section and its reason codes; never fails the audit."""
    if not due:
        return ["not due (pre-review)"], []
    critic: Any = _load_module_from_path(
        "critic_review", _SCRIPTS_DIR / "critic_review.py"
    )
    merge_base = git_run(root, "merge-base", base, "HEAD").decode().strip()
    try:
        line, codes, details = critic.evaluate_review_record(root, epic_dir, merge_base)
    except RuntimeError as error:  # a failing git or charter read leaves review state unknown, counting as missing
        unread = f"missing — the review state could not be read: {error}"
        return [unread], ["review-missing"]
    return [line, *details], list(codes)


def audit_critic(
    root: Path, epic_dir: str, base: str, *, due: bool = True
) -> tuple[list[str], str | None]:
    """Compatibility wrapper returning the Red-Team Review items and first reason code."""
    items, codes = audit_red_team_review(root, epic_dir, base, due=due)
    return items, (codes[0] if codes else None)


_OBSERVATION_DISPOSITIONS = frozenset(("FIX_NOW", "DEFER", "DISMISS"))


def _read_epic_file(root: Path, rel_path: str) -> str | None:
    disk_path = root / rel_path
    if disk_path.is_file():
        try:
            return disk_path.read_text(encoding="utf-8")
        except OSError:
            pass
    return show(root, "HEAD", rel_path)


def _extract_observation_text(item: Any) -> str:
    if isinstance(item, dict):
        for key in ("text", "summary", "message", "description", "detail"):
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return json.dumps(item, sort_keys=True, ensure_ascii=False)
    return str(item).strip()


def audit_task_review_observations(
    root: Path, epic_dir: str
) -> tuple[list[str], list[str]]:
    """Summarize task review observations and flag unswept items for Gate 5 human review; never fails audit."""
    epic_path = f".devtool/epic/{epic_dir}"
    audit_raw = _read_epic_file(root, f"{epic_path}/review_audit_notes.jsonl")
    if not audit_raw or not audit_raw.strip():
        return [], []

    observations: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    cap_lines: list[str] = []
    for raw_line in audit_raw.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            row = json.loads(stripped)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        task_id = str(row.get("task_id") or "unknown")
        event = str(row.get("event") or "")
        mode = str(row.get("mode") or "")
        if event == "pass2_residual_logged_on_cap":
            raw_blockers = row.get("blockers")
            blocker_count = len(raw_blockers) if isinstance(raw_blockers, list) else 0
            cap_lines.append(
                f"pass2_cap_reached: {task_id} ({blocker_count} residual blocker(s))"
            )
        raw_obs = row.get("observations")
        if isinstance(raw_obs, list):
            default_pass = (
                2 if mode == "pass2-complete" or "pass2" in event.lower() else 1
            )
            for idx, item in enumerate(raw_obs):
                if isinstance(item, dict):
                    origin_pass = int(item.get("origin_pass") or default_pass)
                    note_id = str(
                        item.get("note_id") or f"{task_id}:p{origin_pass}:{idx}"
                    ).strip()
                else:
                    origin_pass = default_pass
                    note_id = f"{task_id}:p{origin_pass}:{idx}"
                if not note_id or note_id in seen_ids:
                    continue
                seen_ids.add(note_id)
                observations.append(
                    {
                        "note_id": note_id,
                        "task_id": task_id,
                        "origin_pass": origin_pass,
                        "text": _extract_observation_text(item),
                    }
                )
        elif isinstance(row.get("note_id"), str) and row["note_id"].strip():
            note_id = row["note_id"].strip()
            if note_id in seen_ids:
                continue
            seen_ids.add(note_id)
            observations.append(
                {
                    "note_id": note_id,
                    "task_id": task_id,
                    "origin_pass": int(row.get("origin_pass") or 1),
                    "text": _extract_observation_text(row),
                }
            )

    if not observations and not cap_lines:
        return [], []

    dispositions: dict[str, dict[str, Any]] = {}
    disp_raw = _read_epic_file(
        root, f"{epic_path}/review_observation_dispositions.jsonl"
    )
    if disp_raw:
        for raw_line in disp_raw.splitlines():
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                rec = json.loads(stripped)
            except ValueError:
                continue
            if isinstance(rec, dict) and isinstance(rec.get("note_id"), str):
                nid = rec["note_id"].strip()
                if nid:
                    dispositions[nid] = rec

    counts = {"FIX_NOW": 0, "DEFER": 0, "DISMISS": 0}
    unswept: list[dict[str, Any]] = []
    for obs in observations:
        rec = dispositions.get(obs["note_id"])
        disp = str(rec.get("disposition") or "").strip().upper() if rec else ""
        ref = str(rec.get("ref") or "").strip() if rec else ""
        if disp in _OBSERVATION_DISPOSITIONS and (disp != "FIX_NOW" or bool(ref)):
            counts[disp] += 1
        else:
            unswept.append(obs)

    items: list[str] = []
    if observations:
        swept_total = sum(counts.values())
        items.append(
            f"total={len(observations)} swept={swept_total} unswept={len(unswept)} "
            f"(FIX_NOW={counts['FIX_NOW']}, DEFER={counts['DEFER']}, DISMISS={counts['DISMISS']})"
        )
        for obs in unswept:
            items.append(
                f"unswept {obs['note_id']} ({obs['task_id']}, pass {obs['origin_pass']}): {obs['text']}"
            )
    items.extend(cap_lines)
    codes = ["unswept-task-observations"] if unswept else []
    return items, codes


def observations_addressed_summary(hld_text: str) -> tuple[str, dict[str, Any]]:
    """The `OBSERVATIONS_ADDRESSED:` line for an HLD and the value the audit receipt stores."""
    addressed = design_risks.observation_log_module().parse_observations_addressed(
        hld_text
    )
    resolved = sorted(addressed.resolved)
    partial = sorted(obs_id for obs_id, _ in addressed.partial)
    if not addressed.declared:
        state, text = "missing", "section missing"
    elif addressed.errors:
        state, text = "malformed", "malformed"
    elif not resolved and not partial:
        state, text = "none", "none declared"
    else:
        state = "declared"
        text = (
            f"resolved={','.join(map(str, resolved)) or 'none'} "
            f"partial={','.join(map(str, partial)) or 'none'}"
        )
    value = {"state": state, "resolved": resolved, "partial": partial}
    return f"OBSERVATIONS_ADDRESSED: {text}", value


def write_audit_receipt(
    root: Path,
    epic_dir: str,
    failed: bool,
    reasons: list[str],
    require_proof: bool,
    *,
    observations_addressed: Mapping[str, Any],
    load_bearing: Sequence[str] = (),
) -> None:
    receipt = {
        "schema": 1,
        "head_sha": git_run(root, "rev-parse", "HEAD").decode().strip(),
        "code_tree_sha": code_tree_fingerprint(root),
        "epic_dir": epic_dir,
        "result": "FAIL" if failed else "PASS",
        "human_read": bool(reasons),
        "reasons": reasons,
        "require_proof": require_proof,
        "load_bearing": list(load_bearing),
        "observations_addressed": dict(observations_addressed),
    }
    target = root / AUDIT_RECEIPT
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    except OSError as error:
        print(f"warning: could not write {AUDIT_RECEIPT}: {error}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--epic-dir", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--require-proof", action="store_true")
    parser.add_argument(
        "--critic-not-due",
        "--review-not-due",
        dest="critic_not_due",
        action="store_true",
    )
    args = parser.parse_args(argv)
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
        )
        if top.returncode != 0:
            raise ContractError("not inside a git repository")
        root = Path(top.stdout.strip())
        base = subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", f"{args.base}^{{commit}}"],
            cwd=root,
            check=False,
            capture_output=True,
            text=True,
        )
        if base.returncode != 0 or args.base.startswith("-"):
            raise ContractError(f"unknown base reference: {args.base}")
        base_sha = base.stdout.strip()
        sections, failed, reasons = build_audit(
            root, args.epic_dir, base_sha, require_proof=args.require_proof
        )
        merge_base = git_run(root, "merge-base", base_sha, "HEAD").decode().strip()
        lb_items, lb_paths = audit_load_bearing(
            root, merge_base, load_commits(root, base_sha)
        )
        review_items, review_codes = audit_red_team_review(
            root, args.epic_dir, base_sha, due=not args.critic_not_due
        )
        obs_items, obs_codes = audit_task_review_observations(root, args.epic_dir)
    except ContractError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    *audit_sections, gate5_section = sections
    sections = [
        *audit_sections,
        ("Task review observations", obs_items),
        gate5_section,
        ("Load-bearing paths", lb_items),
        ("Red-Team Review", review_items),
    ]
    if lb_paths:
        reasons = [*reasons, "load-bearing-path"]
    if review_codes:
        reasons = [*reasons, *review_codes]
    if obs_codes:
        reasons = [*reasons, *obs_codes]
    epic_path = f".devtool/epic/{args.epic_dir}"
    hld_path = resolve_epic_doc_at(root, "HEAD", epic_path, Path(epic_path).name)
    addressed_line, addressed = observations_addressed_summary(
        (show(root, "HEAD", hld_path) if hld_path else None) or ""
    )
    for name, items in sections:
        print(f"### {name}")
        print("\n".join(f"- {item}" for item in items) if items else "None")
        print()
    print(addressed_line)
    print(f"Result: {'FAIL' if failed else 'PASS'}")
    human = "yes" if reasons else "no"
    print(f"HUMAN_READ_REQUIRED: {human} reasons={','.join(reasons) or 'none'}")
    print(f"EPIC_AUDIT: result={'FAIL' if failed else 'PASS'} human_read={human}")
    write_audit_receipt(
        root,
        args.epic_dir,
        failed,
        reasons,
        args.require_proof,
        observations_addressed=addressed,
        load_bearing=lb_paths,
    )
    with contextlib.suppress(Exception):
        if (root / ".devtool" / "state").is_dir():
            repo_root = Path(__file__).resolve().parents[4]
            _state_envelope = _load_module_from_path(
                "_state_envelope", repo_root / "scripts" / "_state_envelope.py"
            )

            verdict = "FAIL" if failed else "PASS"
            _state_envelope.update_epic_heartbeat(
                root,
                args.epic_dir,
                sub_step="audit_epic",
                sub_step_detail=f"Audit Epic: {verdict}",
                last_event=f"audit_epic --epic-dir {args.epic_dir} -> {verdict}",
            )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
