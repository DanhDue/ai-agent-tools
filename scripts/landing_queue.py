#!/usr/bin/env python3
"""Per-repository landing queue, base pins, ordering advisor, and opt-in hooks.

Standard library only plus sibling modules in `scripts/` (`_worker_records`, `persona_config`).
State lives under `<git-common-dir>/d3nexus/landing-queue/`, shared across all linked
worktrees and isolated Antigravity profiles without requiring a daemon or database.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import fcntl
import hmac
import json
import os
import re
import secrets
import shlex
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
_KIT_ROOT = _SCRIPTS_DIR.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _worker_records  # noqa: E402
import persona_config  # noqa: E402

try:
    from datetime import UTC
except ImportError:
    UTC = timezone.utc  # type: ignore[attr-defined]

SCHEMA_VERSION = 1
HISTORY_CAP = 200
DEFAULT_DISK_FLOOR_GIB = 10.0
DEFAULT_DISK_FLOOR_CONCURRENT_GIB = 20.0

SYNCING_TTL_SECONDS = 30 * 60
VERIFYING_GRACE_SECONDS = 15 * 60
AWAITING_OWNER_TTL_SECONDS = 55 * 60
LANDING_TTL_SECONDS = 10 * 60
PARKED_PRIORITY_TTL_SECONDS = 4 * 60 * 60

ACTIVE_STATES = ("SYNCING", "VERIFYING", "AWAITING_OWNER", "LANDING")
VALID_SET_STATES = (*ACTIVE_STATES, "PARKED_READY")
HOOK_NAMES = ("pre-commit", "pre-merge-commit")
HOOK_MARKER = "# d3nexus-landing-queue-hook-v1"
HOOK_ORIG_SUFFIX = ".d3nexus-orig"

_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_DEPENDS_ON_EPIC_RE = re.compile(
    r"^\s*(?:[-*]\s*)?\*\*Depends on epic\*\*:\s*(.+?)\s*$",
    re.MULTILINE | re.IGNORECASE,
)
_HOLDER_ALLOWED_KEYS = (
    "pid",
    "started",
    "repo_name",
    "repo_common_dir",
    "epic_slug",
    "profile",
    "phase",
    "started_at",
    "heartbeat_at",
)
_PRESSURE_LABELS = {1: "normal", 2: "warning", 4: "critical"}


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _format_iso(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_iso(raw: str | None) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _parse_timestamp_key(raw: str | None) -> float:
    parsed = _parse_iso(raw)
    return parsed.timestamp() if parsed is not None else float("inf")


def _effective_now(now_arg: str | datetime | None) -> datetime:
    if isinstance(now_arg, datetime):
        return now_arg.astimezone(UTC)
    if isinstance(now_arg, str) and now_arg.strip():
        parsed = _parse_iso(now_arg)
        if parsed is None:
            raise ValueError(f"Invalid ISO-8601 timestamp: {now_arg!r}")
        return parsed
    return _utc_now()


def normalize_slug(slug: str) -> str:
    """Normalize an epic identifier for cross-style matching (`_` vs `-`)."""
    return slug.strip().replace("_", "-").lower()


def validate_slug(slug: str) -> str:
    """Validate an epic slug against path traversal and unsafe characters."""
    cleaned = slug.strip()
    if not cleaned or ".." in cleaned or not _SLUG_RE.match(cleaned):
        raise ValueError(f"Invalid epic slug: {slug!r}")
    return cleaned


def _strip_profile_home(raw_home: str) -> Path:
    if "/antigravity_homes/" in raw_home:
        return Path(raw_home.split("/antigravity_homes/", 1)[0])
    if raw_home.endswith("/antigravity_homes"):
        return Path(raw_home[: -len("/antigravity_homes")])
    return Path(raw_home)


def resolve_lock_dir(env: Mapping[str, str] | None = None) -> Path:
    """Resolve the shared host lock dir: D3NEXUS_LOCK_DIR > REAL_HOME > stripped HOME."""
    active_env = os.environ if env is None else env
    explicit_dir = (active_env.get("D3NEXUS_LOCK_DIR") or "").strip()
    if explicit_dir:
        return Path(explicit_dir)

    env_real = (active_env.get("REAL_HOME") or "").strip()
    if env_real:
        return persona_config.get_real_home(env_real) / ".d3nexus" / "locks"

    if env is None:
        return persona_config.get_real_home(None) / ".d3nexus" / "locks"

    home_env = (active_env.get("HOME") or "").strip()
    if home_env:
        return _strip_profile_home(home_env) / ".d3nexus" / "locks"
    return persona_config.get_real_home(None) / ".d3nexus" / "locks"


def _run_git(
    cwd: Path,
    *args: str,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=check,
    )


def get_git_common_dir(cwd: Path | None = None) -> Path:
    """Resolve `<git-common-dir>` as an absolute path independent of profile HOME."""
    target = Path.cwd() if cwd is None else cwd
    proc = _run_git(target, "rev-parse", "--git-common-dir")
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout).strip() or "not a git repository"
        raise RuntimeError(f"git rev-parse --git-common-dir failed: {msg}")
    raw = proc.stdout.strip()
    common = Path(raw)
    return common.resolve() if common.is_absolute() else (target / common).resolve()


def _repo_name_from_common_dir(common_dir: Path) -> str:
    if common_dir.name == ".git":
        return common_dir.parent.name
    return common_dir.name


def queue_dir(common_dir: Path) -> Path:
    return common_dir / "d3nexus" / "landing-queue"


def state_path(common_dir: Path) -> Path:
    return queue_dir(common_dir) / "state.json"


def lock_path(common_dir: Path) -> Path:
    return queue_dir(common_dir) / "queue.lock"


def pins_dir(common_dir: Path) -> Path:
    return queue_dir(common_dir) / "pins"


def pin_path(common_dir: Path, epic: str) -> Path:
    return pins_dir(common_dir) / f"{validate_slug(epic)}.json"


def default_branch_state() -> dict[str, Any]:
    return {
        "active_turn": None,
        "queue": [],
        "parked": [],
        "owner_overrides": [],
    }


def default_state() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "branches": {},
        "history": [],
    }


def _atomic_write_json(
    path: Path, payload: Mapping[str, Any], mode: int = 0o600
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.tmp-")
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


@contextlib.contextmanager
def queue_lock(common_dir: Path) -> Iterator[None]:
    """Acquire exclusive kernel flock on `<git-common-dir>/d3nexus/landing-queue/queue.lock`."""
    lpath = lock_path(common_dir)
    lpath.parent.mkdir(parents=True, exist_ok=True)
    with lpath.open("a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def load_state(common_dir: Path) -> dict[str, Any]:
    """Load `state.json`, returning a fresh default state if absent."""
    spath = state_path(common_dir)
    if not spath.is_file():
        return default_state()
    raw = json.loads(spath.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("landing-queue state.json root must be an object")
    raw.setdefault("schema_version", SCHEMA_VERSION)
    raw.setdefault("branches", {})
    raw.setdefault("history", [])
    return raw


def save_state(common_dir: Path, state: Mapping[str, Any]) -> None:
    """Persist `state.json` atomically with mode `0o600`."""
    _atomic_write_json(state_path(common_dir), state, mode=0o600)


def _branch_state(state: dict[str, Any], base: str) -> dict[str, Any]:
    branches = state.setdefault("branches", {})
    if base not in branches or not isinstance(branches[base], dict):
        branches[base] = default_branch_state()
    bstate = branches[base]
    bstate.setdefault("active_turn", None)
    bstate.setdefault("queue", [])
    bstate.setdefault("parked", [])
    bstate.setdefault("owner_overrides", [])
    return bstate


def append_history(
    state: dict[str, Any],
    base: str,
    event: str,
    epic: str,
    detail: str = "",
    *,
    now: datetime | None = None,
) -> None:
    """Append an audit event and cap `history` at the most recent 200 entries."""
    ts = _format_iso(now or _utc_now())
    history: list[dict[str, Any]] = state.setdefault("history", [])
    history.append(
        {
            "ts": ts,
            "base": base,
            "event": event,
            "epic": epic,
            "detail": detail,
        }
    )
    if len(history) > HISTORY_CAP:
        del history[:-HISTORY_CAP]


def sanitize_active_turn(turn: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Return a copy of `active_turn` stripped of secret tokens."""
    if turn is None:
        return None
    return {k: v for k, v in turn.items() if k != "token"}


def _record_repo_seen(common_dir: Path, env: Mapping[str, str] | None = None) -> None:
    """Register `repo_common_dir` in `<lock_dir>/repos_seen.json` (sanitized path list)."""
    lock_dir = resolve_lock_dir(env)
    seen_path = lock_dir / "repos_seen.json"
    repo_str = str(common_dir.resolve())
    try:
        lock_dir.mkdir(parents=True, exist_ok=True)
        existing: list[str] = []
        if seen_path.is_file():
            try:
                loaded = json.loads(seen_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and isinstance(loaded.get("repos"), list):
                    existing = [str(item) for item in loaded["repos"] if item]
            except (OSError, json.JSONDecodeError):
                existing = []
        repos = sorted(set(existing) | {repo_str})
        _atomic_write_json(
            seen_path,
            {"schema_version": SCHEMA_VERSION, "repos": repos},
            mode=0o600,
        )
    except OSError:
        return


def _read_repos_seen(lock_dir: Path) -> list[Path]:
    seen_path = lock_dir / "repos_seen.json"
    if not seen_path.is_file():
        return []
    try:
        loaded = json.loads(seen_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(loaded, dict) or not isinstance(loaded.get("repos"), list):
        return []
    paths: list[Path] = []
    for item in loaded["repos"]:
        if isinstance(item, str) and item.strip():
            cand = Path(item)
            if cand.is_dir():
                paths.append(cand.resolve())
    return paths


def _load_contract_map(repo_root: Path) -> dict[str, Any] | None:
    cfg_path = repo_root / ".agents" / "contract_map.json"
    if not cfg_path.is_file():
        return None
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def resolve_default_base(repo_root: Path, explicit_base: str | None = None) -> str:
    """Resolve target base branch from flag, contract_map.json, or local trunk refs."""
    if explicit_base and explicit_base.strip():
        return explicit_base.strip()
    cmap = _load_contract_map(repo_root)
    if cmap is not None:
        base_ref = cmap.get("base_ref")
        if isinstance(base_ref, str) and base_ref.strip():
            return base_ref.strip()
    for candidate in ("develop", "main"):
        proc = _run_git(
            repo_root, "show-ref", "--verify", "--quiet", f"refs/heads/{candidate}"
        )
        if proc.returncode == 0:
            return candidate
    return "develop"


def _compile_glob(pattern: str) -> re.Pattern[str]:
    pattern = pattern.strip()
    regex = ""
    index = 0
    length = len(pattern)
    while index < length:
        if pattern.startswith("/**", index) and index + 3 == length:
            regex += r"(?:/.*)?"
            index += 3
        elif pattern.startswith("**/", index):
            regex += r"(?:[^/]+/)*"
            index += 3
        elif pattern.startswith("**", index):
            regex += r".*"
            index += 2
        elif pattern[index] == "*":
            regex += r"[^/]*"
            index += 1
        elif pattern[index] == "?":
            regex += r"[^/]"
            index += 1
        else:
            regex += re.escape(pattern[index])
            index += 1
    return re.compile(rf"\A{regex}\Z")


def _path_matches_domain(path: str, domain_cfg: Mapping[str, Any]) -> bool:
    normalized = path.replace("\\", "/").lstrip("/").removeprefix("./")
    for excl in domain_cfg.get("exclude") or ():
        if isinstance(excl, str) and _compile_glob(excl).search(normalized):
            return False
    for inc in domain_cfg.get("paths") or ():
        if isinstance(inc, str) and _compile_glob(inc).search(normalized):
            return True
    return False


def is_migration_file(path: str) -> bool:
    """Return True if path matches migration globs (`**/migrations/**`, `**/*.sql`, `**/alembic/**`)."""
    norm = path.replace("\\", "/").lstrip("/").removeprefix("./").lower()
    if norm.endswith(".sql"):
        return True
    parts = norm.split("/")
    return "migrations" in parts or "alembic" in parts


def is_unit0_shared_only(changed_files: Sequence[str]) -> bool:
    """Return True when every changed file is a shared contract or migration foundation file."""
    if not changed_files:
        return False
    for raw in changed_files:
        norm = raw.replace("\\", "/").lstrip("/").removeprefix("./")
        is_contract = (
            norm.startswith("shared-contracts/")
            or "/shared-contracts/" in norm
            or norm in (".agents/contract_map.json", ".agents/contract_sync.json")
        )
        if not (is_contract or is_migration_file(norm)):
            return False
    return True


def _compute_branch_metadata(repo_root: Path, base: str, branch: str) -> dict[str, Any]:
    changed_files: list[str] = []
    if (
        _run_git(repo_root, "rev-parse", "--verify", f"{branch}^{{commit}}").returncode
        == 0
    ):
        mb_proc = _run_git(repo_root, "merge-base", base, branch)
        diff_base = mb_proc.stdout.strip() if mb_proc.returncode == 0 else base
        diff_proc = _run_git(repo_root, "diff", "--name-only", f"{diff_base}..{branch}")
        if diff_proc.returncode == 0:
            changed_files = sorted(
                {line.strip() for line in diff_proc.stdout.splitlines() if line.strip()}
            )
    cmap = _load_contract_map(repo_root)
    domains_cfg = cmap.get("domains") if isinstance(cmap, dict) else None
    contract_domains: list[str] = []
    if isinstance(domains_cfg, dict) and changed_files:
        for dname, dcfg in sorted(domains_cfg.items()):
            if isinstance(dcfg, Mapping) and any(
                _path_matches_domain(path, dcfg) for path in changed_files
            ):
                contract_domains.append(str(dname))
    migration_files = [path for path in changed_files if is_migration_file(path)]
    return {
        "changed_files": changed_files,
        "contract_domains": contract_domains,
        "migration_files": migration_files,
        "is_unit0_shared_only": is_unit0_shared_only(changed_files),
    }


def _read_hld_depends(repo_root: Path, epic: str) -> list[str]:
    norm_u = epic.strip().replace("-", "_")
    norm_h = epic.strip().replace("_", "-")
    candidates = [
        repo_root / ".devtool" / "epic" / norm_u / f"{norm_u}.md",
        repo_root / ".devtool" / "epic" / norm_h / f"{norm_h}.md",
        repo_root / ".devtool" / "epic" / epic / f"{epic}.md",
    ]
    for path in candidates:
        if path.name.endswith(".vi.md") or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        match = _DEPENDS_ON_EPIC_RE.search(text)
        if not match:
            return []
        raw_val = match.group(1).strip().strip("`")
        if not raw_val or raw_val.lower() in ("none", "n/a", "-"):
            return []
        deps: list[str] = []
        for token in raw_val.split(","):
            cleaned = token.strip().strip("`")
            if cleaned and cleaned.lower() != "none":
                with contextlib.suppress(ValueError):
                    deps.append(validate_slug(cleaned))
        return deps
    return []


def _parse_depends_args(raw_deps: Sequence[str] | None) -> list[str]:
    deps: list[str] = []
    for item in raw_deps or ():
        for part in item.split(","):
            cleaned = part.strip()
            if cleaned:
                deps.append(validate_slug(cleaned))
    return deps


def _sanitize_holder(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    sanitized: dict[str, Any] = {}
    for key in _HOLDER_ALLOWED_KEYS:
        if key in raw:
            sanitized[key] = raw[key]
    if "started" not in sanitized and "process_start_time" in raw:
        sanitized["started"] = raw["process_start_time"]
    return sanitized or None


def _is_lock_held(lpath: Path) -> bool:
    if not lpath.is_file():
        return False
    try:
        with lpath.open("r", encoding="utf-8") as fh:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            except OSError as exc:
                if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                    return True
                return False
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            return False
    except OSError:
        return False


def _read_holder_meta(lock_dir: Path) -> dict[str, Any] | None:
    hpath = lock_dir / "heavy_gate_holder.json"
    if not hpath.is_file():
        return None
    try:
        raw = json.loads(hpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return _sanitize_holder(raw)


def _is_heavy_gate_held_by(
    lock_dir: Path, runner_pid: Any, runner_started: Any
) -> bool:
    if not isinstance(runner_pid, int) or runner_pid <= 0:
        return False
    if not _is_lock_held(lock_dir / "heavy_gate_turn.lock"):
        return False
    holder = _read_holder_meta(lock_dir)
    if holder is None:
        return False
    if holder.get("pid") != runner_pid:
        return False
    if isinstance(runner_started, str) and runner_started:
        holder_started = holder.get("started")
        return bool(holder_started and holder_started == runner_started)
    return True


def _parse_non_neg_float(raw: str | None) -> float | None:
    if raw is None or not raw.strip():
        return None
    try:
        val = float(raw.strip())
    except ValueError:
        return None
    return val if val >= 0.0 else None


def _read_free_disk_gib(repo_root: Path, env: Mapping[str, str]) -> float | None:
    sim = _parse_non_neg_float(env.get("D3NEXUS_SIMULATE_FREE_DISK_GB"))
    if sim is not None:
        return round(sim, 2)
    for cand in (repo_root, Path("/")):
        try:
            st = os.statvfs(cand)
            return round((st.f_bavail * st.f_frsize) / float(1024**3), 2)
        except (AttributeError, OSError):
            continue
    return None


def _read_memory_pressure_label() -> str:
    if sys.platform != "darwin":
        return "unknown"
    try:
        proc = subprocess.run(
            ["sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    if proc.returncode != 0:
        return "unknown"
    try:
        level = int(proc.stdout.strip())
    except ValueError:
        return "unknown"
    return _PRESSURE_LABELS.get(level, f"level-{level}")


def _read_repo_disk_floor_gib(repo_root: Path) -> float | None:
    reg_path = repo_root / ".agents" / "quality" / "check_quality.json"
    if not reg_path.is_file():
        return None
    try:
        data = json.loads(reg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    raw = data.get("gate_min_free_disk_gb")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    val = float(raw)
    if val != val or val < 0.0:
        return None
    return val


def _has_live_heavy_slot(lock_dir: Path) -> bool:
    if not lock_dir.is_dir():
        return False
    for path in sorted(lock_dir.glob("heavy_quality_slot_*.lock")):
        if _is_lock_held(path):
            return True
    return False


def read_heavy_gate_status(
    lock_dir: Path,
    repo_root: Path,
    env: Mapping[str, str] | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Read sanitized machine heavy-gate slot status, trusting kernel flock first."""
    active_env = os.environ if env is None else env
    held = _is_lock_held(lock_dir / "heavy_gate_turn.lock")
    holder = _read_holder_meta(lock_dir) if held else None
    elapsed_min: int | None = None
    if holder is not None:
        started_dt = _parse_iso(holder.get("started_at"))
        if started_dt is not None:
            elapsed_min = max(
                0, int(((now or _utc_now()) - started_dt).total_seconds() // 60)
            )
    disk_floor = _parse_non_neg_float(active_env.get("D3NEXUS_GATE_MIN_FREE_DISK_GB"))
    if disk_floor is None:
        disk_floor = _read_repo_disk_floor_gib(repo_root)
    if disk_floor is None:
        disk_floor = (
            DEFAULT_DISK_FLOOR_CONCURRENT_GIB
            if _has_live_heavy_slot(lock_dir)
            else DEFAULT_DISK_FLOOR_GIB
        )
    return {
        "lock_dir": str(lock_dir),
        "held": held,
        "holder": holder,
        "elapsed_minutes": elapsed_min,
        "free_disk_gib": _read_free_disk_gib(repo_root, active_env),
        "disk_floor_gib": round(disk_floor, 2),
        "memory_pressure": _read_memory_pressure_label(),
    }


def _find_pin(common_dir: Path, epic: str) -> dict[str, Any] | None:
    pdir = pins_dir(common_dir)
    if not pdir.is_dir():
        return None
    direct = pdir / f"{epic}.json"
    candidates = [direct] if direct.is_file() else []
    target_norm = normalize_slug(epic)
    if not candidates:
        for path in sorted(pdir.glob("*.json")):
            if normalize_slug(path.stem) == target_norm:
                candidates.append(path)
                break
    for path in candidates:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(raw, dict):
            return {
                "epic": raw.get("epic"),
                "base_branch": raw.get("base_branch"),
                "base_pin_sha": raw.get("base_pin_sha"),
                "pinned_at": raw.get("pinned_at"),
                "review_done_at": raw.get("review_done_at"),
            }
    return None


def _remove_pin(common_dir: Path, epic: str) -> None:
    pdir = pins_dir(common_dir)
    if not pdir.is_dir():
        return
    target_norm = normalize_slug(epic)
    for path in list(pdir.glob("*.json")):
        if path.stem == epic or normalize_slug(path.stem) == target_norm:
            with contextlib.suppress(OSError):
                path.unlink()


def _pending_slug_norms(bstate: Mapping[str, Any]) -> set[str]:
    pending: set[str] = set()
    active = bstate.get("active_turn")
    if isinstance(active, Mapping) and active.get("epic"):
        pending.add(normalize_slug(str(active["epic"])))
    for section in ("queue", "parked"):
        for item in bstate.get(section) or ():
            if isinstance(item, Mapping) and item.get("epic"):
                pending.add(normalize_slug(str(item["epic"])))
    return pending


def _is_dep_eligible(entry: Mapping[str, Any], pending_norms: set[str]) -> bool:
    for dep in entry.get("depends_on") or ():
        if isinstance(dep, str) and normalize_slug(dep) in pending_norms:
            return False
    return True


def _entry_from_turn(
    turn: Mapping[str, Any],
    *,
    state_label: str,
    now_iso: str,
    parked_reason: str | None = None,
    stale_released_at: str | None = None,
    resume_priority: bool = False,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "epic": turn["epic"],
        "branch": turn.get("branch", ""),
        "state": state_label,
        "enqueued_at": turn.get("enqueued_at") or turn.get("since") or now_iso,
        "review_done_at": turn.get("review_done_at") or turn.get("since") or now_iso,
        "owner_priority": int(turn.get("owner_priority", 0)),
        "pass_over_count": int(turn.get("pass_over_count", 0)),
        "depends_on": list(turn.get("depends_on") or ()),
        "changed_files": list(turn.get("changed_files") or ()),
        "contract_domains": list(turn.get("contract_domains") or ()),
        "migration_files": list(turn.get("migration_files") or ()),
        "is_unit0_shared_only": bool(turn.get("is_unit0_shared_only", False)),
        "resume_priority": resume_priority,
        "parked_reason": parked_reason,
        "verified_base_sha": turn.get("verified_base_sha"),
        "verified_head_sha": turn.get("verified_head_sha"),
        "receipt_path": turn.get("receipt_path"),
        "stale_released_at": stale_released_at,
    }
    if state_label == "PARKED_READY":
        entry["parked_at"] = now_iso
    return entry


def apply_landed_side_effects(
    common_dir: Path | None,
    state: dict[str, Any],
    base: str,
    epic_entry: Mapping[str, Any],
    *,
    now: datetime | None = None,
    detail: str = "",
) -> list[str]:
    """Mark an epic landed, bump pass_over_count on eligible waiting epics, and prune its pin."""
    bstate = _branch_state(state, base)
    landed_epic = str(epic_entry["epic"])
    landed_norm = normalize_slug(landed_epic)
    landed_review_ts = _parse_timestamp_key(epic_entry.get("review_done_at"))
    # Capture pending slugs before removing landed_epic so epics waiting on it
    # stay dependency-ineligible and do not accrue pass_over_count when it lands.
    pending_norms = _pending_slug_norms(bstate)

    active = bstate.get("active_turn")
    if (
        isinstance(active, Mapping)
        and normalize_slug(str(active.get("epic", ""))) == landed_norm
    ):
        bstate["active_turn"] = None

    bstate["queue"] = [
        item
        for item in bstate["queue"]
        if normalize_slug(str(item.get("epic", ""))) != landed_norm
    ]
    bstate["parked"] = [
        item
        for item in bstate["parked"]
        if normalize_slug(str(item.get("epic", ""))) != landed_norm
    ]

    incremented: list[str] = []
    for item in bstate["queue"]:
        if not _is_dep_eligible(item, pending_norms):
            continue
        item_ts = _parse_timestamp_key(item.get("review_done_at"))
        if item_ts < landed_review_ts:
            item["pass_over_count"] = int(item.get("pass_over_count", 0)) + 1
            incremented.append(str(item["epic"]))

    if common_dir is not None:
        _remove_pin(common_dir, landed_epic)
    append_history(state, base, "LANDED", landed_epic, detail, now=now)
    return incremented


def _is_merged_into_base(repo_root: Path, head_sha: str | None, base: str) -> bool:
    if not head_sha:
        return False
    return (
        _run_git(repo_root, "merge-base", "--is-ancestor", head_sha, base).returncode
        == 0
    )


def _receipt_exists(repo_root: Path, turn: Mapping[str, Any]) -> bool:
    rpath_raw = turn.get("receipt_path")
    if isinstance(rpath_raw, str) and rpath_raw.strip():
        rpath = Path(rpath_raw)
        if not rpath.is_absolute():
            rpath = repo_root / rpath
        if rpath.is_file():
            return True
    return bool(turn.get("verified_head_sha"))


def _release_turn_to_queue_or_park(
    bstate: dict[str, Any],
    turn: Mapping[str, Any],
    *,
    now_iso: str,
    park: bool,
    reason: str,
) -> None:
    bstate["active_turn"] = None
    if park:
        bstate["parked"].append(
            _entry_from_turn(
                turn,
                state_label="PARKED_READY",
                now_iso=now_iso,
                parked_reason=reason,
                resume_priority=True,
            )
        )
    else:
        bstate["queue"].append(
            _entry_from_turn(
                turn,
                state_label="QUEUED",
                now_iso=now_iso,
                stale_released_at=now_iso,
            )
        )


def evaluate_lazy_ttls(
    state: dict[str, Any],
    repo_root: Path,
    base: str,
    *,
    now: datetime | None = None,
    lock_dir: Path | None = None,
    common_dir: Path | None = None,
) -> bool:
    """Evaluate sub-state TTLs and dead owner-pid leases lazily; return True if state changed."""
    bstate = _branch_state(state, base)
    cur = now or _utc_now()
    now_iso = _format_iso(cur)
    changed = False

    for pentry in bstate.get("parked") or ():
        if not isinstance(pentry, dict) or pentry.get("resume_priority") is not True:
            continue
        raw_parked_at = pentry.get("parked_at")
        parked_dt = (
            _parse_iso(raw_parked_at) if isinstance(raw_parked_at, str) else None
        )
        if parked_dt is None:
            continue
        elapsed_parked = (cur - parked_dt).total_seconds()
        if elapsed_parked >= PARKED_PRIORITY_TTL_SECONDS:
            pentry["resume_priority"] = False
            pentry["priority_expired_at"] = now_iso
            append_history(
                state,
                base,
                "PRIORITY_EXPIRED",
                str(pentry.get("epic", "")),
                f"PARKED_READY resume_priority expired after {int(elapsed_parked)}s",
                now=cur,
            )
            changed = True

    turn = bstate.get("active_turn")
    if not isinstance(turn, dict):
        return changed

    epic = str(turn.get("epic", ""))
    substate = str(turn.get("state", "SYNCING"))

    owner_pid = turn.get("owner_pid")
    if isinstance(owner_pid, int) and owner_pid > 0:
        try:
            os.kill(owner_pid, 0)
            killed_missing = False
        except ProcessLookupError:
            killed_missing = True
        except OSError:
            killed_missing = False
        if killed_missing:
            pid_dead = True
        else:
            live_started = _worker_records.process_start_time(owner_pid)
            recorded_started = turn.get("owner_started")
            pid_dead = (
                isinstance(recorded_started, str)
                and bool(recorded_started)
                and bool(live_started)
                and live_started != recorded_started
            )
        if pid_dead:
            if substate == "LANDING" and _is_merged_into_base(
                repo_root, turn.get("verified_head_sha"), base
            ):
                apply_landed_side_effects(
                    common_dir,
                    state,
                    base,
                    turn,
                    now=cur,
                    detail=f"owner pid {owner_pid} exited after merge",
                )
                return True
            should_park = substate == "AWAITING_OWNER" or _receipt_exists(
                repo_root, turn
            )
            _release_turn_to_queue_or_park(
                bstate,
                turn,
                now_iso=now_iso,
                park=should_park,
                reason=f"dead_owner_pid:{owner_pid}",
            )
            append_history(
                state,
                base,
                "DEAD_OWNER_RELEASED",
                epic,
                f"owner pid {owner_pid} exited",
                now=cur,
            )
            return True

    heartbeat = (
        _parse_iso(turn.get("heartbeat_at"))
        or _parse_iso(turn.get("state_since"))
        or cur
    )
    elapsed = (cur - heartbeat).total_seconds()

    if substate == "SYNCING" and elapsed >= SYNCING_TTL_SECONDS:
        _release_turn_to_queue_or_park(
            bstate,
            turn,
            now_iso=now_iso,
            park=False,
            reason="syncing_ttl_expired",
        )
        append_history(
            state,
            base,
            "STALE_RELEASED",
            epic,
            f"SYNCING expired after {int(elapsed)}s",
            now=cur,
        )
        return True

    if substate == "VERIFYING":
        eff_lock_dir = lock_dir if lock_dir is not None else resolve_lock_dir()
        if _is_heavy_gate_held_by(
            eff_lock_dir, turn.get("runner_pid"), turn.get("runner_started")
        ):
            changed = (
                turn.get("last_lock_held_at") != now_iso
                or turn.get("runner_lock_exited_at") is not None
            )
            turn["last_lock_held_at"] = now_iso
            turn["runner_lock_exited_at"] = None
            return changed
        ref_dt = (
            _parse_iso(turn.get("runner_lock_exited_at"))
            or _parse_iso(turn.get("last_lock_held_at"))
            or heartbeat
        )
        post_exit_elapsed = (cur - ref_dt).total_seconds()
        if post_exit_elapsed >= VERIFYING_GRACE_SECONDS:
            should_park = _receipt_exists(repo_root, turn)
            _release_turn_to_queue_or_park(
                bstate,
                turn,
                now_iso=now_iso,
                park=should_park,
                reason="verifying_grace_expired",
            )
            event = "AUTO_PARK" if should_park else "STALE_RELEASED"
            append_history(
                state,
                base,
                event,
                epic,
                f"VERIFYING lock absent for {int(post_exit_elapsed)}s",
                now=cur,
            )
            return True
        return False

    if substate == "AWAITING_OWNER" and elapsed >= AWAITING_OWNER_TTL_SECONDS:
        _release_turn_to_queue_or_park(
            bstate,
            turn,
            now_iso=now_iso,
            park=True,
            reason="auto_park_ttl_55m",
        )
        append_history(
            state,
            base,
            "AUTO_PARK",
            epic,
            f"AWAITING_OWNER expired after {int(elapsed)}s",
            now=cur,
        )
        return True

    if substate == "LANDING" and elapsed >= LANDING_TTL_SECONDS:
        head_sha = turn.get("verified_head_sha")
        if not head_sha and turn.get("branch"):
            rev = _run_git(
                repo_root, "rev-parse", "--verify", f"{turn['branch']}^{{commit}}"
            )
            if rev.returncode == 0:
                head_sha = rev.stdout.strip()
        if _is_merged_into_base(repo_root, head_sha, base):
            apply_landed_side_effects(
                common_dir,
                state,
                base,
                turn,
                now=cur,
                detail="LANDING TTL confirmed merged via ancestry",
            )
            return True
        _release_turn_to_queue_or_park(
            bstate,
            turn,
            now_iso=now_iso,
            park=True,
            reason="landing_ttl_expired_not_merged",
        )
        append_history(
            state,
            base,
            "AUTO_PARK",
            epic,
            f"LANDING expired after {int(elapsed)}s; branch not merged",
            now=cur,
        )
        return True

    return changed


def _priority_parked_entries(
    bstate: Mapping[str, Any], pending_norms: set[str]
) -> list[dict[str, Any]]:
    parked = [
        item
        for item in bstate.get("parked") or ()
        if isinstance(item, dict)
        and item.get("resume_priority") is True
        and _is_dep_eligible(item, pending_norms)
    ]
    return sorted(
        parked,
        key=lambda p: (
            _parse_timestamp_key(p.get("parked_at")),
            _parse_timestamp_key(p.get("review_done_at")),
            str(p.get("epic", "")),
        ),
    )


def _blocks_queued_entry(
    parked_entry: Mapping[str, Any], queued_entry: Mapping[str, Any]
) -> bool:
    raw_parked_at = parked_entry.get("parked_at")
    parked_dt = _parse_iso(raw_parked_at) if isinstance(raw_parked_at, str) else None
    if parked_dt is None:
        return True
    parked_ts = parked_dt.timestamp()
    review_dt = _parse_iso(queued_entry.get("review_done_at"))
    if review_dt is not None and review_dt.timestamp() > parked_ts:
        return True
    enqueued_dt = _parse_iso(queued_entry.get("enqueued_at"))
    if enqueued_dt is not None and enqueued_dt.timestamp() > parked_ts:
        return True
    return False


def _default_queue_order(bstate: Mapping[str, Any]) -> list[dict[str, Any]]:
    queue_items = [item for item in bstate.get("queue") or () if isinstance(item, dict)]
    pending_norms = _pending_slug_norms(bstate)

    def sort_key(item: Mapping[str, Any]) -> tuple[Any, ...]:
        eligible_bucket = 0 if _is_dep_eligible(item, pending_norms) else 1
        pass_over = int(item.get("pass_over_count", 0))
        starving_bucket = 0 if (eligible_bucket == 0 and pass_over >= 2) else 1
        starving_tie = -pass_over if starving_bucket == 0 else 0
        prio = -int(item.get("owner_priority", 0))
        review_ts = _parse_timestamp_key(item.get("review_done_at"))
        return (
            eligible_bucket,
            starving_bucket,
            starving_tie,
            prio,
            review_ts,
            str(item.get("epic", "")),
        )

    return sorted(queue_items, key=sort_key)


def _migration_dirs(paths: Any) -> set[str]:
    dirs: set[str] = set()
    for raw in paths or ():
        if not isinstance(raw, str):
            continue
        norm = raw.replace("\\", "/").lstrip("/").removeprefix("./")
        parent = Path(norm).parent.as_posix()
        if parent and parent != ".":
            dirs.add(parent)
    return dirs


def _pair_overlaps(
    left: Mapping[str, Any], right: Mapping[str, Any]
) -> dict[str, list[str]]:
    shared_files = sorted(
        set(left.get("changed_files") or ()) & set(right.get("changed_files") or ())
    )
    shared_domains = sorted(
        set(left.get("contract_domains") or ())
        & set(right.get("contract_domains") or ())
    )
    shared_migrations = sorted(
        _migration_dirs(left.get("migration_files"))
        & _migration_dirs(right.get("migration_files"))
    )
    return {
        "files": shared_files,
        "domains": shared_domains,
        "migrations": shared_migrations,
    }


def _find_dependency_cycle(queued: Sequence[Mapping[str, Any]]) -> list[str]:
    by_norm = {normalize_slug(str(e["epic"])): e for e in queued}
    visiting: list[str] = []
    visited: set[str] = set()

    def dfs(node: str) -> list[str] | None:
        if node in visiting:
            cycle_norms = visiting[visiting.index(node) :]
            return sorted(str(by_norm[n]["epic"]) for n in cycle_norms)
        if node in visited:
            return None
        visiting.append(node)
        for dep in by_norm[node].get("depends_on") or ():
            dep_norm = normalize_slug(str(dep))
            if dep_norm in by_norm:
                found = dfs(dep_norm)
                if found:
                    return found
        visiting.pop()
        visited.add(node)
        return None

    for key in sorted(by_norm):
        found = dfs(key)
        if found:
            return found
    return []


def _format_pin_summary(
    repo_root: Path, common_dir: Path, base: str, epic: str
) -> dict[str, Any] | None:
    pin = _find_pin(common_dir, epic)
    if pin is None:
        return None
    sha = pin.get("base_pin_sha")
    behind: int | None = None
    if isinstance(sha, str) and sha:
        cnt = _run_git(repo_root, "rev-list", "--count", f"{sha}..{base}")
        if cnt.returncode == 0:
            with contextlib.suppress(ValueError):
                behind = int(cnt.stdout.strip())
    return {
        "base_pin_sha": sha,
        "base_branch": pin.get("base_branch"),
        "behind_commits": behind,
    }


def _ttl_remaining_seconds(
    turn: Mapping[str, Any], now: datetime, lock_dir: Path
) -> int | None:
    substate = str(turn.get("state", "SYNCING"))
    if substate == "VERIFYING" and _is_heavy_gate_held_by(
        lock_dir, turn.get("runner_pid"), turn.get("runner_started")
    ):
        return None
    ttl_map = {
        "SYNCING": SYNCING_TTL_SECONDS,
        "VERIFYING": VERIFYING_GRACE_SECONDS,
        "AWAITING_OWNER": AWAITING_OWNER_TTL_SECONDS,
        "LANDING": LANDING_TTL_SECONDS,
    }
    ttl = ttl_map.get(substate)
    if ttl is None:
        return None
    hb = (
        _parse_iso(turn.get("heartbeat_at"))
        or _parse_iso(turn.get("state_since"))
        or now
    )
    return max(0, int(ttl - (now - hb).total_seconds()))


def _build_repo_status(
    repo_root: Path,
    common_dir: Path,
    state: Mapping[str, Any],
    base: str,
    now: datetime,
    lock_dir: Path,
) -> dict[str, Any]:
    bstate = state.get("branches", {}).get(base, default_branch_state())
    rev = _run_git(repo_root, "rev-parse", "--short", base)
    base_sha = rev.stdout.strip() if rev.returncode == 0 else None

    active_raw = bstate.get("active_turn")
    active = sanitize_active_turn(active_raw)
    if active is not None:
        active["pin"] = _format_pin_summary(
            repo_root, common_dir, base, str(active.get("epic", ""))
        )
        active["remaining_ttl_seconds"] = _ttl_remaining_seconds(
            active_raw, now, lock_dir
        )
        since_dt = _parse_iso(active.get("since"))
        active["elapsed_minutes"] = (
            max(0, int((now - since_dt).total_seconds() // 60)) if since_dt else 0
        )

    ordered = _default_queue_order(bstate)
    queue_out: list[dict[str, Any]] = []
    for idx, item in enumerate(ordered, start=1):
        row = dict(item)
        row["position"] = idx
        row["pin"] = _format_pin_summary(
            repo_root, common_dir, base, str(item.get("epic", ""))
        )
        queue_out.append(row)

    parked_out = [
        dict(item) for item in bstate.get("parked") or () if isinstance(item, dict)
    ]

    overlap_count = 0
    for i in range(len(ordered)):
        for j in range(i + 1, len(ordered)):
            ov = _pair_overlaps(ordered[i], ordered[j])
            if ov["files"] or ov["domains"] or ov["migrations"]:
                overlap_count += 1
    warnings: list[str] = []
    if overlap_count > 0:
        warnings.append(
            f"{len(ordered)} queued epics overlap on contracts/hot files; "
            "run `d3nexus landing-queue advise` for suggested order."
        )

    return {
        "repo_name": _repo_name_from_common_dir(common_dir),
        "repo_common_dir": str(common_dir),
        "base": base,
        "base_sha": base_sha,
        "active_turn": active,
        "queue": queue_out,
        "parked": parked_out,
        "warnings": warnings,
    }


def _render_status_text(payload: Mapping[str, Any]) -> str:
    hg = payload["heavy_gate"]
    lines = [f"=== Heavy-Gate Slot (machine: {hg['lock_dir']}) ==="]
    free_str = (
        f"{hg['free_disk_gib']:.1f}" if hg["free_disk_gib"] is not None else "n/a"
    )
    floor_str = f"{hg['disk_floor_gib']:.1f}"
    if hg["held"] and isinstance(hg["holder"], Mapping):
        h = hg["holder"]
        elapsed = (
            f"{hg['elapsed_minutes']}m" if hg["elapsed_minutes"] is not None else "n/a"
        )
        lines.append(
            f"HOLDER: {h.get('repo_name', 'unknown')} | epic={h.get('epic_slug', 'unknown')} | "
            f"{h.get('phase', 'VERIFYING')} | pid={h.get('pid', '?')} | "
            f"since={h.get('started_at', '?')} ({elapsed}) | "
            f"disk={free_str}/{floor_str} GiB | mem={hg['memory_pressure']}"
        )
    else:
        lines.append(
            f"IDLE | disk={free_str}/{floor_str} GiB | mem={hg['memory_pressure']}"
        )

    raw_repos = payload.get("repos")
    repos_to_show = raw_repos if isinstance(raw_repos, list) else [payload]
    for repo_info in repos_to_show:
        lines.append("")
        sha = repo_info.get("base_sha") or "unknown"
        lines.append(
            f"=== Landing Queue (repo: {repo_info['repo_name']} | "
            f"base: {repo_info['base']} @ {sha}) ==="
        )
        act = repo_info.get("active_turn")
        if isinstance(act, Mapping):
            ttl = act.get("remaining_ttl_seconds")
            ttl_str = (
                "no-expiry (gate running)" if ttl is None else f"{ttl // 60}m remaining"
            )
            pin = act.get("pin")
            pin_str = "-"
            if isinstance(pin, Mapping) and pin.get("base_pin_sha"):
                short_pin = str(pin["base_pin_sha"])[:8]
                behind = pin.get("behind_commits")
                pin_str = (
                    f"{short_pin} (behind {behind} commits)"
                    if isinstance(behind, int) and behind > 0
                    else f"{short_pin} (current)"
                )
            lines.append(
                f"ACTIVE TURN: {act.get('epic')} | state={act.get('state')} | "
                f"since={act.get('since')} ({act.get('elapsed_minutes', 0)}m) | "
                f"ttl={ttl_str} | pin={pin_str}"
            )
        else:
            lines.append("ACTIVE TURN: NONE")

        lines.append("")
        lines.append(
            "POS  EPIC  STATE  PRIORITY  PASS_OVER  REVIEW_DONE  OVERLAP / DEPS  PIN"
        )
        for item in repo_info.get("queue") or ():
            deps = ",".join(item.get("depends_on") or ())
            domains = ",".join(
                f"contracts:{d}" for d in item.get("contract_domains") or ()
            )
            info_parts = [p for p in (domains, f"deps:{deps}" if deps else "") if p]
            pin = item.get("pin")
            pin_col = "-"
            if isinstance(pin, Mapping) and pin.get("base_pin_sha"):
                short_pin = str(pin["base_pin_sha"])[:8]
                behind = pin.get("behind_commits")
                pin_col = (
                    f"{short_pin} (behind {behind})"
                    if behind
                    else f"{short_pin} (current)"
                )
            lines.append(
                f"{item['position']}  {item['epic']}  {item.get('state', 'QUEUED')}  "
                f"{item.get('owner_priority', 0)}  {item.get('pass_over_count', 0)}  "
                f"{item.get('review_done_at', '-')}  {' '.join(info_parts) or '-'}  {pin_col}"
            )
        for item in repo_info.get("parked") or ():
            vsha = str(
                item.get("verified_head_sha") or item.get("verified_base_sha") or "-"
            )[:8]
            lines.append(
                f"-  {item['epic']}  PARKED_READY  -  {item.get('pass_over_count', 0)}  "
                f"{item.get('review_done_at', '-')}  verified@{vsha} (parked)  -"
            )
        warns = repo_info.get("warnings") or []
        if warns:
            lines.append("")
            lines.append("Warnings:")
            for w in warns:
                lines.append(f"- {w}")
    return "\n".join(lines) + "\n"


def _reason_for_swap(
    chosen: Mapping[str, Any],
    displaced: Mapping[str, Any],
    overlapped_peers: Mapping[str, int],
) -> str:
    chosen_deps = set(normalize_slug(d) for d in chosen.get("depends_on") or ())
    disp_deps = set(normalize_slug(d) for d in displaced.get("depends_on") or ())
    if normalize_slug(str(chosen["epic"])) in disp_deps:
        return f"dependency prerequisite for {displaced['epic']}"
    if normalize_slug(str(displaced["epic"])) in chosen_deps:
        return "dependency order"
    c_po = int(chosen.get("pass_over_count", 0))
    d_po = int(displaced.get("pass_over_count", 0))
    if c_po >= 2 and d_po < 2:
        return f"starvation guard (pass_over_count={c_po} >= 2)"
    if c_po >= 2 and d_po >= 2 and c_po > d_po:
        return f"starvation guard (pass_over_count={c_po} > {d_po})"
    c_pr = int(chosen.get("owner_priority", 0))
    d_pr = int(displaced.get("owner_priority", 0))
    if c_pr != d_pr:
        return f"owner_priority={c_pr} ahead of {d_pr}"
    c_u0 = bool(chosen.get("is_unit0_shared_only", False))
    d_u0 = bool(displaced.get("is_unit0_shared_only", False))
    if c_u0 and not d_u0:
        return "unit0 shared-only foundation"
    c_ov = overlapped_peers[str(chosen["epic"])]
    d_ov = overlapped_peers[str(displaced["epic"])]
    if c_ov != d_ov:
        return f"more overlapped peers ({c_ov} vs {d_ov})"
    c_files = len(chosen.get("changed_files") or ())
    d_files = len(displaced.get("changed_files") or ())
    if c_files != d_files:
        return f"fewer changed files ({c_files} vs {d_files})"
    c_imp = len(chosen.get("contract_domains") or ()) + len(
        chosen.get("migration_files") or ()
    )
    d_imp = len(displaced.get("contract_domains") or ()) + len(
        displaced.get("migration_files") or ()
    )
    if c_imp != d_imp:
        return f"broader contract/migration impact ({c_imp} vs {d_imp})"
    return "earlier review_done_at (FIFO)"


_DISPATCH_LOG_META_PREFIXES = (
    "dispatch-profile:",
    "agy-profile=",
    "agy-quota-exhausted=",
    "agy-idle-stall-timeout=",
    "agy-low-disk-abort=",
    "agy-exit=",
)


def _extract_llm_log_text(raw_text: str) -> str:
    lines = [
        line
        for line in raw_text.splitlines()
        if not line.lstrip().startswith(_DISPATCH_LOG_META_PREFIXES)
    ]
    text = "\n".join(lines).strip()
    if not text:
        return ""
    with contextlib.suppress(json.JSONDecodeError, ValueError):
        parsed = json.loads(text)
        if isinstance(parsed, Mapping) and "profile_used" in parsed:
            return ""
    return text


def _run_llm_explanation(
    repo_root: Path,
    payload: Mapping[str, Any],
    *,
    llm_runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> tuple[str | None, str]:
    runner = subprocess.run if llm_runner is None else llm_runner
    with tempfile.TemporaryDirectory(prefix="d3nexus-advise-") as tmpdir:
        tmp = Path(tmpdir)
        prompt_file = tmp / "prompt.txt"
        log_file = tmp / "dispatch.log"
        prompt_lines = [
            "Explain semantic merge conflict risks among these overlapping epics.",
            "Do not change the deterministic order, approve gates, or acknowledge contracts.",
            json.dumps(
                {
                    "order": [row["epic"] for row in payload["order"]],
                    "reasons": payload["reasons"],
                },
                indent=2,
            ),
        ]
        prompt_file.write_text("\n\n".join(prompt_lines), encoding="utf-8")
        cmd = [
            sys.executable,
            str(_KIT_ROOT / "scripts" / "dev_config.py"),
            "dispatch",
            "--persona",
            "ai_architect_reviewer",
            "--mode",
            "read-only",
            "--prompt-file",
            str(prompt_file),
            "--cwd",
            str(repo_root),
            "--log",
            str(log_file),
        ]
        try:
            proc = runner(
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
        except (OSError, subprocess.SubprocessError):
            return None, "skipped_unavailable"
        if proc.returncode != 0:
            return None, "skipped_unavailable"
        if not log_file.is_file():
            return None, "empty"
        try:
            raw_text = log_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None, "skipped_unavailable"
        text = _extract_llm_log_text(raw_text)
        if not text:
            return None, "empty"
        return text, "ok"


def build_advise_result(
    repo_root: Path,
    *,
    base: str | None = None,
    explain_llm: bool = False,
    llm_runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    """Compute read-only deterministic ordering advice for overlapping queued epics."""
    common_dir = get_git_common_dir(repo_root)
    eff_base = resolve_default_base(repo_root, base)
    state = load_state(common_dir)
    bstate = state.get("branches", {}).get(eff_base, default_branch_state())
    queued = [
        dict(item) for item in bstate.get("queue") or () if isinstance(item, dict)
    ]

    cycle = _find_dependency_cycle(queued)
    if cycle:
        return {
            "cycle": cycle,
            "overlap": True,
            "base": eff_base,
            "message": f"cyclic depends_on detected: {', '.join(cycle)}",
            "order": [],
            "reasons": [],
            "llm_explanation": None,
            "llm_status": "skipped_cycle",
        }

    queued_norms = {normalize_slug(str(e["epic"])) for e in queued}
    overlapped_peers: dict[str, int] = {str(e["epic"]): 0 for e in queued}
    has_dep_edge = False
    for e in queued:
        for dep in e.get("depends_on") or ():
            if normalize_slug(str(dep)) in queued_norms:
                has_dep_edge = True
    any_overlap = has_dep_edge
    for i in range(len(queued)):
        for j in range(i + 1, len(queued)):
            ov = _pair_overlaps(queued[i], queued[j])
            if ov["files"] or ov["domains"] or ov["migrations"]:
                any_overlap = True
                overlapped_peers[str(queued[i]["epic"])] += 1
                overlapped_peers[str(queued[j]["epic"])] += 1

    fifo = sorted(
        queued,
        key=lambda e: (
            _parse_timestamp_key(e.get("review_done_at")),
            str(e.get("epic", "")),
        ),
    )
    if len(queued) < 2 or not any_overlap:
        return {
            "cycle": [],
            "overlap": False,
            "base": eff_base,
            "message": "no overlap: FIFO order applies",
            "order": [
                {
                    "rank": idx,
                    "epic": str(e["epic"]),
                    "review_done_at": e.get("review_done_at"),
                    "owner_priority": int(e.get("owner_priority", 0)),
                    "pass_over_count": int(e.get("pass_over_count", 0)),
                    "is_unit0_shared_only": bool(e.get("is_unit0_shared_only", False)),
                    "overlapped_peers": overlapped_peers[str(e["epic"])],
                    "changed_files": len(e.get("changed_files") or ()),
                    "contract_domains": list(e.get("contract_domains") or ()),
                    "migration_files": list(e.get("migration_files") or ()),
                    "depends_on": list(e.get("depends_on") or ()),
                }
                for idx, e in enumerate(fifo, start=1)
            ],
            "reasons": [],
            "llm_explanation": None,
            "llm_status": "not_run_no_overlap",
        }

    remaining = {normalize_slug(str(e["epic"])): e for e in queued}
    ranked: list[dict[str, Any]] = []
    while remaining:
        eligible = [
            e
            for e in remaining.values()
            if all(
                normalize_slug(str(d)) not in remaining
                for d in e.get("depends_on") or ()
            )
        ]
        chosen = min(
            eligible,
            key=lambda e: (
                0 if int(e.get("pass_over_count", 0)) >= 2 else 1,
                -int(e.get("pass_over_count", 0))
                if int(e.get("pass_over_count", 0)) >= 2
                else 0,
                -int(e.get("owner_priority", 0)),
                (
                    0 if bool(e.get("is_unit0_shared_only", False)) else 1,
                    -overlapped_peers[str(e["epic"])],
                    len(e.get("changed_files") or ()),
                    -(
                        len(e.get("contract_domains") or ())
                        + len(e.get("migration_files") or ())
                    ),
                ),
                _parse_timestamp_key(e.get("review_done_at")),
                str(e["epic"]),
            ),
        )
        ranked.append(chosen)
        del remaining[normalize_slug(str(chosen["epic"]))]

    fifo_index = {str(e["epic"]): idx for idx, e in enumerate(fifo)}
    reasons: list[dict[str, str]] = []
    for new_idx, chosen in enumerate(ranked):
        c_epic = str(chosen["epic"])
        old_idx = fifo_index[c_epic]
        if new_idx < old_idx:
            displaced = next(
                (other for other in fifo if fifo_index[str(other["epic"])] < old_idx),
                fifo[0],
            )
            for other in ranked[new_idx + 1 :]:
                if fifo_index[str(other["epic"])] < old_idx:
                    displaced = other
                    break
            reasons.append(
                {
                    "epic": c_epic,
                    "ahead_of": str(displaced["epic"]),
                    "reason": _reason_for_swap(chosen, displaced, overlapped_peers),
                }
            )

    order_rows = [
        {
            "rank": idx,
            "epic": str(e["epic"]),
            "review_done_at": e.get("review_done_at"),
            "owner_priority": int(e.get("owner_priority", 0)),
            "pass_over_count": int(e.get("pass_over_count", 0)),
            "is_unit0_shared_only": bool(e.get("is_unit0_shared_only", False)),
            "overlapped_peers": overlapped_peers[str(e["epic"])],
            "changed_files": len(e.get("changed_files") or ()),
            "contract_domains": list(e.get("contract_domains") or ()),
            "migration_files": list(e.get("migration_files") or ()),
            "depends_on": list(e.get("depends_on") or ()),
        }
        for idx, e in enumerate(ranked, start=1)
    ]
    result: dict[str, Any] = {
        "cycle": [],
        "overlap": True,
        "base": eff_base,
        "message": "deterministic overlap ranking (read-only)",
        "order": order_rows,
        "reasons": reasons,
        "llm_explanation": None,
        "llm_status": "not_requested",
    }
    if explain_llm:
        explanation, status = _run_llm_explanation(
            repo_root, result, llm_runner=llm_runner
        )
        result["llm_explanation"] = explanation
        result["llm_status"] = status
    return result


def run_advise(
    repo_root: Path,
    *,
    base: str | None = None,
    explain_llm: bool = False,
    as_json: bool = False,
    llm_runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> int:
    """CLI handler for read-only `advise` subcommand."""
    result = build_advise_result(
        repo_root, base=base, explain_llm=explain_llm, llm_runner=llm_runner
    )
    if result["cycle"]:
        if as_json:
            print(json.dumps(result, indent=2))
        else:
            print(result["message"], file=sys.stderr)
        return 2
    if as_json:
        print(json.dumps(result, indent=2))
    elif not result["overlap"]:
        print(result["message"])
    else:
        print(f"=== Ordering Advisor (base: {result['base']}, read-only) ===")
        for row in result["order"]:
            print(
                f"{row['rank']}. {row['epic']} | prio={row['owner_priority']} | "
                f"pass_over={row['pass_over_count']} | unit0={row['is_unit0_shared_only']} | "
                f"peers={row['overlapped_peers']} | files={row['changed_files']} | "
                f"domains={len(row['contract_domains'])} | migrations={len(row['migration_files'])}"
            )
        if result["reasons"]:
            print("\nReasons:")
            for item in result["reasons"]:
                print(f"- {item['epic']} ahead of {item['ahead_of']}: {item['reason']}")
        if result["llm_explanation"]:
            print("\nLLM Context:\n" + result["llm_explanation"])
    return 0


def _build_hook_wrapper(
    script_path: Path, python_exe: str, hook_name: str, bases: Sequence[str]
) -> str:
    quoted_py = shlex.quote(python_exe)
    quoted_script = shlex.quote(str(script_path.resolve()))
    base_args = " ".join(f"--base {shlex.quote(b)}" for b in bases)
    orig_ref = f"${{0}}{HOOK_ORIG_SUFFIX}"
    return (
        "#!/bin/sh\n"
        f"{HOOK_MARKER}\n"
        'branch=$(git symbolic-ref --quiet --short HEAD 2>/dev/null) || branch=""\n'
        'if [ -n "$branch" ]; then\n'
        f'    {quoted_py} {quoted_script} check-hook --branch "$branch" {base_args}\n'
        "    rc=$?\n"
        "    if [ $rc -ne 0 ]; then\n"
        "        exit $rc\n"
        "    fi\n"
        "fi\n"
        f'if [ -x "{orig_ref}" ]; then\n'
        f'    exec "{orig_ref}" "$@"\n'
        "fi\n"
        f"# end {hook_name}\n"
        "exit 0\n"
    )


def _cmd_status(args: argparse.Namespace, repo_root: Path) -> int:
    common_dir = get_git_common_dir(repo_root)
    base = resolve_default_base(repo_root, args.base)
    now = _effective_now(args.now)
    lock_dir = resolve_lock_dir()

    with queue_lock(common_dir):
        state = load_state(common_dir)
        changed = evaluate_lazy_ttls(
            state, repo_root, base, now=now, lock_dir=lock_dir, common_dir=common_dir
        )
        if changed:
            save_state(common_dir, state)

    hg = read_heavy_gate_status(lock_dir, repo_root, now=now)
    repo_status = _build_repo_status(repo_root, common_dir, state, base, now, lock_dir)
    payload: dict[str, Any] = {"heavy_gate": hg, **repo_status}

    if args.all_repos:
        seen_paths = _read_repos_seen(lock_dir)
        if common_dir not in seen_paths:
            seen_paths.append(common_dir)
        repos_list: list[dict[str, Any]] = []
        for other_common in sorted(set(seen_paths)):
            if other_common == common_dir:
                repos_list.append(repo_status)
                continue
            other_root = (
                other_common.parent if other_common.name == ".git" else other_common
            )
            other_state = load_state(other_common)
            other_base = resolve_default_base(other_root, args.base)
            evaluate_lazy_ttls(
                other_state,
                other_root,
                other_base,
                now=now,
                lock_dir=lock_dir,
                common_dir=None,
            )
            repos_list.append(
                _build_repo_status(
                    other_root, other_common, other_state, other_base, now, lock_dir
                )
            )
        payload["repos"] = repos_list

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        sys.stdout.write(_render_status_text(payload))
    return 0


def _cmd_enqueue(args: argparse.Namespace, repo_root: Path) -> int:
    epic = validate_slug(args.epic)
    common_dir = get_git_common_dir(repo_root)
    base = resolve_default_base(repo_root, args.base)
    now = _effective_now(args.now)
    now_iso = _format_iso(now)
    review_done = (
        _format_iso(_effective_now(args.review_done_at))
        if args.review_done_at
        else now_iso
    )

    deps = _parse_depends_args(args.depends_on)
    for hld_dep in _read_hld_depends(repo_root, epic):
        if normalize_slug(hld_dep) not in {normalize_slug(d) for d in deps}:
            deps.append(hld_dep)
    meta = _compute_branch_metadata(repo_root, base, args.branch)

    with queue_lock(common_dir):
        state = load_state(common_dir)
        evaluate_lazy_ttls(
            state,
            repo_root,
            base,
            now=now,
            lock_dir=resolve_lock_dir(),
            common_dir=common_dir,
        )
        bstate = _branch_state(state, base)
        epic_norm = normalize_slug(epic)
        if epic_norm in _pending_slug_norms(bstate):
            print(
                f"epic '{epic}' is already active, queued, or parked for {base}",
                file=sys.stderr,
            )
            return 2
        entry = {
            "epic": epic,
            "branch": args.branch,
            "state": "QUEUED",
            "enqueued_at": now_iso,
            "review_done_at": review_done,
            "owner_priority": int(args.priority),
            "pass_over_count": 0,
            "depends_on": deps,
            "changed_files": meta["changed_files"],
            "contract_domains": meta["contract_domains"],
            "migration_files": meta["migration_files"],
            "is_unit0_shared_only": meta["is_unit0_shared_only"],
            "resume_priority": False,
            "parked_reason": None,
            "verified_base_sha": None,
            "verified_head_sha": None,
            "receipt_path": None,
            "stale_released_at": None,
        }
        bstate["queue"].append(entry)
        append_history(state, base, "ENQUEUE", epic, f"branch={args.branch}", now=now)
        save_state(common_dir, state)
    _record_repo_seen(common_dir)
    if args.json:
        print(json.dumps(entry, indent=2))
    else:
        print(f"enqueued {epic} for {base}")
    return 0


def _cmd_claim(args: argparse.Namespace, repo_root: Path) -> int:
    common_dir = get_git_common_dir(repo_root)
    base = resolve_default_base(repo_root, args.base)
    now = _effective_now(args.now)
    now_iso = _format_iso(now)
    lock_dir = resolve_lock_dir()
    requested = validate_slug(args.epic) if args.epic else None
    req_norm = normalize_slug(requested) if requested else None

    with queue_lock(common_dir):
        state = load_state(common_dir)
        evaluate_lazy_ttls(
            state, repo_root, base, now=now, lock_dir=lock_dir, common_dir=common_dir
        )
        bstate = _branch_state(state, base)
        active = bstate.get("active_turn")
        if isinstance(active, dict):
            if req_norm and normalize_slug(str(active.get("epic", ""))) == req_norm:
                active["heartbeat_at"] = now_iso
                save_state(common_dir, state)
                out = sanitize_active_turn(active)
                print(
                    json.dumps(out, indent=2)
                    if args.json
                    else f"claimed {active['epic']} (already active)"
                )
                return 0
            rem = _ttl_remaining_seconds(active, now, lock_dir)
            rem_str = "no-expiry" if rem is None else f"{rem // 60}m"
            print(
                f"blocked: active_turn held by {active.get('epic')} "
                f"state={active.get('state')} since={active.get('since')} ttl={rem_str}",
                file=sys.stderr,
            )
            save_state(common_dir, state)
            return 2

        pending_norms = _pending_slug_norms(bstate)
        ordered = _default_queue_order(bstate)
        starving = [
            item
            for item in ordered
            if _is_dep_eligible(item, pending_norms)
            and int(item.get("pass_over_count", 0)) >= 2
        ]
        priority_parked = _priority_parked_entries(bstate, pending_norms)
        chosen: dict[str, Any] | None = None
        from_parked = False

        if req_norm is not None:
            parked_match = next(
                (
                    p
                    for p in bstate["parked"]
                    if normalize_slug(str(p["epic"])) == req_norm
                ),
                None,
            )
            if parked_match is not None:
                if not _is_dep_eligible(parked_match, pending_norms):
                    save_state(common_dir, state)
                    print(
                        f"blocked: {parked_match['epic']} has unmet depends_on",
                        file=sys.stderr,
                    )
                    return 2
                if starving:
                    save_state(common_dir, state)
                    print(
                        f"blocked: starving epic {starving[0]['epic']} has priority",
                        file=sys.stderr,
                    )
                    return 2
                chosen = parked_match
                from_parked = True
            else:
                if not ordered or normalize_slug(str(ordered[0]["epic"])) != req_norm:
                    if not any(
                        normalize_slug(str(i["epic"])) == req_norm for i in ordered
                    ):
                        save_state(common_dir, state)
                        print(
                            f"blocked: epic '{requested}' is not queued for {base}",
                            file=sys.stderr,
                        )
                        return 2
                    blocker = ordered[0]["epic"]
                    save_state(common_dir, state)
                    print(
                        f"blocked: epic '{requested}' is behind '{blocker}' in queue for {base}",
                        file=sys.stderr,
                    )
                    return 2
                if not _is_dep_eligible(ordered[0], pending_norms):
                    save_state(common_dir, state)
                    print(
                        f"blocked: epic '{requested}' has unmet depends_on",
                        file=sys.stderr,
                    )
                    return 2
                blocker_parked = next(
                    (p for p in priority_parked if _blocks_queued_entry(p, ordered[0])),
                    None,
                )
                if not starving and blocker_parked is not None:
                    save_state(common_dir, state)
                    print(
                        f"blocked: parked epic '{blocker_parked['epic']}' holds resume_priority; "
                        "wait for its owner to resume or ask the owner to remove/reorder it",
                        file=sys.stderr,
                    )
                    return 2
                chosen = ordered[0]
        else:
            if not ordered:
                save_state(common_dir, state)
                if priority_parked:
                    print(
                        f"blocked: parked epic '{priority_parked[0]['epic']}' holds resume_priority; "
                        "wait for its owner to resume or ask the owner to remove/reorder it",
                        file=sys.stderr,
                    )
                else:
                    print(f"blocked: queue for {base} is empty", file=sys.stderr)
                return 2
            if not _is_dep_eligible(ordered[0], pending_norms):
                save_state(common_dir, state)
                print(
                    f"blocked: head epic '{ordered[0]['epic']}' has unmet depends_on",
                    file=sys.stderr,
                )
                return 2
            blocker_parked = next(
                (p for p in priority_parked if _blocks_queued_entry(p, ordered[0])),
                None,
            )
            if not starving and blocker_parked is not None:
                save_state(common_dir, state)
                print(
                    f"blocked: parked epic '{blocker_parked['epic']}' holds resume_priority; "
                    "wait for its owner to resume or ask the owner to remove/reorder it",
                    file=sys.stderr,
                )
                return 2
            chosen = ordered[0]

        owner_pid = int(args.owner_pid) if args.owner_pid is not None else None
        owner_started = (
            _worker_records.process_start_time(owner_pid)
            if owner_pid is not None and owner_pid > 0
            else None
        )
        if owner_pid is not None and owner_pid > 0 and owner_started == "":
            print(
                f"warning: could not read start time for owner pid {owner_pid}; "
                "keeping lease while process exists",
                file=sys.stderr,
            )
        if from_parked:
            bstate["parked"] = [
                p
                for p in bstate["parked"]
                if normalize_slug(str(p["epic"])) != normalize_slug(str(chosen["epic"]))
            ]
        else:
            bstate["queue"] = [
                q
                for q in bstate["queue"]
                if normalize_slug(str(q["epic"])) != normalize_slug(str(chosen["epic"]))
            ]

        turn: dict[str, Any] = {
            **chosen,
            "state": "SYNCING",
            "token": secrets.token_hex(16),
            "since": now_iso,
            "state_since": now_iso,
            "heartbeat_at": now_iso,
            "owner_pid": owner_pid,
            "owner_started": owner_started,
            "runner_pid": None,
            "runner_started": None,
            "last_lock_held_at": None,
            "runner_lock_exited_at": None,
            "ephemeral": False,
        }
        bstate["active_turn"] = turn
        append_history(
            state,
            base,
            "CLAIM",
            str(chosen["epic"]),
            "resumed from PARKED_READY" if from_parked else "claimed from QUEUED",
            now=now,
        )
        save_state(common_dir, state)

    _record_repo_seen(common_dir)
    sanitized = sanitize_active_turn(turn)
    if args.json:
        print(json.dumps(sanitized, indent=2))
    else:
        print(f"claimed {chosen['epic']} -> SYNCING on {base}")
    return 0


def _cmd_set_state(args: argparse.Namespace, repo_root: Path) -> int:
    epic = validate_slug(args.epic)
    target_state = args.state
    common_dir = get_git_common_dir(repo_root)
    base = resolve_default_base(repo_root, args.base)
    now = _effective_now(args.now)
    now_iso = _format_iso(now)

    with queue_lock(common_dir):
        state = load_state(common_dir)
        evaluate_lazy_ttls(
            state,
            repo_root,
            base,
            now=now,
            lock_dir=resolve_lock_dir(),
            common_dir=common_dir,
        )
        bstate = _branch_state(state, base)
        active = bstate.get("active_turn")
        if not isinstance(active, dict) or normalize_slug(
            str(active.get("epic", ""))
        ) != normalize_slug(epic):
            save_state(common_dir, state)
            print(
                f"error: '{epic}' does not hold active_turn for {base}", file=sys.stderr
            )
            return 2

        if args.verified_base_sha is not None:
            active["verified_base_sha"] = args.verified_base_sha
        if args.verified_head_sha is not None:
            active["verified_head_sha"] = args.verified_head_sha
        if args.receipt_path is not None:
            active["receipt_path"] = args.receipt_path

        if target_state == "PARKED_READY":
            reason = args.reason or "manual_park"
            _release_turn_to_queue_or_park(
                bstate, active, now_iso=now_iso, park=True, reason=reason
            )
            append_history(state, base, "PARK", str(active["epic"]), reason, now=now)
            save_state(common_dir, state)
            _record_repo_seen(common_dir)
            print(f"parked {active['epic']} -> PARKED_READY")
            return 0

        active["state"] = target_state
        active["state_since"] = now_iso
        active["heartbeat_at"] = now_iso
        if target_state == "VERIFYING":
            if args.runner_pid is not None:
                active["runner_pid"] = int(args.runner_pid)
                active["runner_started"] = (
                    args.runner_started
                    if args.runner_started
                    else _worker_records.process_start_time(int(args.runner_pid))
                )
        else:
            active["runner_pid"] = None
            active["runner_started"] = None
            active["last_lock_held_at"] = None
            active["runner_lock_exited_at"] = None
        append_history(
            state,
            base,
            "SET_STATE",
            str(active["epic"]),
            f"state={target_state}",
            now=now,
        )
        save_state(common_dir, state)
        sanitized = sanitize_active_turn(active)

    _record_repo_seen(common_dir)
    if args.json:
        print(json.dumps(sanitized, indent=2))
    else:
        print(f"set-state {epic} -> {target_state}")
    return 0


def _cmd_park(args: argparse.Namespace, repo_root: Path) -> int:
    epic = validate_slug(args.epic)
    common_dir = get_git_common_dir(repo_root)
    base = resolve_default_base(repo_root, args.base)
    now = _effective_now(args.now)
    now_iso = _format_iso(now)
    reason = (args.reason or "manual_park").strip()

    with queue_lock(common_dir):
        state = load_state(common_dir)
        evaluate_lazy_ttls(
            state,
            repo_root,
            base,
            now=now,
            lock_dir=resolve_lock_dir(),
            common_dir=common_dir,
        )
        bstate = _branch_state(state, base)
        active = bstate.get("active_turn")
        if not isinstance(active, dict) or normalize_slug(
            str(active.get("epic", ""))
        ) != normalize_slug(epic):
            save_state(common_dir, state)
            print(
                f"error: '{epic}' does not hold active_turn for {base}", file=sys.stderr
            )
            return 2
        _release_turn_to_queue_or_park(
            bstate, active, now_iso=now_iso, park=True, reason=reason
        )
        append_history(state, base, "PARK", str(active["epic"]), reason, now=now)
        save_state(common_dir, state)
    _record_repo_seen(common_dir)
    if args.json:
        print(
            json.dumps(
                {"epic": epic, "state": "PARKED_READY", "reason": reason}, indent=2
            )
        )
    else:
        print(f"parked {epic} -> PARKED_READY")
    return 0


def _cmd_release(args: argparse.Namespace, repo_root: Path) -> int:
    epic = validate_slug(args.epic)
    common_dir = get_git_common_dir(repo_root)
    base = resolve_default_base(repo_root, args.base)
    now = _effective_now(args.now)
    now_iso = _format_iso(now)
    reason = (args.reason or "manual_release").strip()

    with queue_lock(common_dir):
        state = load_state(common_dir)
        evaluate_lazy_ttls(
            state,
            repo_root,
            base,
            now=now,
            lock_dir=resolve_lock_dir(),
            common_dir=common_dir,
        )
        bstate = _branch_state(state, base)
        active = bstate.get("active_turn")
        if not isinstance(active, dict) or normalize_slug(
            str(active.get("epic", ""))
        ) != normalize_slug(epic):
            save_state(common_dir, state)
            print(
                f"error: '{epic}' does not hold active_turn for {base}", file=sys.stderr
            )
            return 2
        if args.landed:
            inc = apply_landed_side_effects(
                common_dir, state, base, active, now=now, detail=reason
            )
            save_state(common_dir, state)
            _record_repo_seen(common_dir)
            if args.json:
                print(
                    json.dumps(
                        {"epic": epic, "state": "LANDED", "pass_over_incremented": inc},
                        indent=2,
                    )
                )
            else:
                print(f"released {epic} -> LANDED")
            return 0
        bstate["active_turn"] = None
        bstate["queue"].append(
            _entry_from_turn(active, state_label="QUEUED", now_iso=now_iso)
        )
        append_history(state, base, "RELEASE", str(active["epic"]), reason, now=now)
        save_state(common_dir, state)
    _record_repo_seen(common_dir)
    if args.json:
        print(json.dumps({"epic": epic, "state": "QUEUED", "reason": reason}, indent=2))
    else:
        print(f"released {epic} -> QUEUED")
    return 0


def _cmd_remove(args: argparse.Namespace, repo_root: Path) -> int:
    epic = validate_slug(args.epic)
    target_norm = normalize_slug(epic)
    common_dir = get_git_common_dir(repo_root)
    base = resolve_default_base(repo_root, args.base)
    now = _effective_now(args.now)

    with queue_lock(common_dir):
        state = load_state(common_dir)
        evaluate_lazy_ttls(
            state,
            repo_root,
            base,
            now=now,
            lock_dir=resolve_lock_dir(),
            common_dir=common_dir,
        )
        bstate = _branch_state(state, base)
        removed = False
        active = bstate.get("active_turn")
        if (
            isinstance(active, dict)
            and normalize_slug(str(active.get("epic", ""))) == target_norm
        ):
            bstate["active_turn"] = None
            removed = True
        new_q = [
            i
            for i in bstate["queue"]
            if normalize_slug(str(i.get("epic", ""))) != target_norm
        ]
        if len(new_q) != len(bstate["queue"]):
            bstate["queue"] = new_q
            removed = True
        new_p = [
            i
            for i in bstate["parked"]
            if normalize_slug(str(i.get("epic", ""))) != target_norm
        ]
        if len(new_p) != len(bstate["parked"]):
            bstate["parked"] = new_p
            removed = True
        if not removed:
            save_state(common_dir, state)
            print(f"error: epic '{epic}' not found for {base}", file=sys.stderr)
            return 2
        _remove_pin(common_dir, epic)
        append_history(state, base, "REMOVE", epic, "removed from queue", now=now)
        save_state(common_dir, state)
    _record_repo_seen(common_dir)
    if args.json:
        print(json.dumps({"epic": epic, "removed": True}, indent=2))
    else:
        print(f"removed {epic}")
    return 0


def _cmd_reorder(args: argparse.Namespace, repo_root: Path) -> int:
    confirm_text = (args.confirm_text or "").strip()
    if not confirm_text:
        print("error: reorder requires non-empty --confirm-text", file=sys.stderr)
        return 2
    raw_items = [part.strip() for part in args.order.split(",")]
    if not raw_items or any(not item for item in raw_items):
        print(
            "error: --order must be a non-empty comma-separated list of epic slugs",
            file=sys.stderr,
        )
        return 2
    order_slugs = [validate_slug(item) for item in raw_items]
    order_norms = [normalize_slug(s) for s in order_slugs]
    if len(set(order_norms)) != len(order_norms):
        print("error: --order contains duplicate epic slugs", file=sys.stderr)
        return 2

    common_dir = get_git_common_dir(repo_root)
    base = resolve_default_base(repo_root, args.base)
    now = _effective_now(args.now)

    with queue_lock(common_dir):
        state = load_state(common_dir)
        bstate = _branch_state(state, base)
        by_norm = {
            normalize_slug(str(item["epic"])): item
            for item in bstate["queue"]
            if isinstance(item, dict)
        }
        unknown = [
            slug for slug, norm in zip(order_slugs, order_norms) if norm not in by_norm
        ]
        if unknown:
            print(
                f"error: unknown queued epic(s): {', '.join(unknown)}", file=sys.stderr
            )
            return 2

        remaining_prios = [
            int(item.get("owner_priority", 0))
            for norm, item in by_norm.items()
            if norm not in order_norms
        ]
        top_base = max(remaining_prios, default=0)
        for idx, norm in enumerate(order_norms):
            by_norm[norm]["owner_priority"] = top_base + (len(order_norms) - idx)

        append_history(
            state,
            base,
            "REORDER",
            ",".join(order_slugs),
            f"confirm={confirm_text}",
            now=now,
        )
        save_state(common_dir, state)
    _record_repo_seen(common_dir)
    if args.json:
        print(
            json.dumps(
                {
                    "order": order_slugs,
                    "priorities": {
                        slug: by_norm[norm]["owner_priority"]
                        for slug, norm in zip(order_slugs, order_norms)
                    },
                },
                indent=2,
            )
        )
    else:
        print(f"reordered queue for {base}: {', '.join(order_slugs)}")
    return 0


def _cmd_pin_base(args: argparse.Namespace, repo_root: Path) -> int:
    epic = validate_slug(args.epic)
    common_dir = get_git_common_dir(repo_root)
    base = resolve_default_base(repo_root, args.base)
    if args.show:
        pin = _find_pin(common_dir, epic)
        if pin is None:
            print(f"error: no pin recorded for '{epic}'", file=sys.stderr)
            return 2
        print(json.dumps(pin, indent=2) if args.json else str(pin["base_pin_sha"]))
        return 0

    ref = (args.ref or base).strip()
    rev = _run_git(repo_root, "rev-parse", "--verify", f"{ref}^{{commit}}")
    if rev.returncode != 0:
        print(f"error: cannot resolve ref '{ref}'", file=sys.stderr)
        return 2
    sha = rev.stdout.strip()
    now_iso = _format_iso(_effective_now(args.now))
    record: dict[str, Any] = {
        "epic": epic,
        "base_branch": base,
        "base_pin_sha": sha,
        "pinned_at": now_iso,
    }
    _atomic_write_json(pin_path(common_dir, epic), record, mode=0o600)
    _record_repo_seen(common_dir)
    print(json.dumps(record, indent=2) if args.json else sha)
    return 0


def _resolve_hooks_dir(repo_root: Path, common_dir: Path) -> Path | None:
    """Resolve the active git hooks directory, honoring core.hooksPath when configured."""
    proc = _run_git(repo_root, "config", "--get", "core.hooksPath")
    if proc.returncode == 0:
        raw = proc.stdout.strip()
        if not raw or raw == os.devnull:
            return None
        expanded = Path(raw).expanduser()
        if expanded.is_absolute():
            return expanded
        wt_top = _run_git(repo_root, "rev-parse", "--show-toplevel")
        if wt_top.returncode != 0 or not wt_top.stdout.strip():
            return None
        return (Path(wt_top.stdout.strip()) / expanded).resolve()
    return common_dir / "hooks"


def _cmd_install_hook(args: argparse.Namespace, repo_root: Path) -> int:
    common_dir = get_git_common_dir(repo_root)
    hooks_dir = _resolve_hooks_dir(repo_root, common_dir)
    if hooks_dir is None:
        print(
            "error: core.hooksPath is empty or unresolvable (e.g. /dev/null); "
            "cannot manage landing-queue hooks",
            file=sys.stderr,
        )
        return 1
    if hooks_dir.exists() and not hooks_dir.is_dir():
        print(
            f"error: resolved hooks directory '{hooks_dir}' is not a directory",
            file=sys.stderr,
        )
        return 1
    if args.uninstall:
        removed: list[str] = []
        restored: list[str] = []
        for hook_name in HOOK_NAMES:
            hpath = hooks_dir / hook_name
            orig = hooks_dir / f"{hook_name}{HOOK_ORIG_SUFFIX}"
            if hpath.is_file():
                try:
                    content = hpath.read_text(encoding="utf-8")
                except OSError:
                    continue
                if HOOK_MARKER in content:
                    hpath.unlink()
                    removed.append(hook_name)
                    if orig.is_file():
                        os.replace(orig, hpath)
                        restored.append(hook_name)
        if args.json:
            print(json.dumps({"removed": removed, "restored": restored}, indent=2))
        else:
            print(f"uninstalled hooks: {', '.join(removed) or 'none'}")
        return 0

    hooks_dir.mkdir(parents=True, exist_ok=True)
    bases = list(args.base or [])
    if not bases:
        bases = [resolve_default_base(repo_root, None)]
    installed: list[str] = []
    script_self = Path(__file__).resolve()
    for hook_name in HOOK_NAMES:
        hpath = hooks_dir / hook_name
        orig = hooks_dir / f"{hook_name}{HOOK_ORIG_SUFFIX}"
        if hpath.is_file():
            existing = hpath.read_text(encoding="utf-8")
            if HOOK_MARKER not in existing and not orig.exists():
                os.replace(hpath, orig)
        wrapper = _build_hook_wrapper(script_self, sys.executable, hook_name, bases)
        hpath.write_text(wrapper, encoding="utf-8")
        os.chmod(
            hpath,
            stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH,
        )
        installed.append(hook_name)
    if args.json:
        print(json.dumps({"installed": installed, "bases": bases}, indent=2))
    else:
        print(f"installed hooks: {', '.join(installed)} (bases: {', '.join(bases)})")
    return 0


def _cmd_check_hook(args: argparse.Namespace, repo_root: Path) -> int:
    branch = (args.branch or "").strip()
    if not branch:
        return 0
    common_dir = get_git_common_dir(repo_root)
    if not state_path(common_dir).is_file():
        return 0
    tracked = set(args.base or ())
    tracked.add(resolve_default_base(repo_root, None))
    now = _utc_now()
    lock_dir = resolve_lock_dir()
    with queue_lock(common_dir):
        state = load_state(common_dir)
        if branch not in tracked and branch not in state.get("branches", {}):
            return 0
        changed = evaluate_lazy_ttls(
            state, repo_root, branch, now=now, lock_dir=lock_dir, common_dir=common_dir
        )
        if changed:
            save_state(common_dir, state)
        active = state.get("branches", {}).get(branch, {}).get("active_turn")
        if not isinstance(active, Mapping):
            return 0
        expected_tok = str(active.get("token") or "")
        supplied_tok = os.environ.get("D3NEXUS_LANDING_TOKEN", "")
        if (
            expected_tok
            and supplied_tok
            and hmac.compare_digest(expected_tok, supplied_tok)
        ):
            return 0
        print(
            f"blocked by landing-queue hook: active_turn on '{branch}' held by "
            f"{active.get('epic')} state={active.get('state')} since={active.get('since')}; "
            "run `d3nexus landing-queue status`",
            file=sys.stderr,
        )
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d3nexus landing-queue",
        description="Per-repository landing queue, base pins, ordering advisor, and opt-in hooks.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser(
        "status", help="Show machine gate holder and repo landing queue."
    )
    p_status.add_argument("--base", default=None)
    p_status.add_argument("--all-repos", action="store_true")
    p_status.add_argument("--json", action="store_true")
    p_status.add_argument("--now", default=None)

    p_enq = sub.add_parser("enqueue", help="Add an epic to the repo landing queue.")
    p_enq.add_argument("--epic", required=True)
    p_enq.add_argument("--branch", required=True)
    p_enq.add_argument("--base", default=None)
    p_enq.add_argument("--depends-on", action="append", default=[])
    p_enq.add_argument("--priority", type=int, default=0)
    p_enq.add_argument("--review-done-at", default=None)
    p_enq.add_argument("--now", default=None)
    p_enq.add_argument("--json", action="store_true")

    p_claim = sub.add_parser("claim", help="Claim active_turn in SYNCING state.")
    p_claim.add_argument("--epic", default=None)
    p_claim.add_argument("--base", default=None)
    p_claim.add_argument("--owner-pid", type=int, default=None)
    p_claim.add_argument("--now", default=None)
    p_claim.add_argument("--json", action="store_true")

    p_set = sub.add_parser(
        "set-state", help="Transition active_turn state and refresh heartbeat."
    )
    p_set.add_argument("--epic", required=True)
    p_set.add_argument("--state", required=True, choices=VALID_SET_STATES)
    p_set.add_argument("--base", default=None)
    p_set.add_argument("--verified-base-sha", default=None)
    p_set.add_argument("--verified-head-sha", default=None)
    p_set.add_argument("--receipt-path", default=None)
    p_set.add_argument("--runner-pid", type=int, default=None)
    p_set.add_argument("--runner-started", default=None)
    p_set.add_argument("--reason", default=None)
    p_set.add_argument("--now", default=None)
    p_set.add_argument("--json", action="store_true")

    p_park = sub.add_parser(
        "park", help="Voluntarily park active_turn to PARKED_READY."
    )
    p_park.add_argument("--epic", required=True)
    p_park.add_argument("--base", default=None)
    p_park.add_argument("--reason", default=None)
    p_park.add_argument("--now", default=None)
    p_park.add_argument("--json", action="store_true")

    p_rel = sub.add_parser(
        "release", help="Release active_turn back to QUEUED or mark LANDED."
    )
    p_rel.add_argument("--epic", required=True)
    p_rel.add_argument("--base", default=None)
    p_rel.add_argument("--reason", default=None)
    p_rel.add_argument("--landed", action="store_true")
    p_rel.add_argument("--now", default=None)
    p_rel.add_argument("--json", action="store_true")

    p_rm = sub.add_parser(
        "remove", help="Remove an epic from queue, parked, or active_turn."
    )
    p_rm.add_argument("--epic", required=True)
    p_rm.add_argument("--base", default=None)
    p_rm.add_argument("--now", default=None)
    p_rm.add_argument("--json", action="store_true")

    p_re = sub.add_parser(
        "reorder", help="Owner-only queue reorder with confirmation text."
    )
    p_re.add_argument("--order", required=True)
    p_re.add_argument("--confirm-text", default="")
    p_re.add_argument("--base", default=None)
    p_re.add_argument("--now", default=None)
    p_re.add_argument("--json", action="store_true")

    p_pin = sub.add_parser(
        "pin-base", help="Store or inspect base_pin_sha for Pre-Review Gate."
    )
    p_pin.add_argument("--epic", required=True)
    p_pin.add_argument("--ref", default=None)
    p_pin.add_argument("--show", action="store_true")
    p_pin.add_argument("--base", default=None)
    p_pin.add_argument("--now", default=None)
    p_pin.add_argument("--json", action="store_true")

    p_adv = sub.add_parser(
        "advise", help="Read-only deterministic overlap ordering advisor."
    )
    p_adv.add_argument("--base", default=None)
    p_adv.add_argument("--explain-llm", action="store_true")
    p_adv.add_argument("--json", action="store_true")

    p_hook = sub.add_parser(
        "install-hook", help="Install or uninstall opt-in chained git hooks."
    )
    p_hook.add_argument("--uninstall", action="store_true")
    p_hook.add_argument("--base", action="append", default=[])
    p_hook.add_argument("--json", action="store_true")

    p_chk = sub.add_parser("check-hook", help=argparse.SUPPRESS)
    p_chk.add_argument("--branch", default="")
    p_chk.add_argument("--base", action="append", default=[])

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    repo_root = Path.cwd()
    try:
        if args.command == "status":
            return _cmd_status(args, repo_root)
        if args.command == "enqueue":
            return _cmd_enqueue(args, repo_root)
        if args.command == "claim":
            return _cmd_claim(args, repo_root)
        if args.command == "set-state":
            return _cmd_set_state(args, repo_root)
        if args.command == "park":
            return _cmd_park(args, repo_root)
        if args.command == "release":
            return _cmd_release(args, repo_root)
        if args.command == "remove":
            return _cmd_remove(args, repo_root)
        if args.command == "reorder":
            return _cmd_reorder(args, repo_root)
        if args.command == "pin-base":
            return _cmd_pin_base(args, repo_root)
        if args.command == "advise":
            return run_advise(
                repo_root,
                base=args.base,
                explain_llm=args.explain_llm,
                as_json=args.json,
            )
        if args.command == "install-hook":
            return _cmd_install_hook(args, repo_root)
        if args.command == "check-hook":
            return _cmd_check_hook(args, repo_root)
    except (ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
