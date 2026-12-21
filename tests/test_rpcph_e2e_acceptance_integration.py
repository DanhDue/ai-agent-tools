"""Tier C end-to-end acceptance tests for Task 05: Section 57 registration and the full Batch 2A-1 pipeline.

Covers: RPCPH-HP-05, RPCPH-EC-05, RPCPH-ST-05, RPCPH-AR-05, RPCPH-FR-05
"""

from __future__ import annotations

import ast
from collections.abc import Callable
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from typing import Any

import pytest  # type: ignore[import-not-found,unused-ignore]

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
VERIFY_SH = SCRIPTS_DIR / "verify.sh"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"
PACKAGE_SCRIPT = IMPL_SCRIPTS / "package_epic.py"
READINESS_SCRIPT = IMPL_SCRIPTS / "check_epic_readiness.py"
CHECK_TASK_CONTRACT = IMPL_SCRIPTS / "check_task_contract.py"
OWN_EPIC_DIR = (
    REPO_ROOT
    / ".devtool"
    / "epic"
    / "readiness_packaging_and_contract_parser_hardening"
)

for _p in (SCRIPTS_DIR, IMPL_SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import check_epic_readiness as cer  # noqa: E402
import package_epic  # type: ignore[import-not-found]  # noqa: E402
import resume_context  # noqa: E402
import task_contract as tc  # noqa: E402
from test_check_epic_readiness import build_ready_epic  # noqa: E402

EPIC = "demo_epic"
QUEUED_STATUS = "Queued (backlog) — behind alpha_epic"
PROMOTE_NOTE = "Queued: run promote first"
PROMOTE_CMD = "sync_task_status.py promote"
EXPECTED_SECTION_57_SUITES: tuple[tuple[str, str, str, int, bool], ...] = (
    ("57", "pytest", "tests/test_rpcph_parser_and_cli_flags_integration.py", 20, False),
    (
        "57",
        "pytest",
        "tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py",
        20,
        False,
    ),
    (
        "57",
        "pytest",
        "tests/test_rpcph_design_gates_and_rust_grammar_integration.py",
        25,
        False,
    ),
    (
        "57",
        "pytest",
        "tests/test_rpcph_readiness_traceability_and_baseline_integration.py",
        25,
        False,
    ),
    ("57", "pytest", "tests/test_rpcph_e2e_acceptance_integration.py", 20, True),
)
OUT_OF_SCOPE_FILES = (
    "sync_task_status.py",
    "bootstrap_worktree.sh",
    "verify_polyglot_registry.py",
    ".vscode/settings.json",
    "quota_dashboard.html",
)
PINNED_RUST_RED_FIXTURES = (
    "tests/test_phase2a_validator_parity.py",
    "tests/test_v142_task_contract_and_dispatch.py",
)
KIT_FLAG_DECISION = (
    "- Dispatch with `python3 $D3NEXUS_KIT/scripts/dev_config.py dispatch "
    "--persona programmer --mode write --role orchestrator`."
)


def _git_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_AUTHOR_NAME"] = "Test Dev"
    env["GIT_AUTHOR_EMAIL"] = "test@example.com"
    env["GIT_COMMITTER_NAME"] = "Test Dev"
    env["GIT_COMMITTER_EMAIL"] = "test@example.com"
    env.pop("AGY_PROFILE", None)
    env.pop("ANTIGRAVITY_PROFILE", None)
    return env


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=True,
        env=_git_env(),
    ).stdout.strip()


def _cli_env(tmp_path: Path) -> dict[str, str]:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = _git_env()
    env.update(
        {
            "HOME": str(home),
            "REAL_HOME": str(home),
            "WORKSPACE_ROOT": str(tmp_path),
            "USER": "nobody",
            "COLUMNS": "200",
        }
    )
    return env


def _run(
    script: Path, args: list[str], cwd: Path, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=180,
    )


def _output(done: subprocess.CompletedProcess[str]) -> str:
    return f"stdout:\n{done.stdout}\nstderr:\n{done.stderr}"


def _rewrite(path: Path, update: Callable[[str], str]) -> None:
    path.write_text(update(path.read_text(encoding="utf-8")), encoding="utf-8")


def _hld_path(repo: Path) -> Path:
    return repo / ".devtool" / "epic" / EPIC / f"{EPIC}.en.md"


def _handoff_path(repo: Path) -> Path:
    return repo / ".devtool" / "epic" / EPIC / "handoff.md"


def _hld_status(repo: Path) -> str:
    match = re.search(
        r"^- \*\*Status\*\*:\s*(.*)$",
        _hld_path(repo).read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert match is not None
    return match.group(1).strip()


def _update_task(repo: Path, name: str, update: Callable[[str], str]) -> None:
    """Rewrite one task in the epic directory and keep its `.devtool/features/` mirror equal."""
    epic_task = repo / ".devtool" / "epic" / EPIC / name
    _rewrite(epic_task, update)
    mirror = repo / ".devtool" / "features" / name
    mirror.write_text(
        epic_task.read_text(encoding="utf-8").replace(
            f"]({EPIC}.en.md)", f"](../epic/{EPIC}/{EPIC}.en.md)"
        ),
        encoding="utf-8",
    )


def _set_task_status(repo: Path, status: str) -> None:
    for name in ("task_1.md", "task_2.md"):
        _update_task(
            repo,
            name,
            lambda text: re.sub(
                r"^status:.*$", f'status: "{status}"', text, count=1, flags=re.MULTILINE
            ),
        )


def _commit_all(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-m", message)


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Test Dev")
    _git(repo, "config", "user.email", "test@example.com")
    build_ready_epic(repo)


def _queue_epic(repo: Path) -> None:
    _rewrite(
        _hld_path(repo),
        lambda text: text.replace(
            "- **Status**: Planned", f"- **Status**: {QUEUED_STATUS}"
        ),
    )
    _set_task_status(repo, "backlog")


def _harden_epic(repo: Path) -> None:
    """Backticked R6 roots with a tracked root file, plus a valid kit-script `--flag` decision."""
    _rewrite(
        _hld_path(repo),
        lambda text: text.replace(
            "Integration test roots: tests/",
            "Integration test roots: `tests/integration/`",
        ),
    )
    test_file = repo / "tests" / "integration" / "test_demo.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_ok() -> None: ...\n", encoding="utf-8")
    _update_task(
        repo,
        "task_1.md",
        lambda text: text.replace(
            "- Real grounded decision for tool.py.", KIT_FLAG_DECISION
        ),
    )


def _record_state_mutations(
    monkeypatch: pytest.MonkeyPatch,
) -> list[str]:
    """Replace the heartbeat and pending-decision writers so packaging never touches shared state."""
    calls: list[str] = []
    monkeypatch.setattr(
        package_epic._state_envelope,
        "clear_pending_decision",
        lambda *_a, **_k: calls.append("clear_pending_decision"),
    )
    monkeypatch.setattr(
        package_epic._state_envelope,
        "update_epic_heartbeat",
        lambda *_a, **_k: calls.append("update_epic_heartbeat"),
    )
    return calls


def _parse_verify_sh_suites() -> list[tuple[str, str, str, int, bool]]:
    """Parse the `SUITES = [...]` literal from scripts/verify.sh via AST."""
    text = VERIFY_SH.read_text(encoding="utf-8")
    match = re.search(r"^SUITES = \[\n(.*?)\n\]$", text, flags=re.MULTILINE | re.DOTALL)
    assert match is not None, "Could not locate SUITES = [...] in scripts/verify.sh"
    parsed = ast.literal_eval("[\n" + match.group(1) + "\n]")
    suites: list[tuple[str, str, str, int, bool]] = []
    for entry in parsed:
        assert isinstance(entry, tuple) and len(entry) == 5, entry
        section, mode, path, priority, smoke = entry
        suites.append((str(section), str(mode), str(path), int(priority), bool(smoke)))
    return suites


def test_rpcph_hp_05_verify_section57_and_e2e_pipeline(tmp_path: Path) -> None:
    """[RPCPH-HP-05] Section 57 lists the five suites and readiness, packaging and dispatch --print-env succeed together."""
    suites = _parse_verify_sh_suites()
    section_57 = [entry for entry in suites if entry[0] == "57"]
    assert tuple(section_57) == EXPECTED_SECTION_57_SUITES
    on_disk = {
        path.relative_to(REPO_ROOT).as_posix()
        for path in (REPO_ROOT / "tests").glob("test_rpcph_*_integration.py")
    }
    assert on_disk == {entry[2] for entry in section_57}
    sections = [entry[0] for entry in suites]
    first = sections.index("57")
    last = first + len(section_57) - 1
    assert sections[first : last + 1] == ["57"] * len(section_57)
    assert sections[first - 1] == "56"
    assert sections[last + 1] == "58"

    repo = tmp_path / "repo"
    env = _cli_env(tmp_path)
    _init_repo(repo)
    _queue_epic(repo)
    _harden_epic(repo)
    _commit_all(repo, "[DEMO] Seed queued epic")
    assert cer.load_context(repo, EPIC).roots == ["tests/integration/"]

    ready = _run(READINESS_SCRIPT, [EPIC], repo, env)
    assert ready.returncode == 0, _output(ready)
    assert "R6 PASS" in ready.stdout and "R7 PASS" in ready.stdout

    contract = _run(
        CHECK_TASK_CONTRACT,
        [
            "--design",
            "--hld",
            f".devtool/epic/{EPIC}/{EPIC}.en.md",
            "--tasks",
            f".devtool/epic/{EPIC}/task_1.md",
            f".devtool/epic/{EPIC}/task_2.md",
        ],
        repo,
        env,
    )
    assert contract.returncode == 0, _output(contract)
    assert "Result: 0 problems" in contract.stdout

    packaged = _run(PACKAGE_SCRIPT, [EPIC], repo, env)
    assert packaged.returncode == 0, _output(packaged)
    assert re.fullmatch(
        r"Packaged \(\d{4}-\d{2}-\d{2}\) — queued behind alpha_epic", _hld_status(repo)
    ), _hld_status(repo)
    assert PROMOTE_CMD in _handoff_path(repo).read_text(encoding="utf-8")

    post = _run(READINESS_SCRIPT, [EPIC], repo, env)
    assert post.returncode == 0, _output(post)
    assert "R7 PASS" in post.stdout

    printed = _run(
        DEV_CONFIG_SCRIPT, ["dispatch", "--print-env", "--cwd", str(repo)], repo, env
    )
    assert printed.returncode == 0, _output(printed)
    decoded = json.loads(printed.stdout)
    assert isinstance(decoded, dict)
    assert "CARGO_BUILD_JOBS" in decoded


def test_rpcph_ec_05_pinned_rust_red_fixtures_and_clean_epic_validators(
    tmp_path: Path,
) -> None:
    """[RPCPH-EC-05] Pinned Rust RED exit 101 fixtures stay amended and a clean epic reports 0 problems and 0 WARN."""
    for relative in PINNED_RUST_RED_FIXTURES:
        text = (REPO_ROOT / relative).read_text(encoding="utf-8")
        red_rows = re.findall(r"\| RED \| `cargo test [^`]*` \| ([^|]*) \|", text)
        assert len(red_rows) >= 2, relative
        assert {expect.strip() for expect in red_rows} == {"exit 101"}, relative

    repo = tmp_path / "repo"
    env = _cli_env(tmp_path)
    _init_repo(repo)
    _commit_all(repo, "[DEMO] Seed clean epic")

    contract = _run(
        CHECK_TASK_CONTRACT,
        [
            "--design",
            "--hld",
            f".devtool/epic/{EPIC}/{EPIC}.en.md",
            "--tasks",
            f".devtool/epic/{EPIC}/task_1.md",
            f".devtool/epic/{EPIC}/task_2.md",
        ],
        repo,
        env,
    )
    assert contract.returncode == 0, _output(contract)
    assert "0 problems" in contract.stdout

    ready = _run(READINESS_SCRIPT, [EPIC], repo, env)
    assert ready.returncode == 0, _output(ready)
    assert "0 FAIL, 0 WARN — PASS" in ready.stdout


def test_rpcph_st_05_gate1_rejects_compound_filler_then_records_explicit_approval(
    tmp_path: Path,
) -> None:
    """[RPCPH-ST-05] Gate 1 rejects 'okay, continue' without a ledger write and records 'Approve Gate 1 spec'."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    _commit_all(repo, "Initial commit")
    env = _cli_env(tmp_path)
    gate = ["--gate", "1", "--epic", "demo", "--approved", "Spec approved"]
    ledger_files = (
        repo / ".devtool" / "GATE_LEDGER.md",
        repo / ".devtool" / "state" / "gate_ledger.jsonl",
    )

    rejected = _run(
        RESUME_SCRIPT, [*gate, "--confirm-text", "okay, continue"], repo, env
    )
    assert rejected.returncode == 2, _output(rejected)
    assert "AMBIGUOUS_GATE1_CONFIRMATION" in rejected.stderr
    assert not any(path.exists() for path in ledger_files)
    assert resume_context.scan_gate_ledger(repo, "demo") == []

    accepted = _run(
        RESUME_SCRIPT, [*gate, "--confirm-text", "Approve Gate 1 spec"], repo, env
    )
    assert accepted.returncode == 0, _output(accepted)
    entries = resume_context.scan_gate_ledger(repo, "demo")
    assert [(entry["gate"], entry["approved"]) for entry in entries] == [
        (1, "Spec approved")
    ]
    ledger_md = ledger_files[0].read_text(encoding="utf-8")
    assert "| demo | 1 |" in ledger_md


def test_rpcph_ar_05_task_allowed_files_never_touch_batch_2b_2c_modules() -> None:
    """[RPCPH-AR-05] The five task contracts' Allowed files never name Batch 2B/2C modules."""
    task_files = sorted(OWN_EPIC_DIR.glob("task_0[1-5]_*.md"))
    assert len(task_files) == 5, [path.name for path in task_files]

    allowed: set[str] = set()
    for task_file in task_files:
        patterns = [
            entry.pattern
            for entry in tc.parse_allowed_files(task_file.read_text(encoding="utf-8"))
        ]
        assert patterns, task_file.name
        allowed.update(patterns)

    assert "scripts/verify.sh" in allowed
    assert "tests/test_rpcph_e2e_acceptance_integration.py" in allowed
    for pattern in allowed:
        assert pattern not in OUT_OF_SCOPE_FILES, pattern
        assert PurePosixPath(pattern).name not in OUT_OF_SCOPE_FILES, pattern


def test_rpcph_fr_05_failed_packaging_restores_state_and_retry_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[RPCPH-FR-05] A post-packaging R7 failure restores the HLD and handoff on initial and revise runs, and the retry succeeds."""
    repo = tmp_path / "repo"
    _init_repo(repo)
    _queue_epic(repo)
    _commit_all(repo, "[DEMO] Seed queued epic")
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.chdir(repo)
    state_calls = _record_state_mutations(monkeypatch)
    hld, handoff = _hld_path(repo), _handoff_path(repo)
    hld_before = hld.read_text(encoding="utf-8")

    with monkeypatch.context() as broken:
        broken.setattr(
            package_epic, "update_epic_status_to_packaged", lambda *_a, **_k: None
        )
        with pytest.raises(RuntimeError, match="R7"):
            package_epic.package_epic(repo, EPIC)

    assert hld.read_text(encoding="utf-8") == hld_before
    assert not handoff.exists()
    assert state_calls == []

    package_epic.package_epic(repo, EPIC)
    assert _hld_status(repo).startswith("Packaged (")
    assert PROMOTE_NOTE in handoff.read_text(encoding="utf-8")
    assert state_calls == ["clear_pending_decision", "update_epic_heartbeat"]

    _commit_all(repo, "[DEMO] Package queued epic")
    _set_task_status(repo, "todo")
    _commit_all(repo, "[DEMO] Promote tasks to todo")
    state_calls.clear()
    hld_before = hld.read_text(encoding="utf-8")
    handoff_before = handoff.read_text(encoding="utf-8")

    def reject(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("R7 injected post-write failure")

    with monkeypatch.context() as broken:
        broken.setattr(package_epic, "_verify_packaged_hld_status", reject)
        with pytest.raises(RuntimeError, match="R7"):
            package_epic.package_epic(
                repo, EPIC, revise=True, reason="Promoted to todo"
            )

    assert hld.read_text(encoding="utf-8") == hld_before
    assert handoff.read_text(encoding="utf-8") == handoff_before
    assert state_calls == []

    package_epic.package_epic(repo, EPIC, revise=True, reason="Promoted to todo")
    revised = handoff.read_text(encoding="utf-8")
    assert "Promoted to todo" in revised
    assert PROMOTE_NOTE not in revised
    assert state_calls == ["clear_pending_decision", "update_epic_heartbeat"]
