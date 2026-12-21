"""TDD regression suite for v1.4.2 task contract, workspace mounts, and dispatch fixes.

Covers observations:
- #2058: Allow symlink leaf paths when PoolWorkspaceStrategy.from_repo validates pool_mounts inside a pooled slot
- #2330: Distinguish non-chdir `uv --project` from chdir `uv --directory` and normalize `..` in Python TIER-B path resolution
- #2249: Flag Rust tasks modifying crate `src/*.rs` with in-source unit tests when verification rows only run `--test <bin>`
- #2319: Resolve `Downstream Callers` vs `Needs:`-gated `BLOCKED` device row catch-22 and detach headless `dispatch` subprocess stdin
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any
from unittest import mock

import pytest  # type: ignore[import-not-found,unused-ignore]

REPO_ROOT = Path(__file__).resolve().parents[1]
IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
KIT_SCRIPTS = REPO_ROOT / "scripts"
DESIGNER_REFS = REPO_ROOT / "skills" / "dev-designer" / "references"

for _p in (str(IMPL_SCRIPTS), str(KIT_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _stack_lifecycle_registry as registry  # noqa: E402
import agy_dispatch  # noqa: E402
import check_task_contract as ctc  # noqa: E402
import dev_config  # noqa: E402
import run_task_checks as rtc  # noqa: E402
import task_contract as tc  # noqa: E402

TABLE_HEAD = (
    "| ID | Phase | Command | Expect | Needs |\n"
    "|----|-------|---------|--------|-------|\n"
)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _init_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Tester")
    (root / ".gitignore").write_text("build/\ntarget/\n", encoding="utf-8")
    (root / "README.md").write_text("# Demo\n", encoding="utf-8")
    _git(root, "add", ".gitignore", "README.md")
    _git(root, "commit", "-q", "-m", "initial")
    return root


def _write(root: Path, rel: str, content: str) -> Path:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _run_ctc(root: Path, *argv: str | Path) -> tuple[int, str, str]:
    prev = Path.cwd()
    out, err = io.StringIO(), io.StringIO()
    os.chdir(root)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = ctc.main([str(a) for a in argv])
            except SystemExit as exc:
                code = int(exc.code) if exc.code is not None else 0
    finally:
        os.chdir(prev)
    return code, out.getvalue(), err.getvalue()


def _base_hld(
    extra_plan: str = "",
    env_text: str = "Local hermetic host. FLUTTER_DEVICE, LIVE_ENV, D3NEXUS_KIT.",
) -> str:
    extra = f"{extra_plan}\n" if extra_plan else ""
    return (
        "# Demo Epic\n\n"
        "## Integration Test Plan\n\n"
        "Protected paths: scripts/protected.py\n"
        f"Integration results: python3 -c 'print(1)' -> build/int.xml\n{extra}\n"
        "## Verification Environment\n\n"
        f"{env_text}\n"
    )


def _base_task(
    *,
    allowed: str,
    rows: str,
    dod: str,
    impact: str = "",
    status: str = "todo",
) -> str:
    impact_sec = f"## Impact Analysis & Blast Radius\n\n{impact}\n\n" if impact else ""
    return (
        f'---\nid: "task_01"\nstatus: "{status}"\nepic: "demo"\n---\n\n'
        "# Task 1: Demo\n\n"
        f"## Files\n\nAllowed files:\n{allowed}\n\n"
        "Read-only context:\n- `README.md`\n\n"
        f"{impact_sec}"
        f"## Verification\n\n{TABLE_HEAD}{rows}\n"
        f"## Definition of Done\n\n{dod}\n"
        "## Stop and Report If\n\n- Stop on contract mismatch.\n\n"
        "## Decisions Already Made\n\n- Keep deterministic fixtures.\n"
    )


# ---------------------------------------------------------------------------
# 1. Observation #2058: PoolWorkspaceStrategy symlink leaf validation in slots
# ---------------------------------------------------------------------------


def test_obs2058_pool_workspace_strategy_from_slot_allows_outbound_symlink_mounts(
    tmp_path: Path,
) -> None:
    """#2058: PoolWorkspaceStrategy.from_repo(slot_wt) accepts outbound symlink mounts materialized from main_wt."""
    main_wt = _init_repo(tmp_path / "main_wt")
    (main_wt / "custom_cache" / "bin").mkdir(parents=True)
    (main_wt / "apps" / "web" / "node_modules" / "pkg").mkdir(parents=True)
    cq_payload = {
        "schema_version": 1,
        "pool_mounts": [
            {"path": "custom_cache", "mode": "symlink"},
            {"path": "apps/web/node_modules", "mode": "symlink", "optional": True},
        ],
    }
    _write(
        main_wt,
        ".agents/quality/check_quality.json",
        json.dumps(cq_payload, indent=2) + "\n",
    )
    _git(main_wt, "add", ".agents/quality/check_quality.json")
    _git(main_wt, "commit", "-q", "-m", "add custom pool_mounts")

    slot_wt = tmp_path / "slot_wt"
    _git(main_wt, "worktree", "add", "-q", "-b", "slot-1", str(slot_wt))

    materialized = registry.PoolWorkspaceStrategy.materialize_mounts(main_wt, slot_wt)
    assert materialized["symlink"] == ["apps/web/node_modules", "custom_cache"]
    assert (slot_wt / "custom_cache").is_symlink()
    assert (slot_wt / "apps" / "web" / "node_modules").is_symlink()

    slot_strategy = registry.PoolWorkspaceStrategy.from_repo(slot_wt)
    assert slot_strategy.validation_errors == ()
    by_path = {rule.path: rule.mode for rule in slot_strategy.rules}
    assert by_path["custom_cache"] == "symlink"
    assert by_path["apps/web/node_modules"] == "symlink"

    excluded = registry.PoolWorkspaceStrategy.get_excluded_relpaths(
        tmp_path / "missing_main", slot_wt
    )
    assert "custom_cache" in excluded
    assert "apps/web/node_modules" in excluded


def test_obs2058_pool_workspace_strategy_rejects_cow_copy_symlink_and_parent_traversal(
    tmp_path: Path,
) -> None:
    """#2058 guard: cow_copy outbound symlinks, '..' traversal, and intermediate symlink parents remain rejected."""
    outside = tmp_path / "outside_target"
    outside.mkdir()
    (outside / "nested").mkdir()

    slot_wt = tmp_path / "slot_wt"
    (slot_wt / ".agents" / "quality").mkdir(parents=True)
    (slot_wt / "cow_escape").symlink_to(outside)
    (slot_wt / "escaped_parent").symlink_to(outside)

    cq_payload = {
        "schema_version": 1,
        "pool_mounts": [
            {"path": "cow_escape", "mode": "cow_copy"},
            {"path": "../outside_target", "mode": "symlink"},
            {"path": "escaped_parent/nested", "mode": "symlink"},
        ],
    }
    _write(
        slot_wt,
        ".agents/quality/check_quality.json",
        json.dumps(cq_payload, indent=2) + "\n",
    )

    strategy = registry.PoolWorkspaceStrategy.from_repo(slot_wt)
    assert len(strategy.validation_errors) == 3
    assert all("unsafe path" in err for err in strategy.validation_errors)


# ---------------------------------------------------------------------------
# 2. Observation #2330: uv --project vs uv --directory & .. path normalization
# ---------------------------------------------------------------------------


def test_obs2330_extract_monorepo_dir_wrapper_distinguishes_uv_project_from_directory() -> (
    None
):
    """#2330: uv --project does not change cwd; uv --directory (and npm --prefix / -C) does."""
    assert (
        registry._extract_monorepo_dir_wrapper(
            [
                "uv",
                "--project",
                "apps/align-worker",
                "run",
                "ruff",
                "check",
                "scripts/foo.py",
            ]
        )
        is None
    )
    assert (
        registry._extract_monorepo_dir_wrapper(
            [
                "uv",
                "run",
                "--project=apps/align-worker",
                "ruff",
                "check",
                "scripts/quality/run_coverage_gate.py",
            ]
        )
        is None
    )
    assert (
        registry._extract_monorepo_dir_wrapper(
            [
                "uv",
                "--directory",
                "apps/align-worker",
                "run",
                "ruff",
                "check",
                "src/mod.py",
            ]
        )
        == "apps/align-worker"
    )
    assert (
        registry._extract_monorepo_dir_wrapper(
            [
                "uv",
                "--project",
                "apps/a",
                "--directory",
                "apps/b",
                "run",
                "ruff",
                "check",
                "src/mod.py",
            ]
        )
        == "apps/b"
    )
    assert (
        registry._extract_monorepo_dir_wrapper(
            [
                "uv",
                "run",
                "--directory=apps/b",
                "--project=apps/a",
                "ruff",
                "check",
                "src/mod.py",
            ]
        )
        == "apps/b"
    )
    assert (
        registry._extract_monorepo_dir_wrapper(
            ["npm", "--prefix", "apps/web", "exec", "--", "eslint", "src/app.ts"]
        )
        == "apps/web"
    )


def test_obs2330_python_tier_b_uv_project_root_targets_and_directory_dotdot_normpath(
    tmp_path: Path,
) -> None:
    """#2330: uv run --project=<dir> keeps repo-root positional paths, and --directory normalizes '..' segments."""
    assert (
        ctc._resolve_target_with_wrapper_dir(
            "../../scripts/quality/run_coverage_gate.py", "apps/align-worker"
        )
        == "scripts/quality/run_coverage_gate.py"
    )

    repo = _init_repo(tmp_path / "py_monorepo")
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    _write(
        repo, "apps/align-worker/src/worker.py", "def work() -> int:\n    return 1\n"
    )
    _write(
        repo,
        "scripts/quality/run_coverage_gate.py",
        "def gate() -> bool:\n    return True\n",
    )
    _write(
        repo,
        ".agents/quality/python-quality.json",
        json.dumps(
            {
                "schema_version": 1,
                "capabilities": {
                    "lint": [
                        "uv",
                        "run",
                        "--project=apps/align-worker",
                        "ruff",
                        "check",
                        ".",
                    ],
                    "type_check": [
                        "uv",
                        "run",
                        "--project=apps/align-worker",
                        "mypy",
                        "--strict",
                        ".",
                    ],
                },
                "profiles": {"pr": ["lint", "type_check"]},
            },
            indent=2,
        )
        + "\n",
    )
    hld = _write(repo, ".devtool/epic/demo/demo.md", _base_hld())

    rows_project = (
        "| V1 | RED | `uv run --project=apps/align-worker pytest tests/unit/test_gate.py::test_ok` | exit 1 | — |\n"
        "| V2 | GREEN | `uv run --project=apps/align-worker pytest tests/unit/test_gate.py` | exit 0 | — |\n"
        "| V3 | REGRESSION | `uv run --project=apps/align-worker pytest tests/unit/test_gate.py` | exit 0 | — |\n"
        "| V4 | TIER-B | `uv run --project=apps/align-worker ruff check scripts/quality/run_coverage_gate.py tests/unit/test_gate.py && uv run --project=apps/align-worker ruff format --check scripts/quality/run_coverage_gate.py tests/unit/test_gate.py && uv run --project=apps/align-worker mypy --strict scripts/quality/run_coverage_gate.py tests/unit/test_gate.py` | exit 0 | — |\n"
    )
    task_project = _write(
        repo,
        ".devtool/epic/demo/task_01.md",
        _base_task(
            allowed="- `scripts/quality/run_coverage_gate.py`\n- `tests/unit/test_gate.py` (new)",
            rows=rows_project,
            dod="- [ ] Coverage gate checks pass (V2, V3, V4)\n",
        ),
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed monorepo uv --project task")

    rc1, out1, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task_project)
    assert rc1 == 0, out1

    # Also test `uv --directory apps/align-worker` with `../../scripts/...` relative paths
    _write(
        repo,
        ".agents/quality/python-quality.json",
        json.dumps(
            {
                "schema_version": 1,
                "capabilities": {
                    "lint": [
                        "uv",
                        "--directory",
                        "apps/align-worker",
                        "run",
                        "ruff",
                        "check",
                        ".",
                    ],
                    "type_check": [
                        "uv",
                        "--directory",
                        "apps/align-worker",
                        "run",
                        "mypy",
                        "--strict",
                        ".",
                    ],
                },
                "profiles": {"pr": ["lint", "type_check"]},
            },
            indent=2,
        )
        + "\n",
    )
    rows_dir_dotdot = (
        "| V1 | RED | `uv --directory apps/align-worker run pytest ../../tests/unit/test_gate.py::test_ok` | exit 1 | — |\n"
        "| V2 | GREEN | `uv --directory apps/align-worker run pytest ../../tests/unit/test_gate.py` | exit 0 | — |\n"
        "| V3 | REGRESSION | `uv --directory apps/align-worker run pytest ../../tests/unit/test_gate.py` | exit 0 | — |\n"
        "| V4 | TIER-B | `uv --directory apps/align-worker run ruff check src/worker.py ../../scripts/quality/run_coverage_gate.py ../../tests/unit/test_gate.py && uv --directory apps/align-worker run mypy --strict src/worker.py ../../scripts/quality/run_coverage_gate.py ../../tests/unit/test_gate.py` | exit 0 | — |\n"
    )
    task_project.write_text(
        _base_task(
            allowed=(
                "- `apps/align-worker/src/worker.py`\n"
                "- `scripts/quality/run_coverage_gate.py`\n"
                "- `tests/unit/test_gate.py` (new)"
            ),
            rows=rows_dir_dotdot,
            dod="- [ ] Directory dotdot checks pass (V2, V3, V4)\n",
        ),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "switch to uv --directory dotdot task")

    rc2, out2, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task_project)
    assert rc2 == 0, out2


# ---------------------------------------------------------------------------
# 3. Observation #2249: Rust crate in-source unit tests skipped in Verification
# ---------------------------------------------------------------------------


def test_obs2249_rust_task_with_insource_unit_tests_rejects_integration_only_rows(
    tmp_path: Path,
) -> None:
    """#2249: Modifying crate src/*.rs with #[cfg(test)]/#[test] fails when rows only run --test <bin>."""
    repo = _init_repo(tmp_path / "rust_insource_repo")
    _write(
        repo, "Cargo.toml", '[workspace]\nmembers = ["crates/cart", "crates/plain"]\n'
    )
    _write(
        repo,
        "crates/cart/Cargo.toml",
        '[package]\nname = "cart"\nversion = "0.1.0"\n',
    )
    _write(
        repo,
        "crates/cart/src/lib.rs",
        "pub fn total() -> u32 { 42 }\n\n#[cfg(test)]\nmod tests {\n    use super::*;\n    #[test]\n    fn test_total() { assert_eq!(total(), 42); }\n}\n",
    )
    _write(repo, "crates/cart/tests/api_flow.rs", "#[test]\nfn flow() {}\n")
    _write(
        repo,
        "crates/plain/Cargo.toml",
        '[package]\nname = "plain"\nversion = "0.1.0"\n',
    )
    _write(repo, "crates/plain/src/lib.rs", "pub fn noop() {}\n")
    _write(repo, "crates/plain/tests/plain_flow.rs", "#[test]\nfn flow() {}\n")
    hld = _write(repo, ".devtool/epic/demo/demo.md", _base_hld())

    only_integration_rows = (
        "| V1 | RED | `cargo test -p cart --test api_flow` | exit 101 | — |\n"
        "| V2 | GREEN | `cargo test -p cart --test api_flow` | exit 0 | — |\n"
        "| V3 | REGRESSION | `cargo nextest run -p cart --test api_flow` | exit 0 | — |\n"
        "| V4 | TIER-B | `cargo fmt --check && cargo clippy --all-targets -- -D warnings` | exit 0 | — |\n"
        "| V5 | TIER-C | `cargo nextest run -p cart --test api_flow --profile ci` | exit 0; results build/out.xml | — |\n"
    )
    task = _write(
        repo,
        ".devtool/epic/demo/task_01.md",
        _base_task(
            allowed="- `crates/cart/src/lib.rs`\n- `crates/cart/tests/api_flow.rs`",
            rows=only_integration_rows,
            dod="- [ ] Cart flow passes (V2, V3, V4, V5)\n",
        ),
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed rust crates")

    rc_bad, out_bad, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task)
    assert rc_bad == 1
    assert "cart" in out_bad
    assert "cargo test -p cart --lib" in out_bad

    # Adding `cargo test -p cart --lib` to REGRESSION resolves the contract problem
    with_lib_rows = only_integration_rows.replace(
        "| V3 | REGRESSION | `cargo nextest run -p cart --test api_flow` | exit 0 | — |",
        "| V3 | REGRESSION | `cargo test -p cart --lib && cargo nextest run -p cart --test api_flow` | exit 0 | — |",
    )
    task.write_text(
        _base_task(
            allowed="- `crates/cart/src/lib.rs`\n- `crates/cart/tests/api_flow.rs`",
            rows=with_lib_rows,
            dod="- [ ] Cart unit and integration suites pass (V2, V3, V4, V5)\n",
        ),
        encoding="utf-8",
    )
    rc_ok, out_ok, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task)
    assert rc_ok == 0, out_ok

    # Crate without in-source #[cfg(test)] / #[test] is unaffected even with --test <bin>
    plain_rows = (
        "| V1 | RED | `cargo test -p plain --test plain_flow` | exit 101 | — |\n"
        "| V2 | GREEN | `cargo test -p plain --test plain_flow` | exit 0 | — |\n"
        "| V3 | TIER-B | `cargo fmt --check && cargo clippy --all-targets -- -D warnings` | exit 0 | — |\n"
    )
    task.write_text(
        _base_task(
            allowed="- `crates/plain/src/lib.rs`\n- `crates/plain/tests/plain_flow.rs`",
            rows=plain_rows,
            dod="- [ ] Plain flow passes (V2, V3)\n",
        ),
        encoding="utf-8",
    )
    rc_plain, out_plain, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task)
    assert rc_plain == 0, out_plain


def test_obs2249_and_obs2319_designer_docs_guidance() -> None:
    """#2249 & #2319: verification-rows.md and task-template-examples.md document crate --lib and Flutter monorepo subdir rules."""
    v_rows = (DESIGNER_REFS / "verification-rows.md").read_text(encoding="utf-8")
    t_examples = (DESIGNER_REFS / "task-template-examples.md").read_text(
        encoding="utf-8"
    )

    assert "--test" in v_rows and "--lib" in v_rows
    assert "in-source unit tests" in v_rows
    assert "in-source unit tests" in t_examples
    assert "test/fixtures" in v_rows


# ---------------------------------------------------------------------------
# 4. Observation #2319: Downstream Callers vs Needs-gated BLOCKED & dispatch stdin
# ---------------------------------------------------------------------------


def test_obs2319_downstream_callers_exempts_integration_test_and_live_hld_paths(
    tmp_path: Path,
) -> None:
    """#2319: Downstream Callers under integration_test/ or HLD live Integration results do not fail host Verification."""
    repo = _init_repo(tmp_path / "flutter_live_repo")
    _write(repo, "lib/cart/bloc.dart", "class CartBloc {}\n")
    _write(repo, "test/cart/bloc_test.dart", "void main() {}\n")
    _write(repo, "integration_test/cart_device_test.dart", "void main() {}\n")
    _write(repo, "tests/live/stripe_live_test.dart", "void main() {}\n")

    hld = _write(
        repo,
        ".devtool/epic/demo/demo.md",
        _base_hld(
            extra_plan=(
                "Integration results (live, needs: LIVE_ENV): "
                "fvm flutter test tests/live/stripe_live_test.dart -> build/live.json"
            )
        ),
    )
    rows_host_only = (
        "| V1 | RED | `fvm flutter test test/cart/guard_test.dart` | exit 1 | — |\n"
        "| V2 | GREEN | `fvm flutter test test/cart/guard_test.dart` | exit 0 | — |\n"
        "| V3 | REGRESSION | `fvm flutter test test/cart/bloc_test.dart` | exit 0 | — |\n"
        "| V4 | TIER-B | `fvm dart format --output=none --set-exit-if-changed lib/cart/bloc.dart test/cart/guard_test.dart && fvm dart analyze lib/cart/bloc.dart test/cart/guard_test.dart` | exit 0 | — |\n"
    )
    task = _write(
        repo,
        ".devtool/epic/demo/task_01.md",
        _base_task(
            allowed="- `lib/cart/bloc.dart`\n- `test/cart/guard_test.dart` (new)",
            impact=(
                "- **Downstream Callers**: `test/cart/bloc_test.dart`, "
                "`integration_test/cart_device_test.dart`, "
                "`tests/live/stripe_live_test.dart`"
            ),
            rows=rows_host_only,
            dod="- [ ] Host unit and regression checks pass (V2, V3, V4)\n",
        ),
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed flutter task with live downstream callers")

    rc_ok, out_ok, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task)
    assert rc_ok == 0, out_ok

    # Omitting host test/cart/bloc_test.dart from REGRESSION still fails!
    rows_missing_host_caller = rows_host_only.replace(
        "| V3 | REGRESSION | `fvm flutter test test/cart/bloc_test.dart` | exit 0 | — |\n",
        "",
    )
    task.write_text(
        _base_task(
            allowed="- `lib/cart/bloc.dart`\n- `test/cart/guard_test.dart` (new)",
            impact=(
                "- **Downstream Callers**: `test/cart/bloc_test.dart`, "
                "`integration_test/cart_device_test.dart`"
            ),
            rows=rows_missing_host_caller,
            dod="- [ ] Host unit checks pass (V2, V4)\n",
        ),
        encoding="utf-8",
    )
    rc_fail, out_fail, _ = _run_ctc(repo, "--design", "--hld", hld, "--tasks", task)
    assert rc_fail == 1
    assert "Downstream caller test test/cart/bloc_test.dart" in out_fail
    assert "integration_test/cart_device_test.dart" not in out_fail


def test_obs2319_done_gate_defers_needs_unset_blocked_device_rows_when_host_test_passes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#2319: evaluate_done_gate allows Needs-gated TIER-C/REGRESSION rows BLOCKED by unset env when a host test passes."""
    monkeypatch.delenv("FLUTTER_DEVICE", raising=False)
    repo = _init_repo(tmp_path / "done_gate_repo")
    _write(repo, "check.sh", "[ -f feature.txt ] && echo OK\n")
    _write(
        repo,
        "report.sh",
        "mkdir -p build && printf '%s' '<testsuite><testcase classname=\"Demo\" name=\"test_demo_01\"/></testsuite>' > build/c1.xml\n",
    )
    _write(repo, ".devtool/epic/demo/demo.md", _base_hld())
    _write(
        repo,
        ".devtool/epic/demo/bdd_scenarios.md",
        "```gherkin\nScenario: [DEMO-01] Host scenario\n```\n",
    )
    rows = (
        "| V1 | RED | `bash check.sh` | exit 1 | — |\n"
        '| V2 | GREEN | `bash check.sh` | exit 0; contains "OK" | — |\n'
        "| V3 | TIER-C | `bash report.sh` | exit 0; results build/c1.xml | — |\n"
        "| V4 | TIER-C | `bash report.sh # tier: C2` | exit 0; results build/c2.xml | FLUTTER_DEVICE |\n"
        "| V5 | REGRESSION | `bash check.sh` | exit 0 | FLUTTER_DEVICE |\n"
    )
    task_body = (
        '---\nid: "task_01"\nstatus: "in-progress"\nepic: "demo"\n---\n\n'
        "# Task 1: Demo\n\n"
        "## Files\n\nAllowed files:\n- `feature.txt` (new)\n\n"
        "## BDD\n\nCovers: DEMO-01\n\n"
        f"## Verification\n\n{TABLE_HEAD}{rows}\n"
        "## Definition of Done\n\n- [x] Verified on host (V2, V3) — exit 0\n- [ ] Device E2E (Gate 5)\n"
    )
    epic_task = _write(repo, ".devtool/epic/demo/task_01.md", task_body)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed done gate task")

    assert rtc.main(["red", str(epic_task)]) == 0
    _write(repo, "feature.txt", "implemented\n")
    # verify exits 1 because V4/V5 are BLOCKED (not PASS), but writes evidence cleanly
    assert rtc.main(["verify", str(epic_task)]) == 1

    assert tc.evaluate_done_gate(epic_task) == []

    # Guard 1: BLOCKED row WITHOUT declared Needs in table still fails condition 3
    ev_path = repo / ".devtool/epic/demo/evidence/task_01.json"
    ev_orig = json.loads(ev_path.read_text(encoding="utf-8"))

    ev_no_needs = json.loads(json.dumps(ev_orig))
    for r in ev_no_needs["runs"]["verify"]["rows"]:
        if r["id"] == "V3":
            r["outcome"] = "BLOCKED"
            r["reason"] = "unset: FLUTTER_DEVICE"
    ev_path.write_text(json.dumps(ev_no_needs), encoding="utf-8")
    probs_no_needs = tc.evaluate_done_gate(epic_task)
    assert any("condition 3: verify row V3 is BLOCKED" in p for p in probs_no_needs)

    # Guard 2: BLOCKED row with non-unset reason (e.g. timeout) still fails condition 3
    ev_timeout = json.loads(json.dumps(ev_orig))
    for r in ev_timeout["runs"]["verify"]["rows"]:
        if r["id"] == "V4":
            r["reason"] = "timeout after 30 s"
    ev_path.write_text(json.dumps(ev_timeout), encoding="utf-8")
    probs_timeout = tc.evaluate_done_gate(epic_task)
    assert any("condition 3: verify row V4 is BLOCKED" in p for p in probs_timeout)

    # Guard 3: BLOCKED row when NO host GREEN/REGRESSION row passed still fails condition 3
    ev_no_host_pass = json.loads(json.dumps(ev_orig))
    for r in ev_no_host_pass["runs"]["verify"]["rows"]:
        if r["id"] == "V2":
            r["outcome"] = "FAIL"
    ev_path.write_text(json.dumps(ev_no_host_pass), encoding="utf-8")
    probs_no_host = tc.evaluate_done_gate(epic_task)
    assert any("condition 3: verify row V4 is BLOCKED" in p for p in probs_no_host)


def test_obs2319_dispatch_subprocesses_detach_stdin_with_devnull_when_not_feeding_prompt(
    tmp_path: Path,
) -> None:
    """#2319: zsh -ic preflight, git helpers, empty-stdin launches, and wave children use stdin=DEVNULL + session isolation."""
    # 1. _run_preflight passes stdin=subprocess.DEVNULL and start_new_session=True
    with mock.patch.object(agy_dispatch.subprocess, "run") as mock_run:
        mock_run.return_value = subprocess.CompletedProcess(
            args=["zsh"], returncode=0, stdout="", stderr=""
        )
        ok, rc = agy_dispatch._run_preflight({"PATH": "/usr/bin:/bin"}, preflight=None)
        assert ok is True and rc == 0
        _, kwargs = mock_run.call_args
        assert kwargs.get("stdin") == subprocess.DEVNULL
        assert kwargs.get("start_new_session") is True

    # 2. _git_snapshot and _project_root_of pass stdin=subprocess.DEVNULL
    with mock.patch.object(agy_dispatch.subprocess, "run") as mock_git_run:
        mock_git_run.return_value = subprocess.CompletedProcess(
            args=["git"], returncode=0, stdout="abc123\n", stderr=""
        )
        agy_dispatch._project_root_of(tmp_path)
        assert mock_git_run.call_args.kwargs.get("stdin") == subprocess.DEVNULL

        agy_dispatch._git_snapshot(tmp_path)
        for call in mock_git_run.call_args_list:
            assert call.kwargs.get("stdin") == subprocess.DEVNULL

    # 3. _execute_launch uses stdin=DEVNULL when stdin_text is empty, and stdin=PIPE when prompt is present
    holder: list[subprocess.Popen[str] | None] = [None]
    with mock.patch.object(
        agy_dispatch.subprocess, "Popen", wraps=subprocess.Popen
    ) as spy_popen:
        rc_empty, out_empty, _ = agy_dispatch._execute_launch(
            [
                sys.executable,
                "-c",
                "import sys; print('eof=' + repr(sys.stdin.read()))",
            ],
            cwd=tmp_path,
            env=dict(os.environ),
            stdin_text="",
            profile=None,
            via_ag_run=False,
            launcher=None,
            active_proc_holder=holder,
        )
        assert rc_empty == 0
        assert "eof=''" in out_empty
        assert spy_popen.call_args.kwargs.get("stdin") == subprocess.DEVNULL

        rc_pipe, out_pipe, _ = agy_dispatch._execute_launch(
            [sys.executable, "-c", "import sys; print(sys.stdin.read().strip())"],
            cwd=tmp_path,
            env=dict(os.environ),
            stdin_text="prompt-payload\n",
            profile=None,
            via_ag_run=False,
            launcher=None,
            active_proc_holder=holder,
        )
        assert rc_pipe == 0
        assert out_pipe.strip() == "prompt-payload"
        assert spy_popen.call_args.kwargs.get("stdin") == subprocess.PIPE

    # 4. dev_config._spawn_wave_child passes stdin=DEVNULL and start_new_session=True
    with mock.patch.object(dev_config.subprocess, "Popen") as mock_wave_popen:
        dev_config._spawn_wave_child([sys.executable, "-c", "pass"])
        assert mock_wave_popen.call_args.kwargs.get("stdin") == subprocess.DEVNULL
        assert mock_wave_popen.call_args.kwargs.get("start_new_session") is True
