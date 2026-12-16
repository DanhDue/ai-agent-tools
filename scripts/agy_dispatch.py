#!/usr/bin/env python3
"""Pooled agy dispatch with preflight check, heartbeat, quota rotation, and git-work guard."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
import contextlib
from dataclasses import dataclass
from datetime import datetime, timezone
import functools
import importlib.util
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from types import FrameType, ModuleType
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from persona_config import PersonaBinding

_SCRIPTS_DIR = Path(__file__).resolve().parent
_KIT_ROOT = _SCRIPTS_DIR.parent


def _load_module_by_path(
    name: str, path: Path, *, extra_sys_path: Path | None = None
) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    if not path.is_file():
        raise RuntimeError(f"Required module file not found: {path}")
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Failed to create module spec for {path}")
    mod = importlib.util.module_from_spec(spec)
    inserted = False
    if extra_sys_path is not None and str(extra_sys_path) not in sys.path:
        sys.path.insert(0, str(extra_sys_path))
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
                sys.path.remove(str(extra_sys_path))
            except ValueError:
                pass
    return mod


_pc = _load_module_by_path("persona_config", _SCRIPTS_DIR / "persona_config.py")
_pool = _load_module_by_path("agy_profile_pool", _SCRIPTS_DIR / "agy_profile_pool.py")
_state_envelope = _load_module_by_path(
    "_state_envelope", _SCRIPTS_DIR / "_state_envelope.py"
)
_ps = _load_module_by_path("_process_safety", _SCRIPTS_DIR / "_process_safety.py")


_WORKTREE_STORAGE_LOCK = threading.Lock()


def _load_worktree_storage() -> Any | None:
    with _WORKTREE_STORAGE_LOCK:
        existing = sys.modules.get("_worktree_storage")
        if existing is not None:
            return existing
        try:
            return _load_module_by_path(
                "_worktree_storage", _SCRIPTS_DIR / "_worktree_storage.py"
            )
        except (ImportError, OSError, SyntaxError, RuntimeError):
            return None


_HEADLESS_CLI_ENV_DEFAULTS: tuple[tuple[str, str], ...] = (
    ("PAGER", "cat"),
    ("GIT_PAGER", "cat"),
    ("NEXTEST_PAGER", "cat"),
    ("MANPAGER", "cat"),
    ("SYSTEMD_PAGER", "cat"),
    ("FLUTTER_SUPPRESS_ANALYTICS", "true"),
)


def _apply_headless_cli_env_defaults(env: Mapping[str, str]) -> dict[str, str]:
    """Fill unset/blank headless pager and Flutter analytics vars unless opted out."""
    out = dict(env)
    pager_disabled = (out.get("D3NEXUS_PAGER_GUARD") or "").strip() == "0"
    for key, value in _HEADLESS_CLI_ENV_DEFAULTS:
        if pager_disabled and key != "FLUTTER_SUPPRESS_ANALYTICS":
            continue
        if not (out.get(key) or "").strip():
            out[key] = value
    return out


def inject_worktree_kit_env(env: Mapping[str, str], cwd: Path) -> dict[str, str]:
    """Prepend `<cwd>/bin` to PATH and set `D3NEXUS_KIT=<cwd>` only for kit worktrees."""
    out = dict(env)
    cwd_path = Path(cwd)
    if not (
        (cwd_path / "bin" / "d3nexus").is_file()
        and (cwd_path / "scripts" / "resume_context.py").is_file()
    ):
        return out
    kit_root = cwd_path.resolve()
    bin_path = (cwd_path / "bin").resolve()
    bin_str = str(bin_path)
    existing_path = out.get("PATH", "")
    deduped: list[str] = []
    for entry in existing_path.split(os.pathsep):
        if not entry or entry == bin_str:
            continue
        try:
            if Path(entry).resolve() == bin_path:
                continue
        except OSError:
            pass
        deduped.append(entry)
    out["PATH"] = os.pathsep.join([bin_str, *deduped])
    out["D3NEXUS_KIT"] = str(kit_root)
    return out


def _isolate_launch_env(cwd_path: Path, env: dict[str, str]) -> dict[str, str]:
    ws = _load_worktree_storage()
    if ws is None:
        return inject_worktree_kit_env(
            _apply_headless_cli_env_defaults(env), cwd_path
        )
    isolated: dict[str, str] = ws.build_command_python_env(cwd_path, env)[0]
    limited: dict[str, str] = ws.build_toolchain_env(isolated)
    tokened: dict[str, str] = ws.apply_worktree_tokens(limited, cwd_path)
    return inject_worktree_kit_env(
        _apply_headless_cli_env_defaults(tokened), cwd_path
    )


_AUTO_HOST = object()

_QUOTA_STDERR_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat, re.IGNORECASE)
    for pat in (
        r"\b429\b",
        r"resource_?exhausted",
        r"quota\s+(?:exceeded|exhausted)",
        r"usage\s+limit",
        r"rate.?limit(?:ed)?\s+exceeded",
    )
)


@dataclass(frozen=True)
class DispatchResult:
    """Outcome of dispatching a persona task through the pool or directly."""

    status: str
    profile_used: str | None
    attempts: int
    exit_code: int
    reason: str | None
    report: list[str]


def _is_quota_stderr(stderr: str) -> bool:
    return any(pattern.search(stderr) for pattern in _QUOTA_STDERR_PATTERNS)


def _repo_relative_log_path(cwd: Path, ignore_log: Path | None) -> str | None:
    if ignore_log is None:
        return None
    try:
        top_real = Path(os.path.realpath(_project_root_of(cwd)))
        log_abs = ignore_log if ignore_log.is_absolute() else (Path.cwd() / ignore_log)
        log_real = Path(os.path.realpath(log_abs))
        return log_real.relative_to(top_real).as_posix()
    except (OSError, ValueError):
        return None


def _git_snapshot(
    cwd: Path, *, ignore_log: Path | None = None
) -> tuple[str, list[str]] | None:
    try:
        head_proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        if head_proc.returncode != 0:
            return None
        status_proc = subprocess.run(
            ["git", "status", "--porcelain", "-uall"],
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        if status_proc.returncode != 0:
            return None
    except OSError:
        return None

    ignored_paths = {".vscode/settings.json"}
    log_rel = _repo_relative_log_path(cwd, ignore_log)
    if log_rel is not None:
        ignored_paths.add(log_rel)

    filtered_lines: list[str] = []
    for line in status_proc.stdout.splitlines():
        if len(line) > 3:
            rel_path = line[3:].strip().strip('"')
            if rel_path in ignored_paths:
                continue
        filtered_lines.append(line)
    return head_proc.stdout.strip(), filtered_lines


def _project_root_of(cwd_path: Path) -> Path:
    """Return the git top level of `cwd_path`, or `cwd_path` itself outside a repository."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=cwd_path,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return cwd_path
    return Path(proc.stdout.strip()) if proc.returncode == 0 else cwd_path


def _load_thresholds(
    project_root: Path,
    *,
    real_home: Path | str | None = None,
) -> dict[str, float]:
    return dict(
        _pc.resolve_review_config(project_root, real_home=real_home).quota_thresholds
    )


class _AttemptLogStream:
    """Line-buffered real-time writer for one dispatch attempt log (#2290)."""

    def __init__(
        self,
        log_path: Path,
        *,
        first_attempt: bool,
        profile_label: str,
        launch_mode: str,
    ) -> None:
        self._log_path = log_path
        self._mode = "w" if first_attempt else "a"
        self._profile_label = profile_label
        self._launch_mode = launch_mode
        self._lock = threading.Lock()
        self._fh: Any = None
        self._at_line_start = True
        self._last_stream = ""

    def open_file(self) -> None:
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(  # noqa: SIM115
            self._log_path, self._mode, encoding="utf-8", buffering=1
        )
        self._fh.write(
            f"dispatch-profile: {self._profile_label} ({self._launch_mode})\n"
        )
        self._fh.flush()
        self._at_line_start = True

    def write_chunk(self, stream_id: str, text: str) -> None:
        if not text or self._fh is None:
            return
        with self._lock:
            if not self._at_line_start and self._last_stream != stream_id:
                self._fh.write("\n")
            self._fh.write(text)
            self._fh.flush()
            self._at_line_start = text.endswith("\n")
            self._last_stream = stream_id

    def finish(
        self,
        *,
        exit_code: int,
        quota_exhausted: bool,
        idle_stall: bool = False,
    ) -> None:
        if self._fh is None:
            return
        with self._lock:
            if not self._at_line_start:
                self._fh.write("\n")
            self._fh.write(f"agy-profile={self._profile_label}\n")
            if quota_exhausted:
                self._fh.write("agy-quota-exhausted=1\n")
            if idle_stall:
                self._fh.write("agy-idle-stall-timeout=1\n")
            self._fh.write(f"agy-exit={exit_code}\n")
            self._fh.flush()
            self._at_line_start = True

    def close(self) -> None:
        if self._fh is not None:
            with contextlib.suppress(OSError):
                self._fh.close()
            self._fh = None


@contextlib.contextmanager
def _open_attempt_log(
    log_path: Path,
    *,
    first_attempt: bool,
    profile_label: str,
    launch_mode: str,
) -> Iterator[_AttemptLogStream]:
    stream = _AttemptLogStream(
        log_path,
        first_attempt=first_attempt,
        profile_label=profile_label,
        launch_mode=launch_mode,
    )
    stream.open_file()
    try:
        yield stream
    finally:
        stream.close()


def _run_preflight(
    launch_env: Mapping[str, str],
    preflight: Callable[[], int | bool] | None,
) -> tuple[bool, int]:
    if preflight is not None:
        res = preflight()
        if isinstance(res, bool):
            return res, (0 if res else 1)
        rc = int(res)
        return rc == 0, rc
    try:
        proc = subprocess.run(
            ["zsh", "-ic", "typeset -f _ag_link_ok _ag_rel_link ag_run >/dev/null"],
            env=dict(launch_env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
            start_new_session=True,
        )
        return proc.returncode == 0, proc.returncode
    except OSError:
        return False, 127


def _coerce_launch_output(raw: Any) -> tuple[int, str, str]:
    if isinstance(raw, subprocess.CompletedProcess):
        return int(raw.returncode), str(raw.stdout or ""), str(raw.stderr or "")
    rc, out, err = raw
    return int(rc), str(out or ""), str(err or "")


def _resolve_idle_timeout(
    idle_timeout_seconds: float | None,
    env: Mapping[str, str] | None = None,
) -> float | None:
    """Resolve effective idle-stall timeout in seconds (None or <=0 disables)."""
    if idle_timeout_seconds is not None:
        val = float(idle_timeout_seconds)
        return val if val > 0 else None
    raw_env = (
        (env if env is not None else os.environ)
        .get("D3NEXUS_IDLE_TIMEOUT_SECONDS", "")
        .strip()
    )
    if not raw_env:
        return None
    try:
        parsed = float(raw_env)
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def _terminate_process_group(proc: subprocess.Popen[str]) -> None:
    """Send SIGTERM then SIGKILL to a child's process group (never host/VM daemons)."""
    pgid = proc.pid
    raw_args = getattr(proc, "args", "")
    cmd_str = (
        " ".join(str(x) for x in raw_args)
        if isinstance(raw_args, (list, tuple))
        else str(raw_args or "")
    )
    if _ps.is_protected_host_or_vm_process(cmd_str) or _ps.is_protected_pid(pgid):
        return
    with contextlib.suppress(ProcessLookupError, OSError):
        os.killpg(pgid, signal.SIGTERM)

    deadline = time.monotonic() + 1.0
    alive = True
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            alive = False
            break
        time.sleep(0.05)

    if alive:
        with contextlib.suppress(ProcessLookupError, OSError):
            os.killpg(pgid, signal.SIGKILL)
    with contextlib.suppress(Exception):
        proc.wait(timeout=0.5)


def _start_pipe_reader(
    pipe: Any,
    stream_id: str,
    sink: list[str],
    log_stream: _AttemptLogStream | None,
    on_activity: Callable[[], None] | None = None,
) -> threading.Thread:
    def _drain() -> None:
        if pipe is None:
            return
        try:
            for line in iter(pipe.readline, ""):
                sink.append(line)
                if on_activity is not None:
                    on_activity()
                if log_stream is not None:
                    log_stream.write_chunk(stream_id, line)
        except (OSError, ValueError):
            return
        finally:
            with contextlib.suppress(OSError, ValueError):
                pipe.close()

    t = threading.Thread(target=_drain, daemon=True)
    t.start()
    return t


def _start_stdin_writer(pipe: Any, stdin_text: str) -> threading.Thread:
    def _feed() -> None:
        if pipe is None:
            return
        try:
            if stdin_text:
                pipe.write(stdin_text)
                pipe.flush()
        except (BrokenPipeError, OSError, ValueError):
            return
        finally:
            with contextlib.suppress(BrokenPipeError, OSError, ValueError):
                pipe.close()

    t = threading.Thread(target=_feed, daemon=True)
    t.start()
    return t


def _execute_launch(
    argv: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    stdin_text: str,
    profile: str | None,
    via_ag_run: bool,
    launcher: Callable[..., Any] | None,
    active_proc_holder: list[subprocess.Popen[str] | None],
    timeout_seconds: float | None = None,
    idle_timeout_seconds: float | None = None,
    log_stream: _AttemptLogStream | None = None,
) -> tuple[int, str, str]:
    if launcher is not None:
        raw = launcher(
            argv,
            cwd=cwd,
            env=env,
            stdin_text=stdin_text,
            profile=profile,
            via_ag_run=via_ag_run,
        )
        rc, out, err = _coerce_launch_output(raw)
        if log_stream is not None:
            if out:
                log_stream.write_chunk(
                    "stdout", out if out.endswith("\n") else f"{out}\n"
                )
            if err:
                log_stream.write_chunk(
                    "stderr", err if err.endswith("\n") else f"{err}\n"
                )
        return rc, out, err
    use_stdin_pipe = bool(stdin_text)
    try:
        proc = subprocess.Popen(
            argv,
            cwd=str(cwd),
            env=env,
            stdin=subprocess.PIPE if use_stdin_pipe else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            start_new_session=True,
        )
    except FileNotFoundError:
        err_msg = f"CLI binary '{argv[0]}' not found on PATH"
        if log_stream is not None:
            log_stream.write_chunk("stderr", f"{err_msg}\n")
        return 127, "", err_msg
    except OSError as exc:
        err_msg = f"Failed to spawn process '{argv[0]}': {exc}"
        if log_stream is not None:
            log_stream.write_chunk("stderr", f"{err_msg}\n")
        return 1, "", err_msg

    active_proc_holder[0] = proc
    out_chunks: list[str] = []
    err_chunks: list[str] = []
    eff_idle = _resolve_idle_timeout(idle_timeout_seconds, env)
    activity_lock = threading.Lock()
    last_activity = [time.monotonic()]
    first_activity_seen = [False]

    def _touch_activity() -> None:
        with activity_lock:
            last_activity[0] = time.monotonic()
            first_activity_seen[0] = True

    stdin_thread = (
        _start_stdin_writer(proc.stdin, stdin_text) if use_stdin_pipe else None
    )
    out_thread = _start_pipe_reader(
        proc.stdout, "stdout", out_chunks, log_stream, _touch_activity
    )
    err_thread = _start_pipe_reader(
        proc.stderr, "stderr", err_chunks, log_stream, _touch_activity
    )
    with activity_lock:
        if not first_activity_seen[0]:
            last_activity[0] = time.monotonic()
    try:
        if eff_idle is None:
            proc.wait(timeout=timeout_seconds)
            if stdin_thread is not None:
                stdin_thread.join(timeout=1.0)
            out_thread.join(timeout=2.0)
            err_thread.join(timeout=2.0)
            return int(proc.returncode or 0), "".join(out_chunks), "".join(err_chunks)

        start_ts = time.monotonic()
        startup_idle = (
            max(eff_idle, min(2.0, timeout_seconds * 0.5))
            if timeout_seconds is not None and timeout_seconds > 0
            else max(eff_idle, 2.0)
        )
        poll_step = min(0.25, max(0.02, eff_idle / 6.0))
        while proc.poll() is None:
            now = time.monotonic()
            if timeout_seconds is not None and (now - start_ts) >= timeout_seconds:
                _terminate_process_group(proc)
                if stdin_thread is not None:
                    stdin_thread.join(timeout=0.5)
                out_thread.join(timeout=1.0)
                err_thread.join(timeout=1.0)
                timeout_msg = (
                    f"Process timeout: execution timed out after {timeout_seconds}s"
                )
                if log_stream is not None:
                    log_stream.write_chunk("stderr", f"{timeout_msg}\n")
                return (124, "".join(out_chunks), timeout_msg)
            with activity_lock:
                idle_elapsed = now - last_activity[0]
                idle_limit = eff_idle if first_activity_seen[0] else startup_idle
            if idle_elapsed >= idle_limit:
                _terminate_process_group(proc)
                if stdin_thread is not None:
                    stdin_thread.join(timeout=0.5)
                out_thread.join(timeout=1.0)
                err_thread.join(timeout=1.0)
                stall_msg = (
                    f"idle_stall_timeout: no stdout/stderr output for {eff_idle}s"
                )
                if log_stream is not None:
                    log_stream.write_chunk("stderr", f"{stall_msg}\n")
                return (124, "".join(out_chunks), stall_msg)
            time.sleep(poll_step)

        if stdin_thread is not None:
            stdin_thread.join(timeout=1.0)
        out_thread.join(timeout=2.0)
        err_thread.join(timeout=2.0)
        return int(proc.returncode or 0), "".join(out_chunks), "".join(err_chunks)
    except subprocess.TimeoutExpired:
        _terminate_process_group(proc)
        if stdin_thread is not None:
            stdin_thread.join(timeout=0.5)
        out_thread.join(timeout=1.0)
        err_thread.join(timeout=1.0)
        timeout_msg = f"Process timeout: execution timed out after {timeout_seconds}s"
        if log_stream is not None:
            log_stream.write_chunk("stderr", f"{timeout_msg}\n")
        return (124, "", timeout_msg)
    finally:
        active_proc_holder[0] = None


def _run_with_heartbeat(
    *,
    owner_id: str | None,
    real_home: Path | str | None,
    heartbeat_seconds: float,
    fn: Callable[[], tuple[int, str, str]],
) -> tuple[int, str, str]:
    if owner_id is None:
        return fn()
    stop_event = threading.Event()
    interval = max(0.05, float(heartbeat_seconds))

    def _loop() -> None:
        while not stop_event.wait(timeout=interval):
            with contextlib.suppress(Exception):
                _pool.heartbeat(owner_id, real_home=real_home)

    hb_thread = threading.Thread(target=_loop, daemon=True)
    hb_thread.start()
    try:
        return fn()
    finally:
        stop_event.set()
        hb_thread.join(timeout=2.0)


def _format_busy_pool_report(
    status: Mapping[str, Any],
    *,
    skipped: Mapping[str, str],
    wait_seconds: float,
) -> list[str]:
    wait_display = (
        int(wait_seconds)
        if isinstance(wait_seconds, (int, float)) and float(wait_seconds).is_integer()
        else wait_seconds
    )
    lines = [
        f"Stopped: agy profile pool is busy (stayed in use for {wait_display} seconds)."
    ]
    resident_profiles = [
        profile for profile, why in skipped.items() if why == "resident_process"
    ]
    for p_name in resident_profiles:
        lines.append(
            f"- {p_name} is held by a resident agy process (antigravity_homes/{p_name}/)"
        )
    leased_count = 0
    for entry in status.get("profiles") or []:
        p_name = str(entry.get("profile") or "")
        for holder in entry.get("leased_by") or []:
            leased_count += 1
            epic = str(holder.get("epic") or "unknown")
            task = str(holder.get("task") or "unknown")
            slot = holder.get("slot")
            slot_str = str(slot) if slot is not None else "?"
            lines.append(f"- {p_name} is held by {epic}/{task}/slot {slot_str}")
    if not resident_profiles and leased_count == 0:
        lines.append("- one or more pool profiles are currently busy")
    lines.append("Options:")
    lines.append(
        "- wait for the active profile to finish, or retry dispatch with --wait <seconds>"
    )
    if resident_profiles:
        target_pat = (
            f"antigravity_homes/{resident_profiles[0]}/"
            if len(resident_profiles) == 1
            else "antigravity_homes/<profile>/"
        )
        lines.append(
            f"- free the profile by closing its resident agy session (or `pkill -f '{target_pat}'`)"
        )
    if leased_count > 0 or not resident_profiles:
        lines.append(
            '- or run "/d3nexus:dev-config profiles release <name> --force" once stale'
        )
    return lines


def _build_no_profile_report(
    cwd: Path,
    binding: PersonaBinding,
    *,
    real_home: Path | str | None,
    host_profile: str | None,
    wait_seconds: float,
    which: Callable[[str], str | None],
    now: datetime | None,
    acq: Any | None = None,
) -> list[str]:
    status = _pool.pool_status(real_home=real_home, now=now, host_profile=host_profile)
    status["wait_seconds"] = wait_seconds
    acq_reason = getattr(acq, "reason", None) if acq is not None else None
    skipped = getattr(acq, "skipped", None) if acq is not None else None
    skipped_map = dict(skipped) if isinstance(skipped, Mapping) else {}
    if acq_reason == "pool_busy" and (
        status.get("state") != "busy"
        or any(why == "resident_process" for why in skipped_map.values())
    ):
        return _format_busy_pool_report(
            status,
            skipped=skipped_map,
            wait_seconds=wait_seconds,
        )
    cfg = _pc.load_persona_config(cwd, real_home=real_home)
    prog_binding = (
        binding
        if binding.persona == "programmer"
        else _pc.resolve_persona("programmer", cwd, real_home=real_home)
    )
    return list(
        _pool.exhaustion_report(
            status,
            catalogue=cfg["models"],
            programmer_binding=prog_binding,
            which=which,
            wait_seconds=wait_seconds,
        )
    )


def _install_worker_sigterm_handler(
    holder: list[subprocess.Popen[str] | None],
) -> tuple[bool, Any]:
    """On the main thread, make SIGTERM kill the worker in `holder` (its process group) and exit 128+signum.

    Returns (installed, previous_handler); the caller restores `previous_handler` when installed.
    """
    if threading.current_thread() is not threading.main_thread():
        return False, None

    def _handle_sigterm(signum: int, _frame: FrameType | None) -> None:
        proc_ref = holder[0]
        if proc_ref is not None and proc_ref.poll() is None:
            with contextlib.suppress(ProcessLookupError, OSError):
                os.killpg(proc_ref.pid, signal.SIGTERM)
            with contextlib.suppress(OSError):
                proc_ref.terminate()
        raise SystemExit(128 + signum)

    previous = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, _handle_sigterm)
    return True, previous


def _dispatch_direct_non_pool(
    binding: PersonaBinding,
    mode: str,
    *,
    prompt_text: str,
    cwd_path: Path,
    log_path: Path,
    extra_env: Mapping[str, str] | None,
    extra_agy_args: list[str],
    profile_label: str | None,
    launcher: Callable[..., Any] | None,
    timeout_seconds: float | None = None,
    idle_timeout_seconds: float | None = None,
    real_home: Path | str | None = None,
) -> DispatchResult:
    headless_flags = (
        _pc.resolve_headless_flags(
            binding.cli, _project_root_of(cwd_path), real_home=real_home
        )
        if binding.cli == "claude"
        else None
    )
    base_argv = _pc.build_dispatch_argv(binding, mode, headless_flags=headless_flags)
    argv = [*base_argv, *extra_agy_args] if binding.cli == "agy" else base_argv
    base_env = dict(os.environ)
    if extra_env:
        base_env.update(extra_env)
    base_env = _isolate_launch_env(cwd_path, base_env)
    launch_env = _pc.build_dispatch_env(argv, base_env)
    launch_env = _apply_headless_cli_env_defaults(launch_env)
    launch_env["D3NEXUS_HEADLESS"] = "1"
    launch_env.setdefault("D3NEXUS_KIT", str(_KIT_ROOT))

    holder: list[subprocess.Popen[str] | None] = [None]
    installed_sigterm, prev_sigterm = _install_worker_sigterm_handler(holder)
    with _open_attempt_log(
        log_path,
        first_attempt=True,
        profile_label=profile_label or binding.cli,
        launch_mode="direct",
    ) as log_stream:
        try:
            rc, out, err = _execute_launch(
                argv,
                cwd=cwd_path,
                env=launch_env,
                stdin_text=prompt_text,
                profile=profile_label,
                via_ag_run=False,
                launcher=launcher,
                active_proc_holder=holder,
                timeout_seconds=timeout_seconds,
                idle_timeout_seconds=idle_timeout_seconds,
                log_stream=log_stream,
            )
        finally:
            if installed_sigterm:
                signal.signal(signal.SIGTERM, prev_sigterm)
        failure_kind = _pc.classify_dispatch_failure(rc, out, err)
        is_idle_stall = rc == 124 and err.startswith("idle_stall_timeout:")
        log_stream.finish(
            exit_code=rc,
            quota_exhausted=(
                failure_kind == "model_unavailable" and _is_quota_stderr(err)
            ),
            idle_stall=is_idle_stall,
        )
    if rc == 0:
        return DispatchResult(
            status="ok",
            profile_used=profile_label,
            attempts=1,
            exit_code=0,
            reason=None,
            report=[],
        )
    status = (
        "model_unavailable" if failure_kind == "model_unavailable" else "task_failure"
    )
    is_timeout = (
        status == "task_failure" and rc == 124 and err.startswith("Process timeout:")
    )
    is_stall = (
        status == "task_failure" and rc == 124 and err.startswith("idle_stall_timeout:")
    )
    reason = (
        "model_unavailable"
        if status == "model_unavailable"
        else ("idle_stall_timeout" if is_stall else ("timeout" if is_timeout else None))
    )
    return DispatchResult(
        status=status,
        profile_used=profile_label,
        attempts=1,
        exit_code=rc,
        reason=reason,
        report=[err] if (is_timeout or is_stall) else [],
    )


def _run_single_attempt(
    *,
    profile: str,
    via_ag_run: bool,
    owner_id: str,
    attempt_num: int,
    agy_args: list[str],
    prompt_text: str,
    cwd_path: Path,
    log_path: Path,
    resolved_real_home: Path,
    extra_env: Mapping[str, str] | None,
    heartbeat_seconds: float,
    preflight_passed: bool,
    preflight: Callable[[], int | bool] | None,
    launcher: Callable[..., Any] | None,
    now: datetime | None,
    timeout_seconds: float | None = None,
    idle_timeout_seconds: float | None = None,
) -> tuple[DispatchResult | None, int, bool]:
    """Execute one leased attempt and return (result_or_none_to_rotate, exit_code, preflight_ok)."""
    active_proc: list[subprocess.Popen[str] | None] = [None]
    installed_sigterm, prev_sigterm = _install_worker_sigterm_handler(active_proc)

    try:
        launch_env = dict(os.environ)
        if extra_env:
            launch_env.update(extra_env)
        launch_env = _isolate_launch_env(cwd_path, launch_env)
        launch_env = _apply_headless_cli_env_defaults(launch_env)
        launch_env["D3NEXUS_HEADLESS"] = "1"
        launch_env.setdefault("D3NEXUS_KIT", str(_KIT_ROOT))
        if via_ag_run:
            launch_env["REAL_HOME"] = str(resolved_real_home)
            if not preflight_passed:
                pf_ok, pf_rc = _run_preflight(launch_env, preflight)
                if not pf_ok:
                    return (
                        DispatchResult(
                            status="preflight_failed",
                            profile_used=None,
                            attempts=attempt_num - 1,
                            exit_code=pf_rc or 1,
                            reason="preflight_failed",
                            report=[
                                "Preflight failed: zsh -ic missing _ag_link_ok, _ag_rel_link, or ag_run."
                            ],
                        ),
                        pf_rc or 1,
                        False,
                    )
                preflight_passed = True
            argv = ["zsh", "-ic", 'ag_run "$0" cli "$@"', profile, *agy_args]
            launch_mode = "ag_run"
        else:
            argv = ["agy", *agy_args]
            launch_mode = "direct"

        before_snap = _git_snapshot(cwd_path, ignore_log=log_path)
        with _open_attempt_log(
            log_path,
            first_attempt=(attempt_num == 1),
            profile_label=profile,
            launch_mode=launch_mode,
        ) as log_stream:
            rc, out, err = _run_with_heartbeat(
                owner_id=owner_id,
                real_home=resolved_real_home,
                heartbeat_seconds=heartbeat_seconds,
                fn=lambda: _execute_launch(
                    argv,
                    cwd=cwd_path,
                    env=launch_env,
                    stdin_text=prompt_text,
                    profile=profile,
                    via_ag_run=via_ag_run,
                    launcher=launcher,
                    active_proc_holder=active_proc,
                    timeout_seconds=timeout_seconds,
                    idle_timeout_seconds=idle_timeout_seconds,
                    log_stream=log_stream,
                ),
            )
            failure_kind = _pc.classify_dispatch_failure(rc, out, err)
            is_quota = failure_kind == "model_unavailable" and _is_quota_stderr(err)
            is_idle_stall = rc == 124 and err.startswith("idle_stall_timeout:")
            after_snap = (
                _git_snapshot(cwd_path, ignore_log=log_path) if is_quota else None
            )
            log_stream.finish(
                exit_code=rc, quota_exhausted=is_quota, idle_stall=is_idle_stall
            )

        if rc == 0:
            return (
                DispatchResult(
                    status="ok",
                    profile_used=profile,
                    attempts=attempt_num,
                    exit_code=0,
                    reason=None,
                    report=[],
                ),
                0,
                preflight_passed,
            )

        if failure_kind != "model_unavailable":
            is_timeout = rc == 124 and err.startswith("Process timeout:")
            is_stall = rc == 124 and err.startswith("idle_stall_timeout:")
            return (
                DispatchResult(
                    status="task_failure",
                    profile_used=profile,
                    attempts=attempt_num,
                    exit_code=rc,
                    reason="idle_stall_timeout"
                    if is_stall
                    else ("timeout" if is_timeout else None),
                    report=[err] if (is_timeout or is_stall) else [],
                ),
                rc,
                preflight_passed,
            )

        if not is_quota:
            return (
                DispatchResult(
                    status="model_unavailable",
                    profile_used=profile,
                    attempts=attempt_num,
                    exit_code=rc,
                    reason="model_unavailable",
                    report=[],
                ),
                rc,
                preflight_passed,
            )

        _pool.mark_exhausted(
            profile,
            reason="5h",
            real_home=resolved_real_home,
            now=now,
        )
        work_started = (
            before_snap is None or after_snap is None or before_snap != after_snap
        )
        if work_started:
            return (
                DispatchResult(
                    status="quota_midrun",
                    profile_used=profile,
                    attempts=attempt_num,
                    exit_code=rc,
                    reason="quota_midrun",
                    report=[],
                ),
                rc,
                preflight_passed,
            )
        return None, rc, preflight_passed
    finally:
        if installed_sigterm:
            signal.signal(signal.SIGTERM, prev_sigterm)
        _pool.release(owner_id, real_home=resolved_real_home, now=now)


def _record_dispatch(
    binding: PersonaBinding,
    mode: str,
    kwargs: Mapping[str, Any],
    started: datetime,
    result: DispatchResult,
) -> None:
    """Append one ledger record for a dispatch whose owner names an epic; best-effort, never raises."""
    owner = kwargs.get("owner")
    if not isinstance(owner, Mapping):
        return
    epic = owner.get("epic")
    if not isinstance(epic, str) or not epic:
        return
    try:
        cwd = Path(kwargs["cwd"]).resolve()
        _state_envelope.append_dispatch_record(
            cwd,
            epic,
            {
                "ts_start": started.isoformat(),
                "ts_end": datetime.now(timezone.utc).isoformat(),
                "epic": epic,
                "task": owner.get("task"),
                "slot": owner.get("slot"),
                "persona": binding.persona,
                "cli": binding.cli,
                "mode": mode,
                "cwd": str(cwd),
                "status": result.status,
                "exit_code": result.exit_code,
            },
        )
    except Exception:  # telemetry must never change a dispatch result
        return


def _ledgered(func: Callable[..., DispatchResult]) -> Callable[..., DispatchResult]:
    """Record every dispatch that returns through `func` in its epic's dispatch ledger."""

    @functools.wraps(func)
    def wrapper(binding: PersonaBinding, mode: str, **kwargs: Any) -> DispatchResult:
        started = datetime.now(timezone.utc)
        result = func(binding, mode, **kwargs)
        _record_dispatch(binding, mode, kwargs, started, result)
        return result

    return wrapper


@_ledgered
def run_on_pool(
    binding: PersonaBinding,
    mode: str,
    *,
    prompt_file: Path | str,
    cwd: Path | str,
    log: Path | str,
    owner: Mapping[str, Any] | str,
    real_home: Path | str | None = None,
    extra_env: Mapping[str, str] | None = None,
    wait_seconds: float = 0,
    poll_seconds: float = 15,
    host_profile: str | None | object = _AUTO_HOST,
    thresholds: Mapping[str, float] | None = None,
    launcher: Callable[..., Any] | None = None,
    fetcher: Callable[[str], Mapping[str, Any]] | None = None,
    resident_probe: Callable[[str], bool] | None = None,
    preflight: Callable[[], int | bool] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    now: datetime | None = None,
    timeout_seconds: float | None = None,
    idle_timeout_seconds: float | None = None,
) -> DispatchResult:
    """Acquire an agy profile lease, run preflight/launch with heartbeat, and rotate on clean quota errors."""
    prompt_path = Path(prompt_file)
    prompt_text = prompt_path.read_text(encoding="utf-8")
    cwd_path = Path(cwd)
    log_path = Path(log)

    if binding.cli != "agy":
        if fetcher is not None and binding.cli in ("claude", "codex", "kiro"):
            non_agy_thresholds = (
                dict(thresholds)
                if thresholds is not None
                else _load_thresholds(cwd_path, real_home=_pc.get_real_home(real_home))
            )
            try:
                q_payload = dict(fetcher(binding.cli) or {})
            except Exception:
                q_payload = {}
            if (
                q_payload
                and "error" not in q_payload
                and q_payload.get("success") is not False
            ):
                q_status = str(q_payload.get("status") or "")
                if binding.cli in ("claude", "codex"):
                    g5h = q_payload.get("gemini5h")
                    g7d = q_payload.get("geminiWeekly")
                    raw_5h = g5h.get("fraction") if isinstance(g5h, Mapping) else None
                    raw_7d = g7d.get("fraction") if isinstance(g7d, Mapping) else None
                    frac_5h = (
                        float(raw_5h)
                        if raw_5h is not None
                        else (1.0 if q_status == "IDLE" else 0.0)
                    )
                    ok_q = (
                        q_status in ("ACTIVE", "IDLE")
                        and frac_5h
                        >= float(non_agy_thresholds.get("5h_min_fraction", 0.15))
                        and (
                            raw_7d is None
                            or float(raw_7d)
                            > float(non_agy_thresholds.get("7d_min_fraction", 0.02))
                        )
                    )
                else:
                    cp = q_payload.get("creditsPool") or q_payload.get("gemini5h") or {}
                    frac_k = (
                        float(cp.get("fraction", 0.0))
                        if isinstance(cp, Mapping) and cp.get("fraction") is not None
                        else 0.0
                    )
                    rem_k = (
                        float(cp.get("remaining", frac_k * 1000.0))
                        if isinstance(cp, Mapping) and cp.get("remaining") is not None
                        else frac_k * 1000.0
                    )
                    ok_q = (
                        q_status.startswith("ACTIVE")
                        and frac_k
                        >= float(non_agy_thresholds.get("kiro_min_fraction", 0.03))
                        and rem_k
                        >= float(non_agy_thresholds.get("kiro_min_credits", 15.0))
                    )
                if not ok_q:
                    return DispatchResult(
                        status="no_profile",
                        profile_used=None,
                        attempts=0,
                        exit_code=2,
                        reason="quota_exhausted",
                        report=[
                            f"Stopped: {binding.cli} quota below threshold (status={q_status or 'UNKNOWN'})."
                        ],
                    )
        return _dispatch_direct_non_pool(
            binding,
            mode,
            prompt_text=prompt_text,
            cwd_path=cwd_path,
            log_path=log_path,
            extra_env=extra_env,
            extra_agy_args=[],
            profile_label=None,
            launcher=launcher,
            timeout_seconds=timeout_seconds,
            idle_timeout_seconds=idle_timeout_seconds,
            real_home=real_home,
        )

    resolved_real_home = _pc.get_real_home(real_home)
    pool_cfg = _pool.load_pool_config(real_home=resolved_real_home)
    resolved_host: str | None = (
        _pool.detect_host_profile() if host_profile is _AUTO_HOST else host_profile  # type: ignore[assignment]
    )

    extra_agy_args = list(pool_cfg["agy_extra_args"])
    if not pool_cfg["pool"]:
        return _dispatch_direct_non_pool(
            binding,
            mode,
            prompt_text=prompt_text,
            cwd_path=cwd_path,
            log_path=log_path,
            extra_env=extra_env,
            extra_agy_args=extra_agy_args,
            profile_label=resolved_host,
            launcher=launcher,
            timeout_seconds=timeout_seconds,
            idle_timeout_seconds=idle_timeout_seconds,
            real_home=real_home,
        )

    active_thresholds = (
        dict(thresholds)
        if thresholds is not None
        else _load_thresholds(cwd_path, real_home=resolved_real_home)
    )
    agy_args = [*_pc.build_dispatch_argv(binding, mode)[1:], *extra_agy_args]
    heartbeat_seconds = float(pool_cfg["heartbeat_seconds"])
    quota_pool = _pc.quota_pool_for(binding)

    attempts = 0
    last_rc = 2
    preflight_passed = False
    tried_profiles: set[str] = set()

    while True:
        acq = _pool.acquire(
            owner,
            real_home=resolved_real_home,
            host_profile=resolved_host,
            quota_pool=quota_pool,
            thresholds=active_thresholds,
            fetcher=fetcher,
            resident_probe=resident_probe,
            wait_seconds=wait_seconds if attempts == 0 else 0,
            poll_seconds=poll_seconds,
            now=now,
        )
        if acq.profile is None:
            report = _build_no_profile_report(
                cwd_path,
                binding,
                real_home=resolved_real_home,
                host_profile=resolved_host,
                wait_seconds=wait_seconds,
                which=which,
                now=now,
                acq=acq,
            )
            return DispatchResult(
                status="no_profile",
                profile_used=None,
                attempts=attempts,
                exit_code=last_rc if attempts > 0 else 2,
                reason=acq.reason,
                report=report,
            )

        profile = acq.profile
        if profile in tried_profiles:
            _pool.release(acq.owner_id, real_home=resolved_real_home, now=now)
            report = _build_no_profile_report(
                cwd_path,
                binding,
                real_home=resolved_real_home,
                host_profile=resolved_host,
                wait_seconds=wait_seconds,
                which=which,
                now=now,
            )
            return DispatchResult(
                status="no_profile",
                profile_used=None,
                attempts=attempts,
                exit_code=last_rc if attempts > 0 else 2,
                reason="pool_exhausted",
                report=report,
            )

        attempts += 1
        tried_profiles.add(profile)
        outcome, rc, preflight_passed = _run_single_attempt(
            profile=profile,
            via_ag_run=acq.via_ag_run,
            owner_id=acq.owner_id,
            attempt_num=attempts,
            agy_args=agy_args,
            prompt_text=prompt_text,
            cwd_path=cwd_path,
            log_path=log_path,
            resolved_real_home=resolved_real_home,
            extra_env=extra_env,
            heartbeat_seconds=heartbeat_seconds,
            preflight_passed=preflight_passed,
            preflight=preflight,
            launcher=launcher,
            now=now,
            timeout_seconds=timeout_seconds,
            idle_timeout_seconds=idle_timeout_seconds,
        )
        last_rc = rc
        if outcome is not None:
            if outcome.status == "preflight_failed":
                return DispatchResult(
                    status=outcome.status,
                    profile_used=outcome.profile_used,
                    attempts=attempts - 1,
                    exit_code=outcome.exit_code,
                    reason=outcome.reason,
                    report=outcome.report,
                )
            return outcome
