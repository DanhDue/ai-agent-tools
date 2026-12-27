"""Tier C tests of the RED run whose test file did not load (Unit 7).

The runner outputs below were recorded from real runs on 2026-12-26, then shortened, with the
folders replaced by /work. Those of Gradle are written by hand. No test compiles: Cargo is a stub
program that prints recorded text.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
import vint_support as support

EPIC = ".devtool/epic/demo"
STEM = "task_01_demo"
MIRROR = f"{EPIC}/{STEM}.md"
EVIDENCE = f"{EPIC}/evidence/{STEM}.json"
MARK_LINE = (
    "RED_KIND: load-failure ({ids}): a test file did not load, "
    "so this run does not show that each scenario fails"
)
RULE = (
    'For each RED row whose evidence has red_kind "load-failure", say for each scenario of '
    "the row why its test would fail without the change; a run whose test file did not load "
    "does not show it."
)
ROWS_LINE = "RED rows with red_kind load-failure: "
SECTION = "RED by load failure"

CARGO_LOAD = """\
   Compiling p v0.1.0 (/work/demo)
error[E0425]: cannot find function `missing` in crate `p`
 --> tests/t_integration.rs:2:23
  |
2 | fn x(){ assert_eq!(p::missing(),2); }
  |                       ^^^^^^^ not found in `p`

For more information about this error, try `rustc --explain E0425`.
error: could not compile `p` (test "t_integration") due to 1 previous error
"""
CARGO_PRINTED = 'error: could not compile `p` (test "t")\n'
CARGO_PRINTS = """
running 1 test
test x ... FAILED

failures:

---- x stdout ----
error: could not compile `p` (test "t")

thread 'x' (209831544) panicked at tests/t_integration.rs:2:64:
assertion `left == right` failed
  left: 1
 right: 2

failures:
    x

test result: FAILED. 0 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out

   Compiling p v0.1.0 (/work/demo)
     Running tests/t_integration.rs (target/debug/deps/t_integration-15474ebca12b2355)
error: test failed, to rerun pass `-p p --test t_integration`
"""
CARGO_ASSERTION = CARGO_PRINTS.replace(CARGO_PRINTED, "")

PYTEST_LOAD = """
==================================== ERRORS ====================================
__________________________ ERROR collecting test_t.py __________________________
ImportError while importing test module '/work/demo/test_t.py'.
test_t.py:1: in <module>
    from m import missing
E   ImportError: cannot import name 'missing' from 'm' (/work/demo/m.py)
=========================== short test summary info ============================
ERROR test_t.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.04s
"""
PYTEST_ASSERTION = """\
F                                                                        [100%]
=================================== FAILURES ===================================
____________________________________ test_x ____________________________________
test_plain.py:5: in test_x
    assert a() == 2
E   assert 1 == 2
=========================== short test summary info ============================
FAILED test_plain.py::test_x - assert 1 == 2
1 failed in 0.11s
"""
PYTEST_PRINTS = """\
F                                                                        [100%]
=================================== FAILURES ===================================
____________________________________ test_x ____________________________________
test_banner.py:6: in test_x
    assert a() == 2
E   assert 1 == 2
----------------------------- Captured stdout call -----------------------------
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
=========================== short test summary info ============================
FAILED test_banner.py::test_x - assert 1 == 2
1 failed in 0.28s
"""
PYTEST_FIXTURE_PRINTS = """\
E                                                                        [100%]
==================================== ERRORS ====================================
___________________________ ERROR at setup of test_a ___________________________
E       RuntimeError: x
---------------------------- Captured stdout setup -----------------------------
!!!!!!!! Interrupted: 1 error during collection !!!!!!!!
=========================== short test summary info ============================
ERROR test_echo.py::test_a - RuntimeError: x
1 error in 0.01s
"""

NODE_PRINTED = "Error [ERR_MODULE_NOT_FOUND]: Cannot find module x\n"
NODE_TOTALS = "ℹ tests 1\nℹ suites 0\nℹ pass 0\nℹ fail 1\n"
NODE_LOAD_SPEC = """\
file:///work/demo/t.test.mjs:1
                                                                          ^^^^^^^
SyntaxError: The requested module './a.mjs' does not provide an export named 'missing'
    at #asyncInstantiate (node:internal/modules/esm/module_job:319:21)

Node.js v25.6.0
✖ t.test.mjs (174.899959ms)
ℹ tests 1
ℹ suites 0
ℹ pass 0
ℹ fail 1

✖ failing tests:

test at t.test.mjs:1:1
✖ t.test.mjs (174.899959ms)
  'test failed'
"""
NODE_LOAD_TAP = """\
TAP version 13
# node:internal/modules/esm/resolve:275
# Error [ERR_MODULE_NOT_FOUND]: Cannot find module '/work/demo/nope.mjs'
#     at finalizeResolution (node:internal/modules/esm/resolve:275:11)
# Node.js v25.6.0
# Subtest: load_mnf.test.mjs
not ok 1 - load_mnf.test.mjs
  ---
  duration_ms: 225.247583
  type: 'test'
  location: '/work/demo/load_mnf.test.mjs:1:1'
  failureType: 'testCodeFailure'
  exitCode: 1
  signal: ~
  error: 'test failed'
  code: 'ERR_TEST_FAILURE'
  ...
1..1
# fail 1
"""


def node_failure(name: str, file: str, line: int, reason: str) -> str:
    """The spec report of one test that ran and failed after it printed `NODE_PRINTED`."""
    return (
        f"{NODE_PRINTED}✖ {name} (0.915334ms)\n{NODE_TOTALS}\n✖ failing tests:\n\n"
        f"test at {file}:{line}:1\n✖ {name} (0.915334ms)\n  {reason}\n"
    )


SWIFT_NO_SOURCES = (
    "error: 'demo': Source files for target Fees should be located under 'Sources/Fees', "
    "or a custom sources path can be set with the 'path' property in Package.swift\n"
)
# Vitest 4.1.12; versions 3.2.7 and 5.1.2 print the same lines.
VITEST_LOAD = """
 RUN  v4.1.12 /work/demo

 ❯ src/fresh.test.ts (0 test)

⎯⎯⎯⎯⎯⎯ Failed Suites 1 ⎯⎯⎯⎯⎯⎯⎯

 FAIL  src/fresh.test.ts [ src/fresh.test.ts ]
Error: Cannot find module './fresh' imported from /work/demo/src/fresh.test.ts
 ❯ src/fresh.test.ts:2:1
      1| import { test, expect } from 'vitest';
      2| import { fresh } from './fresh';
       | ^

 Test Files  1 failed (1)
      Tests  no tests
"""
VITEST_LOAD_IN_PROJECT = VITEST_LOAD.replace(" FAIL  ", " FAIL  |unit| ")
# A project with its own root: the name is relative to the project, the path to the repository.
VITEST_LOAD_IN_PACKAGE = VITEST_LOAD.replace(
    "FAIL  src/fresh.test.ts [ ", "FAIL  |web| src/fresh.test.ts [ packages/web/"
)
VITEST_LOAD_ERRORS = (
    "Error: Cannot find package '@/fresh' imported from /work/demo/src/fresh.test.ts",
    "Error: Transform failed with 1 error:",
    "Error: Failed to parse source for import analysis because the content contains invalid JS",
    "Error: Failed to parse JSON file, invalid JSON syntax found at position 1",
    "RolldownError: Parse failure: Parse failed with 1 error:",
    "RollupError: Parse failure: await isn't allowed in non-async function",
    'Error: Missing "./fresh" specifier in "dep" package',
    'Error: "./fresh" is not exported under the conditions ["node", "import"] from package /work/dep',
    "SyntaxError: The requested module './fresh.js' does not provide an export named 'fresh'",
)
# The file loaded, and a hook or a call at the top of the file failed.
VITEST_OTHER_ERRORS = (
    "AssertionError: expected 1 to be 2 // Object.is equality",
    "TypeError: s.trim is not a function",
    "SyntaxError: Unexpected end of JSON input",
    "Error: Failed to load settings: no file",
    "Error: Failed to parse amount",
)
VITEST_NO_SUITE = """
⎯⎯⎯⎯⎯⎯ Failed Suites 1 ⎯⎯⎯⎯⎯⎯⎯

 FAIL  src/empty.test.ts [ src/empty.test.ts ]
Error: No test suite found in file /work/demo/src/empty.test.ts

 Test Files  1 failed (1)
      Tests  no tests
"""
VITEST_ASSERTION = """
⎯⎯⎯⎯⎯⎯⎯ Failed Tests 1 ⎯⎯⎯⎯⎯⎯⎯

 FAIL  src/calc.test.ts > adds
AssertionError: expected 'a' to be 'b' // Object.is equality

Expected: "b"
Received: "a"

 ❯ src/calc.test.ts:3:43

 Test Files  1 failed (1)
      Tests  1 failed (1)
"""

NODE_ASSERTION = """\
✖ plain (1.202208ms)
ℹ fail 1

✖ failing tests:

test at plain.test.mjs:3:1
✖ plain (1.202208ms)
  AssertionError [ERR_ASSERTION]: Expected values to be strictly equal:

  1 !== 2
"""
NODE_PRINTS = node_failure(
    "assert text",
    "assert_text.test.mjs",
    3,
    "AssertionError [ERR_ASSERTION]: Expected values to be strictly equal:",
)
NODE_FAIL_TEXT = node_failure(
    "echo",
    "echo_fail.test.mjs",
    3,
    "AssertionError [ERR_ASSERTION]: test failed",
)
NODE_THROW_TEXT = node_failure("throws text", "echo_throw.test.mjs", 2, "'test failed'")
NODE_NAMED_LIKE_A_FILE = node_failure(
    "case.js", "name_case.test.mjs", 2, "'test failed'"
)
NODE_NAMED_LIKE_ITS_FILE = node_failure(
    "name_same.test.mjs", "name_same.test.mjs", 2, "'test failed'"
)
NODE_THROW_TEXT_TAP = """\
TAP version 13
# Error [ERR_MODULE_NOT_FOUND]: Cannot find module x
# Subtest: name_same.test.mjs
not ok 1 - name_same.test.mjs
  ---
  duration_ms: 0.949542
  type: 'test'
  location: '/work/demo/name_same.test.mjs:2:1'
  failureType: 'testCodeFailure'
  error: 'test failed'
  code: 'ERR_TEST_FAILURE'
  ...
1..1
# fail 1
"""

FLUTTER_LOAD = """\
00:00 +0: loading test/t_test.dart
00:00 +0 -1: loading test/t_test.dart [E]
  Failed to load "test/t_test.dart":
  test/t_test.dart:3:63: Error: Method not found: 'missing'.
00:00 +0 -1: Some tests failed.

Failing tests:
  test/t_test.dart: loading test/t_test.dart
"""
FLUTTER_PRINTED = '  Failed to load "test/t_test.dart":\n'
FLUTTER_PRINTS = """\
00:00 +0: loading test/t_test.dart
00:00 +0: test/t_test.dart: y
  Failed to load "test/t_test.dart":
00:00 +0 -1: test/t_test.dart: y [E]
  Expected: <2>
    Actual: <1>
00:00 +0 -1: Some tests failed.
"""
FLUTTER_ASSERTION = FLUTTER_PRINTS.replace(FLUTTER_PRINTED, "")

SWIFT_LOAD = """\
Building for debugging...
[118\u2009/\u2009124] PTests-product
error: SwiftCompile normal arm64 /work/demo/Tests/PTests/t.swift failed
/work/demo/Tests/PTests/t.swift:3:80: \x1b[1;31merror: \x1b[1;39mcannot find 'missing' in scope\x1b[0;0m
error: Build failed
error: fatalError
"""
SWIFT_PRINTED = "error: fatalError\n"
SWIFT_PRINTS = """\
Test Suite 'All tests' started at 2026-12-26 14:16:20.899.
Test Case '-[PTests.T testY]' started.
/work/demo/Tests/PTests/t.swift:2: error: -[PTests.T testY] : XCTAssertEqual failed
Test Case '-[PTests.T testY]' failed (0.103 seconds).
Test Suite 'All tests' failed at 2026-12-26 14:16:21.004.
\t Executed 1 test, with 1 failure (0 unexpected) in 0.103 (0.105) seconds
error: fatalError
◇ Test run started.
✔ Test run with 0 tests in 0 suites passed after 0.001 seconds.
"""
SWIFT_ASSERTION = SWIFT_PRINTS.replace(SWIFT_PRINTED, "")

# The three Gradle outputs are written by hand: Gradle was not run.
GRADLE_LOAD = """\
> Task :app:compileDebugUnitTestKotlin FAILED

FAILURE: Build failed with an exception.

* What went wrong:
Execution failed for task ':app:compileDebugUnitTestKotlin'.
> Compilation error. See log for more details

BUILD FAILED in 4s
"""
GRADLE_ASSERTION = """\
> Task :app:testDebugUnitTest FAILED
DemoTest > adds FAILED
    java.lang.AssertionError at DemoTest.kt:9

FAILURE: Build failed with an exception.

* What went wrong:
Execution failed for task ':app:testDebugUnitTest'.
> There were failing tests.

BUILD FAILED in 6s
"""
GRADLE_PRINTS = GRADLE_ASSERTION.replace(
    "DemoTest > adds FAILED\n",
    "DemoTest > adds STANDARD_OUT\n"
    "* What went wrong:\n"
    "Execution failed for task ':app:compileDebugUnitTestKotlin'.\n"
    "DemoTest > adds FAILED\n",
)

CARGO = "cargo test --test demo"
PYTEST = "python3 -m pytest -q tests/test_a.py"
NODE = "node --test tests/a.test.mjs"
FLUTTER = "flutter test test/t_test.dart"
SWIFT = "swift test"
GRADLE = "./gradlew testDebugUnitTest"
VITEST = "npx --no-install vitest run src/fresh.test.ts"


def _vitest_file(error: str) -> str:
    """The report of a file that fails outside its tests with `error`."""
    return VITEST_LOAD.replace(
        "Error: Cannot find module './fresh' imported from /work/demo/src/fresh.test.ts",
        error,
    )


@pytest.fixture(autouse=True)
def isolated_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    for name in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(name, str(home))
    for name in (
        "D3NEXUS_HOST_LOAD_MAX",
        "D3NEXUS_HOST_MEMORY_GATE",
        "D3NEXUS_HEAVY_QUALITY_SLOTS",
    ):
        monkeypatch.setenv(name, "0")
    for name in (*support.AMBIENT_GIT, "D3NEXUS_HEAVY_SLOT_HELD_DIR", "WORKSPACE_ROOT"):
        monkeypatch.delenv(name, raising=False)


def stub_programs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cargo: Mapping[str, str]
) -> Path:
    """`cargo` and `make` on PATH; the folder that holds their recorded outputs.

    `cargo test --test <name>` prints `<name>.log` and exits 101. In a folder with the file
    `src/<name>.txt` the test passes instead. `make` prints the line of a Cargo load failure.
    """
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for name, output in cargo.items():
        (stubs / f"{name}.log").write_text(output, encoding="utf-8")
    logs = shlex.quote(str(stubs))
    programs = {
        "cargo": 'if [ -f "src/$3.txt" ]; then\n'
        '  echo "running 1 test"; echo "test x ... ok"; exit 0\n'
        "fi\n"
        f'cat {logs}/"$3".log\nexit 101\n',
        "make": f"echo {shlex.quote(CARGO_PRINTED.strip())}\nexit 2\n",
    }
    for name, body in programs.items():
        (stubs / name).write_text(f"#!/bin/sh\n{body}", encoding="utf-8")
        (stubs / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{stubs}{os.pathsep}{os.environ['PATH']}")
    return stubs


def task_repo(tmp_path: Path, rows: Sequence[tuple[str, str, str, str, str]]) -> Path:
    """A committed repository that holds one open task with these Verification rows."""
    task = support.FixtureTask(STEM, ("src/demo.txt",), rows, {}, done=False)
    return support.make_repo(
        tmp_path,
        {
            f"{EPIC}/demo.md": support.hld_text("demo"),
            f"{EPIC}/bdd_scenarios.md": support.SCENARIOS,
            MIRROR: support.mirror_text(task, "todo"),
        },
    )


def checks(mode: str, repo: Path) -> subprocess.CompletedProcess[str]:
    done = support.run_script("run_task_checks", mode, str(repo / MIRROR), cwd=repo)
    assert done.returncode in (0, 1), done.stderr
    return done


def records(repo: Path, mode: str) -> dict[str, dict[str, Any]]:
    data = json.loads((repo / EVIDENCE).read_text(encoding="utf-8"))
    return {row["id"]: row for row in data["runs"][mode]["rows"]}


def test_gmt_hp_08_a_red_run_whose_test_file_did_not_load_is_marked_as_weak_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[GMT-HP-08] [Tier C - Integration] a RED run whose test file did not load is marked as weak evidence."""
    stub_programs(tmp_path, monkeypatch, {"demo": CARGO_LOAD, "other": CARGO_ASSERTION})
    repo = task_repo(
        tmp_path,
        [
            ("V1", "RED", CARGO, "exit non-zero", ""),
            ("V2", "RED", "cargo test --test other", "exit non-zero", ""),
        ],
    )

    red = checks("red", repo)
    status = checks("status", repo)

    assert red.returncode == 0, red.stdout
    rows = records(repo, "red")
    assert [rows[row]["outcome"] for row in ("V1", "V2")] == ["PASS", "PASS"]
    assert rows["V1"].get("red_kind") == "load-failure", red.stdout
    assert "red_kind" not in rows["V2"]
    for done in (red, status):
        lines = done.stdout.splitlines()
        assert lines.count(MARK_LINE.format(ids="V1")) == 1, done.stdout
    assert red.stdout.splitlines()[-1].startswith("TASK_CHECKS: mode=red result=PASS")


def test_gmt_ec_11_each_known_runner_is_recognised_by_its_own_output() -> None:
    """[GMT-EC-11] [Tier C - Integration] each known runner is recognised by its own output."""
    judge = support.load_script_module("_stack_lifecycle_registry").load_failure
    not_loaded = {
        "cargo": (CARGO, CARGO_LOAD),
        "pytest": (PYTEST, PYTEST_LOAD),
        "node spec": (NODE, NODE_LOAD_SPEC),
        "node tap": (NODE, NODE_LOAD_TAP),
        "flutter": (FLUTTER, FLUTTER_LOAD),
        "swift": (SWIFT, SWIFT_LOAD),
        "gradle, by hand": (GRADLE, GRADLE_LOAD),
        "vitest": (VITEST, VITEST_LOAD),
        "vitest project": (VITEST, VITEST_LOAD_IN_PROJECT),
        "vitest project with its own root": (VITEST, VITEST_LOAD_IN_PACKAGE),
        **{error: (VITEST, _vitest_file(error)) for error in VITEST_LOAD_ERRORS},
        "swift, target without sources": (SWIFT, SWIFT_NO_SOURCES),
    }
    ran = {
        "cargo assertion": (CARGO, CARGO_ASSERTION),
        "pytest assertion": (PYTEST, PYTEST_ASSERTION),
        "node assertion": (NODE, NODE_ASSERTION),
        "flutter assertion": (FLUTTER, FLUTTER_ASSERTION),
        "swift assertion": (SWIFT, SWIFT_ASSERTION),
        "vitest assertion": (VITEST, VITEST_ASSERTION),
        "vitest file without a test": (VITEST, VITEST_NO_SUITE),
        **{error: (VITEST, _vitest_file(error)) for error in VITEST_OTHER_ERRORS},
        "gradle assertion, by hand": (GRADLE, GRADLE_ASSERTION),
        "cargo prints": (CARGO, CARGO_PRINTS),
        "pytest prints": (PYTEST, PYTEST_PRINTS),
        "node prints": (NODE, NODE_PRINTS),
        "flutter prints": (FLUTTER, FLUTTER_PRINTS),
        "swift prints": (SWIFT, SWIFT_PRINTS),
        "gradle prints, by hand": (GRADLE, GRADLE_PRINTS),
        "pytest fixture": (PYTEST, PYTEST_FIXTURE_PRINTS),
        "node fail text": (NODE, NODE_FAIL_TEXT),
        "node throw text": (NODE, NODE_THROW_TEXT),
        "node named case.js": (NODE, NODE_NAMED_LIKE_A_FILE),
        "node named like its file": (NODE, NODE_NAMED_LIKE_ITS_FILE),
        "node named like its file, tap": (NODE, NODE_THROW_TEXT_TAP),
    }

    assert [name for name, case in not_loaded.items() if not judge(*case)] == []
    assert [name for name, case in ran.items() if judge(*case)] == []

    # Colour codes and Windows line ends change nothing.
    coloured = {
        name: (command, "\x1b[1m\x1b[31m" + output.replace("\n", "\x1b[0m\r\n\x1b[1m"))
        for name, (command, output) in {**not_loaded, **ran}.items()
    }
    assert {name for name, case in coloured.items() if judge(*case)} == set(not_loaded)

    # The command names the runner, and the first runner in it decides.
    for command in (
        "cargo nextest run --lib adds",
        "cargo test --lib && python3 -m pytest -q",
        "node scripts/types.mjs && cargo test --test api",
        "node -v && cargo test --test api",
        "cd apps/node && cargo test --test api",
    ):
        assert judge(command, CARGO_LOAD), command
    assert judge("dart test", FLUTTER_LOAD)
    for command in (
        "python3 tools/run_safe_node_test.py tests/a.test.mjs",
        "node --experimental-strip-types --test tests/a.test.ts",
        "env CI=1 node --import tsx --test tests/a.test.ts",
    ):
        assert judge(command, NODE_LOAD_TAP), command
    for command in ("gradle test", "gradlew test", "cd android && ./gradlew test"):
        assert judge(command, GRADLE_LOAD), command
    assert not judge("python3 -m pytest -q && cargo test", CARGO_LOAD)
    for command in ("make check", "cargo build", ""):
        assert not judge(command, CARGO_LOAD), command
    assert not judge("node tests/a.test.mjs", NODE_LOAD_TAP)

    # The kit's own recorded compile errors of Cargo and nextest are load failures.
    fixtures = support.KIT_ROOT / "tests" / "fixtures" / "vint_runner_output"
    for name, command in (
        ("cargo_test_compile_error.txt", "cargo test --lib adds"),
        ("cargo_nextest_compile_error.txt", "cargo nextest run --lib adds"),
    ):
        assert judge(command, (fixtures / name).read_text(encoding="utf-8")), name


def test_gmt_ec_12_a_run_that_nobody_can_judge_gets_no_mark(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[GMT-EC-12] [Tier C - Integration] a run that nobody can judge gets no mark."""
    stub_programs(tmp_path, monkeypatch, {"demo": CARGO_LOAD})
    (tmp_path / "new").mkdir()
    repo = task_repo(
        tmp_path / "new",
        [
            ("V1", "RED", "make check", "exit non-zero", ""),
            ("V2", "RED", CARGO, "exit 1", ""),
            ("V3", "GREEN", f"{CARGO} || true", "exit 0", ""),
        ],
    )

    printed = [checks(mode, repo).stdout for mode in ("red", "verify", "status")]

    rows = {**records(repo, "red"), **records(repo, "verify")}
    assert [rows[row]["outcome"] for row in ("V1", "V2", "V3")] == [
        "PASS",
        "FAIL",
        "PASS",
    ]
    for row in ("V1", "V2", "V3"):
        tail = rows[row]["output_tail"]
        assert any(line.startswith("error: could not compile ") for line in tail), row
    assert [row for row, record in rows.items() if "red_kind" in record] == []
    assert "RED_KIND" not in "".join(printed)

    # Evidence of an older kit: a load failure that was recorded without the field.
    report = "build/test-results/demo.xml"
    case = '<testsuite><testcase classname="demo" name="test_demo_hp_01"/></testsuite>'
    (tmp_path / "older").mkdir()
    older = task_repo(
        tmp_path / "older",
        [
            ("V1", "RED", CARGO, "exit non-zero", ""),
            ("V2", "GREEN", CARGO, "exit 0", ""),
            (
                "V3",
                "TIER-C",
                f"mkdir -p build/test-results && echo '{case}' > {report}",
                f"exit 0; results {report}",
                "",
            ),
        ],
    )
    checks("red", older)
    support.write_files(older, {"src/demo.txt": "done\n"})
    checks("verify", older)
    mirror = (older / MIRROR).read_text(encoding="utf-8")
    support.write_files(older, {MIRROR: mirror.replace("- [ ]", "- [x]")})
    evidence = json.loads((older / EVIDENCE).read_text(encoding="utf-8"))
    evidence["runs"]["red"]["rows"][0].pop("red_kind", None)
    support.write_files(older, {EVIDENCE: json.dumps(evidence)})

    status = checks("status", older)

    assert status.returncode == 0, status.stdout
    assert "done gate: PASS" in status.stdout.splitlines()
    assert "RED_KIND" not in status.stdout

    # The audit reads such a record of a done task.
    original = support.record_of

    def without_field(row: Any) -> dict[str, object]:
        record = original(row)
        if row.phase == "RED":
            record.update(exit=101, output_tail=CARGO_LOAD.splitlines())
        return record

    with mock.patch.object(support, "record_of", without_field):
        epic = support.make_fixture_epic(
            tmp_path,
            base_files={"README.md": "demo\n"},
            tasks=[
                support.FixtureTask(
                    STEM,
                    ("src/calc.py",),
                    (
                        ("V1", "RED", CARGO, "exit non-zero", ""),
                        ("V2", "GREEN", CARGO, "exit 0", ""),
                    ),
                    {"src/calc.py": "VALUE = 1\n"},
                )
            ],
        )

    audit = support.run_script(
        "audit_epic",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        cwd=epic.worktree,
    )

    assert audit.returncode == 0, audit.stdout + audit.stderr
    assert f"- {STEM}: PASS" in audit.stdout.splitlines()
    assert SECTION not in audit.stdout
    assert "load failure" not in audit.stdout


def brief(cwd: Path, *options: str) -> str:
    done = subprocess.run(
        [
            sys.executable,
            str(support.KIT_ROOT / "scripts" / "resume_context.py"),
            "--emit-prompt",
            "brief",
            "--brief-role",
            "task-reviewer",
            "--epic",
            "demo",
            *options,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_gmt_st_05_the_mark_and_the_brief_follow_the_last_red_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[GMT-ST-05] [Tier C - Integration] the mark and the brief follow the last red run."""
    stubs = stub_programs(tmp_path, monkeypatch, {"demo": CARGO_LOAD})
    primary = task_repo(tmp_path, [("V1", "RED", CARGO, "exit non-zero", "")])
    # The work and its evidence are in a worktree, as in an epic.
    repo = primary / ".worktrees" / "demo"
    support.git(primary, "worktree", "add", "-q", "-b", "epic/demo", str(repo))
    claude = json.dumps(
        {
            "schema_version": 1,
            "overrides": {
                "ai_architect_reviewer": {"model": "claude-opus", "effort": "high"}
            },
        }
    )
    reviewers = {"agy": "zero shell commands", "claude": "run_task_checks.py status"}

    def briefs(*options: str) -> dict[str, str]:
        """The brief for each kind of reviewer: the kit's default and a configured one."""
        name = ".agents/config/personas.json"
        printed: dict[str, str] = {}
        for reviewer, marker in reviewers.items():
            config = claude if reviewer == "claude" else None
            support.write_files(primary, {name: config})
            printed[reviewer] = brief(repo, *options)
            assert marker in printed[reviewer], reviewer
        return printed

    checks("red", repo)
    first = briefs("--task", STEM)
    second_pass = briefs(
        "--task", STEM, "--review-pass", "2", "--pass1-tree-sha", "abc123def456"
    )
    (stubs / "demo.log").write_text(CARGO_ASSERTION, encoding="utf-8")
    checks("red", repo)
    repeated = records(repo, "red")["V1"]
    second = briefs("--task", STEM)

    for reviewer in reviewers:
        assert RULE in first[reviewer], reviewer
        assert f"{ROWS_LINE}V1" in first[reviewer].splitlines(), reviewer
        assert RULE not in second_pass[reviewer], reviewer
        assert ROWS_LINE not in second_pass[reviewer], reviewer
        assert RULE in second[reviewer], reviewer
        assert ROWS_LINE not in second[reviewer], reviewer
    assert repeated["outcome"] == "PASS"
    assert "red_kind" not in repeated

    # An evidence file that cannot be read adds nothing, and neither does a missing task.
    evidence = repo / EVIDENCE
    for broken in ("{", "[]", '{"runs": {"red": {"rows": ["V1"]}}}', None):
        if broken is None:
            evidence.unlink()
        else:
            evidence.write_text(broken, encoding="utf-8")
        printed = brief(repo, "--task", STEM)
        assert RULE in printed, broken
        assert ROWS_LINE not in printed, broken
    without_task = brief(repo)
    assert RULE in without_task
    assert ROWS_LINE not in without_task


def section_of(report: str, name: str) -> list[str]:
    """The lines of one section of an audit report; empty when the report has none."""
    blocks = [block for block in report.split("\n\n") if block.startswith("### ")]
    found = [block for block in blocks if block.startswith(f"### {name}\n")]
    return found[0].splitlines()[1:] if found else []


def test_gmt_ar_05_the_gate_4_audit_discloses_load_failures_as_weak_evidence(
    tmp_path: Path,
) -> None:
    """[GMT-AR-05] [Tier C - Integration] the Gate 4 audit discloses load failures and changes no result."""
    tasks = [
        support.FixtureTask(
            "task_01_one",
            ("src/one.py",),
            (
                ("V1", "RED", PYTEST, "exit 1", ""),
                ("V2", "RED", "python3 -m pytest -q tests/test_b.py", "exit 1", ""),
                ("V3", "GREEN", PYTEST, "exit 0", ""),
            ),
            {"src/one.py": "ONE = 1\n"},
        ),
        support.FixtureTask(
            "task_02_two",
            ("src/two.py",),
            (
                ("V1", "RED", "python3 -m pytest -q tests/test_c.py", "exit 1", ""),
                ("V2", "GREEN", PYTEST, "exit 0", ""),
            ),
            {"src/two.py": "TWO = 2\n"},
        ),
    ]
    original = support.record_of

    def marked(row: Any) -> dict[str, object]:
        record = original(row)
        if row.command.endswith("test_c.py"):
            record["red_kind"] = "load-failure"
        return record

    def audit(folder: str) -> subprocess.CompletedProcess[str]:
        (tmp_path / folder).mkdir()
        epic = support.make_fixture_epic(
            tmp_path / folder, base_files={"README.md": "demo\n"}, tasks=tasks
        )
        return support.run_script(
            "audit_epic",
            "--epic-dir",
            epic.epic_dir,
            "--base",
            epic.base,
            cwd=epic.worktree,
        )

    plain = audit("plain")
    with mock.patch.object(support, "record_of", marked):
        weak = audit("weak")

    assert SECTION not in plain.stdout
    assert section_of(weak.stdout, SECTION) == [
        "- 1 of 3 rows: weak evidence, not equal to a failed assertion; a test file did "
        "not load, so the run does not show that each scenario fails",
        "- task_02_two: V1",
    ], weak.stdout + weak.stderr
    assert plain.returncode == weak.returncode == 0, weak.stdout
    for prefix in ("Result:", "HUMAN_READ_REQUIRED:", "EPIC_AUDIT:"):
        same = [
            [line for line in done.stdout.splitlines() if line.startswith(prefix)]
            for done in (plain, weak)
        ]
        assert same[0] == same[1] and len(same[0]) == 1, prefix
    # The section stands behind the negative proof and is the only difference.
    headings = [line for line in weak.stdout.splitlines() if line.startswith("### ")]
    assert headings[headings.index("### Negative proof") + 1] == f"### {SECTION}"
    added = "\n".join([f"### {SECTION}", *section_of(weak.stdout, SECTION), "", ""])
    without = [
        re.sub(r"\b[0-9a-f]{7,40}\b", "<commit>", report)
        for report in (weak.stdout.replace(added, ""), plain.stdout)
    ]
    assert without[0] == without[1]


def test_gmt_ar_06_the_negative_proof_names_a_load_failure_and_stays_the_same_otherwise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[GMT-AR-06] [Tier C - Integration] the negative proof names a load failure and stays the same otherwise."""
    stub_programs(tmp_path, monkeypatch, {"one": CARGO_LOAD, "two": CARGO_ASSERTION})
    monkeypatch.setenv("D3NEXUS_CACHE_ROOT", str(tmp_path / "cache"))
    tasks = [
        support.FixtureTask(
            f"task_0{number}_{name}",
            (f"src/{name}.txt",),
            (("V1", "RED", f"cargo test --test {name}", "exit non-zero", ""),),
            {f"src/{name}.txt": f"{name}\n"},
        )
        for number, name in ((1, "one"), (2, "two"))
    ]
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=tasks
    )

    done = support.run_script(
        "prove_epic_tests",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        cwd=epic.worktree,
    )

    lines = done.stdout.splitlines()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "task_01_one V1 PROVEN load failure" in lines, done.stdout
    assert "task_02_two V1 PROVEN" in lines, done.stdout
    assert lines[-1] == (
        "NEGATIVE_PROOF: status=PASS mode=enforce proven=2 not_proven=0 unprovable=0 "
        "blocked=0 exempt=0 cached=no"
    )
