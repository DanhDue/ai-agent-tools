#!/usr/bin/env python3
"""Pooled agy dispatch with preflight check, heartbeat, quota rotation, and git-work guard."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
import contextlib
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import fcntl
import functools
import importlib.util
import json
import math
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
_da = _load_module_by_path("_dispatch_answer", _SCRIPTS_DIR / "_dispatch_answer.py")
_wr = _load_module_by_path("_worker_records", _SCRIPTS_DIR / "_worker_records.py")
_box = _load_module_by_path("reviewer_sandbox", _SCRIPTS_DIR / "reviewer_sandbox.py")
_exposure = _load_module_by_path(
    "check_exposure", _SCRIPTS_DIR / "check_exposure.py", extra_sys_path=_SCRIPTS_DIR
)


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


_AUTH_LOGIN_HINTS: dict[str, str] = {
    "claude": "claude auth login",
    "codex": "codex login",
    "kiro": "kiro-cli login",
    "agy": "agy auth",
}


def _auth_expired_reason(cli: str) -> str:
    """Return an actionable auth_expired reason with a CLI login command hint."""
    hint = _AUTH_LOGIN_HINTS.get(cli, f"{cli} auth")
    return f"auth_expired: run `{hint}` to refresh CLI login"


def _apply_headless_cli_env_defaults(env: Mapping[str, str]) -> dict[str, str]:
    """Fill unset/blank headless pager and Flutter analytics vars unless opted out, and disable Claude auto-memory."""
    out = dict(env)
    pager_disabled = (out.get("D3NEXUS_PAGER_GUARD") or "").strip() == "0"
    for key, value in _HEADLESS_CLI_ENV_DEFAULTS:
        if pager_disabled and key != "FLUTTER_SUPPRESS_ANALYTICS":
            continue
        if not (out.get(key) or "").strip():
            out[key] = value
    out["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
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
        return inject_worktree_kit_env(_apply_headless_cli_env_defaults(env), cwd_path)
    isolated: dict[str, str] = ws.build_command_python_env(cwd_path, env)[0]
    limited: dict[str, str] = ws.build_toolchain_env(isolated)
    tokened: dict[str, str] = ws.apply_worktree_tokens(limited, cwd_path)
    return inject_worktree_kit_env(_apply_headless_cli_env_defaults(tokened), cwd_path)


_AUTO_HOST = object()

DEFAULT_DIRECT_AGY_SERIAL_WAIT_SECONDS: float = 1800.0
_DIRECT_AGY_LOCK_POLL_SECONDS: float = 0.2
DEFAULT_LIVENESS_POLL_INTERVAL_SECONDS: float = 5.0
DEFAULT_DISK_WATCHDOG_INTERVAL_SECONDS: float = 2.0
# Consecutive failed free-disk measurements that end a running worker; the first is only logged.
DISK_CHECK_FAILURE_LIMIT: int = 2
MAX_LIVENESS_STAT_FILES: int = 4000
LIVENESS_EXCLUDED_NAMES: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "build",
        "target",
        ".worktrees",
        ".vscode",
        ".idea",
        ".DS_Store",
        "dist",
        "coverage",
        ".dart_tool",
        ".gradle",
        ".next",
        ".astro",
        ".sqlx",
        "Pods",
    }
)
_PATTERN_KILL_RE: re.Pattern[str] = re.compile(
    r"\b(?:pkill|killall)\b|\bps\b[^\n]*\|[^\n]*(?:xargs\s+)?kill\b",
    re.IGNORECASE,
)
_SIGNAL_EXIT_CODES: frozenset[int] = frozenset({137, 143, -9, -15})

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
    queued_seconds: float = 0.0
    exec_intervals: tuple[tuple[str, str], ...] = ()
    scope: str | None = None
    scope_note: str | None = None
    review: dict[str, Any] | None = None


def _is_quota_stderr(stderr: str) -> bool:
    return any(pattern.search(stderr) for pattern in _QUOTA_STDERR_PATTERNS)


def _judge_answer(
    out: str, err: str, *, require_json: bool, teardown_warnings: list[str]
) -> tuple[str, str | None, list[str]]:
    """`(status, reason, report)` of a run that exited 0: `ok`, unless the answer is blank or lacks the JSON that was asked for."""
    status, reason = _da.classify_answer(out, err, require_json=require_json)
    if reason is None:
        return status, None, list(teardown_warnings)
    if reason == "permission_denied":
        # The refusal line is the one line of either stream that explains it.
        quoted = out if _da.refusal_line(out) else _da.refusal_line(err)
    else:
        quoted = err  # the reply itself is in the log
    report = _da.failure_report(status, reason, quoted)
    return status, reason, [*report, *teardown_warnings]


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
        self._lock = threading.RLock()
        self._fh: Any = None
        self._at_line_start = True
        self._last_stream = ""
        self._pending: dict[str, str] = {}
        self._profile_re: re.Pattern[str] | None = _exposure.profile_pattern()

    def _redact(self, text: str) -> str:
        if self._profile_re is None or not text:
            return text
        return self._profile_re.sub("<profile>", text)

    def _flush_pending_locked(self) -> None:
        if self._fh is None:
            return
        for sid, partial in list(self._pending.items()):
            if not partial:
                continue
            if not self._at_line_start and self._last_stream != sid:
                self._fh.write("\n")
            self._fh.write(self._redact(partial))
            if not partial.endswith("\n"):
                self._fh.write("\n")
            self._at_line_start = True
            self._last_stream = sid
        self._pending.clear()

    def open_file(self) -> None:
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(  # noqa: SIM115
            self._log_path, self._mode, encoding="utf-8", buffering=1
        )
        self._fh.write(
            self._redact(
                f"dispatch-profile: {self._profile_label} ({self._launch_mode})\n"
            )
        )
        self._fh.flush()
        self._at_line_start = True

    def fileno(self) -> int | None:
        return self._fh.fileno() if self._fh is not None else None

    def write_chunk(self, stream_id: str, text: str) -> None:
        if not text or self._fh is None:
            return
        with self._lock:
            buffered = self._pending.get(stream_id, "") + text
            if "\n" not in buffered:
                self._pending[stream_id] = buffered
                return
            cut = buffered.rfind("\n") + 1
            complete = buffered[:cut]
            remainder = buffered[cut:]
            if remainder:
                self._pending[stream_id] = remainder
            else:
                self._pending.pop(stream_id, None)
            if not self._at_line_start and self._last_stream != stream_id:
                self._fh.write("\n")
            self._fh.write(self._redact(complete))
            self._fh.flush()
            self._at_line_start = True
            self._last_stream = stream_id

    def finish(
        self,
        *,
        exit_code: int,
        quota_exhausted: bool,
        idle_stall: bool = False,
        low_disk: bool = False,
    ) -> None:
        if self._fh is None:
            return
        with self._lock:
            self._flush_pending_locked()
            if not self._at_line_start:
                self._fh.write("\n")
            self._fh.write(self._redact(f"agy-profile={self._profile_label}\n"))
            if quota_exhausted:
                self._fh.write("agy-quota-exhausted=1\n")
            if idle_stall:
                self._fh.write("agy-idle-stall-timeout=1\n")
            if low_disk:
                self._fh.write("agy-low-disk-abort=1\n")
            self._fh.write(f"agy-exit={exit_code}\n")
            self._fh.flush()
            self._at_line_start = True

    def close(self) -> None:
        with self._lock:
            if self._fh is not None:
                with contextlib.suppress(OSError):
                    self._flush_pending_locked()
                    self._fh.flush()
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
            [
                "zsh",
                "-ic",
                "setopt NO_MONITOR; typeset -f _ag_link_ok _ag_rel_link ag_run >/dev/null",
            ],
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


def _pid_is_alive(pid: int) -> bool:
    if pid <= 1:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _resolve_min_free_disk_gb(
    min_free_disk_gb: float | None,
    env: Mapping[str, str] | None = None,
) -> float | None:
    """Resolve effective free-disk floor in GiB (None or <=0 disables)."""
    if min_free_disk_gb is not None:
        val = float(min_free_disk_gb)
        return val if math.isfinite(val) and val > 0 else None
    raw_env = (
        (env if env is not None else os.environ)
        .get("D3NEXUS_DISPATCH_MIN_FREE_DISK_GB", "")
        .strip()
    )
    if not raw_env:
        return None
    try:
        parsed = float(raw_env)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) and parsed > 0 else None


def _check_free_disk_gb(path: Path, floor_gb: float) -> tuple[bool, float]:
    """Return `(is_above_floor, free_gb)` for the filesystem holding `path`; raise `OSError` when unmeasurable."""
    free_gb = shutil.disk_usage(path).free / float(1024**3)
    return free_gb >= floor_gb, free_gb


def _disk_check_failed_message(path: Path, floor_gb: float, exc: OSError) -> str:
    return (
        f"disk_check_failed: cannot measure free disk at {path} for floor "
        f"{floor_gb:.2f} GiB: {exc} (agy-low-disk-abort=1)"
    )


def _write_preflight_low_disk_log(
    log_path: Path,
    *,
    profile_label: str,
    message: str,
) -> None:
    with contextlib.suppress(OSError):
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(
            f"dispatch-profile: {profile_label} (preflight)\n"
            f"{message}\n"
            f"agy-profile={profile_label}\n"
            "agy-low-disk-abort=1\n"
            "agy-exit=1\n",
            encoding="utf-8",
        )


def _detect_self_kill_suspected(
    rc: int,
    *,
    out: str,
    err: str,
    log_path: Path | None,
    supervisor_aborted: bool,
) -> bool:
    """Return True on non-supervisor 137/143/-9/-15 exits with pattern-kill evidence."""
    if supervisor_aborted or rc not in _SIGNAL_EXIT_CODES:
        return False
    if _PATTERN_KILL_RE.search(out) or _PATTERN_KILL_RE.search(err):
        return True
    if log_path is not None:
        try:
            with log_path.open("rb") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                fh.seek(max(0, size - 32768))
                tail = fh.read().decode("utf-8", errors="replace")
            if _PATTERN_KILL_RE.search(tail):
                return True
        except OSError:
            pass
    return False


def _self_kill_guidance(rc: int) -> str:
    return (
        f"self_kill_suspected: worker exited with signal code {rc} after invoking a "
        "pattern-kill (pkill/killall/ps|kill). Use `timeout <s> <cmd>` or target an "
        "exact `$!` PID instead of pattern-kills."
    )


def _format_tree_cleanup_warning(term_res: Any) -> str | None:
    if term_res is None:
        return None
    discovery_ok = bool(getattr(term_res, "discovery_ok", True))
    raw_surviving = getattr(term_res, "surviving_pids", None)
    surviving: frozenset[int] = (
        frozenset(int(p) for p in raw_surviving) if raw_surviving else frozenset()
    )
    if discovery_ok and not surviving:
        return None
    used_fallback = bool(getattr(term_res, "used_pgid_fallback", False))
    return (
        f"process_tree_discovery_incomplete: fallback={used_fallback} "
        f"surviving={sorted(surviving)}"
    )


def _command_preview(proc: subprocess.Popen[str]) -> str:
    raw_args = getattr(proc, "args", "")
    return (
        " ".join(str(x) for x in raw_args)
        if isinstance(raw_args, (list, tuple))
        else str(raw_args or "")
    )


def _terminate_process_group(
    proc: subprocess.Popen[str],
    *,
    grace_seconds: float = 1.0,
    log_stream: _AttemptLogStream | None = None,
    warnings_sink: list[str] | None = None,
) -> Any:
    """Reap `proc` and its entire descendant tree via `_process_safety.terminate_process_tree`."""
    cmd_preview = _command_preview(proc)
    term_res = _ps.terminate_process_tree(
        proc.pid,
        grace_seconds=grace_seconds,
        root_command=cmd_preview,
    )
    warning = _format_tree_cleanup_warning(term_res)
    if warning is not None:
        if log_stream is not None:
            log_stream.write_chunk("stderr", f"{warning}\n")
        if warnings_sink is not None:
            warnings_sink.append(warning)
    # poll() never blocks on the Popen wait lock, which an interrupted wait() holds when
    # this runs from the SIGTERM/SIGHUP handler; wait(timeout) blocks on it from Python 3.15.
    reap_deadline = time.monotonic() + 0.5
    with contextlib.suppress(Exception):
        while proc.poll() is None and time.monotonic() < reap_deadline:
            time.sleep(0.02)
    return term_res


_SUPERVISED_SIGNAL_NAMES: tuple[str, ...] = ("SIGTERM", "SIGHUP", "SIGINT")
# Longest wait for a pool thread's Popen() to return before its tree is ended.
_SPAWN_SETTLE_SECONDS: float = 2.0
# Longest wait in release() for the handler to finish a tree; above terminate_process_tree's 1.5 s.
_TEARDOWN_WAIT_SECONDS: float = 2.0
_SUPERVISOR_POLL_SECONDS: float = 0.02


class WorkerSpawnRefused(RuntimeError):
    """A worker was not started, or was ended as it started, because this process is stopping."""


def _stop_note(signum: int | None) -> str:
    name = signal.Signals(signum).name if signum is not None else "a signal"
    return f"dispatch cancelled: stopping on {name}"


@dataclass(eq=False)
class _SupervisedWorker:
    """One worker tree registered with `_SUPERVISOR`; `holder[0]` is its Popen once started."""

    holder: list[subprocess.Popen[str] | None]
    owner_ident: int
    log_stream: _AttemptLogStream | None = None
    log_fd: int | None = None
    warnings_sink: list[str] | None = None
    raises_system_exit: bool = False
    auto: bool = False
    spawning: bool = False
    claimed: bool = False
    finished: bool = False


class _WorkerSupervisor:
    """Main-thread owner of SIGTERM, SIGHUP and SIGINT for every worker tree this process starts.

    Python runs signal handlers only on the main thread, so dispatches on worker threads
    register here instead. A worker is registered before its fork and released after its tree
    is gone, so a lease or lock freed after `release()` never outlives the tree. The handler
    only signals trees by PID and writes with `os.write`: it never waits on a Popen, takes a
    lock, or touches a buffered file that an interrupted frame or a worker thread may hold.
    """

    def __init__(self) -> None:
        # add/discard are atomic under the GIL
        self._workers: set[_SupervisedWorker] = set()
        self._depth = 0  # main thread only
        self._previous: dict[int, Any] = {}  # main thread only
        self.stop_signum: int | None = None
        self.teardown_done = False

    def install(self) -> bool:
        if threading.current_thread() is not threading.main_thread():
            return False
        if self._depth == 0:
            handler = self._on_signal  # one bound object, so every signal shares it
            for name in _SUPERVISED_SIGNAL_NAMES:
                sig = getattr(signal, name, None)
                if sig is None:
                    continue
                current = signal.getsignal(sig)
                # nohup or a background job: keep it ignored
                if current is signal.SIG_IGN:
                    continue
                self._previous[sig] = signal.SIG_DFL if current is None else current
                signal.signal(sig, handler)
        self._depth += 1
        return True

    def uninstall(self) -> None:
        if self._depth == 0:
            return
        self._depth -= 1
        if self._depth:
            return
        for sig, previous in self._previous.items():
            signal.signal(sig, previous)
        self._previous.clear()
        self.stop_signum = None
        self.teardown_done = False

    def register(
        self,
        holder: list[subprocess.Popen[str] | None],
        *,
        log_stream: _AttemptLogStream | None = None,
        warnings_sink: list[str] | None = None,
        raises_system_exit: bool = False,
        auto: bool = False,
    ) -> _SupervisedWorker:
        self._prune_reaped()
        worker = _SupervisedWorker(
            holder=holder,
            owner_ident=threading.get_ident(),
            log_stream=log_stream,
            log_fd=log_stream.fileno() if log_stream is not None else None,
            warnings_sink=warnings_sink,
            raises_system_exit=raises_system_exit,
            auto=auto,
            spawning=auto,  # an auto registration comes from spawn(), which is about to fork
        )
        self._workers.add(worker)
        return worker

    def release(self, worker: _SupervisedWorker) -> None:
        """Unregister `worker` once a handler teardown of its tree, if one started, has finished."""
        deadline = time.monotonic() + _TEARDOWN_WAIT_SECONDS
        while worker.claimed and not worker.finished and time.monotonic() < deadline:
            time.sleep(_SUPERVISOR_POLL_SECONDS)
        self._workers.discard(worker)

    def spawn(
        self,
        factory: Callable[[], subprocess.Popen[str]],
        holder: list[subprocess.Popen[str] | None],
    ) -> tuple[subprocess.Popen[str], _SupervisedWorker]:
        """Start `factory()` as `holder`'s registered worker; raise WorkerSpawnRefused once a stop arrived."""
        self._prune_reaped()
        worker = next((w for w in tuple(self._workers) if w.holder is holder), None)
        if worker is None:
            worker = self.register(holder, auto=True)
        proc: subprocess.Popen[str] | None = None
        # Set before the stop check: the handler then sees this spawn, or the spawn sees the stop.
        worker.spawning = True
        try:
            if self.stop_signum is None:
                proc = factory()
                holder[0] = proc
        finally:
            worker.spawning = False
            self._finish_deferred_stop()
        signum = self.stop_signum
        if proc is not None and signum is None:
            return proc, worker
        if proc is not None:
            # The stop landed while proc was starting, so the handler may have passed it by.
            _terminate_process_group(
                proc, log_stream=worker.log_stream, warnings_sink=worker.warnings_sink
            )
        raise WorkerSpawnRefused(_stop_note(signum))

    def _finish_deferred_stop(self) -> None:
        """Complete a stop the handler left to this main-thread spawn (see `_on_signal`)."""
        signum = self.stop_signum
        if (
            signum is not None
            and not self.teardown_done
            and threading.current_thread() is threading.main_thread()
        ):
            self._complete_stop(signum, None)

    def _on_signal(self, signum: int, frame: FrameType | None) -> None:
        if self.stop_signum is not None:
            if self.teardown_done:
                self._exit_for(signum, frame)
            return  # a stop is already ending trees or waiting for a main-thread spawn
        self._prune_reaped()
        if not self._workers:
            self._chain(signum, frame)  # no worker: exactly what the process did before
            return
        self.stop_signum = signum
        main_ident = threading.main_thread().ident
        if any(
            w.spawning and w.owner_ident == main_ident for w in tuple(self._workers)
        ):
            return  # the main thread is inside Popen(); spawn() completes the stop
        self._complete_stop(signum, frame)

    def _complete_stop(self, signum: int, frame: FrameType | None) -> None:
        self._teardown_all()
        self.teardown_done = True
        self._exit_for(signum, frame)

    def _teardown_all(self) -> None:
        main_ident = threading.main_thread().ident
        while True:
            pending = [w for w in tuple(self._workers) if not w.claimed]
            if not pending:
                return
            for worker in pending:
                settle_by = time.monotonic() + _SPAWN_SETTLE_SECONDS
                while (
                    worker.spawning
                    and worker.owner_ident != main_ident
                    and time.monotonic() < settle_by
                ):
                    time.sleep(_SUPERVISOR_POLL_SECONDS)
                # before reading holder[0]; release() relies on it
                worker.claimed = True
                proc = worker.holder[0]
                if (
                    proc is not None
                    and proc.returncode is None
                    and isinstance(proc.pid, int)
                ):
                    term_res = _ps.terminate_process_tree(
                        proc.pid, grace_seconds=1.0, root_command=_command_preview(proc)
                    )
                    warning = _format_tree_cleanup_warning(term_res)
                    if warning is not None:
                        if worker.warnings_sink is not None:
                            worker.warnings_sink.append(warning)
                        if worker.log_fd is not None:
                            with contextlib.suppress(OSError):
                                os.write(
                                    worker.log_fd,
                                    f"\n{warning}\n".encode("utf-8", "replace"),
                                )
                worker.finished = True

    def _exit_for(self, signum: int, frame: FrameType | None) -> None:
        if signum != signal.SIGINT and any(
            w.raises_system_exit for w in tuple(self._workers)
        ):
            # a main-thread dispatch unwinds and frees its lease or lock
            raise SystemExit(128 + signum)
        self._chain(signum, frame)

    def _chain(self, signum: int, frame: FrameType | None) -> None:
        previous = self._previous.get(signum, signal.SIG_DFL)
        if callable(previous):
            previous(signum, frame)
            return
        # die by the signal, as without a supervisor
        signal.signal(signum, signal.SIG_DFL)
        os.kill(os.getpid(), signum)

    def _prune_reaped(self) -> None:
        """Drop auto registrations whose spawn failed, ended, or has been waited for."""
        for worker in tuple(self._workers):
            if not worker.auto or worker.spawning:
                continue
            proc = worker.holder[0]
            if proc is None or proc.returncode is not None:
                self._workers.discard(worker)


_SUPERVISOR = _WorkerSupervisor()


@contextlib.contextmanager
def supervise_worker_signals() -> Iterator[None]:
    """Own SIGTERM, SIGHUP and SIGINT on the main thread while worker threads dispatch."""
    installed = _SUPERVISOR.install()
    try:
        yield
    finally:
        if installed:
            _SUPERVISOR.uninstall()


def spawn_supervised(
    factory: Callable[[], subprocess.Popen[str]],
) -> subprocess.Popen[str]:
    """Start a worker through `factory` as a supervised tree; raises WorkerSpawnRefused after a stop signal."""
    proc, _worker = _SUPERVISOR.spawn(factory, [None])
    return proc


def _cwd_liveness_snapshot(
    cwd_path: Path,
    *,
    max_files: int = MAX_LIVENESS_STAT_FILES,
    ignore_path: Path | None = None,
) -> tuple[int, int, int, int]:
    """Bounded `cwd` activity walk capped at `max_files` `os.stat()` calls.

    Prioritizes `.git/index` and `.devtool/epic/` before round-robin scanning
    top-level source/test directories, excluding IDE/OS/build-cache noise.
    Returns `(max_mtime_ns, file_count, total_size, stat_calls)`.
    """
    budget = max(1, int(max_files))
    stat_calls = 0
    max_mtime_ns = 0
    file_count = 0
    total_size = 0
    ignore_real: str | None = None
    if ignore_path is not None:
        with contextlib.suppress(OSError):
            ignore_real = os.path.realpath(ignore_path)

    def _stat_one(path_str: str) -> None:
        nonlocal stat_calls, max_mtime_ns, file_count, total_size
        if stat_calls >= budget:
            return
        if ignore_real is not None and path_str == ignore_real:
            return
        stat_calls += 1
        try:
            st = os.stat(path_str, follow_symlinks=False)
        except OSError:
            return
        max_mtime_ns = max(max_mtime_ns, st.st_mtime_ns)
        file_count += 1
        total_size += int(st.st_size)

    def _scan_dir_entries(
        dir_str: str,
        *,
        skip_subdir: str | None = None,
    ) -> list[str]:
        subdirs: list[str] = []
        try:
            with os.scandir(dir_str) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            return subdirs
        for entry in entries:
            if stat_calls >= budget:
                break
            if entry.name in LIVENESS_EXCLUDED_NAMES:
                continue
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
                is_file = (not is_dir) and entry.is_file(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                if skip_subdir is not None and entry.path == skip_subdir:
                    continue
                subdirs.append(entry.path)
            elif is_file:
                _stat_one(entry.path)
        return subdirs

    cwd_str = str(cwd_path)
    if ignore_real is not None:
        with contextlib.suppress(OSError):
            cwd_str = os.path.realpath(cwd_path)

    # Priority 1: .git/index mtime (1 stat call; ignores NotADirectory/FileNotFound via OSError).
    _stat_one(os.path.join(cwd_str, ".git", "index"))

    # Priority 2: .devtool/epic/ evidence subtree via BFS.
    devtool_epic_str = os.path.join(cwd_str, ".devtool", "epic")
    epic_queue: deque[str] = deque([devtool_epic_str])
    while epic_queue and stat_calls < budget:
        cur = epic_queue.popleft()
        epic_queue.extend(_scan_dir_entries(cur))

    # Priority 3: Top-level files, then round-robin across top-level roots.
    root_queues: list[deque[str]] = []
    for sub in _scan_dir_entries(cwd_str):
        root_queues.append(deque([sub]))

    while root_queues and stat_calls < budget:
        next_round: list[deque[str]] = []
        for q in root_queues:
            if stat_calls >= budget:
                break
            cur = q.popleft()
            q.extend(_scan_dir_entries(cur, skip_subdir=devtool_epic_str))
            if q:
                next_round.append(q)
        root_queues = next_round

    return max_mtime_ns, file_count, total_size, stat_calls


# Bytes read past 6x the prompt size: JSON escapes one source byte to at most 6.
_TRANSCRIPT_HEAD_SLACK_BYTES: int = 65536


def _prompt_key(text: str) -> str:
    """`text` with every whitespace run collapsed to one space, as compared with a transcript."""
    return " ".join(text.split())


def _record_user_text(record: Mapping[str, Any]) -> str | None:
    """User input a transcript record holds: agy `USER_INPUT`, Claude `queue-operation` or `user`."""
    kind = record.get("type")
    if kind in ("USER_INPUT", "queue-operation"):
        content = record.get("content")
    elif kind == "user":
        message = record.get("message")
        content = message.get("content") if isinstance(message, Mapping) else None
        if isinstance(content, list):
            content = "".join(
                str(block.get("text") or "")
                for block in content
                if isinstance(block, Mapping) and block.get("type") == "text"
            )
    else:
        return None
    return content if isinstance(content, str) else None


def _transcript_carries_prompt(path: str, prompt_key: str, budget: int) -> bool | None:
    """Whether the transcript at `path` opens with this dispatch's prompt; None while undecided.

    Reads at most `budget` bytes and parses whole lines only. agy and Claude record the prompt
    before the model's first record (agy `source` "MODEL", Claude `type` "assistant"), so such a
    record, or a full budget, without the prompt means another session.
    """
    try:
        with open(path, "rb") as fh:
            head = fh.read(budget)
    except OSError:
        return None
    for line in head.split(b"\n")[:-1]:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        text = _record_user_text(record)
        if text is not None and prompt_key in _prompt_key(text):
            return True
        if record.get("source") == "MODEL" or record.get("type") == "assistant":
            return False
    return False if len(head) >= budget else None


def _transcript_roots(
    cwd_path: Path,
    *,
    env: Mapping[str, str],
    profile: str | None,
    real_home: Path | str | None,
) -> tuple[list[str], list[str]]:
    """Return `(claude_dirs, brain_roots)` that may hold this worker's transcripts."""
    resolved_cwd = str(cwd_path.resolve())
    raw_cwd = str(cwd_path)
    needles = (resolved_cwd,) if resolved_cwd == raw_cwd else (resolved_cwd, raw_cwd)

    # Claude Code: <CLAUDE_CONFIG_DIR or HOME/.claude>/projects/<encoded_cwd>
    claude_cfg = (env.get("CLAUDE_CONFIG_DIR") or "").strip()
    home_str = (env.get("HOME") or "").strip()
    claude_dirs: list[str] = []
    projects_base: Path | None = None
    if claude_cfg:
        projects_base = Path(claude_cfg) / "projects"
    elif home_str:
        projects_base = Path(home_str) / ".claude" / "projects"
    if projects_base is not None:
        encoded_names = {re.sub(r"[^A-Za-z0-9-]", "-", n) for n in needles}
        claude_dirs = [str(projects_base / enc) for enc in sorted(encoded_names)]

    # Antigravity: brain/<conv_id>/ under HOME and under the leased profile home.
    brain_roots: list[str] = []
    if home_str:
        h_path = Path(home_str)
        brain_roots.append(str(h_path / ".gemini" / "antigravity-cli" / "brain"))
        brain_roots.append(str(h_path / ".gemini" / "antigravity" / "brain"))
    if profile and real_home is not None:
        p_home = Path(real_home) / "antigravity_homes" / profile
        brain_roots.append(str(p_home / ".gemini" / "antigravity-cli" / "brain"))
        brain_roots.append(str(p_home / ".gemini" / "antigravity" / "brain"))
    return claude_dirs, list(dict.fromkeys(brain_roots))


def _new_entries(dir_str: str, known: frozenset[str]) -> list[os.DirEntry[str]]:
    """Every entry of `dir_str` whose name is not in `known`; no cutoff, no stat."""
    try:
        with os.scandir(dir_str) as it:
            return [entry for entry in it if entry.name not in known]
    except OSError:
        return []


def _transcript_baseline(
    cwd_path: Path,
    *,
    env: Mapping[str, str],
    profile: str | None,
    real_home: Path | str | None,
) -> dict[str, frozenset[str]]:
    """Names in each transcript root before spawn; a dispatch starts a new conversation, so none is this worker's."""
    claude_dirs, brain_roots = _transcript_roots(
        cwd_path, env=env, profile=profile, real_home=real_home
    )
    return {
        root: frozenset(entry.name for entry in _new_entries(root, frozenset()))
        for root in (*claude_dirs, *brain_roots)
    }


def _transcript_liveness_snapshot(
    cwd_path: Path,
    *,
    env: Mapping[str, str],
    profile: str | None,
    real_home: Path | str | None,
    spawn_wall_ns: int,
    prompt_text: str,
    baseline: Mapping[str, frozenset[str]] | None = None,
    verdicts: dict[str, bool] | None = None,
) -> int:
    """Return max post-spawn mtime_ns across this dispatch's agy brain/ and Claude project transcripts.

    A transcript is this dispatch's when its opening user input carries `prompt_text`. Entries
    named in `baseline` predate the spawn and are never stat'ed or read; `verdicts` keeps each
    decided transcript, so each one is read once.
    """
    prompt_key = _prompt_key(prompt_text)
    if not prompt_key:
        return 0
    budget = 6 * len(prompt_text.encode("utf-8")) + _TRANSCRIPT_HEAD_SLACK_BYTES
    decided = verdicts if verdicts is not None else {}

    def _is_own(path: str) -> bool:
        verdict = decided.get(path)
        if verdict is None:
            verdict = _transcript_carries_prompt(path, prompt_key, budget)
            if verdict is None:
                return False
            decided[path] = verdict
        return verdict

    claude_dirs, brain_roots = _transcript_roots(
        cwd_path, env=env, profile=profile, real_home=real_home
    )
    known = baseline or {}
    max_ns = 0
    for root in claude_dirs:
        for entry in _new_entries(root, known.get(root, frozenset())):
            if not entry.name.endswith(".jsonl"):
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if st.st_mtime_ns >= spawn_wall_ns and _is_own(entry.path):
                max_ns = max(max_ns, st.st_mtime_ns)

    for root in brain_roots:
        for conv in _new_entries(root, known.get(root, frozenset())):
            try:
                if not conv.is_dir(follow_symlinks=False):
                    continue
                conv_st = conv.stat(follow_symlinks=False)
            except OSError:
                continue
            logs_dir = os.path.join(conv.path, ".system_generated", "logs")
            latest_conv_ns = conv_st.st_mtime_ns
            with contextlib.suppress(OSError):
                t_st = os.stat(
                    os.path.join(logs_dir, "transcript.jsonl"), follow_symlinks=False
                )
                latest_conv_ns = max(latest_conv_ns, t_st.st_mtime_ns)
            if latest_conv_ns < spawn_wall_ns:
                continue
            # transcript.jsonl cuts a long prompt to ~4 KiB; transcript_full.jsonl keeps it whole.
            if _is_own(os.path.join(logs_dir, "transcript_full.jsonl")):
                max_ns = max(max_ns, latest_conv_ns)

    return max_ns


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


def _join_threads(*waits: tuple[threading.Thread | None, float]) -> None:
    """Join each started I/O thread for at most its own number of seconds."""
    for thread, seconds in waits:
        if thread is not None:
            thread.join(timeout=seconds)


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
    liveness_poll_interval: float = DEFAULT_LIVENESS_POLL_INTERVAL_SECONDS,
    min_free_disk_gb: float | None = None,
    disk_check_interval: float = DEFAULT_DISK_WATCHDOG_INTERVAL_SECONDS,
    real_home: Path | str | None = None,
    teardown_warnings: list[str] | None = None,
    abort_reason_out: list[str] | None = None,
    worker_owner: Mapping[str, Any] | None = None,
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
    eff_idle = _resolve_idle_timeout(idle_timeout_seconds, env)
    eff_min_disk = _resolve_min_free_disk_gb(min_free_disk_gb, env)
    transcript_baseline = (
        _transcript_baseline(cwd, env=env, profile=profile, real_home=real_home)
        if eff_idle is not None
        else None
    )
    out_chunks: list[str] = []
    err_chunks: list[str] = []
    activity_lock = threading.Lock()
    init_mono = time.monotonic()
    last_activity = [init_mono]
    last_pipe_activity = [init_mono]
    first_activity_seen = [False]
    transcript_verdicts: dict[str, bool] = {}

    def _touch_pipe_activity() -> None:
        now_t = time.monotonic()
        with activity_lock:
            last_activity[0] = now_t
            last_pipe_activity[0] = now_t
            first_activity_seen[0] = True

    def _touch_liveness_activity() -> None:
        now_t = time.monotonic()
        with activity_lock:
            last_activity[0] = now_t
            first_activity_seen[0] = True

    stdin_thread: threading.Thread | None = None
    out_thread: threading.Thread | None = None
    err_thread: threading.Thread | None = None
    spawn_wall_ns = time.time_ns()
    try:
        proc, supervised = _SUPERVISOR.spawn(
            lambda: subprocess.Popen(
                argv,
                cwd=str(cwd),
                env=env,
                stdin=subprocess.PIPE if use_stdin_pipe else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                start_new_session=True,
            ),
            active_proc_holder,
        )
    except WorkerSpawnRefused as exc:
        # The process is stopping on a signal: a cancelled task, never an unavailable model.
        if log_stream is not None:
            log_stream.write_chunk("stderr", f"{exc}\n")
        return 130, "", str(exc)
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

    # Every statement after the spawn runs in this try, so no failure here outlives the tree.
    record_path: Path | None = None
    try:
        if worker_owner is not None:
            record_path = _wr.write_record(
                proc.pid, cwd=cwd, owner=worker_owner, real_home=real_home
            )
        if use_stdin_pipe:
            stdin_thread = _start_stdin_writer(proc.stdin, stdin_text)
        out_thread = _start_pipe_reader(
            proc.stdout, "stdout", out_chunks, log_stream, _touch_pipe_activity
        )
        err_thread = _start_pipe_reader(
            proc.stderr, "stderr", err_chunks, log_stream, _touch_pipe_activity
        )
        with activity_lock:
            if not first_activity_seen[0]:
                now_t = time.monotonic()
                last_activity[0] = now_t
                last_pipe_activity[0] = now_t
        if eff_idle is None and eff_min_disk is None:
            proc.wait(timeout=timeout_seconds)
            if stdin_thread is not None:
                stdin_thread.join(timeout=1.0)
            out_thread.join(timeout=2.0)
            err_thread.join(timeout=2.0)
            return int(proc.returncode or 0), "".join(out_chunks), "".join(err_chunks)

        start_ts = time.monotonic()
        startup_idle = (
            (
                max(eff_idle, min(2.0, timeout_seconds * 0.5))
                if timeout_seconds is not None and timeout_seconds > 0
                else max(eff_idle, 2.0)
            )
            if eff_idle is not None
            else 0.0
        )
        probe_interval = max(0.05, float(liveness_poll_interval))
        disk_interval = max(0.05, float(disk_check_interval))
        step_candidates = [0.25]
        if eff_idle is not None:
            step_candidates.append(max(0.02, eff_idle / 6.0))
            step_candidates.append(max(0.02, probe_interval / 3.0))
        if eff_min_disk is not None:
            step_candidates.append(max(0.02, disk_interval / 3.0))
        poll_step = min(step_candidates)

        last_probe_ts = start_ts
        last_disk_check_ts = start_ts
        disk_check_failures = 0
        probe_initialized = False
        prev_live_pids: frozenset[int] = frozenset()
        prev_cpu_seconds: float = 0.0
        prev_cwd_sig: tuple[int, int, int] = (0, 0, 0)
        prev_transcript_ns: int = 0
        ignore_log_path = log_stream._log_path if log_stream is not None else None

        while proc.poll() is None:
            now = time.monotonic()
            if timeout_seconds is not None and (now - start_ts) >= timeout_seconds:
                _terminate_process_group(
                    proc, log_stream=log_stream, warnings_sink=teardown_warnings
                )
                if stdin_thread is not None:
                    stdin_thread.join(timeout=0.5)
                out_thread.join(timeout=1.0)
                err_thread.join(timeout=1.0)
                timeout_msg = (
                    f"Process timeout: execution timed out after {timeout_seconds}s"
                )
                if log_stream is not None:
                    log_stream.write_chunk("stderr", f"{timeout_msg}\n")
                if abort_reason_out is not None:
                    abort_reason_out.append("timeout")
                return (124, "".join(out_chunks), timeout_msg)

            if eff_min_disk is not None and (now - last_disk_check_ts) >= disk_interval:
                last_disk_check_ts = now
                disk_abort: tuple[str, str] | None = None
                try:
                    disk_ok, free_gb = _check_free_disk_gb(cwd, eff_min_disk)
                except OSError as exc:
                    disk_check_failures += 1
                    if disk_check_failures >= DISK_CHECK_FAILURE_LIMIT:
                        disk_abort = (
                            "disk_check_failed",
                            _disk_check_failed_message(cwd, eff_min_disk, exc),
                        )
                    elif log_stream is not None:
                        log_stream.write_chunk(
                            "stderr",
                            f"disk_check_retry: cannot measure free disk at {cwd}: {exc} "
                            f"(failure {disk_check_failures} of {DISK_CHECK_FAILURE_LIMIT})\n",
                        )
                else:
                    disk_check_failures = 0
                    if not disk_ok:
                        disk_abort = (
                            "low_disk",
                            f"low_disk: free disk {free_gb:.2f} GiB < floor "
                            f"{eff_min_disk:.2f} GiB (agy-low-disk-abort=1)",
                        )
                if disk_abort is not None:
                    abort_kind, abort_msg = disk_abort
                    _terminate_process_group(
                        proc, log_stream=log_stream, warnings_sink=teardown_warnings
                    )
                    if stdin_thread is not None:
                        stdin_thread.join(timeout=0.5)
                    out_thread.join(timeout=1.0)
                    err_thread.join(timeout=1.0)
                    if log_stream is not None:
                        log_stream.write_chunk("stderr", f"{abort_msg}\n")
                    if abort_reason_out is not None:
                        abort_reason_out.append(abort_kind)
                    return (1, "".join(out_chunks), abort_msg)

            if eff_idle is not None:
                with activity_lock:
                    pipe_silence = now - last_pipe_activity[0]
                if pipe_silence < probe_interval:
                    probe_initialized = False
                elif (now - last_probe_ts) >= probe_interval:
                    last_probe_ts = now
                    snap = _ps.collect_descendant_tree_snapshot(proc.pid)
                    cwd_max_ns, cwd_count, cwd_size, _stats = _cwd_liveness_snapshot(
                        cwd,
                        max_files=MAX_LIVENESS_STAT_FILES,
                        ignore_path=ignore_log_path,
                    )
                    cwd_sig = (cwd_max_ns, cwd_count, cwd_size)
                    tr_ns = _transcript_liveness_snapshot(
                        cwd,
                        env=env,
                        profile=profile,
                        real_home=real_home,
                        spawn_wall_ns=spawn_wall_ns,
                        prompt_text=stdin_text,
                        baseline=transcript_baseline,
                        verdicts=transcript_verdicts,
                    )
                    if not probe_initialized:
                        probe_initialized = True
                        if snap.discovery_ok:
                            prev_live_pids = snap.live_pids
                            prev_cpu_seconds = snap.total_cpu_seconds
                        prev_cwd_sig = cwd_sig
                        prev_transcript_ns = tr_ns
                        if cwd_max_ns > spawn_wall_ns or tr_ns > spawn_wall_ns:
                            _touch_liveness_activity()
                    else:
                        progressed = False
                        if snap.discovery_ok:
                            pids_changed = snap.live_pids != prev_live_pids
                            cpu_grew = snap.total_cpu_seconds > prev_cpu_seconds + 1e-6
                            if pids_changed:
                                prev_live_pids = snap.live_pids
                                prev_cpu_seconds = snap.total_cpu_seconds
                            else:
                                prev_cpu_seconds = max(
                                    prev_cpu_seconds, snap.total_cpu_seconds
                                )
                            if pids_changed or cpu_grew:
                                progressed = True
                        if cwd_sig != prev_cwd_sig:
                            prev_cwd_sig = cwd_sig
                            progressed = True
                        if tr_ns > prev_transcript_ns:
                            prev_transcript_ns = tr_ns
                            progressed = True
                        if progressed:
                            _touch_liveness_activity()

                now_after = time.monotonic()
                with activity_lock:
                    idle_elapsed = now_after - last_activity[0]
                    idle_limit = eff_idle if first_activity_seen[0] else startup_idle
                if idle_elapsed >= idle_limit:
                    _terminate_process_group(
                        proc, log_stream=log_stream, warnings_sink=teardown_warnings
                    )
                    if stdin_thread is not None:
                        stdin_thread.join(timeout=0.5)
                    out_thread.join(timeout=1.0)
                    err_thread.join(timeout=1.0)
                    stall_msg = (
                        f"idle_stall_timeout: no stdout/stderr output for {eff_idle}s"
                    )
                    if log_stream is not None:
                        log_stream.write_chunk("stderr", f"{stall_msg}\n")
                    if abort_reason_out is not None:
                        abort_reason_out.append("idle_stall_timeout")
                    return (124, "".join(out_chunks), stall_msg)

            time.sleep(poll_step)

        if stdin_thread is not None:
            stdin_thread.join(timeout=1.0)
        out_thread.join(timeout=2.0)
        err_thread.join(timeout=2.0)
        return int(proc.returncode or 0), "".join(out_chunks), "".join(err_chunks)
    except subprocess.TimeoutExpired:
        _terminate_process_group(
            proc, log_stream=log_stream, warnings_sink=teardown_warnings
        )
        _join_threads((stdin_thread, 0.5), (out_thread, 1.0), (err_thread, 1.0))
        timeout_msg = f"Process timeout: execution timed out after {timeout_seconds}s"
        if log_stream is not None:
            log_stream.write_chunk("stderr", f"{timeout_msg}\n")
        if abort_reason_out is not None:
            abort_reason_out.append("timeout")
        return (124, "".join(out_chunks), timeout_msg)
    except BaseException:
        # An error in this thread (a pipe thread that cannot start included), or SystemExit or
        # KeyboardInterrupt from the supervisor on the main thread: end the tree before the
        # caller frees its lease or host lock.
        if not supervised.claimed:
            _terminate_process_group(
                proc, log_stream=log_stream, warnings_sink=teardown_warnings
            )
            _join_threads((stdin_thread, 0.5), (out_thread, 1.0), (err_thread, 1.0))
        raise
    finally:
        _wr.remove_ended_record(record_path)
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
    *,
    log_stream: _AttemptLogStream | None = None,
    warnings_sink: list[str] | None = None,
) -> tuple[bool, Any]:
    """Register `holder`'s worker with the supervisor; on the main thread also install its SIGTERM/SIGHUP/SIGINT handler.

    Returns (installed, registration); pass both to `_restore_worker_signal_handlers` once the worker ends.
    """
    installed = _SUPERVISOR.install()
    registration = _SUPERVISOR.register(
        holder,
        log_stream=log_stream,
        warnings_sink=warnings_sink,
        raises_system_exit=installed,
    )
    return installed, registration


def _restore_worker_signal_handlers(installed: bool, previous: Any) -> None:
    if isinstance(previous, _SupervisedWorker):
        _SUPERVISOR.release(previous)
    if installed:
        _SUPERVISOR.uninstall()


SandboxUnavailable = _box.SandboxUnavailable


def read_only_box(
    mode: str,
    argv: list[str],
    env: dict[str, str],
    launcher: Any = None,
) -> contextlib.AbstractContextManager[tuple[list[str], dict[str, str]]]:
    """The command and environment to start: in the sandbox for a read-only Kiro, unchanged for every other run.

    A launcher that a test puts in place is not a real start, so it is left alone. `SandboxUnavailable` when the
    sandbox or the program is missing; the caller ends that run as `model_unavailable`.
    """
    if mode == "read-only" and launcher is None and _box.cli_of(argv[0]) == "kiro":
        return _box.sandboxed(argv, env)
    return contextlib.nullcontext((argv, env))


def _attempt_abort_flags(
    rc: int, err: str, abort_reasons: Sequence[str]
) -> tuple[bool, bool, bool, bool]:
    """Return `(is_low_disk, is_idle_stall, is_timeout, is_signal_or_abort)` with strict precedence."""
    is_low_disk = (
        "low_disk" in abort_reasons
        or "disk_check_failed" in abort_reasons
        or (rc == 1 and "agy-low-disk-abort=1" in err)
    )
    is_idle_stall = "idle_stall_timeout" in abort_reasons or (
        rc == 124 and err.startswith("idle_stall_timeout:")
    )
    is_timeout = "timeout" in abort_reasons or (
        rc == 124 and err.startswith("Process timeout:")
    )
    is_signal_or_abort = (
        is_low_disk
        or is_idle_stall
        or is_timeout
        or bool(abort_reasons)
        or rc == 124
        or rc in _SIGNAL_EXIT_CODES
        or rc < 0
    )
    return is_low_disk, is_idle_stall, is_timeout, is_signal_or_abort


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
    min_free_disk_gb: float | None = None,
    disk_check_interval: float = DEFAULT_DISK_WATCHDOG_INTERVAL_SECONDS,
    liveness_poll_interval: float = DEFAULT_LIVENESS_POLL_INTERVAL_SECONDS,
    queued_seconds: float = 0.0,
    require_json: bool = False,
    worker_owner: Mapping[str, Any] | None = None,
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
    teardown_warnings: list[str] = []
    abort_reasons: list[str] = []
    with _open_attempt_log(
        log_path,
        first_attempt=True,
        profile_label=profile_label or binding.cli,
        launch_mode="direct",
    ) as log_stream:
        installed_sig, prev_sig = _install_worker_sigterm_handler(
            holder, log_stream=log_stream, warnings_sink=teardown_warnings
        )
        attempt_start_iso = datetime.now(timezone.utc).isoformat()
        refusal: str | None = None
        try:
            with read_only_box(mode, argv, launch_env, launcher) as (run_argv, run_env):
                rc, out, err = _execute_launch(
                    run_argv,
                    cwd=cwd_path,
                    env=run_env,
                    stdin_text=prompt_text,
                    profile=profile_label,
                    via_ag_run=False,
                    launcher=launcher,
                    active_proc_holder=holder,
                    timeout_seconds=timeout_seconds,
                    idle_timeout_seconds=idle_timeout_seconds,
                    log_stream=log_stream,
                    liveness_poll_interval=liveness_poll_interval,
                    min_free_disk_gb=min_free_disk_gb,
                    disk_check_interval=disk_check_interval,
                    real_home=real_home,
                    teardown_warnings=teardown_warnings,
                    abort_reason_out=abort_reasons,
                    worker_owner=worker_owner,
                )
        except SandboxUnavailable as exc:
            refusal = str(exc)
            rc, out, err = 1, "", refusal
            log_stream.write_chunk("stderr", f"{refusal}\n")
        finally:
            attempt_end_iso = datetime.now(timezone.utc).isoformat()
            _restore_worker_signal_handlers(installed_sig, prev_sig)

        exec_ivs: tuple[tuple[str, str], ...] = ((attempt_start_iso, attempt_end_iso),)
        is_low_disk, is_idle_stall, is_timeout, is_signal_or_abort = (
            _attempt_abort_flags(rc, err, abort_reasons)
        )
        failure_kind = (
            None
            if (is_low_disk or rc == 0)
            else (
                "task_failure"
                if is_signal_or_abort
                else _pc.classify_dispatch_failure(rc, out, err)
            )
        )
        log_stream.finish(
            exit_code=rc,
            quota_exhausted=(
                failure_kind == "model_unavailable" and _is_quota_stderr(err)
            ),
            idle_stall=is_idle_stall,
            low_disk=is_low_disk,
        )

    q_sec = round(float(queued_seconds), 3)
    if is_low_disk:
        return DispatchResult(
            status="low_disk",
            profile_used=profile_label,
            attempts=1,
            exit_code=1,
            reason=(
                "disk_check_failed"
                if "disk_check_failed" in abort_reasons
                else "low_disk"
            ),
            report=[err, *teardown_warnings],
            queued_seconds=q_sec,
            exec_intervals=exec_ivs,
        )
    if rc == 0:
        answer_status, answer_reason, answer_report = _judge_answer(
            out, err, require_json=require_json, teardown_warnings=teardown_warnings
        )
        return DispatchResult(
            status=answer_status,
            profile_used=profile_label,
            attempts=1,
            exit_code=0 if answer_reason is None else 1,
            reason=answer_reason,
            report=answer_report,
            queued_seconds=q_sec,
            exec_intervals=exec_ivs,
            review=_da.review_summary(out),
        )
    if failure_kind == "auth_expired":
        status = "auth_expired"
    elif failure_kind == "model_unavailable":
        status = "model_unavailable"
    else:
        status = "task_failure"
    is_timeout = status == "task_failure" and is_timeout
    is_stall = status == "task_failure" and is_idle_stall
    is_self_kill = status == "task_failure" and _detect_self_kill_suspected(
        rc,
        out=out,
        err=err,
        log_path=log_path,
        supervisor_aborted=bool(abort_reasons) or is_timeout or is_stall,
    )
    reason: str | None
    report_lines: list[str] = []
    if status == "auth_expired":
        reason = _auth_expired_reason(binding.cli)
    elif status == "model_unavailable":
        reason = "model_unavailable"
        if refusal is not None:
            report_lines.append(refusal)
    elif is_stall:
        reason = "idle_stall_timeout"
        report_lines.append(err)
    elif is_timeout:
        reason = "timeout"
        report_lines.append(err)
    elif is_self_kill:
        reason = "self_kill_suspected"
        report_lines.append(_self_kill_guidance(rc))
    else:
        reason = None
    report_lines.extend(teardown_warnings)
    return DispatchResult(
        status=status,
        profile_used=profile_label,
        attempts=1,
        exit_code=1 if status == "auth_expired" else rc,
        reason=reason,
        report=report_lines,
        queued_seconds=q_sec,
        exec_intervals=exec_ivs,
    )


def _run_leased_attempt(
    *,
    profile: str,
    model_id: str,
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
    min_free_disk_gb: float | None = None,
    disk_check_interval: float = DEFAULT_DISK_WATCHDOG_INTERVAL_SECONDS,
    liveness_poll_interval: float = DEFAULT_LIVENESS_POLL_INTERVAL_SECONDS,
    require_json: bool = False,
    worker_owner: Mapping[str, Any] | None = None,
) -> tuple[DispatchResult | None, int, bool, str | None, tuple[str, str] | None]:
    """Execute one leased attempt and return `(result_or_none, exit_code, preflight_ok, rotate_kind, interval)`."""
    active_proc: list[subprocess.Popen[str] | None] = [None]
    teardown_warnings: list[str] = []
    abort_reasons: list[str] = []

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
                        None,
                        None,
                    )
                preflight_passed = True
            argv = [
                "zsh",
                "-ic",
                'setopt NO_MONITOR; ag_run "$0" cli "$@"',
                profile,
                *agy_args,
            ]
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
            installed_sig, prev_sig = _install_worker_sigterm_handler(
                active_proc, log_stream=log_stream, warnings_sink=teardown_warnings
            )
            attempt_start_iso = datetime.now(timezone.utc).isoformat()
            try:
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
                        liveness_poll_interval=liveness_poll_interval,
                        min_free_disk_gb=min_free_disk_gb,
                        disk_check_interval=disk_check_interval,
                        real_home=resolved_real_home,
                        teardown_warnings=teardown_warnings,
                        abort_reason_out=abort_reasons,
                        worker_owner=worker_owner,
                    ),
                )
            finally:
                attempt_end_iso = datetime.now(timezone.utc).isoformat()
                _restore_worker_signal_handlers(installed_sig, prev_sig)

            interval = (attempt_start_iso, attempt_end_iso)
            is_low_disk, is_idle_stall, is_timeout, is_signal_or_abort = (
                _attempt_abort_flags(rc, err, abort_reasons)
            )
            failure_kind = (
                None
                if (is_low_disk or rc == 0)
                else (
                    "task_failure"
                    if is_signal_or_abort
                    else _pc.classify_dispatch_failure(rc, out, err)
                )
            )
            is_quota = (
                not is_low_disk
                and failure_kind == "model_unavailable"
                and _is_quota_stderr(err)
            )
            combined_out = f"{out}\n{err}"
            is_unrecognized_model = (
                rc != 0
                and not is_low_disk
                and not is_timeout
                and not is_idle_stall
                and not is_quota
                and _pc.is_unrecognized_model_output(combined_out)
            )
            after_snap = (
                _git_snapshot(cwd_path, ignore_log=log_path)
                if (is_quota or is_unrecognized_model)
                else None
            )
            log_stream.finish(
                exit_code=rc,
                quota_exhausted=is_quota,
                idle_stall=is_idle_stall,
                low_disk=is_low_disk,
            )

        if is_low_disk:
            return (
                DispatchResult(
                    status="low_disk",
                    profile_used=profile,
                    attempts=attempt_num,
                    exit_code=1,
                    reason=(
                        "disk_check_failed"
                        if "disk_check_failed" in abort_reasons
                        else "low_disk"
                    ),
                    report=[err, *teardown_warnings],
                ),
                1,
                preflight_passed,
                None,
                interval,
            )

        if rc == 0:
            answer_status, answer_reason, answer_report = _judge_answer(
                out,
                err,
                require_json=require_json,
                teardown_warnings=teardown_warnings,
            )
            answer_rc = 0 if answer_reason is None else 1
            return (
                DispatchResult(
                    status=answer_status,
                    profile_used=profile,
                    attempts=attempt_num,
                    exit_code=answer_rc,
                    reason=answer_reason,
                    report=answer_report,
                    review=_da.review_summary(out),
                ),
                answer_rc,
                preflight_passed,
                None,
                interval,
            )

        if is_unrecognized_model:
            work_started = (
                before_snap is None or after_snap is None or before_snap != after_snap
            )
            if not work_started:
                return None, rc, preflight_passed, "entitlement", interval
            return (
                DispatchResult(
                    status="model_unavailable",
                    profile_used=profile,
                    attempts=attempt_num,
                    exit_code=1,
                    reason="model_not_offered",
                    report=[
                        f"{profile}: runtime agy rejected model '{model_id}' after work started",
                        *teardown_warnings,
                    ],
                ),
                1,
                preflight_passed,
                None,
                interval,
            )

        if failure_kind == "auth_expired":
            return (
                DispatchResult(
                    status="auth_expired",
                    profile_used=profile,
                    attempts=attempt_num,
                    exit_code=1,
                    reason=_auth_expired_reason("agy"),
                    report=list(teardown_warnings),
                ),
                1,
                preflight_passed,
                None,
                interval,
            )

        if failure_kind != "model_unavailable":
            is_self_kill = _detect_self_kill_suspected(
                rc,
                out=out,
                err=err,
                log_path=log_path,
                supervisor_aborted=bool(abort_reasons) or is_timeout or is_idle_stall,
            )
            reason: str | None
            report_lines: list[str] = []
            if is_idle_stall:
                reason = "idle_stall_timeout"
                report_lines.append(err)
            elif is_timeout:
                reason = "timeout"
                report_lines.append(err)
            elif is_self_kill:
                reason = "self_kill_suspected"
                report_lines.append(_self_kill_guidance(rc))
            else:
                reason = None
            report_lines.extend(teardown_warnings)
            return (
                DispatchResult(
                    status="task_failure",
                    profile_used=profile,
                    attempts=attempt_num,
                    exit_code=rc,
                    reason=reason,
                    report=report_lines,
                ),
                rc,
                preflight_passed,
                None,
                interval,
            )

        if not is_quota:
            return (
                DispatchResult(
                    status="model_unavailable",
                    profile_used=profile,
                    attempts=attempt_num,
                    exit_code=rc,
                    reason="model_unavailable",
                    report=list(teardown_warnings),
                ),
                rc,
                preflight_passed,
                None,
                interval,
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
                    report=list(teardown_warnings),
                ),
                rc,
                preflight_passed,
                None,
                interval,
            )
        return None, rc, preflight_passed, "quota", interval
    finally:
        _pool.release(owner_id, real_home=resolved_real_home, now=now)


def _run_single_attempt(
    *, model_id: str = "", **kwargs: Any
) -> tuple[DispatchResult | None, int, bool]:
    """Pre-rotation view of `_run_leased_attempt`: `(result_or_none_to_rotate, exit_code, preflight_ok)`."""
    outcome, rc, preflight_ok, _rotate_kind, _interval = _run_leased_attempt(
        model_id=model_id, **kwargs
    )
    return outcome, rc, preflight_ok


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
        intervals_list = [list(iv) for iv in result.exec_intervals]
        ts_exec_start = intervals_list[0][0] if intervals_list else None
        _state_envelope.append_dispatch_record(
            cwd,
            epic,
            {
                "ts_start": started.isoformat(),
                "ts_end": datetime.now(timezone.utc).isoformat(),
                "ts_exec_start": ts_exec_start,
                "queued_seconds": round(float(result.queued_seconds), 3),
                "exec_intervals": intervals_list,
                "epic": epic,
                "task": owner.get("task"),
                "slot": owner.get("slot"),
                "persona": binding.persona,
                "cli": binding.cli,
                "mode": mode,
                "cwd": str(cwd),
                "status": result.status,
                "exit_code": result.exit_code,
                **({"review": result.review} if result.review else {}),
            },
        )
    except Exception:  # telemetry must never change a dispatch result
        return


def _dispatch_direct_agy_locked(
    binding: PersonaBinding,
    mode: str,
    *,
    prompt_text: str,
    cwd_path: Path,
    log_path: Path,
    real_home: Path | str | None,
    resolved_real_home: Path,
    resolved_host: str | None,
    extra_env: Mapping[str, str] | None,
    extra_agy_args: list[str],
    wait_seconds: float,
    launcher: Callable[..., Any] | None,
    timeout_seconds: float | None,
    idle_timeout_seconds: float | None,
    min_free_disk_gb: float | None,
    disk_check_interval: float,
    liveness_poll_interval: float,
    require_json: bool = False,
    worker_owner: Mapping[str, Any] | None = None,
) -> DispatchResult:
    """Serialize empty-pool direct `agy` runs on an `O_CLOEXEC` per-host flock with nested fast-fail."""
    host_label = (
        re.sub(r"[^A-Za-z0-9_.-]+", "_", (resolved_host or "default").strip())
        or "default"
    )
    held_marker = (extra_env or {}).get(
        "D3NEXUS_AGY_DIRECT_LOCK_HELD"
    ) or os.environ.get("D3NEXUS_AGY_DIRECT_LOCK_HELD", "")
    if held_marker and ":" in held_marker:
        held_host, pid_str = held_marker.split(":", 1)
        try:
            holder_pid = int(pid_str.strip())
        except ValueError:
            holder_pid = -1
        if (
            held_host.strip() == host_label
            and holder_pid > 1
            and _pid_is_alive(holder_pid)
        ):
            return DispatchResult(
                status="slot_busy",
                profile_used=resolved_host,
                attempts=0,
                exit_code=1,
                reason="nested_direct_agy_lock_held",
                report=[
                    (
                        f"Stopped: nested direct agy dispatch refused because ancestor PID "
                        f"{holder_pid} already holds agy-direct-{host_label}.lock."
                    ),
                    "Options:",
                    "- configure an agy profile pool via `/d3nexus:dev-config profiles add <profile>`",
                    "- or bind the nested persona to a non-agy CLI via `/d3nexus:dev-config set <persona> ...`",
                ],
                queued_seconds=0.0,
                exec_intervals=(),
            )

    lock_dir = _pc.resolve_persona_lock_dir(resolved_real_home)
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_path = lock_dir / f"agy-direct-{host_label}.lock"
    open_flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_CLOEXEC", 0)
    lock_fd = os.open(str(lock_path), open_flags, 0o600)
    acquired = False
    waited = False
    wait_start = time.monotonic()
    eff_wait = (
        float(wait_seconds)
        if wait_seconds is not None and float(wait_seconds) > 0
        else DEFAULT_DIRECT_AGY_SERIAL_WAIT_SECONDS
    )
    deadline = wait_start + eff_wait
    try:
        os.set_inheritable(lock_fd, False)
        while True:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except BlockingIOError:
                waited = True
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    break
                time.sleep(min(_DIRECT_AGY_LOCK_POLL_SECONDS, remaining))

        lock_wait = max(0.0, time.monotonic() - wait_start) if waited else 0.0
        if not acquired:
            return DispatchResult(
                status="slot_busy",
                profile_used=resolved_host,
                attempts=0,
                exit_code=1,
                reason="direct_agy_lock_timeout",
                report=[
                    f"Stopped: direct agy host lock '{lock_path.name}' stayed busy for {round(lock_wait, 1)}s.",
                    "Options:",
                    "- wait for the active agy session on this host profile to finish, or pass a larger --wait <seconds>",
                    "- or configure an agy profile pool via `/d3nexus:dev-config profiles add <profile>`",
                ],
                queued_seconds=round(lock_wait, 3),
                exec_intervals=(),
            )

        child_extra_env = dict(extra_env or {})
        child_extra_env["D3NEXUS_AGY_DIRECT_LOCK_HELD"] = f"{host_label}:{os.getpid()}"
        return _dispatch_direct_non_pool(
            binding,
            mode,
            prompt_text=prompt_text,
            cwd_path=cwd_path,
            log_path=log_path,
            extra_env=child_extra_env,
            extra_agy_args=extra_agy_args,
            profile_label=resolved_host,
            launcher=launcher,
            timeout_seconds=timeout_seconds,
            idle_timeout_seconds=idle_timeout_seconds,
            real_home=real_home,
            min_free_disk_gb=min_free_disk_gb,
            disk_check_interval=disk_check_interval,
            liveness_poll_interval=liveness_poll_interval,
            queued_seconds=lock_wait,
            require_json=require_json,
            worker_owner=worker_owner,
        )
    finally:
        if acquired:
            with contextlib.suppress(OSError):
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            os.close(lock_fd)


# The line resume_context writes into an agy task-reviewer brief; run_on_pool attaches the delta below it.
_REVIEW_DELTA_LINE_RE = re.compile(
    r"^REVIEW DELTA \(epic `(?P<epic>[A-Za-z0-9._-]+)`, base "
    r"`(?P<base>[0-9a-f]{4,64}|fork:epic/[A-Za-z0-9._/-]+)`\):[^\n]*$",
    re.MULTILINE,
)
_WORKER_POOL_LOCK = threading.Lock()


def _load_worker_pool() -> ModuleType:
    with _WORKER_POOL_LOCK:
        return _load_module_by_path(
            "manage_worker_pool",
            _KIT_ROOT
            / "skills"
            / "dev-implementation"
            / "resources"
            / "scripts"
            / "manage_worker_pool.py",
        )


def _render_review_delta(delta: Mapping[str, Any]) -> str:
    """The attached delta, bound to its base, the captured tree and HEAD, with the patch verbatim."""
    files = "\n".join(f"  {line}" for line in delta["files"])
    lines = [
        f"- `git diff {delta['base']} {delta['head_tree']}` in `{delta['worktree']}`: "
        f"`{delta['head_tree']}` is the slot tree at HEAD `{delta['head_sha']}`, captured at "
        "dispatch (task evidence, review audit notes, `.devtool/state` and cache mounts left out); "
        f"{delta['patch_bytes']} bytes, sha256 `{delta['patch_sha256']}`.",
        f"- Changed files (git name-status):\n{files}"
        if files
        else "- No file differs between the base and the current tree.",
    ]
    patch = delta["patch"]
    if patch is None:
        lines.append(
            f"- The patch is not attached: it is {delta['patch_bytes']} bytes, above the "
            f"{delta['max_patch_bytes']}-byte limit. Read each changed file above in full."
        )
    elif patch:
        longest = max((len(run) for run in re.findall(r"`+", patch)), default=0)
        fence = "`" * max(3, longest + 1)
        body = patch if patch.endswith("\n") else f"{patch}\n"
        lines.append(f"{fence}diff\n{body}{fence}")
    return "\n".join(lines)


def _attach_review_delta(prompt_text: str, cwd_path: Path) -> str:
    """Insert the delta a task-reviewer brief asks for directly below its `REVIEW DELTA` line.

    The diff is computed here, at dispatch, in `cwd_path` (the slot under review), so the
    Orchestrator that wrote the brief never reads source or test changes. A prompt without the
    line is returned unchanged.
    """
    match = _REVIEW_DELTA_LINE_RE.search(prompt_text)
    if match is None:
        return prompt_text
    try:
        base = match["base"]
        if base.startswith("fork:"):
            base = subprocess.run(
                ["git", "merge-base", "HEAD", base.removeprefix("fork:")],
                cwd=cwd_path,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
        section = _render_review_delta(
            _load_worker_pool().review_delta(cwd_path, match["epic"], base)
        )
    # git, the pool module or the slot may fail: tell the reviewer, never guess
    except Exception as exc:
        section = (
            f"- No diff is attached: it could not be computed in `{cwd_path}` "
            f"({type(exc).__name__}: {str(exc)[:200]})."
        )
    return f"{prompt_text[: match.end()]}\n{section}{prompt_text[match.end() :]}"


def _resume_note(intervals: Sequence[tuple[str, str]], log_path: Path) -> str:
    """The paragraph that opens the prompt of the attempt after a quota rotation.

    The dispatcher rotates only when the git snapshot is unchanged, so the note can say that no
    tracked file changed. It holds no profile name. The times are the texts of `exec_intervals`.
    """
    start, end = intervals[0][0], intervals[-1][1]
    return (
        f"RESUME NOTE: an earlier attempt of this task ran from {start} to {end} and stopped at "
        f"a quota limit. It changed no tracked file. Its output is in {log_path}. Results recorded "
        f"since {start} for the current commit count, and every step without such a result must "
        f"run. The quality runner takes --reuse-receipt-since {start}: it ends at once with the "
        f"recorded pass when that receipt fits the profile, the commit, the base and the code tree."
    )


def _ledgered(func: Callable[..., DispatchResult]) -> Callable[..., DispatchResult]:
    """Record every dispatch that returns through `func` in its epic's dispatch ledger."""

    @functools.wraps(func)
    def wrapper(binding: PersonaBinding, mode: str, **kwargs: Any) -> DispatchResult:
        started = datetime.now(timezone.utc)
        result = func(binding, mode, **kwargs)
        _record_dispatch(binding, mode, kwargs, started, result)
        return result

    return wrapper


_SCOPE_LOCK = threading.Lock()
_SCOPE_IGNORED_PATHS = (".vscode/settings.json",)


def _load_dispatch_scope() -> ModuleType:
    with _SCOPE_LOCK:
        return _load_module_by_path(
            "dispatch_scope",
            _KIT_ROOT
            / "skills"
            / "dev-implementation"
            / "resources"
            / "scripts"
            / "dispatch_scope.py",
        )


def _scope_error_note(exc: Exception) -> str:
    """One line for a check that failed: the type of the error and the first line of its text."""
    lines = [line.strip() for line in str(exc).splitlines() if line.strip()]
    return f"{type(exc).__name__}: {lines[0]}" if lines else type(exc).__name__


def plan_scope_check(
    cwd: Path,
    owner: Mapping[str, Any] | str | None,
    allowed: Sequence[str],
    log: Path | str | None,
) -> tuple[Any, str | None]:
    """Snapshot `cwd` before a write run: `(plan, None)`, or `(None, note)` when no check can run. Never raises.

    The list comes from `allowed`, else from the task file that the epic and task of `owner` name.
    The snapshot leaves out `.vscode/settings.json` and the log file, which the run itself writes.
    """
    epic, task = "", ""
    if isinstance(owner, Mapping):
        epic, task = str(owner.get("epic") or ""), str(owner.get("task") or "")
    ignore = list(_SCOPE_IGNORED_PATHS)
    log_rel = _repo_relative_log_path(cwd, Path(log)) if log is not None else None
    if log_rel is not None:
        ignore.append(log_rel)
    try:
        return _load_dispatch_scope().plan_scope(
            cwd, epic=epic, task=task, allowed=tuple(allowed), ignore=ignore
        )
    except Exception as exc:  # a check that cannot run must not change a dispatch
        return None, _scope_error_note(exc)


def judge_scope(plan: Any, note: str | None) -> tuple[str, str | None, list[str]]:
    """After a write run: `(scope, scope_note, paths outside the list)`. Never raises.

    `scope` is `ok`, `violation` or `not_checked`; the note is set for `not_checked` only.
    """
    if plan is None:
        return "not_checked", note, []
    try:
        outside: list[str] = _load_dispatch_scope().check_scope(plan)
    except Exception as exc:  # a snapshot that fails must not change a dispatch
        return "not_checked", _scope_error_note(exc), []
    return ("violation" if outside else "ok"), None, outside


def scope_report(
    outside: Sequence[str], earlier: Sequence[str], *, run_failed: bool
) -> list[str]:
    """The report of a run with paths outside the list.

    A run that failed keeps its lines and gets the paths after them. A run that would have been `ok`
    starts with `scope_violation: <n> paths outside Allowed files`, then the paths, then its lines.
    """
    lines = [f"outside Allowed files: {path}" for path in outside]
    if run_failed:
        return [*earlier, *lines]
    heading = f"scope_violation: {len(outside)} paths outside Allowed files"
    return [heading, *lines, *earlier]


def _with_scope(
    result: DispatchResult, scope: str, note: str | None, outside: Sequence[str]
) -> DispatchResult:
    if result.attempts == 0:
        # No worker ran, so there is no run to compare the tree with.
        return replace(result, scope="not_checked", scope_note="no worker started")
    if scope != "violation":
        return replace(result, scope=scope, scope_note=note)
    failed = result.status != "ok"
    report = scope_report(outside, result.report, run_failed=failed)
    if failed:
        return replace(result, scope=scope, report=report)
    return replace(
        result,
        status="scope_violation",
        exit_code=1,
        reason="outside_allowed_files",
        scope=scope,
        report=report,
    )


def _scope_checked(
    func: Callable[..., DispatchResult],
) -> Callable[..., DispatchResult]:
    """Compare the tree before and after a write dispatch with the Allowed files of its task.

    Sits under `_ledgered`, so the ledger and the caller see one final status. Nothing is reverted.
    """

    @functools.wraps(func)
    def wrapper(binding: PersonaBinding, mode: str, **kwargs: Any) -> DispatchResult:
        cwd = kwargs.get("cwd")
        if mode != "write" or cwd is None:
            return func(binding, mode, **kwargs)
        plan, note = plan_scope_check(
            Path(cwd),
            kwargs.get("owner"),
            kwargs.get("allowed") or (),
            kwargs.get("log"),
        )
        result = func(binding, mode, **kwargs)
        return _with_scope(result, *judge_scope(plan, note))

    return wrapper


@_ledgered
@_scope_checked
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
    min_free_disk_gb: float | None = None,
    disk_check_interval: float = DEFAULT_DISK_WATCHDOG_INTERVAL_SECONDS,
    liveness_poll_interval: float = DEFAULT_LIVENESS_POLL_INTERVAL_SECONDS,
    require_json: bool = False,
    allowed: Sequence[str] = (),
) -> DispatchResult:
    """Acquire an agy profile lease, run preflight/launch with heartbeat, and rotate on clean quota/entitlement errors.

    `allowed` is read by `_scope_checked`: in write mode it replaces the list of the task file.
    """
    worker_owner: Mapping[str, Any] = owner if isinstance(owner, Mapping) else {}
    prompt_path = Path(prompt_file)
    prompt_text = prompt_path.read_text(encoding="utf-8")
    cwd_path = Path(cwd)
    if mode == "read-only":
        prompt_text = _attach_review_delta(prompt_text, cwd_path)
    log_path = Path(log)

    preflight_env = dict(os.environ)
    if extra_env:
        preflight_env.update(extra_env)
    eff_min_disk = _resolve_min_free_disk_gb(min_free_disk_gb, preflight_env)
    # 0.0, not None: a floor that is off must stay off when `_execute_launch` reads the environment.
    launch_min_disk = 0.0 if eff_min_disk is None else eff_min_disk
    if eff_min_disk is not None:
        disk_reason = "low_disk"
        try:
            disk_ok, free_gb = _check_free_disk_gb(cwd_path, eff_min_disk)
            disk_msg = (
                f"low_disk: free disk {free_gb:.2f} GiB < floor "
                f"{eff_min_disk:.2f} GiB (agy-low-disk-abort=1)"
            )
        except OSError as exc:
            disk_ok, disk_reason = False, "disk_check_failed"
            disk_msg = _disk_check_failed_message(cwd_path, eff_min_disk, exc)
        if not disk_ok:
            _write_preflight_low_disk_log(
                log_path, profile_label=binding.cli, message=disk_msg
            )
            return DispatchResult(
                status="low_disk",
                profile_used=None,
                attempts=0,
                exit_code=1,
                reason=disk_reason,
                report=[disk_msg],
                queued_seconds=0.0,
                exec_intervals=(),
            )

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
                        queued_seconds=0.0,
                        exec_intervals=(),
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
            min_free_disk_gb=launch_min_disk,
            disk_check_interval=disk_check_interval,
            liveness_poll_interval=liveness_poll_interval,
            require_json=require_json,
            worker_owner=worker_owner,
        )

    resolved_real_home = _pc.get_real_home(real_home)
    pool_cfg = _pool.load_pool_config(real_home=resolved_real_home)
    resolved_host: str | None = (
        _pool.detect_host_profile() if host_profile is _AUTO_HOST else host_profile  # type: ignore[assignment]
    )

    extra_agy_args = list(pool_cfg["agy_extra_args"])
    if not pool_cfg["pool"]:
        return _dispatch_direct_agy_locked(
            binding,
            mode,
            prompt_text=prompt_text,
            cwd_path=cwd_path,
            log_path=log_path,
            real_home=real_home,
            resolved_real_home=resolved_real_home,
            resolved_host=resolved_host,
            extra_env=extra_env,
            extra_agy_args=extra_agy_args,
            wait_seconds=wait_seconds,
            launcher=launcher,
            timeout_seconds=timeout_seconds,
            idle_timeout_seconds=idle_timeout_seconds,
            min_free_disk_gb=launch_min_disk,
            disk_check_interval=disk_check_interval,
            liveness_poll_interval=liveness_poll_interval,
            require_json=require_json,
            worker_owner=worker_owner,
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
    entitlement_skips: list[str] = []
    runtime_quota_skips: list[str] = []
    queued_seconds = 0.0
    exec_intervals: list[tuple[str, str]] = []
    brief = prompt_text

    while True:
        acq_start = time.monotonic()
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
            exclude_profiles=tried_profiles,
            required_model=binding.model_id,
        )
        queued_seconds += max(0.0, time.monotonic() - acq_start)

        if acq.profile is None:
            skipped_map = (
                dict(acq.skipped)
                if isinstance(getattr(acq, "skipped", None), Mapping)
                else {}
            )
            has_entitlement = bool(entitlement_skips) or any(
                why == "model_not_offered" for why in skipped_map.values()
            )
            has_non_entitlement = bool(runtime_quota_skips) or any(
                why not in ("model_not_offered", "excluded", "disabled")
                for why in skipped_map.values()
            )
            if has_entitlement and not has_non_entitlement:
                ent_report = [
                    f"Stopped: no agy pool profile offers model '{binding.model_id}'.",
                    *[
                        f"- {prof}: preflight model_not_offered ('{binding.model_id}' not offered)"
                        for prof, why in sorted(skipped_map.items())
                        if why == "model_not_offered"
                    ],
                    *[f"- {line}" for line in entitlement_skips],
                    "Options:",
                    "- refresh cached profile model lists: /d3nexus:dev-config profiles probe",
                    f"- switch {binding.persona}: /d3nexus:dev-config set {binding.persona} <alias> <effort>",
                ]
                return DispatchResult(
                    status="model_unavailable",
                    profile_used=None,
                    attempts=attempts,
                    exit_code=1,
                    reason="model_not_offered",
                    report=ent_report,
                    queued_seconds=round(queued_seconds, 3),
                    exec_intervals=tuple(exec_intervals),
                )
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
                queued_seconds=round(queued_seconds, 3),
                exec_intervals=tuple(exec_intervals),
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
                queued_seconds=round(queued_seconds, 3),
                exec_intervals=tuple(exec_intervals),
            )

        attempts += 1
        tried_profiles.add(profile)
        outcome, rc, preflight_passed, rotate_kind, attempt_interval = (
            _run_leased_attempt(
                profile=profile,
                model_id=binding.model_id,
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
                min_free_disk_gb=launch_min_disk,
                disk_check_interval=disk_check_interval,
                liveness_poll_interval=liveness_poll_interval,
                require_json=require_json,
                worker_owner=worker_owner,
            )
        )
        if attempt_interval is not None:
            exec_intervals.append(attempt_interval)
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
                    queued_seconds=round(queued_seconds, 3),
                    exec_intervals=tuple(exec_intervals),
                )
            return replace(
                outcome,
                queued_seconds=round(queued_seconds, 3),
                exec_intervals=tuple(exec_intervals),
            )
        if rotate_kind == "entitlement":
            entitlement_skips.append(
                f"{profile}: runtime agy rejected model '{binding.model_id}' (not recognized/entitled)"
            )
        else:
            runtime_quota_skips.append(profile)
            if mode == "write" and exec_intervals:
                prompt_text = f"{_resume_note(exec_intervals, log_path)}\n\n{brief}"
