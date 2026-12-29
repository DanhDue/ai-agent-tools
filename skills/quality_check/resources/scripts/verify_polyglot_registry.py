"""Polyglot registry verification and multi-provider fanout engine.

Validates multi-provider quality manifests and simulates or executes concurrent provider
fan-out with deterministic aggregation (FAIL > BLOCKED > PASS), live zero-token stderr
heartbeats, atomic namespaced quality_active.json telemetry, and signal-safe child reaping.
"""

from __future__ import annotations

import argparse
import ast
from collections.abc import Callable, Mapping, MutableMapping, Sequence
import concurrent.futures
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib
import importlib.util
import inspect
import json
import math
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import uuid

SCRIPT_DIR = Path(__file__).resolve().parent
KIT_ROOT = Path(__file__).resolve().parents[4]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _gate_events import (  # type: ignore[import-not-found]  # noqa: E402
    DEFAULT_STALL_SECONDS,
    DEFAULT_WATCH_START_SECONDS,
    EVENTS_REL,
    SKIPPED_REASON,
    GateEvents,
    StallMonitor,
    StepUsage,
    watch,
)
from _host_heavy_semaphore import (  # type: ignore[import-not-found]  # noqa: E402
    HeavySlotAbortedError,
    HostBusyError,
    DEFAULT_STEP_CORES,
    HostLoadGate,
    acquire_heavy_capability_slot,
    acquire_heavy_gate_turn,
    cargo_jobs,
    classify_host_pressure_sigkill,
    contention_note,
    is_heavy_capability,
    is_lock_dir_already_held,
    other_heavy_steps,
    preflight_low_swap_disk,
    process_start_time,
    record_step_cores,
    resolve_heavy_slot_count,
    resolve_host_load_gate,
    resolve_lock_dir,
    shared_run_blocker,
)
from _provider_manifest_common import (  # type: ignore[import-not-found]  # noqa: E402
    read_kit_provenance,
    should_skip_after_failure,
)
from validate_quality_contract import (  # type: ignore[import-not-found]  # noqa: E402
    VALID_NOT_APPLICABLE_CODES,
)

_HOST_GATE_ENV_KEYS: tuple[str, ...] = (
    "D3NEXUS_HOST_MEMORY_GATE",
    "D3NEXUS_HOST_LOAD_MAX",
    "D3NEXUS_HOST_LOAD_WAIT",
)
_KIT_BINDING_MARKERS: tuple[str, ...] = (
    "D3NEXUS_KIT",
    "plugins/d3nexus",
    "_resolve_d3nexus_kit",
    "verify_polyglot_registry.py",
    "gate4_receipt.json",
)
_PATH_TOKEN_RE = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+")
_CACHE_HIT_SHA_RE = re.compile(r"from\s+([0-9a-fA-F]{7,40})\b")

FAST_STATIC_EPIC_CAPABILITIES: frozenset[str] = frozenset(
    {
        "format",
        "type_check",
        "ui_audit",
        "style_audit",
        "divergence",
        "license",
        "anti_stub",
        "boundaries",
        "security",
        "pr_diff_audit",
        "contract_diff",
    }
)
# Run before the first heavy capability of a profile. The names added here are only reordered;
# unlike the set above, they never add a capability to `pr`.
_RUN_FIRST_CAPABILITIES: frozenset[str] = FAST_STATIC_EPIC_CAPABILITIES | {
    "lint",
    "ui_review",
    "contracts",
}
_DOWNSTREAM_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        ".worktrees",
        "build",
        "dist",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "target",
        ".dart_tool",
        ".gradle",
        "Pods",
        ".tox",
        ".nox",
        ".eggs",
    }
)
# A warning of a provider that starts so is shown as a GATE_NOTE line in the compact output.
_DOWNSTREAM_NOTE_PREFIX = "downstream_tests is not part of profile "
_GENERIC_PY_STEMS: frozenset[str] = frozenset(
    {
        "__init__",
        "init",
        "main",
        "__main__",
        "app",
        "base",
        "core",
        "common",
        "utils",
        "util",
        "helpers",
        "helper",
        "types",
        "models",
        "config",
        "constants",
        "errors",
        "exceptions",
        "index",
    }
)
_PYTEST_VALUE_FLAGS: frozenset[str] = frozenset(
    {
        "-c",
        "-o",
        "-p",
        "-m",
        "-k",
        "-n",
        "-W",
        "--rootdir",
        "--confcutdir",
        "--basetemp",
        "--junitxml",
        "--junit-xml",
        "--cov",
        "--cov-report",
        "--cov-config",
        "--cov-fail-under",
        "--ignore",
        "--ignore-glob",
        "--deselect",
        "--maxfail",
        "--tb",
        "--durations",
        "--dist",
        "--log-level",
        "--log-format",
        "--html",
        "--timeout",
    }
)

_IN_PROCESS_STATE_LOCK = threading.Lock()
_PROCESS_SAFETY_LOCK = threading.Lock()

REBIND_ALLOWED_METADATA_PATTERNS: tuple[str, ...] = (
    ".devtool/epic/<slug>/review_results.md",
    ".devtool/epic/<slug>/principal_review.md",
    ".devtool/epic/<slug>/fix_plan_round*.md",
    ".devtool/epic/<slug>/critic_measurement.md",
    ".devtool/epic/<slug>/critic_review.json",
    ".devtool/epic/<slug>/critic_design.json",
    ".devtool/epic/<slug>/review_observation_dispositions.jsonl",
    ".devtool/GATE_LEDGER.md",
    ".devtool/PROJECT_LEDGER.md",
    ".devtool/state/**",
    ".devtool/logs/**",
    "docs/** (excluding docs/superpowers/**)",
)


class _SignalAbort(BaseException):
    """Internal BaseException raised on SIGINT/SIGTERM to trigger child reaping."""

    def __init__(self, signum: int) -> None:
        self.signum = signum
        super().__init__(f"Aborted by signal {signum}")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _generate_run_id() -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{ts}-{os.getpid()}-{uuid.uuid4().hex[:6]}"


def _load_state_envelope() -> Any | None:
    """Import scripts/_state_envelope lazily when present in KIT_ROOT."""
    scripts_dir = KIT_ROOT / "scripts"
    if not (scripts_dir / "_state_envelope.py").is_file():
        return None
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    try:
        return importlib.import_module("_state_envelope")
    except ImportError:
        return None


def _load_landing_queue() -> Any | None:
    """Import scripts/landing_queue lazily when present in KIT_ROOT."""
    scripts_dir = KIT_ROOT / "scripts"
    if not (scripts_dir / "landing_queue.py").is_file():
        return None
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    try:
        return importlib.import_module("landing_queue")
    except ImportError:
        return None


def _load_capability_cache() -> Any:
    """Import _capability_cache from the kit scripts directory; None means no cache."""
    scripts_dir = KIT_ROOT / "skills" / "quality_check" / "resources" / "scripts"
    if not (scripts_dir / "_capability_cache.py").is_file():
        return None
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    try:
        return importlib.import_module("_capability_cache")
    except Exception:  # noqa: BLE001
        return None


_WORKTREE_STORAGE_LOCK = threading.Lock()


def _load_worktree_storage() -> Any | None:
    """Import scripts/_worktree_storage lazily when present in KIT_ROOT."""
    with _WORKTREE_STORAGE_LOCK:
        existing = sys.modules.get("_worktree_storage")
        if existing is not None:
            return existing
        module_path = KIT_ROOT / "scripts" / "_worktree_storage.py"
        if not module_path.is_file():
            return None
        try:
            spec = importlib.util.spec_from_file_location(
                "_worktree_storage", module_path
            )
            if spec is None or spec.loader is None:
                return None
            mod = importlib.util.module_from_spec(spec)
            sys.modules["_worktree_storage"] = mod
            try:
                spec.loader.exec_module(mod)
            except Exception:
                sys.modules.pop("_worktree_storage", None)
                raise
            return mod
        except (ImportError, OSError, SyntaxError, RuntimeError):
            return None


def _maybe_restore_ide_title_noise(repo_root: Path | None) -> bool:
    """Restore benign `.vscode/settings.json` title/bar-color noise before clean-tree checks."""
    if repo_root is None:
        return False
    ws = _load_worktree_storage()
    restore_fn = (
        getattr(ws, "restore_ide_title_noise", None) if ws is not None else None
    )
    if not callable(restore_fn):
        return False
    with contextlib.suppress(Exception):
        return bool(restore_fn(repo_root))
    return False


def _estimate_ttl_sec(profile: str, has_e2e: bool = False) -> int:
    """Derive lease TTL max(120, estimated_sec * 2) via estimate_heartbeat if present."""
    scripts_dir = KIT_ROOT / "scripts"
    if (scripts_dir / "estimate_heartbeat.py").is_file():
        if str(scripts_dir) not in sys.path:
            sys.path.insert(0, str(scripts_dir))
        try:
            eh = importlib.import_module("estimate_heartbeat")
            valid_profiles = {"fast", "pr", "epic", "scheduled", "release", "full"}
            mapped = profile if profile in valid_profiles else None
            est = eh.estimate_workload(quality_profile=mapped, has_e2e=has_e2e)
            return max(120, int(est["estimated_sec"]) * 2)
        except (ImportError, ValueError, KeyError, TypeError):
            pass
    return 480


def _read_json_safe(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.is_file():
        return dict(default)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
    except (OSError, json.JSONDecodeError):
        pass
    return dict(default)


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp"
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    encoded = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    _atomic_write_bytes(target, encoded)


def _copy_file_atomic(src: Path, dest: Path) -> None:
    if not src.is_file() or src.resolve() == dest.resolve():
        return
    try:
        _atomic_write_bytes(dest, src.read_bytes())
    except OSError:
        pass


def _resolve_shared_devtool_dirs(start_path: Path) -> list[Path]:
    """Resolve primary repo .devtool/ first, followed by active worktree .devtool/."""
    env_mod = _load_state_envelope()
    if env_mod is not None and hasattr(env_mod, "resolve_shared_devtool_dirs"):
        try:
            resolved = env_mod.resolve_shared_devtool_dirs(start_path)
            if isinstance(resolved, list) and resolved:
                return [Path(p) for p in resolved]
        except (OSError, ValueError, TypeError) as exc:
            sys.stderr.write(f"[quality_check] state envelope path fallback: {exc}\n")

    resolved_start = start_path.resolve()
    dirs: list[Path] = []
    try:
        common_proc = subprocess.run(
            ["git", "-C", str(resolved_start), "rev-parse", "--git-common-dir"],
            capture_output=True,
            text=True,
            check=False,
        )
        top_proc = subprocess.run(
            ["git", "-C", str(resolved_start), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=False,
        )
        if common_proc.returncode == 0 and common_proc.stdout.strip():
            common_raw = Path(common_proc.stdout.strip())
            common_abs = (
                common_raw.resolve()
                if common_raw.is_absolute()
                else (resolved_start / common_raw).resolve()
            )
            primary_root = (
                common_abs.parent if common_abs.name == ".git" else common_abs
            )
            dirs.append(primary_root / ".devtool")
        if top_proc.returncode == 0 and top_proc.stdout.strip():
            wt_devtool = Path(top_proc.stdout.strip()).resolve() / ".devtool"
            if wt_devtool not in dirs:
                dirs.append(wt_devtool)
    except (subprocess.SubprocessError, OSError):
        pass

    if not dirs:
        dirs.append(resolved_start / ".devtool")
    return dirs


def _run_quality_state_transaction(
    start_path: Path,
    mutator: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Run locked read-modify-write update on quality_active.json across shared devtool dirs."""
    default: dict[str, Any] = {"schema_version": 1, "generation": 0, "runs": {}}
    env_mod = _load_state_envelope()
    if env_mod is not None and hasattr(env_mod, "run_state_transaction"):
        try:
            with _IN_PROCESS_STATE_LOCK:
                res = env_mod.run_state_transaction(
                    start_path, "quality_active.json", mutator, default
                )
            if isinstance(res, dict):
                return res
        except (TypeError, OSError):
            pass

    devtool_dirs = _resolve_shared_devtool_dirs(start_path)
    primary_state = devtool_dirs[0] / "state"
    primary_state.mkdir(parents=True, exist_ok=True)
    lock_path = primary_state / ".state_envelope.lock"
    target_name = "quality_active.json"

    with _IN_PROCESS_STATE_LOCK, lock_path.open("a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            primary_file = primary_state / target_name
            current = _read_json_safe(primary_file, default)
            prev_gen = int(current.get("generation", 0) or 0)
            updated = dict(mutator(current))
            updated["schema_version"] = 1
            next_gen = max(prev_gen + 1, int(updated.get("generation", 0) or 0))
            updated["generation"] = next_gen
            _atomic_write_json(primary_file, updated)
            for mirror_dir in devtool_dirs[1:]:
                mirror_file = mirror_dir / "state" / target_name
                existing_mirror = _read_json_safe(mirror_file, default)
                mirror_gen = int(existing_mirror.get("generation", 0) or 0)
                if mirror_gen < next_gen:
                    _atomic_write_json(mirror_file, updated)
            return updated
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def _auto_resolve_epic_slug(repo_root: Path | None) -> str | None:
    """Resolve epic slug from active branch, state heartbeat, or feature frontmatter."""
    if repo_root is None:
        return None
    try:
        branch_proc = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if branch_proc.returncode == 0:
            branch = branch_proc.stdout.strip()
            if branch.startswith("epic/"):
                slug = branch[len("epic/") :]
                if "-slot-" in slug:
                    slug = slug.rsplit("-slot-", 1)[0]
                if slug:
                    return slug
    except (subprocess.SubprocessError, OSError):
        pass

    features_dir = repo_root / ".devtool" / "features"
    if features_dir.is_dir():
        for task_file in sorted(features_dir.glob("task_*.md")):
            try:
                for line in task_file.read_text(encoding="utf-8").splitlines()[:20]:
                    if line.startswith("epic:"):
                        val = line.split(":", 1)[1].strip().strip('"').strip("'")
                        if val:
                            return val
            except OSError:
                continue
    return None


def _is_pg_alive(pgid: int) -> bool:
    """Return True if any non-reaped process remains active in process group `pgid`."""
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _load_process_safety() -> Any | None:
    ps_file = KIT_ROOT / "scripts" / "_process_safety.py"
    if not ps_file.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_process_safety", str(ps_file))
    if spec is None or spec.loader is None:
        return None
    # The stall monitor and an abort may ask at the same time; neither may see half a module.
    with _PROCESS_SAFETY_LOCK:
        mod = sys.modules.get("_process_safety")
        if mod is None:
            mod = importlib.util.module_from_spec(spec)
            sys.modules["_process_safety"] = mod
            spec.loader.exec_module(mod)
    return mod


def _tree_cpu_by_pid(pid: int) -> Mapping[int, float] | None:
    """CPU seconds of every process under `pid`, or None when they cannot be read."""
    mod = _load_process_safety()
    if mod is None:
        return None
    snapshot = mod.collect_descendant_tree_snapshot(pid, seed_pgids=(pid,))
    # An empty tree is a step that just ended, or one the guard never looks into (Docker, VM).
    if not snapshot.discovery_ok or not snapshot.live_pids:
        return None
    cpu: Mapping[int, float] = snapshot.cpu_by_pid
    return cpu


def _is_protected_host_or_vm_proc(proc: subprocess.Popen[Any], pgid: int) -> bool:
    """Never kill host hypervisor, VM, or Docker processes (#2267)."""
    mod = _load_process_safety()
    if mod is None:
        return False
    raw_args = getattr(proc, "args", "")
    cmd_str = (
        " ".join(str(x) for x in raw_args)
        if isinstance(raw_args, (list, tuple))
        else str(raw_args or "")
    )
    if mod.is_protected_host_or_vm_process(cmd_str):
        return True
    return bool(mod.is_protected_pid(pgid))


def _terminate_process_group(
    proc: subprocess.Popen[Any], grace_sec: float = 1.0
) -> None:
    """Send SIGTERM to process group, wait for full group exit, escalate to SIGKILL, and reap."""
    try:
        pgid = os.getpgid(proc.pid)
    except (ProcessLookupError, OSError):
        pgid = proc.pid

    if _is_protected_host_or_vm_proc(proc, pgid):
        return

    if proc.poll() is not None and not _is_pg_alive(pgid):
        try:
            proc.wait(timeout=1.0)
        except subprocess.SubprocessError:
            pass
        return

    try:
        os.killpg(pgid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        pass

    deadline = time.monotonic() + max(0.1, grace_sec)
    while time.monotonic() < deadline:
        leader_done = proc.poll() is not None
        if leader_done and not _is_pg_alive(pgid):
            break
        time.sleep(0.02)

    if proc.poll() is None or _is_pg_alive(pgid):
        try:
            os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass

    try:
        proc.wait(timeout=2.0)
    except subprocess.SubprocessError:
        pass


def format_capability_label(provider: str, capability: str) -> str:
    """Map provider and capability identifiers to human-readable quality check labels."""
    cap_norm = str(capability or "").strip().lower()
    prov_norm = str(provider or "").strip().lower()
    cap_tokens = {tok for tok in re.split(r"[^a-z0-9]+", cap_norm) if tok}
    if (
        any(
            k in cap_norm
            for k in ("e2e", "playwright", "web_e2e", "ui_test", "ui-test")
        )
        or "ui" in cap_tokens
    ):
        return "UI / E2E Test"
    if (
        any(k in cap_norm for k in ("integration", "integration_test"))
        or "integration" in cap_tokens
    ):
        return "Integration Test"
    if (
        any(k in cap_norm for k in ("pycore", "unit_test", "unit-test"))
        or "unit" in cap_tokens
    ):
        return "PyCore / Unit Test"
    if (
        any(k in cap_norm for k in ("pytest", "flutter_test", "cargo_test"))
        or cap_norm == "test"
    ):
        return "Unit & Integration Test"
    if (
        any(
            k in cap_norm
            for k in ("architecture", "import_linter", "import-linter", "konsist")
        )
        or "arch" in cap_tokens
    ):
        return "Architecture Gate"
    if any(
        k in cap_norm
        for k in ("lint", "ruff", "spotless", "swiftlint", "clippy", "format")
    ):
        return "Static Lint"
    if any(
        k in cap_norm for k in ("typecheck", "type_check", "mypy", "analyze", "tsc")
    ):
        return "Typecheck"
    if cap_norm == "web" or "web" in prov_norm:
        return "UI / E2E Test"
    if cap_norm:
        return cap_norm.replace("_", " ").replace("-", " ").title()
    return "Quality Check"


def _summarize_parallel_checks(
    steps: list[dict[str, Any]], step_total: int
) -> dict[str, Any]:
    """Derive the additive parallel capability counters from a snapshot of step dicts."""
    return {
        "total_checks": max(step_total, len(steps)),
        "completed_checks": sum(
            1 for s in steps if s.get("status") in ("passed", "failed", "aborted")
        ),
        "cached_checks": sum(
            1 for s in steps if s.get("status") == "passed" and bool(s.get("cached"))
        ),
        "failed_checks": sum(
            1 for s in steps if s.get("status") in ("failed", "aborted")
        ),
        "running_checks": [
            {
                "provider": s.get("provider"),
                "capability": s.get("capability"),
                "label": s.get("label"),
                "started_at": s.get("started_at"),
            }
            for s in steps
            if s.get("status") == "running"
        ],
    }


class _QualityRunCoordinator:
    """Tracks run_id ownership, stderr heartbeat ticks, quality_active.json, and child PGs."""

    def __init__(
        self,
        *,
        run_id: str,
        repo_root: Path | None,
        profile: str,
        epic_slug: str | None,
        heartbeat_interval: float,
        step_total: int,
        ttl_sec: int,
        planned_steps: list[tuple[str, str]] | None = None,
        head_sha: str | None = None,
        stall_after: float = DEFAULT_STALL_SECONDS,
    ) -> None:
        self.run_id = run_id
        self.repo_root = repo_root
        self.events = GateEvents(repo_root, run_id)
        self.stall_monitor = StallMonitor(
            self.events,
            stall_after=stall_after,
            read_cpu=_tree_cpu_by_pid,
            read_beside=self._heavy_steps_of_other_runs,
        )
        # None where heavy steps take no slot: nested runs and the kit's own tests.
        self._lock_dir = resolve_lock_dir() if resolve_heavy_slot_count() > 0 else None
        self._usage: dict[tuple[str, str], StepUsage] = {}
        self._max_cores: dict[int, float] = {}
        self.profile = profile
        self.epic_slug = epic_slug
        self.heartbeat_interval = max(0.01, float(heartbeat_interval))
        self.step_total = max(1, int(step_total), len(planned_steps or []))
        self.ttl_sec = ttl_sec
        self.head_sha = (
            head_sha
            if head_sha is not None
            else (_get_git_head(repo_root)[:7] if repo_root is not None else "")
        )
        self.pid = os.getpid()
        self.host = socket.gethostname()
        self.started_at = _utc_now_iso()
        self.start_monotonic = time.monotonic()
        self.aborted = False
        self.abort_signal: int | None = None
        self._lock = threading.Lock()
        self._next_step = 0
        self._snapshot_seq = 0
        self._active_procs: dict[int, subprocess.Popen[Any]] = {}
        self._last_provider = ""
        self._last_capability = ""
        self._last_step_index = 0
        self._steps: list[dict[str, Any]] = []
        if planned_steps:
            for idx, (prov, cap) in enumerate(planned_steps, 1):
                self._steps.append(
                    {
                        "index": idx,
                        "provider": prov,
                        "capability": cap,
                        "label": format_capability_label(prov, cap),
                        "status": "pending",
                        "elapsed_sec": 0.0,
                    }
                )

    def _emit_epic_step_event(
        self,
        *,
        provider: str,
        capability: str,
        step_index: int,
        phase_status: str,
        elapsed_sec: float | None = None,
    ) -> None:
        if self.repo_root is None or not self.epic_slug:
            return
        env_mod = _load_state_envelope()
        if env_mod is None:
            return
        label = format_capability_label(provider, capability)
        if phase_status == "running":
            msg = f"Quality Check [{step_index}/{self.step_total}]: {label} ({provider}:{capability}) running..."
            detail = f"{label} ({step_index}/{self.step_total})"
        else:
            el_str = f" ({elapsed_sec:.1f}s)" if elapsed_sec is not None else ""
            msg = f"Quality Check [{step_index}/{self.step_total}]: {label} ({provider}:{capability}) -> {phase_status}{el_str}"
            detail = f"{label}: {phase_status}"
        with contextlib.suppress(Exception):
            env_mod.update_epic_heartbeat(
                self.repo_root,
                self.epic_slug,
                sub_step="quality_check",
                sub_step_detail=detail,
                last_event=msg,
            )

    def _step_log(self, provider: str, capability: str) -> tuple[Path, str]:
        """The log of one step of this run: its path and its name inside the repository."""
        rel = Path(
            "build", "quality", provider, "runs", self.run_id, f"{capability}.log"
        )
        return (self.repo_root or Path.cwd()) / rel, str(rel)

    def _heavy_steps_of_other_runs(self) -> list[str]:
        if self._lock_dir is None:
            return []
        return [
            str(holder["step"])
            for holder in other_heavy_steps(self._lock_dir)
            if holder.get("pid") != self.pid
        ]

    def warn_if_host_is_short(self) -> None:
        """Say at the start that memory or disk is short; the run goes on."""
        if self._lock_dir is not None:
            short = shared_run_blocker(self.repo_root)
            if short is not None:
                self.events.warn(short)

    def report_step(
        self,
        provider: str,
        capability: str,
        status: str,
        *,
        elapsed_sec: float,
        reason: str = "",
    ) -> None:
        """Say at once how a step ended; the run state keeps the same result for later."""
        log, log_name = self._step_log(provider, capability)
        note: dict[str, str] = {}
        if status == "FAIL" and self._lock_dir is not None:
            usage = self._usage.get((provider, capability))
            beside = usage.beside if usage is not None else ()
            note = contention_note(beside, self.repo_root)
        self.events.step(
            provider,
            capability,
            "ABORTED" if self.aborted else status,
            elapsed=elapsed_sec,
            log=log_name if log.is_file() else "",
            reason=reason,
            note=note,
        )

    def register_proc(
        self,
        proc: subprocess.Popen[Any],
        provider: str = "",
        capability: str = "",
        *,
        max_cores: float = math.inf,
    ) -> bool:
        """Follow a started step; `max_cores` limits what is remembered as its need."""
        with self._lock:
            if self.aborted:
                return False
            self._active_procs[proc.pid] = proc
            self._max_cores[proc.pid] = max_cores
        if capability:
            log, log_name = self._step_log(provider, capability)
            self.stall_monitor.watch(
                proc.pid, f"{provider}:{capability}", log, log_name
            )
        return True

    def unregister_proc(
        self,
        proc: subprocess.Popen[Any],
        provider: str = "",
        capability: str = "",
    ) -> None:
        usage = self.stall_monitor.unwatch(proc.pid)
        with self._lock:
            self._active_procs.pop(proc.pid, None)
            max_cores = self._max_cores.pop(proc.pid, math.inf)
        if usage is None or not capability:
            return
        cores = None if usage.cores is None else round(min(usage.cores, max_cores), 2)
        self._usage[(provider, capability)] = usage._replace(cores=cores)
        if cores and proc.returncode == 0 and self._lock_dir is not None:
            record_step_cores(
                self._lock_dir,
                repo_root=self.repo_root,
                provider_id=provider,
                capability=capability,
                cores=cores,
            )

    def abort_and_reap_children(self, grace_sec: float = 1.0) -> None:
        self.aborted = True
        with self._lock:
            items = list(self._active_procs.items())
        for pid, proc in items:
            _terminate_process_group(proc, grace_sec=grace_sec)
            with self._lock:
                self._active_procs.pop(pid, None)

    def start_step(self, provider: str, capability: str) -> int:
        with self._lock:
            self._next_step += 1
            step_index = self._next_step
            self.step_total = max(self.step_total, step_index, len(self._steps))
            self._last_provider = provider
            self._last_capability = capability
            self._last_step_index = step_index
            matched = False
            for item in self._steps:
                if (
                    item.get("provider") == provider
                    and item.get("capability") == capability
                    and item.get("status") == "pending"
                ):
                    item["status"] = "running"
                    item["started_at"] = _utc_now_iso()
                    matched = True
                    break
            if not matched:
                for item in self._steps:
                    if (
                        item.get("capability") == capability
                        and item.get("status") == "pending"
                    ):
                        item["status"] = "running"
                        item["started_at"] = _utc_now_iso()
                        matched = True
                        break
            if not matched:
                self._steps.append(
                    {
                        "index": len(self._steps) + 1,
                        "provider": provider,
                        "capability": capability,
                        "label": format_capability_label(provider, capability),
                        "status": "running",
                        "started_at": _utc_now_iso(),
                        "elapsed_sec": 0.0,
                    }
                )
                self.step_total = max(self.step_total, len(self._steps))
        self._write_run_state(
            status="running",
            provider=provider,
            capability=capability,
            step_index=step_index,
            finished_at=None,
        )
        self._emit_epic_step_event(
            provider=provider,
            capability=capability,
            step_index=step_index,
            phase_status="running",
        )
        return step_index

    def complete_step(
        self,
        provider: str,
        capability: str,
        *,
        status: str = "passed",
        elapsed_sec: float = 0.0,
        wait_stats: Mapping[str, float] | None = None,
        cached: bool = False,
    ) -> None:
        norm_status = (
            "passed" if str(status).lower() in ("pass", "passed") else "failed"
        )
        with self._lock:
            step_index = self._last_step_index or 1
            for item in self._steps:
                if (
                    item.get("provider") == provider
                    and item.get("capability") == capability
                ):
                    item["status"] = norm_status
                    item["cached"] = bool(cached)
                    item["elapsed_sec"] = round(float(elapsed_sec), 3)
                    if wait_stats:
                        item.update(wait_stats)
                    usage = self._usage.get((provider, capability))
                    if usage is not None and usage.cores is not None:
                        item["cores"] = usage.cores
                    if usage is not None and usage.beside:
                        item["beside"] = sorted(usage.beside)
                    step_index = int(item.get("index", step_index))
                    break
        self._write_run_state(
            status="running",
            provider=provider,
            capability=capability,
            step_index=step_index,
            finished_at=None,
        )
        self._emit_epic_step_event(
            provider=provider,
            capability=capability,
            step_index=step_index,
            phase_status=norm_status,
            elapsed_sec=elapsed_sec,
        )

    def mark_running(self, provider: str = "", capability: str = "") -> None:
        self._write_run_state(
            status="running",
            provider=provider or self._last_provider,
            capability=capability or self._last_capability,
            step_index=self._last_step_index,
            finished_at=None,
        )

    def emit_heartbeat(
        self,
        provider: str,
        capability: str,
        step_index: int,
        *,
        waiting_for_host_slot: bool = False,
        waiting_for_host_load: bool = False,
    ) -> None:
        elapsed = max(0.0, time.monotonic() - self.start_monotonic)
        elapsed_str = (
            f"{round(elapsed)}" if self.heartbeat_interval >= 1.0 else f"{elapsed:.1f}"
        )
        if waiting_for_host_load:
            wait_suffix = " [waiting for host load]"
        elif waiting_for_host_slot:
            wait_suffix = " [waiting for host slot]"
        else:
            wait_suffix = ""
        sys.stderr.write(
            f"[quality_check] {step_index}/{self.step_total} "
            f"{provider}:{capability} ({elapsed_str}s elapsed){wait_suffix}\n"
        )
        sys.stderr.flush()
        self._write_run_state(
            status="running",
            provider=provider,
            capability=capability,
            step_index=step_index,
            finished_at=None,
            waiting_for_host_slot=waiting_for_host_slot,
            waiting_for_host_load=waiting_for_host_load,
        )

    def finalize(self, status: str) -> None:
        finished_at = _utc_now_iso()
        with self._lock:
            if status == "passed":
                for item in self._steps:
                    if item.get("status") == "running":
                        item["status"] = "passed"
            elif status in ("failed", "aborted"):
                for item in self._steps:
                    if item.get("status") == "running":
                        item["status"] = status
        self._write_run_state(
            status=status,
            provider=self._last_provider,
            capability=self._last_capability,
            step_index=self._last_step_index,
            finished_at=finished_at,
        )

    def _write_run_state(
        self,
        *,
        status: str,
        provider: str,
        capability: str,
        step_index: int,
        finished_at: str | None,
        waiting_for_host_slot: bool = False,
        waiting_for_host_load: bool = False,
    ) -> None:
        if self.repo_root is None:
            return
        self.events.alive()
        now_iso = _utc_now_iso()
        elapsed = round(max(0.0, time.monotonic() - self.start_monotonic), 3)
        with self._lock:
            self._snapshot_seq += 1
            seq = self._snapshot_seq
            step_total = self.step_total
            steps_copy = [dict(s) for s in self._steps]
            parallel_checks = _summarize_parallel_checks(steps_copy, step_total)
        entry: dict[str, Any] = {
            "run_id": self.run_id,
            "epic_slug": self.epic_slug,
            "profile": self.profile,
            "status": status,
            "provider": provider,
            "capability": capability,
            "capability_label": format_capability_label(provider, capability)
            if (provider or capability)
            else "",
            "step_index": step_index,
            "step_total": step_total,
            "steps": steps_copy,
            "worktree": str(self.repo_root),
            **parallel_checks,
            "snapshot_seq": seq,
            "head_sha": self.head_sha,
            "pid": self.pid,
            "host": self.host,
            "ttl_sec": self.ttl_sec,
            "started_at": self.started_at,
            "updated_at": now_iso,
            "finished_at": finished_at,
            "elapsed_sec": elapsed,
            "waiting_for_host_slot": bool(waiting_for_host_slot),
            "waiting_for_host_load": bool(waiting_for_host_load),
        }

        def _mutate(current: dict[str, Any]) -> dict[str, Any]:
            runs_raw = current.get("runs")
            runs: dict[str, Any] = dict(runs_raw) if isinstance(runs_raw, dict) else {}
            existing = runs.get(self.run_id)
            stored = (
                existing
                if isinstance(existing, dict)
                and int(existing.get("snapshot_seq", 0) or 0) >= seq
                else entry
            )
            runs[self.run_id] = stored

            summary_run_id = self.run_id
            summary_profile = self.profile
            summary_status = str(stored.get("status", status))
            if summary_status != "running":
                active_sibling = next(
                    (
                        r
                        for rid, r in runs.items()
                        if rid != self.run_id
                        and isinstance(r, dict)
                        and r.get("status") == "running"
                    ),
                    None,
                )
                if active_sibling is not None:
                    summary_run_id = str(active_sibling.get("run_id", self.run_id))
                    summary_profile = str(active_sibling.get("profile", self.profile))
                    summary_status = "running"

            return {
                "schema_version": 1,
                "run_id": summary_run_id,
                "profile": summary_profile,
                "status": summary_status,
                "runs": runs,
            }

        try:
            _run_quality_state_transaction(self.repo_root, _mutate)
        except OSError:
            pass


def _resolve_repo_root(path: Path) -> Path:
    p = path.resolve()
    for parent in [p] + list(p.parents):
        if parent.name == ".agents":
            return parent.parent
    for parent in [p] + list(p.parents):
        if (parent / ".git").exists():
            return parent
    return p.parents[2] if len(p.parents) >= 3 else p.parent


def _get_git_head(repo_path: Path) -> str:
    """Retrieve actual Git HEAD commit hash if repo_path is inside a git working tree."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_path),
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except (subprocess.SubprocessError, OSError):
        pass
    return ""


def _normalize_repo_rel_path(rel_path: str) -> str:
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    while "//" in norm:
        norm = norm.replace("//", "/")
    return norm


def _is_rebind_allowed_metadata_path(rel_path: str) -> bool:
    """Return True ONLY for archival review/ledger/state/logs/docs metadata paths.

    Grading and contract files (bdd_scenarios.md, <epic_dir>.md, task_*.md,
    .devtool/features/**, manual_smoke_checklist.md, docs/superpowers/**) return False.
    """
    if not rel_path:
        return False
    raw = rel_path.replace("\\", "/")
    if raw.startswith("/"):
        return False
    norm = _normalize_repo_rel_path(raw)
    if not norm:
        return False
    parts = PurePosixPath(norm).parts
    if not parts or ".." in parts:
        return False
    if norm in (".devtool/GATE_LEDGER.md", ".devtool/PROJECT_LEDGER.md"):
        return True
    if norm.startswith((".devtool/state/", ".devtool/logs/")):
        return True
    if norm.startswith("docs/"):
        return not (norm == "docs/superpowers" or norm.startswith("docs/superpowers/"))
    if len(parts) == 4 and parts[0] == ".devtool" and parts[1] == "epic" and parts[2]:
        fname = parts[3]
        if fname in (
            "review_results.md",
            "principal_review.md",
            "critic_measurement.md",
            "critic_review.json",
            "critic_design.json",
            "review_observation_dispositions.jsonl",
        ):
            return True
        if fname.startswith("fix_plan_round") and fname.endswith(".md"):
            return True
    return False


_HLD_STATUS_DIFF_LINE_RE = re.compile(
    r"^(?:>\s*)?(?:-\s*)?\*\*Status(?:\*\*\s*:|\s*:\*\*)\s*\S.*$"
    r"|^Status\s*:\s*\S.*$"
    r"|^\|\s*\*{0,2}Status\*{0,2}\s*\|\s*[^|]+\|\s*$",
    re.IGNORECASE,
)
_COMPLETION_STAMP_LINE_RE = re.compile(
    r"^(?:>\s*)?(?:-\s*)?\*\*Status(?:\*\*\s*:|\s*:\*\*)\s*\S.*$"
    r"|^Status\s*:\s*\S.*$"
    r"|^\s*status\s*:\s*\S.*$"
    r"|^\s*[-*]\s+\[[ xX]\]\s+.*$",
    re.IGNORECASE,
)
_TASK_FRONTMATTER_ARCHIVAL_LINE_RE = re.compile(
    r"^(?:status|modified|completedAt)\s*:.*$",
    re.IGNORECASE,
)


def _changed_content_lines(
    repo_root: Path, verified_sha: str, head_sha: str, rel_path: str
) -> list[str] | None:
    """Return non-empty `+`/`-` content lines (stripped of leading +/-) from `git diff -U0`."""
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(repo_root),
            "diff",
            "-U0",
            "--no-color",
            "--no-ext-diff",
            verified_sha,
            head_sha,
            "--",
            rel_path,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    changed: list[str] = []
    for raw_line in proc.stdout.splitlines():
        if raw_line.startswith(("+++ ", "--- ", "@@", "diff --git ", "index ")):
            continue
        if raw_line.startswith(("+", "-")):
            body = raw_line[1:]
            if body.strip():
                changed.append(body)
    return changed


def _is_stage4_archival_change(
    repo_root: Path,
    verified_sha: str,
    head_sha: str,
    status_code: str,
    rel_path: str,
) -> bool:
    """Return True for verified Stage 4 archival changes (deleted done mirrors, HLD/superpowers Status stamps, CHANGELOG.md)."""
    if not rel_path or rel_path.startswith("/"):
        return False
    norm = _normalize_repo_rel_path(rel_path.replace("\\", "/"))
    if not norm or norm.lower().endswith(".vi.md"):
        return False
    parts = PurePosixPath(norm).parts
    if not parts or ".." in parts:
        return False
    st = (status_code or "").strip()[:1].upper()

    if norm == "CHANGELOG.md" or norm.startswith(".devtool/archive/"):
        return True
    if norm.startswith(".devtool/features/") and st == "D":
        return True
    if norm.startswith(("docs/superpowers/plans/", "docs/superpowers/specs/")):
        if st == "D":
            return True
        changed = _changed_content_lines(repo_root, verified_sha, head_sha, norm)
        if not changed:
            return False
        return all(_COMPLETION_STAMP_LINE_RE.match(ln.strip()) for ln in changed)
    if len(parts) == 4 and parts[0] == ".devtool" and parts[1] == "epic" and parts[2]:
        fname = parts[3]
        if fname in (
            "bdd_scenarios.md",
            "bdd_scenarios.en.md",
            "manual_smoke_checklist.md",
        ):
            return False
        if fname.startswith("task_") and fname.endswith(".md"):
            changed = _changed_content_lines(repo_root, verified_sha, head_sha, norm)
            if not changed:
                return False
            return all(
                _TASK_FRONTMATTER_ARCHIVAL_LINE_RE.match(ln.strip()) for ln in changed
            )
        if fname.endswith(".md"):
            changed = _changed_content_lines(repo_root, verified_sha, head_sha, norm)
            if not changed:
                return False
            return all(_HLD_STATUS_DIFF_LINE_RE.match(ln.strip()) for ln in changed)
    return False


def compute_code_tree_fingerprint(
    repo_root: Path,
    ref: str = "HEAD",
    *,
    extra_excluded: set[str] | None = None,
) -> str:
    """Compute SHA-256 over git ls-tree -r -z <ref> excluding only allowed metadata paths."""
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "ls-tree", "-r", "-z", ref],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git ls-tree failed for ref '{ref}': {err}")
    kept: list[tuple[str, bytes]] = []
    for raw_entry in proc.stdout.split(b"\x00"):
        if not raw_entry:
            continue
        meta_bytes, sep, path_bytes = raw_entry.partition(b"\t")
        if not sep:
            continue
        rel_path = path_bytes.decode("utf-8", errors="surrogateescape")
        if _is_rebind_allowed_metadata_path(rel_path):
            continue
        if extra_excluded and _normalize_repo_rel_path(rel_path) in extra_excluded:
            continue
        kept.append((rel_path, meta_bytes + b"\t" + path_bytes))
    hasher = hashlib.sha256()
    for _, entry_bytes in sorted(kept, key=lambda item: item[0]):
        hasher.update(entry_bytes)
        hasher.update(b"\x00")
    return hasher.hexdigest()


def _resolve_base_and_merge_base(
    repo_root: Path,
    base_ref: str,
    target_ref: str = "HEAD",
) -> tuple[str, str]:
    """Resolve (base_commit_sha, merge_base_sha) for base_ref against target_ref."""
    ref_clean = (base_ref or "").strip()
    target_clean = (target_ref or "HEAD").strip()
    if not ref_clean:
        return "", ""
    try:
        base_proc = subprocess.run(
            [
                "git",
                "-C",
                str(repo_root),
                "rev-parse",
                "--verify",
                f"{ref_clean}^{{commit}}",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except (subprocess.SubprocessError, OSError):
        return "", ""
    if base_proc.returncode != 0 or not base_proc.stdout.strip():
        return "", ""
    base_sha = base_proc.stdout.strip()
    try:
        mb_proc = subprocess.run(
            ["git", "-C", str(repo_root), "merge-base", base_sha, target_clean],
            capture_output=True,
            text=True,
            check=False,
        )
    except (subprocess.SubprocessError, OSError):
        return base_sha, ""
    merge_base_sha = (
        mb_proc.stdout.strip()
        if mb_proc.returncode == 0 and mb_proc.stdout.strip()
        else ""
    )
    return base_sha, merge_base_sha


def _git_stdout(repo_root: Path, *args: str) -> str | None:
    """Return stripped stdout from `git -C <repo_root> ...` when exit code is 0."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def _is_git_repo(repo_root: Path) -> bool:
    return _git_stdout(repo_root, "rev-parse", "--is-inside-work-tree") == "true"


def _is_branch_or_named_ref(repo_root: Path, ref: str) -> bool:
    """Return True when ref is symbolic HEAD or a branch/remote ref (never a tag)."""
    ref_clean = (ref or "").strip()
    if not ref_clean:
        return False
    if ref_clean == "HEAD":
        return True
    if ref_clean.startswith("refs/"):
        if not ref_clean.startswith(("refs/heads/", "refs/remotes/")):
            return False
        candidates: tuple[str, ...] = (ref_clean,)
    else:
        candidates = (
            f"refs/heads/{ref_clean}",
            f"refs/remotes/{ref_clean}",
        )
    for candidate in candidates:
        try:
            proc = subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo_root),
                    "show-ref",
                    "--verify",
                    "--quiet",
                    candidate,
                ],
                capture_output=True,
                check=False,
            )
        except (subprocess.SubprocessError, OSError):
            return False
        if proc.returncode == 0:
            return True
    return False


def _classify_base_mode(
    repo_root: Path, base_ref: str, explicit_mode: str = "auto"
) -> str:
    """Classify base_ref as 'branch' or 'pinned' (raw commit SHA)."""
    if explicit_mode in ("pinned", "branch"):
        return explicit_mode
    return "branch" if _is_branch_or_named_ref(repo_root, base_ref) else "pinned"


def _resolve_receipt_base_branch(
    repo_root: Path,
    registry_data: Mapping[str, Any] | None,
    effective_base_ref: str,
    base_mode: str,
) -> str:
    """Resolve the live base branch associated with a receipt."""
    if base_mode == "branch" and effective_base_ref and effective_base_ref != "HEAD":
        return effective_base_ref
    resolved, _ = resolve_default_base_ref(repo_root, registry_data, None)
    if resolved:
        return resolved
    return effective_base_ref if base_mode == "branch" else ""


def _compute_base_moved_overlap(
    repo_root: Path, start_base_sha: str, end_base_sha: str
) -> list[str]:
    """Return sorted files touched by both the base advance and the current branch."""
    base_diff = _git_stdout(
        repo_root, "diff", "--name-only", f"{start_base_sha}..{end_base_sha}"
    )
    branch_diff = _git_stdout(
        repo_root, "diff", "--name-only", f"{start_base_sha}...HEAD"
    )
    base_files = {ln.strip() for ln in (base_diff or "").splitlines() if ln.strip()}
    branch_files = {ln.strip() for ln in (branch_diff or "").splitlines() if ln.strip()}
    return sorted(base_files & branch_files)


def _should_acquire_heavy_gate_turn(
    requested_profile: str,
    *,
    execute: bool,
    repo_root: Path | None,
    lock_dir: Path,
    env: Mapping[str, str] | None = None,
) -> bool:
    """Return True when this run must hold machine-wide heavy_gate_turn.lock."""
    if not execute or repo_root is None or requested_profile not in ("epic", "release"):
        return False
    active_env = os.environ if env is None else env
    if is_lock_dir_already_held(lock_dir, env=active_env):
        return False
    has_explicit_lock = bool((active_env.get("D3NEXUS_LOCK_DIR") or "").strip())
    if (
        active_env.get("VERIFY_SH_ACTIVE") == "1"
        or bool(active_env.get("PYTEST_CURRENT_TEST"))
    ) and not has_explicit_lock:
        return False
    return True


class _LandingQueueGateLink:
    """Brief-lock helper transitioning a matching active_turn SYNCING -> VERIFYING with heartbeats."""

    def __init__(
        self,
        repo_root: Path | None,
        *,
        base_branch: str,
        epic_slug: str | None,
    ) -> None:
        self._lq = _load_landing_queue()
        self._repo_root = repo_root
        self._common_dir: Path | None = None
        self._base_key = base_branch.removeprefix("refs/heads/").strip()
        self._raw_base = base_branch.strip()
        self._branch = ""
        self._epic_norm = ""
        self._pid = os.getpid()
        self._started = process_start_time(self._pid)
        self._active = False
        self._matched_base_key = ""
        self._has_state = False
        if self._lq is None or repo_root is None or not _is_git_repo(repo_root):
            return
        with contextlib.suppress(Exception):
            common_dir = self._lq.get_git_common_dir(repo_root)
            self._common_dir = common_dir
            if self._lq.state_path(common_dir).is_file():
                self._has_state = True
                self._branch = (
                    _git_stdout(repo_root, "symbolic-ref", "--quiet", "--short", "HEAD")
                    or ""
                )
                eff_epic = (
                    epic_slug
                    if epic_slug is not None
                    else _auto_resolve_epic_slug(repo_root)
                )
                if eff_epic:
                    self._epic_norm = self._lq.normalize_slug(eff_epic)

    @property
    def common_dir(self) -> Path | None:
        return self._common_dir

    def _find_matching_turn(
        self, state: dict[str, Any]
    ) -> tuple[str, dict[str, Any]] | tuple[None, None]:
        branches = state.get("branches")
        if self._lq is None or not isinstance(branches, dict):
            return None, None
        candidates = [k for k in (self._base_key, self._raw_base) if k]
        for key in candidates:
            bstate = branches.get(key)
            turn = bstate.get("active_turn") if isinstance(bstate, dict) else None
            if not isinstance(turn, dict):
                continue
            if turn.get("state") not in ("SYNCING", "VERIFYING"):
                continue
            branch_match = bool(self._branch and turn.get("branch") == self._branch)
            epic_match = bool(
                self._epic_norm
                and self._lq.normalize_slug(str(turn.get("epic", "")))
                == self._epic_norm
            )
            if branch_match or epic_match:
                return key, turn
        return None, None

    def enter_verifying(self) -> None:
        if self._lq is None or self._common_dir is None or not self._has_state:
            return
        with contextlib.suppress(Exception):
            now = self._lq._utc_now()
            now_iso = self._lq._format_iso(now)
            with self._lq.queue_lock(self._common_dir):
                state = self._lq.load_state(self._common_dir)
                bkey, turn = self._find_matching_turn(state)
                if bkey is None or turn is None:
                    return
                prev_state = str(turn.get("state", ""))
                turn["state"] = "VERIFYING"
                if prev_state != "VERIFYING":
                    turn["state_since"] = now_iso
                    self._lq.append_history(
                        state,
                        bkey,
                        "SET_STATE",
                        str(turn.get("epic", "")),
                        "state=VERIFYING (runner)",
                        now=now,
                    )
                turn["heartbeat_at"] = now_iso
                turn["runner_pid"] = self._pid
                turn["runner_started"] = self._started
                turn["runner_lock_exited_at"] = None
                self._lq.save_state(self._common_dir, state)
                self._matched_base_key = bkey
                self._active = True

    def heartbeat(self, *, lock_held: bool = False) -> None:
        if self._lq is None or self._common_dir is None or not self._active:
            return
        with contextlib.suppress(Exception):
            now_iso = self._lq._format_iso(self._lq._utc_now())
            with self._lq.queue_lock(self._common_dir):
                state = self._lq.load_state(self._common_dir)
                bstate = state.get("branches", {}).get(self._matched_base_key)
                turn = bstate.get("active_turn") if isinstance(bstate, dict) else None
                if (
                    not isinstance(turn, dict)
                    or turn.get("state") != "VERIFYING"
                    or turn.get("runner_pid") != self._pid
                ):
                    return
                if self._started and turn.get("runner_started") not in (
                    None,
                    "",
                    self._started,
                ):
                    return
                turn["heartbeat_at"] = now_iso
                if lock_held:
                    turn["last_lock_held_at"] = now_iso
                    turn["runner_lock_exited_at"] = None
                self._lq.save_state(self._common_dir, state)

    def exit_verifying(self) -> None:
        if self._lq is None or self._common_dir is None or not self._active:
            return
        with contextlib.suppress(Exception):
            now_iso = self._lq._format_iso(self._lq._utc_now())
            with self._lq.queue_lock(self._common_dir):
                state = self._lq.load_state(self._common_dir)
                bstate = state.get("branches", {}).get(self._matched_base_key)
                turn = bstate.get("active_turn") if isinstance(bstate, dict) else None
                if (
                    not isinstance(turn, dict)
                    or turn.get("state") != "VERIFYING"
                    or turn.get("runner_pid") != self._pid
                ):
                    return
                if self._started and turn.get("runner_started") not in (
                    None,
                    "",
                    self._started,
                ):
                    return
                turn["heartbeat_at"] = now_iso
                turn["runner_pid"] = None
                turn["runner_started"] = None
                turn["runner_lock_exited_at"] = now_iso
                self._lq.save_state(self._common_dir, state)
        self._active = False


@contextlib.contextmanager
def _queue_heartbeat_loop(queue_link: _LandingQueueGateLink, interval: float) -> Any:
    """Refresh active_turn heartbeat periodically while providers run."""
    stop = threading.Event()
    tick = min(15.0, max(0.05, float(interval)))

    def _run() -> None:
        while not stop.wait(tick):
            queue_link.heartbeat(lock_held=True)

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=2.0)


def _git_ref_commit(repo_root: Path, ref: str) -> str | None:
    out = _git_stdout(
        repo_root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"
    )
    return out if out else None


def _git_is_ancestor(repo_root: Path, ancestor: str, descendant: str) -> bool:
    try:
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(repo_root),
                "merge-base",
                "--is-ancestor",
                ancestor,
                descendant,
            ],
            capture_output=True,
            check=False,
        )
    except (subprocess.SubprocessError, OSError):
        return False
    return proc.returncode == 0


def _nearest_trunk(repo_root: Path) -> str | None:
    """Return the local trunk HEAD forked from most recently, or None when history cannot say."""
    head = _git_ref_commit(repo_root, "HEAD")
    from_develop = _git_stdout(repo_root, "merge-base", "refs/heads/develop", "HEAD")
    from_main = _git_stdout(repo_root, "merge-base", "refs/heads/main", "HEAD")
    # A HEAD that a trunk already contains has no commits of its own to compare.
    if not from_develop or not from_main or head in (from_develop, from_main):
        return None
    # An equal fork point gives the same diff against either trunk.
    if _git_is_ancestor(repo_root, from_main, from_develop):
        return "develop"
    if _git_is_ancestor(repo_root, from_develop, from_main):
        return "main"
    return None


def resolve_default_base_ref(
    repo_root: Path,
    registry_data: Mapping[str, Any] | None,
    explicit_base_ref: str | None,
) -> tuple[str | None, str | None]:
    """Resolve base_ref via 5-step priority with ancestor-aware origin/HEAD."""
    # 1. Explicit CLI --base-ref
    if isinstance(explicit_base_ref, str) and explicit_base_ref.strip():
        return explicit_base_ref.strip(), None

    # 2. check_quality.json top-level base_ref
    if isinstance(registry_data, Mapping):
        reg_base = registry_data.get("base_ref")
        if isinstance(reg_base, str) and reg_base.strip():
            return reg_base.strip(), None

    # 3. .agents/contract_map.json base_ref (fault-tolerant)
    contract_map = repo_root / ".agents" / "contract_map.json"
    if contract_map.is_file():
        doc: Any = None
        try:
            doc = json.loads(contract_map.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            doc = None
        if isinstance(doc, dict):
            cm_base = doc.get("base_ref")
            if isinstance(cm_base, str) and cm_base.strip():
                return cm_base.strip(), None

    # 4. Ancestor-aware refs/remotes/origin/HEAD
    sym_ref = _git_stdout(
        repo_root, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD"
    )
    prefix = "refs/remotes/origin/"
    if sym_ref and sym_ref.startswith(prefix):
        branch = sym_ref[len(prefix) :].strip()
        if branch:
            remote_sha = _git_ref_commit(repo_root, f"refs/remotes/origin/{branch}")
            local_sha = _git_ref_commit(repo_root, f"refs/heads/{branch}")
            if remote_sha and local_sha:
                if local_sha != remote_sha and _git_is_ancestor(
                    repo_root, local_sha, remote_sha
                ):
                    return f"origin/{branch}", None
                return branch, None
            if remote_sha:
                return f"origin/{branch}", None
            if local_sha:
                return branch, None

    # 5. Single local trunk, or the one of develop and main that HEAD forked from
    has_develop = _git_ref_commit(repo_root, "refs/heads/develop") is not None
    has_main = _git_ref_commit(repo_root, "refs/heads/main") is not None
    if has_develop and not has_main:
        return "develop", None
    if has_main and not has_develop:
        return "main", None
    if has_develop and has_main:
        nearest = _nearest_trunk(repo_root)
        if nearest is not None:
            return nearest, None
        return (
            None,
            "Ambiguous default base_ref: both local 'develop' and 'main' branches exist "
            "without --base-ref, check_quality.json base_ref, contract_map.json base_ref, "
            "or origin/HEAD, and the history of HEAD does not show which one it forked from",
        )
    return (
        None,
        "Unable to resolve default base_ref: neither local 'develop' nor 'main' exists "
        "without --base-ref, check_quality.json base_ref, contract_map.json base_ref, "
        "or origin/HEAD",
    )


def _resolve_and_verify_base_ref(
    repo_root: Path,
    registry_data: Mapping[str, Any] | None,
    explicit_base_ref: str | None,
) -> tuple[str | None, str | None]:
    resolved, err = resolve_default_base_ref(
        repo_root, registry_data, explicit_base_ref
    )
    if resolved is None:
        return None, err
    if _git_ref_commit(repo_root, resolved) is None:
        return (
            None,
            f"Resolved base_ref '{resolved}' does not resolve to a valid git commit "
            f"(git rev-parse --verify {resolved}^{{commit}} failed)",
        )
    return resolved, None


def _blocked_unresolved_base_ref(
    message: str,
    *,
    mode: str | None = None,
    profile: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "status": "BLOCKED",
        "findings": [{"code": "unresolved_base_ref", "message": message}],
        "kit_provenance": read_kit_provenance(),
        "aggregated": None,
    }
    if mode is not None:
        payload["mode"] = mode
    if profile is not None:
        payload["profile"] = profile
    if mode == "plan":
        payload["steps"] = []
    return payload


def _is_devtool_state_path(rel_path: str) -> bool:
    norm = _normalize_repo_rel_path(rel_path)
    return norm == ".devtool/state" or norm.startswith(".devtool/state/")


def _load_bookkeeping_paths() -> Any | None:
    """Import scripts/_bookkeeping_paths lazily when present in KIT_ROOT."""
    scripts_dir = KIT_ROOT / "scripts"
    if not (scripts_dir / "_bookkeeping_paths.py").is_file():
        return None
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    try:
        return importlib.import_module("_bookkeeping_paths")
    except ImportError:
        return None


_IDE_TITLE_COLOR_KEYS: frozenset[str] = frozenset(
    {
        "titleBar.activeBackground",
        "titleBar.inactiveBackground",
        "statusBar.background",
        "statusBar.inactiveBackground",
        "titleBar.activeForeground",
        "titleBar.inactiveForeground",
        "statusBar.foreground",
        "statusBar.inactiveForeground",
    }
)


def _strip_ide_title_metadata(raw: str) -> dict[str, Any] | None:
    try:
        obj = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    cleaned: dict[str, Any] = dict(obj)
    cleaned.pop("window.title", None)
    colors = cleaned.get("workbench.colorCustomizations")
    if isinstance(colors, dict):
        remaining = {k: v for k, v in colors.items() if k not in _IDE_TITLE_COLOR_KEYS}
        if remaining:
            cleaned["workbench.colorCustomizations"] = remaining
        else:
            cleaned.pop("workbench.colorCustomizations", None)
    return cleaned


def _is_benign_ide_title_settings_change(repo_root: Path) -> bool:
    """True when `.vscode/settings.json` differs from HEAD in `window.title` / bar colors alone."""
    try:
        current_raw = (repo_root / ".vscode" / "settings.json").read_text(
            encoding="utf-8"
        )
    except OSError:
        return False
    head_proc = subprocess.run(
        ["git", "-C", str(repo_root), "show", "HEAD:.vscode/settings.json"],
        capture_output=True,
        text=True,
        check=False,
    )
    before = _strip_ide_title_metadata(
        head_proc.stdout if head_proc.returncode == 0 else "{}"
    )
    after = _strip_ide_title_metadata(current_raw)
    if before is None or after is None or before != after:
        return False
    idx_proc = subprocess.run(
        ["git", "-C", str(repo_root), "show", ":0:.vscode/settings.json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if idx_proc.returncode == 0:
        staged = _strip_ide_title_metadata(idx_proc.stdout)
        if staged is None or staged != before:
            return False
    return True


_CLEAN_CHECK_EXEMPT_PREFIXES: tuple[str, ...] = (
    "build/quality",
    "build/reviews",
    ".devtool/logs",
)


def _is_clean_check_exempt(repo_root: Path, rel_path: str) -> bool:
    """Bookkeeping paths shared with run_external_review.py (obs #2047, #2040, #2320)."""
    norm = _normalize_repo_rel_path(rel_path)
    clean = _normalize_repo_rel_path(rel_path.replace("\\", "/")).rstrip("/")
    if ".." not in PurePosixPath(clean).parts and (
        clean in _CLEAN_CHECK_EXEMPT_PREFIXES
        or clean.startswith(("build/quality/", "build/reviews/", ".devtool/logs/"))
    ):
        return True
    bookkeeping = _load_bookkeeping_paths()
    if bookkeeping is None:
        if _is_devtool_state_path(rel_path):
            return True
        return norm == ".vscode/settings.json" and _is_benign_ide_title_settings_change(
            repo_root
        )
    if bookkeeping.is_bookkeeping_path(rel_path):
        return True
    if norm == bookkeeping.VSCODE_SETTINGS:
        return bool(
            bookkeeping.is_title_only_settings_change(repo_root)
            or _is_benign_ide_title_settings_change(repo_root)
        )
    if norm == bookkeeping.GATE_LEDGER_REL_PATH:
        return bool(bookkeeping.is_append_only_gate_ledger_change(repo_root))
    return False


def _check_clean_working_tree(repo_root: Path) -> tuple[bool, list[str]]:
    """Verify git status --porcelain -uall is clean, ignoring shared bookkeeping paths."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "status", "--porcelain", "-z", "-uall"],
            capture_output=True,
            check=False,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return False, [f"git status error: {exc}"]
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        return False, [f"git status failed: {err}"]
    tokens = proc.stdout.split(b"\x00")
    dirty: list[str] = []
    idx = 0
    while idx < len(tokens):
        raw = tokens[idx]
        idx += 1
        if not raw:
            continue
        if len(raw) < 4:
            dirty.append(raw.decode("utf-8", errors="replace"))
            continue
        status_xy = raw[:2].decode("ascii", errors="replace")
        path1 = raw[3:].decode("utf-8", errors="surrogateescape")
        if not _is_clean_check_exempt(repo_root, path1):
            dirty.append(path1)
        if status_xy[0] in ("R", "C") or status_xy[1] in ("R", "C"):
            if idx < len(tokens):
                path2 = tokens[idx].decode("utf-8", errors="surrogateescape")
                idx += 1
                if path2 and not _is_clean_check_exempt(repo_root, path2):
                    dirty.append(path2)
    return len(dirty) == 0, dirty


def read_integrity_mode(repo_root: Path) -> str:
    """The project's `verification_integrity` (`enforce` or `report`); a missing or unreadable key means `enforce`."""
    try:
        data = json.loads(
            (repo_root / ".agents" / "quality" / "check_quality.json").read_text(
                encoding="utf-8"
            )
        )
    except (OSError, UnicodeError, json.JSONDecodeError):
        return "enforce"
    is_report = (
        isinstance(data, dict) and data.get("verification_integrity") == "report"
    )
    return "report" if is_report else "enforce"


def _negative_proof_failure(root: Path) -> str | None:
    """Why `build/quality/negative_proof.json` does not vouch for the code tree at HEAD, or None when it does."""
    try:
        proof = json.loads(
            (root / "build" / "quality" / "negative_proof.json").read_text(
                encoding="utf-8"
            )
        )
    except (OSError, UnicodeError, json.JSONDecodeError):
        return "negative_proof_missing"
    if not isinstance(proof, dict):
        return "negative_proof_missing"
    head_tree = compute_code_tree_fingerprint(root)
    if proof.get("code_tree_sha") != head_tree:
        return f"negative_proof_stale: receipt={proof.get('code_tree_sha')} head={head_tree}"
    if proof.get("status") != "PASS":
        return f"negative_proof_status_{proof.get('status')}"
    return None


def mark_gate4_complete_on_receipt(
    repo_root: Path,
    *,
    sha: str = "",
    base_ref: str = "",
    require_negative_proof: bool = False,
    pre_review: bool = False,
) -> dict[str, Any]:
    """Certify an existing PASS gate4_receipt.json as complete after all Gate 4 checks pass.

    With `pre_review` the receipt gets `pre_review_complete` instead: the checks are the same, but
    `gate4_complete` stays as it is until `finalize_pre_review_receipt` has seen the review.
    """
    root = repo_root.resolve()
    receipt_file = root / "build" / "quality" / "gate4_receipt.json"

    def _fail(reason: str) -> dict[str, Any]:
        return {"status": "FAIL", "gate4_complete": False, "reason": reason}

    if not receipt_file.is_file():
        return _fail("missing_receipt")
    try:
        receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return _fail("corrupt_receipt")
    if not isinstance(receipt, dict):
        return _fail("corrupt_receipt")
    if receipt.get("status") != "PASS":
        return _fail("receipt_status_not_pass")
    if receipt.get("profile") != "epic":
        return _fail("receipt_profile_not_epic")
    if receipt.get("base_moved_during_run") is True:
        return _fail("base_moved_during_run")
    if not pre_review and (
        receipt.get("base_mode") == "pinned"
        or receipt.get("landing_certified") is False
    ):
        return _fail("pinned_base_not_landing_certified")
    if (
        not pre_review
        and receipt.get("pre_review_complete") is True
        and receipt.get("gate4_complete") is not True
    ):
        return _fail(
            "pre_review_receipt: run --finalize-pre-review after the review, or the epic profile again"
        )

    head_sha = _get_git_head(root)
    if not head_sha:
        return _fail("git_head_unavailable")
    req_sha = (sha or "").strip()
    if req_sha and req_sha != "0" * 40 and req_sha != head_sha:
        return _fail(f"sha_mismatch: requested={req_sha} head={head_sha}")
    if receipt.get("repository_sha") != head_sha:
        return _fail(
            f"receipt_sha_mismatch: receipt={receipt.get('repository_sha')} head={head_sha}"
        )

    _maybe_restore_ide_title_noise(root)
    is_clean, dirty_paths = _check_clean_working_tree(root)
    if not is_clean:
        return _fail(f"dirty_working_tree: {', '.join(dirty_paths[:5])}")

    req_base = (base_ref or "").strip()
    rec_base = str(receipt.get("base_ref") or "").strip()
    if req_base:
        if rec_base != req_base:
            return _fail(f"base_ref_mismatch: receipt={rec_base} requested={req_base}")
        cur_base_sha, cur_mb_sha = _resolve_base_and_merge_base(
            root, req_base, head_sha
        )
        if not cur_base_sha or not cur_mb_sha:
            return _fail(f"base_ref_unresolvable: {req_base}")
        rec_base_sha = str(receipt.get("base_sha") or "").strip()
        rec_mb_sha = str(receipt.get("merge_base_sha") or "").strip()
        if rec_base_sha != cur_base_sha or rec_mb_sha != cur_mb_sha:
            return _fail("base_binding_mismatch")
    elif rec_base and receipt.get("base_sha"):
        cur_base_sha, cur_mb_sha = _resolve_base_and_merge_base(
            root, rec_base, head_sha
        )
        if not cur_base_sha or not cur_mb_sha:
            return _fail(f"base_ref_unresolvable: {rec_base}")
        if (
            str(receipt.get("base_sha") or "").strip() != cur_base_sha
            or str(receipt.get("merge_base_sha") or "").strip() != cur_mb_sha
        ):
            return _fail("base_binding_mismatch")

    rec_code_tree = str(receipt.get("code_tree_sha") or "").strip()
    if not rec_code_tree:
        return _fail("missing_code_tree_sha")
    try:
        cur_code_tree = compute_code_tree_fingerprint(root, head_sha)
    except RuntimeError as exc:
        return _fail(f"code_tree_fingerprint_failed: {exc}")
    if cur_code_tree != rec_code_tree:
        return _fail("code_tree_sha_mismatch")

    if require_negative_proof and read_integrity_mode(root) == "enforce":
        proof_failure = _negative_proof_failure(root)
        if proof_failure:
            return _fail(proof_failure)

    updated = dict(receipt)
    if not str(updated.get("verified_code_sha") or "").strip():
        updated["verified_code_sha"] = head_sha
    if pre_review:
        updated["pre_review_complete"] = True
    else:
        updated["gate4_complete"] = True
        updated["gate4_completed_at"] = time.time()
        if updated.get("base_mode") == "branch":
            updated["landing_certified"] = True
    try:
        _atomic_write_json(receipt_file, updated)
    except OSError as exc:
        return _fail(f"write_failed: {exc}")

    out: dict[str, Any] = {
        "status": "PASS",
        "gate4_complete": updated.get("gate4_complete") is True,
        "repository_sha": head_sha,
        "verified_code_sha": updated["verified_code_sha"],
        "code_tree_sha": rec_code_tree,
        "base_ref": updated.get("base_ref", ""),
        "base_sha": updated.get("base_sha", ""),
        "merge_base_sha": updated.get("merge_base_sha", ""),
        "receipt_path": str(receipt_file),
    }
    for key in ("base_mode", "base_branch", "landing_certified"):
        if key in updated:
            out[key] = updated[key]
    return out


def receipt_reuse_failure(
    repo_root: Path,
    *,
    profile: str,
    base_ref: str,
    since: datetime,
    sha: str = "",
) -> str | None:
    """Why `gate4_receipt.json` cannot stand in for a run, or None when it can; reads the receipt, never writes it.

    Repeats the checks of `mark_gate4_complete_on_receipt` and adds the age and the profile.
    """
    root = repo_root.resolve()
    try:
        receipt = json.loads(
            (root / "build" / "quality" / "gate4_receipt.json").read_text(
                encoding="utf-8"
            )
        )
    except (OSError, UnicodeError, json.JSONDecodeError):
        return "missing_receipt"
    if not isinstance(receipt, dict):
        return "missing_receipt"
    if receipt.get("status") != "PASS":
        return "receipt_status_not_pass"
    stamp = receipt.get("timestamp")
    # `>=` and not `<`: a timestamp that is NaN is older than any time
    if not (isinstance(stamp, (int, float)) and stamp >= since.timestamp()):
        return "receipt_older_than_requested"
    if receipt.get("profile") != profile:
        return "receipt_profile_mismatch"
    if receipt.get("base_moved_during_run") is True:
        return "base_moved_during_run"
    req_base_mode = _classify_base_mode(root, base_ref)
    if profile in ("epic", "release") and req_base_mode == "branch":
        if (
            receipt.get("base_mode") == "pinned"
            or receipt.get("landing_certified") is False
        ):
            return "pinned_base_not_landing_certified"

    head_sha = _get_git_head(root)
    req_sha = (sha or "").strip()
    if (
        not head_sha
        or receipt.get("repository_sha") != head_sha
        or (req_sha and req_sha != "0" * 40 and req_sha != head_sha)
    ):
        return "receipt_sha_mismatch"

    _maybe_restore_ide_title_noise(root)
    if not _check_clean_working_tree(root)[0]:
        return "dirty_working_tree"

    cur_base_sha, cur_mb_sha = _resolve_base_and_merge_base(root, base_ref, head_sha)
    recorded_base = (
        str(receipt.get("base_sha") or "").strip(),
        str(receipt.get("merge_base_sha") or "").strip(),
    )
    if (
        not cur_base_sha
        or not cur_mb_sha
        or recorded_base != (cur_base_sha, cur_mb_sha)
    ):
        return "base_binding_mismatch"

    rec_code_tree = str(receipt.get("code_tree_sha") or "").strip()
    try:
        cur_code_tree = compute_code_tree_fingerprint(root, head_sha)
    except (RuntimeError, OSError):
        return "code_tree_sha_mismatch"
    if not rec_code_tree or rec_code_tree != cur_code_tree:
        return "code_tree_sha_mismatch"
    return None


def _rebind_receipt(
    repo_root: Path,
    *,
    profile: str,
    base_ref: str,
    target_sha: str,
    require_negative_proof: bool,
    epic_dir: str = "",
) -> dict[str, Any]:
    """Re-bind a PASS gate4_receipt.json to HEAD iff the non-metadata code tree is unchanged.

    Without `epic_dir` the receipt must be `gate4_complete`. With it, a receipt marked
    `pre_review_complete` is accepted too, a decided review of the same code is required, and the
    receipt becomes `gate4_complete`.
    """
    root = repo_root.resolve()
    receipt_file = root / "build" / "quality" / "gate4_receipt.json"

    def _ineligible(reason: str) -> dict[str, Any]:
        return {"status": "REBIND_INELIGIBLE", "rebound": False, "reason": reason}

    if not receipt_file.is_file():
        return _ineligible("missing_receipt")
    try:
        receipt_bytes = receipt_file.read_bytes()
        receipt = json.loads(receipt_bytes.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return _ineligible("corrupt_receipt")
    if not isinstance(receipt, dict):
        return _ineligible("corrupt_receipt")

    if receipt.get("status") != "PASS":
        return _ineligible("receipt_status_not_pass")
    if receipt.get("base_moved_during_run") is True:
        return _ineligible("base_moved_during_run")
    pinned_upgrade = receipt.get("base_mode") == "pinned" and bool(epic_dir)
    req_base = (base_ref or "").strip()
    rec_base = str(receipt.get("base_ref") or "").strip()
    if receipt.get("base_mode") == "pinned":
        if not pinned_upgrade:
            return _ineligible("pinned_base_not_landing_certified")
        if not req_base or not _is_branch_or_named_ref(root, req_base):
            return _ineligible("pinned_base_not_landing_certified")
    elif receipt.get("landing_certified") is False:
        return _ineligible("pinned_base_not_landing_certified")

    head_sha = _get_git_head(root)
    if pinned_upgrade:
        rec_base_sha_pre = str(receipt.get("base_sha") or "").strip()
        rec_mb_sha_pre = str(receipt.get("merge_base_sha") or "").strip()
        if not rec_base_sha_pre or not rec_mb_sha_pre:
            return _ineligible("missing_base_binding")
        if not head_sha:
            return _ineligible("git_head_unavailable")
        cur_base_pre, cur_mb_pre = _resolve_base_and_merge_base(
            root, req_base, head_sha
        )
        if not cur_base_pre or not cur_mb_pre:
            return _ineligible(f"base_ref_unresolvable: {req_base}")
        if cur_base_pre != rec_base_sha_pre or cur_mb_pre != rec_mb_sha_pre:
            return _ineligible("pinned_base_not_landing_certified")

    marked_before_review = bool(epic_dir) and receipt.get("pre_review_complete") is True
    if receipt.get("gate4_complete") is not True and not marked_before_review:
        return _ineligible("gate4_incomplete")
    if receipt.get("profile") != profile:
        return _ineligible(
            f"profile_mismatch: receipt={receipt.get('profile')} requested={profile}"
        )

    if not pinned_upgrade and (not req_base or rec_base != req_base):
        return _ineligible(
            f"base_ref_mismatch: receipt={rec_base} requested={req_base}"
        )

    raw_verified = receipt.get("verified_code_sha")
    raw_code_tree = receipt.get("code_tree_sha")
    if not isinstance(raw_verified, str) or not raw_verified.strip():
        return _ineligible("missing_verified_code_sha")
    if not isinstance(raw_code_tree, str) or not raw_code_tree.strip():
        return _ineligible("missing_code_tree_sha")
    verified_code_sha = raw_verified.strip()
    receipt_code_tree_sha = raw_code_tree.strip()

    if not head_sha:
        return _ineligible("git_head_unavailable")
    req_target = (target_sha or "").strip()
    if req_target and req_target != "0" * 40 and req_target != head_sha:
        return _ineligible(
            f"target_sha_mismatch: requested={req_target} head={head_sha}"
        )

    rec_base_sha = str(receipt.get("base_sha") or "").strip()
    rec_mb_sha = str(receipt.get("merge_base_sha") or "").strip()
    if not rec_base_sha or not rec_mb_sha:
        return _ineligible("missing_base_binding")
    cur_base_sha, cur_mb_sha = _resolve_base_and_merge_base(root, req_base, head_sha)
    if not cur_base_sha or not cur_mb_sha:
        return _ineligible(f"base_ref_unresolvable: {req_base}")
    if cur_base_sha != rec_base_sha or cur_mb_sha != rec_mb_sha:
        if pinned_upgrade:
            return _ineligible("pinned_base_not_landing_certified")
        return _ineligible(
            f"base_ref_moved: expected=({rec_base_sha},{rec_mb_sha}) actual=({cur_base_sha},{cur_mb_sha})"
        )

    _maybe_restore_ide_title_noise(root)
    is_clean, dirty_paths = _check_clean_working_tree(root)
    if not is_clean:
        return _ineligible(f"dirty_working_tree: {', '.join(dirty_paths[:5])}")

    try:
        anc_proc = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "merge-base",
                "--is-ancestor",
                verified_code_sha,
                head_sha,
            ],
            capture_output=True,
            check=False,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return _ineligible(f"git_ancestor_error: {exc}")
    if anc_proc.returncode != 0:
        return _ineligible(f"not_ancestor: {verified_code_sha}..{head_sha}")

    try:
        diff_proc = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "diff",
                "--name-status",
                "--no-renames",
                "-z",
                verified_code_sha,
                head_sha,
            ],
            capture_output=True,
            check=False,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return _ineligible(f"git_diff_error: {exc}")
    if diff_proc.returncode != 0:
        return _ineligible("git_diff_failed")

    raw_tokens = [
        tok.decode("utf-8", errors="surrogateescape")
        for tok in diff_proc.stdout.split(b"\x00")
        if tok
    ]
    changed_entries: list[tuple[str, str]] = []
    idx = 0
    while idx + 1 < len(raw_tokens):
        changed_entries.append((raw_tokens[idx], raw_tokens[idx + 1]))
        idx += 2
    changed_files = [p for _, p in changed_entries]

    disallowed: list[str] = []
    archival_excluded: set[str] = set()
    for st_code, p in changed_entries:
        if _is_rebind_allowed_metadata_path(p):
            continue
        if _is_stage4_archival_change(root, verified_code_sha, head_sha, st_code, p):
            archival_excluded.add(_normalize_repo_rel_path(p))
            continue
        disallowed.append(p)
    if disallowed:
        return _ineligible(f"non_metadata_paths_changed: {', '.join(disallowed[:5])}")

    try:
        if archival_excluded:
            verified_fp = compute_code_tree_fingerprint(root, verified_code_sha)
            if verified_fp != receipt_code_tree_sha:
                return _ineligible("code_tree_sha_mismatch")
            base_excl_fp = compute_code_tree_fingerprint(
                root, verified_code_sha, extra_excluded=archival_excluded
            )
            head_excl_fp = compute_code_tree_fingerprint(
                root, head_sha, extra_excluded=archival_excluded
            )
            if head_excl_fp != base_excl_fp:
                return _ineligible("code_tree_sha_mismatch")
            cur_code_tree_sha = receipt_code_tree_sha
        else:
            cur_code_tree_sha = compute_code_tree_fingerprint(root, head_sha)
            if cur_code_tree_sha != receipt_code_tree_sha:
                return _ineligible("code_tree_sha_mismatch")
    except RuntimeError as exc:
        return _ineligible(f"code_tree_fingerprint_failed: {exc}")

    if require_negative_proof and read_integrity_mode(root) == "enforce":
        proof_failure = _negative_proof_failure(root)
        if proof_failure:
            return _ineligible(proof_failure)

    if epic_dir:
        review_failure = _review_failure(root, epic_dir, req_base)
        if review_failure:
            return _ineligible(review_failure)

    prev_repo_sha = str(receipt.get("repository_sha") or "").strip()
    updated = dict(receipt)
    updated["repository_sha"] = head_sha
    updated["rebound_from_sha"] = prev_repo_sha
    updated["rebound_at"] = time.time()
    if pinned_upgrade:
        updated["base_mode"] = "branch"
        updated["base_ref"] = req_base
        updated["base_branch"] = req_base
        updated["base_moved_during_run"] = False
        updated["landing_certified"] = True
    if epic_dir and receipt.get("gate4_complete") is not True:
        updated["gate4_complete"] = True
        updated["gate4_completed_at"] = time.time()
    try:
        if receipt_file.read_bytes() != receipt_bytes:
            return _ineligible("receipt_changed")
    except OSError:
        return _ineligible("receipt_changed")
    try:
        _atomic_write_json(receipt_file, updated)
    except OSError as exc:
        return _ineligible(f"write_failed: {exc}")

    out: dict[str, Any] = {
        "status": "PASS",
        "rebound": True,
        "profile": profile,
        "repository_sha": head_sha,
        "verified_code_sha": verified_code_sha,
        "rebound_from_sha": prev_repo_sha,
        "code_tree_sha": cur_code_tree_sha,
        "base_ref": req_base,
        "base_sha": cur_base_sha,
        "merge_base_sha": cur_mb_sha,
        "gate4_complete": True,
        "changed_metadata_files": changed_files,
        "receipt_path": str(receipt_file),
    }
    for key in ("base_mode", "base_branch", "landing_certified"):
        if key in updated:
            out[key] = updated[key]
    return out


def rebind_gate4_receipt_if_code_unchanged(
    repo_root: Path,
    *,
    profile: str = "epic",
    base_ref: str = "develop",
    target_sha: str = "",
    require_negative_proof: bool = False,
) -> dict[str, Any]:
    """Re-bind a complete PASS gate4_receipt.json to HEAD iff non-metadata code tree is unchanged."""
    return _rebind_receipt(
        repo_root,
        profile=profile,
        base_ref=base_ref,
        target_sha=target_sha,
        require_negative_proof=require_negative_proof,
    )


_HUMAN_READ_LINE = re.compile(r"^HUMAN_READ_REQUIRED: \S+ reasons=(\S*)$", re.MULTILINE)
REVIEW_CHILD_TIMEOUT_SEC = 600


def _review_failure(root: Path, epic_dir: str, base_ref: str) -> str:
    """Why no decided review of this code exists, or an empty text when there is one.

    Starts the review check and the audit of the kit and repeats no rule of either: the audit says
    through its reasons `review-missing` and `critic-missing` whether a review of this code exists.
    """
    skills = Path(__file__).resolve().parents[3]
    scripts = skills / "dev-implementation" / "resources" / "scripts"
    silent = f"no answer after {REVIEW_CHILD_TIMEOUT_SEC} s"
    try:
        check = subprocess.run(
            [
                sys.executable,
                str(scripts / "run_external_review.py"),
                "check",
                "--kind",
                "code",
                "--epic-dir",
                epic_dir,
            ],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=REVIEW_CHILD_TIMEOUT_SEC,
        )
    except subprocess.TimeoutExpired:
        return f"review_check_failed: {silent}"
    if check.returncode != 0:
        return f"review_check_failed: exit {check.returncode}"
    try:
        audit = subprocess.run(
            [
                sys.executable,
                str(scripts / "audit_epic.py"),
                "--base",
                base_ref,
                "--require-proof",
                "--epic-dir",
                epic_dir,
            ],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=REVIEW_CHILD_TIMEOUT_SEC,
        )
    except subprocess.TimeoutExpired:
        return f"audit_epic_failed: {silent}"
    if audit.returncode != 0:
        return f"audit_epic_failed: exit {audit.returncode}"
    lines = _HUMAN_READ_LINE.findall(audit.stdout)
    codes = lines[-1].split(",") if lines else []
    if not lines or {"review-missing", "critic-missing"} & set(codes):
        return "review_missing"
    return ""


def finalize_pre_review_receipt(
    repo_root: Path,
    *,
    epic_dir: str,
    base_ref: str,
    target_sha: str = "",
) -> dict[str, Any]:
    """Turn the `pre_review_complete` mark into `gate4_complete` once a decided review of the same code exists."""
    eff_base = (base_ref or "").strip()
    if not eff_base:
        root = repo_root.resolve()
        receipt_data = _read_receipt(root / "build" / "quality" / "gate4_receipt.json")
        if receipt_data.get("base_mode") == "pinned":
            eff_base = str(receipt_data.get("base_branch") or "").strip()
            if not eff_base:
                reg_data = _read_json_safe(
                    root / ".agents" / "quality" / "check_quality.json", {}
                )
                resolved_base, _ = resolve_default_base_ref(root, reg_data, None)
                eff_base = resolved_base or ""
    return _rebind_receipt(
        repo_root,
        profile="epic",
        base_ref=eff_base,
        target_sha=target_sha,
        require_negative_proof=True,
        epic_dir=epic_dir,
    )


def _get_validator() -> Callable[..., dict[str, Any]]:
    mod = importlib.import_module("validate_quality_contract")
    val_fn: Callable[..., dict[str, Any]] = mod.validate_registry
    return val_fn


def _get_aggregator() -> Callable[..., dict[str, Any]]:
    mod = importlib.import_module("aggregate_quality_results")
    agg_fn: Callable[..., dict[str, Any]] = mod.aggregate_results
    return agg_fn


def _find_manifest_path(root: Path, provider_item: dict[str, Any]) -> Path | None:
    p_id = provider_item.get("id", "")
    skill = provider_item.get("skill", "")
    candidates = [root / ".agents" / "quality" / f"{p_id}.json"]
    platform = p_id.split("-")[0]
    if platform:
        candidates.append(root / ".agents" / "quality" / f"{platform}-quality.json")
    for part in skill.split(":")[-1].split("-"):
        if part and part not in ("quality", "check"):
            candidates.append(root / ".agents" / "quality" / f"{part}-quality.json")
    return next((c for c in candidates if c and c.is_file()), None)


def _fast_before_heavy(caps: list[str], manifest_data: Mapping[str, Any]) -> list[str]:
    """Move fast static capabilities before the first heavy one; the rest keeps its order."""
    heavy = [is_heavy_capability(cap, manifest_data) for cap in caps]
    if True not in heavy:
        return caps
    first = heavy.index(True)
    early = [
        cap
        for cap, is_heavy in zip(caps[first:], heavy[first:])
        if cap in _RUN_FIRST_CAPABILITIES and not is_heavy
    ]
    return caps[:first] + early + [cap for cap in caps[first:] if cap not in early]


def _effective_profile_capabilities(
    manifest_data: Mapping[str, Any],
    profile: str,
    *,
    include_fast_epic_static: bool = True,
) -> list[str]:
    """Return the capabilities of `profile` in run order: fast static ones before heavy ones.

    On `pr` the fast static epic-only capabilities are added."""
    profiles = manifest_data.get("profiles")
    if not isinstance(profiles, Mapping):
        return []
    base_caps = profiles.get(profile)
    if not isinstance(base_caps, list):
        return []
    effective: list[str] = []
    seen: set[str] = set()
    for cap in base_caps:
        if isinstance(cap, str) and cap and cap not in seen:
            effective.append(cap)
            seen.add(cap)

    if profile != "pr" or not include_fast_epic_static:
        return _fast_before_heavy(effective, manifest_data)

    epic_caps = profiles.get("epic")
    if not isinstance(epic_caps, list):
        return _fast_before_heavy(effective, manifest_data)

    raw_heavy = manifest_data.get("heavy_capabilities")
    heavy_set = (
        {str(c) for c in raw_heavy if isinstance(c, str)}
        if isinstance(raw_heavy, list)
        else set()
    )
    raw_rbr = manifest_data.get("run_before_review")
    rbr_set = (
        {str(c) for c in raw_rbr if isinstance(c, str)}
        if isinstance(raw_rbr, list)
        else set()
    )

    for cap in epic_caps:
        if not isinstance(cap, str) or not cap or cap in seen:
            continue
        if cap in heavy_set:
            continue
        if cap in rbr_set or cap in FAST_STATIC_EPIC_CAPABILITIES:
            effective.append(cap)
            seen.add(cap)
    return _fast_before_heavy(effective, manifest_data)


def _is_python_test_path(rel_path: str) -> bool:
    name = PurePosixPath(rel_path).name
    return (
        name == "conftest.py"
        or (name.startswith("test_") and name.endswith(".py"))
        or name.endswith("_test.py")
    )


def _downstream_candidates(root: Path) -> list[str]:
    """Repo-relative files that may be a downstream test: what git tracks or does not ignore.

    Without git, or when git fails, the folder tree is walked instead.
    """
    listed: set[str] | None = None
    try:
        proc = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=str(root),
            capture_output=True,
            check=False,
        )
    except (subprocess.SubprocessError, OSError):
        proc = None
    if proc is not None and proc.returncode == 0:
        listed = set()
        for raw in proc.stdout.split(b"\0"):
            rel = _normalize_repo_rel_path(os.fsdecode(raw))
            if rel and (root / rel).is_file():
                listed.add(rel)
    if listed is None:
        listed = set()
        for dirpath, dirnames, filenames in os.walk(str(root), topdown=True):
            dirnames[:] = [d for d in dirnames if d not in _DOWNSTREAM_IGNORED_DIRS]
            listed.update(
                (Path(dirpath) / fname).relative_to(root).as_posix()
                for fname in filenames
            )
    return sorted(
        rel
        for rel in listed
        if _DOWNSTREAM_IGNORED_DIRS.isdisjoint(PurePosixPath(rel).parts)
    )


def discover_downstream_test_targets(
    repo_root: Path,
    changed_files: Sequence[str],
) -> list[str]:
    """Discover pytest files under `repo_root` covering changed Python source modules."""
    root = repo_root.resolve()
    if not root.is_dir() or not changed_files:
        return []

    full_modules: set[str] = set()
    leaf_stems: set[str] = set()
    path_refs: set[str] = set()

    for raw_path in changed_files:
        rel = _normalize_repo_rel_path(str(raw_path))
        if not rel or not rel.endswith(".py") or _is_python_test_path(rel):
            continue
        no_ext = rel[:-3]
        parts = [p for p in no_ext.split("/") if p]
        if not parts:
            continue
        path_refs.add(rel)
        dotted_full = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
        if dotted_full:
            full_modules.add(dotted_full)

        stripped_parts: list[str] = []
        if parts[0] in ("src", "lib") and len(parts) > 1:
            stripped_parts = parts[1:]
        elif "src" in parts:
            src_idx = parts.index("src")
            if src_idx + 1 < len(parts):
                stripped_parts = parts[src_idx + 1 :]
        if stripped_parts:
            stripped_rel = "/".join(stripped_parts) + ".py"
            path_refs.add(stripped_rel)
            mod_parts = (
                stripped_parts[:-1]
                if stripped_parts[-1] == "__init__"
                else stripped_parts
            )
            if mod_parts:
                full_modules.add(".".join(mod_parts))

        leaf = parts[-2] if parts[-1] == "__init__" and len(parts) >= 2 else parts[-1]
        if len(leaf) >= 3 and leaf not in _GENERIC_PY_STEMS:
            leaf_stems.add(leaf)

    if not full_modules and not leaf_stems and not path_refs:
        return []

    discovered: list[str] = []
    for rel_test in _downstream_candidates(root):
        fname = PurePosixPath(rel_test).name
        if not (
            (fname.startswith("test_") and fname.endswith(".py"))
            or fname.endswith("_test.py")
        ):
            continue
        full_path = root / rel_test

        # 1. Delimited filename stem match
        test_stem = PurePosixPath(fname).stem
        stem_tokens = {tok for tok in re.split(r"[_-]+", test_stem) if tok}
        if leaf_stems & stem_tokens:
            discovered.append(rel_test)
            continue

        # 2. AST import match & literal path reference match
        try:
            source = full_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        if any(ref in source for ref in path_refs):
            discovered.append(rel_test)
            continue

        matched_ast = False
        try:
            tree = ast.parse(source, filename=rel_test)
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        name = alias.name
                        if (
                            name in full_modules
                            or name in leaf_stems
                            or any(name.startswith(f"{mod}.") for mod in full_modules)
                        ):
                            matched_ast = True
                            break
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    if (
                        mod in full_modules
                        or mod in leaf_stems
                        or any(mod.startswith(f"{m}.") for m in full_modules)
                    ):
                        matched_ast = True
                    else:
                        for alias in node.names:
                            combined = f"{mod}.{alias.name}" if mod else alias.name
                            if combined in full_modules or alias.name in full_modules:
                                matched_ast = True
                                break
                if matched_ast:
                    break
        if matched_ast:
            discovered.append(rel_test)

    return sorted(set(discovered))


def _collect_changed_files_for_downstream_tests(
    repo_root: Path,
    base_ref: str,
) -> list[str]:
    if not _is_git_repo(repo_root):
        return []
    changed: set[str] = set()
    merge_base = _git_stdout(repo_root, "merge-base", base_ref, "HEAD")
    diff_base = merge_base or base_ref
    for git_args in (
        ("diff", "--name-only", f"{diff_base}..HEAD"),
        ("diff", "--name-only", "HEAD"),
        ("diff", "--name-only", "--cached"),
        ("ls-files", "--others", "--exclude-standard"),
    ):
        out = _git_stdout(repo_root, *git_args)
        if out:
            for line in out.splitlines():
                norm = _normalize_repo_rel_path(line)
                if norm:
                    changed.add(norm)
    return sorted(changed)


def _extract_pytest_invocation(
    cmd: Sequence[str],
) -> tuple[list[str], list[str], str | None] | None:
    """Return `(runner_prefix, pytest_args, wrapper_dir)` when `cmd` runs pytest."""
    tokens = [str(t) for t in cmd if isinstance(t, str) and t.strip()]
    if not tokens:
        return None

    wrapper_dir: str | None = None
    for idx, tok in enumerate(tokens):
        if tok == "--directory" and idx + 1 < len(tokens):
            wrapper_dir = _normalize_repo_rel_path(tokens[idx + 1])
        elif tok.startswith("--directory="):
            wrapper_dir = _normalize_repo_rel_path(tok[len("--directory=") :])

    for idx, tok in enumerate(tokens):
        if tok == "-m" and idx + 1 < len(tokens) and tokens[idx + 1] == "pytest":
            return tokens[: idx + 2], tokens[idx + 2 :], wrapper_dir
        if Path(tok).name.lower() == "pytest":
            return tokens[: idx + 1], tokens[idx + 1 :], wrapper_dir
    return None


def _pytest_command_uncovered_targets(
    caps_to_run: Sequence[str],
    capabilities: Mapping[str, Any],
    targets: Sequence[str],
    suite_capabilities: Sequence[str] = (),
) -> list[str]:
    """Return targets not covered by an unfiltered pytest run in `caps_to_run`.

    A capability of `suite_capabilities` in `caps_to_run` covers every target: the project
    says that a script of it runs the tests, and the kit cannot look inside the script.
    """
    if not targets or any(name in caps_to_run for name in suite_capabilities):
        return []
    covered: set[str] = set()
    for cap_name in caps_to_run:
        cap_val = capabilities.get(cap_name)
        if isinstance(cap_val, Mapping):
            raw_cmd = cap_val.get("command", [])
        elif isinstance(cap_val, list):
            raw_cmd = cap_val
        else:
            raw_cmd = []
        if not isinstance(raw_cmd, list) or not raw_cmd:
            continue
        parsed = _extract_pytest_invocation(raw_cmd)
        if parsed is None:
            continue
        _, pytest_args, wrapper_dir = parsed

        # Treat -k or :: as filtered (does not satisfy unfiltered downstream coverage)
        is_filtered = False
        for arg in pytest_args:
            if arg == "-k" or arg.startswith("-k") or "::" in arg:
                is_filtered = True
                break
        if is_filtered:
            continue

        pos_args: list[str] = []
        idx = 0
        while idx < len(pytest_args):
            arg = pytest_args[idx]
            if arg == "--":
                pos_args.extend(pytest_args[idx + 1 :])
                break
            if arg in _PYTEST_VALUE_FLAGS:
                idx += 2
                continue
            if arg.startswith("-"):
                idx += 1
                continue
            pos_args.append(arg)
            idx += 1

        if not pos_args:
            if not wrapper_dir:
                return []
            for target in targets:
                if target == wrapper_dir or target.startswith(wrapper_dir + "/"):
                    covered.add(target)
            continue

        for raw_arg in pos_args:
            clean = raw_arg.strip().replace("\\", "/").removeprefix("./").rstrip("/")
            if wrapper_dir and clean not in (".", ""):
                resolved = posixpath.normpath(f"{wrapper_dir}/{clean}")
            elif wrapper_dir and clean in (".", ""):
                resolved = wrapper_dir
            else:
                resolved = clean or "."
            for target in targets:
                if (
                    resolved == "."
                    or target == resolved
                    or target.startswith(resolved + "/")
                ):
                    covered.add(target)

    return [t for t in targets if t not in covered]


def _manifest_suite_capabilities(manifest: Mapping[str, Any]) -> list[str]:
    """Names in the optional `test_suite_capabilities` of a manifest; none when it is no list."""
    raw = manifest.get("test_suite_capabilities")
    return (
        [name for name in raw if isinstance(name, str)] if isinstance(raw, list) else []
    )


def _downstream_note(
    root: Path,
    base_ref: str,
    profile: str,
    caps_to_run: Sequence[str],
    manifest: Mapping[str, Any],
) -> str | None:
    """Say which tests of a changed module a profile other than `pr` leaves out, or None.

    Makes the search of the profile `pr` without running a test.
    """
    capabilities = manifest.get("capabilities", {})
    uncovered = _pytest_command_uncovered_targets(
        caps_to_run,
        capabilities if isinstance(capabilities, Mapping) else {},
        discover_downstream_test_targets(
            root, _collect_changed_files_for_downstream_tests(root, base_ref)
        ),
        _manifest_suite_capabilities(manifest),
    )
    if not uncovered:
        return None
    head = f"{_DOWNSTREAM_NOTE_PREFIX}{profile}. "
    if len(uncovered) == 1:
        text = (
            f"{head}1 test file imports or names a changed module, and no pytest"
            f" command of this profile names it: {uncovered[0]}."
        )
    else:
        more = f" and {len(uncovered) - 3} more" if len(uncovered) > 3 else ""
        text = (
            f"{head}{len(uncovered)} test files import or name a changed module,"
            " and no pytest command of this profile names them:"
            f" {', '.join(uncovered[:3])}{more}."
        )
    if "test_suite_capabilities" not in manifest:
        text += (
            " If a script of the project runs them, list its capability in"
            " test_suite_capabilities."
        )
    return text


def _build_downstream_pytest_command(
    capabilities: Mapping[str, Any],
    uncovered_targets: Sequence[str],
) -> list[str]:
    """Build an unfiltered pytest command reusing the manifest's Python/uv runner when present."""
    runner_prefix: list[str] | None = None
    wrapper_dir: str | None = None

    candidate_caps: list[Any] = []
    if "test" in capabilities:
        candidate_caps.append(capabilities["test"])
    for cap_name, cap_val in capabilities.items():
        if cap_name != "test":
            candidate_caps.append(cap_val)

    for cap_val in candidate_caps:
        raw_cmd = (
            cap_val.get("command", [])
            if isinstance(cap_val, Mapping)
            else (cap_val if isinstance(cap_val, list) else [])
        )
        parsed = _extract_pytest_invocation(raw_cmd)
        if parsed is not None:
            runner_prefix, _, wrapper_dir = parsed
            break

    if runner_prefix is None:
        runner_prefix = [sys.executable, "-m", "pytest"]

    scoped_targets = [
        posixpath.relpath(t, wrapper_dir) if wrapper_dir else t
        for t in uncovered_targets
    ]
    return [*runner_prefix, "-q", "--tb=short", *scoped_targets]


def _collect_planned_steps(
    plan_providers: list[dict[str, Any]],
    profile: str,
    repo_root: Path | None,
    *,
    include_fast_epic_static: bool = True,
) -> list[tuple[str, str]]:
    """Return ordered (provider_id, capability) pairs planned for profile."""
    steps: list[tuple[str, str]] = []
    if repo_root is None:
        return [(str(item.get("id", "provider")), "check") for item in plan_providers]
    for item in plan_providers:
        p_id = str(item.get("id", "provider"))
        manifest_path = _find_manifest_path(repo_root, item)
        if manifest_path is None:
            steps.append((p_id, "check"))
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            steps.append((p_id, "check"))
            continue
        caps = _effective_profile_capabilities(
            manifest,
            profile,
            include_fast_epic_static=include_fast_epic_static,
        )
        if caps:
            for cap in caps:
                steps.append((p_id, str(cap)))
        else:
            steps.append((p_id, "check"))
    return steps


def _plan_step_stats(
    plan_providers: list[dict[str, Any]],
    profile: str,
    repo_root: Path | None,
    *,
    include_fast_epic_static: bool = True,
) -> tuple[int, bool]:
    """Count total planned capabilities across providers and detect E2E workloads."""
    if repo_root is None:
        return max(1, len(plan_providers)), False
    total = 0
    has_e2e = False
    for item in plan_providers:
        manifest_path = _find_manifest_path(repo_root, item)
        if manifest_path is None:
            total += 1
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            total += 1
            continue
        caps = _effective_profile_capabilities(
            manifest,
            profile,
            include_fast_epic_static=include_fast_epic_static,
        )
        if caps:
            total += len(caps)
            if any(
                "e2e" in str(c).lower() or "playwright" in str(c).lower() for c in caps
            ):
                has_e2e = True
        else:
            total += 1
    return max(1, total), has_e2e


def fanout_and_aggregate(
    registry_data: dict[str, Any],
    requested_profile: str,
    repository_sha: str,
    base_ref: str = "main",
    provider_results: list[dict[str, Any]] | None = None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Validate polyglot registry, select profile providers, and aggregate provider results."""
    val_fn = _get_validator()
    val = val_fn(registry_data, requested_profile)
    if val["status"] == "BLOCKED":
        return {
            "status": "BLOCKED",
            "findings": val["findings"],
            "aggregated": None,
        }

    plan = val["providers"]
    results = provider_results or []
    findings: list[dict[str, Any]] = []

    if repo_root is not None:
        actual_head = _get_git_head(repo_root)
        if actual_head and repository_sha and repository_sha != actual_head:
            findings.append(
                {
                    "code": "repository_sha_mismatch",
                    "message": f"Requested repository SHA '{repository_sha}' does not match actual Git HEAD '{actual_head}'",
                }
            )

    for p in results:
        p_sha = p.get("repository_sha", "")
        p_started = p.get("started_head", "")
        p_finished = p.get("finished_head", "")
        if p_started and p_finished and p_started != p_finished:
            findings.append(
                {
                    "code": "git_head_drift",
                    "message": f"[{p.get('provider_id')}] Git HEAD drifted during execution from '{p_started}' to '{p_finished}'",
                }
            )
        if repository_sha and p_sha and p_sha != repository_sha:
            findings.append(
                {
                    "code": "repository_sha_mismatch",
                    "message": f"[{p.get('provider_id')}] Provider SHA '{p_sha}' does not match requested repository SHA '{repository_sha}'",
                }
            )

    invocation = {
        "contract_version": 1,
        "profile": requested_profile,
        "repository_sha": repository_sha,
        "base_ref": base_ref,
    }

    agg_fn = _get_aggregator()
    aggregated = agg_fn(plan, results, invocation=invocation)

    overall_status = aggregated.get("status", "PASS")
    if findings:
        overall_status = "FAIL"
        for f in findings:
            aggregated["status"] = "FAIL"
            aggregated.setdefault("blockers", []).append(f["message"])

    return {
        "status": overall_status,
        "findings": findings,
        "plan": plan,
        "base_ref": base_ref,
        "aggregated": aggregated,
    }


def _pop_host_gate_env(env: dict[str, str]) -> dict[str, str]:
    """Scrub outer host-gate environment overrides so they never leak to child capabilities."""
    for key in _HOST_GATE_ENV_KEYS:
        env.pop(key, None)
    return env


def _resolve_outer_host_load_gate(
    host_memory_gate: int | None = None,
    host_load_max: float | None = None,
) -> HostLoadGate | None:
    if host_memory_gate is None and host_load_max is None:
        return resolve_host_load_gate()
    gate_env = dict(os.environ)
    if host_memory_gate is not None:
        gate_env["D3NEXUS_HOST_MEMORY_GATE"] = str(host_memory_gate)
    if host_load_max is not None:
        gate_env["D3NEXUS_HOST_LOAD_MAX"] = str(host_load_max)
    return resolve_host_load_gate(gate_env)


def _format_host_busy_summary(cap_name: str, busy: HostBusyError) -> str:
    waited = round(busy.waited_seconds)
    if getattr(busy, "kind", "load_ratio") == "memory_pressure":
        return (
            f"host_busy: {cap_name} not evaluated; {busy.reason} after waiting "
            f"{waited}s; macOS memory pressure does not decay by waiting — "
            "stop after 1 blocked run and ask Role 1.0 to free memory or approve "
            "--host-memory-gate 4"
        )
    return (
        f"host_busy: {cap_name} not evaluated; {busy.reason} after waiting "
        f"{waited}s; retry when the host is idle"
    )


def _blocker_code(meta: Mapping[str, Any], summary: str) -> str:
    return str(meta.get("blocker_code") or "") or (
        "host_busy" if summary.startswith("host_busy: ") else "capability_blocked"
    )


def _parse_not_applicable_output(raw_output: str) -> tuple[bool, str, str]:
    """Detect NOT_APPLICABLE stdout prefix or JSON status on zero-exit capability runs."""
    body = raw_output
    marker = "--- OUTPUT ---\n"
    if marker in body:
        body = body.split(marker, 1)[1]
    stripped = body.strip()
    if not stripped:
        return False, "", ""
    if stripped.startswith("{"):
        try:
            parsed = json.loads(stripped)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict) and parsed.get("status") == "NOT_APPLICABLE":
            na_obj = parsed.get("not_applicable_reason")
            code = "scope_unmodified"
            detail = ""
            if isinstance(na_obj, dict):
                raw_code = str(na_obj.get("code") or "").strip()
                if raw_code in VALID_NOT_APPLICABLE_CODES:
                    code = raw_code
                detail = str(na_obj.get("detail") or "").strip()
            if not detail:
                detail = "0 measurable lines in scope"
            return True, code, detail
    first_line = stripped.splitlines()[0].strip()
    if first_line.startswith("NOT_APPLICABLE:"):
        detail = first_line[len("NOT_APPLICABLE:") :].strip() or first_line
        return True, "scope_unmodified", detail
    return False, "", ""


def _is_uv_run(cmd: list[str]) -> bool:
    if not cmd:
        return False
    ws = _load_worktree_storage()
    if ws is not None:
        return bool(ws.parse_uv_command(cmd).subcommand == "run")
    return len(cmd) >= 2 and Path(cmd[0]).name == "uv" and cmd[1] == "run"


def _build_capability_env(
    substituted_cmd: list[str],
    base_env: Mapping[str, str] | None = None,
    *,
    root: Path | None = None,
    python_provider: bool = False,
    rust_provider: bool = False,
    flutter_provider: bool = False,
) -> dict[str, str] | None:
    """Inject Python isolation, shared Python cache homes and quality thread/offline
    limits for Python-provider capabilities, the shared toolchain env (homes, sccache,
    job limits) for Rust- and Flutter-provider capabilities, or UV_NO_SYNC=1 for
    `uv run`, while scrubbing outer D3NEXUS_HOST_* gate overrides from child envs."""
    if root is not None and python_provider:
        env = dict(os.environ if base_env is None else base_env)
        ws = _load_worktree_storage()
        if ws is not None:
            projects: tuple[str, ...] | None
            if substituted_cmd and Path(substituted_cmd[0]).name == "uv":
                uv_proj = ws.resolve_uv_command_project(substituted_cmd, root)
                projects = (uv_proj,) if uv_proj is not None else None
            else:
                projects = ()
            env, _ = ws.build_command_python_env(root, env, command_projects=projects)
            env = ws.apply_python_quality_limits(ws.build_python_cache_env(env))
        env.setdefault("UV_NO_SYNC", "1")
        return _pop_host_gate_env(env)
    if rust_provider or flutter_provider:
        env = dict(os.environ if base_env is None else base_env)
        if _is_uv_run(substituted_cmd):
            env.setdefault("UV_NO_SYNC", "1")
        ws = _load_worktree_storage()
        limited: dict[str, str] = env if ws is None else ws.build_toolchain_env(env)
        return _pop_host_gate_env(limited)
    if _is_uv_run(substituted_cmd):
        env = dict(os.environ if base_env is None else base_env)
        env.setdefault("UV_NO_SYNC", "1")
        return _pop_host_gate_env(env)
    source_env = os.environ if base_env is None else base_env
    if any(key in source_env for key in _HOST_GATE_ENV_KEYS):
        return _pop_host_gate_env(dict(source_env))
    return None


def _run_capability_subprocess(
    *,
    substituted_cmd: list[str],
    root: Path,
    run_log_file: Path,
    compat_log_file: Path,
    coordinator: _QualityRunCoordinator,
    provider_id: str,
    cap_name: str,
    step_idx: int,
    manifest_data: Mapping[str, Any] | None = None,
    host_slot_count: int | None = None,
    python_provider: bool = False,
    rust_provider: bool = False,
    flutter_provider: bool = False,
    wait_stats: MutableMapping[str, float] | None = None,
    host_memory_gate: int | None = None,
    host_load_max: float | None = None,
    out_meta: MutableMapping[str, Any] | None = None,
) -> tuple[str, str, float]:
    """Execute one capability via Popen(start_new_session=True) with host heavy-slot and heartbeat polling.

    `wait_stats` receives the heavy-slot and host-load waits (see `acquire_heavy_capability_slot`)."""
    cap_start = time.time()
    poll_interval = coordinator.heartbeat_interval
    poll_slice = min(poll_interval, 0.25)

    run_log_file.parent.mkdir(parents=True, exist_ok=True)
    resolved_lock_dir = resolve_lock_dir()
    heavy = is_heavy_capability(cap_name, manifest_data)
    if heavy:
        if host_slot_count is not None:
            effective_slots = (
                0
                if is_lock_dir_already_held(resolved_lock_dir)
                else max(0, int(host_slot_count))
            )
        else:
            effective_slots = resolve_heavy_slot_count(lock_dir=resolved_lock_dir)
    else:
        effective_slots = 0

    waited_for_slot = False

    def _on_wait_tick() -> None:
        nonlocal waited_for_slot
        waited_for_slot = True
        coordinator.emit_heartbeat(
            provider=provider_id,
            capability=cap_name,
            step_index=step_idx,
            waiting_for_host_slot=True,
        )

    def _on_load_wait_tick() -> None:
        nonlocal waited_for_slot
        waited_for_slot = True
        coordinator.emit_heartbeat(
            provider=provider_id,
            capability=cap_name,
            step_index=step_idx,
            waiting_for_host_load=True,
        )

    slot_cm: contextlib.AbstractContextManager[int | None] = (
        acquire_heavy_capability_slot(
            slot_count=effective_slots,
            lock_dir=resolved_lock_dir,
            provider_id=provider_id,
            capability=cap_name,
            repo_root=root,
            poll_interval=min(0.25, poll_interval),
            heartbeat_interval=poll_interval,
            is_aborted=lambda: coordinator.aborted,
            on_wait_tick=_on_wait_tick,
            load_gate=_resolve_outer_host_load_gate(host_memory_gate, host_load_max),
            on_load_wait_tick=_on_load_wait_tick,
            wait_stats=wait_stats,
        )
        if effective_slots > 0
        else contextlib.nullcontext(None)
    )

    proc: subprocess.Popen[Any] | None = None
    child_pid: int | None = None
    child_pgid: int | None = None
    unwound = False
    try:
        with slot_cm as slot_idx:
            if waited_for_slot:
                coordinator.mark_running(provider_id, cap_name)
            child_env = _build_capability_env(
                substituted_cmd,
                root=root,
                python_provider=python_provider,
                rust_provider=rust_provider,
                flutter_provider=flutter_provider,
            )
            if slot_idx is not None:
                child_env = _pop_host_gate_env(
                    dict(child_env) if child_env is not None else dict(os.environ)
                )
                child_env["D3NEXUS_HEAVY_SLOT_HELD_DIR"] = str(
                    resolved_lock_dir.resolve()
                )
            max_cores = math.inf
            if (
                rust_provider
                and slot_idx is not None
                and not (os.environ.get("CARGO_BUILD_JOBS") or "").strip()
                and child_env is not None
                and "CARGO_BUILD_JOBS" in child_env
            ):
                child_env["CARGO_BUILD_JOBS"] = str(
                    cargo_jobs(resolved_lock_dir, slot_idx)
                )
                # Extra jobs of a lone step are a gift, not its need.
                max_cores = DEFAULT_STEP_CORES
            with run_log_file.open("w", encoding="utf-8") as log_fh:
                log_fh.write(f"$ {' '.join(substituted_cmd)}\n\n--- OUTPUT ---\n")
                log_fh.flush()
                proc = subprocess.Popen(
                    substituted_cmd,
                    cwd=str(root),
                    stdout=log_fh,
                    stderr=subprocess.STDOUT,
                    env=child_env,
                    start_new_session=True,
                )
                child_pid = proc.pid
                child_pgid = proc.pid
                if not coordinator.register_proc(
                    proc, provider_id, cap_name, max_cores=max_cores
                ):
                    _terminate_process_group(proc)
                    c_status = "FAIL"
                    summary = f"{cap_name}: aborted by signal"
                    cap_duration = round(time.time() - cap_start, 3)
                    return c_status, summary, cap_duration

                last_tick = time.monotonic()
                while True:
                    if coordinator.aborted:
                        _terminate_process_group(proc)
                        returncode = (
                            proc.returncode if proc.returncode is not None else -15
                        )
                        break
                    try:
                        returncode = proc.wait(timeout=poll_slice)
                        break
                    except subprocess.TimeoutExpired:
                        now_mono = time.monotonic()
                        if now_mono - last_tick >= poll_interval:
                            last_tick = now_mono
                            coordinator.emit_heartbeat(
                                provider=provider_id,
                                capability=cap_name,
                                step_index=step_idx,
                            )
    except HeavySlotAbortedError:
        cap_duration = round(time.time() - cap_start, 3)
        run_log_file.write_text(
            f"$ {' '.join(substituted_cmd)}\n\n--- ABORTED ---\n{cap_name}: aborted by signal\n",
            encoding="utf-8",
        )
        _copy_file_atomic(run_log_file, compat_log_file)
        return "FAIL", f"{cap_name}: aborted by signal", cap_duration
    except HostBusyError as busy:
        cap_duration = round(time.time() - cap_start, 3)
        summary = _format_host_busy_summary(cap_name, busy)
        if out_meta is not None:
            out_meta["blocker_code"] = "host_busy"
        run_log_file.write_text(
            f"$ {' '.join(substituted_cmd)}\n\n--- HOST BUSY ---\n{summary}\n",
            encoding="utf-8",
        )
        _copy_file_atomic(run_log_file, compat_log_file)
        return "BLOCKED", summary, cap_duration
    except OSError as exc:
        cap_duration = round(time.time() - cap_start, 3)
        run_log_file.write_text(
            f"$ {' '.join(substituted_cmd)}\n\n--- ERROR ---\n{exc}\n",
            encoding="utf-8",
        )
        _copy_file_atomic(run_log_file, compat_log_file)
        return "BLOCKED", f"{cap_name}: failed to execute: {exc}", cap_duration
    except BaseException:
        unwound = True
        raise
    finally:
        if proc is not None and not unwound and not coordinator.aborted:
            coordinator.unregister_proc(proc, provider_id, cap_name)

    cap_end = time.time()
    cap_duration = round(cap_end - cap_start, 3)
    _copy_file_atomic(run_log_file, compat_log_file)
    if coordinator.aborted:
        return "FAIL", f"{cap_name}: aborted by signal", cap_duration
    try:
        log_text = run_log_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        log_text = ""
    if returncode == 0:
        is_na, na_code, na_detail = _parse_not_applicable_output(log_text)
        if is_na:
            if out_meta is not None:
                out_meta["not_applicable_reason"] = {
                    "code": na_code,
                    "detail": na_detail,
                }
            return "NOT_APPLICABLE", f"NOT_APPLICABLE: {na_detail}", cap_duration
        return "PASS", f"{cap_name}: passed", cap_duration
    if returncode == 75:
        if out_meta is not None:
            out_meta["blocker_code"] = "host_busy"
        summary = (
            f"host_busy: {cap_name} exited 75 (EX_TEMPFAIL); "
            "host busy or deferred — retry when the host is idle"
        )
        return "BLOCKED", summary, cap_duration
    sigkill_match = classify_host_pressure_sigkill(
        returncode=returncode,
        log_text=log_text,
        repo_root=root,
        started_epoch=cap_start,
        finished_epoch=cap_end,
        child_pid=child_pid,
        child_pgid=child_pgid,
        command=substituted_cmd,
    )
    if sigkill_match is not None:
        match_code = str(sigkill_match.get("code") or "host_low_swap_disk")
        match_msg = str(
            sigkill_match.get("message")
            or f"{match_code}: {cap_name} terminated by SIGKILL"
        )
        if out_meta is not None:
            out_meta["blocker_code"] = match_code
        return "BLOCKED", match_msg, cap_duration
    return "FAIL", f"{cap_name}: failed with return code {returncode}", cap_duration


def _execute_web_provider(
    *,
    provider_item: dict[str, Any],
    manifest_data: dict[str, Any],
    profile: str,
    sha: str,
    base_ref: str,
    root: Path,
    skills_dir: Path,
    coordinator: _QualityRunCoordinator,
    registry_data: Mapping[str, Any] | None = None,
    fail_fast: bool = True,
    use_cache: bool = True,
    host_memory_gate: int | None = None,
    host_load_max: float | None = None,
    include_fast_epic_static: bool = True,
) -> dict[str, Any]:
    """Run web-quality provider with one step per capability, a heartbeat thread and run-isolated log copies."""
    p_id = provider_item.get("id", "")
    stop_event = threading.Event()
    waiting_slot_event = threading.Event()
    running: tuple[str, int] | None = None

    def _on_capability_start(name: str) -> None:
        nonlocal running
        running = (name, coordinator.start_step(p_id, name))

    def _on_capability_result(
        name: str, status: str, elapsed_sec: float, reason: str
    ) -> None:
        coordinator.report_step(
            p_id, name, status, elapsed_sec=elapsed_sec, reason=reason
        )

    def _register_proc(proc: subprocess.Popen[Any]) -> bool:
        step = running
        return coordinator.register_proc(proc, p_id, step[0] if step else "")

    def _unregister_proc(proc: subprocess.Popen[Any]) -> None:
        step = running
        coordinator.unregister_proc(proc, p_id, step[0] if step else "")

    def _on_capability_complete(
        name: str,
        status: str,
        elapsed_sec: float,
        wait_stats: Mapping[str, float] | None = None,
    ) -> None:
        nonlocal running
        coordinator.complete_step(
            p_id,
            name,
            status=status,
            elapsed_sec=elapsed_sec,
            wait_stats=wait_stats,
        )
        running = None

    def _ticker() -> None:
        while not stop_event.wait(timeout=coordinator.heartbeat_interval):
            if coordinator.aborted:
                return
            step = running
            if step is not None:
                coordinator.emit_heartbeat(
                    provider=p_id,
                    capability=step[0],
                    step_index=step[1],
                    waiting_for_host_slot=waiting_slot_event.is_set(),
                )

    def _on_web_wait_tick() -> None:
        waiting_slot_event.set()
        step = running
        if step is not None:
            coordinator.emit_heartbeat(
                provider=p_id,
                capability=step[0],
                step_index=step[1],
                waiting_for_host_slot=True,
            )

    def _on_web_slot_acquired() -> None:
        if waiting_slot_event.is_set():
            waiting_slot_event.clear()
            step = running
            if step is not None:
                coordinator.mark_running(p_id, step[0])

    def _on_web_load_wait_tick() -> None:
        step = running
        if step is not None:
            coordinator.emit_heartbeat(
                provider=p_id,
                capability=step[0],
                step_index=step[1],
                waiting_for_host_load=True,
            )

    ticker_thread = threading.Thread(target=_ticker, daemon=True)
    ticker_thread.start()
    try:
        web_scripts = skills_dir / "web-quality-check" / "resources" / "scripts"
        if str(web_scripts) not in sys.path:
            sys.path.insert(0, str(web_scripts))
        web_mod = importlib.import_module("validate_web_quality")
        run_log_dir = root / "build" / "quality" / p_id / "runs" / coordinator.run_id
        run_log_dir.mkdir(parents=True, exist_ok=True)
        p_log_dir = root / "build" / "quality" / p_id
        p_log_dir.mkdir(parents=True, exist_ok=True)
        slot_count = resolve_heavy_slot_count(registry_data)
        effective_manifest: dict[str, Any] = dict(manifest_data)
        raw_profiles = manifest_data.get("profiles")
        raw_capabilities = manifest_data.get("capabilities")
        if isinstance(raw_profiles, Mapping) and isinstance(raw_capabilities, Mapping):
            effective_caps = [
                cap
                for cap in _effective_profile_capabilities(
                    manifest_data,
                    profile,
                    include_fast_epic_static=include_fast_epic_static,
                )
                if cap in raw_capabilities
            ]
            if effective_caps:
                copied_profiles = dict(raw_profiles)
                copied_profiles[profile] = effective_caps
                effective_manifest["profiles"] = copied_profiles
        run_caps_kwargs: dict[str, Any] = {
            "config": effective_manifest,
            "profile": profile,
            "repository_sha": sha,
            "repo_root": root,
            "provider_id": p_id,
            "base_ref": base_ref,
            "skills_dir": skills_dir,
            "check_watchdog_evidence": True,
        }
        try:
            sig_params: Any = inspect.signature(web_mod.run_capabilities).parameters
        except (ValueError, TypeError):
            sig_params = {}
        if "log_dir" in sig_params:
            run_caps_kwargs["log_dir"] = run_log_dir
        if "host_slot_count" in sig_params:
            run_caps_kwargs["host_slot_count"] = slot_count
        if "fail_fast" in sig_params:
            run_caps_kwargs["fail_fast"] = fail_fast
        if "use_cache" in sig_params:
            run_caps_kwargs["use_cache"] = use_cache
        if "host_memory_gate" in sig_params:
            run_caps_kwargs["host_memory_gate"] = host_memory_gate
        if "host_load_max" in sig_params:
            run_caps_kwargs["host_load_max"] = host_load_max
        if "proc_hooks" in sig_params:
            run_caps_kwargs["proc_hooks"] = {
                "register_proc": _register_proc,
                "unregister_proc": _unregister_proc,
                "is_aborted": lambda: coordinator.aborted,
                "terminate_group": _terminate_process_group,
                "on_wait_tick": _on_web_wait_tick,
                "on_slot_acquired": _on_web_slot_acquired,
                "on_load_wait_tick": _on_web_load_wait_tick,
                "on_capability_start": _on_capability_start,
                "on_capability_result": _on_capability_result,
                "on_capability_complete": _on_capability_complete,
                "heartbeat_interval": coordinator.heartbeat_interval,
            }
        web_res: dict[str, Any] = web_mod.run_capabilities(**run_caps_kwargs)
        check_ev_map: dict[str, str] = {}
        for ev in web_res.get("evidence", []):
            if not isinstance(ev, dict):
                continue
            loc = ev.get("location", "")
            src_log = (
                (root / loc).resolve()
                if loc and not Path(loc).is_absolute()
                else (Path(loc).resolve() if loc else None)
            )
            if src_log is not None and src_log.is_file():
                scoped_dest = run_log_dir / src_log.name
                if src_log != scoped_dest.resolve():
                    _copy_file_atomic(src_log, scoped_dest)
                if p_id and p_id != "web":
                    _copy_file_atomic(scoped_dest, p_log_dir / src_log.name)
                try:
                    scoped_rel = str(scoped_dest.relative_to(root.resolve()))
                except ValueError:
                    scoped_rel = str(scoped_dest)
                ev["location"] = scoped_rel
                if isinstance(ev.get("id"), str):
                    check_ev_map[ev["id"]] = scoped_rel
        for check in web_res.get("checks", []):
            if isinstance(check, dict) and check_ev_map:
                check["evidence_refs"] = [ref for ref in check.get("evidence_refs", [])]
        return web_res
    except Exception as exc:  # noqa: BLE001
        if running is not None:
            coordinator.report_step(
                p_id, running[0], "FAIL", elapsed_sec=0.0, reason="provider_error"
            )
            coordinator.complete_step(
                p_id, running[0], status="failed", elapsed_sec=0.0
            )
        return {
            "provider_id": p_id,
            "contract_version": 1,
            "profile": profile,
            "repository_sha": sha,
            "status": "FAIL",
            "required": provider_item.get("required", True),
            "checks": [],
            "coverage": {},
            "evidence": [],
            "started_head": sha,
            "finished_head": sha,
            "duration": 0.0,
            "blockers": [f"Error executing provider '{p_id}': {exc}"],
            "warnings": [],
        }
    finally:
        stop_event.set()
        ticker_thread.join(timeout=1.0)


def _execute_with_coordinator(
    *,
    repo_root: Path | None,
    profile: str,
    epic_slug: str | None,
    heartbeat_interval: float,
    step_total: int,
    has_e2e: bool,
    run_id: str | None,
    planned_steps: list[tuple[str, str]] | None = None,
    stall_after: float = DEFAULT_STALL_SECONDS,
    fn: Callable[[_QualityRunCoordinator], dict[str, Any]],
) -> dict[str, Any]:
    """Run fn under signal handlers, child reaping, and finally-safe quality_active cleanup."""
    resolved_epic = (
        epic_slug if epic_slug is not None else _auto_resolve_epic_slug(repo_root)
    )
    coordinator = _QualityRunCoordinator(
        run_id=run_id or _generate_run_id(),
        repo_root=repo_root,
        profile=profile,
        epic_slug=resolved_epic,
        heartbeat_interval=heartbeat_interval,
        step_total=step_total,
        ttl_sec=_estimate_ttl_sec(profile, has_e2e=has_e2e),
        planned_steps=planned_steps,
        stall_after=stall_after,
    )

    is_main = threading.current_thread() is threading.main_thread()
    prev_sigint: Any = None
    prev_sigterm: Any = None

    def _on_signal(signum: int, _frame: Any) -> None:
        coordinator.aborted = True
        coordinator.abort_signal = signum
        raise _SignalAbort(signum)

    if is_main:
        prev_sigint = signal.getsignal(signal.SIGINT)
        prev_sigterm = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGINT, _on_signal)
        signal.signal(signal.SIGTERM, _on_signal)

    coordinator.mark_running()
    final_status = "failed"
    verdict = "ERROR"
    try:
        coordinator.events.run_started(
            profile=profile, sha=coordinator.head_sha, steps=coordinator.step_total
        )
        coordinator.warn_if_host_is_short()
        coordinator.stall_monitor.start()
        res = fn(coordinator)
        verdict = str(res.get("status") or "ERROR")
        final_status = "passed" if verdict == "PASS" else "failed"
        return res
    except _SignalAbort:
        final_status = "aborted"
        coordinator.abort_and_reap_children()
        raise
    except BaseException:
        coordinator.abort_and_reap_children()
        raise
    finally:
        if is_main:
            signal.signal(signal.SIGINT, prev_sigint)
            signal.signal(signal.SIGTERM, prev_sigterm)
        coordinator.stall_monitor.stop()
        if coordinator.abort_signal is not None:
            verdict = "ABORTED"
        if coordinator.aborted:
            final_status = "aborted"
        coordinator.finalize(final_status)
        coordinator.events.run_ended(verdict)


def execute_provider(
    provider_item: dict[str, Any],
    profile: str,
    sha: str,
    base_ref: str = "main",
    repo_root: Path | None = None,
    heartbeat_interval: float = 15.0,
    epic_slug: str | None = None,
    run_id: str | None = None,
    _coordinator: _QualityRunCoordinator | None = None,
    registry_data: Mapping[str, Any] | None = None,
    fail_fast: bool = True,
    use_cache: bool = True,
    host_memory_gate: int | None = None,
    host_load_max: float | None = None,
    include_fast_epic_static: bool = True,
) -> dict[str, Any]:
    """Execute one provider's profile capabilities with isolated logs and live heartbeats."""
    root = repo_root or Path.cwd()
    p_id = provider_item.get("id", "")
    skill = provider_item.get("skill", "")

    actual_started_head = _get_git_head(root)
    head_recorded = actual_started_head or sha

    manifest_path = _find_manifest_path(root, provider_item)
    if not manifest_path:
        return {
            "provider_id": p_id,
            "contract_version": 1,
            "profile": profile,
            "repository_sha": sha,
            "status": "BLOCKED",
            "required": provider_item.get("required", True),
            "checks": [],
            "coverage": {},
            "evidence": [],
            "started_head": head_recorded,
            "finished_head": head_recorded,
            "duration": 0.0,
            "blockers": [f"Manifest file for provider '{p_id}' not found"],
            "warnings": [],
        }

    try:
        manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        return {
            "provider_id": p_id,
            "contract_version": 1,
            "profile": profile,
            "repository_sha": sha,
            "status": "BLOCKED",
            "required": provider_item.get("required", True),
            "checks": [],
            "coverage": {},
            "evidence": [],
            "started_head": head_recorded,
            "finished_head": head_recorded,
            "duration": 0.0,
            "blockers": [f"Failed to parse manifest '{manifest_path}': {e}"],
            "warnings": [],
        }

    skills_dir = Path(__file__).resolve().parents[3]

    def _run_with_coord(coordinator: _QualityRunCoordinator) -> dict[str, Any]:
        if "web" in p_id or "web" in skill:
            return _execute_web_provider(
                provider_item=provider_item,
                manifest_data=manifest_data,
                profile=profile,
                sha=sha,
                base_ref=base_ref,
                root=root,
                skills_dir=skills_dir,
                coordinator=coordinator,
                registry_data=registry_data,
                fail_fast=fail_fast,
                use_cache=use_cache,
                host_memory_gate=host_memory_gate,
                host_load_max=host_load_max,
                include_fast_epic_static=include_fast_epic_static,
            )

        validator_warnings: list[str] = []
        platform_name = None
        for p in ("python", "android", "flutter", "ios", "rust"):
            if p in p_id or p in skill:
                platform_name = p
                break

        if platform_name:
            p_scripts = (
                skills_dir / f"{platform_name}-quality-check" / "resources" / "scripts"
            )
            if p_scripts.is_dir() and str(p_scripts) not in sys.path:
                sys.path.insert(0, str(p_scripts))
            try:
                mod = importlib.import_module(f"validate_{platform_name}_quality")
                val_fn = getattr(mod, f"validate_{platform_name}_config", None)
                if val_fn:
                    v_res = val_fn(manifest_data, profile)
                    if v_res.get("status") == "BLOCKED":
                        return {
                            "provider_id": p_id,
                            "contract_version": 1,
                            "profile": profile,
                            "repository_sha": sha,
                            "status": "BLOCKED",
                            "required": provider_item.get("required", True),
                            "checks": [],
                            "coverage": {},
                            "evidence": [],
                            "started_head": sha,
                            "finished_head": sha,
                            "duration": 0.0,
                            "blockers": v_res.get("findings", []),
                            "warnings": validator_warnings,
                        }
            except Exception as exc:  # noqa: BLE001
                validator_warnings.append(
                    f"Platform validator check skipped for '{p_id}': {exc}"
                )

        start_time = time.time()
        profiles = manifest_data.get("profiles", {})
        raw_profile_caps = (
            profiles.get(profile) if isinstance(profiles, Mapping) else None
        )
        if raw_profile_caps is None:
            return {
                "provider_id": p_id,
                "contract_version": 1,
                "profile": profile,
                "repository_sha": sha,
                "status": "BLOCKED",
                "required": provider_item.get("required", True),
                "checks": [],
                "coverage": {},
                "evidence": [],
                "started_head": head_recorded,
                "finished_head": head_recorded,
                "duration": 0.0,
                "blockers": [
                    f"Requested profile '{profile}' is not configured in profiles"
                ],
                "warnings": validator_warnings,
            }
        caps_to_run = _effective_profile_capabilities(
            manifest_data,
            profile,
            include_fast_epic_static=include_fast_epic_static,
        )

        capabilities = manifest_data.get("capabilities", {})
        cache_entries = manifest_data.get("capability_cache")
        if not isinstance(cache_entries, dict):
            cache_entries = {}
        cache_mod: Any = _load_capability_cache() if cache_entries else None
        checks: list[dict[str, Any]] = []
        evidence: list[dict[str, Any]] = []
        blockers: list[dict[str, Any]] = []
        overall_status = "PASS"
        prior_statuses: list[str] = []
        first_failed = ""
        skipping = False
        compat_log_dir = root / "build" / "quality" / p_id
        compat_log_dir.mkdir(parents=True, exist_ok=True)
        run_log_dir = compat_log_dir / "runs" / coordinator.run_id
        run_log_dir.mkdir(parents=True, exist_ok=True)

        if actual_started_head and sha and sha != actual_started_head:
            overall_status = "FAIL"
            blockers.append(
                {
                    "code": "repository_sha_mismatch",
                    "message": f"Requested repository SHA '{sha}' does not match actual Git HEAD '{actual_started_head}'",
                }
            )

        for cap_name in caps_to_run:
            if coordinator.aborted:
                overall_status = "FAIL"
                blockers.append(
                    {
                        "code": "aborted_by_signal",
                        "capability": cap_name,
                        "message": f"{cap_name}: aborted by signal",
                    }
                )
                break

            cap_val = capabilities.get(cap_name)
            if isinstance(cap_val, dict):
                cmd = cap_val.get("command", [])
            elif isinstance(cap_val, list):
                cmd = cap_val
            else:
                cmd = []

            if not cmd:
                continue

            substituted_cmd = [
                arg.replace("{base_ref}", base_ref).replace(
                    "{skills_dir}", str(skills_dir)
                )
                for arg in cmd
            ]
            skipping = should_skip_after_failure(
                cap_is_heavy=is_heavy_capability(cap_name, manifest_data),
                prior_statuses=prior_statuses,
                profile=profile,
                fail_fast=fail_fast,
                already_skipping=skipping,
            )
            if skipping:
                coordinator.start_step(p_id, cap_name)
                coordinator.report_step(
                    p_id, cap_name, "BLOCKED", elapsed_sec=0.0, reason=SKIPPED_REASON
                )
                coordinator.complete_step(
                    p_id, cap_name, status="failed", elapsed_sec=0.0
                )
                checks.append(
                    {
                        "id": cap_name,
                        "category": "quality-check",
                        "status": "BLOCKED",
                        "source": " ".join(substituted_cmd),
                        "duration": 0.0,
                        "summary": f"skipped_after_failure: {first_failed}",
                        "evidence_refs": [],
                    }
                )
                blockers.append(
                    {
                        "code": "skipped_after_failure",
                        "capability": cap_name,
                        "message": f"{cap_name}: skipped after {first_failed} failed",
                    }
                )
                continue
            step_idx = coordinator.start_step(p_id, cap_name)
            run_log_file = run_log_dir / f"{cap_name}.log"
            compat_log_file = compat_log_dir / f"{cap_name}.log"
            slot_count = resolve_heavy_slot_count(registry_data)
            cap_wait_stats: dict[str, float] = {}
            cache_entry = cache_entries.get(cap_name)
            cache_outcome: dict[str, Any] | None = None
            uses_base_ref = any("{base_ref}" in arg for arg in cmd)
            head_before_run = ""
            closure_clean_before_run = False
            if cache_mod is not None and isinstance(cache_entry, dict):
                head_before_run = _get_git_head(root)
                closure_clean_before_run = cache_mod.closure_is_clean(root, cache_entry)
                if use_cache:
                    cache_outcome = cache_mod.lookup(
                        root,
                        p_id,
                        cap_name,
                        cache_entry,
                        substituted_cmd,
                        base_ref,
                        profile,
                        uses_base_ref=uses_base_ref,
                    )
                else:
                    cache_outcome = {
                        "hit": False,
                        "reason": "cache_disabled",
                        "head_sha": "",
                        "duration": 0.0,
                    }
            cap_meta: dict[str, Any] = {}
            if cache_outcome is not None and cache_outcome["hit"]:
                c_status = "PASS"
                summary = f"cache_hit: reused PASS from {cache_outcome['head_sha']}"
                cap_duration = cache_outcome["duration"]
            else:
                key_before_run = (
                    cache_mod.compute_key(
                        root,
                        cache_entry,
                        substituted_cmd,
                        base_ref,
                        uses_base_ref=uses_base_ref,
                    )
                    if cache_outcome is not None and closure_clean_before_run
                    else None
                )
                c_status, summary, cap_duration = _run_capability_subprocess(
                    substituted_cmd=substituted_cmd,
                    root=root,
                    run_log_file=run_log_file,
                    compat_log_file=compat_log_file,
                    coordinator=coordinator,
                    provider_id=p_id,
                    cap_name=cap_name,
                    step_idx=step_idx,
                    manifest_data=manifest_data,
                    host_slot_count=slot_count,
                    python_provider=(skill == "d3nexus:python-quality-check"),
                    rust_provider=(skill == "d3nexus:rust-quality-check"),
                    flutter_provider=(skill == "d3nexus:flutter-quality-check"),
                    wait_stats=cap_wait_stats,
                    host_memory_gate=host_memory_gate,
                    host_load_max=host_load_max,
                    out_meta=cap_meta,
                )
                if cache_outcome is not None:
                    if (
                        c_status == "PASS"
                        and key_before_run is not None
                        and _get_git_head(root) == head_before_run
                    ):
                        cache_mod.store(
                            root,
                            p_id,
                            cap_name,
                            cache_entry,
                            substituted_cmd,
                            base_ref,
                            cap_duration,
                            uses_base_ref=uses_base_ref,
                            expected_key=key_before_run,
                        )
                    if cache_outcome["reason"] == "dirty_closure":
                        summary += " cache_skipped: dirty_closure"
            cache_hit = bool(cache_outcome and cache_outcome.get("hit"))
            step_reason = "cache_hit" if cache_hit else ""
            if c_status == "BLOCKED":
                step_reason = _blocker_code(cap_meta, summary)
            coordinator.report_step(
                p_id,
                cap_name,
                c_status,
                elapsed_sec=0.0 if cache_hit else cap_duration,
                reason=step_reason,
            )
            coordinator.complete_step(
                p_id,
                cap_name,
                status="passed" if c_status in ("PASS", "NOT_APPLICABLE") else "failed",
                elapsed_sec=cap_duration,
                wait_stats=cap_wait_stats,
                cached=cache_hit,
            )
            prior_statuses.append(c_status)
            if not first_failed and c_status in ("FAIL", "BLOCKED"):
                first_failed = cap_name

            evidence_id = f"{cap_name}-evidence"
            rel_log_path = (
                str(run_log_file.relative_to(root)) if run_log_file.is_file() else ""
            )
            check_item: dict[str, Any] = {
                "id": cap_name,
                "category": "quality-check",
                "status": c_status,
                "source": " ".join(substituted_cmd),
                "duration": cap_duration,
                "summary": summary,
                "evidence_refs": [evidence_id] if rel_log_path else [],
                **cap_wait_stats,
            }
            if c_status == "NOT_APPLICABLE":
                na_reason = cap_meta.get("not_applicable_reason")
                if isinstance(na_reason, dict):
                    check_item["not_applicable_reason"] = dict(na_reason)
                else:
                    check_item["not_applicable_reason"] = {
                        "code": "scope_unmodified",
                        "detail": summary,
                    }
            checks.append(check_item)
            if rel_log_path:
                evidence.append(
                    {
                        "id": evidence_id,
                        "type": "command",
                        "source": " ".join(substituted_cmd),
                        "location": rel_log_path,
                    }
                )
            if c_status == "FAIL":
                overall_status = "FAIL"
                blockers.append(
                    {
                        "code": "capability_failed",
                        "capability": cap_name,
                        "message": summary,
                    }
                )
            elif c_status == "BLOCKED":
                if overall_status != "FAIL":
                    overall_status = "BLOCKED"
                blockers.append(
                    {
                        "code": _blocker_code(cap_meta, summary),
                        "capability": cap_name,
                        "message": summary,
                    }
                )

        is_python_provider = (
            platform_name == "python"
            or skill == "d3nexus:python-quality-check"
            or "python" in p_id
        )
        if profile == "pr" and is_python_provider and not coordinator.aborted:
            changed_files = _collect_changed_files_for_downstream_tests(root, base_ref)
            discovered_targets = discover_downstream_test_targets(root, changed_files)
            uncovered_targets = _pytest_command_uncovered_targets(
                caps_to_run,
                capabilities if isinstance(capabilities, Mapping) else {},
                discovered_targets,
                _manifest_suite_capabilities(manifest_data),
            )
            if uncovered_targets:
                ds_cap = "downstream_tests"
                ds_cmd = _build_downstream_pytest_command(
                    capabilities if isinstance(capabilities, Mapping) else {},
                    uncovered_targets,
                )
                ds_skipping = should_skip_after_failure(
                    cap_is_heavy=True,
                    prior_statuses=prior_statuses,
                    profile=profile,
                    fail_fast=fail_fast,
                    already_skipping=skipping,
                )
                if ds_skipping:
                    coordinator.start_step(p_id, ds_cap)
                    coordinator.report_step(
                        p_id, ds_cap, "BLOCKED", elapsed_sec=0.0, reason=SKIPPED_REASON
                    )
                    coordinator.complete_step(
                        p_id, ds_cap, status="failed", elapsed_sec=0.0
                    )
                    checks.append(
                        {
                            "id": ds_cap,
                            "category": "quality-check",
                            "status": "BLOCKED",
                            "source": " ".join(ds_cmd),
                            "duration": 0.0,
                            "summary": f"skipped_after_failure: {first_failed}",
                            "evidence_refs": [],
                        }
                    )
                    blockers.append(
                        {
                            "code": "skipped_after_failure",
                            "capability": ds_cap,
                            "message": f"{ds_cap}: skipped after {first_failed} failed",
                        }
                    )
                else:
                    ds_step_idx = coordinator.start_step(p_id, ds_cap)
                    ds_run_log = run_log_dir / f"{ds_cap}.log"
                    ds_compat_log = compat_log_dir / f"{ds_cap}.log"
                    ds_wait_stats: dict[str, float] = {}
                    ds_meta: dict[str, Any] = {}
                    ds_status, ds_summary, ds_duration = _run_capability_subprocess(
                        substituted_cmd=ds_cmd,
                        root=root,
                        run_log_file=ds_run_log,
                        compat_log_file=ds_compat_log,
                        coordinator=coordinator,
                        provider_id=p_id,
                        cap_name=ds_cap,
                        step_idx=ds_step_idx,
                        manifest_data=manifest_data,
                        host_slot_count=resolve_heavy_slot_count(registry_data),
                        python_provider=True,
                        rust_provider=False,
                        flutter_provider=False,
                        wait_stats=ds_wait_stats,
                        host_memory_gate=host_memory_gate,
                        host_load_max=host_load_max,
                        out_meta=ds_meta,
                    )
                    if ds_status == "FAIL":
                        failed_nodes: list[str] = []
                        try:
                            ds_log_text = ds_run_log.read_text(
                                encoding="utf-8", errors="replace"
                            )
                            for log_line in ds_log_text.splitlines():
                                stripped_line = log_line.strip()
                                if stripped_line.startswith("FAILED "):
                                    node = (
                                        stripped_line[len("FAILED ") :]
                                        .split(" - ", 1)[0]
                                        .strip()
                                    )
                                    if node and node not in failed_nodes:
                                        failed_nodes.append(node)
                        except OSError:
                            pass
                        targets_label = ", ".join(failed_nodes or uncovered_targets)
                        ds_summary = f"downstream_tests: failed ({targets_label})"
                    coordinator.report_step(
                        p_id,
                        ds_cap,
                        ds_status,
                        elapsed_sec=ds_duration,
                        reason=_blocker_code(ds_meta, ds_summary)
                        if ds_status == "BLOCKED"
                        else "",
                    )
                    coordinator.complete_step(
                        p_id,
                        ds_cap,
                        status="passed"
                        if ds_status in ("PASS", "NOT_APPLICABLE")
                        else "failed",
                        elapsed_sec=ds_duration,
                        wait_stats=ds_wait_stats,
                    )
                    ds_ev_id = f"{ds_cap}-evidence"
                    ds_rel_log = (
                        str(ds_run_log.relative_to(root))
                        if ds_run_log.is_file()
                        else ""
                    )
                    checks.append(
                        {
                            "id": ds_cap,
                            "category": "quality-check",
                            "status": ds_status,
                            "source": " ".join(ds_cmd),
                            "duration": ds_duration,
                            "summary": ds_summary,
                            "evidence_refs": [ds_ev_id] if ds_rel_log else [],
                            **ds_wait_stats,
                        }
                    )
                    if ds_rel_log:
                        evidence.append(
                            {
                                "id": ds_ev_id,
                                "type": "command",
                                "source": " ".join(ds_cmd),
                                "location": ds_rel_log,
                            }
                        )
                    if ds_status == "FAIL":
                        overall_status = "FAIL"
                        blockers.append(
                            {
                                "code": "capability_failed",
                                "capability": ds_cap,
                                "message": ds_summary,
                            }
                        )
                    elif ds_status == "BLOCKED":
                        if overall_status != "FAIL":
                            overall_status = "BLOCKED"
                        blockers.append(
                            {
                                "code": _blocker_code(ds_meta, ds_summary),
                                "capability": ds_cap,
                                "message": ds_summary,
                            }
                        )
        elif is_python_provider and not coordinator.aborted:
            # A note is no verdict: a search that fails leaves the gate as it was.
            try:
                downstream_note = _downstream_note(
                    root, base_ref, profile, caps_to_run, manifest_data
                )
            except Exception:  # noqa: BLE001
                downstream_note = None
            if downstream_note:
                validator_warnings.append(downstream_note)

        actual_finished_head = _get_git_head(root)
        if (
            actual_started_head
            and actual_finished_head
            and actual_finished_head != actual_started_head
        ):
            overall_status = "FAIL"
            blockers.append(
                {
                    "code": "git_head_drift",
                    "message": f"Git HEAD changed during execution from '{actual_started_head}' to '{actual_finished_head}'",
                }
            )

        if (
            overall_status == "PASS"
            and checks
            and all(c.get("status") == "NOT_APPLICABLE" for c in checks)
        ):
            overall_status = "NOT_APPLICABLE"
            first_rel_log = next(
                (
                    str(ev.get("location"))
                    for ev in evidence
                    if isinstance(ev, dict) and ev.get("location")
                ),
                f"build/quality/{p_id}/applicability.log",
            )
            evidence.append(
                {
                    "id": f"{p_id}-applicability",
                    "type": "applicability",
                    "source": "scope_unmodified",
                    "location": first_rel_log,
                }
            )

        started_head = actual_started_head or head_recorded
        finished_head = actual_finished_head or head_recorded
        total_duration = round(time.time() - start_time, 3)
        return {
            "provider_id": p_id,
            "contract_version": 1,
            "profile": profile,
            "repository_sha": sha,
            "status": overall_status,
            "required": provider_item.get("required", True),
            "checks": checks,
            "coverage": {},
            "evidence": evidence,
            "started_head": started_head,
            "finished_head": finished_head,
            "duration": total_duration,
            "blockers": blockers,
            "warnings": validator_warnings,
        }

    if _coordinator is not None:
        return _run_with_coord(_coordinator)

    step_total, has_e2e = _plan_step_stats(
        [provider_item],
        profile,
        root,
        include_fast_epic_static=include_fast_epic_static,
    )
    planned_steps = _collect_planned_steps(
        [provider_item],
        profile,
        root,
        include_fast_epic_static=include_fast_epic_static,
    )
    return _execute_with_coordinator(
        repo_root=repo_root,
        profile=profile,
        epic_slug=epic_slug,
        heartbeat_interval=heartbeat_interval,
        step_total=step_total,
        has_e2e=has_e2e,
        run_id=run_id,
        planned_steps=planned_steps,
        fn=_run_with_coord,
    )


def _read_receipt(receipt_file: Path) -> dict[str, Any]:
    """The parsed receipt, or an empty dict when it is missing or unreadable."""
    try:
        data = json.loads(receipt_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _unlink_receipt(
    repo_root: Path,
    requested_profile: str,
    *,
    pre_provider_blocked: bool = False,
) -> None:
    """Drop the receipt a non-passing run invalidates; preserve pr receipts on pr or pre-provider BLOCKED."""
    receipt_file = repo_root / "build" / "quality" / "gate4_receipt.json"
    existing_profile = _read_receipt(receipt_file).get("profile")
    if requested_profile == "pr" and existing_profile != "pr":
        return
    if pre_provider_blocked and existing_profile == "pr":
        return
    with contextlib.suppress(OSError):
        receipt_file.unlink(missing_ok=True)


def _pr_run_keeps_receipt(receipt_file: Path, repository_sha: str) -> bool:
    """True when a passing pr run must leave a PASS epic or release receipt of the same SHA untouched."""
    kept = _read_receipt(receipt_file)
    return (
        kept.get("status") == "PASS"
        and kept.get("profile") in ("epic", "release")
        and kept.get("repository_sha") == repository_sha
    )


def plan_polyglot_execution(
    registry_data: dict[str, Any],
    requested_profile: str,
    repo_root: Path,
    base_ref: str | None = None,
    use_cache: bool = True,
    include_fast_epic_static: bool = True,
) -> dict[str, Any]:
    """Preview ordered capabilities and read-only cache peek status with zero side effects."""
    val_fn = _get_validator()
    val = val_fn(registry_data, requested_profile)
    if val["status"] == "BLOCKED":
        return {
            "status": "BLOCKED",
            "mode": "plan",
            "profile": requested_profile,
            "findings": val["findings"],
            "kit_provenance": read_kit_provenance(),
            "steps": [],
            "aggregated": None,
        }

    if _is_git_repo(repo_root):
        effective_base_ref, base_err = _resolve_and_verify_base_ref(
            repo_root, registry_data, base_ref
        )
        if effective_base_ref is None:
            return _blocked_unresolved_base_ref(
                base_err or "Unable to resolve base_ref",
                mode="plan",
                profile=requested_profile,
            )
    else:
        resolved_base, _ = resolve_default_base_ref(repo_root, registry_data, base_ref)
        effective_base_ref = resolved_base or "main"

    skills_dir = Path(__file__).resolve().parents[3]
    cache_mod = _load_capability_cache()
    steps: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    warnings: list[str] = []

    for provider_item in val.get("providers", []):
        p_id = str(provider_item.get("id", ""))
        skill = str(provider_item.get("skill", ""))
        manifest_path = _find_manifest_path(repo_root, provider_item)
        if manifest_path is None:
            findings.append(
                {
                    "code": "manifest_not_found",
                    "provider_id": p_id,
                    "message": f"Manifest file for provider '{p_id}' not found",
                }
            )
            continue
        try:
            manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            findings.append(
                {
                    "code": "invalid_manifest",
                    "provider_id": p_id,
                    "message": f"Failed to parse manifest '{manifest_path}': {exc}",
                }
            )
            continue

        if "web" in p_id or "web" in skill:
            web_scripts = skills_dir / "web-quality-check" / "resources" / "scripts"
            if web_scripts.is_dir() and str(web_scripts) not in sys.path:
                sys.path.insert(0, str(web_scripts))
            try:
                web_mod = importlib.import_module("validate_web_quality")
                v_res = web_mod.validate_manifest(
                    manifest_data,
                    requested_profile=requested_profile,
                    repo_root=repo_root,
                    require_watchdog_evidence=False,
                )
                if v_res.get("status") == "BLOCKED":
                    findings.extend(v_res.get("findings", []))
                    continue
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Web validator check skipped for '{p_id}': {exc}")
        else:
            platform_name = next(
                (
                    p
                    for p in ("python", "android", "flutter", "ios", "rust")
                    if p in p_id or p in skill
                ),
                None,
            )
            if platform_name:
                p_scripts = (
                    skills_dir
                    / f"{platform_name}-quality-check"
                    / "resources"
                    / "scripts"
                )
                if p_scripts.is_dir() and str(p_scripts) not in sys.path:
                    sys.path.insert(0, str(p_scripts))
                try:
                    mod = importlib.import_module(f"validate_{platform_name}_quality")
                    p_val_fn = getattr(mod, f"validate_{platform_name}_config", None)
                    if p_val_fn:
                        v_res = p_val_fn(manifest_data, requested_profile)
                        if v_res.get("status") == "BLOCKED":
                            findings.extend(v_res.get("findings", []))
                            continue
                except Exception as exc:  # noqa: BLE001
                    warnings.append(
                        f"Platform validator check skipped for '{p_id}': {exc}"
                    )

        profiles = manifest_data.get("profiles", {})
        raw_profile_caps = (
            profiles.get(requested_profile) if isinstance(profiles, dict) else None
        )
        if not isinstance(raw_profile_caps, list):
            findings.append(
                {
                    "code": "profile_not_configured",
                    "provider_id": p_id,
                    "message": f"Requested profile '{requested_profile}' is not configured in profiles",
                }
            )
            continue
        caps_to_run = _effective_profile_capabilities(
            manifest_data,
            requested_profile,
            include_fast_epic_static=include_fast_epic_static,
        )

        capabilities = manifest_data.get("capabilities", {})
        cache_entries = manifest_data.get("capability_cache")
        if not isinstance(cache_entries, dict):
            cache_entries = {}

        for cap_name in caps_to_run:
            cap_val = (
                capabilities.get(cap_name) if isinstance(capabilities, dict) else None
            )
            if isinstance(cap_val, dict):
                cmd = cap_val.get("command", [])
            elif isinstance(cap_val, list):
                cmd = cap_val
            else:
                cmd = []
            if not cmd:
                continue
            substituted_cmd = [
                arg.replace("{base_ref}", effective_base_ref).replace(
                    "{skills_dir}", str(skills_dir)
                )
                for arg in cmd
            ]
            heavy = is_heavy_capability(cap_name, manifest_data)
            uses_base_ref = any("{base_ref}" in arg for arg in cmd)
            if heavy and uses_base_ref:
                warnings.append(
                    f"Heavy capability '{p_id}:{cap_name}' embeds {{base_ref}} in its command; "
                    "base branch advances invalidate its cache — consider splitting "
                    "'coverage' (no {base_ref}) from 'diff_coverage' ({base_ref})."
                )
            cache_entry = cache_entries.get(cap_name)
            cache_peek: dict[str, Any] | None = None
            if not isinstance(cache_entry, dict):
                cache_status = "uncached"
            elif not use_cache:
                cache_status = "miss:cache_disabled"
                cache_peek = {
                    "would_hit": False,
                    "reason": "cache_disabled",
                    "head_sha": "",
                    "duration": 0.0,
                }
            elif cache_mod is None:
                cache_status = "uncached"
            else:
                cache_peek = cache_mod.peek(
                    repo_root,
                    p_id,
                    cap_name,
                    cache_entry,
                    substituted_cmd,
                    effective_base_ref,
                    requested_profile,
                    uses_base_ref=uses_base_ref,
                )
                would_hit = cache_peek.get("would_hit")
                if would_hit is True:
                    cache_status = "would_hit"
                elif would_hit is None:
                    cache_status = str(
                        cache_peek.get("reason") or "key_commands_unprobed"
                    )
                else:
                    cache_status = f"miss:{cache_peek.get('reason', 'unknown')}"
            steps.append(
                {
                    "provider_id": p_id,
                    "capability": cap_name,
                    "required": bool(provider_item.get("required", True)),
                    "heavy": heavy,
                    "cache_status": cache_status,
                    "cache_peek": cache_peek,
                    "command": substituted_cmd,
                }
            )

    if findings:
        return {
            "status": "BLOCKED",
            "mode": "plan",
            "profile": requested_profile,
            "base_ref": effective_base_ref,
            "findings": findings,
            "warnings": warnings,
            "kit_provenance": read_kit_provenance(),
            "steps": steps,
            "aggregated": None,
        }
    return {
        "status": "PASS",
        "mode": "plan",
        "profile": requested_profile,
        "base_ref": effective_base_ref,
        "findings": [],
        "warnings": warnings,
        "steps": steps,
        "aggregated": None,
    }


def verify_polyglot_execution(
    registry_data: dict[str, Any],
    requested_profile: str,
    repository_sha: str,
    provider_results: list[dict[str, Any]] | None = None,
    repo_root: Path | None = None,
    base_ref: str | None = None,
    execute: bool = False,
    heartbeat_interval: float = 15.0,
    epic_slug: str | None = None,
    _fanout_repo_root: Path | None = None,
    fail_fast: bool = True,
    use_cache: bool = True,
    host_memory_gate: int | None = None,
    host_load_max: float | None = None,
    include_fast_epic_static: bool = True,
    stall_after: float = DEFAULT_STALL_SECONDS,
    base_mode: str = "auto",
) -> dict[str, Any]:
    """Verify multiple providers concurrently with live heartbeats and signal-safe cleanup."""
    results = list(provider_results) if provider_results is not None else []
    fanout_root = _fanout_repo_root if _fanout_repo_root is not None else repo_root
    effective_base_ref = (
        base_ref.strip() if isinstance(base_ref, str) and base_ref.strip() else "main"
    )
    resolved_base_mode = "branch"
    resolved_base_branch = effective_base_ref
    start_base_sha = ""
    start_merge_base_sha = ""
    base_moved_during_run = False
    base_moved_overlap: list[str] = []
    base_moved_line = ""

    if execute or (provider_results is None):
        if repo_root is not None:
            _maybe_restore_ide_title_noise(repo_root)
        val_fn = _get_validator()
        val = val_fn(registry_data, requested_profile)
        if val["status"] == "BLOCKED":
            if repo_root is not None and requested_profile in (
                "epic",
                "release",
                "pr",
            ):
                _unlink_receipt(repo_root, requested_profile, pre_provider_blocked=True)
            return {
                "status": "BLOCKED",
                "findings": val["findings"],
                "kit_provenance": read_kit_provenance(),
                "aggregated": None,
            }
        is_git = repo_root is not None and _is_git_repo(repo_root)
        if repo_root is not None and is_git:
            resolved_base, base_err = _resolve_and_verify_base_ref(
                repo_root, registry_data, base_ref
            )
            if resolved_base is None:
                if requested_profile in ("epic", "release", "pr"):
                    _unlink_receipt(
                        repo_root, requested_profile, pre_provider_blocked=True
                    )
                return _blocked_unresolved_base_ref(
                    base_err or "Unable to resolve base_ref"
                )
            effective_base_ref = resolved_base
            resolved_base_mode = _classify_base_mode(
                repo_root, effective_base_ref, base_mode
            )
            resolved_base_branch = _resolve_receipt_base_branch(
                repo_root, registry_data, effective_base_ref, resolved_base_mode
            )
        elif repo_root is not None:
            resolved_base, _ = resolve_default_base_ref(
                repo_root, registry_data, base_ref
            )
            effective_base_ref = resolved_base or effective_base_ref
            resolved_base_branch = effective_base_ref

        plan_providers = val.get("providers", [])
        workers = max(1, len(plan_providers))
        step_total, has_e2e = _plan_step_stats(
            plan_providers,
            requested_profile,
            repo_root,
            include_fast_epic_static=include_fast_epic_static,
        )

        def _execute_all(coordinator: _QualityRunCoordinator) -> dict[str, Any]:
            lease_file = (
                (repo_root / "build" / "quality" / ".gate4_active.lease")
                if repo_root is not None
                else None
            )
            if lease_file is not None:
                try:
                    lease_file.parent.mkdir(parents=True, exist_ok=True)
                    lease_file.write_text(
                        json.dumps(
                            {
                                "pid": os.getpid(),
                                "run_id": coordinator.run_id,
                                "profile": requested_profile,
                                "repository_sha": repository_sha,
                                "started_at": time.time(),
                            }
                        ),
                        encoding="utf-8",
                    )
                except OSError:
                    pass
            nonlocal results
            executor = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
            try:
                futures = [
                    executor.submit(
                        execute_provider,
                        provider_item=plan_item,
                        profile=requested_profile,
                        sha=repository_sha,
                        base_ref=effective_base_ref,
                        repo_root=repo_root,
                        heartbeat_interval=heartbeat_interval,
                        epic_slug=coordinator.epic_slug,
                        run_id=coordinator.run_id,
                        _coordinator=coordinator,
                        registry_data=registry_data,
                        fail_fast=fail_fast,
                        use_cache=use_cache,
                        host_memory_gate=host_memory_gate,
                        host_load_max=host_load_max,
                        include_fast_epic_static=include_fast_epic_static,
                    )
                    for plan_item in plan_providers
                ]
                results = [f.result() for f in futures]
            except BaseException:
                coordinator.abort_and_reap_children()
                raise
            finally:
                executor.shutdown(wait=True)
                if lease_file is not None and lease_file.exists():
                    try:
                        lease_file.unlink()
                    except OSError:
                        pass

            return fanout_and_aggregate(
                registry_data=registry_data,
                requested_profile=requested_profile,
                repository_sha=repository_sha,
                base_ref=effective_base_ref,
                provider_results=results,
                repo_root=fanout_root,
            )

        is_heavy_gate_run = (
            execute
            and repo_root is not None
            and requested_profile in ("epic", "release")
        )
        queue_link = (
            _LandingQueueGateLink(
                repo_root,
                base_branch=resolved_base_branch or effective_base_ref,
                epic_slug=epic_slug,
            )
            if is_heavy_gate_run
            else None
        )
        if queue_link is not None:
            queue_link.enter_verifying()
        lock_dir = resolve_lock_dir()
        take_gate_turn = is_heavy_gate_run and _should_acquire_heavy_gate_turn(
            requested_profile,
            execute=execute,
            repo_root=repo_root,
            lock_dir=lock_dir,
        )
        eff_epic = (
            epic_slug if epic_slug is not None else _auto_resolve_epic_slug(repo_root)
        )
        gate_turn_cm: contextlib.AbstractContextManager[dict[str, Any]] = (
            acquire_heavy_gate_turn(
                lock_dir=lock_dir,
                repo_name=repo_root.name if repo_root is not None else "",
                repo_common_dir=str(queue_link.common_dir)
                if queue_link is not None and queue_link.common_dir is not None
                else "",
                epic_slug=eff_epic or "",
                profile=requested_profile,
                phase="VERIFYING",
                heartbeat_interval=heartbeat_interval,
                on_wait_tick=queue_link.heartbeat if queue_link is not None else None,
            )
            if take_gate_turn
            else contextlib.nullcontext({})
        )
        try:
            try:
                with gate_turn_cm:
                    if queue_link is not None:
                        queue_link.heartbeat(lock_held=True)
                    if is_heavy_gate_run and repo_root is not None:
                        preflight_block = preflight_low_swap_disk(
                            repo_root,
                            gate_profile=requested_profile,
                            registry_data=registry_data,
                        )
                        if preflight_block is not None:
                            _unlink_receipt(
                                repo_root, requested_profile, pre_provider_blocked=True
                            )
                            return {
                                "status": "BLOCKED",
                                "findings": [preflight_block],
                                "kit_provenance": read_kit_provenance(),
                                "aggregated": None,
                            }
                    if repo_root is not None and is_git:
                        start_base_sha, start_merge_base_sha = (
                            _resolve_base_and_merge_base(
                                repo_root, effective_base_ref, repository_sha or "HEAD"
                            )
                        )
                    hb_cm: contextlib.AbstractContextManager[Any] = (
                        _queue_heartbeat_loop(queue_link, heartbeat_interval)
                        if queue_link is not None
                        else contextlib.nullcontext()
                    )
                    with hb_cm:
                        out_res = _execute_with_coordinator(
                            repo_root=repo_root,
                            profile=requested_profile,
                            epic_slug=epic_slug,
                            heartbeat_interval=heartbeat_interval,
                            step_total=step_total,
                            has_e2e=has_e2e,
                            run_id=None,
                            planned_steps=_collect_planned_steps(
                                plan_providers,
                                requested_profile,
                                repo_root,
                                include_fast_epic_static=include_fast_epic_static,
                            ),
                            stall_after=stall_after,
                            fn=_execute_all,
                        )
            except HostBusyError as exc:
                if repo_root is not None and requested_profile in (
                    "epic",
                    "release",
                    "pr",
                ):
                    _unlink_receipt(
                        repo_root, requested_profile, pre_provider_blocked=True
                    )
                return {
                    "status": "BLOCKED",
                    "findings": [
                        {
                            "code": "host_busy",
                            "kind": exc.kind,
                            "message": str(exc),
                        }
                    ],
                    "kit_provenance": read_kit_provenance(),
                    "aggregated": None,
                }
            except HeavySlotAbortedError as exc:
                if repo_root is not None and requested_profile in (
                    "epic",
                    "release",
                    "pr",
                ):
                    _unlink_receipt(
                        repo_root, requested_profile, pre_provider_blocked=True
                    )
                return {
                    "status": "BLOCKED",
                    "findings": [
                        {
                            "code": "aborted_by_signal",
                            "message": str(exc),
                        }
                    ],
                    "kit_provenance": read_kit_provenance(),
                    "aggregated": None,
                }
        finally:
            if queue_link is not None:
                queue_link.exit_verifying()

        if (
            repo_root is not None
            and is_git
            and resolved_base_mode == "branch"
            and start_base_sha
        ):
            end_base_sha, _ = _resolve_base_and_merge_base(
                repo_root, effective_base_ref, repository_sha or "HEAD"
            )
            if end_base_sha and end_base_sha != start_base_sha:
                base_moved_during_run = True
                base_moved_overlap = _compute_base_moved_overlap(
                    repo_root, start_base_sha, end_base_sha
                )
                base_moved_line = (
                    f"BASE_MOVED_DURING_RUN: {', '.join(base_moved_overlap)}"
                    if base_moved_overlap
                    else "BASE_MOVED_DURING_RUN: no overlap"
                )
                sys.stderr.write(f"{base_moved_line}\n")
                sys.stderr.flush()
                out_res["base_moved_during_run"] = True
                out_res["base_moved_overlap"] = base_moved_overlap
                out_res["base_moved_line"] = base_moved_line
    else:
        if repo_root is not None and _is_git_repo(repo_root):
            resolved_base_mode = _classify_base_mode(
                repo_root, effective_base_ref, base_mode
            )
            resolved_base_branch = _resolve_receipt_base_branch(
                repo_root, registry_data, effective_base_ref, resolved_base_mode
            )
        out_res = fanout_and_aggregate(
            registry_data=registry_data,
            requested_profile=requested_profile,
            repository_sha=repository_sha,
            base_ref=effective_base_ref,
            provider_results=results,
            repo_root=fanout_root,
        )

    if repo_root is not None and requested_profile in ("epic", "release", "pr"):
        receipt_file = repo_root / "build" / "quality" / "gate4_receipt.json"
        if out_res.get("status") == "PASS":
            if requested_profile == "pr" and _pr_run_keeps_receipt(
                receipt_file, repository_sha
            ):
                return out_res
            code_tree_sha = ""
            if repository_sha and repository_sha != "0" * 40:
                with contextlib.suppress(RuntimeError, OSError):
                    code_tree_sha = compute_code_tree_fingerprint(
                        repo_root, repository_sha
                    )
            if base_moved_during_run and start_base_sha:
                base_sha, merge_base_sha = start_base_sha, start_merge_base_sha
            else:
                base_sha, merge_base_sha = _resolve_base_and_merge_base(
                    repo_root, effective_base_ref, repository_sha or "HEAD"
                )
            landing_certified = bool(
                requested_profile in ("epic", "release")
                and resolved_base_mode == "branch"
                and not base_moved_during_run
            )
            receipt_payload: dict[str, Any] = {
                "status": "PASS",
                "profile": requested_profile,
                "repository_sha": repository_sha,
                "verified_code_sha": repository_sha,
                "code_tree_sha": code_tree_sha,
                "base_ref": effective_base_ref,
                "base_sha": base_sha,
                "merge_base_sha": merge_base_sha,
                "base_mode": resolved_base_mode,
                "base_branch": resolved_base_branch,
                "base_moved_during_run": base_moved_during_run,
                "landing_certified": landing_certified,
                "gate4_complete": False,
                "timestamp": time.time(),
            }
            if base_moved_during_run:
                receipt_payload["base_moved_overlap"] = base_moved_overlap
            with contextlib.suppress(OSError):
                _atomic_write_json(receipt_file, receipt_payload)
        else:
            _unlink_receipt(repo_root, requested_profile)
    return out_res


def _compact_log_tail(log_path: Path, limit: int = 25) -> list[str]:
    try:
        raw_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    non_empty = [ln for ln in raw_lines if ln.strip()]
    return non_empty[-limit:]


def _format_branch_history_hint(
    repo_root: Path, base_ref: str, tail_lines: Sequence[str]
) -> str:
    """Emit BRANCH_HISTORY_HINT when branch diffs intersect failing paths, else FAILURE_ATTRIBUTION_RULE."""
    ref_label = base_ref or "<base_ref>"
    if base_ref:
        _, merge_base = _resolve_base_and_merge_base(repo_root, base_ref, "HEAD")
    else:
        merge_base = ""
    if merge_base:
        diff_out = _git_stdout(repo_root, "diff", "--name-only", f"{merge_base}..HEAD")
        branch_files = [
            _normalize_repo_rel_path(ln.strip())
            for ln in (diff_out or "").splitlines()
            if ln.strip()
        ]
        if branch_files:
            tail_text = "\n".join(tail_lines)
            tail_tokens = [
                _normalize_repo_rel_path(tok)
                for tok in _PATH_TOKEN_RE.findall(tail_text)
            ]
            direct_matches: list[str] = []
            dir_matches: list[str] = []
            for bf in branch_files:
                if bf in tail_text or any(
                    tok == bf or tok.endswith(f"/{bf}") for tok in tail_tokens
                ):
                    if bf not in direct_matches:
                        direct_matches.append(bf)
                    continue
                bf_parent = PurePosixPath(bf).parent.as_posix()
                if bf_parent and bf_parent != ".":
                    if any(
                        PurePosixPath(tok).parent.as_posix() == bf_parent
                        or tok.startswith(f"{bf_parent}/")
                        or f"/{bf_parent}/" in tok
                        for tok in tail_tokens
                    ):
                        if bf not in dir_matches:
                            dir_matches.append(bf)
            matched = [*direct_matches, *dir_matches]
            if matched:
                shown = matched[:5]
                commits_out = _git_stdout(
                    repo_root,
                    "log",
                    "--format=%h",
                    "-n",
                    "3",
                    f"{merge_base}..HEAD",
                    "--",
                    *shown,
                )
                commits = [
                    c.strip() for c in (commits_out or "").splitlines() if c.strip()
                ]
                commit_part = f" (commits: {', '.join(commits)})" if commits else ""
                return (
                    f"BRANCH_HISTORY_HINT: branch changes since {ref_label} touch failing "
                    f"paths [{', '.join(shown)}]{commit_part} — verify with "
                    f"`git diff {ref_label}...HEAD` before attributing this failure as unrelated"
                )
    return (
        "FAILURE_ATTRIBUTION_RULE: before calling this failure unrelated or pre-existing, "
        f"check `git log` / `git diff {ref_label}...HEAD` and reproduce on the base commit"
    )


def _format_kit_provenance_hint(tail_lines: Sequence[str]) -> str | None:
    """Emit KIT_PROVENANCE_HINT when failing tail references installed-kit binding markers."""
    text = "\n".join(tail_lines)
    matched = [marker for marker in _KIT_BINDING_MARKERS if marker in text]
    if not matched:
        return None
    prov = read_kit_provenance()
    kit_name = prov.get("name", "d3nexus")
    kit_version = prov.get("version", "unknown")
    kit_root = prov.get("kit_root", str(KIT_ROOT))
    return (
        f"KIT_PROVENANCE_HINT: installed kit {kit_name}@{kit_version} ({kit_root}) "
        f"[markers: {', '.join(matched)}]"
    )


def format_plan_compact_output(res: dict[str, Any]) -> str:
    """Format compact single-line PLAN: dry-run preview lines."""
    lines: list[str] = []
    status = str(res.get("status", "BLOCKED"))
    if status != "PASS":
        lines.append(f"PLAN_{status}: registry")
        for f in res.get("findings", [])[:25]:
            msg = f.get("message", str(f)) if isinstance(f, dict) else str(f)
            lines.append(f"  {msg}")
        for warn in res.get("warnings", []):
            lines.append(f"PLAN_WARN: {warn}")
        prov = res.get("kit_provenance")
        if isinstance(prov, dict):
            lines.append(
                f"KIT_PROVENANCE_HINT: installed kit {prov.get('name', 'd3nexus')}@{prov.get('version', 'unknown')} ({prov.get('kit_root', '')})"
            )
        lines.append(f"PLAN_VERDICT: {status}")
        return "\n".join(lines)

    profile = str(res.get("profile") or "")
    base_ref = str(res.get("base_ref") or "")
    lines.append(f"PLAN_HEADER: profile={profile} base_ref={base_ref}")
    for step in res.get("steps", []):
        p_id = str(step.get("provider_id", ""))
        cap = str(step.get("capability", ""))
        heavy_label = "heavy" if step.get("heavy") else "light"
        cache_st = str(step.get("cache_status", "uncached"))
        lines.append(f"PLAN: {p_id}:{cap} [{heavy_label}] cache={cache_st}")
    for warn in res.get("warnings", []):
        lines.append(f"PLAN_WARN: {warn}")
    lines.append(f"PLAN_VERDICT: {status}")
    return "\n".join(lines)


def format_compact_output(
    res: dict[str, Any], repo_root: Path, base_ref: str | None = None
) -> str:
    """Format compact single-line GATE_PASS summaries and 25-line failure tails."""
    if res.get("mode") == "plan":
        return format_plan_compact_output(res)

    lines: list[str] = []
    overall = str(res.get("status", "FAIL"))
    aggregated = res.get("aggregated")
    if aggregated is None:
        lines.append(f"GATE_{overall}: registry")
        for f in res.get("findings", [])[:25]:
            msg = f.get("message", str(f)) if isinstance(f, dict) else str(f)
            lines.append(f"  {msg}")
        prov = res.get("kit_provenance")
        if isinstance(prov, dict):
            lines.append(
                f"KIT_PROVENANCE_HINT: installed kit {prov.get('name', 'd3nexus')}@{prov.get('version', 'unknown')} ({prov.get('kit_root', '')})"
            )
        lines.append(f"GATE_VERDICT: {overall}")
        return "\n".join(lines)

    effective_base = (base_ref or str(res.get("base_ref") or "")).strip()
    if not effective_base and _is_git_repo(repo_root):
        resolved_b, _ = resolve_default_base_ref(repo_root, None, None)
        effective_base = resolved_b or ""

    for p in aggregated.get("providers", []):
        p_id = str(p.get("provider_id", "provider"))
        p_status = str(p.get("status", "BLOCKED"))
        ev_map = {
            str(ev.get("id")): str(ev.get("location"))
            for ev in p.get("evidence", [])
            if isinstance(ev, dict) and ev.get("id") and ev.get("location")
        }
        checks = p.get("checks", [])
        shown_failure = False
        if checks:
            for c in checks:
                cid = str(c.get("id", "check"))
                cst = str(c.get("status", p_status))
                if cst == "NOT_APPLICABLE":
                    na_reason = c.get("not_applicable_reason")
                    detail = ""
                    if isinstance(na_reason, dict):
                        detail = str(na_reason.get("detail") or "").strip()
                    if not detail:
                        detail = str(c.get("summary") or "").strip()
                    suffix = f" ({detail})" if detail else ""
                    lines.append(f"GATE_NOT_APPLICABLE: {p_id}:{cid}{suffix}")
                elif cst == "PASS":
                    summary_str = str(c.get("summary") or "")
                    if summary_str.startswith("cache_hit:"):
                        sha_match = _CACHE_HIT_SHA_RE.search(summary_str)
                        short_sha = sha_match.group(1)[:7] if sha_match else "cached"
                        lines.append(
                            f"GATE_PASS: {p_id}:{cid} (cache_hit: {short_sha})"
                        )
                    else:
                        lines.append(f"GATE_PASS: {p_id}:{cid}")
                else:
                    shown_failure = True
                    lines.append(f"GATE_{cst}: {p_id}:{cid}")
                    log_path: Path | None = None
                    for ref in c.get("evidence_refs", []):
                        loc = ev_map.get(str(ref))
                        if loc:
                            cand = repo_root / loc
                            if cand.is_file():
                                log_path = cand
                                break
                    tail_lines: list[str] = []
                    if log_path is not None:
                        tail_lines = _compact_log_tail(log_path, 25)
                        lines.extend(tail_lines)
                    elif c.get("summary"):
                        summary_line = f"  {c['summary']}"
                        tail_lines = [summary_line]
                        lines.append(summary_line)
                    if cst == "FAIL":
                        lines.append(
                            _format_branch_history_hint(
                                repo_root, effective_base, tail_lines
                            )
                        )
                        kit_hint = _format_kit_provenance_hint(tail_lines)
                        if kit_hint:
                            lines.append(kit_hint)
        else:
            if p_status == "PASS":
                lines.append(f"GATE_PASS: {p_id}")
            elif p_status == "NOT_APPLICABLE":
                lines.append(f"GATE_NOT_APPLICABLE: {p_id}")
            else:
                shown_failure = True
                lines.append(f"GATE_{p_status}: {p_id}")
        if p_status not in ("PASS", "NOT_APPLICABLE") and not shown_failure:
            for b in p.get("blockers", [])[:25]:
                msg = b.get("message", str(b)) if isinstance(b, dict) else str(b)
                lines.append(f"  {msg}")
        lines.extend(
            f"GATE_NOTE: {p_id}:{warning}"
            for warning in p.get("warnings", [])
            if isinstance(warning, str) and warning.startswith(_DOWNSTREAM_NOTE_PREFIX)
        )

    for b in aggregated.get("blockers", []):
        msg = b.get("message", str(b)) if isinstance(b, dict) else str(b)
        if not any(msg in existing for existing in lines):
            lines.append(f"GATE_BLOCKER: {msg}")
    base_moved_line = res.get("base_moved_line")
    if isinstance(base_moved_line, str) and base_moved_line:
        lines.append(base_moved_line)
    lines.append(f"GATE_VERDICT: {overall}")
    return "\n".join(lines)


def _time_with_offset(text: str) -> datetime:
    """An ISO 8601 time with an offset; a final `Z` counts as `+00:00`, which Python 3.9 does not read."""
    raw = text.strip()
    if raw[-1:] in ("Z", "z"):
        raw = f"{raw[:-1]}+00:00"
    try:
        stamp = datetime.fromisoformat(raw)
    except ValueError:
        stamp = None
    if stamp is None or stamp.utcoffset() is None:
        raise argparse.ArgumentTypeError("expects an ISO 8601 time with an offset")
    return stamp


def _resolve_cli_repo_root(registry_file: str) -> Path:
    default_rel = ".agents/quality/check_quality.json"
    candidate = Path(registry_file)
    if registry_file == default_rel and not candidate.is_file():
        try:
            top = subprocess.run(
                ["git", "rev-parse", "--show-toplevel"],
                cwd=str(Path.cwd()),
                capture_output=True,
                text=True,
                check=False,
            )
            if top.returncode == 0 and top.stdout.strip():
                return Path(top.stdout.strip()).resolve()
        except (subprocess.SubprocessError, OSError):
            pass
        return Path.cwd().resolve()
    return _resolve_repo_root(candidate.resolve())


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for polyglot quality verification and live fanout."""
    parser = argparse.ArgumentParser(
        description="Verify polyglot quality registry and multi-provider results."
    )
    parser.add_argument(
        "registry_file",
        nargs="?",
        default=".agents/quality/check_quality.json",
        help="Path to check_quality.json (optional for --mark-gate4-complete / --mark-pre-review-complete / --rebind-if-code-unchanged / --finalize-pre-review)",
    )
    parser.add_argument(
        "--profile",
        default="epic",
        help="Quality profile (pr, epic, scheduled, release)",
    )
    parser.add_argument(
        "--sha", default="", help="Commit SHA (defaults to git rev-parse HEAD)"
    )
    parser.add_argument(
        "--base-ref",
        default=None,
        help="Base reference for diffs (auto-resolved from check_quality.json, contract_map.json, origin/HEAD, or the local trunk HEAD forked from when omitted)",
    )
    parser.add_argument(
        "--base-mode",
        choices=["auto", "pinned", "branch"],
        default="auto",
        help="Explicitly classify --base-ref as pinned SHA or live branch (default: auto)",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute declared providers and aggregate live results (live execution is the default unless --plan or --results is passed)",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass capability cache lookup and run capabilities live while refreshing cache records on clean PASS",
    )
    parser.add_argument(
        "--host-memory-gate",
        type=int,
        choices=[0, 2, 4],
        default=None,
        help="Outer host memory-pressure gate threshold (0=disabled, 2=warning, 4=critical); scrubbed from child capabilities",
    )
    parser.add_argument(
        "--host-load-max",
        type=float,
        default=None,
        help="Outer host load-ratio ceiling (0=disabled); scrubbed from child capabilities",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Print single-line GATE_PASS summaries and 25-line failure tails while keeping full logs under build/quality/",
    )
    parser.add_argument(
        "--heartbeat-interval",
        type=float,
        default=15.0,
        help="Seconds between live stderr progress and quality_active.json heartbeat ticks (default: 15.0)",
    )
    parser.add_argument(
        "--epic",
        default=None,
        help="Optional epic slug for quality_active.json telemetry (auto-resolved when omitted)",
    )
    parser.add_argument(
        "--epic-dir",
        default=None,
        help="Epic folder name under .devtool/epic/ whose review --finalize-pre-review checks",
    )
    parser.add_argument(
        "--no-fail-fast",
        action="store_true",
        help="Run every capability of profiles pr and epic even after an earlier one failed",
    )
    parser.add_argument(
        "--no-fast-epic-static",
        action="store_true",
        help="Disable default fast static epic-only capability expansion during --profile pr runs",
    )
    parser.add_argument(
        "--stall-after",
        type=float,
        default=DEFAULT_STALL_SECONDS,
        metavar="SECONDS",
        help="Report a running step as GATE_STALL after this time without log output and CPU use, without ending it; with --watch also the limit for a runner that gives no sign of life (0=off, default: 300)",
    )
    parser.add_argument(
        "--watch-from",
        type=int,
        default=None,
        metavar="OFFSET",
        help="Continue --watch after the events already seen: the next= value of the last GATE_WATCH line",
    )
    parser.add_argument(
        "--watch-start-timeout",
        type=float,
        default=DEFAULT_WATCH_START_SECONDS,
        metavar="SECONDS",
        help="End --watch with NOT_STARTED when no run starts in this time (default: 3600)",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--watch",
        action="store_true",
        help="Follow build/quality/gate_events.log of the current or next run and return at the first failed, blocked or stalled step or at the end of the run (exit 0 only for a run that passed)",
    )
    mode_group.add_argument(
        "--results", nargs="*", default=None, help="Paths to provider result JSON files"
    )
    mode_group.add_argument(
        "--plan",
        action="store_true",
        help="Preview ordered capabilities and read-only capability cache peek status with zero side effects",
    )
    mode_group.add_argument(
        "--mark-gate4-complete",
        action="store_true",
        help="Certify an existing PASS build/quality/gate4_receipt.json as gate4_complete=True on a clean tree",
    )
    mode_group.add_argument(
        "--mark-pre-review-complete",
        action="store_true",
        help="Mark an existing PASS epic gate4_receipt.json pre_review_complete=True after the checks of --mark-gate4-complete, leaving gate4_complete as it is",
    )
    mode_group.add_argument(
        "--rebind-if-code-unchanged",
        action="store_true",
        help="Re-bind a complete gate4_receipt.json to HEAD when only allowed metadata files changed",
    )
    mode_group.add_argument(
        "--finalize-pre-review",
        action="store_true",
        help="After the review, re-bind a pre_review_complete gate4_receipt.json to HEAD as gate4_complete when only allowed metadata files changed and --epic-dir has a decided review of the same code",
    )
    mode_group.add_argument(
        "--reuse-receipt-since",
        type=_time_with_offset,
        metavar="TIME",
        help="End at once with the recorded pass when gate4_receipt.json is not older than TIME (ISO 8601 with an offset) and fits the profile, the commit, the base, the code tree and a clean working tree; otherwise run as usual",
    )

    args = parser.parse_args(argv)
    if args.finalize_pre_review and not args.epic_dir:
        parser.error("--finalize-pre-review needs --epic-dir")
    if args.watch:
        return int(
            watch(
                _resolve_cli_repo_root(args.registry_file) / EVENTS_REL,
                stall_after=args.stall_after,
                start_timeout=args.watch_start_timeout,
                offset=args.watch_from,
            )
        )
    if args.mark_gate4_complete or args.mark_pre_review_complete:
        repo_root = _resolve_cli_repo_root(args.registry_file)
        res = mark_gate4_complete_on_receipt(
            repo_root,
            sha=args.sha,
            base_ref=args.base_ref or "",
            require_negative_proof=True,
            pre_review=args.mark_pre_review_complete,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "PASS" else 1

    if args.rebind_if_code_unchanged or args.finalize_pre_review:
        repo_root = _resolve_cli_repo_root(args.registry_file)
        if args.base_ref is not None:
            rebind_base = args.base_ref
        else:
            receipt_data = _read_receipt(
                repo_root / "build" / "quality" / "gate4_receipt.json"
            )
            rec_mode = str(receipt_data.get("base_mode") or "").strip()
            rec_base_branch = str(receipt_data.get("base_branch") or "").strip()
            rec_base = str(receipt_data.get("base_ref") or "").strip()
            if rec_mode == "pinned":
                if rec_base_branch:
                    rebind_base = rec_base_branch
                else:
                    reg_candidate = Path(args.registry_file)
                    if not reg_candidate.is_file():
                        reg_candidate = (
                            repo_root / ".agents" / "quality" / "check_quality.json"
                        )
                    reg_data = _read_json_safe(reg_candidate, {})
                    resolved_base, _ = resolve_default_base_ref(
                        repo_root, reg_data, None
                    )
                    rebind_base = resolved_base or ""
            elif rec_base:
                rebind_base = rec_base
            else:
                reg_candidate = Path(args.registry_file)
                if not reg_candidate.is_file():
                    reg_candidate = (
                        repo_root / ".agents" / "quality" / "check_quality.json"
                    )
                reg_data = _read_json_safe(reg_candidate, {})
                resolved_base, _ = resolve_default_base_ref(repo_root, reg_data, None)
                rebind_base = resolved_base or ""
        if args.finalize_pre_review:
            res = finalize_pre_review_receipt(
                repo_root,
                epic_dir=args.epic_dir,
                base_ref=rebind_base,
                target_sha=args.sha,
            )
        else:
            res = rebind_gate4_receipt_if_code_unchanged(
                repo_root,
                profile=args.profile,
                base_ref=rebind_base,
                target_sha=args.sha,
                require_negative_proof=True,
            )
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "PASS" else 1

    reg_path = Path(args.registry_file).resolve()
    repo_root = _resolve_repo_root(reg_path)
    data = json.loads(reg_path.read_text(encoding="utf-8"))

    if args.reuse_receipt_since is not None:
        reuse_base, _ = resolve_default_base_ref(repo_root, data, args.base_ref)
        refusal = receipt_reuse_failure(
            repo_root,
            profile=args.profile,
            base_ref=reuse_base or "",
            since=args.reuse_receipt_since,
            sha=args.sha,
        )
        if refusal is None:
            head_sha = _get_git_head(repo_root)
            if args.compact:
                print(f"GATE_PASS: reused receipt of {head_sha[:12]}")
            else:
                print(
                    json.dumps(
                        {
                            "status": "PASS",
                            "reused_receipt": True,
                            "profile": args.profile,
                            "repository_sha": head_sha,
                        },
                        indent=2,
                    )
                )
            return 0
        sys.stderr.write(f"receipt not reused: {refusal}\n")

    if args.plan:
        res = plan_polyglot_execution(
            registry_data=data,
            requested_profile=args.profile,
            repo_root=repo_root,
            base_ref=args.base_ref,
            use_cache=not args.no_cache,
            include_fast_epic_static=not args.no_fast_epic_static,
        )
        if args.compact:
            print(format_compact_output(res, repo_root))
        else:
            print(json.dumps(res, indent=2))
        if res["status"] == "PASS":
            return 0
        if res["status"] == "BLOCKED":
            return 2
        return 1

    token_ws = _load_worktree_storage()
    if token_ws is not None:
        for token_key in token_ws.WORKTREE_TOKEN_KEYS:
            os.environ.pop(token_key, None)
        os.environ.update(token_ws.worktree_tokens(repo_root))
    sha = args.sha
    if not sha or sha == "0" * 40:
        try:
            head_out = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                check=False,
            )
            if head_out.returncode == 0:
                sha = head_out.stdout.strip()
        except (subprocess.SubprocessError, OSError):
            pass
    if not sha:
        sha = "0" * 40

    git_root = repo_root if (repo_root / ".git").exists() else None

    try:
        if args.results:
            resolved_results_base = args.base_ref
            if resolved_results_base is None:
                cand_base, _ = resolve_default_base_ref(repo_root, data, None)
                resolved_results_base = cand_base or "main"
            provider_results = [
                json.loads(Path(r_file).read_text(encoding="utf-8"))
                for r_file in args.results
            ]
            res = fanout_and_aggregate(
                registry_data=data,
                requested_profile=args.profile,
                repository_sha=sha,
                base_ref=resolved_results_base,
                provider_results=provider_results,
                repo_root=git_root,
            )
        else:
            res = verify_polyglot_execution(
                registry_data=data,
                requested_profile=args.profile,
                repository_sha=sha,
                provider_results=None,
                repo_root=repo_root,
                base_ref=args.base_ref,
                execute=bool(args.execute or not args.results),
                heartbeat_interval=args.heartbeat_interval,
                epic_slug=args.epic,
                _fanout_repo_root=git_root,
                fail_fast=not args.no_fail_fast,
                use_cache=not args.no_cache,
                host_memory_gate=args.host_memory_gate,
                host_load_max=args.host_load_max,
                include_fast_epic_static=not args.no_fast_epic_static,
                stall_after=args.stall_after,
                base_mode=args.base_mode,
            )
    except _SignalAbort as exc:
        sys.stderr.write(f"[quality_check] aborted by signal {exc.signum}\n")
        sys.stderr.flush()
        return 128 + exc.signum

    if args.compact:
        print(format_compact_output(res, repo_root))
    else:
        print(json.dumps(res, indent=2))
    if res.get("status") == "PASS":
        return 0
    if res.get("status") == "BLOCKED":
        exit2_codes = {
            "unresolved_base_ref",
            "host_busy",
            "host_low_swap_disk",
            "host_oom_guard_kill",
        }
        entries: list[Any] = list(res.get("findings") or [])
        agg = res.get("aggregated")
        for p in (agg.get("providers") if isinstance(agg, Mapping) else None) or []:
            if isinstance(p, Mapping):
                entries.extend(p.get("blockers") or [])
                for c in p.get("checks") or []:
                    if isinstance(c, Mapping):
                        entries.append(c.get("blocker"))
        for entry in entries:
            code = entry.get("code") if isinstance(entry, Mapping) else entry
            if isinstance(code, str) and code in exit2_codes:
                return 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
