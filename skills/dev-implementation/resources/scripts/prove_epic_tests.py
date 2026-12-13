#!/usr/bin/env python3
"""Prove that the RED row of every done task fails without the epic's production change.

Usage:
  prove_epic_tests.py --epic-dir <epic_dir> --base <base_ref> [--row-timeout 600]

Run inside the candidate worktree. Every RED command runs once at HEAD (the control run) and, after
the epic's production files are put back to the merge base, once more (the revert run). The pair of
results gives the row a status; the receipt `build/quality/negative_proof.json` is bound to the code
tree. Exit codes: 0 status PASS, or any status in `report` mode; 1 FAIL or BLOCKED; 2 usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import sys
import tempfile
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _stack_lifecycle_registry as registry  # noqa: E402
import audit_epic  # noqa: E402
import proof_revert  # noqa: E402
import proof_workspace  # noqa: E402
import run_task_checks  # noqa: E402
import task_contract  # noqa: E402
from _epic_docs import is_task_markdown  # noqa: E402

KIT_ROOT = Path(__file__).resolve().parents[4]
QUALITY_SCRIPTS = KIT_ROOT / "skills" / "quality_check" / "resources" / "scripts"
RECEIPT_PATH = Path("build") / "quality" / "negative_proof.json"
DEFAULT_ROW_TIMEOUT = 600
TAIL_LINES = 20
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
) -> dict[str, Any]:
    status, detail = classify(
        unit, control, revert, timeout=timeout, unsplittable=unsplittable
    )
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
        "output_tail": _output_tail(revert, control),
    }


def _code_tree_fingerprint(root: Path) -> str:
    if str(QUALITY_SCRIPTS) not in sys.path:
        sys.path.append(str(QUALITY_SCRIPTS))
    module: Any = importlib.import_module("verify_polyglot_registry")
    return str(module.compute_code_tree_fingerprint(root))


def _aggregate(rows: Sequence[dict[str, Any]]) -> str:
    statuses = {row["status"] for row in rows}
    if "NOT_PROVEN" in statuses:
        return "FAIL"
    return "BLOCKED" if "BLOCKED" in statuses else "PASS"


def prove_epic(
    root: Path,
    epic_dir: str,
    base: str,
    row_timeout: int = DEFAULT_ROW_TIMEOUT,
) -> dict[str, Any]:
    """Run the control runs, revert once, run the revert runs; return the receipt."""
    merge_base = (
        task_contract.git_run(root, "merge-base", base, "HEAD").decode().strip()
    )
    units = collect_units(root, epic_dir)
    commands = list(dict.fromkeys(u.command for u in units if _runnable(u)))
    controls: dict[str, RunResult] = {}
    reverts: dict[str, RunResult] = {}
    with proof_workspace.proof_worktree(root, epic_dir) as workspace:
        for command in commands:
            controls[command] = _run(command, workspace.path, row_timeout)
        plan = proof_revert.compute_revert_set(root, merge_base)
        outcome = proof_revert.apply_revert(workspace.path, plan)
        for command in commands:
            if controls[command].exit_code == 0:
                reverts[command] = _run(command, workspace.path, row_timeout)
    rows = [
        _row_record(
            unit,
            controls.get(unit.command) if _runnable(unit) else None,
            reverts.get(unit.command) if _runnable(unit) else None,
            timeout=row_timeout,
            unsplittable=outcome.unsplittable,
        )
        for unit in units
    ]
    return {
        "schema": 1,
        "status": _aggregate(rows),
        "mode": task_contract.integrity_mode(root),
        "head_sha": workspace.head_sha,
        "code_tree_sha": _code_tree_fingerprint(root),
        "merge_base_sha": merge_base,
        "rows_digest": rows_digest(units),
        "cache_seed": workspace.cache_seed,
        "cache_mounts": list(workspace.cache_mounts),
        "revert_set": list(plan.revert_paths),
        "rows": rows,
    }


def row_line(row: dict[str, Any]) -> str:
    return " ".join(
        part for part in (row["task"], row["row"], row["status"], row["detail"]) if part
    )


def verdict_line(receipt: dict[str, Any]) -> str:
    counts = {
        status: sum(1 for row in receipt["rows"] if row["status"] == status)
        for status in ("PROVEN", "NOT_PROVEN", "UNPROVABLE", "BLOCKED", "EXEMPT")
    }
    return (
        f"NEGATIVE_PROOF: status={receipt['status']} mode={receipt['mode']} "
        f"proven={counts['PROVEN']} not_proven={counts['NOT_PROVEN']} "
        f"unprovable={counts['UNPROVABLE']} blocked={counts['BLOCKED']} "
        f"exempt={counts['EXEMPT']} cached=no"
    )


def write_receipt(root: Path, receipt: dict[str, Any]) -> None:
    """Write to a temporary file beside the receipt, then move it into place."""
    target = root / RECEIPT_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=target.parent, prefix=".negative_proof.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(receipt, indent=2) + "\n")
        os.replace(name, target)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _repo_root() -> Path:
    try:
        top = task_contract.git_run(Path.cwd(), "rev-parse", "--show-toplevel")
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--epic-dir", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--row-timeout", type=int, default=DEFAULT_ROW_TIMEOUT)
    args = parser.parse_args(argv)
    try:
        root = _repo_root()
        base = _resolve_base(root, args.base)
        receipt = prove_epic(root, args.epic_dir, base, args.row_timeout)
    except ContractError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    for row in receipt["rows"]:
        print(row_line(row))
    print(verdict_line(receipt))
    write_receipt(root, receipt)
    return 0 if receipt["status"] == "PASS" or receipt["mode"] == "report" else 1


if __name__ == "__main__":
    sys.exit(main())
