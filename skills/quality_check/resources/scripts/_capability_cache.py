"""Content-addressed cache of passing capability results shared by every worktree of a repository.

A provider manifest may declare, per capability, the paths whose committed content decides the
result (closure), the files the capability produces (artifacts) and commands whose output joins
the key (key_commands). A capability whose key matches a stored PASS and whose closure is clean is
not executed and its artifacts are restored. The store lives under the git common directory, so
every worktree and pool slot of one repository shares it, and nothing is read or written outside
the repository and that directory. Each store writes its artifacts into a new generation directory
that only its record names, and the record replaces the previous one in a single step, so a failed
store leaves the previous record and its artifacts intact. The record also holds the content digest
of every required output, so a PASS is reused only where those files are the ones it was earned with.
Uses the Python 3 stdlib and the manifest path validator only.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
import contextlib
from datetime import datetime, timezone
import fcntl
import functools
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any
import uuid

from _provider_manifest_common import (  # type: ignore[import-not-found]
    is_safe_relative_path,
)

CACHE_SCHEMA_VERSION = 1
CACHE_READ_PROFILES: frozenset[str] = frozenset({"pr", "epic"})
KEY_COMMAND_TIMEOUT_SEC = 30
_LOCK_NAME = ".lock"
_SAFE_NAME = re.compile(r"[A-Za-z0-9_.-]+")


def _git(repo_root: Path, *args: str) -> str | None:
    """Return the stripped stdout of git run in repo_root, or None when git cannot answer."""
    try:
        res = subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout.strip() if res.returncode == 0 else None


def _paths(entry: Mapping[str, Any], field: str) -> list[Any]:
    """Return the declared list at field; anything else counts as not declared."""
    value = entry.get(field)
    return list(value) if isinstance(value, list) else []


def _miss(reason: str) -> dict[str, Any]:
    return {"hit": False, "reason": reason, "head_sha": "", "duration": 0.0}


def _peek_result(
    would_hit: bool | None,
    reason: str,
    *,
    head_sha: str = "",
    duration: float = 0.0,
) -> dict[str, Any]:
    return {
        "would_hit": would_hit,
        "reason": reason,
        "head_sha": head_sha,
        "duration": duration,
    }


def _output_exists(repo_root: Path, rel_path: str) -> bool:
    """Return True when rel_path exists as a regular file or a non-empty directory."""
    target = repo_root / rel_path
    try:
        if target.is_file():
            return True
        if target.is_dir():
            return any(target.iterdir())
    except OSError:
        return False
    return False


def _raise_scan_error(error: OSError) -> None:
    """Stop os.walk at a folder it cannot list; by default it skips the folder silently."""
    raise error


def _output_digest(repo_root: Path, rel_path: str) -> str | None:
    """Return the content digest of a file or directory tree, or None when any part is unreadable."""
    target = repo_root / rel_path
    digest = hashlib.sha256()
    try:
        files = [target]
        if target.is_dir():
            files = []
            for folder, subfolders, names in os.walk(target, onerror=_raise_scan_error):
                # os.walk does not enter a linked folder, so the link itself is refused below.
                links = [name for name in subfolders if Path(folder, name).is_symlink()]
                files += [Path(folder, name) for name in names + links]
        for path in sorted(files):
            # Reading a named pipe would block for ever.
            if not path.is_file():
                return None
            digest.update(os.fsencode(path.relative_to(target)) + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    except OSError:
        return None
    return digest.hexdigest()


def _required_output_problem(
    repo_root: Path, record: Mapping[str, Any], outputs: Sequence[str]
) -> str | None:
    """Return why outputs cannot back the stored PASS, or None when they are unchanged."""
    if any(not _output_exists(repo_root, req) for req in outputs):
        return "required_output_missing"
    digests = record.get("required_outputs")
    recorded = digests if isinstance(digests, dict) else {}
    for req in outputs:
        digest = _output_digest(repo_root, req)
        if digest is None or digest != recorded.get(req):
            return "required_output_changed"
    return None


def cache_root(repo_root: Path) -> Path | None:
    """Return <git common dir>/d3nexus/quality-cache for repo_root, or None when git fails."""
    common = _git(repo_root, "rev-parse", "--git-common-dir")
    if not common:
        return None
    return (repo_root / common).resolve() / "d3nexus" / "quality-cache"


def _key_command_output(repo_root: Path, argv: Sequence[str]) -> str | None:
    try:
        res = subprocess.run(
            list(argv),
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=KEY_COMMAND_TIMEOUT_SEC,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout if res.returncode == 0 else None


def _static_key_parts(
    repo_root: Path,
    entry: Mapping[str, Any],
    command: Sequence[str],
    base_ref: str,
    *,
    uses_base_ref: bool,
) -> list[Any] | None:
    """Return deterministic key components before key_commands, or None if unavailable."""
    closure = _paths(entry, "closure")
    if not closure:
        return None
    parts: list[Any] = [CACHE_SCHEMA_VERSION]
    for path in closure:
        tree = _git(repo_root, "rev-parse", f"HEAD:./{path}")
        if not tree:
            return None
        parts.append([path, tree])
    parts.append("\0".join(command))
    if uses_base_ref:
        base_sha = _git(repo_root, "rev-parse", base_ref)
        if base_sha is None:
            return None
        parts.append(base_sha)
    return parts


def _compute_key_bundle(
    repo_root: Path,
    entry: Mapping[str, Any],
    command: Sequence[str],
    base_ref: str,
    *,
    uses_base_ref: bool,
) -> tuple[str, str, str | None] | None:
    """Return (key, base_independent_key, base_sha), or None when inputs are unavailable."""
    parts = _static_key_parts(
        repo_root, entry, command, base_ref, uses_base_ref=uses_base_ref
    )
    if parts is None:
        return None
    if uses_base_ref:
        base_sha: str | None = str(parts[-1])
        base_independent_parts = list(parts[:-1])
    else:
        base_sha = None
        base_independent_parts = list(parts)
    for argv in _paths(entry, "key_commands"):
        output = _key_command_output(repo_root, argv)
        if output is None:
            return None
        parts.append(output)
        base_independent_parts.append(output)
    full_key = hashlib.sha256(json.dumps(parts).encode("utf-8")).hexdigest()
    base_ind_key = hashlib.sha256(
        json.dumps(base_independent_parts).encode("utf-8")
    ).hexdigest()
    return full_key, base_ind_key, base_sha


def compute_key(
    repo_root: Path,
    entry: Mapping[str, Any],
    command: Sequence[str],
    base_ref: str,
    *,
    uses_base_ref: bool,
) -> str | None:
    """Return the SHA-256 key of a capability run, or None when an input cannot be determined."""
    bundle = _compute_key_bundle(
        repo_root, entry, command, base_ref, uses_base_ref=uses_base_ref
    )
    return bundle[0] if bundle is not None else None


def _closure_status(repo_root: Path, entry: Mapping[str, Any]) -> str | None:
    """Return git's porcelain status of the closure paths, or None when git cannot answer."""
    return _git(
        repo_root, "status", "--porcelain", "-uall", "--", *_paths(entry, "closure")
    )


def closure_is_clean(repo_root: Path, entry: Mapping[str, Any]) -> bool:
    """Whether git reports no staged, unstaged or untracked change under the closure paths."""
    return _closure_status(repo_root, entry) == ""


def _has_unsafe_artifact(repo_root: Path, artifacts: Sequence[str]) -> bool:
    base = repo_root.resolve()
    return any(
        not is_safe_relative_path(artifact)
        or not (base / artifact).resolve().is_relative_to(base)
        for artifact in artifacts
    )


def _is_safe_name(name: str) -> bool:
    """Whether name is one path segment, so it cannot steer a cache path out of the cache root."""
    return _SAFE_NAME.fullmatch(name) is not None and name not in (".", "..")


def _prepare_bundle(
    repo_root: Path,
    provider_id: str,
    capability: str,
    entry: Mapping[str, Any],
    command: Sequence[str],
    base_ref: str,
    uses_base_ref: bool,
) -> tuple[Path, str, str, str | None] | str:
    """Run shared checks and return (root, key, base_independent_key, base_sha) or refusal."""
    if (
        not (_is_safe_name(provider_id) and _is_safe_name(capability))
        or _has_unsafe_artifact(repo_root, _paths(entry, "artifacts"))
        or _has_unsafe_artifact(repo_root, _paths(entry, "required_outputs"))
    ):
        return "unsafe_artifact_path"
    root = cache_root(repo_root)
    if root is None:
        return "no_git"
    status = _closure_status(repo_root, entry)
    if status is None:
        return "no_git"
    if status:
        return "dirty_closure"
    bundle = _compute_key_bundle(
        repo_root, entry, command, base_ref, uses_base_ref=uses_base_ref
    )
    if bundle is None:
        return "key_unavailable"
    full_key, base_ind_key, base_sha = bundle
    return (root, full_key, base_ind_key, base_sha)


def _prepare(
    repo_root: Path,
    provider_id: str,
    capability: str,
    entry: Mapping[str, Any],
    command: Sequence[str],
    base_ref: str,
    uses_base_ref: bool,
) -> tuple[Path, str] | str:
    """Run the checks lookup and store share; return (cache root, key) or the reason to refuse."""
    prepared = _prepare_bundle(
        repo_root, provider_id, capability, entry, command, base_ref, uses_base_ref
    )
    if isinstance(prepared, str):
        return prepared
    return (prepared[0], prepared[1])


@contextlib.contextmanager
def _locked(root: Path, *, exclusive: bool) -> Iterator[None]:
    """Hold the cache lock; a reader opens the existing lock file and never creates it."""
    flags = (os.O_RDWR | os.O_CREAT) if exclusive else os.O_RDONLY
    fd = os.open(root / _LOCK_NAME, flags, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        yield
    finally:
        os.close(fd)


def _read_record(path: Path) -> dict[str, Any] | None:
    """Return the record at path, or None when it is unreadable or not shaped like a record."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    duration = data.get("duration")
    generation = data.get("generation")
    artifacts = data.get("artifacts")
    well_formed = (
        data.get("schema_version") == CACHE_SCHEMA_VERSION
        and isinstance(data.get("key"), str)
        and isinstance(data.get("head_sha"), str)
        and bool(data["head_sha"])
        and isinstance(duration, (int, float))
        and not isinstance(duration, bool)
        and isinstance(generation, str)
        and _is_safe_name(generation)
        and isinstance(artifacts, list)
        and all(isinstance(artifact, str) for artifact in artifacts)
    )
    return data if well_formed else None


def _is_base_ref_moved(
    record: Mapping[str, Any],
    *,
    base_independent_key: str | None,
    base_sha: str | None,
) -> bool:
    """Return True iff closure/command/key_commands match and only base_sha changed."""
    if base_independent_key is None or base_sha is None:
        return False
    rec_ind = record.get("base_independent_key")
    rec_base = record.get("base_sha")
    return (
        isinstance(rec_ind, str)
        and isinstance(rec_base, str)
        and rec_ind == base_independent_key
        and rec_base != base_sha
    )


def _serve(
    repo_root: Path,
    root: Path,
    name: str,
    key: str,
    artifacts: Sequence[str],
    required_outputs: Sequence[str] = (),
    *,
    base_independent_key: str | None = None,
    base_sha: str | None = None,
) -> dict[str, Any]:
    record_path = root / f"{name}.json"
    if not record_path.is_file():
        return _miss("no_record")
    record = _read_record(record_path)
    if record is None:
        return _miss("corrupt_record")
    if record["key"] != key:
        if _is_base_ref_moved(
            record, base_independent_key=base_independent_key, base_sha=base_sha
        ):
            return _miss("base_ref_moved")
        return _miss("key_mismatch")
    if not set(artifacts) <= set(record["artifacts"]):
        return _miss("artifact_missing")
    generation = root / "artifacts" / name / record["generation"]
    copies = [(generation / a, repo_root / a) for a in artifacts]
    if not all(stored.is_file() for stored, _ in copies):
        return _miss("artifact_missing")
    artifact_set = set(artifacts)
    non_restored = [req for req in required_outputs if req not in artifact_set]
    problem = _required_output_problem(repo_root, record, non_restored)
    if problem is not None:
        return _miss(problem)
    try:
        for stored, target in copies:
            _write_atomically(target, functools.partial(_copy_file, stored))
    except OSError:
        return _miss("artifact_missing")
    if any(not _output_exists(repo_root, req) for req in required_outputs):
        return _miss("required_output_missing")
    return {
        "hit": True,
        "reason": "hit",
        "head_sha": record["head_sha"],
        "duration": float(record["duration"]),
    }


def _peek_locked(
    repo_root: Path,
    root: Path,
    name: str,
    exact_key: str | None,
    command: Sequence[str],
    artifacts: Sequence[str],
    required_outputs: Sequence[str],
    *,
    base_independent_key: str | None = None,
    base_sha: str | None = None,
) -> dict[str, Any]:
    record_path = root / f"{name}.json"
    if not record_path.is_file():
        return _peek_result(False, "no_record")
    record = _read_record(record_path)
    if record is None:
        return _peek_result(False, "corrupt_record")
    if exact_key is not None:
        if record["key"] != exact_key:
            if _is_base_ref_moved(
                record, base_independent_key=base_independent_key, base_sha=base_sha
            ):
                return _peek_result(False, "base_ref_moved")
            return _peek_result(False, "key_mismatch")
    elif isinstance(record.get("command"), list) and record["command"] != list(command):
        return _peek_result(False, "key_mismatch")
    if not set(artifacts) <= set(record["artifacts"]):
        return _peek_result(False, "artifact_missing")
    generation = root / "artifacts" / name / record["generation"]
    if not all((generation / artifact).is_file() for artifact in artifacts):
        return _peek_result(False, "artifact_missing")
    artifact_set = set(artifacts)
    non_restored = [req for req in required_outputs if req not in artifact_set]
    problem = _required_output_problem(repo_root, record, non_restored)
    if problem is not None:
        return _peek_result(False, problem)
    if exact_key is None:
        return _peek_result(
            None,
            "key_commands_unprobed",
            head_sha=str(record.get("head_sha") or ""),
            duration=float(record.get("duration") or 0.0),
        )
    return _peek_result(
        True,
        "hit",
        head_sha=record["head_sha"],
        duration=float(record["duration"]),
    )


def peek(
    repo_root: Path,
    provider_id: str,
    capability: str,
    entry: Mapping[str, Any],
    command: Sequence[str],
    base_ref: str,
    profile: str,
    *,
    uses_base_ref: bool,
) -> dict[str, Any]:
    """Read-only dry-run cache probe without copying artifacts or spawning key_commands."""
    if profile not in CACHE_READ_PROFILES:
        return _peek_result(False, "profile_bypass")
    artifacts = _paths(entry, "artifacts")
    required_outputs = _paths(entry, "required_outputs")
    if (
        not (_is_safe_name(provider_id) and _is_safe_name(capability))
        or _has_unsafe_artifact(repo_root, artifacts)
        or _has_unsafe_artifact(repo_root, required_outputs)
    ):
        return _peek_result(False, "unsafe_artifact_path")
    root = cache_root(repo_root)
    if root is None:
        return _peek_result(False, "no_git")
    status = _closure_status(repo_root, entry)
    if status is None:
        return _peek_result(False, "no_git")
    if status:
        return _peek_result(False, "dirty_closure")
    parts = _static_key_parts(
        repo_root, entry, command, base_ref, uses_base_ref=uses_base_ref
    )
    if parts is None:
        return _peek_result(False, "key_unavailable")
    has_key_commands = bool(_paths(entry, "key_commands"))
    exact_key = (
        None
        if has_key_commands
        else hashlib.sha256(json.dumps(parts).encode("utf-8")).hexdigest()
    )
    base_ind_key: str | None = None
    base_sha: str | None = None
    if uses_base_ref and not has_key_commands:
        base_sha = str(parts[-1])
        base_ind_key = hashlib.sha256(
            json.dumps(list(parts[:-1])).encode("utf-8")
        ).hexdigest()
    try:
        with _locked(root, exclusive=False):
            return _peek_locked(
                repo_root,
                root,
                f"{provider_id}__{capability}",
                exact_key,
                command,
                artifacts,
                required_outputs,
                base_independent_key=base_ind_key,
                base_sha=base_sha,
            )
    except OSError:
        return _peek_result(False, "no_record")


def lookup(
    repo_root: Path,
    provider_id: str,
    capability: str,
    entry: Mapping[str, Any],
    command: Sequence[str],
    base_ref: str,
    profile: str,
    *,
    uses_base_ref: bool,
) -> dict[str, Any]:
    """Serve a stored PASS for the capability and restore its artifacts, or say why not.

    Returns {"hit", "reason", "head_sha", "duration"}; head_sha and duration are those of the
    stored run on a hit and empty or zero otherwise.
    """
    if profile not in CACHE_READ_PROFILES:
        return _miss("profile_bypass")
    prepared = _prepare_bundle(
        repo_root, provider_id, capability, entry, command, base_ref, uses_base_ref
    )
    if isinstance(prepared, str):
        return _miss(prepared)
    root, key, base_ind_key, base_sha = prepared
    try:
        with _locked(root, exclusive=False):
            return _serve(
                repo_root,
                root,
                f"{provider_id}__{capability}",
                key,
                _paths(entry, "artifacts"),
                _paths(entry, "required_outputs"),
                base_independent_key=base_ind_key if uses_base_ref else None,
                base_sha=base_sha if uses_base_ref else None,
            )
    except OSError:
        return _miss("no_record")


def _write_atomically(dest: Path, fill: Callable[[Path], object]) -> None:
    """Write dest through a temporary file in its directory and os.replace."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=".tmp-")
    os.close(fd)
    try:
        fill(Path(tmp_name))
        os.replace(tmp_name, dest)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def _copy_file(src: Path, dst: Path) -> None:
    """Copy the content and permission bits of src to dst, which gets a fresh mtime."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    shutil.copymode(src, dst)


def _prune_generations(stored_dir: Path, keep: str) -> None:
    """Delete every stored generation but keep: leftovers of failed or superseded stores."""
    try:
        children = list(stored_dir.iterdir())
    except OSError:
        return
    for child in children:
        if child.name == keep:
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, ignore_errors=True)
        else:
            with contextlib.suppress(OSError):
                child.unlink()


def store(
    repo_root: Path,
    provider_id: str,
    capability: str,
    entry: Mapping[str, Any],
    command: Sequence[str],
    base_ref: str,
    duration: float,
    *,
    uses_base_ref: bool,
    expected_key: str | None = None,
) -> dict[str, Any]:
    """Store a passing run with its artifacts, or return {"stored": False, "reason": ...}.

    expected_key is the key compute_key returned before the run started; when given, a run whose
    key inputs changed while it executed is refused with reason key_changed.
    """
    prepared = _prepare_bundle(
        repo_root, provider_id, capability, entry, command, base_ref, uses_base_ref
    )
    if isinstance(prepared, str):
        return {"stored": False, "reason": prepared}
    root, key, base_ind_key, base_sha = prepared
    if expected_key is not None and key != expected_key:
        return {"stored": False, "reason": "key_changed"}
    artifacts = _paths(entry, "artifacts")
    required_outputs = _paths(entry, "required_outputs")
    head_sha = _git(repo_root, "rev-parse", "HEAD")
    if head_sha is None:
        return {"stored": False, "reason": "no_git"}
    if not all((repo_root / artifact).is_file() for artifact in artifacts):
        return {"stored": False, "reason": "artifact_missing"}
    if not all(_output_exists(repo_root, req) for req in required_outputs):
        return {"stored": False, "reason": "required_output_missing"}
    digests = {req: _output_digest(repo_root, req) for req in required_outputs}
    if None in digests.values():
        return {"stored": False, "reason": "required_output_unreadable"}
    name = f"{provider_id}__{capability}"
    generation = uuid.uuid4().hex
    record: dict[str, Any] = {
        "schema_version": CACHE_SCHEMA_VERSION,
        "key": key,
        "base_independent_key": base_ind_key,
        "head_sha": head_sha,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "duration": duration,
        "command": list(command),
        "artifacts": artifacts,
        "required_outputs": digests,
        "generation": generation,
    }
    if base_sha is not None:
        record["base_sha"] = base_sha
    stored_dir = root / "artifacts" / name
    try:
        root.mkdir(parents=True, exist_ok=True)
        with _locked(root, exclusive=True):
            try:
                (stored_dir / generation).mkdir(parents=True)
                for artifact in artifacts:
                    _copy_file(repo_root / artifact, stored_dir / generation / artifact)
                _write_atomically(
                    root / f"{name}.json",
                    lambda tmp: tmp.write_text(
                        json.dumps(record, indent=2) + "\n", encoding="utf-8"
                    ),
                )
            except BaseException:
                shutil.rmtree(stored_dir / generation, ignore_errors=True)
                raise
            _prune_generations(stored_dir, keep=generation)
    except OSError:
        return {"stored": False, "reason": "write_failed"}
    return {"stored": True, "reason": "stored"}
