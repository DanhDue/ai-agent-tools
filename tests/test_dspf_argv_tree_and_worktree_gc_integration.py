"""Tier C1 integration tests for Task 01: CLI-scoped agy_effort_args, single-fork process-tree reaper, and dead-PID review worktree GC.

Covers BDD Scenarios:
- DSPF-HP-01: agy_effort_args and build_dispatch_argv omit --effort exclusively on effort-suffixed agy models while preserving non-suffixed agy, claude, and codex flags and live-store hygiene
- DSPF-EC-01: Single-fork ps table parses BSD/Linux CPU times, performs zero extra per-PID ps forks for protection checks, skips Z zombies, and honors the shared 1.5s teardown budget
- DSPF-ST-01: terminate_process_tree reaps both start_new_session=True SIG_IGN lock-holders and grandchildren detached inside a SIGTERM handler after parent exit
- DSPF-AR-01: review_worktree entry and worktree_gc auto-prune detached or marker-owned dead-PID review worktrees while preserving live-PID, branch-attached, and unknown unregistered directories
- DSPF-FR-01: is_unrecognized_model_output separates model-entitlement errors from 401 and 429 errors and initial or mid-grace ps failures preserve captured targets and fall back to protected os.killpg
"""

from __future__ import annotations

import errno
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
PERSONA_CONFIG_SCRIPT = SCRIPTS_DIR / "persona_config.py"
PROCESS_SAFETY_SCRIPT = SCRIPTS_DIR / "_process_safety.py"
PROOF_WORKSPACE_SCRIPT = DEV_IMPL_SCRIPTS / "proof_workspace.py"
WORKTREE_GC_SCRIPT = SCRIPTS_DIR / "worktree_gc.py"

_AMBIENT_STATE_EXCLUSIONS: tuple[str, ...] = (
    "quality_active.json",
    ".quality_active.lock",
)


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    parent = str(path.parent)
    inserted = False
    if parent not in sys.path:
        sys.path.insert(0, parent)
        inserted = True
    try:
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(name, None)
        raise
    finally:
        if inserted:
            try:
                sys.path.remove(parent)
            except ValueError:
                pass
    return mod


def _snapshot_tree(
    root: Path, *, exclude_live_noise: bool = False
) -> dict[str, tuple[str, str]]:
    """Snapshot files and symlinks under `root` as `{rel_posix: (kind, sha256_or_target)}`."""
    if not root.exists():
        return {}
    snap: dict[str, tuple[str, str]] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        filenames.sort()
        base = Path(dirpath)
        for fname in filenames:
            if exclude_live_noise and (
                fname in _AMBIENT_STATE_EXCLUSIONS or fname.endswith((".lock", ".tmp"))
            ):
                continue
            p = base / fname
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                snap[rel] = ("symlink", os.readlink(p))
            else:
                try:
                    digest = hashlib.sha256(p.read_bytes()).hexdigest()
                except OSError:
                    continue
                snap[rel] = ("file", digest)
    return snap


def _clean_git_env() -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_")
        and k not in ("D3NEXUS_DISK_MIN_GB", "D3NEXUS_DISK_WARN_GB")
    }
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_AUTHOR_NAME"] = "DSPF Test"
    env["GIT_AUTHOR_EMAIL"] = "dspf@example.invalid"
    env["GIT_COMMITTER_NAME"] = "DSPF Test"
    env["GIT_COMMITTER_EMAIL"] = "dspf@example.invalid"
    return env


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(cwd), *args],
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc.stdout.strip()


def _find_dead_pids(count: int, start: int = 999999) -> list[int]:
    """Return `count` guaranteed-dead PIDs (`os.kill(pid, 0)` raises `ProcessLookupError`)."""
    dead: list[int] = []
    candidate = start
    while len(dead) < count and candidate > 10000:
        if candidate != os.getpid():
            try:
                os.kill(candidate, 0)
            except ProcessLookupError:
                dead.append(candidate)
            except PermissionError:
                pass
        candidate -= 1
    assert len(dead) == count, f"Could not find {count} dead PIDs"
    return dead


def _pid_is_gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


# ---------------------------------------------------------------------------
# DSPF-HP-01
# ---------------------------------------------------------------------------


def test_dspf_hp_01_agy_effort_args_cli_scope_and_live_store_sentinel(
    tmp_path: Path,
) -> None:
    """[DSPF-HP-01] [Tier C - Integration] agy_effort_args and build_dispatch_argv omit --effort exclusively on effort-suffixed agy models while preserving non-suffixed agy, claude, and codex flags and live-store hygiene."""
    pc = _load_module("persona_config", PERSONA_CONFIG_SCRIPT)

    live_state_dir = REPO_ROOT / ".devtool" / "state"
    sim_real_home = tmp_path / "sim_real_home"
    (sim_real_home / ".d3nexus").mkdir(parents=True)
    (sim_real_home / ".d3nexus" / "sentinel.json").write_text(
        '{"ok": true}\n', encoding="utf-8"
    )

    state_before = _snapshot_tree(live_state_dir, exclude_live_noise=True)
    home_before = _snapshot_tree(sim_real_home, exclude_live_noise=True)

    # Direct agy_effort_args unit coverage across suffixed, non-suffixed, none, and extra-high aliases.
    assert pc.agy_effort_args("gemini-4-neon-xhigh", "xhigh") == []
    assert pc.agy_effort_args("gemini-4-argon-high", "high") == []
    assert pc.agy_effort_args("claude-opus-5-5-high", "high") == []
    assert pc.agy_effort_args("gemini-4-carbon-MEDIUM", "medium") == []
    assert pc.agy_effort_args("custom-extra-high", "xhigh") == []
    assert pc.agy_effort_args("gemini-3.8-flash", "high") == ["--effort", "high"]
    assert pc.agy_effort_args("gemini-3.8-flash", "extra-high") == ["--effort", "xhigh"]
    assert pc.agy_effort_args("gemini-3.8-flash", "extra_high") == ["--effort", "xhigh"]
    assert pc.agy_effort_args("gemini-3.8-flash", "none") == []
    assert pc.agy_effort_args("gemini-3.8-flash", "") == []

    def _binding(cli: str, model_id: str, effort: str) -> Any:
        return pc.PersonaBinding(
            persona="programmer",
            alias="test",
            cli=cli,
            model_id=model_id,
            effort=effort,
            quota_pool="gemini5h",
            fallback_alias=None,
            sources={"model": "test", "effort": "test"},
        )

    # Effort-suffixed cli == "agy" omits --effort in both read-only and write modes.
    for model_id, effort in (
        ("gemini-4-neon-xhigh", "xhigh"),
        ("gemini-4-argon-high", "high"),
        ("claude-opus-5-5-high", "high"),
    ):
        for mode in ("read-only", "write"):
            argv = pc.build_dispatch_argv(_binding("agy", model_id, effort), mode)
            assert "--model" in argv
            assert argv[argv.index("--model") + 1] == model_id
            assert "--effort" not in argv, (
                f"Unexpected --effort for agy {model_id}: {argv}"
            )

    # Non-suffixed cli == "agy" retains --effort.
    for mode in ("read-only", "write"):
        flash_argv = pc.build_dispatch_argv(
            _binding("agy", "gemini-3.8-flash", "high"), mode
        )
        idx = flash_argv.index("--effort")
        assert flash_argv[idx : idx + 2] == ["--effort", "high"]

    # cli == "claude" retains --effort even when model_id ends with -high.
    for mode in ("read-only", "write"):
        claude_argv = pc.build_dispatch_argv(
            _binding("claude", "claude-opus-4-high", "high"), mode
        )
        idx = claude_argv.index("--effort")
        assert claude_argv[idx : idx + 2] == ["--effort", "high"]

    # cli == "codex" retains _CODEX_EFFORT_MAP mapping untouched.
    codex_xhigh = pc.build_dispatch_argv(
        _binding("codex", "gpt-6.1-sol", "xhigh"), "write"
    )
    assert "model_reasoning_effort=extra-high" in codex_xhigh
    codex_high = pc.build_dispatch_argv(
        _binding("codex", "gpt-6.1-sol", "high"), "read-only"
    )
    assert "model_reasoning_effort=high" in codex_high

    # Live-store sentinel excluding heartbeat/lock/tmp noise remains byte-identical.
    assert _snapshot_tree(live_state_dir, exclude_live_noise=True) == state_before
    assert _snapshot_tree(sim_real_home, exclude_live_noise=True) == home_before


# ---------------------------------------------------------------------------
# DSPF-EC-01
# ---------------------------------------------------------------------------


def test_dspf_ec_01_single_fork_ps_cpu_parser_zombie_skip_and_shared_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DSPF-EC-01] [Tier C - Integration] Single-fork ps table parses BSD/Linux CPU times, performs zero extra per-PID ps forks for protection checks, skips Z zombies, and honors the shared 1.5s teardown budget."""
    ps = _load_module("_process_safety", PROCESS_SAFETY_SCRIPT)

    # 1. BSD and Linux CPU time parser checks.
    assert ps._parse_ps_cpu_seconds("01:23.45") == pytest.approx(83.45)
    assert ps._parse_ps_cpu_seconds("1:02:03.40") == pytest.approx(3723.4)
    assert ps._parse_ps_cpu_seconds("2-01:02:03") == pytest.approx(176523.0)
    assert ps._parse_ps_cpu_seconds("00:01:15") == pytest.approx(75.0)
    assert ps._parse_ps_cpu_seconds("") == 0.0
    assert ps._parse_ps_cpu_seconds("not-a-time") == 0.0
    assert ps._parse_ps_cpu_seconds("1:2:3:4") == 0.0

    # 2. Single-fork ps table with 10 descendant rows (including BSD/Linux times, a 5-col row, and a Z+ zombie).
    root_pid = 50000
    zombie_pid = 50009
    ps_table = "\n".join(
        [
            "    1     0     1 Ss    00:10.00 /sbin/launchd",
            "50000     1 50000 Ss    01:23.45 python3 worker_root.py",
            "50001 50000 50001 Ss    1:02:03.40 python3 pytest_worker_1.py",
            "50002 50000 50002 S     2-01:02:03 python3 pytest_worker_2.py",
            "50003 50001 50001 S     00:01:15 python3 helper_3.py",
            "50004 50001 50004 S     00:00.50 python3 helper_4.py",
            "50005 50002 50005 S     00:00.25 python3 helper_5.py",
            "50006 50003 50006 R     00:00.10 python3 helper_6.py",
            "50007 50004 50007 S     00:00.05 python3 helper_7.py",
            "50008 50005 50008 S     00:00.00",  # 5-column legacy fixture row
            f"{zombie_pid} 50000 {zombie_pid} Z+    00:00.00 <defunct>",
            "60000     1 60000 S     99:59.00 unrelated_process",
        ]
    )

    subprocess_calls: list[list[str]] = []

    def fake_subprocess_run(
        cmd: list[str], *_args: Any, **_kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        subprocess_calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, stdout=ps_table, stderr="")

    monkeypatch.setattr(ps.subprocess, "run", fake_subprocess_run)

    snap = ps.collect_descendant_tree_snapshot(root_pid)
    assert snap.discovery_ok is True
    assert len(subprocess_calls) == 1, (
        f"Expected exactly 1 ps fork (0 per-PID forks), saw {len(subprocess_calls)}: {subprocess_calls}"
    )
    assert subprocess_calls[0] == [
        "ps",
        "-axo",
        "pid=,ppid=,pgid=,stat=,time=,command=",
    ]
    assert zombie_pid not in snap.live_pids
    assert zombie_pid not in snap.live_pgids
    assert snap.live_pids == frozenset(range(50000, 50009))
    assert 60000 not in snap.live_pids
    expected_cpu = 83.45 + 3723.4 + 176523.0 + 75.0 + 0.50 + 0.25 + 0.10 + 0.05
    assert snap.total_cpu_seconds == pytest.approx(expected_cpu)

    # Wrapper returns matching sets.
    pids_set, pgids_set = ps.collect_descendant_pids_and_pgids(root_pid)
    assert pids_set == set(snap.live_pids)
    assert pgids_set == set(snap.live_pgids)

    # 3. terminate_process_tree skips SIGKILL on Z+ zombie and honors shared grace + 0.5s bound under slow ps.
    kill_calls: list[tuple[int, int]] = []
    killpg_calls: list[tuple[int, int]] = []

    def fake_kill(pid: int, sig: int) -> None:
        kill_calls.append((pid, sig))

    def fake_killpg(pgid: int, sig: int) -> None:
        killpg_calls.append((pgid, sig))

    def slow_ps_run(
        cmd: list[str], *_args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        timeout_val = float(kwargs.get("timeout", 0.5))
        # Simulate slow ps taking 0.25s (or timing out if remaining timeout < 0.25s).
        if timeout_val < 0.25:
            time.sleep(timeout_val)
            raise subprocess.TimeoutExpired(cmd, timeout_val)
        time.sleep(0.25)
        return subprocess.CompletedProcess(cmd, 0, stdout=ps_table, stderr="")

    monkeypatch.setattr(ps.subprocess, "run", slow_ps_run)
    monkeypatch.setattr(ps.os, "kill", fake_kill)
    monkeypatch.setattr(ps.os, "killpg", fake_killpg)

    grace = 0.3
    t0 = time.monotonic()
    res = ps.terminate_process_tree(root_pid, grace_seconds=grace)
    elapsed = time.monotonic() - t0

    assert elapsed <= grace + 0.5 + 0.15, (
        f"Exceeded shared teardown budget (grace={grace}s + 0.5s): took {elapsed:.3f}s"
    )
    assert (zombie_pid, signal.SIGKILL) not in kill_calls
    assert (zombie_pid, signal.SIGTERM) not in kill_calls
    assert (zombie_pid, signal.SIGKILL) not in killpg_calls
    assert any(
        sig == signal.SIGKILL and pid == 50001 for pid, sig in kill_calls
    ) or any(sig == signal.SIGKILL and pg == 50001 for pg, sig in killpg_calls)
    assert isinstance(res, ps.TreeTerminationResult)


# ---------------------------------------------------------------------------
# DSPF-ST-01
# ---------------------------------------------------------------------------


def test_dspf_st_01_terminate_process_tree_reaps_sig_ign_flock_and_sigterm_forked_grandchild(
    tmp_path: Path,
) -> None:
    """[DSPF-ST-01] [Tier C - Integration] terminate_process_tree reaps both start_new_session=True SIG_IGN lock-holders and grandchildren detached inside a SIGTERM handler after parent exit."""
    ps = _load_module("_process_safety", PROCESS_SAFETY_SCRIPT)

    lock_path = tmp_path / "test-state-demo.lock"
    ready_a = tmp_path / "ready_a.json"
    ready_b = tmp_path / "ready_b.json"
    ready_g = tmp_path / "ready_g.json"

    # Child A: start_new_session=True, ignores SIGTERM, holds exclusive flock on lock_path.
    child_a_script = tmp_path / "child_a.py"
    child_a_script.write_text(
        "\n".join(
            [
                "import fcntl, json, os, pathlib, signal, sys, time",
                "signal.signal(signal.SIGTERM, signal.SIG_IGN)",
                "lock_path = pathlib.Path(sys.argv[1])",
                "ready_path = pathlib.Path(sys.argv[2])",
                "fh = open(lock_path, 'a+', encoding='utf-8')",
                "fcntl.flock(fh.fileno(), fcntl.LOCK_EX)",
                "ready_path.write_text(json.dumps({'pid': os.getpid(), 'pgid': os.getpgrp()}), encoding='utf-8')",
                "while True:",
                "    time.sleep(0.5)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    # Grandchild G: detached start_new_session=True process spawned inside Child B's SIGTERM handler.
    grandchild_script = tmp_path / "grandchild_g.py"
    grandchild_script.write_text(
        "\n".join(
            [
                "import json, os, pathlib, signal, sys, time",
                "signal.signal(signal.SIGTERM, signal.SIG_IGN)",
                "ready_path = pathlib.Path(sys.argv[1])",
                "ready_path.write_text(json.dumps({'pid': os.getpid(), 'pgid': os.getpgrp()}), encoding='utf-8')",
                "while True:",
                "    time.sleep(0.5)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    # Child B: traps SIGTERM, spawns detached Grandchild G after root exits, waits briefly so G is observable, then exits.
    child_b_script = tmp_path / "child_b.py"
    child_b_script.write_text(
        "\n".join(
            [
                "import json, os, pathlib, signal, subprocess, sys, time",
                "ready_b = pathlib.Path(sys.argv[1])",
                "g_script = sys.argv[2]",
                "ready_g = sys.argv[3]",
                "triggered = {'done': False}",
                "def _on_term(_signum, _frame):",
                "    if triggered['done']:",
                "        return",
                "    triggered['done'] = True",
                "    subprocess.Popen([sys.executable, g_script, ready_g], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)",
                "    time.sleep(0.12)",
                "    os._exit(0)",
                "signal.signal(signal.SIGTERM, _on_term)",
                "ready_b.write_text(json.dumps({'pid': os.getpid(), 'pgid': os.getpgrp()}), encoding='utf-8')",
                "while True:",
                "    time.sleep(0.5)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    # Root parent spawns Child A (start_new_session=True) and Child B, then exits immediately on SIGTERM.
    parent_script = tmp_path / "parent.py"
    parent_script.write_text(
        "\n".join(
            [
                "import os, signal, subprocess, sys, time",
                "def _on_term(_signum, _frame):",
                "    os._exit(0)",
                "signal.signal(signal.SIGTERM, _on_term)",
                "subprocess.Popen([sys.executable, sys.argv[1], sys.argv[2], sys.argv[3]], start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)",
                "subprocess.Popen([sys.executable, sys.argv[4], sys.argv[5], sys.argv[6], sys.argv[7]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)",
                "while True:",
                "    time.sleep(0.5)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    parent = subprocess.Popen(
        [
            sys.executable,
            str(parent_script),
            str(child_a_script),
            str(lock_path),
            str(ready_a),
            str(child_b_script),
            str(ready_b),
            str(grandchild_script),
            str(ready_g),
        ],
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    tracked_pids: list[int] = [parent.pid]
    try:
        wait_deadline = time.monotonic() + 5.0
        while time.monotonic() < wait_deadline:
            if ready_a.is_file() and ready_b.is_file():
                break
            time.sleep(0.02)
        assert ready_a.is_file(), "Child A did not acquire lock in time"
        assert ready_b.is_file(), "Child B did not start in time"

        pid_a = int(json.loads(ready_a.read_text(encoding="utf-8"))["pid"])
        pid_b = int(json.loads(ready_b.read_text(encoding="utf-8"))["pid"])
        tracked_pids.extend([pid_a, pid_b])

        # Verify lock is genuinely held before termination.
        with (
            open(lock_path, "a+", encoding="utf-8") as check_fh,
            pytest.raises(BlockingIOError),
        ):
            fcntl.flock(check_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

        t0 = time.monotonic()
        res = ps.terminate_process_tree(parent.pid, grace_seconds=0.35)
        parent.wait(timeout=1.0)
        elapsed = time.monotonic() - t0

        assert elapsed < 1.5, (
            f"terminate_process_tree took {elapsed:.3f}s (expected < 1.5s)"
        )
        assert res.discovery_ok is True
        assert res.used_pgid_fallback is False
        assert ready_g.is_file(), (
            "Child B SIGTERM handler did not spawn detached grandchild G"
        )
        pid_g = int(json.loads(ready_g.read_text(encoding="utf-8"))["pid"])
        tracked_pids.append(pid_g)

        for target_pid in (parent.pid, pid_a, pid_b, pid_g):
            with pytest.raises(ProcessLookupError):
                os.kill(target_pid, 0)

        # Immediate non-blocking flock acquisition must succeed without contention.
        with open(lock_path, "a+", encoding="utf-8") as verify_fh:
            fcntl.flock(verify_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(verify_fh.fileno(), fcntl.LOCK_UN)
    finally:
        for extra_pid in tracked_pids:
            if not _pid_is_gone(extra_pid):
                try:
                    os.kill(extra_pid, signal.SIGKILL)
                except OSError:
                    pass
        if ready_g.is_file():
            try:
                g_pid = int(json.loads(ready_g.read_text(encoding="utf-8"))["pid"])
                if not _pid_is_gone(g_pid):
                    os.kill(g_pid, signal.SIGKILL)
            except (OSError, ValueError, KeyError):
                pass
        if parent.poll() is None:
            try:
                parent.kill()
                parent.wait(timeout=1.0)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# DSPF-AR-01
# ---------------------------------------------------------------------------


def test_dspf_ar_01_review_worktree_and_worktree_gc_prune_dead_pid_orphans_safely(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DSPF-AR-01] [Tier C - Integration] review_worktree entry and worktree_gc auto-prune detached or marker-owned dead-PID review worktrees while preserving live-PID, branch-attached, and unknown unregistered directories."""
    pw = _load_module("proof_workspace", PROOF_WORKSPACE_SCRIPT)
    gc = _load_module("worktree_gc", WORKTREE_GC_SCRIPT)

    assert len(gc.BUCKETS) == 6

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "DSPF Test")
    _git(repo, "config", "user.email", "dspf@example.invalid")
    (repo / ".gitignore").write_text(".worktrees/\n.devtool/state/\n", encoding="utf-8")
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    head_sha = _git(repo, "rev-parse", "HEAD")

    dead_detached, dead_branch, dead_rogue, dead_unreg_owned = _find_dead_pids(4)
    live_pid = os.getpid()
    wt_root = repo / ".worktrees"
    wt_root.mkdir(parents=True, exist_ok=True)

    # 1. Detached marker-stamped dead-PID review worktree with dirty untracked files.
    stale_wt = wt_root / f"stale-review-{dead_detached}"
    _git(repo, "worktree", "add", "-q", "--detach", str(stale_wt), head_sha)
    (stale_wt / pw.REVIEW_WORKTREE_MARKER).write_text(
        json.dumps({"owner_pid": dead_detached, "kind": "review_worktree"}) + "\n",
        encoding="utf-8",
    )
    (stale_wt / "dirty_untracked.txt").write_text("crash residue\n", encoding="utf-8")

    # 2. Unregistered directory WITH .d3nexus_review_worktree marker and dead PID.
    unreg_owned = wt_root / f"unreg-review-{dead_unreg_owned}"
    unreg_owned.mkdir(parents=True)
    (unreg_owned / pw.REVIEW_WORKTREE_MARKER).write_text(
        json.dumps({"owner_pid": dead_unreg_owned, "kind": "review_worktree"}) + "\n",
        encoding="utf-8",
    )
    (unreg_owned / "leftover.log").write_text("orphan\n", encoding="utf-8")

    # 3. Live-PID detached review worktree (os.getpid()).
    active_wt = wt_root / f"active-review-{live_pid}"
    _git(repo, "worktree", "add", "-q", "--detach", str(active_wt), head_sha)
    (active_wt / pw.REVIEW_WORKTREE_MARKER).write_text(
        json.dumps({"owner_pid": live_pid, "kind": "review_worktree"}) + "\n",
        encoding="utf-8",
    )

    # 4. Branch-attached worktree whose name happens to end with -review-<dead_pid>.
    branch_wt = wt_root / f"feat-review-{dead_branch}"
    _git(repo, "worktree", "add", "-q", "-b", "epic/feat", str(branch_wt), "main")
    (branch_wt / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    _git(branch_wt, "add", "src/app.py")
    _git(branch_wt, "commit", "-q", "-m", "unmerged branch commit")

    # 5. Unknown unregistered directory WITHOUT .d3nexus_review_worktree marker.
    rogue_dir = wt_root / f"rogue-review-{dead_rogue}"
    rogue_dir.mkdir(parents=True)
    (rogue_dir / "user_notes.txt").write_text("do not delete\n", encoding="utf-8")

    # Part A: worktree_gc.py --json classifies accurately.
    proc_json = subprocess.run(
        [
            sys.executable,
            str(WORKTREE_GC_SCRIPT),
            "--repo-root",
            str(repo),
            "--quiet-hours",
            "0",
            "--json",
        ],
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc_json.returncode == 0, proc_json.stderr
    report = json.loads(proc_json.stdout)
    by_name = {e["name"]: e for e in report["repos"][0]["entries"]}

    assert by_name[stale_wt.name]["bucket"] == "MERGED_CLEAN"
    assert by_name[stale_wt.name]["reason"] == "stale_dead_pid_review_worktree"
    assert by_name[unreg_owned.name]["bucket"] == "MERGED_CLEAN"
    assert by_name[unreg_owned.name]["reason"] == "stale_dead_pid_review_worktree"
    assert by_name[active_wt.name]["bucket"] == "DIRTY_PROTECTED"
    assert by_name[branch_wt.name]["bucket"] == "INACTIVE_UNMERGED"
    assert by_name[branch_wt.name]["reason"] != "stale_dead_pid_review_worktree"
    assert by_name[rogue_dir.name]["bucket"] == "DIRTY_PROTECTED"
    assert by_name[rogue_dir.name]["reason"] == "unexpected_files"

    # Part B: worktree_gc.py --apply removes dead-PID detached/marker orphans and preserves others.
    proc_apply = subprocess.run(
        [
            sys.executable,
            str(WORKTREE_GC_SCRIPT),
            "--repo-root",
            str(repo),
            "--quiet-hours",
            "0",
            "--apply",
            "--json",
        ],
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc_apply.returncode == 0, proc_apply.stderr
    assert not stale_wt.exists()
    assert not unreg_owned.exists()
    assert stale_wt.name not in _git(repo, "worktree", "list", "--porcelain")
    assert active_wt.is_dir()
    assert branch_wt.is_dir()
    assert (rogue_dir / "user_notes.txt").read_text(
        encoding="utf-8"
    ) == "do not delete\n"

    # Part C: Re-seed dead-PID orphans and verify proof_workspace.review_worktree() auto-prunes BEFORE check_disk_budget().
    _git(repo, "worktree", "add", "-q", "--detach", str(stale_wt), head_sha)
    (stale_wt / pw.REVIEW_WORKTREE_MARKER).write_text(
        json.dumps({"owner_pid": dead_detached, "kind": "review_worktree"}) + "\n",
        encoding="utf-8",
    )
    (stale_wt / "dirty_again.txt").write_text("residue\n", encoding="utf-8")
    unreg_owned.mkdir(parents=True)
    (unreg_owned / pw.REVIEW_WORKTREE_MARKER).write_text(
        json.dumps({"owner_pid": dead_unreg_owned, "kind": "review_worktree"}) + "\n",
        encoding="utf-8",
    )

    call_order: list[str] = []
    real_prune = pw.prune_dead_review_worktrees

    def spy_prune(primary: Path) -> list[Path]:
        call_order.append("prune")
        return real_prune(primary)

    def spy_budget(_primary: Path) -> Any:
        call_order.append("budget")
        return SimpleNamespace(status="OK")

    monkeypatch.setattr(pw, "prune_dead_review_worktrees", spy_prune)
    monkeypatch.setattr(
        pw,
        "_load_worktree_storage",
        lambda: SimpleNamespace(check_disk_budget=spy_budget),
    )

    with pw.review_worktree(repo, "next") as ws:
        assert call_order == ["prune", "budget"]
        assert not stale_wt.exists()
        assert not unreg_owned.exists()
        assert active_wt.is_dir()
        assert branch_wt.is_dir()
        assert (rogue_dir / "user_notes.txt").is_file()
        marker_path = ws.path / pw.REVIEW_WORKTREE_MARKER
        assert marker_path.is_file()
        marker_data = json.loads(marker_path.read_text(encoding="utf-8"))
        marker_data.pop("owner_started", None)  # the start time is not compared
        assert marker_data == {"owner_pid": os.getpid(), "kind": "review_worktree"}
        assert _git(ws.path, "status", "--porcelain", "-uall") == ""
        ws_path = ws.path

    assert not ws_path.exists()
    assert active_wt.is_dir()
    assert branch_wt.is_dir()
    assert rogue_dir.is_dir()


def test_dspf_ar_01_prune_dead_review_worktrees_closes_lock_fd_on_contention(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DSPF-AR-01] [Tier C - Integration] prune_dead_review_worktrees closes its lock FD when .review-gc.lock is contended."""
    pw = _load_module("proof_workspace", PROOF_WORKSPACE_SCRIPT)

    repo = tmp_path / "repo"
    wt_root = repo / ".worktrees"
    wt_root.mkdir(parents=True)
    (dead_pid,) = _find_dead_pids(1)
    stale_dir = wt_root / f"stale-review-{dead_pid}"
    stale_dir.mkdir()
    (stale_dir / pw.REVIEW_WORKTREE_MARKER).write_text(
        json.dumps({"owner_pid": dead_pid, "kind": "review_worktree"}) + "\n",
        encoding="utf-8",
    )

    lock_path = wt_root / ".review-gc.lock"
    holder_fd = os.open(
        str(lock_path), os.O_CREAT | os.O_RDWR | getattr(os, "O_CLOEXEC", 0), 0o600
    )
    opened_lock_fds: list[int] = []
    closed_lock_fds: list[int] = []
    real_open = os.open
    real_close = os.close

    def tracking_open(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        flags: int,
        mode: int = 0o777,
    ) -> int:
        fd = real_open(path, flags, mode)
        if os.fspath(path) == str(lock_path):
            opened_lock_fds.append(fd)
        return fd

    def tracking_close(fd: int) -> None:
        if fd in opened_lock_fds:
            closed_lock_fds.append(fd)
        real_close(fd)

    try:
        fcntl.flock(holder_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with monkeypatch.context() as mp:
            mp.setattr(pw.os, "open", tracking_open)
            mp.setattr(pw.os, "close", tracking_close)
            removed = pw.prune_dead_review_worktrees(repo)

        assert removed == []
        assert stale_dir.is_dir(), "Contended prune must not remove worktrees"
        assert len(opened_lock_fds) == 1
        lock_fd = opened_lock_fds[0]
        assert closed_lock_fds == [lock_fd], (
            f"Leaked .review-gc.lock FD {lock_fd} on flock contention"
        )
        with pytest.raises(OSError) as exc_info:
            os.fstat(lock_fd)
        assert exc_info.value.errno == errno.EBADF
    finally:
        for fd in opened_lock_fds:
            if fd not in closed_lock_fds:
                try:
                    real_close(fd)
                except OSError:
                    pass
        try:
            fcntl.flock(holder_fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            real_close(holder_fd)
        except OSError:
            pass


def _init_repo_without_gitignore(repo: Path) -> None:
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "DSPF Test")
    _git(repo, "config", "user.email", "dspf@example.invalid")
    (repo / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    assert not (repo / ".gitignore").exists()


def _untracked(cwd: Path) -> list[str]:
    return _git(cwd, "status", "--porcelain", "-uall").splitlines()


def test_prune_dead_review_worktrees_leaves_gc_lock_ignored_without_gitignore(
    tmp_path: Path,
) -> None:
    """The review GC lock stays at its frozen path but never shows up as an untracked file."""
    pw = _load_module("proof_workspace", PROOF_WORKSPACE_SCRIPT)
    repo = tmp_path / "repo"
    _init_repo_without_gitignore(repo)
    wt_root = repo / ".worktrees"
    wt_root.mkdir()
    (wt_root / "notes.txt").write_text("user file\n", encoding="utf-8")

    assert pw.prune_dead_review_worktrees(repo) == []

    assert (wt_root / ".review-gc.lock").is_file()
    assert _untracked(repo) == ["?? .worktrees/notes.txt"]

    exclude = repo / ".git" / "info" / "exclude"
    before = exclude.read_text(encoding="utf-8")
    assert before.splitlines().count(".worktrees/.review-gc.lock") == 1

    assert pw.prune_dead_review_worktrees(repo) == []

    assert exclude.read_text(encoding="utf-8") == before
    assert _untracked(repo) == ["?? .worktrees/notes.txt"]


def test_prune_dead_review_worktrees_ignores_gc_lock_when_primary_is_a_linked_worktree(
    tmp_path: Path,
) -> None:
    """Addressing the repository through a linked worktree writes the shared exclude file."""
    pw = _load_module("proof_workspace", PROOF_WORKSPACE_SCRIPT)
    repo = tmp_path / "repo"
    _init_repo_without_gitignore(repo)
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", "--detach", str(linked), "HEAD")
    (linked / ".worktrees").mkdir()

    assert pw.prune_dead_review_worktrees(linked) == []

    assert (linked / ".worktrees" / ".review-gc.lock").is_file()
    assert _untracked(linked) == []
    exclude = repo / ".git" / "info" / "exclude"
    assert (
        ".worktrees/.review-gc.lock" in exclude.read_text(encoding="utf-8").splitlines()
    )


def test_prune_dead_review_worktrees_survives_unwritable_exclude_file(
    tmp_path: Path,
) -> None:
    """A git exclude file that cannot be written must not stop the best-effort pruner."""
    pw = _load_module("proof_workspace", PROOF_WORKSPACE_SCRIPT)
    repo = tmp_path / "repo"
    _init_repo_without_gitignore(repo)
    (repo / ".worktrees").mkdir()
    exclude = repo / ".git" / "info" / "exclude"
    exclude.unlink(missing_ok=True)
    exclude.mkdir(parents=True)

    assert pw.prune_dead_review_worktrees(repo) == []

    assert (repo / ".worktrees" / ".review-gc.lock").is_file()


def test_review_worktree_leaves_primary_clean_without_gitignore(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After a review worktree is torn down, a repository with no .gitignore has a clean tree."""
    pw = _load_module("proof_workspace", PROOF_WORKSPACE_SCRIPT)
    monkeypatch.setattr(
        pw,
        "_load_worktree_storage",
        lambda: SimpleNamespace(
            check_disk_budget=lambda _primary: SimpleNamespace(status="OK")
        ),
    )
    repo = tmp_path / "repo"
    _init_repo_without_gitignore(repo)
    (repo / ".worktrees").mkdir()

    with pw.review_worktree(repo, "gate") as ws:
        assert ws.path.is_dir()

    assert (repo / ".worktrees" / ".review-gc.lock").is_file()
    assert _untracked(repo) == []
    exclude_lines = (
        (repo / ".git" / "info" / "exclude").read_text(encoding="utf-8").splitlines()
    )
    assert exclude_lines.count(pw.REVIEW_WORKTREE_MARKER) == 1
    assert exclude_lines.count(".worktrees/.review-gc.lock") == 1


def test_dspf_ar_01_worktree_gc_fails_closed_when_porcelain_fails_or_omits_registered_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DSPF-AR-01] [Tier C - Integration] worktree_gc fails closed to DIRTY_PROTECTED when git worktree list --porcelain fails or omits a registered worktree."""
    gc = _load_module("worktree_gc", WORKTREE_GC_SCRIPT)

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "DSPF Test")
    _git(repo, "config", "user.email", "dspf@example.invalid")
    (repo / ".gitignore").write_text(".worktrees/\n.devtool/state/\n", encoding="utf-8")
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    head_sha = _git(repo, "rev-parse", "HEAD")

    (dead_branch_pid,) = _find_dead_pids(1)
    wt_root = repo / ".worktrees"
    wt_root.mkdir(parents=True, exist_ok=True)
    branch_wt = wt_root / f"feat-review-{dead_branch_pid}"
    _git(repo, "worktree", "add", "-q", "-b", "epic/feat", str(branch_wt), "main")
    (branch_wt / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    _git(branch_wt, "add", "src/app.py")
    _git(branch_wt, "commit", "-q", "-m", "unmerged branch commit")

    real_run_git = gc._run_git
    primary_only_porcelain = (
        f"worktree {repo.resolve()}\nHEAD {head_sha}\nbranch refs/heads/main\n\n"
    )
    failure_cases: list[tuple[str, subprocess.CompletedProcess[str] | None]] = [
        ("none", None),
        (
            "nonzero",
            subprocess.CompletedProcess(
                ["git", "-C", str(repo), "worktree", "list", "--porcelain"],
                1,
                stdout="",
                stderr="fatal: worktree list failed",
            ),
        ),
        (
            "omitted_entry",
            subprocess.CompletedProcess(
                ["git", "-C", str(repo), "worktree", "list", "--porcelain"],
                0,
                stdout=primary_only_porcelain,
                stderr="",
            ),
        ),
    ]

    for label, stub_proc in failure_cases:

        def fake_run_git(
            cwd: Path,
            *args: str,
            _stub: subprocess.CompletedProcess[str] | None = stub_proc,
        ) -> subprocess.CompletedProcess[str] | None:
            if args == ("worktree", "list", "--porcelain"):
                return _stub
            return real_run_git(cwd, *args)

        with monkeypatch.context() as mp:
            mp.setattr(gc, "_run_git", fake_run_git)
            assert gc._load_registered_worktrees(repo) is None, (
                f"Expected None on porcelain {label}"
            )
            entries = gc.classify_worktrees(repo, base_ref="main")
            by_name = {entry.name: entry for entry in entries}
            assert branch_wt.name in by_name
            branch_entry = by_name[branch_wt.name]
            assert branch_entry.bucket == "DIRTY_PROTECTED", (
                f"Expected fail-closed DIRTY_PROTECTED on {label}, got {branch_entry}"
            )
            assert branch_entry.reason == "unexpected_files"
            assert branch_entry.reason != "stale_dead_pid_review_worktree"

    assert branch_wt.is_dir()


# ---------------------------------------------------------------------------
# DSPF-FR-01
# ---------------------------------------------------------------------------


def test_dspf_fr_01_unrecognized_model_classifier_protected_pids_and_ps_failure_fallbacks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DSPF-FR-01] [Tier C - Integration] is_unrecognized_model_output separates model-entitlement errors from 401 and 429 errors and initial or mid-grace ps failures preserve captured targets and fall back to protected os.killpg."""
    pc = _load_module("persona_config", PERSONA_CONFIG_SCRIPT)
    ps = _load_module("_process_safety", PROCESS_SAFETY_SCRIPT)

    # 1. is_unrecognized_model_output separation from 401/403 auth and 429 quota errors.
    assert (
        pc.is_unrecognized_model_output(
            "Model 'gemini-4-neon-xhigh' is not recognized as a known model"
        )
        is True
    )
    assert pc.is_unrecognized_model_output("Error: unknown model foo") is True
    assert pc.is_unrecognized_model_output("invalid model selection") is True
    assert (
        pc.is_unrecognized_model_output("model is not available for this account")
        is True
    )
    assert pc.is_unrecognized_model_output("Account not entitled to model") is True
    assert pc.is_unrecognized_model_output("unsupported model requested") is True

    assert pc.is_unrecognized_model_output("401 Unauthorized: please log in") is False
    assert pc.is_unrecognized_model_output("HTTP 429 RESOURCE_EXHAUSTED") is False
    assert (
        pc.is_unrecognized_model_output("403 Forbidden: model is not available")
        is False
    )
    assert (
        pc.is_unrecognized_model_output("HTTP 429 rate limit: unknown model") is False
    )
    assert pc.is_unrecognized_model_output("oauth session expired") is False
    assert pc.is_unrecognized_model_output("AssertionError: test failed") is False
    assert pc.is_unrecognized_model_output("") is False

    # 2. Protected Docker/VM PID exclusion from live_pids and live_pgids with 0 extra ps forks.
    protected_table = "\n".join(
        [
            "70000     1 70000 Ss    00:05.00 python3 worker.py",
            "70001 70000 70000 S     00:01.00 /Applications/Docker.app/Contents/MacOS/com.docker.backend",
            "70002 70000 70002 S     00:02.00 python3 safe_child.py",
        ]
    )
    ps_fork_count = 0

    def counting_protected_ps(
        cmd: list[str], *_args: Any, **_kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        nonlocal ps_fork_count
        ps_fork_count += 1
        return subprocess.CompletedProcess(cmd, 0, stdout=protected_table, stderr="")

    monkeypatch.setattr(ps.subprocess, "run", counting_protected_ps)
    snap_prot = ps.collect_descendant_tree_snapshot(70000)
    assert ps_fork_count == 1
    assert snap_prot.discovery_ok is True
    assert 70001 not in snap_prot.live_pids
    assert 70000 in snap_prot.live_pids
    assert 70002 in snap_prot.live_pids
    # PGID 70000 contains protected PID 70001 -> must be excluded from live_pgids.
    assert 70000 not in snap_prot.live_pgids
    assert 70002 in snap_prot.live_pgids

    # 3. Initial ps failures (FileNotFoundError, rc=1, TimeoutExpired) -> discovery_ok=False & protected os.killpg fallback.
    for failure_mode in ("missing", "nonzero", "timeout"):
        killpg_seen: list[tuple[int, int]] = []
        kill_seen: list[tuple[int, int]] = []

        def _failing_ps(
            cmd: list[str], *_args: Any, _mode: str = failure_mode, **_kwargs: Any
        ) -> subprocess.CompletedProcess[str]:
            if _mode == "missing":
                raise FileNotFoundError("ps not found")
            if _mode == "timeout":
                raise subprocess.TimeoutExpired(cmd, 0.5)
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="ps error")

        def _rec_killpg(
            pgid: int, sig: int, _sink: list[tuple[int, int]] = killpg_seen
        ) -> None:
            _sink.append((pgid, sig))

        def _rec_kill(
            pid: int, sig: int, _sink: list[tuple[int, int]] = kill_seen
        ) -> None:
            _sink.append((pid, sig))
            if sig == 0:
                raise ProcessLookupError()

        monkeypatch.setattr(ps.subprocess, "run", _failing_ps)
        monkeypatch.setattr(ps.os, "killpg", _rec_killpg)
        monkeypatch.setattr(ps.os, "kill", _rec_kill)

        bad_snap = ps.collect_descendant_tree_snapshot(71000)
        assert bad_snap.discovery_ok is False
        assert bad_snap.live_pids == frozenset()
        assert bad_snap.live_pgids == frozenset()

        fb_res = ps.terminate_process_tree(71000, grace_seconds=0.1)
        assert fb_res.discovery_ok is False
        assert fb_res.used_pgid_fallback is True
        assert (71000, signal.SIGTERM) in killpg_seen

        # Protected root_command must NOT receive os.killpg fallback.
        killpg_seen.clear()
        kill_seen.clear()
        prot_fb = ps.terminate_process_tree(
            71000, grace_seconds=0.05, root_command="com.docker.backend"
        )
        assert prot_fb.discovery_ok is False
        assert killpg_seen == []

    # 4. Mid-grace re-snapshot failure preserves previously captured SIG_IGN child target for Step 4 SIGKILL.
    mid_calls = 0
    sig_ign_child = 72001
    initial_table = "\n".join(
        [
            "72000     1 72000 Ss    00:01.00 python3 root.py",
            f"{sig_ign_child} 72000 {sig_ign_child} S     00:01.00 python3 sig_ign_child.py",
        ]
    )

    def flaky_mid_ps(
        cmd: list[str], *_args: Any, **_kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        nonlocal mid_calls
        mid_calls += 1
        if mid_calls == 1:
            return subprocess.CompletedProcess(cmd, 0, stdout=initial_table, stderr="")
        raise subprocess.TimeoutExpired(cmd, 0.2)

    mid_kills: list[tuple[int, int]] = []
    mid_killpgs: list[tuple[int, int]] = []
    dead_after_term: set[int] = {72000}

    def mid_kill(pid: int, sig: int) -> None:
        mid_kills.append((pid, sig))
        if sig == 0 and pid in dead_after_term:
            raise ProcessLookupError()

    def mid_killpg(pgid: int, sig: int) -> None:
        mid_killpgs.append((pgid, sig))

    monkeypatch.setattr(ps.subprocess, "run", flaky_mid_ps)
    monkeypatch.setattr(ps.os, "kill", mid_kill)
    monkeypatch.setattr(ps.os, "killpg", mid_killpg)

    mid_res = ps.terminate_process_tree(72000, grace_seconds=0.15)
    assert mid_res.discovery_ok is False
    assert mid_res.used_pgid_fallback is True
    assert (sig_ign_child, signal.SIGKILL) in mid_kills
    assert (sig_ign_child, signal.SIGKILL) in mid_killpgs
    # Dead root (ESRCH during mid-grace os.kill(pid, 0) prune) should be pruned from last_good_pids.
    assert (72000, signal.SIGTERM) in mid_kills


_SIGTERM_IGNORING_TREE = ["/bin/sh", "-c", 'trap "" TERM; echo ready; sleep 60']


def _spawn_sigterm_ignoring_tree() -> subprocess.Popen[str]:
    """Start a session leader that ignores SIGTERM and is running once this returns."""
    child = subprocess.Popen(
        _SIGTERM_IGNORING_TREE,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        start_new_session=True,
    )
    assert child.stdout is not None
    assert child.stdout.readline().strip() == "ready"
    return child


def _stop_tree(child: subprocess.Popen[str]) -> None:
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    child.wait(timeout=10)
    if child.stdout is not None:
        child.stdout.close()


def _ps_stat(pid: int) -> str:
    return subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()


def test_terminate_process_tree_does_not_report_a_killed_unreaped_child_as_a_survivor() -> (
    None
):
    """A child that the SIGKILL ended but nobody has waited for yet is dead, not a survivor."""
    ps = _load_module("_process_safety", PROCESS_SAFETY_SCRIPT)
    child = _spawn_sigterm_ignoring_tree()
    try:
        grace = 0.3
        t0 = time.monotonic()
        res = ps.terminate_process_tree(child.pid, grace_seconds=grace)
        elapsed = time.monotonic() - t0
        assert _ps_stat(child.pid).startswith("Z"), "the child must still be unreaped"
        assert res.discovery_ok is True
        assert res.surviving_pids == frozenset()
        assert elapsed <= grace + 0.5 + 0.15
    finally:
        _stop_tree(child)


def test_terminate_process_tree_still_reports_a_process_that_survives_the_kill(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A live process that the signals did not stop is reported, whatever else the check ignores."""
    ps = _load_module("_process_safety", PROCESS_SAFETY_SCRIPT)
    monkeypatch.setattr(ps, "_safe_signal_pgid", lambda _pgid, _sig: None)
    monkeypatch.setattr(ps, "_safe_signal_pid", lambda _pid, _sig: None)
    child = _spawn_sigterm_ignoring_tree()
    try:
        res = ps.terminate_process_tree(child.pid, grace_seconds=0.1)
        assert not _ps_stat(child.pid).startswith("Z")
        assert res.discovery_ok is True
        assert child.pid in res.surviving_pids
    finally:
        _stop_tree(child)


def test_failed_survivor_check_keeps_the_conservative_answer_within_the_teardown_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When `ps` hangs after the SIGKILL the unreaped child still counts, and the wait ends by the deadline."""
    ps = _load_module("_process_safety", PROCESS_SAFETY_SCRIPT)
    killed = [False]
    ps_calls_after_kill: list[tuple[float, float]] = []
    real_signal_pid = ps._safe_signal_pid
    real_run = subprocess.run

    def recording_signal_pid(pid: int, sig: int) -> None:
        if sig == signal.SIGKILL:
            killed[0] = True
        real_signal_pid(pid, sig)

    def hung_ps_after_the_kill(
        cmd: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        if not killed[0]:
            return real_run(cmd, *args, **kwargs)
        timeout = float(kwargs["timeout"])
        ps_calls_after_kill.append((time.monotonic(), timeout))
        time.sleep(timeout)
        raise subprocess.TimeoutExpired(cmd, timeout)

    monkeypatch.setattr(ps, "_safe_signal_pid", recording_signal_pid)
    monkeypatch.setattr(ps.subprocess, "run", hung_ps_after_the_kill)
    child = _spawn_sigterm_ignoring_tree()
    try:
        grace = 0.3
        t0 = time.monotonic()
        res = ps.terminate_process_tree(child.pid, grace_seconds=grace)
        assert child.pid in res.surviving_pids
        for started, timeout in ps_calls_after_kill:
            assert started + timeout <= t0 + grace + 0.5 + 0.05
    finally:
        _stop_tree(child)
