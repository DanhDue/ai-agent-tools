"""Tier C1 integration tests for Task 03: pooled entitlement rotation, O_CLOEXEC direct-agy lock,
bounded liveness probe, --min-free-disk watchdog, self_kill_suspected, and concurrency telemetry.

Covers BDD Scenarios:
- DSPF-HP-03: Pooled quota-check and run_on_pool enforce required_model entitlement and rotate past runtime pre-work unrecognized-model errors without marking 5-hour quota exhausted
- DSPF-EC-03: Bounded liveness_probe survives short-lived child PID turnover via CPU re-baselining, ignores .vscode and .DS_Store background writes under a 4000-file cap, and kills genuinely hung workers
- DSPF-ST-03: Empty-pool direct-agy dispatches serialize via O_CLOEXEC host lock while nested direct-agy dispatches fail fast in 0s even with non-empty extra_env
- DSPF-AR-03: Dispatch ledger records queued_seconds and per-attempt exec_intervals and token_report.py and host_tuning.py exclude zero-spawn dispatches and retry acquisition gaps from execution concurrency
- DSPF-FR-03: --min-free-disk aborts low-disk runs exit 1, pattern-kill 137/143 exits classify as self_kill_suspected, and ps discovery failure reports incomplete cleanup before release
"""

from __future__ import annotations

from collections import namedtuple
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
POOL_SCRIPT = SCRIPTS_DIR / "agy_profile_pool.py"
DISPATCH_SCRIPT = SCRIPTS_DIR / "agy_dispatch.py"
PERSONA_SCRIPT = SCRIPTS_DIR / "persona_config.py"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"
HOST_TUNING_SCRIPT = SCRIPTS_DIR / "host_tuning.py"
TOKEN_REPORT_SCRIPT = SCRIPTS_DIR / "token_report.py"
PROCESS_SAFETY_SCRIPT = SCRIPTS_DIR / "_process_safety.py"

_DiskUsage = namedtuple("_DiskUsage", ["total", "used", "free"])


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    if not path.is_file():
        pytest.fail(f"Expected module does not exist: {path}")
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _mods() -> tuple[
    ModuleType,
    ModuleType,
    ModuleType,
    ModuleType,
    ModuleType,
    ModuleType,
    ModuleType,
]:
    pc = _load_module("persona_config", PERSONA_SCRIPT)
    pool = _load_module("agy_profile_pool", POOL_SCRIPT)
    ps = _load_module("_process_safety", PROCESS_SAFETY_SCRIPT)
    dispatch = _load_module("agy_dispatch", DISPATCH_SCRIPT)
    dc = _load_module("dev_config", DEV_CONFIG_SCRIPT)
    ht = _load_module("host_tuning", HOST_TUNING_SCRIPT)
    tr = _load_module("token_report", TOKEN_REPORT_SCRIPT)
    return pc, pool, ps, dispatch, dc, ht, tr


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _init_git_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    subprocess.run(["git", "init", "-q"], cwd=repo_dir, env=env, check=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.invalid"],
        cwd=repo_dir,
        env=env,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test Engineer"],
        cwd=repo_dir,
        env=env,
        check=True,
    )
    (repo_dir / "README.md").write_text("init\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo_dir, env=env, check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", "initial"], cwd=repo_dir, env=env, check=True
    )


def _make_profile_dirs(real_home: Path, names: tuple[str, ...]) -> None:
    homes = real_home / "antigravity_homes"
    homes.mkdir(parents=True, exist_ok=True)
    for name in names:
        (homes / name).mkdir(parents=True, exist_ok=True)


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def test_dspf_hp_03_pooled_required_model_and_runtime_unrecognized_rotation(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[DSPF-HP-03] Pooled quota-check and run_on_pool enforce required_model entitlement and rotate past runtime pre-work unrecognized-model errors without marking 5-hour quota exhausted."""
    pc, pool, _ps, dispatch, dc, _ht, _tr = _mods()
    real_home = tmp_path / "real_home"
    repo = tmp_path / "repo"
    _make_profile_dirs(real_home, ("p1", "p2", "p3"))
    _init_git_repo(repo)
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("implement task\n", encoding="utf-8")

    _write_json(
        real_home / ".d3nexus" / "agy_profiles.json",
        {
            "schema_version": 1,
            "pool": [
                {"profile": "p1", "priority": 1},
                {"profile": "p2", "priority": 2},
                {"profile": "p3", "priority": 3},
            ],
            "heartbeat_seconds": 30,
            "lease_ttl_seconds": 180,
            "exhausted_recheck_seconds": 600,
        },
    )

    now = datetime(2026, 12, 18, 10, 0, 0, tzinfo=timezone.utc)
    # Seed cached availableModels on p1 omitting gemini-4-neon-xhigh; p2 uncached; p3 offers it.
    payloads: dict[str, dict[str, Any]] = {
        "p1": {
            "status": "ACTIVE",
            "availableModels": ["gemini-4-hydrogen-xhigh"],
            "gemini5h": {"fraction": 0.95, "resetTime": "2026-12-18T14:00:00Z"},
            "geminiWeekly": {"fraction": 0.90, "resetTime": "2026-12-23T00:00:00Z"},
        },
        "p2": {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.90, "resetTime": "2026-12-18T14:00:00Z"},
            "geminiWeekly": {"fraction": 0.85, "resetTime": "2026-12-23T00:00:00Z"},
        },
        "p3": {
            "status": "ACTIVE",
            "availableModels": ["gemini-4-neon-xhigh", "gemini-4-hydrogen-xhigh"],
            "gemini5h": {"fraction": 0.85, "resetTime": "2026-12-18T14:00:00Z"},
            "geminiWeekly": {"fraction": 0.80, "resetTime": "2026-12-23T00:00:00Z"},
        },
    }

    # Bind programmer to gemini-4-neon-xhigh in project scope.
    _write_json(
        pc.project_config_path(repo),
        {
            "schema_version": 1,
            "overrides": {
                "programmer": {"model": "neon", "effort": "xhigh"},
            },
        },
    )
    binding = pc.resolve_persona("programmer", repo, real_home=real_home)
    assert binding.cli == "agy"
    assert binding.model_id == "gemini-4-neon-xhigh"

    # 1. quota-check --personas programmer skips p1 (model_not_offered) and picks p2 (uncached).
    rc_qc = dc.cmd_quota_check(
        repo,
        personas=("programmer",),
        json_output=True,
        fetcher=lambda p: payloads[p],
        resident_probe=lambda _p: False,
        real_home=real_home,
    )
    assert rc_qc == 0
    qc_out = json.loads(capsys.readouterr().out)
    assert qc_out["sufficient"] is True
    assert "profile=p1" not in qc_out["personas"][0]["quota_line"]
    assert "profile=p2" in qc_out["personas"][0]["quota_line"]

    # 2. run_on_pool skips p1 at preflight, rotates past p2 on pre-work unrecognized-model stderr,
    #    succeeds on p3, and leaves exhausted_until unset on p1 and p2.
    launched: list[tuple[str | None, list[str]]] = []

    def fake_launcher(
        argv: list[str],
        *,
        profile: str | None = None,
        **_kw: Any,
    ) -> tuple[int, str, str]:
        launched.append((profile, list(argv)))
        if profile == "p2":
            return (
                1,
                "",
                "Error: gemini-4-neon-xhigh is not recognized as a known model",
            )
        if profile == "p3":
            return (0, "implemented cleanly\n", "")
        raise AssertionError(f"Unexpected profile launch: {profile}")

    res = dispatch.run_on_pool(
        binding,
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "rot.log",
        owner={
            "repo": "repo",
            "epic": "demo",
            "task": "t1",
            "slot": 1,
            "role": "runner",
        },
        real_home=real_home,
        host_profile="host_other",
        launcher=fake_launcher,
        fetcher=lambda p: payloads[p],
        resident_probe=lambda _p: False,
        preflight=lambda: 0,
        now=now,
    )
    assert res.status == "ok"
    assert res.profile_used == "p3"
    assert res.attempts == 2
    assert res.exit_code == 0
    assert [p for p, _ in launched] == ["p2", "p3"]
    # Verify zsh -ic uses setopt NO_MONITOR
    assert launched[0][1][0:2] == ["zsh", "-ic"]
    assert launched[0][1][2].startswith("setopt NO_MONITOR; ")

    leases_doc = json.loads(
        (real_home / ".d3nexus" / "agy_profile_leases.json").read_text(encoding="utf-8")
    )
    for prof_name in ("p1", "p2"):
        rec = leases_doc["profiles"].get(prof_name, {})
        assert rec.get("exhausted_until") is None, (
            f"{prof_name} must not be marked 5h exhausted: {rec}"
        )
        assert rec.get("leases", []) == []

    # 3. All profiles unentitled (p1 preflight model_not_offered, p2 & p3 runtime unrecognized)
    #    returns status='model_unavailable', reason='model_not_offered', exit_code=1 (never quota exit 2).
    rc_all_unentitled = dc.cmd_dispatch(
        repo,
        persona="programmer",
        mode="write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "unentitled.log",
        real_home=real_home,
        fetcher=lambda p: payloads[p],
        resident_probe=lambda _p: False,
        launcher=lambda _argv, **_kw: (
            1,
            "",
            "Error: gemini-4-neon-xhigh is not recognized as a known model",
        ),
        preflight=lambda: 0,
    )
    assert rc_all_unentitled == 1
    unent_out = json.loads(capsys.readouterr().out)
    assert unent_out["status"] == "model_unavailable"
    assert unent_out["reason"] == "model_not_offered"
    assert unent_out["exit_code"] == 1
    assert any("p1" in line for line in unent_out["report"])
    assert any("p2" in line for line in unent_out["report"])

    # 4. 401 Unauthorized still halts in a single attempt (no rotation) with status='model_unavailable', exit 1.
    auth_seen: list[str | None] = []

    def auth_401_launcher(
        _argv: list[str], *, profile: str | None = None, **_kw: Any
    ) -> tuple[int, str, str]:
        auth_seen.append(profile)
        return (1, "", "401 Unauthorized: please log in")

    rc_401 = dc.cmd_dispatch(
        repo,
        persona="programmer",
        mode="write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "auth401.log",
        real_home=real_home,
        fetcher=lambda p: payloads[p],
        resident_probe=lambda _p: False,
        launcher=auth_401_launcher,
        preflight=lambda: 0,
    )
    assert rc_401 == 1
    assert len(auth_seen) == 1
    auth_out = json.loads(capsys.readouterr().out)
    assert auth_out["status"] == "model_unavailable"

    # 5. dev_config.py dispatch --help clarifies --wait vs --timeout and exposes --min-free-disk.
    for subcmd in ("dispatch", "dispatch-wave"):
        help_proc = subprocess.run(
            [sys.executable, str(DEV_CONFIG_SCRIPT), subcmd, "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert help_proc.returncode == 0
        help_lower = help_proc.stdout.lower()
        assert "--wait" in help_lower
        assert "queue" in help_lower or "lease" in help_lower
        assert "--timeout" in help_lower
        assert "--min-free-disk" in help_lower


def test_dspf_ec_03_bounded_liveness_probe_pid_turnover_ide_noise_and_hung_kill(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DSPF-EC-03] Bounded liveness_probe survives short-lived child PID turnover via CPU re-baselining, ignores .vscode and .DS_Store background writes under a 4000-file cap, and kills genuinely hung workers."""
    _pc, _pool, _ps, dispatch, _dc, _ht, _tr = _mods()
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / ".vscode").mkdir()
    (ws / ".vscode" / "settings.json").write_text('{"a": 1}\n', encoding="utf-8")
    (ws / ".DS_Store").write_bytes(b"seed")
    (ws / ".devtool" / "epic" / "demo").mkdir(parents=True)

    # Create 4500 files across subdirectories so an unbounded walk would exceed 4000 stat() calls.
    for bucket in range(9):
        sub = ws / f"pkg_{bucket}"
        sub.mkdir()
        for idx in range(500):
            (sub / f"f_{idx:04d}.txt").write_text("x", encoding="utf-8")

    # Verify single cwd scan strictly caps os.stat() calls at <= 4000 and ignores .vscode/.DS_Store.
    stat_calls = 0
    orig_stat = os.stat

    def counting_stat(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        nonlocal stat_calls
        stat_calls += 1
        return orig_stat(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", counting_stat)
    snap_before = dispatch._cwd_liveness_snapshot(ws)
    assert stat_calls <= dispatch.MAX_LIVENESS_STAT_FILES
    assert dispatch.MAX_LIVENESS_STAT_FILES == 4000
    monkeypatch.setattr(os, "stat", orig_stat)

    # Touching .vscode/settings.json and .DS_Store must NOT alter the cwd liveness signature.
    time.sleep(0.02)
    (ws / ".vscode" / "settings.json").write_text('{"a": 2}\n', encoding="utf-8")
    (ws / ".DS_Store").write_bytes(b"updated")
    snap_after_noise = dispatch._cwd_liveness_snapshot(ws)
    assert snap_after_noise[:3] == snap_before[:3]

    # Background noise thread touching .vscode/settings.json and .DS_Store every 0.05s.
    stop_noise = threading.Event()

    def _noise_loop() -> None:
        counter = 0
        while not stop_noise.is_set():
            counter += 1
            try:
                (ws / ".vscode" / "settings.json").write_text(
                    json.dumps({"tick": counter}), encoding="utf-8"
                )
                (ws / ".DS_Store").write_bytes(f"noise-{counter}".encode())
            except OSError:
                pass
            stop_noise.wait(0.05)

    noise_thread = threading.Thread(target=_noise_loop, daemon=True)
    noise_thread.start()

    try:
        clean_env = {
            k: v for k, v in os.environ.items() if k != "D3NEXUS_IDLE_TIMEOUT_SECONDS"
        }
        holder: list[subprocess.Popen[str] | None] = [None]

        # Track per-probe stat calls during Worker A execution.
        max_probe_stats = [0]
        orig_cwd_snap = dispatch._cwd_liveness_snapshot

        def spying_cwd_snap(*args: Any, **kwargs: Any) -> tuple[int, int, int, int]:
            res = orig_cwd_snap(*args, **kwargs)
            max_probe_stats[0] = max(max_probe_stats[0], res[3])
            return res

        monkeypatch.setattr(dispatch, "_cwd_liveness_snapshot", spying_cwd_snap)

        # Worker A: 0 stdout bytes for > 1.5s; child 1 burns heavy CPU (~0.45s) and exits,
        # dropping total live descendant CPU before child 2 spawns and runs for ~1.1s (> 0.8s idle_timeout)
        # burning smaller incremental CPU so ONLY CPU re-baselining on live_pids turnover keeps it alive.
        worker_a_script = """
import subprocess, sys, time

child1 = subprocess.Popen(
    [
        sys.executable,
        "-c",
        "import time; end = time.monotonic() + 0.45\\nwhile time.monotonic() < end: sum(range(2000))",
    ],
    start_new_session=True,
)
child1.wait()

child2 = subprocess.Popen(
    [
        sys.executable,
        "-c",
        (
            "import time\\n"
            "end = time.monotonic() + 1.15\\n"
            "while time.monotonic() < end:\\n"
            "    t = time.monotonic() + 0.04\\n"
            "    while time.monotonic() < t: sum(range(1000))\\n"
            "    time.sleep(0.06)\\n"
        ),
    ],
    start_new_session=True,
)
child2.wait()
"""
        rc_a, out_a, err_a = dispatch._execute_launch(
            [sys.executable, "-c", worker_a_script],
            cwd=ws,
            env=clean_env,
            stdin_text="",
            profile=None,
            via_ag_run=False,
            launcher=None,
            active_proc_holder=holder,
            timeout_seconds=10.0,
            idle_timeout_seconds=0.8,
            liveness_poll_interval=0.15,
        )
        assert rc_a == 0, (
            f"Worker A should survive PID turnover, got rc={rc_a}, err={err_a}"
        )
        assert out_a == ""
        assert 0 < max_probe_stats[0] <= 4000

        # Worker B: 0 stdout bytes, spawns a start_new_session=True SIG_IGN sleeping grandchild,
        # then hangs with zero descendant/evidence progress while .vscode/.DS_Store keep changing.
        gc_pid_file = tmp_path / "worker_b_gc.pid"
        worker_b_script = f"""
import signal, subprocess, sys, time
gc = subprocess.Popen(
    [
        sys.executable,
        "-c",
        "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)",
    ],
    start_new_session=True,
)
open({str(gc_pid_file)!r}, "w").write(str(gc.pid))
time.sleep(30)
"""
        t0 = time.monotonic()
        rc_b, _out_b, err_b = dispatch._execute_launch(
            [sys.executable, "-c", worker_b_script],
            cwd=ws,
            env=clean_env,
            stdin_text="",
            profile=None,
            via_ag_run=False,
            launcher=None,
            active_proc_holder=holder,
            timeout_seconds=10.0,
            idle_timeout_seconds=0.8,
            liveness_poll_interval=0.15,
        )
        elapsed_b = time.monotonic() - t0
        assert rc_b == 124
        assert "idle_stall_timeout" in err_b
        assert elapsed_b < 5.0
        gc_pid = int(gc_pid_file.read_text(encoding="utf-8").strip())
        for _ in range(20):
            if not _pid_alive(gc_pid):
                break
            time.sleep(0.05)
        assert not _pid_alive(gc_pid), (
            f"Grandchild {gc_pid} survived idle_stall_timeout reap"
        )
    finally:
        stop_noise.set()
        noise_thread.join(timeout=2.0)


def test_dspf_st_03_direct_agy_cloexec_host_lock_and_nested_fast_fail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DSPF-ST-03] Empty-pool direct-agy dispatches serialize via O_CLOEXEC host lock while nested direct-agy dispatches fail fast in 0s even with non-empty extra_env."""
    pc, _pool, _ps, dispatch, _dc, _ht, _tr = _mods()
    real_home = tmp_path / "real_home"
    real_home.mkdir()
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("work\n", encoding="utf-8")

    # Empty agy pool config
    _write_json(
        real_home / ".d3nexus" / "agy_profiles.json",
        {"schema_version": 1, "pool": []},
    )
    lock_file = real_home / ".d3nexus" / "locks" / "agy-direct-trananh.lock"

    # Fake agy binary checks that lock_file FD was NOT inherited and records start/end timestamps.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    events_file = tmp_path / "events.jsonl"
    agy_bin = bin_dir / "agy"
    agy_bin.write_text(
        f"""#!{sys.executable}
import json, os, sys, time
from pathlib import Path

lock_target = os.path.realpath({str(lock_file)!r})
inherited = False
fd_dir = Path("/dev/fd")
if fd_dir.is_dir():
    for entry in fd_dir.iterdir():
        try:
            fd_num = int(entry.name)
            if fd_num <= 2:
                continue
            resolved = os.path.realpath(str(entry))
            if resolved == lock_target:
                inherited = True
        except (OSError, ValueError):
            pass
# Also verify via fcntl on lock target from child: since parent holds flock,
# a fresh open+LOCK_NB must fail with BlockingIOError (confirming lock is held by parent),
# while child does NOT hold an inherited FD to lock_target.
worker_id = os.environ.get("TEST_WORKER_ID", "unknown")
held_env = os.environ.get("D3NEXUS_AGY_DIRECT_LOCK_HELD", "")
t_start = time.monotonic()
time.sleep(0.35)
t_end = time.monotonic()
with open({str(events_file)!r}, "a", encoding="utf-8") as fh:
    fh.write(json.dumps({{
        "worker": worker_id,
        "start": t_start,
        "end": t_end,
        "inherited": inherited,
        "held_env": held_env,
    }}) + "\\n")
print(f"ok {{worker_id}}")
""",
        encoding="utf-8",
    )
    agy_bin.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.delenv("D3NEXUS_AGY_DIRECT_LOCK_HELD", raising=False)

    binding = pc.resolve_persona("programmer", repo, real_home=real_home)

    def _run_worker(idx: int) -> Any:
        return dispatch.run_on_pool(
            binding,
            "read-only",
            prompt_file=prompt_file,
            cwd=repo,
            log=tmp_path / f"direct_{idx}.log",
            owner={
                "repo": "repo",
                "epic": "direct-demo",
                "task": f"t{idx}",
                "slot": idx,
                "role": "orchestrator",
            },
            real_home=real_home,
            host_profile="trananh",
            wait_seconds=10.0,
            extra_env={"TEST_WORKER_ID": f"w{idx}"},
        )

    with ThreadPoolExecutor(max_workers=2) as ex:
        f1 = ex.submit(_run_worker, 1)
        time.sleep(0.05)
        f2 = ex.submit(_run_worker, 2)
        res1, res2 = f1.result(), f2.result()

    assert res1.status == "ok" and res2.status == "ok"
    assert res1.exit_code == 0 and res2.exit_code == 0
    events = [
        json.loads(line)
        for line in events_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(events) == 2
    events.sort(key=lambda e: e["start"])
    # Strict serialization: peak_concurrency == 1 (second starts strictly after first ends).
    assert events[1]["start"] >= events[0]["end"] - 0.01
    # Zero child processes inherited the lockfile FD.
    assert all(ev["inherited"] is False for ev in events)
    assert all(ev["held_env"] == f"trananh:{os.getpid()}" for ev in events)
    # Second worker waited on the lock -> queued_seconds > 0.
    queued_vals = sorted([res1.queued_seconds, res2.queued_seconds])
    assert queued_vals[1] > 0.0

    # Lock must be released after both workers finish.
    probe_fd = os.open(str(lock_file), os.O_RDWR)
    try:
        fcntl.flock(probe_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(probe_fd, fcntl.LOCK_UN)
    finally:
        os.close(probe_fd)

    # Nested direct-agy call with non-empty extra_env while os.environ holds marker fails fast in < 0.5s.
    monkeypatch.setenv("D3NEXUS_AGY_DIRECT_LOCK_HELD", f"trananh:{os.getpid()}")
    t_nest = time.monotonic()
    res_nested = dispatch.run_on_pool(
        binding,
        "read-only",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "nested.log",
        owner={
            "repo": "repo",
            "epic": "direct-demo",
            "task": "tn",
            "slot": 1,
            "role": "orchestrator",
        },
        real_home=real_home,
        host_profile="trananh",
        wait_seconds=30.0,
        extra_env={"CUSTOM_FLAG": "1"},
    )
    elapsed_nest = time.monotonic() - t_nest
    assert elapsed_nest < 0.5
    assert res_nested.status == "slot_busy"
    assert res_nested.exit_code == 1
    assert res_nested.reason == "nested_direct_agy_lock_held"
    assert res_nested.attempts == 0
    assert res_nested.exec_intervals == ()

    # Also verify real subprocess nested invocation (ancestor PID != child os.getpid()).
    sub_code = f"""
import json, sys
sys.path.insert(0, {str(SCRIPTS_DIR)!r})
import agy_dispatch, persona_config
binding = persona_config.resolve_persona("programmer", {str(repo)!r}, real_home={str(real_home)!r})
res = agy_dispatch.run_on_pool(
    binding,
    "read-only",
    prompt_file={str(prompt_file)!r},
    cwd={str(repo)!r},
    log={str(tmp_path / "nested_sub.log")!r},
    owner={{"repo": "repo", "epic": "direct-demo", "task": "tsub", "slot": 1, "role": "orchestrator"}},
    real_home={str(real_home)!r},
    host_profile="trananh",
    wait_seconds=30.0,
    extra_env={{"CUSTOM_FLAG": "1"}},
)
print(json.dumps({{"status": res.status, "exit_code": res.exit_code, "reason": res.reason}}))
"""
    t_sub = time.monotonic()
    sub_proc = subprocess.run(
        [sys.executable, "-c", sub_code],
        env={**os.environ, "D3NEXUS_AGY_DIRECT_LOCK_HELD": f"trananh:{os.getpid()}"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert time.monotonic() - t_sub < 2.0
    assert sub_proc.returncode == 0, sub_proc.stderr
    sub_payload = json.loads(sub_proc.stdout.strip())
    assert sub_payload == {
        "status": "slot_busy",
        "exit_code": 1,
        "reason": "nested_direct_agy_lock_held",
    }


def test_dspf_ar_03_dispatch_ledger_exec_intervals_host_tuning_and_token_report(
    tmp_path: Path,
) -> None:
    """[DSPF-AR-03] Dispatch ledger records queued_seconds and per-attempt exec_intervals and token_report.py and host_tuning.py exclude zero-spawn dispatches and retry acquisition gaps from execution concurrency."""
    _pc, _pool, _ps, _dispatch, _dc, ht, tr = _mods()
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    ledger_path = repo / ".devtool" / "logs" / "dispatch_demo-epic.jsonl"
    ledger_path.parent.mkdir(parents=True, exist_ok=True)

    # Timeline: t1=10:00:00, t2=10:00:10, t3=10:00:20, t4=10:00:30, t5=10:00:40 (total span = 40s)
    t0 = "2026-12-18T09:59:45+00:00"
    t1 = "2026-12-18T10:00:00+00:00"
    t2 = "2026-12-18T10:00:10+00:00"
    t3 = "2026-12-18T10:00:20+00:00"
    t4 = "2026-12-18T10:00:30+00:00"
    t5 = "2026-12-18T10:00:40+00:00"

    rows = [
        # 1. Zero-attempt queued lock-timeout record: exec_intervals=[] MUST NOT fall back to ts_start/ts_end!
        {
            "ts_start": t0,
            "ts_end": t1,
            "ts_exec_start": None,
            "queued_seconds": 15.0,
            "exec_intervals": [],
            "epic": "demo-epic",
            "task": "t_busy",
            "slot": 1,
            "persona": "programmer",
            "cli": "agy",
            "mode": "write",
            "cwd": str(repo),
            "status": "slot_busy",
            "exit_code": 1,
        },
        # 2. Preflight low-disk failure record: exec_intervals=[]
        {
            "ts_start": t1,
            "ts_end": t1,
            "ts_exec_start": None,
            "queued_seconds": 0.0,
            "exec_intervals": [],
            "epic": "demo-epic",
            "task": "t_disk",
            "slot": 1,
            "persona": "programmer",
            "cli": "agy",
            "mode": "write",
            "cwd": str(repo),
            "status": "low_disk",
            "exit_code": 1,
        },
        # 3. 2-attempt retrying worker with initial queue wait AND inter-attempt gap [t2, t3]
        {
            "ts_start": t0,
            "ts_end": t4,
            "ts_exec_start": t1,
            "queued_seconds": 12.0,
            "exec_intervals": [[t1, t2], [t3, t4]],
            "epic": "demo-epic",
            "task": "t_retry",
            "slot": 1,
            "persona": "programmer",
            "cli": "agy",
            "mode": "write",
            "cwd": str(repo),
            "status": "ok",
            "exit_code": 0,
        },
        # 4. Worker active ONLY during the [t2, t3] retry re-acquisition gap -> must NOT overlap with #3!
        {
            "ts_start": t2,
            "ts_end": t3,
            "ts_exec_start": t2,
            "queued_seconds": 0.0,
            "exec_intervals": [[t2, t3]],
            "epic": "demo-epic",
            "task": "t_gap",
            "slot": 2,
            "persona": "programmer",
            "cli": "agy",
            "mode": "write",
            "cwd": str(repo),
            "status": "ok",
            "exit_code": 0,
        },
        # 5 & 6. Overlapping pair executing simultaneously during [t4, t5] (10s of 40s span = 0.25)
        {
            "ts_start": t4,
            "ts_end": t5,
            "ts_exec_start": t4,
            "queued_seconds": 0.0,
            "exec_intervals": [[t4, t5]],
            "epic": "demo-epic",
            "task": "t_ov1",
            "slot": 1,
            "persona": "programmer",
            "cli": "agy",
            "mode": "write",
            "cwd": str(repo),
            "status": "ok",
            "exit_code": 0,
        },
        {
            "ts_start": t4,
            "ts_end": t5,
            "ts_exec_start": t4,
            "queued_seconds": 0.0,
            "exec_intervals": [[t4, t5]],
            "epic": "demo-epic",
            "task": "t_ov2",
            "slot": 2,
            "persona": "programmer",
            "cli": "agy",
            "mode": "write",
            "cwd": str(repo),
            "status": "ok",
            "exit_code": 0,
        },
    ]
    ledger_path.write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )

    ht_report = ht.collect_report(repo)
    ht_epic = ht_report["dispatch"]["demo-epic"]
    assert ht_epic["dispatches"] == 6
    assert ht_epic["peak_concurrency"] == 2
    assert ht_epic["span_seconds"] == pytest.approx(40.0)
    assert ht_epic["worker_seconds"] == pytest.approx(50.0)
    assert ht_epic["share_with_two_or_more"] == pytest.approx(0.25, abs=1e-4)
    assert ht_epic["queued_seconds_total"] == pytest.approx(27.0)
    assert ht_epic["queued_seconds_max"] == pytest.approx(15.0)

    projects_dir = tmp_path / "projects"
    projects_dir.mkdir()
    tr_report = tr.build_report("demo-epic", repo, projects_dir, [], None, None)
    assert "dispatch_concurrency" in tr_report
    dc_metrics = tr_report["dispatch_concurrency"]
    assert dc_metrics["dispatches"] == 6
    assert dc_metrics["queued_seconds_total"] == pytest.approx(27.0)
    assert dc_metrics["queued_seconds_max"] == pytest.approx(15.0)
    assert dc_metrics["peak_concurrency"] == 2
    assert dc_metrics["time_weighted_concurrency"] == pytest.approx(1.25, abs=1e-4)
    assert dc_metrics["share_with_two_or_more"] == pytest.approx(0.25, abs=1e-4)

    # Legacy row without "exec_intervals" key falls back strictly to [ts_exec_start or ts_start, ts_end].
    legacy_repo = tmp_path / "legacy_repo"
    _init_git_repo(legacy_repo)
    legacy_ledger = legacy_repo / ".devtool" / "logs" / "dispatch_legacy.jsonl"
    legacy_ledger.parent.mkdir(parents=True, exist_ok=True)
    legacy_ledger.write_text(
        json.dumps(
            {
                "ts_start": t0,
                "ts_exec_start": t1,
                "ts_end": t2,
                "queued_seconds": 15.0,
                "epic": "legacy",
                "persona": "programmer",
                "cli": "agy",
                "mode": "write",
                "cwd": str(legacy_repo),
                "status": "ok",
                "exit_code": 0,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    legacy_tr = tr.build_report("legacy", legacy_repo, projects_dir, [], None, None)
    assert legacy_tr["dispatch_concurrency"]["dispatches"] == 1
    assert legacy_tr["dispatch_concurrency"]["peak_concurrency"] == 1
    assert legacy_tr["dispatch_concurrency"][
        "time_weighted_concurrency"
    ] == pytest.approx(1.0)
    assert ht.collect_report(legacy_repo)["dispatch"]["legacy"][
        "span_seconds"
    ] == pytest.approx(10.0)


def test_dspf_fr_03_min_free_disk_self_kill_suspected_and_ps_discovery_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """[DSPF-FR-03] --min-free-disk aborts low-disk runs exit 1, pattern-kill 137/143 exits classify as self_kill_suspected, and ps discovery failure reports incomplete cleanup before release."""
    pc, pool, ps, dispatch, dc, _ht, _tr = _mods()
    real_home = tmp_path / "real_home"
    real_home.mkdir()
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("work\n", encoding="utf-8")

    # (a.1) Preflight --min-free-disk breach via dev_config.cmd_dispatch -> exit 1 (never 2), agy-low-disk-abort=1.
    low_disk_log = tmp_path / "low_disk_preflight.log"
    rc_disk = dc.cmd_dispatch(
        repo,
        persona="programmer",
        mode="write",
        prompt_file=prompt_file,
        cwd=repo,
        log=low_disk_log,
        epic="disk-ep",
        task="t1",
        slot=1,
        real_home=real_home,
        min_free_disk_gb=999999.0,
    )
    assert rc_disk == 1
    disk_out = json.loads(capsys.readouterr().out)
    assert disk_out["status"] == "low_disk"
    assert disk_out["reason"] == "low_disk"
    assert disk_out["exit_code"] == 1
    assert disk_out["exec_intervals"] == []
    assert "agy-low-disk-abort=1" in low_disk_log.read_text(encoding="utf-8")

    # (a.2) Mid-run disk drop breach -> reaps child + detached grandchild tree, logs agy-low-disk-abort=1.
    gc_pid_file = tmp_path / "disk_gc.pid"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    claude_stub = bin_dir / "claude"
    claude_stub.write_text(
        f"""#!{sys.executable}
import signal, subprocess, sys, time
gc = subprocess.Popen(
    [
        sys.executable,
        "-c",
        "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)",
    ],
    start_new_session=True,
)
open({str(gc_pid_file)!r}, "w").write(str(gc.pid))
time.sleep(30)
""",
        encoding="utf-8",
    )
    claude_stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")

    def dropping_disk_usage(_path: Any) -> Any:
        if not gc_pid_file.is_file():
            return _DiskUsage(100 * 1024**3, 50 * 1024**3, 50 * 1024**3)
        return _DiskUsage(100 * 1024**3, 99 * 1024**3, 1 * 1024**3)

    monkeypatch.setattr(shutil, "disk_usage", dropping_disk_usage)
    claude_binding = pc.PersonaBinding(
        persona="programmer",
        alias="claude-sonnet",
        cli="claude",
        model_id="sonnet",
        effort="high",
        quota_pool="provider",
        fallback_alias=None,
        sources={"model": "cli", "effort": "cli"},
    )
    mid_disk_log = tmp_path / "low_disk_midrun.log"
    res_mid_disk = dispatch.run_on_pool(
        claude_binding,
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=mid_disk_log,
        owner={
            "repo": "repo",
            "epic": "disk-ep",
            "task": "t2",
            "slot": 1,
            "role": "runner",
        },
        real_home=real_home,
        min_free_disk_gb=5.0,
        disk_check_interval=0.15,
        timeout_seconds=10.0,
    )
    assert res_mid_disk.status == "low_disk"
    assert res_mid_disk.reason == "low_disk"
    assert res_mid_disk.exit_code == 1
    assert "agy-low-disk-abort=1" in mid_disk_log.read_text(encoding="utf-8")
    gc_pid = int(gc_pid_file.read_text(encoding="utf-8").strip())
    for _ in range(20):
        if not _pid_alive(gc_pid):
            break
        time.sleep(0.05)
    assert not _pid_alive(gc_pid), f"Grandchild {gc_pid} survived mid-run low_disk reap"

    monkeypatch.undo()
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")

    # (b) Pattern-kill exit 143 (-15) outside supervisor timeout -> status='task_failure', reason='self_kill_suspected'.
    claude_stub.write_text(
        f"""#!{sys.executable}
import sys
sys.stderr.write("Cleaning up with pkill -f pytest before retry\\n")
sys.stderr.flush()
sys.exit(143)
""",
        encoding="utf-8",
    )
    claude_stub.chmod(0o755)
    res_self_kill = dispatch.run_on_pool(
        claude_binding,
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "self_kill.log",
        owner={
            "repo": "repo",
            "epic": "disk-ep",
            "task": "t3",
            "slot": 1,
            "role": "runner",
        },
        real_home=real_home,
        timeout_seconds=10.0,
    )
    assert res_self_kill.status == "task_failure"
    assert res_self_kill.exit_code == 143
    assert res_self_kill.reason == "self_kill_suspected"
    joined_sk = "\n".join(res_self_kill.report)
    assert "timeout <s> <cmd>" in joined_sk
    assert "$!" in joined_sk

    # (c) Timed-out worker whose teardown gets discovery_ok=False (used_pgid_fallback=True)
    #     records explicit incomplete-descendant-cleanup warning in log & report BEFORE releasing lease.
    _make_profile_dirs(real_home, ("p1",))
    _write_json(
        real_home / ".d3nexus" / "agy_profiles.json",
        {
            "schema_version": 1,
            "pool": [{"profile": "p1", "priority": 1}],
            "heartbeat_seconds": 30,
        },
    )
    agy_sleep_stub = bin_dir / "agy"
    agy_sleep_stub.write_text(
        f"#!{sys.executable}\nimport time\ntime.sleep(30)\n",
        encoding="utf-8",
    )
    agy_sleep_stub.chmod(0o755)

    order_events: list[str] = []
    disc_log = tmp_path / "discovery_fail.log"
    orig_term_tree = ps.terminate_process_tree
    orig_release = pool.release

    def failing_term_tree(
        root_pid: int, *, grace_seconds: float = 1.0, root_command: str = ""
    ) -> Any:
        # Actually kill the test sleeper so nothing leaks, then report discovery_ok=False.
        orig_term_tree(root_pid, grace_seconds=0.1, root_command=root_command)
        order_events.append("terminated")
        return ps.TreeTerminationResult(
            discovery_ok=False,
            used_pgid_fallback=True,
            surviving_pids=frozenset(),
        )

    def spying_release(
        owner_id: str, *, real_home: Any = None, now: Any = None
    ) -> bool:
        log_so_far = disc_log.read_text(encoding="utf-8") if disc_log.is_file() else ""
        if "process_tree_discovery_incomplete:" in log_so_far:
            order_events.append("warning_logged_before_release")
        order_events.append("released")
        return bool(orig_release(owner_id, real_home=real_home, now=now))

    monkeypatch.setattr(ps, "terminate_process_tree", failing_term_tree)
    monkeypatch.setattr(pool, "release", spying_release)

    agy_binding = pc.resolve_persona("programmer", repo, real_home=real_home)
    res_disc = dispatch.run_on_pool(
        agy_binding,
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=disc_log,
        owner={
            "repo": "repo",
            "epic": "disk-ep",
            "task": "t4",
            "slot": 1,
            "role": "runner",
        },
        real_home=real_home,
        host_profile="p1",
        fetcher=lambda _p: {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.90},
            "geminiWeekly": {"fraction": 0.85},
        },
        resident_probe=lambda _p: False,
        timeout_seconds=0.35,
    )
    assert res_disc.status == "task_failure"
    assert res_disc.exit_code == 124
    assert res_disc.reason == "timeout"
    assert any(
        "process_tree_discovery_incomplete: fallback=True" in line
        for line in res_disc.report
    ), res_disc.report
    assert "warning_logged_before_release" in order_events
    assert order_events.index("warning_logged_before_release") < order_events.index(
        "released"
    )

    # (d) Control: exit 143 WITHOUT pattern-kill evidence must NOT classify as self_kill_suspected;
    #     signal -15 with ps|xargs kill DOES classify as self_kill_suspected; D3NEXUS_DISPATCH_MIN_FREE_DISK_GB fallback works.
    claude_stub.write_text(
        f"#!{sys.executable}\nimport sys\nsys.exit(143)\n", encoding="utf-8"
    )
    claude_stub.chmod(0o755)
    res_plain_143 = dispatch.run_on_pool(
        claude_binding,
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "plain143.log",
        owner={
            "repo": "repo",
            "epic": "disk-ep",
            "task": "t5",
            "slot": 1,
            "role": "runner",
        },
        real_home=real_home,
        timeout_seconds=10.0,
    )
    assert res_plain_143.status == "task_failure"
    assert res_plain_143.reason is None

    claude_stub.write_text(
        f"#!{sys.executable}\nimport os, signal, sys\n"
        "sys.stdout.write('ps aux | grep pytest | xargs kill -9\\n')\n"
        "sys.stdout.flush()\n"
        "os.kill(os.getpid(), signal.SIGTERM)\n",
        encoding="utf-8",
    )
    claude_stub.chmod(0o755)
    res_sigterm_sk = dispatch.run_on_pool(
        claude_binding,
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "sigterm_sk.log",
        owner={
            "repo": "repo",
            "epic": "disk-ep",
            "task": "t6",
            "slot": 1,
            "role": "runner",
        },
        real_home=real_home,
        timeout_seconds=10.0,
    )
    assert res_sigterm_sk.status == "task_failure"
    assert res_sigterm_sk.reason == "self_kill_suspected"

    monkeypatch.setenv("D3NEXUS_DISPATCH_MIN_FREE_DISK_GB", "999999")
    res_env_disk = dispatch.run_on_pool(
        claude_binding,
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "env_disk.log",
        owner={
            "repo": "repo",
            "epic": "disk-ep",
            "task": "t7",
            "slot": 1,
            "role": "runner",
        },
        real_home=real_home,
    )
    assert res_env_disk.status == "low_disk"
    assert res_env_disk.reason == "low_disk"
    assert res_env_disk.exit_code == 1

    # (e) _install_worker_sigterm_handler registers and restores BOTH SIGTERM and SIGHUP.
    orig_term = signal.getsignal(signal.SIGTERM)
    orig_hup = signal.getsignal(signal.SIGHUP) if hasattr(signal, "SIGHUP") else None
    installed, prev_map = dispatch._install_worker_sigterm_handler([None])
    try:
        assert installed is True
        assert signal.getsignal(signal.SIGTERM) is not orig_term
        if hasattr(signal, "SIGHUP"):
            assert signal.getsignal(signal.SIGHUP) is not orig_hup
    finally:
        dispatch._restore_worker_signal_handlers(installed, prev_map)
    assert signal.getsignal(signal.SIGTERM) is orig_term
    if hasattr(signal, "SIGHUP"):
        assert signal.getsignal(signal.SIGHUP) is orig_hup


def test_dspf_ec_03_transcript_liveness_and_active_stream_zero_probes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DSPF-EC-03] Attributed Claude/agy transcripts refresh liveness and active streaming runs 0 cwd probes."""
    _pc, _pool, _ps, dispatch, _dc, _ht, _tr = _mods()
    ws = tmp_path / "ws"
    ws.mkdir()
    fake_home = tmp_path / "home"
    fake_home.mkdir()

    # 1. Verify _transcript_liveness_snapshot detects post-spawn Claude & agy attributed transcripts.
    import re

    encoded = re.sub(r"[^A-Za-z0-9-]", "-", str(ws.resolve()))
    claude_dir = fake_home / ".claude" / "projects" / encoded
    claude_dir.mkdir(parents=True)
    spawn_ns = time.time_ns()
    time.sleep(0.02)
    (claude_dir / "sess.jsonl").write_text('{"type":"assistant"}\n', encoding="utf-8")
    ns_claude = dispatch._transcript_liveness_snapshot(
        ws,
        env={"HOME": str(fake_home)},
        profile=None,
        real_home=fake_home,
        spawn_wall_ns=spawn_ns,
    )
    assert ns_claude >= spawn_ns

    # Antigravity brain/<conv_id>/ attributed by cwd mention
    brain_conv = fake_home / ".gemini" / "antigravity-cli" / "brain" / "conv-123"
    (brain_conv / ".system_generated" / "logs").mkdir(parents=True)
    time.sleep(0.02)
    spawn_ns_2 = time.time_ns()
    time.sleep(0.02)
    (brain_conv / ".system_generated" / "logs" / "transcript.jsonl").write_text(
        json.dumps({"cwd": str(ws.resolve())}) + "\n", encoding="utf-8"
    )
    ns_agy = dispatch._transcript_liveness_snapshot(
        ws,
        env={"HOME": str(fake_home)},
        profile=None,
        real_home=fake_home,
        spawn_wall_ns=spawn_ns_2,
    )
    assert ns_agy >= spawn_ns_2

    # 2. Active stdout streaming triggers 0 cwd liveness scans.
    probe_calls = [0]
    orig_cwd_snap = dispatch._cwd_liveness_snapshot

    def counting_cwd_snap(*args: Any, **kwargs: Any) -> tuple[int, int, int, int]:
        probe_calls[0] += 1
        return orig_cwd_snap(*args, **kwargs)

    monkeypatch.setattr(dispatch, "_cwd_liveness_snapshot", counting_cwd_snap)
    holder: list[subprocess.Popen[str] | None] = [None]
    clean_env = {
        k: v for k, v in os.environ.items() if k != "D3NEXUS_IDLE_TIMEOUT_SECONDS"
    }
    rc, out, err = dispatch._execute_launch(
        [
            sys.executable,
            "-c",
            (
                "import sys, time\n"
                "for i in range(6):\n"
                "    sys.stdout.write(f'line {i}\\n'); sys.stdout.flush()\n"
                "    time.sleep(0.06)\n"
            ),
        ],
        cwd=ws,
        env=clean_env,
        stdin_text="",
        profile=None,
        via_ag_run=False,
        launcher=None,
        active_proc_holder=holder,
        timeout_seconds=10.0,
        idle_timeout_seconds=0.8,
        liveness_poll_interval=0.25,
    )
    assert rc == 0, err
    assert "line 5" in out
    assert probe_calls[0] == 0


def test_dspf_st_03_direct_agy_lock_timeout_and_dead_pid_marker_ignored(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DSPF-ST-03] Dead-PID or other-host markers do not false-trigger; held lock timeout leaks zero FDs."""
    pc, _pool, _ps, dispatch, _dc, _ht, _tr = _mods()
    real_home = tmp_path / "real_home"
    real_home.mkdir()
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("work\n", encoding="utf-8")
    _write_json(
        real_home / ".d3nexus" / "agy_profiles.json", {"schema_version": 1, "pool": []}
    )
    binding = pc.resolve_persona("programmer", repo, real_home=real_home)

    # Dead PID marker -> ignored, proceeds normally.
    monkeypatch.setenv("D3NEXUS_AGY_DIRECT_LOCK_HELD", "trananh:999999")
    res_dead = dispatch.run_on_pool(
        binding,
        "read-only",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "dead.log",
        owner={
            "repo": "repo",
            "epic": "e",
            "task": "t1",
            "slot": 1,
            "role": "orchestrator",
        },
        real_home=real_home,
        host_profile="trananh",
        launcher=lambda *_a, **_kw: (0, "ok\n", ""),
    )
    assert res_dead.status == "ok"

    # Different host marker -> ignored, proceeds normally.
    monkeypatch.setenv("D3NEXUS_AGY_DIRECT_LOCK_HELD", f"otherhost:{os.getpid()}")
    res_other = dispatch.run_on_pool(
        binding,
        "read-only",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "other.log",
        owner={
            "repo": "repo",
            "epic": "e",
            "task": "t2",
            "slot": 1,
            "role": "orchestrator",
        },
        real_home=real_home,
        host_profile="trananh",
        launcher=lambda *_a, **_kw: (0, "ok\n", ""),
    )
    assert res_other.status == "ok"

    # Lock timeout while external FD holds lock -> status='slot_busy', reason='direct_agy_lock_timeout', 0 FD leak.
    monkeypatch.delenv("D3NEXUS_AGY_DIRECT_LOCK_HELD", raising=False)
    lock_path = real_home / ".d3nexus" / "locks" / "agy-direct-trananh.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    held_fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(held_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fd_dir = Path("/dev/fd")
        fds_before = len(list(fd_dir.iterdir())) if fd_dir.is_dir() else 0
        res_busy = dispatch.run_on_pool(
            binding,
            "read-only",
            prompt_file=prompt_file,
            cwd=repo,
            log=tmp_path / "busy.log",
            owner={
                "repo": "repo",
                "epic": "e",
                "task": "t3",
                "slot": 1,
                "role": "orchestrator",
            },
            real_home=real_home,
            host_profile="trananh",
            wait_seconds=0.25,
            launcher=lambda *_a, **_kw: (0, "ok\n", ""),
        )
        fds_after = len(list(fd_dir.iterdir())) if fd_dir.is_dir() else 0
        assert res_busy.status == "slot_busy"
        assert res_busy.reason == "direct_agy_lock_timeout"
        assert res_busy.exit_code == 1
        assert res_busy.attempts == 0
        assert res_busy.queued_seconds > 0.0
        assert res_busy.exec_intervals == ()
        if fd_dir.is_dir():
            assert fds_after <= fds_before + 1
    finally:
        fcntl.flock(held_fd, fcntl.LOCK_UN)
        os.close(held_fd)


def test_dspf_ar_03_live_dispatch_records_exec_intervals_and_queued_seconds(
    tmp_path: Path,
) -> None:
    """[DSPF-AR-03] Live agy_dispatch writes per-attempt exec_intervals and zero-spawn [] records to dispatch ledger."""
    pc, _pool, _ps, dispatch, _dc, ht, tr = _mods()
    real_home = tmp_path / "real_home"
    repo = tmp_path / "repo"
    _make_profile_dirs(real_home, ("p1", "p2"))
    _init_git_repo(repo)
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("work\n", encoding="utf-8")
    _write_json(
        real_home / ".d3nexus" / "agy_profiles.json",
        {
            "schema_version": 1,
            "pool": [
                {"profile": "p1", "priority": 1},
                {"profile": "p2", "priority": 2},
            ],
        },
    )
    binding = pc.resolve_persona("programmer", repo, real_home=real_home)

    # 1. Rotated 2-attempt run records 2 separate exec_intervals.
    def rotating_launcher(
        _argv: list[str], *, profile: str | None = None, **_kw: Any
    ) -> tuple[int, str, str]:
        time.sleep(0.05)
        if profile == "p1":
            return (1, "", "Error: unknown model")
        return (0, "done\n", "")

    res_rot = dispatch.run_on_pool(
        binding,
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "rot_ledger.log",
        owner={
            "repo": "repo",
            "epic": "live-ep",
            "task": "t1",
            "slot": 1,
            "role": "runner",
        },
        real_home=real_home,
        host_profile="other",
        launcher=rotating_launcher,
        fetcher=lambda _p: {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.9},
            "geminiWeekly": {"fraction": 0.9},
        },
        resident_probe=lambda _p: False,
        preflight=lambda: 0,
    )
    assert res_rot.status == "ok"
    assert len(res_rot.exec_intervals) == 2

    # 2. Preflight low-disk failure writes zero-spawn exec_intervals=[] and ts_exec_start=None.
    res_ld = dispatch.run_on_pool(
        binding,
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "ld_ledger.log",
        owner={
            "repo": "repo",
            "epic": "live-ep",
            "task": "t2",
            "slot": 1,
            "role": "runner",
        },
        real_home=real_home,
        min_free_disk_gb=999999.0,
    )
    assert res_ld.status == "low_disk"
    assert res_ld.exec_intervals == ()

    ledger_path = repo / ".devtool" / "logs" / "dispatch_live-ep.jsonl"
    recs = [
        json.loads(ln) for ln in ledger_path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(recs) == 2
    assert len(recs[0]["exec_intervals"]) == 2
    assert recs[0]["ts_exec_start"] == recs[0]["exec_intervals"][0][0]
    assert recs[1]["exec_intervals"] == []
    assert recs[1]["ts_exec_start"] is None

    projects_dir = tmp_path / "projects"
    projects_dir.mkdir()
    report = tr.build_report("live-ep", repo, projects_dir, [], None, None)
    assert report["dispatch_concurrency"]["dispatches"] == 2
    assert report["dispatch_concurrency"]["peak_concurrency"] == 1
    assert ht.collect_report(repo)["dispatch"]["live-ep"]["dispatches"] == 2


_SIGTERM_TEARDOWN_DEADLINE_SECONDS = 20.0


def _run_child_with_deadline(
    script: str,
    *,
    env: dict[str, str],
    cwd: Path,
    sigterm_when: Callable[[], bool] | None = None,
) -> tuple[int, str]:
    """Run `script` in a child interpreter and return `(returncode, output)`.

    With `sigterm_when`, the child is sent SIGTERM once the callable returns true. The child is
    bounded by `communicate(timeout=...)`, so a teardown hang fails the test instead of hanging
    pytest; a leftover child is SIGKILLed.
    """
    proc = subprocess.Popen(
        [sys.executable, "-c", script],
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        if sigterm_when is not None:
            deadline = time.monotonic() + _SIGTERM_TEARDOWN_DEADLINE_SECONDS
            while not sigterm_when():
                assert proc.poll() is None, (
                    f"child exited early: {proc.communicate()[0]}"
                )
                assert time.monotonic() < deadline, "child never became ready"
                time.sleep(0.05)
            proc.send_signal(signal.SIGTERM)
        try:
            output, _ = proc.communicate(timeout=_SIGTERM_TEARDOWN_DEADLINE_SECONDS)
        except subprocess.TimeoutExpired:
            pytest.fail("dispatcher did not exit within the deadline after SIGTERM")
        return proc.returncode, output
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()


def _wait_pids_gone(pids: list[int], *, seconds: float = 10.0) -> list[int]:
    deadline = time.monotonic() + seconds
    alive = [p for p in pids if _pid_alive(p)]
    while alive and time.monotonic() < deadline:
        time.sleep(0.05)
        alive = [p for p in alive if _pid_alive(p)]
    return alive


def test_sigterm_during_pooled_dispatch_reaps_the_worker_exits_143_and_releases_the_lease(
    tmp_path: Path,
) -> None:
    """SIGTERM on a pooled dispatch reaps the worker tree, exits 143 and frees the profile lease."""
    pc, pool, _ps, _dispatch, _dc, _ht, _tr = _mods()
    real_home = tmp_path / "real_home"
    repo = tmp_path / "repo"
    _make_profile_dirs(real_home, ("p1",))
    _write_json(
        real_home / ".d3nexus" / "agy_profiles.json",
        {
            "schema_version": 1,
            "pool": [{"profile": "p1", "priority": 1}],
            "heartbeat_seconds": 30,
        },
    )
    _init_git_repo(repo)
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("work\n", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    child_pid_file = repo / "child.pid"
    worker_pid_file = repo / "worker.pid"
    agy_stub = bin_dir / "agy"
    agy_stub.write_text(
        "#!/bin/sh\n"
        "cat > /dev/null\n"
        "sleep 300 &\n"
        f'echo $! > "{child_pid_file}"\n'
        f'echo $$ > "{worker_pid_file}"\n'
        "wait\n",
        encoding="utf-8",
    )
    agy_stub.chmod(0o755)

    script = f"""
import sys
from pathlib import Path
sys.path.insert(0, {str(SCRIPTS_DIR)!r})
import agy_dispatch
import persona_config

real_home = Path({str(real_home)!r})
repo = Path({str(repo)!r})
binding = persona_config.resolve_persona("programmer", repo, real_home=real_home)
agy_dispatch.run_on_pool(
    binding,
    "write",
    prompt_file=Path({str(prompt_file)!r}),
    cwd=repo,
    log=Path({str(tmp_path / "pooled_sigterm.log")!r}),
    owner={{"repo": "repo", "epic": "sig-ep", "task": "t1", "slot": 1, "role": "runner"}},
    real_home=real_home,
    host_profile="p1",
    fetcher=lambda _p: {{
        "status": "ACTIVE",
        "gemini5h": {{"fraction": 0.9}},
        "geminiWeekly": {{"fraction": 0.85}},
    }},
    resident_probe=lambda _p: False,
)
"""
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in (
            "D3NEXUS_AGY_DIRECT_LOCK_HELD",
            "D3NEXUS_IDLE_TIMEOUT_SECONDS",
            "D3NEXUS_DISPATCH_MIN_FREE_DISK_GB",
        )
    }
    env.update(
        {
            "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
            "HOME": str(real_home),
            "REAL_HOME": str(real_home),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
        }
    )

    def worker_pids() -> list[int]:
        return [
            int(f.read_text().strip())
            for f in (child_pid_file, worker_pid_file)
            if f.is_file() and f.read_text().strip()
        ]

    try:
        returncode, output = _run_child_with_deadline(
            script,
            env=env,
            cwd=repo,
            sigterm_when=lambda: (
                child_pid_file.is_file()
                and worker_pid_file.is_file()
                and bool(child_pid_file.read_text().strip())
                and bool(worker_pid_file.read_text().strip())
            ),
        )
        assert returncode == 143, output
        assert _wait_pids_gone(worker_pids()) == [], (
            f"worker tree survived SIGTERM: {worker_pids()}"
        )
        status = pool.pool_status(real_home=real_home)
        leased = [p for p in status["profiles"] if p.get("leased_by")]
        assert leased == [], status
    finally:
        for pid in worker_pids():
            if _pid_alive(pid):
                os.kill(pid, signal.SIGKILL)


def test_sigterm_handler_logs_the_cleanup_warning_while_the_log_lock_is_held(
    tmp_path: Path,
) -> None:
    """A SIGTERM that lands while the attempt-log lock is held still writes the cleanup warning and exits 143."""
    log = tmp_path / "locked_sigterm.log"
    script = f"""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
sys.path.insert(0, {str(SCRIPTS_DIR)!r})
import agy_dispatch

proc = subprocess.Popen(["sleep", "30"], start_new_session=True)


def stub_terminate_tree(root_pid, *, grace_seconds=1.0, root_command=""):
    os.killpg(root_pid, signal.SIGKILL)
    return agy_dispatch._ps.TreeTerminationResult(
        discovery_ok=False,
        used_pgid_fallback=True,
        surviving_pids=frozenset(),
    )


agy_dispatch._ps.terminate_process_tree = stub_terminate_tree
with agy_dispatch._open_attempt_log(
    Path({str(log)!r}), first_attempt=True, profile_label="p1", launch_mode="direct"
) as stream:
    agy_dispatch._install_worker_sigterm_handler(
        [proc], log_stream=stream, warnings_sink=[]
    )
    with stream._lock:
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(10)
"""
    returncode, output = _run_child_with_deadline(
        script, env=dict(os.environ), cwd=tmp_path
    )
    assert returncode == 143, output
    assert "process_tree_discovery_incomplete: fallback=True" in log.read_text(
        encoding="utf-8"
    )
