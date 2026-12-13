"""Compute the revert set of a negative proof and restore it inside a worktree.

The revert set is every path the epic changed except tests, manifests and lifecycle files.
`apply_revert` puts those paths back to the merge base with `git checkout <merge_base> -- <path>`
or removes them; no patch is applied in reverse. The Rust adapter keeps the trailing inline test
module of a `.rs` file and the `mod` declarations that module needs. This module never creates a
worktree, never runs a test and has no command-line interface.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _stack_lifecycle_registry as registry  # noqa: E402

AMBIENT_GIT = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
LIFECYCLE_PREFIXES = (".devtool/", ".agents/")
PROBE_TIMEOUT_SECONDS = 120
# A `mod x;` in one of these files resolves next to it; in any other file, under `<stem>/`.
MODULE_DIRECTORY_FILES = ("mod.rs", "lib.rs", "main.rs")
CRATE_ROOT_FILES = ("lib.rs", "main.rs")
_MOD_DECLARATION_RE = re.compile(
    r"^[ \t]*(?P<decl>(?:pub(?:[ \t]*\([^)\n]*\))?[ \t]+)?"
    r"mod[ \t]+(?P<name>[^\W\d]\w*)[ \t]*;)",
    re.MULTILINE,
)
_TRAILING_BLANK_LINES_RE = re.compile(r"(?:\r?\n[ \t]*)+\Z")


@dataclass(frozen=True)
class RevertPlan:
    merge_base: str
    revert_paths: tuple[str, ...]  # sorted, repository-relative
    kept_paths: tuple[str, ...]  # changed paths that stay at HEAD


@dataclass(frozen=True)
class RevertOutcome:
    unsplittable: tuple[str, ...]  # files with inline tests that were reverted whole
    probe_failures: dict[str, str]  # stack id -> probe output tail


def _probe_rust(worktree: Path) -> str | None:
    if not (worktree / "Cargo.toml").is_file() or shutil.which("cargo") is None:
        return None
    try:
        done = subprocess.run(
            ["cargo", "metadata", "--no-deps", "--format-version", "1"],
            cwd=worktree,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=PROBE_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return f"cargo metadata timed out after {PROBE_TIMEOUT_SECONDS} seconds"
    if done.returncode == 0:
        return None
    tail = "\n".join(done.stdout.splitlines()[-5:])
    return tail or f"cargo metadata exited with {done.returncode}"


STATE_PROBES: dict[str, Callable[[Path], str | None]] = {"rust": _probe_rust}
PROBE_PROGRAMS: dict[str, tuple[str, ...]] = {"rust": ("cargo",)}


def row_stack(command: str) -> str | None:
    """The probe stack whose program is the base name of any shell token of `command`."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    names = {PurePosixPath(token).name for token in tokens}
    for stack, programs in PROBE_PROGRAMS.items():
        if names.intersection(programs):
            return stack
    return None


def _git(
    cwd: Path, *args: str, check: bool = True
) -> subprocess.CompletedProcess[bytes]:
    env = {key: value for key, value in os.environ.items() if key not in AMBIENT_GIT}
    return subprocess.run(
        ["git", *args], cwd=cwd, env=env, capture_output=True, check=check
    )


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8", "surrogateescape")


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8", "surrogateescape"))


def _changed_paths(root: Path, merge_base: str, head: str) -> set[str]:
    """Both sides of every entry of `git diff --name-status -M -z`."""
    output = _git(root, "diff", "--name-status", "-M", "-z", merge_base, head).stdout
    fields = os.fsdecode(output).split("\0")
    paths: set[str] = set()
    index = 0
    while index < len(fields) and fields[index]:
        width = 2 if fields[index][0] in "RC" else 1
        paths.update(fields[index + 1 : index + 1 + width])
        index += 1 + width
    return paths


def compute_revert_set(root: Path, merge_base: str, head: str = "HEAD") -> RevertPlan:
    """Split the paths changed between `merge_base` and `head` into reverted and kept."""
    test_globs = registry.test_path_globs(root)
    keep_globs = registry.proof_keep_globs(root)
    reverted: list[str] = []
    kept: list[str] = []
    for path in sorted(_changed_paths(root, merge_base, head)):
        is_kept = (
            registry.is_test_path(path, test_globs)
            or path.startswith(LIFECYCLE_PREFIXES)
            or registry.is_proof_kept_path(path, keep_globs)
        )
        (kept if is_kept else reverted).append(path)
    return RevertPlan(merge_base, tuple(reverted), tuple(kept))


def _base_bytes(worktree: Path, merge_base: str, path: str) -> bytes | None:
    done = _git(worktree, "show", f"{merge_base}:{path}", check=False)
    return done.stdout if done.returncode == 0 else None


def _exists_at(worktree: Path, merge_base: str, path: str) -> bool:
    return (
        _git(worktree, "cat-file", "-e", f"{merge_base}:{path}", check=False).returncode
        == 0
    )


def _is_crate_root(worktree: Path, path: str) -> bool:
    """`src/lib.rs` or `src/main.rs` directly under a directory that holds a `Cargo.toml`."""
    source = PurePosixPath(path)
    return (
        source.name in CRATE_ROOT_FILES
        and source.parent.name == "src"
        and (worktree / source.parent.parent / "Cargo.toml").is_file()
    )


def _remove_empty_directories(worktree: Path, directory: Path) -> None:
    while directory != worktree:
        try:
            directory.rmdir()
        except OSError:
            return
        directory = directory.parent


def _restore_default(worktree: Path, merge_base: str, path: str) -> None:
    target = worktree / path
    if _exists_at(worktree, merge_base, path):
        _git(worktree, "--literal-pathspecs", "checkout", merge_base, "--", path)
    elif _is_crate_root(worktree, path):
        _write(target, "")
    else:
        target.unlink(missing_ok=True)
        _remove_empty_directories(worktree, target.parent)


def _restore_rust(
    worktree: Path,
    merge_base: str,
    path: str,
    unsplittable: list[str],
    head_production: dict[str, str],
) -> None:
    target = worktree / path
    if not target.is_file():
        _restore_default(worktree, merge_base, path)
        return
    head = registry.split_rust_inline_tests(_read(target))
    head_production[path] = head.production
    base_bytes = _base_bytes(worktree, merge_base, path)
    base = (
        None
        if base_bytes is None
        else registry.split_rust_inline_tests(
            base_bytes.decode("utf-8", "surrogateescape")
        )
    )
    if head.kind == "unsplittable" or (
        base is not None and base.kind == "unsplittable"
    ):
        unsplittable.append(path)
        _restore_default(worktree, merge_base, path)
    elif head.kind == "none":
        _restore_default(worktree, merge_base, path)
    else:
        production = _TRAILING_BLANK_LINES_RE.sub("", base.production) if base else ""
        _write(target, f"{production}\n\n{head.tests}" if production else head.tests)


def _module_file_exists(worktree: Path, declaring: str, name: str) -> bool:
    source = PurePosixPath(declaring)
    directory = source.parent
    if source.name not in MODULE_DIRECTORY_FILES:
        directory = directory / source.stem
    return any(
        (worktree / directory / candidate).is_file()
        for candidate in (f"{name}.rs", f"{name}/mod.rs")
    )


def _top_level_declarations(text: str) -> list[re.Match[str]] | None:
    """`mod x;` declarations in code outside every `{}` block; None when `text` cannot be masked."""
    masked = registry._mask_rust_non_code(text)
    if masked is None:
        return None
    return [
        found
        for found in _MOD_DECLARATION_RE.finditer(masked)
        if masked.count("{", 0, found.start()) == masked.count("}", 0, found.start())
    ]


def _rewire_modules(
    worktree: Path, merge_base: str, path: str, head_production: str
) -> None:
    """Append the `mod x;` lines that HEAD added and whose module file survived pass 1."""
    target = worktree / path
    if not target.is_file():
        return
    base_bytes = _base_bytes(worktree, merge_base, path) or b""
    base = _top_level_declarations(base_bytes.decode("utf-8", "surrogateescape"))
    head = _top_level_declarations(head_production)
    if base is None or head is None:
        return
    base_names = {found.group("name") for found in base}
    lines = [
        found.group("decl") + "\n"
        for found in head
        if found.group("name") not in base_names
        and _module_file_exists(worktree, path, found.group("name"))
    ]
    if lines:
        text = _read(target)
        separator = "" if not text or text.endswith("\n") else "\n"
        _write(target, text + separator + "".join(lines))


def _run_probes(worktree: Path) -> dict[str, str]:
    failures: dict[str, str] = {}
    for stack, probe in STATE_PROBES.items():
        try:
            failure = probe(worktree)
        except Exception as exc:  # a probe reports; it never stops the proof
            failure = f"{type(exc).__name__}: {exc}"
        if failure is not None:
            failures[stack] = failure
    return failures


def apply_revert(worktree: Path, plan: RevertPlan) -> RevertOutcome:
    """Restore the revert set inside `worktree`, then run the state probes."""
    unsplittable: list[str] = []
    head_production: dict[str, str] = {}
    for path in plan.revert_paths:
        if path.endswith(".rs"):
            _restore_rust(
                worktree, plan.merge_base, path, unsplittable, head_production
            )
        else:
            _restore_default(worktree, plan.merge_base, path)
    for path, production in head_production.items():
        _rewire_modules(worktree, plan.merge_base, path, production)
    return RevertOutcome(tuple(unsplittable), _run_probes(worktree))
