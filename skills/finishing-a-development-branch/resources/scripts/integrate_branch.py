#!/usr/bin/env python3
"""Integrate a development branch with its base: rebase it, measure the result, land it.

`finishing-a-development-branch` and `dev-implementation` both rebase a branch onto
`develop` and must do it identically. This script owns the git mechanics; the skills own
the judgement -- how to classify a conflict, which verification a tier calls for.

    integrate_branch.py sync-base   [--base develop] [--no-fetch]
    integrate_branch.py preflight   [--base develop] [--no-fetch]
    integrate_branch.py rebase      [--base develop] [--no-fetch] [--strategy rebase|merge] [--continue | --abort]
    integrate_branch.py verify-tier [--base develop]
    integrate_branch.py land --verified <sha> --title "[SCOPE] Title" [--base develop] [--no-fetch]
                             [--allow-open-epic <slug>]
    integrate_branch.py restore-ledgers [--base develop]

Every command takes --format markdown|json. Exit codes: 0 success, 1 unexpected git
failure, 2 rebase stopped on conflicts, 3 precondition failed, 4 postcondition failed
after merging (rolled back).

Standard library only, like the kit's other scripts.
"""

from __future__ import annotations

import argparse
import contextlib
import fnmatch
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

_DEV_IMPL_SCRIPTS = (
    Path(__file__).resolve().parents[3] / "dev-implementation" / "resources" / "scripts"
)
_KIT_SCRIPTS = Path(__file__).resolve().parents[4] / "scripts"
for _scripts in (_DEV_IMPL_SCRIPTS, _KIT_SCRIPTS, Path(__file__).resolve().parent):
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))

import _ledger_set_aside  # noqa: E402
import _worker_records as _wr  # noqa: E402
import _worktree_storage as _ws  # noqa: E402
import _worktree_usage as _wu  # noqa: E402
import landing_queue  # noqa: E402
from _epic_closure import (  # noqa: E402
    closing_steps,
    newly_open_epics,
    normalize_slug,
    recording_step,
    unrecorded_designs,
)
from _epic_docs import resolve_epic_doc_at  # noqa: E402
from _stack_lifecycle_registry import test_file_rule  # noqa: E402

EXIT_OK, EXIT_GIT, EXIT_CONFLICT, EXIT_PRECONDITION, EXIT_POSTCONDITION = 0, 1, 2, 3, 4
MIN_GIT = (2, 38)  # git merge-tree --write-tree
BASE_GATE_SCRIPT = (
    Path(__file__).resolve().parents[3]
    / "quality_check"
    / "resources"
    / "scripts"
    / "base_gate.py"
)
BASE_GATE_TIMEOUT_SEC = 60

# Never hand-merged: taken from the base during the rebase, regenerated once afterwards.
REGENERATE_PATTERNS = (
    "*.g.dart",
    "*.freezed.dart",
    "*.mocks.dart",
    "*.gr.dart",
    "pubspec.lock",
    "Podfile.lock",
    "Package.resolved",
    "gradle.lockfile",
    "*.lockfile",
    "package-lock.json",
    "yarn.lock",
    "Cargo.lock",
    "uv.lock",
    "poetry.lock",
    "Pipfile.lock",
)
# A change to any of these upstream means the worktree needs a fresh bootstrap.
MANIFEST_PATTERNS = (
    "pubspec.yaml",
    "melos.yaml",
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
    "gradle/libs.versions.toml",
    "Package.swift",
    "Project.swift",
    "Podfile",
    "Cargo.toml",
    "pyproject.toml",
    "requirements.txt",
)


# Test files that the shared rule of the stack registry does not know.
TEST_FILE_PATTERNS = ("*Test.java", "*_test.go")
# The other files under a test path are fixtures and documents: no runner collects them.
_TEST_CODE_SUFFIXES = frozenset(
    {
        ".py",
        ".dart",
        ".js",
        ".jsx",
        ".mjs",
        ".cjs",
        ".ts",
        ".tsx",
        ".mts",
        ".cts",
        ".kt",
        ".java",
        ".swift",
        ".rs",
        ".go",
        ".sh",
    }
)
_SHA_TOKEN_RE = re.compile(r"\b[0-9a-f]{7,40}\b")

TITLE_RE = re.compile(r"^\[[A-Z0-9_-]+\] \S(.*[^.\s])?$")


class GitError(Exception):
    """A git command failed where failure was not expected."""


class Refusal(Exception):
    """A precondition or postcondition failed; the message says what to do."""

    def __init__(self, message: str, code: int = EXIT_PRECONDITION):
        super().__init__(message)
        self.code = code


# --- git plumbing -------------------------------------------------------------------------


def git(
    *args: str,
    cwd: Path | None = None,
    check: bool = True,
    extra_env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess:
    env = dict(
        os.environ, GIT_EDITOR="true"
    )  # rebase --continue must never open an editor
    if extra_env:
        env.update(extra_env)
    result = subprocess.run(
        ["git", "-c", "core.quotePath=false", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env=env,
    )
    if check and result.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result


def out(*args: str, cwd: Path | None = None) -> str:
    return git(*args, cwd=cwd).stdout.strip()


def succeeds(*args: str, cwd: Path | None = None) -> bool:
    return git(*args, cwd=cwd, check=False).returncode == 0


def rev(ref: str, cwd: Path | None = None) -> str:
    return out("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", cwd=cwd)


def is_ancestor(ancestor: str, descendant: str) -> bool:
    return succeeds("merge-base", "--is-ancestor", ancestor, descendant)


def check_git_version() -> None:
    match = re.search(r"(\d+)\.(\d+)", out("--version"))
    if not match or (int(match.group(1)), int(match.group(2))) < MIN_GIT:
        raise Refusal(
            f"git {MIN_GIT[0]}.{MIN_GIT[1]} or newer is required for merge-tree --write-tree"
        )


def upstream_of(branch: str) -> str | None:
    result = git(
        "rev-parse",
        "--abbrev-ref",
        "--symbolic-full-name",
        f"{branch}@{{upstream}}",
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def checkout_of(branch: str) -> Path | None:
    """The checkout that has `branch` checked out, or None."""
    current: dict[str, str] = {}
    for line in out("worktree", "list", "--porcelain").splitlines() + [""]:
        if line:
            key, _, value = line.partition(" ")
            current[key] = value
            continue
        if current.get("branch") == f"refs/heads/{branch}":
            return Path(current["worktree"])
        current = {}
    return None


def merge_base(a: str, b: str) -> str:
    return out("merge-base", a, b)


def changed_files(a: str, b: str) -> list[str]:
    return [
        line
        for line in out("diff", "--name-only", "--no-renames", a, b).splitlines()
        if line
    ]


def git_path(name: str, cwd: Path | None = None) -> Path:
    path = Path(out("rev-parse", "--git-path", name, cwd=cwd))
    return path if path.is_absolute() else (cwd or Path.cwd()) / path


def rebase_in_progress(cwd: Path | None = None) -> bool:
    return (
        git_path("rebase-merge", cwd).exists() or git_path("rebase-apply", cwd).exists()
    )


def branch_name() -> str:
    """The branch being integrated -- read from the rebase state while HEAD is detached mid-rebase."""
    result = git("symbolic-ref", "--quiet", "--short", "HEAD", check=False)
    if result.returncode == 0:
        return result.stdout.strip()
    for state in ("rebase-merge", "rebase-apply"):
        head_name = git_path(state) / "head-name"
        if head_name.exists():
            return head_name.read_text().strip().removeprefix("refs/heads/")
    raise Refusal("HEAD is detached; check out the branch to integrate")


def integrating_branch(base: str) -> str:
    """The branch to integrate -- never the base itself, which has nothing to integrate."""
    branch = branch_name()
    if branch == base:
        raise Refusal(
            f"the current branch is the base '{base}'; run this from the branch's worktree"
        )
    return branch


def pushed(branch: str) -> bool:
    """True when the branch tracks a remote branch; a local upstream (remote '.') is not a push."""
    remote = git("config", f"branch.{branch}.remote", check=False).stdout.strip()
    return remote not in ("", ".")


def dirty_files(cwd: Path | None = None, untracked: bool = True) -> list[str]:
    mode = "-uall" if untracked else "-uno"
    entries = git("status", "--porcelain", "-z", mode, cwd=cwd).stdout.split("\0")
    files, index = [], 0
    while index < len(entries):
        entry = entries[index]
        if entry:
            files.append(entry[3:])
            if (
                entry[0] in "RC"
            ):  # a rename or copy carries its source path as the next entry
                index += 1
                files.append(entries[index])
        index += 1
    return files


def matches(path: str, patterns: tuple[str, ...]) -> bool:
    name = Path(path).name
    return any(
        fnmatch.fnmatch(path if "/" in pattern else name, pattern)
        for pattern in patterns
    )


def tag(path: str) -> str:
    return "regenerate" if matches(path, REGENERATE_PATTERNS) else "review"


def backup_ref(branch: str) -> str:
    return f"backup/{branch}"


def ref_exists(ref: str) -> bool:
    return succeeds("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")


def merge_in_progress(cwd: Path | None = None) -> bool:
    return git_path("MERGE_HEAD", cwd).exists()


# --- resolve base -------------------------------------------------------------------------


@dataclass
class BaseState:
    base: str
    upstream: str | None
    relation: str  # local-only | equal | ahead | behind | diverged
    fast_forwarded: bool = False
    warnings: list[str] = field(default_factory=list)


def fetch_upstream(branch: str) -> str | None:
    """Fetch the branch's upstream; return a warning instead of failing when offline."""
    remote = git("config", f"branch.{branch}.remote", check=False).stdout.strip()
    merge = git("config", f"branch.{branch}.merge", check=False).stdout.strip()
    if not remote or not merge or remote == ".":
        return None
    result = git("fetch", "--quiet", remote, merge, check=False)
    if result.returncode != 0:
        return f"fetch from {remote} failed, using the last known {remote} state: {result.stderr.strip()}"
    return None


def read_base(base: str, fetch: bool) -> BaseState:
    """Fetch and compare -- never moves a local branch."""
    if not succeeds("rev-parse", "--verify", "--quiet", f"refs/heads/{base}"):
        raise Refusal(f"base branch '{base}' does not exist")
    upstream = upstream_of(base)
    if upstream is None:
        return BaseState(base, None, "local-only")
    warnings = []
    if fetch:
        warning = fetch_upstream(base)
        if warning:
            warnings.append(warning)
    local, remote = rev(base), rev(upstream)
    if local == remote:
        relation = "equal"
    elif is_ancestor(remote, local):
        relation = "ahead"
    elif is_ancestor(local, remote):
        relation = "behind"
    else:
        relation = "diverged"
    return BaseState(base, upstream, relation, warnings=warnings)


def sync_base(base: str, fetch: bool) -> BaseState:
    """Resolve the base, fast-forwarding a local base that is strictly behind its upstream."""
    state = read_base(base, fetch)
    if state.relation == "diverged":
        raise Refusal(
            f"{base} and {state.upstream} have diverged; reconcile {base} before integrating"
        )
    if state.relation == "behind" and state.upstream is not None:
        fast_forward(base, state.upstream)
        state.fast_forwarded = True
    return state


def fast_forward(base: str, upstream: str) -> None:
    checkout = checkout_of(base)
    if checkout is None:  # no working tree to keep in step: move the ref atomically
        git("update-ref", f"refs/heads/{base}", rev(upstream), rev(base))
        return
    result = git("merge", "--ff-only", "--quiet", upstream, cwd=checkout, check=False)
    if result.returncode != 0:
        raise Refusal(
            f"cannot fast-forward {base} in {checkout}: {result.stderr.strip()}"
        )


# --- reports ------------------------------------------------------------------------------


def upstream_commits(since: str, until: str) -> list[str]:
    return [
        line
        for line in out(
            "log", "--reverse", "--format=%h %s", f"{since}..{until}"
        ).splitlines()
        if line
    ]


def upstream_epics(since: str, until: str) -> list[dict]:
    """Epic directories changed upstream, each with its BDD scenarios when present."""
    paths = changed_files(since, until)
    epic_dirs = sorted(
        {
            Path(p).parts[2]
            for p in paths
            if p.startswith(".devtool/epic/") and len(Path(p).parts) > 3
        }
    )
    root = Path.cwd()
    epics = []
    for epic_dir in epic_dirs:
        bdd = resolve_epic_doc_at(
            root, until, f".devtool/epic/{epic_dir}", "bdd_scenarios"
        )
        epics.append({"epic_dir": epic_dir, "bdd": bdd})
    return epics


def upstream_context(since: str, onto: str, head: str) -> dict:
    upstream_files = changed_files(since, onto)
    branch_files = set(changed_files(onto if is_ancestor(onto, head) else since, head))
    return {
        "upstream_commits": upstream_commits(since, onto),
        "upstream_epics": upstream_epics(since, onto),
        "overlap_files": sorted(branch_files.intersection(upstream_files)),
        "bootstrap_required": any(
            matches(p, MANIFEST_PATTERNS) for p in upstream_files
        ),
    }


def predict(target: str, head: str) -> tuple[str, list[str]]:
    if is_ancestor(target, head):
        return "noop", []
    result = git(
        "merge-tree",
        "--write-tree",
        "--name-only",
        "--no-messages",
        target,
        head,
        check=False,
    )
    if result.returncode == 0:
        return "clean", []
    if result.returncode == 1:
        return "conflicts", sorted(
            {line for line in result.stdout.splitlines()[1:] if line}
        )
    raise GitError(f"git merge-tree failed: {result.stderr.strip()}")


# --- commands -----------------------------------------------------------------------------


def cmd_sync_base(args) -> tuple[int, dict]:
    state = sync_base(args.base, args.fetch)
    return EXIT_OK, {
        "command": "sync-base",
        "base": state.base,
        "upstream": state.upstream,
        "relation": state.relation,
        "fast_forwarded": state.fast_forwarded,
        "warnings": state.warnings,
    }


def _changed_test_files(since: str, head: str) -> list[str]:
    raw = out("diff", "--name-only", "--no-renames", "--diff-filter=ACMR", since, head)
    is_test_file = test_file_rule(Path(out("rev-parse", "--show-toplevel")))
    return sorted(
        path
        for path in raw.splitlines()
        if matches(path, TEST_FILE_PATTERNS)
        or (Path(path).suffix.lower() in _TEST_CODE_SUFFIXES and is_test_file(path))
    )


def _find_sha_pinned_refs(since: str, head: str) -> list[dict[str, str]]:
    branch_shas = [
        line.strip().lower()
        for line in out("rev-list", f"{since}..{head}").splitlines()
        if line.strip()
    ]
    if not branch_shas:
        return []
    root = Path(out("rev-parse", "--show-toplevel"))
    candidates: list[Path] = []
    gate_ledger = root / ".devtool" / "GATE_LEDGER.md"
    if gate_ledger.is_file() and not gate_ledger.is_symlink():
        candidates.append(gate_ledger)
    epic_root = root / ".devtool" / "epic"
    if epic_root.is_dir():
        for handoff in sorted(epic_root.glob("*/handoff.md")):
            if (
                handoff.is_file()
                and not handoff.is_symlink()
                and not handoff.name.endswith(".vi.md")
            ):
                candidates.append(handoff)
    refs: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel_path = path.relative_to(root).as_posix()
        for match in _SHA_TOKEN_RE.finditer(text):
            token = match.group(0)
            if any(sha.startswith(token) for sha in branch_shas):
                key = (rel_path, token)
                if key not in seen:
                    seen.add(key)
                    refs.append({"file": rel_path, "sha": token})
    return refs


def cmd_preflight(args) -> tuple[int, dict]:
    branch = integrating_branch(args.base)
    state = read_base(args.base, args.fetch)
    target: str = (
        state.upstream
        if state.relation == "behind" and state.upstream is not None
        else args.base
    )
    head = rev("HEAD")
    since = merge_base(head, target)
    rebasing = rebase_in_progress()
    merging = merge_in_progress()
    # Mid-rebase the detached HEAD already sits on the base, so a prediction would read "noop".
    conflicts: list[str]
    if rebasing:
        tier, conflicts = "rebase-in-progress", []
    elif merging:
        tier, conflicts = "merge-in-progress", []
    else:
        tier, conflicts = predict(target, head)
    warnings = list(state.warnings)
    if state.relation == "diverged":
        warnings.append(
            f"{args.base} and {state.upstream} have diverged; reconcile {args.base} first"
        )
    if rebasing:
        warnings.append(
            "a rebase is in progress; run rebase --continue or rebase --abort"
        )
    if merging:
        warnings.append(
            "a merge is in progress; run rebase --continue or rebase --abort"
        )
    if dirty_files(untracked=False):
        warnings.append("the worktree has uncommitted changes")
    if pushed(branch):
        warnings.append(f"{branch} has already been pushed; it will not be rebased")
    sha_pinned_refs = [] if rebasing else _find_sha_pinned_refs(since, head)
    if sha_pinned_refs:
        pinned_files = ", ".join(sorted({ref["file"] for ref in sha_pinned_refs}))
        warnings.append(
            f"branch commits are SHA-pinned in {pinned_files}; rebasing rewrites commit SHAs "
            f"— consider running rebase --base {args.base} --strategy merge"
        )
    return EXIT_OK, {
        "command": "preflight",
        "branch": branch,
        "base": args.base,
        "upstream": state.upstream,
        "relation": state.relation,
        "target": target,
        "merge_base": since,
        "predicted_tier": tier,
        "conflicts": [{"path": p, "tag": tag(p)} for p in conflicts],
        "sha_pinned_refs": sha_pinned_refs,
        **upstream_context(since, target, head),
        "warnings": warnings,
    }


def merge_outcome(branch: str, result: subprocess.CompletedProcess) -> tuple[int, dict]:
    if merge_in_progress():
        conflicted = [
            p for p in out("diff", "--name-only", "--diff-filter=U").splitlines() if p
        ]
        if conflicted:
            return EXIT_CONFLICT, {
                "command": "rebase",
                "branch": branch,
                "strategy": "merge",
                "result": "stopped",
                "conflicts": [{"path": p, "tag": tag(p)} for p in conflicted],
            }
        raise GitError(f"git merge failed: {result.stderr.strip()}")
    if result.returncode != 0:
        raise GitError(f"git merge failed: {result.stderr.strip()}")
    return EXIT_OK, {
        "command": "rebase",
        "branch": branch,
        "strategy": "merge",
        "result": "complete",
        "head": rev("HEAD"),
    }


def rebase_outcome(
    branch: str, result: subprocess.CompletedProcess
) -> tuple[int, dict]:
    if rebase_in_progress():
        conflicted = out("diff", "--name-only", "--diff-filter=U").splitlines()
        replaying = git(
            "log", "-1", "--format=%h %s", "REBASE_HEAD", check=False
        ).stdout.strip()
        return EXIT_CONFLICT, {
            "command": "rebase",
            "branch": branch,
            "result": "stopped",
            "replaying": replaying,
            "conflicts": [{"path": p, "tag": tag(p)} for p in conflicted if p],
        }
    if result.returncode != 0:
        raise GitError(f"git rebase failed: {result.stderr.strip()}")
    return EXIT_OK, {
        "command": "rebase",
        "branch": branch,
        "result": "complete",
        "head": rev("HEAD"),
    }


def merge_scope(branch: str) -> str:
    """The scope of the subject of a base merge: the branch without `epic/`, in capitals, `_` for other characters."""
    return re.sub(r"[^A-Z0-9_-]", "_", branch.removeprefix("epic/").upper())


def cmd_rebase(args) -> tuple[int, dict]:
    branch = integrating_branch(args.base)
    strategy = getattr(args, "strategy", "rebase")
    if args.abort or args.cont:
        if merge_in_progress():
            if args.abort:
                git("merge", "--abort")
                backup = backup_ref(branch)
                restored = ref_exists(backup) and rev("HEAD") == rev(backup)
                return EXIT_OK, {
                    "command": "rebase",
                    "branch": branch,
                    "strategy": "merge",
                    "result": "aborted",
                    "restored_to_backup": restored,
                }
            result = git("commit", "--no-edit", check=False)
            return merge_outcome(branch, result)
        if not rebase_in_progress():
            raise Refusal("no rebase or merge is in progress")
        if args.abort:
            git("rebase", "--abort")
            restored = rev("HEAD") == rev(backup_ref(branch))
            return EXIT_OK, {
                "command": "rebase",
                "branch": branch,
                "result": "aborted",
                "restored_to_backup": restored,
            }
        result = git(
            "-c",
            "rerere.enabled=true",
            "-c",
            "rerere.autoUpdate=false",
            "rebase",
            "--continue",
            check=False,
        )
        return rebase_outcome(branch, result)
    if rebase_in_progress():
        raise Refusal(
            "a rebase is already in progress; use rebase --continue or rebase --abort"
        )
    if merge_in_progress():
        raise Refusal(
            "a merge is already in progress; use rebase --continue or rebase --abort"
        )
    if dirty_files(untracked=False):
        raise Refusal(
            "the worktree has uncommitted changes; commit them before rebasing"
        )
    if strategy == "rebase" and pushed(branch):
        raise Refusal(
            f"{branch} has already been pushed; rebasing it would need a force-push"
        )
    sync_base(args.base, args.fetch)
    head = rev("HEAD")
    git("branch", "--force", backup_ref(branch), head)
    if is_ancestor(args.base, head):
        return EXIT_OK, {
            "command": "rebase",
            "branch": branch,
            "strategy": strategy,
            "result": "noop",
            "head": head,
        }
    if strategy == "merge":
        result = git(
            "merge",
            "--no-ff",
            "-m",
            f"[{merge_scope(branch)}] Merge {args.base} into {branch}",
            args.base,
            check=False,
        )
        return merge_outcome(branch, result)
    result = git(
        "-c",
        "rerere.enabled=true",
        "-c",
        "rerere.autoUpdate=false",
        "rebase",
        "--no-update-refs",
        args.base,
        check=False,
    )
    return rebase_outcome(branch, result)


def normalised_diff(a: str, b: str) -> list[str]:
    """A zero-context diff without blob ids or line numbers: what changed, not where."""
    lines = []
    for line in git(
        "diff", "--binary", "-U0", "--no-color", "--no-ext-diff", a, b
    ).stdout.splitlines():
        if line.startswith("index "):
            continue
        lines.append("@@" if line.startswith("@@") else line)
    return lines


VERIFICATION = {
    "noop": {"finish": "keep the existing verdict", "task_boundary": "none"},
    "clean": {
        "finish": "full test suite, impact-analysis Check 2, regression checklist",
        "task_boundary": "analyze, build, Tier A unit tests",
    },
    "conflicts": {
        "finish": "the invoking lifecycle's full gate",
        "task_boundary": "full 3-tier test suite",
    },
}


def _is_archival_only_diff(a: str, b: str) -> bool:
    """Return True when every changed path in a..b is a Stage 4 archival/metadata file."""
    paths = changed_files(a, b)
    if not paths:
        return True
    return all(
        p == "CHANGELOG.md" or p.startswith((".devtool/", "docs/")) for p in paths
    )


def _receipt_certification_error(
    receipt: Mapping[str, Any], *, base_sha: str | None = None
) -> str | None:
    """Return a refusal reason if a receipt is pinned, uncertified, moved, or stale; None if acceptable."""
    if receipt.get("base_mode") == "pinned":
        return (
            "pinned_base_not_landing_certified: receipt has base_mode='pinned'; "
            "re-run Gate 4 against live base branch before landing"
        )
    if receipt.get("landing_certified") is False:
        return (
            "pinned_base_not_landing_certified: receipt has landing_certified=false; "
            "re-run Gate 4 against live base branch before landing"
        )
    if receipt.get("base_moved_during_run") is True:
        return (
            "base_moved_during_run: base branch moved during Gate 4 run; "
            "re-verify on the current base tip before landing"
        )
    if base_sha is not None:
        rec_base = receipt.get("base_sha")
        if (
            isinstance(rec_base, str)
            and rec_base.strip()
            and rec_base.strip() != base_sha
        ):
            return (
                f"receipt base_sha {rec_base.strip()[:12]} does not match live base "
                f"{base_sha[:12]}; re-verify before landing"
            )
    return None


def _guard_receipt_for_land(base_sha: str) -> None:
    receipt_path = Path("build/quality/gate4_receipt.json")
    if not receipt_path.is_file():
        return
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Refusal(f"cannot read {receipt_path}: {exc}") from exc
    if not isinstance(receipt, dict):
        raise Refusal(f"invalid receipt payload in {receipt_path}: expected object")
    err = _receipt_certification_error(receipt, base_sha=base_sha)
    if err is not None:
        raise Refusal(err)


def _has_valid_post_rebase_receipt(onto: str, head: str) -> bool:
    """Return True when a certified Gate 4 receipt covers HEAD or HEAD~1 (parent of archival commit) after rebasing onto `onto`."""
    receipt_path = Path("build/quality/gate4_receipt.json")
    if not receipt_path.is_file():
        return False
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    if not isinstance(receipt, dict):
        return False
    if receipt.get("status") != "PASS" or receipt.get("gate4_complete") is not True:
        return False
    if _receipt_certification_error(receipt) is not None:
        return False
    rec_sha_raw = receipt.get("repository_sha")
    if not isinstance(rec_sha_raw, str) or not rec_sha_raw.strip():
        return False
    rec_sha = rec_sha_raw.strip()
    if not ref_exists(rec_sha) or not is_ancestor(onto, rec_sha):
        return False
    rec_resolved = rev(rec_sha)
    if rec_resolved == head:
        return True
    if ref_exists("HEAD~1") and rec_resolved == rev("HEAD~1"):
        return _is_archival_only_diff("HEAD~1", head)
    return False


def cmd_verify_tier(args) -> tuple[int, dict]:
    branch = integrating_branch(args.base)
    if rebase_in_progress():
        raise Refusal("a rebase is in progress; finish or abort it first")
    if merge_in_progress():
        raise Refusal("a merge is in progress; finish or abort it first")
    head = rev("HEAD")
    onto = merge_base(head, args.base)
    base_tip = rev(args.base) if ref_exists(args.base) else ""
    backup = backup_ref(branch)
    if (
        not ref_exists(backup)
        or rev(backup) == head
        or (onto == base_tip and _has_valid_post_rebase_receipt(onto, head))
    ):
        tier, since = "noop", onto
    else:
        since = merge_base(backup, onto)
        same = normalised_diff(since, backup) == normalised_diff(onto, head)
        tier = "clean" if same else "conflicts"
    warnings: list[str] = []
    if dirty_files(untracked=False):
        warnings.append("the worktree has uncommitted changes")
    base_behind = (
        int(out("rev-list", "--count", f"{head}..{args.base}")) if base_tip else 0
    )
    if base_behind:
        warnings.append(
            f"{args.base} has {base_behind} commit(s) that {branch} lacks; "
            "run preflight and rebase again before you verify"
        )
    return EXIT_OK, {
        "command": "verify-tier",
        "branch": branch,
        "tier": tier,
        "verification": VERIFICATION[tier],
        "candidate_sha": head,
        "base_behind": base_behind,
        "changed_test_files": _changed_test_files(onto, head),
        **upstream_context(since, onto, head),
        "warnings": warnings,
    }


def guard_epic_closure(base: str, sha: str, allowed: list[str]) -> list[str]:
    """Refuse a finished epic that nobody closed; return the warnings of a landing that may go on."""
    root = Path.cwd()
    try:
        open_slugs = newly_open_epics(root, base, sha)
        designs = unrecorded_designs(root, base, sha)
    except (OSError, subprocess.SubprocessError) as error:
        raise GitError(f"could not read the epics of {sha[:12]}: {error}") from error
    waived = {normalize_slug(slug) for slug in allowed}
    blocking = [slug for slug in open_slugs if normalize_slug(slug) not in waived]
    if blocking:
        raise Refusal(
            f"every task of {', '.join(blocking)} is done but the epic is not closed, so the tasks "
            f"dashboard would show it as unfinished after the merge. {closing_steps(blocking)}, "
            "verify the new tip and land again. When your human partner wants it to stay open, "
            "repeat the command with --allow-open-epic <slug>"
        )
    warnings = [
        f"{slug} landed without being closed; {closing_steps([slug])}"
        for slug in open_slugs
    ]
    if designs:
        warnings.append(recording_step(designs))
    return warnings


def store_base_gate(base: str) -> str:
    """Keep the certified receipt as the result of the new base; a failure comes back as a warning, never as an error."""
    try:
        proc = subprocess.run(
            [sys.executable, str(BASE_GATE_SCRIPT), "store", "--base", base],
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
            timeout=BASE_GATE_TIMEOUT_SEC,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return f"warning: not stored: {error}"
    if proc.returncode == 0:
        return proc.stdout.strip()
    lines = (proc.stderr or proc.stdout).strip().splitlines()
    return f"warning: not stored: {lines[-1] if lines else f'exit {proc.returncode}'}"


@dataclass
class _LandingTurnLease:
    common_dir: Path
    base: str
    epic: str
    branch: str
    token: str
    ephemeral: bool
    override_applied: bool
    previous_turn: dict[str, Any] | None
    landed_entry: dict[str, Any]


def _resolve_landing_epic(branch: str, explicit_epic: str | None) -> tuple[str, bool]:
    """Return (validated_slug, is_explicit) for turn matching and ephemeral records."""
    if explicit_epic is not None and explicit_epic.strip():
        try:
            return landing_queue.validate_slug(explicit_epic), True
        except ValueError as exc:
            raise Refusal(str(exc)) from exc
    raw = branch.removeprefix("epic/").strip("/")
    sanitized = re.sub(r"[^A-Za-z0-9._-]+", "-", raw).strip("-.") or "branch"
    return landing_queue.validate_slug(sanitized), False


def _turn_matches_branch(
    active: Mapping[str, Any], branch: str, epic_slug: str, explicit_epic: bool
) -> bool:
    active_norm = landing_queue.normalize_slug(str(active.get("epic") or ""))
    target_norm = landing_queue.normalize_slug(epic_slug)
    if explicit_epic:
        return bool(active_norm and active_norm == target_norm)
    return active.get("branch") == branch or bool(
        active_norm and active_norm == target_norm
    )


def _format_remaining_ttl(remaining_sec: int | None) -> str:
    if remaining_sec is None:
        return "no-expiry"
    if remaining_sec < 60:
        return f"{remaining_sec}s"
    return f"{remaining_sec // 60}m"


def _check_turn_state(
    bstate: Mapping[str, Any],
    base: str,
    branch: str,
    epic_slug: str,
    explicit_epic: bool,
    break_turn: bool,
    confirm_text: str,
    now: datetime,
    lock_dir: Path,
) -> tuple[str, dict[str, Any] | None]:
    """Classify turn eligibility: ('owned'|'ephemeral'|'override_turn'|'override_queue', active_copy)."""
    active = bstate.get("active_turn")
    if isinstance(active, dict):
        if _turn_matches_branch(active, branch, epic_slug, explicit_epic):
            return "owned", dict(active)
        if not break_turn:
            rem = landing_queue._ttl_remaining_seconds(active, now, lock_dir)
            raise Refusal(
                f"landing turn on '{base}' is held by {active.get('epic')} "
                f"(state={active.get('state')}, since={active.get('since')}, "
                f"remaining_ttl={_format_remaining_ttl(rem)}); "
                "wait for release or use --break-turn --confirm-text '<reason>'"
            )
        if not confirm_text:
            raise Refusal("--break-turn requires non-empty --confirm-text")
        return "override_turn", dict(active)
    queued = bstate.get("queue")
    if isinstance(queued, list) and queued:
        if not break_turn:
            waiting = ", ".join(
                str(item.get("epic", "?"))
                for item in queued
                if isinstance(item, Mapping)
            )
            raise Refusal(
                f"no active_turn on '{base}' while epic(s) wait in queue ({waiting}); "
                "run `d3nexus landing-queue claim` first"
            )
        if not confirm_text:
            raise Refusal("--break-turn requires non-empty --confirm-text")
        return "override_queue", None
    return "ephemeral", None


def _verify_turn_before_land(
    repo_root: Path,
    base: str,
    branch: str,
    epic_slug: str,
    explicit_epic: bool,
    break_turn: bool,
    confirm_text: str,
) -> None:
    """Evaluate lazy TTLs and reject out-of-turn landings before ancestry/merge checks."""
    common_dir = landing_queue.get_git_common_dir(repo_root)
    lock_dir = landing_queue.resolve_lock_dir()
    now = landing_queue._utc_now()
    with landing_queue.queue_lock(common_dir):
        state = landing_queue.load_state(common_dir)
        changed = landing_queue.evaluate_lazy_ttls(
            state, repo_root, base, now=now, lock_dir=lock_dir, common_dir=common_dir
        )
        if changed:
            landing_queue.save_state(common_dir, state)
        _check_turn_state(
            landing_queue._branch_state(state, base),
            base,
            branch,
            epic_slug,
            explicit_epic,
            break_turn,
            confirm_text,
            now,
            lock_dir,
        )


def _find_queued_review_done_at(
    bstate: Mapping[str, Any], epic_slug: str
) -> str | None:
    target_norm = landing_queue.normalize_slug(epic_slug)
    for section in ("queue", "parked"):
        for item in bstate.get(section) or ():
            if (
                isinstance(item, Mapping)
                and landing_queue.normalize_slug(str(item.get("epic") or ""))
                == target_norm
            ):
                raw = item.get("review_done_at")
                if isinstance(raw, str) and raw.strip():
                    return raw
    return None


def _acquire_landing_lease(
    repo_root: Path,
    base: str,
    branch: str,
    epic_slug: str,
    explicit_epic: bool,
    break_turn: bool,
    confirm_text: str,
    old_base: str,
    sha: str,
) -> _LandingTurnLease:
    """Re-verify turn ownership under queue.lock and transition active_turn to LANDING."""
    common_dir = landing_queue.get_git_common_dir(repo_root)
    lock_dir = landing_queue.resolve_lock_dir()
    now = landing_queue._utc_now()
    now_iso = landing_queue._format_iso(now)
    with landing_queue.queue_lock(common_dir):
        current_base = rev(base, cwd=repo_root)
        if current_base != old_base:
            raise Refusal(
                f"{base} moved from {old_base[:12]} to {current_base[:12]} before "
                "landing lease acquisition; run preflight and rebase again",
                EXIT_PRECONDITION,
            )
        state = landing_queue.load_state(common_dir)
        landing_queue.evaluate_lazy_ttls(
            state, repo_root, base, now=now, lock_dir=lock_dir, common_dir=common_dir
        )
        bstate = landing_queue._branch_state(state, base)
        mode, prev_turn = _check_turn_state(
            bstate,
            base,
            branch,
            epic_slug,
            explicit_epic,
            break_turn,
            confirm_text,
            now,
            lock_dir,
        )
        if mode == "owned" and prev_turn is not None:
            active = bstate["active_turn"]
            token = str(active.get("token") or "") or secrets.token_hex(16)
            active["token"] = token
            active["state"] = "LANDING"
            active["state_since"] = now_iso
            active["heartbeat_at"] = now_iso
            active["verified_base_sha"] = old_base
            active["verified_head_sha"] = sha
            active["runner_pid"] = None
            active["runner_started"] = None
            active["last_lock_held_at"] = None
            active["runner_lock_exited_at"] = None
            landing_queue.append_history(
                state, base, "SET_STATE", str(active["epic"]), "state=LANDING", now=now
            )
            landing_queue.save_state(common_dir, state)
            return _LandingTurnLease(
                common_dir=common_dir,
                base=base,
                epic=str(active["epic"]),
                branch=branch,
                token=token,
                ephemeral=bool(active.get("ephemeral", False)),
                override_applied=False,
                previous_turn=prev_turn,
                landed_entry=dict(active),
            )

        override_applied = mode in ("override_turn", "override_queue")
        token = secrets.token_hex(16)
        review_done = (
            _find_queued_review_done_at(bstate, epic_slug) if override_applied else None
        ) or now_iso
        turn: dict[str, Any] = {
            "epic": epic_slug,
            "branch": branch,
            "state": "LANDING",
            "token": token,
            "since": now_iso,
            "state_since": now_iso,
            "heartbeat_at": now_iso,
            "enqueued_at": review_done,
            "review_done_at": review_done,
            "owner_priority": 0,
            "pass_over_count": 0,
            "depends_on": [],
            "changed_files": [],
            "contract_domains": [],
            "migration_files": [],
            "is_unit0_shared_only": False,
            "owner_pid": None,
            "owner_started": None,
            "runner_pid": None,
            "runner_started": None,
            "last_lock_held_at": None,
            "runner_lock_exited_at": None,
            "verified_base_sha": old_base,
            "verified_head_sha": sha,
            "receipt_path": None,
            "ephemeral": True,
        }
        if override_applied:
            overrode = (
                str(prev_turn.get("epic"))
                if isinstance(prev_turn, dict) and prev_turn.get("epic")
                else "queue"
            )
            bstate.setdefault("owner_overrides", []).append(
                {
                    "ts": now_iso,
                    "epic": epic_slug,
                    "overrode": overrode,
                    "confirm_text": confirm_text,
                }
            )
            landing_queue.append_history(
                state,
                base,
                "BREAK_TURN",
                epic_slug,
                f"overrode={overrode}; confirm={confirm_text}",
                now=now,
            )
        bstate["active_turn"] = turn
        landing_queue.save_state(common_dir, state)
        return _LandingTurnLease(
            common_dir=common_dir,
            base=base,
            epic=epic_slug,
            branch=branch,
            token=token,
            ephemeral=True,
            override_applied=override_applied,
            previous_turn=prev_turn,
            landed_entry=dict(turn),
        )


def _refresh_landing_heartbeat(lease: _LandingTurnLease) -> None:
    """Refresh active_turn.heartbeat_at under queue.lock before running git merge."""
    now_iso = landing_queue._format_iso(landing_queue._utc_now())
    with landing_queue.queue_lock(lease.common_dir):
        state = landing_queue.load_state(lease.common_dir)
        bstate = landing_queue._branch_state(state, lease.base)
        active = bstate.get("active_turn")
        if isinstance(active, dict) and active.get("token") == lease.token:
            active["heartbeat_at"] = now_iso
            landing_queue.save_state(lease.common_dir, state)


def _release_landing_lease(
    lease: _LandingTurnLease,
    repo_root: Path,
    *,
    succeeded: bool,
    merge_commit: str = "",
) -> None:
    """Finalize LANDED state on success or roll LANDING back safely on failure."""
    now = landing_queue._utc_now()
    now_iso = landing_queue._format_iso(now)
    with landing_queue.queue_lock(lease.common_dir):
        state = landing_queue.load_state(lease.common_dir)
        bstate = landing_queue._branch_state(state, lease.base)
        active = bstate.get("active_turn")
        if not isinstance(active, dict) or active.get("token") != lease.token:
            if succeeded:
                epic_norm = landing_queue.normalize_slug(lease.epic)
                is_pending = epic_norm in landing_queue._pending_slug_norms(bstate)
                since_raw = lease.landed_entry.get("since") or lease.landed_entry.get(
                    "state_since"
                )
                since_dt = (
                    landing_queue._parse_iso(since_raw)
                    if isinstance(since_raw, str)
                    else None
                )
                already_landed = since_dt is not None and any(
                    isinstance(ev, Mapping)
                    and ev.get("base") == lease.base
                    and ev.get("event") == "LANDED"
                    and landing_queue.normalize_slug(str(ev.get("epic", "")))
                    == epic_norm
                    and isinstance(ev.get("ts"), str)
                    and (ev_dt := landing_queue._parse_iso(ev["ts"])) is not None
                    and ev_dt >= since_dt
                    for ev in state.get("history") or ()
                )
                if is_pending and not already_landed:
                    detail = f"merge={merge_commit[:12]}" if merge_commit else "landed"
                    landing_queue.apply_landed_side_effects(
                        lease.common_dir,
                        state,
                        lease.base,
                        lease.landed_entry,
                        now=now,
                        detail=detail,
                    )
                    landing_queue.save_state(lease.common_dir, state)
                    print(
                        f"warning: landing turn token for '{lease.epic}' changed or expired during merge; "
                        "recorded LANDED side effects by epic slug",
                        file=sys.stderr,
                    )
                else:
                    print(
                        f"warning: landing turn token for '{lease.epic}' changed or expired during merge; "
                        "LANDED side effects already recorded or epic no longer pending",
                        file=sys.stderr,
                    )
            return
        if succeeded:
            prev = lease.previous_turn
            if (
                lease.override_applied
                and isinstance(prev, dict)
                and not prev.get("ephemeral", False)
            ):
                park = prev.get("state") == "AWAITING_OWNER" or (
                    landing_queue._receipt_exists(repo_root, prev)
                )
                bstate["parked" if park else "queue"].append(
                    landing_queue._entry_from_turn(
                        prev,
                        state_label="PARKED_READY" if park else "QUEUED",
                        now_iso=now_iso,
                        parked_reason=f"overridden_by:{lease.epic}" if park else None,
                        resume_priority=park,
                    )
                )
            detail = f"merge={merge_commit[:12]}" if merge_commit else "landed"
            landing_queue.apply_landed_side_effects(
                lease.common_dir,
                state,
                lease.base,
                lease.landed_entry,
                now=now,
                detail=detail,
            )
            landing_queue.save_state(lease.common_dir, state)
            return

        if lease.override_applied:
            bstate["active_turn"] = lease.previous_turn
            landing_queue.append_history(
                state,
                lease.base,
                "BREAK_TURN_ROLLBACK",
                lease.epic,
                "merge failed or rolled back; restored previous turn",
                now=now,
            )
        elif lease.ephemeral:
            bstate["active_turn"] = None
            landing_queue.append_history(
                state,
                lease.base,
                "LANDING_ROLLBACK",
                lease.epic,
                "ephemeral merge failed or rolled back",
                now=now,
            )
        else:
            prev = lease.previous_turn or {}
            active["state"] = "AWAITING_OWNER"
            active["state_since"] = now_iso
            active["heartbeat_at"] = now_iso
            active["verified_base_sha"] = prev.get("verified_base_sha")
            active["verified_head_sha"] = prev.get("verified_head_sha")
            active["runner_pid"] = None
            active["runner_started"] = None
            active["last_lock_held_at"] = None
            active["runner_lock_exited_at"] = None
            landing_queue.append_history(
                state,
                lease.base,
                "LANDING_ROLLBACK",
                lease.epic,
                "merge failed or rolled back; reverted to AWAITING_OWNER",
                now=now,
            )
        landing_queue.save_state(lease.common_dir, state)


def cmd_land(args) -> tuple[int, dict]:
    if not TITLE_RE.match(args.title):
        raise Refusal("title must look like '[SCOPE] Title', with no trailing period")
    lease_path = Path("build/quality/.gate4_active.lease")
    if lease_path.is_file():
        raise Refusal(
            "a Gate 4 quality verification lease is currently active (build/quality/.gate4_active.lease); wait for it to finish before landing"
        )
    branch = integrating_branch(args.base)
    epic_slug, explicit_epic = _resolve_landing_epic(
        branch, getattr(args, "epic", None)
    )
    break_turn = bool(getattr(args, "break_turn", False))
    confirm_text = str(getattr(args, "confirm_text", None) or "").strip()
    if rebase_in_progress():
        raise Refusal("a rebase is in progress; finish or abort it first")
    if merge_in_progress():
        raise Refusal("a merge is in progress; finish or abort it first")
    waiting = _ledger_set_aside.left_over(Path.cwd())
    if waiting:
        raise Refusal(
            f"ledger rows of an earlier landing wait in {waiting[0]}; "
            f"run restore-ledgers --base {args.base}"
        )
    if not ref_exists(args.verified):
        raise Refusal(f"'{args.verified}' is not a commit")
    sync_base(args.base, args.fetch)
    sha = rev(args.verified)
    tip = rev(branch)
    if tip != sha:
        raise Refusal(
            f"{branch} is at {tip[:12]}, not the verified {sha[:12]}; verify the current tip"
        )
    old_base = rev(args.base)
    if old_base == sha:
        raise Refusal(
            f"{branch} has no commits that {args.base} lacks; nothing to land"
        )
    repo_root = Path.cwd()
    _verify_turn_before_land(
        repo_root, args.base, branch, epic_slug, explicit_epic, break_turn, confirm_text
    )
    if not is_ancestor(old_base, sha):
        raise Refusal(
            f"{args.base} has moved since the rebase; run preflight and rebase again"
        )
    warnings = guard_epic_closure(args.base, sha, args.allow_open_epic)
    _guard_receipt_for_land(old_base)
    message = [
        "-m",
        args.title,
        "-m",
        out(
            "log",
            "--no-show-signature",
            "--reverse",
            "--format=- %s",
            f"{old_base}..{sha}",
        ),
    ]
    checkout = checkout_of(args.base)
    ledgers: list[str] = []
    if checkout is not None:
        ledgers = guard_checkout(checkout, changed_files(old_base, sha), old_base, sha)
    lease = _acquire_landing_lease(
        repo_root,
        args.base,
        branch,
        epic_slug,
        explicit_epic,
        break_turn,
        confirm_text,
        old_base,
        sha,
    )
    aside: Path | None = None
    succeeded = False
    merge_commit = ""
    try:
        if checkout is None:
            merge = out(
                "commit-tree", f"{sha}^{{tree}}", "-p", old_base, "-p", sha, *message
            )
            git("update-ref", f"refs/heads/{args.base}", merge, old_base)
        else:
            if ledgers:
                aside = _ledger_set_aside.set_aside(checkout, ledgers, old_base, sha)
            _refresh_landing_heartbeat(lease)
            result = git(
                "merge",
                "--no-ff",
                "--no-edit",
                "--no-log",
                *message,
                branch,
                cwd=checkout,
                check=False,
                extra_env={"D3NEXUS_LANDING_TOKEN": lease.token},
            )
            if (
                result.returncode != 0
            ):  # a hook can reject the merge after git has staged it
                aborted = git("merge", "--abort", cwd=checkout, check=False)
                if aborted.returncode == 0:
                    outcome = "was aborted"
                else:
                    why = " ".join(aborted.stderr.split())
                    outcome = (
                        f"could not be aborted ({why}); check git status there "
                        "and run git merge --abort or git reset --merge yourself"
                    )
                raise GitError(
                    with_note(
                        f"git merge failed in {checkout} and {outcome}: {result.stderr.strip()}",
                        return_ledger_rows(aside),
                    )
                )
        try:
            check_landed(args.base, old_base, sha, checkout)
        except Refusal as refusal:  # check_landed has put the base back
            raise Refusal(
                with_note(str(refusal), return_ledger_rows(aside)), refusal.code
            ) from None
        except GitError as error:
            raise GitError(with_note(str(error), return_ledger_rows(aside))) from None
        merge_commit = rev(args.base)
        succeeded = True
    finally:
        _release_landing_lease(
            lease, repo_root, succeeded=succeeded, merge_commit=merge_commit
        )
    note = return_ledger_rows(aside)
    if note:
        warnings.append(note)
    base_gate = store_base_gate(args.base)
    pool_cleanup = cleanup_landed_worker_branches(branch, args.base)
    build_cache, problems = drop_landed_build_caches(branch, args.base)
    warnings.extend(problems)
    return EXIT_OK, {
        "command": "land",
        "branch": branch,
        "base": args.base,
        "merge_commit": merge_commit,
        "verified_sha": sha,
        "checkout": str(checkout) if checkout else None,
        "pool_cleanup": pool_cleanup,
        "build_cache": build_cache,
        "base_gate": base_gate,
        "warnings": warnings,
    }


def return_ledger_rows(folder: Path | None) -> str | None:
    """Put the set-aside ledger rows back; the warning that names the folder when that fails, else `None`."""
    if folder is None:
        return None
    try:
        _ledger_set_aside.put_back(folder)
    except (_ledger_set_aside.LedgerProblem, OSError) as problem:
        return f"ledger rows of other epics are still in {folder} ({problem}); run restore-ledgers"
    return None


def with_note(text: str, note: str | None) -> str:
    return f"{text}; {note}" if note else text


def slot_prefixes(branch: str) -> tuple[str, ...]:
    """How the names of the slot branches of `branch` start; empty when it has no epic name."""
    epic_raw = branch.removeprefix("epic/").strip("/")
    variants = list(
        dict.fromkeys(
            [epic_raw, epic_raw.replace("-", "_"), epic_raw.replace("_", "-")]
        )
    )
    return tuple(
        prefix
        for v in variants
        if v
        for prefix in (f"epic/{v}-slot-", f"worker/{v}/slot-")
    )


def cleanup_landed_worker_branches(branch: str, base: str) -> dict[str, list[str]]:
    """Safely prune stale worktrees and delete merged slot/orphan branches for a landed epic."""
    prefixes = slot_prefixes(branch)
    removed: list[str] = []
    preserved: list[str] = []
    preserved_in_use: list[str] = []

    git("worktree", "prune", check=False)
    if not prefixes:
        return {
            "removed": removed,
            "preserved": preserved,
            "preserved_in_use": preserved_in_use,
        }

    refs_out = out("for-each-ref", "--format=%(refname:short)", "refs/heads/")
    for candidate in sorted(r.strip() for r in refs_out.splitlines() if r.strip()):
        if not candidate.startswith(prefixes):
            continue
        wt = checkout_of(candidate)
        with contextlib.ExitStack() as held:
            if wt is not None and wt.is_dir():
                # The write lock of the slot is held from the first check until folder and branch are gone.
                try:
                    held.enter_context(_wr.checkout_guard(wt, real_home=None))
                except _wr.CheckoutBusy as busy:
                    preserved_in_use.append(f"{candidate}: {busy}")
                    continue
                if dirty_files(wt):
                    preserved.append(candidate)
                    continue
                if not is_ancestor(candidate, base):
                    preserved.append(candidate)
                    continue
                # The question about users is the last step before the removal; nothing runs between them.
                answer = _wu.in_use(wt)
                if answer is not None:
                    preserved_in_use.append(f"{candidate}: {answer}")
                    continue
                rm_res = git("worktree", "remove", "--force", str(wt), check=False)
                if rm_res.returncode != 0:
                    preserved.append(candidate)
                    continue
            elif not is_ancestor(candidate, base):
                preserved.append(candidate)
                continue

            # Safe to delete with -D because is_ancestor(candidate, base) verified full integration above.
            del_res = git("branch", "-D", candidate, check=False)
            if del_res.returncode == 0:
                removed.append(candidate)
            else:
                preserved.append(candidate)

    git("worktree", "prune", check=False)
    return {
        "removed": removed,
        "preserved": preserved,
        "preserved_in_use": preserved_in_use,
    }


def drop_landed_build_caches(branch: str, base: str) -> tuple[list[str], list[str]]:
    """Delete the Cargo `target/` of the landed branch and of the slots that stay; return `(report, warnings)`.

    The merge is final by now, so a problem is a warning and never an error.
    """
    report: list[str] = []
    warnings: list[str] = []
    try:
        refs = out("for-each-ref", "--format=%(refname:short)", "refs/heads/")
        prefixes = slot_prefixes(branch)
        slots = [r for r in refs.splitlines() if prefixes and r.startswith(prefixes)]
        for candidate in (branch, *sorted(slots)):
            checkout = checkout_of(candidate)
            # The main checkout has a `.git` folder; new worktrees are seeded from its `target/`.
            if checkout is None or (checkout / ".git").is_dir():
                continue
            target = checkout / "target"
            if not os.path.lexists(target):
                continue
            # The caller of `land` stands in the landed worktree, so only its `target/` is asked about.
            asked = target if candidate == branch else checkout
            try:
                with _wr.checkout_guard(checkout, real_home=None):
                    reason = why_target_stays(candidate, base, checkout, asked)
                    if reason is None:
                        shutil.rmtree(target)
            except _wr.CheckoutBusy as busy:
                reason = str(busy)
            except OSError as error:
                warnings.append(f"{target} could not be deleted: {error}")
                continue
            report.append(f"kept {target}: {reason}" if reason else f"removed {target}")
    except (GitError, OSError) as error:
        warnings.append(f"build folders were not checked: {error}")
    return report, warnings


def why_target_stays(branch: str, base: str, checkout: Path, asked: Path) -> str | None:
    """Why `target/` of `checkout` must stay, or `None`; the question about users comes last."""
    target = checkout / "target"
    if not is_ancestor(branch, base):
        return f"not merged into {base}"
    if target.is_symlink():
        return "a link"
    if not _ws._is_untracked_and_gitignored(checkout, "target"):
        return "not ignored by git"
    if not (target / "CACHEDIR.TAG").is_file():
        return "not a Cargo build folder"
    # The kit writes the window title into this file of every worktree; it is no sign of work.
    if set(dirty_files(checkout, untracked=False)) - {".vscode/settings.json"}:
        return "changed files"
    answer = _wu.in_use(asked)
    if answer is None and _ws.probe_active_writer_lock(target):
        return "a build runs"
    return answer


def guard_checkout(
    checkout: Path, touched: list[str], base_sha: str, candidate_sha: str
) -> list[str]:
    """Refuse a checkout that the merge would hurt; return the ledgers whose uncommitted rows are set aside, or `[]`."""
    if rebase_in_progress(checkout) or merge_in_progress(checkout):
        raise Refusal(f"{checkout} has a merge or rebase in progress")
    if not succeeds("diff", "--cached", "--quiet", cwd=checkout):
        raise Refusal(f"{checkout} has staged changes; a merge would record them")
    collisions = sorted(set(touched).intersection(dirty_files(checkout)))
    if not collisions:
        return []
    msg = f"dirty files in {checkout} collide with the merge: {', '.join(collisions)}"
    if not any(_ledger_set_aside.is_ledger(path) for path in collisions):
        raise Refusal(msg)
    try:
        return _ledger_set_aside.plan(checkout, collisions, base_sha, candidate_sha)
    except _ledger_set_aside.LedgerProblem as problem:
        raise Refusal(
            f"{msg}; the ledger rows cannot be set aside: {problem}. To keep them out of this "
            "epic's commit, copy the file outside the repository, restore it, land, and add the rows again"
        ) from problem


def check_landed(base: str, old_base: str, sha: str, checkout: Path | None) -> None:
    new_base = rev(base)
    problems = []
    if out("rev-parse", f"{new_base}^{{tree}}") != out("rev-parse", f"{sha}^{{tree}}"):
        problems.append("the merge tree differs from the verified tree")
    if rev(f"{new_base}^1") != old_base or rev(f"{new_base}^2") != sha:
        problems.append(
            "the merge commit's parents are not the old base and the verified sha"
        )
    if not problems:
        return
    if checkout is None:
        git("update-ref", f"refs/heads/{base}", old_base, new_base)
    else:
        git("reset", "--keep", old_base, cwd=checkout)
    raise Refusal(
        "; ".join(problems) + f"; {base} rolled back to {old_base[:12]}",
        EXIT_POSTCONDITION,
    )


def cmd_restore_ledgers(args) -> tuple[int, dict]:
    """Put back the ledger rows that a landing set aside and did not return."""
    checkout = checkout_of(args.base)
    if checkout is None:
        raise Refusal(f"{args.base} is not checked out")
    restored: list[str] = []
    report = {"command": "restore-ledgers", "base": args.base, "restored": restored}
    for folder in _ledger_set_aside.left_over(checkout):
        try:
            restored.extend(_ledger_set_aside.put_back(folder))
        except (_ledger_set_aside.LedgerProblem, OSError) as problem:
            print(render(args, report))  # what was restored, before the error
            raise Refusal(f"{folder} could not be put back: {problem}") from problem
    return EXIT_OK, report


# --- entry point --------------------------------------------------------------------------


def render(args, report: dict) -> str:
    return (
        json.dumps(report, indent=2) if args.format == "json" else to_markdown(report)
    )


def to_markdown(report: dict) -> str:
    lines = [f"## integrate_branch {report['command']}", ""]
    for key, value in report.items():
        if key == "command":
            continue
        label = key.replace("_", " ")
        if isinstance(value, list):
            lines.append(f"- **{label}**:" + ("" if value else " none"))
            for item in value:
                text = (
                    ", ".join(f"{k}: {v}" for k, v in item.items())
                    if isinstance(item, dict)
                    else item
                )
                lines.append(f"  - {text}")
        elif isinstance(value, dict):
            lines.append(f"- **{label}**:")
            lines.extend(f"  - {k}: {v}" for k, v in value.items())
        else:
            lines.append(f"- **{label}**: {value}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Rebase, measure and land a development branch."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, fetch: bool = True) -> argparse.ArgumentParser:
        sub = commands.add_parser(name)
        sub.add_argument("--base", default="develop")
        sub.add_argument("--format", choices=("markdown", "json"), default="markdown")
        if fetch:
            sub.add_argument("--no-fetch", dest="fetch", action="store_false")
        return sub

    add("sync-base")
    add("preflight")
    rebase = add("rebase")
    rebase.add_argument("--strategy", choices=("rebase", "merge"), default="rebase")
    mode = rebase.add_mutually_exclusive_group()
    mode.add_argument("--continue", dest="cont", action="store_true")
    mode.add_argument("--abort", action="store_true")
    add("verify-tier", fetch=False)
    land = add("land")
    land.add_argument("--verified", required=True)
    land.add_argument("--title", required=True)
    land.add_argument("--allow-open-epic", action="append", default=[], metavar="SLUG")
    land.add_argument("--epic", default=None)
    land.add_argument("--break-turn", action="store_true")
    land.add_argument("--confirm-text", default=None)
    add("restore-ledgers", fetch=False)
    return parser


COMMANDS = {
    "sync-base": cmd_sync_base,
    "preflight": cmd_preflight,
    "rebase": cmd_rebase,
    "verify-tier": cmd_verify_tier,
    "land": cmd_land,
    "restore-ledgers": cmd_restore_ledgers,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        check_git_version()
        code, report = COMMANDS[args.command](args)
    except Refusal as refusal:
        print(f"error: {refusal}", file=sys.stderr)
        return refusal.code
    except _ledger_set_aside.LedgerProblem as problem:
        print(f"error: {problem}", file=sys.stderr)
        return EXIT_PRECONDITION
    except GitError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_GIT
    print(render(args, report))
    return code


if __name__ == "__main__":
    sys.exit(main())
