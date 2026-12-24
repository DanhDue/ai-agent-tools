#!/usr/bin/env python3
"""One source for the profile keychain password and the one helper that unlocks a profile keychain.

The password comes from `AGY_KEYCHAIN_PASS`, then from the private file
`<real home>/.d3nexus/keychain_pass`. Every script that unlocks a profile keychain calls
`unlock_profile_keychain`, so no script holds the value and none runs a secret read on a
keychain that stayed locked.
"""

from __future__ import annotations

import errno
import os
from pathlib import Path
import stat
import subprocess
import sys

_WARNED: set[str] = set()
_READ_LIMIT = 65536


def _warn(line: str) -> None:
    """Write `line` to stderr once per process."""
    if line in _WARNED:
        return
    _WARNED.add(line)
    print(line, file=sys.stderr)


def _reset_warnings() -> None:
    """Forget the lines already written (for tests)."""
    _WARNED.clear()


def real_home() -> str:
    """Host user's real HOME; strips /antigravity_homes/<profile> when inside a profile."""
    home = os.environ.get("REAL_HOME") or os.path.expanduser("~")
    return home.split("/antigravity_homes")[0] if "/antigravity_homes" in home else home


def keychain_pass_path() -> Path:
    """Path of the private password file."""
    return Path(real_home()) / ".d3nexus" / "keychain_pass"


def _refusal(info: os.stat_result) -> str:
    """Reason to ignore a file with these attributes, or the empty string."""
    if not stat.S_ISREG(info.st_mode):
        return "not a regular file"
    if info.st_uid != os.getuid():
        return "not owned by the current user"
    if info.st_mode & 0o077:
        return "readable by group or others"
    return ""


def read_keychain_pass() -> str:
    """Return the keychain password, or the empty string when no source gives one."""
    value = os.environ.get("AGY_KEYCHAIN_PASS", "")
    if value:
        return value
    path = keychain_pass_path()
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return ""
    except OSError as exc:
        reason = (
            "not a regular file" if exc.errno == errno.ELOOP else "cannot be opened"
        )
        _warn(f"warning: ignoring {path}: {reason}")
        return ""
    try:
        reason = _refusal(os.fstat(fd))
        if reason:
            _warn(f"warning: ignoring {path}: {reason}")
            return ""
        text = os.read(fd, _READ_LIMIT).decode("utf-8", errors="replace")
    finally:
        os.close(fd)
    lines = text.splitlines()
    return lines[0] if lines else ""


def unlock_profile_keychain(
    path: str | os.PathLike[str], *, timeout: float = 10.0
) -> bool:
    """Unlock the keychain file at `path`; False when no password is configured or the unlock fails."""
    password = read_keychain_pass()
    if not password:
        _warn(
            "warning: keychain password not configured "
            f"(set AGY_KEYCHAIN_PASS or create {keychain_pass_path()}, chmod 600)"
        )
        return False
    try:
        result = subprocess.run(
            ["security", "unlock-keychain", "-p", password, str(path)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def lock_reason() -> str:
    """Reason a profile keychain stays locked after `unlock_profile_keychain` returned False."""
    if not read_keychain_pass():
        return "keychain password not configured"
    return "keychain unlock failed"
