"""Set the uncommitted ledger rows of other epics aside for a landing, and put them back afterwards.

The ledgers (`.devtool/*LEDGER.md`) only grow, line by line. A row that the main checkout adds can
therefore be taken out and added again without a judgement about its meaning. Nothing here overwrites a
ledger that somebody else changed: after the merge the saved rows are joined with the current file, and
the result is compared row by row before it replaces the file.

The original bytes stay in `<git common dir>/d3nexus/ledger-set-aside/<time>-<pid>/` with a manifest and a
checksum until the rows are back. The manifest is deleted first, so a folder without one has nothing to
give back. The manifest names the process that owns the folder, by number and start time; another process
puts the rows back only when that owner is gone. The module uses the standard library and two scripts of
the kit, and has no command line.
"""

from __future__ import annotations

import codecs
import contextlib
import fcntl
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Iterator

_KIT_SCRIPTS = Path(__file__).resolve().parents[4] / "scripts"
if str(_KIT_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_KIT_SCRIPTS))

import _worker_records  # noqa: E402
import _worktree_usage  # noqa: E402

LEDGER_PATTERN = ".devtool/*LEDGER.md"
FOLDER = Path("d3nexus") / "ledger-set-aside"
MANIFEST = "manifest.json"
LOCK_WAIT_SEC = 10.0
# The two locks of `resume_context.py`, in its order.
_LOCKS = (".devtool/.memory.lock", ".devtool/state/gate_ledger.jsonl")
_LOCK_RETRY_SEC = 0.1
_JOINED_ONCE = "joining the rows did not give each row once"


class LedgerProblem(Exception):
    """The ledger rows cannot be set aside or put back; the text names the condition."""


def is_ledger(path: str) -> bool:
    """True for `.devtool/<name>LEDGER.md`, directly below `.devtool`."""
    return fnmatch.fnmatchcase(path, LEDGER_PATTERN) and path.count("/") == 1


def _git(checkout: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", *args],
        cwd=checkout,
        capture_output=True,
        check=False,
    )


def _git_ok(checkout: Path, *args: str) -> bytes:
    """The output of `git <args>`; a failure is a `LedgerProblem` with the text of git."""
    done = _git(checkout, *args)
    if done.returncode != 0:
        text = done.stderr.decode("utf-8", "replace").strip()
        raise LedgerProblem(f"git {' '.join(args)} failed: {text}")
    return done.stdout


def _root(checkout: Path) -> Path:
    """The folder below the git common directory that holds the set-asides."""
    common = _git_ok(
        checkout, "rev-parse", "--path-format=absolute", "--git-common-dir"
    )
    return Path(common.decode("utf-8").strip()).resolve() / FOLDER


def left_over(checkout: Path) -> list[Path]:
    """The set-aside folders of earlier landings, oldest first."""
    root = _root(checkout)
    if not root.is_dir():
        return []
    return sorted(path for path in root.iterdir() if path.is_dir())


def _version(checkout: Path, revision: str, rel: str) -> bytes | None:
    """The bytes of `rel` at `revision`, or `None` when it is not there."""
    done = _git(checkout, "show", f"{revision}:{rel}")
    return done.stdout if done.returncode == 0 else None


def _byte_problem(data: bytes) -> str | None:
    """What keeps the rows of `data` from being compared and joined without changing a byte."""
    if b"\0" in data:
        return "contains a NUL byte"
    if data.startswith(codecs.BOM_UTF8):
        return "starts with a byte order mark"
    if b"\r" in data:
        return "has CR line ends"
    if data and not data.endswith(b"\n"):
        return "has no final line break"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return "is not UTF-8"
    return None


def _rows(data: bytes) -> list[str]:
    """The rows of `data` that are not blank."""
    return [row for row in data.decode("utf-8").split("\n") if row.strip()]


def _is_subsequence(small: list[str], big: list[str]) -> bool:
    remaining = iter(big)
    return all(row in remaining for row in small)


def plan(checkout: Path, collisions: list[str], base: str, verified: str) -> list[str]:
    """The ledgers of `collisions` that can be set aside, or a `LedgerProblem` that names the first broken condition."""
    others = [path for path in collisions if not is_ledger(path)]
    if others:
        raise LedgerProblem(f"{', '.join(others)} is not a ledger")
    files = sorted(set(collisions))
    for rel in files:
        path = checkout / rel
        if path.is_symlink() or not path.is_file():
            raise LedgerProblem(f"{rel} is not a regular file")
        if _git(checkout, "ls-files", "--error-unmatch", "--", rel).returncode != 0:
            raise LedgerProblem(f"{rel} is not tracked")
        committed = _version(checkout, base, rel)
        if committed is None:
            raise LedgerProblem(f"{rel} is not tracked")
        branch = _version(checkout, verified, rel)
        if branch is None:
            raise LedgerProblem(f"{rel} is missing on the branch")
        current = path.read_bytes()
        for where, data in (
            (" on the base", committed),
            (" on the branch", branch),
            ("", current),
        ):
            problem = _byte_problem(data)
            if problem:
                raise LedgerProblem(f"{rel}{where} {problem}")
        if not _is_subsequence(_rows(committed), _rows(current)):
            raise LedgerProblem(f"{rel}: a committed row was changed, moved or deleted")
    return files


@contextlib.contextmanager
def _lock(checkout: Path, rel: str) -> Iterator[None]:
    """Hold `fcntl.flock` on `rel`, tried again every 0.1 seconds for `LOCK_WAIT_SEC`."""
    path = checkout / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as handle:
        deadline = time.monotonic() + LOCK_WAIT_SEC
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise LedgerProblem(f"another command holds {rel}") from None
                time.sleep(_LOCK_RETRY_SEC)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def _locked(checkout: Path) -> Iterator[None]:
    with contextlib.ExitStack() as held:
        for rel in _LOCKS:
            held.enter_context(_lock(checkout, rel))
        yield


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _replace(path: Path, data: bytes) -> None:
    """Write `data` to `path` in one step, with the mode that the file has."""
    handle, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if path.exists():
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def _write_durably(path: Path, data: bytes) -> None:
    """Write `data` to `path` and flush it to the disk."""
    with path.open("wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def _flush_folder(folder: Path) -> None:
    """Flush the entries of `folder` to the disk."""
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _running_owner(manifest: object) -> int | None:
    """The process number that `manifest` names when that process still runs and is not this one, else `None`.

    A manifest without a number and a start time, and one whose number no process has or another process
    has taken, belongs to nobody.
    """
    if not isinstance(manifest, dict):
        return None
    pid, started = manifest.get("owner_pid"), manifest.get("owner_started")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 1:
        return None
    if not isinstance(started, str) or pid == os.getpid():
        return None
    return None if _worktree_usage._owner_is_gone(pid, started) else pid


def _discard(folder: Path) -> None:
    """Delete the manifest first and the folder afterwards."""
    (folder / MANIFEST).unlink(missing_ok=True)
    shutil.rmtree(folder)


def set_aside(checkout: Path, files: list[str], base: str, verified: str) -> Path:
    """Save the bytes of `files`, restore their committed version from `base` and return the folder of the set-aside.

    Under the two locks. An exception puts the saved bytes back, removes the folder and is raised again.
    """
    with _locked(checkout):
        files = plan(checkout, files, base, verified)
        folder = _root(checkout) / (
            f"{time.strftime('%Y%m%dT%H%M%S', time.gmtime())}-{os.getpid()}"
        )
        saved = {rel: (checkout / rel).read_bytes() for rel in files}
        created = False
        try:
            folder.mkdir(parents=True)
            created = True
            entries = []
            for rel, data in saved.items():
                name = Path(rel).name
                _write_durably(folder / name, data)
                if _sha256((folder / name).read_bytes()) != _sha256(data):
                    raise LedgerProblem(f"{name} was not saved completely")
                entries.append({"path": rel, "saved_as": name, "sha256": _sha256(data)})
            manifest = {
                "checkout": str(checkout),
                "base": base,
                "verified": verified,
                "owner_pid": os.getpid(),
                "owner_started": _worker_records.process_start_time(os.getpid()),
                "files": entries,
            }
            _replace(folder / MANIFEST, json.dumps(manifest, indent=2).encode("utf-8"))
            _flush_folder(folder)
            for rel in files:
                committed = _version(checkout, base, rel)
                _git_ok(checkout, "restore", "--source", base, "--worktree", "--", rel)
                if (checkout / rel).read_bytes() != committed:
                    raise LedgerProblem(
                        f"{rel} was not restored to its committed version"
                    )
        except BaseException:
            for rel, data in saved.items():
                if (checkout / rel).read_bytes() != data:
                    _replace(checkout / rel, data)
            if created:
                shutil.rmtree(folder, ignore_errors=True)
            raise
    return folder


def _join(rel: str, committed: bytes, saved: bytes, current: bytes) -> bytes:
    """The bytes of `rel` with the rows of `saved` added to `current`, each row once."""
    if current == committed:
        return saved
    if current == saved:
        return current
    committed_rows, current_rows = Counter(_rows(committed)), _rows(current)
    already = Counter(current_rows) - committed_rows
    left = Counter(committed_rows)
    missing: list[str] = []
    kept: list[str] = []
    for row in saved.decode("utf-8").split("\n")[:-1]:
        if row.strip():
            if left[row] > 0:
                left[row] -= 1
            elif already[row] > 0:
                already[row] -= 1
                continue
            else:
                missing.append(row)
        kept.append(row)
    with tempfile.TemporaryDirectory() as scratch:
        names = []
        for name, data in (
            ("current", current),
            ("committed", committed),
            ("saved", "".join(f"{row}\n" for row in kept).encode("utf-8")),
        ):
            (Path(scratch) / name).write_bytes(data)
            names.append(str(Path(scratch) / name))
        done = subprocess.run(
            ["git", "merge-file", "-p", "--union", *names],
            capture_output=True,
            check=False,
        )
    if done.returncode != 0:
        raise LedgerProblem(f"{rel}: {_JOINED_ONCE}")
    joined = done.stdout
    if (
        _byte_problem(joined) is not None
        or Counter(_rows(joined)) != Counter(current_rows) + Counter(missing)
        or not _is_subsequence(current_rows, _rows(joined))
    ):
        raise LedgerProblem(f"{rel}: {_JOINED_ONCE}")
    return joined


def _staged(checkout: Path) -> bool:
    return _git(checkout, "diff", "--cached", "--quiet").returncode != 0


def _head(checkout: Path) -> str:
    return _git_ok(checkout, "rev-parse", "HEAD").decode("utf-8").strip()


def put_back(folder: Path) -> list[str]:
    """Add the saved rows to the ledgers again, delete the set-aside and return the files that were restored.

    A folder without a manifest has nothing to give back and is deleted.
    """
    manifest_path = folder / MANIFEST
    if not manifest_path.is_file():
        _discard(folder)
        return []
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        checkout, base = Path(manifest["checkout"]), str(manifest["base"])
        entries = [(e["path"], e["saved_as"], e["sha256"]) for e in manifest["files"]]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise LedgerProblem(f"{manifest_path} cannot be read: {error}") from error
    owner = _running_owner(manifest)
    if owner is not None:
        raise LedgerProblem(
            f"{folder} belongs to the landing with process number {owner}, which still runs; "
            "wait until it has ended, then run restore-ledgers again"
        )
    if not checkout.is_dir():
        raise LedgerProblem(f"{checkout} does not exist")
    with _locked(checkout):
        saved: dict[str, bytes] = {}
        for rel, name, digest in entries:
            try:
                data = (folder / name).read_bytes()
            except OSError as error:
                raise LedgerProblem(
                    f"{name} in {folder} cannot be read: {error}"
                ) from error
            if _sha256(data) != digest:
                raise LedgerProblem(f"{name} in {folder} does not match its checksum")
            saved[rel] = data
        head = _head(checkout)
        if _staged(checkout):
            raise LedgerProblem(f"{checkout} has staged changes")
        current: dict[str, bytes] = {}
        joined: dict[str, bytes] = {}
        for rel, data in saved.items():
            path = checkout / rel
            if path.is_symlink() or not path.is_file():
                raise LedgerProblem(f"{rel} is not a regular file")
            current[rel] = path.read_bytes()
            problem = _byte_problem(current[rel])
            if problem:
                raise LedgerProblem(f"{rel} {problem}")
            committed = _version(checkout, base, rel)
            if committed is None:
                raise LedgerProblem(f"{rel} is not tracked")
            joined[rel] = _join(rel, committed, data, current[rel])
        if _head(checkout) != head or _staged(checkout):
            raise LedgerProblem(f"{checkout} changed while the rows were joined")
        for rel in joined:
            if (checkout / rel).read_bytes() != current[rel]:
                raise LedgerProblem(f"{rel} changed while the rows were joined")
        for rel, data in joined.items():
            if data != current[rel]:
                _replace(checkout / rel, data)
        _discard(folder)
    return list(joined)
