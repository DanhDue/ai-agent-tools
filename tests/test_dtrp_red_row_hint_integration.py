"""Tier C integration tests for Task 04: the design-time warning for a RED row on a test-only task.

Covers BDD Scenarios:
- DTRP-EC-08: A RED row on a test-only task warns at design time
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import test_slqr_task_and_plan_contracts as slqr
import test_vint_amend_and_test_lock_integration as vint
import vint_support

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECK_CONTRACT = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "check_task_contract.py"
)

RULE = "RED row has no production file to fail on"
ALPHA_WARNING = f"warning: task_01_alpha: {RULE}"
ALPHA_LINE = (
    f'{ALPHA_WARNING}; use "RED: n/a — <reason>" '
    "or list the production file whose change the test needs"
)

ISOLATED_GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "DTRP Tester",
    "GIT_AUTHOR_EMAIL": "dtrp@example.com",
    "GIT_COMMITTER_NAME": "DTRP Tester",
    "GIT_COMMITTER_EMAIL": "dtrp@example.com",
}

HLD = (
    "# Demo Epic\n\n"
    "## Integration Test Plan\n\n"
    "Integration test roots: tests\n\n"
    "Protected paths: README.md\n\n"
    "Integration results: python3 -m pytest -q tests -> build/all.xml\n\n"
    "## Verification Environment\n\n"
    "Runs in temporary directories with no external variables.\n"
)

TABLE_HEADER = (
    "| ID | Phase | Command | Expect | Needs |\n"
    "|----|-------|---------|--------|-------|\n"
)


def _env(tmp_path: Path) -> dict[str, str]:
    """Environment with HOME and REAL_HOME inside tmp_path and lint tools stubbed onto PATH."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for tool in ("ruff", "mypy"):
        stub = bin_dir / tool
        stub.write_text("#!/bin/sh\nexit 0\n")
        stub.chmod(0o755)
    return {
        **os.environ,
        **ISOLATED_GIT_ENV,
        "HOME": str(home),
        "REAL_HOME": str(home),
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
    }


def _git(repo: Path, env: dict[str, str], *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )


def _task_md(stem: str, allowed: list[str], *, red: str) -> str:
    """Build a task file; red is "row" for a RED row or a reason for "RED: n/a"."""
    files = " ".join(a.removesuffix(" (new)") for a in allowed) or "tests/none.py"
    run = f"python3 -m pytest -q --tb=short --maxfail=3 {files}"
    rows = [
        f'| V2 | GREEN | `{run}` | exit 0; contains "passed" | — |',
        "| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_smoke.py` "
        '| exit 0; contains "passed" | — |',
        f"| V4 | TIER-B | `ruff check {files} && ruff format --check {files} && mypy {files} "
        "--ignore-missing-imports --follow-imports=silent` | exit 0 | — |",
        f"| V5 | TIER-C | `{run} --junitxml=build/{stem}.xml` "
        f"| exit 0; results build/{stem}.xml | — |",
    ]
    note = ""
    if red == "row":
        rows.insert(0, f'| V1 | RED | `{run}` | exit 1; contains "FAILED" | — |')
    else:
        note = f"\nRED: n/a — {red}\n"
    bullets = "".join(
        f"- `{a.removesuffix(' (new)')}`{' (new)' if a.endswith(' (new)') else ''}\n"
        for a in allowed
    )
    return (
        f'---\nstatus: "todo"\n---\n# Task\n\n'
        f"## Files\n\nAllowed files:\n{bullets}\n"
        "Read-only context:\n- `README.md` — repo note\n\n"
        f"## Verification\n\n{TABLE_HEADER}" + "\n".join(rows) + f"\n{note}\n"
        "## Definition of Done\n\n- [ ] All checks pass (V2, V3, V4, V5)\n\n"
        "## Stop and Report If\n\n- Contract mismatch.\n\n"
        "## Decisions Already Made\n\n- Grounded verification decision.\n"
    )


def _run_design(
    tmp_path: Path, tasks: dict[str, tuple[list[str], str]], *flags: str
) -> tuple[subprocess.CompletedProcess[str], dict[str, object]]:
    """Commit a repo holding one HLD and the tasks, run the contract checker, parse its JSON."""
    env = _env(tmp_path)
    repo = tmp_path / "repo"
    files = {
        ".gitignore": "build/\n",
        "README.md": "# Demo Repo\n",
        "src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n",
        "tests/test_smoke.py": "def test_smoke() -> None:\n    assert True\n",
        ".devtool/epic/demo/demo.md": HLD,
    }
    for stem, (allowed, red) in tasks.items():
        files[f".devtool/epic/demo/{stem}.md"] = _task_md(stem, allowed, red=red)
    for rel, content in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(content, encoding="utf-8")
    _git(repo, env, "init", "-q", "-b", "main")
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "base")
    hld = repo / ".devtool/epic/demo/demo.md"
    task_args = [str(repo / f".devtool/epic/demo/{stem}.md") for stem in tasks]
    proc = subprocess.run(
        [
            sys.executable,
            str(CHECK_CONTRACT),
            *flags,
            "--json",
            "--hld",
            str(hld),
            "--tasks",
            *task_args,
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc, json.loads(proc.stdout)


def _rule_warnings(payload: dict[str, object]) -> list[str]:
    warnings = payload["warnings"]
    assert isinstance(warnings, list)
    return [w for w in warnings if RULE in w]


def test_dtrp_ec_08_a_red_row_on_a_test_only_task_warns_at_design_time(
    tmp_path: Path,
) -> None:
    """[DTRP-EC-08] [Tier C - Integration] A RED row on a test-only task warns at design time."""
    proc, payload = _run_design(
        tmp_path,
        {
            "task_01_alpha": (["tests/test_calc.py (new)"], "row"),
            "task_02_beta": (["tests/test_fmt.py (new)"], "characterization"),
            "task_03_gamma": (["src/calc.py", "tests/test_gamma.py (new)"], "row"),
        },
        "--design",
    )

    warnings = payload["warnings"]
    assert isinstance(warnings, list)
    assert len([w for w in warnings if w.startswith(ALPHA_WARNING)]) == 1, warnings
    assert ALPHA_LINE in warnings, warnings
    assert not [w for w in warnings if "task_02_beta" in w or "task_03_gamma" in w]
    assert payload["problems"] == [], payload["problems"]
    assert payload["status"] == "PASS"
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize(
    ("allowed", "red", "exit_code"),
    [
        pytest.param([], "row", 1, id="no-allowed-files-entry"),
        pytest.param(["tests/test_calc.py (new)"], "characterization", 0, id="red-n-a"),
        pytest.param(
            ["src/calc.py", "tests/test_calc.py (new)"], "row", 0, id="production-file"
        ),
    ],
)
def test_dtrp_ec_08_these_tasks_do_not_warn(
    tmp_path: Path, allowed: list[str], red: str, exit_code: int
) -> None:
    """[DTRP-EC-08] [Tier C - Integration] A task with no entry, no RED row or a production file stays silent."""
    proc, payload = _run_design(tmp_path, {"task_01_alpha": (allowed, red)}, "--design")

    assert _rule_warnings(payload) == []
    assert proc.returncode == exit_code, proc.stderr


def test_dtrp_ec_08_the_rule_ignores_a_task_with_no_allowed_files_entry() -> None:
    """[DTRP-EC-08] [Tier C - Integration] The rule stays silent for a task with no Allowed files entry and warns for a test-only one."""
    module = vint_support.load_script_module("check_task_contract")
    rows = [SimpleNamespace(phase="RED"), SimpleNamespace(phase="GREEN")]
    silent = SimpleNamespace(warnings=[])
    flagged = SimpleNamespace(warnings=[])

    module.check_red_row_without_production_file(silent, "task_01_alpha", [], rows)
    module.check_red_row_without_production_file(
        flagged, "task_01_alpha", [SimpleNamespace(pattern="tests/test_calc.py")], rows
    )

    assert silent.warnings == []
    assert flagged.warnings == [ALPHA_LINE]


def test_dtrp_ec_08_outside_design_mode_the_warning_is_not_emitted(
    tmp_path: Path,
) -> None:
    """[DTRP-EC-08] [Tier C - Integration] Without --design a test-only task with a RED row does not warn."""
    _, payload = _run_design(
        tmp_path, {"task_01_alpha": (["tests/test_calc.py (new)"], "row")}
    )

    assert _rule_warnings(payload) == []


def _vint_ec_10_payload(tmp_path: Path) -> dict[str, Any]:
    """VINT-EC-10: `task_01_demo` holds a RED and a GREEN row on `tests/test_x.py` alone."""
    red = (
        "RED",
        "python3 -m pytest -q tests/test_x.py::test_x",
        'exit 1; contains "FAILED"',
    )
    tasks = {
        "task_01_demo": vint.task_text(
            "task_01_demo", ["- `tests/test_x.py`"], [red, vint.GREEN_ROW]
        )
    }
    return dict(vint.check_json(tmp_path, tasks, "--design"))


def _slqr_fr_04_forbid_payload(tmp_path: Path) -> dict[str, Any]:
    """SLQR-FR-04: `task_02_forbid` allows only the new `tests/test_rogue.py`."""
    repo = tmp_path / "fr04_repo"
    slqr._init_repo(repo)
    slqr._write_polyglot_manifests(
        repo,
        python_test_routing={
            "canonical_test_globs": [
                "tests/unit/**/test_*.py",
                "tests/integration/test_*.py",
            ],
            "forbidden_test_globs": ["tests/test_*.py", "scripts/test_*.py"],
            "paired_source_globs": ["src/api/**/*.py"],
        },
        web_test_routing={
            "canonical_test_globs": ["tests/js/*.test.mjs", "tests/e2e/"],
            "lcov_unit_test_globs": ["tests/js/*.test.mjs"],
            "cache_bust_extensions": [".js", ".css"],
        },
        web_target_dir="src/static",
    )
    slqr._write(repo, "src/api/__init__.py", "")
    slqr._write(
        repo, "src/static/app.js", "export function render() { return 'ok'; }\n"
    )
    slqr._write(
        repo,
        "src/static/index.html",
        '<!doctype html><html><head><script src="/static/app.js?v=20261128"></script></head></html>\n',
    )
    slqr._write(
        repo,
        "tests/js/app.test.mjs",
        "import test from 'node:test';\ntest('render', () => {});\n",
    )
    slqr._write(repo, "tests/e2e/app.spec.js", "console.log('e2e');\n")
    hld = slqr._write(repo, ".devtool/epic/demo/demo.md", slqr._hld_text())
    slqr._commit(repo, "fr04 base")
    task = slqr._write(
        repo,
        ".devtool/epic/demo/task_02_forbid.md",
        slqr._task_md(
            allowed=["tests/test_rogue.py (new)"],
            rows=[
                "| V1 | RED | `python3 -m pytest tests/test_rogue.py::test_rogue` | exit 1 | — |",
                "| V2 | GREEN | `python3 -m pytest tests/test_rogue.py` | exit 0 | — |",
                "| V3 | TIER-B | `uv run ruff check --extend-select F821,B904 tests/test_rogue.py && uv run mypy --strict tests/test_rogue.py` | exit 0 | — |",
                "| V4 | TIER-C | `python3 tool.py int` | exit 0; results build/out.xml | — |",
            ],
        ),
    )
    proc = slqr._run_contract(
        repo, "--design", "--json", "--hld", str(hld), "--tasks", str(task)
    )
    payload: dict[str, Any] = json.loads(proc.stdout)
    return payload


def _slqr_canon_payload(tmp_path: Path) -> dict[str, Any]:
    """SLQR edge cases: `task_01_canon` allows only the new `misc/test_stray.py`."""
    repo = tmp_path / "edge_cases_repo"
    slqr._init_repo(repo)
    slqr._write_polyglot_manifests(
        repo,
        python_test_routing={
            "canonical_test_globs": ["tests/unit/**/test_*.py"],
            "forbidden_test_globs": ["tests/test_*.py"],
            "paired_source_globs": ["src/api/**/*.py"],
        },
        web_target_dir="src/preview",
    )
    slqr._write(repo, "src/api/__init__.py", "")
    slqr._write(repo, "src/pkg/mod.py", "def mod() -> int:\n    return 1\n")
    slqr._write(repo, "misc/__init__.py", "")
    slqr._write(repo, "src/preview/static/app.js", "export const x = 1;\n")
    slqr._write(
        repo,
        "src/preview/static/index.html",
        '<!doctype html><script src="/app.js?v=1"></script>\n',
    )
    hld = slqr._write(repo, ".devtool/epic/demo/demo.md", slqr._hld_text())
    slqr._commit(repo, "edge base")
    task = slqr._write(
        repo,
        ".devtool/epic/demo/task_01_canon.md",
        slqr._task_md(
            allowed=["misc/test_stray.py (new)"],
            rows=[
                "| V1 | RED | `python3 -m pytest misc/test_stray.py::test_x` | exit 1 | — |",
                "| V2 | GREEN | `python3 -m pytest misc/test_stray.py` | exit 0 | — |",
                "| V3 | TIER-B | `uv run ruff check --extend-select F821,B904 misc/test_stray.py && uv run mypy --strict misc/test_stray.py` | exit 0 | — |",
                "| V4 | TIER-C | `python3 tool.py --base-ref {base_ref}` | exit 0; results build/out.xml | — |",
            ],
        ),
    )
    proc = slqr._run_contract(
        repo, "--design", "--json", "--hld", str(hld), "--tasks", str(task)
    )
    payload: dict[str, Any] = json.loads(proc.stdout)
    return payload


@pytest.mark.parametrize(
    "build_payload",
    [
        pytest.param(_vint_ec_10_payload, id="vint-ec-10"),
        pytest.param(_slqr_fr_04_forbid_payload, id="slqr-fr-04-forbid"),
        pytest.param(_slqr_canon_payload, id="slqr-canon"),
    ],
)
def test_dtrp_ec_08_no_pre_existing_fixture_gets_the_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    build_payload: Callable[[Path], dict[str, Any]],
) -> None:
    """[DTRP-EC-08] [Tier C - Integration] No fixture of a pre-existing test gets the RED-row warning (SE-19)."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))

    payload = build_payload(tmp_path)

    assert _rule_warnings(payload) == []
