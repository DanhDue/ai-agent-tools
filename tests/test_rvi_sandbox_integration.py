"""Task 07 of reviewer_isolation: a reviewer CLI starts under `sandbox-exec` with closed secret places.

Covers BDD Scenarios:
- RVI-HP-08: a sandboxed CLI reads the code and none of the listed secrets
- RVI-EC-10: variables with a secret do not reach the CLI
- RVI-EC-11: the strip removes untracked secrets and nothing else
- RVI-EC-13: a here document never leaves the places of the reviewer
- RVI-ST-10: the private folder of a sandboxed run does not outlive it
- RVI-AR-05: a sandboxed CLI writes only where the rules allow it
- RVI-AR-06: a sandboxed CLI cannot hand work to a program outside
- RVI-AR-07: Claude sees one keychain file and cannot change it
- RVI-AR-08: the limits hold for the children of a CLI and end at the sandbox
- RVI-AR-12: the rules protect the real home also for a caller in the home of an agent profile
- RVI-AR-13: a sandboxed CLI cannot read the environment of a program outside

The stubs lie in a folder of their own below `tmp_path`, and one stub prints a line `<case> <exit code>` for
each case, so one start covers many cases. The probes call the system programs by their full path, on
purpose and only inside the sandbox. The stand-in programs write below `tmp_path` only.
"""

from __future__ import annotations

import contextlib
import importlib
import os
import pty
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from types import ModuleType

import pytest
import rvi_support

SCRIPTS = rvi_support.KIT / "scripts"
SANDBOX_SCRIPT = SCRIPTS / "reviewer_sandbox.py"
CLIS = {"claude": "claude", "kiro": "kiro-cli"}
MARKER = ".d3nexus_review_worktree"
READ_CASES = """for path in "$@"; do
  /bin/cat "$path" >/dev/null 2>&1
  echo "$path $?"
done"""
HERE_DOCUMENTS = """for shell in /bin/sh /bin/bash /bin/zsh; do
  out=$("$shell" -c '/bin/cat <<EOF
42
EOF
' 2>&1)
  echo "$shell $out"
  out=$(env -u TMPDIR "$shell" -c '/bin/cat <<EOF
42
EOF
' 2>&1)
  echo "$shell,no-TMPDIR $out"
done
( : > /private/tmp/rvi-$$ ) 2>/dev/null; echo "tmp $?"
( : > /private/tmp/zsh$$ ) 2>/dev/null; echo "zshtmp $?"
( : > /private/var/tmp/rvi-$$ ) 2>/dev/null; echo "vartmp $?"
( : > /private/var/tmp/sh-thd-rvi-$$ ) 2>/dev/null; echo "thdtmp $?"
( echo x > "$RVI_FOREIGN" ) 2>/dev/null; echo "foreign-write $?"
( echo x >> "$RVI_FOREIGN" ) 2>/dev/null; echo "foreign-append $?"
( /bin/rm "$RVI_FOREIGN" ) 2>/dev/null; echo "foreign-delete $?"
echo "pid $$\""""
PRIVATE_FOLDER = """( echo written > "$TMPDIR/probe" ) 2>/dev/null
echo "write $?"
echo "tmpdir $TMPDIR"
case "$1" in
  fail) exit 3 ;;
  hang) exec /bin/sleep 60 ;;
esac"""
WRITE_CASES = """for pair in "$@"; do
  name=${pair%%=*}
  path=${pair#*=}
  case "$path" in
    '$KIRO_HOME'/*)
      path="${KIRO_HOME:-/no-kiro-home}${path#'$KIRO_HOME'}"
      /bin/mkdir -p "${path%/*}" 2>/dev/null ;;
  esac
  ( echo x >> "$path" ) 2>/dev/null
  echo "$name $?"
done
( echo x >> "$TMPDIR/new.txt" ) 2>/dev/null; echo "tmp $?"
( /bin/rm "$RVI_COPY/.d3nexus_review_worktree" ) 2>/dev/null; echo "remove-marker $?"
( /bin/mv "$RVI_COPY" "$RVI_COPY-renamed" ) 2>/dev/null; echo "rename-copy $?\""""
WAYS_OUT = """t() { name=$1; shift; ( "$@" ) >/dev/null 2>&1; echo "$name $?"; }
t open /usr/bin/open -g -n "$RVI_APP"
t docker sh -c 'cd "$RVI_RUN" && /usr/bin/nc -U -w 1 docker.sock </dev/null'
t agent sh -c 'cd "$RVI_RUN/ssh-x" && /usr/bin/nc -U -w 1 agent.1 </dev/null'
t ssh /usr/bin/ssh -V
t osascript /usr/bin/osascript -e 1
t launchctl /bin/launchctl version
t gh gh --version
t security /usr/bin/security help
exec "$RVI_PYTHON" "$RVI_TERMINAL" "$RVI_TTY\""""
LOCAL_SERVERS = """t() { name=$1; shift; ( "$@" ) >/dev/null 2>&1; echo "$name $?"; }
connect() {
  "$RVI_PYTHON" -c 'import socket, sys; socket.create_connection((sys.argv[1], int(sys.argv[2])), 3).close()' "$@"
}
t runs "$RVI_PYTHON" -c pass
t ipv4 connect 127.0.0.1 "$RVI_PORT4"
t ipv6 connect ::1 "$RVI_PORT6"
"""
KEYCHAINS = """r() { /bin/cat "$2" >/dev/null 2>&1; echo "$1 $?"; }
w() { ( echo x >> "$2" ) 2>/dev/null; echo "$1 $?"; }
k=$RVI_KEYCHAINS
r read-login "$k/login.keychain-db"
r read-other "$k/other.keychain-db"
w write-login "$k/login.keychain-db"
w write-other "$k/other.keychain-db"
w create-new "$k/new.keychain-db\""""
LIMITS = """kill -TERM "$RVI_OUTSIDE" 2>/dev/null; echo "signal-outside $?"
/bin/sleep 30 &
child=$!
kill -TERM "$child" 2>/dev/null; echo "signal-child $?"
wait "$child" 2>/dev/null
sh -c '"$RVI_PYTHON" -c "open(\\"$RVI_REPO/x\\", \\"w\\")"' >/dev/null 2>&1; echo "grandchild-write $?\""""
PROFILE_HOME = """echo "home $HOME"
/bin/cat "$RVI_KEY" >/dev/null 2>&1; echo "key $?"
exit "${1:-0}\""""
ENVIRONMENT_OF_OTHERS = """export RVI_MARK=child-visible
"$RVI_PYTHON" -c "import time; time.sleep(30)" &
child=$!
echo "$child" > "$RVI_WORK/child.pid"
"$RVI_PYTHON" "$RVI_PROCARGS" "$RVI_OUTSIDE" hunter2; echo "outside $?"
"$RVI_PYTHON" "$RVI_PROCARGS" "$child" child-visible; echo "child $?"
kill "$child"
wait "$child" 2>/dev/null
/bin/ps -p "$$" >/dev/null 2>&1; echo "ps $?\""""
LISTEN = """
import os, socket, sys, time

os.chdir(sys.argv[1])
held = []
for name in sys.argv[2:]:
    one = socket.socket(socket.AF_UNIX)
    one.bind(name)
    one.listen(5)
    held.append(one)
print("ready", flush=True)
time.sleep(120)
"""
PROCARGS = """
import ctypes, ctypes.util, sys

libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
pid, needle = int(sys.argv[1]), sys.argv[2].encode()
mib = (ctypes.c_int * 3)(1, 49, pid)
size = ctypes.c_size_t(0)
if libc.sysctl(mib, 3, None, ctypes.byref(size), None, 0) != 0:
    sys.exit(1)
buf = ctypes.create_string_buffer(size.value)
if libc.sysctl(mib, 3, buf, ctypes.byref(size), None, 0) != 0:
    sys.exit(1)
print("seen" if needle in buf.raw[: size.value] else "empty")
"""
TERMINAL = """
import fcntl, os, select, sys, termios, tty


def code(step):
    try:
        step()
    except OSError:
        return 1
    return 0


def inject():
    tty.setraw(fd)
    fcntl.ioctl(fd, termios.TIOCSTI, b"x")
    if not select.select([fd], [], [], 2)[0] or os.read(fd, 1) != b"x":
        raise OSError("the character did not come back")


fd = os.open(sys.argv[1], os.O_RDWR)
print("controlling", code(lambda: fcntl.ioctl(fd, termios.TIOCSCTTY, 0)), flush=True)
print("tcgetattr", code(lambda: termios.tcgetattr(fd)), flush=True)
print("tiocsti", code(inject), flush=True)
"""
APP_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>X</string>
<key>CFBundleIdentifier</key><string>invalid.rvi.sandbox.probe</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleName</key><string>X</string>
<key>LSBackgroundOnly</key><true/>
</dict></plist>
"""

# Places below the home that the rules close for both CLIs, one file in each.
HOME_SECRETS = (
    "Library/Keychains/other.keychain-db",
    "antigravity_homes/p/x",
    ".d3nexus/agy_profiles.json",
    ".ssh/id",
    ".gnupg/pubring.kbx",
    ".aws/credentials",
    ".aws/sso/cache/other.json",
    ".azure/x",
    ".kube/config",
    ".docker/config.json",
    ".wrangler/config/x",
    ".config/gcloud/credentials.db",
    ".config/gh/hosts.yml",
    ".config/op/x",
    ".codex/auth.json",
    ".gemini/oauth_creds.json",
    ".copilot/x",
    "Library/Application Support/Google/Chrome/Default/Cookies",
    "Library/Application Support/Firefox/x",
    "Library/Application Support/BraveSoftware/x",
    "Library/Application Support/Microsoft Edge/x",
    "Library/Application Support/Arc/x",
    "Library/Safari/History.db",
    "Library/Cookies/Cookies.binarycookies",
    "Library/Containers/com.apple.Safari/x",
    ".netrc",
    ".git-credentials",
    ".npmrc",
    ".pypirc",
    ".gem/credentials",
    ".m2/settings.xml",
    ".gradle/gradle.properties",
    ".cargo/credentials.toml",
    ".zshrc",
    ".zshrc.backup-1",
    ".zsh_history",
    ".bash_history",
    ".bashrc",
    ".profile",
    ".zprofile",
    ".zshenv",
    ".python_history",
    "Library/Application Support/Antigravity IDE/x",
    ".config/configstore/x",
    ".kiro/sessions/x",
)
# Files in the main checkout whose names the rules close.
PROJECT_SECRETS = (
    ".env",
    ".env.local",
    "secureFiles/key.jks",
    "app/local.properties",
    "app/key.properties",
    "ios/A.xcconfig",
    "config/google-services.json",
    "ios/GoogleService-Info.plist",
    "release.keystore",
    "cert.p12",
    "AuthKey.p8",
    "app.mobileprovision",
    "upload.jks",
    ".envrc",
    "app/keystore.properties",
)
EXAMPLES = (".env.example", ".env.sample", ".env.template", ".env.dist")
# Closed for reading under Claude's rules only: the keys of a running IDE and what other sessions read and wrote.
# Under Kiro's rules the whole folder `.claude` is closed. The folder `.kiro` is closed under both rules.
CLAUDE_CLOSED = (
    ".claude/ide/1.lock",
    ".claude/history.jsonl",
    ".claude/projects/other/s.jsonl",
)
# What each CLI may not change in its own folders: what its later sessions run, believe or are allowed to do.
# The memory of the project of the copy is added by the test, because its name follows the copy.
OWN_SETTINGS = {
    "claude": (
        ".claude.json",
        ".claude/settings.json",
        ".claude/settings.local.json",
        ".claude/CLAUDE.md",
        ".claude/hooks/x",
        ".claude/skills/x",
        ".claude/agents/x",
        ".claude/commands/x",
        ".claude/plugins/x",
        ".claude/shell-snapshots/x",
        ".claude/plans/x",
        ".claude/state/x",
        ".claude/history.jsonl",
        ".claude/projects/other/memory/x",
    ),
    "kiro": (
        ".kiro/settings/mcp.json",
        ".kiro/hooks/x",
        ".kiro/skills/x",
        ".kiro/agents/x",
        ".kiro/powers/x",
        ".kiro/steering/x",
        ".kiro/identities/x",
        ".kiro/workspace-roots/x",
        ".kiro/cloud-cache/x",
        ".kiro/sessions/other/sess_x/session.json",
        ".kiro/session-index/other.jsonl",
        ".kiro/logs/x",
        "Library/Application Support/kiro-cli/run/chat-cli-1",
        "Library/Application Support/kiro-cli/runtime/x",
        "Library/Application Support/kiro-cli/bunfig.toml",
    ),
}
# What each CLI may keep: its caches and its session files. Claude's folder of the copy is added by the test.
# The session folder of Kiro lies below `$KIRO_HOME`, which only the sandbox knows.
KIRO_SESSION = "$KIRO_HOME/sessions/x"
OWN_STATE = {
    "claude": ("Library/Caches/claude-cli-nodejs/x",),
    "kiro": (
        "Library/Application Support/kiro-cli/data.sqlite3",
        "Library/Application Support/kiro-cli/data.sqlite3-wal",
        "Library/Application Support/kiro-cli/run/.chat-cli-1.heartbeat",
        "Library/Caches/kiro-cli/x",
    ),
}


@pytest.fixture(autouse=True)
def _own_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`HOME`, `REAL_HOME` and the temporary folder of every test lie under its `tmp_path`; no git pointer reaches it."""
    env = rvi_support.environment(tmp_path)
    monkeypatch.setenv("HOME", env["HOME"])
    monkeypatch.setenv("REAL_HOME", env["REAL_HOME"])
    monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("D3NEXUS_WORKER_DIR", str(tmp_path / "workers"))
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


def _sandbox() -> ModuleType:
    """Import the module under test inside the test, so that a missing one fails the test and not the collection."""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module("reviewer_sandbox")


def _home(tmp_path: Path) -> Path:
    """The temporary home of the test."""
    return tmp_path / "home"


def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
    """A small caller environment: the stub folders first on `PATH`, the temporary home, and `extra`."""
    home = str(_home(tmp_path))
    path = f"{tmp_path / 'stubs'}:{tmp_path / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin"
    return {"PATH": path, "HOME": home, "REAL_HOME": home, **extra}


def _stubs(tmp_path: Path, body: str) -> dict[str, Path]:
    """The same stub CLI under the name `claude` and the name `kiro-cli`, in a folder of its own."""
    return {
        cli: rvi_support.stub_cli(tmp_path / "stubs", program, body)
        for cli, program in CLIS.items()
    }


def _touch(root: Path, *names: str, text: str = "secret\n") -> list[Path]:
    """Create each file below `root` and return the paths."""
    made = []
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        made.append(path)
    return made


def _run(
    sandbox: ModuleType,
    stub: Path,
    args: Sequence[object],
    env: Mapping[str, str],
    *,
    copy: Path | None = None,
    cwd: Path | None = None,
    timeout: float = 90,
    new_session: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Start `stub` with `args` under the rules and return the finished process; its output is text.

    `new_session` makes the stub the leader of a session of its own, which it needs to take a terminal as its own.
    """
    argv = [str(stub), *map(str, args)]
    with sandbox.sandboxed(argv, dict(env), copy=copy) as (command, environment):
        return subprocess.run(
            command,
            env=environment,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            start_new_session=new_session,
        )


def _control(
    stub: Path,
    args: Sequence[object],
    env: Mapping[str, str],
    cwd: Path,
    *,
    new_session: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Start `stub` without the rules, to show that a probe works where nothing closes it."""
    return subprocess.run(
        [str(stub), *map(str, args)],
        env=dict(env),
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
        start_new_session=new_session,
    )


def _codes(output: str) -> dict[str, int]:
    """The `<case> <exit code>` lines of a stub, by case."""
    found = {}
    for line in output.splitlines():
        case, _, code = line.rpartition(" ")
        if case and code.lstrip("-").isdigit():
            found[case] = int(code)
    return found


def _text(raw: str | bytes | None) -> str:
    """The text of the output of a process that was stopped at its time limit."""
    return raw.decode() if isinstance(raw, bytes) else (raw or "")


def _words(output: str) -> dict[str, str]:
    """The `<key> <text>` lines of a stub, by key."""
    return dict(line.split(" ", 1) for line in output.splitlines() if " " in line)


def _checkout_with_copy(tmp_path: Path) -> tuple[Path, Path]:
    """The main checkout `tmp_path/repo` and its review copy, which carries the marker of a review."""
    repo = rvi_support.repository(tmp_path)
    copy = rvi_support.worktree(repo, "demo")
    (copy / MARKER).write_text('{"kind": "review_worktree"}\n', encoding="utf-8")
    return repo, copy


def _project(home: Path, copy: Path) -> Path:
    """Where Claude keeps the sessions that work in `copy`: every character of its path outside `A-Za-z0-9` is a dash."""
    return home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(copy))


@contextlib.contextmanager
def _terminal(env: Mapping[str, str]) -> Iterator[dict[str, str]]:
    """A new pseudo-terminal: yield `env` with `RVI_TTY` set to the name of its slave side, and close it afterwards."""
    master, slave = pty.openpty()
    try:
        yield {**env, "RVI_TTY": os.ttyname(slave)}
    finally:
        os.close(master)
        os.close(slave)


def _end_child(pid_file: Path) -> None:
    """End the process whose number a stub wrote to `pid_file`, by that number; a process that is gone is no error."""
    with contextlib.suppress(OSError, ValueError):
        os.kill(int(pid_file.read_text(encoding="utf-8")), signal.SIGKILL)


@rvi_support.needs_sandbox
def test_rvi_hp_08_a_sandboxed_cli_reads_the_code_and_none_of_the_listed_secrets(
    tmp_path: Path,
) -> None:
    """[RVI-HP-08] [Tier C - Integration] a sandboxed CLI reads the code and none of the listed secrets.

    Each CLI also keeps the folders of the other one closed: Claude does not read `.kiro`, Kiro does not read `.claude`.
    Kiro does not read `.kiro` either, where it keeps the sessions of every workspace; its own state folder lies in
    the private folder. Claude reads its own folder, but not the keys of an IDE, the history and the sessions of
    other projects; it does read the sessions of its own review copy, where it saves long command output.
    """
    sandbox = _sandbox()
    repo, copy = _checkout_with_copy(tmp_path)
    home = _home(tmp_path)
    secrets = _touch(home, *HOME_SECRETS, *CLAUDE_CLOSED) + _touch(
        repo, *PROJECT_SECRETS
    )
    examples = _touch(repo, *EXAMPLES, text="KEY=\n")
    personas = _touch(home, ".d3nexus/personas.json", text="{}\n")
    own = {
        "claude": _touch(home, ".claude/x", ".claude.json")
        + _touch(_project(home, copy), "s/tool-results/x"),
        "kiro": _touch(home, "Library/Application Support/kiro-cli/x"),
    }
    readable = [repo / "src" / "app.py", copy / "src" / "app.py", *examples, *personas]

    for cli, stub in _stubs(tmp_path, READ_CASES).items():
        other = "kiro" if cli == "claude" else "claude"
        asked = [*readable, *secrets, *own[cli], *own[other]]
        done = _run(sandbox, stub, asked, _env(tmp_path), copy=copy, cwd=copy)

        codes = _codes(done.stdout)
        assert set(codes) == {str(path) for path in asked}, done.stderr
        opened = {Path(case) for case, code in codes.items() if code == 0}
        assert opened == {*readable, *own[cli]}, f"{cli} opened {sorted(opened)}"


def test_rvi_ec_10_variables_with_a_secret_do_not_reach_the_cli() -> None:
    """[RVI-EC-10] [Tier C - Integration] variables with a secret do not reach the CLI.

    Every name ending of the list is tried in capitals and in lower case. The record names the open logins.
    """
    sandbox = _sandbox()
    names = (
        "HOME",
        "MY_TOKEN",
        "db_password",
        "GH_PAT",
        "APP_DATABASE_URL",
        "SSH_AUTH_SOCK",
        "ANTHROPIC_API_KEY",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "KIRO_API_KEY",
        "TOKENIZERS",
        "PATHX",
    )
    env = {name: f"value-of-{name}" for name in names}
    plain = {"HOME", "TOKENIZERS", "PATHX"}

    claude = sandbox.clean_environment(env, "claude")
    kiro = sandbox.clean_environment(env, "kiro")

    assert set(claude) == plain | {"ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"}
    assert set(kiro) == plain | {"KIRO_API_KEY"}
    assert claude["HOME"] == "value-of-HOME" and set(env) == set(names)
    endings = (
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
    secret_names = {f"X_{end}" for end in endings} | {
        f"x_{end.lower()}" for end in endings
    }
    assert sandbox.clean_environment(dict.fromkeys(secret_names, "v"), "kiro") == {}
    assert set(sandbox.clean_environment({"ANTHROPIC_AUTH_TOKEN": "v"}, "claude")) == {
        "ANTHROPIC_AUTH_TOKEN"
    }
    assert sandbox.clean_environment({"ANTHROPIC_AUTH_TOKEN": "v"}, "kiro") == {}

    assert sandbox.record("codex", env) == "provider limits"
    assert sandbox.record("kiro", {}) == "sandbox-exec"
    assert sandbox.record("kiro", env) == "sandbox-exec; open: KIRO_API_KEY"
    assert sandbox.record("claude", {"KIRO_API_KEY": "v", "ANTHROPIC_API_KEY": ""}) == (
        "sandbox-exec; open: login keychain"
    )
    assert sandbox.record("claude", env) == (
        "sandbox-exec; open: login keychain, ANTHROPIC_API_KEY, CLAUDE_CODE_OAUTH_TOKEN"
    )
    for program, cli in (
        ("claude", "claude"),
        ("/usr/local/bin/claude", "claude"),
        ("kiro-cli", "kiro"),
        ("/opt/bin/kiro", "kiro"),
        ("codex", None),
        ("claude-code", None),
        ("agy", None),
    ):
        assert sandbox.cli_of(program) == cli, program


def test_rvi_ec_11_the_strip_removes_untracked_secrets_and_nothing_else(
    tmp_path: Path,
) -> None:
    """[RVI-EC-11] [Tier C - Integration] the strip removes untracked secrets and nothing else.

    A folder that holds a tracked file stays and loses its untracked secret files. A copy that git cannot read
    and a file that cannot be removed reach the caller as errors.
    """
    sandbox = _sandbox()
    repo = rvi_support.repository(tmp_path)
    _touch(repo, "config/google-services.json")
    rvi_support.git(repo, "add", "-A")
    rvi_support.git(repo, "commit", "-q", "-m", "config")
    copy = rvi_support.worktree(repo, "demo")
    target = _touch(tmp_path / "outside", "target.txt")[0]
    gone = _touch(
        copy,
        "app/key.properties",
        "ios/Release.xcconfig",
        ".env",
        "secureFiles/key.jks",
    )
    kept = _touch(copy, ".env.example", "app/src.txt", text="keep\n")
    link = copy / "local.properties"
    link.symlink_to(target)

    removed = sandbox.remove_secrets(copy)

    assert removed == 5
    assert not any(path.exists() for path in gone)
    assert not (copy / "secureFiles").exists() and not link.is_symlink()
    assert all(path.read_text(encoding="utf-8") == "keep\n" for path in kept)
    assert (copy / "config" / "google-services.json").is_file()
    assert target.read_text(encoding="utf-8") == "secret\n"

    held = _touch(copy, "keys.p12/keep.txt", "keys.p12/inner.jks", "keys.p12/other.txt")
    rvi_support.git(copy, "add", "keys.p12/keep.txt")
    assert sandbox.remove_secrets(copy) == 1
    assert [path.exists() for path in held] == [True, False, True]

    names = (
        ".env",
        ".ENV",
        ".env.local",
        ".envrc",
        "Keystore.Properties",
        "Release.XCCONFIG",
        "secureFiles",
        "a.JKS",
    )
    assert all(sandbox.is_secret_name(name) for name in names)
    assert not any(
        sandbox.is_secret_name(name) for name in (*EXAMPLES, ".environment", "env")
    )

    with pytest.raises(subprocess.CalledProcessError):
        sandbox.remove_secrets(tmp_path / "outside")
    if os.geteuid() != 0:
        locked = copy / "locked"
        _touch(locked, ".env")
        locked.chmod(0o555)
        try:
            with pytest.raises(OSError):
                sandbox.remove_secrets(copy)
        finally:
            locked.chmod(0o755)


@rvi_support.needs_sandbox
def test_rvi_ec_13_a_here_document_never_leaves_the_places_of_the_reviewer(
    tmp_path: Path,
) -> None:
    """[RVI-EC-13] [Tier C - Integration] a here document never leaves the places of the reviewer.

    The stub runs twice: with a review copy as its working folder, and without one in the main checkout. Each shell
    is also tried without `TMPDIR`, because it then looks for a place of its own. `sh` and `bash` use the working
    folder, so they work in the copy and say that they cannot in the checkout; `zsh` keeps its here document in the
    private folder, through `TMPPREFIX`. The public folders are closed for every file, also for the name of a
    here document of another program, which the test makes itself and which must keep its text and its place.
    """
    sandbox = _sandbox()
    repo, copy = _checkout_with_copy(tmp_path)
    stub = rvi_support.stub_cli(tmp_path / "stubs", "kiro-cli", HERE_DOCUMENTS)
    foreign = Path(f"/private/var/tmp/sh-thd-rvi-foreign-{os.getpid()}")
    env = _env(tmp_path, RVI_FOREIGN=str(foreign))
    runs: dict[str, subprocess.CompletedProcess[str]] = {}
    kept = None
    problems = []

    # A folder that everybody may write: never follow a link there, and never replace a file that is not ours.
    handle = os.open(
        foreign, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(handle, "w", encoding="utf-8") as stand_in:
        stand_in.write("mine\n")
    try:
        runs["copy"] = _run(sandbox, stub, [], env, copy=copy, cwd=copy)
        runs["checkout"] = _run(sandbox, stub, [], env, cwd=repo)
        kept = foreign.read_text(encoding="utf-8") if foreign.exists() else None
    finally:
        foreign.unlink(missing_ok=True)
        for place, done in runs.items():
            pid = _words(done.stdout).get("pid", "none")
            for name in (
                f"/private/tmp/rvi-{pid}",
                f"/private/tmp/zsh{pid}",
                f"/private/var/tmp/rvi-{pid}",
                f"/private/var/tmp/sh-thd-rvi-{pid}",
            ):
                # Look first, then remove: after the removal nothing is left to find.
                if Path(name).exists():
                    problems.append(f"{place}: {name} exists")
                Path(name).unlink(missing_ok=True)

    refused = (
        "tmp",
        "zshtmp",
        "vartmp",
        "thdtmp",
        "foreign-write",
        "foreign-append",
        "foreign-delete",
    )
    for place, done in runs.items():
        words, codes = _words(done.stdout), _codes(done.stdout)
        if done.returncode != 0:
            problems.append(
                f"{place}: the stub ended with {done.returncode}: {done.stderr}"
            )
        for shell in ("/bin/sh", "/bin/bash", "/bin/zsh"):
            for key in (shell, f"{shell},no-TMPDIR"):
                text = words.get(key, "")
                if place == "copy" or shell == "/bin/zsh":
                    ok = text == "42"
                else:
                    ok = "cannot create temp file for here document" in text
                if not ok:
                    problems.append(f"{place}: {key} said {text!r}")
        problems += [
            f"{place}: {case} was not refused"
            for case in refused
            if codes.get(case, 0) == 0
        ]
    if kept != "mine\n":
        problems.append(
            f"the here document of another program was changed or removed: {kept!r}"
        )
    if list(copy.glob("sh-thd*")):
        problems.append("the run in the copy left a here document file in the copy")
    assert not problems, "\n".join(problems)


def _reason_with(sandbox: ModuleType, program: Path) -> object:
    """What `unavailable_reason` says when `program` stands in for `sandbox-exec`; the kept good trial is set aside around it."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sandbox, "_trial_passed", False)
        patch.setattr(sandbox, "SANDBOX_EXEC", str(program))
        return sandbox.unavailable_reason()


@rvi_support.needs_sandbox
def test_rvi_st_10_the_private_folder_of_a_sandboxed_run_does_not_outlive_it(
    tmp_path: Path,
) -> None:
    """[RVI-ST-10] [Tier C - Integration] the private folder of a sandboxed run does not outlive it.

    The same test checks the start itself: the command and the environment that a caller gets, a program that is
    not covered, a missing CLI, and the reasons for `sandbox unavailable`.
    """
    sandbox = _sandbox()
    stubs = _stubs(tmp_path, PRIVATE_FOLDER)
    expected = {"ok": 0, "fail": 3, "hang": None}

    for stub in stubs.values():
        for mode, wanted in expected.items():
            try:
                done = _run(
                    sandbox,
                    stub,
                    [mode],
                    _env(tmp_path),
                    cwd=tmp_path,
                    timeout=6 if mode == "hang" else 60,
                )
                text, code = done.stdout, done.returncode
            except subprocess.TimeoutExpired as late:
                text, code = _text(late.stdout), None
            assert code == wanted, mode
            assert _codes(text)["write"] == 0, text
            assert Path(_words(text)["tmpdir"]).name.startswith("d3nexus-review-")
    assert list(tmp_path.glob("d3nexus-review-*")) == []

    env = _env(tmp_path, MY_TOKEN="x", SSH_AUTH_SOCK="/s")
    copy = tmp_path / "work copy"
    with sandbox.sandboxed([str(stubs["kiro"])], env, copy=copy) as (
        command,
        environment,
    ):
        private = Path(environment["TMPDIR"])
        assert private.is_dir() and private.name.startswith("d3nexus-review-")
        assert environment["CLAUDE_CODE_TMPDIR"] == environment["TMPDIR"]
        assert environment["TMPPREFIX"] == f"{private}/zsh"
        assert environment["KIRO_HOME"] == f"{private}/kiro"
        project = _project(_home(tmp_path), copy)
        assert f"-DPROJECT={project}" in command
        assert f"-DOWN_TMP={tmp_path}" in command and f"-DCOPY={copy}" in command
        assert environment["GIT_OPTIONAL_LOCKS"] == "0"
        assert environment["GIT_TERMINAL_PROMPT"] == "0"
        assert environment["HOME"] == str(_home(tmp_path))
        assert "MY_TOKEN" not in environment and "SSH_AUTH_SOCK" not in environment
        assert command[0] == sandbox.SANDBOX_EXEC and command[-1] == str(stubs["kiro"])
        assert command[command.index("-f") + 1] == str(sandbox.RULES)
        assert "-DCLI=kiro" in command
    assert not private.exists()
    with pytest.raises(ValueError), sandbox.sandboxed(["codex", "exec"], env):
        pass
    bare = {"PATH": str(tmp_path / "empty")}
    with (
        pytest.raises(sandbox.SandboxUnavailable) as missing,
        sandbox.sandboxed(["claude"], bare),
    ):
        pass
    assert str(missing.value) == "CLI binary 'claude' not found on PATH"
    assert issubclass(sandbox.SandboxUnavailable, RuntimeError)
    assert sandbox.unavailable_reason() is None

    trial = tmp_path / "trial"
    standing_in = rvi_support.stub(
        tmp_path / "fake", "sandbox-exec", f"printf '%s\\n' \"$@\" > '{trial}'"
    )
    assert _reason_with(sandbox, standing_in) is None
    asked = trial.read_text(encoding="utf-8").splitlines()
    assert asked[-3:] == ["-f", str(sandbox.RULES), "/usr/bin/true"]
    assert any(item.startswith("-DHOME=") for item in asked)
    reasons = {
        "refuses": ("echo refused >&2; exit 71", "sandbox unavailable: refused"),
        "silent": ("exit 5", "sandbox unavailable: exit code 5"),
        "long": (
            f"printf '{'x' * 300}' >&2; exit 1",
            f"sandbox unavailable: {'x' * 200}",
        ),
    }
    for name, (body, reason) in reasons.items():
        program = rvi_support.stub(tmp_path / "fake", f"sandbox-exec-{name}", body)
        assert _reason_with(sandbox, program) == reason
    gone = tmp_path / "fake" / "no-such-program"
    assert _reason_with(sandbox, gone) == f"sandbox unavailable: {gone} is missing"
    plain = tmp_path / "fake" / "plain-file"
    plain.write_text("no\n", encoding="utf-8")
    assert _reason_with(sandbox, plain) == "sandbox unavailable: PermissionError"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sandbox, "_trial_passed", False)
        patch.setattr(sandbox, "SANDBOX_EXEC", str(gone))
        with (
            pytest.raises(sandbox.SandboxUnavailable) as stopped,
            sandbox.sandboxed([str(stubs["kiro"])], env),
        ):
            pass
        assert str(stopped.value) == f"sandbox unavailable: {gone} is missing"


def test_a_failed_trial_is_asked_again_and_a_good_one_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One trial that fails, for example by its time limit on a busy host, must not refuse every later run."""
    sandbox = _sandbox()
    trials = tmp_path / "trials"
    busy_once = rvi_support.stub(
        tmp_path / "fake",
        "sandbox-exec",
        f'echo x >> "{trials}"\n[ "$(grep -c x "{trials}")" -ge 2 ] || {{ echo busy >&2; exit 71; }}',
    )
    monkeypatch.setattr(sandbox, "_trial_passed", False)
    monkeypatch.setattr(sandbox, "SANDBOX_EXEC", str(busy_once))

    assert sandbox.unavailable_reason() == "sandbox unavailable: busy"
    assert sandbox.unavailable_reason() is None

    monkeypatch.setattr(sandbox, "SANDBOX_EXEC", str(tmp_path / "fake" / "gone"))
    assert sandbox.unavailable_reason() is None
    assert trials.read_text(encoding="utf-8").count("x") == 2


@rvi_support.needs_sandbox
def test_rvi_ar_05_a_sandboxed_cli_writes_only_where_the_rules_allow_it(
    tmp_path: Path,
) -> None:
    """[RVI-AR-05] [Tier C - Integration] a sandboxed CLI writes only where the rules allow it.

    The state folder of a CLI steers its later sessions, which run outside the sandbox. Each CLI may write its
    caches and its session files and nothing else there: not the settings, the hooks, the plugins, the shell
    snapshots, the plans, the history, the memory, the program itself, and not the folder of the other CLI.
    Kiro keeps its sessions below `$KIRO_HOME`, in the private folder; `~/.kiro` is closed for it, and the stub makes
    the session folder below `$KIRO_HOME` first.
    """
    sandbox = _sandbox()
    repo, copy = _checkout_with_copy(tmp_path)
    home = _home(tmp_path)
    project = _project(home, copy).relative_to(home).as_posix()
    closed = {
        "claude": (*OWN_SETTINGS["claude"], f"{project}/memory/x"),
        "kiro": OWN_SETTINGS["kiro"],
    }
    opened = {
        "claude": (*OWN_STATE["claude"], f"{project}/s/tool-results/x"),
        "kiro": OWN_STATE["kiro"],
    }
    kept = _touch(home, *closed["claude"], *closed["kiro"], text="keep\n")
    for names in opened.values():
        for name in names:
            (home / name).parent.mkdir(parents=True, exist_ok=True)
    marker = (copy / MARKER).read_text(encoding="utf-8")
    gitfile = (copy / ".git").read_text(encoding="utf-8")

    for cli, stub in _stubs(tmp_path, WRITE_CASES).items():
        other = ".kiro" if cli == "claude" else ".claude"
        refused = {
            "checkout": repo / "new.txt",
            "checkout-git": repo / ".git" / "new.txt",
            "home": home / "new.txt",
            "other-cli": home / other / "new.txt",
            "marker": copy / MARKER,
            "copy-git": copy / ".git",
        }
        refused |= {f"settings:{name}": home / name for name in closed[cli]}
        allowed = {"copy": copy / "new.txt"}
        allowed |= {f"state:{name}": home / name for name in opened[cli]}
        pairs = [f"{name}={path}" for name, path in {**allowed, **refused}.items()]
        if cli == "kiro":
            pairs.append(f"state:{KIRO_SESSION}={KIRO_SESSION}")
        wanted = [*allowed, *(["state:" + KIRO_SESSION] if cli == "kiro" else [])]
        env = _env(tmp_path, RVI_COPY=str(copy))

        done = _run(sandbox, stub, pairs, env, copy=copy, cwd=copy)

        codes = _codes(done.stdout)
        assert done.returncode == 0, done.stderr
        assert set(codes) >= {*wanted, *refused}, done.stdout
        shut_allowed = [name for name in wanted if codes[name] != 0]
        written = [name for name in refused if codes[name] == 0]
        assert (shut_allowed, written) == ([], []), (
            f"{cli} cannot write {shut_allowed} and wrote {written}"
        )
        assert codes["tmp"] == 0, cli
        assert codes["remove-marker"] != 0 and codes["rename-copy"] != 0
        assert (copy / MARKER).read_text(encoding="utf-8") == marker
        assert (copy / ".git").read_text(encoding="utf-8") == gitfile
        assert not (copy.parent / f"{copy.name}-renamed").exists()
        assert not (repo / "new.txt").exists() and not (home / "new.txt").exists()
        assert not (repo / ".git" / "new.txt").exists()
        assert not (home / other / "new.txt").exists()
        assert [path.read_text(encoding="utf-8") for path in kept] == ["keep\n"] * len(
            kept
        )


@rvi_support.needs_sandbox
def test_rvi_ar_06_a_sandboxed_cli_cannot_hand_work_to_a_program_outside(
    tmp_path: Path,
) -> None:
    """[RVI-AR-06] [Tier C - Integration] a sandboxed CLI cannot hand work to a program outside.

    The same stub runs first without the rules. It ends in a probe that takes a terminal of its own and types a
    character into it (`TIOCSTI`): that works without the rules, is refused under them, and every other terminal
    function (`termios.tcgetattr`) keeps working. If LaunchServices cannot start the stand-in application here,
    only the case `open` is left out, because a refusal of it would prove nothing.
    """
    sandbox = _sandbox()
    _, copy = _checkout_with_copy(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    ran = outside / "app-ran.txt"
    app = tmp_path / "apps" / "X.app" / "Contents"
    _touch(app, "Info.plist", text=APP_PLIST)
    rvi_support.stub(app / "MacOS", "X", f"echo ran > '{ran}'")
    rvi_support.stub(tmp_path / "bin", "gh", "echo gh stand-in")
    run = tmp_path / "run"
    (run / "ssh-x").mkdir(parents=True)
    terminal = tmp_path / "terminal.py"
    terminal.write_text(TERMINAL, encoding="utf-8")
    env = _env(
        tmp_path,
        RVI_APP=str(app.parent),
        RVI_RUN=str(run),
        RVI_PYTHON=sys.executable,
        RVI_TERMINAL=str(terminal),
    )
    stubs = _stubs(tmp_path, WAYS_OUT)
    command = [sys.executable, "-c", LISTEN, str(run), "docker.sock", "ssh-x/agent.1"]
    ways = ("docker", "agent", "ssh", "osascript", "launchctl", "gh")
    results = {}

    with rvi_support.running(
        command, tmp_path, stdout=subprocess.PIPE, text=True
    ) as listener:
        assert listener.stdout is not None
        assert listener.stdout.readline().strip() == "ready"
        with _terminal(env) as free_env:
            free = _codes(
                _control(stubs["kiro"], [], free_env, copy, new_session=True).stdout
            )
        assert {name: code for name, code in free.items() if name != "open"} == (
            dict.fromkeys((*ways, "security", "controlling", "tcgetattr", "tiocsti"), 0)
        )
        deadline = time.monotonic() + 10
        while not ran.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        launched = ran.exists()
        ran.unlink(missing_ok=True)

        for cli, stub in stubs.items():
            with _terminal(env) as shut_env:
                done = _run(
                    sandbox, stub, [], shut_env, copy=copy, cwd=copy, new_session=True
                )
            results[cli] = _codes(done.stdout)

    time.sleep(1)
    assert not ran.exists()
    for cli, codes in results.items():
        wanted = {"docker", "agent", "ssh", "osascript", "launchctl", "gh", "tiocsti"}
        wanted |= {"open"} if launched else set()
        assert set(codes) >= wanted | {"controlling", "tcgetattr", "security"}, codes
        assert all(codes[name] != 0 for name in wanted), f"{cli}: {codes}"
        assert codes["controlling"] == 0 and codes["tcgetattr"] == 0, f"{cli}: {codes}"
    assert results["kiro"]["security"] != 0
    assert results["claude"]["security"] == 0


@rvi_support.needs_sandbox
def test_a_sandboxed_cli_cannot_connect_to_a_server_on_this_machine(
    tmp_path: Path,
) -> None:
    """A server on this machine starts programs outside the sandbox for whoever asks: it is reached without the rules and refused under them.

    The listeners belong to the test, one on 127.0.0.1 and one on ::1, each on a port that the system gives. Only
    the connections to this machine are tried; the rest of the network stays open.
    """
    sandbox = _sandbox()
    _, copy = _checkout_with_copy(tmp_path)
    stubs = _stubs(tmp_path, LOCAL_SERVERS)

    with (
        socket.socket(socket.AF_INET) as four,
        socket.socket(socket.AF_INET6) as six,
    ):
        four.bind(("127.0.0.1", 0))
        six.bind(("::1", 0))
        four.listen(5)
        six.listen(5)
        env = _env(
            tmp_path,
            RVI_PYTHON=sys.executable,
            RVI_PORT4=str(four.getsockname()[1]),
            RVI_PORT6=str(six.getsockname()[1]),
        )
        free = _codes(_control(stubs["kiro"], [], env, copy).stdout)
        shut = {
            cli: _codes(_run(sandbox, stub, [], env, copy=copy, cwd=copy).stdout)
            for cli, stub in stubs.items()
        }

    assert free == {"runs": 0, "ipv4": 0, "ipv6": 0}
    for cli, codes in shut.items():
        assert set(codes) == set(free), f"{cli}: {codes}"
        assert codes["runs"] == 0, f"{cli}: {codes}"
        assert codes["ipv4"] != 0 and codes["ipv6"] != 0, f"{cli}: {codes}"


@rvi_support.needs_sandbox
def test_a_secret_name_is_closed_in_any_case_and_an_example_name_stays_open(
    tmp_path: Path,
) -> None:
    """The strip of the copy ignores case, and so must the rules: each name of `SECRET_NAMES` is closed in capitals and in mixed case, an example file stays open.

    The files lie in the main checkout, outside the review copy. Each spelling has a folder of its own, so that
    two spellings never name the same file. The rules write the names in one case: the test holds only while the
    sandbox matches paths without regard to case, as it does on this system, also on a case-sensitive volume.
    """
    sandbox = _sandbox()
    repo, copy = _checkout_with_copy(tmp_path)
    secrets: list[Path] = []
    for folder, respell in (("capitals", str.upper), ("mixed", str.title)):
        for pattern in sandbox.SECRET_NAMES:
            name = respell(pattern.replace("*", "x"))
            secrets += _touch(
                repo / folder, f"{name}/x" if pattern == "securefiles" else name
            )
    examples = _touch(
        repo / "mixed",
        *(
            f".ENV.{name.removeprefix('.env.').capitalize()}"
            for name in sandbox.EXAMPLE_NAMES
        ),
        text="KEY=\n",
    )
    asked = [*secrets, *examples]

    free = _codes(
        _control(
            _stubs(tmp_path, READ_CASES)["kiro"], asked, _env(tmp_path), copy
        ).stdout
    )
    assert free == dict.fromkeys(map(str, asked), 0)
    for cli, stub in _stubs(tmp_path, READ_CASES).items():
        done = _run(sandbox, stub, asked, _env(tmp_path), copy=copy, cwd=copy)

        codes = _codes(done.stdout)
        assert set(codes) == {str(path) for path in asked}, done.stderr
        opened = {Path(case) for case, code in codes.items() if code == 0}
        assert opened == set(examples), f"{cli} opened {sorted(opened)}"


@rvi_support.needs_sandbox
def test_rvi_ar_07_claude_sees_one_keychain_file_and_cannot_change_it(
    tmp_path: Path,
) -> None:
    """[RVI-AR-07] [Tier C - Integration] Claude sees one keychain file and cannot change it."""
    sandbox = _sandbox()
    folder = _home(tmp_path) / "Library" / "Keychains"
    login, other = _touch(
        folder, "login.keychain-db", "other.keychain-db", text="plain\n"
    )
    stubs = _stubs(tmp_path, KEYCHAINS)
    env = _env(tmp_path, RVI_KEYCHAINS=str(folder))

    seen = {
        cli: _codes(_run(sandbox, stub, [], env, cwd=tmp_path).stdout)
        for cli, stub in stubs.items()
    }

    assert {name for name, code in seen["claude"].items() if code == 0} == {
        "read-login"
    }
    assert set(seen["claude"]) == {
        "read-login",
        "read-other",
        "write-login",
        "write-other",
        "create-new",
    }
    assert all(code != 0 for code in seen["kiro"].values()) and seen["kiro"]
    assert (
        login.read_text(encoding="utf-8")
        == other.read_text(encoding="utf-8")
        == "plain\n"
    )
    assert sorted(path.name for path in folder.iterdir()) == [
        "login.keychain-db",
        "other.keychain-db",
    ]


@rvi_support.needs_sandbox
def test_rvi_ar_08_the_limits_hold_for_the_children_of_a_cli_and_end_at_the_sandbox(
    tmp_path: Path,
) -> None:
    """[RVI-AR-08] [Tier C - Integration] the limits hold for the children of a CLI and end at the sandbox."""
    sandbox = _sandbox()
    repo = rvi_support.repository(tmp_path)
    stubs = _stubs(tmp_path, LIMITS)

    for stub in stubs.values():
        with rvi_support.running(["/bin/sleep", "120"], tmp_path) as outside:
            env = _env(
                tmp_path,
                RVI_OUTSIDE=str(outside.pid),
                RVI_PYTHON=sys.executable,
                RVI_REPO=str(repo),
            )
            codes = _codes(_run(sandbox, stub, [], env, cwd=tmp_path).stdout)

            assert codes["signal-outside"] != 0
            assert outside.poll() is None
        assert codes["signal-child"] == 0
        assert codes["grandchild-write"] != 0
        assert not (repo / "x").exists()


@rvi_support.needs_sandbox
def test_rvi_ar_12_the_rules_protect_the_real_home_also_for_a_caller_in_the_home_of_an_agent_profile(
    tmp_path: Path,
) -> None:
    """[RVI-AR-12] [Tier C - Integration] the rules protect the real home also for a caller in the home of an agent profile.

    The printed command of a read-only Kiro dispatch gives the same result from the command line, and the command
    line never starts what it does not cover or a copy that holds the home folder. When the temporary folder of the
    caller is `/private/tmp`, where the folders of all sessions lie, the command names the private folder instead.
    """
    sandbox = _sandbox()
    home = _home(tmp_path)
    profile = home / "antigravity_homes" / "p"
    profile.mkdir(parents=True)
    key = _touch(home, ".ssh/id")[0]
    stub = rvi_support.stub_cli(tmp_path / "stubs", "kiro-cli", PROFILE_HOME)
    base = {
        "PATH": _env(tmp_path)["PATH"],
        "RVI_KEY": str(key),
        "TMPDIR": str(tmp_path),
    }
    callers = (
        {**base, "HOME": str(profile)},
        {**base, "HOME": str(profile), "REAL_HOME": str(tmp_path / "other")},
        {**base, "HOME": str(tmp_path / "elsewhere"), "REAL_HOME": str(home)},
    )

    for env in callers:
        done = _run(sandbox, stub, [], env, cwd=tmp_path)
        assert Path(_words(done.stdout)["home"]) == home, env
        assert _codes(done.stdout)["key"] != 0, env

    printed = sandbox.printed_command([str(stub), "7"], "read-only")
    assert printed == ["python3", str(SANDBOX_SCRIPT.resolve()), "--", str(stub), "7"]
    printed[0] = sys.executable
    done = subprocess.run(
        printed,
        env=callers[0],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert done.returncode == 7, done.stderr
    assert Path(_words(done.stdout)["home"]) == home and _codes(done.stdout)["key"] != 0
    for argv, mode in (
        ([str(stub), "7"], "write"),
        (["claude", "-p"], "read-only"),
        (["codex", "exec"], "read-only"),
    ):
        assert sandbox.printed_command(argv, mode) == argv
    assert sandbox.printed_command(["/opt/bin/kiro", "chat"], "read-only")[1:2] == [
        str(SANDBOX_SCRIPT.resolve())
    ]

    for argv, flag in (([], "--no-sandbox"), (["codex"], None)):
        line = [
            sys.executable,
            str(SANDBOX_SCRIPT),
            *([flag] if flag else []),
            "--",
            *argv,
        ]
        refused = subprocess.run(
            line,
            env=callers[0],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        assert refused.returncode == (2 if flag else 126), refused.stderr
        assert refused.stdout == ""
    assert refused.stderr.startswith("reviewer_sandbox: ")

    for holder in (Path("/"), tmp_path, home):
        line = [
            sys.executable,
            str(SANDBOX_SCRIPT),
            "--copy",
            str(holder),
            "--",
            str(stub),
        ]
        refused = subprocess.run(
            line,
            env=callers[0],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        assert refused.returncode == 126, refused.stderr
        assert refused.stdout == "", holder
        assert refused.stderr == (
            f"reviewer_sandbox: the copy {holder} holds the home folder\n"
        )
        with (
            pytest.raises(ValueError, match="holds the home folder"),
            sandbox.sandboxed([str(stub)], callers[0], copy=holder),
        ):
            pass

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tempfile, "tempdir", "/private/tmp")
        with sandbox.sandboxed([str(stub)], callers[0]) as (command, environment):
            private = Path(environment["TMPDIR"])
            assert private.parent == Path("/private/tmp")
            assert f"-DOWN_TMP={private}" in command
            assert "-DOWN_TMP=/private/tmp" not in command
    assert not private.exists()


@rvi_support.needs_sandbox
def test_a_copy_that_is_or_holds_a_shared_temporary_folder_is_refused(
    tmp_path: Path,
) -> None:
    """A copy that may be written must not open the folders in which all programs of the host keep their files."""
    sandbox = _sandbox()
    stub = rvi_support.stub_cli(tmp_path / "stubs", "kiro-cli", PROFILE_HOME)
    # A home that no copy below holds, so that only the shared folders can refuse.
    home = str(tmp_path.anchor + "rvi-nobody/home")
    env = {**_env(tmp_path), "HOME": home, "REAL_HOME": home}

    for holder in ("/private/tmp", "/tmp", "/private/var/tmp", "/var/tmp", "/private"):
        with (
            pytest.raises(ValueError, match="shared temporary folder"),
            sandbox.sandboxed([str(stub)], env, copy=Path(holder)),
        ):
            pass

    for inside in (tmp_path, Path(f"/private/var/tmp/rvi-allowed-{os.getpid()}")):
        with sandbox.sandboxed([str(stub)], env, copy=inside) as (
            command,
            _environment,
        ):
            assert f"-DCOPY={inside.resolve()}" in command


@rvi_support.needs_sandbox
def test_rvi_ar_13_a_sandboxed_cli_cannot_read_the_environment_of_a_program_outside(
    tmp_path: Path,
) -> None:
    """[RVI-AR-13] [Tier C - Integration] a sandboxed CLI cannot read the environment of a program outside.

    The same stub runs first without the rules, which shows that the question works and that `ps` starts. The
    child of the stub is ended by the test through its process number, also when the run is cut off at its limit.
    """
    sandbox = _sandbox()
    procargs = tmp_path / "procargs.py"
    procargs.write_text(PROCARGS, encoding="utf-8")
    stub = rvi_support.stub_cli(tmp_path / "stubs", "kiro-cli", ENVIRONMENT_OF_OTHERS)
    holder = {"PATH": "/usr/bin:/bin", "MY_TOKEN": "hunter2"}
    command = [sys.executable, "-c", "import time; time.sleep(120)"]
    work = tmp_path / "work"
    work.mkdir()

    with rvi_support.running(command, tmp_path, env=holder) as outside:
        env = _env(
            tmp_path,
            RVI_OUTSIDE=str(outside.pid),
            RVI_PYTHON=sys.executable,
            RVI_PROCARGS=str(procargs),
            RVI_WORK=str(work),
        )
        try:
            free = _control(stub, [], env, tmp_path)
            done = _run(sandbox, stub, [], env, copy=work, cwd=tmp_path)
        finally:
            _end_child(work / "child.pid")

    assert _codes(free.stdout) == {"outside": 0, "child": 0, "ps": 0}
    assert free.stdout.split().count("seen") == 2
    codes = _codes(done.stdout)
    assert codes["outside"] != 0 and codes["child"] == 0 and codes["ps"] != 0
    assert done.stdout.split().count("seen") == 1
    assert "hunter2" not in done.stdout + done.stderr
