"""Tier C integration tests for Task 06 of dispatch_truthfulness: changed files against Allowed files.

Covers BDD Scenarios:
- DTF-HP-06: Changes inside the task's Allowed files pass, however they were made
- DTF-EC-06: Earlier changes do not count, and deletions and protected files do
- DTF-ST-06: A committed change outside the list is reported and nothing is undone
- DTF-AR-06: Every launch path checks the list, and a caller can pass it
- DTF-FR-06: A check that did not run is never claimed
"""

from __future__ import annotations

from collections.abc import Sequence
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"
RUNNER_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
DEV_IMPL_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)
SUBPROCESS_TIMEOUT_SECONDS = 90
PROTECTED_FILE = ".devtool/epic/demo_epic/bdd_scenarios.md"

# What a stub shares: a `git` helper, run in the folder that the dispatch started it in.
STUB_PRELUDE = r"""
import os
import subprocess


def git(*argv):
    subprocess.run(["git", *argv], check=True, stdout=subprocess.DEVNULL)


def write(path, text, mode="w"):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, mode) as handle:
        handle.write(text)
"""


@pytest.fixture(autouse=True)
def real_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The temporary home: `REAL_HOME` and `HOME` both name it, so no test reaches the host's state."""
    home = tmp_path / "temporary_home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    for name in (
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
        "D3NEXUS_AGY_DIRECT_LOCK_HELD",
        "D3NEXUS_DISPATCH_MIN_FREE_DISK_GB",
        "D3NEXUS_IDLE_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    return home


def _lifecycle_runner() -> ModuleType:
    """The runner module, imported in the test body so a missing one fails the test and not the collection."""
    for path in (DEV_IMPL_SCRIPTS_DIR, RUNNER_SCRIPTS_DIR):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    import lifecycle_runner as runner_module

    return runner_module


def _persona_config() -> ModuleType:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import persona_config

    return persona_config


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _git(repo: Path, *argv: str) -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    done = subprocess.run(
        ["git", *argv],
        cwd=repo,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def _task_text(allowed: Sequence[str], evidence: Sequence[str] = ()) -> str:
    """A small task file: an `Allowed files:` list and, when given, an `Evidence files:` list."""
    lines = ["---", 'id: "task_01_a"', 'status: "todo"', "---", "", "# Task 01: A"]
    lines += ["", "## Files", "", "Allowed files:"]
    lines += [f"- `{pattern}`" for pattern in allowed]
    if evidence:
        lines += ["", "Evidence files:"]
        lines += [f"- `{pattern}`" for pattern in evidence]
    return "\n".join(lines) + "\n"


def _scope_repo(
    repo: Path,
    *,
    allowed: Sequence[str] = ("src/a.py",),
    evidence: Sequence[str] = (),
) -> Path:
    """A git checkout with a persona config, a tracked epic folder `demo_epic` and one task file.

    The overview of the epic protects `bdd_scenarios.md`; `.gitignore` names the folder `ignored/`.
    """
    repo.mkdir(parents=True)
    _write_json(
        repo / ".agents" / "config" / "personas.json",
        {"schema_version": 1, "active_preset": "all-claude"},
    )
    _write_text(repo / ".gitignore", "ignored/\n")
    _write_text(repo / ".vscode" / "settings.json", "{}\n")
    _write_text(repo / ".devtool" / "state.md", "state\n")
    epic_dir = repo / ".devtool" / "epic" / "demo_epic"
    _write_text(
        epic_dir / "demo_epic.md",
        f"# Demo\n\nProtected paths: {PROTECTED_FILE}\n",
    )
    _write_text(epic_dir / "bdd_scenarios.md", "scenarios\n")
    _write_text(epic_dir / "task_01_a.md", _task_text(allowed, evidence))
    _write_text(repo / "src" / "a.py", "VALUE = 1\n")
    _write_text(repo / "tests" / "test_old.py", "def test_old(): pass\n")
    _write_text(repo / "docs" / "x.md", "x\n")
    _write_text(repo / "docs" / "y.md", "y\n")
    for argv in (
        ["init", "-q"],
        ["config", "user.email", "test@example.invalid"],
        ["config", "user.name", "Test Engineer"],
        ["config", "commit.gpgsign", "false"],
        ["add", "-A"],
        ["commit", "-q", "-m", "initial"],
    ):
        _git(repo, *argv)
    return repo


def _write_stub_cli(bin_dir: Path, name: str, body: str) -> None:
    """An executable script named `name`; it drains stdin first, as a real CLI reads its prompt."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    stub = bin_dir / name
    stub.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stdin.read()\n{STUB_PRELUDE}{body}",
        encoding="utf-8",
    )
    stub.chmod(0o755)


def _use_stub(
    monkeypatch: pytest.MonkeyPatch, bin_dir: Path, body: str, name: str = "claude"
) -> None:
    """Put a stub `claude` that runs `body` first on the `PATH`."""
    _write_stub_cli(bin_dir, name, body)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")


def _prompt(tmp_path: Path) -> Path:
    prompt = tmp_path / "prompt.txt"
    if not prompt.exists():
        prompt.write_text("do the task\n", encoding="utf-8")
    return prompt


def _dispatch(
    repo: Path, prompt: Path, log: Path, *extra: str, mode: str = "write"
) -> tuple[int, dict[str, Any]]:
    """Run `dev_config.py dispatch` in `repo`; return its exit code and the JSON it printed."""
    proc = subprocess.run(
        [
            sys.executable,
            str(DEV_CONFIG_SCRIPT),
            "--project-root",
            str(repo),
            "dispatch",
            "--persona",
            "programmer",
            "--mode",
            mode,
            "--prompt-file",
            str(prompt),
            "--cwd",
            str(repo),
            "--log",
            str(log),
            *extra,
        ],
        env=dict(os.environ),
        capture_output=True,
        text=True,
        check=False,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )
    try:
        result = json.loads(proc.stdout)
    except ValueError:
        pytest.fail(f"no JSON on stdout: {proc.stdout!r} / {proc.stderr!r}")
    assert isinstance(result, dict), proc.stdout
    return proc.returncode, result


def _ledger_statuses(repo: Path) -> list[tuple[str, int]]:
    """`(status, exit_code)` of each record of the dispatch ledger in `repo`."""
    records: list[tuple[str, int]] = []
    for ledger in sorted((repo / ".devtool" / "logs").glob("dispatch_*.jsonl")):
        for line in ledger.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            records.append((record["status"], record["exit_code"]))
    return records


def test_dtf_hp_06_changes_inside_the_allowed_files_pass_however_they_were_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTF-HP-06] Changes inside the task's Allowed files pass, however they were made."""
    repo = _scope_repo(
        tmp_path / "repo",
        allowed=("src/a.py", "tests/**"),
        evidence=("build-report.json",),
    )
    _use_stub(
        monkeypatch,
        tmp_path / "bin",
        r"""
write("src/a.py", "VALUE = 2\n", "a")
git("commit", "-q", "-am", "change a")
write("tests/test_a.py", "def test_a(): pass\n")
git("add", "tests/test_a.py")
write("build-report.json", "{}\n")
write(".devtool/state.md", "one more line\n", "a")
write(".vscode/settings.json", "\n", "a")
print("Done.")
""",
    )
    log = repo / "build" / "dispatch" / "task_01.log"

    code, result = _dispatch(
        repo,
        _prompt(tmp_path),
        log,
        "--epic",
        "demo-epic",
        "--task",
        "task_01",
    )

    assert code == 0, result
    assert result["status"] == "ok", result
    assert result["scope"] == "ok", result
    assert result["scope_note"] is None
    assert log.is_file()
    assert _git(repo, "log", "-1", "--format=%s") == "change a"


def test_dtf_ec_06_earlier_changes_do_not_count_and_deletions_and_protected_files_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTF-EC-06] Earlier changes do not count, and deletions and protected files do."""
    repo = _scope_repo(tmp_path / "repo", allowed=("src/a.py",))
    _write_text(repo / "docs" / "x.md", "an uncommitted change from before the run\n")
    prompt = _prompt(tmp_path)
    epic_args = ("--epic", "demo-epic", "--task", "task_01")
    bodies = {
        "allowed": r"""
write("src/a.py", "VALUE = 3\n", "a")
write("ignored/out.bin", "built\n")
print("Done.")
""",
        "deleted": r"""
os.remove("docs/y.md")
print("Done.")
""",
        "protected": r"""
write(".devtool/epic/demo_epic/bdd_scenarios.md", "an edit\n", "a")
print("Done.")
""",
    }
    results: dict[str, tuple[int, dict[str, Any]]] = {}
    for label, body in bodies.items():
        _use_stub(monkeypatch, tmp_path / f"bin_{label}", body)
        results[label] = _dispatch(repo, prompt, tmp_path / f"{label}.log", *epic_args)

    code, allowed = results["allowed"]
    assert code == 0, allowed
    assert allowed["status"] == "ok", allowed
    assert allowed["scope"] == "ok", allowed
    code, deleted = results["deleted"]
    assert code == 1, deleted
    assert deleted["status"] == "scope_violation", deleted
    assert "outside Allowed files: docs/y.md" in deleted["report"]
    code, protected = results["protected"]
    assert code == 1, protected
    assert protected["status"] == "scope_violation", protected
    assert f"outside Allowed files: {PROTECTED_FILE}" in protected["report"]
    for label, (_code, result) in results.items():
        assert "docs/x.md" not in json.dumps(result), label
    assert "docs/y.md" not in json.dumps(protected)
    assert not (repo / "docs" / "y.md").exists()  # nothing is brought back


def test_dtf_st_06_committed_change_outside_the_list_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTF-ST-06] A committed change outside the list is reported and nothing is undone."""
    commit_b = r"""
write("src/b.py", "B = 1\n")
git("add", "src/b.py")
git("commit", "-q", "-m", "add b")
head = subprocess.run(
    ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
).stdout.strip()
write(HEAD_FILE, head)
"""
    # The first stub also leaves a staged, an unstaged, an untracked and a deleted file.
    other_forms = r"""
write("docs/staged.md", "staged\n")
git("add", "docs/staged.md")
write("docs/y.md", "an unstaged edit\n", "a")
write("docs/untracked.md", "untracked\n")
os.remove("docs/x.md")
"""
    prompt = _prompt(tmp_path)
    cases = {"answered": (other_forms, 'print("Done.")\n'), "silent": ("", "")}
    outcomes: dict[str, tuple[int, dict[str, Any], str, Path]] = {}
    for label, (more, ending) in cases.items():
        repo = _scope_repo(tmp_path / f"repo_{label}", allowed=("src/a.py",))
        head_file = tmp_path / f"head_{label}.txt"
        _use_stub(
            monkeypatch,
            tmp_path / f"bin_{label}",
            f"HEAD_FILE = {str(head_file)!r}\n{commit_b}{more}{ending}",
        )
        code, result = _dispatch(
            repo,
            prompt,
            tmp_path / f"{label}.log",
            "--epic",
            "demo-epic",
            "--task",
            "task_01",
        )
        outcomes[label] = (code, result, head_file.read_text(encoding="utf-8"), repo)

    code, first, head, repo = outcomes["answered"]
    assert code == 1, first
    assert first["status"] == "scope_violation", first
    assert first["scope"] == "violation", first
    assert first["reason"] == "outside_allowed_files"
    outside = [
        "docs/staged.md",
        "docs/untracked.md",
        "docs/x.md",
        "docs/y.md",
        "src/b.py",
    ]
    assert first["report"] == [
        "scope_violation: 5 paths outside Allowed files",
        *(f"outside Allowed files: {name}" for name in outside),
    ]
    assert _git(repo, "rev-parse", "HEAD") == head
    assert (repo / "src" / "b.py").is_file()
    assert (repo / "docs" / "untracked.md").is_file()
    assert not (repo / "docs" / "x.md").exists()  # nothing is brought back
    assert _ledger_statuses(repo) == [("scope_violation", 1)]

    code, second, head, repo = outcomes["silent"]
    assert code == 1, second
    assert second["status"] == "no_output", second
    assert second["scope"] == "violation", second
    assert second["report"][0].startswith("no_output: ")
    assert "outside Allowed files: src/b.py" in second["report"]
    assert _git(repo, "rev-parse", "HEAD") == head
    assert (repo / "src" / "b.py").is_file()
    assert _ledger_statuses(repo) == [("no_output", 1)]


def test_dtf_ar_06_every_launch_path_checks_the_list_and_a_caller_can_pass_it(
    tmp_path: Path, real_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTF-AR-06] Every launch path checks the list, and a caller can pass it."""
    writes_b = r"""
write("src/b.py", "B = 1\n")
print("Done.")
"""
    _use_stub(monkeypatch, tmp_path / "bin", writes_b)
    prompt = _prompt(tmp_path)

    # The runner's own launch: it returns the report as its stderr.
    runner_repo = _scope_repo(tmp_path / "repo_runner", allowed=("src/a.py",))
    dispatcher = _lifecycle_runner().ModelDispatcher(
        runner_repo, timeout_seconds=60, real_home=real_home
    )
    dispatcher.set_dispatch_context(
        binding=_persona_config().resolve_persona(
            "programmer", runner_repo, real_home=real_home
        ),
        mode="write",
        owner={
            "repo": "repo_runner",
            "epic": "demo-epic",
            "task": "task_01",
            "slot": 1,
            "role": "runner",
        },
    )
    rc, _stdout, err = dispatcher.dispatch("claude", [], "brief")
    assert rc == 1, err
    assert err.startswith("scope_violation: "), err
    assert "src/b.py" in err

    # A caller without a task passes the list; a glob and a name both work.
    open_repo = _scope_repo(tmp_path / "repo_open", allowed=("src/a.py",))
    code, passed = _dispatch(
        open_repo,
        prompt,
        tmp_path / "open.log",
        "--allowed",
        "src/*.py",
        "--allowed",
        "docs/x.md",
    )
    assert code == 0, passed
    assert passed["status"] == "ok", passed
    assert passed["scope"] == "ok", passed

    # `--allowed` replaces the list of the task file: `src/b.py` is no longer inside.
    replaced_repo = _scope_repo(tmp_path / "repo_replaced", allowed=("src/b.py",))
    code, replaced = _dispatch(
        replaced_repo,
        prompt,
        tmp_path / "replaced.log",
        "--epic",
        "demo-epic",
        "--task",
        "task_01",
        "--allowed",
        "docs/x.md",
    )
    assert code == 1, replaced
    assert replaced["status"] == "scope_violation", replaced

    # A wave passes the list to every child.
    wave_repo = _scope_repo(tmp_path / "repo_wave", allowed=("src/b.py",))
    jobs = tmp_path / "jobs.json"
    _write_json(
        jobs,
        [
            {
                "slot": 1,
                "task": "task_01",
                "prompt_file": str(prompt),
                "cwd": str(wave_repo),
                "log": str(tmp_path / "wave.log"),
            }
        ],
    )
    wave = subprocess.run(
        [
            sys.executable,
            str(DEV_CONFIG_SCRIPT),
            "--project-root",
            str(wave_repo),
            "dispatch-wave",
            "--persona",
            "programmer",
            "--jobs-file",
            str(jobs),
            "--epic",
            "demo-epic",
            "--allowed",
            "src/a.py",
        ],
        env=dict(os.environ),
        capture_output=True,
        text=True,
        check=False,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )
    report = json.loads(wave.stdout)
    assert wave.returncode == 1, (wave.stdout, wave.stderr)
    assert report["results"][0]["result"]["status"] == "scope_violation", report

    # A read-only run is not checked at all.
    read_repo = _scope_repo(tmp_path / "repo_read", allowed=("src/a.py",))
    code, read_only = _dispatch(
        read_repo,
        prompt,
        tmp_path / "read.log",
        "--epic",
        "demo-epic",
        "--task",
        "task_01",
        mode="read-only",
    )
    assert code == 0, read_only
    assert read_only["scope"] is None
    assert read_only["scope_note"] is None


def test_dtf_fr_06_a_check_that_did_not_run_is_never_claimed(
    tmp_path: Path,
    real_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[DTF-FR-06] A check that did not run is never claimed."""
    _use_stub(monkeypatch, tmp_path / "bin", 'print("Done.")\n')
    prompt = _prompt(tmp_path)
    repo = _scope_repo(tmp_path / "repo", allowed=("src/a.py",))
    # A mirror of another language never counts as the task file.
    _write_text(
        repo / ".devtool" / "epic" / "demo_epic" / "task_09_other.vi.md",
        _task_text(("src/a.py",)),
    )
    plain = tmp_path / "plain"
    _write_json(
        plain / ".agents" / "config" / "personas.json",
        {"schema_version": 1, "active_preset": "all-claude"},
    )
    _write_text(plain / "src" / "a.py", "VALUE = 1\n")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))

    runs = [
        (repo, (), "no task file and no --allowed"),
        (
            repo,
            ("--epic", "demo-epic", "--task", "task_09"),
            "no task file for task_09",
        ),
        (plain, ("--allowed", "src/a.py"), None),
    ]
    for index, (folder, extra, note) in enumerate(runs):
        code, result = _dispatch(folder, prompt, tmp_path / f"run_{index}.log", *extra)
        assert code == 0, (index, result)
        assert result["status"] == "ok", (index, result)
        assert result["scope"] == "not_checked", (index, result)
        if note is None:
            assert result["scope_note"].startswith("git "), result
            assert "\n" not in result["scope_note"]
        else:
            assert result["scope_note"] == note, (index, result)

    # The runner says so on its own stderr, and the run goes on.
    dispatcher = _lifecycle_runner().ModelDispatcher(
        repo, timeout_seconds=60, real_home=real_home
    )
    dispatcher.set_dispatch_context(
        binding=_persona_config().resolve_persona(
            "programmer", repo, real_home=real_home
        ),
        mode="write",
        owner={
            "repo": "repo",
            "epic": "demo-epic",
            "task": "task_77",
            "slot": 1,
            "role": "runner",
        },
    )
    capsys.readouterr()
    rc, _stdout, err = dispatcher.dispatch("claude", [], "brief")
    assert rc == 0, err
    assert (
        "[lifecycle-runner] scope not checked: no task file for task_77\n"
        in capsys.readouterr().err
    )
