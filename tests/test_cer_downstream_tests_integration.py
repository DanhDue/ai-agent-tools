"""Downstream tests come from git, and an epic gate says what it left out (epic claim_evidence_rules).

Covers BDD Scenarios:
- CER-HP-05: A test file that git ignores is no downstream test
- CER-HP-06: An epic gate says once which tests it did not run
- CER-EC-03: No note when there is nothing to say
- CER-EC-04: A project names the capability that runs its tests
- CER-FR-02: A wrong name in the new manifest field is refused
- CER-FR-03: The gate goes on when the search for tests fails
"""

from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType
from typing import Any, NamedTuple

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
PYQ_SCRIPTS = REPO_ROOT / "skills" / "python-quality-check" / "resources" / "scripts"
VERIFY_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"
VALIDATE_SCRIPT = PYQ_SCRIPTS / "validate_python_quality.py"
PROVIDER_ID = "py-core"
TEST_FILES = ("test_one", "test_two", "test_three", "test_four")
NOTE_SENTENCE = (
    " If a script of the project runs them, list its capability in"
    " test_suite_capabilities."
)
FIRST_THREE = "tests/test_four.py, tests/test_one.py, tests/test_three.py"


class Run(NamedTuple):
    """The result of one gate run as a program."""

    code: int
    lines: list[str]
    stdout: str
    output: str


@pytest.fixture(autouse=True)
def _isolated_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test, and each process it starts, away from the host."""
    home = tmp_path / "home"
    home.mkdir()
    for key in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(key, str(home))
    for key in (
        "D3NEXUS_HOST_LOAD_MAX",
        "D3NEXUS_HOST_MEMORY_GATE",
        "D3NEXUS_HEAVY_QUALITY_SLOTS",
    ):
        monkeypatch.setenv(key, "0")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """The gate script, imported when a test asks for it."""
    monkeypatch.syspath_prepend(str(QC_SCRIPTS))
    return importlib.import_module("verify_polyglot_registry")


@pytest.fixture
def validator(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """The validator of the Python manifest, imported when a test asks for it."""
    monkeypatch.syspath_prepend(str(PYQ_SCRIPTS))
    return importlib.import_module("validate_python_quality")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _git(repo: Path, *args: str) -> None:
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    subprocess.run(
        ["git", *identity, "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _commit_all(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _manifest(
    *, test_command: list[str] | None = None, suite: list[str] | None = None
) -> dict[str, Any]:
    """A Python manifest whose tests start in a script, unless `test_command` says else."""
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "capabilities": {
            "test": test_command or ["bash", "run_tests.sh"],
            "architecture": ["sh", "-c", "exit 0"],
        },
        "profiles": {
            "pr": ["test"],
            "epic": ["test", "architecture"],
            "scheduled": ["architecture"],
            "release": ["test", "architecture"],
        },
    }
    if suite is not None:
        manifest["test_suite_capabilities"] = suite
    return manifest


def _make_repo(
    root: Path,
    *,
    manifest: dict[str, Any] | None = None,
    changed: str = "src/app/store.py",
) -> Path:
    """A Python repository on branch "feature": one commit on "main" and one that changes `changed`.

    Four test files import the module "app.store"; none of them has its name.
    """
    quality = root / ".agents" / "quality"
    registry = {
        "schema_version": 1,
        "providers": [
            {
                "id": PROVIDER_ID,
                "skill": "d3nexus:python-quality-check",
                "required": True,
                "profiles": ["pr", "epic", "scheduled", "release"],
            }
        ],
    }
    _write(quality / "check_quality.json", json.dumps(registry))
    _write(quality / "python-quality.json", json.dumps(manifest or _manifest()))
    _write(root / ".gitignore", "build/\n.devtool/\n.pytest_cache/\n__pycache__/\n")
    _write(root / "pytest.ini", "[pytest]\npythonpath = src\n")
    _write(root / "run_tests.sh", "exit 0\n")
    _write(root / "README.md", "# Fixture\n")
    _write(root / "src" / "app" / "store.py", "VALUE = 1\n")
    for name in TEST_FILES:
        _write(
            root / "tests" / f"{name}.py",
            f"from app.store import VALUE\n\n\ndef {name}() -> None:\n"
            "    assert VALUE == 1\n",
        )
    _git(root, "init", "-q", "-b", "main")
    _commit_all(root, "Initial fixture")
    _git(root, "checkout", "-q", "-b", "feature")
    with (root / changed).open("a", encoding="utf-8") as handle:
        handle.write("\nCHANGED = True\n")
    _commit_all(root, "Change one file")
    return root


def _run_gate(repo: Path, profile: str, *flags: str, runner: Path | None = None) -> Run:
    """Run the gate as a program, or `runner` in its place, against `repo`."""
    registry = repo / ".agents" / "quality" / "check_quality.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(runner or VERIFY_SCRIPT),
            str(registry),
            "--profile",
            profile,
            "--base-ref",
            "main",
            "--execute",
            *flags,
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )
    return Run(
        proc.returncode,
        proc.stdout.splitlines(),
        proc.stdout,
        proc.stdout + proc.stderr,
    )


def _notes(run: Run) -> list[str]:
    return [line for line in run.lines if line.startswith("GATE_NOTE: ")]


def _note_text(profile: str, *, sentence: bool) -> str:
    """The text of the note for the fixture repository: four files, three of them named."""
    text = (
        f"downstream_tests is not part of profile {profile}. 4 test files import"
        " or name a changed module, and no pytest command of this profile names"
        f" them: {FIRST_THREE} and 1 more."
    )
    return text + NOTE_SENTENCE if sentence else text


def test_cer_hp_05_a_test_file_that_git_ignores_is_no_downstream_test(
    gate: ModuleType, tmp_path: Path
) -> None:
    """[CER-HP-05] [Tier C - Integration] a test file that git ignores is no downstream test."""
    repo = tmp_path / "repo"
    test_body = "def test_store() -> None:\n    assert True\n"
    _write(repo / ".gitignore", "old_copy/\n")
    _write(repo / "src" / "app" / "store.py", "VALUE = 1\n")
    _write(repo / "tests" / "test_store.py", test_body)
    _write(repo / "old_copy" / "tests" / "test_store.py", test_body)
    _write(repo / "build" / "tests" / "test_store.py", test_body)
    _git(repo, "init", "-q", "-b", "main")
    _commit_all(repo, "Initial fixture")
    _write(repo / "tests" / "test_new_store.py", test_body)

    found = gate.discover_downstream_test_targets(repo, ["src/app/store.py"])
    assert found == ["tests/test_new_store.py", "tests/test_store.py"], (
        f"expected the tracked and the new test only, got {found}"
    )

    # Outside a git repository the walk of the folder tree stays.
    plain = tmp_path / "plain"
    for rel in (
        "src/app/store.py",
        "tests/test_store.py",
        "tests/test_new_store.py",
        "old_copy/tests/test_store.py",
        "build/tests/test_store.py",
    ):
        _write(plain / rel, test_body)
    walked = gate.discover_downstream_test_targets(plain, ["src/app/store.py"])
    assert walked == [
        "old_copy/tests/test_store.py",
        "tests/test_new_store.py",
        "tests/test_store.py",
    ], f"outside git the walk keeps its result, got {walked}"

    # A tracked file that is missing on the disk is no candidate.
    (repo / "tests" / "test_store.py").unlink()
    candidates = gate._downstream_candidates(repo)
    assert "tests/test_store.py" not in candidates, "a deleted file is no candidate"
    assert "tests/test_new_store.py" in candidates, "a new file is a candidate"
    assert "build/tests/test_store.py" not in candidates, (
        "an ignored folder name stays out"
    )
    assert candidates == sorted(set(candidates)), "candidates are sorted and unique"


def test_cer_hp_06_an_epic_gate_says_once_which_tests_it_did_not_run(
    tmp_path: Path,
) -> None:
    """[CER-HP-06] [Tier C - Integration] an epic gate says once which tests it did not run."""
    repo = _make_repo(tmp_path / "repo")
    text = _note_text("epic", sentence=True)

    compact = _run_gate(repo, "epic", "--compact")
    notes = _notes(compact)
    assert notes == [f"GATE_NOTE: {PROVIDER_ID}:{text}"], compact.output
    assert compact.code == 0, compact.output
    assert compact.lines[-1] == "GATE_VERDICT: PASS", compact.output
    last_check = compact.lines.index(f"GATE_PASS: {PROVIDER_ID}:test")
    assert compact.lines.index(notes[0]) > last_check, (
        "the note follows the lines of the checks"
    )

    # The JSON output is the default of the gate; it has no flag of its own.
    result = json.loads(_run_gate(repo, "epic").stdout)
    provider = result["aggregated"]["providers"][0]
    assert text in provider["warnings"], provider["warnings"]
    assert result["status"] == "PASS", "the note does not change the verdict"
    assert [c["status"] for c in provider["checks"]] == ["PASS", "PASS"], (
        "the note adds no check"
    )


def test_cer_ec_03_no_note_when_there_is_nothing_to_say(tmp_path: Path) -> None:
    """[CER-EC-03] [Tier C - Integration] no note when there is nothing to say."""
    readme_only = _make_repo(tmp_path / "readme", changed="README.md")
    visible = _make_repo(
        tmp_path / "visible",
        manifest=_manifest(test_command=[sys.executable, "-m", "pytest", "-q"]),
    )
    in_pr = _make_repo(tmp_path / "pr")

    for label, repo, profile in (
        ("a change in README.md only", readme_only, "epic"),
        ("a visible pytest command", visible, "epic"),
        ("the profile pr", in_pr, "pr"),
    ):
        run = _run_gate(repo, profile, "--compact")
        assert run.code == 0, f"{label}: {run.output}"
        assert "GATE_NOTE:" not in run.output, f"{label}: {run.output}"
        if profile == "pr":
            assert f"GATE_PASS: {PROVIDER_ID}:downstream_tests" in run.lines, (
                f"{label}: the step downstream_tests stays in pr: {run.output}"
            )


def test_cer_ec_04_a_project_names_the_capability_that_runs_its_tests(
    tmp_path: Path,
) -> None:
    """[CER-EC-04] [Tier C - Integration] a project names the capability that runs its tests."""
    repo = _make_repo(tmp_path / "repo", manifest=_manifest(suite=["test"]))

    epic = _run_gate(repo, "epic", "--compact")
    assert epic.code == 0, epic.output
    assert "GATE_NOTE:" not in epic.output, "epic runs the capability: no note"

    pr = _run_gate(repo, "pr")
    assert pr.code == 0, pr.output
    ids = [
        c["id"] for c in json.loads(pr.stdout)["aggregated"]["providers"][0]["checks"]
    ]
    assert ids == ["test"], f"pr runs no step downstream_tests, got {ids}"

    scheduled = _run_gate(repo, "scheduled", "--compact")
    assert scheduled.code == 0, scheduled.output
    assert _notes(scheduled) == [
        f"GATE_NOTE: {PROVIDER_ID}:{_note_text('scheduled', sentence=False)}"
    ], f"scheduled does not run the capability: {scheduled.output}"
    assert "test_suite_capabilities" not in scheduled.output, (
        "the project has the field already, so the note does not recommend it"
    )


def test_cer_fr_02_a_wrong_name_in_the_new_manifest_field_is_refused(
    validator: ModuleType,
) -> None:
    """[CER-FR-02] [Tier C - Integration] a wrong name in the new manifest field is refused."""
    base: dict[str, Any] = {
        "schema_version": 1,
        "capabilities": {"test": ["pytest"]},
        "profiles": {"pr": ["test"], "epic": ["test"]},
    }
    for label, value in (
        ("a name that no capability has", ["tests"]),
        ("a text in place of a list", "test"),
        ("a name twice", ["test", "test"]),
    ):
        result = validator.validate_python_config(
            {**base, "test_suite_capabilities": value}
        )
        assert result["status"] == "BLOCKED", f"{label}: {result}"
        findings = result["findings"]
        assert [f["code"] for f in findings] == ["invalid_test_suite_capabilities"], (
            f"{label}: one finding with the new code, got {findings}"
        )
        message = findings[0]["message"]
        assert "test_suite_capabilities" in message, f"{label}: {message}"
        assert "capabilities that exist: test" in message, f"{label}: {message}"
        if label.startswith("a name that"):
            assert "'tests'" in message, f"{label}: the message names the wrong value"

    ok = validator.validate_python_config({**base, "test_suite_capabilities": ["test"]})
    assert ok["status"] == "PASS", f"a manifest with 'test' passes: {ok}"

    # The manifest of this repository has the field and passes the validator.
    manifest = json.loads(
        (REPO_ROOT / ".agents" / "quality" / "python-quality.json").read_text("utf-8")
    )
    assert manifest.get("test_suite_capabilities") == ["test"], (
        "the manifest of this repository names the capability that runs its tests"
    )
    for profile in ("pr", "epic"):
        proc = subprocess.run(
            [
                sys.executable,
                str(VALIDATE_SCRIPT),
                str(REPO_ROOT / ".agents" / "quality" / "python-quality.json"),
                "--profile",
                profile,
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert proc.returncode == 0, f"{profile}: {proc.stdout}{proc.stderr}"


def test_cer_fr_03_the_gate_goes_on_when_the_search_for_tests_fails(
    tmp_path: Path,
) -> None:
    """[CER-FR-03] [Tier C - Integration] the gate goes on when the search for tests fails."""
    repo = _make_repo(tmp_path / "repo")
    runner = tmp_path / "failing_search_runner.py"
    _write(
        runner,
        "import sys\n\n"
        f"sys.path.insert(0, {str(QC_SCRIPTS)!r})\n"
        "import verify_polyglot_registry as gate\n\n\n"
        "def _search_fails(*args, **kwargs):\n"
        '    raise OSError("the search for downstream tests failed")\n\n\n'
        "gate.discover_downstream_test_targets = _search_fails\n"
        "raise SystemExit(gate.main(sys.argv[1:]))\n",
    )

    plain = _run_gate(repo, "epic", "--compact")
    assert len(_notes(plain)) == 1, (
        f"the search works without the fault: {plain.output}"
    )

    failing = _run_gate(repo, "epic", "--compact", runner=runner)
    assert failing.code == plain.code == 0, failing.output
    assert "GATE_NOTE:" not in failing.output, failing.output
    assert "Traceback" not in failing.output, failing.output
    assert failing.lines[-1] == "GATE_VERDICT: PASS", failing.output
    assert [line for line in failing.lines if line.startswith("GATE_PASS")] == [
        line for line in plain.lines if line.startswith("GATE_PASS")
    ], "the checks of the gate are the same"
