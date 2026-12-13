#!/usr/bin/env python3
"""Capture the output of real test runners as text fixtures.

Usage:
  vint_capture_runner_output.py --manifest <file> --summary <file> [--timeout 300]

Every case builds a minimal project in a fresh temporary directory, runs one test
command with stdout and stderr merged, and writes `<name>.txt` next to the manifest.
The temporary directory is written as <TMP>, the home directory as <HOME> and the
installation prefix of the Python interpreter as <PYTHON>.

A required case must return the exit code recorded for it; a mismatch, a missing
program or a host path left in the output fails the run. An optional case is skipped
when its program is absent, it needs the network, it times out or its output holds a
host path. For an optional case `no_tests_ran` is true only when the output carries
the runner's own "no tests ran" marker, so a runner without one records false.

Exit codes: 0 every required case produced its fixture; 1 a required case failed.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import pwd
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

TMP_TOKEN = "<TMP>"
HOME_TOKEN = "<HOME>"
PYTHON_TOKEN = "<PYTHON>"
HOST_PATH = re.compile(
    r"(?<![\w.<>~-])/(?:private|var|Users|home|opt|usr|Applications|Library"
    r"|System|nix|root|mnt|srv)/"
)
PYTHON_PROBE = (
    "import os, sys\n"
    "for p in (sys.prefix, sys.base_prefix):\n"
    "    print(p)\n"
    "    print(os.path.realpath(p))\n"
)
NETWORK = re.compile(
    r"Failed host lookup|Could not resolve host|Network is unreachable"
    r"|SocketException|Connection refused|EAI_AGAIN|ENOTFOUND",
    re.IGNORECASE,
)
UNAVAILABLE_PROGRAMS = ("gradle", "vitest")

VERSION_COMMANDS = {
    "pytest": "python3 -m pytest --version",
    "cargo-test": "cargo --version",
    "cargo-nextest": "cargo nextest --version",
    "flutter-test": "flutter --version",
    "swift-test": "swift --version",
    "node-test": "node --version",
}

PYTEST_BASE = {
    "pytest.ini": "[pytest]\n",
    "tests/test_a.py": "def test_a():\n    assert 1 + 1 == 2\n",
}
PYTEST_IMPORT_ERROR = {
    **PYTEST_BASE,
    "calc.py": "def add(a, b):\n    return a + b\n",
    "tests/test_imp.py": (
        "from calc import subtract\n\n\ndef test_add():\n    assert subtract(3, 1) == 2\n"
    ),
}

CARGO_TOML = '[package]\nname = "calc"\nversion = "0.1.0"\nedition = "2021"\n'
RUST_SUM = "pub fn sum(a: i32, b: i32) -> i32 {\n    a + b\n}\n"
RUST_TEST = (
    "\n#[cfg(test)]\nmod tests {\n    use super::*;\n\n"
    "    #[test]\n    fn adds() {\n        assert_eq!(%s(1, 2), 3);\n    }\n}\n"
)
RUST_OK = {"Cargo.toml": CARGO_TOML, "src/lib.rs": RUST_SUM + RUST_TEST % "sum"}
RUST_BROKEN = {"Cargo.toml": CARGO_TOML, "src/lib.rs": RUST_SUM + RUST_TEST % "add"}

FLUTTER_FILES = {
    "pubspec.yaml": (
        "name: vint_probe\nenvironment:\n  sdk: '>=3.0.0 <4.0.0'\n"
        "dependencies:\n  flutter:\n    sdk: flutter\n"
        "dev_dependencies:\n  flutter_test:\n    sdk: flutter\n"
    ),
    "test/sample_test.dart": (
        "import 'package:flutter_test/flutter_test.dart';\n\n"
        "void main() {\n  test('vint_sample', () {\n    expect(1 + 1, 2);\n  });\n}\n"
    ),
}
SWIFT_FILES = {
    "Package.swift": (
        "// swift-tools-version:5.9\nimport PackageDescription\n\n"
        'let package = Package(name: "Vint", targets: [\n'
        '    .target(name: "Vint"),\n'
        '    .testTarget(name: "VintTests", dependencies: ["Vint"]),\n])\n'
    ),
    "Sources/Vint/Vint.swift": (
        "public func vintSum(_ a: Int, _ b: Int) -> Int { a + b }\n"
    ),
    "Tests/VintTests/VintTests.swift": (
        "import XCTest\n@testable import Vint\n\n"
        "final class VintTests: XCTestCase {\n"
        "    func testSum() { XCTAssertEqual(vintSum(1, 2), 3) }\n}\n"
    ),
}
NODE_FILES = {
    "sample.test.js": (
        'const test = require("node:test");\nconst assert = require("node:assert");\n\n'
        'test("vint_sample", () => {\n  assert.strictEqual(1, 1);\n});\n'
    ),
}


@dataclass(frozen=True)
class Case:
    name: str
    runner: str
    case: str
    command: str
    files: Mapping[str, str]
    required: bool = True
    exit: int | None = None
    no_tests_ran: bool = False
    marker: str = ""


@dataclass(frozen=True)
class Captured:
    case: Case
    version: str
    code: int
    text: str
    no_tests_ran: bool


CASES = (
    Case(
        "pytest_deselected",
        "pytest",
        "deselected",
        "python3 -m pytest -q tests/test_a.py -k vint_no_match",
        PYTEST_BASE,
        exit=5,
        no_tests_ran=True,
    ),
    Case(
        "pytest_node_missing",
        "pytest",
        "node_missing",
        "python3 -m pytest -q tests/test_a.py::test_gone",
        PYTEST_BASE,
        exit=4,
        no_tests_ran=True,
    ),
    Case(
        "pytest_file_missing",
        "pytest",
        "file_missing",
        "python3 -m pytest -q src/calc.py::test_inline",
        PYTEST_BASE,
        exit=4,
        no_tests_ran=True,
    ),
    Case(
        "pytest_collection_error",
        "pytest",
        "collection_error",
        "python3 -m pytest -q tests/test_imp.py::test_add",
        PYTEST_IMPORT_ERROR,
        exit=4,
    ),
    Case(
        "cargo_test_no_match",
        "cargo-test",
        "no_match",
        "cargo test --lib vint_no_match",
        RUST_OK,
        exit=0,
        no_tests_ran=True,
    ),
    Case(
        "cargo_test_compile_error",
        "cargo-test",
        "compile_error",
        "cargo test --lib adds",
        RUST_BROKEN,
        exit=101,
    ),
    Case(
        "cargo_nextest_no_match",
        "cargo-nextest",
        "no_match",
        "cargo nextest run --lib vint_no_match",
        RUST_OK,
        exit=4,
        no_tests_ran=True,
    ),
    Case(
        "cargo_nextest_compile_error",
        "cargo-nextest",
        "compile_error",
        "cargo nextest run --lib adds",
        RUST_BROKEN,
        exit=101,
    ),
    Case(
        "optional_flutter_test_no_match",
        "flutter-test",
        "no_match",
        "flutter test --plain-name vint_no_match",
        FLUTTER_FILES,
        required=False,
        marker=r"No tests ran",
    ),
    Case(
        "optional_swift_test_no_match",
        "swift-test",
        "no_match",
        "swift test --filter VintNoMatch",
        SWIFT_FILES,
        required=False,
        marker=r"No matching test cases were run",
    ),
    Case(
        "optional_node_test_no_match",
        "node-test",
        "no_match",
        "node --test --test-name-pattern vint_no_match",
        NODE_FILES,
        required=False,
    ),
)


def home_directories() -> list[str]:
    candidates = (
        os.environ.get("HOME"),
        os.environ.get("REAL_HOME"),
        str(Path.home()),
        pwd.getpwuid(os.getuid()).pw_dir,
    )
    return sorted({c for c in candidates if c and c != "/"}, key=len, reverse=True)


@functools.cache
def python_prefixes() -> list[str]:
    """Installation prefixes of the `python3` that pytest runs under."""
    probe = subprocess.run(
        ["python3", "-c", PYTHON_PROBE], capture_output=True, text=True, check=False
    )
    found = {line.strip() for line in probe.stdout.splitlines()}
    return sorted((p for p in found if p not in ("", "/")), key=len, reverse=True)


def sanitise(text: str, tmp: Path) -> str:
    """Replace the host directories that a runner prints; longest first."""
    temporary = sorted({str(tmp), str(tmp.resolve())}, key=len, reverse=True)
    for token, directories in (
        (TMP_TOKEN, temporary),
        (PYTHON_TOKEN, python_prefixes()),
        (HOME_TOKEN, home_directories()),
    ):
        for directory in directories:
            text = text.replace(directory, token)
    return text


def write_project(root: Path, files: Mapping[str, str]) -> None:
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def case_env(tmp: Path) -> dict[str, str]:
    return {
        **os.environ,
        "PAGER": "cat",
        "NO_COLOR": "1",
        "CARGO_TERM_COLOR": "never",
        "CARGO_TARGET_DIR": str(tmp / "target"),
    }


def run_command(
    command: str, cwd: Path, env: Mapping[str, str], timeout: int
) -> tuple[int | None, str]:
    """Run one command; the exit code is None when the process group was killed."""
    process = subprocess.Popen(
        shlex.split(command),
        cwd=cwd,
        env=dict(env),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    )
    try:
        output, _ = process.communicate(timeout=timeout)
        return process.returncode, output
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        output, _ = process.communicate()
        return None, output


def runner_version(runner: str, cwd: Path, env: Mapping[str, str], timeout: int) -> str:
    _, output = run_command(VERSION_COMMANDS[runner], cwd, env, timeout)
    return next((line.strip() for line in output.splitlines() if line.strip()), "")


def attempt(case: Case, timeout: int) -> Captured | str:
    """The captured run, or the reason this case produced no fixture."""
    program = shlex.split(case.command)[0]
    if shutil.which(program) is None:
        return f"{program} not found on PATH"
    with tempfile.TemporaryDirectory(prefix="vint-", ignore_cleanup_errors=True) as raw:
        tmp = Path(raw)
        write_project(tmp, case.files)
        env = case_env(tmp)
        code, output = run_command(case.command, tmp, env, timeout)
        if code is None:
            return f"timeout after {timeout} s"
        version = sanitise(runner_version(case.runner, tmp, env, timeout), tmp)
        text = sanitise(output, tmp)
    if not case.required and NETWORK.search(text):
        return "needs the network"
    leaked = HOST_PATH.search(text)
    if leaked:
        return f"host path remains in the output ({leaked.group(0)})"
    if case.exit is not None and code != case.exit:
        return f"exit {code}, expected {case.exit}"
    no_tests = case.no_tests_ran or bool(case.marker and re.search(case.marker, text))
    return Captured(case, version, code, text, no_tests)


def render(captured: Captured) -> str:
    case = captured.case
    header = (
        f"# runner: {case.runner}\n# version: {captured.version}\n"
        f"# command: {case.command}\n# exit: {captured.code}\n# ---\n"
    )
    text = captured.text
    return header + (text if text.endswith("\n") or not text else text + "\n")


def manifest_entry(captured: Captured) -> dict[str, object]:
    case = captured.case
    return {
        "file": f"{case.name}.txt",
        "runner": case.runner,
        "case": case.case,
        "command": case.command,
        "exit": captured.code,
        "no_tests_ran": captured.no_tests_ran,
        "required": case.required,
    }


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args(argv)
    captured: list[Captured] = []
    unavailable: list[dict[str, str]] = []
    errors: list[str] = []
    for case in CASES:
        result = attempt(case, args.timeout)
        if isinstance(result, Captured):
            captured.append(result)
        elif case.required:
            errors.append(f"{case.name}: {result}")
        else:
            unavailable.append({"runner": case.runner, "reason": result})
    unavailable += [
        {"runner": program, "reason": "not found on PATH"}
        for program in UNAVAILABLE_PROGRAMS
        if shutil.which(program) is None
    ]
    if errors:
        print("\n".join(f"error: {error}" for error in errors), file=sys.stderr)
        return 1
    directory = args.manifest.parent
    directory.mkdir(parents=True, exist_ok=True)
    for item in captured:
        (directory / f"{item.case.name}.txt").write_text(render(item), encoding="utf-8")
        print(f"captured: {item.case.name}")
    for entry in unavailable:
        print(f"unavailable: {entry['runner']} ({entry['reason']})")
    manifest = {
        "schema": 1,
        "fixtures": [manifest_entry(item) for item in captured],
        "unavailable": unavailable,
    }
    write_json(args.manifest, manifest)
    versions = {item.case.runner: item.version for item in captured}
    write_json(args.summary, {"manifest": manifest, "versions": versions})
    return 0


if __name__ == "__main__":
    sys.exit(main())
