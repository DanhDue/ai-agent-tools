"""Polyglot registry verification and multi-provider fanout engine.

Validates multi-provider quality manifests and simulates or executes concurrent provider
fan-out with deterministic aggregation (FAIL > BLOCKED > PASS), live zero-token stderr
heartbeats, atomic namespaced quality_active.json telemetry, and signal-safe child reaping.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping, MutableMapping
import concurrent.futures
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib
import importlib.util
import inspect
import json
import os
from pathlib import Path, PurePosixPath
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

from _host_heavy_semaphore import (  # type: ignore[import-not-found]  # noqa: E402
    HeavySlotAbortedError,
    HostBusyError,
    acquire_heavy_capability_slot,
    is_heavy_capability,
    is_lock_dir_already_held,
    resolve_heavy_slot_count,
    resolve_host_load_gate,
    resolve_lock_dir,
)
from _provider_manifest_common import (  # type: ignore[import-not-found]  # noqa: E402
    should_skip_after_failure,
)

_IN_PROCESS_STATE_LOCK = threading.Lock()

REBIND_ALLOWED_METADATA_PATTERNS: tuple[str, ...] = (
    ".devtool/epic/<slug>/review_results.md",
    ".devtool/epic/<slug>/principal_review.md",
    ".devtool/epic/<slug>/fix_plan_round*.md",
    ".devtool/epic/<slug>/critic_measurement.md",
    ".devtool/epic/<slug>/critic_review.json",
    ".devtool/epic/<slug>/critic_design.json",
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
            valid_profiles = {"fast", "pr", "epic", "release", "full"}
            mapped = (
                profile
                if profile in valid_profiles
                else ("epic" if profile == "scheduled" else None)
            )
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


def _is_protected_host_or_vm_proc(proc: subprocess.Popen[Any], pgid: int) -> bool:
    """Never kill host hypervisor, VM, or Docker processes (#2267)."""
    scripts_dir = Path(__file__).resolve().parents[4] / "scripts"
    ps_file = scripts_dir / "_process_safety.py"
    if not ps_file.is_file():
        return False
    spec = importlib.util.spec_from_file_location("_process_safety", str(ps_file))
    if spec is None or spec.loader is None:
        return False
    mod = sys.modules.get("_process_safety")
    if mod is None:
        mod = importlib.util.module_from_spec(spec)
        sys.modules["_process_safety"] = mod
        spec.loader.exec_module(mod)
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
    ) -> None:
        self.run_id = run_id
        self.repo_root = repo_root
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

    def register_proc(self, proc: subprocess.Popen[Any]) -> bool:
        with self._lock:
            if self.aborted:
                return False
            self._active_procs[proc.pid] = proc
            return True

    def unregister_proc(self, proc: subprocess.Popen[Any]) -> None:
        with self._lock:
            self._active_procs.pop(proc.pid, None)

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
                    matched = True
                    break
            if not matched:
                for item in self._steps:
                    if (
                        item.get("capability") == capability
                        and item.get("status") == "pending"
                    ):
                        item["status"] = "running"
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
                    item["elapsed_sec"] = round(float(elapsed_sec), 3)
                    if wait_stats:
                        item.update(wait_stats)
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
        now_iso = _utc_now_iso()
        elapsed = round(max(0.0, time.monotonic() - self.start_monotonic), 3)
        with self._lock:
            steps_copy = [dict(s) for s in self._steps]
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
            "step_total": self.step_total,
            "steps": steps_copy,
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
            runs[self.run_id] = entry

            summary_run_id = self.run_id
            summary_profile = self.profile
            summary_status = status
            if status != "running":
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
) -> dict[str, Any]:
    """Certify an existing PASS gate4_receipt.json as complete after all Gate 4 checks pass."""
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
    updated["gate4_complete"] = True
    updated["gate4_completed_at"] = time.time()
    try:
        _atomic_write_json(receipt_file, updated)
    except OSError as exc:
        return _fail(f"write_failed: {exc}")

    return {
        "status": "PASS",
        "gate4_complete": True,
        "repository_sha": head_sha,
        "verified_code_sha": updated["verified_code_sha"],
        "code_tree_sha": rec_code_tree,
        "base_ref": updated.get("base_ref", ""),
        "base_sha": updated.get("base_sha", ""),
        "merge_base_sha": updated.get("merge_base_sha", ""),
        "receipt_path": str(receipt_file),
    }


def rebind_gate4_receipt_if_code_unchanged(
    repo_root: Path,
    *,
    profile: str = "epic",
    base_ref: str = "develop",
    target_sha: str = "",
    require_negative_proof: bool = False,
) -> dict[str, Any]:
    """Re-bind a complete PASS gate4_receipt.json to HEAD iff non-metadata code tree is unchanged."""
    root = repo_root.resolve()
    receipt_file = root / "build" / "quality" / "gate4_receipt.json"

    def _ineligible(reason: str) -> dict[str, Any]:
        return {"status": "REBIND_INELIGIBLE", "rebound": False, "reason": reason}

    if not receipt_file.is_file():
        return _ineligible("missing_receipt")
    try:
        receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return _ineligible("corrupt_receipt")
    if not isinstance(receipt, dict):
        return _ineligible("corrupt_receipt")

    if receipt.get("status") != "PASS":
        return _ineligible("receipt_status_not_pass")
    if receipt.get("gate4_complete") is not True:
        return _ineligible("gate4_incomplete")
    if receipt.get("profile") != profile:
        return _ineligible(
            f"profile_mismatch: receipt={receipt.get('profile')} requested={profile}"
        )

    req_base = (base_ref or "").strip()
    rec_base = str(receipt.get("base_ref") or "").strip()
    if not req_base or rec_base != req_base:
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

    head_sha = _get_git_head(root)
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

    prev_repo_sha = str(receipt.get("repository_sha") or "").strip()
    updated = dict(receipt)
    updated["repository_sha"] = head_sha
    updated["rebound_from_sha"] = prev_repo_sha
    updated["rebound_at"] = time.time()
    try:
        _atomic_write_json(receipt_file, updated)
    except OSError as exc:
        return _ineligible(f"write_failed: {exc}")

    return {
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


def _collect_planned_steps(
    plan_providers: list[dict[str, Any]], profile: str, repo_root: Path | None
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
        caps = manifest.get("profiles", {}).get(profile)
        if isinstance(caps, list) and caps:
            for cap in caps:
                steps.append((p_id, str(cap)))
        else:
            steps.append((p_id, "check"))
    return steps


def _plan_step_stats(
    plan_providers: list[dict[str, Any]], profile: str, repo_root: Path | None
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
        caps = manifest.get("profiles", {}).get(profile)
        if isinstance(caps, list) and caps:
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
        "aggregated": aggregated,
    }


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
    `uv run`."""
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
        return env
    if rust_provider or flutter_provider:
        env = dict(os.environ if base_env is None else base_env)
        if _is_uv_run(substituted_cmd):
            env.setdefault("UV_NO_SYNC", "1")
        ws = _load_worktree_storage()
        limited: dict[str, str] = env if ws is None else ws.build_toolchain_env(env)
        return limited
    if _is_uv_run(substituted_cmd):
        env = dict(os.environ if base_env is None else base_env)
        env.setdefault("UV_NO_SYNC", "1")
        return env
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
            load_gate=resolve_host_load_gate(),
            on_load_wait_tick=_on_load_wait_tick,
            wait_stats=wait_stats,
        )
        if effective_slots > 0
        else contextlib.nullcontext(None)
    )

    proc: subprocess.Popen[Any] | None = None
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
                child_env = (
                    dict(child_env) if child_env is not None else dict(os.environ)
                )
                child_env["D3NEXUS_HEAVY_SLOT_HELD_DIR"] = str(
                    resolved_lock_dir.resolve()
                )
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
                if not coordinator.register_proc(proc):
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
        summary = (
            f"host_busy: {cap_name} not evaluated; {busy.reason} after waiting "
            f"{round(busy.waited_seconds)}s; retry when the host is idle"
        )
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
            coordinator.unregister_proc(proc)

    cap_duration = round(time.time() - cap_start, 3)
    _copy_file_atomic(run_log_file, compat_log_file)
    if coordinator.aborted:
        return "FAIL", f"{cap_name}: aborted by signal", cap_duration
    c_status = "PASS" if returncode == 0 else "FAIL"
    summary = (
        f"{cap_name}: passed"
        if c_status == "PASS"
        else f"{cap_name}: failed with return code {returncode}"
    )
    return c_status, summary, cap_duration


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
) -> dict[str, Any]:
    """Run web-quality provider with one step per capability, a heartbeat thread and run-isolated log copies."""
    p_id = provider_item.get("id", "")
    stop_event = threading.Event()
    waiting_slot_event = threading.Event()
    running: tuple[str, int] | None = None

    def _on_capability_start(name: str) -> None:
        nonlocal running
        running = (name, coordinator.start_step(p_id, name))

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
        run_caps_kwargs: dict[str, Any] = {
            "config": manifest_data,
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
        if "proc_hooks" in sig_params:
            run_caps_kwargs["proc_hooks"] = {
                "register_proc": coordinator.register_proc,
                "unregister_proc": coordinator.unregister_proc,
                "is_aborted": lambda: coordinator.aborted,
                "terminate_group": _terminate_process_group,
                "on_wait_tick": _on_web_wait_tick,
                "on_slot_acquired": _on_web_slot_acquired,
                "on_load_wait_tick": _on_web_load_wait_tick,
                "on_capability_start": _on_capability_start,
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
    try:
        res = fn(coordinator)
        final_status = "passed" if res.get("status") == "PASS" else "failed"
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
        if coordinator.aborted:
            final_status = "aborted"
        coordinator.finalize(final_status)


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
        caps_to_run = profiles.get(profile)
        if caps_to_run is None:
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
            coordinator.complete_step(
                p_id,
                cap_name,
                status="passed" if c_status == "PASS" else "failed",
                elapsed_sec=cap_duration,
                wait_stats=cap_wait_stats,
            )
            prior_statuses.append(c_status)
            if not first_failed and c_status in ("FAIL", "BLOCKED"):
                first_failed = cap_name

            evidence_id = f"{cap_name}-evidence"
            rel_log_path = (
                str(run_log_file.relative_to(root)) if run_log_file.is_file() else ""
            )
            checks.append(
                {
                    "id": cap_name,
                    "category": "quality-check",
                    "status": c_status,
                    "source": " ".join(substituted_cmd),
                    "duration": cap_duration,
                    "summary": summary,
                    "evidence_refs": [evidence_id] if rel_log_path else [],
                    **cap_wait_stats,
                }
            )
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
            elif c_status == "BLOCKED" and overall_status != "FAIL":
                overall_status = "BLOCKED"
                blockers.append(
                    {
                        "code": (
                            "host_busy"
                            if summary.startswith("host_busy: ")
                            else "capability_blocked"
                        ),
                        "capability": cap_name,
                        "message": summary,
                    }
                )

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

    step_total, has_e2e = _plan_step_stats([provider_item], profile, root)
    planned_steps = _collect_planned_steps([provider_item], profile, root)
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


def _unlink_receipt(repo_root: Path, requested_profile: str) -> None:
    """Drop the receipt a non-passing run invalidates; a pr run drops only a pr receipt."""
    receipt_file = repo_root / "build" / "quality" / "gate4_receipt.json"
    if requested_profile == "pr" and _read_receipt(receipt_file).get("profile") != "pr":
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


def verify_polyglot_execution(
    registry_data: dict[str, Any],
    requested_profile: str,
    repository_sha: str,
    provider_results: list[dict[str, Any]] | None = None,
    repo_root: Path | None = None,
    base_ref: str = "main",
    execute: bool = False,
    heartbeat_interval: float = 15.0,
    epic_slug: str | None = None,
    _fanout_repo_root: Path | None = None,
    fail_fast: bool = True,
) -> dict[str, Any]:
    """Verify multiple providers concurrently with live heartbeats and signal-safe cleanup."""
    results = list(provider_results) if provider_results is not None else []
    fanout_root = _fanout_repo_root if _fanout_repo_root is not None else repo_root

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
                _unlink_receipt(repo_root, requested_profile)
            return {
                "status": "BLOCKED",
                "findings": val["findings"],
                "aggregated": None,
            }
        plan_providers = val.get("providers", [])
        workers = max(1, len(plan_providers))
        step_total, has_e2e = _plan_step_stats(
            plan_providers, requested_profile, repo_root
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
                        base_ref=base_ref,
                        repo_root=repo_root,
                        heartbeat_interval=heartbeat_interval,
                        epic_slug=coordinator.epic_slug,
                        run_id=coordinator.run_id,
                        _coordinator=coordinator,
                        registry_data=registry_data,
                        fail_fast=fail_fast,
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
                base_ref=base_ref,
                provider_results=results,
                repo_root=fanout_root,
            )

        out_res = _execute_with_coordinator(
            repo_root=repo_root,
            profile=requested_profile,
            epic_slug=epic_slug,
            heartbeat_interval=heartbeat_interval,
            step_total=step_total,
            has_e2e=has_e2e,
            run_id=None,
            planned_steps=_collect_planned_steps(
                plan_providers, requested_profile, repo_root
            ),
            fn=_execute_all,
        )
    else:
        out_res = fanout_and_aggregate(
            registry_data=registry_data,
            requested_profile=requested_profile,
            repository_sha=repository_sha,
            base_ref=base_ref,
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
            base_sha, merge_base_sha = _resolve_base_and_merge_base(
                repo_root, base_ref, repository_sha or "HEAD"
            )
            receipt_payload: dict[str, Any] = {
                "status": "PASS",
                "profile": requested_profile,
                "repository_sha": repository_sha,
                "verified_code_sha": repository_sha,
                "code_tree_sha": code_tree_sha,
                "base_ref": base_ref,
                "base_sha": base_sha,
                "merge_base_sha": merge_base_sha,
                "gate4_complete": False,
                "timestamp": time.time(),
            }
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


def format_compact_output(res: dict[str, Any], repo_root: Path) -> str:
    """Format compact single-line GATE_PASS summaries and 25-line failure tails."""
    lines: list[str] = []
    overall = str(res.get("status", "FAIL"))
    aggregated = res.get("aggregated")
    if aggregated is None:
        lines.append(f"GATE_{overall}: registry")
        for f in res.get("findings", [])[:25]:
            msg = f.get("message", str(f)) if isinstance(f, dict) else str(f)
            lines.append(f"  {msg}")
        lines.append(f"GATE_VERDICT: {overall}")
        return "\n".join(lines)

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
                if cst in {"PASS", "NOT_APPLICABLE"}:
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
                    if log_path is None:
                        for folder in (p_id, "web"):
                            cand = (
                                repo_root / "build" / "quality" / folder / f"{cid}.log"
                            )
                            if cand.is_file():
                                log_path = cand
                                break
                    if log_path is not None:
                        lines.extend(_compact_log_tail(log_path, 25))
                    elif c.get("summary"):
                        lines.append(f"  {c['summary']}")
        else:
            if p_status == "PASS":
                lines.append(f"GATE_PASS: {p_id}")
            else:
                shown_failure = True
                lines.append(f"GATE_{p_status}: {p_id}")
        if p_status != "PASS" and not shown_failure:
            for b in p.get("blockers", [])[:25]:
                msg = b.get("message", str(b)) if isinstance(b, dict) else str(b)
                lines.append(f"  {msg}")

    for b in aggregated.get("blockers", []):
        msg = b.get("message", str(b)) if isinstance(b, dict) else str(b)
        if not any(msg in existing for existing in lines):
            lines.append(f"GATE_BLOCKER: {msg}")
    lines.append(f"GATE_VERDICT: {overall}")
    return "\n".join(lines)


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
        help="Path to check_quality.json (optional for --mark-gate4-complete / --rebind-if-code-unchanged)",
    )
    parser.add_argument(
        "--profile", default="epic", help="Quality profile (pr, epic, release)"
    )
    parser.add_argument(
        "--sha", default="", help="Commit SHA (defaults to git rev-parse HEAD)"
    )
    parser.add_argument(
        "--base-ref", default=None, help="Base reference for diffs (default: main)"
    )
    parser.add_argument(
        "--results", nargs="*", default=None, help="Paths to provider result JSON files"
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute declared providers and aggregate live results",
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
        "--no-fail-fast",
        action="store_true",
        help="Run every capability of profiles pr and epic even after an earlier one failed",
    )
    receipt_group = parser.add_mutually_exclusive_group()
    receipt_group.add_argument(
        "--mark-gate4-complete",
        action="store_true",
        help="Certify an existing PASS build/quality/gate4_receipt.json as gate4_complete=True on a clean tree",
    )
    receipt_group.add_argument(
        "--rebind-if-code-unchanged",
        action="store_true",
        help="Re-bind a complete gate4_receipt.json to HEAD when only allowed metadata files changed",
    )

    args = parser.parse_args(argv)
    if args.mark_gate4_complete:
        repo_root = _resolve_cli_repo_root(args.registry_file)
        res = mark_gate4_complete_on_receipt(
            repo_root,
            sha=args.sha,
            base_ref=args.base_ref or "",
            require_negative_proof=True,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "PASS" else 1

    if args.rebind_if_code_unchanged:
        repo_root = _resolve_cli_repo_root(args.registry_file)
        rebind_base = args.base_ref if args.base_ref is not None else "main"
        res = rebind_gate4_receipt_if_code_unchanged(
            repo_root,
            profile=args.profile,
            base_ref=rebind_base,
            target_sha=args.sha,
            require_negative_proof=True,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("status") == "PASS" else 1

    effective_base_ref = args.base_ref if args.base_ref is not None else "main"
    reg_path = Path(args.registry_file).resolve()
    repo_root = _resolve_repo_root(reg_path)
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

    data = json.loads(reg_path.read_text(encoding="utf-8"))
    git_root = repo_root if (repo_root / ".git").exists() else None

    try:
        if args.results:
            provider_results = [
                json.loads(Path(r_file).read_text(encoding="utf-8"))
                for r_file in args.results
            ]
            res = fanout_and_aggregate(
                registry_data=data,
                requested_profile=args.profile,
                repository_sha=sha,
                base_ref=effective_base_ref,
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
                base_ref=effective_base_ref,
                execute=bool(args.execute or not args.results),
                heartbeat_interval=args.heartbeat_interval,
                epic_slug=args.epic,
                _fanout_repo_root=git_root,
                fail_fast=not args.no_fail_fast,
            )
    except _SignalAbort as exc:
        sys.stderr.write(f"[quality_check] aborted by signal {exc.signum}\n")
        sys.stderr.flush()
        return 128 + exc.signum

    if args.compact:
        print(format_compact_output(res, repo_root))
    else:
        print(json.dumps(res, indent=2))
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
