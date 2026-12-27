"""Tests for task text replay engine, static anchor verification, and MEASURE phase."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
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
    assert replay_task_text.lacks_symbol(command, code, output) is expected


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
    assert replay_task_text.lacks_symbol("pytest -q t.py", 1, output) is expected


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
