#!/usr/bin/env python3
"""Run, show and store the result of the `epic` quality profile on the code of the base branch.

    base_gate.py run   [--base REF] [--epic-dir NAME] [--force]
    base_gate.py show  [--base REF] [--epic-dir NAME]
    base_gate.py store [--base REF] [--receipt PATH]

The result belongs to a state of the code, not to a commit: the code-tree fingerprint with every
path below `.devtool/` left out. It is kept in `<git common dir>/d3nexus/base-gate/<key>.json`
for seven days, so worktrees share it. The result is an early warning and no evidence: no gate
accepts it in place of its own run.

Exit codes: 0 go on, 1 a red check has no owner or an owner line is wrong, 2 the base cannot be read.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import math
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, TypeGuard

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import verify_polyglot_registry as vpr  # noqa: E402

SCHEMA_VERSION = 1
MAX_AGE_SEC = 7 * 24 * 3600
OUTPUT_LINES = 10
LINE_CHARS = 300
TAIL_BYTES = 65536
TERM_WAIT_SEC = 10
PROFILE = "epic"
REGISTRY = ".agents/quality/check_quality.json"
RECEIPT = "build/quality/gate4_receipt.json"
HOST_CODES = frozenset({"host_busy", "host_low_swap_disk", "host_oom_guard_kill"})
NO_RESULT = "no stored result for this code"
UNREADABLE = "the stored result is unreadable"
NOT_RECENT = "the stored result is not from the last 7 days"
WAITING = "base-gate: waiting for a run of the same code"
OWNER_LINE = re.compile(r"^(?:-\s+)?Base gate owner:\s*(.*)$")
OWNER_BODY = re.compile(r"^`?([\w.-]+):([\w.-]+)`?\s*->\s*`?(task_\d+)`?$")


@dataclass(frozen=True)
class BaseState:
    """What is known about the base: `pass`, `red`, `unknown`, `not_evaluated` or `not_configured`."""

    status: str
    red: tuple[str, ...] = ()
    detail: str = ""
    finished_at: float = 0.0

    @property
    def known(self) -> bool:
        return self.status in ("pass", "red")


NOT_CONFIGURED = BaseState("not_configured", detail=f"{REGISTRY} not found")


def _finite_number(value: object) -> TypeGuard[int | float]:
    """True for an int or float that is neither NaN, nor infinite, nor too large for a float."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def kit_version() -> str:
    return str(vpr.read_kit_provenance()["version"])


def store_dir(root: Path) -> Path | None:
    """The folder `base-gate` beside the quality cache of the repository; None outside a git repository."""
    cache = vpr._load_capability_cache()
    cache_root = cache.cache_root(root) if cache is not None else None
    return None if cache_root is None else cache_root.parent / "base-gate"


def code_key(root: Path, ref: str) -> str:
    """The code-tree fingerprint of `ref` without anything below `.devtool/`."""
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "ls-tree",
            "-r",
            "-z",
            "--name-only",
            ref,
            "--",
            ".devtool",
        ],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git ls-tree failed for ref '{ref}': {err}")
    excluded = {
        vpr._normalize_repo_rel_path(raw.decode("utf-8", errors="surrogateescape"))
        for raw in proc.stdout.split(b"\x00")
        if raw
    }
    return str(vpr.compute_code_tree_fingerprint(root, ref, extra_excluded=excluded))


def _write(path: Path, base_sha: str | None, payload: Mapping[str, Any]) -> None:
    """Write the whole result file in one step."""
    vpr._atomic_write_json(
        path,
        {
            "schema": SCHEMA_VERSION,
            "base_sha": base_sha,
            "kit_version": kit_version(),
            **payload,
        },
    )


@contextlib.contextmanager
def _locked(path: Path, *, wait: bool) -> Iterator[bool]:
    """Hold the lock of the result file; the kernel drops it when the process ends."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path.with_suffix(".lock"), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held = True
        except BlockingIOError:
            held = False
        if not held and wait:
            print(WAITING, file=sys.stderr, flush=True)
            fcntl.flock(fd, fcntl.LOCK_EX)
            held = True
        yield held
    finally:
        os.close(fd)


def resolve_base(root: Path, explicit: str | None) -> str:
    registry = vpr._read_json_safe(root / REGISTRY, {})
    ref, err = vpr._resolve_and_verify_base_ref(root, registry, explicit)
    if ref is None:
        raise RuntimeError(err or "no base branch found")
    return str(ref)


def _read(path: Path, now: float | None = None) -> BaseState:
    """The state of one result file: its verdict, or why it cannot be used."""
    if not path.is_file():
        return BaseState("unknown", detail=NO_RESULT)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        schema, stored_kit = data["schema"], data["kit_version"]
        verdict, finished = data["verdict"], data["finished_at"]
        names = sorted(entry["check"] for entry in data["red"])
        if (
            not {"base_sha", "source"} <= data.keys()
            or verdict not in ("PASS", "RED")
            or not _finite_number(finished)
            or not all(isinstance(name, str) for name in names)
            or bool(names) != (verdict == "RED")
        ):
            raise ValueError(path.name)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return BaseState("unknown", detail=UNREADABLE)
    running = kit_version()
    if schema != SCHEMA_VERSION or stored_kit != running or running == "unknown":
        return BaseState(
            "unknown",
            detail=f"stored by kit {stored_kit}, the running kit is {running}",
        )
    age = (time.time() if now is None else now) - finished
    if age < 0 or age > MAX_AGE_SEC:
        return BaseState("unknown", detail=NOT_RECENT)
    return BaseState(
        "red" if names else "pass", red=tuple(names), finished_at=float(finished)
    )


def read_state(root: Path, base: str, *, now: float | None = None) -> BaseState:
    """The stored state for the code of `base`; it never runs a check and never takes the lock."""
    if not (root / REGISTRY).is_file():
        return NOT_CONFIGURED
    folder = store_dir(root)
    if folder is None:
        return BaseState("unknown", detail=NO_RESULT)
    return _read(folder / f"{code_key(root, base)}.json", now)


def _checkout_problem(root: Path, key: str, base: str) -> str:
    """Why the checkout cannot stand for the code of the base, or an empty string."""
    if code_key(root, "HEAD") != key:
        return f"HEAD holds code changes that {base} lacks"
    _, dirty = vpr._check_clean_working_tree(root)
    files = [
        p for p in dirty if not vpr._normalize_repo_rel_path(p).startswith(".devtool/")
    ]
    return f"uncommitted changes in {', '.join(files[:5])}" if files else ""


def _quality_run(root: Path, base: str) -> str:
    """Stdout of the `epic` profile run without fail-fast; the receipt of the checkout comes back as it was."""
    receipt = root / RECEIPT
    kept = receipt.read_bytes() if receipt.is_file() else None
    command = [
        sys.executable,
        str(SCRIPTS / "verify_polyglot_registry.py"),
        REGISTRY,
        "--profile",
        PROFILE,
        "--base-ref",
        base,
        "--execute",
        "--no-fail-fast",
        "--epic",
        "base-gate",
    ]
    try:
        with subprocess.Popen(
            command,
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
        ) as proc:
            try:
                stdout, _ = proc.communicate()
            except BaseException:
                _end(proc)
                raise
    finally:
        if kept is None:
            receipt.unlink(missing_ok=True)
        else:
            vpr._atomic_write_bytes(receipt, kept)
    return stdout


def _end(proc: subprocess.Popen[str]) -> None:
    """End the quality runner with SIGTERM, which lets it reap its checks, and with SIGKILL after TERM_WAIT_SEC."""
    proc.terminate()
    try:
        proc.communicate(timeout=TERM_WAIT_SEC)
    except subprocess.TimeoutExpired:
        proc.kill()


def _tail(path: Path) -> list[str]:
    """The last non-empty lines of a log file, each cut to LINE_CHARS."""
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        handle.seek(max(0, handle.tell() - TAIL_BYTES))
        text = handle.read().decode("utf-8", errors="replace")
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    return [line[:LINE_CHARS] for line in lines[-OUTPUT_LINES:]]


def _output(
    root: Path, provider: Mapping[str, Any], check: Mapping[str, Any]
) -> list[str]:
    refs = set(check.get("evidence_refs") or [])
    for item in provider.get("evidence") or []:
        location = item.get("location")
        if item.get("id") in refs and location and (root / location).is_file():
            return _tail(root / location)
    return [str(check.get("summary") or check.get("status") or "")[:LINE_CHARS]]


def _red_checks(root: Path, run_stdout: str) -> tuple[list[dict[str, Any]], str]:
    """The red checks of a run as `{"check", "output"}` entries, or `([], reason)` when the run could not judge the base."""
    try:
        result = json.loads(run_stdout)
        providers = [
            p for p in result["aggregated"]["providers"] if isinstance(p, Mapping)
        ]
    except (ValueError, KeyError, TypeError):
        return [], "the quality run printed no provider result"
    blockers = [b for b in result.get("findings") or [] if isinstance(b, Mapping)]
    for provider in providers:
        blockers += [
            b for b in provider.get("blockers") or [] if isinstance(b, Mapping)
        ]
        blockers += [
            c["blocker"]
            for c in provider.get("checks") or []
            if isinstance(c.get("blocker"), Mapping)
        ]
    for blocker in blockers:
        if blocker.get("code") in HOST_CODES:
            return [], str(blocker.get("message") or blocker["code"])
    red: dict[str, dict[str, Any]] = {}
    for provider in providers:
        name = str(provider.get("provider_id") or provider.get("id") or "")
        checks = [c for c in provider.get("checks") or [] if isinstance(c, Mapping)]
        for check in checks:
            if check.get("status") in ("FAIL", "BLOCKED"):
                red[f"{name}:{check.get('id')}"] = {
                    "check": f"{name}:{check.get('id')}",
                    "output": _output(root, provider, check),
                }
        covered = {c.get("id") for c in checks}
        for blocker in provider.get("blockers") or []:
            capability = (
                blocker.get("capability") if isinstance(blocker, Mapping) else None
            )
            if capability and capability not in covered:
                red[f"{name}:{capability}"] = {
                    "check": f"{name}:{capability}",
                    "output": [str(blocker.get("message") or "")[:LINE_CHARS]],
                }
    if red:
        return [red[name] for name in sorted(red)], ""
    if result.get("status") == "PASS" and providers:
        return [], ""
    message = next((str(b["message"]) for b in blockers if b.get("message")), "")
    return [], message or f"the quality run ended with status {result.get('status')}"


def _unjudged(stored: BaseState, reason: str) -> BaseState:
    """The stored result with the reason that nothing new was learned, else a state that was not evaluated."""
    if stored.known:
        return replace(stored, detail=reason)
    return BaseState("not_evaluated", detail=reason)


def run_gate(root: Path, base: str, *, force: bool = False) -> BaseState:
    """The state of the base: the stored one, or the result of one `epic` run under the lock of the code state."""
    if not (root / REGISTRY).is_file():
        return NOT_CONFIGURED
    folder = store_dir(root)
    if folder is None:
        return BaseState("unknown", detail=NO_RESULT)
    key = code_key(root, base)
    base_sha = vpr._git_ref_commit(root, base)
    if base_sha is None:
        raise RuntimeError(f"{base} is not a commit")
    path = folder / f"{key}.json"
    stored = _read(path)
    if stored.known and not force:
        return stored
    with _locked(path, wait=True):
        stored = _read(path)
        if stored.known and not force:
            return stored
        problem = _checkout_problem(root, key, base)
        if problem:
            return _unjudged(stored, f"nothing was run: {problem}")
        run_stdout = _quality_run(root, base)
        problem = _checkout_problem(root, key, base)
        if problem:
            return _unjudged(stored, f"not evaluated: after the run, {problem}")
        red, reason = _red_checks(root, run_stdout)
        if reason:
            return _unjudged(stored, f"not evaluated: {reason}")
        finished = time.time()
        verdict = {"verdict": "RED" if red else "PASS", "red": red}
        _write(path, base_sha, {**verdict, "finished_at": finished, "source": "run"})
        return BaseState(
            "red" if red else "pass",
            red=tuple(entry["check"] for entry in red),
            finished_at=finished,
        )


def store_from_receipt(root: Path, base: str, receipt_path: Path) -> str:
    """Keep a certified receipt as the result of the landed base; never waits and never replaces a later result."""
    data = vpr._read_receipt(receipt_path)
    stamp, sha = data.get("timestamp"), str(data.get("repository_sha") or "")
    if (
        data.get("status") != "PASS"
        or data.get("profile") != PROFILE
        or data.get("gate4_complete") is not True
        or not _finite_number(stamp)
        or not sha
    ):
        return "no complete receipt"
    key = code_key(root, base)
    try:
        covered = code_key(root, sha)
    except RuntimeError:
        covered = ""
    if covered != key:
        return f"the receipt covers other code than {base}"
    folder = store_dir(root)
    if folder is None:
        raise RuntimeError("not a git repository")
    path = folder / f"{key}.json"
    with _locked(path, wait=False) as held:
        if not held:
            return f"a run for the code of {base} is in progress"
        stored = _read(path)
        if stored.known and stored.finished_at > stamp:
            return "a newer result is stored"
        verdict = {"verdict": "PASS", "red": [], "finished_at": float(stamp)}
        _write(path, vpr._git_ref_commit(root, base), {**verdict, "source": "land"})
    return "stored"


def check_owners(
    hld_text: str, task_stems: Sequence[str]
) -> tuple[dict[str, str], list[str]]:
    """The owner of each red check named by the `Base gate owner:` lines outside code fences, and the problems found."""
    owners: dict[str, str] = {}
    problems: list[str] = []
    fenced = False
    for raw in hld_text.splitlines():
        line = raw.strip()
        if line.startswith(("```", "~~~")):
            fenced = not fenced
            continue
        found = None if fenced else OWNER_LINE.match(line)
        if found is None:
            continue
        body = OWNER_BODY.match(found.group(1).strip())
        if body is None:
            problems.append(
                "malformed line, expected 'Base gate owner: <provider>:<capability> "
                f"-> task_NN': {line}"
            )
            continue
        name, task = f"{body.group(1)}:{body.group(2)}", body.group(3)
        if any(stem == task or stem.startswith(f"{task}_") for stem in task_stems):
            owners.setdefault(name, task)
        else:
            problems.append(f"{name}: owner {task} is not a task of this epic")
    return owners, problems


def epic_texts(root: Path, epic_dir: str) -> tuple[str, list[str]]:
    """The design document of the epic and the stems of its task files."""
    folder = root / ".devtool" / "epic" / epic_dir
    for name in (f"{epic_dir}.md", f"{epic_dir}.en.md"):
        if (folder / name).is_file():
            stems = sorted(
                p.stem
                for p in folder.glob("task_*.md")
                if not p.name.endswith(".vi.md")
            )
            return (folder / name).read_text(encoding="utf-8"), stems
    raise RuntimeError(f"no design document for the epic {epic_dir} in {folder}")


def judge(
    state: BaseState, hld_text: str, task_stems: Sequence[str]
) -> tuple[str, list[str]]:
    """The `BASE_GATE:` line for a state and the problems that stop a go-on: wrong owner lines, red checks without an owner."""
    owners, problems = check_owners(hld_text, task_stems)
    if state.status == "pass":
        return "BASE_GATE: PASS", problems
    if state.status == "red":
        names = [f"{n} (owner {owners[n]})" if n in owners else n for n in state.red]
        problems += [
            f"{n} is red on the base and has no owner"
            for n in state.red
            if n not in owners
        ]
        return f"BASE_GATE: RED {', '.join(names)}", problems
    label = "NOT_CONFIGURED" if state.status == "not_configured" else "UNKNOWN"
    return f"BASE_GATE: {label} ({state.detail})", problems


def _report(state: BaseState, hld_text: str, task_stems: Sequence[str]) -> int:
    line, problems = judge(state, hld_text, task_stems)
    print(line)
    for problem in problems:
        print(problem)
    if state.detail and state.detail not in line:
        print(f"warning: {state.detail}", file=sys.stderr)
    return 1 if problems else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run, show or store the epic-profile result for the code of the base branch."
    )
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("run", "show", "store"):
        sub = modes.add_parser(mode)
        sub.add_argument(
            "--base",
            default=None,
            help="base branch (default: resolved like the quality runner)",
        )
        if mode == "store":
            sub.add_argument(
                "--receipt", default=None, help=f"receipt to store (default: {RECEIPT})"
            )
            continue
        sub.add_argument(
            "--epic-dir",
            default=None,
            help="epic name; its `Base gate owner:` lines are checked",
        )
        if mode == "run":
            sub.add_argument(
                "--force",
                action="store_true",
                help="run the checks again for a known result",
            )
    return parser


@contextlib.contextmanager
def _exit_on_signals() -> Iterator[None]:
    """Let SIGTERM and SIGHUP end the process through `SystemExit`, so that `finally` blocks run; the earlier handlers come back."""

    def stop(number: int, _frame: object) -> None:
        raise SystemExit(128 + number)

    earlier = {n: signal.signal(n, stop) for n in (signal.SIGTERM, signal.SIGHUP)}
    try:
        yield
    finally:
        for number, handler in earlier.items():
            signal.signal(number, handler)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    root = vpr._resolve_repo_root(Path.cwd())
    try:
        if not (root / REGISTRY).is_file():
            return _report(NOT_CONFIGURED, "", [])
        base = resolve_base(root, args.base)
        if args.mode == "store":
            receipt = Path(args.receipt) if args.receipt else root / RECEIPT
            print(f"base-gate: {store_from_receipt(root, base, receipt)}")
            return 0
        hld_text, stems = epic_texts(root, args.epic_dir) if args.epic_dir else ("", [])
        if args.mode == "run":
            with _exit_on_signals():
                state = run_gate(root, base, force=args.force)
        else:
            state = read_state(root, base)
        return _report(state, hld_text, stems)
    except (RuntimeError, OSError, ValueError) as exc:
        print(f"base-gate: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
