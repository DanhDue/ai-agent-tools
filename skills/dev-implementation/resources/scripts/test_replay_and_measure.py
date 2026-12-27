"""Tests for task text replay engine, static anchor verification, and MEASURE phase."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from unittest import mock

import pytest

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import check_epic_readiness
import replay_task_text
import run_task_checks
import task_contract


def _setup_git_repo(root: Path) -> None:
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "Tester"], check=True)


def test_EVI_HP_04_replay_and_measure_phase(tmp_path: Path) -> None:
    """[EVI-HP-04] [Tier C - Integration] Task text replay engine applies fenced directives and MEASURE phase executes."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_git_repo(repo)

    src_dir = repo / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "main.py").write_text("def compute():\n    return 10\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "src/main.py"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "init", "-q"], check=True)

    epic_dir = repo / ".devtool" / "epic" / "sample_epic"
    epic_dir.mkdir(parents=True)
    features_dir = repo / ".devtool" / "features"
    features_dir.mkdir(parents=True)

    task_content = """---
id: "task_01_sample"
status: "in-progress"
priority: "high"
assignee: null
epic: "sample-epic"
dueDate: null
created: "2026-11-06T00:00:00Z"
modified: "2026-11-06T00:00:00Z"
completedAt: null
labels: ["sample"]
order: "b1"
---

# Task 01: Sample

## Files

Allowed files:
- `src/main.py`
- `tests/test_compute.py` (new)

Evidence files:
- `.devtool/epic/sample_epic/evidence/bench.json`

## Changes

Create tests/test_compute.py:
```python
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from src.main import compute

def test_compute():
    assert compute() == 42
```

Replace in src/main.py:
```python
    return 10
```
With:
```python
    return 42
```

Insert in src/main.py (after):
```python
    return 42
```
With:
```python


def extra():
    return True
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest tests/test_compute.py` | exit 1; contains "FAILED" | — |
| V2 | MEASURE | `python3 -c "import pathlib, json; p = pathlib.Path('.devtool/epic/sample_epic/evidence/bench.json'); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps({'score': 100}))"` | exit 0 | — |
| V3 | GREEN | `python3 -m pytest tests/test_compute.py` | exit 0; contains "passed" | — |

## Definition of Done

- Done (V3)
"""
    task_file = epic_dir / "task_01_sample.md"
    task_file.write_text(task_content, encoding="utf-8")
    (features_dir / "task_01_sample.md").write_text(task_content, encoding="utf-8")

    # 1. Test replay_task engine
    code, msgs = replay_task_text.replay_task(repo, task_file, task_content, run_rows=True, timeout=60)
    assert code == 0, f"replay_task failed: {msgs}"
    assert (repo / "tests" / "test_compute.py").is_file()
    assert "extra()" in (repo / "src" / "main.py").read_text(encoding="utf-8")

    # 2. Test run_task_checks.py measure
    args = argparse.Namespace(
        mode="measure",
        task=task_file,
        timeout=60,
        resume=False,
    )
    measure_code = run_task_checks.run(args)
    assert measure_code == 0

    evidence_file = epic_dir / "evidence" / "task_01_sample.json"
    assert evidence_file.is_file()
    ev_data = json.loads(evidence_file.read_text(encoding="utf-8"))
    assert "measure" in ev_data["runs"]
    m_run = ev_data["runs"]["measure"]
    assert m_run["passed"] is True
    assert ".devtool/epic/sample_epic/evidence/bench.json" in m_run.get("evidence_digests", {})


def test_EVI_ST_02_measure_resume_and_invalidation(tmp_path: Path) -> None:
    """[EVI-ST-02] [Tier C - Integration] run_task_checks.py measure --resume reuses cached MEASURE runs only when tree and digests match."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_git_repo(repo)

    epic_dir = repo / ".devtool" / "epic" / "sample_epic"
    epic_dir.mkdir(parents=True)
    features_dir = repo / ".devtool" / "features"
    features_dir.mkdir(parents=True)

    task_content = """---
id: "task_01_bench"
status: "in-progress"
priority: "high"
assignee: null
epic: "sample-epic"
dueDate: null
created: "2026-11-06T00:00:00Z"
modified: "2026-11-06T00:00:00Z"
completedAt: null
labels: ["sample"]
order: "b1"
---

# Task 01: Bench

## Files

Allowed files:
- `app.py` (new)

Evidence files:
- `.devtool/epic/sample_epic/evidence/bench.json`

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | MEASURE | `python3 -c "import pathlib, json; p = pathlib.Path('.devtool/epic/sample_epic/evidence/bench.json'); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps({'score': 42}))"` | exit 0 | — |

## Definition of Done

- Done (V1)
"""
    task_file = epic_dir / "task_01_bench.md"
    task_file.write_text(task_content, encoding="utf-8")
    (features_dir / "task_01_bench.md").write_text(task_content, encoding="utf-8")

    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "app.py"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "init app", "-q"], check=True)

    # Initial run
    args = argparse.Namespace(mode="measure", task=task_file, timeout=60, resume=False)
    assert run_task_checks.run(args) == 0

    # Resume without modification -> cached PASS (assert row execution was skipped)
    args_resume = argparse.Namespace(mode="measure", task=task_file, timeout=60, resume=True)
    with mock.patch("run_task_checks.run_command") as mock_run_cmd:
        assert run_task_checks.run(args_resume) == 0
        mock_run_cmd.assert_not_called()

    # Invalidate by altering evidence file content
    bench_file = epic_dir / "evidence" / "bench.json"
    bench_file.write_text(json.dumps({"score": 999}), encoding="utf-8")

    # Resume detects digest mismatch -> re-executes MEASURE
    assert run_task_checks.run(args_resume) == 0
    # Verified it re-wrote the original score 42
    assert json.loads(bench_file.read_text(encoding="utf-8")) == {"score": 42}


def test_EVI_FR_02_anchor_verification_missing_or_ambiguous(tmp_path: Path) -> None:
    """[EVI-FR-02] [Tier A - Unit] R5 static anchor verification fails when an anchor is missing or ambiguous."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_git_repo(repo)

    lib_file = repo / "lib.py"
    lib_file.write_text("item = 1\nitem = 1\nother = 2\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "lib.py"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "init lib", "-q"], check=True)

    task_ambiguous = """---
id: "task_01"
status: "todo"
---
# Task 01
Replace in lib.py:
```python
item = 1
```
With:
```python
item = 10
```
"""
    task_path = repo / "task_01.md"
    errors = replay_task_text.verify_task_edit_anchors(repo, task_path, task_ambiguous)
    assert len(errors) == 1
    assert "ambiguous edit anchor (2 matches) in lib.py" in errors[0]

    task_missing = """---
id: "task_02"
status: "todo"
---
# Task 02
Insert in lib.py (after):
```python
nonexistent = 999
```
With:
```python
extra = True
```
"""
    task_path_2 = repo / "task_02.md"
    errors_2 = replay_task_text.verify_task_edit_anchors(repo, task_path_2, task_missing)
    assert len(errors_2) == 1
    assert "missing edit anchor in lib.py" in errors_2[0]


def test_EVI_FR_03_evaluate_done_gate_measure_enforcement(tmp_path: Path) -> None:
    """[EVI-FR-03] [Tier A - Unit] evaluate_done_gate fails when MEASURE rows are missing, failed, or stale."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _setup_git_repo(repo)

    epic_dir = repo / ".devtool" / "epic" / "demo"
    epic_dir.mkdir(parents=True)
    features_dir = repo / ".devtool" / "features"
    features_dir.mkdir(parents=True)

    task_content = """---
id: "task_01"
status: "in-progress"
priority: "high"
assignee: null
epic: "demo"
dueDate: null
created: "2026-11-06T00:00:00Z"
modified: "2026-11-06T00:00:00Z"
completedAt: null
labels: ["sample"]
order: "b1"
---

# Task 01

## Files

Allowed files:
- `dummy.txt` (new)

Evidence files:
- `.devtool/epic/demo/evidence/bench.json`

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | MEASURE | `python3 -c "import pathlib, json; p = pathlib.Path('.devtool/epic/demo/evidence/bench.json'); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps({'ok': True}))"` | exit 0 | — |
| V2 | GREEN | `true` | exit 0 | — |

## Definition of Done

- Done (V2)
"""
    task_file = epic_dir / "task_01.md"
    task_file.write_text(task_content, encoding="utf-8")
    (features_dir / "task_01.md").write_text(task_content, encoding="utf-8")

    (repo / "dummy.txt").write_text("ok\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "dummy.txt"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "init dummy", "-q"], check=True)

    # 1. No evidence file -> fails condition 1
    failures = task_contract.evaluate_done_gate(task_file)
    assert any("condition 1" in f for f in failures)

    # 2. Run verify only (missing measure run) -> fails condition 1 for measure
    evidence_path = epic_dir / "evidence" / "task_01.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    tree, patch_id = task_contract.fingerprint(repo)
    head = "HEAD"
    ev_data = {
        "schema": 1,
        "task": "task_01",
        "runs": {
            "verify": {
                "head": head,
                "tree": tree,
                "patch_id": patch_id,
                "started": "2026-11-06T00:00:00Z",
                "finished": "2026-11-06T00:00:01Z",
                "rows": [
                    {"id": "V2", "phase": "GREEN", "command": "true", "expect": "exit 0", "outcome": "PASS"},
                    {"id": "SCOPE", "phase": "SCOPE", "command": "scope", "expect": "scope", "outcome": "PASS"},
                ],
            }
        },
    }
    evidence_path.write_text(json.dumps(ev_data), encoding="utf-8")
    failures_2 = task_contract.evaluate_done_gate(task_file)
    assert any("has no measure run" in f for f in failures_2)

    # 3. Measure run passed=False
    ev_data["runs"]["measure"] = {
        "head": head,
        "tree": tree,
        "patch_id": patch_id,
        "started": "2026-11-06T00:00:00Z",
        "finished": "2026-11-06T00:00:01Z",
        "passed": False,
        "rows": [{"id": "V1", "phase": "MEASURE", "command": "python3 -c ...", "expect": "exit 0", "outcome": "FAIL"}],
    }
    evidence_path.write_text(json.dumps(ev_data), encoding="utf-8")
    failures_3 = task_contract.evaluate_done_gate(task_file)
    assert any("measure run did not pass" in f for f in failures_3)

    # 4. Evidence file digest mismatch
    bench_file = epic_dir / "evidence" / "bench.json"
    bench_file.write_text(json.dumps({"ok": True}), encoding="utf-8")
    ev_data["runs"]["measure"]["passed"] = True
    ev_data["runs"]["measure"]["rows"][0]["outcome"] = "PASS"
    ev_data["runs"]["measure"]["rows"][0]["command"] = 'python3 -c "import pathlib, json; p = pathlib.Path(\'.devtool/epic/demo/evidence/bench.json\'); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps({\'ok\': True}))"'
    ev_data["runs"]["measure"]["evidence_digests"] = {
        ".devtool/epic/demo/evidence/bench.json": "mismatched_sha256_hash",
    }
    evidence_path.write_text(json.dumps(ev_data), encoding="utf-8")
    failures_4 = task_contract.evaluate_done_gate(task_file)
    assert any("digest does not match measure run" in f for f in failures_4)


def test_directive_file_aliases() -> None:
    """Verify parse_task_directives parses 'File: <path>' and '<!-- @@FILE:...@@ -->' aliases."""
    from replay_task_text import parse_task_directives

    task_prose = (
        "Some description\n\n"
        "File: src/first.py:\n"
        "```python\n"
        "a = 1\n"
        "```\n\n"
        "<!-- @@FILE:src/second.py@@ -->\n"
        "```python\n"
        "b = 2\n"
        "```\n"
    )
    directives = parse_task_directives(task_prose)
    assert len(directives) == 2
    assert directives[0].path == "src/first.py"
    assert directives[0].content == "a = 1\n"
    assert directives[1].path == "src/second.py"
    assert directives[1].content == "b = 2\n"


RED_BEFORE_STUB_TASK = """# Task 01: Calc

## Changes

Create tests/test_calc.py:
```python
{test_body}
```

Create calc.py:
```python
{product_body}
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_calc.py` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short tests/test_calc.py` | exit 0; contains "passed" | — |
"""
IMPORT_IN_TEST = """def test_double():
    from calc import double
    assert double(2) == 4, "double"
"""
IMPORT_AT_TOP = """from calc import double

def test_double():
    assert double(2) == 4, "double"
"""
DOUBLE = "def double(n):\n    return n * 2\n"


def _replay_calc(
    tmp_path: Path,
    test_body: str,
    product_body: str = DOUBLE,
    before: str | None = None,
    target: str = "tests/test_calc.py",
    extra_row: str = "",
) -> tuple[int, list[str]]:
    """Replay a task with a literal test patch; `before` is calc.py at the start of the task."""
    repo = tmp_path / "repo"
    (repo / ".devtool" / "epic" / "sample_epic").mkdir(parents=True)
    _setup_git_repo(repo)
    (repo / "conftest.py").write_text("", encoding="utf-8")
    if before is not None:
        (repo / "calc.py").write_text(before, encoding="utf-8")
    text = RED_BEFORE_STUB_TASK.format(test_body=test_body, product_body=product_body)
    text = text.replace("tests/test_calc.py` | exit 1", f"{target}` | exit 1") + extra_row
    if before is not None:
        text = text.replace(
            f"Create calc.py:\n```python\n{product_body}\n```",
            f"Replace in calc.py:\n```python\n{before}```\nWith:\n```python\n{product_body}```",
        )
    task = repo / ".devtool" / "epic" / "sample_epic" / "task_01_calc.md"
    task.write_text(text, encoding="utf-8")
    return replay_task_text.replay_task(repo, task, text, run_rows=True, timeout=60)


@pytest.mark.parametrize("target", ["tests/test_calc.py", "tests/test_calc.py::test_double"])
@pytest.mark.parametrize("test_body", [IMPORT_IN_TEST, IMPORT_AT_TOP])
def test_replay_accepts_a_red_row_that_waits_for_its_stub(
    tmp_path: Path, test_body: str, target: str
) -> None:
    code, msgs = _replay_calc(tmp_path, test_body, target=target)
    assert code == 0, msgs
    assert len(msgs) == 1 and msgs[0].startswith("NOTE: task_01_calc.md:V1 RED "), msgs


@pytest.mark.parametrize(
    ("test_body", "before", "reason"),
    [
        # The test reaches its assertion, but --tb=short prints no keyword without a message.
        (
            "from calc import double\n\ndef test_double():\n    assert double(2) == 4\n",
            "def double(n):\n    return 0\n",
            'output lacks "AssertionError"',
        ),
        # The test passes without the change.
        (IMPORT_IN_TEST, "def double(n):\n    return n + n\n", "exit 0, expected 1"),
        # The current code crashes: no symbol is missing, and a stub cannot help.
        (
            'from calc import double\n\ndef test_double():\n    assert double(None) == 0, "none"\n',
            "def double(n):\n    return n.strip()\n",
            'output lacks "AssertionError"',
        ),
        # The test fails by a fault of its own.
        (
            'def test_double():\n    assert {}["double"] == 4, "double"\n',
            "def double(n):\n    return 0\n",
            'output lacks "AssertionError"',
        ),
    ],
)
def test_replay_still_refuses_a_red_row_with_a_wrong_failure(
    tmp_path: Path, test_body: str, before: str, reason: str
) -> None:
    code, msgs = _replay_calc(tmp_path, test_body, before=before)
    assert (code, msgs) == (
        1,
        [f"task_01_calc.md:V1 RED did not fail as expected: {reason}"],
    )


def test_replay_keeps_its_note_when_a_later_row_lacks_its_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CALC_DATABASE_URL", raising=False)
    row = "| V3 | TIER-C | `python3 -m pytest -q tests` | exit 0 | CALC_DATABASE_URL |\n"
    code, msgs = _replay_calc(tmp_path, IMPORT_IN_TEST, extra_row=row)
    assert code == replay_task_text.EXIT_SKIPPED
    assert [m.split(":")[0] for m in msgs] == ["SKIP_ENV", "NOTE"]


def test_replay_fails_at_green_when_the_patch_does_not_add_the_symbol(
    tmp_path: Path,
) -> None:
    code, msgs = _replay_calc(tmp_path, IMPORT_IN_TEST, product_body="OTHER = 1\n")
    assert code == 1
    assert msgs[0].startswith("task_01_calc.md:V2 GREEN FAIL"), msgs


@pytest.mark.parametrize(
    ("command", "code", "output", "expected"),
    [
        (
            "cargo test -p calc double",
            101,
            "error[E0425]: cannot find function `double`\n"
            "error: could not compile `calc` (lib test) due to 1 previous error\n",
            True,
        ),
        (
            "cargo test -p calc double",
            101,
            "running 1 test\ntest double ... FAILED\n\ntest result: FAILED. 0 passed; 1 failed\n",
            False,
        ),
        ("pytest -q t.py", 4, "ERROR: file or directory not found: t.py\n", False),
        ("pytest -q t.py::a", 4, "ERROR: not found: t.py::a\nno tests ran in 0.0s\n", False),
        (
            "pytest -q t.py",
            2,
            "E   SyntaxError: invalid syntax\n"
            "!!!!! Interrupted: 1 error during collection !!!!!\n1 error in 0.01s\n",
            False,
        ),
        ("pytest -q t.py", None, "E   NameError: name 'double' is not defined\n", False),
    ],
)
def test_lacks_symbol_tells_a_missing_symbol_from_other_failures(
    command: str, code: int | None, output: str, expected: bool
) -> None:
    assert replay_task_text.lacks_symbol(command, code, output, Path()) is expected


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        ("ModuleNotFoundError: No module named 'calc'", True),
        ("ImportError: cannot import name 'double' from 'calc'", True),
        ("NameError: name 'double' is not defined", True),
        ("AttributeError: module 'calc' has no attribute 'double'", True),
        ("AttributeError: 'Calc' object has no attribute 'double'", True),
        ("AttributeError: 'NoneType' object has no attribute 'strip'", False),
        ("AttributeError: 'str' object has no attribute 'real'", False),
        ("TypeError: double() got an unexpected keyword argument 'by'", True),
        ("TypeError: double() takes 1 positional argument but 2 were given", True),
        ("TypeError: Calc() takes no arguments", True),
        ("TypeError: cb() missing 1 required positional argument: 'n'", False),
        ("TypeError: unsupported operand type(s) for +: 'int' and 'str'", False),
        ("ValueError: double", False),
        ("Failed: DID NOT RAISE <class 'ValueError'>", False),
    ],
)
def test_lacks_symbol_reads_the_error_that_pytest_reports(
    error: str, expected: bool
) -> None:
    output = f"E   {error}\n1 failed in 0.01s\n"
    assert replay_task_text.lacks_symbol("pytest -q t.py", 1, output, Path()) is expected


NODE = "node --test tests/calc.test.js"
VITEST = "npx --no-install vitest run tests/calc.test.js"
NODE_FRAMES = "      at Test.run (node:internal/test_runner/test:1118:25)\n"


def _node_spec(error: str, frame: str) -> str:
    """The spec report of Node 25 for one failed test in tests/calc.test.js."""
    return (
        "✖ doubles (0.78ms)\nℹ tests 1\nℹ fail 1\n\n✖ failing tests:\n\n"
        f"test at tests/calc.test.js:4:1\n✖ doubles (0.78ms)\n  {error}\n{frame}{NODE_FRAMES}"
    )


def _node_tap(error: str, frame: str) -> str:
    """The TAP report of the same failure."""
    return (
        "not ok 1 - doubles\n  ---\n  duration_ms: 0.81\n  type: 'test'\n"
        "  location: '/work/demo/tests/calc.test.js:4:1'\n"
        f"  failureType: 'testCodeFailure'\n  error: '{error}'\n"
        "  code: 'ERR_TEST_FAILURE'\n  name: 'TypeError'\n  stack: |-\n"
        f"    {frame}\n    Test.run (node:internal/test_runner/test:1118:25)\n  ...\n"
    )


def _node_top(error: str, frame: str) -> str:
    """The spec report of a test file that stopped before its first test."""
    return (
        "file:///work/demo/tests/calc.test.js:4\nconst v = calc.fresh(5);\n               ^\n\n"
        f"{error}\n    at {frame}\n    at ModuleJob.run (node:internal/modules/esm/module_job:430:25)\n\n"
        "Node.js v25.6.0\n✖ tests/calc.test.js (68.08ms)\nℹ tests 1\nℹ fail 1\n\n✖ failing tests:\n\n"
        "test at tests/calc.test.js:1:1\n✖ tests/calc.test.js (68.08ms)\n  'test failed'\n"
    )


def _node_top_tap(error: str, frame: str) -> str:
    """The TAP report of the same failure."""
    return (
        "TAP version 13\n# file:///work/demo/tests/calc.test.js:4\n# const v = calc.fresh(5);\n"
        f"#                ^\n# {error}\n#     at {frame}\n"
        "#     at ModuleJob.run (node:internal/modules/esm/module_job:430:25)\n# Node.js v25.6.0\n"
        "# Subtest: tests/calc.test.js\nnot ok 1 - tests/calc.test.js\n  ---\n  duration_ms: 72.7\n"
        "  type: 'test'\n  location: '/work/demo/tests/calc.test.js:1:1'\n"
        "  failureType: 'testCodeFailure'\n  exitCode: 1\n  signal: ~\n  error: 'test failed'\n"
        "  code: 'ERR_TEST_FAILURE'\n  ...\n1..1\n"
    )


def _vitest(error: str, frame: str, title: str = "tests/calc.test.js > doubles") -> str:
    """The report of Vitest 3 to 5 for one failure."""
    return (
        "⎯⎯⎯⎯⎯⎯⎯ Failed Tests 1 ⎯⎯⎯⎯⎯⎯⎯\n\n"
        f" FAIL  {title}\n{error}\n ❯ {frame}\n      1| import x\n"
    )


def _vitest_mock(cause: str, frame: str) -> str:
    """The report of Vitest for an error in the factory of `vi.mock`."""
    return (
        _vitest(
            "Error: [vitest] There was an error when mocking a module. If you are using"
            ' "vi.mock" factory, make sure there are no top level variables inside',
            "tests/calc.test.js:2:1",
            "tests/calc.test.js [ tests/calc.test.js ]",
        )
        + f"\nCaused by: {cause}\n ❯ {frame}\n ❯ tests/calc.test.js:2:1\n"
    )


NO_EXPORT_IN_MOCK = (
    'Error: [vitest] No "fresh" export is defined on the "../src/calc.js" mock.'
    ' Did you forget to return it from "vi.mock"?\nIf you need to partially mock a module\n'
)
IN_NODE_TEST = (
    "      at TestContext.<anonymous> (file:///work/demo/tests/calc.test.js:4:37)\n"
)
IN_NODE_CODE = "      at existing (file:///work/demo/src/calc.js:1:40)\n" + IN_NODE_TEST
IN_NODE_HELPER = "      at build (file:///work/demo/tests/helpers/build.js:2:33)\n" + IN_NODE_TEST
IN_DEPENDENCY = "      at run (file:///work/demo/node_modules/dep/index.js:2:10)\n"
AT_TEST = "file:///work/demo/tests/calc.test.js:4:16"
AT_CODE = f"existing (file:///work/demo/src/calc.js:1:40)\n    at {AT_TEST}"
# What a test prints when it uses a constant or another value that does not exist.
MISSING_VALUES = [
    "TypeError: Cannot read properties of undefined (reading 'max')",
    "TypeError: Cannot set properties of undefined (setting 'x')",
    "TypeError: Cannot destructure property 'max' of 'calc.LIMITS' as it is undefined.",
    "TypeError: calc.LIMITS is not iterable",
    "TypeError: undefined is not iterable (cannot read property Symbol(Symbol.iterator))",
    "TypeError: Cannot use 'in' operator to search for 'x' in undefined",
    "TypeError: Right-hand side of 'instanceof' is not an object",
    "TypeError: Cannot convert undefined or null to object",
    "TypeError: Class extends value undefined is not a constructor or null",
    "ReferenceError: fresh is not defined",
]
JS_MISSING = {
    **{f"node, {error}": (NODE, _node_spec(error, IN_NODE_TEST)) for error in MISSING_VALUES},
    **{
        f"vitest, {error}": (VITEST, _vitest(error, "tests/calc.test.js:3:26"))
        for error in MISSING_VALUES
    },
    "node 20": (
        NODE,
        _node_spec("TypeError [Error]: calc.fresh is not a function", IN_NODE_TEST),
    ),
    "node, name used in a helper of the tests": (
        NODE,
        _node_spec("TypeError: calc.fresh is not a function", IN_NODE_HELPER),
    ),
    "node, tap, name used in a helper of the tests": (
        NODE,
        _node_tap(
            "calc.fresh is not a function",
            "build (file:///work/demo/tests/helpers/build.js:2:33)",
        ),
    ),
    "node, new module loaded by a helper of the tests": (
        NODE,
        _node_spec(
            "Error [ERR_MODULE_NOT_FOUND]: Cannot find module '/work/demo/src/fresh.js'"
            " imported from /work/demo/tests/helpers/lazy.js",
            "      at finalizeResolution (node:internal/modules/esm/resolve:275:11)\n",
        ),
    ),
    "node, name used at the top of the test file": (
        NODE,
        _node_top("TypeError: calc.fresh is not a function", AT_TEST),
    ),
    "node, tap, name used at the top of the test file": (
        NODE,
        _node_top_tap("TypeError: calc.fresh is not a function", AT_TEST),
    ),
    "node, name given to a built-in function": (
        NODE,
        _node_spec(
            "TypeError: undefined is not a function",
            "      at Array.map (<anonymous>)\n" + IN_NODE_TEST,
        ),
    ),
    "node, mock of a missing method": (
        NODE,
        _node_spec(
            "TypeError [ERR_INVALID_ARG_VALUE]: The argument 'methodName' must be a method."
            " Received undefined",
            "      at MockTracker.method (node:internal/test_runner/mock/mock:507:13)\n"
            + IN_NODE_TEST,
        ),
    ),
    "node, name given to a dependency": (
        NODE,
        _node_spec("TypeError: f is not a function", IN_DEPENDENCY + IN_NODE_TEST),
    ),
    "node, name given to a dependency by an async function without a name": (
        NODE,
        _node_spec(
            "TypeError: f is not a function",
            IN_DEPENDENCY + "      at async file:///work/demo/tests/calc.test.js:4:16 {\n",
        ),
    ),
    "node, CommonJS": (
        NODE,
        _node_spec(
            "TypeError: calc.fresh is not a function",
            "      at TestContext.<anonymous> (/work/demo/tests/calc.test.js:4:24)\n",
        ),
    ),
    "node, CommonJS, new file": (
        NODE,
        _node_spec(
            "Error: Cannot find module '../src/fresh.cjs'\n  Require stack:\n"
            "  - /work/demo/tests/calc.test.js",
            "      at Module._resolveFilename (node:internal/modules/cjs/loader:1453:15)\n"
            "      at TestContext.<anonymous> (/work/demo/tests/calc.test.js:4:24)\n",
        ),
    ),
    "node, tap, CommonJS, new file": (
        NODE,
        _node_tap("x", "TestContext.<anonymous> (/work/demo/tests/calc.test.js:4:24)")
        .replace(
            "error: 'x'",
            "error: |-\n    Cannot find module '../src/fresh.cjs'\n    Require stack:\n"
            "    - /work/demo/tests/calc.test.js",
        )
        .replace("  name: 'TypeError'\n", ""),
    ),
    "node, second failure": (
        NODE,
        _node_spec("TypeError: s.trim is not a function", IN_NODE_CODE)
        + "\ntest at tests/calc.test.js:9:1\n✖ halves (0.05ms)\n"
        + f"  TypeError: calc.fresh is not a function\n{IN_NODE_TEST}",
    ),
    "vitest, name used in a helper of the tests": (
        VITEST,
        _vitest("TypeError: calc.fresh is not a function", "build tests/helpers/build.js:2:33"),
    ),
    "vitest, new module loaded by a helper of the tests": (
        VITEST,
        _vitest(
            "Error: Cannot find module '/src/fresh.js' imported from /work/demo/tests/helpers/lazy.js",
            "tests/calc.test.js:3:25",
        ),
    ),
    "vitest, name given to a dependency": (
        VITEST,
        _vitest(
            "TypeError: f is not a function",
            "run node_modules/dep/index.js:2:10\n ❯ tests/calc.test.js:4:25",
        ),
    ),
    "vitest 3, spy on a missing method": (
        VITEST,
        _vitest("Error: fresh does not exist", "tests/calc.test.js:3:22"),
    ),
    "vitest, spy on a missing method": (
        VITEST,
        _vitest(
            'Error: The property "fresh" is not defined on the object.',
            "tests/calc.test.js:3:22",
        ),
    ),
    "vitest, new module loaded by a mock": (
        VITEST,
        _vitest_mock(
            "Error: Cannot find module '../src/fresh.js' imported from"
            " 'mock:/work/demo/src/calc.js'",
            "tests/calc.test.js:3:46",
        ),
    ),
    "vitest, name used by a mock": (
        VITEST,
        _vitest_mock("TypeError: calc.fresh is not a function", "tests/calc.test.js:3:46"),
    ),
    "vitest, name of a module with a partial mock": (
        VITEST,
        _vitest(NO_EXPORT_IN_MOCK, "tests/calc.test.js:4:26").replace(" ❯ ", "\n ❯ "),
    ),
    "vitest, spy on a method of a missing object": (
        VITEST,
        _vitest(
            "Error: The vi.spyOn() function could not find an object to spy upon."
            " The first argument must be defined.",
            "tests/calc.test.js:3:22",
        ),
    ),
    "vitest 3, spy on a missing method with a sign": (
        VITEST,
        _vitest("Error: $fresh does not exist", "tests/calc.test.js:3:22"),
    ),
    "vitest, name used in a class of the tests": (
        VITEST,
        _vitest("TypeError: fresh is not a function", "new Cart tests/helpers/cart.js:2:33"),
    ),
    "vitest, name used in a getter of the tests": (
        VITEST,
        _vitest("TypeError: fresh is not a function", "get total tests/helpers/cart.js:2:33"),
    ),
    "vitest 3, name used in a getter of the tests": (
        VITEST,
        _vitest(
            "TypeError: fresh is not a function",
            "Cart.get total [as total] tests/helpers/cart.js:2:33",
        ),
    ),
    "vitest, in the folder of the tests": (
        "cd tests && npx --no-install vitest run calc.test.js",
        " RUN  v4.1.12 /work/demo/tests\n\n"
        + _vitest("TypeError: fresh is not a function", "build helpers/build.js:2:33"),
    ),
    "vitest, helper of the tests outside the root of Vitest": (
        "cd packages/web && npx --no-install vitest run src/calc.test.js",
        " RUN  v4.1.12 /work/demo/packages/web\n\n"
        + _vitest("TypeError: fresh is not a function", "build ../../tests/build.js:2:33"),
    ),
    "vitest, long message": (
        VITEST,
        _vitest(
            "TypeError: fresh is not a function\n\nIgnored nodes: comments, script\n"
            + "<body>\n" + "  <p>\n" * 200 + "</body>",
            "tests/calc.test.js:3:26",
        ),
    ),
    "vitest, helper of the tests in a folder with a space": (
        VITEST,
        _vitest("TypeError: fresh is not a function", "build tests/unit helpers/build.js:2:33"),
    ),
    "node, tap, nested suites": (
        NODE,
        _node_tap("calc.fresh is not a function", " " * 16 + f"TestContext.<anonymous> ({AT_TEST})"),
    ),
    "tsx": (
        "npx --no-install tsx --test tests/calc.test.ts",
        _node_spec("TypeError: calc.fresh is not a function", IN_NODE_TEST),
    ),
    "node, namespace import": (
        NODE,
        _node_spec("TypeError: calc.fresh is not a function", IN_NODE_TEST),
    ),
    "node, class": (
        NODE,
        _node_spec("TypeError: calc.Fresh is not a constructor", IN_NODE_TEST),
    ),
    "node, no function name in the frame": (
        NODE,
        _node_spec(
            "TypeError: fresh is not a function",
            "      at file:///work/demo/tests/calc.test.js:4:44\n",
        ),
    ),
    "node, dynamic import of a new file": (
        NODE,
        _node_spec(
            "Error [ERR_MODULE_NOT_FOUND]: Cannot find module '/work/demo/src/fresh.js'"
            " imported from /work/demo/tests/calc.test.js",
            "      at finalizeResolution (node:internal/modules/esm/resolve:275:11)\n",
        ),
    ),
    "node, tap": (
        NODE,
        _node_tap(
            "calc.fresh is not a function",
            "TestContext.<anonymous> (file:///work/demo/tests/calc.test.js:4:37)",
        ),
    ),
    "vitest, named import": (
        VITEST,
        _vitest("TypeError: fresh is not a function", "tests/calc.test.js:3:26"),
    ),
    "vitest 3, named import": (
        VITEST,
        _vitest("TypeError: (0 , fresh) is not a function", "tests/calc.test.js:3:31"),
    ),
    "vitest, project": (
        VITEST,
        _vitest(
            "TypeError: fresh is not a function",
            "tests/calc.test.js:3:26",
            "|unit| tests/calc.test.js > doubles",
        ),
    ),
    "vitest, dynamic import of a new file": (
        VITEST,
        _vitest(
            "Error: Cannot find module '/src/fresh.js' imported from /work/demo/tests/calc.test.js",
            "tests/calc.test.js:2:43",
        ),
    ),
    "vitest 3, dynamic import of a new file": (
        VITEST,
        _vitest(
            "Error: Cannot find module './fresh.js' imported from '/work/demo/tests/calc.test.js'",
            "tests/calc.test.js:2:43",
        ),
    ),
    "node, flags before --test": (
        "cd web && node --experimental-strip-types --import tsx --test tests/calc.test.js",
        _node_spec("TypeError: calc.fresh is not a function", IN_NODE_TEST),
    ),
    "node, destructured result": (
        NODE,
        _node_spec(
            "TypeError: calc.fresh is not a function or its return value is not iterable",
            IN_NODE_TEST,
        ),
    ),
    "node, tap, dynamic import of a new file": (
        NODE,
        _node_tap("x", "y").replace(
            "error: 'x'",
            "error: \"Cannot find module '/work/demo/src/fresh.js'"
            ' imported from /work/demo/tests/calc.test.js"',
        ),
    ),
    "vitest, base class": (
        VITEST,
        _vitest(
            "TypeError: Class extends value undefined is not a constructor or null",
            "tests/calc.test.js:3:35",
        ),
    ),
    "vitest, name used in a hook or outside a test": (
        VITEST,
        _vitest(
            "TypeError: fresh is not a function",
            "tests/calc.test.js:3:11",
            "tests/calc.test.js [ tests/calc.test.js ]",
        ),
    ),
    "vitest, project with its own root": (
        VITEST,
        _vitest(
            "Error: Cannot find module './fresh.js' imported from"
            " /work/demo/packages/web/src/calc.test.js",
            "packages/web/src/calc.test.js:2:1",
            "|web| src/calc.test.js [ packages/web/src/calc.test.js ]",
        ),
    ),
    "vitest, project in colours": (
        VITEST,
        _vitest(
            "TypeError: fresh is not a function",
            "src/calc.test.js:3:26",
            " web  src/calc.test.js > doubles",
        ),
    ),
}
JS_OTHER = {
    "node, crash of existing code": (
        NODE,
        _node_spec("TypeError: s.trim is not a function", IN_NODE_CODE),
    ),
    "node, crash of existing code, tap": (
        NODE,
        _node_tap(
            "s.trim is not a function",
            "existing (file:///work/demo/src/calc.js:1:40)",
        ),
    ),
    "node, assertion": (
        NODE,
        _node_spec(
            "AssertionError [ERR_ASSERTION]: The input did not match the regular expression"
            " /bad/. Input:\n\n  'TypeError: calc.fresh is not a function'\n",
            IN_NODE_TEST,
        ),
    ),
    "vitest, crash of existing code": (
        VITEST,
        _vitest("TypeError: s.trim is not a function", "existing src/calc.js:1:40"),
    ),
    "vitest, crash of existing code in a mock": (
        VITEST,
        _vitest_mock("TypeError: s.trim is not a function", "Module.a src/calc.js:1:33"),
    ),
    "vitest, a mock uses a variable that comes later": (
        VITEST,
        _vitest_mock(
            "ReferenceError: Cannot access 'fake' before initialization",
            "tests/calc.test.js:3:46",
        ),
    ),
    "vitest, product code uses a module with a partial mock": (
        VITEST,
        _vitest(NO_EXPORT_IN_MOCK, "Module.b src/shop.js:4:26\n ❯ tests/calc.test.js:4:26"),
    ),
    "vitest, crash of existing code in a folder with a space": (
        VITEST,
        _vitest("TypeError: s.trim is not a function", "Module.a src/load tests/calc.js:1:40"),
    ),
    "vitest, no frame of the project, then an assertion": (
        VITEST,
        _vitest("TypeError: f is not a function", "run node_modules/dep/index.js:2:10")
        + "\n" + _vitest("AssertionError: expected 1 to be 2", "tests/calc.test.js:3:26"),
    ),
    "vitest, hidden frames, then an assertion": (
        VITEST,
        _vitest("TypeError: f is not a function", "x").replace(" ❯ x\n", "\n")
        + _vitest("AssertionError: expected 1 to be 2", "tests/calc.test.js:3:26"),
    ),
    "vitest, hidden frames, then a cause": (
        VITEST,
        _vitest("TypeError: f is not a function", "x").replace(" ❯ x\n", "\n")
        + "\nCaused by: Error: outer\n ❯ tests/calc.test.js:3:26\n",
    ),
    "vitest, crash of existing code outside a test": (
        VITEST,
        _vitest(
            "TypeError: s.trim is not a function",
            "existing src/calc.js:1:40",
            "tests/calc.test.js [ tests/calc.test.js ]",
        ),
    ),
    **{
        f"vitest, {error}": (VITEST, _vitest(error, "tests/calc.test.js:3:26"))
        for error in (
            "TypeError: Cannot read properties of null (reading 'trim')",
            "TypeError: Cannot destructure property 'x' of 'v' as it is null.",
            "TypeError: Cannot use 'in' operator to search for 'x' in null",
            "Error: outer",
        )
    },
    "node, tap, assertion": (
        NODE,
        _node_tap("1 == 2", f"TestContext.<anonymous> ({AT_TEST})").replace(
            "  name: 'TypeError'\n",
            "  name: 'AssertionError'\n  expected:\n    name: 'TypeError'\n",
        ),
    ),
    "node, tap, another error": (
        NODE,
        _node_tap("outer", f"TestContext.<anonymous> ({AT_TEST})").replace(
            "  name: 'TypeError'\n", ""
        ),
    ),
    "node, no frame of the project, then an assertion": (
        NODE,
        _node_spec("TypeError: f is not a function", IN_DEPENDENCY)
        + "\ntest at tests/calc.test.js:9:1\n✖ halves (0.05ms)\n"
        + f"  AssertionError [ERR_ASSERTION]: 1 == 2\n{IN_NODE_TEST}",
    ),
    "node, tap, no frame of the project, then an assertion": (
        NODE,
        _node_tap("f is not a function", "run (node:internal/timers:2:10)")
        + _node_tap("1 == 2", f"TestContext.<anonymous> ({AT_TEST})").replace(
            "'TypeError'", "'AssertionError'"
        ),
    ),
    "node, an error in the log, then the file stops at another one": (
        NODE,
        "TypeError: a product logs this\n" + _node_top("Error: outer", AT_TEST),
    ),
    "node, an error of the runtime in the log, then the file stops at another one": (
        NODE,
        "TypeError: terminated\n    at Fetch.onAborted (node:internal/deps/undici/undici:1:9)\n"
        + _node_top("Error: outer", AT_TEST),
    ),
    "node, no answer from the network": (
        NODE,
        _node_spec("TypeError: fetch failed", IN_NODE_TEST),
    ),
    "node, existing browser code reads a path without a host": (
        NODE,
        _node_spec("TypeError: Failed to parse URL from /api/items", IN_NODE_TEST),
    ),
    "vitest, a missing data file": (
        VITEST,
        _vitest("Error: fixtures/cart.json does not exist", "read tests/helpers/read.js:2:33"),
    ),
    "vitest, crash of existing code, in the folder of the tests": (
        "cd tests && npx --no-install vitest run calc.test.js",
        " RUN  v4.1.12 /work/demo/tests\n\n"
        + _vitest("TypeError: s.trim is not a function", "Module.a ../src/calc.js:1:40"),
    ),
    "node, crash of existing code with source maps": (
        NODE,
        _node_spec(
            "TypeError: s.trim is not a function",
            "      at Module.a (webpack://demo/src/calc.ts:1:40)\n" + IN_NODE_TEST,
        ),
    ),
    "node, crash of existing code whose file has the name of the test": (
        "cd tests && node --test calc.js",
        _node_spec("TypeError: s.trim is not a function", IN_NODE_CODE)
        .replace("test at tests/calc.test.js", "test at calc.js"),
    ),
    "node, null": (
        NODE,
        _node_spec("TypeError: Cannot read properties of null (reading 'trim')", IN_NODE_TEST),
    ),
    "node, crash of existing code that a helper of the tests calls": (
        NODE,
        _node_spec(
            "TypeError: s.trim is not a function",
            "      at existing (file:///work/demo/src/calc.js:1:40)\n" + IN_NODE_HELPER,
        ),
    ),
    "node, crash of existing code at the top of the test file": (
        NODE,
        _node_top("TypeError: s.trim is not a function", AT_CODE),
    ),
    "node, tap, crash of existing code at the top of the test file": (
        NODE,
        _node_top_tap("TypeError: s.trim is not a function", AT_CODE.replace("\n", "\n# ")),
    ),
    "node, crash of existing code in a built-in function": (
        NODE,
        _node_spec(
            "TypeError: undefined is not a function",
            "      at Array.map (<anonymous>)\n" + IN_NODE_CODE,
        ),
    ),
    "node, crash of existing code in a dependency": (
        NODE,
        _node_spec("TypeError: f is not a function", IN_DEPENDENCY + IN_NODE_CODE),
    ),
    "node, existing code loads a module that is missing": (
        NODE,
        _node_spec(
            "Error [ERR_MODULE_NOT_FOUND]: Cannot find module '/work/demo/src/lost.js'"
            " imported from /work/demo/src/calc.js",
            "      at finalizeResolution (node:internal/modules/esm/resolve:275:11)\n" + IN_NODE_TEST,
        ),
    ),
    "node, the repository is in a folder named tests": (
        NODE,
        _node_spec(
            "TypeError: s.trim is not a function",
            "      at existing (file:///home/tests/demo/src/calc.js:1:40)\n",
        ),
    ),
    "node, a test prints an error and fails by its assertion": (
        NODE,
        "TypeError: calc.fresh is not a function\n    at file:///work/demo/tests/calc.test.js:4:16\n"
        + _node_spec("AssertionError [ERR_ASSERTION]: 1 == 2\n", IN_NODE_TEST),
    ),
    "vitest, crash of existing code in a dependency": (
        VITEST,
        _vitest(
            "TypeError: f is not a function",
            "run node_modules/dep/index.js:2:10\n ❯ bad src/calc.js:2:26\n ❯ tests/calc.test.js:4:25",
        ),
    ),
    "vitest, existing code loads a module that is missing": (
        VITEST,
        _vitest(
            "Error: Cannot find module './lost.js' imported from /work/demo/src/calc.js",
            "tests/calc.test.js:3:25",
        ),
    ),
    "vitest 3, the repository is in a folder named tests": (
        VITEST,
        _vitest(
            "Error: Cannot find module './lost.js' imported from '/home/tests/demo/src/calc.js'",
            "tests/calc.test.js:3:25",
        ),
    ),
    "vitest, assertion": (
        VITEST,
        _vitest("AssertionError: expected 1 to be 2", "tests/calc.test.js:3:26"),
    ),
    "another runner": (
        "npx jest tests/calc.test.js",
        _vitest("TypeError: fresh is not a function", "tests/calc.test.js:3:26"),
    ),
}


def test_lacks_symbol_reads_the_reports_of_node_and_vitest() -> None:
    def judge(command: str, code: int, output: str) -> bool:
        return replay_task_text.lacks_symbol(command, code, output, Path("/work/demo"))

    assert [name for name, (cmd, out) in JS_MISSING.items() if not judge(cmd, 1, out)] == []
    assert [name for name, (cmd, out) in JS_OTHER.items() if judge(cmd, 1, out)] == []
    command, output = JS_MISSING["vitest, named import"]
    coloured = "\x1b[31m" + output.replace("\n", "\x1b[39m\r\n\x1b[31m")
    assert judge(command, 1, coloured)
    assert not judge(command, 0, output)


def test_the_path_of_the_repository_can_have_a_space() -> None:
    frame = "TestContext.<anonymous> (file:///work/my%20demo/tests/calc.test.js:4:37)"
    report = _node_tap("calc.fresh is not a function", frame)
    assert replay_task_text.lacks_symbol(NODE, 1, report, Path("/work/my demo"))


def test_a_helper_of_the_tests_can_be_in_a_folder_that_a_manifest_names(tmp_path: Path) -> None:
    frame = f"      at build (file://{tmp_path}/checks/build.js:2:33)\n"
    report = _node_spec("TypeError: calc.fresh is not a function", frame + IN_NODE_TEST)
    assert not replay_task_text.lacks_symbol(NODE, 1, report, tmp_path)
    quality = tmp_path / ".agents" / "quality"
    quality.mkdir(parents=True)
    (quality / "web-quality.json").write_text(
        json.dumps({"test_routing": {"canonical_test_globs": ["checks/**/*.js"]}}),
        encoding="utf-8",
    )
    assert replay_task_text.lacks_symbol(NODE, 1, report, tmp_path)


def test_reading_a_hostile_report_is_fast() -> None:
    line = " FAIL  " + "a > " * 3_000
    error = "Error: Cannot find module x" + " imported from y" * 300
    frame = "      at" + " (/a" * 3_000 + "\n"
    logged = "TypeError: a product logs this\n    at node:internal/a:1:1\n" * 40_000
    reports = [
        (VITEST, f"{line}\n{error}\n"),
        (VITEST, _vitest("TypeError: x" + " or null" * 3_000, "a " * 3_000)),
        (NODE, _node_spec("TypeError: x is not a function", frame) * 3),
        (NODE, logged + _node_top("Error: outer", AT_CODE)),
    ]
    for command, output in reports:
        started = time.monotonic()
        assert not replay_task_text.lacks_symbol(command, 1, output, Path("/work/demo"))
        assert time.monotonic() - started < 1


TEST_PATHS = [
    "src/calc.test.ts",
    "src/calc.spec.tsx",
    "test/calc_test.dart",
    "app/src/test/kotlin/CalcTest.kt",
    "App/Tests/AppTests/CalcTests.swift",
    "crates/calc/tests/calc.rs",
    "tests/test_calc.py",
    "scripts/test_calc.sh",
    "checks/calc.py",
]
ANY_STACK_TASK = """# Task 01: Calc

## Files

Allowed files:
- `product.txt`
- `{path}` (new)

## Changes
{test_patch}
Replace in product.txt:
```text
{before}
```
With:
```text
double after
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `sh {path}` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `sh {path}` | exit 0 | — |
"""
TEST_PATCH = """
Create {path}:
```text
grep -q double product.txt || {{ echo AssertionError; exit 1; }}
```
"""


def _replay_any_stack(
    tmp_path: Path,
    path: str,
    before: str = "nothing yet",
    *,
    patch_the_test: bool = True,
    changes: Sequence[tuple[str, str]] = (),
) -> tuple[int, list[str]]:
    """Replay a task whose test file is `path`; `sh` stands in for the runner of its stack."""
    repo = tmp_path / "repo"
    epic = repo / ".devtool" / "epic" / "sample_epic"
    epic.mkdir(parents=True)
    _setup_git_repo(repo)
    quality = repo / ".agents" / "quality"
    quality.mkdir(parents=True)
    (quality / "python-quality.json").write_text(
        json.dumps({"test_routing": {"canonical_test_globs": ["checks/**/*.py"]}}),
        encoding="utf-8",
    )
    (repo / "product.txt").write_text(f"{before}\n", encoding="utf-8")
    (repo / "Package.swift").write_text("no target\n", encoding="utf-8")
    test_patch = TEST_PATCH.format(path=path) if patch_the_test else ""
    text = ANY_STACK_TASK.format(path=path, test_patch=test_patch, before=before)
    for old, new in changes:
        assert old in text
        text = text.replace(old, new)
    task = epic / "task_01_calc.md"
    task.write_text(text, encoding="utf-8")
    return replay_task_text.replay_task(repo, task, text, run_rows=True, timeout=60)


@pytest.mark.parametrize("path", TEST_PATHS)
def test_replay_runs_the_red_row_of_a_test_in_any_stack(tmp_path: Path, path: str) -> None:
    assert _replay_any_stack(tmp_path / "valid", path) == (0, [])
    # The test passes without the change, so it proves nothing.
    assert _replay_any_stack(tmp_path / "vacuous", path, before="double before") == (
        1,
        ["task_01_calc.md:V1 RED did not fail as expected: exit 0, expected 1"],
    )


@pytest.mark.parametrize("path", TEST_PATHS)
def test_replay_skips_a_task_that_leaves_its_new_test_to_the_implementer(
    tmp_path: Path, path: str
) -> None:
    assert _replay_any_stack(tmp_path, path, patch_the_test=False) == (
        0,
        ["SKIP: task_01_calc.md: no literal test-creation directives for (new) test files"],
    )


@pytest.mark.parametrize("helper", ["tests/helpers/build.js", "src/build.js"])
def test_replay_tells_a_helper_of_the_tests_from_product_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, helper: str
) -> None:
    """`node` is a stand-in: it reports a missing name in `helper` until the product has it."""
    node = tmp_path / "bin" / "node"
    node.parent.mkdir()
    frame = f"      at build (file://$(pwd -P)/{helper}:2:33)\n"
    report = _node_spec("TypeError: calc.fresh is not a function", frame + IN_NODE_TEST)
    node.write_text(
        f"#!/bin/sh\ngrep -q double product.txt && exit 0\ncat <<END\n{report}END\nexit 1\n",
        encoding="utf-8",
    )
    node.chmod(0o755)
    monkeypatch.setenv("PATH", str(node.parent), prepend=os.pathsep)
    # The folder of the repository is named like a test folder, which must not matter.
    path = "tests/calc.test.js"
    code, messages = _replay_any_stack(
        tmp_path / "tests", path, changes=[(f"`sh {path}`", f"`node --test {path}`")]
    )
    name = "task_01_calc.md:V1 RED"
    if helper.startswith("tests/"):
        assert (code, len(messages)) == (0, 1)
        assert messages[0].startswith(f"NOTE: {name} failed at a missing symbol (output lacks ")
    else:
        refusal = f'{name} did not fail as expected: output lacks "AssertionError"'
        assert (code, messages) == (1, [refusal])


MANIFEST_PATCH = (
    "\nReplace in product.txt:",
    "\nReplace in Package.swift:\n```text\nno target\n```\nWith:\n```text\nCalcTests\n```\n"
    "\nReplace in product.txt:",
)
SWIFT_TEST = "Tests/CalcTests/CalcTests.swift"
PASSED_BEFORE = "task_01_calc.md:V1 RED did not fail as expected: exit 0, expected 1"


@pytest.mark.parametrize("exit_code", [0, 2])
def test_replay_tries_a_row_again_when_only_the_manifest_makes_its_test_run(
    tmp_path: Path, exit_code: int
) -> None:
    """Swift exits 0 without a test when no target holds the filtered test; others fail."""
    runner = (
        "\nReplace in product.txt:",
        "\nCreate tests/swift:\n```text\ngrep -q CalcTests Package.swift || "
        f'{{ echo "No matching test cases were run"; exit {exit_code}; }}\n'
        f"sh {SWIFT_TEST}\n```\n\nReplace in product.txt:",
    )
    changes = [
        MANIFEST_PATCH,
        runner,
        (f"`sh {SWIFT_TEST}`", "`sh tests/swift test`"),
        # A row that tests the manifest itself fails before the patch, and is not run again.
        ("| V1 | RED ", "| V0 | RED | `grep -q CalcTests Package.swift` | exit 1 | — |\n| V1 | RED "),
    ]
    assert _replay_any_stack(tmp_path / "valid", SWIFT_TEST, changes=changes) == (0, [])
    vacuous = _replay_any_stack(
        tmp_path / "vacuous", SWIFT_TEST, "double before", changes=changes
    )
    assert vacuous == (1, [PASSED_BEFORE])


def test_replay_refuses_a_passing_test_that_the_patched_manifest_breaks(tmp_path: Path) -> None:
    broken = "grep -q CalcTests Package.swift && ! grep -q after product.txt && exit 1\ntrue"
    changes = [
        MANIFEST_PATCH,
        ("grep -q double product.txt || { echo AssertionError; exit 1; }", broken),
        ('exit 1; contains "AssertionError"', "exit 1"),
    ]
    result = _replay_any_stack(tmp_path, SWIFT_TEST, "double before", changes=changes)
    assert result == (1, [PASSED_BEFORE])


def test_replay_of_one_task_that_is_skipped_leaves_the_product_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CALC_DEVICE", raising=False)
    changes = [
        MANIFEST_PATCH,
        ('contains "AssertionError" | — |', 'contains "AssertionError" | CALC_DEVICE |'),
    ]
    assert _replay_any_stack(tmp_path, SWIFT_TEST, changes=changes) == (
        replay_task_text.EXIT_SKIPPED,
        ["SKIP_ENV: task_01_calc.md:V1 RED (unset: CALC_DEVICE)"],
    )
    assert (tmp_path / "repo" / "product.txt").read_text() == "nothing yet\n"
    assert (tmp_path / "repo" / "Package.swift").read_text() == "no target\n"


def test_replay_gives_no_note_for_a_task_that_plans_no_red_run(tmp_path: Path) -> None:
    changes = [
        ("- `src/lib.rs` (new)", "- `src/lib.rs`"),
        ("## Verification\n", "## Verification\n\nRED: n/a — no behaviour changes\n"),
        ("`sh src/lib.rs`", "`test -f product.txt`"),
    ]
    result = _replay_any_stack(tmp_path, "src/lib.rs", patch_the_test=False, changes=changes)
    assert result == (0, [])


def _replay_two_tasks(
    tmp_path: Path, first: tuple[str, str], *, patch_the_test: bool = True
) -> tuple[int, list[str]]:
    """Replay an epic whose second task replaces the text that the first task writes."""
    path = "integration_test/calc_test.dart"
    repo = tmp_path / "repo"
    epic = repo / ".devtool" / "epic" / "sample_epic"
    epic.mkdir(parents=True)
    _setup_git_repo(repo)
    (repo / "product.txt").write_text("nothing yet\n", encoding="utf-8")
    one = ANY_STACK_TASK.format(
        path=path,
        test_patch=TEST_PATCH.format(path=path) if patch_the_test else "",
        before="nothing yet",
    )
    assert first[0] in one
    one = one.replace(*first)
    two = ANY_STACK_TASK.format(
        path="tests/second.sh",
        test_patch=TEST_PATCH.format(path="tests/second.sh").replace("double", "third"),
        before="double after",
    ).replace("With:\n```text\ndouble after", "With:\n```text\nthird")
    (epic / "task_01_a.md").write_text(one, encoding="utf-8")
    (epic / "task_02_b.md").write_text(two, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "epic"], check=True)
    return replay_task_text.replay_epic_in_worktree(repo, "sample_epic", timeout=60)


def test_a_skipped_task_still_changes_the_product_for_the_next_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FLUTTER_DEVICE", raising=False)
    without_device = ('contains "AssertionError" | — |', 'contains "AssertionError" | FLUTTER_DEVICE |')
    assert _replay_two_tasks(tmp_path / "device", without_device) == (
        0,
        ["R8 SKIP (environment)", "SKIP_ENV: task_01_a.md:V1 RED (unset: FLUTTER_DEVICE)"],
    )
    assert _replay_two_tasks(tmp_path / "prose", ("", ""), patch_the_test=False) == (
        0,
        ["SKIP: task_01_a.md (no literal test-creation directives for (new) test files)"],
    )


def test_replay_reports_an_anchor_that_the_epic_does_not_provide(tmp_path: Path) -> None:
    other_text = ("With:\n```text\ndouble after", "With:\n```text\ndouble again")
    code, msgs = _replay_two_tasks(tmp_path, other_text)
    assert code == 1
    assert msgs[0].startswith("task_02_b.md: Anchor not found in product.txt"), msgs


def test_replay_says_that_it_did_not_run_a_red_row(tmp_path: Path) -> None:
    """A Rust unit test lives in the product file, so no patch can add the test alone."""
    repo = tmp_path / "repo"
    epic = repo / ".devtool" / "epic" / "sample_epic"
    epic.mkdir(parents=True)
    _setup_git_repo(repo)
    text = ANY_STACK_TASK.format(
        path="src/lib.rs", test_patch=TEST_PATCH.format(path="src/lib.rs"), before="old"
    )
    (repo / "product.txt").write_text("old\n", encoding="utf-8")
    task = epic / "task_01_calc.md"
    task.write_text(text, encoding="utf-8")
    code, msgs = replay_task_text.replay_task(repo, task, text, run_rows=True, timeout=60)
    assert code == 0, msgs
    assert msgs == [
        "NOTE: task_01_calc.md:V1 RED was not run: no literal patch of the task changes "
        "a test file, so only the RED run of the task checks this row"
    ]


def test_readiness_keeps_the_skipped_tasks_beside_a_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    msgs = ["SKIP: task_02_b.md (no patch)", "NOTE: task_01_a.md:V1 RED failed"]
    monkeypatch.setattr(
        check_epic_readiness, "replay_epic_in_worktree", lambda *_a, **_k: (0, list(msgs))
    )
    ctx = check_epic_readiness.Context(
        root=tmp_path,
        epic_dir="demo",
        epic_slug="demo",
        hld_text="",
        tasks={tmp_path / "task_01_a.md": "", tmp_path / "task_02_b.md": ""},
        results=[],
        roots=[],
        replay=True,
    )
    found = [(f.severity, f.message) for f in check_epic_readiness.check_baseline(ctx)]
    assert found == [("NOTE", "task_01_a.md:V1 RED failed"), ("NOTE", msgs[0])]


@pytest.mark.parametrize(
    ("stub", "outcome"),
    [(None, "FAIL"), ("def double(n):\n    return 0\n", "PASS")],
)
def test_red_run_of_the_same_row_catches_a_forgotten_stub(
    tmp_path: Path, stub: str | None, outcome: str
) -> None:
    (tmp_path / "conftest.py").write_text("", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_calc.py").write_text(IMPORT_IN_TEST, encoding="utf-8")
    if stub is not None:
        (tmp_path / "calc.py").write_text(stub, encoding="utf-8")
    text = RED_BEFORE_STUB_TASK.format(test_body="", product_body="")
    red = task_contract.parse_verification(text)[0][0]
    assert run_task_checks.run_row(red, tmp_path, 60, [])["outcome"] == outcome


class Test_Replay_And_Measure_Integration:
    def test_EVI_HP_04_integration_runner(self, tmp_path: Path) -> None:
        """[EVI-HP-04] [Tier C - Integration] Task text replay engine integration runner."""
        test_EVI_HP_04_replay_and_measure_phase(tmp_path)

    def test_EVI_ST_02_integration_runner(self, tmp_path: Path) -> None:
        """[EVI-ST-02] [Tier C - Integration] MEASURE resume integration runner."""
        test_EVI_ST_02_measure_resume_and_invalidation(tmp_path)
