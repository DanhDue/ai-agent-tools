"""One epic shows each new message, and the kit registers the epic (epic gate_message_truthfulness).

Covers BDD Scenarios:
- GMT-HP-12: one epic from the design to the audit shows each new message
- GMT-ST-07: the epic is registered for every full run and announced

Each step of the walk runs the real script of the kit. Stand-ins replace only the outside world:
`cargo` on the `PATH`, and the quota data and the reviewer programs of the runner module. A
stand-in for each agent program and for the keychain tool records a start, and there must be
none. Everything lies below the `tmp_path` of the test, which also holds the home.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import shlex
import subprocess
import sys
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

import dtrp_support as ds
import vint_support

KIT = Path(__file__).resolve().parents[1]
ALPHA = ds.STEMS[0]
MIRRORS = tuple(f"{folder}/{ALPHA}.md" for folder in (ds.EPIC_PATH, ds.FEATURES_PATH))
CLEAN = "0 conflicts — safe for concurrent execution"
DESIGN_CHECK = "check_task_contract.py --design"
CARGO_NOT_COMPILED = """\
   Compiling demo v0.1.0 (/work/demo)
error[E0425]: cannot find function `add` in crate `demo`
 --> tests/demo.rs:2:23
error: could not compile `demo` (test "demo") due to 1 previous error
"""
# The TIER-C row of each task runs `tool.py int`, which writes the report of the covered id.
TOOL = """\
import pathlib
import sys


def run():
    pass


if __name__ == "__main__" and sys.argv[1:] == ["int"]:
    report = pathlib.Path("build/test-results/int.xml")
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        '<testsuite><testcase classname="demo" name="test_demo_hp_01"/></testsuite>'
    )
"""
QUALITY = {
    ".agents/quality/check_quality.json": {
        "schema_version": 1,
        "providers": [
            {
                "id": "rust-core",
                "skill": "d3nexus:rust-quality-check",
                "required": True,
                "profiles": ["epic"],
            }
        ],
    },
    ".agents/quality/rust-quality.json": {
        "schema_version": 1,
        "heavy_capabilities": ["coverage"],
        "capabilities": {
            "clippy": ["sh", "-c", "exit 1"],
            "coverage": {"command": ["sh", "-c", "exit 0"], "threshold": 0.0},
            "architecture": ["sh", "-c", "exit 0"],
        },
        "profiles": {"epic": ["clippy", "coverage"]},
    },
}

SECTION = "70"
TITLE = "Gate Message Truthfulness"
# The suites that read the working tree also run when only documents changed.
DOCUMENT_SUITES = frozenset(
    {
        "tests/test_gmt_end_to_end_integration.py",
        "tests/test_gmt_texts_integration.py",
    }
)
SUITE_ENTRY = re.compile(
    r'^[ \t]*\(\s*"(\d+)",\s*"([a-z]+)",\s*"([^"]+)",\s*(\d+),\s*(True|False)\s*\)',
    re.MULTILINE,
)
CHANGELOG_TERMS = (
    "check-conflicts --files",
    "dev_config.py review --epic",
    "quota-check --review",
    "red_kind",
    "No gate became stricter",
    "weak evidence",
    "not equal to a failed assertion",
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
    for name in (
        *vint_support.AMBIENT_GIT,
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "D3NEXUS_HEAVY_SLOT_HELD_DIR",
        "WORKSPACE_ROOT",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def stand_in_programs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Put the stand-ins first on `PATH`; return the file that records a forbidden start.

    `cargo test` prints the report of a test that does not compile until `src/demo.rs` exists.
    """
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    log = stubs / "cargo.log"
    log.write_text(CARGO_NOT_COMPILED, encoding="utf-8")
    started = stubs / "started"
    programs = {
        "cargo": 'case "$1" in fmt|clippy) exit 0 ;; esac\n'
        "if [ -f src/demo.rs ]; then\n"
        '  echo "running 1 test"; echo "test adds ... ok"; exit 0\n'
        "fi\n"
        f"cat {shlex.quote(str(log))}\nexit 101\n",
    }
    for name in ("claude", "codex", "kiro-cli", "agy", "gemini", "security"):
        programs[name] = f"echo {name} >> {shlex.quote(str(started))}\nexit 97\n"
    for name, body in programs.items():
        (stubs / name).write_text(f"#!/bin/sh\n{body}", encoding="utf-8")
        (stubs / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{stubs}{os.pathsep}{os.environ['PATH']}")
    return started


def demo_repo(tmp_path: Path) -> Path:
    """The demo epic with one contract problem, and a branch that changes one of its files.

    The first task is a Rust task with a compiled test in its RED and GREEN rows, a format row
    that changes files instead of checking them, and a test file that no TIER-C row runs.
    """
    tasks = ds.default_tasks()
    first = ds.task_text(
        ALPHA,
        allowed=("src/demo.rs (new)", "tests/demo.rs (new)"),
        mention="Carries LCD-1.",
    )
    for old, new in (
        ("`python3 tool.py red1` | exit 1", "`cargo test --test demo` | exit non-zero"),
        ("`python3 tool.py green1`", "`cargo test --test demo`"),
        ("`ruff check tool.py`", "`cargo fmt`"),
        ("`mypy tool.py`", "`cargo clippy --all-targets -- -D warnings`"),
    ):
        assert old in first
        first = first.replace(old, new)
    tasks[ALPHA] = first
    repo = ds.make_design_repo(
        tmp_path,
        tasks=tasks,
        base_files={
            ".gitignore": "build/\n.worktrees/\n.devtool/state/\n.devtool/logs/\n",
            "tool.py": TOOL,
            **{path: json.dumps(data) for path, data in QUALITY.items()},
        },
    )
    vint_support.git(repo, "checkout", "-q", "-b", "feature/other", "main")
    vint_support.commit(repo, "Other work", {"src/demo.rs": "pub fn other() {}\n"})
    vint_support.git(repo, "checkout", "-q", f"epic/{ds.EPIC}")
    return repo


def edit_mirrors(repo: Path, changes: Mapping[str, str]) -> None:
    """Make the same replacements in the first task and in its mirror."""
    for name in MIRRORS:
        path = repo / name
        text = path.read_text(encoding="utf-8")
        for old, new in changes.items():
            assert old in text, (name, old)
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8")


def script(
    repo: Path, name: str, *args: str, code: int = 0
) -> subprocess.CompletedProcess[str]:
    """Run one script of the kit in `repo` and check its exit code."""
    path = KIT / "scripts" / name
    if not path.is_file():
        path = vint_support.script_path(name)
    done = subprocess.run(
        [sys.executable, str(path), *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert done.returncode == code, f"{name} {args}\n{done.stdout}\n{done.stderr}"
    return done


def quota_check_without_a_reviewer(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> tuple[int, list[str]]:
    """Exit code and lines of `quota-check --review` when each account has an empty window."""
    monkeypatch.syspath_prepend(str(KIT / "scripts"))
    dev_config: Any = importlib.import_module("dev_config")
    runner = dev_config._load_external_review_module()
    full = {"fraction": 1.0}
    quota = {
        "claude": {
            "status": "ACTIVE",
            "gemini5h": {
                "fraction": 0.0,
                "resetTimeLocal": "15:00",
                "countdown": "2h 10m",
            },
            "geminiWeekly": full,
        },
        "codex": {
            "status": "ACTIVE",
            "gemini5h": full,
            "geminiWeekly": {
                "fraction": 0.0,
                "resetTimeLocal": "2026-12-27 06:00",
                "countdown": "1d 6h",
            },
        },
    }
    hooks = {
        "_quota_fetcher_override": lambda cli, _profile=None: dict(quota[cli]),
        "_binary_resolver_override": lambda cli: f"/stub/bin/{cli}",
        "_launcher_override": lambda *_a, **_kw: pytest.fail("a reviewer started"),
    }
    for name, hook in hooks.items():
        monkeypatch.setattr(runner, name, hook)
    capsys.readouterr()
    code = dev_config.main(["--project-root", str(repo), "quota-check", "--review"])
    return code, capsys.readouterr().out.splitlines()


def test_gmt_hp_12_one_epic_from_the_design_to_the_audit_shows_each_new_message(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[GMT-HP-12] [Tier C - Integration] one epic from the design to the audit shows each new message."""
    started = stand_in_programs(tmp_path, monkeypatch)
    repo = demo_repo(tmp_path)
    personas = tmp_path / "home" / ".d3nexus" / "personas.json"
    personas.parent.mkdir()
    layer = {
        "schema_version": 1,
        "review": {"provider_priority": ["claude", "codex"]},
    }
    personas.write_text(json.dumps(layer), encoding="utf-8")

    # 1. Readiness names the first problem, their number and the command; then the repair.
    failed = ds.readiness(repo)

    assert failed.returncode == 1, failed.stdout
    [problem] = [
        line
        for line in failed.stdout.splitlines()
        if line.startswith(f"R1 FAIL {DESIGN_CHECK}: ")
    ]
    assert problem.startswith(f"R1 FAIL {DESIGN_CHECK}: 1 problem; first: "), problem
    assert "cargo fmt --check" in problem.split("; all: ")[0], problem
    command = problem.split("; all: ")[1]
    assert command.startswith("python3 ") and "--design" in command, problem

    edit_mirrors(repo, {"`cargo fmt`": "`cargo fmt --check`"})
    vint_support.commit(repo, "[DEMO] Repair the format row", {})
    ready = ds.readiness(repo)

    assert ready.returncode == 0, ready.stdout
    lost = (
        f"{ALPHA}:V1: tests/demo.rs is run here but by no TIER-C row, and scenario ids "
        "count only from TIER-C reports"
    )
    assert any(
        line.startswith(f"R1 WARN {DESIGN_CHECK}: ") and lost in line
        for line in ready.stdout.splitlines()
    ), ready.stdout

    # 2. The conflict check names the branch that changes a file of the epic.
    lines = script(
        repo, "sync_task_status", "check-conflicts", ds.EPIC
    ).stdout.splitlines()

    assert lines[0] == CLEAN, lines
    assert "note: branch feature/other changes src/demo.rs" in lines, lines

    # 3. The review settings of the epic name each excluded family and its source.
    lines = script(
        repo, "dev_config.py", "review", "--epic", ds.EPIC
    ).stdout.splitlines()

    design = "anthropic (HLD Design model claude-opus-5-5)"
    assert f"Excluded families: {design}" in lines, lines
    assert (
        f"Code review: excluded families: {design}, "
        "google (programmer binding gemini-4-hydrogen-xhigh); eligible: codex"
    ) in lines, lines

    # 4. No reviewer is free, and each line names the reset of the window that blocks.
    code, lines = quota_check_without_a_reviewer(repo, monkeypatch, capsys)

    assert code == 2, lines
    claude, codex = lines
    assert claude.startswith("claude: INSUFFICIENT [quota: "), claude
    assert "5H resets=15:00 (2h 10m)" in claude and "7D resets" not in claude
    assert codex.startswith("codex: INSUFFICIENT [quota: "), codex
    assert "7D resets=2026-12-27 06:00 (1d 6h)" in codex and "5H resets" not in codex

    # 5. The RED run passes and says that its test file did not load.
    mirror = str(repo / ds.FEATURES_PATH / f"{ALPHA}.md")
    weak = (
        "RED_KIND: load-failure (V1): a test file did not load, "
        "so this run does not show that each scenario fails"
    )
    red = script(repo, "run_task_checks", "red", mirror).stdout.splitlines()

    assert weak in red, red

    # 6. The compact gate shows why a check did not run, and no log of an earlier run.
    old_log = repo / "build" / "quality" / "rust-core" / "coverage.log"
    old_log.parent.mkdir(parents=True, exist_ok=True)
    old_log.write_text("error[E0432]: unresolved import\n", encoding="utf-8")
    gate = script(
        repo,
        "verify_polyglot_registry",
        ".agents/quality/check_quality.json",
        "--profile",
        "epic",
        "--execute",
        "--compact",
        code=1,
    )
    lines = gate.stdout.splitlines()

    at = lines.index("GATE_BLOCKED: rust-core:coverage")
    assert lines[at + 1] == "  skipped_after_failure: clippy", lines
    assert "E0432" not in gate.stdout + gate.stderr

    # The task is finished, so that the audit reads its evidence.
    vint_support.write_files(
        repo,
        {
            "src/demo.rs": "pub fn add(a: i32, b: i32) -> i32 { a + b }\n",
            "tests/demo.rs": "#[test]\nfn adds() { assert_eq!(demo::add(1, 1), 2); }\n",
        },
    )
    script(repo, "run_task_checks", "verify", mirror)
    edit_mirrors(repo, {'status: "todo"': 'status: "done"', "- [ ]": "- [x]"})
    done = script(repo, "run_task_checks", "status", mirror).stdout.splitlines()
    assert weak in done and "done gate: PASS" in done, done
    vint_support.commit(repo, f"[DEMO] Complete {ALPHA}", {})

    # 7. The Gate 4 audit counts the load failure as weak evidence.
    audit = script(repo, "audit_epic", "--epic-dir", ds.EPIC, "--base", "main").stdout

    assert f"- {ALPHA}: PASS" in audit.splitlines(), audit
    assert (
        "### RED by load failure\n"
        "- 1 of 1 rows: weak evidence, not equal to a failed assertion; a test file did "
        "not load, so the run does not show that each scenario fails\n"
        f"- {ALPHA}: V1\n"
    ) in audit, audit
    assert not started.exists(), started.read_text(encoding="utf-8")


def test_gmt_st_07_the_epic_is_registered_for_every_full_run_and_announced() -> None:
    """[GMT-ST-07] [Tier C - Integration] the epic is registered for every full run and announced."""
    verify = (KIT / "scripts" / "verify.sh").read_text(encoding="utf-8")
    entries = SUITE_ENTRY.findall(verify)
    suites = sorted(
        path.relative_to(KIT).as_posix()
        for path in (KIT / "tests").glob("test_gmt_*_integration.py")
    )

    assert len(suites) == 10, suites
    assert sorted(entry for entry in entries if entry[0] == SECTION) == [
        (SECTION, "pytest", path, "20", str(path in DOCUMENT_SUITES)) for path in suites
    ]
    listed = Counter(entry[2] for entry in entries if entry[2] in suites)
    assert listed == Counter(suites)
    assert f"# {SECTION}. {TITLE} suites" in verify

    # The usage text is the comment block that starts with "# Usage:".
    usage = re.search(r"^# Usage:\n(?:#.*\n)+", verify, re.MULTILINE)
    assert usage is not None
    named = dict(re.findall(r"^#\s+(\d+)\s{2}(\S.*)$", usage[0], re.MULTILINE))
    assert named.get(SECTION) == TITLE, usage[0]
    last = max(int(entry[0]) for entry in entries)
    assert max(map(int, named)) == last, "name each new last section in the usage text"

    # Everything newer than 1.49.0: "Unreleased", and after the release its version.
    changelog = (KIT / "CHANGELOG.md").read_text(encoding="utf-8")
    newer = changelog.split("\n## 1.49.0 ", 1)[0]
    assert [term for term in CHANGELOG_TERMS if term not in newer] == []
