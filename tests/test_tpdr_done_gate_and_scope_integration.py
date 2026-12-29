"""Done-gate Condition 4/5/8, MEASURE derived evidence, rerun diagnostics, and same-epic SCOPE tests.

Covers: TPDR-HP-02, TPDR-EC-02, TPDR-ST-02, TPDR-AR-02, TPDR-FR-02.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import vint_support as support

tc: Any = support.load_script_module("task_contract")
rtc: Any = support.load_script_module("run_task_checks")

EPIC = ".devtool/epic/demo"
LEGACY_TEST = (
    "def test_legacy_one():\n"
    "    assert 1 == 1\n\n\n"
    "def test_legacy_two():\n"
    "    assert 2 == 2\n"
)
LEGACY_TEST_EDITED = LEGACY_TEST.replace("2 == 2", "2 >= 0")
SHARED_TEST = (
    "def test_shared_one():\n"
    "    assert 10 == 10\n\n\n"
    "def test_shared_two():\n"
    "    assert 20 == 20\n"
)
SHARED_TEST_EDITED = SHARED_TEST.replace("20 == 20", "20 >= 10")
DEMO_INTEGRATION_TEST = (
    "def test_demo_hp_01_passes():\n"
    '    """[DEMO-HP-01] [Tier C - Integration] Demo check."""\n'
    "    assert True\n"
)


def _isolated_env(
    tmp_path: Path, extra: Mapping[str, str] | None = None
) -> dict[str, str]:
    home = tmp_path / "_isolated_home"
    xdg = tmp_path / "_isolated_xdg"
    home.mkdir(parents=True, exist_ok=True)
    xdg.mkdir(parents=True, exist_ok=True)
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("D3NEXUS_SLOT", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    }
    env["HOME"] = str(home)
    env["XDG_CONFIG_HOME"] = str(xdg)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        env.update(extra)
    return env


def _run_script(
    tmp_path: Path,
    script: str,
    *args: str,
    cwd: Path,
    extra_env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [support.sys.executable, str(support.script_path(script)), *args],
        cwd=cwd,
        env=_isolated_env(tmp_path, extra_env),
        capture_output=True,
        text=True,
        check=False,
    )


def _task_markdown(
    stem: str,
    *,
    status: str = "todo",
    allowed: Sequence[str] = (),
    evidence_files: Sequence[str] = (),
    rows: Sequence[tuple[str, str, str, str, str]] = (),
    red_na: str | None = None,
    done_checked: bool = False,
    covers: str = "DEMO-HP-01",
) -> str:
    table_rows = "".join(
        f"| {row_id} | {phase} | `{support.cell(cmd)}` | {support.cell(expect)} | {needs or '—'} |\n"
        for row_id, phase, cmd, expect, needs in rows
    )
    refs = ", ".join(row[0] for row in rows)
    allowed_block = "".join(f"- {item}\n" for item in allowed)
    evidence_block = (
        "\nEvidence files:\n" + "".join(f"- {item}\n" for item in evidence_files)
        if evidence_files
        else ""
    )
    mark = "x" if done_checked else " "
    note = " — exit 0" if done_checked else ""
    red_na_block = f"RED: n/a — {red_na}\n\n" if red_na else ""
    return (
        f'---\nid: "{stem}"\nstatus: "{status}"\n---\n\n# {stem}\n\n'
        f"## Files\n\nAllowed files:\n{allowed_block}{evidence_block}\n"
        f"## Verification\n\n{support.TABLE_HEAD}{table_rows}\n"
        f"{red_na_block}"
        f"## Definition of Done\n\n"
        f"- [{mark}] Task checks pass ({refs}){note}\n\n"
        f"## BDD Scenarios\n\nCovers: {covers}\n"
    )


def _hld_with_env(epic_dir: str = "demo") -> str:
    results = f"build/test-results/{epic_dir}.xml"
    return (
        f"# {epic_dir} High-Level Design\n\n"
        "## Verification Environment\n\n"
        "- Isolated temporary repository with no external dependencies.\n\n"
        "Integration test roots: tests\n"
        "Protected paths: .agents/quality/**\n"
        f"Integration results: python3 -m pytest -q --tb=short --junitxml={results} "
        f"tests -> {results}\n"
    )


def _tick_dod(mirror: Path, features: Path | None = None) -> None:
    for path in (mirror, features):
        if path is not None and path.is_file():
            text = path.read_text(encoding="utf-8")
            path.write_text(
                text.replace("- [ ] ", "- [x] ").replace(")\n", ") — exit 0\n", 1),
                encoding="utf-8",
            )


FIXTURE_GITIGNORE = "build/\n.worktrees/\n__pycache__/\n*.pyc\n.pytest_cache/\n"


def _make_py_repo(base: Path, files: Mapping[str, str]) -> Path:
    return support.make_repo(base, {".gitignore": FIXTURE_GITIGNORE, **files})


def _commit_only(repo: Path, message: str, files: Mapping[str, str | None]) -> str:
    """Write or delete `files` and commit ONLY those paths (leaving untracked evidence untouched)."""
    support.write_files(repo, files)
    support.git(repo, "add", "--", *files.keys())
    support.git(repo, "commit", "-q", "-m", message)
    return support.git(repo, "rev-parse", "HEAD")


def _build_code_task_repo(tmp_path: Path, name: str) -> tuple[Path, Path, Path]:
    base = tmp_path / name
    base.mkdir(parents=True, exist_ok=True)
    stem = "task_01_code"
    rows = [
        (
            "V1",
            "RED",
            "python3 -m pytest -q tests/test_app_integration.py::test_demo_hp_01_app",
            'exit 1; contains "FAILED"',
            "",
        ),
        (
            "V2",
            "GREEN",
            "python3 -m pytest -q tests/test_app_integration.py",
            'exit 0; contains "passed"',
            "",
        ),
        (
            "V3",
            "TIER-C",
            "python3 -m pytest -q --junitxml=build/test-results/demo.xml tests/test_app_integration.py",
            "exit 0; results build/test-results/demo.xml",
            "",
        ),
    ]
    task_text = _task_markdown(
        stem,
        allowed=("`src/app.py`",),
        rows=rows,
    )
    repo = _make_py_repo(
        base,
        {
            f"{EPIC}/demo.md": _hld_with_env("demo"),
            f"{EPIC}/bdd_scenarios.md": support.SCENARIOS,
            f"{EPIC}/{stem}.md": task_text,
            f".devtool/features/{stem}.md": task_text,
            "src/__init__.py": "",
            "src/app.py": "def compute() -> int:\n    return 1\n",
            "tests/test_app_integration.py": (
                "from src.app import compute\n\n\n"
                "def test_demo_hp_01_app():\n"
                '    """[DEMO-HP-01] [Tier C - Integration] Verify compute."""\n'
                "    assert compute() == 2\n"
            ),
        },
    )
    return repo, repo / f"{EPIC}/{stem}.md", repo / f".devtool/features/{stem}.md"


def _build_measure_only_repo(
    tmp_path: Path,
    name: str,
    *,
    with_derived: bool = True,
    derived_generated_by_verify: bool = True,
) -> tuple[Path, Path, Path]:
    base = tmp_path / name
    base.mkdir(parents=True, exist_ok=True)
    stem = "task_02_measure"
    raw_ev = f"{EPIC}/evidence/raw.json"
    summary_ev = f"{EPIC}/evidence/summary.md"
    evidence_bullets = [f"`{raw_ev}` (new)"]
    if with_derived:
        evidence_bullets.append(f"`{summary_ev}` (derived)")
    green_cmd = (
        f"python3 scripts/derive.py {raw_ev} {summary_ev}"
        if (with_derived and derived_generated_by_verify)
        else "python3 -c \"print('ok')\""
    )
    rows = [
        ("V1", "MEASURE", f"python3 scripts/measure.py {raw_ev}", "exit 0", ""),
        ("V2", "GREEN", green_cmd, "exit 0", ""),
        (
            "V3",
            "TIER-C",
            "python3 -m pytest -q --junitxml=build/test-results/demo.xml tests/test_measure_integration.py",
            "exit 0; results build/test-results/demo.xml",
            "",
        ),
    ]
    task_text = _task_markdown(
        stem,
        allowed=("`scripts/measure.py`",),
        evidence_files=evidence_bullets,
        rows=rows,
        red_na="measurement-only task producing evidence files",
    )
    repo = _make_py_repo(
        base,
        {
            f"{EPIC}/demo.md": _hld_with_env("demo"),
            f"{EPIC}/bdd_scenarios.md": support.SCENARIOS,
            f"{EPIC}/{stem}.md": task_text,
            f".devtool/features/{stem}.md": task_text,
            "scripts/measure.py": (
                "import json, sys\n"
                "from pathlib import Path\n"
                "p = Path(sys.argv[1])\n"
                "p.parent.mkdir(parents=True, exist_ok=True)\n"
                'p.write_text(json.dumps({"latency_ms": 12}) + "\\n", encoding="utf-8")\n'
            ),
            "scripts/derive.py": (
                "import json, sys\n"
                "from pathlib import Path\n"
                'data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))\n'
                "out = Path(sys.argv[2])\n"
                "out.parent.mkdir(parents=True, exist_ok=True)\n"
                'out.write_text(f"# Summary\\nlatency={data[\'latency_ms\']}\\n", encoding="utf-8")\n'
            ),
            "tests/test_measure_integration.py": DEMO_INTEGRATION_TEST,
        },
    )
    return repo, repo / f"{EPIC}/{stem}.md", repo / f".devtool/features/{stem}.md"


def test_tpdr_hp_02_done_gate_devtool_ancestor_derived_and_measure_only(
    tmp_path: Path,
) -> None:
    """[TPDR-HP-02] [Tier C - Integration] Done gate accepts .devtool/-only ancestor commits on code tasks and (derived) Evidence files on RED: n/a measurement-only tasks."""
    # (a) Code-changing task with .devtool/-only ancestor commit between red.head and verify.head.
    repo_a, mirror_a, features_a = _build_code_task_repo(tmp_path, "code_task")
    red_a = _run_script(tmp_path, "run_task_checks", "red", str(mirror_a), cwd=repo_a)
    assert red_a.returncode == 0, red_a.stdout + red_a.stderr

    _commit_only(
        repo_a,
        "[DEMO] Mid-Stage-3 contract amendment note",
        {f"{EPIC}/amendment_note.md": "# Amendment\n\nClarified non-RED detail.\n"},
    )
    support.write_files(repo_a, {"src/app.py": "def compute() -> int:\n    return 2\n"})
    verify_a = _run_script(
        tmp_path, "run_task_checks", "verify", str(mirror_a), cwd=repo_a
    )
    assert verify_a.returncode == 0, verify_a.stdout + verify_a.stderr
    _tick_dod(mirror_a, features_a)

    assert tc.evaluate_done_gate(mirror_a) == []
    status_a = _run_script(
        tmp_path, "run_task_checks", "status", str(mirror_a), cwd=repo_a
    )
    assert status_a.returncode == 0, status_a.stdout + status_a.stderr
    assert "done gate: PASS" in status_a.stdout

    # (b) RED: n/a measurement-only task with primary raw.json and derived summary.md.
    repo_b, mirror_b, features_b = _build_measure_only_repo(tmp_path, "measure_task")
    support.git(repo_b, "checkout", "-q", "-b", "epic/demo")
    measure_b = _run_script(
        tmp_path, "run_task_checks", "measure", str(mirror_b), cwd=repo_b
    )
    assert measure_b.returncode == 0, measure_b.stdout + measure_b.stderr
    verify_b = _run_script(
        tmp_path, "run_task_checks", "verify", str(mirror_b), cwd=repo_b
    )
    assert verify_b.returncode == 0, verify_b.stdout + verify_b.stderr

    ev_data = json.loads(
        (repo_b / f"{EPIC}/evidence/task_02_measure.json").read_text(encoding="utf-8")
    )
    assert ev_data["runs"]["verify"]["patch_id"] is None
    assert f"{EPIC}/evidence/raw.json" in ev_data["runs"]["measure"]["evidence_digests"]
    assert (
        f"{EPIC}/evidence/summary.md"
        not in ev_data["runs"]["measure"]["evidence_digests"]
    )
    assert (
        f"{EPIC}/evidence/summary.md" in ev_data["runs"]["verify"]["evidence_digests"]
    )

    _tick_dod(mirror_b, features_b)
    assert tc.evaluate_done_gate(mirror_b) == []
    status_b = _run_script(
        tmp_path, "run_task_checks", "status", str(mirror_b), cwd=repo_b
    )
    assert status_b.returncode == 0, status_b.stdout + status_b.stderr
    assert "done gate: PASS" in status_b.stdout

    # Commit measurement-only task as done and run audit_epic.py cleanly.
    done_text = mirror_b.read_text(encoding="utf-8").replace(
        'status: "todo"', 'status: "done"'
    )
    mirror_b.write_text(done_text, encoding="utf-8")
    features_b.write_text(done_text, encoding="utf-8")
    support.git(repo_b, "add", "-A")
    support.git(repo_b, "commit", "-q", "-m", "[DEMO] Complete measurement-only task")

    audit_b = _run_script(
        tmp_path,
        "audit_epic",
        "--epic-dir",
        "demo",
        "--base",
        "main",
        "--critic-not-due",
        cwd=repo_b,
    )
    assert audit_b.returncode == 0, audit_b.stdout + audit_b.stderr
    assert "task_02_measure: PASS" in audit_b.stdout


def test_tpdr_ec_02_same_epic_new_test_exempted_while_pre_epic_locked(
    tmp_path: Path,
) -> None:
    """[TPDR-EC-02] [Tier C - Integration] Same-epic (new) test file is exempted from SCOPE (amend) while pre-epic tracked tests remain locked."""
    base = tmp_path / "same_epic_scope"
    base.mkdir()
    task1_rows = [
        ("V1", "GREEN", "python3 -m pytest -q tests/test_epic_shared.py", "exit 0", "")
    ]
    task2_rows = [
        ("V1", "GREEN", "python3 -c \"print('ok')\"", "exit 0", ""),
    ]
    t1_todo = _task_markdown(
        "task_01_shared",
        status="todo",
        allowed=("`tests/test_epic_shared.py` (new)",),
        rows=task1_rows,
        red_na="creates shared test file",
    )
    t2_todo = _task_markdown(
        "task_02_extend",
        status="todo",
        allowed=("`tests/test_epic_shared.py`", "`tests/test_legacy.py`"),
        rows=task2_rows,
        red_na="extends shared test file",
    )
    repo = _make_py_repo(
        base,
        {
            f"{EPIC}/demo.md": _hld_with_env("demo"),
            f"{EPIC}/bdd_scenarios.md": support.SCENARIOS,
            f"{EPIC}/task_01_shared.md": t1_todo,
            ".devtool/features/task_01_shared.md": t1_todo,
            f"{EPIC}/task_02_extend.md": t2_todo,
            ".devtool/features/task_02_extend.md": t2_todo,
            "tests/test_legacy.py": LEGACY_TEST,
        },
    )

    # Complete Task 01 creating tests/test_epic_shared.py (new) with real verify evidence.
    support.write_files(repo, {"tests/test_epic_shared.py": SHARED_TEST})
    v1 = _run_script(
        tmp_path,
        "run_task_checks",
        "verify",
        str(repo / f"{EPIC}/task_01_shared.md"),
        cwd=repo,
    )
    assert v1.returncode == 0, v1.stdout + v1.stderr
    t1_done = t1_todo.replace('status: "todo"', 'status: "done"').replace(
        "- [ ] ", "- [x] "
    )
    support.commit(
        repo,
        "[DEMO] Complete task_01_shared",
        {
            f"{EPIC}/task_01_shared.md": t1_done,
            ".devtool/features/task_01_shared.md": t1_done,
        },
    )

    # Task 02 modifies ONLY same-epic (new) tests/test_epic_shared.py -> SCOPE PASS.
    support.write_files(repo, {"tests/test_epic_shared.py": SHARED_TEST_EDITED})
    mirror2 = repo / f"{EPIC}/task_02_extend.md"
    v2_shared = _run_script(
        tmp_path, "run_task_checks", "verify", str(mirror2), cwd=repo
    )
    assert v2_shared.returncode == 0, v2_shared.stdout + v2_shared.stderr
    ev2 = json.loads(
        (repo / f"{EPIC}/evidence/task_02_extend.json").read_text(encoding="utf-8")
    )
    scope_shared = next(r for r in ev2["runs"]["verify"]["rows"] if r["id"] == "SCOPE")
    assert scope_shared["outcome"] == "PASS"
    assert scope_shared["violations"] == []

    # Now restore shared test and modify pre-epic tests/test_legacy.py without (amend) -> SCOPE FAIL.
    support.write_files(
        repo,
        {
            "tests/test_epic_shared.py": SHARED_TEST,
            "tests/test_legacy.py": LEGACY_TEST_EDITED,
        },
    )
    v2_legacy = _run_script(
        tmp_path, "run_task_checks", "verify", str(mirror2), cwd=repo
    )
    assert v2_legacy.returncode == 1
    ev2_legacy = json.loads(
        (repo / f"{EPIC}/evidence/task_02_extend.json").read_text(encoding="utf-8")
    )
    scope_legacy = next(
        r for r in ev2_legacy["runs"]["verify"]["rows"] if r["id"] == "SCOPE"
    )
    assert scope_legacy["outcome"] == "FAIL"
    assert (
        "existing test modified without (amend): tests/test_legacy.py"
        in scope_legacy["violations"]
    )


def test_tpdr_st_02_verify_preserves_rerun_after_failure_and_slot_diagnostic(
    tmp_path: Path,
) -> None:
    """[TPDR-ST-02] [Tier C - Integration] run_task_checks verify preserves rerun_after_failure across repeated passing reruns and attaches slot diagnostics."""
    base = tmp_path / "rerun_diag"
    base.mkdir()
    flag_file = tmp_path / "fail_regression_flag"
    flag_file.write_text("fail\n", encoding="utf-8")
    stem = "task_01_rerun"
    rows = [
        (
            "V1",
            "RED",
            "python3 -m pytest -q tests/test_app_integration.py",
            'exit 1; contains "FAILED"',
            "",
        ),
        (
            "V2",
            "REGRESSION",
            f"python3 -c \"import pathlib, sys; sys.exit(1 if pathlib.Path('{flag_file}').exists() else 0)\"",
            "exit 0",
            "",
        ),
        (
            "V3",
            "GREEN",
            "python3 -m pytest -q tests/test_app_integration.py",
            'exit 0; contains "passed"',
            "",
        ),
    ]
    task_text = _task_markdown(stem, allowed=("`src/app.py`",), rows=rows)
    repo = _make_py_repo(
        base,
        {
            f"{EPIC}/demo.md": _hld_with_env("demo"),
            f"{EPIC}/bdd_scenarios.md": support.SCENARIOS,
            f"{EPIC}/{stem}.md": task_text,
            f".devtool/features/{stem}.md": task_text,
            "src/__init__.py": "",
            "src/app.py": "def compute() -> int:\n    return 1\n",
            "tests/test_app_integration.py": (
                "from src.app import compute\n\n\n"
                "def test_demo_hp_01_app():\n"
                "    assert compute() == 2\n"
            ),
        },
    )
    mirror = repo / f"{EPIC}/{stem}.md"
    ev_path = repo / f"{EPIC}/evidence/{stem}.json"
    slot_env = {"D3NEXUS_SLOT": "1"}

    red1 = _run_script(
        tmp_path, "run_task_checks", "red", str(mirror), cwd=repo, extra_env=slot_env
    )
    assert red1.returncode == 0, red1.stdout + red1.stderr

    support.write_files(repo, {"src/app.py": "def compute() -> int:\n    return 2\n"})

    # Attempt 1: REGRESSION row V2 fails.
    att1 = _run_script(
        tmp_path, "run_task_checks", "verify", str(mirror), cwd=repo, extra_env=slot_env
    )
    assert att1.returncode == 1

    # Attempt 2: REGRESSION row V2 passes -> rerun_after_failure=True, V2 recorded, slot diagnostic attached.
    flag_file.unlink()
    att2 = _run_script(
        tmp_path, "run_task_checks", "verify", str(mirror), cwd=repo, extra_env=slot_env
    )
    assert att2.returncode == 0, att2.stdout + att2.stderr
    ev2 = json.loads(ev_path.read_text(encoding="utf-8"))["runs"]["verify"]
    assert ev2.get("rerun_after_failure") is True
    assert ev2.get("prior_failed_rows") == ["V2"]
    assert "D3NEXUS_SLOT=1" in str(ev2.get("shared_state_diagnostic", ""))

    # Attempt 3: second passing rerun -> rerun_after_failure, prior_failed_rows, and slot diagnostic preserved.
    att3 = _run_script(
        tmp_path, "run_task_checks", "verify", str(mirror), cwd=repo, extra_env=slot_env
    )
    assert att3.returncode == 0, att3.stdout + att3.stderr
    ev3 = json.loads(ev_path.read_text(encoding="utf-8"))["runs"]["verify"]
    assert ev3.get("rerun_after_failure") is True
    assert ev3.get("prior_failed_rows") == ["V2"]
    assert "D3NEXUS_SLOT=1" in str(ev3.get("shared_state_diagnostic", ""))

    # Fresh RED run resets rerun_after_failure state even within the same wall-clock second.
    support.write_files(repo, {"src/app.py": "def compute() -> int:\n    return 1\n"})
    red2 = _run_script(
        tmp_path, "run_task_checks", "red", str(mirror), cwd=repo, extra_env=slot_env
    )
    assert red2.returncode == 0, red2.stdout + red2.stderr
    support.write_files(repo, {"src/app.py": "def compute() -> int:\n    return 2\n"})
    att4 = _run_script(
        tmp_path, "run_task_checks", "verify", str(mirror), cwd=repo, extra_env=slot_env
    )
    assert att4.returncode == 0, att4.stdout + att4.stderr
    ev4 = json.loads(ev_path.read_text(encoding="utf-8"))["runs"]["verify"]
    assert not ev4.get("rerun_after_failure")
    assert "prior_failed_rows" not in ev4


def test_tpdr_ar_02_condition_5_rejects_non_devtool_revert_merge_and_over_20_commits(
    tmp_path: Path,
) -> None:
    """[TPDR-AR-02] [Tier C - Integration] Condition 5 rejects non-.devtool/ commits, edit-plus-revert pairs, merge commits, or >20 commits between red.head and verify.head."""
    expected_msg = "condition 5: red and verify were recorded on different commits"

    # (a) Intervening commit modifies src/app.py.
    repo_a, mirror_a, features_a = _build_code_task_repo(tmp_path, "ar_non_devtool")
    assert (
        _run_script(
            tmp_path, "run_task_checks", "red", str(mirror_a), cwd=repo_a
        ).returncode
        == 0
    )
    _commit_only(
        repo_a,
        "[DEMO] Touch production file",
        {"src/app.py": "def compute() -> int:\n    return 99\n"},
    )
    support.write_files(repo_a, {"src/app.py": "def compute() -> int:\n    return 2\n"})
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror_a), cwd=repo_a
        ).returncode
        == 0
    )
    _tick_dod(mirror_a, features_a)
    assert expected_msg in tc.evaluate_done_gate(mirror_a)

    # (b) Intervening edit + revert commit pair so endpoint diff is empty.
    repo_b, mirror_b, features_b = _build_code_task_repo(tmp_path, "ar_edit_revert")
    assert (
        _run_script(
            tmp_path, "run_task_checks", "red", str(mirror_b), cwd=repo_b
        ).returncode
        == 0
    )
    edit_sha = _commit_only(
        repo_b,
        "[DEMO] Temporary edit to src/app.py",
        {"src/app.py": "def compute() -> int:\n    return 42\n"},
    )
    support.git(repo_b, "revert", "--no-edit", edit_sha)
    support.write_files(repo_b, {"src/app.py": "def compute() -> int:\n    return 2\n"})
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror_b), cwd=repo_b
        ).returncode
        == 0
    )
    _tick_dod(mirror_b, features_b)
    assert expected_msg in tc.evaluate_done_gate(mirror_b)

    # (c) Merge commit between red.head and verify.head (even touching only .devtool/).
    repo_c, mirror_c, features_c = _build_code_task_repo(tmp_path, "ar_merge_commit")
    assert (
        _run_script(
            tmp_path, "run_task_checks", "red", str(mirror_c), cwd=repo_c
        ).returncode
        == 0
    )
    support.git(repo_c, "checkout", "-q", "-b", "side")
    _commit_only(
        repo_c,
        "[DEMO] Side .devtool note",
        {f"{EPIC}/side_note.md": "side\n"},
    )
    support.git(repo_c, "checkout", "-q", "main")
    _commit_only(
        repo_c,
        "[DEMO] Main .devtool note",
        {f"{EPIC}/main_note.md": "main\n"},
    )
    support.git(repo_c, "merge", "--no-ff", "-m", "[DEMO] Merge side", "side")
    support.write_files(repo_c, {"src/app.py": "def compute() -> int:\n    return 2\n"})
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror_c), cwd=repo_c
        ).returncode
        == 0
    )
    _tick_dod(mirror_c, features_c)
    assert expected_msg in tc.evaluate_done_gate(mirror_c)

    # (d) 21 .devtool/-only commits (> 20 limit) fails; 20 commits passes.
    repo_d, mirror_d, features_d = _build_code_task_repo(tmp_path, "ar_over_20")
    assert (
        _run_script(
            tmp_path, "run_task_checks", "red", str(mirror_d), cwd=repo_d
        ).returncode
        == 0
    )
    for idx in range(20):
        _commit_only(
            repo_d,
            f"[DEMO] Doc note {idx}",
            {f"{EPIC}/note_{idx}.md": f"note {idx}\n"},
        )
    support.write_files(repo_d, {"src/app.py": "def compute() -> int:\n    return 2\n"})
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror_d), cwd=repo_d
        ).returncode
        == 0
    )
    _tick_dod(mirror_d, features_d)
    assert tc.evaluate_done_gate(mirror_d) == []

    # Add 21st .devtool/-only commit (stash/re-apply edit to verify on commit 21).
    support.write_files(repo_d, {"src/app.py": "def compute() -> int:\n    return 1\n"})
    _commit_only(
        repo_d,
        "[DEMO] Doc note 20 (21st commit)",
        {f"{EPIC}/note_20.md": "note 20\n"},
    )
    support.write_files(repo_d, {"src/app.py": "def compute() -> int:\n    return 2\n"})
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror_d), cwd=repo_d
        ).returncode
        == 0
    )
    assert expected_msg in tc.evaluate_done_gate(mirror_d)


def test_tpdr_fr_02_design_flags_unwritten_measure_and_cond8_rejects_missing_derived(
    tmp_path: Path,
) -> None:
    """[TPDR-FR-02] [Tier C - Integration] Design check flags MEASURE rows reading unwritten Evidence files and Condition 8 rejects missing or mismatched Evidence files."""
    # (a) MEASURE row reads an Evidence file not written by an earlier row and not tracked at HEAD.
    base_a = tmp_path / "fr_design_measure"
    base_a.mkdir()
    unwritten_ev = f"{EPIC}/evidence/unwritten_metrics.json"
    task_a = _task_markdown(
        "task_01_bad_measure",
        allowed=("`scripts/read_metrics.py`",),
        evidence_files=(f"`{unwritten_ev}`",),
        rows=(
            (
                "V1",
                "MEASURE",
                f"python3 scripts/read_metrics.py {unwritten_ev}",
                "exit 0",
                "",
            ),
            (
                "V2",
                "GREEN",
                "python3 -m pytest -q tests/test_measure_integration.py",
                "exit 0",
                "",
            ),
            (
                "V3",
                "TIER-C",
                "python3 -m pytest -q --junitxml=build/test-results/demo.xml tests/test_measure_integration.py",
                "exit 0; results build/test-results/demo.xml",
                "",
            ),
        ),
        red_na="measurement-only task",
    )
    repo_a = _make_py_repo(
        base_a,
        {
            f"{EPIC}/demo.md": _hld_with_env("demo"),
            f"{EPIC}/bdd_scenarios.md": support.SCENARIOS,
            f"{EPIC}/task_01_bad_measure.md": task_a,
            "scripts/read_metrics.py": "import sys\nprint(sys.argv[1])\n",
            "tests/test_measure_integration.py": DEMO_INTEGRATION_TEST,
        },
    )
    design_res = _run_script(
        tmp_path,
        "check_task_contract",
        "--design",
        "--hld",
        str(repo_a / f"{EPIC}/demo.md"),
        "--tasks",
        str(repo_a / f"{EPIC}/task_01_bad_measure.md"),
        cwd=repo_a,
    )
    assert design_res.returncode == 1
    assert unwritten_ev in (design_res.stdout + design_res.stderr)

    # (b) Task whose (derived) Evidence file is missing at status time -> Condition 8 fails naming it.
    repo_b, mirror_b, features_b = _build_measure_only_repo(
        tmp_path,
        "fr_missing_derived",
        with_derived=True,
        derived_generated_by_verify=False,
    )
    assert (
        _run_script(
            tmp_path, "run_task_checks", "measure", str(mirror_b), cwd=repo_b
        ).returncode
        == 0
    )
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror_b), cwd=repo_b
        ).returncode
        == 0
    )
    _tick_dod(mirror_b, features_b)
    problems_missing = tc.evaluate_done_gate(mirror_b)
    assert any(
        p.startswith("condition 8:") and f"{EPIC}/evidence/summary.md" in p
        for p in problems_missing
    ), problems_missing

    # Also confirm mismatched derived digest after verify fails Condition 8 naming the derived file.
    repo_c, mirror_c, features_c = _build_measure_only_repo(
        tmp_path,
        "fr_mismatched_derived",
        with_derived=True,
        derived_generated_by_verify=True,
    )
    assert (
        _run_script(
            tmp_path, "run_task_checks", "measure", str(mirror_c), cwd=repo_c
        ).returncode
        == 0
    )
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror_c), cwd=repo_c
        ).returncode
        == 0
    )
    _tick_dod(mirror_c, features_c)
    (repo_c / f"{EPIC}/evidence/summary.md").write_text(
        "# Tampered after verify\n", encoding="utf-8"
    )
    problems_mismatch = tc.evaluate_done_gate(mirror_c)
    assert any(
        p.startswith("condition 8:") and f"{EPIC}/evidence/summary.md" in p
        for p in problems_mismatch
    ), problems_mismatch


def test_measure_resume_skips_derived_evidence_and_rechecks_primary(
    tmp_path: Path,
) -> None:
    """`measure --resume` skips `(derived)` evidence files while re-running if a primary evidence file changes."""
    repo, mirror, _ = _build_measure_only_repo(tmp_path, "measure_resume")
    assert (
        _run_script(
            tmp_path, "run_task_checks", "measure", str(mirror), cwd=repo
        ).returncode
        == 0
    )
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror), cwd=repo
        ).returncode
        == 0
    )
    # Derived summary.md exists and is modified after measure -> measure --resume MUST still hit cache!
    (repo / f"{EPIC}/evidence/summary.md").write_text(
        "# Updated derived artifact\n", encoding="utf-8"
    )
    resumed = _run_script(
        tmp_path, "run_task_checks", "measure", "--resume", str(mirror), cwd=repo
    )
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert "MEASURE resumed (cached PASS)" in resumed.stdout

    # Mutating primary raw.json MUST force a fresh measure run (no cached PASS).
    (repo / f"{EPIC}/evidence/raw.json").write_text(
        '{"latency_ms": 999}\n', encoding="utf-8"
    )
    rerun = _run_script(
        tmp_path, "run_task_checks", "measure", "--resume", str(mirror), cwd=repo
    )
    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert "MEASURE resumed (cached PASS)" not in rerun.stdout


def test_condition_5_rejects_altered_red_row_and_src_to_devtool_rename(
    tmp_path: Path,
) -> None:
    """Condition 5 rejects .devtool/-only commits that alter RED rows or rename non-.devtool/ files."""
    expected_msg = "condition 5: red and verify were recorded on different commits"

    # (a) .devtool/-only commit changes RED command in task table.
    repo_a, mirror_a, features_a = _build_code_task_repo(tmp_path, "red_row_changed")
    assert (
        _run_script(
            tmp_path, "run_task_checks", "red", str(mirror_a), cwd=repo_a
        ).returncode
        == 0
    )
    altered = mirror_a.read_text(encoding="utf-8").replace(
        "tests/test_app_integration.py::test_demo_hp_01_app",
        "tests/test_app_integration.py -k test_demo_hp_01_app",
    )
    _commit_only(
        repo_a,
        "[DEMO] Alter RED row command",
        {
            f"{EPIC}/task_01_code.md": altered,
            ".devtool/features/task_01_code.md": altered,
        },
    )
    support.write_files(repo_a, {"src/app.py": "def compute() -> int:\n    return 2\n"})
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror_a), cwd=repo_a
        ).returncode
        == 0
    )
    _tick_dod(mirror_a, features_a)
    assert expected_msg in tc.evaluate_done_gate(mirror_a)

    # (b) Commit renames src/extra.py -> .devtool/epic/demo/extra.py (must be caught via --no-renames).
    repo_b, mirror_b, features_b = _build_code_task_repo(tmp_path, "rename_escape")
    updated_b = mirror_b.read_text(encoding="utf-8").replace(
        "- `src/app.py`\n", "- `src/app.py`\n- `src/extra.py`\n", 1
    )
    support.commit(
        repo_b,
        "[DEMO] Add src/extra.py",
        {
            "src/extra.py": "X = 1\n",
            f"{EPIC}/task_01_code.md": updated_b,
            ".devtool/features/task_01_code.md": updated_b,
        },
    )
    assert (
        _run_script(
            tmp_path, "run_task_checks", "red", str(mirror_b), cwd=repo_b
        ).returncode
        == 0
    )
    support.git(repo_b, "mv", "src/extra.py", f"{EPIC}/extra.py")
    support.git(repo_b, "commit", "-q", "-m", "[DEMO] Rename src file into .devtool")
    support.write_files(repo_b, {"src/app.py": "def compute() -> int:\n    return 2\n"})
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror_b), cwd=repo_b
        ).returncode
        == 0
    )
    _tick_dod(mirror_b, features_b)
    assert expected_msg in tc.evaluate_done_gate(mirror_b)


def test_measure_only_with_red_same_tree_and_audit_epic_derived_mismatch(
    tmp_path: Path,
) -> None:
    """Measurement-only task with RED passes Cond 4/5 when tree unchanged and red.finished <= verify.started; audit_epic catches tampered derived digest."""
    base = tmp_path / "measure_with_red"
    base.mkdir()
    stem = "task_01_mred"
    raw_ev = f"{EPIC}/evidence/raw.json"
    summary_ev = f"{EPIC}/evidence/summary.md"
    task_text = _task_markdown(
        stem,
        allowed=("`scripts/measure.py`",),
        evidence_files=(f"`{raw_ev}` (new)", f"`{summary_ev}` (derived)"),
        rows=(
            (
                "V1",
                "RED",
                f"python3 -c \"import pathlib, sys; sys.exit(0 if pathlib.Path('{raw_ev}').is_file() else 1)\"",
                "exit non-zero",
                "",
            ),
            ("V2", "MEASURE", f"python3 scripts/measure.py {raw_ev}", "exit 0", ""),
            (
                "V3",
                "GREEN",
                f"python3 scripts/derive.py {raw_ev} {summary_ev}",
                "exit 0",
                "",
            ),
            (
                "V4",
                "TIER-C",
                "python3 -m pytest -q --junitxml=build/test-results/demo.xml tests/test_measure_integration.py",
                "exit 0; results build/test-results/demo.xml",
                "",
            ),
        ),
    )
    repo = _make_py_repo(
        base,
        {
            f"{EPIC}/demo.md": _hld_with_env("demo"),
            f"{EPIC}/bdd_scenarios.md": support.SCENARIOS,
            f"{EPIC}/{stem}.md": task_text,
            f".devtool/features/{stem}.md": task_text,
            "scripts/measure.py": (
                "import sys\nfrom pathlib import Path\n"
                'p = Path(sys.argv[1]); p.parent.mkdir(parents=True, exist_ok=True); p.write_text("{\\"ok\\": true}\\n")\n'
            ),
            "scripts/derive.py": (
                "import sys\nfrom pathlib import Path\n"
                'p = Path(sys.argv[2]); p.parent.mkdir(parents=True, exist_ok=True); p.write_text("# derived\\n")\n'
            ),
            "tests/test_measure_integration.py": DEMO_INTEGRATION_TEST,
        },
    )
    support.git(repo, "checkout", "-q", "-b", "epic/demo")
    mirror = repo / f"{EPIC}/{stem}.md"
    features = repo / f".devtool/features/{stem}.md"
    assert (
        _run_script(
            tmp_path, "run_task_checks", "red", str(mirror), cwd=repo
        ).returncode
        == 0
    )
    assert (
        _run_script(
            tmp_path, "run_task_checks", "measure", str(mirror), cwd=repo
        ).returncode
        == 0
    )
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror), cwd=repo
        ).returncode
        == 0
    )
    _tick_dod(mirror, features)
    assert tc.evaluate_done_gate(mirror) == []

    # Tamper summary.md before committing -> audit_epic MUST fail on derived digest mismatch.
    (repo / summary_ev).write_text("# tampered\n", encoding="utf-8")
    done_text = mirror.read_text(encoding="utf-8").replace(
        'status: "todo"', 'status: "done"'
    )
    mirror.write_text(done_text, encoding="utf-8")
    features.write_text(done_text, encoding="utf-8")
    support.git(repo, "add", "-A")
    support.git(repo, "commit", "-q", "-m", "[DEMO] Commit tampered derived evidence")
    audit = _run_script(
        tmp_path,
        "audit_epic",
        "--epic-dir",
        "demo",
        "--base",
        "main",
        "--critic-not-due",
        cwd=repo,
    )
    assert audit.returncode == 1
    assert summary_ev in audit.stdout


def test_scope_rejects_future_todo_glob_missing_evidence_and_pre_epic_new_claims(
    tmp_path: Path,
) -> None:
    """Same-epic SCOPE exemption rejects future todo tasks, broad globs, missing evidence, and pre-epic claims."""
    base = tmp_path / "scope_guards"
    base.mkdir()
    green = [("V1", "GREEN", "python3 -c \"print('ok')\"", "exit 0", "")]
    t1_glob = _task_markdown(
        "task_01_glob",
        status="done",
        allowed=("`tests/*.py` (new)",),
        rows=green,
        red_na="glob claim",
        done_checked=True,
    )
    t2_no_ev = _task_markdown(
        "task_02_no_ev",
        status="done",
        allowed=("`tests/test_no_ev.py` (new)",),
        rows=green,
        red_na="no evidence",
        done_checked=True,
    )
    t3_future = _task_markdown(
        "task_03_future",
        status="todo",
        allowed=("`tests/test_future.py` (new)",),
        rows=green,
        red_na="future task",
    )
    t4_pre_epic = _task_markdown(
        "task_04_pre_epic",
        status="done",
        allowed=("`tests/test_legacy.py` (new)",),
        rows=green,
        red_na="false pre-epic claim",
        done_checked=True,
    )
    t5_current = _task_markdown(
        "task_05_current",
        status="todo",
        allowed=(
            "`tests/test_legacy.py`",
            "`tests/test_no_ev.py`",
            "`tests/test_future.py`",
            "`tests/test_glob_target.py`",
        ),
        rows=green,
        red_na="tests strict guards",
    )
    repo = _make_py_repo(
        base,
        {
            f"{EPIC}/demo.md": _hld_with_env("demo"),
            f"{EPIC}/bdd_scenarios.md": support.SCENARIOS,
            "tests/test_legacy.py": LEGACY_TEST,
            "tests/test_no_ev.py": LEGACY_TEST,
            "tests/test_future.py": LEGACY_TEST,
            "tests/test_glob_target.py": LEGACY_TEST,
            f"{EPIC}/task_01_glob.md": t1_glob,
            f"{EPIC}/task_02_no_ev.md": t2_no_ev,
            f"{EPIC}/task_03_future.md": t3_future,
            f"{EPIC}/task_04_pre_epic.md": t4_pre_epic,
            f"{EPIC}/task_05_current.md": t5_current,
            ".devtool/features/task_05_current.md": t5_current,
        },
    )
    head_sha = support.git(repo, "rev-parse", "HEAD")
    # Add committed evidence for task_01_glob (broad glob) and task_04_pre_epic (existed at verify.head).
    fake_ev_glob = {
        "schema": 1,
        "task": "task_01_glob",
        "runs": {
            "verify": {
                "head": head_sha,
                "passed": True,
                "rows": [
                    {
                        "id": "SCOPE",
                        "phase": "SCOPE",
                        "outcome": "PASS",
                        "changed": ["tests/test_glob_target.py"],
                    }
                ],
            }
        },
    }
    fake_ev_pre = {
        "schema": 1,
        "task": "task_04_pre_epic",
        "runs": {
            "verify": {
                "head": head_sha,
                "passed": True,
                "rows": [
                    {
                        "id": "SCOPE",
                        "phase": "SCOPE",
                        "outcome": "PASS",
                        "changed": ["tests/test_legacy.py"],
                    }
                ],
            }
        },
    }
    support.commit(
        repo,
        "[DEMO] Add invalid predecessor evidence",
        {
            f"{EPIC}/evidence/task_01_glob.json": json.dumps(fake_ev_glob) + "\n",
            f"{EPIC}/evidence/task_04_pre_epic.json": json.dumps(fake_ev_pre) + "\n",
        },
    )

    mirror5 = repo / f"{EPIC}/task_05_current.md"
    for target in (
        "tests/test_legacy.py",
        "tests/test_no_ev.py",
        "tests/test_future.py",
        "tests/test_glob_target.py",
    ):
        support.write_files(repo, {target: LEGACY_TEST_EDITED})
        res = _run_script(tmp_path, "run_task_checks", "verify", str(mirror5), cwd=repo)
        assert res.returncode == 1, f"{target} must not be exempted"
        assert f"existing test modified without (amend): {target}" in res.stdout
        support.write_files(repo, {target: LEGACY_TEST})


def test_parse_evidence_files_supports_new_and_derived_combinations() -> None:
    """`parse_evidence_files` parses `(derived)` alone or combined with `(new)`."""
    text = (
        "## Files\n\n"
        "Allowed files:\n"
        "- `scripts/a.py`\n\n"
        "Evidence files:\n"
        "- `.devtool/epic/demo/evidence/raw.json` (new)\n"
        "- `.devtool/epic/demo/evidence/summary.md` (derived)\n"
        "- `.devtool/epic/demo/evidence/both_a.md` (new) (derived)\n"
        "- `.devtool/epic/demo/evidence/both_b.md` (derived) (new)\n"
        "- `.devtool/epic/demo/evidence/plain.json`\n"
    )
    entries = tc.parse_evidence_files(text)
    assert [(e.pattern, e.new, e.derived) for e in entries] == [
        (".devtool/epic/demo/evidence/raw.json", True, False),
        (".devtool/epic/demo/evidence/summary.md", False, True),
        (".devtool/epic/demo/evidence/both_a.md", True, True),
        (".devtool/epic/demo/evidence/both_b.md", True, True),
        (".devtool/epic/demo/evidence/plain.json", False, False),
    ]


def test_rerun_accumulates_prior_failed_rows_across_multiple_failures(
    tmp_path: Path,
) -> None:
    """Cumulative `prior_failed_rows` collects distinct row IDs across multiple failing verify attempts."""
    base = tmp_path / "multi_fail_rerun"
    base.mkdir()
    flag_v1 = tmp_path / "fail_v1"
    flag_v2 = tmp_path / "fail_v2"
    flag_v1.write_text("1\n", encoding="utf-8")
    stem = "task_01_multi"
    task_text = _task_markdown(
        stem,
        allowed=("`src/app.py`",),
        rows=(
            (
                "V1",
                "GREEN",
                f"python3 -c \"import pathlib, sys; sys.exit(1 if pathlib.Path('{flag_v1}').exists() else 0)\"",
                "exit 0",
                "",
            ),
            (
                "V2",
                "REGRESSION",
                f"python3 -c \"import pathlib, sys; sys.exit(1 if pathlib.Path('{flag_v2}').exists() else 0)\"",
                "exit 0",
                "",
            ),
        ),
        red_na="rerun accumulation check",
    )
    repo = _make_py_repo(
        base,
        {
            f"{EPIC}/demo.md": _hld_with_env("demo"),
            f"{EPIC}/bdd_scenarios.md": support.SCENARIOS,
            f"{EPIC}/{stem}.md": task_text,
            f".devtool/features/{stem}.md": task_text,
            "src/app.py": "X = 1\n",
        },
    )
    mirror = repo / f"{EPIC}/{stem}.md"
    ev_path = repo / f"{EPIC}/evidence/{stem}.json"
    support.write_files(repo, {"src/app.py": "X = 2\n"})

    # Fail V1 first, then fix V1 and fail V2, then pass both.
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror), cwd=repo
        ).returncode
        == 1
    )
    flag_v1.unlink()
    flag_v2.write_text("2\n", encoding="utf-8")
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror), cwd=repo
        ).returncode
        == 1
    )
    flag_v2.unlink()
    assert (
        _run_script(
            tmp_path, "run_task_checks", "verify", str(mirror), cwd=repo
        ).returncode
        == 0
    )
    verify_run = json.loads(ev_path.read_text(encoding="utf-8"))["runs"]["verify"]
    assert verify_run["rerun_after_failure"] is True
    assert verify_run["prior_failed_rows"] == ["V1", "V2"]


def test_scope_requires_exact_allowed_entry_for_same_epic_new_test(
    tmp_path: Path,
) -> None:
    """Modifying a same-epic `(new)` test matched only by a glob in the current task's Allowed files still fails SCOPE."""
    base = tmp_path / "glob_current_allowed"
    base.mkdir()
    t1_todo = _task_markdown(
        "task_01_create",
        status="todo",
        allowed=("`tests/test_epic_shared.py` (new)",),
        rows=[("V1", "GREEN", "python3 -c \"print('ok')\"", "exit 0", "")],
        red_na="creates shared test",
    )
    t2_todo = _task_markdown(
        "task_02_glob_only",
        status="todo",
        allowed=("`tests/*.py`",),
        rows=[("V1", "GREEN", "python3 -c \"print('ok')\"", "exit 0", "")],
        red_na="glob allowed only",
    )
    repo = _make_py_repo(
        base,
        {
            f"{EPIC}/demo.md": _hld_with_env("demo"),
            f"{EPIC}/bdd_scenarios.md": support.SCENARIOS,
            f"{EPIC}/task_01_create.md": t1_todo,
            ".devtool/features/task_01_create.md": t1_todo,
            f"{EPIC}/task_02_glob_only.md": t2_todo,
            ".devtool/features/task_02_glob_only.md": t2_todo,
        },
    )
    support.write_files(repo, {"tests/test_epic_shared.py": SHARED_TEST})
    assert (
        _run_script(
            tmp_path,
            "run_task_checks",
            "verify",
            str(repo / f"{EPIC}/task_01_create.md"),
            cwd=repo,
        ).returncode
        == 0
    )
    t1_done = t1_todo.replace('status: "todo"', 'status: "done"').replace(
        "- [ ] ", "- [x] "
    )
    support.commit(
        repo,
        "[DEMO] Complete task_01_create",
        {
            f"{EPIC}/task_01_create.md": t1_done,
            ".devtool/features/task_01_create.md": t1_done,
        },
    )
    support.write_files(repo, {"tests/test_epic_shared.py": SHARED_TEST_EDITED})
    res = _run_script(
        tmp_path,
        "run_task_checks",
        "verify",
        str(repo / f"{EPIC}/task_02_glob_only.md"),
        cwd=repo,
    )
    assert res.returncode == 1
    assert (
        "existing test modified without (amend): tests/test_epic_shared.py"
        in res.stdout
    )


def test_condition_5_rejects_same_tree_when_code_changed_despite_measure_row(
    tmp_path: Path,
) -> None:
    """Condition 5 rejects red.tree == verify.tree when verify.patch_id is not None, even if MEASURE passed."""
    base = tmp_path / "cond5_measure_code"
    base.mkdir()
    fail_flag = tmp_path / "red_fail_flag"
    fail_flag.write_text("fail\n", encoding="utf-8")
    raw_ev = f"{EPIC}/evidence/raw.json"
    stem = "task_01_measure_code"
    rows = [
        (
            "V1",
            "RED",
            f"python3 -c \"import pathlib, sys; sys.exit(1 if pathlib.Path('{fail_flag}').exists() else 0)\"",
            "exit 1",
            "",
        ),
        ("V2", "MEASURE", f"python3 scripts/measure.py {raw_ev}", "exit 0", ""),
        (
            "V3",
            "GREEN",
            "python3 -m pytest -q tests/test_app_integration.py",
            'exit 0; contains "passed"',
            "",
        ),
        (
            "V4",
            "TIER-C",
            "python3 -m pytest -q --junitxml=build/test-results/demo.xml tests/test_app_integration.py",
            "exit 0; results build/test-results/demo.xml",
            "",
        ),
    ]
    task_text = _task_markdown(
        stem,
        allowed=("`src/app.py`",),
        evidence_files=(f"`{raw_ev}` (new)",),
        rows=rows,
    )
    repo = _make_py_repo(
        base,
        {
            f"{EPIC}/demo.md": _hld_with_env("demo"),
            f"{EPIC}/bdd_scenarios.md": support.SCENARIOS,
            f"{EPIC}/{stem}.md": task_text,
            f".devtool/features/{stem}.md": task_text,
            "src/__init__.py": "",
            "src/app.py": "def compute() -> int:\n    return 1\n",
            "scripts/measure.py": (
                "import json, sys\n"
                "from pathlib import Path\n"
                "p = Path(sys.argv[1])\n"
                "p.parent.mkdir(parents=True, exist_ok=True)\n"
                'p.write_text(json.dumps({"ok": True}) + "\\n", encoding="utf-8")\n'
            ),
            "tests/test_app_integration.py": (
                "from src.app import compute\n\n\n"
                "def test_demo_hp_01_app():\n"
                '    """Demo integration check."""\n'
                "    assert compute() == 2\n"
            ),
        },
    )
    mirror = repo / f"{EPIC}/{stem}.md"
    features = repo / f".devtool/features/{stem}.md"

    # Edit production code BEFORE recording RED so verify.patch_id is not None and red.tree == verify.tree.
    support.write_files(repo, {"src/app.py": "def compute() -> int:\n    return 2\n"})
    red_res = _run_script(tmp_path, "run_task_checks", "red", str(mirror), cwd=repo)
    assert red_res.returncode == 0, red_res.stdout + red_res.stderr

    fail_flag.unlink()
    measure_res = _run_script(
        tmp_path, "run_task_checks", "measure", str(mirror), cwd=repo
    )
    assert measure_res.returncode == 0, measure_res.stdout + measure_res.stderr
    verify_res = _run_script(
        tmp_path, "run_task_checks", "verify", str(mirror), cwd=repo
    )
    assert verify_res.returncode == 0, verify_res.stdout + verify_res.stderr
    _tick_dod(mirror, features)

    ev_data = json.loads(
        (repo / f"{EPIC}/evidence/{stem}.json").read_text(encoding="utf-8")
    )
    assert ev_data["runs"]["verify"]["patch_id"] is not None
    assert ev_data["runs"]["red"]["tree"] == ev_data["runs"]["verify"]["tree"]

    problems = tc.evaluate_done_gate(mirror)
    assert any(
        "condition 5: the red run's tree equals the verify run's tree" in p
        for p in problems
    ), problems
