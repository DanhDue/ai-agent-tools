#!/usr/bin/env python3
"""Run a heavy command typed by hand in the same host queue as the quality gates.

    d3nexus heavy-run -- cargo test --workspace

The command waits until its cores fit beside the heavy steps that run on this host. After
`--max-wait` it runs anyway, with low priority and four Cargo jobs, so a caller with a time limit
of its own is never kept waiting without end. Inside a heavy step it runs at once.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

_QC_SCRIPTS = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "quality_check"
    / "resources"
    / "scripts"
)
if str(_QC_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_QC_SCRIPTS))

import _host_heavy_semaphore as sem  # type: ignore[import-not-found]  # noqa: E402

DEFAULT_MAX_WAIT_SECONDS = 600.0
LOW_PRIORITY_CARGO_JOBS = "4"


def _say(text: str) -> None:
    print(f"heavy-run: {text}", file=sys.stderr, flush=True)


def _run(command: Sequence[str], env: Mapping[str, str]) -> int:
    """Run the command, pass stop signals on and return its exit code as a shell would."""
    try:
        proc = subprocess.Popen(list(command), env=dict(env))
    except OSError as exc:
        _say(f"cannot run {command[0]}: {exc.strerror}")
        return 127
    for stop in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(stop, lambda signum, _frame: proc.send_signal(signum))
    # Ctrl-C reaches the child from the terminal; it decides how to end.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    code = proc.wait()
    return code if code >= 0 else 128 - code


def _project_root(cwd: Path) -> Path:
    return next((p for p in (cwd, *cwd.parents) if (p / ".git").exists()), cwd)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="d3nexus heavy-run", description=__doc__.splitlines()[0]
    )
    parser.add_argument(
        "--cores",
        type=float,
        help="Cores the command uses (default: 6)",
    )
    parser.add_argument(
        "--max-wait",
        type=float,
        default=DEFAULT_MAX_WAIT_SECONDS,
        metavar="SECONDS",
        help="Run with low priority after this wait (default: %(default)s)",
    )
    parser.add_argument("command", nargs=argparse.REMAINDER, metavar="-- COMMAND")
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("name a command after --")

    lock_dir = sem.resolve_lock_dir()
    slot_count = sem.resolve_heavy_slot_count(lock_dir=lock_dir)
    env = dict(os.environ)
    started = time.monotonic()
    try:
        with sem.acquire_heavy_capability_slot(
            slot_count=slot_count,
            lock_dir=lock_dir,
            provider_id="heavy_run",
            capability=Path(command[0]).name,
            repo_root=_project_root(Path.cwd()),
            is_aborted=lambda: time.monotonic() - started >= args.max_wait,
            on_wait_tick=lambda: _say(
                "waiting for "
                + ", ".join(s["step"] for s in sem.other_heavy_steps(lock_dir))
            ),
            cores=args.cores,
        ) as slot:
            if slot is not None:
                env["D3NEXUS_HEAVY_SLOT_HELD_DIR"] = str(lock_dir.resolve())
                env.setdefault("CARGO_BUILD_JOBS", str(sem.cargo_jobs(lock_dir, slot)))
            return _run(command, env)
    except sem.HeavySlotAbortedError:
        _say(f"no room after {args.max_wait:.0f}s; running with low priority")
        env.setdefault("CARGO_BUILD_JOBS", LOW_PRIORITY_CARGO_JOBS)
        return _run(["nice", "-n", "10", *command], env)


if __name__ == "__main__":
    sys.exit(main())
