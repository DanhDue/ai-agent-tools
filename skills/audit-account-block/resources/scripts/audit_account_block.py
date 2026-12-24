#!/usr/bin/env python3
"""
audit_account_block.py
Comprehensive Security & Anti-Abuse Audit for Antigravity Profiles.
Detects, scores, and remediates vulnerabilities leading to account blocks / 403 Terms of Service suspensions.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import contextlib
import glob
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from typing import Any
import uuid

_KIT_SCRIPTS_DIR = str(Path(__file__).resolve().parents[4] / "scripts")
if _KIT_SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _KIT_SCRIPTS_DIR)
import keychain_secret  # noqa: E402

# Terminal ANSI colors
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
MAGENTA = "\033[35m"
CYAN = "\033[36m"
WHITE = "\033[37m"
BG_RED = "\033[41m"
BG_GREEN = "\033[42m"
BG_YELLOW = "\033[43m"


CANONICAL_SECURITY_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
\t<key>DLDBSearchList</key>
\t<array>
\t\t<dict>
\t\t\t<key>DbName</key>
\t\t\t<string>~/Library/Keychains/login.keychain</string>
\t\t\t<key>GUID</key>
\t\t\t<string>{87191ca3-0fc9-11d4-849a-000502b52122}</string>
\t\t\t<key>SubserviceType</key>
\t\t\t<integer>6</integer>
\t\t</dict>
\t\t<dict>
\t\t\t<key>DbName</key>
\t\t\t<string>/Library/Keychains/System.keychain</string>
\t\t\t<key>GUID</key>
\t\t\t<string>{87191ca3-0fc9-11d4-849a-000502b52122}</string>
\t\t\t<key>SubserviceType</key>
\t\t\t<integer>6</integer>
\t\t</dict>
\t</array>
</dict>
</plist>
"""


def get_default_homes_dir() -> str:
    current = os.path.expanduser("~")
    if "antigravity_homes" in current:
        real_home = current.split("/antigravity_homes")[0]
    else:
        real_home = current
    return f"{real_home}/antigravity_homes"


RESERVED_NON_PROFILES = {
    "Library", "System", "Shared", "AllProjects", "Projects", "fvm",
    "claude", "codex", "kiro", "anthropic", "openai", ".gemini", ".antigravity",
    ".antigravity-ide"
}

ROGUE_GEMINI_RUNTIME_DIRS = (
    "antigravity",
    "antigravity-cli",
    "antigravity-ide",
    "antigravity-browser-profile",
    "antigravity-backup",
)
ROGUE_AG_RUNTIME_DIRS = ("antigravity", "antigravity-cli", "antigravity-ide")

_MACOS_APP_EXE_RE = re.compile(
    r"^(/[^\"']*?\.(?:app|App)/Contents/(?:MacOS|Frameworks|Resources)/[^\s\"']+)(?:\s+(.*))?$"
)
ANTIGRAVITY_APP_BUNDLE_MARKERS: tuple[str, ...] = (
    "/antigravity ide.app/contents/",
    "/antigravity.app/contents/",
)
_OFFICIAL_EXTENSION_NAMES: frozenset[str] = frozenset({"antigravity", "google"})
_OFFICIAL_EXTENSION_PREFIXES: tuple[str, ...] = ("google.", "antigravity.")
_ANTIGRAVITY_TRUSTED_EXE_RE = re.compile(
    r"(?:^|/)(?:language_server_(?:macos|linux)(?:_[a-z0-9_]+)?)$"
    r"|(?:^/opt/antigravity|(?:^|/)(?:\.gemini/antigravity(?:-ide|-cli)?|\.gemini/bin|\.antigravity(?:-ide|-cli)?))"
    r"/(?:[^\s/]*/)*(?:agy|jetski|language_server(?:_[a-z0-9_]+)?)$",
    re.IGNORECASE,
)
ANTIGRAVITY_BINARY_ALLOWLIST: tuple[str, ...] = (
    *ANTIGRAVITY_APP_BUNDLE_MARKERS,
    "language_server_macos",
    "language_server_linux",
    "agy",
    "jetski",
    "language_server",
)
_FALLBACK_PROTECTED_SUBSTRINGS: tuple[str, ...] = (
    "com.docker.",
    "docker.app",
    "docker desktop",
    "docker.raw",
    "com.apple.virtualization",
    "virtualization.framework",
    "qemu-system",
    "colima",
    "orbstack",
    "containerd",
    "vpnkit",
    "lima",
)
_FALLBACK_LIMA_RE = re.compile(
    r"(?:^|[/\s_-])lima(?:ctl|agent|d)?(?:\b|$)", re.IGNORECASE
)
_B64_TOKEN_RE = re.compile(r"[A-Za-z0-9+/_-]{12,}={0,2}")


def _load_process_safety() -> Any | None:
    """Best-effort loader for sibling scripts/_process_safety.py."""
    cached = sys.modules.get("_process_safety")
    if cached is not None:
        return cached
    ps_file = Path(__file__).resolve().parents[4] / "scripts" / "_process_safety.py"
    if not ps_file.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_process_safety", str(ps_file))
    if not spec or not spec.loader:
        return None
    ps_mod = importlib.util.module_from_spec(spec)
    sys.modules["_process_safety"] = ps_mod
    spec.loader.exec_module(ps_mod)
    return ps_mod


def _extract_executable_and_args(command_line: str) -> tuple[str, list[str]]:
    """Extract executable path token separately from argv[1:] arguments."""
    stripped = command_line.strip()
    if not stripped:
        return ("", [])
    app_match = _MACOS_APP_EXE_RE.match(stripped)
    if app_match:
        exe_path = app_match.group(1)
        rest = (app_match.group(2) or "").strip()
        if not rest:
            return (exe_path, [])
        try:
            return (exe_path, shlex.split(rest, posix=True))
        except ValueError:
            return (exe_path, rest.split())
    try:
        tokens = shlex.split(stripped, posix=True)
    except ValueError:
        tokens = stripped.split()
    if not tokens:
        return ("", [])
    return (tokens[0], tokens[1:])


def _has_untrusted_extension_segment(exe_norm: str) -> bool:
    """Return True if exe_norm traverses /extensions/<seg> outside official Google/Antigravity publishers."""
    parts = [part for part in exe_norm.split("/") if part]
    for idx, part in enumerate(parts):
        if part != "extensions":
            continue
        if idx + 1 >= len(parts):
            return True
        ext_seg = parts[idx + 1]
        if ext_seg not in _OFFICIAL_EXTENSION_NAMES and not ext_seg.startswith(
            _OFFICIAL_EXTENSION_PREFIXES
        ):
            return True
    return False


def is_antigravity_profile_process(command_line: str, profile_name: str) -> bool:
    """Return True iff command_line is a trusted Antigravity executable for exact profile_name."""
    if not command_line or not profile_name:
        return False
    exe_path, _args = _extract_executable_and_args(command_line)
    if not exe_path:
        return False
    escaped = re.escape(profile_name)
    boundary_re = (
        rf"antigravity_homes/{escaped}(?:/|\s|$|[\"'])"
        rf"|\bAGY_PROFILE={escaped}(?:\s|$|[\"'])"
    )
    if not re.search(boundary_re, command_line):
        return False
    lowered_cmd = command_line.lower()
    if any(
        marker in lowered_cmd
        for marker in _FALLBACK_PROTECTED_SUBSTRINGS
        if marker != "lima"
    ):
        return False
    if _FALLBACK_LIMA_RE.search(command_line):
        return False
    ps_mod = _load_process_safety()
    if ps_mod is not None and ps_mod.is_protected_host_or_vm_process(command_line):
        return False
    exe_norm = exe_path.lower().replace("\\", "/")
    if _has_untrusted_extension_segment(exe_norm):
        return False
    if any(marker in exe_norm for marker in ANTIGRAVITY_APP_BUNDLE_MARKERS):
        return True
    return bool(_ANTIGRAVITY_TRUSTED_EXE_RE.search(exe_norm))


def _read_pid_command(pid: int) -> str:
    """Best-effort lookup of the full command line for pid via ps."""
    if pid <= 0:
        return ""
    try:
        proc = subprocess.run(
            ["ps", "-p", str(pid), "-o", "command="],
            capture_output=True,
            text=True,
            check=False,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _get_ancestor_pids() -> set[int]:
    """Return all ancestor PIDs of the current process up to PID 1."""
    ancestors: set[int] = set()
    pid = os.getppid()
    seen = 0
    while pid > 1 and pid not in ancestors and seen < 64:
        ancestors.add(pid)
        seen += 1
        try:
            out = subprocess.check_output(
                ["ps", "-o", "ppid=", "-p", str(pid)],
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
            pid = int(out) if out.isdigit() else 0
        except (OSError, subprocess.SubprocessError, ValueError):
            break
    return ancestors


def is_current_session_profile(profile_name: str) -> bool:
    """Return True if the current process is executing inside the target profile's active session."""
    if os.environ.get("AGY_PROFILE") == profile_name:
        return True
    cur_home = os.path.expanduser("~").rstrip("/")
    return cur_home == f"/Users/{os.path.basename(os.path.dirname(os.path.dirname(cur_home)))}/antigravity_homes/{profile_name}" or cur_home.endswith(f"/antigravity_homes/{profile_name}")


def terminate_profile_processes(profile_name: str) -> tuple[list[int], bool]:
    """Terminate resident Antigravity profile processes while sparing active session, ancestors, and non-Antigravity binaries."""
    if is_current_session_profile(profile_name):
        return ([], True)
    try:
        pg = subprocess.run(
            ["pgrep", "-f", f"antigravity_homes/{profile_name}"],
            capture_output=True,
            text=True,
        )
        protected = _get_ancestor_pids() | {os.getpid()}
        killed_pids: list[int] = []
        for raw_pid in pg.stdout.splitlines():
            raw_pid = raw_pid.strip()
            if not raw_pid.isdigit():
                continue
            pid = int(raw_pid)
            if pid <= 1 or pid in protected:
                continue
            cmd = _read_pid_command(pid)
            if not cmd:
                continue
            if not is_antigravity_profile_process(cmd, profile_name):
                continue
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)
                killed_pids.append(pid)
        return (killed_pids, False)
    except (OSError, subprocess.SubprocessError, ValueError):
        return ([], False)


def find_rogue_symlinks(p_dir: str) -> list[str]:
    """Detect direct and 1-level nested runtime symlinks pointing outside profile isolation."""
    rogues: list[str] = []
    checks = [
        (".gemini", ROGUE_GEMINI_RUNTIME_DIRS),
        (".antigravity", ROGUE_AG_RUNTIME_DIRS),
    ]
    for parent_rel, runtime_dirs in checks:
        parent_dir = os.path.join(p_dir, parent_rel)
        for name in runtime_dirs:
            path = os.path.join(parent_dir, name)
            if os.path.islink(path):
                rogues.append(path)
            elif os.path.isdir(path):
                try:
                    for entry in os.listdir(path):
                        sub = os.path.join(path, entry)
                        if os.path.islink(sub):
                            target = os.readlink(sub)
                            if (
                                "/.gemini/antigravity" in target
                                or "/.antigravity/antigravity" in target
                            ):
                                rogues.append(sub)
                except OSError:
                    pass
    return rogues


def find_absolute_symlinks(p_dir: str) -> list[str]:
    """Detect symlinks with absolute targets in the profile home (top level + 2 levels under .gemini/.antigravity*/Library).

    Profile symlinks MUST be relative (e.g. ../../.android) so they never embed /Users/<user>/...
    """
    found: list[str] = []
    scan_dirs = [p_dir]
    for sub in (".gemini", ".antigravity", ".antigravity-ide", "Library"):
        scan_dirs.append(os.path.join(p_dir, sub))
    for parent in list(scan_dirs[1:]):
        try:
            for entry in os.listdir(parent):
                child = os.path.join(parent, entry)
                if os.path.isdir(child) and not os.path.islink(child):
                    scan_dirs.append(child)
        except OSError:
            pass
    for d in scan_dirs:
        try:
            entries = os.listdir(d)
        except OSError:
            continue
        for entry in entries:
            path = os.path.join(d, entry)
            if os.path.islink(path) and os.path.isabs(os.readlink(path)):
                found.append(path)
    return sorted(set(found))


def convert_symlinks_to_relative(paths: list[str]) -> int:
    """Rewrite absolute symlinks as relative symlinks pointing at the same target. Returns converted count."""
    converted = 0
    for path in paths:
        try:
            target = os.readlink(path)
            if not os.path.isabs(target):
                continue
            rel = os.path.relpath(target, os.path.dirname(path))
            tmp_link = f"{path}.rel.tmp"
            if os.path.lexists(tmp_link):
                os.unlink(tmp_link)
            os.symlink(rel, tmp_link)
            os.replace(tmp_link, path)  # atomic swap: no window where the link is missing
            converted += 1
        except OSError:
            pass
    return converted


def _decode_go_keyring_email(raw_secret: str) -> str | None:
    """Decode go-keyring-base64 JSON payload and return stripped id_token_email."""
    stripped = raw_secret.strip()
    if not stripped.startswith("go-keyring-base64:"):
        return None
    raw_b64 = stripped[len("go-keyring-base64:") :].strip()
    if not raw_b64:
        return None
    try:
        padded = raw_b64 + "=" * (-len(raw_b64) % 4)
        payload = json.loads(base64.b64decode(padded).decode("utf-8"))
    except (ValueError, UnicodeDecodeError, binascii.Error):
        return None
    if isinstance(payload, dict):
        email = payload.get("id_token_email")
        if isinstance(email, str) and email.strip():
            return email.strip()
    return None


def _resolve_profile_primary_email(p_dir: str, profile_name: str) -> str | None:
    """Resolve a profile's primary email headlessly without triggering GUI Keychain modals."""
    token_file = os.path.join(p_dir, ".gemini", "jetski-standalone-oauth-token")
    if os.path.isfile(token_file):
        with contextlib.suppress(OSError, ValueError, TypeError):
            with open(token_file, "r", encoding="utf-8") as tf:
                t_data = json.load(tf)
            if isinstance(t_data, dict):
                email = t_data.get("id_token_email")
                if isinstance(email, str) and email.strip():
                    return email.strip()

    if profile_name in ("danhdue", "default"):
        return None

    kc_path = os.path.join(
        p_dir, "Library", "Keychains", f"{profile_name}.keychain-db"
    )
    if not os.path.isfile(kc_path) or os.path.islink(kc_path):
        return None

    # Check unencrypted item attributes only (no -w/-g); never rely on show-keychain-info.
    try:
        meta_res = subprocess.run(
            ["security", "find-generic-password", "-s", "gemini", kc_path],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if meta_res.returncode != 0:
        return None

    # Unlock unconditionally with -p before any secret (-w) read.
    if not keychain_secret.unlock_profile_keychain(kc_path, timeout=2):
        return None

    secret_cmds = (
        [
            "security",
            "find-generic-password",
            "-s",
            "gemini",
            "-a",
            "antigravity",
            "-w",
            kc_path,
        ],
        ["security", "find-generic-password", "-s", "gemini", "-w", kc_path],
    )
    for cmd in secret_cmds:
        try:
            res_kc = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=2,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if res_kc.returncode == 0:
            email = _decode_go_keyring_email(res_kc.stdout)
            if email:
                return email
        elif res_kc.returncode == 36:
            return None
    return None


def _decode_b64_utf8(candidate: str) -> str | None:
    """Best-effort decode of standard or urlsafe base64 into UTF-8 text."""
    cleaned = candidate.strip()
    if len(cleaned) < 8:
        return None
    padded = cleaned + "=" * (-len(cleaned) % 4)
    try:
        raw = (
            base64.urlsafe_b64decode(padded)
            if ("-" in padded or "_" in padded)
            else base64.b64decode(padded)
        )
        decoded = raw.decode("utf-8", errors="ignore")
        return decoded if decoded else None
    except (ValueError, binascii.Error):
        return None


_HOST_EMAIL_MESSAGES: set[str] = set()


def _reset_host_email_notice() -> None:
    """Forget the host address lines already written (for tests)."""
    _HOST_EMAIL_MESSAGES.clear()


def _first_host_email_message(line: str) -> bool:
    """True the first time `line` is seen in this process."""
    if line in _HOST_EMAIL_MESSAGES:
        return False
    _HOST_EMAIL_MESSAGES.add(line)
    return True


def _host_email_path() -> Path:
    """Path of the private file that holds the host owner's address."""
    return Path(keychain_secret.real_home()) / ".d3nexus" / "host_email"


def _host_email_value(value: str, source: str) -> str:
    """Return `value` stripped and lower-cased, or "" with one warning when it has no at sign."""
    address = value.strip().lower()
    if not address or "@" in address:
        return address
    line = f"warning: ignoring host address from {source}: not an address"
    if _first_host_email_message(line):
        print(line, file=sys.stderr)
    return ""


def host_email() -> str:
    """Host owner's address from `AGY_HOST_EMAIL`, then from the private file; "" when not configured."""
    address = _host_email_value(os.environ.get("AGY_HOST_EMAIL", ""), "AGY_HOST_EMAIL")
    if address:
        return address
    path = _host_email_path()
    if not path.is_file():
        return ""
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            first_line = handle.readline(4096)
    except OSError:
        return ""
    return _host_email_value(first_line, str(path))


def host_email_notice() -> str:
    """One line saying the bleed check is off, the first time it is asked for and only when no address is set."""
    if host_email():
        return ""
    line = (
        "host_email_bleed: not configured "
        f"(set AGY_HOST_EMAIL or create {_host_email_path()})"
    )
    return line if _first_host_email_message(line) else ""


def _classify_oauth_token_row(raw_val: str, profile_name: str) -> dict[str, bool]:
    """Classify oauthToken value across raw text, whole base64, and embedded base64 tokens."""
    if not raw_val:
        return {
            "host_email_bleed": False,
            "has_signed_out": False,
            "is_context_sentinel": False,
        }
    views: list[str] = [raw_val]
    stripped = raw_val.strip()
    whole_decoded = _decode_b64_utf8(stripped)
    if whole_decoded:
        views.append(whole_decoded)
    for token in _B64_TOKEN_RE.findall(raw_val):
        if token == stripped:
            continue
        dec = _decode_b64_utf8(token)
        if dec:
            views.append(dec)
    if whole_decoded:
        for token in _B64_TOKEN_RE.findall(whole_decoded):
            dec = _decode_b64_utf8(token)
            if dec:
                views.append(dec)

    host = host_email()
    return {
        "host_email_bleed": profile_name != "danhdue"
        and bool(host)
        and any(host in view.lower() for view in views),
        "has_signed_out": any("signedOut" in view for view in views),
        "is_context_sentinel": any(
            "authStateWithContextSentinelKey" in view for view in views
        ),
    }


def _evaluate_identity_state(
    last_user: str,
    primary_email: str | None,
    has_auth_sync: bool,
    oauth_info: dict[str, bool],
) -> tuple[bool, bool]:
    """Compute (has_verified_isolated_identity, has_identity_bleed) for a non-host profile."""
    last_norm = last_user.strip().lower()
    primary_norm = primary_email.strip().lower() if primary_email else None
    host = host_email()

    has_verified_isolated_identity = (
        bool(last_norm)
        and (not host or last_norm != host)
        and (
            (primary_norm is not None and primary_norm == last_norm)
            or (
                primary_norm is None
                and (has_auth_sync or oauth_info["is_context_sentinel"])
            )
        )
    )

    has_identity_bleed = (
        (bool(host) and (last_norm == host or primary_norm == host))
        or oauth_info["host_email_bleed"]
        or (
            bool(last_norm)
            and primary_norm is not None
            and last_norm != primary_norm
        )
        or (oauth_info["has_signed_out"] and not has_verified_isolated_identity)
    )
    return (has_verified_isolated_identity, has_identity_bleed)


def _has_signed_out_or_bleed_token(raw_val: str, profile_name: str) -> bool:
    """Compatibility wrapper inspecting oauthToken value in raw and base64-decoded payload."""
    info = _classify_oauth_token_row(raw_val, profile_name)
    return info["host_email_bleed"] or info["has_signed_out"]


def is_valid_profile_dir(path: str) -> bool:
    """Validate whether a path inside antigravity_homes is an actual Antigravity profile directory."""
    if not os.path.exists(path) or os.path.islink(path):
        return False
    if not os.path.isdir(path):
        return False

    name = os.path.basename(path)
    if name.startswith((".", "-")):
        return False
    if name in RESERVED_NON_PROFILES:
        return False
    if not re.match(r"^[a-zA-Z0-9_-]+$", name):
        return False

    # Check for profile directory characteristics
    has_gemini = os.path.exists(os.path.join(path, ".gemini"))
    has_ag = os.path.exists(os.path.join(path, ".antigravity"))
    has_data = os.path.exists(os.path.join(path, "data"))
    has_kc = os.path.exists(os.path.join(path, "Library/Keychains"))

    if name == "default":
        # Only accept 'default' if it has an alias in ~/.zshrc
        zshrc = os.path.expanduser("~/.zshrc")
        if os.path.exists(zshrc):
            try:
                with open(zshrc, "r", encoding="utf-8", errors="ignore") as f:
                    if "ag_run default" not in f.read():
                        return False
            except Exception:
                return False
        else:
            return False

    return bool(has_gemini or has_ag or has_data or has_kc)


NATIVE_CONV_REL_DIRS = (
    ".gemini/antigravity/conversations",
    ".gemini/antigravity-cli/conversations",
    ".gemini/antigravity-ide/conversations",
    ".antigravity/antigravity/conversations",
    ".antigravity/antigravity-cli/conversations",
    ".antigravity/antigravity-ide/conversations",
)


def collect_profile_local_conversations(p_dir: str) -> set[str]:
    """Collect all native conversation IDs across IDE and CLI runtime directories for a profile."""
    local_convs: set[str] = set()
    for rel_dir in NATIVE_CONV_REL_DIRS:
        cdir = os.path.join(p_dir, rel_dir)
        if os.path.isdir(cdir) and not os.path.islink(cdir):
            with contextlib.suppress(OSError):
                for f in os.listdir(cdir):
                    if f.endswith((".db", ".pb")) and len(f) > 3:
                        local_convs.add(f[:-3])
    return local_convs


def is_proto_summaries_stale(
    pb_path: str,
    local_convs: set[str],
    stale_conv_count: int = 0,
    foreign_convs: set[str] | None = None,
) -> bool:
    """Return True if agyhub_summaries_proto.pb contains foreign/cloned trajectories or invalid summary entries."""
    if not os.path.exists(pb_path):
        return False
    if stale_conv_count > 0:
        return True
    try:
        with open(pb_path, "rb") as f:
            raw = f.read()
        if not raw:
            return False
        top_uuids = {
            m.decode("ascii")
            for m in re.findall(
                rb"\n\$([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",
                raw,
            )
        }
        if not top_uuids:
            all_uuids = {
                m.decode("ascii")
                for m in re.findall(
                    rb"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",
                    raw,
                )
            }
            if not all_uuids:
                return True
            top_uuids = all_uuids
        if not local_convs:
            return True
        if not top_uuids.issubset(local_convs):
            return True
        return bool(foreign_convs and (top_uuids & foreign_convs))
    except Exception:
        return True


def audit_profile(
    p_dir: str,
    profile_name: str,
    duplicate_mid_map: dict[str, list[str]],
    duplicate_scope_map: dict[str, list[str]] | None = None,
    foreign_convs: set[str] | None = None,
) -> dict:
    storage_path = os.path.join(p_dir, "data/User/globalStorage/storage.json")
    db_path = os.path.join(p_dir, ".gemini/antigravity/conversation_summaries.db")
    tos_path = os.path.join(p_dir, ".gemini/antigravity/tos_disabled.json")

    # 1. Inspect Storage & Machine ID
    machine_id = "MISSING"
    dev_device_id = "MISSING"
    has_leaked_workspaces = False

    if os.path.exists(storage_path):
        with (
            contextlib.suppress(OSError, ValueError, TypeError),
            open(storage_path, "r", encoding="utf-8") as f,
        ):
            data = json.load(f)
            machine_id = data.get("telemetry.machineId", "MISSING")
            dev_device_id = data.get("telemetry.devDeviceId", "MISSING")

            # Check leaked folders
            folders = data.get("backupWorkspaces", {}).get("folders", [])
            workspaces = data.get("profileAssociations", {}).get("workspaces", {})
            if folders or workspaces:
                has_leaked_workspaces = True

    # 2. Inspect Conversation Summaries & Trajectory Leaks (across IDE + CLI runtime dirs)
    total_convs_in_db = 0
    stale_conv_count = 0

    local_convs = collect_profile_local_conversations(p_dir)
    if foreign_convs and profile_name != "danhdue":
        local_convs = local_convs - foreign_convs
    local_conv_count = len(local_convs)

    if os.path.exists(db_path):
        with contextlib.suppress(OSError, sqlite3.Error):
            conn = sqlite3.connect(db_path)
            try:
                c = conn.cursor()
                total_convs_in_db = c.execute(
                    "SELECT count(*) FROM conversation_summaries"
                ).fetchone()[0]
                if profile_name != "danhdue":
                    rows = c.execute(
                        "SELECT conversation_id FROM conversation_summaries"
                    ).fetchall()
                    stale_conv_count = sum(1 for r in rows if r[0] not in local_convs)
            finally:
                conn.close()

    pb_path = os.path.join(p_dir, ".gemini/antigravity/agyhub_summaries_proto.pb")
    has_stale_proto = (
        profile_name != "danhdue"
        and is_proto_summaries_stale(pb_path, local_convs, stale_conv_count, foreign_convs)
    )

    # 3. Inspect Block Status
    is_tos_disabled = os.path.exists(tos_path)
    tos_details = None
    if is_tos_disabled:
        with (
            contextlib.suppress(OSError, ValueError),
            open(tos_path, "r", encoding="utf-8") as f,
        ):
            tos_details = json.load(f)

    # 4. Inspect Keychain & Identity Isolation
    plist_path = os.path.join(p_dir, "Library/Preferences/com.apple.security.plist")
    has_keychain_leak = False
    has_identity_bleed = False

    if profile_name != "danhdue":
        # Check com.apple.security.plist for host path leaks
        if os.path.exists(plist_path):
            with (
                contextlib.suppress(OSError),
                open(plist_path, "r", encoding="utf-8", errors="ignore") as f,
            ):
                cnt = f.read()
                if (
                    "/Library/Keychains/login.keychain" in cnt
                    and "~/Library/Keychains" not in cnt
                ) or ("DefaultKeychain" in cnt and "login.keychain" in cnt):
                    has_keychain_leak = True

        # Check state.vscdb & headless Keychain/jetski identity parity
        primary_email = _resolve_profile_primary_email(p_dir, profile_name)
        last_user = ""
        has_auth_sync = False
        oauth_info = _classify_oauth_token_row("", profile_name)

        vscdb_path = os.path.join(p_dir, "data/User/globalStorage/state.vscdb")
        if os.path.exists(vscdb_path):
            with contextlib.suppress(OSError, sqlite3.Error, ValueError, TypeError):
                conn = sqlite3.connect(vscdb_path)
                try:
                    c = conn.cursor()
                    c.execute(
                        "SELECT value FROM ItemTable WHERE key='google.google-antigravity'"
                    )
                    row = c.fetchone()
                    if row:
                        v_data = json.loads(row[0])
                        if isinstance(v_data, dict):
                            raw_last = v_data.get("antigravity-storage", {}).get(
                                "agy.onboarding.lastLoginUsername", ""
                            )
                            if isinstance(raw_last, str):
                                last_user = raw_last.strip()

                    c.execute(
                        "SELECT value FROM ItemTable WHERE key LIKE '%antigravity.authSync%'"
                    )
                    has_auth_sync = any(
                        bool(r[0] and str(r[0]).strip()) for r in c.fetchall()
                    )

                    c.execute(
                        "SELECT value FROM ItemTable WHERE key='antigravityUnifiedStateSync.oauthToken'"
                    )
                    row2 = c.fetchone()
                    if row2 and row2[0]:
                        oauth_info = _classify_oauth_token_row(
                            str(row2[0]), profile_name
                        )
                finally:
                    conn.close()

        _, has_identity_bleed = _evaluate_identity_state(
            last_user, primary_email, has_auth_sync, oauth_info
        )

    # 5. Inspect Terminal Profile Environment in settings.json
    settings_path = os.path.join(p_dir, "data/User/settings.json")
    has_missing_terminal_profile = False
    if profile_name != "danhdue" and os.path.exists(p_dir):
        if not os.path.exists(settings_path):
            has_missing_terminal_profile = True
        else:
            try:
                with open(settings_path, "r", encoding="utf-8") as f:
                    s_data = json.load(f)
                    term_env = s_data.get("terminal.integrated.env.osx", {})
                    if term_env.get("AGY_PROFILE") != profile_name:
                        has_missing_terminal_profile = True
            except Exception:
                has_missing_terminal_profile = True

    # 6. Inspect Credential User Scope (Google Language Server)
    scope_path = os.path.join(p_dir, "Library/Application Support/antigravity/credential-user-scope")
    user_scope = "MISSING"
    if os.path.exists(scope_path):
        with (
            contextlib.suppress(OSError),
            open(scope_path, "r", encoding="utf-8") as f,
        ):
            user_scope = f.read().strip()

    # 7. Inspect Rogue Runtime Symlinks & Keychain Login Symlink Parity
    rogue_symlinks = find_rogue_symlinks(p_dir)
    has_rogue_symlinks = bool(rogue_symlinks)
    has_absolute_symlinks = bool(find_absolute_symlinks(p_dir))
    has_missing_keychain_symlink = False
    if profile_name != "danhdue":
        kc_dir = os.path.join(p_dir, "Library/Keychains")
        expected_kc_name = f"{profile_name}.keychain-db"
        kc_db_file = os.path.join(kc_dir, expected_kc_name)
        if os.path.exists(kc_db_file):
            for link_name in ("login.keychain-db", "login.keychain"):
                link_path = os.path.join(kc_dir, link_name)
                if not os.path.islink(link_path) or os.readlink(link_path) != expected_kc_name:
                    has_missing_keychain_symlink = True
                    break

    # Evaluate Vulnerabilities
    if duplicate_scope_map is None:
        duplicate_scope_map = {}
    is_cloned_mid = len(duplicate_mid_map.get(machine_id, [])) > 1
    has_missing_mid = machine_id in ("MISSING", "")
    has_stale_trajectories = (stale_conv_count > 0) or has_stale_proto
    is_cloned_scope = (
        len(duplicate_scope_map.get(user_scope, [])) > 1
        and user_scope not in ("MISSING", "")
        and profile_name != "danhdue"
    )
    has_missing_scope = (user_scope in ("MISSING", "")) and (profile_name != "danhdue")

    # Risk Level Calculation
    if is_tos_disabled:
        risk_level = "BLOCKED"
    elif is_cloned_mid and has_stale_trajectories:
        risk_level = "CRITICAL"
    elif is_cloned_mid or has_stale_trajectories or has_missing_mid or has_keychain_leak or has_identity_bleed or has_missing_terminal_profile or is_cloned_scope or has_rogue_symlinks or has_missing_keychain_symlink:
        risk_level = "HIGH"
    elif has_absolute_symlinks or has_leaked_workspaces or has_missing_scope:
        risk_level = "MEDIUM"
    else:
        risk_level = "CLEAN"

    return {
        "profile": profile_name,
        "path": p_dir,
        "risk_level": risk_level,
        "machine_id": machine_id,
        "dev_device_id": dev_device_id,
        "user_scope": user_scope,
        "total_convs_in_db": total_convs_in_db,
        "local_conv_count": local_conv_count,
        "stale_conversation_count": stale_conv_count,
        "is_tos_disabled": is_tos_disabled,
        "tos_details": tos_details,
        "vulnerabilities": {
            "cloned_machine_id": is_cloned_mid,
            "missing_machine_id": has_missing_mid,
            "stale_trajectories": has_stale_trajectories,
            "stale_proto_summaries": has_stale_proto,
            "missing_terminal_profile_env": has_missing_terminal_profile,
            "cloned_user_scope": is_cloned_scope,
            "missing_user_scope": has_missing_scope,
            "leaked_workspaces": has_leaked_workspaces,
            "keychain_leak": has_keychain_leak,
            "identity_bleed": has_identity_bleed,
            "rogue_symlinks": has_rogue_symlinks,
            "absolute_symlinks": has_absolute_symlinks,
            "missing_keychain_symlink": has_missing_keychain_symlink,
            "tos_suspended": is_tos_disabled,
        },
    }


def audit_all_profiles(homes_dir: str | None = None) -> dict:
    if not homes_dir:
        homes_dir = get_default_homes_dir()

    profile_paths = sorted(glob.glob(f"{homes_dir}/*"))
    profiles = [p for p in profile_paths if is_valid_profile_dir(p)]

    # Pass 1: Collect Machine IDs and User Scopes to detect duplicates
    mid_to_profiles: dict[str, list[str]] = {}
    scope_to_profiles: dict[str, list[str]] = {}
    for p_path in profiles:
        p_name = os.path.basename(p_path)
        storage_path = os.path.join(p_path, "data/User/globalStorage/storage.json")
        if os.path.exists(storage_path):
            with (
                contextlib.suppress(OSError, ValueError, TypeError),
                open(storage_path, "r", encoding="utf-8") as f,
            ):
                d = json.load(f)
                mid = d.get("telemetry.machineId", "MISSING")
                if mid and mid != "MISSING":
                    mid_to_profiles.setdefault(mid, []).append(p_name)

        scope_path = os.path.join(p_path, "Library/Application Support/antigravity/credential-user-scope")
        if os.path.exists(scope_path):
            with (
                contextlib.suppress(OSError),
                open(scope_path, "r", encoding="utf-8") as f,
            ):
                sc = f.read().strip()
                if sc and sc != "MISSING":
                    scope_to_profiles.setdefault(sc, []).append(p_name)

    duplicate_mids = {mid: plist for mid, plist in mid_to_profiles.items() if len(plist) > 1}
    duplicate_scopes = {sc: plist for sc, plist in scope_to_profiles.items() if len(plist) > 1}

    # Pass 2: Audit each profile
    profile_results = {}
    blocked_count = 0
    critical_count = 0
    high_count = 0
    medium_count = 0
    clean_count = 0

    for p_path in profiles:
        p_name = os.path.basename(p_path)
        res = audit_profile(p_path, p_name, duplicate_mids, duplicate_scopes)
        profile_results[p_name] = res

        lvl = res["risk_level"]
        if lvl == "BLOCKED":
            blocked_count += 1
        elif lvl == "CRITICAL":
            critical_count += 1
        elif lvl == "HIGH":
            high_count += 1
        elif lvl == "MEDIUM":
            medium_count += 1
        elif lvl == "CLEAN":
            clean_count += 1

    is_healthy = (critical_count == 0 and high_count == 0 and len(duplicate_mids) == 0 and len(duplicate_scopes) == 0)

    return {
        "timestamp": time.time(),
        "homes_dir": homes_dir,
        "total_profiles": len(profiles),
        "is_healthy": is_healthy,
        "duplicate_machine_ids": duplicate_mids,
        "duplicate_user_scopes": duplicate_scopes,
        "summary": {
            "blocked": blocked_count,
            "critical": critical_count,
            "high": high_count,
            "medium": medium_count,
            "clean": clean_count,
        },
        "profiles": profile_results,
    }


def remediate_single_profile(
    p_path: str,
    profile_name: str,
    seen_machine_ids: set[str],
    timestamp: str,
    seen_user_scopes: set[str] | None = None,
) -> dict:
    # 0. Terminate resident processes of this profile (without self/active-IDE suicide)
    _killed_pids, skipped_active = terminate_profile_processes(profile_name)
    if skipped_active:
        print(f"  [WARN] Skipping IDE process termination for active session profile '{profile_name}'", file=sys.stderr)

    # 0b. Purge direct & nested rogue runtime symlinks
    purged_rogue_symlinks = 0
    for rogue_path in find_rogue_symlinks(p_path):
        try:
            parent_rel = os.path.relpath(rogue_path, p_path)
            os.unlink(rogue_path)
            # Top-level .gemini/<runtime_dir> and .antigravity/<runtime_dir> should be restored as real dirs
            if parent_rel.count(os.sep) == 1:
                os.makedirs(rogue_path, exist_ok=True)
            purged_rogue_symlinks += 1
        except OSError:
            pass

    # 0c. Convert absolute symlinks to relative (never embed /Users/<user>/... in profile symlinks)
    converted_relative_symlinks = convert_symlinks_to_relative(find_absolute_symlinks(p_path))

    storage_dir = os.path.join(p_path, "data/User/globalStorage")
    storage_path = os.path.join(storage_dir, "storage.json")
    os.makedirs(storage_dir, exist_ok=True)

    data = {}
    if os.path.exists(storage_path):
        try:
            shutil.copy2(storage_path, f"{storage_path}.bak.{timestamp}")
            with open(storage_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}

    while True:
        new_mid = hashlib.sha256(os.urandom(32) + f"{profile_name}-{time.time()}".encode()).hexdigest()
        if new_mid not in seen_machine_ids:
            seen_machine_ids.add(new_mid)
            break

    new_dev_id = str(uuid.uuid4())
    data["telemetry.machineId"] = new_mid
    data["telemetry.devDeviceId"] = new_dev_id

    if "backupWorkspaces" in data:
        data["backupWorkspaces"]["folders"] = []
        data["backupWorkspaces"]["workspaces"] = []
    if "profileAssociations" in data:
        data["profileAssociations"]["workspaces"] = {}

    tmp_path = f"{storage_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp_path, storage_path)

    # Sanitize SQLite across both .gemini/antigravity and .gemini/antigravity-cli
    local_convs = collect_profile_local_conversations(p_path)
    purged_count = 0

    for db_rel in (
        ".gemini/antigravity/conversation_summaries.db",
        ".gemini/antigravity-cli/conversation_summaries.db",
    ):
        db_path = os.path.join(p_path, db_rel)
        if os.path.exists(db_path) and profile_name != "danhdue":
            with contextlib.suppress(OSError, sqlite3.Error):
                conn = sqlite3.connect(db_path)
                try:
                    c = conn.cursor()
                    before_count = c.execute(
                        "SELECT count(*) FROM conversation_summaries"
                    ).fetchone()[0]

                    if local_convs:
                        placeholders = ",".join("?" for _ in local_convs)
                        c.execute(
                            f"DELETE FROM conversation_summaries WHERE conversation_id NOT IN ({placeholders})",
                            list(local_convs),
                        )
                    else:
                        c.execute("DELETE FROM conversation_summaries")

                    after_count = c.execute(
                        "SELECT count(*) FROM conversation_summaries"
                    ).fetchone()[0]
                    deleted = before_count - after_count
                    purged_count += deleted
                    if deleted > 0:
                        conn.commit()
                        c.execute("VACUUM")
                finally:
                    conn.close()

    # Sanitize agyhub_summaries_proto.pb only when it contains foreign/stale trajectories
    pb_path = os.path.join(p_path, ".gemini/antigravity/agyhub_summaries_proto.pb")
    purged_proto = False
    if (
        os.path.exists(pb_path)
        and profile_name != "danhdue"
        and is_proto_summaries_stale(pb_path, local_convs, purged_count)
    ):
        with contextlib.suppress(OSError):
            os.remove(pb_path)
            purged_proto = True

    # Sanitize com.apple.security.plist (Keychain isolation) & login.keychain* symlinks
    plist_dir = os.path.join(p_path, "Library/Preferences")
    plist_path = os.path.join(plist_dir, "com.apple.security.plist")
    repaired_plist = False
    repaired_kc_symlink = False
    if profile_name != "danhdue":
        kc_dir = os.path.join(p_path, "Library/Keychains")
        expected_kc_name = f"{profile_name}.keychain-db"
        if os.path.exists(os.path.join(kc_dir, expected_kc_name)):
            for link_name in ("login.keychain-db", "login.keychain"):
                link_path = os.path.join(kc_dir, link_name)
                if not os.path.islink(link_path) or os.readlink(link_path) != expected_kc_name:
                    with contextlib.suppress(OSError):
                        if os.path.lexists(link_path):
                            os.unlink(link_path)
                        os.symlink(expected_kc_name, link_path)
                        repaired_kc_symlink = True
        os.makedirs(plist_dir, exist_ok=True)
        need_plist_repair = False
        if not os.path.exists(plist_path):
            need_plist_repair = True
        else:
            try:
                with open(plist_path, "r", encoding="utf-8", errors="ignore") as f:
                    cnt = f.read()
                    if (
                        "/Library/Keychains/login.keychain" in cnt
                        and "~/Library/Keychains" not in cnt
                    ) or ("DefaultKeychain" in cnt and "login.keychain" in cnt):
                        need_plist_repair = True
            except OSError:
                need_plist_repair = True

        if need_plist_repair:
            if os.path.exists(plist_path):
                shutil.copy2(plist_path, f"{plist_path}.bak.{timestamp}")
            with open(plist_path, "w", encoding="utf-8") as f:
                f.write(CANONICAL_SECURITY_PLIST)
            repaired_plist = True

    # Sanitize state.vscdb identity parity & clear stale trajectory summaries cache
    vscdb_path = os.path.join(p_path, "data/User/globalStorage/state.vscdb")
    repaired_vscdb = False
    if os.path.exists(vscdb_path) and profile_name != "danhdue":
        with contextlib.suppress(OSError, sqlite3.Error, ValueError, TypeError):
            primary_email = _resolve_profile_primary_email(p_path, profile_name)
            conn = sqlite3.connect(vscdb_path)
            try:
                c = conn.cursor()
                c.execute(
                    "DELETE FROM ItemTable WHERE key='antigravityUnifiedStateSync.trajectorySummaries'"
                )
                c.execute(
                    "SELECT value FROM ItemTable WHERE key='google.google-antigravity'"
                )
                row = c.fetchone()
                vd: dict[str, Any] = {}
                st: dict[str, Any] = {}
                last_user = ""
                if row:
                    loaded = json.loads(row[0])
                    if isinstance(loaded, dict):
                        vd = loaded
                        raw_st = vd.get("antigravity-storage", {})
                        if isinstance(raw_st, dict):
                            st = raw_st
                            raw_last = st.get("agy.onboarding.lastLoginUsername", "")
                            if isinstance(raw_last, str):
                                last_user = raw_last.strip()

                c.execute(
                    "SELECT value FROM ItemTable WHERE key LIKE '%antigravity.authSync%'"
                )
                has_auth_sync = any(
                    bool(r[0] and str(r[0]).strip()) for r in c.fetchall()
                )

                c.execute(
                    "SELECT value FROM ItemTable WHERE key='antigravityUnifiedStateSync.oauthToken'"
                )
                oauth_row = c.fetchone()
                oauth_raw = str(oauth_row[0]) if oauth_row and oauth_row[0] else ""
                oauth_info = _classify_oauth_token_row(oauth_raw, profile_name)

                has_verified_isolated_identity, _ = _evaluate_identity_state(
                    last_user, primary_email, has_auth_sync, oauth_info
                )

                if oauth_row and (
                    oauth_info["host_email_bleed"]
                    or (
                        oauth_info["has_signed_out"]
                        and not has_verified_isolated_identity
                    )
                ):
                    c.execute(
                        "DELETE FROM ItemTable WHERE key='antigravityUnifiedStateSync.oauthToken'"
                    )
                    repaired_vscdb = True

                host = host_email()
                # Without a host address the second branch cannot rule out that
                # primary_email is the host address, so the whole block is skipped.
                if row and host:
                    target_email: str | None = None
                    if last_user.lower() == host:
                        target_email = (
                            primary_email
                            if (primary_email and primary_email.lower() != host)
                            else f"{profile_name}@gmail.com"
                        )
                    elif (
                        primary_email
                        and primary_email.lower() != host
                        and last_user.lower() != primary_email.lower()
                    ):
                        target_email = primary_email

                    if target_email:
                        st["agy.onboarding.lastLoginUsername"] = target_email
                        vd["antigravity-storage"] = st
                        c.execute(
                            "UPDATE ItemTable SET value=? WHERE key='google.google-antigravity'",
                            (json.dumps(vd),),
                        )
                        repaired_vscdb = True
                conn.commit()
            finally:
                conn.close()

    # Ensure settings.json has telemetryLevel off and AGY_PROFILE in terminal environment
    settings_dir = os.path.join(p_path, "data/User")
    settings_path = os.path.join(settings_dir, "settings.json")
    os.makedirs(settings_dir, exist_ok=True)
    repaired_settings = False
    if profile_name != "danhdue":
        with contextlib.suppress(OSError, ValueError, TypeError):
            s_data = {}
            if os.path.exists(settings_path):
                with open(settings_path, "r", encoding="utf-8") as sf:
                    s_data = json.load(sf)

            real_h = p_path.split("/antigravity_homes")[0] if "antigravity_homes" in p_path else os.path.expanduser("~")
            user_name = os.path.basename(real_h)

            need_s_save = False
            if s_data.get("telemetry.telemetryLevel") != "off":
                s_data["telemetry.telemetryLevel"] = "off"
                need_s_save = True

            expected_title = f"[@{profile_name}] ${{dirty}}${{activeEditorMedium}}${{separator}}${{rootName}}"
            if s_data.get("window.title") != expected_title:
                s_data["window.title"] = expected_title
                need_s_save = True

            term_env = s_data.get("terminal.integrated.env.osx", {})
            if (
                term_env.get("AGY_PROFILE") != profile_name
                or term_env.get("HOME") != real_h
                or term_env.get("REAL_HOME") != real_h
            ):
                term_env["HOME"] = real_h
                term_env["REAL_HOME"] = real_h
                term_env["AGY_PROFILE"] = profile_name
                term_env["USER"] = user_name
                s_data["terminal.integrated.env.osx"] = term_env
                need_s_save = True

            if need_s_save:
                with open(settings_path, "w", encoding="utf-8") as sf:
                    json.dump(s_data, sf, indent=2)
                repaired_settings = True

    # Sanitize credential-user-scope (Google Language Server User Scope)
    scope_dir = os.path.join(p_path, "Library/Application Support/antigravity")
    scope_path = os.path.join(scope_dir, "credential-user-scope")
    repaired_scope = False
    new_scope_val = None

    if seen_user_scopes is None:
        seen_user_scopes = set()

    if profile_name == "danhdue":
        if os.path.exists(scope_path):
            with (
                contextlib.suppress(OSError),
                open(scope_path, "r", encoding="utf-8") as f,
            ):
                sc = f.read().strip()
                if sc:
                    seen_user_scopes.add(sc)
                    new_scope_val = sc
    else:
        current_scope = ""
        if os.path.exists(scope_path):
            with (
                contextlib.suppress(OSError),
                open(scope_path, "r", encoding="utf-8") as f,
            ):
                current_scope = f.read().strip()

        if (not current_scope) or (current_scope in seen_user_scopes):
            while True:
                candidate = f"u{secrets.token_hex(8)}"
                if candidate not in seen_user_scopes:
                    new_scope_val = candidate
                    seen_user_scopes.add(candidate)
                    break
            os.makedirs(scope_dir, exist_ok=True)
            if os.path.exists(scope_path):
                with contextlib.suppress(OSError):
                    shutil.copy2(scope_path, f"{scope_path}.bak.{timestamp}")
            with open(scope_path, "w", encoding="utf-8") as f:
                f.write(new_scope_val)
            repaired_scope = True
        else:
            seen_user_scopes.add(current_scope)
            new_scope_val = current_scope

    return {
        "profile": profile_name,
        "new_machine_id": new_mid,
        "new_dev_id": new_dev_id,
        "user_scope": new_scope_val,
        "purged_trajectories": purged_count,
        "purged_proto": purged_proto,
        "purged_rogue_symlinks": purged_rogue_symlinks,
        "converted_relative_symlinks": converted_relative_symlinks,
        "repaired_plist": repaired_plist,
        "repaired_keychain_symlink": repaired_kc_symlink,
        "repaired_vscdb": repaired_vscdb,
        "repaired_settings": repaired_settings,
        "repaired_scope": repaired_scope,
    }


def remediate_all_profiles(homes_dir: str | None = None, target: str | None = None) -> list[dict]:
    if not homes_dir:
        homes_dir = get_default_homes_dir()

    profile_paths = sorted(glob.glob(f"{homes_dir}/*"))
    profiles = [p for p in profile_paths if is_valid_profile_dir(p)]

    if target:
        profiles = [p for p in profiles if os.path.basename(p) == target]

    timestamp = time.strftime("%Y%m%d_%H%M%S")
    seen_machine_ids: set[str] = set()
    seen_user_scopes: set[str] = set()

    # Pre-populate seen_user_scopes with root host scope if present
    real_h = homes_dir.split("/antigravity_homes")[0] if "antigravity_homes" in homes_dir else os.path.expanduser("~")
    root_scope_file = os.path.join(real_h, "Library/Application Support/antigravity/credential-user-scope")
    if os.path.exists(root_scope_file):
        with (
            contextlib.suppress(OSError),
            open(root_scope_file, "r", encoding="utf-8") as f,
        ):
            sc = f.read().strip()
            if sc:
                seen_user_scopes.add(sc)

    results = []

    for p_path in profiles:
        p_name = os.path.basename(p_path)
        res = remediate_single_profile(p_path, p_name, seen_machine_ids, timestamp, seen_user_scopes)
        results.append(res)

    return results


def print_audit_report(report: dict):
    print(f"\n{BOLD}{CYAN}╔══════════════════════════════════════════════════════════════════════════════════════════════════╗{RESET}")
    print(f"{BOLD}{CYAN}║                    ANTIGRAVITY ACCOUNT BLOCK & ANTI-ABUSE AUDIT REPORT                           ║{RESET}")
    print(f"{BOLD}{CYAN}╚══════════════════════════════════════════════════════════════════════════════════════════════════╝{RESET}")
    print(f"Directory: {report['homes_dir']}")
    print(f"Total Profiles: {report['total_profiles']} | Overall Status: {'✅ HEALTHY' if report['is_healthy'] else '⚠️ VULNERABILITIES DETECTED'}\n")

    summary = report["summary"]
    print(f"{BOLD}Summary:{RESET} "
          f"{RED}[BLOCKED: {summary['blocked']}]{RESET}  "
          f"{RED}[CRITICAL: {summary['critical']}]{RESET}  "
          f"{YELLOW}[HIGH: {summary['high']}]{RESET}  "
          f"{BLUE}[MEDIUM: {summary['medium']}]{RESET}  "
          f"{GREEN}[CLEAN: {summary['clean']}]{RESET}\n")

    notice = host_email_notice()
    if notice:
        print(f"{notice}\n")

    if report["duplicate_machine_ids"]:
        print(f"{BOLD}{RED}🚨 DUPLICATE MACHINE IDs DETECTED (Sybil / Farming Risk):{RESET}")
        for mid, plist in report["duplicate_machine_ids"].items():
            print(f"  • {YELLOW}{mid[:20]}...{RESET} shared by {len(plist)} profiles: {plist}")
        print()

    if report.get("duplicate_user_scopes"):
        print(f"{BOLD}{RED}🚨 DUPLICATE CREDENTIAL USER SCOPES DETECTED (Google Language Server Leak):{RESET}")
        for sc, plist in report["duplicate_user_scopes"].items():
            print(f"  • {YELLOW}{sc}{RESET} shared by {len(plist)} profiles: {plist}")
        print()

    # Table format
    header = f"{'PROFILE':<20} | {'RISK':<10} | {'MACHINE ID':<18} | {'TRAJECTORY LEAK':<18} | {'STATUS / FINDINGS'}"
    print(f"{BOLD}{header}{RESET}")
    print("-" * 100)

    for p_name, data in report["profiles"].items():
        risk = data["risk_level"]
        if risk == "BLOCKED":
            risk_badge = f"{BG_RED}{WHITE} BLOCKED  {RESET}"
        elif risk == "CRITICAL":
            risk_badge = f"{RED}{BOLD} CRITICAL {RESET}"
        elif risk == "HIGH":
            risk_badge = f"{YELLOW}{BOLD} HIGH     {RESET}"
        elif risk == "MEDIUM":
            risk_badge = f"{BLUE} MEDIUM   {RESET}"
        else:
            risk_badge = f"{GREEN} CLEAN    {RESET}"

        mid_short = data["machine_id"][:14] + "..." if len(data["machine_id"]) > 14 else data["machine_id"]
        stale_txt = f"{RED}{data['stale_conversation_count']} stale items{RESET}" if data["stale_conversation_count"] > 0 else f"{GREEN}0 (Clean){RESET}"

        findings = []
        if data["is_tos_disabled"]:
            findings.append("403 ToS Disabled (Appeal required)")
        if data["vulnerabilities"]["cloned_machine_id"]:
            findings.append("Cloned Machine ID")
        if data["stale_conversation_count"] > 0:
            findings.append(f"{data['stale_conversation_count']} foreign trajectories")
        if data["vulnerabilities"].get("stale_proto_summaries"):
            findings.append("Stale proto cache (agyhub_summaries_proto.pb)")
        if data["vulnerabilities"].get("cloned_user_scope"):
            findings.append("Cloned Credential User Scope (Google Language Server)")
        if data["vulnerabilities"].get("missing_user_scope"):
            findings.append("Missing Credential User Scope")
        if data["vulnerabilities"].get("missing_terminal_profile_env"):
            findings.append("Missing AGY_PROFILE in terminal environment")
        if data["vulnerabilities"]["leaked_workspaces"]:
            findings.append("Leaked workspace paths")
        if data["vulnerabilities"].get("keychain_leak"):
            findings.append("Keychain host path leak")
        if data["vulnerabilities"].get("identity_bleed"):
            findings.append("Identity bleed (state.vscdb points to host)")
        if data["vulnerabilities"].get("rogue_symlinks"):
            findings.append("Rogue runtime symlinks pointing to host")
        if data["vulnerabilities"].get("absolute_symlinks"):
            findings.append("Absolute symlinks (must be relative ~/ paths)")
        if data["vulnerabilities"].get("missing_keychain_symlink"):
            findings.append("Missing login.keychain symlink")
        if not findings:
            findings.append("No vulnerabilities found")

        findings_str = "; ".join(findings)
        print(f"{p_name:<20} | {risk_badge} | {mid_short:<18} | {stale_txt:<27} | {findings_str}")

    print("-" * 100)
    if not report["is_healthy"]:
        print(f"\n{BOLD}{YELLOW}Recommendation:{RESET} Run {CYAN}audit-account-block --fix{RESET} to decouple Machine IDs and purge foreign trajectory summaries.")
    else:
        print(f"\n{BOLD}{GREEN}✓ All active profiles have decoupled hardware fingerprints and clean databases.{RESET}")
    print()


def main():
    parser = argparse.ArgumentParser(description="Antigravity Account Block & Anti-Abuse Audit Tool")
    parser.add_argument("--audit", action="store_true", default=True, help="Run audit inspection (default)")
    parser.add_argument("--fix", action="store_true", help="Automatically remediate detected vulnerabilities")
    parser.add_argument("--clean-cache", action="store_true", help="Purge disposable caches (V8 bytecode, webviews, Chromium HTTP) to reclaim disk space")
    parser.add_argument("--dry-run", action="store_true", help="Preview reclaimable cache space without deleting (use with --clean-cache)")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    parser.add_argument("--target", type=str, default=None, help="Target a specific profile")
    parser.add_argument("--homes-dir", type=str, default=None, help="Custom antigravity_homes directory")

    args = parser.parse_args()

    if args.clean_cache or args.dry_run:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        clean_script = os.path.join(script_dir, "../../../../scripts/clean_antigravity_cache.py")
        if os.path.exists(clean_script):
            cmd = [sys.executable, os.path.abspath(clean_script)]
            if args.dry_run:
                cmd.append("--dry-run")
            if args.target:
                cmd.extend(["--target", args.target])
            if args.homes_dir:
                cmd.extend(["--homes-dir", args.homes_dir])
            res = subprocess.run(cmd)
            return res.returncode
        else:
            print(f"{RED}Error: clean_antigravity_cache.py not found at {clean_script}{RESET}")
            return 1

    if args.fix:
        remed_results = remediate_all_profiles(args.homes_dir, args.target)
        if args.json:
            print(json.dumps({"success": True, "remediated": remed_results}, indent=2))
        else:
            print(f"{GREEN}{BOLD}✓ Remediation complete for {len(remed_results)} profiles:{RESET}")
            for r in remed_results:
                print(f"  • {r['profile']}: new mid={r['new_machine_id'][:16]}..., purged {r['purged_trajectories']} trajectories")
        return 0

    # Default: Audit mode
    report = audit_all_profiles(args.homes_dir)
    if args.target and args.target in report["profiles"]:
        report["profiles"] = {args.target: report["profiles"][args.target]}

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_audit_report(report)

    return 0 if report["is_healthy"] else 1


if __name__ == "__main__":
    sys.exit(main())
