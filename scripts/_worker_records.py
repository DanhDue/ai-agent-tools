#!/usr/bin/env python3
"""Records of running workers, orphan cleanup, and the one write lock per checkout (dispatch_truthfulness Unit 7).

A record names a worker and its supervisor by process id and start time, plus checkout, epic, task and
slot. It holds no profile name. An orphan is ended only when three facts hold: the kit wrote the record,
the worker still has the recorded start time, and the supervisor is gone. Names are never compared.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _process_safety  # noqa: E402
import persona_config  # noqa: E402

_PS_TIMEOUT_SECONDS = 5


class CheckoutBusy(RuntimeError):
    """A checkout cannot be used; the text is the reason that a caller prints."""


def records_dir(real_home: Path | str | None) -> Path:
    """The folder of worker records: `D3NEXUS_WORKER_DIR` when set, else `<real home>/.d3nexus/workers`."""
    override = os.environ.get("D3NEXUS_WORKER_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return persona_config.get_real_home(real_home) / ".d3nexus" / "workers"


def process_start_time(pid: int) -> str:
    """The start time of `pid` as `ps` prints it under a fixed locale and zone; `""` when it does not exist."""
    try:
        proc = subprocess.run(
            ["/bin/ps", "-o", "lstart=", "-p", str(pid)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
            timeout=_PS_TIMEOUT_SECONDS,
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC0"},
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return ""
    if proc.returncode != 0:
        return ""
    return " ".join(proc.stdout.split())


def _warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def write_record(
    pid: object,
    *,
    cwd: Path,
    owner: Mapping[str, Any],
    real_home: Path | str | None,
) -> Path | None:
    """Write `<pid>.json` for a worker just started by this process; `None` when no usable record can be made.

    A pid that is not an int above 1 (a mocked process) and a worker that has ended give `None`. So
    does every ordinary error, such as an unwritable folder, a folder that cannot be expanded, or a
    start time that cannot be read for a worker that runs, with one line on stderr;
    `KeyboardInterrupt` and `SystemExit` still pass. A worker is never stopped because its record
    failed.
    """
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 1:
        return None
    try:
        return _write_record(pid, cwd=cwd, owner=owner, real_home=real_home)
    except Exception as exc:
        _warn(f"worker record not written: {exc}")
        return None


def _write_record(
    pid: int,
    *,
    cwd: Path,
    owner: Mapping[str, Any],
    real_home: Path | str | None,
) -> Path | None:
    started = process_start_time(pid)
    supervisor_started = process_start_time(os.getpid())
    if not started or not supervisor_started:
        if _is_gone(pid):
            return None  # a worker that has ended needs no record
        whose = f"worker {pid}" if not started else "this process"
        raise RuntimeError(f"the start time of {whose} could not be read")
    slot = owner.get("slot")
    record = {
        "cwd": os.path.realpath(cwd),
        "epic": str(owner.get("epic") or ""),
        "pid": pid,
        "slot": slot if isinstance(slot, int) and not isinstance(slot, bool) else None,
        "started": started,
        "supervisor_pid": os.getpid(),
        "supervisor_started": supervisor_started,
        "task": str(owner.get("task") or ""),
    }
    directory = records_dir(real_home)
    path = directory / f"{pid}.json"
    staging = directory / f".{pid}.json.tmp"
    try:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        staging.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        os.replace(staging, path)
    except OSError:
        with contextlib.suppress(OSError):
            staging.unlink()
        raise
    return path


def remove_record(path: Path | None) -> None:
    """Remove a record; a missing file, or one that cannot be removed, changes nothing."""
    if path is None:
        return
    with contextlib.suppress(OSError):
        path.unlink()


def _worker_may_run(data: Mapping[str, Any]) -> bool:
    """True when the root process of a record's worker runs with the recorded start time.

    A process that exists while its start time cannot be read counts as running: an unreadable start
    time proves nothing. A record that names no process that could be a worker does not.
    """
    started, pid = data["started"], data["pid"]
    if not isinstance(started, str) or not started:
        return False
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 1:
        return False
    current = process_start_time(pid)
    return current == started or (not current and not _is_gone(pid))


def remove_ended_record(path: Path | None) -> None:
    """Remove a record unless the root process of its worker may still run.

    A worker that outlived its teardown keeps the record, so that `end_orphans` can find it later.
    A record that cannot be read, or whose worker is gone or has another start time, is removed. A
    worker that exists while its start time cannot be read keeps the record.
    """
    if path is None:
        return
    try:
        may_run = _worker_may_run(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError):
        may_run = False
    if not may_run:
        remove_record(path)


def _is_usable_record(data: object) -> bool:
    """True for a mapping with two process ids above 1 and three non-empty texts."""
    if not isinstance(data, dict):
        return False
    for key in ("pid", "supervisor_pid"):
        value = data.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 1:
            return False
    return all(
        isinstance(data.get(key), str) and data[key]
        for key in ("cwd", "started", "supervisor_started")
    )


def _read_record(path: Path) -> dict[str, Any] | None:
    """The record in `path`, or `None` with one warning when it cannot be used.

    A file that does not belong to this user was not written by this user's kit, because
    `D3NEXUS_WORKER_DIR` can name a shared folder: it is skipped and no process is touched.
    """
    try:
        if path.lstat().st_uid != os.getuid():
            _warn(f"unreadable worker record {path}: the file belongs to another user")
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _warn(f"unreadable worker record {path}: {exc}")
        return None
    if not _is_usable_record(data):
        _warn(f"unreadable worker record {path}: missing or invalid fields")
        return None
    return dict(data)


def _is_gone(pid: int) -> bool:
    """True only when the kernel says no process has this id; a probe that cannot tell is not "gone".

    An id that no process can have (`OverflowError`) is gone.
    """
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return True
    except OSError:
        return False
    return False


def end_orphans(cwd: Path, *, real_home: Path | str | None) -> list[int]:
    """End each worker of this checkout whose supervisor is dead; return the ids that were ended.

    A record of another checkout, or of a supervisor that is alive, is left alone. A start time that
    cannot be read counts as "gone" only when `os.kill(pid, 0)` says so; for a process that exists it
    is unknown, and the record is kept and no process is touched. A record whose worker has ended, or
    has another start time, is dropped, and no process is touched. A worker that survives
    `terminate_process_tree`, or a teardown that fails with an error, raises `CheckoutBusy` and
    keeps its record.
    """
    directory = records_dir(real_home)
    try:
        paths = sorted(directory.glob("*.json")) if directory.is_dir() else []
    except OSError as exc:
        _warn(f"worker records not read from {directory}: {exc}")
        return []
    checkout = os.path.realpath(cwd)
    ended: list[int] = []
    for path in paths:
        record = _read_record(path)
        if record is None or record["cwd"] != checkout:
            continue
        supervisor_pid = record["supervisor_pid"]
        supervisor_now = process_start_time(supervisor_pid)
        if supervisor_now == record["supervisor_started"]:
            continue
        if not supervisor_now and not _is_gone(supervisor_pid):
            continue  # a failed probe of a supervisor that exists: unknown, not dead
        pid = record["pid"]
        current = process_start_time(pid)
        if current != record["started"]:
            if current:
                _warn(f"dropped worker record {pid}: start time changed")
            elif not _is_gone(pid):
                _warn(f"kept worker record {pid}: its start time could not be read")
                continue
            remove_record(path)
            continue
        try:
            result = _process_safety.terminate_process_tree(pid)
        except Exception as exc:
            raise CheckoutBusy(
                f"orphan worker {pid} could not be ended: {exc}"
            ) from exc
        if result.surviving_pids:
            raise CheckoutBusy(f"orphan worker {pid} could not be ended")
        remove_record(path)
        print(
            f"ended orphan worker {pid} "
            f"(epic={record.get('epic')} task={record.get('task')} slot={record.get('slot')})",
            file=sys.stderr,
        )
        ended.append(pid)
    return ended


@contextlib.contextmanager
def checkout_guard(cwd: Path, *, real_home: Path | str | None) -> Iterator[None]:
    """Hold the write lock of a checkout, end its orphans, and run the caller under that lock.

    The lock is `dispatch-write-<key>.lock` in the persona lock folder, never inside the checkout.
    Closing the file releases it, so a supervisor that dies frees it.
    """
    key = hashlib.sha256(os.path.realpath(cwd).encode("utf-8")).hexdigest()[:16]
    lock_dir = persona_config.resolve_persona_lock_dir(real_home)
    handle = open(lock_dir / f"dispatch-write-{key}.lock", "a+", encoding="utf-8")  # noqa: SIM115
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise CheckoutBusy(
                "another write-mode dispatch holds this checkout"
            ) from None
        end_orphans(cwd, real_home=real_home)
        yield
    finally:
        handle.close()
