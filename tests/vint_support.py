"""Shared support for the Verification Integrity tests: git repositories and fixture epics.

Everything is built inside the `tmp_path` of the calling test. The module uses the
standard library and pytest only; kit scripts are imported by file name at call time.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

KIT_ROOT = Path(__file__).resolve().parents[1]
DI_SCRIPTS = KIT_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
QC_SCRIPTS = KIT_ROOT / "skills" / "quality_check" / "resources" / "scripts"

GIT_ENV = {
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Vint Test",
    "GIT_AUTHOR_EMAIL": "vint@example.com",
    "GIT_COMMITTER_NAME": "Vint Test",
    "GIT_COMMITTER_EMAIL": "vint@example.com",
}
AMBIENT_GIT = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
DEFAULT_GITIGNORE = "build/\n.worktrees/\n"
REGISTRY_PATH = ".agents/quality/check_quality.json"
RECEIPT_PATH = "build/quality/negative_proof.json"

STAMP = "2026-12-13T00:00:00Z"
RED_TAIL = ["FAILED tests/fixture.py::test_it - AssertionError", "1 failed in 0.01s"]
SCENARIOS = (
    "# Scenarios\n\n```gherkin\n"
    "Scenario: [DEMO-HP-01] [Tier C - Integration] Demo\n  Given a demo\n```\n"
)
TABLE_HEAD = (
    "| ID | Phase | Command | Expect | Needs |\n"
    "|----|-------|---------|--------|-------|\n"
)


def script_path(name: str) -> Path:
    """The file of a kit script named `audit_epic` or `audit_epic.py`."""
    file_name = name if name.endswith(".py") else f"{name}.py"
    for directory in (DI_SCRIPTS, QC_SCRIPTS):
        if (directory / file_name).is_file():
            return directory / file_name
    raise FileNotFoundError(f"no kit script named {file_name}")


def load_script_module(name: str) -> ModuleType:
    """Import a kit script by file name after putting its directory on `sys.path`."""
    directory = str(script_path(name).parent)
    if directory not in sys.path:
        sys.path.insert(0, directory)
    return importlib.import_module(Path(name).stem)


def run_script(
    script: str,
    *args: str,
    cwd: Path,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a kit script by file name with the current interpreter."""
    return subprocess.run(
        [sys.executable, str(script_path(script)), *args],
        cwd=cwd,
        env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", **(env or {})},
        capture_output=True,
        text=True,
        check=False,
    )


def git(cwd: Path, *args: str) -> str:
    """Run git with a fixed identity and no user configuration; stripped stdout."""
    env = {k: v for k, v in os.environ.items() if k not in AMBIENT_GIT}
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={**env, **GIT_ENV},
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def write_files(root: Path, files: Mapping[str, str | None]) -> None:
    for relative, content in files.items():
        path = root / relative
        if content is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")


def make_repo(tmp_path: Path, files: Mapping[str, str]) -> Path:
    """`<tmp_path>/repo` on branch `main` with one commit of `files` and a .gitignore."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    write_files(repo, {".gitignore": DEFAULT_GITIGNORE, **files})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Initial commit")
    return repo


def commit(repo: Path, message: str, files: Mapping[str, str | None]) -> str:
    """Write or delete (None) files, commit everything and return the SHA."""
    write_files(repo, files)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


@dataclass(frozen=True)
class FixtureTask:
    """One task of a fixture epic; a row is `(id, phase, command, expect, needs)`."""

    stem: str
    allowed: Sequence[str]
    rows: Sequence[tuple[str, str, str, str, str]]
    files: Mapping[str, str | None]
    red_na: str | None = None
    done: bool = True


@dataclass(frozen=True)
class FixtureEpic:
    repo: Path
    worktree: Path
    epic_dir: str
    base: str


def cell(text: str) -> str:
    return text.replace("|", "\\|")


def mirror_text(task: FixtureTask, status: str) -> str:
    done = status == "done"
    rows = "".join(
        f"| {i} | {phase} | `{cell(cmd)}` | {cell(expect)} | {needs or '—'} |\n"
        for i, phase, cmd, expect, needs in task.rows
    )
    refs = ", ".join(row[0] for row in task.rows)
    return (
        f'---\nid: "{task.stem}"\nstatus: "{status}"\n---\n\n# {task.stem}\n\n'
        "## Files\n\nAllowed files:\n"
        + "".join(f"- `{path}`\n" for path in task.allowed)
        + f"\n## Verification\n\n{TABLE_HEAD}{rows}\n"
        + (f"RED: n/a — {task.red_na}\n\n" if task.red_na else "")
        + f"## Definition of Done\n\n- [{'x' if done else ' '}] The task works"
        + (f" ({refs})" if refs else "")
        + (" — exit 0" if done else "")
        + "\n\n## BDD Scenarios\n\nCovers: DEMO-HP-01\n"
    )


def hld_text(epic_dir: str) -> str:
    results = f"build/test-results/{epic_dir}.xml"
    return (
        f"# {epic_dir} High-Level Design\n\n## Integration Test Plan\n\n"
        "Integration test roots: tests\n"
        "Protected paths: .agents/quality/**\n"
        f"Integration results: python3 -m pytest -q --tb=short --junitxml={results} "
        f"tests -> {results}\n"
    )


def record_of(row: Any) -> dict[str, object]:
    red = row.phase == "RED"
    return {
        "id": row.id,
        "phase": row.phase,
        "command": row.command,
        "expect": row.expect_text,
        "needs": list(row.needs),
        "exit": 1 if red else 0,
        "outcome": "PASS",
        "reason": None,
        "started": STAMP,
        "finished": STAMP,
        "output_tail": RED_TAIL if red else [],
        "output_sha256": hashlib.sha256(b"").hexdigest(),
    }


def evidence_runs(
    task: FixtureTask, text: str, fingerprint: tuple[str, str | None], head: str
) -> dict[str, dict[str, object]]:
    """Evidence the audit accepts, in the shape `run_task_checks.py` records."""
    rows, red_na = load_script_module("task_contract").parse_verification(text)
    records: dict[str, list[dict[str, object]]] = {"verify": []}
    for row in rows:
        kind = {"RED": "red", "MEASURE": "measure"}.get(row.phase, "verify")
        if kind != "red" or red_na is None:
            records.setdefault(kind, []).append(record_of(row))
    records["verify"].append(
        {
            "id": "SCOPE",
            "phase": "SCOPE",
            "outcome": "PASS",
            "changed": sorted(path for path, body in task.files.items() if body),
            "violations": [],
        }
    )
    tree, patch_id = fingerprint
    runs: dict[str, dict[str, object]] = {
        kind: {
            "head": head,
            "tree": tree,
            "patch_id": patch_id,
            "started": STAMP,
            "finished": STAMP,
            "rows": items,
            "passed": True,
        }
        for kind, items in records.items()
    }
    if "measure" in runs:
        runs["measure"]["evidence_digests"] = {}
    return runs


def finish_task(worktree: Path, epic_path: str, task: FixtureTask) -> None:
    """Commit the task's files with its evidence and a mirror whose status is done."""
    write_files(worktree, task.files)
    fingerprint = load_script_module("task_contract").fingerprint(worktree)
    text = mirror_text(task, "done")
    evidence = {
        "schema": 1,
        "task": task.stem,
        "runs": evidence_runs(
            task, text, fingerprint, git(worktree, "rev-parse", "HEAD")
        ),
    }
    commit(
        worktree,
        f"[DEMO] {task.stem}",
        {
            f"{epic_path}/evidence/{task.stem}.json": json.dumps(evidence, indent=2)
            + "\n",
            f"{epic_path}/{task.stem}.md": text,
        },
    )


def make_fixture_epic(
    tmp_path: Path,
    *,
    base_files: Mapping[str, str],
    tasks: Sequence[FixtureTask],
    epic_dir: str = "demo",
    registry: Mapping[str, object] | None = None,
) -> FixtureEpic:
    """A repository on `main`, the worktree `.worktrees/<epic_dir>` and its done tasks."""
    files = dict(base_files)
    if registry is not None:
        files[REGISTRY_PATH] = json.dumps(registry, indent=2) + "\n"
    repo = make_repo(tmp_path, files)
    worktree = repo / ".worktrees" / epic_dir
    git(repo, "worktree", "add", "-q", "-b", f"epic/{epic_dir}", str(worktree), "main")
    epic_path = f".devtool/epic/{epic_dir}"
    documents = {
        f"{epic_path}/{epic_dir}.md": hld_text(epic_dir),
        f"{epic_path}/bdd_scenarios.md": SCENARIOS,
        **{f"{epic_path}/{t.stem}.md": mirror_text(t, "todo") for t in tasks},
    }
    commit(worktree, "[DEMO] Add the epic documents", documents)
    for task in tasks:
        if task.done:
            finish_task(worktree, epic_path, task)
    return FixtureEpic(repo, worktree, epic_dir, "main")


def write_proof_receipt(
    worktree: Path,
    *,
    status: str = "PASS",
    mode: str = "enforce",
    rows: Sequence[Mapping[str, object]] = (),
    revert_set: Sequence[str] = (),
    base: str = "main",
    epic_dir: str | None = None,
    rows_digest: str | None = None,
) -> Path:
    """Write `build/quality/negative_proof.json` bound to the code tree at HEAD."""
    registry = load_script_module("verify_polyglot_registry")
    if rows_digest is None and epic_dir is not None:
        proof = load_script_module("prove_epic_tests")
        rows_digest = proof.rows_digest(proof.collect_units(worktree, epic_dir))
    try:
        merge_base = git(worktree, "merge-base", base, "HEAD")
    except subprocess.CalledProcessError:
        merge_base = ""
    receipt = {
        "schema": 1,
        "status": status,
        "mode": mode,
        "head_sha": git(worktree, "rev-parse", "HEAD"),
        "code_tree_sha": registry.compute_code_tree_fingerprint(worktree),
        "merge_base_sha": merge_base,
        "rows_digest": rows_digest or "",
        "cache_seed": "seeded",
        "cache_mounts": [],
        "revert_set": list(revert_set),
        "rows": [dict(row) for row in rows],
    }
    path = worktree / RECEIPT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return path
