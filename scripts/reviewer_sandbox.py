#!/usr/bin/env python3
"""Start a reviewer CLI under `sandbox-exec`: closed secret places, a private temporary folder, a clean environment.

`reviewer_sandbox.sb` holds the rules; `sandboxed` gives a caller the command and the environment to start.
The rules list closed places and never prove that a secret is unreachable. The network stays open except for
connections to this machine.

Command line: `reviewer_sandbox.py [--copy <folder>] -- <command>` runs the command under the same rules and
ends with its exit code, or with 126 and `reviewer_sandbox: <reason>` on stderr when it cannot start.
"""

from __future__ import annotations

import argparse
import contextlib
import fnmatch
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path, PurePosixPath

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
RULES = Path(__file__).resolve().with_name("reviewer_sandbox.sb")
COVERED = ("claude", "kiro")
UNAVAILABLE = "sandbox unavailable"
LOGIN_VARIABLES = {
    "claude": ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"),
    "kiro": ("KIRO_API_KEY",),
}
# Lower case. The rules file names the same files by regular expressions and must stay the same list.
SECRET_NAMES = (
    "securefiles",
    ".env",
    ".env.*",
    ".envrc",
    "key.properties",
    "keystore.properties",
    "local.properties",
    "*.xcconfig",
    "google-services.json",
    "googleservice-info.plist",
    "*.jks",
    "*.keystore",
    "*.p12",
    "*.p8",
    "*.mobileprovision",
)
EXAMPLE_NAMES = (".env.example", ".env.sample", ".env.template", ".env.dist")
_SECRET_ENDINGS = (
    "TOKEN",
    "SECRET",
    "PASSWORD",
    "PASSPHRASE",
    "PASS",
    "PAT",
    "API_KEY",
    "ACCESS_KEY",
    "PRIVATE_KEY",
    "CREDENTIALS",
    "DATABASE_URL",
    "DSN",
)
_PROFILE_FOLDER = "/antigravity_homes/"
_NODE_PRELOAD_FLAGS = (
    "--require",
    "-r",
    "--import",
    "--loader",
    "--experimental-loader",
)
_NODE_PRELOAD_PREFIXES = tuple(f"{flag}=" for flag in _NODE_PRELOAD_FLAGS)
_SHARED_TMP = "/private/tmp"
_SHARED_TMPS = (_SHARED_TMP, "/private/var/tmp")
_TRIAL_SECONDS = 10
_trial_passed = False
_CANNOT_START = 126


class SandboxUnavailable(RuntimeError):
    """The sandbox or the CLI program cannot start here; the message names the cause."""


def cli_of(program: str) -> str | None:
    """`claude` for a program named `claude`, `kiro` for `kiro-cli` and `kiro`, with or without a folder; else None."""
    name = Path(program).name
    if name == "claude":
        return "claude"
    if name in ("kiro-cli", "kiro"):
        return "kiro"
    return None


def _real_home(env: Mapping[str, str]) -> str:
    """The home that the rules protect: the part of `HOME` before a profile folder, else `REAL_HOME`, else `HOME`."""
    home = env.get("HOME") or str(Path.home())
    if _PROFILE_FOLDER in home:
        return home.split(_PROFILE_FOLDER, 1)[0]
    return env.get("REAL_HOME") or home


def _resolved(path: str | os.PathLike[str]) -> str:
    """The absolute path of `path` with every link followed, as the rules see it."""
    return str(Path(path).resolve())


def _claude_project(home: str, copy: str | os.PathLike[str]) -> str:
    """Where Claude keeps the sessions that work in `copy`: the path of `copy` with a dash for each character outside `A-Za-z0-9`."""
    name = re.sub(r"[^A-Za-z0-9]", "-", _resolved(copy))
    return f"{_resolved(home)}/.claude/projects/{name}"


def _own_tmp(private: str) -> str:
    """The temporary folder of the session that starts the review; `private` instead where all sessions share one."""
    own = _resolved(tempfile.gettempdir())
    return private if own == _SHARED_TMP else own


def _command(
    argv: Sequence[str], cli: str, home: str, copy: str | os.PathLike[str], tmp: str
) -> list[str]:
    """The `sandbox-exec` command line that starts `argv` under the rules with these parameters."""
    private = _resolved(tmp)
    return [
        SANDBOX_EXEC,
        f"-DCLI={cli}",
        f"-DHOME={_resolved(home)}",
        f"-DCOPY={_resolved(copy)}",
        f"-DTMP={private}",
        f"-DPROJECT={_claude_project(home, copy)}",
        f"-DOWN_TMP={_own_tmp(private)}",
        "-f",
        str(RULES),
        *argv,
    ]


def _trial_reason() -> str | None:
    """Why one short trial run of `sandbox-exec` fails, or None when it passes."""
    if not Path(SANDBOX_EXEC).exists():
        return f"{UNAVAILABLE}: {SANDBOX_EXEC} is missing"
    unused = str(Path(tempfile.gettempdir()) / "d3nexus-review-trial")
    command = _command(
        ["/usr/bin/true"], "kiro", _real_home(os.environ), unused, unused
    )
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=_TRIAL_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"{UNAVAILABLE}: {type(exc).__name__}"
    if done.returncode == 0:
        return None
    detail = done.stderr.strip()[:200] or f"exit code {done.returncode}"
    return f"{UNAVAILABLE}: {detail}"


def unavailable_reason() -> str | None:
    """Why the sandbox cannot start in this process, or None.

    A trial that passes is kept for the process. One that fails, for example by its time limit on a busy host,
    is asked again at the next call.
    """
    global _trial_passed
    if _trial_passed:
        return None
    reason = _trial_reason()
    _trial_passed = reason is None
    return reason


def _quote_node_option(token: str) -> str:
    """Format a `NODE_OPTIONS` token using Node-compatible double quotes when needed."""

    def _escape(value: str) -> str:
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'

    if not token:
        return '""'
    if not any(ch.isspace() or ch in ('"', "\\", "'") for ch in token):
        return token
    if token.startswith("-") and "=" in token:
        flag, value = token.split("=", 1)
        if flag and not any(ch.isspace() or ch in ('"', "\\", "'") for ch in flag):
            return f"{flag}={_escape(value)}"
    return _escape(token)


def _strip_node_preload_options(raw: str) -> str | None:
    """Remove preload/loader flags from `NODE_OPTIONS`; return None when empty or malformed."""
    try:
        tokens = shlex.split(raw)
    except ValueError:
        return None
    kept: list[str] = []
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok in _NODE_PRELOAD_FLAGS:
            idx += 2
            continue
        if tok.startswith(_NODE_PRELOAD_PREFIXES):
            idx += 1
            continue
        kept.append(tok)
        idx += 1
    return " ".join(_quote_node_option(tok) for tok in kept) if kept else None


def clean_environment(env: Mapping[str, str], cli: str) -> dict[str, str]:
    """`env` without `SSH_AUTH_SOCK`, secret-named variables, or `NODE_OPTIONS` preload flags.

    The login variables of `cli` stay, by their exact name. Safe `NODE_OPTIONS` flags stay.
    """
    login = LOGIN_VARIABLES.get(cli, ())
    cleaned: dict[str, str] = {}
    for name, value in env.items():
        if name not in login and (
            name.upper() == "SSH_AUTH_SOCK" or name.upper().endswith(_SECRET_ENDINGS)
        ):
            continue
        if name.upper() == "NODE_OPTIONS":
            sanitized = _strip_node_preload_options(value)
            if sanitized is not None:
                cleaned[name] = sanitized
            continue
        cleaned[name] = value
    return cleaned


@contextlib.contextmanager
def sandboxed(
    argv: Sequence[str], env: Mapping[str, str], *, copy: Path | None = None
) -> Iterator[tuple[list[str], dict[str, str]]]:
    """Yield the command and the environment that start `argv` under the rules; `copy` is the folder that may be written.

    A private temporary folder `d3nexus-review-*` exists while the caller holds the context, and it is removed
    afterwards, also after an error. `ValueError` for a program that is not covered, and for a `copy` that holds
    the home folder, which would open every place that the rules close, or that is or holds a shared temporary
    folder; `SandboxUnavailable` when the sandbox or the program is missing, or the private folder cannot be made.
    """
    cli = cli_of(argv[0]) if argv else None
    if cli is None:
        raise ValueError(f"not a reviewer CLI: {argv[0] if argv else ''}")
    reason = unavailable_reason()
    if reason:
        raise SandboxUnavailable(reason)
    if shutil.which(argv[0], path=env.get("PATH")) is None:
        raise SandboxUnavailable(f"CLI binary '{argv[0]}' not found on PATH")
    home = _real_home(env)
    if copy is not None and Path(_resolved(home)).is_relative_to(_resolved(copy)):
        raise ValueError(f"the copy {copy} holds the home folder")
    for shared in _SHARED_TMPS:
        if copy is not None and Path(_resolved(shared)).is_relative_to(_resolved(copy)):
            raise ValueError(
                f"the copy {copy} is or holds the shared temporary folder {shared}"
            )
    try:
        private = _resolved(tempfile.mkdtemp(prefix="d3nexus-review-"))
    except OSError as exc:
        raise SandboxUnavailable(f"{UNAVAILABLE}: {type(exc).__name__}") from exc
    try:
        environment = {
            **clean_environment(env, cli),
            "HOME": home,
            "TMPDIR": private,
            "CLAUDE_CODE_TMPDIR": private,
            "TMPPREFIX": f"{private}/zsh",
            "KIRO_HOME": f"{private}/kiro",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
        }
        yield _command(argv, cli, home, copy or private, private), environment
    finally:
        shutil.rmtree(private, ignore_errors=True)


def record(cli: str, env: Mapping[str, str]) -> str:
    """The text for the `Sandbox` line of a review record: the sandbox and the logins that it leaves open."""
    if cli not in COVERED:
        return "provider limits"
    opened = ["login keychain"] if cli == "claude" else []
    opened += [name for name in LOGIN_VARIABLES[cli] if env.get(name)]
    return f"sandbox-exec; open: {', '.join(opened)}" if opened else "sandbox-exec"


def is_secret_name(name: str) -> bool:
    """True when `name` is the name of a file that holds a project secret; example files are not."""
    lowered = name.lower()
    return lowered not in EXAMPLE_NAMES and any(
        fnmatch.fnmatchcase(lowered, pattern) for pattern in SECRET_NAMES
    )


def _tracked(copy: Path) -> set[str]:
    """The paths that git tracks in `copy`, relative to it; a failing `git` raises `CalledProcessError`."""
    env = {
        name: value for name, value in os.environ.items() if not name.startswith("GIT_")
    }
    listing = subprocess.run(
        ["git", "-C", str(copy), "ls-files", "-z"],
        capture_output=True,
        check=True,
        env=env,
    ).stdout
    return {os.fsdecode(name) for name in listing.split(b"\0") if name}


def _raise(error: OSError) -> None:
    """Let a folder that cannot be read stop the walk instead of being skipped."""
    raise error


def remove_secrets(copy: Path) -> int:
    """Remove each untracked file, link and folder of `copy` with a secret name, and return how many were removed.

    A folder counts as one entry. A folder that holds a tracked file stays, and its untracked secret files go. A link
    is removed itself and never followed. `.git` is not entered. `OSError` and `CalledProcessError` reach the caller.
    """
    tracked = _tracked(copy)
    holders = {
        str(parent) for name in tracked for parent in PurePosixPath(name).parents
    }
    removed = 0
    for folder, dirs, files in os.walk(copy, onerror=_raise):
        if ".git" in dirs:
            dirs.remove(".git")
        for name in [*dirs, *files]:
            path = Path(folder) / name
            relative = path.relative_to(copy).as_posix()
            if not is_secret_name(name) or relative in tracked:
                continue
            is_folder = path.is_dir() and not path.is_symlink()
            if is_folder and relative in holders:
                continue
            if is_folder:
                shutil.rmtree(path)
            else:
                path.unlink()
            if name in dirs:
                dirs.remove(name)
            removed += 1
    return removed


def printed_command(argv: Sequence[str], mode: str) -> list[str]:
    """The command to print for `argv`: a read-only Kiro starts through this file, every other command is unchanged."""
    if mode == "read-only" and argv and cli_of(argv[0]) == "kiro":
        return ["python3", str(Path(__file__).resolve()), "--", *argv]
    return list(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command after `--` under the rules and return its exit code, or 126 when it cannot start."""
    args = list(sys.argv[1:] if argv is None else argv)
    cut = args.index("--") if "--" in args else len(args)
    parser = argparse.ArgumentParser(
        prog="reviewer_sandbox.py",
        description="Run a reviewer CLI under sandbox-exec. No option turns the sandbox off.",
        usage="%(prog)s [--copy FOLDER] -- COMMAND [ARG ...]",
    )
    parser.add_argument(
        "--copy", type=Path, help="the folder that the command may write"
    )
    options = parser.parse_args(args[:cut])
    command = args[cut + 1 :]
    if not command:
        parser.error("a command must follow `--`")
    try:
        with sandboxed(command, dict(os.environ), copy=options.copy) as (
            line,
            environment,
        ):
            code = subprocess.run(line, env=environment, check=False).returncode
    except (SandboxUnavailable, ValueError, OSError) as exc:
        print(f"reviewer_sandbox: {exc}", file=sys.stderr)
        return _CANNOT_START
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main())
