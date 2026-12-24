#!/usr/bin/env python3
"""Change the profile keychain password on this machine (`d3nexus keychain-rotate`).

Without `--apply` the command counts the profile keychains and changes nothing. With `--apply`
it asks twice for the new password, changes every profile keychain and replaces the private
password file only when no keychain failed. A keychain that already holds the new password
counts as already rotated, so a second run completes a partial one. Neither password is
ever printed.
"""

from __future__ import annotations

import argparse
import contextlib
import getpass
import os
from pathlib import Path
import stat
import subprocess
import sys

import keychain_secret

_TIMEOUT = 30.0


def prompt_password(label: str) -> str:
    """Ask for a password on the terminal without echo."""
    return getpass.getpass(label)


def profile_keychains() -> list[Path]:
    """Regular keychain files (no links) of the profiles, in the sorted order of the profile name."""
    root = Path(keychain_secret.real_home()) / "antigravity_homes"
    try:
        names = sorted(entry.name for entry in root.iterdir())
    except OSError:
        return []
    found: list[Path] = []
    for name in names:
        path = root / name / "Library" / "Keychains" / f"{name}.keychain-db"
        try:
            if stat.S_ISREG(os.lstat(path).st_mode):
                found.append(path)
        except OSError:
            continue
    return found


def _security_ok(*args: str) -> bool:
    """True when `security <args>` exits 0; a missing binary, an error or a timeout counts as failure."""
    try:
        result = subprocess.run(
            ["security", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def _rotate_one(path: Path, current: str, new: str) -> str:
    """Change one keychain; returns `rotated`, `already` or `failed`."""
    if _security_ok("set-keychain-password", "-o", current, "-p", new, str(path)):
        return "rotated"
    if _security_ok("unlock-keychain", "-p", new, str(path)):
        return "already"
    return "failed"


def _new_password_error(first: str, second: str, current: str) -> str:
    """Reason to refuse the new password, or the empty string."""
    if first != second:
        return "the new passwords do not match"
    if not first:
        return "the new password is empty"
    if first == current:
        return "the new password equals the current one"
    return ""


def _replace_pass_file(new: str) -> Path:
    """Write `new` to the private file through a temporary file that is private from its creation."""
    target = keychain_secret.keychain_pass_path()
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.tmp{os.getpid()}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(new + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise
    return target


def _print_counts(counts: dict[str, int]) -> None:
    print(
        f"rotated={counts['rotated']} already={counts['already']} failed={counts['failed']}"
    )


def _finish(counts: dict[str, int], new: str) -> int:
    """Print the counts and, when no keychain failed, replace the password file."""
    _print_counts(counts)
    if counts["failed"]:
        path = keychain_secret.keychain_pass_path()
        print(
            f"kept {path} ({counts['failed']} keychains not rotated; "
            "run again with the same new password)"
        )
        return 1
    try:
        path = _replace_pass_file(new)
    except OSError as exc:
        print(
            f"error: cannot write {keychain_secret.keychain_pass_path()}: {exc.strerror}; "
            "the keychains use the new password, run again with the same new password",
            file=sys.stderr,
        )
        return 1
    print(f"updated {path}")
    if os.environ.get("AGY_KEYCHAIN_PASS"):
        print(
            "note: AGY_KEYCHAIN_PASS is set and still holds the old value; update or unset it"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="d3nexus keychain-rotate",
        description="Change the password of every profile keychain (dry run unless --apply).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="change the keychains and the password file",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="with --apply, list the result per keychain",
    )
    args = parser.parse_args(argv)

    current = keychain_secret.read_keychain_pass()
    if not current:
        print("error: no current keychain password", file=sys.stderr)
        return 2
    keychains = profile_keychains()
    if not args.apply:
        print(
            f"would rotate {len(keychains)} profile keychains "
            "(dry run; pass --apply to change them)"
        )
        return 0
    if not keychains:
        print(
            "error: no profile keychains found; the password file was not changed",
            file=sys.stderr,
        )
        return 2

    new = prompt_password("New keychain password: ")
    again = prompt_password("Repeat new keychain password: ")
    problem = _new_password_error(new, again, current)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2

    counts = {"rotated": 0, "already": 0, "failed": 0}
    try:
        for path in keychains:
            outcome = _rotate_one(path, current, new)
            counts[outcome] += 1
            if args.verbose:
                print(f"{outcome} {path.name}")
    except KeyboardInterrupt:
        _print_counts(counts)
        print(
            f"kept {keychain_secret.keychain_pass_path()} "
            "(interrupted; run again with the same new password)"
        )
        return 1
    return _finish(counts, new)


if __name__ == "__main__":
    sys.exit(main())
