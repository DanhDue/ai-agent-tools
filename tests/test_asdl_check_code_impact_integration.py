"""Tier C integration tests for Task 04: Polyglot Impact Analysis, Short-Stem Pairing, Coverage States, Contract Gates, and Manifest Parity.

Covers BDD Scenarios:
- ASDL-HP-04: check_code_impact scans polyglot .rs, .astro, .tsx, and .jsx callers and pairs
  cross-extension, crate-level, and inline Rust #[cfg(test)] suites
- ASDL-EC-04: check_code_impact pairs short 2-to-3-character stems via conventional filenames
  first and restricts content fallback to import statements without false local-variable matches
- ASDL-ST-04: check_code_impact distinguishes measured 0.0% coverage, tests-present-without-report,
  and NO_PAIRED_TEST_NO_REPORT in JSON and Markdown outputs
- ASDL-AR-04: check_code_impact discovers sync_contracts.py diff-check contract-gate suites
  independently of symbol references and pairing
- ASDL-FR-04: check_code_impact discovers workspace-manifest parity tests across pubspec.yaml,
  Cargo.toml, package.json, and pnpm-workspace.yaml while skipping ignored build directories
"""

from __future__ import annotations

import fnmatch
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECK_CODE_IMPACT_PATH = (
    REPO_ROOT
    / "skills"
    / "impact-analysis"
    / "resources"
    / "scripts"
    / "check_code_impact.py"
)
STATE_SNAPSHOT_EXCLUDES: tuple[str, ...] = (
    "quality_active.json",
    ".quality_active.lock",
    "*.lock",
    "*.tmp",
)


def _load_impact_module() -> Any:
    """Load check_code_impact.py directly from this worktree."""
    spec = importlib.util.spec_from_file_location(
        "asdl_check_code_impact", str(CHECK_CODE_IMPACT_PATH)
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["asdl_check_code_impact"] = mod
    spec.loader.exec_module(mod)
    return mod


check_code_impact = _load_impact_module()


def _isolated_git_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=True,
    )


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "asdl-test@example.com")
    _git(repo, "config", "user.name", "ASDL Test")


def _commit_all(repo: Path, message: str = "Initial commit") -> None:
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", message)


def _write_file(root: Path, rel_path: str, content: str) -> Path:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _snapshot_devtool_state(repo_root: Path) -> dict[str, bytes]:
    """Snapshot checkout .devtool/state/ excluding volatile heartbeat and lock files."""
    state_dir = repo_root / ".devtool" / "state"
    if not state_dir.is_dir():
        return {}
    snap: dict[str, bytes] = {}
    for entry in sorted(state_dir.rglob("*")):
        if not entry.is_file():
            continue
        if any(fnmatch.fnmatch(entry.name, pat) for pat in STATE_SNAPSHOT_EXCLUDES):
            continue
        snap[entry.relative_to(state_dir).as_posix()] = entry.read_bytes()
    return snap


def test_asdl_hp_04_polyglot_callers_cross_ext_crate_and_inline_rust_pairing(
    tmp_path: Path,
) -> None:
    """[ASDL-HP-04] [Tier C - Integration] check_code_impact scans polyglot .rs, .astro, .tsx, and .jsx callers and pairs cross-extension, crate-level, and inline Rust #[cfg(test)] suites."""
    pre_state = _snapshot_devtool_state(REPO_ROOT)

    repo = tmp_path / "polyglot_repo"
    _init_git_repo(repo)

    quota_card = _write_file(
        repo,
        "src/components/QuotaCard.astro",
        "---\nexport const QuotaCard = () => 'quota';\n---\n<div>{QuotaCard()}</div>\n",
    )
    quota_card_test = _write_file(
        repo,
        "tests/QuotaCard.test.ts",
        "import { expect, test } from 'vitest';\ntest('renders', () => expect(true).toBe(true));\n",
    )
    _write_file(
        repo,
        "src/pages/Dashboard.tsx",
        "import QuotaCard from '../components/QuotaCard.astro';\nexport const Dashboard = () => <QuotaCard />;\n",
    )
    _write_file(
        repo,
        "src/pages/WidgetView.jsx",
        "import QuotaCard from '../components/QuotaCard.astro';\nexport function WidgetView() { return <QuotaCard />; }\n",
    )
    _write_file(
        repo,
        "src/pages/Landing.astro",
        "---\nimport QuotaCard from '../components/QuotaCard.astro';\n---\n<QuotaCard />\n",
    )
    _write_file(
        repo,
        "scripts/render_card.mjs",
        "export const cardName = QuotaCard;\n",
    )
    _write_file(
        repo,
        "scripts/render_card_cjs.cjs",
        "module.exports = { cardName: QuotaCard };\n",
    )

    token_meter_lib = _write_file(
        repo,
        "crates/token_meter/src/lib.rs",
        "pub fn measure_tokens(input: &str) -> usize { input.len() }\n",
    )
    token_meter_test = _write_file(
        repo,
        "crates/token_meter/tests/token_meter_integration.rs",
        '#[test]\nfn counts_tokens() { assert_eq!(token_meter::measure_tokens("hi"), 2); }\n',
    )
    _write_file(
        repo,
        "crates/cli/src/main.rs",
        'fn main() { println!("{}", token_meter::measure_tokens("abc")); }\n',
    )

    inline_parser = _write_file(
        repo,
        "crates/inline_only/src/parser.rs",
        (
            "pub fn parse_stream(raw: &str) -> usize { raw.len() }\n\n"
            "#[cfg(test)]\n"
            "mod tests {\n"
            "    use super::*;\n"
            "    #[test]\n"
            '    fn parses() { assert_eq!(parse_stream("ok"), 2); }\n'
            "}\n"
        ),
    )
    comment_only_rs = _write_file(
        repo,
        "crates/inline_only/src/comment_only.rs",
        "// #[cfg(test)] intentionally commented out\npub fn noop() {}\n",
    )
    colocated_card = _write_file(
        repo,
        "src/widgets/Badge.tsx",
        "export const Badge = () => <span />;\n",
    )
    colocated_card_test = _write_file(
        repo,
        "src/widgets/__tests__/Badge.spec.tsx",
        "test('badge', () => {});\n",
    )
    index_panel = _write_file(
        repo,
        "src/components/Panel/index.tsx",
        "export const Panel = () => <div />;\n",
    )
    index_panel_test = _write_file(
        repo,
        "src/components/Panel/Panel.test.ts",
        "test('panel', () => {});\n",
    )

    # Decoy callers under ignored directories must never appear in report.callers
    for ignored_rel in (
        "target/debug/caller.rs",
        ".venv/lib/caller.py",
        "venv/lib/caller.py",
        ".astro/types/caller.ts",
        ".next/server/caller.tsx",
        "__pycache__/caller.py",
    ):
        _write_file(
            repo,
            ignored_rel,
            "QuotaCard(); measure_tokens();\n",
        )

    _commit_all(repo)

    report = check_code_impact.run_impact_analysis(
        root=repo,
        files=[
            "src/components/QuotaCard.astro",
            "crates/token_meter/src/lib.rs",
            "crates/inline_only/src/parser.rs",
        ],
        symbols=["QuotaCard", "measure_tokens"],
        base_ref="main",
    )

    assert "src/pages/Dashboard.tsx" in report.callers
    assert "src/pages/WidgetView.jsx" in report.callers
    assert "src/pages/Landing.astro" in report.callers
    assert "scripts/render_card.mjs" in report.callers
    assert "scripts/render_card_cjs.cjs" in report.callers
    assert "crates/cli/src/main.rs" in report.callers

    for caller_path in report.callers:
        assert not caller_path.startswith(
            ("target/", ".venv/", "venv/", ".astro/", ".next/", "__pycache__/")
        ), f"Ignored directory leaked into callers: {caller_path}"

    assert check_code_impact.find_paired_test(repo, quota_card) == quota_card_test
    assert check_code_impact.find_paired_test(repo, token_meter_lib) == token_meter_test
    assert check_code_impact.find_paired_test(repo, inline_parser) == inline_parser
    assert check_code_impact.find_paired_test(repo, comment_only_rs) is None
    assert (
        check_code_impact.find_paired_test(repo, colocated_card) == colocated_card_test
    )
    assert check_code_impact.find_paired_test(repo, index_panel) == index_panel_test

    assert report.coverage["src/components/QuotaCard.astro"]["has_test_file"] is True
    assert (
        report.coverage["src/components/QuotaCard.astro"]["test_file"]
        == "tests/QuotaCard.test.ts"
    )
    assert report.coverage["crates/token_meter/src/lib.rs"]["has_test_file"] is True
    assert (
        report.coverage["crates/token_meter/src/lib.rs"]["test_file"]
        == "crates/token_meter/tests/token_meter_integration.rs"
    )
    assert report.coverage["crates/inline_only/src/parser.rs"]["has_test_file"] is True
    assert (
        report.coverage["crates/inline_only/src/parser.rs"]["test_file"]
        == "crates/inline_only/src/parser.rs"
    )

    assert _snapshot_devtool_state(REPO_ROOT) == pre_state


def test_asdl_ec_04_short_stem_filename_first_and_import_scoped_fallback(
    tmp_path: Path,
) -> None:
    """[ASDL-EC-04] [Tier C - Integration] check_code_impact pairs short 2-to-3-character stems via conventional filenames first and restricts content fallback to import statements without false local-variable matches."""
    repo = tmp_path / "short_stem_repo"
    repo.mkdir()

    db_rs = _write_file(
        repo,
        "crates/store/src/db.rs",
        "pub fn connect() -> bool { true }\n",
    )
    ui_ts = _write_file(
        repo,
        "src/lib/ui.ts",
        "export function renderUi() { return 'ok'; }\n",
    )
    _write_file(
        repo,
        "tests/test_billing.py",
        "def test_total():\n    db = {'total': 1}\n    assert db['total'] == 1\n",
    )
    # Also add a same-extension Rust test with only a local variable `db`
    _write_file(
        repo,
        "crates/store/tests/billing_local.rs",
        "#[test]\nfn computes_sum() {\n    let db = 42;\n    assert_eq!(db, 42);\n}\n",
    )
    # Filename match for `ui.ts` plus an alphabetically earlier content-importing test
    ui_test = _write_file(
        repo,
        "tests/ui.test.ts",
        "test('ui renders', () => {});\n",
    )
    _write_file(
        repo,
        "tests/aaa_consumer.test.ts",
        "import { renderUi } from '../src/lib/ui';\ntest('consumer', () => renderUi());\n",
    )
    # Same-extension Python short stem verifying local-var rejection vs import match
    db_py = _write_file(
        repo,
        "src/db.py",
        "def ping() -> bool:\n    return True\n",
    )
    # JS require() short stem match
    io_js = _write_file(
        repo,
        "src/lib/io.js",
        "module.exports = { read: () => '' };\n",
    )
    io_consumer_test = _write_file(
        repo,
        "tests/stream_suite.js",
        "const ioMod = require('../src/lib/io');\nconsole.log(ioMod);\n",
    )

    # Without store_smoke.rs, db.rs must NOT match local variable `db` in billing tests
    assert check_code_impact.find_paired_test(repo, db_rs) is None
    assert check_code_impact.find_paired_test(repo, db_py) is None

    # ui.ts pairs directly with conventional filename tests/ui.test.ts (ahead of aaa_consumer.test.ts)
    assert check_code_impact.find_paired_test(repo, ui_ts) == ui_test

    # io.js pairs via require() import line
    assert check_code_impact.find_paired_test(repo, io_js) == io_consumer_test

    # Adding genuine Rust module consumer test pairs db.rs via `use store::db;`
    store_smoke = _write_file(
        repo,
        "crates/store/tests/store_smoke.rs",
        "use store::db;\n#[test]\nfn connects() { assert!(db::connect()); }\n",
    )
    assert check_code_impact.find_paired_test(repo, db_rs) == store_smoke

    # Adding genuine Python import pairs db.py via `from src import db`
    py_consumer = _write_file(
        repo,
        "tests/test_store_consumer.py",
        "from src import db\ndef test_ping():\n    assert db.ping()\n",
    )
    assert check_code_impact.find_paired_test(repo, db_py) == py_consumer


def test_asdl_st_04_coverage_states_distinguish_measured_zero_and_no_paired_test(
    tmp_path: Path,
) -> None:
    """[ASDL-ST-04] [Tier C - Integration] check_code_impact distinguishes measured 0.0% coverage, tests-present-without-report, and NO_PAIRED_TEST_NO_REPORT in JSON and Markdown outputs."""
    repo = tmp_path / "coverage_states_repo"
    _init_git_repo(repo)

    measured_zero = _write_file(
        repo,
        "src/measured_zero.py",
        "def never_called() -> int:\n    return 0\n",
    )
    tested_unmeasured = _write_file(
        repo,
        "src/tested_unmeasured.py",
        "def covered_by_test() -> int:\n    return 1\n",
    )
    _write_file(
        repo,
        "tests/test_tested_unmeasured.py",
        "def test_ok() -> None:\n    assert True\n",
    )
    untested_unmeasured = _write_file(
        repo,
        "src/untested_unmeasured.py",
        "def orphan_helper() -> int:\n    return 2\n",
    )
    _write_file(
        repo,
        "coverage/lcov.info",
        f"SF:{measured_zero}\nLF:10\nLH:0\nend_of_record\n",
    )
    _commit_all(repo)

    cov = check_code_impact.check_test_coverage(
        repo, [measured_zero, tested_unmeasured, untested_unmeasured]
    )

    measured_entry = cov["src/measured_zero.py"]
    assert measured_entry["coverage_percent"] == 0.0
    assert measured_entry["coverage_state"] == "MEASURED"
    assert measured_entry["has_test_file"] is False

    tested_entry = cov["src/tested_unmeasured.py"]
    assert tested_entry["coverage_state"] == "TESTS_PRESENT_NO_REPORT"
    assert tested_entry["has_test_file"] is True
    assert tested_entry["test_file"] == "tests/test_tested_unmeasured.py"

    untested_entry = cov["src/untested_unmeasured.py"]
    assert untested_entry["coverage_percent"] == 0.0
    assert untested_entry["coverage_state"] == "NO_PAIRED_TEST_NO_REPORT"
    assert untested_entry["has_test_file"] is False

    report = check_code_impact.ImpactReport(
        files=[
            "src/measured_zero.py",
            "src/tested_unmeasured.py",
            "src/untested_unmeasured.py",
        ],
        symbols=[],
        divergence=None,
        callers={},
        bridges={},
        coverage=cov,
    )
    md = check_code_impact.format_markdown_report(report)
    assert "0.0% Measured Coverage" in md
    assert "Unknown Coverage — No Paired/Nested Test Found, No Coverage Report" in md

    cli = subprocess.run(
        [
            sys.executable,
            str(CHECK_CODE_IMPACT_PATH),
            "--files",
            "src/measured_zero.py",
            "src/tested_unmeasured.py",
            "src/untested_unmeasured.py",
            "--base-ref",
            "main",
            "--format",
            "json",
        ],
        cwd=repo,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli.returncode == 1
    payload = json.loads(cli.stdout)
    assert payload["coverage"]["src/measured_zero.py"]["coverage_state"] == "MEASURED"
    assert payload["coverage"]["src/measured_zero.py"]["coverage_percent"] == 0.0
    assert (
        payload["coverage"]["src/tested_unmeasured.py"]["coverage_state"]
        == "TESTS_PRESENT_NO_REPORT"
    )
    assert (
        payload["coverage"]["src/untested_unmeasured.py"]["coverage_state"]
        == "NO_PAIRED_TEST_NO_REPORT"
    )
    assert payload["coverage"]["src/untested_unmeasured.py"]["coverage_percent"] == 0.0
    assert payload["contract_gate_tests"] == []
    assert payload["manifest_parity_tests"] == []


def test_asdl_ar_04_contract_diff_check_gate_suites_discovered_symbol_independently(
    tmp_path: Path,
) -> None:
    """[ASDL-AR-04] [Tier C - Integration] check_code_impact discovers sync_contracts.py diff-check contract-gate suites independently of symbol references and pairing."""
    repo = tmp_path / "contract_gate_repo"
    _init_git_repo(repo)

    _write_file(
        repo,
        "src/dto/user_dto.py",
        "class UserDto:\n    user_id: str\n",
    )
    _write_file(
        repo,
        "tests/test_user_dto.py",
        "from src.dto.user_dto import UserDto\ndef test_dto():\n    assert UserDto is not None\n",
    )
    _write_file(
        repo,
        "tests/test_contract_parity.py",
        (
            "import subprocess, sys\n"
            "def test_contract_diff_check() -> None:\n"
            "    subprocess.run([sys.executable, 'sync_contracts.py', 'diff-check'], check=True)\n"
        ),
    )
    # Non-test file referencing sync_contracts.py diff-check must NOT be treated as a gate suite
    _write_file(
        repo,
        "scripts/run_sync.py",
        "CMD = ['python3', 'sync_contracts.py', 'diff-check']\n",
    )
    # Decoy tests inside ignored build/venv dirs must be pruned
    _write_file(
        repo,
        "target/tests/test_decoy_contract_gate.py",
        "CMD = ['sync_contracts.py', 'diff-check']\n",
    )
    _write_file(
        repo,
        ".venv/tests/test_venv_contract_gate.py",
        "CMD = ['sync_contracts.py', 'diff-check']\n",
    )
    _commit_all(repo)

    assert (
        check_code_impact._is_contract_diff_check_test(
            "tests/test_contract_parity.py",
            "subprocess.run(['sync_contracts.py', 'diff-check'])",
        )
        is True
    )
    assert (
        check_code_impact._is_contract_diff_check_test(
            "scripts/run_sync.py",
            "subprocess.run(['sync_contracts.py', 'diff-check'])",
        )
        is False
    )

    marker = "[EPIC_BOUNDARY_CONTRACT_GATE — route to final contract-ack task REGRESSION only]"

    report_empty_symbols = check_code_impact.run_impact_analysis(
        repo, ["src/dto/user_dto.py"], [], "main"
    )
    assert report_empty_symbols.contract_gate_tests == ["tests/test_contract_parity.py"]
    assert "tests/test_user_dto.py" not in report_empty_symbols.contract_gate_tests
    md_empty = check_code_impact.format_markdown_report(report_empty_symbols)
    assert "Contract Diff-Check Gate Suites" in md_empty
    assert "tests/test_contract_parity.py" in md_empty
    assert marker in md_empty

    report_with_symbols = check_code_impact.run_impact_analysis(
        repo, ["src/dto/user_dto.py"], ["UserDto"], "main"
    )
    assert report_with_symbols.contract_gate_tests == ["tests/test_contract_parity.py"]
    assert "tests/test_user_dto.py" not in report_with_symbols.contract_gate_tests
    md_with = check_code_impact.format_markdown_report(report_with_symbols)
    assert "Contract Diff-Check Gate Suites" in md_with
    assert "tests/test_contract_parity.py" in md_with
    assert marker in md_with

    # Caller rows matching a contract gate test are also annotated inline
    annotated_md = check_code_impact.format_markdown_report(
        check_code_impact.ImpactReport(
            files=["src/dto/user_dto.py"],
            symbols=["sync_contracts"],
            callers={"tests/test_contract_parity.py": [3]},
            contract_gate_tests=["tests/test_contract_parity.py"],
        )
    )
    assert f"| `tests/test_contract_parity.py` {marker} | Lines: 3 |" in annotated_md

    # Without any contract gate suite, the Markdown section must NOT be rendered
    (repo / "tests/test_contract_parity.py").unlink()
    report_no_gate = check_code_impact.run_impact_analysis(
        repo, ["src/dto/user_dto.py"], ["UserDto"], "main"
    )
    assert report_no_gate.contract_gate_tests == []
    md_no_gate = check_code_impact.format_markdown_report(report_no_gate)
    assert "Contract Diff-Check Gate Suites" not in md_no_gate


def test_asdl_fr_04_workspace_manifest_parity_tests_skip_ignored_dirs(
    tmp_path: Path,
) -> None:
    """[ASDL-FR-04] [Tier C - Integration] check_code_impact discovers workspace-manifest parity tests across pubspec.yaml, Cargo.toml, package.json, and pnpm-workspace.yaml while skipping ignored build directories."""
    repo = tmp_path / "monorepo_manifests"
    _init_git_repo(repo)

    _write_file(repo, "pubspec.yaml", "name: root_ws\nworkspace:\n  - packages/core\n")
    _write_file(repo, "Cargo.toml", '[workspace]\nmembers = ["crates/core"]\n')
    _write_file(
        repo,
        "package.json",
        '{"name": "root", "workspaces": ["packages/*"]}\n',
    )
    _write_file(repo, "pnpm-workspace.yaml", "packages:\n  - 'packages/*'\n")

    _write_file(
        repo,
        "test/pubspec_packages_test.dart",
        (
            "import 'dart:io';\n"
            "void main() {\n"
            "  final text = File('pubspec.yaml').readAsStringSync();\n"
            "  assert(text.contains('workspace'));\n"
            "}\n"
        ),
    )
    _write_file(
        repo,
        "tests/cargo_members.rs",
        (
            "#[test]\n"
            "fn verifies_cargo_workspace() {\n"
            '    let text = std::fs::read_to_string("Cargo.toml").unwrap();\n'
            '    assert!(text.contains("members"));\n'
            "}\n"
        ),
    )
    _write_file(
        repo,
        "tests/pkg_workspaces.test.ts",
        (
            "import fs from 'node:fs';\n"
            "test('workspace parity', () => {\n"
            "  const pkg = fs.readFileSync('package.json', 'utf8');\n"
            "  const pnpm = fs.readFileSync('pnpm-workspace.yaml', 'utf8');\n"
            "  expect(pkg + pnpm).toContain('packages');\n"
            "});\n"
        ),
    )
    # Test mentioning manifest name without any workspace/parity marker must not match
    _write_file(
        repo,
        "tests/test_unrelated_note.py",
        "def test_note() -> None:\n    assert 'pubspec.yaml'.endswith('.yaml')\n",
    )
    # Decoy parity tests under ignored directories must be pruned
    _write_file(
        repo,
        "target/debug/tests/cargo_decoy_test.rs",
        'const M: &str = "Cargo.toml members";\n',
    )
    _write_file(
        repo,
        "node_modules/some_pkg/tests/pkg_decoy.test.ts",
        "const x = 'package.json pnpm-workspace.yaml packages';\n",
    )
    _commit_all(repo)

    manifest_files = [
        "pubspec.yaml",
        "Cargo.toml",
        "package.json",
        "pnpm-workspace.yaml",
    ]
    report = check_code_impact.run_impact_analysis(repo, manifest_files, [], "main")

    expected_parity = [
        "test/pubspec_packages_test.dart",
        "tests/cargo_members.rs",
        "tests/pkg_workspaces.test.ts",
    ]
    assert report.manifest_parity_tests == expected_parity
    for path in report.manifest_parity_tests:
        assert not path.startswith(("target/", "node_modules/"))
        assert path in report.callers
    for caller in report.callers:
        assert not caller.startswith(("target/", "node_modules/"))

    assert report.coverage["pubspec.yaml"]["has_test_file"] is True
    assert (
        report.coverage["pubspec.yaml"]["test_file"]
        == "test/pubspec_packages_test.dart"
    )
    assert report.coverage["Cargo.toml"]["has_test_file"] is True
    assert report.coverage["Cargo.toml"]["test_file"] == "tests/cargo_members.rs"
    assert report.coverage["package.json"]["has_test_file"] is True
    assert (
        report.coverage["package.json"]["test_file"] == "tests/pkg_workspaces.test.ts"
    )
    assert report.coverage["pnpm-workspace.yaml"]["has_test_file"] is True
    assert (
        report.coverage["pnpm-workspace.yaml"]["test_file"]
        == "tests/pkg_workspaces.test.ts"
    )

    md = check_code_impact.format_markdown_report(report)
    assert "Manifest Parity Suites" in md
    for path in expected_parity:
        assert path in md
    assert "UNPROTECTED CODE" not in md

    assert check_code_impact.discover_manifest_parity_tests(repo, []) == {}
    assert sorted(
        check_code_impact.discover_manifest_parity_tests(
            repo, [repo / "Cargo.toml"]
        ).keys()
    ) == ["tests/cargo_members.rs"]

    cli = subprocess.run(
        [
            sys.executable,
            str(CHECK_CODE_IMPACT_PATH),
            "--files",
            *manifest_files,
            "--base-ref",
            "main",
            "--format",
            "json",
        ],
        cwd=repo,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli.returncode == 0, cli.stdout + cli.stderr
    payload = json.loads(cli.stdout)
    assert payload["manifest_parity_tests"] == expected_parity
