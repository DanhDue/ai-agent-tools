"""Shared support for the gate parity round 2 tests: quality repositories, base-gate runs and audited epics.

Everything is built inside the `tmp_path` of the calling test. The module uses the standard
library and `vint_support`; the other test modules are imported inside the functions that need
them, and it holds no test.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
from unittest import mock

import vint_support

KIT_ROOT = Path(__file__).resolve().parents[1]
QC_SCRIPTS = KIT_ROOT / "skills" / "quality_check" / "resources" / "scripts"
BASE_GATE = QC_SCRIPTS / "base_gate.py"
VERIFY = QC_SCRIPTS / "verify_polyglot_registry.py"
INTEGRATE = (
    KIT_ROOT
    / "skills"
    / "finishing-a-development-branch"
    / "resources"
    / "scripts"
    / "integrate_branch.py"
)

REGISTRY = ".agents/quality/check_quality.json"
RECEIPT = "build/quality/gate4_receipt.json"
EPIC_PATH = ".devtool/epic/demo"
GITIGNORE = "build/\n.devtool/state/\n.devtool/logs/\n.worktrees/\n"
# Variables of the calling process that a script under test must not inherit: the git repository
# pointers, and the heavy-slot marker of an outer quality run, which switches the host load gate off.
AMBIENT = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
    "D3NEXUS_HEAVY_SLOT_HELD_DIR",
)
GIT_IDENTITY = {
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Gpr Test",
    "GIT_AUTHOR_EMAIL": "gpr@example.com",
    "GIT_COMMITTER_NAME": "Gpr Test",
    "GIT_COMMITTER_EMAIL": "gpr@example.com",
}
APP_TEST = (
    "def test_demo_hp_01_app() -> None:\n"
    '    """[DEMO-HP-01] [Tier C - Integration] the app value is two."""\n'
    "    assert 2 == 2\n"
)


def env(tmp_path: Path, **overrides: str | None) -> dict[str, str]:
    """The process environment for a script run: a temporary home, none of the `AMBIENT` variables, no host gates.

    A value of `None` in `overrides` removes the variable.
    """
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    merged = {k: v for k, v in os.environ.items() if k not in AMBIENT}
    merged.update(GIT_IDENTITY)
    merged.update(
        {
            "HOME": str(home),
            "REAL_HOME": str(home),
            "D3NEXUS_HOST_LOAD_MAX": "0",
            "D3NEXUS_HOST_MEMORY_GATE": "0",
            "D3NEXUS_HEAVY_QUALITY_SLOTS": "0",
        }
    )
    for key, value in overrides.items():
        if value is None:
            merged.pop(key, None)
        else:
            merged[key] = value
    return merged


def run(
    tmp_path: Path,
    cwd: Path,
    script: Path,
    *args: str,
    **overrides: str | None,
) -> subprocess.CompletedProcess[str]:
    """Run a kit script to its end in `cwd`, with a time limit of four minutes."""
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=cwd,
        env=env(tmp_path, **overrides),
        capture_output=True,
        text=True,
        check=False,
        timeout=240,
    )


def start(tmp_path: Path, cwd: Path, script: Path, *args: str) -> subprocess.Popen[str]:
    """Start a kit script with its pipes open; the caller ends it by its own process id."""
    return subprocess.Popen(
        [sys.executable, str(script), *args],
        cwd=cwd,
        env=env(tmp_path),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def until(condition: Callable[[], bool], limit: float = 60) -> None:
    """Wait until `condition` holds; fail after `limit` seconds."""
    deadline = time.monotonic() + limit
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError(f"the condition did not hold within {limit} s")
        time.sleep(0.05)


def check(code: str) -> list[str]:
    """The command of a quality check that runs a piece of Python."""
    return [sys.executable, "-c", code]


def quality_files(
    checks: Mapping[str, Sequence[str]],
    profiles: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, str]:
    """The files of a quality repository: one provider `python`, whose checks are `checks`.

    The check `architecture` always passes and heads the profile `epic`, which demands one.
    The default profiles are `pr` with all checks and `epic` with all checks.
    """
    chosen = {"pr": list(checks), "epic": list(checks)}
    chosen.update({name: list(members) for name, members in (profiles or {}).items()})
    chosen["epic"] = [
        "architecture",
        *(n for n in chosen["epic"] if n != "architecture"),
    ]
    registry = {
        "schema_version": 1,
        "providers": [
            {
                "id": "python",
                "skill": "d3nexus:python-quality-check",
                "required": True,
                "profiles": ["pr", "epic"],
            }
        ],
    }
    manifest = {
        "schema_version": 1,
        "capabilities": {
            "architecture": check("print('architecture ok')"),
            **{name: list(command) for name, command in checks.items()},
        },
        "profiles": chosen,
    }
    return {
        ".gitignore": GITIGNORE,
        "src/app.py": "VALUE = 1\n",
        REGISTRY: json.dumps(registry, indent=2) + "\n",
        ".agents/quality/python-quality.json": json.dumps(manifest, indent=2) + "\n",
    }


def store_dir(repo: Path) -> Path:
    """The folder `d3nexus/base-gate` in the git common directory of `repo`."""
    common = vint_support.git(repo, "rev-parse", "--git-common-dir")
    return (repo / common).resolve() / "d3nexus" / "base-gate"


def stored(repo: Path) -> list[Path]:
    """The JSON files of the store, sorted; none when the store does not exist."""
    folder = store_dir(repo)
    return sorted(folder.glob("*.json")) if folder.is_dir() else []


def put_state(repo: Path, red: Sequence[str] = (), base: str = "main") -> Path:
    """Store a result for the code of `base` through `base_gate._write`: PASS, or RED with the named checks."""
    base_gate = vint_support.load_script_module("base_gate")
    path = store_dir(repo) / f"{base_gate.code_key(repo, base)}.json"
    payload = {
        "verdict": "RED" if red else "PASS",
        "red": [{"check": name, "output": [f"{name} failed"]} for name in red],
        "finished_at": time.time(),
        "source": "run",
    }
    base_gate._write(path, vint_support.git(repo, "rev-parse", base), payload)
    return path


def waiting_check(
    tmp_path: Path, red_from: int | None = None
) -> tuple[Path, Path, list[str]]:
    """The counter file, the flag file and a check that counts, waits for the flag and then passes.

    The check fails from its `red_from`-th run on; it gives up waiting after two minutes.
    """
    counter = tmp_path / "counter.txt"
    flag = tmp_path / "flag"
    code = (
        "import pathlib, sys, time\n"
        f"counter = pathlib.Path({str(counter)!r})\n"
        f"flag = pathlib.Path({str(flag)!r})\n"
        "with counter.open('a') as handle:\n"
        "    handle.write('run\\n')\n"
        "deadline = time.monotonic() + 120\n"
        "while not flag.exists() and time.monotonic() < deadline:\n"
        "    time.sleep(0.05)\n"
        "runs = len(counter.read_text().splitlines())\n"
        f"red_from = {red_from!r}\n"
        "sys.exit(1 if red_from is not None and runs >= red_from else 0)\n"
    )
    return counter, flag, check(code)


def _green_row() -> tuple[str, str, str, str, str]:
    import dtrp_support

    return dtrp_support.AUDIT_GREEN_ROW


def _fix_task(*, done: bool) -> vint_support.FixtureTask:
    return vint_support.FixtureTask(
        stem="task_01_fix",
        allowed=("src/app.py",),
        rows=(_green_row(),),
        files={"src/app.py": "VALUE = 2\n"},
        red_na="the change is covered by the fixture",
        done=done,
    )


def _app_task(*, done: bool) -> vint_support.FixtureTask:
    return vint_support.FixtureTask(
        stem="task_01_app",
        allowed=("src/app.py", "tests/test_app_integration.py"),
        rows=(_green_row(),),
        files={"src/app.py": "VALUE = 2\n", "tests/test_app_integration.py": APP_TEST},
        red_na="the change is covered by the fixture",
        done=done,
    )


def epic_repo(
    tmp_path: Path,
    checks: Mapping[str, Sequence[str]] | None = None,
    profiles: Mapping[str, Sequence[str]] | None = None,
) -> Path:
    """A quality repository on the branch `epic/demo`, cut from `main`, with the epic `demo` and its task `task_01_fix` still `todo`."""
    files = quality_files(checks or {"test": check("pass")}, profiles)
    repo = vint_support.make_repo(tmp_path, files)
    vint_support.git(repo, "checkout", "-q", "-b", "epic/demo")
    vint_support.commit(
        repo,
        "[DEMO] Add the epic documents",
        {
            f"{EPIC_PATH}/demo.md": vint_support.hld_text("demo"),
            f"{EPIC_PATH}/bdd_scenarios.md": vint_support.SCENARIOS,
            f"{EPIC_PATH}/task_01_fix.md": vint_support.mirror_text(
                _fix_task(done=False), "todo"
            ),
        },
    )
    return repo


def audited_epic(
    tmp_path: Path,
    checks: Mapping[str, Sequence[str]] | None = None,
    *,
    done: bool = True,
    evidence: bool = True,
) -> vint_support.FixtureEpic:
    """The audited epic `demo`: one task `task_01_app` that changes `src/app.py` and carries the test for `DEMO-HP-01`.

    With `done` and `evidence` true the task is done and its evidence is committed, so that
    `audit_epic.py --require-proof` passes once the proof exists. `evidence=False` removes the
    evidence file again in a commit of its own.
    """
    import dtrp_support

    render = vint_support.hld_text

    def hld_with_design_model(epic_dir: str) -> str:
        heading = "## Integration Test Plan"
        return render(epic_dir).replace(
            heading, dtrp_support.AUDIT_META_DATA + heading, 1
        )

    with mock.patch.object(vint_support, "hld_text", hld_with_design_model):
        fixture = vint_support.make_fixture_epic(
            tmp_path,
            base_files=quality_files(checks or {"test": check("pass")}),
            tasks=[_app_task(done=done)],
        )
    if done and not evidence:
        vint_support.commit(
            fixture.worktree,
            "[DEMO] Remove the evidence",
            {f"{EPIC_PATH}/evidence/task_01_app.json": None},
        )
    return fixture


def epic_run(
    tmp_path: Path, repo: Path, profile: str = "epic"
) -> subprocess.CompletedProcess[str]:
    """An epic run: the quality runner on `repo` with the profile, executing the checks against `main`."""
    return run(
        tmp_path,
        repo,
        VERIFY,
        REGISTRY,
        "--profile",
        profile,
        "--execute",
        "--base-ref",
        "main",
    )


def receipt(repo: Path) -> dict[str, Any]:
    """The parsed quality receipt of the checkout."""
    return json.loads((repo / RECEIPT).read_text(encoding="utf-8"))


def record_review(tmp_path: Path, repo: Path) -> subprocess.CompletedProcess[str]:
    """Run the stub review of `test_g4t_pre_review_gate._review` on `repo` and commit its record."""
    from test_g4t_pre_review_gate import _review

    proc, marker = _review(repo, tmp_path)
    if not marker.exists():
        raise AssertionError(proc.stdout + proc.stderr)
    vint_support.git(repo, "add", "-A")
    vint_support.git(repo, "commit", "-q", "-m", "[DEMO] Record review round 1")
    return proc
