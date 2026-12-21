"""Tier C integration tests for Task 03: design gates, multi-stack manifests, Rust grammar.

Covers: RPCPH-HP-03, RPCPH-EC-03, RPCPH-ST-03, RPCPH-AR-03, RPCPH-FR-03
"""

from __future__ import annotations

import re
from pathlib import Path
import subprocess
import sys

import pytest  # type: ignore[import-not-found,unused-ignore]

REPO_ROOT = Path(__file__).resolve().parents[1]
IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
CHECK_TASK_CONTRACT = IMPL_SCRIPTS / "check_task_contract.py"
VERIFICATION_ROWS = (
    REPO_ROOT / "skills" / "dev-designer" / "references" / "verification-rows.md"
)
EPIC = ".devtool/epic/demo"

if str(IMPL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(IMPL_SCRIPTS))

import check_task_contract as ctc  # noqa: E402

TABLE_HEAD = (
    "| ID | Phase | Command | Expect | Needs |\n"
    "|----|-------|---------|--------|-------|\n"
)
HLD = (
    "# Epic\n\n## Integration Test Plan\n\nProtected paths: scripts/verify.sh\n\n"
    "Integration results: python3 tool.py all -> build/all.xml\n\n"
    "## 6. Verification Environment\n\nTests run in temporary directories.\n"
)
RUST_RED_101 = 'exit 101; contains "test result: FAILED"'
RUST_TIER_B = "cargo fmt --check && cargo clippy --all-targets -- -D warnings"


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True)


def _write(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _rows(*rows: tuple[str, str, str, str]) -> str:
    """Render `(phase, command, expect, needs)` tuples as numbered Verification rows."""
    lines = [
        f"| V{n} | {phase} | `{command}` | {expect} | {needs} |"
        for n, (phase, command, expect, needs) in enumerate(rows, start=1)
    ]
    return TABLE_HEAD + "\n".join(lines) + "\n"


def _python_rows(*lint_files: str) -> str:
    files = " ".join(lint_files or ("tool.py",))
    return _rows(
        ("RED", "python3 tool.py red", "exit 1", "—"),
        ("GREEN", "python3 tool.py green", "exit 0", "—"),
        ("TIER-B", f"ruff check {files}", "exit 0", "—"),
        ("TIER-B", f"mypy --strict {files}", "exit 0", "—"),
        (
            "TIER-C",
            "python3 tool.py int --out=build/out.xml",
            "exit 0; results build/out.xml",
            "—",
        ),
    )


def _rust_rows(
    red_command: str,
    red_expect: str,
    *,
    regression: str = "cargo test -p api --lib && cargo test -p api --test api_flow",
) -> str:
    return _rows(
        ("RED", red_command, red_expect, "—"),
        ("GREEN", "cargo test -p api --lib", "exit 0", "—"),
        ("REGRESSION", regression, "exit 0", "—"),
        ("TIER-B", RUST_TIER_B, "exit 0", "—"),
        (
            "TIER-C",
            "cargo nextest run -p api --test api_flow --profile ci",
            "exit 0; results build/out.xml",
            "—",
        ),
    )


def _task(
    task_id: str,
    *,
    allowed: str,
    rows: str,
    read_only: str = "- `README.md`",
    impact: str = "",
    blocked_by: str = "",
) -> str:
    row_ids = re.findall(r"^\| (V\d+) \| (?!RED)", rows, re.MULTILINE)
    deps = f"\n## Dependencies & Blockers\n\n{blocked_by}\n" if blocked_by else ""
    return (
        f'---\nid: "{task_id}"\nstatus: "todo"\nepic: "demo"\n'
        'priority: "high"\ncompletedAt: null\n---\n\n'
        f"# {task_id}\n\n"
        f"## Files\n\nAllowed files:\n{allowed}\n\nRead-only context:\n{read_only}\n\n"
        f"{impact}"
        f"## Verification\n\n{rows}\n"
        f"## Definition of Done\n\n- [ ] Verified ({', '.join(row_ids)})\n\n"
        "## Stop and Report If\n\n- Unexpected error.\n\n"
        "## Decisions Already Made\n\n- Grounded architecture choice.\n"
        f"{deps}"
    )


def _impact(*, symbols: str, callers: str = "none") -> str:
    return (
        "## Impact Analysis & Blast Radius\n\n"
        f"- **Target Files & Symbols**:\n  - {symbols}\n"
        f"- **Downstream Callers**: {callers}\n"
        "- **Cross-Platform Bridges**: none.\n\n"
    )


def _design(
    root: Path, hld: str = HLD, **tasks: str
) -> subprocess.CompletedProcess[str]:
    """Commit the fixture and run `check_task_contract.py --design` over the given task texts."""
    _write(root, f"{EPIC}/demo.md", hld)
    paths = [_write(root, f"{EPIC}/{name}.md", text) for name, text in tasks.items()]
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", "fixture")
    return subprocess.run(
        [
            sys.executable,
            str(CHECK_TASK_CONTRACT),
            "--design",
            "--hld",
            f"{EPIC}/demo.md",
            "--tasks",
            *[str(path.relative_to(root)) for path in paths],
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def _output(done: subprocess.CompletedProcess[str]) -> str:
    return done.stdout + done.stderr


def _warnings(done: subprocess.CompletedProcess[str]) -> list[str]:
    return [line for line in done.stderr.splitlines() if line.startswith("warning:")]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path.resolve()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "demo@example.com")
    _git(root, "config", "user.name", "Demo")
    _write(root, ".gitignore", "build/\n")
    _write(root, "tool.py", "print('x')\n")
    _write(root, "README.md", "demo\n")
    return root


def _rust_workspace(root: Path) -> None:
    _write(root, "Cargo.toml", '[workspace]\nmembers = ["crates/api"]\n')
    _write(root, "Cargo.lock", "# lockfile\n")
    _write(
        root, "crates/api/Cargo.toml", '[package]\nname = "api"\nversion = "0.1.0"\n'
    )
    _write(root, "crates/api/src/lib.rs", "pub fn parse_ok() -> bool { true }\n")
    _write(root, "crates/api/tests/api_flow.rs", "#[test]\nfn flow() {}\n")


RUST_ALLOWED = "- `crates/api/src/lib.rs`"
API_FLOW_IMPACT = _impact(
    symbols="new `parse_ok` in `crates/api/src/lib.rs`",
    callers="`crates/api/tests/api_flow.rs`",
)


def test_rpcph_hp_03_rust_test_stem_and_exit_101(repo: Path) -> None:
    """[RPCPH-HP-03] `--test <stem>` covers the crate's `tests/<stem>.rs` caller and `exit 101` RED rows pass."""
    _rust_workspace(repo)
    task = _task(
        "task_1_hp",
        allowed=RUST_ALLOWED,
        rows=_rust_rows("cargo test -p api --test api_flow", RUST_RED_101),
        impact=API_FLOW_IMPACT,
    )
    done = _design(repo, task_1_hp=task)

    assert done.returncode == 0, _output(done)
    assert "Result: 0 problems — PASS" in done.stdout
    assert "Downstream caller test" not in _output(done)


def test_rpcph_hp_03_stem_tokens_for_cargo_test_and_nextest() -> None:
    """[RPCPH-HP-03] Both runners, `--test=<stem>` and every `-p` crate yield one synthetic token each."""
    tokens = ctc._extract_command_target_tokens
    assert "__cargo_test__:api:api_flow" in tokens("cargo test -p api --test api_flow")
    assert "__cargo_test__:api:api_flow" in tokens(
        "cargo nextest run --package=api --test=api_flow --profile ci"
    )
    assert "__cargo_test__::api_flow" in tokens("cargo test --test api_flow")
    pair = tokens("cargo test -p a -p b --test flow")
    assert "__cargo_test__:a:flow" in pair and "__cargo_test__:b:flow" in pair
    after_dashes = tokens("cargo test -p api -- --test not_a_stem")
    assert not [tok for tok in after_dashes if tok.startswith("__cargo_test__")]
    assert not [
        tok
        for tok in tokens("cargo test -p api --lib")
        if tok.startswith("__cargo_test__")
    ]


def test_rpcph_hp_03_renamed_crate_dir_and_custom_test_path(repo: Path) -> None:
    """[RPCPH-HP-03] `-p <pkg>` resolves through its manifest, so a renamed directory and `[[test]] path` match."""
    _write(repo, "Cargo.toml", '[workspace]\nmembers = ["crates/*"]\n')
    _write(repo, "Cargo.lock", "# lockfile\n")
    _write(
        repo,
        "crates/cart-core/Cargo.toml",
        '[package]\nname = "cart"\nversion = "0.1.0"\n\n'
        '[[test]]\nname = "flow"\npath = "it/flow.rs"\n',
    )
    _write(repo, "crates/cart-core/src/lib.rs", "pub fn total() -> u32 { 42 }\n")
    _write(repo, "crates/cart-core/it/flow.rs", "#[test]\nfn flow() {}\n")
    task = _task(
        "task_1_ren",
        allowed="- `crates/cart-core/src/lib.rs`",
        rows=_rows(
            ("RED", "cargo test -p cart --test flow", RUST_RED_101, "—"),
            ("GREEN", "cargo test -p cart --lib", "exit 0", "—"),
            ("REGRESSION", "cargo test -p cart --test flow", "exit 0", "—"),
            ("TIER-B", RUST_TIER_B, "exit 0", "—"),
            (
                "TIER-C",
                "cargo nextest run -p cart --test flow --profile ci",
                "exit 0; results build/out.xml",
                "—",
            ),
        ),
        impact=_impact(
            symbols="new `total` in `crates/cart-core/src/lib.rs`",
            callers="`crates/cart-core/it/flow.rs`",
        ),
    )
    done = _design(repo, task_1_ren=task)

    assert done.returncode == 0, _output(done)
    assert "Downstream caller test" not in _output(done)


def test_rpcph_hp_03_duplicate_stem_in_sibling_crate_is_disambiguated(
    repo: Path,
) -> None:
    """[RPCPH-HP-03] `-p api --test api_flow` does not cover a sibling crate's identically named test."""
    _rust_workspace(repo)
    _write(
        repo, "crates/web/Cargo.toml", '[package]\nname = "web"\nversion = "0.1.0"\n'
    )
    _write(repo, "crates/web/src/lib.rs", "pub fn noop() {}\n")
    _write(repo, "crates/web/tests/api_flow.rs", "#[test]\nfn flow() {}\n")
    task = _task(
        "task_1_dup",
        allowed=RUST_ALLOWED,
        rows=_rust_rows("cargo test -p api --test api_flow", RUST_RED_101),
        impact=_impact(
            symbols="new `parse_ok` in `crates/api/src/lib.rs`",
            callers="`crates/api/tests/api_flow.rs`, `crates/web/tests/api_flow.rs`",
        ),
    )
    done = _design(repo, task_1_dup=task)

    assert done.returncode == 1, _output(done)
    assert (
        "Downstream caller test crates/web/tests/api_flow.rs listed in Impact"
        in done.stdout
    )
    assert "crates/api/tests/api_flow.rs listed in Impact" not in done.stdout


def test_rpcph_hp_03_stem_without_a_manifest_falls_back_to_tests_dir(
    repo: Path,
) -> None:
    """[RPCPH-HP-03] An unknown `-p` crate still maps `--test <stem>` to `**/tests/<stem>.rs`."""
    _write(repo, "ext/tests/ext_flow.rs", "#[test]\nfn flow() {}\n")
    _write(repo, "ext/src/lib.rs", "pub fn noop() {}\n")
    task = _task(
        "task_1_fb",
        allowed="- `ext/src/lib.rs`",
        rows=_rows(
            ("RED", "cargo test -p ext --test ext_flow", RUST_RED_101, "—"),
            ("GREEN", "cargo test -p ext --test ext_flow", "exit 0", "—"),
            ("TIER-B", RUST_TIER_B, "exit 0", "—"),
            (
                "TIER-C",
                "cargo nextest run -p ext --test ext_flow --profile ci",
                "exit 0; results build/out.xml",
                "—",
            ),
        ),
        impact=_impact(
            symbols="new `noop` in `ext/src/lib.rs`", callers="`ext/tests/ext_flow.rs`"
        ),
    )
    done = _design(repo, task_1_fb=task)

    assert done.returncode == 0, _output(done)


def _monorepo(root: Path) -> None:
    _write(root, "pubspec.lock", "# lockfile\n")
    _write(root, "packages/a/pubspec.yaml", "name: a\nversion: 1.0.0\n")
    _write(root, "packages/a/lib/a.dart", "int a() => 1;\n")
    _write(root, "packages/b/pubspec.yaml", "name: b\nversion: 1.0.0\n")
    _write(root, "packages/b/lib/port.dart", "abstract class Port {}\n")
    _write(
        root,
        "scripts/scoring.py",
        "def compute_score_matrix(rows):\n    return rows\n",
    )
    _write(
        root,
        "tests/test_score_caller.py",
        "from scripts.scoring import compute_score_matrix\n\n\n"
        "def test_caller() -> None:\n    assert compute_score_matrix([1]) == [1]\n",
    )
    for name in ("two", "three", "four"):
        _write(root, f"docs/{name}.md", f"{name}\n")


def _ec_tasks() -> dict[str, str]:
    rows = _python_rows()
    scoring_rows = _python_rows("tool.py", "scripts/scoring.py")
    return {
        "task_1_a": _task(
            "task_1_a",
            allowed="- `packages/a/pubspec.yaml`\n- `scripts/scoring.py`",
            rows=scoring_rows,
            read_only="- `packages/b/lib/port.dart`",
            impact=_impact(
                symbols="`scripts/scoring.py`: `compute_score_matrix` "
                "(changes its return shape from a list to a dict)"
            ),
        ),
        "task_2_b": _task(
            "task_2_b",
            allowed="- `pubspec.lock`\n- `docs/two.md`",
            rows=rows,
        ),
        "task_3_c": _task(
            "task_3_c",
            allowed="- `pubspec.lock`\n- `docs/three.md`",
            rows=rows,
        ),
        "task_4_d": _task(
            "task_4_d",
            allowed="- `pubspec.lock`\n- `packages/a/lib/a.dart`\n- `docs/four.md`",
            rows=rows,
            read_only="- `packages/b/lib/port.dart`",
            blocked_by="- Blocked by [Task 2](task_2_b.md)",
        ),
    }


def test_rpcph_ec_03_monorepo_lockfile_manifest_and_return_shape_warnings(
    repo: Path,
) -> None:
    """[RPCPH-EC-03] Lockfile omission, parallel lockfile collision, missing manifest and unlisted test caller all warn."""
    _monorepo(repo)
    done = _design(repo, **_ec_tasks())
    warnings = _warnings(done)

    omitted = [w for w in warnings if "task_1_a" in w and "pubspec.lock" in w]
    assert omitted, done.stderr
    assert "packages/a/pubspec.yaml" in omitted[0]

    collision = "task_2_b and task_3_c both claim shared root lockfile pubspec.lock"
    assert any(collision in w for w in warnings), done.stderr
    assert not [
        w for w in warnings if "task_2_b" in w and "task_4_d" in w and "lockfile" in w
    ], done.stderr

    manifest = [
        w
        for w in warnings
        if "task_4_d" in w and "packages/a/pubspec.yaml" in w and "b" in w.split()
    ]
    assert manifest, done.stderr
    assert "is missing a dependency on b" in manifest[0]

    callers = [w for w in warnings if "compute_score_matrix" in w]
    assert len(callers) == 1, done.stderr
    assert "tests/test_score_caller.py" in callers[0]
    assert "task_1_a" in callers[0]


def test_rpcph_ec_03_warnings_never_become_problems(repo: Path) -> None:
    """[RPCPH-EC-03] A lone task that omits the lockfile and a caller test still passes with `0 problems`."""
    _monorepo(repo)
    tasks = _ec_tasks()
    done = _design(repo, task_1_a=tasks["task_1_a"])

    assert done.returncode == 0, _output(done)
    assert "Result: 0 problems — PASS" in done.stdout
    assert any("pubspec.lock" in w for w in _warnings(done))
    assert any("tests/test_score_caller.py" in w for w in _warnings(done))


def test_rpcph_ec_03_manifest_or_lockfile_in_allowed_silences_the_warning(
    repo: Path,
) -> None:
    """[RPCPH-EC-03] Listing the lockfile, the consumer manifest, and the caller test leaves nothing to warn about."""
    _monorepo(repo)
    task = _task(
        "task_1_ok",
        allowed=(
            "- `packages/a/pubspec.yaml`\n- `pubspec.lock`\n"
            "- `scripts/scoring.py`\n- `tests/test_score_caller.py`"
        ),
        rows=_python_rows(
            "tool.py", "scripts/scoring.py", "tests/test_score_caller.py"
        ),
        read_only="- `packages/b/lib/port.dart`",
        impact=_impact(
            symbols="`scripts/scoring.py`: `compute_score_matrix` (changes its return shape)"
        ),
    )
    done = _design(repo, task_1_ok=task)

    assert done.returncode == 0, _output(done)
    assert _warnings(done) == [], done.stderr


def test_rpcph_ec_03_new_symbol_and_short_names_never_scan_callers(repo: Path) -> None:
    """[RPCPH-EC-03] `new` symbols, and names shorter than 5 characters, are not scanned for test callers."""
    _monorepo(repo)
    _write(repo, "scripts/tiny.py", "def run():\n    return 1\n")
    _write(repo, "tests/test_tiny.py", "from scripts.tiny import run\n")
    task = _task(
        "task_1_new",
        allowed="- `scripts/scoring.py`\n- `scripts/tiny.py`",
        rows=_python_rows("tool.py", "scripts/scoring.py", "scripts/tiny.py"),
        impact=_impact(
            symbols="new `compute_score_matrix` in `scripts/scoring.py`; "
            "`scripts/tiny.py`: `run` (returns a new shape)"
        ),
    )
    done = _design(repo, task_1_new=task)

    assert done.returncode == 0, _output(done)
    assert not [w for w in _warnings(done) if "referenced by" in w], done.stderr


R6_HLD = (
    "# Epic\n\n## Integration Test Plan\n\nProtected paths: scripts/verify.sh\n\n"
    "Integration test roots: `tests/integration/`\n\n"
    "Integration results: python3 -m pytest -q tests/integration/test_a.py"
    " -> build/out.xml\n\n"
    "## 6. Verification Environment\n\nTests run in temporary directories.\n"
)


def _r6_task() -> str:
    return _task(
        "task_1_st",
        allowed="- `tool.py`",
        rows=_rows(
            ("RED", "python3 tool.py red", "exit 1", "—"),
            ("GREEN", "python3 tool.py green", "exit 0", "—"),
            ("TIER-B", "ruff check tool.py", "exit 0", "—"),
            ("TIER-B", "mypy --strict tool.py", "exit 0", "—"),
            (
                "TIER-C",
                "python3 tool.py tests/integration/test_b.py --out=build/out.xml",
                "exit 0; results build/out.xml",
                "—",
            ),
        ),
    )


def test_rpcph_st_03_r6_integration_results_coverage_per_task(repo: Path) -> None:
    """[RPCPH-ST-03] A TIER-C test file that no `Integration results` command runs fails `--design` per task."""
    _write(repo, "tests/integration/test_a.py", "def test_a() -> None: ...\n")
    _write(repo, "tests/integration/test_b.py", "def test_b() -> None: ...\n")
    done = _design(repo, R6_HLD, task_1_st=_r6_task())

    assert done.returncode == 1, _output(done)
    assert (
        "task_1_st:V5: tests/integration/test_b.py is in no Integration results command"
        in done.stdout
    )
    assert "test_a.py is in no Integration results" not in done.stdout


def test_rpcph_st_03_r6_passes_once_results_name_the_file_or_its_directory(
    repo: Path,
) -> None:
    """[RPCPH-ST-03] Naming the file, or a directory or glob that covers it, in `Integration results` clears it."""
    _write(repo, "tests/integration/test_a.py", "def test_a() -> None: ...\n")
    _write(repo, "tests/integration/test_b.py", "def test_b() -> None: ...\n")
    both = R6_HLD.replace(
        "tests/integration/test_a.py -> build/out.xml",
        "tests/integration/test_a.py tests/integration/test_b.py -> build/out.xml",
    )
    done = _design(repo, both, task_1_st=_r6_task())
    assert done.returncode == 0, _output(done)

    for covering in (
        "tests/integration/",
        "tests/integration",
        "tests/integration/*.py",
    ):
        hld = R6_HLD.replace(
            "tests/integration/test_a.py -> build/out.xml",
            f"{covering} -> build/out.xml",
        )
        done_dir = _design(repo, hld, task_1_st=_r6_task())
        assert done_dir.returncode == 0, (covering, _output(done_dir))


def _section(text: str, heading: str) -> str:
    match = re.search(
        rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE
    )
    assert match, f"missing section {heading}"
    return match.group(1)


def test_rpcph_ar_03_verification_rows_document_rust_grammar_and_bdd_flags() -> None:
    """[RPCPH-AR-03] verification-rows.md shows Rust RED `exit 101`, `--test <stem>`, per-symbol `new` and bdd flags."""
    text = VERIFICATION_ROWS.read_text(encoding="utf-8")
    rust = _section(text, "Rust")

    red = next(line for line in rust.splitlines() if "| RED |" in line)
    assert RUST_RED_101 in red
    assert "exit non-zero" not in red
    assert "--test <stem>" in rust
    assert "tests/<stem>.rs" in rust
    assert "exit 100" in rust and "nextest" in rust
    assert re.search(r"each (?:new )?symbol[^.]*`new`|`new` before each", rust)

    bdd_lines = [
        line for line in text.splitlines() if "check_bdd_traceability.py" in line
    ]
    assert bdd_lines
    for line in bdd_lines:
        assert "--scenarios" in line, line
        assert "--tasks" in line or "--roots" in line, line
    assert any(" plan " in line and "--tasks" in line for line in bdd_lines)
    assert any(" tests " in line and "--roots" in line for line in bdd_lines)


def test_rpcph_fr_03_cargo_test_red_exit_1_is_rejected_with_exit_101_guidance(
    repo: Path,
) -> None:
    """[RPCPH-FR-03] A `cargo test` RED row expecting `exit 1` fails and suggests `exit 101` plus `test result: FAILED`."""
    _rust_workspace(repo)
    task = _task(
        "task_1_a",
        allowed=RUST_ALLOWED,
        rows=_rust_rows(
            "cargo test -p api --lib parse_ok", 'exit 1; contains "FAILED"'
        ),
        impact=API_FLOW_IMPACT,
    )
    done = _design(repo, task_1_a=task)

    assert done.returncode == 1, _output(done)
    line = next(ln for ln in done.stdout.splitlines() if ln.startswith("task_1_a:V1:"))
    assert "exit 101" in line
    assert 'contains "test result: FAILED"' in line


def test_rpcph_fr_03_nextest_red_exit_1_is_rejected_with_exit_100_guidance(
    repo: Path,
) -> None:
    """[RPCPH-FR-03] A `cargo nextest run` RED row expecting `exit 1` suggests `exit 100` and names 101 as the build failure."""
    _rust_workspace(repo)
    task = _task(
        "task_1_b",
        allowed=RUST_ALLOWED,
        rows=_rust_rows(
            "cargo nextest run -p api --test api_flow", 'exit 1; contains "FAIL"'
        ),
        impact=API_FLOW_IMPACT,
    )
    done = _design(repo, task_1_b=task)

    assert done.returncode == 1, _output(done)
    line = next(ln for ln in done.stdout.splitlines() if ln.startswith("task_1_b:V1:"))
    assert "exit 100" in line
    assert "101 on build failure" in line


def test_rpcph_fr_03_other_cargo_and_non_exact_expects_stay_valid(repo: Path) -> None:
    """[RPCPH-FR-03] Only `cargo test`/`nextest run` with `exit 1` is rejected; `exit non-zero` and non-cargo RED rows pass."""
    _rust_workspace(repo)
    non_zero = _task(
        "task_1_nz",
        allowed=RUST_ALLOWED,
        rows=_rust_rows(
            "cargo test -p api --test api_flow", 'exit non-zero; contains "error"'
        ),
        impact=API_FLOW_IMPACT,
    )
    done = _design(repo, task_1_nz=non_zero)
    assert done.returncode == 0, _output(done)

    python_red = _task("task_2_py", allowed="- `tool.py`", rows=_python_rows())
    done_py = _design(repo, task_2_py=python_red)
    assert done_py.returncode == 0, _output(done_py)


def test_rpcph_st_03_r6_skips_results_that_name_no_path_under_the_roots(
    repo: Path,
) -> None:
    """[RPCPH-ST-03] A placeholder `Integration results` command names no test path, so no file is judged uncovered."""
    _write(repo, "tests/integration/test_b.py", "def test_b() -> None: ...\n")
    opaque = R6_HLD.replace(
        "python3 -m pytest -q tests/integration/test_a.py -> build/out.xml",
        "python3 tool.py all -> build/out.xml",
    )
    done = _design(repo, opaque, task_1_st=_r6_task())

    assert done.returncode == 0, _output(done)


CART_EXPLICIT_FLOW = '[[test]]\nname = "flow"\npath = "it/flow.rs"\n'


@pytest.mark.parametrize(
    ("package_extra", "targets", "caller", "covered"),
    [
        ("autotests = false\n", CART_EXPLICIT_FLOW, "tests/flow.rs", False),
        ("", CART_EXPLICIT_FLOW, "tests/flow.rs", False),
        ("autotests = false\n", CART_EXPLICIT_FLOW, "it/flow.rs", True),
        ("autotests = false\n", '[[test]]\nname = "flow"\n', "tests/flow.rs", True),
        ("", "", "tests/flow.rs", True),
    ],
)
def test_rpcph_hp_03_cargo_test_stem_respects_autotests_and_explicit_targets(
    repo: Path, package_extra: str, targets: str, caller: str, covered: bool
) -> None:
    """`--test <stem>` credits the conventional `tests/<stem>.rs` only while it is a real target of the crate."""
    _write(repo, "Cargo.toml", '[workspace]\nmembers = ["crates/*"]\n')
    _write(repo, "Cargo.lock", "# lockfile\n")
    _write(
        repo,
        "crates/cart-core/Cargo.toml",
        f'[package]\nname = "cart"\nversion = "0.1.0"\n{package_extra}\n{targets}',
    )
    _write(repo, "crates/cart-core/src/lib.rs", "pub fn total() -> u32 { 42 }\n")
    _write(repo, "crates/cart-core/tests/flow.rs", "#[test]\nfn flow() {}\n")
    _write(repo, "crates/cart-core/it/flow.rs", "#[test]\nfn flow() {}\n")
    task = _task(
        "task_1_at",
        allowed="- `crates/cart-core/src/lib.rs`",
        rows=_rows(
            ("RED", "cargo test -p cart --test flow", RUST_RED_101, "—"),
            ("GREEN", "cargo test -p cart --lib", "exit 0", "—"),
            ("REGRESSION", "cargo test -p cart --test flow", "exit 0", "—"),
            ("TIER-B", RUST_TIER_B, "exit 0", "—"),
            (
                "TIER-C",
                "cargo nextest run -p cart --test flow --profile ci",
                "exit 0; results build/out.xml",
                "—",
            ),
        ),
        impact=_impact(
            symbols="new `total` in `crates/cart-core/src/lib.rs`",
            callers=f"`crates/cart-core/{caller}`",
        ),
    )
    done = _design(repo, task_1_at=task)

    needle = f"Downstream caller test crates/cart-core/{caller} listed in Impact"
    if covered:
        assert done.returncode == 0, _output(done)
        assert needle not in _output(done)
    else:
        assert done.returncode == 1, _output(done)
        assert needle in done.stdout


def test_rpcph_st_03_r6_judges_results_that_run_paths_outside_the_roots(
    repo: Path,
) -> None:
    """A results command that runs test paths outside the declared roots no longer hides an uncovered TIER-C file."""
    _write(repo, "tests/integration/test_b.py", "def test_b() -> None: ...\n")
    _write(repo, "tests/unit/test_a.py", "def test_a() -> None: ...\n")
    outside = R6_HLD.replace(
        "tests/integration/test_a.py -> build/out.xml",
        "tests/unit/test_a.py -> build/out.xml",
    )
    done = _design(repo, outside, task_1_st=_r6_task())

    assert done.returncode == 1, _output(done)
    assert (
        "task_1_st:V5: tests/integration/test_b.py is in no Integration results command"
        in done.stdout
    )


def test_rpcph_st_03_r6_outside_root_results_naming_the_file_still_pass(
    repo: Path,
) -> None:
    """Running the TIER-C file alongside an outside-root path covers it, so only uncovered files fail."""
    _write(repo, "tests/integration/test_b.py", "def test_b() -> None: ...\n")
    _write(repo, "tests/unit/test_a.py", "def test_a() -> None: ...\n")
    both = R6_HLD.replace(
        "tests/integration/test_a.py -> build/out.xml",
        "tests/unit/test_a.py tests/integration/test_b.py -> build/out.xml",
    )
    done = _design(repo, both, task_1_st=_r6_task())

    assert done.returncode == 0, _output(done)


def test_rpcph_st_03_r6_wrapper_script_path_and_output_are_not_test_paths(
    repo: Path,
) -> None:
    """A wrapper script path, or the `->` result path, is no test path, so a placeholder command is still skipped."""
    _write(repo, "tests/integration/test_b.py", "def test_b() -> None: ...\n")
    for command in (
        "python3 scripts/run_all.py -> build/test-results/out.xml",
        "bash ./scripts/run_all.sh --all -> build/test-results/out.xml",
        "env CI=1 python3 -u scripts/run_all.py -> build/test-results/out.xml",
    ):
        opaque = R6_HLD.replace(
            "python3 -m pytest -q tests/integration/test_a.py -> build/out.xml",
            command,
        )
        done = _design(repo, opaque, task_1_st=_r6_task())

        assert done.returncode == 0, (command, _output(done))


@pytest.mark.parametrize(
    ("package_extra", "targets", "cmd", "caller", "covered"),
    [
        (
            "autotests = false\n",
            CART_EXPLICIT_FLOW,
            "cargo test --test flow",
            "tests/flow.rs",
            False,
        ),
        (
            "autotests = false\n",
            CART_EXPLICIT_FLOW,
            "cargo test --test flow",
            "it/flow.rs",
            True,
        ),
        (
            "",
            CART_EXPLICIT_FLOW,
            "cargo test --test flow",
            "tests/flow.rs",
            False,
        ),
        (
            "",
            CART_EXPLICIT_FLOW,
            "cargo test --test flow",
            "it/flow.rs",
            True,
        ),
        (
            "",
            CART_EXPLICIT_FLOW,
            "cargo test -p cart --test 'fl*'",
            "tests/flow.rs",
            False,
        ),
        (
            "",
            CART_EXPLICIT_FLOW,
            "cargo test -p cart --test 'fl*'",
            "it/flow.rs",
            True,
        ),
        (
            "",
            CART_EXPLICIT_FLOW,
            "cargo test -p cart --test 'fl*'",
            "tests/flat.rs",
            True,
        ),
        (
            "",
            CART_EXPLICIT_FLOW,
            "cargo test -p 'cart*' --test 'fl*'",
            "tests/flow.rs",
            False,
        ),
        (
            "",
            CART_EXPLICIT_FLOW,
            "cargo test -p 'cart*' --test 'fl*'",
            "it/flow.rs",
            True,
        ),
    ],
)
def test_unnamed_and_wildcard_cargo_test_selectors_respect_manifest_targets(
    repo: Path,
    package_extra: str,
    targets: str,
    cmd: str,
    caller: str,
    covered: bool,
) -> None:
    """Unnamed `--test` and wildcard `-p`/`--test` selectors apply `autotests` and `[[test]]` overrides."""
    _write(repo, "Cargo.toml", '[workspace]\nmembers = ["crates/*"]\n')
    _write(repo, "Cargo.lock", "# lockfile\n")
    _write(
        repo,
        "crates/cart-core/Cargo.toml",
        f'[package]\nname = "cart"\nversion = "0.1.0"\n{package_extra}\n{targets}',
    )
    _write(repo, "crates/cart-core/src/lib.rs", "pub fn total() -> u32 { 42 }\n")
    _write(repo, "crates/cart-core/tests/flow.rs", "#[test]\nfn flow() {}\n")
    _write(repo, "crates/cart-core/tests/flat.rs", "#[test]\nfn flat() {}\n")
    _write(repo, "crates/cart-core/it/flow.rs", "#[test]\nfn flow() {}\n")
    nextest_cmd = cmd.replace("cargo test", "cargo nextest run", 1) + " --profile ci"
    task = _task(
        "task_1_r2_cargo",
        allowed="- `crates/cart-core/src/lib.rs`",
        rows=_rows(
            ("RED", cmd, RUST_RED_101, "—"),
            ("GREEN", "cargo test -p cart --lib", "exit 0", "—"),
            ("REGRESSION", cmd, "exit 0", "—"),
            ("TIER-B", RUST_TIER_B, "exit 0", "—"),
            ("TIER-C", nextest_cmd, "exit 0; results build/out.xml", "—"),
        ),
        impact=_impact(
            symbols="new `total` in `crates/cart-core/src/lib.rs`",
            callers=f"`crates/cart-core/{caller}`",
        ),
    )
    done = _design(repo, task_1_r2_cargo=task)

    needle = f"Downstream caller test crates/cart-core/{caller} listed in Impact"
    if covered:
        assert done.returncode == 0, _output(done)
        assert needle not in _output(done)
    else:
        assert done.returncode == 1, _output(done)
        assert needle in done.stdout


@pytest.mark.parametrize(
    "cmd",
    [
        "cargo test -p cart --test flow",
        "cargo test --test '*'",
    ],
)
def test_root_dir_cargo_crate_does_not_leak_package_or_glob_operands(
    repo: Path, cmd: str
) -> None:
    """A crate at `cart/Cargo.toml` with `autotests = false` is not covered by raw `-p cart` or `--test '*'` tokens."""
    _write(repo, "Cargo.toml", '[workspace]\nmembers = ["cart"]\n')
    _write(repo, "Cargo.lock", "# lockfile\n")
    _write(
        repo,
        "cart/Cargo.toml",
        '[package]\nname = "cart"\nversion = "0.1.0"\nautotests = false\n',
    )
    _write(repo, "cart/src/lib.rs", "pub fn total() -> u32 { 42 }\n")
    _write(repo, "cart/tests/flow.rs", "#[test]\nfn flow() {}\n")
    nextest_cmd = cmd.replace("cargo test", "cargo nextest run", 1) + " --profile ci"
    task = _task(
        "task_1_r2_root_cart",
        allowed="- `cart/src/lib.rs`",
        rows=_rows(
            ("RED", cmd, RUST_RED_101, "—"),
            ("GREEN", "cargo test -p cart --lib", "exit 0", "—"),
            ("REGRESSION", cmd, "exit 0", "—"),
            ("TIER-B", RUST_TIER_B, "exit 0", "—"),
            ("TIER-C", nextest_cmd, "exit 0; results build/out.xml", "—"),
        ),
        impact=_impact(
            symbols="new `total` in `cart/src/lib.rs`",
            callers="`cart/tests/flow.rs`",
        ),
    )
    done = _design(repo, task_1_r2_root_cart=task)

    assert done.returncode == 1, _output(done)
    assert "Downstream caller test cart/tests/flow.rs listed in Impact" in done.stdout


def test_r6_space_separated_output_and_config_flags_are_not_test_operands(
    repo: Path,
) -> None:
    """Space-separated output, config, directory and coverage option values do not count as explicit test targets."""
    _write(repo, "tests/integration/test_b.py", "def test_b() -> None: ...\n")
    for command in (
        "python3 -m pytest --junitxml build/out.xml -> build/out.xml",
        "python3 -m pytest -c configs/pytest.ini -o junit_family=xunit2 --basetemp build/tmp --rootdir . --cov src/pkg --cov-report xml:build/cov.xml -> build/out.xml",
        "python3 -W ignore scripts/run_all.py -> build/out.xml",
        "bash -o pipefail ./scripts/run_all.sh -> build/out.xml",
    ):
        hld = R6_HLD.replace(
            "python3 -m pytest -q tests/integration/test_a.py -> build/out.xml",
            command,
        )
        done = _design(repo, hld, task_1_st=_r6_task())

        assert done.returncode == 0, (command, _output(done))


def test_r6_output_and_cov_flags_do_not_mask_or_satisfy_test_targets(
    repo: Path,
) -> None:
    """Positional targets alongside `--junitxml` or `--cov` still enforce R6 coverage without `--cov` satisfying it."""
    _write(repo, "tests/integration/test_b.py", "def test_b() -> None: ...\n")
    _write(repo, "tests/unit/test_a.py", "def test_a() -> None: ...\n")
    for command in (
        "python3 -m pytest --junitxml build/out.xml tests/unit/test_a.py -> build/out.xml",
        "python3 -m pytest --cov tests/integration tests/unit/test_a.py -> build/out.xml",
    ):
        hld = R6_HLD.replace(
            "python3 -m pytest -q tests/integration/test_a.py -> build/out.xml",
            command,
        )
        done = _design(repo, hld, task_1_st=_r6_task())

        assert done.returncode == 1, (command, _output(done))
        assert (
            "task_1_st:V5: tests/integration/test_b.py is in no Integration results command"
            in done.stdout
        )
