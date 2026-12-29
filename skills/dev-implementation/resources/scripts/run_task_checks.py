#!/usr/bin/env python3
"""Run a task's Verification rows and record the outcome as evidence.

Usage:
  run_task_checks.py red    <task mirror> [--timeout 1800]
  run_task_checks.py verify <task mirror> [--timeout 1800]
  run_task_checks.py status <task mirror>   (read-only: print the recorded runs and the done-gate verdict)

The red, measure and verify modes end with one line:
  TASK_CHECKS: mode=<mode> result=<PASS|FAIL> passed=<n> failed=<n> blocked=<n> failing=<ids|none>

Exit codes: 0 every row passed (status: the done gate passes); 1 a row failed (evidence still written) or
the done gate fails; 2 usage error or a task
file the parser rejects (no evidence written).
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import fcntl
import hashlib
import importlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from datetime import datetime, timezone

try:
    from datetime import UTC
except ImportError:
    UTC = timezone.utc  # type: ignore[attr-defined]
from pathlib import Path
from typing import Any, cast

_SCRIPTS_DIR = Path(__file__).resolve().parent


def _module_origin_matches(mod: Any, target: Path) -> bool:
    mod_file = getattr(mod, "__file__", None)
    if not isinstance(mod_file, str) or not mod_file:
        return False
    try:
        return Path(mod_file).resolve() == target.resolve()
    except OSError:
        return False


def _load_module_from_path(
    name: str,
    module_path: Path,
    *,
    search_dirs: Sequence[Path] = (),
) -> Any:
    resolved = module_path.resolve()
    if not resolved.is_file():
        raise ModuleNotFoundError(f"No module named {name!r}", name=name)
    existing = sys.modules.get(name)
    if existing is not None and _module_origin_matches(existing, resolved):
        return existing
    added_dirs: list[str] = []
    for candidate_dir in (resolved.parent, *search_dirs):
        dir_str = str(candidate_dir.resolve())
        if dir_str not in sys.path:
            sys.path.insert(0, dir_str)
            added_dirs.append(dir_str)
    try:
        spec = importlib.util.spec_from_file_location(name, resolved)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load module {name!r} from {resolved}")
        mod = importlib.util.module_from_spec(spec)
        prev = sys.modules.get(name)
        sys.modules[name] = mod
        try:
            spec.loader.exec_module(mod)
        except Exception:
            if prev is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = prev
            raise
        return mod
    finally:
        for dir_str in reversed(added_dirs):
            while dir_str in sys.path:
                sys.path.remove(dir_str)


_ed: Any = _load_module_from_path("_epic_docs", _SCRIPTS_DIR / "_epic_docs.py")
is_task_markdown: Any = _ed.is_task_markdown
iter_task_files: Any = _ed.iter_task_files
resolve_epic_doc: Any = _ed.resolve_epic_doc

_slr: Any = _load_module_from_path(
    "_stack_lifecycle_registry", _SCRIPTS_DIR / "_stack_lifecycle_registry.py"
)
_rr: Any = _load_module_from_path("result_reports", _SCRIPTS_DIR / "result_reports.py")
_cbt: Any = _load_module_from_path(
    "check_bdd_traceability", _SCRIPTS_DIR / "check_bdd_traceability.py"
)
extract_covers_ids: Any = _cbt.extract_covers_ids

_tc: Any = _load_module_from_path("task_contract", _SCRIPTS_DIR / "task_contract.py")
CONTROL_TOKENS: set[str] = _tc.CONTROL_TOKENS
ContractError: type[Exception] = _tc.ContractError
EpicLayout: Any = _tc.EpicLayout
Row: Any = _tc.Row
changed_paths: Any = _tc.changed_paths
epic_layout: Any = _tc.epic_layout
evaluate_done_gate: Any = _tc.evaluate_done_gate
existing_test_modifications: Any = _tc.existing_test_modifications
fingerprint: Any = _tc.fingerprint
git_run: Any = _tc.git_run
integrity_mode: Any = _tc.integrity_mode
load_evidence: Any = _tc.load_evidence
parse_allowed_files: Any = _tc.parse_allowed_files
parse_evidence_files: Any = _tc.parse_evidence_files
parse_protected_paths: Any = _tc.parse_protected_paths
parse_verification: Any = _tc.parse_verification
path_matches: Any = _tc.path_matches
program_of: Any = _tc.program_of
red_command_could_not_run: Any = _tc.red_command_could_not_run
row_problems: Any = _tc.row_problems
save_evidence: Any = _tc.save_evidence
load_failure: Any = _slr.load_failure

KIT_ROOT = Path(__file__).resolve().parents[4]
# The only value of `red_kind`: the test file of a passed RED row did not load.
LOAD_FAILURE = "load-failure"


_WORKTREE_STORAGE_LOCK = threading.Lock()
_CHECK_EXPOSURE_LOCK = threading.Lock()


def _load_check_exposure() -> Any | None:
    with _CHECK_EXPOSURE_LOCK:
        scripts_dir = KIT_ROOT / "scripts"
        module_path = scripts_dir / "check_exposure.py"
        if not module_path.is_file():
            return None
        try:
            return _load_module_from_path(
                "check_exposure", module_path, search_dirs=(scripts_dir,)
            )
        except (ImportError, OSError, SyntaxError, RuntimeError):
            return None


def _mask_output_tail(lines: list[str]) -> list[str]:
    mod = _load_check_exposure()
    if mod is None:
        return lines
    pattern = mod.profile_pattern()
    if pattern is None:
        return lines
    return [str(pattern.sub("<profile>", line)) for line in lines]


def _load_worktree_storage() -> Any | None:
    with _WORKTREE_STORAGE_LOCK:
        module_path = KIT_ROOT / "scripts" / "_worktree_storage.py"
        if not module_path.is_file():
            return None
        try:
            return _load_module_from_path("_worktree_storage", module_path)
        except (ImportError, OSError, SyntaxError, RuntimeError):
            return None


def kit_env(root: Path | None = None, command: str | None = None) -> dict[str, str]:
    env = dict(os.environ)
    ws = _load_worktree_storage()
    if root is not None and ws is not None:
        command_projects = ws.uv_projects_in_shell(command) if command else ()
        env, outcome = ws.build_command_python_env(
            root, env, command_projects=command_projects
        )
        if outcome == "ambiguous":
            print(
                "run_task_checks: python isolation not applied (ambiguous project); "
                "name it with uv --directory <dir>",
                file=sys.stderr,
            )
    if ws is not None:
        env = ws.apply_python_quality_limits(ws.build_toolchain_env(env))
        if root is not None:
            env = ws.apply_worktree_tokens(env, root)
    env["D3NEXUS_KIT"] = str(KIT_ROOT)
    bin_dir = str(KIT_ROOT / "bin")
    current_path = env.get("PATH", "")
    env["PATH"] = f"{bin_dir}{os.pathsep}{current_path}" if current_path else bin_dir
    return env


section: Any = _tc.section
strip_wrappers: Any = _tc.strip_wrappers

ReportError: type[Exception] = _rr.ReportError
digest: Any = _rr.digest
load_files: Any = _rr.load_files
report_files: Any = _rr.report_files

UsageError: type[Exception] = _cbt.UsageError
load_scenarios: Any = _cbt.load_scenarios

TAIL_LINES = 25
VERIFY_PHASES = ("GREEN", "REGRESSION", "TIER-B", "TIER-C")
# Phases whose rows execute test suites; static checks (TIER-B) and MEASURE never take the test-state lock.
TEST_STATE_PHASES = ("RED", "GREEN", "REGRESSION", "TIER-C")
TEST_STATE_HELD_ENV = "D3NEXUS_TEST_STATE_LOCK_HELD"
STATE_LOCK_POLL_SECONDS = 0.25
_LOCK_BUSY_ERRNOS = frozenset({errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES})
_LOCK_UNSUPPORTED_ERRNOS = frozenset({errno.ENOSYS, errno.ENOLCK})
_STATE_LOCK_WARNED: list[bool] = []
STALE = "results not produced by this run"

INVALID_PYTEST_RED_REASON = (
    "Invalid pytest RED phase: must fail on a collected test (exit 1 or 2), "
    "not missing file (exit 4) or zero selected tests (exit 5)."
)

FORBIDDEN_MARKERS = (
    re.compile(r"ERROR:\s*file or directory not found", re.IGNORECASE),
    re.compile(r"collected\s+0\s+items", re.IGNORECASE),
    re.compile(r"/\s*0\s+selected\b", re.IGNORECASE),
)
POSITIVE_FAILURE_SUMMARY = re.compile(
    r"\b([1-9]\d*)\s+(?:failed|error|errors)\b", re.IGNORECASE
)
COVERS_LINE_RE = re.compile(r"^\s*(?:[-*]\s+)?\**Covers\**\s*:\**\s*(.*)$")
ID_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9-])[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-[0-9]+(?![A-Za-z0-9])"
)


def is_pytest_command(command: str) -> bool:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return False
    subcommands: list[list[str]] = []
    current: list[str] = []
    for token in tokens:
        if token in CONTROL_TOKENS:
            if current:
                subcommands.append(current)
                current = []
        else:
            current.append(token)
    if current:
        subcommands.append(current)

    for sub in subcommands:
        sub = strip_wrappers(sub)
        if not sub:
            continue
        prog = Path(sub[0]).name
        if prog == "pytest":
            return True
        if (
            (prog in ("python", "python3") or prog.startswith("python3."))
            and len(sub) >= 3
            and sub[1] == "-m"
            and sub[2] == "pytest"
        ):
            return True
    return False


def validate_pytest_red(
    command: str, exit_code: int | None, output_text: str
) -> str | None:
    """Evaluate whether a pytest RED execution is genuine.

    Returns None if valid or not a pytest command.
    Returns INVALID_PYTEST_RED_REASON if it is an invalid pytest RED run.
    """
    if not is_pytest_command(command):
        return None
    if exit_code not in (1, 2):
        return INVALID_PYTEST_RED_REASON
    for marker in FORBIDDEN_MARKERS:
        if marker.search(output_text):
            return INVALID_PYTEST_RED_REASON
    if not POSITIVE_FAILURE_SUMMARY.search(output_text):
        return INVALID_PYTEST_RED_REASON
    return None


def parse_covers(text: str) -> list[str]:
    return extract_covers_ids(text)


def core_sections(text: str) -> tuple[str | None, str | None, str | None, list[str]]:
    return (
        section(text, "Files"),
        section(text, "Verification"),
        _tc.normalize_dod_for_tamper(section(text, "Definition of Done")),
        parse_covers(text),
    )


def check_task_tamper(task_path: Path | str, layout: EpicLayout) -> None:
    path = Path(task_path)
    features_task = layout.root / ".devtool" / "features" / path.name
    if not features_task.is_file():
        features_task = layout.root / ".devtool" / "features" / "done" / path.name

    if not features_task.is_file():
        return

    active_text = features_task.read_text(encoding="utf-8")
    active_core = core_sections(active_text)

    mirror_text = path.read_text(encoding="utf-8")
    mirror_core = core_sections(mirror_text)

    if active_core != mirror_core:
        raise ContractError(
            f"TASK_TAMPERED_ERROR: active task '{features_task.name}' core sections altered from epic mirror"
        )

    head_text = committed_text(layout.root, path)
    if head_text is not None:
        head_core = core_sections(head_text)
        if active_core != head_core or mirror_core != head_core:
            raise ContractError(
                f"TASK_TAMPERED_ERROR: task '{path.name}' core sections altered from HEAD"
            )


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def fresh_reports(path: str, root: Path, since: float) -> list[Path]:
    """The report files under a results path that were written at or after `since`; older ones never count."""
    try:
        files = report_files(path, root)
    except ReportError:
        return []
    return [file for file in files if file.stat().st_mtime >= since]


OUTPUT_DIR_FLAGS = ("--junitxml", "--junit-xml", "--test-reporter-destination")


def ensure_output_dirs(command: str, root: Path) -> None:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        tokens = command.split()

    i = 0
    while i < len(tokens):
        token = tokens[i]
        target_path_str: str | None = None
        for flag in OUTPUT_DIR_FLAGS:
            if token == flag:
                if i + 1 < len(tokens):
                    target_path_str = tokens[i + 1]
                    i += 1
                break
            elif token.startswith(f"{flag}="):
                target_path_str = token[len(flag) + 1 :]
                break
        if target_path_str:
            target_path = Path(target_path_str)
            if not target_path.is_absolute():
                target_path = root / target_path
            target_path.parent.mkdir(parents=True, exist_ok=True)
        i += 1


_HEAVY_CARGO_RE = re.compile(
    r"(?:^|[\s;&|(])cargo(?:\s+\+\S+)?\s+"
    r"(?:test|nextest|clippy|check|build|run|bench|doc|llvm-cov|xtask)\b"
)
# pytest and mypy as a word of their own: `uv run pytest`, `python -m mypy`,
# `.venv/bin/pytest`; never `pytest-cov`, `dmypy` or `tests/test_mypy.py`.
_HEAVY_PYTHON_RE = re.compile(r"(?:^|[\s;&|(/])(pytest|py\.test|mypy)(?=$|[\s;&|)])")
_HEAVY_SEMAPHORE_PATH = (
    KIT_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "scripts"
    / "_host_heavy_semaphore.py"
)


def heavy_command_tool(command: str) -> str | None:
    """Return the heavy tool a row runs (`cargo`, `pytest`, `mypy`), or None."""
    if _HEAVY_CARGO_RE.search(command) is not None:
        return "cargo"
    match = _HEAVY_PYTHON_RE.search(command)
    if match is None:
        return None
    return "pytest" if match.group(1) == "py.test" else match.group(1)


def is_heavy_command(command: str) -> bool:
    """Return True when a row compiles or tests Rust, or runs pytest or mypy."""
    return heavy_command_tool(command) is not None


def _load_heavy_semaphore() -> Any | None:
    if not _HEAVY_SEMAPHORE_PATH.is_file():
        return None
    try:
        return _load_module_from_path("_host_heavy_semaphore", _HEAVY_SEMAPHORE_PATH)
    except (ImportError, OSError, SyntaxError, RuntimeError):
        return None


@contextlib.contextmanager
def heavy_slot(
    command: str, root: Path, wait_stats: dict[str, float] | None = None
) -> Iterator[Path | None]:
    """Hold a host heavy slot for cargo, pytest and mypy rows; yield the held lock dir.

    `wait_stats` receives `slot_wait_seconds` once a slot is held.
    """
    tool = heavy_command_tool(command)
    sem = _load_heavy_semaphore() if tool is not None else None
    if sem is None:
        yield None
        return
    lock_dir = sem.resolve_lock_dir()
    announced: list[bool] = []

    def _announce_wait() -> None:
        if not announced:
            announced.append(True)
            print(
                "run_task_checks: waiting for a host heavy slot",
                file=sys.stderr,
                flush=True,
            )

    slot_stats: dict[str, float] = {}
    with sem.acquire_heavy_capability_slot(
        slot_count=sem.resolve_heavy_slot_count(lock_dir=lock_dir),
        lock_dir=lock_dir,
        provider_id="run_task_checks",
        capability=tool or "cargo",
        repo_root=root,
        on_wait_tick=_announce_wait,
        wait_stats=slot_stats,
    ) as slot_idx:
        if slot_idx is not None and wait_stats is not None:
            wait_stats["slot_wait_seconds"] = slot_stats["slot_wait_seconds"]
        yield None if slot_idx is None else lock_dir.resolve()


def registry_test_state_isolation(root: Path) -> str:
    """The project's `test_state_isolation` (`slot` or `shared`); a missing or unreadable key means `shared`."""
    try:
        data = json.loads(
            (root / ".agents" / "quality" / "check_quality.json").read_text(
                encoding="utf-8"
            )
        )
    except (OSError, ValueError):
        return "shared"
    value = data.get("test_state_isolation") if isinstance(data, dict) else None
    return "slot" if value == "slot" else "shared"


def state_lock_wanted(
    root: Path, phase: str | None, env: Mapping[str, str] | None = None
) -> bool:
    """True when a row of `phase` run in `root` must hold the repository test-state lock.

    Only rows that execute tests, inside a pool slot of a project that has not opted out with
    `test_state_isolation: slot`. `D3NEXUS_TEST_STATE_LOCK` `0` or `1` overrides everything but the
    phase. Under `VERIFY_SH_ACTIVE=1` or pytest the lock is off unless `D3NEXUS_LOCK_DIR` or
    `D3NEXUS_TEST_STATE_LOCK` is set, as for the heavy slots.
    """
    if phase not in TEST_STATE_PHASES:
        return False
    active = os.environ if env is None else env
    override = (active.get("D3NEXUS_TEST_STATE_LOCK") or "").strip()
    if override in ("0", "1"):
        return override == "1"
    hermetic = active.get("VERIFY_SH_ACTIVE") == "1" or bool(
        active.get("PYTEST_CURRENT_TEST")
    )
    explicit = any(
        (active.get(key) or "").strip()
        for key in ("D3NEXUS_LOCK_DIR", "D3NEXUS_TEST_STATE_LOCK")
    )
    if hermetic and not explicit:
        return False
    if registry_test_state_isolation(root) == "slot":
        return False
    ws = _load_worktree_storage()
    return ws is not None and bool(ws.worktree_tokens(root).get("D3NEXUS_SLOT"))


def state_lock_path(root: Path, lock_dir: Path) -> Path:
    """`<lock_dir>/test-state-<key>.lock`; the key names the repository, so all its worktrees share it."""
    try:
        common = git_run(root, "rev-parse", "--git-common-dir").decode().strip()
    except ContractError:
        common = ""
    identity = os.path.realpath(root / common)
    key = hashlib.sha256(os.fsencode(identity)).hexdigest()[:16]
    return lock_dir / f"test-state-{key}.lock"


def _warn_state_lock_unavailable(err: OSError) -> None:
    if not _STATE_LOCK_WARNED:
        _STATE_LOCK_WARNED.append(True)
        print(
            f"run_task_checks: test-state lock unavailable ({err}); proceeding unlocked",
            file=sys.stderr,
            flush=True,
        )


def _acquire_state_lock(lock_path: Path) -> tuple[int | None, float]:
    """Take the exclusive flock of `lock_path` by polling, so the first wait is announced once.

    Returns the open descriptor and the seconds waited (0.0 when the lock was free); the
    descriptor is None when the filesystem cannot lock (warned once).
    """
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
    except OSError as err:
        _warn_state_lock_unavailable(err)
        return None, 0.0
    announced = False
    started = time.monotonic()
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd, (time.monotonic() - started) if announced else 0.0
        except OSError as err:
            if err.errno in _LOCK_BUSY_ERRNOS:
                if not announced:
                    announced = True
                    print(
                        "run_task_checks: waiting for the repository test-state lock",
                        file=sys.stderr,
                        flush=True,
                    )
                time.sleep(STATE_LOCK_POLL_SECONDS)
                continue
            os.close(fd)
            if err.errno in _LOCK_UNSUPPORTED_ERRNOS:
                _warn_state_lock_unavailable(err)
                return None, 0.0
            raise


def _write_state_lock_metadata(fd: int, root: Path) -> None:
    ws = _load_worktree_storage()
    slot = "" if ws is None else ws.worktree_tokens(root).get("D3NEXUS_SLOT", "")
    meta = {
        "pid": os.getpid(),
        "slot": slot,
        "worktree": str(root),
        "acquired_at": time.time(),
    }
    with contextlib.suppress(OSError):
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, (json.dumps(meta, sort_keys=True) + "\n").encode("utf-8"))


@contextlib.contextmanager
def state_lock(
    root: Path, phase: str | None, wait_stats: dict[str, float] | None = None
) -> Iterator[Path | None]:
    """Hold the repository test-state lock for a row that runs tests in a pool slot; yield its path.

    Sibling slots share the suites' run-time state (test database, ports, temp paths), so their
    test rows run one at a time per repository. The kernel drops the flock when the process dies.
    A nested run that inherits `D3NEXUS_TEST_STATE_LOCK_HELD` for the same lock skips acquisition:
    a second flock from another descriptor would block against its own parent.
    `wait_stats` receives `test_state_wait_seconds` once the lock is held.
    """
    sem = _load_heavy_semaphore() if state_lock_wanted(root, phase) else None
    if sem is None:
        yield None
        return
    lock_path = state_lock_path(root, sem.resolve_lock_dir())
    held = os.environ.get(TEST_STATE_HELD_ENV)
    if held and os.path.realpath(held) == os.path.realpath(lock_path):
        yield lock_path
        return
    fd, waited = _acquire_state_lock(lock_path)
    if fd is None:
        yield None
        return
    try:
        if wait_stats is not None:
            wait_stats["test_state_wait_seconds"] = round(waited, 3)
        _write_state_lock_metadata(fd, root)
        yield lock_path
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            os.close(fd)


def run_command(
    command: str,
    root: Path,
    timeout: int,
    phase: str | None = None,
    wait_stats: dict[str, float] | None = None,
) -> tuple[int | None, bytes]:
    """Run one row; the exit code is None when the process group had to be killed.

    The test-state lock is taken before the heavy slot, so a slot waiting for its sibling never
    sits on a host heavy slot. Both waits end before the process starts, so neither counts
    against `timeout`. `wait_stats` receives `test_state_wait_seconds` and `slot_wait_seconds`
    for the waits that took place.
    """
    env = kit_env(root, command)
    with contextlib.ExitStack() as stack:
        state_held = stack.enter_context(state_lock(root, phase, wait_stats))
        held_dir = stack.enter_context(heavy_slot(command, root, wait_stats))
        if state_held is not None:
            env[TEST_STATE_HELD_ENV] = str(state_held)
        if held_dir is not None:
            env["D3NEXUS_HEAVY_SLOT_HELD_DIR"] = str(held_dir)
        process = subprocess.Popen(
            ["bash", "-o", "pipefail", "-c", command],
            cwd=root,
            start_new_session=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
        )
        effective_timeout = timeout if timeout > 0 else None
        try:
            output, _ = process.communicate(timeout=effective_timeout)
            return process.returncode, output
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            output, _ = process.communicate()
            return None, output
        except BaseException:
            with contextlib.suppress(ProcessLookupError, OSError):
                os.killpg(process.pid, signal.SIGKILL)
            with contextlib.suppress(Exception):
                process.communicate(timeout=5)
            raise


def mismatch(row: Row, code: int, text: str) -> str | None:
    expect = row.expect
    if expect.nonzero and code == 0:
        return "exit 0, expected non-zero"
    if expect.exit_code is not None and code != expect.exit_code:
        return f"exit {code}, expected {expect.exit_code}"
    missing = next((t for t in expect.contains if t not in text), None)
    return None if missing is None else f'output lacks "{missing}"'


def epic_scenario_ids(layout: EpicLayout) -> list[str]:
    bdd_doc = resolve_epic_doc(layout.epic_dir, "bdd_scenarios")
    if bdd_doc is None:
        return []
    try:
        return cast(list[str], load_scenarios(bdd_doc)[0])
    except UsageError:
        return []


def attach_digest(
    results: dict[str, Any], files: list[Path], scenario_ids: list[str]
) -> str | None:
    """Store the digest of the fresh reports; None on success, else the row's failure reason."""
    try:
        results["digest"] = digest(load_files(files), scenario_ids)
    except ReportError:
        return "results in neither format"
    return None


def run_row(
    row: Row, root: Path, timeout: int, scenario_ids: list[str]
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "id": row.id,
        "phase": row.phase,
        "command": row.command,
        "expect": row.expect_text,
        "needs": list(row.needs),
        "exit": None,
        "outcome": "PASS",
        "reason": None,
        "started": utc_now(),
        "finished": None,
        "output_tail": [],
        "output_sha256": hashlib.sha256(b"").hexdigest(),
    }
    unset = next((name for name in row.needs if not os.environ.get(name)), None)
    if unset:
        record.update(outcome="BLOCKED", reason=f"unset: {unset}")
    else:
        ensure_output_dirs(row.command, root)
        started = time.time()
        wait_stats: dict[str, float] = {}
        code, output = run_command(row.command, root, timeout, row.phase, wait_stats)
        text = output.decode("utf-8", "replace")
        non_empty = [ln for ln in text.splitlines() if ln.strip()]
        record.update(
            exit=code,
            output_tail=_mask_output_tail(non_empty[-TAIL_LINES:]),
            output_sha256=hashlib.sha256(output).hexdigest(),
            **wait_stats,
        )
        reason = (
            f"timeout after {timeout} s" if code is None else mismatch(row, code, text)
        )
        if row.phase == "RED":
            pytest_err = validate_pytest_red(row.command, code, text)
            if pytest_err:
                reason = pytest_err
            if red_command_could_not_run(code):
                reason = f"command could not run (exit {code})"
        if row.expect.results:
            files = fresh_reports(row.expect.results, root, started)
            record["results"] = {"path": row.expect.results, "fresh": bool(files)}
            reason = reason or (None if files else STALE)
            if files:
                reason = reason or attach_digest(record["results"], files, scenario_ids)
        if reason:
            record.update(outcome="FAIL", reason=reason)
        elif row.phase == "RED" and load_failure(row.command, text):
            record["red_kind"] = LOAD_FAILURE
    record["finished"] = utc_now()
    return record


def load_failure_rows(records: Sequence[Mapping[str, Any]]) -> list[str]:
    """The ids of the records marked with `red_kind: load-failure`."""
    return [str(r["id"]) for r in records if r.get("red_kind") == LOAD_FAILURE]


def print_red_kind(records: Sequence[Mapping[str, Any]]) -> None:
    ids = load_failure_rows(records)
    if ids:
        print(
            f"RED_KIND: {LOAD_FAILURE} ({', '.join(ids)}): a test file did not load, "
            "so this run does not show that each scenario fails"
        )


def committed_text(root: Path, path: Path) -> str | None:
    """The file as HEAD has it, so a task cannot weaken its own protection; the working copy only when new."""
    try:
        abs_path = path if path.is_absolute() else (root / path)
        rel_posix = abs_path.resolve().relative_to(root.resolve()).as_posix()
        return cast(str, git_run(root, "show", f"HEAD:{rel_posix}").decode("utf-8"))
    except (ContractError, ValueError):
        return path.read_text(encoding="utf-8") if path.is_file() else None


def protected_patterns(layout: EpicLayout, root: Path) -> tuple[list[str], set[str]]:
    """Explicit HLD patterns, and the tracked programs every parseable task row in the epic runs, read from HEAD."""
    hld = committed_text(root, layout.hld)
    explicit = parse_protected_paths(hld) if hld else []
    folder = layout.epic_dir.relative_to(root).as_posix()
    committed = (
        git_run(root, "ls-tree", "-z", "--name-only", "HEAD", "--", f"{folder}/")
        .decode()
        .split("\0")
    )
    names = {Path(p).name for p in committed if p} | {
        p.name for p in iter_task_files(layout.epic_dir)
    }
    programs: set[str] = set()
    for name in sorted(n for n in names if is_task_markdown(n)):
        try:
            rows, _ = parse_verification(
                committed_text(root, layout.epic_dir / name) or ""
            )
        except ContractError:
            continue
        programs.update(p for p in (program_of(row.command, root) for row in rows) if p)
    return explicit, programs


_FRONTMATTER_STATUS_RE = re.compile(
    r"""^status:\s*["'`]?([\w-]+)["'`]?\s*(?:#.*)?$""", re.MULTILINE
)


def _frontmatter_status(text: str) -> str | None:
    head = re.match(r"---\r?\n(.*?)\r?\n---", text, re.DOTALL)
    found = _FRONTMATTER_STATUS_RE.search(head.group(1)) if head else None
    return found.group(1) if found else None


def _git_show_head(root: Path, rel_path: str) -> str | None:
    try:
        return cast(str, git_run(root, "show", f"HEAD:{rel_path}").decode("utf-8"))
    except ContractError:
        return None


def _predecessor_created_path(
    root: Path,
    evidence_rel: str,
    verify_head: str | None,
    path: str,
) -> bool:
    """Confirm `path` exists at HEAD and did not exist before the predecessor's verified change."""
    if (
        subprocess.run(
            ["git", "-C", str(root), "cat-file", "-e", f"HEAD:{path}"],
            capture_output=True,
            check=False,
        ).returncode
        != 0
    ):
        return False
    if (
        verify_head
        and subprocess.run(
            ["git", "-C", str(root), "cat-file", "-e", f"{verify_head}^{{commit}}"],
            capture_output=True,
            check=False,
        ).returncode
        == 0
    ):
        return (
            subprocess.run(
                ["git", "-C", str(root), "cat-file", "-e", f"{verify_head}:{path}"],
                capture_output=True,
                check=False,
            ).returncode
            != 0
        )
    ev_log = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "log",
            "--diff-filter=A",
            "--format=%H",
            "HEAD",
            "--",
            evidence_rel,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if ev_log.returncode != 0 or not ev_log.stdout.strip():
        return False
    ev_sha = ev_log.stdout.strip().splitlines()[-1]
    added = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "diff-tree",
            "--no-commit-id",
            "--name-only",
            "--diff-filter=A",
            "-r",
            ev_sha,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return added.returncode == 0 and path in added.stdout.splitlines()


def _same_epic_new_test_patterns(
    layout: EpicLayout, current_task_stem: str
) -> list[str]:
    """Exact `(new)` paths created by completed (`status: done`) predecessors with committed evidence."""
    if not current_task_stem:
        return []
    folder = layout.epic_dir.relative_to(layout.root).as_posix()
    try:
        committed = (
            git_run(
                layout.root, "ls-tree", "-z", "--name-only", "HEAD", "--", f"{folder}/"
            )
            .decode("utf-8", "surrogateescape")
            .split("\0")
        )
    except ContractError:
        return []
    exempt: list[str] = []
    seen: set[str] = set()
    for entry_path in sorted(p for p in committed if p):
        name = Path(entry_path).name
        if not is_task_markdown(name):
            continue
        pred_stem = Path(name).stem
        if pred_stem == current_task_stem:
            continue
        pred_text = _git_show_head(layout.root, entry_path)
        if pred_text is None or _frontmatter_status(pred_text) != "done":
            continue
        evidence_rel = f"{folder}/evidence/{pred_stem}.json"
        ev_raw = _git_show_head(layout.root, evidence_rel)
        if ev_raw is None:
            continue
        try:
            ev_data = json.loads(ev_raw)
        except ValueError:
            continue
        if not isinstance(ev_data, dict):
            continue
        verify_run = ev_data.get("runs", {}).get("verify")
        if not isinstance(verify_run, dict) or verify_run.get("passed") is not True:
            continue
        scope_rec = next(
            (
                r
                for r in verify_run.get("rows", [])
                if isinstance(r, dict) and r.get("id") == "SCOPE"
            ),
            None,
        )
        if scope_rec is None or scope_rec.get("outcome") != "PASS":
            continue
        changed_list = scope_rec.get("changed")
        if not isinstance(changed_list, list):
            continue
        changed_set = {str(p).removeprefix("./") for p in changed_list}
        verify_head = (
            verify_run.get("head") if isinstance(verify_run.get("head"), str) else None
        )
        for allowed_entry in parse_allowed_files(pred_text):
            if not allowed_entry.new:
                continue
            pat = str(allowed_entry.pattern)
            if any(ch in pat for ch in "*?["):
                continue
            norm = pat.removeprefix("./")
            if norm in seen or norm not in changed_set:
                continue
            if _predecessor_created_path(layout.root, evidence_rel, verify_head, norm):
                seen.add(norm)
                exempt.append(norm)
    return exempt


def scope_row(
    layout: EpicLayout,
    allowed_patterns: list[str],
    *,
    amend_patterns: Sequence[str] = (),
    current_task_stem: str = "",
) -> dict[str, Any]:
    explicit, programs = protected_patterns(layout, layout.root)
    changed: list[str] = []
    violations: list[str] = []
    disclosed: list[str] = []
    exact = {p for p in allowed_patterns if not any(c in p for c in "*?")}
    for path in sorted(set(changed_paths(layout.root))):
        protected = path in programs or any(
            path_matches(pattern, path) for pattern in explicit
        )
        if path.startswith(".devtool/") and not protected:
            continue
        changed.append(path)
        if protected:
            if path not in exact:
                violations.append(
                    f"protected path not named exactly in Allowed files: {path}"
                )
        elif not any(path_matches(pattern, path) for pattern in allowed_patterns):
            violations.append(f"outside Allowed files: {path}")
    # No base ref here (SE-02): a test tracked at HEAD counts as pre-existing,
    # except exact paths created `(new)` by a completed predecessor task in this epic.
    locked = integrity_mode(layout.root) == "enforce"
    same_epic_new = (
        set(_same_epic_new_test_patterns(layout, current_task_stem))
        if current_task_stem
        else set()
    )
    exact_allowed = {
        p.removeprefix("./") for p in allowed_patterns if not any(c in p for c in "*?[")
    }
    for change in existing_test_modifications(layout.root, "HEAD", None):
        if any(path_matches(pattern, change.path) for pattern in amend_patterns):
            continue
        norm_change = change.path.removeprefix("./")
        if norm_change in exact_allowed and norm_change in same_epic_new:
            continue
        text = f"existing test modified without (amend): {change.path}"
        (violations if locked else disclosed).append(text)
    return {
        "id": "SCOPE",
        "phase": "SCOPE",
        "outcome": "FAIL" if violations else "PASS",
        "changed": changed,
        "violations": violations,
        "disclosed": disclosed,
    }


def detail_of(record: dict[str, Any]) -> str:
    if record["id"] == "SCOPE":
        return (
            "; ".join(record["violations"])
            or f"{len(record['changed'])} changed path(s) in scope"
        )
    return record["reason"] or f"exit {record['exit']}"


def verdict_line(mode: str, records: list[dict[str, Any]]) -> str:
    """The `TASK_CHECKS:` line closing a red, measure or verify run; counts cover every printed record."""
    counts = {
        outcome: sum(record["outcome"] == outcome for record in records)
        for outcome in ("PASS", "FAIL", "BLOCKED")
    }
    failing = ",".join(r["id"] for r in records if r["outcome"] == "FAIL") or "none"
    result = "PASS" if counts["PASS"] == len(records) else "FAIL"
    return (
        f"TASK_CHECKS: mode={mode} result={result} passed={counts['PASS']} "
        f"failed={counts['FAIL']} blocked={counts['BLOCKED']} failing={failing}"
    )


def resolve_task_mirror(task_file: Path) -> Path:
    """Resolve `.devtool/features/(done/)?task_*.md` to `.devtool/epic/<epic_dir>/task_*.md` when present (#2190)."""
    path = Path(task_file).resolve()
    try:
        top = git_run(path.parent, "rev-parse", "--show-toplevel").decode().strip()
    except (ContractError, OSError):
        return task_file
    root = Path(top).resolve()
    parts = path.relative_to(root).parts if path.is_relative_to(root) else ()
    is_features_copy = parts[:2] == (".devtool", "features") and (
        (len(parts) == 3 and is_task_markdown(parts[2]))
        or (len(parts) == 4 and parts[2] == "done" and is_task_markdown(parts[3]))
    )
    if not is_features_copy or not path.is_file():
        return task_file

    task_name = path.name
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return task_file

    sts: Any = _load_module_from_path(
        "sync_task_status", _SCRIPTS_DIR / "sync_task_status.py"
    )

    slug = sts.epic_of(path)
    if slug:
        epic_dir_name = sts.find_epic_dir_for_slug(root, slug)
        if epic_dir_name:
            cand = root / ".devtool" / "epic" / epic_dir_name / task_name
            if cand.is_file():
                return cand

    link_match = re.search(r"\]\((?:\.\./)+epic/([^/)\s]+)/", text)
    if link_match:
        cand = root / ".devtool" / "epic" / link_match.group(1) / task_name
        if cand.is_file():
            return cand

    epic_parent = root / ".devtool" / "epic"
    if epic_parent.is_dir():
        matches = [p for p in sorted(epic_parent.glob(f"*/{task_name}")) if p.is_file()]
        if len(matches) == 1:
            return matches[0]

    return task_file


def stage_intent_to_add_allowed(root: Path, allowed_entries: list[Any]) -> list[str]:
    """Run `git add -N` on untracked non-ignored files matching `Allowed files` before verify (#2116)."""
    if not allowed_entries:
        return []
    try:
        raw = git_run(root, "ls-files", "--others", "--exclude-standard", "-z")
    except ContractError:
        return []
    untracked = [p for p in raw.decode("utf-8", "surrogateescape").split("\0") if p]
    if not untracked:
        return []
    patterns = [str(entry.pattern) for entry in allowed_entries]
    explicit_devtool = [p for p in patterns if p.startswith(".devtool/")]
    to_mark: list[str] = []
    for rel_path in untracked:
        if rel_path.startswith(".devtool/"):
            if any(path_matches(pat, rel_path) for pat in explicit_devtool):
                to_mark.append(rel_path)
            continue
        if any(path_matches(pat, rel_path) for pat in patterns):
            to_mark.append(rel_path)
    if to_mark:
        git_run(root, "add", "-N", "--", *to_mark)
    return to_mark


def _apply_verify_rerun_metadata(
    run_entry: dict[str, Any],
    existing_runs: dict[str, Any],
    records: list[dict[str, Any]],
    passed: bool,
) -> None:
    """Preserve `rerun_after_failure`, `prior_failed_rows`, and slot diagnostics until a fresh RED run."""
    red_run = (
        existing_runs.get("red") if isinstance(existing_runs.get("red"), dict) else None
    )
    current_red_finished = red_run.get("finished") if red_run else None
    current_red_seq = red_run.get("red_seq") if red_run else None
    if current_red_finished is not None:
        run_entry["red_finished"] = current_red_finished
    if current_red_seq is not None:
        run_entry["red_seq"] = current_red_seq
    prev_verify = (
        existing_runs.get("verify")
        if isinstance(existing_runs.get("verify"), dict)
        else None
    )
    if prev_verify is None:
        same_red_epoch = False
    elif "red_finished" in prev_verify or "red_seq" in prev_verify:
        same_red_epoch = (
            prev_verify.get("red_finished") == current_red_finished
            and prev_verify.get("red_seq") == current_red_seq
        )
    elif current_red_finished is None:
        same_red_epoch = True
    else:
        prev_started = prev_verify.get("started")
        same_red_epoch = (
            isinstance(prev_started, str)
            and isinstance(current_red_finished, str)
            and current_red_finished <= prev_started
        )
    cumulative_failed: list[str] = []
    prev_had_failure = False
    if same_red_epoch and prev_verify is not None:
        prev_had_failure = prev_verify.get("passed") is False or bool(
            prev_verify.get("rerun_after_failure")
        )
        for row_id in prev_verify.get("prior_failed_rows", []):
            if isinstance(row_id, str) and row_id not in cumulative_failed:
                cumulative_failed.append(row_id)
        for prev_rec in prev_verify.get("rows", []):
            if (
                isinstance(prev_rec, dict)
                and prev_rec.get("outcome") == "FAIL"
                and isinstance(prev_rec.get("id"), str)
                and prev_rec["id"] not in cumulative_failed
            ):
                cumulative_failed.append(prev_rec["id"])
    slot_token = os.environ.get("D3NEXUS_SLOT", "").strip()
    if passed and prev_had_failure:
        run_entry["rerun_after_failure"] = True
        run_entry["prior_failed_rows"] = cumulative_failed
        if slot_token:
            failed_summary = ", ".join(cumulative_failed) or "verify"
            run_entry["shared_state_diagnostic"] = (
                f"D3NEXUS_SLOT={slot_token}: rerun passed after prior failure "
                f"({failed_summary}); serialize shared test-state suites or inspect slot contention"
            )
        elif (
            same_red_epoch
            and prev_verify is not None
            and isinstance(prev_verify.get("shared_state_diagnostic"), str)
        ):
            run_entry["shared_state_diagnostic"] = prev_verify[
                "shared_state_diagnostic"
            ]
    elif not passed:
        if cumulative_failed:
            run_entry["prior_failed_rows"] = cumulative_failed
        if slot_token:
            now_failed = [str(r["id"]) for r in records if r.get("outcome") == "FAIL"]
            failed_summary = ", ".join(now_failed) or "verify"
            run_entry["shared_state_diagnostic"] = (
                f"D3NEXUS_SLOT={slot_token}: verify failed ({failed_summary}); "
                "check shared test-state contention across parallel slots"
            )


class _HoldBackInterrupted(BaseException):
    def __init__(self, signum: int) -> None:
        super().__init__(f"interrupted by signal {signum}")
        self.signum = signum


def _write_bytes_atomic(target: Path, data: bytes, mode: int) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".holdback-tmp-")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, target)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise


def _resolve_hold_back_targets(
    root: Path, raw_paths: Sequence[str]
) -> list[tuple[Path, str]]:
    root_resolved = root.resolve()
    targets: list[tuple[Path, str]] = []
    seen: set[str] = set()
    for raw in raw_paths:
        if not raw or not raw.strip():
            raise ContractError("--hold-back path must be non-empty")
        raw_obj = Path(raw)
        candidate = raw_obj if raw_obj.is_absolute() else (root_resolved / raw_obj)
        normalized = Path(os.path.normpath(str(candidate)))
        try:
            rel_posix = normalized.relative_to(root_resolved).as_posix()
        except ValueError as error:
            raise ContractError(
                f"--hold-back path escapes repository root: {raw}"
            ) from error
        try:
            resolved = normalized.resolve()
            resolved.relative_to(root_resolved)
        except (OSError, ValueError) as error:
            raise ContractError(
                f"--hold-back path escapes repository root: {raw}"
            ) from error
        if os.path.islink(normalized):
            raise ContractError(f"--hold-back path must not be a symlink: {raw}")
        if not os.path.lexists(normalized) or normalized.is_dir():
            raise ContractError(f"--hold-back path not found or not a file: {raw}")
        if not normalized.is_file():
            raise ContractError(f"--hold-back path is not a regular file: {raw}")
        if rel_posix in seen:
            continue
        seen.add(rel_posix)
        targets.append((normalized, rel_posix))
    return targets


def _restore_hold_back_entries(
    root_resolved: Path,
    backup_dir: Path,
    manifest_path: Path,
    applied_entries: Sequence[dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    for entry in reversed(applied_entries):
        rel_posix = str(entry["path"])
        target = root_resolved / rel_posix
        backup_file = backup_dir / str(entry["backup_file"])
        expected_sha = str(entry["sha256"])
        expected_mode = int(entry["mode"])
        try:
            blob = backup_file.read_bytes()
            if hashlib.sha256(blob).hexdigest() != expected_sha:
                raise OSError(f"backup digest mismatch for {rel_posix}")
            _write_bytes_atomic(target, blob, expected_mode)
            restored_sha = hashlib.sha256(target.read_bytes()).hexdigest()
            restored_mode = stat.S_IMODE(os.lstat(target).st_mode)
            if restored_sha != expected_sha:
                raise OSError(f"restored SHA-256 mismatch for {rel_posix}")
            if restored_mode != expected_mode:
                raise OSError(f"restored mode mismatch for {rel_posix}")
        except OSError as error:
            errors.append(f"{rel_posix}: {error}")
    if not errors:
        shutil.rmtree(backup_dir, ignore_errors=True)
    else:
        print(
            f"error: failed to restore {len(errors)} held-back file(s); "
            f"backup retained at {backup_dir} (manifest: {manifest_path})",
            file=sys.stderr,
        )
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        print(
            f"recovery: inspect {manifest_path} and copy each backup_file back to its path "
            "with its recorded octal mode.",
            file=sys.stderr,
        )
    return errors


@contextlib.contextmanager
def _hold_back_files(root: Path, raw_paths: Sequence[str]) -> Iterator[Path]:
    root_resolved = root.resolve()
    targets = _resolve_hold_back_targets(root_resolved, raw_paths)
    backup_dir = Path(tempfile.mkdtemp(prefix="d3nexus-holdback-"))
    (backup_dir / "files").mkdir(mode=0o700)
    manifest_path = backup_dir / "manifest.json"
    entries: list[dict[str, Any]] = []
    try:
        for idx, (target, rel_posix) in enumerate(targets):
            data = target.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            mode = stat.S_IMODE(os.lstat(target).st_mode)
            in_head = (
                subprocess.run(
                    ["git", "cat-file", "-e", f"HEAD:{rel_posix}"],
                    cwd=root_resolved,
                    capture_output=True,
                    check=False,
                ).returncode
                == 0
            )
            tracked = (
                subprocess.run(
                    ["git", "ls-files", "--error-unmatch", "--", rel_posix],
                    cwd=root_resolved,
                    capture_output=True,
                    check=False,
                ).returncode
                == 0
            )
            backup_rel = f"files/{idx}.bin"
            (backup_dir / backup_rel).write_bytes(data)
            entries.append(
                {
                    "path": rel_posix,
                    "backup_file": backup_rel,
                    "sha256": sha,
                    "mode": mode,
                    "in_head": in_head,
                    "tracked": tracked,
                }
            )
        manifest = {
            "schema": 1,
            "repo_root": str(root_resolved),
            "created_at": utc_now(),
            "entries": entries,
        }
        _write_bytes_atomic(
            manifest_path,
            (json.dumps(manifest, indent=2) + "\n").encode("utf-8"),
            0o600,
        )
    except BaseException:
        shutil.rmtree(backup_dir, ignore_errors=True)
        raise

    applied: list[dict[str, Any]] = []
    interrupted_sig: int | None = None
    on_main = threading.current_thread() is threading.main_thread()
    prev_term: Any = None
    prev_int: Any = None
    if on_main:
        prev_term = signal.getsignal(signal.SIGTERM)
        prev_int = signal.getsignal(signal.SIGINT)

        def _handle_signal(signum: int, _frame: Any) -> None:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            raise _HoldBackInterrupted(signum)

        signal.signal(signal.SIGTERM, _handle_signal)
        signal.signal(signal.SIGINT, _handle_signal)

    restore_errors: list[str] = []
    active_exc: BaseException | None = None
    try:
        for entry in entries:
            rel_posix = str(entry["path"])
            target = root_resolved / rel_posix
            applied.append(entry)
            if entry["in_head"]:
                shown = subprocess.run(
                    ["git", "show", f"HEAD:{rel_posix}"],
                    cwd=root_resolved,
                    capture_output=True,
                    check=False,
                )
                if shown.returncode != 0:
                    raise ContractError(
                        f"--hold-back could not read HEAD:{rel_posix}: "
                        f"{shown.stderr.decode('utf-8', 'replace').strip()}"
                    )
                _write_bytes_atomic(target, shown.stdout, int(entry["mode"]))
            else:
                target.unlink()
        yield backup_dir
    except _HoldBackInterrupted as sig:
        interrupted_sig = sig.signum
    except BaseException as exc:
        active_exc = exc
        raise
    finally:
        if on_main:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            if applied:
                restore_errors = _restore_hold_back_entries(
                    root_resolved, backup_dir, manifest_path, applied
                )
            else:
                shutil.rmtree(backup_dir, ignore_errors=True)
        finally:
            if on_main:
                signal.signal(signal.SIGTERM, prev_term)
                signal.signal(signal.SIGINT, prev_int)
        if restore_errors and active_exc is None and interrupted_sig is None:
            raise ContractError(
                f"hold-back restore failed; backup retained at {backup_dir} "
                f"(manifest: {manifest_path})"
            )
        if interrupted_sig is not None:
            raise SystemExit(128 + interrupted_sig)


def run(args: argparse.Namespace) -> int:
    hold_back_paths = list(getattr(args, "hold_back", None) or [])
    if hold_back_paths and args.mode != "red":
        raise ContractError("--hold-back is only supported in red mode")
    task_path = resolve_task_mirror(args.task)
    layout = epic_layout(task_path)
    check_task_tamper(task_path, layout)
    task_text = Path(task_path).read_text(encoding="utf-8")
    rows, red_na = parse_verification(task_text)
    allowed = parse_allowed_files(task_text)
    if args.mode == "red":
        selected = [row for row in rows if row.phase == "RED"]
        if red_na is not None or not selected:
            raise ContractError("task has no RED rows to run (RED: n/a or no RED row)")
    elif args.mode == "measure":
        selected = [row for row in rows if row.phase == "MEASURE"]
        if not selected:
            raise ContractError("task has no MEASURE rows to run")
        if getattr(args, "resume", False):
            evidence = load_evidence(layout.evidence) or {}
            m_run = evidence.get("runs", {}).get("measure")
            if m_run and m_run.get("passed") is True:
                tree_match = m_run.get("tree") == fingerprint(layout.root)[0]
                problems = row_problems(selected, {"measure": m_run})
                evidence_entries = parse_evidence_files(task_text)
                evidence_ok = True
                m_digests = m_run.get("evidence_digests", {})
                for entry in evidence_entries:
                    if entry.derived:
                        continue
                    ev_path = layout.root / entry.pattern
                    if not ev_path.is_file() or ev_path.stat().st_size == 0:
                        evidence_ok = False
                        break
                    sha = hashlib.sha256(ev_path.read_bytes()).hexdigest()
                    if sha != m_digests.get(entry.pattern):
                        evidence_ok = False
                        break
                if tree_match and not problems and evidence_ok:
                    print("MEASURE resumed (cached PASS)")
                    return 0
    else:
        selected = [row for row in rows if row.phase in VERIFY_PHASES]
        stage_intent_to_add_allowed(layout.root, allowed)
    hold_ctx: Any = (
        _hold_back_files(layout.root, hold_back_paths)
        if hold_back_paths
        else contextlib.nullcontext()
    )
    with hold_ctx:
        started = utc_now()
        scenario_ids = epic_scenario_ids(layout)
        records = [
            run_row(row, layout.root, args.timeout, scenario_ids) for row in selected
        ]
        if args.mode == "verify":
            records.append(
                scope_row(
                    layout,
                    [entry.pattern for entry in allowed],
                    amend_patterns=[entry.pattern for entry in allowed if entry.amend],
                    current_task_stem=Path(task_path).stem,
                )
            )
        tree, patch_id = fingerprint(layout.root)
        head = git_run(layout.root, "rev-parse", "HEAD").decode().strip()
        evidence = load_evidence(layout.evidence) or {
            "schema": 1,
            "task": Path(task_path).stem,
            "runs": {},
        }
        existing_runs = (
            evidence.get("runs", {}) if isinstance(evidence.get("runs"), dict) else {}
        )
        passed = all(record["outcome"] == "PASS" for record in records)
        run_entry: dict[str, Any] = {
            "head": head,
            "tree": tree,
            "patch_id": patch_id,
            "started": started,
            "finished": utc_now(),
            "rows": records,
            "passed": passed,
        }
        if args.mode == "red":
            raw_red = existing_runs.get("red")
            prev_red: dict[str, Any] = raw_red if isinstance(raw_red, dict) else {}
            prev_seq = prev_red.get("red_seq")
            run_entry["red_seq"] = (prev_seq + 1) if isinstance(prev_seq, int) else 1
        elif args.mode == "measure":
            digests: dict[str, str] = {}
            for entry in parse_evidence_files(task_text):
                if entry.derived:
                    continue
                ev_path = layout.root / entry.pattern
                if ev_path.is_file() and ev_path.stat().st_size > 0:
                    digests[entry.pattern] = hashlib.sha256(
                        ev_path.read_bytes()
                    ).hexdigest()
            run_entry["evidence_digests"] = digests
        elif args.mode == "verify":
            evidence_entries = parse_evidence_files(task_text)
            if any(entry.derived for entry in evidence_entries):
                derived_digests: dict[str, str] = {}
                for entry in evidence_entries:
                    if not entry.derived:
                        continue
                    ev_path = layout.root / entry.pattern
                    if ev_path.is_file() and ev_path.stat().st_size > 0:
                        derived_digests[entry.pattern] = hashlib.sha256(
                            ev_path.read_bytes()
                        ).hexdigest()
                run_entry["evidence_digests"] = derived_digests
            _apply_verify_rerun_metadata(run_entry, existing_runs, records, passed)
        evidence["runs"][args.mode] = run_entry
        save_evidence(layout.evidence, evidence)
    for record in records:
        print(
            f"{record['id']} {record['phase']} {record['outcome']} {detail_of(record)}"
        )
    print_red_kind(records)
    print(f"Result: {'PASS' if passed else 'FAIL'}")
    print(f"Evidence: {layout.evidence}")
    print(verdict_line(args.mode, records))
    with contextlib.suppress(Exception):
        kit_scripts = Path(__file__).resolve().parents[4] / "scripts"
        _state_envelope = _load_module_from_path(
            "_state_envelope", kit_scripts / "_state_envelope.py"
        )

        shared_dt = _state_envelope.resolve_shared_devtool_dirs(layout.root)
        if (layout.root / ".devtool" / "state").is_dir() or any(
            (d / "state").is_dir() for d in shared_dt
        ):
            verdict = "PASS" if passed else "FAIL"
            task_stem = Path(task_path).stem
            active_list = [task_stem]
            existing_hb = _state_envelope.read_epic_heartbeat(
                layout.root, layout.epic_dir.name
            )
            existing_slots = (
                existing_hb.get("slots") if isinstance(existing_hb, dict) else None
            )
            if isinstance(existing_slots, dict):
                for s_info in existing_slots.values():
                    if not isinstance(s_info, dict):
                        continue
                    s_status = str(s_info.get("status") or "").strip().lower()
                    s_task = str(s_info.get("task_id") or "").strip()
                    s_path = s_info.get("path")
                    if (
                        s_status in ("working", "review")
                        and s_task
                        and s_task not in active_list
                        and (not s_path or Path(str(s_path)).is_dir())
                    ):
                        active_list.append(s_task)
            _state_envelope.update_epic_heartbeat(
                layout.root,
                layout.epic_dir.name,
                active_tasks=active_list,
                sub_step=f"task_{args.mode}",
                sub_step_detail=f"{task_stem} ({args.mode}: {verdict})",
                last_event=f"run_task_checks {args.mode} {task_stem} -> {verdict}",
            )
    return 0 if passed else 1


def status(args: argparse.Namespace) -> int:
    task_path = resolve_task_mirror(args.task)
    layout = epic_layout(task_path)
    evidence = load_evidence(layout.evidence) or {}
    for kind, run in evidence.get("runs", {}).items():
        print(f"{kind}: head {run['head']} tree {run['tree']}")
        for record in run["rows"]:
            print(f"  {record['id']} {record['phase']} {record['outcome']}")
    print_red_kind(
        [r for run in evidence.get("runs", {}).values() for r in run["rows"]]
    )
    failures = evaluate_done_gate(task_path)
    caller_resolved = Path(args.task).resolve()
    if caller_resolved != Path(task_path).resolve() and caller_resolved.is_file():
        caller_text = caller_resolved.read_text(encoding="utf-8")
        mirror_text = Path(task_path).read_text(encoding="utf-8")
        if core_sections(caller_text) != core_sections(mirror_text):
            failures.append(
                f"condition 9: TASK_TAMPERED_ERROR: active task '{caller_resolved.name}' core sections altered from epic mirror"
            )
        elif not _tc.unchecked_dod_bullets(caller_text):
            failures = [
                f
                for f in failures
                if not f.startswith(
                    "condition 9: Definition of Done contains unchecked"
                )
            ]
    print("done gate: " + ("FAIL" if failures else "PASS"))
    for failure in failures:
        print(f"  {failure}")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("red", "measure", "verify", "status"))
    parser.add_argument("task", type=Path)
    parser.add_argument("--timeout", type=int, default=None)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--hold-back",
        action="append",
        default=[],
        metavar="PATH",
        help="Temporarily hold back a worktree file during red mode (index-preserving, repeatable)",
    )
    args = parser.parse_args(argv)
    if args.timeout is None:
        args.timeout = 7200 if args.mode == "measure" else 1800
    try:
        if not args.task.is_file():
            raise ContractError(f"task file not found: {args.task}")
        return status(args) if args.mode == "status" else run(args)
    except ContractError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
