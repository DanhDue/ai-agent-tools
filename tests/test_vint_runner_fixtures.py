"""Runner output fixtures, the capture script's sanitiser and the fixture-epic support."""

from __future__ import annotations

import json
import os
import pwd
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import vint_capture_runner_output as capture
import vint_support as support

Row = tuple[str, str, str, str, str]
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vint_runner_output"
RED = ("V1", "RED", "python3 -m pytest -q tests/test_calc.py::test_add", "exit 1", "")
GREEN = ("V2", "GREEN", "python3 -m pytest -q tests/test_calc.py", "exit 0", "")
MEASURE = ("V1", "MEASURE", "python3 -c 'print(1)'", "exit 0", "")
PIPED = ("V2", "GREEN", "python3 -c 'print(1)' | cat", "exit 0", "")
CALC = {
    "src/calc.py": "def add(a, b):\n    return a + b\n",
    "tests/test_calc.py": "from src.calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
}


def header_of(name: str) -> dict[str, str]:
    header: dict[str, str] = {}
    for line in (FIXTURES / f"{name}.txt").read_text(encoding="utf-8").splitlines():
        if line == "# ---":
            return header
        key, _, value = line.removeprefix("# ").partition(": ")
        header[key] = value
    raise AssertionError(f"{name}: the header has no terminator")


def host_markers() -> list[str]:
    homes = {
        str(Path.home()),
        os.path.expanduser("~"),
        os.environ.get("HOME", ""),
        os.environ.get("REAL_HOME", ""),
        pwd.getpwuid(os.getuid()).pw_dir,
    }
    return [h for h in homes if h and h != "/"] + [
        "/private/var/folders",
        "/var/folders",
    ]


@pytest.mark.parametrize(
    ("name", "runner", "exit_code", "no_tests_ran"),
    [
        ("pytest_deselected", "pytest", 5, True),
        ("pytest_node_missing", "pytest", 4, True),
        ("pytest_file_missing", "pytest", 4, True),
        ("pytest_collection_error", "pytest", 4, False),
        ("cargo_test_no_match", "cargo-test", 0, True),
        ("cargo_test_compile_error", "cargo-test", 101, False),
        ("cargo_nextest_no_match", "cargo-nextest", 4, True),
        ("cargo_nextest_compile_error", "cargo-nextest", 101, False),
    ],
)
def test_vint_required_runner_fixtures_are_captured_and_sanitised(
    name: str, runner: str, exit_code: int, no_tests_ran: bool
) -> None:
    """The fixture exists, records the observed exit code and holds no host path."""
    header = header_of(name)
    assert header["runner"] == runner
    assert header["exit"] == str(exit_code)
    text = (FIXTURES / f"{name}.txt").read_text(encoding="utf-8")
    assert [m for m in host_markers() if m in text] == []
    assert capture.HOST_PATH.search(text) is None
    manifest = json.loads((FIXTURES / "MANIFEST.json").read_text(encoding="utf-8"))
    entry = next(e for e in manifest["fixtures"] if e["file"] == f"{name}.txt")
    assert (entry["runner"], entry["exit"], entry["no_tests_ran"]) == (
        runner,
        exit_code,
        no_tests_ran,
    )
    assert entry["required"] is True
    assert entry["command"] == header["command"]


@pytest.mark.parametrize(
    "on_path", [False, True], ids=["runners-not-on-path", "runners-on-path"]
)
def test_vint_manifest_lists_every_fixture_and_every_unavailable_runner(
    monkeypatch: pytest.MonkeyPatch, on_path: bool
) -> None:
    """The committed manifest is checked on its own: this host's PATH changes nothing."""
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name, *args, **kwargs: f"/bin/{name}" if on_path else None,
    )
    manifest = json.loads((FIXTURES / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == 1
    on_disk = {p.name for p in FIXTURES.glob("*.txt")}
    listed = {entry["file"] for entry in manifest["fixtures"]}
    assert len(on_disk) >= 8
    assert listed == on_disk
    assert sum(1 for e in manifest["fixtures"] if e["required"]) == 8
    assert all(e["reason"] for e in manifest["unavailable"])
    unavailable = [e["runner"] for e in manifest["unavailable"]]
    optional = {case.runner for case in capture.CASES if not case.required}
    assert len(unavailable) == len(set(unavailable))
    assert set(capture.UNAVAILABLE_PROGRAMS) <= set(unavailable)
    assert set(unavailable) <= set(capture.UNAVAILABLE_PROGRAMS) | optional
    assert set(unavailable).isdisjoint(e["runner"] for e in manifest["fixtures"])


@pytest.mark.parametrize(
    ("missing", "listed"),
    [
        pytest.param({"gradle", "vitest"}, ["gradle", "vitest"], id="both-missing"),
        pytest.param({"vitest"}, ["vitest"], id="one-missing"),
        pytest.param(set(), [], id="both-on-path"),
    ],
)
def test_vint_capture_lists_a_program_as_unavailable_only_when_it_is_not_on_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    missing: set[str],
    listed: list[str],
) -> None:
    """With no case to run, the unavailable list follows `shutil.which` alone."""
    monkeypatch.setattr(capture, "CASES", ())
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name, *args, **kwargs: None if name in missing else f"/bin/{name}",
    )
    manifest = tmp_path / "out" / "MANIFEST.json"
    summary = tmp_path / "summary.json"
    assert capture.main(["--manifest", str(manifest), "--summary", str(summary)]) == 0
    assert json.loads(manifest.read_text(encoding="utf-8"))["unavailable"] == [
        {"runner": program, "reason": "not found on PATH"} for program in listed
    ]


def test_vint_capture_sanitise_names_the_temporary_python_and_home_directories(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home = tmp_path / "home"
    tmp = home / "work" / "vint-1"
    prefix = capture.python_prefixes()[0]
    monkeypatch.setenv("HOME", str(home))
    text = f"{tmp}/a {tmp.resolve()}/b {prefix}/lib/c {home}/.cargo/d"
    assert (
        capture.sanitise(text, tmp) == "<TMP>/a <TMP>/b <PYTHON>/lib/c <HOME>/.cargo/d"
    )


@pytest.fixture(scope="module")
def epic_with_one_done_task(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[support.FixtureEpic]:
    task = support.FixtureTask("task_01_demo", ["src/calc.py"], [GREEN], CALC)
    yield support.make_fixture_epic(
        tmp_path_factory.mktemp("receipt"),
        base_files={"README.md": "demo\n"},
        tasks=[task],
    )


@pytest.mark.parametrize(
    ("rows", "red_na", "files"),
    [
        pytest.param([GREEN], None, CALC, id="green-only"),
        pytest.param([RED, GREEN], None, CALC, id="red-pytest"),
        pytest.param([GREEN], "docs only", CALC, id="red-n-a"),
        pytest.param([MEASURE, GREEN], None, CALC, id="measure"),
        pytest.param([PIPED], None, CALC, id="pipe-in-command"),
        pytest.param(
            [GREEN], None, {"README.md": None, **CALC}, id="deletes-a-base-file"
        ),
    ],
)
def test_vint_fixture_epic_passes_the_unchanged_audit_and_a_receipt_leaves_it_clean(
    tmp_path: Path,
    rows: list[Row],
    red_na: str | None,
    files: dict[str, str | None],
) -> None:
    tasks = [
        support.FixtureTask("task_01_demo", list(files), rows, files, red_na),
        support.FixtureTask("task_02_later", ["later.txt"], [], {}, done=False),
    ]
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=tasks
    )
    audit = support.run_script(
        "audit_epic.py",
        "--epic-dir",
        epic.epic_dir,
        "--base",
        epic.base,
        cwd=epic.worktree,
    )
    assert audit.returncode == 0, audit.stdout + audit.stderr
    assert "task_01_demo: PASS" in audit.stdout
    assert "amended since creation" not in audit.stdout
    assert "task_02_later" not in audit.stdout.split("### Legacy tasks")[0]
    assert support.git(epic.worktree, "status", "--porcelain") == ""
    receipt = support.write_proof_receipt(epic.worktree)
    assert receipt.is_file()
    assert support.git(epic.worktree, "status", "--porcelain") == ""


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        pytest.param(
            {}, {"status": "PASS", "mode": "enforce", "rows_digest": ""}, id="defaults"
        ),
        pytest.param(
            {
                "status": "FAIL",
                "mode": "report",
                "rows": [{"task": "t", "row": "V1"}],
                "revert_set": ["src/calc.py"],
                "rows_digest": "abc",
            },
            {
                "status": "FAIL",
                "mode": "report",
                "rows": [{"task": "t", "row": "V1"}],
                "revert_set": ["src/calc.py"],
                "rows_digest": "abc",
            },
            id="explicit",
        ),
        pytest.param(
            {"base": "no-such-ref"}, {"merge_base_sha": ""}, id="unresolved-base"
        ),
    ],
)
def test_vint_write_proof_receipt_binds_the_receipt_to_the_code_tree(
    epic_with_one_done_task: support.FixtureEpic,
    options: dict[str, Any],
    expected: dict[str, Any],
) -> None:
    worktree = epic_with_one_done_task.worktree
    path = support.write_proof_receipt(worktree, **options)
    receipt = json.loads(path.read_text(encoding="utf-8"))
    registry = support.load_script_module("verify_polyglot_registry")
    assert path == worktree / "build" / "quality" / "negative_proof.json"
    assert receipt["schema"] == 1
    assert receipt["head_sha"] == support.git(worktree, "rev-parse", "HEAD")
    assert receipt["code_tree_sha"] == registry.compute_code_tree_fingerprint(worktree)
    if "merge_base_sha" not in expected:
        assert receipt["merge_base_sha"] == support.git(
            worktree, "merge-base", "main", "HEAD"
        )
    assert {k: receipt[k] for k in expected} == expected


@pytest.mark.parametrize(
    ("options", "digest"),
    [
        pytest.param({"epic_dir": "demo"}, "digest:demo", id="from-the-epic"),
        pytest.param(
            {"epic_dir": "demo", "rows_digest": "given"}, "given", id="argument-wins"
        ),
    ],
)
def test_vint_write_proof_receipt_takes_the_rows_digest_from_prove_epic_tests(
    monkeypatch: pytest.MonkeyPatch,
    epic_with_one_done_task: support.FixtureEpic,
    options: dict[str, Any],
    digest: str,
) -> None:
    real = support.load_script_module
    stub = SimpleNamespace(
        collect_units=lambda worktree, epic_dir: epic_dir,
        rows_digest=lambda units: f"digest:{units}",
    )
    monkeypatch.setattr(
        support,
        "load_script_module",
        lambda name: stub if name == "prove_epic_tests" else real(name),
    )
    path = support.write_proof_receipt(epic_with_one_done_task.worktree, **options)
    assert json.loads(path.read_text(encoding="utf-8"))["rows_digest"] == digest


def test_vint_make_repo_and_commit_use_a_fixed_identity_and_the_default_gitignore(
    tmp_path: Path,
) -> None:
    repo = support.make_repo(tmp_path, {"a.txt": "a\n", "dir/b.txt": "b\n"})
    assert support.git(repo, "branch", "--show-current") == "main"
    assert support.git(repo, "show", "HEAD:.gitignore") == "build/\n.worktrees/"
    sha = support.commit(
        repo, "Change", {"a.txt": "changed\n", "dir/b.txt": None, "c.txt": "c\n"}
    )
    assert sha == support.git(repo, "rev-parse", "HEAD")
    assert support.git(repo, "ls-tree", "-r", "--name-only", "HEAD").split() == [
        ".gitignore",
        "a.txt",
        "c.txt",
    ]
    assert support.git(repo, "log", "-1", "--format=%an <%ae>|%cn <%ce>") == (
        "Vint Test <vint@example.com>|Vint Test <vint@example.com>"
    )
    with pytest.raises(subprocess.CalledProcessError):
        support.git(repo, "rev-parse", "--verify", "no-such-ref")


def test_vint_make_repo_keeps_a_gitignore_that_the_caller_provides(
    tmp_path: Path,
) -> None:
    repo = support.make_repo(tmp_path, {".gitignore": "custom/\n"})
    assert support.git(repo, "show", "HEAD:.gitignore") == "custom/"


def test_vint_make_fixture_epic_commits_the_registry_in_the_base_commit(
    tmp_path: Path,
) -> None:
    registry = {"verification_integrity": "report"}
    epic = support.make_fixture_epic(
        tmp_path, base_files={"README.md": "demo\n"}, tasks=[], registry=registry
    )
    committed = support.git(
        epic.repo, "show", "main:.agents/quality/check_quality.json"
    )
    assert json.loads(committed) == registry
    assert (epic.worktree / ".devtool" / "epic" / "demo" / "demo.md").is_file()
    assert support.git(epic.worktree, "branch", "--show-current") == "epic/demo"
    assert epic.base == "main"


@pytest.mark.parametrize("name", ["audit_epic", "audit_epic.py"])
def test_vint_run_script_and_load_script_module_resolve_a_kit_script_by_file_name(
    tmp_path: Path, name: str
) -> None:
    module = support.load_script_module(name)
    assert Path(str(module.__file__)) == support.DI_SCRIPTS / "audit_epic.py"
    assert str(support.DI_SCRIPTS) in sys.path
    done = support.run_script(name, "--help", cwd=tmp_path, env={"VINT_PROBE": "1"})
    assert done.returncode == 0
    assert "--epic-dir" in done.stdout
    with pytest.raises(FileNotFoundError):
        support.load_script_module("no_such_kit_script")
