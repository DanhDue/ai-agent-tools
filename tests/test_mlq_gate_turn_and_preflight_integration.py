"""Integration and contract tests for Task 02: lock dir unification, gate turn lock, and disk preflight."""

from __future__ import annotations

import importlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
CHECK_QUALITY_SCHEMA = (
    REPO_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "schemas"
    / "check-quality.schema.json"
)


def _load_qc_module(name: str) -> ModuleType:
    if str(QC_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(QC_SCRIPTS))
    return importlib.import_module(name)


def _fake_mac_memory(
    monkeypatch: pytest.MonkeyPatch,
    sem: ModuleType,
    *,
    level: int,
    reclaimable_pct: float,
) -> None:
    page, total_pages = 16384, 10_000
    answers = {
        "kern.memorystatus_level": f"{level}\n",
        "hw.memsize": f"{page * total_pages}\n",
        "vm.swapusage": "total = 4096.00M  used = 1024.00M  free = 3072.00M\n",
        "vm_stat": (
            f"Mach Virtual Memory Statistics: (page size of {page} bytes)\n"
            f"Pages free:          {round(total_pages * reclaimable_pct / 100)}.\n"
            "Pages inactive:      9999.\n"
            "Pages speculative:   0.\n"
            "File-backed pages:   0.\n"
        ),
    }
    monkeypatch.setattr(sem.sys, "platform", "darwin")
    monkeypatch.setattr(
        sem.subprocess,
        "run",
        lambda argv, **_kw: subprocess.CompletedProcess(argv, 0, answers[argv[-1]], ""),
    )


def _wait_for_file(path: Path, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file() and path.read_text(encoding="utf-8").strip():
            return True
        time.sleep(0.02)
    return False


def _clean_subproc_env(base_home: Path) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in {
            "REAL_HOME",
            "D3NEXUS_LOCK_DIR",
            "D3NEXUS_HEAVY_SLOT_HELD_DIR",
            "D3NEXUS_GATE_TURN_WAIT",
        }
    }
    env["HOME"] = str(base_home)
    return env


def test_mlq_hp_04_cross_profile_gate_turn_serialization(tmp_path: Path) -> None:
    """[MLQ-HP-04] Machine heavy-gate turn lock serializes concurrent epic gates across profiles."""
    shared_root = tmp_path / "host"
    prof_1 = "p1"
    prof_2 = "p2"
    home_1 = shared_root / "antigravity_homes" / prof_1
    home_2 = shared_root / "antigravity_homes" / prof_2
    home_1.mkdir(parents=True)
    home_2.mkdir(parents=True)
    expected_locks = shared_root / ".d3nexus" / "locks"

    events_file = tmp_path / "events.jsonl"
    p1_ready = tmp_path / "p1_ready"
    p1_release = tmp_path / "p1_release"
    p1_holder_snap = tmp_path / "p1_holder_snap.json"

    worker_script = tmp_path / "gate_worker.py"
    worker_script.write_text(
        f"""
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, {str(QC_SCRIPTS)!r})
import _host_heavy_semaphore as sem

label = sys.argv[1]
ready_path = Path(sys.argv[2]) if sys.argv[2] != "-" else None
release_path = Path(sys.argv[3]) if sys.argv[3] != "-" else None
events_path = Path(sys.argv[4])

resolved = sem.resolve_lock_dir()
with sem.acquire_heavy_gate_turn(
    epic_slug="epic-" + label,
    profile="epic",
    phase="VERIFYING",
    poll_interval=0.02,
    wait_seconds=10.0,
) as holder:
    entered = time.time()
    holder_file = resolved / "heavy_gate_holder.json"
    snap = json.loads(holder_file.read_text(encoding="utf-8"))
    if ready_path is not None:
        ready_path.write_text(json.dumps({{"resolved": str(resolved), "holder": snap}}), encoding="utf-8")
    if release_path is not None:
        deadline = time.monotonic() + 10.0
        while not release_path.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
    else:
        time.sleep(0.1)
    exited = time.time()
    with events_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({{
            "label": label,
            "pid": os.getpid(),
            "resolved": str(resolved),
            "entered": entered,
            "exited": exited,
            "holder_pid": holder["pid"],
            "holder_started": holder["started"],
        }}) + "\\n")
""",
        encoding="utf-8",
    )

    p1 = subprocess.Popen(
        [
            sys.executable,
            str(worker_script),
            prof_1,
            str(p1_ready),
            str(p1_release),
            str(events_file),
        ],
        env=_clean_subproc_env(home_1),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    p2: subprocess.Popen[str] | None = None
    try:
        assert _wait_for_file(p1_ready), "p1 did not acquire heavy_gate_turn.lock"
        p1_info = json.loads(p1_ready.read_text(encoding="utf-8"))
        assert Path(p1_info["resolved"]) == expected_locks
        p1_holder_snap.write_text(json.dumps(p1_info["holder"]), encoding="utf-8")

        sem = _load_qc_module("_host_heavy_semaphore")
        live_state = sem.read_heavy_gate_holder(expected_locks)
        assert live_state["held"] is True
        assert live_state["holder"]["pid"] == p1.pid
        assert live_state["holder"]["started"]
        assert live_state["holder"]["profile"] == "epic"
        assert live_state["holder"]["phase"] == "VERIFYING"
        for field in (
            "pid",
            "started",
            "repo_name",
            "repo_common_dir",
            "epic_slug",
            "profile",
            "phase",
            "started_at",
            "heartbeat_at",
        ):
            assert field in live_state["holder"]

        p2 = subprocess.Popen(
            [sys.executable, str(worker_script), prof_2, "-", "-", str(events_file)],
            env=_clean_subproc_env(home_2),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        time.sleep(0.25)
        assert p2.poll() is None, "p2 must wait while p1 holds heavy_gate_turn.lock"

        p1_release.write_text("go", encoding="utf-8")
        out1, err1 = p1.communicate(timeout=10)
        out2, err2 = p2.communicate(timeout=10)
        assert p1.returncode == 0, err1 or out1
        assert p2.returncode == 0, err2 or out2

        events = [
            json.loads(ln)
            for ln in events_file.read_text(encoding="utf-8").splitlines()
            if ln.strip()
        ]
        assert len(events) == 2
        by_label = {ev["label"]: ev for ev in events}
        assert Path(by_label[prof_1]["resolved"]) == expected_locks
        assert Path(by_label[prof_2]["resolved"]) == expected_locks
        assert by_label[prof_1]["exited"] <= by_label[prof_2]["entered"]

        holder_file = expected_locks / "heavy_gate_holder.json"
        assert not holder_file.exists()
        after_state = sem.read_heavy_gate_holder(expected_locks)
        assert after_state["held"] is False
    finally:
        for proc in (p1, p2):
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)


def test_mlq_ec_03_unconditional_20gib_disk_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[MLQ-EC-03] Unconditional 20.0 GiB disk preflight blocks without pressure while Rule B keeps 5.0 GiB."""
    sem = _load_qc_module("_host_heavy_semaphore")
    # kern.memorystatus_level is free-memory % (> PRESSURE_MEM_LEVEL=25 means normal / vm_pressure_level=1).
    _fake_mac_memory(monkeypatch, sem, level=60, reclaimable_pct=60.0)
    assert sem._under_memory_pressure() is False

    blocked = sem.preflight_low_swap_disk(
        tmp_path,
        env={
            "D3NEXUS_SIMULATE_FREE_DISK_GB": "19.5",
            "D3NEXUS_GATE_MIN_FREE_DISK_GB": "20.0",
        },
        gate_profile="epic",
    )
    assert blocked is not None
    assert blocked["code"] == "host_low_swap_disk"
    assert blocked["free_disk_gib"] == pytest.approx(19.5, abs=0.01)
    assert blocked["threshold_gib"] == pytest.approx(20.0, abs=0.01)
    assert "d3nexus worktree-gc" in blocked["message"]
    assert "target/debug/incremental" in blocked["message"]

    # Explicit D3NEXUS_GATE_MIN_FREE_DISK_GB also applies without gate_profile
    blocked_env_only = sem.preflight_low_swap_disk(
        tmp_path,
        env={
            "D3NEXUS_SIMULATE_FREE_DISK_GB": "19.5",
            "D3NEXUS_GATE_MIN_FREE_DISK_GB": "20.0",
        },
    )
    assert blocked_env_only is not None
    assert blocked_env_only["code"] == "host_low_swap_disk"

    # Passing disk clears unconditional 20 GiB gate
    assert (
        sem.preflight_low_swap_disk(
            tmp_path,
            env={
                "D3NEXUS_SIMULATE_FREE_DISK_GB": "20.0",
                "D3NEXUS_GATE_MIN_FREE_DISK_GB": "20.0",
            },
            gate_profile="epic",
        )
        is None
    )

    # Non-hermetic epic/release enforces 10.0 GiB solo and 20.0 GiB when another heavy step runs
    solo_lock_dir = tmp_path / "solo_locks"
    solo_lock_dir.mkdir()
    for prof in ("epic", "release"):
        auto_gate = sem.preflight_low_swap_disk(
            tmp_path,
            env={"D3NEXUS_SIMULATE_FREE_DISK_GB": "9.5"},
            gate_profile=prof,
            lock_dir=solo_lock_dir,
        )
        assert auto_gate is not None
        assert auto_gate["code"] == "host_low_swap_disk"
        assert auto_gate["threshold_gib"] == pytest.approx(10.0, abs=0.01)
        assert "[single]" in auto_gate["message"]
        assert (
            sem.preflight_low_swap_disk(
                tmp_path,
                env={"D3NEXUS_SIMULATE_FREE_DISK_GB": "10.0"},
                gate_profile=prof,
                lock_dir=solo_lock_dir,
            )
            is None
        )

    # Concurrent heavy step in another slot raises the automatic floor to 20.0 GiB
    import fcntl
    import json
    import os

    other_slot = solo_lock_dir / "heavy_quality_slot_1.lock"
    slot_fd = os.open(other_slot, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(slot_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.write(
            slot_fd,
            json.dumps({"repo_root": "/tmp/other_repo", "capability": "test"}).encode(
                "utf-8"
            ),
        )
        concurrent_block = sem.preflight_low_swap_disk(
            tmp_path,
            env={"D3NEXUS_SIMULATE_FREE_DISK_GB": "19.5"},
            gate_profile="epic",
            lock_dir=solo_lock_dir,
        )
        assert concurrent_block is not None
        assert concurrent_block["code"] == "host_low_swap_disk"
        assert concurrent_block["threshold_gib"] == pytest.approx(20.0, abs=0.01)
        assert "concurrent beside: other_repo:test" in concurrent_block["message"]
        assert (
            sem.preflight_low_swap_disk(
                tmp_path,
                env={"D3NEXUS_SIMULATE_FREE_DISK_GB": "20.0"},
                gate_profile="epic",
                lock_dir=solo_lock_dir,
            )
            is None
        )
    finally:
        os.close(slot_fd)

    # Hermetic env disables the default floor unless explicitly set
    for hermetic_key in ("PYTEST_CURRENT_TEST", "VERIFY_SH_ACTIVE"):
        herm_env = {
            hermetic_key: "1",
            "D3NEXUS_SIMULATE_FREE_DISK_GB": "9.5",
        }
        assert (
            sem.preflight_low_swap_disk(
                tmp_path, env=herm_env, gate_profile="epic", lock_dir=solo_lock_dir
            )
            is None
        )

    # Without gate floor / gate_profile, Rule B keeps its 5.0 GiB + memory-pressure contract
    assert (
        sem.preflight_low_swap_disk(
            tmp_path, env={"D3NEXUS_SIMULATE_FREE_DISK_GB": "4.9"}
        )
        is None
    )
    _fake_mac_memory(monkeypatch, sem, level=25, reclaimable_pct=60.0)
    rule_b = sem.preflight_low_swap_disk(
        tmp_path, env={"D3NEXUS_SIMULATE_FREE_DISK_GB": "4.9"}
    )
    assert rule_b is not None
    assert rule_b["code"] == "host_low_swap_disk"
    assert (
        sem.preflight_low_swap_disk(
            tmp_path, env={"D3NEXUS_SIMULATE_FREE_DISK_GB": "5.0"}
        )
        is None
    )


def test_mlq_fr_02_sigkill_releases_gate_turn_immediately(tmp_path: Path) -> None:
    """[MLQ-FR-02] Killed heavy-gate process releases kernel flock immediately for the next waiter."""
    lock_dir = tmp_path / "locks"
    lock_dir.mkdir()
    a_ready = tmp_path / "a_ready"
    b_acquired = tmp_path / "b_acquired"

    child_script = tmp_path / "holder_kill.py"
    child_script.write_text(
        f"""
import json, sys, time
from pathlib import Path
sys.path.insert(0, {str(QC_SCRIPTS)!r})
import _host_heavy_semaphore as sem

lock_dir = Path(sys.argv[1])
signal_path = Path(sys.argv[2])
mode = sys.argv[3]

with sem.acquire_heavy_gate_turn(
    lock_dir=lock_dir,
    epic_slug="epic-" + mode,
    profile="epic",
    poll_interval=0.02,
    wait_seconds=15.0,
) as holder:
    signal_path.write_text(json.dumps(holder), encoding="utf-8")
    if mode == "hold":
        time.sleep(30.0)
""",
        encoding="utf-8",
    )

    env = {**os.environ, "D3NEXUS_LOCK_DIR": str(lock_dir)}
    proc_a = subprocess.Popen(
        [sys.executable, str(child_script), str(lock_dir), str(a_ready), "hold"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    proc_b: subprocess.Popen[str] | None = None
    try:
        assert _wait_for_file(a_ready), "process A did not acquire lock"
        holder_a = json.loads(a_ready.read_text(encoding="utf-8"))
        assert holder_a["pid"] == proc_a.pid

        proc_b = subprocess.Popen(
            [sys.executable, str(child_script), str(lock_dir), str(b_acquired), "wait"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        time.sleep(0.2)
        assert not b_acquired.exists(), "process B must block while A lives"

        t_kill = time.monotonic()
        os.kill(proc_a.pid, signal.SIGKILL)
        proc_a.wait(timeout=5)

        assert _wait_for_file(b_acquired, timeout=3.0), (
            "process B did not acquire immediately after SIGKILL"
        )
        assert (time.monotonic() - t_kill) < 3.0
        holder_b = json.loads(b_acquired.read_text(encoding="utf-8"))
        proc_b.wait(timeout=5)
        assert proc_b.returncode == 0
        assert holder_b["pid"] == proc_b.pid
        assert holder_b["started"]
        assert holder_b["pid"] != holder_a["pid"]
        assert not (lock_dir / "heavy_gate_holder.json").exists()
    finally:
        for proc in (proc_a, proc_b):
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)


def test_resolve_lock_dir_precedence_and_antigravity_home_stripping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sem = _load_qc_module("_host_heavy_semaphore")
    explicit = tmp_path / "explicit"
    real_home = tmp_path / "real_home"
    profile_base = tmp_path / "profile_base"
    prof_home = profile_base / "antigravity_homes" / "worker_slot"

    # D3NEXUS_LOCK_DIR beats REAL_HOME and HOME
    assert (
        sem.resolve_lock_dir(
            {
                "D3NEXUS_LOCK_DIR": str(explicit),
                "REAL_HOME": str(real_home),
                "HOME": str(prof_home),
            }
        )
        == explicit
    )
    # REAL_HOME beats HOME even when HOME contains /antigravity_homes/
    assert (
        sem.resolve_lock_dir(
            {
                "REAL_HOME": str(real_home),
                "HOME": str(prof_home),
            }
        )
        == real_home / ".d3nexus" / "locks"
    )
    # HOME with /antigravity_homes/<profile> stripped when REAL_HOME unset
    assert (
        sem.resolve_lock_dir({"HOME": str(prof_home)})
        == profile_base / ".d3nexus" / "locks"
    )
    assert (
        sem.resolve_lock_dir({"HOME": str(profile_base / "antigravity_homes")})
        == profile_base / ".d3nexus" / "locks"
    )
    # Fallback to expanduser("~") when HOME is unset
    monkeypatch.setattr(sem.os.path, "expanduser", lambda _p: str(prof_home))
    assert sem.resolve_lock_dir({}) == profile_base / ".d3nexus" / "locks"


def test_gate_turn_no_wait_sanitization_and_stale_holder_trusts_flock(
    tmp_path: Path,
) -> None:
    sem = _load_qc_module("_host_heavy_semaphore")
    lock_dir = tmp_path / "locks"
    lock_dir.mkdir()

    # Stale holder JSON without an active flock must report held=False
    stale_holder = lock_dir / "heavy_gate_holder.json"
    stale_holder.write_text(
        json.dumps({"pid": 999999, "epic_slug": "stale"}), encoding="utf-8"
    )
    (lock_dir / "heavy_gate_turn.lock").write_bytes(b"")
    stale_check = sem.read_heavy_gate_holder(lock_dir)
    assert stale_check["held"] is False
    assert stale_check["holder"] is None

    # process_start_time works on current pid and returns empty for dead/invalid pid
    assert sem.process_start_time(os.getpid())
    assert sem.process_start_time(-1) == ""
    assert sem.process_start_time(True) == ""  # type: ignore[arg-type]

    # Sanitization strips emails and /antigravity_homes/<profile> segments
    fake_email = "person" + "@" + "example.invalid"
    fake_profile = "secret_" + "acct"
    fake_common = f"/tmp/x/antigravity_homes/{fake_profile}/repo/.git"
    with sem.acquire_heavy_gate_turn(
        lock_dir=lock_dir,
        repo_common_dir=fake_common,
        epic_slug=f"epic-{fake_email}",
        profile="epic",
        phase="VERIFYING",
    ):
        raw_holder = stale_holder.read_text(encoding="utf-8")
        assert fake_email not in raw_holder
        assert fake_profile not in raw_holder
        assert "redacted" in raw_holder

        with pytest.raises(sem.HostBusyError) as exc_nowait:
            with sem.acquire_heavy_gate_turn(lock_dir=lock_dir, no_wait=True):
                pass
        assert exc_nowait.value.kind == "heavy_gate_turn"

        with pytest.raises(sem.HostBusyError) as exc_zero_env:
            with sem.acquire_heavy_gate_turn(
                lock_dir=lock_dir,
                env={"D3NEXUS_GATE_TURN_WAIT": "0"},
            ):
                pass
        assert exc_zero_env.value.kind == "heavy_gate_turn"

    assert not stale_holder.exists()


def test_preflight_registry_overrides_peak_disk_and_memory_floor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sem = _load_qc_module("_host_heavy_semaphore")
    _fake_mac_memory(monkeypatch, sem, level=60, reclaimable_pct=60.0)
    monkeypatch.setattr(
        sem,
        "sample_top_rss_processes",
        lambda limit=5: ["python3(pid=1, 200MB)"][:limit],
    )

    # Registry override applies when env is unset
    reg_blocked = sem.preflight_low_swap_disk(
        tmp_path,
        env={"D3NEXUS_SIMULATE_FREE_DISK_GB": "11.0"},
        gate_profile="epic",
        registry_data={"gate_min_free_disk_gb": 12.0},
    )
    assert reg_blocked is not None
    assert reg_blocked["threshold_gib"] == pytest.approx(12.0)

    # Env overrides registry (both lower and 0 disable)
    assert (
        sem.preflight_low_swap_disk(
            tmp_path,
            env={
                "D3NEXUS_SIMULATE_FREE_DISK_GB": "11.0",
                "D3NEXUS_GATE_MIN_FREE_DISK_GB": "10.0",
            },
            gate_profile="epic",
            registry_data={"gate_min_free_disk_gb": 25.0},
        )
        is None
    )
    assert (
        sem.preflight_low_swap_disk(
            tmp_path,
            env={
                "D3NEXUS_SIMULATE_FREE_DISK_GB": "11.0",
                "D3NEXUS_GATE_MIN_FREE_DISK_GB": "0",
            },
            gate_profile="epic",
            registry_data={"gate_min_free_disk_gb": 25.0},
            measured_peak_gib=20.0,
        )
        is None
    )

    # measured_peak_gib uses max(floor, 1.25 * measured_peak_gib)
    peak_blocked = sem.preflight_low_swap_disk(
        tmp_path,
        env={"D3NEXUS_SIMULATE_FREE_DISK_GB": "24.0"},
        gate_profile="epic",
        measured_peak_gib=20.0,
    )
    assert peak_blocked is not None
    assert peak_blocked["threshold_gib"] == pytest.approx(25.0)

    # heavy_step_costs.json peak_disk_gib is read when lock_dir is provided
    lock_dir = tmp_path / "locks"
    lock_dir.mkdir()
    (lock_dir / "heavy_step_costs.json").write_text(
        json.dumps({"peak_disk_gib": 24.0}), encoding="utf-8"
    )
    costs_blocked = sem.preflight_low_swap_disk(
        tmp_path,
        env={"D3NEXUS_SIMULATE_FREE_DISK_GB": "29.0"},
        gate_profile="epic",
        lock_dir=lock_dir,
    )
    assert costs_blocked is not None
    assert costs_blocked["threshold_gib"] == pytest.approx(30.0)

    # Memory floor precedence: env > registry_data > 0.0
    mem_blocked = sem.preflight_low_swap_disk(
        tmp_path,
        env={
            "D3NEXUS_SIMULATE_FREE_DISK_GB": "50.0",
            "D3NEXUS_SIMULATE_FREE_MEMORY_GB": "6.0",
        },
        gate_profile="epic",
        registry_data={"gate_min_free_memory_gb": 8.0},
    )
    assert mem_blocked is not None
    assert mem_blocked["code"] == "host_busy"
    assert mem_blocked["kind"] == "memory_pressure"
    assert mem_blocked["top_rss"] == ["python3(pid=1, 200MB)"]

    assert (
        sem.preflight_low_swap_disk(
            tmp_path,
            env={
                "D3NEXUS_SIMULATE_FREE_DISK_GB": "50.0",
                "D3NEXUS_SIMULATE_FREE_MEMORY_GB": "6.0",
                "D3NEXUS_GATE_MIN_FREE_MEMORY_GB": "4.0",
            },
            gate_profile="epic",
            registry_data={"gate_min_free_memory_gb": 8.0},
        )
        is None
    )

    # Warn threshold helper defaults to 8.0 GiB
    assert sem.resolve_gate_warn_free_disk_gib({}) == pytest.approx(8.0)
    assert sem.resolve_gate_warn_free_disk_gib(
        {"D3NEXUS_GATE_WARN_FREE_DISK_GB": "10.5"}
    ) == pytest.approx(10.5)


def test_schema_and_validator_gate_min_free_fields() -> None:
    validator = _load_qc_module("validate_quality_contract")
    schema = json.loads(CHECK_QUALITY_SCHEMA.read_text(encoding="utf-8"))
    for key in ("gate_min_free_disk_gb", "gate_min_free_memory_gb"):
        assert schema["properties"][key] == {"type": "number", "minimum": 0}

    base_reg: dict[str, Any] = {
        "schema_version": 1,
        "providers": [
            {
                "id": "alpha",
                "skill": "d3nexus:alpha",
                "required": True,
                "profiles": ["pr", "epic"],
            }
        ],
    }
    ok = validator.validate_registry(
        {
            **base_reg,
            "gate_min_free_disk_gb": 12.5,
            "gate_min_free_memory_gb": 0,
        },
        "epic",
        available_skills={"d3nexus:alpha"},
    )
    assert ok["status"] == "PASS", ok["findings"]

    for bad_value in (True, False, -1, -0.5, "20", math.nan, math.inf):
        for key in ("gate_min_free_disk_gb", "gate_min_free_memory_gb"):
            checked = validator.validate_registry(
                {**base_reg, key: bad_value},
                "epic",
                available_skills={"d3nexus:alpha"},
            )
            assert checked["status"] == "BLOCKED"
            assert f"invalid_{key}" in [f["code"] for f in checked["findings"]]
