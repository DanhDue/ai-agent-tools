"""Task 08 of reviewer_isolation: the dispatchers start exactly the read-only runs of Kiro in the sandbox.

Covers BDD Scenarios:
- RVI-HP-10: a printed read-only command for Kiro starts the sandbox
- RVI-AR-09: the dispatchers put exactly the read-only runs of Kiro into the sandbox
- RVI-FR-09: a model that Kiro does not know is a provider problem
- RVI-FR-10: a read-only run of Kiro does not start without the sandbox
- RVI-FR-11: a read-only run of Kiro cannot write to the project
- RVI-FR-15: a missing Kiro program is reported by its name

Every program is a stub in the folder `bin` below `tmp_path`, and `HOME`, `REAL_HOME`, the lock folder and the
worker folder lie below `tmp_path` too. No test starts a real agent CLI.
"""

from __future__ import annotations

import contextlib
import errno
import importlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import rvi_support

SCRIPTS = rvi_support.KIT / "scripts"
RUNNER_SCRIPTS = rvi_support.KIT / "skills" / "dev-lifecycle" / "resources" / "scripts"
REVIEW_SCRIPTS = (
    rvi_support.KIT / "skills" / "dev-implementation" / "resources" / "scripts"
)
SANDBOX_SCRIPT = SCRIPTS / "reviewer_sandbox.py"
TESTS = Path(__file__).resolve().parent
ROLE = "ai_architect_reviewer"
MODES = ("read-only", "write")
PROGRAMS = {"kiro": "kiro-cli", "claude": "claude", "codex": "codex"}
ALIASES = {
    "kiro": ("kiro-sol", "gpt-5.6-sol"),
    "claude": ("claude-opus", "opus"),
    "codex": ("codex-gpt", "gpt-6.1-sol"),
}
NOT_FOUND = "CLI binary 'kiro-cli' not found on PATH"
SECRET = "rvi-secret-value-1234"
WRITES = """echo ran
( echo x > wrote.txt ) 2>/dev/null
echo "write $?\""""
READS = """( echo changed > written.txt ) 2>/dev/null
echo "write $?"
echo "app: $(/bin/cat src/app.py 2>/dev/null)"
echo "env: $(/bin/cat .env 2>/dev/null)\""""
# The child of `RVI-FR-10` runs inside a sandbox that allows everything, so the sandbox of the kit cannot start there.
NESTED = (
    "import json, sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import test_rvi_dispatch_integration as probe\n"
    "print(json.dumps(probe.read_only_kiro(sys.argv[2])))\n"
)


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Home, lock folder, worker folder, temporary folder and `PATH` of every test lie under its `tmp_path`.

    `PATH` holds the stub folder and the system folders only, so no real agent CLI can be found.
    """
    env = rvi_support.environment(tmp_path)
    monkeypatch.setenv("HOME", env["HOME"])
    monkeypatch.setenv("REAL_HOME", env["REAL_HOME"])
    monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("D3NEXUS_WORKER_DIR", str(tmp_path / "workers"))
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin")
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


def _kit() -> types.SimpleNamespace:
    """Import the modules under test inside the test, so that a missing one fails the test and not the collection."""
    for folder in (SCRIPTS, RUNNER_SCRIPTS, REVIEW_SCRIPTS):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    return types.SimpleNamespace(
        persona=importlib.import_module("persona_config"),
        dispatch=importlib.import_module("agy_dispatch"),
        runner=importlib.import_module("lifecycle_runner"),
        box=importlib.import_module("reviewer_sandbox"),
    )


def _stubs(tmp_path: Path, body: str) -> None:
    """The same stub CLI under the names `kiro-cli`, `claude` and `codex` in the folder `bin` of `tmp_path`."""
    for program in PROGRAMS.values():
        rvi_support.stub_cli(tmp_path / "bin", program, body)


def _binding(kit: Any, cli: str) -> Any:
    """The binding of the reviewer persona to the CLI `cli`."""
    alias, model = ALIASES[cli]
    return kit.persona.PersonaBinding(
        persona=ROLE,
        alias=alias,
        cli=cli,
        model_id=model,
        effort="high",
        quota_pool="provider",
        fallback_alias=None,
        sources={},
    )


def _direct(kit: Any, binding: Any, mode: str, folder: Path, log: Path) -> Any:
    """The result of the direct dispatcher for `binding` in `mode`, started in `folder`, logging to `log`."""
    log.parent.mkdir(parents=True, exist_ok=True)
    return kit.dispatch._dispatch_direct_non_pool(
        binding,
        mode,
        prompt_text="hi",
        cwd_path=folder,
        log_path=log,
        extra_env=None,
        extra_agy_args=[],
        profile_label=None,
        launcher=None,
        timeout_seconds=60,
    )


def _runner(kit: Any, binding: Any, mode: str, folder: Path) -> tuple[int, str, str]:
    """`(exit code, output, error text)` of the direct dispatch of the lifecycle runner for `binding` in `mode`."""
    dispatcher = kit.runner.ModelDispatcher(
        folder, timeout_seconds=60, real_home=Path(os.environ["REAL_HOME"])
    )
    dispatcher._ctx_local.context = {"mode": mode, "persona": ROLE}
    program, *args = kit.persona.build_dispatch_argv(binding, mode)
    return dispatcher._dispatch_direct(program, args, "hi")


def _files(folder: Path) -> dict[str, bytes]:
    """Every file below `folder` except `.git`, by relative path, with its bytes."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file() and ".git" not in path.relative_to(folder).parts
    }


def _bind(home: Path, alias: str) -> None:
    """Write the personal configuration of `home` that binds the reviewer persona to `alias`."""
    folder = home / ".d3nexus"
    folder.mkdir(parents=True, exist_ok=True)
    overrides = {ROLE: {"model": alias, "effort": "high"}}
    (folder / "personas.json").write_text(
        json.dumps({"schema_version": 1, "overrides": overrides}), encoding="utf-8"
    )


def _printed(repo: Path, script: str, *args: str) -> str:
    """The output of `python3 scripts/<script> <args>` run in `repo`; a failing script fails the test."""
    done = subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        cwd=repo,
        env=rvi_support.environment(repo.parent),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def test_rvi_hp_10_a_printed_read_only_command_for_kiro_starts_the_sandbox(
    tmp_path: Path,
) -> None:
    """[RVI-HP-10] [Tier C - Integration] a printed read-only command for Kiro starts the sandbox"""
    repo = rvi_support.repository(tmp_path)
    rvi_support.stub_cli(tmp_path / "bin", "kiro-cli", "exit 0")
    sandboxed = shlex.join(["python3", str(SANDBOX_SCRIPT), "--", "kiro-cli", "chat"])
    printed = {}

    for alias in ("kiro-sol", "claude-opus"):
        _bind(Path(os.environ["HOME"]), alias)
        brief = _printed(
            repo,
            "resume_context.py",
            "--emit-prompt",
            "brief",
            "--brief-role",
            "task-reviewer",
            "--epic",
            "demo",
        )
        printed[alias] = {
            "read-only": _printed(
                repo,
                "dev_config.py",
                "resolve",
                ROLE,
                "--format",
                "argv",
                "--mode",
                "read-only",
            ),
            "write": _printed(
                repo,
                "dev_config.py",
                "resolve",
                ROLE,
                "--format",
                "argv",
                "--mode",
                "write",
            ),
            "brief": next(
                line
                for line in brief.splitlines()
                if line.startswith("Dispatch argv: ")
            ),
            "json": _printed(
                repo,
                "dev_config.py",
                "resolve",
                ROLE,
                "--format",
                "json",
                "--mode",
                "read-only",
            ),
        }

    kiro, claude = printed["kiro-sol"], printed["claude-opus"]
    assert kiro["read-only"].startswith(sandboxed)
    assert kiro["brief"].startswith(f"Dispatch argv: {sandboxed}")
    assert kiro["write"].startswith("kiro-cli chat")
    assert json.loads(kiro["json"])["argv"][0] == "kiro-cli"
    assert claude["read-only"].startswith("claude -p")
    others = [kiro["write"], kiro["json"], *claude.values()]
    assert not any("reviewer_sandbox" in command for command in others)


@rvi_support.needs_sandbox
def test_rvi_ar_09_the_dispatchers_put_exactly_the_read_only_runs_of_kiro_into_the_sandbox(
    tmp_path: Path,
) -> None:
    """[RVI-AR-09] [Tier C - Integration] the dispatchers put exactly the read-only runs of Kiro into the sandbox"""
    kit = _kit()
    _stubs(tmp_path, WRITES)
    seen = {}

    for cli in PROGRAMS:
        binding = _binding(kit, cli)
        for mode in MODES:
            direct = tmp_path / "work" / f"direct-{cli}-{mode}"
            runner = tmp_path / "work" / f"runner-{cli}-{mode}"
            direct.mkdir(parents=True)
            runner.mkdir(parents=True)
            log = tmp_path / "logs" / f"{cli}-{mode}.log"
            _direct(kit, binding, mode, direct, log)
            _, output, _ = _runner(kit, binding, mode, runner)
            seen[("direct", cli, mode)] = (
                "ran" in log.read_text(encoding="utf-8"),
                (direct / "wrote.txt").exists(),
            )
            seen[("runner", cli, mode)] = (
                "ran" in output,
                (runner / "wrote.txt").exists(),
            )

    expected = {
        (name, cli, mode): (True, not (cli == "kiro" and mode == "read-only"))
        for name in ("direct", "runner")
        for cli in PROGRAMS
        for mode in MODES
    }
    assert seen == expected


def test_rvi_fr_09_a_model_that_kiro_does_not_know_is_a_provider_problem() -> None:
    """[RVI-FR-09] [Tier C - Integration] a model that Kiro does not know is a provider problem"""
    persona = _kit().persona
    verdicts = {
        "InvalidModelError: no such model": "model_unavailable",
        "Error: model gpt-5.6-sol is not available on your plan": "model_unavailable",
        "sandbox unavailable: sandbox-exec is missing": "model_unavailable",
        "AssertionError: item is not available": "task_failure",
        # The sandbox text counts at the start of the error text only, so a worker that writes about it fails its task.
        "the worker noted: sandbox unavailable in this report": "task_failure",
    }

    judged = {text: persona.classify_dispatch_failure(1, "", text) for text in verdicts}

    assert judged == verdicts


def _options(*command: str | Path) -> set[str]:
    """The names of the options in the help text of `command`."""
    done = subprocess.run(
        [sys.executable, *map(str, command), "--help"],
        env=rvi_support.environment(Path(os.environ["HOME"]).parent),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return set(re.findall(r"(?<![\w-])--?[A-Za-z][\w-]*", done.stdout))


@contextlib.contextmanager
def _sandbox_exec_replaced(box: Any, program: Path) -> Iterator[None]:
    """Make `program` stand in for `sandbox-exec`; the kept good trial start is set aside around it."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(box, "_trial_passed", False)
        patch.setattr(box, "SANDBOX_EXEC", str(program))
        yield


def read_only_kiro(tmp_path: str | Path) -> dict[str, Any]:
    """Dispatch the stub `kiro-cli` read-only through both dispatchers and return what each says, as plain data.

    The child process of `RVI-FR-10` calls this too, so the answer holds only text, numbers and lists.
    """
    root = Path(tmp_path)
    kit = _kit()
    binding = _binding(kit, "kiro")
    folder = root / "work" / "refused"
    folder.mkdir(parents=True, exist_ok=True)
    result = _direct(kit, binding, "read-only", folder, root / "logs" / "refused.log")
    code, output, error = _runner(kit, binding, "read-only", folder)
    return {
        "direct": {"status": result.status, "report": list(result.report)},
        "runner": {
            "status": kit.persona.classify_dispatch_failure(code, output, error),
            "error": error,
        },
    }


def _in_a_sandbox(tmp_path: Path) -> dict[str, Any]:
    """`read_only_kiro` run by a child process that a sandbox which allows everything already holds."""
    env = rvi_support.environment(
        tmp_path,
        PATH=os.environ["PATH"],
        D3NEXUS_LOCK_DIR=str(tmp_path / "locks"),
        D3NEXUS_WORKER_DIR=str(tmp_path / "workers"),
    )
    command = [
        "/usr/bin/sandbox-exec",
        "-p",
        "(version 1)(allow default)",
        sys.executable,
        "-c",
        NESTED,
        str(TESTS),
        str(tmp_path),
    ]
    done = subprocess.run(
        command, env=env, capture_output=True, text=True, timeout=180, check=False
    )
    assert done.returncode == 0, done.stderr
    answer: dict[str, Any] = json.loads(done.stdout.strip().splitlines()[-1])
    return answer


@rvi_support.needs_sandbox
def test_rvi_fr_10_a_read_only_run_of_kiro_does_not_start_without_the_sandbox(
    tmp_path: Path,
) -> None:
    """[RVI-FR-10] [Tier C - Integration] a read-only run of Kiro does not start without the sandbox"""
    kit = _kit()
    started = tmp_path / "home" / "Library" / "Caches" / "kiro-cli" / "started"
    started.parent.mkdir(parents=True)
    _stubs(tmp_path, f"echo started > '{started}'")

    with _sandbox_exec_replaced(kit.box, tmp_path / "no-such-sandbox-exec"):
        answers = {"sandbox-exec is missing": read_only_kiro(tmp_path)}
    answers["the caller is in a sandbox"] = _in_a_sandbox(tmp_path)

    for case, answer in answers.items():
        assert answer["direct"]["status"] == "model_unavailable", case
        assert "sandbox unavailable" in "\n".join(answer["direct"]["report"]), case
        assert answer["runner"]["status"] == "model_unavailable", case
        assert "sandbox unavailable" in answer["runner"]["error"], case
    assert not started.exists()
    options = _options(SCRIPTS / "dev_config.py", "dispatch") | _options(SANDBOX_SCRIPT)
    assert {"--persona", "--copy"} <= options
    assert not [name for name in options if re.search("sandbox|unsafe", name)]


@rvi_support.needs_sandbox
def test_a_private_folder_that_cannot_be_made_is_a_provider_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A full disk at the start of a read-only run of Kiro ends that run in both dispatchers; it does not raise."""
    kit = _kit()
    started = tmp_path / "started"
    _stubs(tmp_path, f"echo started > '{started}'")
    binding = _binding(kit, "kiro")
    folder = tmp_path / "work"
    folder.mkdir()

    def full_disk(*_args: object, **_kwargs: object) -> str:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(tempfile, "mkdtemp", full_disk)

    result = _direct(kit, binding, "read-only", folder, tmp_path / "logs" / "full.log")
    code, output, error = _runner(kit, binding, "read-only", folder)

    assert result.status == "model_unavailable"
    assert "sandbox unavailable: OSError" in "\n".join(result.report)
    assert kit.persona.classify_dispatch_failure(code, output, error) == (
        "model_unavailable"
    )
    assert "sandbox unavailable: OSError" in error
    assert not started.exists()


@rvi_support.needs_sandbox
def test_rvi_fr_11_a_read_only_run_of_kiro_cannot_write_to_the_project(
    tmp_path: Path,
) -> None:
    """[RVI-FR-11] [Tier C - Integration] a read-only run of Kiro cannot write to the project"""
    kit = _kit()
    _stubs(tmp_path, READS)
    binding = _binding(kit, "kiro")
    repo = rvi_support.repository(tmp_path)
    (repo / ".env").write_text(f"API_TOKEN={SECRET}\n", encoding="utf-8")
    control = tmp_path / "control"
    shutil.copytree(repo, control)
    before = _files(repo)
    log = tmp_path / "logs" / "read-only.log"

    _direct(kit, binding, "read-only", repo, log)
    _direct(kit, binding, "write", control, tmp_path / "logs" / "write.log")

    output = log.read_text(encoding="utf-8")
    assert _files(repo) == before
    assert "app: VALUE = 1" in output
    assert SECRET not in output
    # Without the sandbox the same stub writes and reads the secret, so the probes work.
    unguarded = (tmp_path / "logs" / "write.log").read_text(encoding="utf-8")
    assert (control / "written.txt").exists()
    assert SECRET in unguarded


@rvi_support.needs_sandbox
def test_rvi_fr_15_a_missing_kiro_program_is_reported_by_its_name(
    tmp_path: Path,
) -> None:
    """[RVI-FR-15] [Tier C - Integration] a missing Kiro program is reported by its name"""
    kit = _kit()
    binding = _binding(kit, "kiro")
    folder = tmp_path / "work"
    folder.mkdir()

    result = _direct(kit, binding, "read-only", folder, tmp_path / "logs" / "gone.log")
    code, output, error = _runner(kit, binding, "read-only", folder)

    assert kit.box.unavailable_reason() is None
    assert result.status == "model_unavailable"
    assert result.report == [NOT_FOUND]
    assert kit.persona.classify_dispatch_failure(code, output, error) == (
        "model_unavailable"
    )
    assert error == NOT_FOUND
