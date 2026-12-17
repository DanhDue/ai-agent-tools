#!/usr/bin/env python3
"""Global PreToolUse command guard across Node, Playwright, Pytest, Flutter, Xcode, and Gradle.

Supports two host wire protocols from one stdlib script:
  - Antigravity (`hooks.json`): reads camelCase `toolCall` (`name == "run_command"`,
    `args.CommandLine`) and emits strict protojson (`decision`, optional `reason`,
    optional `overwrite`) with zero foreign keys.
  - Claude Code (`hooks/hooks.json`): reads snake_case `tool_name == "Bash"` and
    `tool_input.command` and emits `hookSpecificOutput` (`permissionDecision`,
    optional `permissionDecisionReason`, optional `updatedInput`).

Fails open cleanly on any unexpected internal exception.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SAFE_RUNNER = PLUGIN_ROOT / "scripts" / "safe_command_runner.py"
KIT_NODE_RUNNER = (
    PLUGIN_ROOT
    / "skills"
    / "web-quality-check"
    / "resources"
    / "scripts"
    / "run_safe_node_test.py"
)
LOCAL_NODE_RUNNER_REL = Path("scripts/quality/run_safe_node_test.py")

ENV_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.DOTALL)
HEREDOC_OP_RE = re.compile(r"<<-?\s*(?:'([^']+)'|\"([^\"]+)\"|([^\s;&|<>]+))")
VAR_REF_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")
PYTHON_EXE_RE = re.compile(r"^python(?:\d+(?:\.\d+)?)?$", re.IGNORECASE)

MAX_NODE_CONCURRENCY = 6
MAX_PLAYWRIGHT_WORKERS = 4
MAX_PYTEST_WORKERS = 4
MAX_FLUTTER_CONCURRENCY = 4
MAX_XCODE_WORKERS = 2
MAX_GRADLE_WORKERS = 4

SHELL_BINS = {"sh", "bash", "zsh", "dash", "ksh"}
NODE_STOP_SCAN_FLAGS = {
    "-e",
    "--eval",
    "-p",
    "--print",
    "-c",
    "--check",
    "-v",
    "--version",
}
SUPERVISED_MARKERS: tuple[str, ...] = (
    "safe_command_runner.py",
    "run_safe_node_test.py",
    "run_web_e2e.py",
    "run_playwright_harness.py",
    "scripts/verify.sh",
    "run_task_checks.py",
    "verify_polyglot_registry.py",
    "prove_epic_tests.py",
    "run_python_tests.py",
    "run_python_coverage.py",
    "run_flutter_tests.py",
    "run_host_tests_cached.py",
)
SUPERVISED_D3NEXUS_SUBCMDS = {"safe-run", "quality-check", "run-checks", "prove-tests"}


@dataclass(frozen=True)
class ShellToken:
    raw: str
    val: str
    start: int
    end: int


@dataclass(frozen=True)
class ClauseDecision:
    denied_reason: str | None = None
    rewritten: str | None = None


def _find_node_runner(base_dir: Path) -> Path:
    cur = base_dir.resolve()
    for candidate_root in (cur, *cur.parents):
        cand = candidate_root / LOCAL_NODE_RUNNER_REL
        if cand.is_file():
            return cand
    return KIT_NODE_RUNNER


def _consume_heredoc_body(text: str, nl_idx: int, delimiters: Sequence[str]) -> int:
    pos = nl_idx + 1
    for delim in delimiters:
        while pos < len(text):
            next_nl = text.find("\n", pos)
            line_end = len(text) if next_nl == -1 else next_nl
            line = text[pos:line_end]
            if line.strip() == delim:
                pos = line_end if next_nl == -1 else next_nl + 1
                break
            pos = len(text) if next_nl == -1 else next_nl + 1
    return pos


def split_top_level_clauses(cmd_line: str) -> list[tuple[str, str]]:
    """Split shell text across top-level `&&`, `||`, `;`, and newlines."""
    clauses: list[tuple[str, str]] = []
    n = len(cmd_line)
    start = 0
    idx = 0
    in_single = False
    in_double = False
    paren_depth = 0
    pending_heredocs: list[str] = []

    while idx < n:
        ch = cmd_line[idx]
        if in_single:
            if ch == "'":
                in_single = False
            idx += 1
            continue
        if in_double:
            if ch == "\\" and idx + 1 < n:
                idx += 2
                continue
            if ch == '"':
                in_double = False
            idx += 1
            continue

        if ch == "\\":
            idx += 2 if idx + 1 < n else 1
            continue
        if ch == "'":
            in_single = True
            idx += 1
            continue
        if ch == '"':
            in_double = True
            idx += 1
            continue
        if ch == "(":
            paren_depth += 1
            idx += 1
            continue
        if ch == ")" and paren_depth > 0:
            paren_depth -= 1
            idx += 1
            continue

        if (
            paren_depth == 0
            and cmd_line.startswith("<<", idx)
            and not cmd_line.startswith("<<<", idx)
        ):
            m = HEREDOC_OP_RE.match(cmd_line, idx)
            if m:
                delim = m.group(1) or m.group(2) or m.group(3) or ""
                if delim:
                    pending_heredocs.append(delim)
                idx = m.end()
                continue

        if paren_depth == 0:
            if cmd_line.startswith("&&", idx) or cmd_line.startswith("||", idx):
                clauses.append((cmd_line[start:idx], cmd_line[idx : idx + 2]))
                idx += 2
                start = idx
                continue
            if ch == ";":
                clauses.append((cmd_line[start:idx], ";"))
                idx += 1
                start = idx
                continue
            if ch == "\n":
                if pending_heredocs:
                    end_hd = _consume_heredoc_body(cmd_line, idx, pending_heredocs)
                    pending_heredocs.clear()
                    sep = "\n" if end_hd > 0 and cmd_line[end_hd - 1] == "\n" else ""
                    body_end = end_hd - 1 if sep else end_hd
                    clauses.append((cmd_line[start:body_end], sep))
                    idx = end_hd
                    start = idx
                    continue
                clauses.append((cmd_line[start:idx], "\n"))
                idx += 1
                start = idx
                continue
        idx += 1

    if start < n or not clauses:
        clauses.append((cmd_line[start:], ""))
    return clauses


def _split_first_top_level_pipe(clause: str) -> tuple[str, str] | None:
    """Return `(left_stage, pipe_and_rest)` if a top-level `|` exists."""
    in_single = False
    in_double = False
    paren_depth = 0
    idx = 0
    n = len(clause)
    while idx < n:
        ch = clause[idx]
        if in_single:
            if ch == "'":
                in_single = False
            idx += 1
            continue
        if in_double:
            if ch == "\\" and idx + 1 < n:
                idx += 2
                continue
            if ch == '"':
                in_double = False
            idx += 1
            continue
        if ch == "\\":
            idx += 2
            continue
        if ch == "'":
            in_single = True
            idx += 1
            continue
        if ch == '"':
            in_double = True
            idx += 1
            continue
        if ch == "(":
            paren_depth += 1
            idx += 1
            continue
        if ch == ")" and paren_depth > 0:
            paren_depth -= 1
            idx += 1
            continue
        if paren_depth == 0 and ch == "|" and not clause.startswith("||", idx):
            return (clause[:idx], clause[idx:])
        idx += 1
    return None


def tokenize_clause(clause: str) -> list[ShellToken]:
    """Tokenize a single shell clause while preserving raw token slices."""
    tokens: list[ShellToken] = []
    n = len(clause)
    idx = 0
    while idx < n:
        while idx < n and clause[idx] in " \t\r":
            idx += 1
        if idx >= n or clause[idx] == "#":
            break
        tok_start = idx
        val_chars: list[str] = []
        in_single = False
        in_double = False
        while idx < n:
            ch = clause[idx]
            if in_single:
                if ch == "'":
                    in_single = False
                else:
                    val_chars.append(ch)
                idx += 1
                continue
            if in_double:
                if (
                    ch == "\\"
                    and idx + 1 < n
                    and clause[idx + 1] in {'"', "\\", "$", "`", "\n"}
                ):
                    if clause[idx + 1] != "\n":
                        val_chars.append(clause[idx + 1])
                    idx += 2
                    continue
                if ch == '"':
                    in_double = False
                else:
                    val_chars.append(ch)
                idx += 1
                continue
            if ch in " \t\r":
                break
            if ch == "\\" and idx + 1 < n:
                if clause[idx + 1] != "\n":
                    val_chars.append(clause[idx + 1])
                idx += 2
                continue
            if ch == "'":
                in_single = True
                idx += 1
                continue
            if ch == '"':
                in_double = True
                idx += 1
                continue
            val_chars.append(ch)
            idx += 1
        tokens.append(
            ShellToken(
                raw=clause[tok_start:idx],
                val="".join(val_chars),
                start=tok_start,
                end=idx,
            )
        )
    return tokens


def _has_top_level_pipe_or_bg(clause: str) -> bool:
    in_single = False
    in_double = False
    paren_depth = 0
    idx = 0
    n = len(clause)
    while idx < n:
        ch = clause[idx]
        if in_single:
            if ch == "'":
                in_single = False
            idx += 1
            continue
        if in_double:
            if ch == "\\" and idx + 1 < n:
                idx += 2
                continue
            if ch == '"':
                in_double = False
            idx += 1
            continue
        if ch == "\\":
            idx += 2
            continue
        if ch == "'":
            in_single = True
            idx += 1
            continue
        if ch == '"':
            in_double = True
            idx += 1
            continue
        if ch == "(":
            paren_depth += 1
            idx += 1
            continue
        if ch == ")" and paren_depth > 0:
            paren_depth -= 1
            idx += 1
            continue
        if paren_depth == 0:
            if ch == "|" and not clause.startswith("||", idx):
                return True
            if (
                ch == "&"
                and not clause.startswith("&&", idx)
                and (idx == 0 or clause[idx - 1] not in {">", "<"})
                and (idx + 1 >= n or clause[idx + 1] != ">")
            ):
                return True
        idx += 1
    return False


def _strip_single_quoted(text: str) -> str:
    """Remove single-quoted literal contents so `'node --test'` in commit messages never matches."""
    out: list[str] = []
    in_single = False
    in_double = False
    idx = 0
    n = len(text)
    while idx < n:
        ch = text[idx]
        if in_single:
            if ch == "'":
                in_single = False
                out.append("''")
            idx += 1
            continue
        if in_double:
            if ch == "\\" and idx + 1 < n:
                out.append(text[idx : idx + 2])
                idx += 2
                continue
            if ch == '"':
                in_double = False
            out.append(ch)
            idx += 1
            continue
        if ch == "\\" and idx + 1 < n:
            out.append(text[idx : idx + 2])
            idx += 2
            continue
        if ch == "'":
            in_single = True
            idx += 1
            continue
        if ch == '"':
            in_double = True
        out.append(ch)
        idx += 1
    return "".join(out)


def _contains_raw_node_test_text(snippet: str) -> bool:
    cleaned = _strip_single_quoted(snippet)
    if "run_safe_node_test.py" in cleaned or "safe_command_runner.py" in cleaned:
        return False
    return bool(re.search(r"(?:^|[\s(;|&`])node\b[^\n;|&`]*\s--test(?:\b|=)", cleaned))


def _has_active_command_substitution(clause: str) -> bool:
    in_single = False
    idx = 0
    n = len(clause)
    while idx < n:
        ch = clause[idx]
        if in_single:
            if ch == "'":
                in_single = False
            idx += 1
            continue
        if ch == "\\" and idx + 1 < n:
            idx += 2
            continue
        if ch == "'":
            in_single = True
            idx += 1
            continue
        if ch == "`" or clause.startswith("$(", idx):
            return True
        idx += 1
    return False


def _check_embedded_subshell_hazards(clause: str) -> str | None:
    if _has_active_command_substitution(clause) and _contains_raw_node_test_text(
        clause
    ):
        return (
            "Unguarded 'node --test' inside command substitution cannot be safely rewritten. "
            "Invoke 'd3nexus safe-run --profile node -- <test-files>' directly."
        )
    stripped = clause.lstrip()
    if stripped.startswith("(") and _contains_raw_node_test_text(stripped):
        return (
            "Unguarded 'node --test' inside subshell '(...)' cannot be safely rewritten. "
            "Invoke 'd3nexus safe-run --profile node -- <test-files>' directly."
        )
    if _has_top_level_pipe_or_bg(clause) and _contains_raw_node_test_text(clause):
        return (
            "Unguarded 'node --test' attached to a shell pipe or background operator is blocked. "
            "Invoke 'd3nexus safe-run --profile node -- <test-files>' directly."
        )
    return None


def _expand_tracked_vars(raw_path: str, env_map: dict[str, str]) -> str:
    def _repl(m: re.Match[str]) -> str:
        key = m.group(1) or m.group(2) or ""
        return env_map.get(key, os.environ.get(key, m.group(0)))

    expanded = VAR_REF_RE.sub(_repl, raw_path)
    return os.path.expanduser(expanded)


def _split_leading_env(tokens: Sequence[ShellToken]) -> int:
    idx = 0
    while idx < len(tokens) and ENV_ASSIGN_RE.match(tokens[idx].val):
        idx += 1
    return idx


def _is_node_test_invocation(arg_tokens: Sequence[ShellToken]) -> bool:
    for tok in arg_tokens:
        if tok.val in NODE_STOP_SCAN_FLAGS:
            return False
        if tok.val in {"--test", "--test-only"}:
            return True
    return False


def _check_node_test_hazards(arg_tokens: Sequence[ShellToken]) -> str | None:
    idx = 0
    while idx < len(arg_tokens):
        val = arg_tokens[idx].val
        if val.startswith("--test-timeout="):
            if val.split("=", 1)[1] == "0":
                return "Unbounded '--test-timeout=0' is prohibited; use bounded timeouts via run_safe_node_test.py."
        elif val == "--test-timeout" and idx + 1 < len(arg_tokens):
            if arg_tokens[idx + 1].val == "0":
                return "Unbounded '--test-timeout 0' is prohibited; use bounded timeouts via run_safe_node_test.py."
            idx += 1
        elif val.startswith("--test-concurrency="):
            num = val.split("=", 1)[1]
            if num == "0" or (num.isdigit() and int(num) > MAX_NODE_CONCURRENCY):
                return (
                    f"Hazardous '{val}' is prohibited (allowed: 1..{MAX_NODE_CONCURRENCY}); "
                    "use run_safe_node_test.py."
                )
        elif val == "--test-concurrency" and idx + 1 < len(arg_tokens):
            num = arg_tokens[idx + 1].val
            if num == "0" or (num.isdigit() and int(num) > MAX_NODE_CONCURRENCY):
                return (
                    f"Hazardous '--test-concurrency {num}' is prohibited "
                    f"(allowed: 1..{MAX_NODE_CONCURRENCY}); use run_safe_node_test.py."
                )
            idx += 1
        idx += 1
    return None


def _check_playwright_hazards(arg_tokens: Sequence[ShellToken]) -> str | None:
    idx = 0
    while idx < len(arg_tokens):
        val = arg_tokens[idx].val
        if val.startswith("--timeout="):
            if val.split("=", 1)[1] == "0":
                return "Unbounded Playwright '--timeout=0' is prohibited."
        elif val == "--timeout" and idx + 1 < len(arg_tokens):
            if arg_tokens[idx + 1].val == "0":
                return "Unbounded Playwright '--timeout 0' is prohibited."
            idx += 1
        elif val.startswith("--workers="):
            w = val.split("=", 1)[1]
            if (
                w == "0"
                or w.endswith("%")
                or (w.isdigit() and int(w) > MAX_PLAYWRIGHT_WORKERS)
            ):
                return f"Hazardous Playwright '{val}' is prohibited (max {MAX_PLAYWRIGHT_WORKERS} workers)."
        elif val in {"--workers", "-j"} and idx + 1 < len(arg_tokens):
            w = arg_tokens[idx + 1].val
            if (
                w == "0"
                or w.endswith("%")
                or (w.isdigit() and int(w) > MAX_PLAYWRIGHT_WORKERS)
            ):
                return f"Hazardous Playwright '{val} {w}' is prohibited (max {MAX_PLAYWRIGHT_WORKERS} workers)."
            idx += 1
        idx += 1
    return None


def _check_pytest_hazards(arg_tokens: Sequence[ShellToken]) -> str | None:
    idx = 0
    while idx < len(arg_tokens):
        val = arg_tokens[idx].val
        if val.startswith("--timeout="):
            if val.split("=", 1)[1] == "0":
                return "Unbounded pytest '--timeout=0' is prohibited."
        elif val == "--timeout" and idx + 1 < len(arg_tokens):
            if arg_tokens[idx + 1].val == "0":
                return "Unbounded pytest '--timeout 0' is prohibited."
            idx += 1
        elif val == "-n" and idx + 1 < len(arg_tokens):
            w = arg_tokens[idx + 1].val
            if w in {"auto", "logical"} or (
                w.isdigit() and int(w) > MAX_PYTEST_WORKERS
            ):
                return (
                    f"Unbounded or excessive pytest '-n {w}' is prohibited "
                    f"(allowed: '-n 0' serial or 1..{MAX_PYTEST_WORKERS})."
                )
            idx += 1
        elif val.startswith("-n") and len(val) > 2:
            w = val[2:]
            if w in {"auto", "logical"} or (
                w.isdigit() and int(w) > MAX_PYTEST_WORKERS
            ):
                return (
                    f"Unbounded or excessive pytest '{val}' is prohibited "
                    f"(allowed: '-n 0' serial or 1..{MAX_PYTEST_WORKERS})."
                )
        elif val.startswith("--numprocesses="):
            w = val.split("=", 1)[1]
            if w in {"auto", "logical"} or (
                w.isdigit() and int(w) > MAX_PYTEST_WORKERS
            ):
                return f"Hazardous pytest '{val}' is prohibited (max {MAX_PYTEST_WORKERS} workers)."
        elif val == "--numprocesses" and idx + 1 < len(arg_tokens):
            w = arg_tokens[idx + 1].val
            if w in {"auto", "logical"} or (
                w.isdigit() and int(w) > MAX_PYTEST_WORKERS
            ):
                return f"Hazardous pytest '--numprocesses {w}' is prohibited (max {MAX_PYTEST_WORKERS} workers)."
            idx += 1
        idx += 1
    return None


def _check_flutter_hazards(arg_tokens: Sequence[ShellToken]) -> str | None:
    idx = 0
    while idx < len(arg_tokens):
        val = arg_tokens[idx].val
        if val.startswith("--timeout="):
            t = val.split("=", 1)[1].lower()
            if t in {"0", "none"}:
                return f"Unbounded Flutter/Dart '{val}' is prohibited."
        elif val == "--timeout" and idx + 1 < len(arg_tokens):
            t = arg_tokens[idx + 1].val.lower()
            if t in {"0", "none"}:
                return f"Unbounded Flutter/Dart '--timeout {arg_tokens[idx + 1].val}' is prohibited."
            idx += 1
        elif val.startswith("--concurrency="):
            c = val.split("=", 1)[1]
            if c == "0" or (c.isdigit() and int(c) > MAX_FLUTTER_CONCURRENCY):
                return f"Hazardous Flutter/Dart '{val}' is prohibited (max {MAX_FLUTTER_CONCURRENCY})."
        elif val in {"--concurrency", "-j"} and idx + 1 < len(arg_tokens):
            c = arg_tokens[idx + 1].val
            if c == "0" or (c.isdigit() and int(c) > MAX_FLUTTER_CONCURRENCY):
                return f"Hazardous Flutter/Dart '{val} {c}' is prohibited (max {MAX_FLUTTER_CONCURRENCY})."
            idx += 1
        idx += 1
    return None


def _check_xcodebuild_hazards(arg_tokens: Sequence[ShellToken]) -> str | None:
    idx = 0
    while idx < len(arg_tokens):
        val = arg_tokens[idx].val
        if val == "-parallel-testing-worker-count" and idx + 1 < len(arg_tokens):
            w = arg_tokens[idx + 1].val
            if w == "0" or (w.isdigit() and int(w) > MAX_XCODE_WORKERS):
                return f"Hazardous xcodebuild '-parallel-testing-worker-count {w}' is prohibited (max {MAX_XCODE_WORKERS})."
            idx += 1
        elif val == "-maximum-concurrent-test-simulator-destinations" and idx + 1 < len(
            arg_tokens
        ):
            d = arg_tokens[idx + 1].val
            if d == "0" or (d.isdigit() and int(d) > MAX_XCODE_WORKERS):
                return (
                    f"Hazardous xcodebuild '-maximum-concurrent-test-simulator-destinations {d}' "
                    f"is prohibited (max {MAX_XCODE_WORKERS})."
                )
            idx += 1
        idx += 1
    return None


def _check_gradle_hazards(arg_tokens: Sequence[ShellToken]) -> str | None:
    idx = 0
    while idx < len(arg_tokens):
        val = arg_tokens[idx].val
        if val.startswith("--max-workers="):
            w = val.split("=", 1)[1]
            if w == "0" or (w.isdigit() and int(w) > MAX_GRADLE_WORKERS):
                return f"Hazardous Gradle '{val}' is prohibited (max {MAX_GRADLE_WORKERS})."
        elif val == "--max-workers" and idx + 1 < len(arg_tokens):
            w = arg_tokens[idx + 1].val
            if w == "0" or (w.isdigit() and int(w) > MAX_GRADLE_WORKERS):
                return f"Hazardous Gradle '--max-workers {w}' is prohibited (max {MAX_GRADLE_WORKERS})."
            idx += 1
        idx += 1
    return None


def _wrap_safe_runner(
    clause: str,
    tokens: Sequence[ShellToken],
    cmd_idx: int,
    profile: str,
) -> ClauseDecision:
    prefix = clause[: tokens[cmd_idx].start]
    raw_cmd = " ".join(t.raw for t in tokens[cmd_idx:])
    trailing = clause[tokens[-1].end :]
    rewritten = (
        f'{prefix}python3 "{SAFE_RUNNER}" --profile {profile} -- {raw_cmd}{trailing}'
    )
    return ClauseDecision(rewritten=rewritten)


def _rewrite_raw_node_clause(
    clause: str,
    tokens: Sequence[ShellToken],
    cmd_idx: int,
    effective_cwd: Path,
) -> ClauseDecision:
    arg_tokens = tokens[cmd_idx + 1 :]
    if not _is_node_test_invocation(arg_tokens):
        return ClauseDecision()

    hazard = _check_node_test_hazards(arg_tokens)
    if hazard is not None:
        return ClauseDecision(denied_reason=hazard)

    runner_path = _find_node_runner(effective_cwd)
    prefix = clause[: tokens[cmd_idx].start]
    exe_tok = tokens[cmd_idx]
    node_bin_part = f" --node-bin {exe_tok.raw}" if exe_tok.val != "node" else ""

    kept_raws = [
        tok.raw
        for tok in arg_tokens
        if tok.val not in {"--experimental-strip-types", "--test"}
    ]
    if not kept_raws:
        kept_raws = ["--test"]

    trailing = clause[tokens[-1].end :]
    rewritten = (
        f'{prefix}python3 "{runner_path}"{node_bin_part} -- '
        + " ".join(kept_raws)
        + trailing
    )
    return ClauseDecision(rewritten=rewritten)


def _parse_npm_test_target(
    arg_tokens: Sequence[ShellToken],
) -> tuple[str | None, str | None, list[ShellToken]]:
    prefix_dir: str | None = None
    subcmd: str | None = None
    script_name: str | None = None
    extra_after_dash: list[ShellToken] = []
    idx = 0
    while idx < len(arg_tokens):
        val = arg_tokens[idx].val
        if val == "--":
            extra_after_dash = list(arg_tokens[idx + 1 :])
            break
        if val in {"--prefix", "-C"} and idx + 1 < len(arg_tokens):
            prefix_dir = arg_tokens[idx + 1].val
            idx += 2
            continue
        if val.startswith("--prefix="):
            prefix_dir = val.split("=", 1)[1]
            idx += 1
            continue
        if val.startswith("-"):
            idx += 1
            continue
        if subcmd is None:
            subcmd = val
            if subcmd in {"test", "t", "tst"}:
                script_name = "test"
            elif subcmd in {"run", "run-script"} and idx + 1 < len(arg_tokens):
                cand = arg_tokens[idx + 1].val
                if cand == "test" or cand.startswith("test:"):
                    script_name = cand
                idx += 1
        idx += 1
    return (prefix_dir, script_name, extra_after_dash)


def _evaluate_npm_clause(
    clause: str,
    tokens: Sequence[ShellToken],
    cmd_idx: int,
    effective_cwd: Path,
    env_map: dict[str, str],
) -> ClauseDecision:
    prefix_raw, script_name, extra_tokens = _parse_npm_test_target(
        tokens[cmd_idx + 1 :]
    )
    if script_name is None:
        return ClauseDecision()

    hazard = _check_node_test_hazards(extra_tokens)
    if hazard is not None:
        return ClauseDecision(denied_reason=hazard)

    pkg_dir = (
        (effective_cwd / _expand_tracked_vars(prefix_raw, env_map)).resolve()
        if prefix_raw
        else effective_cwd.resolve()
    )
    pkg_json_path = pkg_dir / "package.json"
    if not pkg_json_path.is_file():
        return ClauseDecision()

    try:
        manifest = json.loads(pkg_json_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ClauseDecision()

    scripts = manifest.get("scripts") if isinstance(manifest, dict) else None
    script_cmd = scripts.get(script_name, "") if isinstance(scripts, dict) else ""
    if not isinstance(script_cmd, str) or not script_cmd.strip():
        return ClauseDecision()

    if any(m in script_cmd for m in SUPERVISED_MARKERS) or "safe-run" in script_cmd:
        return ClauseDecision()

    script_tokens = tokenize_clause(script_cmd)
    s_cmd_idx = _split_leading_env(script_tokens)
    if s_cmd_idx >= len(script_tokens):
        return ClauseDecision()
    if Path(script_tokens[s_cmd_idx].val).name != "node":
        return ClauseDecision()
    s_args = script_tokens[s_cmd_idx + 1 :]
    if not _is_node_test_invocation(s_args):
        return ClauseDecision()

    runner_path = _find_node_runner(pkg_dir)
    prefix = clause[: tokens[cmd_idx].start]
    script_env = "".join(f"{t.raw} " for t in script_tokens[:s_cmd_idx])
    target_tokens = (
        [t.raw for t in extra_tokens]
        if extra_tokens
        else [
            t.raw
            for t in s_args
            if t.val not in {"--experimental-strip-types", "--test"}
        ]
    )
    if not target_tokens:
        target_tokens = ["--test"]
    trailing = clause[tokens[-1].end :]
    rewritten = (
        f'{prefix}{script_env}python3 "{runner_path}" --cwd "{pkg_dir}" -- '
        + " ".join(target_tokens)
        + trailing
    )
    return ClauseDecision(rewritten=rewritten)


def _find_playwright_test_args(
    tokens: Sequence[ShellToken], cmd_idx: int
) -> Sequence[ShellToken] | None:
    exe_name = Path(tokens[cmd_idx].val).name
    rest = tokens[cmd_idx + 1 :]
    if exe_name == "playwright":
        return rest[1:] if (rest and rest[0].val == "test") else None
    if exe_name == "npx":
        idx = 0
        while idx < len(rest):
            val = rest[idx].val
            if val in {"-p", "--package"} and idx + 1 < len(rest):
                idx += 2
                continue
            if val.startswith("-"):
                idx += 1
                continue
            break
        if (
            idx + 1 < len(rest)
            and Path(rest[idx].val).name == "playwright"
            and rest[idx + 1].val == "test"
        ):
            return rest[idx + 2 :]
    return None


def _find_pytest_args(
    tokens: Sequence[ShellToken], cmd_idx: int
) -> Sequence[ShellToken] | None:
    idx = cmd_idx
    if Path(tokens[idx].val).name == "nice":
        idx += 1
        if idx < len(tokens) and tokens[idx].val == "-n" and idx + 1 < len(tokens):
            idx += 2
        elif idx < len(tokens) and tokens[idx].val.startswith("-"):
            idx += 1
    if idx >= len(tokens):
        return None

    exe_name = Path(tokens[idx].val).name
    if exe_name == "pytest":
        return tokens[idx + 1 :]
    if PYTHON_EXE_RE.match(exe_name) is not None:
        rest = tokens[idx + 1 :]
        if len(rest) >= 2 and rest[0].val == "-m" and rest[1].val == "pytest":
            return rest[2:]
        return None
    if exe_name == "uv":
        for pos in range(idx + 1, len(tokens)):
            if Path(tokens[pos].val).name == "pytest":
                return tokens[pos + 1 :]
    return None


def _find_flutter_or_dart_test_args(
    tokens: Sequence[ShellToken], cmd_idx: int
) -> Sequence[ShellToken] | None:
    idx = cmd_idx
    if Path(tokens[idx].val).name == "fvm":
        idx += 1
    if idx + 1 >= len(tokens):
        return None
    exe_name = Path(tokens[idx].val).name
    if exe_name in {"flutter", "dart"} and tokens[idx + 1].val == "test":
        return tokens[idx + 2 :]
    return None


def _find_xcodebuild_test_args(
    tokens: Sequence[ShellToken], cmd_idx: int
) -> Sequence[ShellToken] | None:
    if Path(tokens[cmd_idx].val).name != "xcodebuild":
        return None
    rest = tokens[cmd_idx + 1 :]
    flags_with_arg = {
        "-workspace",
        "-project",
        "-scheme",
        "-destination",
        "-configuration",
        "-sdk",
        "-derivedDataPath",
        "-resultBundlePath",
        "-testPlan",
        "-only-testing",
        "-skip-testing",
        "-parallel-testing-worker-count",
        "-maximum-concurrent-test-simulator-destinations",
    }
    has_test_action = False
    idx = 0
    while idx < len(rest):
        val = rest[idx].val
        if val in flags_with_arg:
            idx += 2
            continue
        if val in {"test", "test-without-building"}:
            has_test_action = True
        idx += 1
    return rest if has_test_action else None


def _is_gradle_test_task(tok: str) -> bool:
    base = tok.rsplit(":", 1)[-1]
    if base in {"test", "check", "jacocoTestReport", "connectedCheck"}:
        return True
    return base.endswith("Test") or base.startswith(("testDebug", "testRelease"))


def _evaluate_supervised_clause(
    tokens: Sequence[ShellToken], cmd_idx: int
) -> str | None:
    tail = tokens[cmd_idx + 1 :]
    for checker in (
        _check_node_test_hazards,
        _check_playwright_hazards,
        _check_pytest_hazards,
        _check_flutter_hazards,
        _check_xcodebuild_hazards,
        _check_gradle_hazards,
    ):
        err = checker(tail)
        if err is not None:
            return err
    return None


def _is_already_supervised(tokens: Sequence[ShellToken], cmd_idx: int) -> bool:
    joined = " ".join(t.val for t in tokens[cmd_idx:])
    if any(marker in joined for marker in SUPERVISED_MARKERS):
        return True
    exe_name = Path(tokens[cmd_idx].val).name
    return bool(
        exe_name == "d3nexus"
        and cmd_idx + 1 < len(tokens)
        and tokens[cmd_idx + 1].val in SUPERVISED_D3NEXUS_SUBCMDS
    )


def _evaluate_clause(
    clause: str,
    effective_cwd: Path,
    env_map: dict[str, str],
) -> tuple[ClauseDecision, Path]:
    embedded_err = _check_embedded_subshell_hazards(clause)
    if embedded_err is not None:
        return (ClauseDecision(denied_reason=embedded_err), effective_cwd)

    pipe_split = _split_first_top_level_pipe(clause)
    if pipe_split is not None:
        left_stage, pipe_tail = pipe_split
        left_dec, next_cwd = _evaluate_clause(left_stage, effective_cwd, env_map)
        if left_dec.denied_reason is not None:
            return (left_dec, next_cwd)
        if left_dec.rewritten is not None:
            return (ClauseDecision(rewritten=left_dec.rewritten + pipe_tail), next_cwd)
        return (ClauseDecision(), next_cwd)

    header_line = clause.split("\n", 1)[0]
    heredoc_body = clause.split("\n", 1)[1] if "\n" in clause else ""
    tokens = tokenize_clause(header_line)
    if not tokens:
        return (ClauseDecision(), effective_cwd)

    cmd_idx = _split_leading_env(tokens)
    local_env = dict(env_map)
    for tok in tokens[:cmd_idx]:
        m = ENV_ASSIGN_RE.match(tok.val)
        if m:
            local_env[m.group(1)] = _expand_tracked_vars(m.group(2), local_env)

    if cmd_idx >= len(tokens):
        env_map.update(local_env)
        return (ClauseDecision(), effective_cwd)

    if local_env.get("D3NEXUS_BYPASS_SAFE_RUNNER") == "1":
        return (ClauseDecision(), effective_cwd)

    exe_name = Path(tokens[cmd_idx].val).name

    if exe_name == "cd":
        target = tokens[cmd_idx + 1].val if cmd_idx + 1 < len(tokens) else "~"
        expanded = _expand_tracked_vars(target, local_env)
        next_cwd = (effective_cwd / expanded).resolve()
        return (ClauseDecision(), next_cwd)

    if exe_name in SHELL_BINS:
        if heredoc_body and _contains_raw_node_test_text(heredoc_body):
            return (
                ClauseDecision(
                    denied_reason=(
                        "Unguarded 'node --test' inside shell heredoc is blocked. "
                        "Invoke 'd3nexus safe-run --profile node -- <test-files>' directly."
                    )
                ),
                effective_cwd,
            )
        for idx, tok in enumerate(tokens[cmd_idx + 1 :]):
            if tok.val in {"-c", "-lc", "-ic"} and idx + 1 < len(tokens[cmd_idx + 1 :]):
                script_arg = tokens[cmd_idx + 1 :][idx + 1].val
                if _contains_raw_node_test_text(script_arg):
                    return (
                        ClauseDecision(
                            denied_reason=(
                                f"Unguarded 'node --test' inside '{exe_name} {tok.val}' is blocked. "
                                "Invoke 'd3nexus safe-run --profile node -- <test-files>' directly."
                            )
                        ),
                        effective_cwd,
                    )
        return (ClauseDecision(), effective_cwd)

    if heredoc_body:
        return (ClauseDecision(), effective_cwd)

    if _is_already_supervised(tokens, cmd_idx):
        sup_err = _evaluate_supervised_clause(tokens, cmd_idx)
        if sup_err is not None:
            return (ClauseDecision(denied_reason=sup_err), effective_cwd)
        return (ClauseDecision(), effective_cwd)

    if exe_name == "node":
        return (
            _rewrite_raw_node_clause(clause, tokens, cmd_idx, effective_cwd),
            effective_cwd,
        )

    if exe_name == "npm":
        return (
            _evaluate_npm_clause(clause, tokens, cmd_idx, effective_cwd, local_env),
            effective_cwd,
        )

    pw_args = _find_playwright_test_args(tokens, cmd_idx)
    if pw_args is not None:
        pw_err = _check_playwright_hazards(pw_args)
        if pw_err is not None:
            return (ClauseDecision(denied_reason=pw_err), effective_cwd)
        return (_wrap_safe_runner(clause, tokens, cmd_idx, "playwright"), effective_cwd)

    pytest_args = _find_pytest_args(tokens, cmd_idx)
    if pytest_args is not None:
        py_err = _check_pytest_hazards(pytest_args)
        if py_err is not None:
            return (ClauseDecision(denied_reason=py_err), effective_cwd)
        return (_wrap_safe_runner(clause, tokens, cmd_idx, "pytest"), effective_cwd)

    fl_args = _find_flutter_or_dart_test_args(tokens, cmd_idx)
    if fl_args is not None:
        fl_err = _check_flutter_hazards(fl_args)
        if fl_err is not None:
            return (ClauseDecision(denied_reason=fl_err), effective_cwd)
        return (_wrap_safe_runner(clause, tokens, cmd_idx, "flutter"), effective_cwd)

    xc_args = _find_xcodebuild_test_args(tokens, cmd_idx)
    if xc_args is not None:
        xc_err = _check_xcodebuild_hazards(xc_args)
        if xc_err is not None:
            return (ClauseDecision(denied_reason=xc_err), effective_cwd)
        return (_wrap_safe_runner(clause, tokens, cmd_idx, "xcodebuild"), effective_cwd)

    if exe_name in {"gradlew", "gradle"}:
        gr_args = tokens[cmd_idx + 1 :]
        gr_err = _check_gradle_hazards(gr_args)
        if gr_err is not None:
            return (ClauseDecision(denied_reason=gr_err), effective_cwd)
        if any(
            not t.val.startswith("-") and _is_gradle_test_task(t.val) for t in gr_args
        ):
            return (_wrap_safe_runner(clause, tokens, cmd_idx, "gradle"), effective_cwd)

    return (ClauseDecision(), effective_cwd)


def evaluate_command_line(cmd_line: str, cwd: Path) -> ClauseDecision:
    if os.environ.get("D3NEXUS_BYPASS_SAFE_RUNNER") == "1":
        return ClauseDecision()
    effective_cwd = cwd.resolve()
    env_map: dict[str, str] = {}
    clauses = split_top_level_clauses(cmd_line)
    out_parts: list[str] = []
    changed = False

    for clause_text, sep in clauses:
        decision, effective_cwd = _evaluate_clause(clause_text, effective_cwd, env_map)
        if decision.denied_reason is not None:
            return ClauseDecision(denied_reason=decision.denied_reason)
        if decision.rewritten is not None and decision.rewritten != clause_text:
            out_parts.append(decision.rewritten + sep)
            changed = True
        else:
            out_parts.append(clause_text + sep)

    if changed:
        return ClauseDecision(rewritten="".join(out_parts))
    return ClauseDecision()


def _format_antigravity_result(dec: ClauseDecision) -> dict[str, Any]:
    if dec.denied_reason is not None:
        return {"decision": "deny", "reason": dec.denied_reason}
    if dec.rewritten is not None:
        return {"decision": "allow", "overwrite": {"CommandLine": dec.rewritten}}
    return {"decision": "allow"}


def _format_claude_result(
    dec: ClauseDecision, orig_tool_input: dict[str, Any]
) -> dict[str, Any]:
    if dec.denied_reason is not None:
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": dec.denied_reason,
            }
        }
    if dec.rewritten is not None:
        updated = dict(orig_tool_input)
        updated["command"] = dec.rewritten
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow",
                "updatedInput": updated,
            }
        }
    return {}


def evaluate_hook_payload(payload: dict[str, Any]) -> dict[str, Any]:
    raw_cwd = payload.get("cwd")
    cwd = (
        Path(raw_cwd).resolve()
        if isinstance(raw_cwd, str) and raw_cwd.strip()
        else PLUGIN_ROOT
    )

    if "toolCall" in payload:
        tool_call = payload.get("toolCall")
        if not isinstance(tool_call, dict) or tool_call.get("name") != "run_command":
            return {"decision": "allow"}
        args = tool_call.get("args")
        cmd_line = args.get("CommandLine") if isinstance(args, dict) else None
        if not isinstance(cmd_line, str) or not cmd_line.strip():
            return {"decision": "allow"}
        return _format_antigravity_result(evaluate_command_line(cmd_line, cwd))

    if "tool_name" in payload:
        if payload.get("tool_name") != "Bash":
            return {}
        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict):
            return {}
        cmd_line = tool_input.get("command")
        if not isinstance(cmd_line, str) or not cmd_line.strip():
            return {}
        return _format_claude_result(evaluate_command_line(cmd_line, cwd), tool_input)

    return {} if os.environ.get("CLAUDE_PLUGIN_ROOT") else {"decision": "allow"}


def main() -> int:
    fallback: dict[str, Any] = (
        {} if os.environ.get("CLAUDE_PLUGIN_ROOT") else {"decision": "allow"}
    )
    try:
        raw_stdin = sys.stdin.read()
        if not raw_stdin.strip():
            sys.stdout.write(json.dumps(fallback) + "\n")
            return 0
        payload = json.loads(raw_stdin)
        result = evaluate_hook_payload(payload if isinstance(payload, dict) else {})
        sys.stdout.write(json.dumps(result) + "\n")
        return 0
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"[pre_tool_command_guard] fail-open error: {exc}\n")
        sys.stdout.write(json.dumps(fallback) + "\n")
        return 0


if __name__ == "__main__":
    sys.exit(main())
