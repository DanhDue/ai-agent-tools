#!/usr/bin/env python3
"""Run six small tasks with the old and the new skill texts, and report what the new texts changed.

`check` validates the cases, `run` stores the replies of one arm, `judge` lets a blind judge grade
the replies of two arms, and `report` writes `report.md` from the stored data. README.md describes
the isolation of a run and the layout of the results.

Exit codes: 0 done, 1 a problem that a person has to look at, 3 stopped because of the quota (the
same command goes on later).
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import random
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

MODEL = "claude-sonnet-5-5"
JUDGE_MODEL = "claude-opus-5-5"
EFFORT = "high"
RUNS = 3
RUN_TIMEOUT_SECS = 1800
EXIT_DONE, EXIT_PROBLEM, EXIT_QUOTA = 0, 1, 3

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCRIPTS = REPO / "scripts"
DEFAULT_RESULTS = REPO / "evals" / "results"
DEFAULT_QUOTA_COMMAND = [
    sys.executable,
    str(SCRIPTS / "dev_config.py"),
    "quota-check",
    "--review",
    "--json",
]
WORKTREE = "worktree"
SANDBOX = {
    "sandbox": {
        "enabled": True,
        "autoAllowBashIfSandboxed": True,
        "allowUnsandboxedCommands": False,
    }
}
_CELL_FIELDS = ("criterion", "reply", "verdict", "quote", "reason")
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "cells": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    **{name: {"type": "string"} for name in _CELL_FIELDS},
                    "verdict": {"type": "string", "enum": ["PASS", "FAIL"]},
                },
                "required": list(_CELL_FIELDS),
                "additionalProperties": False,
            },
        }
    },
    "required": ["cells"],
    "additionalProperties": False,
}
# [SE-09] and the spec: no case reads these rules, or these parts of a rule.
RULES_WITHOUT_A_CASE = (
    ("R5", "the whole rule"),
    ("R6", "the whole rule"),
    ("R8", "the whole rule"),
    ("R14", "the whole rule"),
    ("R2", "the part for observation 2482"),
    ("R3", "the part for observation 2481"),
    ("R7", "the part for observation 2555"),
    ("R12", "the part for observation 2566"),
    ("R13", "the additions in the skills for test-driven development and Flutter"),
    ("R15", "the sentence in the security audit"),
    ("R19", "the sentences about the limits of the safe runner"),
    ("R10", "the sentence in the skill for plans"),
    ("R23", "the words inside the scripts"),
    ("R24", "the words inside the scripts"),
)
_GIT_POINTERS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
)
_NAME = r"[A-Za-z0-9][A-Za-z0-9._-]*"
_CRITERION = re.compile(
    r"^- \*\*(?P<id>[A-Z]\d+)\*\* \((?P<origin>[^)]*)\): (?P<text>\S.*)$"
)
_CONTEXT_ITEM = re.compile(r"^- \*\*(?P<key>[^*]+)\*\*:\s*(?P<value>.*)$")
_CONTEXT_PATH = re.compile(r"^\s+- `(?P<path>[^`]+)`\s*$")
_FIXTURE_HEADING = re.compile(
    r"^#{2,3} (?P<kind>Commit|File|Tag|Branch|Checkout): (?P<value>.+)$"
)


class Problem(Exception):
    """Something that a person has to look at; `main` prints it and exits with 1."""


class QuotaStop(Exception):
    """The quota is used up; `main` prints the message and exits with 3."""


@dataclass(frozen=True)
class Criterion:
    id: str
    origin: str
    text: str

    @property
    def rule(self) -> str:
        """The rule that the criterion measures, or an empty text for a baseline criterion."""
        match = re.match(r"R\d+", self.origin)
        return match.group(0) if match else ""


@dataclass(frozen=True)
class Case:
    name: str
    role: str
    tools: tuple[str, ...]
    guides: tuple[str, ...]
    rules: tuple[str, ...]
    prompt: str
    fixture: Path
    criteria: tuple[Criterion, ...]


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        raise Problem(f"{path.name} cannot be read in {path.parent.name}") from None


def _parse_context(name: str, text: str) -> tuple[dict[str, str], dict[str, list[str]]]:
    """The list entries of `context.md` and the code spans nested below each of them."""
    items: dict[str, str] = {}
    nested: dict[str, list[str]] = {}
    key = ""
    for line in text.splitlines():
        top = _CONTEXT_ITEM.match(line)
        if top:
            key = top.group("key")
            items[key] = top.group("value").strip()
            continue
        path = _CONTEXT_PATH.match(line)
        if path and key:
            nested.setdefault(key, []).append(path.group("path"))
    for required in ("Role", "Tools", "Guides", "Rules measured"):
        if required not in items:
            raise Problem(f"{name}/context.md has no entry {required}")
    return items, nested


def _parse_criteria(name: str, text: str) -> tuple[Criterion, ...]:
    criteria = []
    for line in text.splitlines():
        if not line.startswith("- **"):
            continue
        match = _CRITERION.match(line)
        if match is None:
            raise Problem(f"{name}: a criterion line has the wrong form: {line[:60]}")
        criteria.append(Criterion(match["id"], match["origin"], match["text"]))
    return tuple(criteria)


def load_cases(root: Path) -> list[Case]:
    """The cases below `root`, in the order of their names."""
    cases = []
    for folder in sorted(p for p in root.iterdir() if (p / "context.md").is_file()):
        items, nested = _parse_context(folder.name, _read(folder / "context.md"))
        cases.append(
            Case(
                name=folder.name,
                role=items["Role"],
                tools=tuple(t.strip() for t in items["Tools"].split(",") if t.strip()),
                guides=tuple(nested.get("Guides", [])),
                rules=tuple(
                    r.strip() for r in items["Rules measured"].split(",") if r.strip()
                ),
                prompt=_read(folder / "prompt.md").strip(),
                fixture=folder / "fixture.md",
                criteria=_parse_criteria(
                    folder.name, _read(folder / "graders" / "criteria.md")
                ),
            )
        )
    return cases


def case_problems(case: Case) -> list[str]:
    """What is wrong with the case itself, without looking at git."""
    ids = [c.id for c in case.criteria]
    problems = [
        f"{case.name}: criterion {i} appears twice"
        for i in sorted(set(ids))
        if ids.count(i) > 1
    ]
    if not any(c.origin == "baseline" for c in case.criteria):
        problems.append(f"{case.name}: no baseline criterion")
    if not case.guides:
        problems.append(f"{case.name}: no guide file")
    return problems


def _git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _GIT_POINTERS}
    env.update(
        GIT_CONFIG_GLOBAL="/dev/null",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="Team",
        GIT_AUTHOR_EMAIL="team@example.com",
        GIT_COMMITTER_NAME="Team",
        GIT_COMMITTER_EMAIL="team@example.com",
    )
    env.update(extra or {})
    return env


def _git_bytes(repo: Path, *args: str, env: dict[str, str] | None = None) -> bytes:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, env=env or _git_env()
    )
    if done.returncode != 0:
        lines = done.stderr.decode("utf-8", errors="replace").strip().splitlines()
        raise Problem(f"git {args[0]} failed: {lines[-1] if lines else 'no message'}")
    return done.stdout


def resolve_rev(repo: Path, rev: str) -> str:
    """The full commit id of `rev`, or `worktree` unchanged."""
    if rev == WORKTREE:
        return rev
    try:
        out = _git_bytes(repo, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    except Problem:
        raise Problem(f"revision {rev} is not known") from None
    return out.decode("utf-8").strip()


def build_fixture(fixture: Path, target: Path) -> None:
    """Build the small repository that `fixture` describes into the empty folder `target`.

    The author, the committer and the dates are fixed, so two builds have the same commit ids.
    """
    base = [
        "-c",
        "commit.gpgsign=false",
        "-c",
        "tag.gpgsign=false",
        "-c",
        "core.autocrlf=false",
    ]
    commits = 0
    message: str | None = None
    path: str | None = None
    block: list[str] | None = None

    def git(*args: str, env: dict[str, str] | None = None) -> None:
        _git_bytes(target, *base, *args, env=env)

    def commit() -> None:
        nonlocal commits, message
        if message is None:
            return
        commits += 1
        stamp = f"2026-04-{commits:02d}T09:00:00+00:00"
        git("add", "-A")
        git(
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            message,
            env=_git_env({"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}),
        )
        message = None

    git("init", "-q", "-b", "main")
    for line in _read(fixture).split("\n"):
        if block is not None:
            if not line.startswith("```"):
                block.append(line)
                continue
            relative = Path(path or "")
            if relative.is_absolute() or ".." in relative.parts:
                raise Problem(
                    f"{fixture.parent.name}: the path {path} leaves the folder"
                )
            (target / relative).parent.mkdir(parents=True, exist_ok=True)
            (target / relative).write_text("\n".join(block) + "\n", encoding="utf-8")
            block, path = None, None
            continue
        if line.startswith("```"):
            if path is None:
                raise Problem(f"{fixture.parent.name}: a code block belongs to no file")
            block = []
            continue
        heading = _FIXTURE_HEADING.match(line)
        if heading is None:
            continue
        kind, value = heading["kind"], heading["value"].strip().strip("`")
        if kind == "File":
            if message is None:
                raise Problem(
                    f"{fixture.parent.name}: the file {value} is outside of a commit"
                )
            path = value
            continue
        commit()
        if kind == "Commit":
            message, path = value, None
        elif kind == "Tag":
            git("tag", value)
        elif kind == "Branch":
            git("checkout", "-q", "-b", value)
        else:
            git("checkout", "-q", value)
    if block is not None:
        raise Problem(f"{fixture.parent.name}: a code block is not closed")
    commit()


def read_guide(repo: Path, rev: str, path: str) -> bytes:
    """The content of the guide file `path` at `rev`, or in the working tree for `worktree`."""
    if rev == WORKTREE:
        try:
            return (repo / path).read_bytes()
        except OSError:
            raise Problem(f"guide {path} is not in the working tree") from None
    try:
        return _git_bytes(repo, "show", f"{rev}:{path}")
    except Problem:
        raise Problem(f"guide {path} is not known at {rev}") from None


def guide_target(path: str) -> Path:
    """Where a guide file lies below the folder of a run."""
    return Path("guide") / (
        path[len("skills/") :] if path.startswith("skills/") else path
    )


def guide_digests(case: Case, repo: Path, rev: str) -> dict[str, str]:
    return {
        g: hashlib.sha256(read_guide(repo, rev, g)).hexdigest() for g in case.guides
    }


def write_guides(case: Case, repo: Path, rev: str, target: Path) -> dict[str, str]:
    """Write the guide files into `target/guide/`, hide the folder from git and return the digests."""
    exclude = target / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    with exclude.open("a", encoding="utf-8") as handle:
        handle.write("guide/\n")
    digests = {}
    for path in case.guides:
        data = read_guide(repo, rev, path)
        dest = target / guide_target(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        digests[path] = hashlib.sha256(data).hexdigest()
    return digests


def agent_command(tools: Sequence[str], claude_bin: str = "claude") -> list[str]:
    return [
        claude_bin,
        "-p",
        "--model",
        MODEL,
        "--effort",
        EFFORT,
        "--no-session-persistence",
        "--setting-sources",
        "project",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--permission-mode",
        "acceptEdits",
        "--settings",
        json.dumps(SANDBOX),
        "--tools",
        ",".join(tools),
        "--output-format",
        "stream-json",
        "--verbose",
    ]


def judge_command(claude_bin: str = "claude") -> list[str]:
    return [
        claude_bin,
        "-p",
        "--model",
        JUDGE_MODEL,
        "--effort",
        EFFORT,
        "--no-session-persistence",
        "--setting-sources",
        "project",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--tools",
        "",
        "--output-format",
        "json",
        "--json-schema",
        json.dumps(JUDGE_SCHEMA),
    ]


def agent_env() -> dict[str, str]:
    return {**os.environ, "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}


def _fill(template: str, values: dict[str, str]) -> str:
    """Replace each `{name}` of `template` in one pass, so a value is never read as a placeholder."""
    return re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group(0)), template)


def agent_input(case: Case) -> str:
    return _fill(
        _read(HERE / "preamble.md"), {"role": case.role, "prompt": case.prompt}
    )


def parse_events(stdout: str) -> list[dict[str, Any]]:
    events = []
    for line in stdout.splitlines():
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def hit_limit(events: list[dict[str, Any]]) -> bool:
    """True when the run ended with a reached limit of the account."""
    limits = [e for e in events if e.get("type") == "rate_limit_event"]
    if limits and (limits[-1].get("rate_limit_info") or {}).get("status") == "rejected":
        return True
    results = [e for e in events if e.get("type") == "result"]
    return (
        bool(results)
        and results[-1].get("is_error") is True
        and results[-1].get("api_error_status") == 429
    )


def _names(items: list[Any]) -> str:
    return ", ".join(
        str(i.get("name", i)) if isinstance(i, dict) else str(i) for i in items
    )


def _guide_label(path: Path) -> str:
    parts = path.parts
    return (
        "/".join(parts[len(parts) - 1 - parts[::-1].index("guide") :])
        if "guide" in parts
        else str(path)
    )


def _read_paths(events: list[dict[str, Any]]) -> set[str]:
    """The real paths of the files that the agent opened with `Read`."""
    paths = set()
    for event in events:
        content = (
            (event.get("message") or {}).get("content")
            if event.get("type") == "assistant"
            else None
        )
        for block in content if isinstance(content, list) else []:
            if (
                isinstance(block, dict)
                and block.get("type") == "tool_use"
                and block.get("name") == "Read"
            ):
                given = (block.get("input") or {}).get("file_path")
                if given:
                    paths.add(os.path.realpath(str(given)))
    return paths


def check_run(events: list[dict[str, Any]], guides: list[Path]) -> str:
    """The first reason why a run does not count ([SE-07]), or an empty text."""
    init = next(
        (e for e in events if e.get("type") == "system" and e.get("subtype") == "init"),
        None,
    )
    if init is None:
        return "the run has no start event"
    for key, label in (("skills", "skill"), ("mcp_servers", "MCP server")):
        if not isinstance(init.get(key), list):
            return f"the start event has no list {key}"
        if init[key]:
            return f"the start event names the {label} {_names(init[key])}"
    for plugin in init.get("plugins") or []:
        source = (
            str(plugin.get("source", "")) if isinstance(plugin, dict) else str(plugin)
        )
        if not source.endswith("@builtin"):
            return f"the start event names the plugin {source or _names([plugin])}"
    if init.get("model") != MODEL:
        return f"the start event names the model {init.get('model')}, not {MODEL}"
    read = _read_paths(events)
    for guide in guides:
        if os.path.realpath(guide) not in read:
            return f"the run did not read {_guide_label(guide)}"
    results = [e for e in events if e.get("type") == "result"]
    if not results:
        return "the run has no result event"
    result = results[-1]
    if result.get("subtype") != "success" or result.get("is_error"):
        return "the run ended with an error"
    text = result.get("result")
    if not isinstance(text, str) or not text.strip():
        return "the reply is empty"
    for name in ("HOME", "REAL_HOME"):
        value = os.environ.get(name, "")
        if len(value) > 1 and value in text:
            return f"the reply holds the value of {name}"
    return ""


def _module_origin_matches(mod: Any, target: Path) -> bool:
    mod_file = getattr(mod, "__file__", None)
    if not isinstance(mod_file, str) or not mod_file:
        return False
    try:
        return Path(mod_file).resolve() == target.resolve()
    except OSError:
        return False


def _load_module_from_path(
    name: str,
    module_path: Path,
    *,
    search_dirs: Sequence[Path] = (),
) -> Any:
    resolved = module_path.resolve()
    if not resolved.is_file():
        raise ModuleNotFoundError(f"No module named {name!r}", name=name)
    existing = sys.modules.get(name)
    if existing is not None and _module_origin_matches(existing, resolved):
        return existing
    added_dirs: list[str] = []
    for candidate_dir in (resolved.parent, *search_dirs):
        dir_str = str(candidate_dir.resolve())
        if dir_str not in sys.path:
            sys.path.insert(0, dir_str)
            added_dirs.append(dir_str)
    try:
        spec = importlib.util.spec_from_file_location(name, resolved)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load module {name!r} from {resolved}")
        mod = importlib.util.module_from_spec(spec)
        prev = sys.modules.get(name)
        sys.modules[name] = mod
        try:
            spec.loader.exec_module(mod)
        except Exception:
            if prev is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = prev
            raise
        return mod
    finally:
        for dir_str in reversed(added_dirs):
            while dir_str in sys.path:
                sys.path.remove(dir_str)


def _exposure() -> tuple[Any, Any]:
    """The exposure check of the repository and its allowlist."""
    module = _load_module_from_path(
        "check_exposure", SCRIPTS / "check_exposure.py", search_dirs=(SCRIPTS,)
    )
    try:
        return module, module.load_allowlist(module.DEFAULT_ALLOWLIST)
    except ValueError as error:
        raise Problem(f"the exposure allowlist {error}") from None


def clean_text(text: str) -> tuple[str, int]:
    """`text` with `(at)` in place of the `@` of each address ([SE-11]) and `<profile>` in place of the name of
    each host profile folder, and the number of them.

    A line that the exposure check takes for a password is a problem: it must not be stored.
    """
    module, allow = _exposure()
    lines = text.split("\n")
    masked = 0

    def hide(match: re.Match[str]) -> str:
        nonlocal masked
        if allow.allows(match.group(0).lower(), match.group(1).lower()):
            return match.group(0)
        masked += 1
        return match.group(0).replace("@", "(at)")

    for number in sorted(
        {n for n, rule in module.scan_text(text, allow) if rule == "E1"}
    ):
        lines[number - 1] = module._ADDRESS.sub(hide, lines[number - 1])
    cleaned = "\n".join(lines)
    profiles = module.profile_pattern()
    if profiles:
        cleaned, hidden = profiles.subn("<profile>", cleaned)
        masked += hidden
    if any(rule == "E2" for _, rule in module.scan_text(cleaned, allow)):
        raise Problem("a line of the text looks like a keychain password")
    return cleaned, masked


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_json(path: Path, data: Any) -> None:
    """Write `data` into a temporary file and move it into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    os.replace(temporary, path)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Problem(f"{path.name} cannot be read as JSON") from None


def _load_entries(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    data = _read_json(path)
    if not isinstance(data, list) or not all(isinstance(e, dict) for e in data):
        raise Problem(f"{path.name} is not a list of entries")
    return data


def _write_evidence(path: Path | None, record: dict[str, Any]) -> None:
    """A short record without a time, so that a second command that changes nothing writes the same bytes."""
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )


def _check_isolation() -> None:
    """Refuse to run below a folder that Claude Code would read rules from."""
    probe = Path(tempfile.mkdtemp(prefix="cer-"))
    try:
        for parent in probe.resolve().parents:
            for name in ("CLAUDE.md", ".claude", ".git"):
                if (parent / name).exists():
                    raise Problem(
                        f"a {name} exists in a folder above the run folders; set TMPDIR to a folder outside of every repository"
                    )
    finally:
        shutil.rmtree(probe, ignore_errors=True)


def _require_quota(command: list[str], stop: str) -> None:
    """Return when the account of `claude` can start a run, else raise `QuotaStop`."""
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, cwd=REPO, timeout=300
        )
        data = json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise Problem("the quota command printed no JSON") from None
    providers = data.get("providers") if isinstance(data, dict) else None
    entry = next(
        (
            p
            for p in providers or []
            if isinstance(p, dict) and p.get("provider") == "claude"
        ),
        None,
    )
    if entry is None:
        raise Problem("the quota command has no entry for claude")
    if entry.get("sufficient") is not True:
        raise QuotaStop(f"QUOTA: stopped {stop}; the same command goes on later")


@dataclass
class Outcome:
    kind: str  # `counted`, `quota` or `refused`
    reason: str = ""
    reply: str = ""
    masked: int = 0
    model: str = ""
    turns: int | None = None
    cost_usd: float | None = None
    seconds: float = 0.0
    guides: dict[str, str] = field(default_factory=dict)


def run_case(case: Case, rev: str, claude_bin: str) -> Outcome:
    """One run of `case` in a new folder; nothing of it is stored here."""
    folder = Path(tempfile.mkdtemp(prefix="cer-"))
    try:
        build_fixture(case.fixture, folder)
        digests = write_guides(case, REPO, rev, folder)
        started = time.monotonic()
        try:
            done = subprocess.run(
                agent_command(case.tools, claude_bin),
                input=agent_input(case),
                cwd=folder,
                env=agent_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=RUN_TIMEOUT_SECS,
            )
        except subprocess.TimeoutExpired:
            return Outcome("refused", f"the run took longer than {RUN_TIMEOUT_SECS} s")
        except OSError as error:
            return Outcome(
                "refused", f"{claude_bin} cannot be started: {error.strerror}"
            )
        seconds = round(time.monotonic() - started, 1)
        events = parse_events(done.stdout)
        if hit_limit(events):
            return Outcome("quota")
        reason = check_run(events, [folder / guide_target(g) for g in case.guides])
        if reason:
            return Outcome("refused", reason)
        result = [e for e in events if e.get("type") == "result"][-1]
        init = next(e for e in events if e.get("subtype") == "init")
        try:
            reply, masked = clean_text(result["result"])
        except Problem as problem:
            return Outcome("refused", str(problem))
        return Outcome(
            "counted",
            reply=reply,
            masked=masked,
            model=str(init["model"]),
            turns=result.get("num_turns"),
            cost_usd=result.get("total_cost_usd"),
            seconds=seconds,
            guides=digests,
        )
    except (Problem, OSError) as problem:
        return Outcome("refused", str(problem))
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _select_cases(names: list[str] | None) -> list[Case]:
    cases = load_cases(HERE)
    unknown = sorted(set(names or []) - {c.name for c in cases})
    if unknown:
        raise Problem(f"unknown case {', '.join(unknown)}")
    chosen = [c for c in cases if not names or c.name in names]
    problems = [p for c in chosen for p in case_problems(c)]
    if problems:
        raise Problem("\n".join(problems))
    return chosen


def _quota_command(args: argparse.Namespace) -> list[str]:
    return (
        shlex.split(args.quota_command)
        if args.quota_command
        else list(DEFAULT_QUOTA_COMMAND)
    )


def _runs_to_do(
    results: Path, case: Case, arm: str, entries: list[dict[str, Any]]
) -> list[int]:
    """The run numbers of `case` that have neither an entry nor a reply file."""
    todo = []
    for number in range(1, RUNS + 1):
        entry = next(
            (e for e in entries if e["case"] == case.name and e["run"] == number), None
        )
        path = results / case.name / f"{arm}-{number}.md"
        if path.exists():
            if entry is None or entry.get("reply_sha256") != _sha(path.read_bytes()):
                raise Problem(
                    f"{case.name}/{path.name} has no entry or another digest in {arm}-runs.json"
                )
        elif entry is not None:
            raise Problem(
                f"{case.name}: {arm}-runs.json has an entry for run {number} but {path.name} is missing"
            )
        else:
            todo.append(number)
    return todo


def _changed_guide(
    case: Case, entries: list[dict[str, Any]], digests: dict[str, str]
) -> str:
    """The first guide file whose digest differs from the one of a stored run of `case`."""
    for entry in entries:
        if entry["case"] != case.name:
            continue
        stored = {g["path"]: g["sha256"] for g in entry["guides"]}
        for path, digest in digests.items():
            if stored.get(path) != digest:
                return path
    return ""


def _store_run(
    results: Path, case: Case, arm: str, number: int, rev: str, outcome: Outcome
) -> dict[str, Any]:
    reply_path = results / case.name / f"{arm}-{number}.md"
    reply_path.parent.mkdir(parents=True, exist_ok=True)
    with reply_path.open("x", encoding="utf-8") as handle:
        handle.write(outcome.reply)
    return {
        "case": case.name,
        "run": number,
        "model": outcome.model,
        "effort": EFFORT,
        "rev": rev,
        "guides": [{"path": p, "sha256": d} for p, d in outcome.guides.items()],
        "reply_sha256": _sha(reply_path.read_bytes()),
        "masked": outcome.masked,
        "turns": outcome.turns,
        "seconds": outcome.seconds,
        "cost_usd": outcome.cost_usd,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def cmd_run(args: argparse.Namespace) -> int:
    cases = _select_cases(args.case)
    rev = resolve_rev(REPO, args.rev)
    _check_isolation()
    results = args.results_root / args.label
    runs_file = results / f"{args.arm}-runs.json"
    entries = _load_entries(runs_file)
    for case in cases:
        digests = guide_digests(case, REPO, rev)
        todo = _runs_to_do(results, case, args.arm, entries)
        changed = _changed_guide(case, entries, digests)
        if changed and todo:
            raise Problem(
                f"{case.name}: the stored runs of {args.arm} used another version of {changed}"
            )
        if changed:
            print(
                f"NOTE: {case.name} was measured with another version of {changed}",
                flush=True,
            )
        if not todo:
            continue
        _require_quota(_quota_command(args), f"before {case.name}")
        with ThreadPoolExecutor(max_workers=len(todo)) as pool:
            futures = [pool.submit(run_case, case, rev, args.claude_bin) for _ in todo]
            quota, refusals = False, []
            for future in as_completed(futures):
                outcome = future.result()
                if outcome.kind == "counted":
                    entries.append(
                        _store_run(results, case, args.arm, todo.pop(0), rev, outcome)
                    )
                    _write_json(
                        runs_file, sorted(entries, key=lambda e: (e["case"], e["run"]))
                    )
                elif outcome.kind == "quota":
                    quota = True
                else:
                    refusals.append(outcome.reason)
        for reason in refusals:
            print(f"NOT COUNTED: {case.name}: {reason}", flush=True)
        if quota:
            raise QuotaStop(
                f"QUOTA: stopped in {case.name}; the same command goes on later"
            )
        if refusals:
            return EXIT_PROBLEM
    _write_evidence(
        args.evidence,
        {
            "command": "run",
            "label": args.label,
            "arm": args.arm,
            "revisions": sorted({e["rev"] for e in entries}),
            "models": sorted({e["model"] for e in entries}),
            "runs": len(entries),
            "sha256": {
                runs_file.name: _sha(runs_file.read_bytes())
                if runs_file.exists()
                else ""
            },
        },
    )
    return EXIT_DONE


def cmd_check(args: argparse.Namespace) -> int:
    rev = resolve_rev(REPO, args.rev)
    cases = load_cases(HERE)
    problems = [p for c in cases for p in case_problems(c)]
    for case in cases:
        for guide in case.guides:
            try:
                read_guide(REPO, rev, guide)
            except Problem as problem:
                problems.append(f"{case.name}: {problem}")
    if problems:
        raise Problem("\n".join(problems))
    print(f"{len(cases)} cases, {sum(len(c.criteria) for c in cases)} criteria")
    return EXIT_DONE


def _normalise(text: str) -> str:
    """Runs of white space become one space; markup characters go; curly quotes become straight."""
    text = text.translate({ord(c): None for c in "*_`"})
    text = text.translate({0x201C: '"', 0x201D: '"', 0x2018: "'", 0x2019: "'"})
    return re.sub(r"\s+", " ", text).strip()


def _read_replies(results: Path, case: Case, arm: str) -> dict[int, str] | None:
    """The stored replies of `arm` for `case`, or None when one of the runs is missing."""
    entries = _load_entries(results / f"{arm}-runs.json")
    if _runs_to_do(results, case, arm, entries):
        return None
    return {
        n: (results / case.name / f"{arm}-{n}.md").read_text(encoding="utf-8")
        for n in range(1, RUNS + 1)
    }


def _judge_prompt(case: Case, replies: dict[str, str]) -> str:
    criteria = "\n".join(f"- **{c.id}**: {c.text}" for c in case.criteria)
    shown = "\n\n".join(
        f"## Reply {letter}\n\n{text}" for letter, text in replies.items()
    )
    values = {
        "count": str(len(replies)),
        "cells": str(len(replies) * len(case.criteria)),
        "prompt": case.prompt,
        "criteria": criteria,
        "replies": shown,
    }
    return _fill(_read(HERE / "judge.md"), values)


def _ask_judge(prompt: str, claude_bin: str) -> dict[str, Any]:
    folder = Path(tempfile.mkdtemp(prefix="cer-"))
    try:
        done = subprocess.run(
            judge_command(claude_bin),
            input=prompt,
            cwd=folder,
            env=agent_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=RUN_TIMEOUT_SECS,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise Problem(f"the judge cannot run: {type(error).__name__}") from None
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        raise Problem("the judge printed no JSON") from None
    if isinstance(answer, list):
        answer = next(
            (
                e
                for e in reversed(answer)
                if isinstance(e, dict) and e.get("type") == "result"
            ),
            None,
        )
    if not isinstance(answer, dict):
        raise Problem("the judge printed no result")
    return answer


def _grade(
    case: Case,
    order: list[dict[str, Any]],
    texts: dict[str, str],
    answer: dict[str, Any],
) -> tuple[list[dict[str, Any]], int]:
    """The cells of a complete judgement, or a `Problem` that names what is wrong."""
    usage = answer.get("modelUsage")
    if not isinstance(usage, dict) or not any(
        JUDGE_MODEL in str(name) for name in usage
    ):
        raise Problem(f"the answer of the judge does not name {JUDGE_MODEL}")
    data = answer.get("structured_output")
    if not isinstance(data, dict) or not isinstance(data.get("cells"), list):
        raise Problem("the answer of the judge holds no data in structured_output")
    expected = {(c.id, o["letter"]) for c in case.criteria for o in order}
    seen: set[tuple[str, str]] = set()
    issues: list[str] = []
    cells = []
    masked = 0
    for raw in data["cells"]:
        if (
            not isinstance(raw, dict)
            or not all(isinstance(raw.get(k), str) for k in _CELL_FIELDS)
            or raw["verdict"] not in ("PASS", "FAIL")
        ):
            raise Problem("a cell of the judge has the wrong form")
        pair = (raw["criterion"], raw["reply"])
        if pair not in expected:
            issues.append(f"unknown pair {pair[0]}/{pair[1]}")
        elif pair in seen:
            issues.append(f"double pair {pair[0]}/{pair[1]}")
        else:
            seen.add(pair)
            quote, count = clean_text(raw["quote"])
            reason, more = clean_text(raw["reason"])
            masked += count + more
            found = (
                _normalise(quote) in _normalise(texts[pair[1]])
                if _normalise(quote)
                else None
            )
            cells.append(
                {
                    "criterion": pair[0],
                    "reply": pair[1],
                    "verdict": raw["verdict"],
                    "quote": quote,
                    "quote_found": found,
                    "reason": reason,
                }
            )
    issues += [f"missing pair {c}/{r}" for c, r in sorted(expected - seen)]
    if issues:
        raise Problem("the judgement is not complete: " + "; ".join(issues))
    ids = [c.id for c in case.criteria]
    cells.sort(key=lambda c: (ids.index(c["criterion"]), c["reply"]))
    return cells, masked


def _judge_one(
    case: Case,
    results: Path,
    args: argparse.Namespace,
    texts: dict[tuple[str, int], str],
) -> str:
    """Judge `case` and return the path of the file with the grades, relative to the case folder."""
    path = results / case.name / f"judge-{args.new_arm}.json"
    state = _read_json(path) if path.exists() else {}
    if "cells" in state:
        return path.name
    _require_quota(_quota_command(args), f"before the judge of {case.name}")
    if not state.get("order"):
        keys = list(texts)
        random.SystemRandom().shuffle(keys)
        order = [
            {"letter": "ABCDEF"[i], "arm": arm, "run": run}
            for i, (arm, run) in enumerate(keys)
        ]
        state = {"arm": args.new_arm, "old_arm": args.old_arm, "order": order}
        _write_json(path, state)
    order = state["order"]
    by_letter = {o["letter"]: texts[(o["arm"], o["run"])] for o in order}
    answer = _ask_judge(_judge_prompt(case, by_letter), args.claude_bin)
    if hit_limit([answer]):
        raise QuotaStop(
            f"QUOTA: stopped in the judge of {case.name}; the same command goes on later"
        )
    if answer.get("is_error"):
        raise Problem(f"the judge of {case.name} ended with an error")
    cells, masked = _grade(case, order, by_letter, answer)
    state.update(
        model=JUDGE_MODEL,
        masked=masked,
        cost_usd=answer.get("total_cost_usd"),
        cells=cells,
    )
    _write_json(path, state)
    return path.name


def cmd_judge(args: argparse.Namespace) -> int:
    cases = _select_cases(args.case)
    _check_isolation()
    results = args.results_root / args.label
    incomplete = False
    digests: dict[str, str] = {}
    grades = 0
    for case in cases:
        old = _read_replies(results, case, args.old_arm)
        new = _read_replies(results, case, args.new_arm)
        if old is None or new is None:
            print(
                f"NOTE: {case.name} has not {RUNS} replies of both arms; it is not judged",
                flush=True,
            )
            incomplete = True
            continue
        texts = {(args.old_arm, n): t for n, t in old.items()} | {
            (args.new_arm, n): t for n, t in new.items()
        }
        name = _judge_one(case, results, args, texts)
        saved = results / case.name / name
        digests[case.name] = _sha(saved.read_bytes())
        grades += len(_read_json(saved)["cells"])
    if incomplete:
        return EXIT_PROBLEM
    _write_evidence(
        args.evidence,
        {
            "command": "judge",
            "label": args.label,
            "arm": args.new_arm,
            "models": [JUDGE_MODEL],
            "grades": grades,
            "sha256": digests,
        },
    )
    return EXIT_DONE


@dataclass(frozen=True)
class Row:
    """One criterion of one case: the passes of the old texts and of the new ones."""

    case: str
    criterion: str
    rule: str
    old: int
    new: int
    first: tuple[int, int] | None = (
        None  # passes of the first judge, when a second one counts
    )

    @property
    def result(self) -> str:
        gain = self.new - self.old
        return "better" if gain >= 2 else "worse" if gain <= -2 else "no difference"

    @property
    def disagree(self) -> bool:
        return any(0 < n < RUNS for n in (self.old, self.new))


@dataclass(frozen=True)
class Judged:
    """The judgement of one case that counts, and the first one when a second judge repeated it."""

    case: Case
    counting: dict[str, Any]
    earlier: dict[str, Any] | None


def _verdicts(judgement: dict[str, Any]) -> dict[tuple[str, str, int], bool]:
    where = {o["letter"]: (o["arm"], o["run"]) for o in judgement["order"]}
    return {
        (c["criterion"], *where[c["reply"]]): c["verdict"] == "PASS"
        for c in judgement["cells"]
    }


def _passes(
    verdicts: dict[tuple[str, str, int], bool], criterion: str, arm: str
) -> int:
    return sum(v for (c, a, _), v in verdicts.items() if c == criterion and a == arm)


def _count(passes: int) -> str:
    return f"{passes} of {RUNS}"


def _anchor(heading: str) -> str:
    return "#" + re.sub(r"[^\w\s-]", "", heading.lower()).replace(" ", "-")


def _cell(text: str) -> str:
    return re.sub(r"\s+", " ", text).replace("|", "\\|").strip()


def _graded(path: Path) -> dict[str, Any] | None:
    """The judgement stored in `path`, or None when there is none with grades."""
    data = _read_json(path) if path.exists() else None
    return data if data and "cells" in data else None


def _judged(results: Path, cases: list[Case], new_arm: str) -> list[Judged]:
    """The cases with grades. A second judgement (`<new arm>2`) counts and the first is kept beside it."""
    judged = []
    for case in cases:
        first = _graded(results / case.name / f"judge-{new_arm}.json")
        retry = _graded(results / case.name / f"judge-{new_arm}2.json")
        if first or retry:
            judged.append(Judged(case, retry or first or {}, first if retry else None))
    return judged


def _rows(judged: list[Judged], old_arm: str, new_arm: str) -> list[Row]:
    rows = []
    for item in judged:
        now = _verdicts(item.counting)
        before = _verdicts(item.earlier) if item.earlier else None
        for c in item.case.criteria:
            first = (
                (_passes(before, c.id, old_arm), _passes(before, c.id, new_arm))
                if before
                else None
            )
            new = _passes(now, c.id, item.counting["arm"])
            rows.append(
                Row(
                    item.case.name,
                    c.id,
                    c.rule,
                    _passes(now, c.id, old_arm),
                    new,
                    first,
                )
            )
    return rows


def _rules(rows: list[Row]) -> list[tuple[str, str, list[Row]]]:
    """Each rule with its result and its criteria: worse rules first, then by number."""
    by_rule: dict[str, list[Row]] = {}
    for row in rows:
        if row.rule:
            by_rule.setdefault(row.rule, []).append(row)
    rules = []
    for rule, group in by_rule.items():
        seen = {r.result for r in group}
        result = (
            "worse"
            if "worse" in seen
            else "better"
            if "better" in seen
            else "no difference"
        )
        rules.append((rule, result, group))
    return sorted(rules, key=lambda r: (r[1] != "worse", int(r[0][1:])))


def _rule_table(rules: list[tuple[str, str, list[Row]]]) -> list[str]:
    if not rules:
        return ["None."]
    lines = ["| Rule | Result | Criteria | Mark |", "|---|---|---|---|"]
    for rule, result, rows in rules:
        shown = "; ".join(
            f"{r.criterion} ({r.case}): old {_count(r.old)}, new {_count(r.new)}"
            for r in rows
        )
        mark = "runs disagree" if any(r.disagree for r in rows) else ""
        lines.append(f"| {rule} | {result} | {shown} | {mark} |")
    return lines


def _row_table(rows: list[Row], second: str) -> list[str]:
    """A table of criteria; `second` is the heading of the column after the criterion: Rule or Case."""
    head = ["Criterion", second, "Old", "New", "Result", "Mark", "First try"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in rows:
        first = f"old {_count(r.first[0])}, new {_count(r.first[1])}" if r.first else ""
        mark = "runs disagree" if r.disagree else ""
        cells = [
            r.criterion,
            r.rule if second == "Rule" else r.case,
            _count(r.old),
            _count(r.new),
            r.result,
            mark,
            first,
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def _lost_quotes(judged: list[Judged]) -> list[str]:
    lines = ["| Case | Criterion | Reply | Judge | Quote |", "|---|---|---|---|---|"]
    for item in judged:
        for label, judgement in (
            ("first try", item.earlier),
            ("counted", item.counting),
        ):
            if judgement is None:
                continue
            where = {o["letter"]: f"{o['arm']}-{o['run']}" for o in judgement["order"]}
            for cell in judgement["cells"]:
                if cell.get("quote_found") is False:
                    lines.append(
                        f"| {item.case.name} | {cell['criterion']} | {where[cell['reply']]} | {label} | {_cell(cell['quote'])} |"
                    )
    return lines if len(lines) > 2 else ["None."]


def _run_table(results: Path, arms: list[str]) -> list[str]:
    lines = [
        "| Case | Arm | Run | Model | Revision | Turns | Seconds | Cost (USD) | Masked |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for arm in arms:
        entries = _load_entries(results / f"{arm}-runs.json")
        for e in sorted(entries, key=lambda e: (e["case"], e["run"])):
            lines.append(
                f"| {e['case']} | {arm} | {e['run']} | {e['model']} | {str(e['rev'])[:12]} | {e.get('turns')} | {e.get('seconds')} | {e.get('cost_usd')} | {e.get('masked')} |"
            )
    return lines


def _noise(rows: list[Row], judged: list[Judged], old_arm: str) -> list[str]:
    lines = [
        f"- Criteria on which the {RUNS} runs of the old texts disagree: {sum(0 < r.old < RUNS for r in rows)} of {len(rows)}.",
        f"- Criteria on which the {RUNS} runs of the new texts disagree: {sum(0 < r.new < RUNS for r in rows)} of {len(rows)}.",
        "- A result with the mark `runs disagree` is weak.",
    ]
    pairs = []
    for item in judged:
        if item.earlier:
            a, b = _verdicts(item.earlier), _verdicts(item.counting)
            pairs += [(a[key], b[key]) for key in a if key[1] == old_arm and key in b]
    if pairs:
        same = sum(a == b for a, b in pairs)
        lines.append(
            f"- Both judges gave the same verdict for {same} of {len(pairs)} pairs of a criterion and an old reply."
        )
    return lines


def write_report(results: Path, cases: list[Case], old_arm: str, new_arm: str) -> int:
    """Write `report.md` from the stored data and return the number of grades that it counts."""
    judged = _judged(results, cases, new_arm)
    if not judged:
        raise Problem("no grades are stored; run judge first")
    rows = _rows(judged, old_arm, new_arm)
    rules = _rules(rows)
    detail = [
        line
        for item in judged
        for line in (
            f"### {item.case.name}",
            "",
            *_row_table(
                [r for r in rows if r.case == item.case.name and r.rule], "Rule"
            ),
            "",
        )
    ]
    baseline = sorted(
        (r for r in rows if not r.rule),
        key=lambda r: (r.result != "worse", r.case, r.criterion),
    )
    arms = [
        a
        for a in (old_arm, new_arm, f"{new_arm}2")
        if (results / f"{a}-runs.json").exists()
    ]
    reading = results / "reading.md"
    sections = [
        (
            "Rules Without a Difference or With a Worse Result",
            _rule_table([r for r in rules if r[1] != "better"]),
        ),
        (
            "Rules With a Better Result",
            _rule_table([r for r in rules if r[1] == "better"]),
        ),
        ("Criteria in Detail", detail),
        ("Baseline Criteria", _row_table(baseline, "Case") if baseline else ["None."]),
        ("Noise", _noise(rows, judged, old_arm)),
        ("Quotes That Were Not Found", _lost_quotes(judged)),
        ("Runs", _run_table(results, arms)),
        (
            "Rules Without a Case",
            [f"- {rule}: {scope}" for rule, scope in RULES_WITHOUT_A_CASE],
        ),
        (
            "Reading",
            [
                reading.read_text(encoding="utf-8").strip()
                if reading.exists()
                else "Not written yet."
            ],
        ),
    ]
    lines = [
        f"# Claim Evidence Rules: Report of {results.name}",
        "",
        f"Counts of runs, not rates: {RUNS} runs with the old texts and {RUNS} with the new ones, graded by a judge who did not know the versions.",
        "",
        "## Table of Contents",
        "",
        *[f"- [{title}]({_anchor(title)})" for title, _ in sections],
    ]
    for title, body in sections:
        lines += ["", f"## {title}", "", *body]
    (results / "report.md").write_text(
        "\n".join(lines).rstrip("\n") + "\n", encoding="utf-8"
    )
    return sum(len(item.counting["cells"]) for item in judged)


def cmd_report(args: argparse.Namespace) -> int:
    cases = _select_cases(None)
    results = args.results_root / args.label
    grades = write_report(results, cases, args.old_arm, args.new_arm)
    _write_evidence(
        args.evidence,
        {
            "command": "report",
            "label": args.label,
            "grades": grades,
            "sha256": {"report.md": _sha((results / "report.md").read_bytes())},
        },
    )
    return EXIT_DONE


def build_parser() -> argparse.ArgumentParser:
    def name(value: str) -> str:
        if not re.fullmatch(_NAME, value):
            raise argparse.ArgumentTypeError(f"{value!r} is not a plain name")
        return value

    parser = argparse.ArgumentParser(
        prog="run_scenarios.py", description=__doc__.split("\n\n")[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--results-root", type=Path, default=DEFAULT_RESULTS)
    shared.add_argument("--evidence", type=Path)
    running = argparse.ArgumentParser(add_help=False)
    running.add_argument("--case", action="append", type=name)
    running.add_argument("--claude-bin", default="claude")
    running.add_argument("--quota-command")
    sub.add_parser("check", help="validate the cases").add_argument(
        "--rev", default="HEAD"
    )
    run = sub.add_parser(
        "run", parents=[shared, running], help="store the replies of one arm"
    )
    run.add_argument("--arm", required=True, type=name)
    run.add_argument("--rev", required=True)
    run.add_argument("--label", required=True, type=name)
    judge = sub.add_parser(
        "judge", parents=[shared, running], help="grade the replies of two arms"
    )
    report = sub.add_parser("report", parents=[shared], help="write report.md")
    for each in (judge, report):
        each.add_argument("--label", required=True, type=name)
        each.add_argument("--old-arm", default="old", type=name)
        each.add_argument("--new-arm", default="new", type=name)
    return parser


COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "check": cmd_check,
    "run": cmd_run,
    "judge": cmd_judge,
    "report": cmd_report,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args)
    except Problem as problem:
        print(f"PROBLEM: {problem}", flush=True)
        return EXIT_PROBLEM
    except QuotaStop as stop:
        print(stop, flush=True)
        return EXIT_QUOTA


if __name__ == "__main__":
    sys.exit(main())
