"""Tier C integration tests for host memory-pressure diagnostics, OOM-guard SIGKILL
classification, host_tuning.run_bench heavy-slot acquisition, and test harness races.

Covers:
- QGCCH-HP-04: Memory-pressure HostBusyError attaches sorted top-5 RSS process
  diagnostics while load_ratio preserves lightweight busy reasons
- QGCCH-EC-04: Two-tier SIGKILL classifier never masks rc=1 assertion tracebacks
  quoting signal-9 signatures on a < 10 GiB host and ignores concurrent
  unrelated-PID rule_b_critical entries
- QGCCH-ST-02: classify_host_pressure_sigkill transitions genuine signal-9 and
  Cargo SIGKILL exits under OOM-guard rule_b_critical or low swap disk to
  host_low_swap_disk (and RAM-only OOM-guard kills to host_oom_guard_kill)
- QGCCH-AR-02: scripts/host_tuning.py run_bench holds a host heavy capability
  slot across benchmark rounds and exports D3NEXUS_HEAVY_SLOT_HELD_DIR to children
- QGCCH-FR-03: FakeOllama records non-streaming requests before Content-Length
  flush under 100-iteration concurrency and _snapshot_directory ignores transient
  quality_active heartbeats
"""

from __future__ import annotations

import datetime as dt
import fcntl
import importlib
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
HOST_TUNING_SCRIPT = REPO_ROOT / "scripts" / "host_tuning.py"
KFHM_TEST_SCRIPT = REPO_ROOT / "tests" / "test_kfhm_charter_mobile_globs_integration.py"


def _load_module_from_dir(directory: Path, name: str) -> ModuleType:
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    return importlib.import_module(name)


def _load_module_from_path(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def sem() -> ModuleType:
    return _load_module_from_dir(QC_SCRIPTS, "_host_heavy_semaphore")


@pytest.fixture(scope="module")
def host_tuning() -> ModuleType:
    scripts_dir = str(HOST_TUNING_SCRIPT.parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    return _load_module_from_path("_qgcch_host_tuning", HOST_TUNING_SCRIPT)


@pytest.fixture(scope="module")
def local_review_mods() -> tuple[ModuleType, ModuleType]:
    lr = _load_module_from_dir(DEV_IMPL_SCRIPTS, "local_review")
    tlr = _load_module_from_dir(DEV_IMPL_SCRIPTS, "test_local_review")
    return lr, tlr


@pytest.fixture(scope="module")
def kfhm_mod() -> ModuleType:
    return _load_module_from_path("_qgcch_kfhm_mod", KFHM_TEST_SCRIPT)


@pytest.fixture(autouse=True)
def _reset_wait_budget(sem: ModuleType) -> None:
    sem.reset_host_wait_budget()


def _fake_statvfs(free_gib: float) -> Any:
    frsize = 4096
    bavail = int((free_gib * (1024**3)) / frsize)
    return SimpleNamespace(f_bavail=bavail, f_frsize=frsize)


def _iso_at(epoch: float) -> str:
    return dt.datetime.fromtimestamp(epoch, tz=dt.timezone.utc).isoformat()


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(rec) + "\n" for rec in records), encoding="utf-8"
    )
    return path


def _make_ps_table() -> str:
    """Unsorted 7-process `ps -axo pid=,rss=,comm=` table for QGCCH-HP-04."""
    return "\n".join(
        [
            "  101   102400 /usr/bin/python3",
            "  512  1024000 /opt/homebrew/bin/rust-analyzer",
            "  205   512000 /Applications/Safari.app/Contents/MacOS/Safari",
            "  410  2048000 /usr/local/bin/node",
            "  308   768000 /usr/bin/clang",
            "  615   256000 /usr/bin/cargo",
            "  720    51200 /bin/zsh",
        ]
    )


def test_qgcch_hp_04_memory_pressure_host_busy_attaches_top_rss_diagnostics(
    sem: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[QGCCH-HP-04] [Tier C - Integration] Memory-pressure HostBusyError attaches sorted top-5 RSS process diagnostics while load_ratio preserves lightweight busy reasons."""
    ps_calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        ps_calls.append(list(cmd))
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=_make_ps_table(), stderr=""
        )

    monkeypatch.setattr(sem.subprocess, "run", fake_run)
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: 0.25)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 2)

    mem_gate = sem.HostLoadGate(
        max_load_ratio=1.0, memory_level=2, wait_seconds=0.0, poll_seconds=5.0
    )
    with pytest.raises(sem.HostBusyError) as mem_caught:
        sem.wait_for_host_capacity(mem_gate, sleep=lambda _s: None, clock=lambda: 0.0)

    mem_err = mem_caught.value
    assert getattr(mem_err, "kind", None) == "memory_pressure"
    top_rss: tuple[str, ...] = getattr(mem_err, "top_rss", ())
    assert len(top_rss) == 5
    assert top_rss[0] == "node(pid=410, 2000MB)"
    assert top_rss[1] == "rust-analyzer(pid=512, 1000MB)"
    assert top_rss[2] == "clang(pid=308, 750MB)"
    assert (
        "[top RSS: node(pid=410, 2000MB), rust-analyzer(pid=512, 1000MB)"
        in mem_err.reason
    )
    assert len(ps_calls) == 1
    assert ps_calls[0] == ["ps", "-axo", "pid=,rss=,comm="]

    # Separate load_ratio exhaustion: load 16.0 on 8 CPUs -> ratio 2.0, memory gate 0
    sem.reset_host_wait_budget()
    ps_calls.clear()
    monkeypatch.undo()
    monkeypatch.setattr(sem.subprocess, "run", fake_run)
    monkeypatch.setattr(sem.os, "getloadavg", lambda: (16.0, 12.0, 8.0))
    monkeypatch.setattr(sem.os, "cpu_count", lambda: 8)

    load_gate = sem.HostLoadGate(
        max_load_ratio=1.0, memory_level=0, wait_seconds=0.0, poll_seconds=5.0
    )
    with pytest.raises(sem.HostBusyError) as load_caught:
        sem.wait_for_host_capacity(load_gate, sleep=lambda _s: None, clock=lambda: 0.0)

    load_err = load_caught.value
    assert getattr(load_err, "kind", None) == "load_ratio"
    assert getattr(load_err, "top_rss", None) == ()
    assert "[top RSS:" not in load_err.reason
    assert load_err.reason == "load ratio 2.00 above 1.00"
    assert ps_calls == []

    # 2-arg positional compatibility on HostBusyError
    legacy = sem.HostBusyError("load ratio 2.00 above 1.00", 12.0)
    assert legacy.kind == "load_ratio"
    assert legacy.top_rss == ()


@pytest.mark.parametrize(
    ("ps_outcome", "limit", "expected"),
    [
        (OSError("ps missing"), 5, []),
        (subprocess.TimeoutExpired(cmd=["ps"], timeout=2.0), 5, []),
        (subprocess.CompletedProcess(["ps"], 1, "", "err"), 5, []),
        (
            subprocess.CompletedProcess(
                ["ps"],
                0,
                "bad line\nnotpid 100 foo\n10 badrss bar\n42 2048 /Applications/My App/Tool\n",
                "",
            ),
            5,
            ["Tool(pid=42, 2MB)"],
        ),
        (
            subprocess.CompletedProcess(["ps"], 0, "42 2048 /bin/tool\n", ""),
            0,
            [],
        ),
    ],
)
def test_sample_top_rss_processes_degrades_safely(
    sem: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    ps_outcome: Any,
    limit: int,
    expected: list[str],
) -> None:
    """Verify sample_top_rss_processes handles OSError, timeouts, non-zero exits, malformed rows, and limit <= 0."""

    def fake_run(*_args: Any, **_kwargs: Any) -> Any:
        if isinstance(ps_outcome, BaseException):
            raise ps_outcome
        return ps_outcome

    monkeypatch.setattr(sem.subprocess, "run", fake_run)
    assert sem.sample_top_rss_processes(limit=limit) == expected


def test_memory_pressure_host_busy_without_ps_entries_omits_empty_suffix(
    sem: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When ps fails on memory pressure, HostBusyError keeps kind='memory_pressure' without empty brackets."""
    monkeypatch.setattr(sem, "_read_load_ratio", lambda: 0.1)
    monkeypatch.setattr(sem, "_read_memory_pressure_level", lambda: 4)
    monkeypatch.setattr(sem, "sample_top_rss_processes", lambda limit=5: [])

    gate = sem.HostLoadGate(max_load_ratio=1.0, memory_level=2, wait_seconds=0.0)
    with pytest.raises(sem.HostBusyError) as caught:
        sem.wait_for_host_capacity(gate, sleep=lambda _s: None, clock=lambda: 0.0)

    assert caught.value.kind == "memory_pressure"
    assert caught.value.top_rss == ()
    assert caught.value.reason == "memory pressure level 4 at or above 2"


def _fake_mac_memory(
    monkeypatch: pytest.MonkeyPatch,
    sem: ModuleType,
    *,
    level: int,
    reclaimable_pct: float,
) -> None:
    """Answer sysctl and vm_stat like a macOS host with this much memory headroom."""
    page, total_pages = 16384, 10_000
    answers = {
        "kern.memorystatus_level": f"{level}\n",
        "hw.memsize": f"{page * total_pages}\n",
        "vm.swapusage": "total = 4096.00M  used = 2969.60M  free = 1126.40M\n",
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


@pytest.mark.parametrize(
    ("free_gb", "level", "reclaimable_pct", "expected"),
    [
        (4.9, 25, 60.0, "host_low_swap_disk"),
        (4.9, 60, 14.9, "host_low_swap_disk"),
        (4.9, 26, 15.0, None),
        (5.0, 20, 10.0, None),
    ],
    ids=["level", "reclaimable-ram", "swap-in-use-only", "disk-at-limit"],
)
def test_low_disk_without_a_guard_record_needs_current_memory_pressure(
    sem: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    free_gb: float,
    level: int,
    reclaimable_pct: float,
    expected: str | None,
) -> None:
    """Every row has 2.9 GiB of swap in use, so swap alone never decides the result."""
    _fake_mac_memory(monkeypatch, sem, level=level, reclaimable_pct=reclaimable_pct)
    env = {
        "D3NEXUS_OOM_GUARD_LOG": str(tmp_path / "missing.jsonl"),
        "D3NEXUS_SIMULATE_FREE_DISK_GB": str(free_gb),
    }
    killed = sem.classify_host_pressure_sigkill(
        returncode=-9,
        log_text="",
        repo_root=tmp_path,
        started_epoch=0.0,
        finished_epoch=1.0,
        child_pid=4242,
        env=env,
    )
    preflight = sem.preflight_low_swap_disk(tmp_path, env=env)
    assert (killed or {}).get("code") == expected
    assert (preflight or {}).get("code") == expected
    if killed is not None:
        assert killed["swap_used_gib"] == pytest.approx(2.9, abs=0.01)


@pytest.mark.parametrize(
    ("rule", "disk_at_kill_gb", "disk_now_gb", "expected"),
    [
        ("rule_b_critical", 4.9, 40.0, "host_low_swap_disk"),
        ("rule_b_sustained", 7.9, 40.0, "host_low_swap_disk"),
        ("rule_b_critical", 8.0, 3.0, "host_oom_guard_kill"),
        ("rule_a_sustained_pid", 4.9, 3.0, "host_oom_guard_kill"),
    ],
)
def test_guard_kill_is_low_disk_only_when_rule_b_saw_low_disk(
    sem: ModuleType,
    tmp_path: Path,
    rule: str,
    disk_at_kill_gb: float,
    disk_now_gb: float,
    expected: str,
) -> None:
    """The disk the guard recorded at the kill decides, not the disk measured afterwards."""
    now = 1_760_003_000.0
    log = _write_jsonl(
        tmp_path / "guard.jsonl",
        [
            {
                "timestamp": _iso_at(now),
                "event_kind": "kill_rule_b",
                "rule": rule,
                "pid": 4242,
                "command": "pytest",
                "host_snapshot": {"swap_free_gb": disk_at_kill_gb},
            }
        ],
    )
    result = sem.classify_host_pressure_sigkill(
        returncode=-9,
        log_text="",
        repo_root=tmp_path,
        started_epoch=now - 1.0,
        finished_epoch=now + 1.0,
        child_pid=4242,
        env={
            "D3NEXUS_OOM_GUARD_LOG": str(log),
            "D3NEXUS_SIMULATE_FREE_DISK_GB": str(disk_now_gb),
        },
    )
    assert result is not None
    assert result["code"] == expected
    assert result["free_disk_gib"] == disk_at_kill_gb


def test_qgcch_ec_04_two_tier_sigkill_classifier_ignores_rc1_tracebacks_and_unrelated_kills(
    sem: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[QGCCH-EC-04] [Tier C - Integration] Two-tier SIGKILL classifier never masks rc=1 assertion tracebacks quoting signal-9 signatures on a < 10 GiB host and ignores concurrent unrelated-PID rule_b_critical entries."""
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    now = 1_760_000_000.0
    audit_log = _write_jsonl(
        tmp_path / "d3nexus-oom-guard.jsonl",
        [
            {
                "timestamp": _iso_at(now),
                "event_kind": "kill_rule_b",
                "rule": "rule_b_critical",
                "pid": 9999,
                "ppid": 9998,
                "pgid": 9999,
                "killed_pids": [9999],
                "rss_mb": 4096.0,
                "command": "cargo test",
                "host_snapshot": {"swap_used_gb": 3.2, "swap_free_gb": 4.5},
            }
        ],
    )
    env = {
        "D3NEXUS_OOM_GUARD_LOG": str(audit_log),
        "D3NEXUS_SIMULATE_SWAP_USED_GB": "3.2",
    }

    # Case (a): rc=1 pytest assertion traceback quoting BOTH bare SIGKILL and Cargo signature on a 4.5 GiB host
    # under memory pressure
    _fake_mac_memory(monkeypatch, sem, level=20, reclaimable_pct=10.0)
    monkeypatch.setattr(sem.os, "statvfs", lambda _p: _fake_statvfs(4.5))
    traceback_log = "\n".join(
        [
            '  File "tests/test_sig.py", line 42, in test_signal',
            "    assert sig == signal.SIGKILL",
            "AssertionError: assert sig == signal.SIGKILL",
            "E       AssertionError: expected (signal: 9, SIGKILL: kill) in stderr",
            ">       assert 'error: could not compile demo (signal: 9, SIGKILL: kill)' in out",
            "E   error: could not compile demo (signal: 9, SIGKILL: kill)",
        ]
    )
    res_a = sem.classify_host_pressure_sigkill(
        returncode=1,
        log_text=traceback_log,
        repo_root=repo_root,
        started_epoch=now - 2.0,
        finished_epoch=now + 1.0,
        child_pid=4242,
        child_pgid=4242,
        command=("pytest", "-q"),
        env=env,
    )
    assert res_a is None

    # Case (b): rc=-9 on a healthy 40.0 GiB host with concurrent unrelated pid=9999 rule_b_critical within +-1s
    monkeypatch.setattr(sem.os, "statvfs", lambda _p: _fake_statvfs(40.0))
    res_b = sem.classify_host_pressure_sigkill(
        returncode=-9,
        log_text="",
        repo_root=repo_root,
        started_epoch=now - 1.0,
        finished_epoch=now + 1.0,
        child_pid=4242,
        child_pgid=4242,
        command=("cargo", "test"),
        env=env,
    )
    assert res_b is None

    # Sibling repo prefix (/repo-other) must not false-match repo_root (/repo)
    sibling_log = _write_jsonl(
        tmp_path / "sibling-oom-guard.jsonl",
        [
            {
                "timestamp": _iso_at(now),
                "event_kind": "kill_rule_b",
                "rule": "rule_b_critical",
                "pid": 8888,
                "pgid": 8888,
                "killed_pids": [8888],
                "command": f"cargo test --manifest-path {repo_root}-other/Cargo.toml",
                "host_snapshot": {"swap_free_gb": 9.0},
            }
        ],
    )
    res_sibling = sem.classify_host_pressure_sigkill(
        returncode=-9,
        log_text="",
        repo_root=repo_root,
        started_epoch=now - 1.0,
        finished_epoch=now + 1.0,
        child_pid=4242,
        env={
            "D3NEXUS_OOM_GUARD_LOG": str(sibling_log),
            "D3NEXUS_SIMULATE_SWAP_USED_GB": "2.0",
        },
    )
    assert res_sibling is None


def test_qgcch_st_02_classify_host_pressure_sigkill_transitions_genuine_kills(
    sem: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[QGCCH-ST-02] [Tier C - Integration] classify_host_pressure_sigkill transitions genuine signal-9 and Cargo SIGKILL exits under OOM-guard rule_b_critical or low swap disk to host_low_swap_disk."""
    repo_root = tmp_path / "workspace"
    repo_root.mkdir()
    now = 1_760_000_500.0

    # Case (1): rc=-9 matching PID 4242 and repo path in rule_b_critical audit entry
    rule_b_log = _write_jsonl(
        tmp_path / "oom_rule_b.jsonl",
        [
            {
                "timestamp": _iso_at(now - 30.0),
                "event_kind": "kill_rule_b",
                "rule": "rule_b_critical",
                "pid": 4242,
                "killed_pids": [4242],
                "command": f"cargo test --manifest-path {repo_root}/Cargo.toml",
                "host_snapshot": {"swap_free_gb": 4.4},
            },
            {
                "timestamp": _iso_at(now),
                "event_kind": "kill_rule_b",
                "rule": "rule_b_critical",
                "pid": 4242,
                "ppid": 4200,
                "pgid": 4242,
                "killed_pids": [4242, 4243],
                "rss_mb": 3200.0,
                "command": f"rustc --out-dir {repo_root}/target/debug",
                "host_snapshot": {"swap_used_gb": 3.0, "swap_free_gb": 4.4},
            },
        ],
    )
    monkeypatch.setattr(sem.os, "statvfs", lambda _p: _fake_statvfs(4.4))
    case_1 = sem.classify_host_pressure_sigkill(
        returncode=-9,
        log_text="",
        repo_root=repo_root,
        started_epoch=now - 2.0,
        finished_epoch=now + 2.0,
        child_pid=4242,
        env={
            "D3NEXUS_OOM_GUARD_LOG": str(rule_b_log),
            "D3NEXUS_SIMULATE_SWAP_USED_GB": "3.0",
        },
    )
    assert case_1 is not None
    assert case_1["code"] == "host_low_swap_disk"
    assert case_1["oom_rule"] == "rule_b_critical"
    assert case_1["free_disk_gib"] == pytest.approx(4.4, abs=0.05)
    assert "d3nexus worktree-gc" in case_1["message"]
    assert "target/debug/incremental" in case_1["message"]

    # Case (2): Cargo rc=101 with strict signal-9 stderr on auditless 4.8 GiB host under memory pressure
    missing_log = tmp_path / "does_not_exist.jsonl"
    _fake_mac_memory(monkeypatch, sem, level=20, reclaimable_pct=10.0)
    monkeypatch.setattr(sem.os, "statvfs", lambda _p: _fake_statvfs(4.8))
    case_2 = sem.classify_host_pressure_sigkill(
        returncode=101,
        log_text="Compiling demo v0.1.0\nerror: could not compile demo (signal: 9, SIGKILL: kill)\n",
        repo_root=repo_root,
        started_epoch=now - 1.0,
        finished_epoch=now + 1.0,
        child_pid=5151,
        env={
            "D3NEXUS_OOM_GUARD_LOG": str(missing_log),
        },
    )
    assert case_2 is not None
    assert case_2["code"] == "host_low_swap_disk"
    assert case_2["free_disk_gib"] == pytest.approx(4.8, abs=0.05)
    assert "d3nexus worktree-gc" in case_2["message"]
    assert "target/debug/incremental" in case_2["message"]

    # Case (3): rc=137 matching kill_tier1 RAM entry on healthy 40.0 GiB free-disk host
    ram_log = _write_jsonl(
        tmp_path / "oom_tier1.jsonl",
        [
            {
                "timestamp": _iso_at(now),
                "event_kind": "kill_tier1",
                "rule": "rule_a_immediate_pid",
                "pid": 7777,
                "pgid": 7770,
                "killed_pids": [7777],
                "rss_mb": 12288.0,
                "command": f"cargo test --manifest-path {repo_root}/Cargo.toml",
                "host_snapshot": {"swap_used_gb": 0.2, "swap_free_gb": 40.0},
            }
        ],
    )
    monkeypatch.setattr(sem.os, "statvfs", lambda _p: _fake_statvfs(40.0))
    case_3 = sem.classify_host_pressure_sigkill(
        returncode=137,
        log_text="",
        repo_root=repo_root,
        started_epoch=now - 2.0,
        finished_epoch=now + 2.0,
        child_pid=None,
        env={
            "D3NEXUS_OOM_GUARD_LOG": str(ram_log),
            "D3NEXUS_SIMULATE_SWAP_USED_GB": "0.2",
        },
    )
    assert case_3 is not None
    assert case_3["code"] == "host_oom_guard_kill"
    assert case_3["oom_rule"] == "rule_a_immediate_pid"
    assert "rule_a_immediate_pid" in case_3["message"]


@pytest.mark.parametrize(
    ("log_line", "expected"),
    [
        ("error: could not compile demo (signal: 9, SIGKILL: kill)", True),
        (
            "Caused by: process didn't exit successfully: `rustc --crate-name x` (signal: 9, SIGKILL: kill)",
            True,
        ),
        (
            "process didn't exit successfully: `rustc` (signal: 9, SIGKILL: kill)",
            True,
        ),
        ("Killed: 9", True),
        ("clang: error: unable to execute command: terminated by signal 9", True),
        ("swiftc: crashed with signal 9", True),
        ("Compile terminated by signal 9", True),
        ("AssertionError: assert sig == signal.SIGKILL", False),
        ("E AssertionError: expected (signal: 9, SIGKILL: kill) in stderr", False),
        ("> assert 'Killed: 9' in out", False),
        ('File "test.py", line 12, in test_killed', False),
        ("normal test failure with SIGKILL mentioned", False),
    ],
)
def test_strict_sigkill_line_regex_and_audit_tail_and_preflight(
    sem: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    log_line: str,
    expected: bool,
) -> None:
    """Verify strict line-anchored SIGKILL matcher across compiler/OS and traceback lines."""
    assert sem._has_strict_sigkill_crash_line(log_line) is expected


def test_sigkill_tail_window_swap_sysctl_and_preflight_low_swap_disk(
    sem: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify >64 KiB JSONL tail reading, macOS sysctl vm.swapusage parsing, and preflight_low_swap_disk."""
    repo_root = tmp_path / "repo_tail"
    repo_root.mkdir()
    now = 1_760_001_000.0

    # Write > 70 KiB of prefix padding + malformed JSON + non-kill event + final valid kill record
    big_log = tmp_path / "large-oom-guard.jsonl"
    padding = json.dumps(
        {"timestamp": _iso_at(now - 3600), "event_kind": "heartbeat", "pad": "x" * 1024}
    )
    lines = [padding] * 70 + [
        "not-valid-json",
        json.dumps(
            {"timestamp": _iso_at(now), "event_kind": "low_disk_warning", "pid": 6161}
        ),
        json.dumps(
            {
                "timestamp": _iso_at(now),
                "event_kind": "kill_rule_b",
                "rule": "rule_b_critical",
                "pid": 6161,
                "killed_pids": [6161],
                "command": "pytest",
                "swap_free_gb": 4.2,
            }
        ),
    ]
    big_log.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Exercise sysctl vm.swapusage parser path (without D3NEXUS_SIMULATE_SWAP_USED_GB)
    monkeypatch.setattr(sem.sys, "platform", "darwin")
    monkeypatch.setattr(
        sem.subprocess,
        "run",
        lambda *_a, **_kw: subprocess.CompletedProcess(
            ["sysctl"],
            0,
            "total = 4096.00M  used = 2560.00M  free = 1536.00M  (encrypted)\n",
            "",
        ),
    )
    matched = sem.classify_host_pressure_sigkill(
        returncode=-9,
        log_text="",
        repo_root=repo_root,
        started_epoch=now - 1.0,
        finished_epoch=now + 1.0,
        child_pid=6161,
        env={
            "D3NEXUS_OOM_GUARD_LOG": str(big_log),
            "D3NEXUS_SIMULATE_FREE_DISK_GB": "4.2",
        },
    )
    assert matched is not None
    assert matched["code"] == "host_low_swap_disk"
    assert matched["oom_rule"] == "rule_b_critical"

    # preflight_low_swap_disk with explicit D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB threshold
    breached = sem.preflight_low_swap_disk(
        repo_root,
        env={
            "D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB": "15.0",
            "D3NEXUS_SIMULATE_FREE_DISK_GB": "11.5",
        },
    )
    assert breached is not None
    assert breached["code"] == "host_low_swap_disk"
    assert breached["free_disk_gib"] == pytest.approx(11.5, abs=0.05)
    assert "d3nexus worktree-gc" in breached["message"]

    healthy = sem.preflight_low_swap_disk(
        repo_root,
        env={
            "D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB": "15.0",
            "D3NEXUS_SIMULATE_FREE_DISK_GB": "25.0",
        },
    )
    assert healthy is None

    disabled = sem.preflight_low_swap_disk(
        repo_root,
        env={
            "D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB": "0",
            "D3NEXUS_SIMULATE_FREE_DISK_GB": "5.0",
        },
    )
    assert disabled is None

    # Live non-hermetic darwin auto-preflight below 5 GiB under memory pressure
    _fake_mac_memory(monkeypatch, sem, level=20, reclaimable_pct=10.0)
    auto_live = sem.preflight_low_swap_disk(
        repo_root, env={"D3NEXUS_SIMULATE_FREE_DISK_GB": "4.0"}
    )
    assert auto_live is not None
    assert auto_live["code"] == "host_low_swap_disk"

    # Hermetic env skips auto-preflight unless D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB is set
    assert (
        sem.preflight_low_swap_disk(
            repo_root,
            env={
                "PYTEST_CURRENT_TEST": "x::y",
                "D3NEXUS_SIMULATE_FREE_DISK_GB": "4.0",
            },
        )
        is None
    )


def test_sigkill_and_preflight_fallback_edge_cases(
    sem: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify OOM-guard path resolution, timestamp/log fallbacks, sysctl/statvfs degradation, and preflight guards."""
    repo_root = tmp_path / "edge_repo"
    repo_root.mkdir()
    now = 1_760_002_000.0

    # REAL_HOME / HOME log path resolution + Z timestamp suffix + missing swap_free_gb -> RAM kill
    fake_home = tmp_path / "fake_home"
    default_log = fake_home / "Library" / "Logs" / "d3nexus-oom-guard.jsonl"
    _write_jsonl(
        default_log,
        [
            {"timestamp": "not-a-timestamp", "event_kind": "kill_tier1", "pid": 3131},
            {"timestamp": "", "event_kind": "kill_tier1", "pid": 3131},
            {"timestamp": 12345, "event_kind": "kill_tier1", "pid": 3131},
            {
                "timestamp": _iso_at(now - 60.0),
                "event_kind": "kill_tier1",
                "pid": 3131,
            },
            {
                "timestamp": dt.datetime.fromtimestamp(
                    now, tz=dt.timezone.utc
                ).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "event_kind": "kill_tier1",
                "rule": "rule_b_sustained",
                "pid": 3131,
                "rss_mb": 6000.0,
                "command": "pytest",
            },
        ],
    )
    # Append a blank line to exercise blank-line skipping in _tail_oom_guard_records
    with default_log.open("a", encoding="utf-8") as fh:
        fh.write("\n")

    assert sem._resolve_oom_guard_log_path({"REAL_HOME": str(fake_home)}) == default_log
    assert sem._resolve_oom_guard_log_path({"HOME": str(fake_home)}) == default_log
    assert sem._contains_path_boundary("pytest /tmp", "/") is False

    ram_hit = sem.classify_host_pressure_sigkill(
        returncode=137,
        log_text="",
        repo_root=repo_root,
        started_epoch=now - 1.0,
        finished_epoch=now + 1.0,
        child_pid=3131,
        env={
            "REAL_HOME": str(fake_home),
            "D3NEXUS_SIMULATE_FREE_DISK_GB": "30.0",
            "D3NEXUS_SIMULATE_SWAP_USED_GB": "0.1",
        },
    )
    assert ram_hit is not None
    assert ram_hit["code"] == "host_oom_guard_kill"
    assert "rss=6000MB" in ram_hit["message"]

    # Invalid simulated numbers fall through safely; OSError on statvfs/sysctl/log open degrades cleanly
    assert sem._parse_optional_non_negative_float("not-float") is None
    assert sem._parse_optional_non_negative_float("-2.0") is None
    assert sem._parse_optional_non_negative_float("nan") is None

    def _boom_statvfs(_p: Any) -> Any:
        raise OSError("statvfs failed")

    monkeypatch.setattr(sem.os, "statvfs", _boom_statvfs)
    assert sem._read_free_disk_gib(repo_root, {}) is None

    monkeypatch.setattr(sem.sys, "platform", "linux")
    assert sem._read_swap_used_gb({}) == 0.0
    assert (
        sem.preflight_low_swap_disk(
            repo_root,
            env={
                "D3NEXUS_SIMULATE_FREE_DISK_GB": "4.0",
                "D3NEXUS_SIMULATE_SWAP_USED_GB": "3.0",
            },
        )
        is None
    )

    monkeypatch.setattr(sem.sys, "platform", "darwin")
    monkeypatch.setattr(
        sem.subprocess,
        "run",
        lambda *_a, **_kw: (_ for _ in ()).throw(OSError("sysctl missing")),
    )
    assert sem._read_swap_used_gb({}) == 0.0
    monkeypatch.setattr(
        sem.subprocess,
        "run",
        lambda *_a, **_kw: subprocess.CompletedProcess(["sysctl"], 1, "", "err"),
    )
    assert sem._read_swap_used_gb({}) == 0.0
    monkeypatch.setattr(
        sem.subprocess,
        "run",
        lambda *_a, **_kw: subprocess.CompletedProcess(
            ["sysctl"], 0, "unparseable", ""
        ),
    )
    assert sem._read_swap_used_gb({}) == 0.0

    # preflight_low_swap_disk bypasses on held slot, critical_floor <= 0, or healthy live darwin host
    _fake_mac_memory(monkeypatch, sem, level=20, reclaimable_pct=10.0)
    assert (
        sem.preflight_low_swap_disk(
            repo_root,
            env={
                "D3NEXUS_HEAVY_SLOT_HELD_DIR": str(tmp_path),
                "D3NEXUS_SIMULATE_FREE_DISK_GB": "4.0",
                "D3NEXUS_SIMULATE_SWAP_USED_GB": "3.0",
            },
        )
        is None
    )
    assert (
        sem.preflight_low_swap_disk(
            repo_root,
            env={
                "D3NEXUS_LOW_SWAP_DISK_CRITICAL_GB": "0",
                "D3NEXUS_SIMULATE_FREE_DISK_GB": "4.0",
                "D3NEXUS_SIMULATE_SWAP_USED_GB": "3.0",
            },
        )
        is None
    )
    assert (
        sem.preflight_low_swap_disk(
            repo_root,
            env={
                "D3NEXUS_SIMULATE_FREE_DISK_GB": "30.0",
                "D3NEXUS_SIMULATE_SWAP_USED_GB": "3.0",
            },
        )
        is None
    )


def test_qgcch_ar_02_run_bench_holds_heavy_slot_and_exports_held_dir(
    host_tuning: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[QGCCH-AR-02] [Tier C - Integration] scripts/host_tuning.py run_bench holds a host heavy capability slot across benchmark rounds and exports D3NEXUS_HEAVY_SLOT_HELD_DIR to children."""
    lock_dir = tmp_path / "locks"
    monkeypatch.delenv("D3NEXUS_HEAVY_SLOT_HELD_DIR", raising=False)
    monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(lock_dir))
    monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "1")

    observed: list[tuple[dict[str, Any], str | None, bool]] = []
    clock_now = [100.0]

    def probe_runner(
        argv: list[str],
        env: Mapping[str, str],
        cwd: Path | None,
        timeout: float,
    ) -> tuple[int | None, str]:
        slot_lock = lock_dir / "heavy_quality_slot_1.lock"
        assert slot_lock.is_file(), (
            "heavy_quality_slot_1.lock must exist during run_bench"
        )
        meta = json.loads(slot_lock.read_text(encoding="utf-8"))
        # Verify the lock is exclusively held via non-blocking flock probe
        fd = os.open(slot_lock, os.O_RDWR)
        is_locked = False
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                is_locked = True
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
        observed.append((meta, env.get("D3NEXUS_HEAVY_SLOT_HELD_DIR"), is_locked))
        clock_now[0] += 1.0
        return 0, ""

    result = host_tuning.run_bench(
        ["cargo", "test", "--no-run"],
        ["4", "8"],
        runs=2,
        env_var="CARGO_BUILD_JOBS",
        cwd=tmp_path,
        max_load=100.0,
        settle_seconds=1.0,
        timeout=30.0,
        load_reader=lambda: 0.1,
        sleep=lambda _s: None,
        clock=lambda: clock_now[0],
        runner=probe_runner,
    )

    assert len(result["arms"]) == 2
    assert len(observed) == 4
    expected_held_dir = str(lock_dir.resolve())
    for meta, held_dir, is_locked in observed:
        assert meta["provider_id"] == "host_tuning"
        assert meta["capability"] == "bench"
        assert meta["slot"] == 1
        assert held_dir == expected_held_dir
        assert is_locked is True

    # Lock must be released cleanly once run_bench returns
    slot_lock = lock_dir / "heavy_quality_slot_1.lock"
    fd = os.open(slot_lock, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)

    # slot_count == 0 yields slot_idx is None and works cleanly without injecting held_dir
    monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "0")
    unlocked_envs: list[str | None] = []

    def unlocked_runner(
        argv: list[str],
        env: Mapping[str, str],
        cwd: Path | None,
        timeout: float,
    ) -> tuple[int | None, str]:
        unlocked_envs.append(env.get("D3NEXUS_HEAVY_SLOT_HELD_DIR"))
        return 0, ""

    res_unlocked = host_tuning.run_bench(
        ["tool"],
        ["4", "8"],
        runs=1,
        env_var="JOBS",
        cwd=tmp_path,
        max_load=100.0,
        settle_seconds=1.0,
        timeout=30.0,
        load_reader=lambda: 0.1,
        sleep=lambda _s: None,
        clock=lambda: clock_now[0],
        runner=unlocked_runner,
    )
    assert len(res_unlocked["arms"]) == 2
    assert unlocked_envs == [None, None]


def test_qgcch_fr_03_fake_ollama_happens_before_and_snapshot_directory_heartbeat_isolation(
    local_review_mods: tuple[ModuleType, ModuleType],
    kfhm_mod: ModuleType,
    tmp_path: Path,
) -> None:
    """[QGCCH-FR-03] [Tier C - Integration] FakeOllama records non-streaming requests before Content-Length flush under 100-iteration concurrency and _snapshot_directory ignores transient quality_active heartbeats."""
    local_review, test_local_review = local_review_mods

    # Part 1: 100 rapid probe() calls against FakeOllama immediately indexing fake.requests[-1]
    fake = test_local_review.FakeOllama()
    try:
        fake.show = (200, {"parameters": "num_ctx 65536"})
        for idx in range(100):
            model_name = f"model-{idx}"
            ctx = local_review.probe(fake.url, model_name)
            assert ctx == 65536
            assert len(fake.requests) == idx + 1
            path, body, _started, _finished = fake.requests[-1]
            assert path == "/api/show"
            assert body == {"model": model_name}

        # Non-200 error reply also records request before Content-Length flush
        fake.chat_replies = [(500, "err-body", "")]
        err_reply = local_review.chat(
            fake.url, "m-err", "sys", "usr", {"num_predict": 10}, 5
        )
        assert err_reply.error == "HTTP 500: err-body"
        assert fake.requests[-1][0] == "/api/chat"
        assert fake.requests[-1][1]["model"] == "m-err"

        # Non-streaming POST /api/chat (stream=False) also records before Content-Length flush
        fake.chat_replies = [(200, "Verdict: PASS", "stop")]
        req = urllib.request.Request(
            f"{fake.url}/api/chat",
            data=json.dumps({"model": "m-nonstream", "stream": False}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        assert payload["done"] is True
        assert fake.requests[-1][0] == "/api/chat"
        assert fake.requests[-1][1]["model"] == "m-nonstream"

        # Streaming timeout probe still works and records timing after stream
        fake.chunk_delay = 0.4
        timeout_reply = local_review.chat(
            fake.url, "m-stream", "sys", "usr", {"num_predict": 10}, 1
        )
        assert timeout_reply.error == "timed out after 1 seconds"
    finally:
        fake.close()

    # Part 2: _snapshot_directory ignores ambient quality_active / lock / tmp heartbeats
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    active_epic = state_dir / "active_epic.md"
    active_epic.write_text("# Epic\nstatus: active\n", encoding="utf-8")

    pre_snapshot = kfhm_mod._snapshot_directory(state_dir)
    assert pre_snapshot is not None
    assert "active_epic.md" in pre_snapshot

    stop_writer = threading.Event()
    writer_ready = threading.Event()

    def heartbeat_writer() -> None:
        counter = 0
        while not stop_writer.is_set():
            counter += 1
            (state_dir / "quality_active.json").write_text(
                json.dumps({"tick": counter}), encoding="utf-8"
            )
            (state_dir / ".quality_active.lock").write_text(
                str(counter), encoding="utf-8"
            )
            (state_dir / "worker.lock").write_text(str(counter), encoding="utf-8")
            (state_dir / "atomic.tmp").write_text(str(counter), encoding="utf-8")
            tmp_state = state_dir / ".tmp-state"
            tmp_state.write_text(str(counter), encoding="utf-8")
            writer_ready.set()
            tmp_state.unlink(missing_ok=True)
            time.sleep(0.002)

    writer = threading.Thread(target=heartbeat_writer, daemon=True)
    writer.start()
    try:
        assert writer_ready.wait(timeout=5.0)
        for _ in range(25):
            post_snapshot = kfhm_mod._snapshot_directory(state_dir)
            assert post_snapshot == pre_snapshot
    finally:
        stop_writer.set()
        writer.join(timeout=5.0)

    # Confirm final transient files present on disk still match pre_snapshot
    (state_dir / "quality_active.json").write_text('{"tick": 999}', encoding="utf-8")
    (state_dir / ".quality_active.lock").write_text("999", encoding="utf-8")
    (state_dir / "worker.lock").write_text("999", encoding="utf-8")
    (state_dir / "atomic.tmp").write_text("999", encoding="utf-8")
    (state_dir / ".tmp-state").write_text("999", encoding="utf-8")
    assert kfhm_mod._snapshot_directory(state_dir) == pre_snapshot

    # Non-excluded state file mutation MUST still be detected
    active_epic.write_text("# Epic\nstatus: mutated\n", encoding="utf-8")
    mutated_snapshot = kfhm_mod._snapshot_directory(state_dir)
    assert mutated_snapshot != pre_snapshot
