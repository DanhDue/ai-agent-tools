"""Shared test support for the Project Charter and Back-Pressure epic.

All repositories, home directories, and state files are created inside the caller's
`tmp_path`. Subprocess helpers isolate `HOME`, `REAL_HOME`, and `GIT_CONFIG_GLOBAL`.
"""

from __future__ import annotations

import importlib.util
import itertools
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from unittest import mock

import dtrp_support
import vint_support

KIT_ROOT = Path(__file__).resolve().parents[1]
CHARTER_PATH = ".agents/config/charter.json"
BACK_PRESSURE_SCRIPT = KIT_ROOT / "scripts" / "back_pressure.py"

OSS_CHARTER: dict[str, object] = {
    "schema_version": 1,
    "tier": "oss",
    "load_bearing_paths": ["src/pay/**", "scripts/verify.sh"],
    "behaviour_doc_paths": ["skills/**/*.md"],
    "max_epics_awaiting_finish": 3,
}

BASE_FILES: dict[str, str] = {
    "src/pay/ledger.py": "def post(amount: int) -> int:\n    return amount\n",
    "scripts/verify.sh": "#!/bin/sh\nexit 0\n",
    "skills/demo/SKILL.md": "# Demo Skill\n",
    "docs/guide.md": "# Guide\n",
    "src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n",
}

_DEFAULT_QUEUE_SLUGS = ("alpha", "beta", "gamma")
_LEDGER_EPOCH = datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc)
_LEDGER_COUNTER = itertools.count()


def charter_module() -> ModuleType:
    """`scripts/project_charter.py`, loaded by path and cached under its module name."""
    path = KIT_ROOT / "scripts" / "project_charter.py"
    cached = sys.modules.get("project_charter")
    if cached is not None and Path(str(cached.__file__)).resolve() == path:
        return cached
    if not path.is_file():
        raise FileNotFoundError(f"charter module not found: {path}")
    spec = importlib.util.spec_from_file_location("project_charter", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["project_charter"] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop("project_charter", None)
        raise
    return module


def charter_text(**overrides: object) -> str:
    """JSON text of `OSS_CHARTER` updated by `overrides`; a value of None removes the key."""
    data: dict[str, object] = dict(OSS_CHARTER)
    for key, value in overrides.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    return json.dumps(data, indent=2) + "\n"


OSS_CHARTER_TEXT = charter_text()


def _subprocess_env(base_dir: Path) -> dict[str, str]:
    home = base_dir / "home"
    home.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in vint_support.AMBIENT_GIT}
    env.update(
        {
            "HOME": str(home),
            "REAL_HOME": str(home),
            "GIT_CONFIG_GLOBAL": "/dev/null",
        }
    )
    return env


def design_repo(
    tmp_path: Path,
    *,
    charter: str | None = OSS_CHARTER_TEXT,
    tasks: Mapping[str, str] | None = None,
    hld: str | None = None,
) -> Path:
    """Design fixture repository with `BASE_FILES` and an optional `.agents/config/charter.json`."""
    base = dict(BASE_FILES)
    if charter is not None:
        base[CHARTER_PATH] = charter
    return dtrp_support.make_design_repo(
        tmp_path, hld=hld, tasks=tasks, base_files=base
    )


def audit_epic(
    tmp_path: Path,
    *,
    main_charter: str | None,
    files: Mapping[str, str | None],
    registry: Mapping[str, object] | None = None,
) -> vint_support.FixtureEpic:
    """Audit fixture epic with `BASE_FILES`, optional charter on `main`, and one done task."""
    base: dict[str, str] = {"README.md": "demo\n", **BASE_FILES}
    if main_charter is not None:
        base[CHARTER_PATH] = main_charter
    task = vint_support.FixtureTask(
        stem="task_01_demo",
        allowed=tuple(files) or ("src/calc.py",),
        rows=(dtrp_support.AUDIT_GREEN_ROW,),
        files=files,
        red_na="the change is covered by the audit fixture",
    )
    render = vint_support.hld_text

    def hld_with_design_model(epic_dir: str) -> str:
        heading = "## Integration Test Plan"
        return render(epic_dir).replace(
            heading, dtrp_support.AUDIT_META_DATA + heading, 1
        )

    with mock.patch.object(vint_support, "hld_text", hld_with_design_model):
        return vint_support.make_fixture_epic(
            tmp_path,
            base_files=base,
            tasks=[task],
            registry=registry,
        )


def run_audit(
    epic: vint_support.FixtureEpic, *args: str
) -> subprocess.CompletedProcess[str]:
    """Run `audit_epic.py` in `epic.worktree` with isolated home directories."""
    return subprocess.run(
        [
            sys.executable,
            str(vint_support.script_path("audit_epic")),
            "--epic-dir",
            epic.epic_dir,
            "--base",
            epic.base,
            *args,
        ],
        cwd=epic.worktree,
        env=_subprocess_env(epic.repo.parent),
        capture_output=True,
        text=True,
        check=False,
    )


def ledger_entry(
    epic: str,
    *,
    gate: int = 4,
    revoked: bool = False,
    timestamp: str | None = None,
) -> dict[str, object]:
    """One gate-ledger JSONL entry; default timestamps strictly advance per call."""
    stamp = (
        timestamp
        if timestamp is not None
        else (_LEDGER_EPOCH + timedelta(seconds=next(_LEDGER_COUNTER))).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
    )
    entry: dict[str, object] = {
        "timestamp": stamp,
        "epic": epic,
        "gate": gate,
        "commit": "abc1234",
        "approved": (
            f"REVOKED: Gate {gate} withdrawn" if revoked else f"Gate {gate} passed"
        ),
        "deviations": "withdrawn" if revoked else "",
        "by": "developer",
    }
    if revoked:
        entry["status"] = "REVOKED"
    return entry


def queue_repo(
    tmp_path: Path,
    *,
    charter: str | None = OSS_CHARTER_TEXT,
    statuses: Mapping[str, str] | None = None,
    ledger: Sequence[Mapping[str, object]] | None = None,
) -> Path:
    """A git repository on `main` with committed epic HLDs and an untracked gate ledger."""
    effective_statuses: dict[str, str] = (
        {slug: "Packaged" for slug in _DEFAULT_QUEUE_SLUGS}
        if statuses is None
        else dict(statuses)
    )
    files: dict[str, str] = {
        ".gitignore": vint_support.DEFAULT_GITIGNORE + ".devtool/state/\n",
        "README.md": "# Queue Fixture\n",
    }
    if charter is not None:
        files[CHARTER_PATH] = charter
    for slug, status in effective_statuses.items():
        files[f".devtool/epic/{slug}/{slug}.md"] = (
            f"# {slug} High-Level Design\n\n## Meta Data\n\n"
            f"- **Epic name**: `{slug}`\n- **Status**: {status}\n"
        )
    repo = vint_support.make_repo(tmp_path, files)
    entries: Sequence[Mapping[str, object]] = (
        [ledger_entry(slug) for slug in effective_statuses]
        if ledger is None
        else ledger
    )
    if entries:
        state_dir = repo / ".devtool" / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        jsonl_path = state_dir / "gate_ledger.jsonl"
        jsonl_path.write_text(
            "".join(json.dumps(dict(entry)) + "\n" for entry in entries),
            encoding="utf-8",
        )
    return repo


def run_back_pressure(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run `scripts/back_pressure.py` of the kit in `repo` with isolated home directories."""
    return subprocess.run(
        [sys.executable, str(BACK_PRESSURE_SCRIPT), *args],
        cwd=repo,
        env=_subprocess_env(repo.parent),
        capture_output=True,
        text=True,
        check=False,
    )
