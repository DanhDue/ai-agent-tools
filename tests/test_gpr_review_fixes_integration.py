"""Fixes of the review of gate_parity_round2: base-gate input and signals, the receipt rebind, the done gate and the landing.

Every repository lives in `tmp_path` and the kit scripts run as subprocesses in it. Modules of the kit
are imported inside the tests that need them, so a missing function fails one test and not the collection.
"""

from __future__ import annotations

import importlib
import json
import os
import signal
import subprocess
from pathlib import Path
from typing import Any

import pytest

import gpr_support
import vint_support

BASE = "main"
NAN_TEXT = "NaN"
UNREADABLE_LINE = "BASE_GATE: UNKNOWN (the stored result is unreadable)"


@pytest.fixture(autouse=True)
def isolated_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """HOME, REAL_HOME and the lock and worker folders are folders of `tmp_path`; no git pointer of the caller leaks in."""
    for name, folder in (
        ("HOME", "_home"),
        ("REAL_HOME", "_home"),
        ("D3NEXUS_LOCK_DIR", "_locks"),
        ("D3NEXUS_WORKER_DIR", "_workers"),
    ):
        path = tmp_path / folder
        path.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(path))
    for name in gpr_support.AMBIENT:
        monkeypatch.delenv(name, raising=False)


def _output(proc: subprocess.CompletedProcess[str]) -> str:
    return f"exit {proc.returncode}\n{proc.stdout}{proc.stderr}"


def _base_repo(tmp_path: Path) -> Path:
    return vint_support.make_repo(
        tmp_path, gpr_support.quality_files({"test": gpr_support.check("pass")})
    )


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


# --- base_gate: input and signals -----------------------------------------------------------------


@pytest.mark.parametrize("value", [NAN_TEXT, "Infinity", "-Infinity"])
def test_a_stored_result_without_a_finite_finish_time_is_unreadable(
    tmp_path: Path, value: str
) -> None:
    repo = _base_repo(tmp_path)
    path = gpr_support.put_state(repo)
    text = path.read_text(encoding="utf-8")
    stamp = json.loads(text)["finished_at"]
    assert f'"finished_at": {stamp}' in text
    path.write_text(
        text.replace(f'"finished_at": {stamp}', f'"finished_at": {value}'),
        encoding="utf-8",
    )

    proc = gpr_support.run(
        tmp_path, repo, gpr_support.BASE_GATE, "show", "--base", BASE
    )

    assert proc.returncode == 0, _output(proc)
    assert proc.stdout.splitlines()[0] == UNREADABLE_LINE


@pytest.mark.parametrize("value", [NAN_TEXT, "Infinity", "-Infinity"])
def test_a_receipt_without_a_finite_time_is_no_complete_receipt(
    tmp_path: Path, value: str
) -> None:
    repo = _base_repo(tmp_path)
    receipt = tmp_path / "receipt.json"
    receipt.write_text(
        '{"status": "PASS", "profile": "epic", "gate4_complete": true, '
        f'"timestamp": {value}, "repository_sha": '
        f'"{vint_support.git(repo, "rev-parse", BASE)}"}}',
        encoding="utf-8",
    )

    proc = gpr_support.run(
        tmp_path,
        repo,
        gpr_support.BASE_GATE,
        "store",
        "--base",
        BASE,
        "--receipt",
        str(receipt),
    )

    assert proc.returncode == 0, _output(proc)
    assert proc.stdout == "base-gate: no complete receipt\n"
    assert gpr_support.stored(repo) == []


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGHUP])
def test_a_stopped_base_run_restores_the_receipt_and_ends_the_quality_runner(
    tmp_path: Path, number: signal.Signals
) -> None:
    pid_file = tmp_path / "check.pid"
    waiting = gpr_support.check(
        "import os, pathlib, time\n"
        f"target = pathlib.Path({str(pid_file)!r})\n"
        "pathlib.Path(str(target) + '.tmp').write_text(str(os.getpid()))\n"
        "os.replace(str(target) + '.tmp', target)\n"
        "time.sleep(60)\n"
    )
    repo = vint_support.make_repo(
        tmp_path, gpr_support.quality_files({"test": waiting})
    )
    receipt = repo / gpr_support.RECEIPT
    receipt.parent.mkdir(parents=True)
    known = b'{"status": "PASS", "marker": "known bytes"}'
    receipt.write_bytes(known)
    gate = gpr_support.start(
        tmp_path, repo, gpr_support.BASE_GATE, "run", "--base", BASE
    )
    check_pid = 0
    try:
        gpr_support.until(pid_file.exists)
        check_pid = int(pid_file.read_text(encoding="utf-8"))
        gate.send_signal(number)
        gate.wait(timeout=60)
        gone_at_exit = not _alive(check_pid)
    finally:
        if check_pid and _alive(check_pid):
            os.kill(check_pid, signal.SIGKILL)
        if gate.poll() is None:
            gate.kill()
            gate.wait()
        for pipe in (gate.stdout, gate.stderr):
            if pipe is not None:
                pipe.close()

    assert gate.returncode == 128 + number
    assert receipt.read_bytes() == known
    assert gone_at_exit
    assert gpr_support.stored(repo) == []


def test_an_error_that_is_no_runtime_or_os_error_exits_with_two(
    tmp_path: Path,
) -> None:
    repo = _base_repo(tmp_path)
    design = repo / ".devtool" / "epic" / "demo" / "demo.md"
    design.parent.mkdir(parents=True)
    design.write_bytes(b"# Demo\n\xff\xfe not utf-8\n")

    proc = gpr_support.run(
        tmp_path,
        repo,
        gpr_support.BASE_GATE,
        "show",
        "--base",
        BASE,
        "--epic-dir",
        "demo",
    )

    assert proc.returncode == 2, _output(proc)
    assert proc.stderr.startswith("base-gate: "), proc.stderr
    assert "Traceback" not in proc.stderr
    assert proc.stdout == ""


# --- the receipt rebind: the review check and the audit --------------------------------------------

AUDIT_OK = "print('Result: PASS')\n"


def _fake_kit(tmp_path: Path, check_body: str, audit_body: str) -> Path:
    """A kit folder whose review check and audit are the given scripts; the file the kit module must pretend to be."""
    scripts = (
        tmp_path / "kit" / "skills" / "dev-implementation" / "resources" / "scripts"
    )
    scripts.mkdir(parents=True)
    (scripts / "run_external_review.py").write_text(check_body, encoding="utf-8")
    (scripts / "audit_epic.py").write_text(audit_body, encoding="utf-8")
    return (
        tmp_path
        / "kit"
        / "skills"
        / "quality_check"
        / "resources"
        / "scripts"
        / "verify_polyglot_registry.py"
    )


def _registry(monkeypatch: pytest.MonkeyPatch, fake_file: Path | None = None) -> Any:
    registry = vint_support.load_script_module("verify_polyglot_registry")
    if fake_file is not None:
        monkeypatch.setattr(registry, "__file__", str(fake_file))
    return registry


@pytest.mark.parametrize(
    ("own_line", "expected"),
    [
        ("HUMAN_READ_REQUIRED: no reasons=none", ""),
        ("HUMAN_READ_REQUIRED: yes reasons=review-missing", "review_missing"),
    ],
)
def test_the_review_check_reads_the_last_human_read_line_of_the_audit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, own_line: str, expected: str
) -> None:
    earlier = (
        "HUMAN_READ_REQUIRED: yes reasons=review-missing"
        if not expected
        else "HUMAN_READ_REQUIRED: no reasons=none"
    )
    audit = (
        "print('### Task review observations')\n"
        f"print('a note of a task\\n{earlier}')\n"
        "print('Result: PASS')\n"
        f"print({own_line!r})\n"
    )
    fake = _fake_kit(tmp_path, "raise SystemExit(0)\n", audit)
    registry = _registry(monkeypatch, fake)

    assert registry._review_failure(tmp_path, "demo", BASE) == expected


@pytest.mark.parametrize("slow", ["check", "audit"])
def test_the_review_check_and_the_audit_have_a_time_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, slow: str
) -> None:
    waiting = "import time\ntime.sleep(60)\n"
    fake = _fake_kit(
        tmp_path,
        waiting if slow == "check" else "raise SystemExit(0)\n",
        waiting if slow == "audit" else AUDIT_OK,
    )
    registry = _registry(monkeypatch, fake)
    assert registry.REVIEW_CHILD_TIMEOUT_SEC == 600
    monkeypatch.setattr(registry, "REVIEW_CHILD_TIMEOUT_SEC", 1)
    name = "review_check_failed" if slow == "check" else "audit_epic_failed"

    assert (
        registry._review_failure(tmp_path, "demo", BASE)
        == f"{name}: no answer after 1 s"
    )


def _finalizable(tmp_path: Path) -> Path:
    """The worktree of the audited epic with the mark before the review and a decided review of its code."""
    worktree = gpr_support.audited_epic(tmp_path).worktree
    ran = gpr_support.epic_run(tmp_path, worktree)
    assert ran.returncode == 0, _output(ran)
    vint_support.write_proof_receipt(worktree, epic_dir="demo")
    marked = gpr_support.run(
        tmp_path,
        worktree,
        gpr_support.VERIFY,
        "--mark-pre-review-complete",
        "--base-ref",
        BASE,
    )
    assert marked.returncode == 0, _output(marked)
    gpr_support.record_review(tmp_path, worktree)
    return worktree


@pytest.mark.parametrize("replace", [True, False])
def test_a_receipt_that_changed_during_the_review_check_is_not_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replace: bool
) -> None:
    worktree = _finalizable(tmp_path)
    receipt = worktree / gpr_support.RECEIPT
    newer = b'{"status": "PASS", "marker": "written by a newer run"}'
    registry = _registry(monkeypatch)

    def newer_run(*_args: object) -> str:
        if replace:
            receipt.write_bytes(newer)
        else:
            receipt.unlink()
        return ""

    monkeypatch.setattr(registry, "_review_failure", newer_run)

    result = registry.finalize_pre_review_receipt(
        worktree, epic_dir="demo", base_ref=BASE
    )

    assert result == {
        "status": "REBIND_INELIGIBLE",
        "rebound": False,
        "reason": "receipt_changed",
    }
    assert (receipt.read_bytes() if receipt.exists() else None) == (
        newer if replace else None
    )


# --- task_contract: inline tests and the delete rule -------------------------------------------------

INLINE_BASE = (
    "pub fn total(items: &[u32]) -> u32 {\n"
    "    items.iter().sum()\n"
    "}\n"
    "#[cfg(test)]\n"
    "mod tests {\n"
    "    use super::*;\n"
    "    #[test]\n"
    "    fn total_sums() {\n"
    "        assert_eq!(total(&[1, 2]), 3);\n"
    "    }\n"
    "}\n"
)


def _numbered(*numbers: int) -> dict[int, str]:
    """The lines of `INLINE_BASE` counted from one, each with a trailing comment for the numbers given."""
    lines = INLINE_BASE.splitlines()
    return {n: lines[n - 1] + " // edited" for n in numbers}


@pytest.mark.parametrize(
    ("edited", "base_lines"),
    [
        # the last production line and the first test line form one hunk, which starts at the test module
        ((3, 4), "4"),
        # a hunk that ends on the last production line is no change of a test
        ((3, 9), "9"),
        # a hunk that is the first test line alone counts
        ((4,), "4"),
    ],
)
def test_a_change_in_a_rust_file_counts_from_the_first_line_of_its_test_module(
    tmp_path: Path, edited: tuple[int, ...], base_lines: str
) -> None:
    repo = vint_support.make_repo(tmp_path, {"src/cart.rs": INLINE_BASE})
    base = vint_support.git(repo, "rev-parse", "HEAD")
    changes = _numbered(*edited)
    text = "".join(
        changes.get(number, line) + "\n"
        for number, line in enumerate(INLINE_BASE.splitlines(), start=1)
    )
    head = vint_support.commit(repo, "Edit the file", {"src/cart.rs": text})
    contract = vint_support.load_script_module("task_contract")

    found = contract.existing_test_modifications(repo, base, head)

    assert [(c.path, c.kind, c.base_lines) for c in found] == [
        ("src/cart.rs", "changed-lines", base_lines)
    ]


def test_a_link_that_points_nowhere_is_a_path_that_still_exists(
    tmp_path: Path,
) -> None:
    tpdr = importlib.import_module("test_tpdr_done_gate_and_scope_integration")
    repo, mirror, features = tpdr._build_code_task_repo(tmp_path, "delete")
    app_bullet, delete_bullet = "- `src/app.py`\n", "- `src/old.py` (delete)\n"
    edits = {
        path.relative_to(repo).as_posix(): path.read_text(encoding="utf-8").replace(
            app_bullet, app_bullet + delete_bullet
        )
        for path in (mirror, features)
    }
    tpdr._commit_only(
        repo, "[DEMO] Plan the deletion", {**edits, "src/old.py": "OLD = 1\n"}
    )

    def run(kind: str) -> subprocess.CompletedProcess[str]:
        return tpdr._run_script(
            tmp_path, "run_task_checks", kind, str(mirror), cwd=repo
        )

    red = run("red")
    vint_support.write_files(
        repo, {"src/app.py": "def compute() -> int:\n    return 2\n"}
    )
    first_verify = run("verify")
    (repo / "src" / "old.py").unlink()
    (repo / "src" / "old.py").symlink_to("nowhere.py")
    second_verify = run("verify")
    tpdr._tick_dod(mirror, features)
    status = run("status")

    for done in (red, first_verify, second_verify):
        assert done.returncode == 0, _output(done)
    assert not (repo / "src" / "old.py").exists()
    assert status.returncode != 0, _output(status)
    assert "condition 10: (delete) path still exists: src/old.py" in status.stdout


# --- the runner: a pass that goes on after a halt of the base gate --------------------------------------


def _runner(tmp_path: Path) -> tuple[Any, Any, Path]:
    """The runner module, a runner of the audited epic `demo` in the stage `implementation`, and its worktree."""
    import dtrp_support

    worktree = gpr_support.audited_epic(tmp_path, done=False).worktree
    module = dtrp_support.lifecycle_runner_module()
    runner = module.LifecycleRunner(
        root=worktree, epic_slug="demo", config=module.RunnerConfig(base_branch="main")
    )
    runner.state.active_stage = module.StageName.IMPLEMENTATION.value
    return module, runner, worktree


def _pending(worktree: Path) -> dict[str, Any] | None:
    """The pending decision of the epic `demo`, from the worktree or the primary checkout that shares its state."""
    for root in (worktree, worktree.parents[1]):
        path = root / ".devtool" / "state" / "pending_decision.json"
        if path.is_file():
            decision = json.loads(path.read_text(encoding="utf-8"))["decisions"]
            if "demo" in decision:
                return dict(decision["demo"])
    return None


def test_a_pass_that_goes_on_after_a_base_gate_halt_clears_the_halt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module, runner, worktree = _runner(tmp_path)
    state = module._base_gate().BaseState
    runner.base_gate_run = lambda *_a, **_k: state(
        "red", red=("python:test",), finished_at=1.0
    )

    assert runner._base_gate_stop() is False
    assert runner.state.halt_reason == "BASE_GATE_RED"
    assert runner.state.last_error
    assert _pending(worktree) is not None

    runner.base_gate_run = lambda *_a, **_k: state("pass", finished_at=1.0)

    assert runner._base_gate_stop() is True
    assert runner.state.halt_reason is None
    assert runner.state.last_error is None
    assert _pending(worktree) is None
    assert "BASE_GATE: PASS" in capsys.readouterr().out


def test_a_pass_that_goes_on_leaves_the_halt_of_another_stop_alone(
    tmp_path: Path,
) -> None:
    module, runner, worktree = _runner(tmp_path)
    state = module._base_gate().BaseState
    runner.base_gate_run = lambda *_a, **_k: state("pass", finished_at=1.0)
    module._state_envelope().record_pending_decision(
        worktree,
        "demo",
        "the back pressure stopped the epic",
        kind="blocker",
        stage="implementation",
        worktree=worktree,
    )
    runner.state.halt_reason = "BACK_PRESSURE_STOP"
    runner.state.last_error = "the back pressure stopped the epic"

    assert runner._base_gate_stop() is True
    assert runner.state.halt_reason == "BACK_PRESSURE_STOP"
    assert runner.state.last_error == "the back pressure stopped the epic"
    assert _pending(worktree) is not None


# --- the landing and the readiness check: errors of the base gate ---------------------------------------


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            "import sys\nsys.stdout.buffer.write(b'stored \\xff\\n')\n",
            "stored \ufffd",
        ),
        (
            "import sys\nsys.stderr.buffer.write(b'no \\xff\\n')\nsys.exit(3)\n",
            "warning: not stored: no \ufffd",
        ),
    ],
)
def test_the_output_of_the_base_gate_store_may_hold_bytes_that_are_no_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str, expected: str
) -> None:
    monkeypatch.syspath_prepend(str(gpr_support.INTEGRATE.parent))
    integrate = importlib.import_module("integrate_branch")
    stub = tmp_path / "store_stub.py"
    stub.write_text(body, encoding="utf-8")
    monkeypatch.setattr(integrate, "BASE_GATE_SCRIPT", stub)

    assert integrate.store_base_gate(BASE) == expected


def test_a_readiness_check_survives_an_operating_system_error_of_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _base_repo(tmp_path)
    readiness = vint_support.load_script_module("check_epic_readiness")
    context = readiness.Context(
        root=repo,
        epic_dir="demo",
        epic_slug="demo",
        hld_text="",
        tasks={},
        results=[],
        roots=[],
    )
    real_run = subprocess.run

    def run(command: Any, *args: Any, **kwargs: Any) -> Any:
        if "ls-tree" in [str(part) for part in command]:
            raise PermissionError("git cannot be started")
        return real_run(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)

    findings = readiness.check_base_gate(context)

    assert [(f.check, f.severity) for f in findings] == [("R11", "NOTE")]
    assert findings[0].message.startswith("BASE_GATE: UNKNOWN (")
