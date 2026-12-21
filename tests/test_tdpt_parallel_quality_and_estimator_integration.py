"""Integration tests for Task 01: parallel quality telemetry and the scheduled estimator profile.

Covers BDD scenarios TDPT-HP-01, TDPT-HP-02, and TDPT-ST-01.
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
ESTIMATE_SCRIPT = REPO_ROOT / "scripts" / "estimate_heartbeat.py"
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
VERIFY_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"
CANONICAL_PROFILES = ("pr", "epic", "scheduled", "release")
THREAD_TIMEOUT_SEC = 20.0


def _load_verify_module() -> Any:
    """Import verify_polyglot_registry lazily inside test bodies."""
    qc_dir = str(QC_SCRIPTS)
    if qc_dir not in sys.path:
        sys.path.insert(0, qc_dir)
    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    return importlib.import_module("verify_polyglot_registry")


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=TDPT Test",
            "-c",
            "user.email=tdpt@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )


def _init_primary_with_worktree(tmp_path: Path) -> tuple[Path, Path]:
    """Create a primary repository and a linked worktree at .worktrees/alpha_epic."""
    primary = tmp_path / "primary"
    primary.mkdir()
    _git(primary, "init", "-q", "-b", "main")
    (primary / "README.md").write_text("# tdpt\n", encoding="utf-8")
    _git(primary, "add", "README.md")
    _git(primary, "commit", "-q", "-m", "init")
    worktree = primary / ".worktrees" / "alpha_epic"
    _git(primary, "worktree", "add", "-q", "-b", "epic/alpha_epic", str(worktree))
    return primary, worktree


def _make_coordinator(
    vpr: Any, repo_root: Path, run_id: str, planned: list[tuple[str, str]]
) -> Any:
    return vpr._QualityRunCoordinator(
        run_id=run_id,
        repo_root=repo_root,
        profile="epic",
        epic_slug=None,
        heartbeat_interval=60.0,
        step_total=len(planned),
        ttl_sec=300,
        planned_steps=planned,
    )


def _run_threads(targets: list[Callable[[], None]]) -> None:
    """Run each target on its own thread and re-raise the first failure."""
    errors: list[BaseException] = []

    def _guard(target: Callable[[], None]) -> Callable[[], None]:
        def _run() -> None:
            try:
                target()
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        return _run

    threads = [threading.Thread(target=_guard(t)) for t in targets]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=THREAD_TIMEOUT_SEC)
    assert not any(thread.is_alive() for thread in threads), "worker thread hung"
    if errors:
        raise errors[0]


def _read_state(repo: Path) -> dict[str, Any]:
    path = repo / ".devtool" / "state" / "quality_active.json"
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _read_run(repo: Path, run_id: str) -> dict[str, Any]:
    run: dict[str, Any] = _read_state(repo)["runs"][run_id]
    return run


def _run_estimator(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ESTIMATE_SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_tdpt_hp_01_parallel_coordinator_mirrors_concurrent_progress(
    tmp_path: Path,
) -> None:
    """[TDPT-HP-01] Parallel QualityRunCoordinator mirrors concurrent capability progress from worktree to primary quality_active.json."""
    vpr = _load_verify_module()
    primary, worktree = _init_primary_with_worktree(tmp_path)
    planned = [
        ("rust-core", "lint"),
        ("python-quality", "test"),
        ("web-quality", "build"),
    ]
    coord = _make_coordinator(vpr, worktree, "run-tdpt-hp-01", planned)
    begin = threading.Barrier(2)
    both_started = threading.Barrier(2)

    def thread_one() -> None:
        begin.wait(timeout=THREAD_TIMEOUT_SEC)
        coord.start_step("rust-core", "lint")
        both_started.wait(timeout=THREAD_TIMEOUT_SEC)
        coord.complete_step(
            "rust-core", "lint", status="passed", elapsed_sec=1.2, cached=True
        )

    def thread_two() -> None:
        begin.wait(timeout=THREAD_TIMEOUT_SEC)
        coord.start_step("python-quality", "test")
        both_started.wait(timeout=THREAD_TIMEOUT_SEC)

    _run_threads([thread_one, thread_two])

    run = _read_run(primary, "run-tdpt-hp-01")
    assert Path(run["worktree"]).resolve() == worktree.resolve()
    assert run["total_checks"] == 3
    assert run["completed_checks"] == 1
    assert run["cached_checks"] == 1
    assert run["failed_checks"] == 0
    running = run["running_checks"]
    assert len(running) == 1
    assert (running[0]["provider"], running[0]["capability"]) == (
        "python-quality",
        "test",
    )
    assert running[0]["started_at"]
    datetime.fromisoformat(running[0]["started_at"])
    assert run["step_index"] >= 1
    assert run["step_total"] == 3
    assert len(run["steps"]) == 3
    assert run["status"] == "running"
    mirror = _read_run(worktree, "run-tdpt-hp-01")
    assert mirror["snapshot_seq"] == run["snapshot_seq"]


def test_tdpt_hp_01_uncached_completion_leaves_cached_checks_zero(
    tmp_path: Path,
) -> None:
    """[TDPT-HP-01] A completion without a cache hit leaves cached_checks at zero and the step flag False."""
    vpr = _load_verify_module()
    primary, worktree = _init_primary_with_worktree(tmp_path)
    coord = _make_coordinator(
        vpr, worktree, "run-tdpt-hp-01-miss", [("python-quality", "lint")]
    )
    coord.start_step("python-quality", "lint")
    coord.complete_step("python-quality", "lint", status="passed", elapsed_sec=0.5)

    run = _read_run(primary, "run-tdpt-hp-01-miss")
    assert run["completed_checks"] == 1
    assert run["cached_checks"] == 0
    assert run["running_checks"] == []
    assert run["steps"][0]["cached"] is False


def _init_cached_coverage_repo(root: Path) -> Path:
    """Create a committed python-provider repository whose coverage capability is cacheable."""
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / ".gitignore").write_text("build/\n", encoding="utf-8")
    quality = root / ".agents" / "quality"
    quality.mkdir(parents=True)
    writer = "import pathlib; pathlib.Path('build').mkdir(exist_ok=True); pathlib.Path('build/cov.xml').write_text('x')"
    registry = {
        "schema_version": 1,
        "providers": [
            {
                "id": "python-core",
                "skill": "d3nexus:python-quality-check",
                "required": True,
                "profiles": list(CANONICAL_PROFILES),
            }
        ],
    }
    manifest = {
        "schema_version": 1,
        "capabilities": {
            "coverage": {
                "command": [sys.executable, "-c", writer],
                "threshold": 0.0,
            }
        },
        "profiles": {"pr": ["coverage"]},
        "capability_cache": {
            "coverage": {"closure": ["src"], "artifacts": ["build/cov.xml"]}
        },
    }
    (quality / "check_quality.json").write_text(json.dumps(registry), encoding="utf-8")
    (quality / "python-quality.json").write_text(json.dumps(manifest), encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    return root


def test_tdpt_hp_01_cache_hit_run_reports_cached_checks_end_to_end(
    tmp_path: Path,
) -> None:
    """[TDPT-HP-01] The runner passes the cache outcome to complete_step, so a second run served from the cache reports cached_checks."""
    repo = _init_cached_coverage_repo(tmp_path / "repo")
    env = {**os.environ, "D3NEXUS_LOCK_DIR": str(tmp_path / "locks")}
    command = [
        sys.executable,
        str(VERIFY_SCRIPT),
        str(repo / ".agents" / "quality" / "check_quality.json"),
        "--profile",
        "pr",
        "--execute",
        "--host-load-max",
        "0",
        "--host-memory-gate",
        "0",
    ]
    seen: set[str] = set()
    counters: list[tuple[int, int, int]] = []
    for _ in range(2):
        proc = subprocess.run(
            command,
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        fresh = set(_read_state(repo)["runs"]) - seen
        assert len(fresh) == 1
        run = _read_run(repo, fresh.pop())
        seen.add(run["run_id"])
        assert run["status"] == "passed"
        assert run["running_checks"] == []
        counters.append(
            (run["total_checks"], run["completed_checks"], run["cached_checks"])
        )

    assert counters == [(1, 1, 0), (1, 1, 1)]


def test_tdpt_hp_02_scheduled_profile_matches_release_baseline() -> None:
    """[TDPT-HP-02] Heartbeat estimator accepts scheduled profile matching release baseline and all canonical registry profiles."""
    scheduled = _run_estimator("--quality-profile", "scheduled", "--json")
    release = _run_estimator("--quality-profile", "release", "--json")

    assert scheduled.returncode == 0, scheduled.stderr
    scheduled_payload = json.loads(scheduled.stdout)
    release_payload = json.loads(release.stdout)
    assert scheduled_payload["quality_profile"] == "scheduled"
    assert scheduled_payload["estimated_sec"] == 250
    assert scheduled_payload["estimated_sec"] == release_payload["estimated_sec"]

    for profile in CANONICAL_PROFILES:
        proc = _run_estimator("--quality-profile", profile, "--json")
        assert proc.returncode == 0, f"{profile}: {proc.stderr}"

    help_proc = subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), "--help"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert help_proc.returncode == 0, help_proc.stderr
    assert "Quality profile (pr, epic, scheduled, release)" in " ".join(
        help_proc.stdout.split()
    )


def test_tdpt_hp_02_scheduled_lease_ttl_matches_release() -> None:
    """[TDPT-HP-02] The quality run lease TTL derives scheduled from its own 245s baseline, not epic."""
    vpr = _load_verify_module()

    assert vpr._estimate_ttl_sec("scheduled") == vpr._estimate_ttl_sec("release")
    assert vpr._estimate_ttl_sec("scheduled") > vpr._estimate_ttl_sec("epic")


def _hold_stale_writer(
    vpr: Any, monkeypatch: Any
) -> tuple[threading.Event, threading.Event]:
    """Gate quality state transactions issued from the thread named stale-writer."""
    real_transaction = vpr._run_quality_state_transaction
    entered = threading.Event()
    release = threading.Event()

    def gated(start_path: Path, mutator: Callable[[dict[str, Any]], Any]) -> Any:
        if threading.current_thread().name == "stale-writer":
            entered.set()
            if not release.wait(timeout=THREAD_TIMEOUT_SEC):
                raise TimeoutError("stale writer was never released")
        return real_transaction(start_path, mutator)

    monkeypatch.setattr(vpr, "_run_quality_state_transaction", gated)
    return entered, release


def test_tdpt_st_01_out_of_order_writes_keep_counters_monotonic_through_finalize(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """[TDPT-ST-01] Multi-threaded capability lifecycle transitions and out-of-order writes keep parallel telemetry counters monotonic through finalize."""
    vpr = _load_verify_module()
    primary, worktree = _init_primary_with_worktree(tmp_path)
    planned = [
        ("p-a", "lint"),
        ("p-b", "test"),
        ("p-c", "build"),
        ("p-d", "e2e"),
    ]
    run_id = "run-tdpt-st-01"
    coord = _make_coordinator(vpr, worktree, run_id, planned)
    entered, release = _hold_stale_writer(vpr, monkeypatch)
    begin = threading.Barrier(2)

    def lifecycle(provider: str, capability: str, cached: bool) -> Callable[[], None]:
        def _run() -> None:
            begin.wait(timeout=THREAD_TIMEOUT_SEC)
            coord.start_step(provider, capability)
            coord.complete_step(
                provider, capability, status="passed", elapsed_sec=0.1, cached=cached
            )

        return _run

    _run_threads([lifecycle("p-a", "lint", False), lifecycle("p-b", "test", True)])
    coord.start_step("p-c", "build")

    stale = threading.Thread(
        name="stale-writer", target=coord.emit_heartbeat, args=("p-c", "build", 3)
    )
    stale.start()
    assert entered.wait(timeout=THREAD_TIMEOUT_SEC)

    coord.complete_step("p-c", "build", status="failed", elapsed_sec=0.2)
    coord.start_step("p-d", "e2e")
    newer = _read_run(primary, run_id)
    assert newer["completed_checks"] == 3

    release.set()
    stale.join(timeout=THREAD_TIMEOUT_SEC)
    assert not stale.is_alive()

    after_stale = _read_run(primary, run_id)
    assert after_stale["snapshot_seq"] == newer["snapshot_seq"]
    assert after_stale["completed_checks"] == 3
    assert after_stale["failed_checks"] == 1
    assert [
        (r["provider"], r["capability"]) for r in after_stale["running_checks"]
    ] == [("p-d", "e2e")]

    coord.finalize("failed")

    final = _read_run(primary, run_id)
    assert final["running_checks"] == []
    assert final["completed_checks"] == 4
    assert final["cached_checks"] == 1
    assert final["failed_checks"] == 2
    assert final["status"] == "failed"
    assert final["snapshot_seq"] > newer["snapshot_seq"]


def test_tdpt_st_01_stale_running_write_after_finalize_keeps_terminal_summary(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """[TDPT-ST-01] A stale running heartbeat landing after finalize cannot flip the run or the top-level summary back to running."""
    vpr = _load_verify_module()
    primary, worktree = _init_primary_with_worktree(tmp_path)
    run_id = "run-tdpt-st-01-final"
    coord = _make_coordinator(vpr, worktree, run_id, [("p-a", "lint")])
    entered, release = _hold_stale_writer(vpr, monkeypatch)
    coord.start_step("p-a", "lint")

    stale = threading.Thread(
        name="stale-writer", target=coord.emit_heartbeat, args=("p-a", "lint", 1)
    )
    stale.start()
    assert entered.wait(timeout=THREAD_TIMEOUT_SEC)
    coord.complete_step("p-a", "lint", status="passed", elapsed_sec=0.1)
    coord.finalize("passed")
    release.set()
    stale.join(timeout=THREAD_TIMEOUT_SEC)
    assert not stale.is_alive()

    state = _read_state(primary)
    run = state["runs"][run_id]
    assert run["status"] == "passed"
    assert run["running_checks"] == []
    assert run["completed_checks"] == 1
    assert state["status"] == "passed"
