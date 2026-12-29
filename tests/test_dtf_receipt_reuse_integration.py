"""Tier C integration tests for Task 08 of dispatch_truthfulness: a resume note and receipt reuse.

Covers BDD Scenarios:
- DTF-HP-08: The profile that takes over is told what the earlier attempt did
- DTF-EC-08: A receipt is reused only when every part of it matches
- DTF-ST-08: A reused receipt ends the run at once and is left as it was
- DTF-AR-08: Only a write attempt after a quota limit gets the note
- DTF-FR-08: A time that cannot be read is refused before anything runs
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
QC_SCRIPTS_DIR = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
VERIFY_SCRIPT = QC_SCRIPTS_DIR / "verify_polyglot_registry.py"
RESUME_CONTEXT_SCRIPT = SCRIPTS_DIR / "resume_context.py"
RECEIPT_REL = "build/quality/gate4_receipt.json"
SUBPROCESS_TIMEOUT_SECONDS = 120

BRIEF = "Verify the epic."
NOTE_MARKER = "RESUME NOTE"
OPTION = "--reuse-receipt-since"
QUOTA_LIMIT = (1, "", "RESOURCE_EXHAUSTED: quota exceeded")
NOT_OFFERED = (1, "", "unknown model: the account does not offer this model")
DONE = (0, "Done.\n", "")

GIT_ENV = {
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Dtf Test",
    "GIT_AUTHOR_EMAIL": "dtf@example.invalid",
    "GIT_COMMITTER_NAME": "Dtf Test",
    "GIT_COMMITTER_EMAIL": "dtf@example.invalid",
}
AMBIENT_GIT = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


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


def _dispatch_modules() -> SimpleNamespace:
    """The modules under test, imported in the test body so a missing one fails the test and not the collection."""
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import agy_dispatch
    import agy_profile_pool
    import persona_config

    return SimpleNamespace(
        dispatch=agy_dispatch, pool=agy_profile_pool, pc=persona_config
    )


def _quality_runner() -> ModuleType:
    if str(QC_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(QC_SCRIPTS_DIR))
    return importlib.import_module("verify_polyglot_registry")


def _git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in AMBIENT_GIT}
    env.update(GIT_ENV)
    return env


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=repo,
        env=_git_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def _commit_all(repo: Path, message: str) -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / "README.md").write_text("init\n", encoding="utf-8")
    _commit_all(repo, "initial")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _make_pool(real_home: Path, profiles: tuple[str, ...]) -> None:
    for name in profiles:
        (real_home / "antigravity_homes" / name).mkdir(parents=True, exist_ok=True)
    _write_json(
        real_home / ".d3nexus" / "agy_profiles.json",
        {
            "schema_version": 1,
            "pool": [
                {"profile": name, "priority": index + 1}
                for index, name in enumerate(profiles)
            ],
            "lease_ttl_seconds": 180,
            "heartbeat_seconds": 30,
            "exhausted_recheck_seconds": 600,
            "agy_extra_args": [],
        },
    )


def _healthy_fetcher(_profile: str) -> dict[str, Any]:
    return {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.90, "resetTime": "2026-11-17T14:00:00Z"},
        "geminiWeekly": {"fraction": 0.80, "resetTime": "2026-11-22T00:00:00Z"},
    }


class _ScriptedLauncher:
    """A launcher that returns its outcomes one by one and keeps every prompt it was given."""

    def __init__(self, *outcomes: tuple[int, str, str]) -> None:
        self.outcomes = outcomes
        self.prompts: list[str] = []

    def __call__(
        self, argv: list[str], *, stdin_text: str = "", **_kwargs: Any
    ) -> tuple[int, str, str]:
        self.prompts.append(stdin_text)
        return self.outcomes[len(self.prompts) - 1]


def _dispatch(
    tmp_path: Path,
    real_home: Path,
    launcher: _ScriptedLauncher,
    *,
    mode: str = "write",
    label: str = "run",
) -> Any:
    """One pooled dispatch of `BRIEF` in a clean repository of its own; the pool is rested first."""
    mods = _dispatch_modules()
    repo = tmp_path / f"repo_{label}"
    _init_git_repo(repo)
    prompt = tmp_path / f"prompt_{label}.txt"
    prompt.write_text(BRIEF, encoding="utf-8")
    mods.pool.clear_exhausted(real_home=real_home)
    return mods.dispatch.run_on_pool(
        mods.pc.resolve_persona("programmer", repo, real_home=real_home),
        mode,
        prompt_file=prompt,
        cwd=repo,
        log=tmp_path / f"{label}.log",
        owner={"repo": "repo", "epic": "", "task": "t1", "slot": 1, "role": "runner"},
        real_home=real_home,
        host_profile="host_x",
        launcher=launcher,
        fetcher=_healthy_fetcher,
        resident_probe=lambda _p: False,
        preflight=lambda: 0,
    )


def test_dtf_hp_08_next_profile_is_told_what_the_earlier_attempt_did(
    tmp_path: Path, real_home: Path
) -> None:
    """[DTF-HP-08] [Tier C - Integration] the profile that takes over is told what the earlier attempt did."""
    _make_pool(real_home, ("prof_a", "prof_b"))
    launcher = _ScriptedLauncher(QUOTA_LIMIT, DONE)

    res = _dispatch(tmp_path, real_home, launcher)

    assert res.status == "ok"
    assert res.attempts == 2
    first, second = launcher.prompts
    assert first == BRIEF
    start, end = res.exec_intervals[0]
    assert second.startswith(NOTE_MARKER)
    assert start in second
    assert end in second
    assert str(tmp_path / "run.log") in second
    assert f"{OPTION} {start}" in second
    assert second.endswith(BRIEF)
    assert "prof_a" not in second
    assert "prof_b" not in second


def _quality_env() -> dict[str, str]:
    env = _git_env()
    for name in (
        "PYTEST_CURRENT_TEST",
        "VERIFY_SH_ACTIVE",
        "D3NEXUS_HEAVY_SLOT_HELD_DIR",
    ):
        env.pop(name, None)
    env["D3NEXUS_HOST_LOAD_MAX"] = "0"
    env["D3NEXUS_HOST_MEMORY_GATE"] = "0"
    env["D3NEXUS_HEAVY_QUALITY_SLOTS"] = "0"
    env["D3NEXUS_GATE_MIN_FREE_DISK_GB"] = "0"
    env["D3NEXUS_GATE_MIN_FREE_MEMORY_GB"] = "0"
    return env


def _make_quality_repo(tmp_path: Path) -> Path:
    """A clean checkout on `epic/demo` (`main` plus one commit) whose one provider appends a line to the git-ignored `calls.txt`."""
    repo = tmp_path / "quality_repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    calls = repo / "calls.txt"
    command = [sys.executable, "-c", f"open({str(calls)!r}, 'a').write('call\\n')"]
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\nbuild/\ncalls.txt\n", encoding="utf-8"
    )
    (repo / "pkg.py").write_text("X = 1\n", encoding="utf-8")
    _write_json(
        repo / ".agents" / "quality" / "check_quality.json",
        {
            "schema_version": 1,
            "providers": [
                {
                    "id": "core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr", "epic"],
                }
            ],
        },
    )
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "schema_version": 1,
            "capabilities": {
                "architecture": [sys.executable, "-c", "print('architecture ok')"],
                "lint": command,
            },
            "profiles": {"pr": ["lint"], "epic": ["architecture", "lint"]},
        },
    )
    _commit_all(repo, "Base commit")
    _git(repo, "checkout", "-q", "-b", "epic/demo")
    (repo / "pkg.py").write_text("X = 2\n", encoding="utf-8")
    _commit_all(repo, "[DEMO] Change pkg")
    return repo


def _run_quality(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), *args],
        cwd=repo,
        env=_quality_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )


def _call_count(repo: Path) -> int:
    calls = repo / "calls.txt"
    return len(calls.read_text(encoding="utf-8").splitlines()) if calls.exists() else 0


def _write_receipt(repo: Path, stamp: datetime) -> Path:
    """A PASS epic receipt for HEAD in the shape the runner writes it."""
    vpr = _quality_runner()
    head = _git(repo, "rev-parse", "HEAD")
    path = repo / RECEIPT_REL
    _write_json(
        path,
        {
            "status": "PASS",
            "profile": "epic",
            "repository_sha": head,
            "verified_code_sha": head,
            "code_tree_sha": vpr.compute_code_tree_fingerprint(repo),
            "base_ref": "main",
            "base_sha": _git(repo, "rev-parse", "main"),
            "merge_base_sha": _git(repo, "merge-base", "main", "HEAD"),
            "gate4_complete": False,
            "timestamp": stamp.timestamp(),
        },
    )
    return path


def _edit_receipt(path: Path, **changes: Any) -> Callable[[], object]:
    """Change fields of the receipt; the returned function puts its bytes back."""
    before = path.read_bytes()
    receipt = json.loads(before)
    receipt.update(changes)
    _write_json(path, receipt)
    return lambda: path.write_bytes(before)


def _no_change() -> Callable[[], object]:
    return lambda: None


def test_dtf_ec_08_a_receipt_is_reused_only_when_every_part_matches(
    tmp_path: Path,
) -> None:
    """[DTF-EC-08] [Tier C - Integration] a receipt is reused only when every part of it matches."""
    vpr = _quality_runner()
    repo = _make_quality_repo(tmp_path)
    stamp = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    receipt_file = _write_receipt(repo, stamp)
    receipt_bytes = receipt_file.read_bytes()
    head = _git(repo, "rev-parse", "HEAD")

    def failure(**changes: Any) -> str | None:
        options: dict[str, Any] = {
            "profile": "epic",
            "base_ref": "main",
            "since": stamp - timedelta(minutes=1),
            **changes,
        }
        found: str | None = vpr.receipt_reuse_failure(repo, **options)
        return found

    def fail_status() -> Callable[[], object]:
        return _edit_receipt(receipt_file, status="FAIL")

    def other_profile() -> Callable[[], object]:
        return _edit_receipt(receipt_file, profile="pr")

    def another_commit() -> Callable[[], object]:
        _git(repo, "commit", "-q", "--allow-empty", "-m", "Another commit")
        return lambda: _git(repo, "reset", "-q", "--hard", head)

    def another_base() -> Callable[[], object]:
        old = _git(repo, "rev-parse", "main")
        moved = _git(
            repo, "commit-tree", "-p", old, "-m", "Another base", "main^{tree}"
        )
        _git(repo, "update-ref", "refs/heads/main", moved)
        return lambda: _git(repo, "update-ref", "refs/heads/main", old)

    def another_code_tree() -> Callable[[], object]:
        return _edit_receipt(receipt_file, code_tree_sha="0" * 64)

    def uncommitted_file() -> Callable[[], object]:
        stray = repo / "stray.txt"
        stray.write_text("not committed\n", encoding="utf-8")
        return stray.unlink

    def no_receipt() -> Callable[[], object]:
        receipt_file.unlink()
        return lambda: receipt_file.write_bytes(receipt_bytes)

    assert failure() is None
    cases: list[tuple[str, dict[str, Any], Callable[[], Callable[[], object]]]] = [
        (
            "receipt_older_than_requested",
            {"since": stamp + timedelta(minutes=1)},
            _no_change,
        ),
        ("receipt_status_not_pass", {}, fail_status),
        ("receipt_profile_mismatch", {}, other_profile),
        ("receipt_sha_mismatch", {}, another_commit),
        ("base_binding_mismatch", {}, another_base),
        ("code_tree_sha_mismatch", {}, another_code_tree),
        ("dirty_working_tree", {}, uncommitted_file),
        ("missing_receipt", {}, no_receipt),
    ]
    for expected, options, arrange in cases:
        undo = arrange()
        try:
            assert failure(**options) == expected, expected
        finally:
            undo()
        assert failure() is None, f"{expected}: the change was not undone"

    # Parts that the table does not cover: the commit that is asked for, the base that is asked
    # for, and a receipt that cannot be read or whose time is not a number.
    assert failure(sha=head) is None
    assert failure(sha="0" * 40) is None
    assert failure(sha="1" * 40) == "receipt_sha_mismatch"
    assert failure(base_ref="no_such_branch") == "base_binding_mismatch"
    for text in ("{not json", "[]", '"PASS"'):
        receipt_file.write_text(text, encoding="utf-8")
        assert failure() == "missing_receipt", text
    receipt_file.write_bytes(receipt_bytes)
    for stamp_text in ('"2026-12-24"', "null", "NaN"):
        receipt_file.write_text(
            receipt_bytes.decode("utf-8").replace(
                json.dumps(stamp.timestamp()), stamp_text
            ),
            encoding="utf-8",
        )
        assert failure() == "receipt_older_than_requested", stamp_text
    receipt_file.write_bytes(receipt_bytes)
    assert receipt_file.read_bytes() == receipt_bytes


def _passing_run(tmp_path: Path) -> tuple[Path, datetime]:
    """A repository after one passing `epic` run; the time just before that run."""
    repo = _make_quality_repo(tmp_path)
    before = datetime.now(timezone.utc)
    first = _run_quality(repo, "--profile", "epic", "--base-ref", "main", "--compact")
    assert first.returncode == 0, first.stdout + first.stderr
    assert _call_count(repo) == 1
    assert json.loads((repo / RECEIPT_REL).read_text(encoding="utf-8"))["status"] == (
        "PASS"
    )
    return repo, before


def test_dtf_st_08_a_reused_receipt_ends_the_run_at_once_and_is_left_as_it_was(
    tmp_path: Path,
) -> None:
    """[DTF-ST-08] [Tier C - Integration] a reused receipt ends the run at once and is left as it was."""
    repo, before = _passing_run(tmp_path)
    receipt_file = repo / RECEIPT_REL
    receipt_bytes = receipt_file.read_bytes()
    head = _git(repo, "rev-parse", "HEAD")
    base = ("--profile", "epic", "--base-ref", "main")

    reused = _run_quality(
        repo,
        *base,
        "--compact",
        OPTION,
        before.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )

    assert reused.returncode == 0, reused.stdout + reused.stderr
    assert reused.stdout.strip() == f"GATE_PASS: reused receipt of {head[:12]}"
    assert _call_count(repo) == 1
    assert receipt_file.read_bytes() == receipt_bytes

    as_json = _run_quality(repo, *base, OPTION, before.isoformat())

    assert as_json.returncode == 0, as_json.stdout + as_json.stderr
    summary = json.loads(as_json.stdout)
    assert summary["status"] == "PASS"
    assert summary["reused_receipt"] is True
    assert summary["profile"] == "epic"
    assert summary["repository_sha"] == head
    assert _call_count(repo) == 1
    assert receipt_file.read_bytes() == receipt_bytes

    after = datetime.now(timezone.utc) + timedelta(seconds=1)
    refused = _run_quality(repo, *base, "--compact", OPTION, after.isoformat())

    assert refused.returncode == 0, refused.stdout + refused.stderr
    assert "receipt not reused: receipt_older_than_requested" in refused.stderr
    assert _call_count(repo) == 2


def test_dtf_ar_08_only_a_write_attempt_after_a_quota_limit_gets_the_note(
    tmp_path: Path, real_home: Path
) -> None:
    """[DTF-AR-08] [Tier C - Integration] only a write attempt after a quota limit gets the note."""
    _make_pool(real_home, ("prof_a", "prof_b", "prof_c"))
    runs = {
        "single": _ScriptedLauncher(DONE),
        "read_only": _ScriptedLauncher(QUOTA_LIMIT, DONE),
        "not_offered": _ScriptedLauncher(NOT_OFFERED, DONE),
        "two_rotations": _ScriptedLauncher(QUOTA_LIMIT, QUOTA_LIMIT, DONE),
    }
    results = {
        label: _dispatch(
            tmp_path,
            real_home,
            launcher,
            mode="read-only" if label == "read_only" else "write",
            label=label,
        )
        for label, launcher in runs.items()
    }

    for label, res in results.items():
        assert res.status == "ok", (label, res)
    for label in ("single", "read_only", "not_offered"):
        for prompt in runs[label].prompts:
            assert NOTE_MARKER not in prompt, label
            assert OPTION not in prompt, label
    assert len(runs["single"].prompts) == 1
    assert len(runs["read_only"].prompts) == 2
    assert len(runs["not_offered"].prompts) == 2
    third = runs["two_rotations"].prompts[2]
    assert third.count(NOTE_MARKER) == 1
    assert results["two_rotations"].exec_intervals[0][0] in third
    assert third.endswith(BRIEF)

    project = tmp_path / "brief_repo"
    _init_git_repo(project)
    brief = subprocess.run(
        [
            sys.executable,
            str(RESUME_CONTEXT_SCRIPT),
            "--emit-prompt",
            "brief",
            "--brief-role",
            "gate4-verifier",
        ],
        cwd=project,
        env=dict(os.environ),
        capture_output=True,
        text=True,
        check=False,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )
    assert brief.returncode == 0, brief.stderr
    assert "gate4-verifier" in brief.stdout
    for line in brief.stdout.splitlines():
        assert NOTE_MARKER not in line
        assert OPTION not in line


def test_dtf_fr_08_a_time_that_cannot_be_read_is_refused_before_anything_runs(
    tmp_path: Path,
) -> None:
    """[DTF-FR-08] [Tier C - Integration] a time that cannot be read is refused before anything runs."""
    repo, _before = _passing_run(tmp_path)
    receipt_file = repo / RECEIPT_REL
    receipt_bytes = receipt_file.read_bytes()
    refused: list[tuple[tuple[str, ...], str]] = [
        ((OPTION, "yesterday"), "expects an ISO 8601 time with an offset"),
        ((OPTION, "2026-12-24T10:00:00"), "expects an ISO 8601 time with an offset"),
        ((OPTION, "2026-12-24T10:00:00+00:00", "--plan"), "not allowed with"),
    ]

    for extra, message in refused:
        done = _run_quality(
            repo, "--profile", "epic", "--base-ref", "main", "--compact", *extra
        )
        assert done.returncode == 2, (extra, done.stdout, done.stderr)
        assert message in done.stderr, extra
        assert _call_count(repo) == 1, extra
        assert receipt_file.read_bytes() == receipt_bytes, extra
