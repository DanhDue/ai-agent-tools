#!/usr/bin/env python3
"""Task Text Replay Engine and Static Anchor Verification.

Applies structured fenced directives (Create, Replace in, Insert in, Run) from task markdown,
verifies edit anchors statically, and replays epics inside isolated git worktrees.

Epic replay (`check_epic_readiness.py --replay`) writes a SHA-bound
`.devtool/epic/<epic_dir>/replay_proof.json` into the main checkout's epic directory; callers
must commit `replay_proof.json` alongside `handoff.md` in the packaging/revision commit
(`package_epic.py` checks its staleness without staging files itself).
"""

from __future__ import annotations

import argparse
import contextlib
import fnmatch
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from _epic_docs import is_task_markdown, iter_task_files  # noqa: E402
from _stack_lifecycle_registry import (  # noqa: E402
    is_proof_kept_path,
    missing_js_symbol,
    no_tests_ran,
    proof_keep_globs,
    test_file_rule,
)
import package_epic  # noqa: E402
from run_task_checks import (  # noqa: E402
    ContractError,
    detail_of,
    epic_layout,
    epic_scenario_ids,
    is_pytest_command,
    kit_env,
    load_failure,
    mismatch,
    parse_evidence_files,
    parse_verification,
    protected_patterns,
    red_command_could_not_run,
    run_command,
    run_row,
    validate_pytest_red,
)
from task_contract import (  # noqa: E402
    INTERPRETERS,
    Row,
    parse_allowed_files,
    parse_protected_paths,
    path_matches,
)

EXIT_SKIPPED = 3

# The errors that pytest reports when a test uses a name or a parameter that does not exist yet.
# An attribute error on a built-in value is a crash of code that exists, so it does not count.
_PYTEST_MISSING_SYMBOL_RE = re.compile(
    r"^E\s+(?:(?:ModuleNotFoundError|ImportError|NameError): "
    r"|AttributeError: (?!'(?:NoneType|[a-z]+)' object )"
    r"|TypeError: .*(?:unexpected keyword argument|positional arguments? but|takes no arguments))",
    re.MULTILINE,
)
# pytest exits 4, not 2, when the command names a test in a file that does not load.
_PYTEST_UNLOADED_TEST_RE = re.compile(r"^ERROR: found no collectors for ", re.MULTILINE)


@dataclass(frozen=True)
class CreateDirective:
    path: str
    content: str


@dataclass(frozen=True)
class ReplaceDirective:
    path: str
    target: str
    replacement: str


@dataclass(frozen=True)
class InsertDirective:
    path: str
    position: str  # "after" or "before"
    anchor: str
    content: str


Directive = CreateDirective | ReplaceDirective | InsertDirective

CREATE_RE = re.compile(
    r"^(?:Create\s+`?([^`:\s\n]+)`?\s*:|File:\s*`?([^`:\s\n]+)`?\s*:?|<!--\s*@@FILE:\s*([^\s@]+)\s*@@\s*-->)\s*$"
)
REPLACE_RE = re.compile(r"^Replace\s+in\s+`?([^`:\s\n]+)`?\s*:\s*$")
INSERT_RE = re.compile(
    r"^Insert\s+in\s+`?([^`:\s\n(]+)`?\s*(?:\((after|before)\)|(after|before))\s*:\s*$"
)
RUN_RE = re.compile(r"^Run(?:\s+after\s+edits)?\s*:\s*$", re.IGNORECASE)
WITH_RE = re.compile(r"^With\s*:\s*$")
FENCE_START_RE = re.compile(r"^(\s*)(`{3,}|~{3,})")
FENCE_INFO_RE = re.compile(r"^(\s*)(`{3,}|~{3,})\s*([A-Za-z0-9_+-]*)\s*$")
SHELL_LANGS = frozenset({"bash", "sh", "shell"})
_POSIX_SHELLS = frozenset({"bash", "sh", "zsh"})
_COMMAND_PREFIX_KEYWORDS = frozenset(
    {"!", "{", "if", "elif", "then", "else", "while", "until", "do", "time"}
)
_SHELL_SYNTAX_SKIP = frozenset({"[[", "]]", "((", "))", "(", ")", "{", "}", "!"})
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*", re.DOTALL)
_STANDALONE_REDIR_RE = re.compile(
    r"^(?:(?:\d+)?(?:<<-?|<<<|>>|>\||<>|>&|<&|[<>])|&>>?)$"
)
_ATTACHED_REDIR_RE = re.compile(
    r"^(?:(?:\d+)?(?:<<-?|<<<|>>|>\||<>|>&|<&|[<>]).+|&>>?.+)$"
)
_FUNC_DEF_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\(\)$")

_SHELL_BUILTINS = frozenset(
    {
        "cd",
        "test",
        "[",
        "[[",
        "]]",
        "true",
        "false",
        "echo",
        "printf",
        "export",
        "unset",
        "set",
        "shopt",
        "mkdir",
        "rm",
        "cp",
        "mv",
        "touch",
        "cat",
        ":",
        ".",
        "source",
        "if",
        "then",
        "else",
        "elif",
        "fi",
        "for",
        "do",
        "done",
        "while",
        "until",
        "case",
        "esac",
        "select",
        "in",
        "return",
        "exit",
        "break",
        "continue",
        "shift",
        "read",
        "pwd",
        "pushd",
        "popd",
        "dirs",
        "builtin",
        "exec",
        "command",
        "eval",
        "local",
        "declare",
        "typeset",
        "readonly",
        "trap",
        "wait",
        "let",
        "umask",
        "ulimit",
        "hash",
        "type",
        "alias",
        "unalias",
        "getopts",
        "mapfile",
        "readarray",
    }
)
_TOOLCHAIN_PATH_MARKERS = (
    ".venv/bin/",
    "venv/bin/",
    "node_modules/.bin/",
    ".tox/",
    "vendor/bin/",
    ".fvm/",
)
_PROJECT_BOOTSTRAP_SCRIPTS = (
    "bootstrap_worktree.sh",
    "scripts/bootstrap_worktree.sh",
    ".agents/bootstrap_worktree.sh",
    ".agents/scripts/bootstrap_worktree.sh",
)


def _extract_fenced_block(lines: list[str], start_idx: int) -> tuple[str, int]:
    idx = start_idx
    while idx < len(lines) and not lines[idx].strip():
        idx += 1
    if idx >= len(lines):
        raise ContractError("Expected fenced code block, reached EOF")

    m = FENCE_START_RE.match(lines[idx])
    if not m:
        raise ContractError(
            f"Expected fenced code block at line {idx + 1}, got: {lines[idx]!r}"
        )

    fence_chars = m.group(2)
    idx += 1
    content_lines: list[str] = []
    while idx < len(lines):
        line = lines[idx]
        if line.strip().startswith(fence_chars):
            return (
                "\n".join(content_lines) + ("\n" if content_lines else ""),
                idx + 1,
            )
        content_lines.append(line)
        idx += 1
    raise ContractError(f"Unclosed fenced code block starting at line {start_idx + 1}")


def _is_closing_fence(line: str, fence_chars: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    char = fence_chars[0]
    return stripped.startswith(char * len(fence_chars)) and stripped.lstrip(char) == ""


def parse_run_directives(task_text: str) -> list[str]:
    """Parse `Run:` or `Run after edits:` directives followed by fenced bash/sh/shell blocks."""
    lines = task_text.splitlines()
    commands: list[str] = []
    idx = 0
    in_fence: str | None = None

    while idx < len(lines):
        stripped = lines[idx].strip()

        if in_fence is not None:
            if _is_closing_fence(lines[idx], in_fence):
                in_fence = None
            idx += 1
            continue

        if RUN_RE.match(stripped):
            look = idx + 1
            while look < len(lines) and not lines[look].strip():
                look += 1
            if look < len(lines):
                m_fence = FENCE_INFO_RE.match(lines[look])
                if m_fence and m_fence.group(3).lower() in SHELL_LANGS:
                    fence_chars = m_fence.group(2)
                    look += 1
                    body: list[str] = []
                    closed = False
                    while look < len(lines):
                        if _is_closing_fence(lines[look], fence_chars):
                            closed = True
                            look += 1
                            break
                        body.append(lines[look])
                        look += 1
                    if not closed:
                        raise ContractError(
                            f"Unclosed Run: fenced block starting at line {idx + 1}"
                        )
                    script = "\n".join(body).strip()
                    if script:
                        commands.append(script + "\n")
                    idx = look
                    continue
            idx += 1
            continue

        m_other = FENCE_START_RE.match(lines[idx])
        if m_other:
            in_fence = m_other.group(2)
        idx += 1

    return commands


def parse_task_directives(task_text: str) -> list[Directive]:
    """Parse Create, Replace in, and Insert in directives from task prose outside Gherkin blocks."""
    lines = task_text.splitlines()
    directives: list[Directive] = []
    idx = 0
    in_gherkin = False
    gherkin_fence = ""

    while idx < len(lines):
        line = lines[idx].strip()

        if in_gherkin:
            if line.startswith(gherkin_fence):
                in_gherkin = False
            idx += 1
            continue

        if line.startswith(("```gherkin", "~~~gherkin")):
            in_gherkin = True
            gherkin_fence = line[:3]
            idx += 1
            continue

        m_create = CREATE_RE.match(line)
        if m_create:
            path = (m_create.group(1) or m_create.group(2) or m_create.group(3)).strip()
            content, next_idx = _extract_fenced_block(lines, idx + 1)
            directives.append(CreateDirective(path=path, content=content))
            idx = next_idx
            continue

        m_replace = REPLACE_RE.match(line)
        if m_replace:
            path = m_replace.group(1).strip()
            target, next_idx = _extract_fenced_block(lines, idx + 1)
            while next_idx < len(lines) and not lines[next_idx].strip():
                next_idx += 1
            if next_idx >= len(lines) or not WITH_RE.match(lines[next_idx].strip()):
                raise ContractError(
                    f"Expected 'With:' after 'Replace in {path}' anchor at line {next_idx + 1}"
                )
            replacement, after_with_idx = _extract_fenced_block(lines, next_idx + 1)
            directives.append(
                ReplaceDirective(path=path, target=target, replacement=replacement)
            )
            idx = after_with_idx
            continue

        m_insert = INSERT_RE.match(line)
        if m_insert:
            path = m_insert.group(1).strip()
            position = (m_insert.group(2) or m_insert.group(3)).strip()
            anchor, next_idx = _extract_fenced_block(lines, idx + 1)
            while next_idx < len(lines) and not lines[next_idx].strip():
                next_idx += 1
            if next_idx >= len(lines) or not WITH_RE.match(lines[next_idx].strip()):
                raise ContractError(
                    f"Expected 'With:' after 'Insert in {path}' anchor at line {next_idx + 1}"
                )
            content, after_with_idx = _extract_fenced_block(lines, next_idx + 1)
            directives.append(
                InsertDirective(
                    path=path,
                    position=position,
                    anchor=anchor,
                    content=content,
                )
            )
            idx = after_with_idx
            continue

        idx += 1

    return directives


def apply_task_directives(root: Path, directives: list[Directive]) -> None:
    """Apply parsed directives to files in root."""
    for d in directives:
        target_path = root / d.path
        if isinstance(d, CreateDirective):
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(d.content, encoding="utf-8")
        elif isinstance(d, ReplaceDirective):
            if not target_path.is_file():
                raise ContractError(
                    f"Target file for Replace in does not exist: {d.path}"
                )
            text = target_path.read_text(encoding="utf-8")
            if d.target not in text:
                raise ContractError(f"Anchor not found in {d.path}: {d.target!r}")
            new_text = text.replace(d.target, d.replacement, 1)
            target_path.write_text(new_text, encoding="utf-8")
        elif isinstance(d, InsertDirective):
            if not target_path.is_file():
                raise ContractError(
                    f"Target file for Insert in does not exist: {d.path}"
                )
            text = target_path.read_text(encoding="utf-8")
            if d.anchor not in text:
                raise ContractError(f"Anchor not found in {d.path}: {d.anchor!r}")
            if d.position == "after":
                idx = text.find(d.anchor) + len(d.anchor)
                new_text = text[:idx] + d.content + text[idx:]
            else:
                idx = text.find(d.anchor)
                new_text = text[:idx] + d.content + text[idx:]
            target_path.write_text(new_text, encoding="utf-8")


def verify_task_edit_anchors(
    root: Path,
    task_path: Path,
    task_text: str,
    prior_modified: set[str] | None = None,
) -> list[str]:
    """Verify that every Replace in or Insert in anchor occurs exactly once in tracked files."""
    if prior_modified is None:
        prior_modified = set()

    try:
        directives = parse_task_directives(task_text)
    except ContractError as err:
        return [f"{task_path.name}: {err}"]

    errors: list[str] = []
    for d in directives:
        if isinstance(d, CreateDirective):
            prior_modified.add(d.path)
            continue

        path = d.path
        anchor = d.target if isinstance(d, ReplaceDirective) else d.anchor
        first_line = anchor.splitlines()[0] if anchor.splitlines() else ""

        if path not in prior_modified:
            content: str | None = None
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                proc = subprocess.run(
                    ["git", "show", f"HEAD:{path}"],
                    cwd=root,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if proc.returncode == 0:
                    content = proc.stdout

            if content is None:
                target_file = root / path
                if not target_file.is_file():
                    errors.append(
                        f"{task_path.name}: missing edit anchor in {path}: {first_line!r}"
                    )
                    prior_modified.add(path)
                    continue
                try:
                    content = target_file.read_text(encoding="utf-8", errors="ignore")
                except OSError as err:
                    errors.append(f"{task_path.name}: cannot read {path}: {err}")
                    prior_modified.add(path)
                    continue

            count = content.count(anchor)
            if count == 0:
                errors.append(
                    f"{task_path.name}: missing edit anchor in {path}: {first_line!r}"
                )
            elif count >= 2:
                errors.append(
                    f"{task_path.name}: ambiguous edit anchor ({count} matches) in {path}: {first_line!r}"
                )
        prior_modified.add(path)

    return errors


def has_uncreated_new_test_targets(
    root: Path,
    task_text: str,
    directives: list[Directive],
) -> bool:
    """Return True when Allowed files declares (new) test targets absent from root and directives."""
    created_paths = {
        Path(d.path).as_posix() for d in directives if isinstance(d, CreateDirective)
    }
    is_test_file = test_file_rule(root)
    for ap in parse_allowed_files(task_text):
        if not ap.new or not is_test_file(ap.pattern):
            continue
        norm = Path(ap.pattern).as_posix()
        if any(ch in norm for ch in "*?["):
            exists_on_disk = any(root.glob(norm))
            created_by_dir = any(fnmatch.fnmatch(cp, norm) for cp in created_paths)
        else:
            exists_on_disk = (root / norm).exists()
            created_by_dir = norm in created_paths
        if not exists_on_disk and not created_by_dir:
            return True
    return False


def _task_skip_reason(
    root: Path,
    task_text: str,
    directives: list[Directive],
    run_directives: Sequence[str] = (),
) -> str | None:
    """Return a skip reason when a contract-based task lacks literal replay or Run: directives."""
    is_test_file = test_file_rule(root)
    test_directives = [d for d in directives if is_test_file(d.path)]
    if (
        not test_directives
        and not run_directives
        and has_uncreated_new_test_targets(root, task_text, directives)
    ):
        return "no literal test-creation directives for (new) test files"
    if not directives and not run_directives:
        return "no literal patch directives"
    return None


def _is_command_start_prefix(buf: list[str]) -> bool:
    if not buf:
        return True
    prefix = "".join(buf)
    stripped = prefix.strip()
    if not stripped:
        return True
    if not prefix[-1].isspace():
        return False
    return all(tok in _COMMAND_PREFIX_KEYWORDS for tok in stripped.split())


def _read_heredoc_delimiter(command: str, start: int) -> tuple[str, bool, int]:
    """Parse `<<` / `<<-` heredoc delimiter starting at `start`, returning (delim, strip_tabs, next_idx)."""
    n = len(command)
    pos = start + 2
    strip_tabs = False
    if pos < n and command[pos] == "-":
        strip_tabs = True
        pos += 1
    while pos < n and command[pos] in (" ", "\t"):
        pos += 1
    chars: list[str] = []
    while pos < n:
        ch = command[pos]
        if ch in (" ", "\t", "\n", "\r", ";", "&", "|", "<", ">", "(", ")"):
            break
        if ch == "'":
            pos += 1
            while pos < n and command[pos] != "'":
                chars.append(command[pos])
                pos += 1
            if pos < n:
                pos += 1
            continue
        if ch == '"':
            pos += 1
            while pos < n and command[pos] != '"':
                if command[pos] == "\\" and pos + 1 < n:
                    pos += 1
                chars.append(command[pos])
                pos += 1
            if pos < n:
                pos += 1
            continue
        if ch == "\\" and pos + 1 < n:
            chars.append(command[pos + 1])
            pos += 2
            continue
        chars.append(ch)
        pos += 1
    return "".join(chars), strip_tabs, pos


def _skip_heredoc_bodies(
    command: str, start: int, heredocs: Sequence[tuple[str, bool]]
) -> int:
    pos = start
    n = len(command)
    for delim, strip_tabs in heredocs:
        while pos < n:
            nl = command.find("\n", pos)
            if nl == -1:
                line = command[pos:].rstrip("\r")
                pos = n
            else:
                line = command[pos:nl].rstrip("\r")
                pos = nl + 1
            candidate = line.lstrip("\t") if strip_tabs else line
            if candidate == delim:
                break
    return pos


def _scan_double_bracket(command: str, start: int) -> int:
    """Return index right after matching `]]` starting at `[[` (or len(command) if unclosed)."""
    n = len(command)
    i = start + 2
    quote = ""
    while i < n:
        ch = command[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if (
            command.startswith("]]", i)
            and command[i - 1].isspace()
            and (
                i + 2 == n
                or command[i + 2] in (" ", "\t", "\n", "\r", ";", "&", "|", ")")
            )
        ):
            return i + 2
        i += 1
    return n


def _scan_double_paren(command: str, start: int) -> int | None:
    """Return index right after matching `))` for arithmetic `(( ... ))`, else None."""
    n = len(command)
    i = start + 2
    depth = 2
    quote = ""
    while i < n:
        ch = command[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i + 1 if command[i - 1] == ")" else None
        i += 1
    return None


def _split_shell_chains(command: str) -> list[str]:
    chains: list[str] = []
    buf: list[str] = []
    quote = ""
    pending_heredocs: list[tuple[str, bool]] = []
    subshell_depth = 0
    subst_depth = 0
    i = 0
    n = len(command)
    while i < n:
        ch = command[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < n:
                if command[i + 1] == "\n":
                    i += 2
                    continue
                buf.append(ch)
                buf.append(command[i + 1])
                i += 2
                continue
            buf.append(ch)
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            if command[i + 1] == "\n":
                i += 2
                continue
            buf.append(ch)
            buf.append(command[i + 1])
            i += 2
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch == "#" and (
            i == 0
            or command[i - 1] in (" ", "\t", "\n", "\r", ";", "&", "|", "(", ")")
            or not buf
        ):
            nl = command.find("\n", i)
            i = n if nl == -1 else nl
            continue
        if (
            subst_depth == 0
            and command.startswith("[[", i)
            and _is_command_start_prefix(buf)
            and (i + 2 == n or command[i + 2].isspace())
        ):
            end = _scan_double_bracket(command, i)
            buf.append(command[i:end])
            i = end
            continue
        if command.startswith("((", i):
            arith_end = _scan_double_paren(command, i)
            if arith_end is not None:
                buf.append(command[i:arith_end])
                i = arith_end
                continue
        if command.startswith("<<<", i):
            buf.append("<<<")
            i += 3
            continue
        if command.startswith("<<", i):
            delim, strip_tabs, next_i = _read_heredoc_delimiter(command, i)
            if delim:
                pending_heredocs.append((delim, strip_tabs))
                buf.append(" ")
                i = next_i
                continue
            buf.append("<<")
            i += 2
            continue
        if ch == "(":
            if subst_depth == 0 and _is_command_start_prefix(buf):
                piece = "".join(buf).strip()
                if piece:
                    chains.append(piece)
                buf = []
                chains.append("(")
                subshell_depth += 1
            else:
                subst_depth += 1
                buf.append(ch)
            i += 1
            continue
        if ch == ")":
            if subst_depth > 0:
                subst_depth -= 1
                buf.append(ch)
            elif subshell_depth > 0:
                piece = "".join(buf).strip()
                if piece:
                    chains.append(piece)
                buf = []
                chains.append(")")
                subshell_depth -= 1
            else:
                buf.append(ch)
            i += 1
            continue
        if ch == "\n":
            if subst_depth == 0:
                piece = "".join(buf).strip()
                if piece:
                    chains.append(piece)
                buf = []
            else:
                buf.append(" ")
            if pending_heredocs:
                i = _skip_heredoc_bodies(command, i + 1, pending_heredocs)
                pending_heredocs.clear()
            else:
                i += 1
            continue
        if subst_depth == 0 and command.startswith(("&&", "||", "|&"), i):
            piece = "".join(buf).strip()
            if piece:
                chains.append(piece)
            buf = []
            i += 2
            continue
        if subst_depth == 0 and ch in (";", "|"):
            piece = "".join(buf).strip()
            if piece:
                chains.append(piece)
            buf = []
            i += 1
            continue
        if (
            subst_depth == 0
            and ch == "&"
            and (i == 0 or command[i - 1] not in (">", "<", "|"))
            and (i + 1 == n or command[i + 1] not in ("&", ">"))
        ):
            piece = "".join(buf).strip()
            if piece:
                chains.append(piece)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        chains.append(tail)
    return chains


def _strip_shell_wrappers(tokens: list[str]) -> list[str]:
    items = list(tokens)
    while items:
        tok = items[0]
        if tok in _COMMAND_PREFIX_KEYWORDS:
            if tok == "time":
                items = items[1:]
                while items and items[0] in ("-p", "--"):
                    items = items[1:]
                continue
            items = items[1:]
            continue
        if _ENV_ASSIGN_RE.fullmatch(tok):
            items = items[1:]
            continue
        if _STANDALONE_REDIR_RE.fullmatch(tok):
            items = items[2:]
            continue
        if _ATTACHED_REDIR_RE.fullmatch(tok):
            items = items[1:]
            continue
        if tok == "env":
            items = items[1:]
            while items and (
                items[0].startswith("-") or _ENV_ASSIGN_RE.fullmatch(items[0])
            ):
                if items[0] in ("-u", "-C", "--chdir") and len(items) > 1:
                    items = items[2:]
                else:
                    items = items[1:]
            continue
        if tok == "timeout":
            items = items[1:]
            while items and items[0].startswith("-"):
                if (
                    items[0] in ("-k", "-s", "--kill-after", "--signal")
                    and len(items) > 1
                ):
                    items = items[2:]
                else:
                    items = items[1:]
            if items:
                items = items[1:]
            continue
        if tok == "command":
            idx = 1
            is_query = False
            while (
                idx < len(items) and items[idx].startswith("-") and items[idx] != "--"
            ):
                if "v" in items[idx][1:] or "V" in items[idx][1:]:
                    is_query = True
                idx += 1
            if is_query:
                break
            if idx < len(items) and items[idx] == "--":
                idx += 1
            items = items[idx:]
            continue
        break
    return items


def _extract_posix_shell_c_arg(tokens: list[str]) -> str | None:
    """Extract the command string passed via `-c` to bash/sh/zsh, handling preceding shell flags."""
    idx = 1
    while idx < len(tokens):
        tok = tokens[idx]
        if tok == "--":
            return None
        if tok in ("-o", "+o"):
            idx += 2
            continue
        if tok == "-c":
            return tokens[idx + 1] if idx + 1 < len(tokens) else None
        if len(tok) > 2 and tok.startswith("-") and not tok.startswith("--"):
            flags = tok[1:]
            if "c" in flags:
                offset = 2 if "o" in flags else 1
                return tokens[idx + offset] if idx + offset < len(tokens) else None
            if "o" in flags:
                idx += 2
                continue
            idx += 1
            continue
        if tok.startswith(("-", "+")) and len(tok) > 1:
            idx += 1
            continue
        return None
    return None


def _is_toolchain_relpath(exe: str) -> bool:
    norm = exe.replace("\\", "/").removeprefix("./")
    return any(
        norm.startswith(marker) or f"/{marker}" in norm
        for marker in _TOOLCHAIN_PATH_MARKERS
    )


def _npx_missing_bin_reason(
    tokens: list[str],
    current_dir: Path,
    worktree: Path,
    env_path: str,
) -> str | None:
    if shutil.which("npx", path=env_path) is None:
        return "missing executable 'npx'"

    no_install = False
    prefix_dir: Path | None = None
    target_bin: str | None = None
    idx = 1
    while idx < len(tokens):
        tok = tokens[idx]
        if tok in ("--no-install", "--no"):
            no_install = True
            idx += 1
            continue
        if tok == "--prefix" and idx + 1 < len(tokens):
            prefix_dir = (current_dir / tokens[idx + 1]).resolve()
            idx += 2
            continue
        if tok.startswith("--prefix="):
            prefix_dir = (current_dir / tok.split("=", 1)[1]).resolve()
            idx += 1
            continue
        if tok in ("-p", "--package", "-c", "--call") and idx + 1 < len(tokens):
            idx += 2
            continue
        if tok == "--":
            if idx + 1 < len(tokens):
                target_bin = tokens[idx + 1]
            break
        if tok.startswith("-"):
            idx += 1
            continue
        target_bin = tok
        break

    if not no_install or not target_bin:
        return None

    candidate_roots = [current_dir, worktree]
    if prefix_dir is not None:
        candidate_roots.insert(0, prefix_dir)
    for base in candidate_roots:
        bin_path = base / "node_modules" / ".bin" / target_bin
        if bin_path.is_file() and os.access(bin_path, os.X_OK):
            return None
    return f"missing node_modules/.bin/{target_bin} for npx --no-install"


def _missing_toolchain_reason(
    command: str,
    worktree: Path,
    exit_code: int | None,
    output_text: str = "",
) -> str | None:
    """Confirm missing required tool/runtime executable; never mask missing repo scripts/tests."""
    if exit_code is None or exit_code == 0:
        return None

    env = kit_env(worktree, command)
    env_path = env.get("PATH", os.environ.get("PATH", ""))
    current_dir = worktree
    dir_stack: list[Path] = []
    defined_functions: set[str] = set()
    has_missing_repo_script = False
    first_exes: list[str] = []

    for sub in _split_shell_chains(command):
        if not sub or sub.startswith("#"):
            continue
        if sub == "(":
            dir_stack.append(current_dir)
            continue
        if sub == ")":
            if dir_stack:
                current_dir = dir_stack.pop()
            continue
        try:
            raw_tokens = shlex.split(sub)
        except ValueError:
            continue
        tokens = _strip_shell_wrappers(raw_tokens)
        if not tokens:
            continue

        # Record local shell function definitions so later calls stay fail-closed
        if _FUNC_DEF_RE.fullmatch(tokens[0]):
            defined_functions.add(tokens[0][:-2])
            tokens = _strip_shell_wrappers(tokens[1:])
        elif len(tokens) >= 2 and tokens[1] == "()":
            defined_functions.add(tokens[0])
            tokens = _strip_shell_wrappers(tokens[2:])
        elif tokens[0] == "function" and len(tokens) >= 2:
            defined_functions.add(tokens[1].removesuffix("()"))
            tokens = _strip_shell_wrappers(tokens[2:])
        if not tokens:
            continue

        exe = tokens[0]
        if ">" in exe or "<" in exe:
            exe = re.split(r"[<>]", exe, maxsplit=1)[0]
            if not exe:
                continue
        if (
            exe in _SHELL_SYNTAX_SKIP
            or exe.startswith("((")
            or exe in defined_functions
        ):
            continue
        if exe == "cd":
            idx = 1
            while idx < len(tokens) and tokens[idx] in ("-L", "-P", "-e", "-@"):
                idx += 1
            if idx < len(tokens) and tokens[idx] == "--":
                idx += 1
            if idx < len(tokens) and tokens[idx] != "-":
                next_dir = (current_dir / tokens[idx]).resolve()
                if next_dir.is_dir():
                    current_dir = next_dir
            continue
        if exe in _SHELL_BUILTINS:
            continue

        first_exes.append(exe)
        if exe == "npx":
            npx_reason = _npx_missing_bin_reason(
                tokens, current_dir, worktree, env_path
            )
            if npx_reason is not None:
                return npx_reason
            continue

        if "/" in exe:
            cand = Path(exe) if Path(exe).is_absolute() else (current_dir / exe)
            if _is_toolchain_relpath(exe):
                if not (cand.is_file() and os.access(cand, os.X_OK)):
                    return f"missing local toolchain executable '{exe}'"
            elif not cand.is_file():
                has_missing_repo_script = True
            continue

        if shutil.which(exe, path=env_path) is None:
            return f"missing executable '{exe}'"

        if exe in INTERPRETERS:
            if exe in _POSIX_SHELLS:
                nested_cmd = _extract_posix_shell_c_arg(tokens)
                if nested_cmd is not None:
                    nested = _missing_toolchain_reason(
                        nested_cmd, current_dir, exit_code, output_text
                    )
                    if nested is not None:
                        return nested
                    continue
            for arg in tokens[1:]:
                if arg in ("-m", "-c", "-e"):
                    break
                if arg.startswith("-"):
                    continue
                if not (current_dir / arg).is_file():
                    has_missing_repo_script = True
                break

    if (
        exit_code == 127
        and first_exes
        and not has_missing_repo_script
        and not any(exe in INTERPRETERS for exe in first_exes)
    ):
        lowered = output_text.lower()
        if "command not found" in lowered or "not found" in lowered:
            return "command exited 127 (executable not found)"

    return None


def _row_skip_env_reason(
    row: Any, record: dict[str, Any], worktree: Path
) -> str | None:
    if record.get("outcome") == "BLOCKED" and str(
        record.get("reason") or ""
    ).startswith("unset:"):
        return str(record["reason"])
    tail_text = "\n".join(record.get("output_tail") or [])
    return _missing_toolchain_reason(
        row.command, worktree, record.get("exit"), tail_text
    )


def _file_sha256(path: Path) -> str | None:
    if path.is_symlink():
        with contextlib.suppress(OSError):
            return hashlib.sha256(f"symlink:{os.readlink(path)}".encode()).hexdigest()
        return None
    if not path.is_file():
        return None
    with contextlib.suppress(OSError):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    return None


def _parse_porcelain_z(raw: bytes) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    tokens = raw.split(b"\0")
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        idx += 1
        if not tok or len(tok) < 4:
            continue
        xy = tok[:2].decode("utf-8", errors="replace")
        path = (
            tok[3:]
            .decode("utf-8", errors="surrogateescape")
            .replace("\\", "/")
            .removeprefix("./")
        )
        entries.append((xy, path))
        if ("R" in xy or "C" in xy) and idx < len(tokens):
            orig = (
                tokens[idx]
                .decode("utf-8", errors="surrogateescape")
                .replace("\\", "/")
                .removeprefix("./")
            )
            idx += 1
            if orig:
                entries.append((xy, orig))
    return entries


def _git_worktree_snapshot(root: Path) -> dict[str, tuple[str, str | None]]:
    proc = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain", "-uall", "-z"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise ContractError(
            f"git status failed in {root}: {proc.stderr.decode('utf-8', errors='replace').strip()}"
        )
    snapshot: dict[str, tuple[str, str | None]] = {}
    for xy, rel in _parse_porcelain_z(proc.stdout):
        snapshot[rel] = (xy, _file_sha256(root / rel))
    return snapshot


def _protected_paths_for_task(
    root: Path, task_path: Path
) -> tuple[list[str], set[str]]:
    try:
        layout = epic_layout(task_path)
    except ContractError:
        return ([".agents/quality/**"], set())
    if layout.root.resolve() == root.resolve():
        try:
            return protected_patterns(layout, layout.root)
        except ContractError:
            pass
    explicit: list[str] = [".agents/quality/**"]
    if layout.hld.is_file():
        with contextlib.suppress(OSError):
            explicit = (
                parse_protected_paths(layout.hld.read_text(encoding="utf-8"))
                or explicit
            )
    return (explicit, set())


def _check_run_directive_scope(
    root: Path,
    task_path: Path,
    task_text: str,
    pre_snap: dict[str, tuple[str, str | None]],
    post_snap: dict[str, tuple[str, str | None]],
) -> list[str]:
    changed = sorted(
        p
        for p in (set(pre_snap) | set(post_snap))
        if pre_snap.get(p) != post_snap.get(p)
    )
    if not changed:
        return []
    allowed_patterns = [
        ap.pattern.replace("\\", "/").removeprefix("./")
        for ap in parse_allowed_files(task_text)
    ]
    exact_allowed = {p for p in allowed_patterns if not any(ch in p for ch in "*?[")}
    evidence_patterns = [
        ep.pattern.replace("\\", "/").removeprefix("./")
        for ep in parse_evidence_files(task_text)
    ]
    explicit_protected, programs = _protected_paths_for_task(root, task_path)

    violations: list[str] = []
    for rel in changed:
        is_protected = rel in programs or any(
            path_matches(pat, rel) for pat in explicit_protected
        )
        if is_protected:
            if rel not in exact_allowed:
                violations.append(
                    f"{task_path.name}: Run: directive modified protected path not named exactly in Allowed files: {rel}"
                )
        elif rel.startswith(".devtool/"):
            if not (
                any(path_matches(pat, rel) for pat in evidence_patterns)
                or any(path_matches(pat, rel) for pat in allowed_patterns)
            ):
                violations.append(
                    f"{task_path.name}: Run: directive wrote outside Allowed files: {rel}"
                )
        elif not any(path_matches(pat, rel) for pat in allowed_patterns):
            violations.append(
                f"{task_path.name}: Run: directive wrote outside Allowed files: {rel}"
            )
    return violations


def _execute_run_directives(
    root: Path,
    task_path: Path,
    task_text: str,
    run_directives: Sequence[str],
    timeout: int,
) -> tuple[int, list[str]]:
    for cmd in run_directives:
        pre_snap = _git_worktree_snapshot(root)
        code, raw_output = run_command(f"set -e\n{cmd}", root, timeout)
        out_text = raw_output.decode("utf-8", errors="replace")
        if code is None:
            return 1, [f"{task_path.name}: Run: directive timed out after {timeout} s"]
        if code != 0:
            env_reason = _missing_toolchain_reason(cmd, root, code, out_text)
            if env_reason is not None:
                return EXIT_SKIPPED, [f"SKIP_ENV: {task_path.name}:Run ({env_reason})"]
            tail = " | ".join(
                ln.strip() for ln in out_text.splitlines()[-5:] if ln.strip()
            )
            detail = f": {tail}" if tail else ""
            return 1, [f"{task_path.name}: Run: directive failed (exit {code}){detail}"]
        post_snap = _git_worktree_snapshot(root)
        scope_violations = _check_run_directive_scope(
            root, task_path, task_text, pre_snap, post_snap
        )
        if scope_violations:
            return 1, scope_violations
    return 0, []


def lacks_symbol(command: str, code: int | None, output: str, root: Path) -> bool:
    """True when a RED run failed because the code that it tests does not exist yet."""
    if not code or red_command_could_not_run(code):
        return False
    if not is_pytest_command(command):
        return bool(load_failure(command, output)) or missing_js_symbol(
            command, output, root
        )
    unloaded = code == 4 and _PYTEST_UNLOADED_TEST_RE.search(output) is not None
    if not unloaded and validate_pytest_red(command, code, output) is not None:
        return False
    return _PYTEST_MISSING_SYMBOL_RE.search(output) is not None


def replay_task(
    root: Path,
    task_path: Path,
    task_text: str,
    run_rows: bool = False,
    timeout: int = 600,
    in_epic: bool = False,
) -> tuple[int, list[str]]:
    """Replay directives, Run: blocks, and verification rows for a single task.

    Unless the replay fails, the messages end with one `NOTE:` line for each RED row that
    replay did not run, or could only run without the stub that the implementer writes first.
    With `in_epic`, a task skipped at its RED rows still leaves its product patches applied.
    """
    notes: list[str] = []
    code, msgs = _replay_task(
        root, task_path, task_text, run_rows, timeout, notes, in_epic
    )
    return code, [*msgs, *notes] if code in (0, EXIT_SKIPPED) else msgs


def _run_red_row(
    root: Path, task_path: Path, r: Row, timeout: int
) -> tuple[int, str, bool]:
    """The code and the message of one RED row, and whether its tests ran and passed."""
    name = f"{task_path.name}:{r.id} RED"
    unset = next((need for need in r.needs if not os.environ.get(need)), None)
    if unset:
        return EXIT_SKIPPED, f"SKIP_ENV: {name} (unset: {unset})", False
    code, raw_output = run_command(r.command, root, timeout)
    out_tail = raw_output.decode("utf-8", errors="replace")
    err: str | None = (
        f"timeout after {timeout} s" if code is None else mismatch(r, code, out_tail)
    )
    if err is None:
        err = validate_pytest_red(r.command, code, out_tail)
    if code is not None and red_command_could_not_run(code):
        err = f"command could not run (exit {code})"
    if not err:
        return 0, "", False
    env_reason = _missing_toolchain_reason(r.command, root, code, out_tail)
    if env_reason is not None:
        return EXIT_SKIPPED, f"SKIP_ENV: {name} ({env_reason})", False
    if lacks_symbol(r.command, code, out_tail, root):
        note = (
            f"NOTE: {name} failed at a missing symbol ({err}); "
            "replay has no stub, so only the RED run of the task checks this Expect"
        )
        return 0, note, False
    passed = code == 0 and not no_tests_ran(r.command, code, out_tail)
    return 1, f"{name} did not fail as expected: {err}", passed


def _replay_task(
    root: Path,
    task_path: Path,
    task_text: str,
    run_rows: bool,
    timeout: int,
    notes: list[str],
    in_epic: bool,
) -> tuple[int, list[str]]:
    root = Path(root).resolve()
    directives = parse_task_directives(task_text)
    run_directives = parse_run_directives(task_text)
    is_test_file = test_file_rule(root)
    test_directives = [d for d in directives if is_test_file(d.path)]
    prod_directives = [d for d in directives if not is_test_file(d.path)]

    if run_rows:
        skip_reason = _task_skip_reason(root, task_text, directives, run_directives)
        if skip_reason is not None:
            if "test-creation" in skip_reason and prod_directives:
                apply_task_directives(root, prod_directives)
            return 0, [f"SKIP: {task_path.name}: {skip_reason}"]

    # 1. Apply test directives
    apply_task_directives(root, test_directives)

    if not run_rows:
        apply_task_directives(root, prod_directives)
        if run_directives:
            return _execute_run_directives(
                root, task_path, task_text, run_directives, timeout
            )
        return 0, []

    rows, red_na = parse_verification(task_text)

    # 1b. If task has test/Run directives and RED rows, verify expected failure
    red_rows = [r for r in rows if r.phase == "RED"]
    if (test_directives or run_directives) and red_na is None and red_rows:
        keep_globs = proof_keep_globs(root)
        manifests = [
            d for d in prod_directives if is_proof_kept_path(d.path, keep_globs)
        ]
        for r in red_rows:
            red_code, msg, passed = _run_red_row(root, task_path, r, timeout)
            if red_code == 1 and manifests and not passed:
                # The test of a new package or target runs only after a manifest names it.
                apply_task_directives(root, manifests)
                prod_directives = [d for d in prod_directives if d not in manifests]
                manifests = []
                red_code, msg, _ = _run_red_row(root, task_path, r, timeout)
            if red_code == EXIT_SKIPPED and in_epic:
                # The next task may change the text that this one adds.
                apply_task_directives(root, prod_directives)
            if red_code != 0:
                return red_code, [msg]
            if msg:
                notes.append(msg)
    elif red_na is None:
        notes.extend(
            f"NOTE: {task_path.name}:{r.id} RED was not run: no literal patch of the task "
            "changes a test file, so only the RED run of the task checks this row"
            for r in red_rows
        )

    # 2. Apply prod directives and execute Run: directives with scope guard
    apply_task_directives(root, prod_directives)
    if run_directives:
        run_code, run_msgs = _execute_run_directives(
            root, task_path, task_text, run_directives, timeout
        )
        if run_code != 0:
            return run_code, run_msgs

    layout = epic_layout(task_path)
    scenario_ids = epic_scenario_ids(layout)
    evidence_entries = parse_evidence_files(task_text)
    primary_evidence = [e for e in evidence_entries if not e.derived]
    derived_evidence = [e for e in evidence_entries if e.derived]

    # 3. Execute MEASURE rows first
    measure_rows = [r for r in rows if r.phase == "MEASURE"]
    for r in measure_rows:
        record = run_row(r, root, timeout, scenario_ids)
        if record["outcome"] != "PASS":
            env_reason = _row_skip_env_reason(r, record, root)
            if env_reason is not None:
                return EXIT_SKIPPED, [
                    f"SKIP_ENV: {task_path.name}:{r.id} MEASURE ({env_reason})"
                ]
            return 1, [
                f"{task_path.name}:{r.id} MEASURE {record['outcome']} {detail_of(record)}"
            ]

    # Verify non-derived Evidence files immediately after MEASURE rows
    for entry in primary_evidence:
        ev_file = root / entry.pattern
        if not ev_file.is_file() or ev_file.stat().st_size == 0:
            return 1, [
                f"{task_path.name}: Evidence file {entry.pattern} missing or empty after MEASURE"
            ]

    # 4. Execute GREEN, REGRESSION, TIER-B, and TIER-C rows
    verify_rows = [
        r for r in rows if r.phase in ("GREEN", "REGRESSION", "TIER-B", "TIER-C")
    ]
    for r in verify_rows:
        record = run_row(r, root, timeout, scenario_ids)
        if record["outcome"] != "PASS":
            env_reason = _row_skip_env_reason(r, record, root)
            if env_reason is not None:
                return EXIT_SKIPPED, [
                    f"SKIP_ENV: {task_path.name}:{r.id} {r.phase} ({env_reason})"
                ]
            return 1, [
                f"{task_path.name}:{r.id} {r.phase} {record['outcome']} {detail_of(record)}"
            ]

    # Verify (derived) Evidence files after GREEN/verify rows complete
    for entry in derived_evidence:
        ev_file = root / entry.pattern
        if not ev_file.is_file() or ev_file.stat().st_size == 0:
            return 1, [
                f"{task_path.name}: Derived evidence file {entry.pattern} missing or empty after verify"
            ]

    return 0, []


def _git_head(repo: Path) -> str | None:
    proc = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--verify", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def _validate_replay_worktree(
    root: Path, worktree_path: Path, epic_dir: str
) -> str | None:
    if not worktree_path.is_dir():
        return f"Replay worktree does not exist: {worktree_path}"
    root_head = _git_head(root)
    wt_head = _git_head(worktree_path)
    if root_head is None or wt_head is None or wt_head != root_head:
        return (
            f"Replay worktree HEAD ({wt_head or 'unknown'}) does not match "
            f"repository HEAD ({root_head or 'unknown'})"
        )
    proc = subprocess.run(
        ["git", "-C", str(worktree_path), "status", "--porcelain", "-uall", "-z"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        return f"Failed to inspect replay worktree status: {proc.stderr.decode('utf-8', errors='replace').strip()}"
    epic_prefix = f".devtool/epic/{epic_dir}/"
    dirty_non_epic = [
        rel
        for _xy, rel in _parse_porcelain_z(proc.stdout)
        if not rel.startswith((epic_prefix, ".devtool/features/"))
    ]
    if dirty_non_epic:
        return "Replay worktree has dirty non-epic changes: " + ", ".join(
            sorted(set(dirty_non_epic))
        )
    return None


def _bootstrap_temp_worktree(worktree_path: Path, timeout: int) -> None:
    """Run project bootstrap_worktree.sh or manifest bootstrap commands if present."""
    for rel_script in _PROJECT_BOOTSTRAP_SCRIPTS:
        script_path = worktree_path / rel_script
        if script_path.is_file():
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                subprocess.run(
                    ["bash", str(script_path), str(worktree_path)],
                    cwd=worktree_path,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
            return

    quality_dir = worktree_path / ".agents" / "quality"
    if not quality_dir.is_dir():
        return
    for manifest_path in sorted(quality_dir.glob("*-quality.json")):
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        bootstrap = data.get("bootstrap")
        if not isinstance(bootstrap, list):
            continue
        for entry in bootstrap:
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                if (
                    isinstance(entry, list)
                    and entry
                    and all(isinstance(tok, str) for tok in entry)
                ):
                    subprocess.run(
                        entry,
                        cwd=worktree_path,
                        capture_output=True,
                        text=True,
                        timeout=timeout,
                        check=False,
                    )
                elif isinstance(entry, str) and entry.strip():
                    subprocess.run(
                        ["bash", "-o", "pipefail", "-c", entry],
                        cwd=worktree_path,
                        capture_output=True,
                        text=True,
                        timeout=timeout,
                        check=False,
                    )


def _write_replay_proof(
    root: Path,
    epic_dir: str,
    replayed: list[str],
    skipped: list[str],
    skipped_env: list[str],
    *,
    base_commit: str,
) -> Path:
    """Write SHA-bound `.devtool/epic/<epic_dir>/replay_proof.json` using package_epic digests.

    Intentionally written into the main checkout's epic directory so it can be committed with
    `handoff.md` in the packaging commit (package_epic validates it without staging files).
    """
    digests = package_epic.compute_replay_proof_digests(root, epic_dir, rev=base_commit)
    proof_path = root / ".devtool" / "epic" / epic_dir / "replay_proof.json"
    payload = {
        "schema_version": 1,
        "base_commit": digests["rev"] or base_commit,
        "replayed_tasks": list(replayed),
        "skipped_tasks": list(skipped),
        "skipped_env_tasks": list(skipped_env),
        "allowed_files": digests["allowed_files"],
        "allowed_files_sha": digests["allowed_files_sha"],
        "task_contracts_sha": digests["task_contracts_sha"],
    }
    proof_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return proof_path


def _overlay_epic_docs(root: Path, worktree_path: Path, epic_dir: str) -> Path:
    src_epic_dir = root / ".devtool" / "epic" / epic_dir
    epic_tasks_dir = worktree_path / ".devtool" / "epic" / epic_dir
    epic_tasks_dir.mkdir(parents=True, exist_ok=True)
    for p in sorted(src_epic_dir.iterdir()):
        if not p.is_file():
            continue
        if p.name.endswith(".vi.md") or p.name == "replay_proof.json":
            continue
        if p.name.startswith("task_") and not is_task_markdown(p):
            continue
        dest = epic_tasks_dir / p.name
        if p.resolve() != dest.resolve():
            shutil.copy2(p, dest)

    src_features_dir = root / ".devtool" / "features"
    if src_features_dir.is_dir():
        dest_features_dir = worktree_path / ".devtool" / "features"
        dest_features_dir.mkdir(parents=True, exist_ok=True)
        for p in iter_task_files(src_features_dir):
            dest = dest_features_dir / p.name
            if p.resolve() != dest.resolve():
                shutil.copy2(p, dest)
    return epic_tasks_dir


def replay_epic_in_worktree(
    root: Path,
    epic_dir: str,
    timeout: int = 600,
    replay_worktree: Path | None = None,
) -> tuple[int, list[str]]:
    """Replay all tasks of an epic inside an isolated temporary or supplied git worktree."""
    src_epic_dir = root / ".devtool" / "epic" / epic_dir
    if not src_epic_dir.is_dir():
        return 1, [f"Epic directory not found in root: {src_epic_dir}"]

    temp_worktree_dir: tempfile.TemporaryDirectory[str] | None = None
    owns_worktree = replay_worktree is None
    if replay_worktree is not None:
        worktree_path = Path(replay_worktree).resolve()
        wt_err = _validate_replay_worktree(root, worktree_path, epic_dir)
        if wt_err is not None:
            return 1, [wt_err]
    else:
        temp_worktree_dir = tempfile.TemporaryDirectory()
        worktree_path = Path(temp_worktree_dir.name).resolve() / "replay_worktree"

    try:
        if owns_worktree:
            res = subprocess.run(
                [
                    "git",
                    "-C",
                    str(root),
                    "worktree",
                    "add",
                    "--detach",
                    str(worktree_path),
                    "HEAD",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                return 1, [
                    f"Failed to create temporary git worktree: {res.stderr.strip()}"
                ]
            _bootstrap_temp_worktree(worktree_path, timeout)

        epic_tasks_dir = _overlay_epic_docs(root, worktree_path, epic_dir)
        task_files = iter_task_files(epic_tasks_dir)

        errors: list[str] = []
        skip_msgs: list[str] = []
        notes: list[str] = []
        skip_env_msgs: list[str] = []
        replayed_tasks: list[str] = []
        skipped_tasks: list[str] = []
        skipped_env_tasks: list[str] = []
        skipped_for_new_tests = False

        for task_path in task_files:
            text = task_path.read_text(encoding="utf-8")
            directives = parse_task_directives(text)
            run_directives = parse_run_directives(text)
            skip_reason = _task_skip_reason(
                worktree_path, text, directives, run_directives
            )
            if skip_reason is not None:
                skipped_tasks.append(task_path.name)
                if "test-creation" in skip_reason:
                    skipped_for_new_tests = True
                    is_test_file = test_file_rule(worktree_path)
                    prod_directives = [
                        d for d in directives if not is_test_file(d.path)
                    ]
                    if prod_directives:
                        try:
                            apply_task_directives(worktree_path, prod_directives)
                        except ContractError as err:
                            return 1, [f"{task_path.name}: {err}"]
                skip_msgs.append(f"SKIP: {task_path.name} ({skip_reason})")
                continue

            try:
                code, msgs = replay_task(
                    worktree_path,
                    task_path,
                    text,
                    run_rows=True,
                    timeout=timeout,
                    in_epic=True,
                )
            except ContractError as err:
                return 1, [f"{task_path.name}: {err}"]
            if code == 0 and msgs and all(m.startswith("SKIP:") for m in msgs):
                skipped_tasks.append(task_path.name)
                skip_msgs.extend(msgs)
            elif code == 0:
                replayed_tasks.append(task_path.name)
                notes.extend(msgs)
            elif code == EXIT_SKIPPED and any(m.startswith("SKIP_ENV:") for m in msgs):
                skipped_env_tasks.append(task_path.name)
                skip_env_msgs.extend(msgs)
            elif code == EXIT_SKIPPED:
                skipped_tasks.append(task_path.name)
                skip_msgs.extend(msgs)
            else:
                errors.extend(msgs)
                return code, errors

        base_commit = _git_head(root) or "HEAD"

        if skipped_env_tasks:
            _write_replay_proof(
                root,
                epic_dir,
                replayed_tasks,
                skipped_tasks,
                skipped_env_tasks,
                base_commit=base_commit,
            )
            return 0, ["R8 SKIP (environment)", *skip_env_msgs, *skip_msgs, *notes]

        if not replayed_tasks and skipped_tasks:
            summary = (
                "SKIP: no literal test-creation directives for (new) test files"
                if skipped_for_new_tests
                else "SKIP: no literal patch directives in epic tasks"
            )
            return 0, [summary, *skip_msgs]

        if replayed_tasks:
            _write_replay_proof(
                root,
                epic_dir,
                replayed_tasks,
                skipped_tasks,
                [],
                base_commit=base_commit,
            )

        return 0, [*skip_msgs, *notes]

    finally:
        if owns_worktree:
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(root),
                    "worktree",
                    "remove",
                    "--force",
                    str(worktree_path),
                ],
                check=False,
                capture_output=True,
            )
            if temp_worktree_dir is not None:
                temp_worktree_dir.cleanup()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("task", type=Path)
    parser.add_argument("--worktree", type=Path, default=None)
    parser.add_argument("--run-rows", action="store_true")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args(argv)

    if not args.task.is_file():
        print(f"error: task file not found: {args.task}", file=sys.stderr)
        return 2

    root = args.worktree.resolve() if args.worktree else Path.cwd().resolve()
    text = args.task.read_text(encoding="utf-8")
    try:
        code, msgs = replay_task(
            root,
            args.task,
            text,
            run_rows=args.run_rows,
            timeout=args.timeout,
        )
        if (
            args.run_rows
            and code == 0
            and msgs
            and all(m.startswith("SKIP:") for m in msgs)
        ):
            code = EXIT_SKIPPED
            msgs = [f"SKIPPED:{m[len('SKIP:') :]}" for m in msgs]
        stream = sys.stdout if code in (0, EXIT_SKIPPED) else sys.stderr
        for msg in msgs:
            print(msg, file=stream)
        return code
    except ContractError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
