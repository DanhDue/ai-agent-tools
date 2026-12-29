#!/usr/bin/env python3
"""Prove that the RED row of every done task fails without the epic's production change.

Usage:
  prove_epic_tests.py --epic-dir <epic_dir> --base <base_ref> [--row-timeout 600] [--no-cache]
  prove_epic_tests.py --command "<cmd>" --base <base_ref> [--repo <path>] [--row-timeout 600]
                      [--measure-out <file>]

Run inside the candidate worktree. Every RED command runs once at HEAD (the control run) and, after
the epic's production files are put back to the merge base, once more (the revert run). The pair of
results gives the row a status; the receipt `build/quality/negative_proof.json` is bound to the code
tree and is reused, with `cached=yes`, while it still matches. A dirty candidate is refused with a
BLOCKED receipt. `--command` proves one command without task contracts and writes no receipt.
Exit codes: 0 status PASS, or any status in `report` mode; 1 FAIL or BLOCKED; 2 usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
KIT_ROOT = Path(__file__).resolve().parents[4]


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
registry: Any = _load_module_from_path(
    "_stack_lifecycle_registry", _SCRIPTS_DIR / "_stack_lifecycle_registry.py"
)
_load_module_from_path("result_reports", _SCRIPTS_DIR / "result_reports.py")
_load_module_from_path(
    "check_bdd_traceability", _SCRIPTS_DIR / "check_bdd_traceability.py"
)
task_contract: Any = _load_module_from_path(
    "task_contract", _SCRIPTS_DIR / "task_contract.py"
)
run_task_checks: Any = _load_module_from_path(
    "run_task_checks", _SCRIPTS_DIR / "run_task_checks.py"
)
audit_epic: Any = _load_module_from_path("audit_epic", _SCRIPTS_DIR / "audit_epic.py")
proof_revert: Any = _load_module_from_path(
    "proof_revert", _SCRIPTS_DIR / "proof_revert.py"
)
proof_workspace: Any = _load_module_from_path(
    "proof_workspace",
    _SCRIPTS_DIR / "proof_workspace.py",
    search_dirs=(KIT_ROOT / "scripts",),
)

QUALITY_SCRIPTS = KIT_ROOT / "skills" / "quality_check" / "resources" / "scripts"
RECEIPT_PATH = Path("build") / "quality" / "negative_proof.json"
DEFAULT_ROW_TIMEOUT = 600
TAIL_LINES = 20
# A receipt is reused when these fields equal the values computed now.
REUSE_KEYS = ("code_tree_sha", "merge_base_sha", "rows_digest")
UNCOMMITTED_REASON = "working tree not clean"
REVERT_STATE_INVALID = "revert state invalid"
# `git status` entries under these prefixes are lifecycle files and the receipt itself.
LIFECYCLE_ENTRY_PREFIXES = (".devtool/", "build/quality/")
ADHOC_TASK = "adhoc"
ADHOC_ROW = "C1"
ADHOC_EXPECT = "exit non-zero"  # an ad hoc command has no Expect column
COMPILING_RE = re.compile(r"^\s*Compiling\s+(\S+)\s+v", re.MULTILINE)
ContractError = task_contract.ContractError


@dataclass(frozen=True)
class ProofUnit:
    task: str
    row: str  # a RED row id, or "-" for a task without one
    command: str
    needs: tuple[str, ...]
    expect_text: str
    exempt_reason: str | None


@dataclass(frozen=True)
class RunResult:
    exit_code: int | None  # None when the process group was killed on timeout
    output: str
    seconds: float


def _task_units(stem: str, text: str) -> list[ProofUnit]:
    try:
        rows, red_na = task_contract.parse_verification(text)
    except ContractError as error:
        raise ContractError(f"{stem}: {error}") from None
    if red_na is not None:
        return [ProofUnit(stem, "-", "", (), "", red_na)]
    red_rows = [row for row in rows if row.phase == "RED"]
    if not red_rows:
        return [ProofUnit(stem, "-", "", (), "", "no RED row")]
    return [
        ProofUnit(stem, row.id, row.command, row.needs, row.expect_text, None)
        for row in red_rows
    ]


def collect_units(root: Path, epic_dir: str) -> list[ProofUnit]:
    """One unit per RED row of every done task mirror at HEAD, in task and row order."""
    epic_path = f".devtool/epic/{epic_dir}"
    mirrors = [
        path
        for path in audit_epic.git_lines(
            root, "ls-tree", "--name-only", "HEAD", "--", f"{epic_path}/"
        )
        if is_task_markdown(path)
    ]
    if not mirrors:
        raise ContractError(
            f"no task mirrors for epic {epic_dir} at HEAD under {epic_path}/"
        )
    units: list[ProofUnit] = []
    for path in sorted(mirrors):
        text = audit_epic.show(root, "HEAD", path) or ""
        if not audit_epic.marked_done(root, path, text):
            continue
        if task_contract.section(text, "Verification") is not None:
            units += _task_units(Path(path).stem, text)
    return units


def _runnable(unit: ProofUnit) -> bool:
    return unit.exempt_reason is None and not unit.needs


def rows_digest(units: Iterable[ProofUnit]) -> str:
    """SHA-256 of the sorted lines `<task>\\t<row>\\t<command>`."""
    lines = sorted(f"{unit.task}\t{unit.row}\t{unit.command}" for unit in units)
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def classify(
    unit: ProofUnit,
    control: RunResult | None,
    revert: RunResult | None,
    *,
    timeout: int,
    unsplittable: Sequence[str] = (),
    failed_probes: Collection[str] = (),
) -> tuple[str, str]:
    """The `(status, detail)` of the first rule that matches; the rules are in the task contract."""
    if unit.exempt_reason is not None:
        return "EXEMPT", unit.exempt_reason
    if unit.needs:
        return "UNPROVABLE", "needs live environment"
    if control is None:
        raise ValueError("a runnable unit needs a control run")
    if control.exit_code is None:
        return "BLOCKED", f"control failed: timeout after {timeout} s"
    if registry.no_tests_ran(unit.command, control.exit_code, control.output):
        return "BLOCKED", "control ran no tests"
    if control.exit_code != 0:
        return "BLOCKED", f"control failed: exit {control.exit_code}"
    if proof_revert.row_stack(unit.command) in failed_probes:
        return "BLOCKED", REVERT_STATE_INVALID
    if revert is None:
        raise ValueError("a control run that passed needs a revert run")
    if revert.exit_code is None:
        return "BLOCKED", f"timeout after {timeout} s"
    if registry.no_tests_ran(unit.command, revert.exit_code, revert.output):
        return "UNPROVABLE", "tests removed with the code"
    if revert.exit_code == 0:
        return "NOT_PROVEN", "passes without the change"
    if unsplittable and proof_revert.row_stack(unit.command) == "rust":
        first, *rest = unsplittable
        more = f" (+{len(rest)} more)" if rest else ""
        return "UNPROVABLE", f"unsplittable inline tests reverted: {first}{more}"
    if registry.load_failure(unit.command, revert.output):
        return "PROVEN", "load failure"
    return "PROVEN", ""


def _run(command: str, cwd: Path, timeout: int) -> RunResult:
    started = time.monotonic()
    code, output = run_task_checks.run_command(command, cwd, timeout)
    return RunResult(
        code, output.decode("utf-8", "replace"), time.monotonic() - started
    )


def _matches_red_expect(unit: ProofUnit, revert: RunResult | None) -> bool:
    if revert is None or revert.exit_code is None:
        return False
    row = task_contract.Row(
        unit.row,
        "RED",
        unit.command,
        unit.expect_text,
        task_contract.parse_expect(unit.expect_text),
        unit.needs,
    )
    return run_task_checks.mismatch(row, revert.exit_code, revert.output) is None


def _output_tail(*runs: RunResult | None) -> list[str]:
    for run in runs:
        if run is not None:
            lines = [line for line in run.output.splitlines() if line.strip()]
            return lines[-TAIL_LINES:]
    return []


def _seconds(run: RunResult | None) -> float | None:
    return None if run is None else round(run.seconds, 2)


def _row_record(
    unit: ProofUnit,
    control: RunResult | None,
    revert: RunResult | None,
    *,
    timeout: int,
    unsplittable: Sequence[str],
    probe_failures: Mapping[str, str],
) -> dict[str, Any]:
    status, detail = classify(
        unit,
        control,
        revert,
        timeout=timeout,
        unsplittable=unsplittable,
        failed_probes=probe_failures,
    )
    stack = proof_revert.row_stack(unit.command)
    if detail == REVERT_STATE_INVALID and stack is not None:
        tail = probe_failures[stack].splitlines()[-TAIL_LINES:]
    else:
        tail = _output_tail(revert, control)
    return {
        "task": unit.task,
        "row": unit.row,
        "command": unit.command,
        "status": status,
        "detail": detail,
        "control_exit": None if control is None else control.exit_code,
        "revert_exit": None if revert is None else revert.exit_code,
        "matches_red_expect": _matches_red_expect(unit, revert),
        "control_seconds": _seconds(control),
        "revert_seconds": _seconds(revert),
        "output_tail": tail,
    }


def _blocked_row(unit: ProofUnit, detail: str) -> dict[str, Any]:
    """The row of a unit that was refused before any command ran."""
    return {
        "task": unit.task,
        "row": unit.row,
        "command": unit.command,
        "status": "BLOCKED",
        "detail": detail,
        "control_exit": None,
        "revert_exit": None,
        "matches_red_expect": False,
        "control_seconds": None,
        "revert_seconds": None,
        "output_tail": [],
    }


def _code_tree_fingerprint(root: Path) -> str:
    module: Any = _load_module_from_path(
        "verify_polyglot_registry", QUALITY_SCRIPTS / "verify_polyglot_registry.py"
    )
    return str(module.compute_code_tree_fingerprint(root))


def _aggregate(rows: Sequence[dict[str, Any]]) -> str:
    statuses = {row["status"] for row in rows}
    if "NOT_PROVEN" in statuses:
        return "FAIL"
    return "BLOCKED" if "BLOCKED" in statuses else "PASS"


@dataclass(frozen=True)
class ProofRuns:
    workspace: proof_workspace.ProofWorkspace
    plan: proof_revert.RevertPlan
    outcome: proof_revert.RevertOutcome
    controls: dict[str, RunResult]
    reverts: dict[str, RunResult]
    apparent_bytes: int | None  # measured only by a sized run
    free_bytes_after_runs: int | None


def _apparent_bytes(directory: Path) -> int:
    """Sum of `st_blocks * 512` over the regular files below `directory`; symlinks are not followed."""
    total = 0
    for current, _, names in os.walk(directory):
        for name in names:
            info = os.lstat(os.path.join(current, name))
            if stat.S_ISREG(info.st_mode):
                total += info.st_blocks * 512
    return total


def _proof_runs(
    root: Path,
    name: str,
    merge_base: str,
    commands: Sequence[str],
    timeout: int,
    *,
    sized: bool = False,
) -> ProofRuns:
    """Run every control run, revert once, run the revert runs the state probes allow."""
    controls: dict[str, RunResult] = {}
    reverts: dict[str, RunResult] = {}
    with proof_workspace.proof_worktree(root, name) as workspace:
        for command in commands:
            controls[command] = _run(command, workspace.path, timeout)
        plan = proof_revert.compute_revert_set(root, merge_base)
        outcome = proof_revert.apply_revert(workspace.path, plan)
        for command in commands:
            probe_failed = proof_revert.row_stack(command) in outcome.probe_failures
            if controls[command].exit_code == 0 and not probe_failed:
                reverts[command] = _run(command, workspace.path, timeout)
        apparent = _apparent_bytes(workspace.path) if sized else None
        free = shutil.disk_usage(root).free if sized else None
    return ProofRuns(workspace, plan, outcome, controls, reverts, apparent, free)


def _unit_rows(
    units: Sequence[ProofUnit], runs: ProofRuns, timeout: int
) -> list[dict[str, Any]]:
    return [
        _row_record(
            unit,
            runs.controls.get(unit.command) if _runnable(unit) else None,
            runs.reverts.get(unit.command) if _runnable(unit) else None,
            timeout=timeout,
            unsplittable=runs.outcome.unsplittable,
            probe_failures=runs.outcome.probe_failures,
        )
        for unit in units
    ]


def _merge_base(root: Path, base: str) -> str:
    return task_contract.git_run(root, "merge-base", base, "HEAD").decode().strip()


def _proof_keys(
    root: Path, merge_base: str, units: Sequence[ProofUnit]
) -> dict[str, str]:
    """The fields that tie a receipt to the code it proved."""
    return {
        "head_sha": task_contract.git_run(root, "rev-parse", "HEAD").decode().strip(),
        "code_tree_sha": _code_tree_fingerprint(root),
        "merge_base_sha": merge_base,
        "rows_digest": rows_digest(units),
    }


def _uncommitted_entries(root: Path) -> list[str]:
    """Paths of the `git status` entries outside the lifecycle files and the receipt."""
    output = task_contract.git_run(
        root, "status", "--porcelain", "-z", "--untracked-files=all"
    )
    fields = os.fsdecode(output).split("\0")
    paths: list[str] = []
    index = 0
    while index < len(fields) and fields[index]:
        status = fields[index][:2]
        paths.append(fields[index][3:])
        if "R" in status or "C" in status:  # the next field is the origin path
            paths.extend(fields[index + 1 : index + 2])
            index += 1
        index += 1
    return [path for path in paths if not path.startswith(LIFECYCLE_ENTRY_PREFIXES)]


def _blocked_receipt(mode: str, keys: Mapping[str, str], reason: str) -> dict[str, Any]:
    """The receipt of a proof that was refused before any command ran."""
    return {
        "schema": 1,
        "status": "BLOCKED",
        "mode": mode,
        **keys,
        "cache_seed": "none",
        "cache_mounts": [],
        "revert_set": [],
        "rows": [],
        "blocked_reason": reason,
    }


def _replayable(receipt: Any) -> bool:
    """Whether `receipt` has a status and rows with the four fields a report prints."""
    if not isinstance(receipt, dict) or not isinstance(receipt.get("status"), str):
        return False
    rows = receipt.get("rows")
    return isinstance(rows, list) and all(
        isinstance(row, dict)
        and all(
            isinstance(row.get(k), str) for k in ("task", "row", "status", "detail")
        )
        for row in rows
    )


def reusable_receipt(root: Path, keys: Mapping[str, str]) -> dict[str, Any] | None:
    """The receipt on disk when it still matches `keys`, else None.

    A receipt with a BLOCKED status or row never qualifies: it records the environment of one
    run (a dirty tree, a full disk, a missing command, a timeout), which no key captures.
    """
    try:
        receipt = json.loads((root / RECEIPT_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not _replayable(receipt) or receipt.get("schema") != 1:
        return None
    if any(receipt.get(name) != keys[name] for name in REUSE_KEYS):
        return None
    statuses = [receipt["status"], *(row["status"] for row in receipt["rows"])]
    return None if "BLOCKED" in statuses else receipt


def prove_epic(
    root: Path,
    epic_dir: str,
    base: str,
    row_timeout: int = DEFAULT_ROW_TIMEOUT,
    *,
    use_cache: bool = True,
) -> tuple[dict[str, Any], bool]:
    """The receipt of the proof and whether it is the one on disk, reused.

    A dirty candidate or a refused workspace gives a BLOCKED receipt and no worktree. An
    unexpected exception propagates after the workspace is removed.
    """
    merge_base = _merge_base(root, base)
    units = collect_units(root, epic_dir)
    keys = _proof_keys(root, merge_base, units)
    mode = task_contract.integrity_mode(root)
    if _uncommitted_entries(root):
        return _blocked_receipt(mode, keys, UNCOMMITTED_REASON), False
    if use_cache:
        cached = reusable_receipt(root, keys)
        if cached is not None:
            return {**cached, "mode": mode}, True
    commands = list(dict.fromkeys(u.command for u in units if _runnable(u)))
    try:
        runs = _proof_runs(root, epic_dir, merge_base, commands, row_timeout)
    except proof_workspace.ProofBlocked as blocked:
        return _blocked_receipt(mode, keys, blocked.reason), False
    rows = _unit_rows(units, runs, row_timeout)
    receipt = {
        "schema": 1,
        "status": _aggregate(rows),
        "mode": mode,
        **keys,
        "cache_seed": runs.workspace.cache_seed,
        "cache_mounts": list(runs.workspace.cache_mounts),
        "revert_set": list(runs.plan.revert_paths),
        "rows": rows,
    }
    return receipt, False


def _compiling(run: RunResult | None) -> list[str]:
    """The crate names of the `Compiling <name> v<version>` lines of a run, once each."""
    return [] if run is None else list(dict.fromkeys(COMPILING_RE.findall(run.output)))


def _adhoc_report(row: dict[str, Any]) -> dict[str, Any]:
    """A receipt-shaped report that is never written; it passes only for a `PROVEN` row."""
    status = {"PROVEN": "PASS", "BLOCKED": "BLOCKED"}.get(row["status"], "FAIL")
    return {"status": status, "mode": "adhoc", "rows": [row]}


def prove_command(
    root: Path,
    command: str,
    base: str,
    row_timeout: int = DEFAULT_ROW_TIMEOUT,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Prove one command with no task contract.

    Returns the report to print and, when a worktree was created, the measurement of the run.
    """
    merge_base = _merge_base(root, base)
    unit = ProofUnit(ADHOC_TASK, ADHOC_ROW, command, (), ADHOC_EXPECT, None)
    free_before = shutil.disk_usage(root).free
    try:
        runs = _proof_runs(
            root, ADHOC_TASK, merge_base, [command], row_timeout, sized=True
        )
    except proof_workspace.ProofBlocked as blocked:
        return _adhoc_report(_blocked_row(unit, blocked.reason)), None
    row = _unit_rows([unit], runs, row_timeout)[0]
    measurement = {
        "schema": 1,
        "head_sha": runs.workspace.head_sha,
        "merge_base_sha": merge_base,
        "command": command,
        "status": row["status"],
        "detail": row["detail"],
        "control_exit": row["control_exit"],
        "revert_exit": row["revert_exit"],
        "control_seconds": row["control_seconds"],
        "revert_seconds": row["revert_seconds"],
        "cache_seed": runs.workspace.cache_seed,
        "cache_mounts": list(runs.workspace.cache_mounts),
        "revert_set_size": len(runs.plan.revert_paths),
        "control_compiling": _compiling(runs.controls[command]),
        "revert_compiling": _compiling(runs.reverts.get(command)),
        "proof_worktree_apparent_bytes": runs.apparent_bytes,
        "free_bytes_before": free_before,
        "free_bytes_after_runs": runs.free_bytes_after_runs,
        "free_bytes_after_cleanup": shutil.disk_usage(root).free,
        "worktree_removed": not runs.workspace.path.exists(),
    }
    return _adhoc_report(row), measurement


def row_line(row: dict[str, Any]) -> str:
    return " ".join(
        part for part in (row["task"], row["row"], row["status"], row["detail"]) if part
    )


def verdict_line(report: dict[str, Any], *, cached: bool = False) -> str:
    counts = {
        status: sum(1 for row in report["rows"] if row["status"] == status)
        for status in ("PROVEN", "NOT_PROVEN", "UNPROVABLE", "BLOCKED", "EXEMPT")
    }
    return (
        f"NEGATIVE_PROOF: status={report['status']} mode={report['mode']} "
        f"proven={counts['PROVEN']} not_proven={counts['NOT_PROVEN']} "
        f"unprovable={counts['UNPROVABLE']} blocked={counts['BLOCKED']} "
        f"exempt={counts['EXEMPT']} cached={'yes' if cached else 'no'}"
    )


def _print_report(report: dict[str, Any], *, cached: bool = False) -> None:
    if "blocked_reason" in report:
        refusal = {"task": "-", "row": "-", "status": "BLOCKED"}
        print(row_line({**refusal, "detail": report["blocked_reason"]}))
    for row in report["rows"]:
        print(row_line(row))
    print(verdict_line(report, cached=cached))


def _write_json(target: Path, payload: dict[str, Any]) -> None:
    """Write to a temporary file beside `target`, then move it into place."""
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.stem}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, indent=2) + "\n")
        os.replace(name, target)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def write_receipt(root: Path, receipt: dict[str, Any]) -> None:
    _write_json(root / RECEIPT_PATH, receipt)


def _repo_root(start: Path | None = None) -> Path:
    where = Path.cwd() if start is None else start
    if not where.is_dir():
        raise ContractError(f"not a directory: {where}")
    try:
        top = task_contract.git_run(where, "rev-parse", "--show-toplevel")
    except ContractError:
        raise ContractError("not inside a git repository") from None
    return Path(top.decode().strip())


def _resolve_base(root: Path, base: str) -> str:
    try:
        if base.startswith("-"):
            raise ContractError(base)
        found = task_contract.git_run(
            root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"
        )
    except ContractError:
        raise ContractError(f"unknown base reference: {base}") from None
    return found.decode().strip()


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--epic-dir", help="prove every done task of this epic")
    target.add_argument("--command", help="ad hoc mode: prove this one command")
    parser.add_argument("--base", required=True)
    parser.add_argument("--row-timeout", type=int, default=DEFAULT_ROW_TIMEOUT)
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="prove again although the receipt matches",
    )
    parser.add_argument(
        "--repo", help="ad hoc mode: the source worktree (default: here)"
    )
    parser.add_argument("--measure-out", help="ad hoc mode: write the measurement here")
    args = parser.parse_args(argv)
    if args.epic_dir is not None and (args.repo or args.measure_out):
        parser.error("--repo and --measure-out apply to --command only")
    return args


def _run_epic(args: argparse.Namespace) -> int:
    root = _repo_root()
    base = _resolve_base(root, args.base)
    receipt, cached = prove_epic(
        root, args.epic_dir, base, args.row_timeout, use_cache=not args.no_cache
    )
    _print_report(receipt, cached=cached)
    if not cached:
        write_receipt(root, receipt)
    return 0 if receipt["status"] == "PASS" or receipt["mode"] == "report" else 1


def _run_adhoc(args: argparse.Namespace) -> int:
    root = _repo_root(Path(args.repo) if args.repo else None)
    base = _resolve_base(root, args.base)
    if _uncommitted_entries(root):
        print(f"warning: {UNCOMMITTED_REASON}; proving HEAD", file=sys.stderr)
    report, measurement = prove_command(root, args.command, base, args.row_timeout)
    _print_report(report)
    proven = report["status"] == "PASS"
    if args.measure_out and measurement is not None:
        _write_json(Path(args.measure_out), measurement)
        proven = proven and measurement["worktree_removed"]
    return 0 if proven else 1


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        return _run_epic(args) if args.command is None else _run_adhoc(args)
    except ContractError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
