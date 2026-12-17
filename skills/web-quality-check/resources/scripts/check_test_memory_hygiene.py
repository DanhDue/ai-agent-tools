#!/usr/bin/env python3
"""Shift-left static linter for cyclic DOM mock memory hazards and orphan subprocesses.

Enforces two focused rules:
  - `HLT-DOM-MOCK-ENUM`: JS/TS test or mock helper files defining cyclic DOM graph
    pairs (`parentNode`/`parentElement` + `children`/`childNodes`) or self-referential
    global window assignments (`globalThis.window = globalThis`) must hide graph edges
    with `enumerable: false` (`Object.defineProperty` / `Object.defineProperties`) so
    Node 25 `AssertionError` (`customInspect: false`) never explodes RAM.
  - `HLT-SUBPROC-PGID`: Scoped strictly to test/quality runner scripts, flags
    `subprocess.run` / `subprocess.Popen` invocations launching heavy multi-process
    test/build runners (`node --test`, `pytest`, `flutter test`, `playwright test`,
    `xcodebuild`, `gradlew`, `cargo test`) or `shell=True` without
    `start_new_session=True` and `os.killpg` process-group teardown.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

JS_TS_EXTS: frozenset[str] = frozenset({".js", ".mjs", ".cjs", ".ts", ".tsx", ".mts"})
PRUNED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".worktrees",
        "worktrees",
        "node_modules",
        "target",
        "build",
        "dist",
        ".venv",
        "venv",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "coverage",
    }
)
EXEMPT_RUNNER_NAMES: frozenset[str] = frozenset(
    {"safe_command_runner.py", "run_safe_node_test.py"}
)
RUNNER_STEM_RE = re.compile(
    r"^(?:run_.*(?:test|coverage|e2e|gate|suite|check)s?|.*(?:test|quality)_runner)$",
    re.IGNORECASE,
)
BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
LINE_COMMENT_RE = re.compile(r"//[^\n]*")
SELF_REF_WINDOW_RE = re.compile(
    r"\b(?P<lhs>globalThis|global|window)\s*\.\s*(?P<prop>window|self|top|globalThis)\s*=\s*(?P<rhs>globalThis|global|window)\b"
)
PARENT_EDGE_RE = re.compile(r"\b(?:this\.)?parent(?:Node|Element)\b\s*(?::|=)")
CHILD_EDGE_RE = re.compile(r"\b(?:this\.)?child(?:Nodes|ren)\b\s*(?::|=)")
ENUMERABLE_FALSE_RE = re.compile(r"\benumerable\s*:\s*false\b")

HEAVY_CMD_MARKERS: tuple[str, ...] = (
    "--test",
    "pytest",
    "flutter",
    "playwright",
    "xcodebuild",
    "gradlew",
    "cargo-nextest",
    "llvm-cov",
)


@dataclass(frozen=True)
class HygieneFinding:
    rule: str
    file: str
    line: int
    message: str


def _strip_js_comments(source: str) -> str:
    no_block = BLOCK_COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), source)
    return LINE_COMMENT_RE.sub("", no_block)


def _is_js_test_or_mock_path(rel_posix: str) -> bool:
    parts = Path(rel_posix).parts
    if any(seg in {"tests", "test", "__tests__", "mocks", "fixtures"} for seg in parts):
        return True
    name_lower = Path(rel_posix).name.lower()
    return ".test." in name_lower or ".spec." in name_lower or "mock" in name_lower


def _is_runner_script_path(rel_posix: str) -> bool:
    p = Path(rel_posix)
    if p.suffix != ".py" or p.name in EXEMPT_RUNNER_NAMES:
        return False
    if p.name.startswith("test_") or p.stem.endswith("_test"):
        return False
    parts = p.parts
    in_scripts = "scripts" in parts
    return in_scripts and bool(RUNNER_STEM_RE.match(p.stem))


def scan_dom_mock_file(path: Path, rel_posix: str) -> list[HygieneFinding]:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    cleaned = _strip_js_comments(raw)
    has_enum_false = bool(ENUMERABLE_FALSE_RE.search(cleaned))
    findings: list[HygieneFinding] = []

    p_match = PARENT_EDGE_RE.search(cleaned)
    c_match = CHILD_EDGE_RE.search(cleaned)
    if p_match and c_match and not has_enum_false:
        line_no = cleaned[: p_match.start()].count("\n") + 1
        findings.append(
            HygieneFinding(
                rule="HLT-DOM-MOCK-ENUM",
                file=rel_posix,
                line=line_no,
                message=(
                    "Cyclic DOM mock defines parentNode/parentElement alongside "
                    "children/childNodes without 'enumerable: false' descriptors; "
                    "Node AssertionError (customInspect: false) can trigger O(3^N) RAM growth."
                ),
            )
        )

    for m in SELF_REF_WINDOW_RE.finditer(cleaned):
        if not has_enum_false:
            line_no = cleaned[: m.start()].count("\n") + 1
            findings.append(
                HygieneFinding(
                    rule="HLT-DOM-MOCK-ENUM",
                    file=rel_posix,
                    line=line_no,
                    message=(
                        f"Self-referential '{m.group(0)}' assignment creates an enumerable "
                        "global cycle; define with Object.defineProperty(..., { enumerable: false })."
                    ),
                )
            )
    return findings


def _collect_string_literals(node: ast.AST) -> list[str]:
    strings: list[str] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            strings.append(child.value)
    return strings


def _looks_like_heavy_test_or_build_cmd(literals: Sequence[str]) -> bool:
    lowered = [s.lower() for s in literals]
    joined = " ".join(lowered)
    if "--test" in lowered or "--experimental-test-coverage" in lowered:
        return True
    if any(
        tok in {"pytest", "xcodebuild", "gradlew", "./gradlew", "playwright"}
        for tok in lowered
    ):
        return True
    if ("flutter" in lowered or "dart" in lowered) and "test" in lowered:
        return True
    if "cargo" in lowered and any(
        t in {"test", "nextest", "llvm-cov"} for t in lowered
    ):
        return True
    return any(marker in joined for marker in HEAVY_CMD_MARKERS if marker != "--test")


def _build_local_var_strings(scope: ast.AST) -> dict[str, list[str]]:
    env_strings: dict[str, list[str]] = {}
    for stmt in ast.walk(scope):
        if isinstance(stmt, ast.Assign):
            lits = _collect_string_literals(stmt.value)
            for tgt in stmt.targets:
                if isinstance(tgt, ast.Name):
                    env_strings.setdefault(tgt.id, []).extend(lits)
        elif (
            isinstance(stmt, (ast.AnnAssign, ast.AugAssign))
            and isinstance(stmt.target, ast.Name)
            and stmt.value is not None
        ):
            env_strings.setdefault(stmt.target.id, []).extend(
                _collect_string_literals(stmt.value)
            )
    return env_strings


def _is_subprocess_call(call: ast.Call) -> str | None:
    fn = call.func
    if (
        isinstance(fn, ast.Attribute)
        and isinstance(fn.value, ast.Name)
        and fn.value.id == "subprocess"
        and fn.attr in {"run", "Popen"}
    ):
        return fn.attr
    return None


def scan_runner_python_file(path: Path, rel_posix: str) -> list[HygieneFinding]:
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source, filename=rel_posix)
    except (OSError, SyntaxError):
        return []

    module_has_killpg = "killpg" in source
    findings: list[HygieneFinding] = []
    scopes: list[ast.AST] = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ] or [tree]

    seen_lines: set[int] = set()
    for scope in scopes:
        var_map = _build_local_var_strings(scope)
        for node in ast.walk(scope):
            if not isinstance(node, ast.Call) or node.lineno in seen_lines:
                continue
            sub_fn = _is_subprocess_call(node)
            if sub_fn is None:
                continue

            kw_map = {kw.arg: kw.value for kw in node.keywords if kw.arg}
            shell_node = kw_map.get("shell")
            shell_true = (
                isinstance(shell_node, ast.Constant) and shell_node.value is True
            )
            session_node = kw_map.get("start_new_session")
            has_new_session = (
                isinstance(session_node, ast.Constant) and session_node.value is True
            ) or "process_group" in kw_map

            cmd_lits: list[str] = []
            if node.args:
                arg0 = node.args[0]
                cmd_lits.extend(_collect_string_literals(arg0))
                if isinstance(arg0, ast.Name):
                    cmd_lits.extend(var_map.get(arg0.id, []))

            is_heavy = _looks_like_heavy_test_or_build_cmd(cmd_lits)
            if not (shell_true or is_heavy):
                continue

            if sub_fn == "run" or not (has_new_session and module_has_killpg):
                seen_lines.add(node.lineno)
                findings.append(
                    HygieneFinding(
                        rule="HLT-SUBPROC-PGID",
                        file=rel_posix,
                        line=node.lineno,
                        message=(
                            f"Runner script invokes subprocess.{sub_fn} on a multi-process "
                            "test/build command (or shell=True) without start_new_session=True "
                            "and os.killpg teardown, risking orphaned PPID=1 workers."
                        ),
                    )
                )
    return findings


def _discover_candidate_files(
    root: Path,
    explicit_files: Sequence[str] | None,
    base_ref: str | None,
) -> list[Path]:
    if explicit_files:
        out: list[Path] = []
        for raw in explicit_files:
            cand = Path(raw) if Path(raw).is_absolute() else (root / raw)
            if cand.is_file():
                out.append(cand.resolve())
        return out

    if base_ref:
        proc = subprocess.run(
            ["git", "-C", str(root), "diff", "--name-only", f"{base_ref}...HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            diff_files = [
                (root / ln.strip()).resolve()
                for ln in proc.stdout.splitlines()
                if ln.strip() and (root / ln.strip()).is_file()
            ]
            return diff_files

    collected: list[Path] = []
    for cur_root, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in PRUNED_DIRS]
        base_p = Path(cur_root)
        for fname in sorted(files):
            fp = base_p / fname
            if fp.suffix.lower() in JS_TS_EXTS or fp.suffix == ".py":
                collected.append(fp.resolve())
    return collected


def run_hygiene_scan(
    root: Path,
    *,
    explicit_files: Sequence[str] | None = None,
    base_ref: str | None = None,
) -> list[HygieneFinding]:
    resolved_root = root.resolve()
    candidates = _discover_candidate_files(resolved_root, explicit_files, base_ref)
    findings: list[HygieneFinding] = []

    for fp in candidates:
        try:
            rel_posix = fp.relative_to(resolved_root).as_posix()
        except ValueError:
            rel_posix = fp.as_posix()

        if fp.suffix.lower() in JS_TS_EXTS and _is_js_test_or_mock_path(rel_posix):
            findings.extend(scan_dom_mock_file(fp, rel_posix))
        elif fp.suffix == ".py" and _is_runner_script_path(rel_posix):
            findings.extend(scan_runner_python_file(fp, rel_posix))

    return sorted(findings, key=lambda f: (f.file, f.line, f.rule))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Static linter for cyclic DOM mock descriptors and runner PGID teardown."
    )
    parser.add_argument("--root", default=".", help="Repository root directory.")
    parser.add_argument(
        "--files", nargs="*", default=None, help="Explicit files to scan."
    )
    parser.add_argument(
        "--base-ref", default=None, help="Scan git diff against base ref."
    )
    parser.add_argument(
        "--all-files", action="store_true", help="Scan entire repository tree."
    )
    parser.add_argument(
        "--json", dest="as_json", action="store_true", help="Emit JSON output."
    )
    ns = parser.parse_args(argv)

    root = Path(ns.root).resolve()
    base_ref = None if ns.all_files else ns.base_ref
    findings = run_hygiene_scan(root, explicit_files=ns.files, base_ref=base_ref)
    status = "PASS" if not findings else "FAIL"

    if ns.as_json:
        payload = {
            "status": status,
            "findings_count": len(findings),
            "findings": [asdict(f) for f in findings],
        }
        sys.stdout.write(json.dumps(payload, indent=2) + "\n")
    elif not findings:
        sys.stdout.write("PASS: check_test_memory_hygiene (0 findings)\n")
    else:
        for f in findings:
            sys.stdout.write(f"FAIL [{f.rule}] {f.file}:{f.line}: {f.message}\n")
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
