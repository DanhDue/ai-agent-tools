"""Tier C integration tests for Task 01: Tier C provenance, duplicate IDs, Tier A finalize, C2 Needs & slot security.

Covers: TPDR-HP-01, TPDR-EC-01, TPDR-ST-01, TPDR-AR-01, TPDR-FR-01
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest  # type: ignore[import-not-found,unused-ignore]

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
CHECK_TASK_CONTRACT = SCRIPTS_DIR / "check_task_contract.py"
CHECK_BDD_TRACEABILITY = SCRIPTS_DIR / "check_bdd_traceability.py"
RUN_TASK_CHECKS = SCRIPTS_DIR / "run_task_checks.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _stack_lifecycle_registry as registry  # noqa: E402
import check_task_contract as ctc  # noqa: E402
import manage_worker_pool as mwp  # noqa: E402
import result_reports as rr  # noqa: E402
import task_contract as tc  # noqa: E402

TABLE_HEAD = (
    "| ID | Phase | Command | Expect | Needs |\n"
    "|----|-------|---------|--------|-------|\n"
)

STATE_SNAPSHOT_EXCLUDED_NAMES = frozenset(
    {"quality_active.json", ".quality_active.lock"}
)


def _isolated_env(tmp_path: Path) -> dict[str, str]:
    home_dir = tmp_path / "_isolated_home"
    xdg_dir = tmp_path / "_isolated_xdg"
    home_dir.mkdir(parents=True, exist_ok=True)
    xdg_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update(
        {
            "HOME": str(home_dir),
            "XDG_CONFIG_HOME": str(xdg_dir),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "TPDR Tester",
            "GIT_AUTHOR_EMAIL": "tpdr@example.com",
            "GIT_COMMITTER_NAME": "TPDR Tester",
            "GIT_COMMITTER_EMAIL": "tpdr@example.com",
        }
    )
    return env


def _snapshot_checkout_state(repo_root: Path) -> dict[str, str]:
    """Snapshot checkout `.devtool/state/` excluding transient lock/active/tmp files."""
    state_dir = repo_root / ".devtool" / "state"
    if not state_dir.is_dir():
        return {}
    snap: dict[str, str] = {}
    for entry in sorted(state_dir.rglob("*")):
        if not entry.is_file():
            continue
        name = entry.name
        if (
            name in STATE_SNAPSHOT_EXCLUDED_NAMES
            or name.endswith((".lock", ".tmp"))
            or name.startswith(".tmp-")
        ):
            continue
        rel = entry.relative_to(state_dir).as_posix()
        snap[rel] = hashlib.sha256(entry.read_bytes()).hexdigest()
    return snap


def _write(repo: Path, rel: str, content: str) -> Path:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _git(repo: Path, env: dict[str, str], *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_repo(repo: Path, env: dict[str, str]) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, env, "init", "-q", "-b", "main")
    _git(repo, env, "config", "user.email", "tpdr@example.com")
    _git(repo, env, "config", "user.name", "TPDR Tester")
    _write(repo, ".gitignore", "build/\n__pycache__/\n*.pyc\n.pytest_cache/\n")
    _write(repo, "README.md", "# Demo Repo\n")


def _commit(repo: Path, env: dict[str, str], msg: str = "commit") -> str:
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", msg)
    return _git(repo, env, "rev-parse", "HEAD")


def _run_py(
    script: Path, repo: Path, env: dict[str, str], *args: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _hld_doc(
    *,
    roots: str = "tests",
    results_lines: list[str] | None = None,
    env_body: str = "Temporary directories. Variables: FLUTTER_DEVICE.",
) -> str:
    res_block = "\n".join(
        f"Integration results: {line}"
        for line in (
            results_lines
            or ["python3 -m pytest -q tests/test_flow_integration.py -> build/all.xml"]
        )
    )
    return (
        "# Demo Epic\n\n"
        "## Integration Test Plan\n\n"
        f"Integration test roots: {roots}\n\n"
        "Protected paths: README.md\n\n"
        f"{res_block}\n\n"
        "## Verification Environment\n\n"
        f"{env_body}\n"
    )


def _bdd_doc(scenarios: list[tuple[str, str, str]]) -> str:
    blocks = []
    for sid, tier, title in scenarios:
        blocks.append(
            f"Scenario: [{sid}] [{tier}] {title}\n"
            "Given a fixture\n"
            "When verified\n"
            "Then it passes"
        )
    body = "\n\n".join(blocks)
    return f"# BDD Scenarios\n\n```gherkin\n{body}\n```\n"


def _task_doc(
    task_id: str,
    *,
    allowed: list[str],
    rows: list[tuple[str, str, str, str]],
    covers: list[str] | None = None,
    dod_checked: bool = False,
) -> str:
    allowed_lines = "\n".join(
        f"- {item}" if item.startswith("`") else f"- `{item}`" for item in allowed
    )
    row_lines = "\n".join(
        f"| V{idx} | {phase} | `{cmd}` | {expect} | {needs} |"
        for idx, (phase, cmd, expect, needs) in enumerate(rows, start=1)
    )
    non_red_ids = [
        f"V{idx}" for idx, (phase, *_rest) in enumerate(rows, start=1) if phase != "RED"
    ]
    box = "x" if dod_checked else " "
    covers_block = (
        f"\n### BDD SCENARIOS\n\nCovers: {', '.join(covers)}\n" if covers else ""
    )
    return (
        f'---\nid: "{task_id}"\nstatus: "todo"\nepic: "demo"\n'
        'priority: "high"\ncompletedAt: null\n---\n\n'
        f"# {task_id}\n\n"
        f"## Files\n\nAllowed files:\n{allowed_lines}\n\n"
        "Read-only context:\n- `README.md`\n"
        f"{covers_block}\n"
        f"## Verification\n\n{TABLE_HEAD}{row_lines}\n\n"
        f"## Definition of Done\n\n- [{box}] All checks pass ({', '.join(non_red_ids)})\n\n"
        "## Stop and Report If\n\n- Unexpected error.\n\n"
        "## Decisions Already Made\n\n- Grounded architecture choice.\n"
    )


def test_tpdr_hp_01_design_validates_tier_c_provenance_and_live_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[TPDR-HP-01] [Tier C - Integration] Design check validates Tier C provenance across Python, Dart, and Rust nextest stems without mutating live state."""
    pre_snapshot = _snapshot_checkout_state(REPO_ROOT)

    # Verify shared helper derives exact classnames and passes is_valid_integration_provenance
    assert hasattr(rr, "derive_expected_classname")
    py_cls = rr.derive_expected_classname("tests/test_flow_integration.py", "python")
    dart_cls = rr.derive_expected_classname(
        "test/integration/flow_integration_test.dart", "flutter"
    )
    rust_cls = rr.derive_expected_classname("crate_a::flow_integration", "rust")
    assert py_cls == "tests.test_flow_integration"
    assert dart_cls == "test/integration/flow_integration_test.dart"
    assert rust_cls == "crate_a::flow_integration"
    assert rr.is_valid_integration_provenance(rr.Case("", py_cls, "passed"), "FLOW-01")
    assert rr.is_valid_integration_provenance(
        rr.Case("", dart_cls, "passed"), "FLOW-02"
    )
    assert rr.is_valid_integration_provenance(
        rr.Case("", rust_cls, "passed"), "FLOW-03"
    )

    env = _isolated_env(tmp_path)
    repo = tmp_path / "hp01_repo"
    _init_repo(repo, env)

    _write(repo, "src/py_flow.py", "def run() -> bool:\n    return True\n")
    _write(
        repo,
        "tests/test_flow_integration.py",
        "def test_flow_01() -> None:\n    assert True\n",
    )
    _write(repo, "lib/dart_flow.dart", "class DartFlow {}\n")
    _write(
        repo,
        "test/integration/flow_integration_test.dart",
        "void main() {}\n",
    )
    _write(
        repo,
        "crates/crate_a/Cargo.toml",
        '[package]\nname = "crate_a"\nversion = "0.1.0"\nedition = "2021"\n',
    )
    _write(repo, "crates/crate_a/src/lib.rs", "pub fn ok() -> bool { true }\n")
    _write(
        repo,
        "crates/crate_a/tests/flow_integration.rs",
        "#[test]\nfn test_flow_03() { assert!(true); }\n",
    )

    _write(
        repo,
        ".devtool/epic/demo/bdd_scenarios.md",
        _bdd_doc(
            [
                ("FLOW-01", "Tier C - Integration", "Python flow"),
                ("FLOW-02", "Tier C - Integration", "Dart flow"),
                ("FLOW-03", "Tier C - Integration", "Rust flow"),
            ]
        ),
    )
    hld = _write(
        repo,
        ".devtool/epic/demo/demo.md",
        _hld_doc(
            roots="tests, test/integration, crates/crate_a/tests",
            results_lines=[
                "python3 -m pytest -q --junitxml=build/py.xml tests/test_flow_integration.py -> build/py.xml",
                "flutter test --machine test/integration/flow_integration_test.dart > build/dart.json -> build/dart.json",
                "cargo nextest run -p crate_a --test flow_integration --profile ci -> build/rust.xml",
            ],
        ),
    )
    t_py = _write(
        repo,
        ".devtool/epic/demo/task_01_py.md",
        _task_doc(
            "task_01_py",
            allowed=["src/py_flow.py"],
            covers=["FLOW-01"],
            rows=[
                (
                    "RED",
                    "python3 -m pytest -q tests/test_flow_integration.py",
                    "exit 1",
                    "—",
                ),
                (
                    "GREEN",
                    "python3 -m pytest -q tests/test_flow_integration.py",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "ruff check src/py_flow.py && ruff format --check src/py_flow.py && mypy src/py_flow.py",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "python3 -m pytest -q --junitxml=build/py.xml tests/test_flow_integration.py",
                    "exit 0; results build/py.xml",
                    "—",
                ),
            ],
        ),
    )
    t_dart = _write(
        repo,
        ".devtool/epic/demo/task_02_dart.md",
        _task_doc(
            "task_02_dart",
            allowed=["lib/dart_flow.dart"],
            covers=["FLOW-02"],
            rows=[
                (
                    "RED",
                    "flutter test test/integration/flow_integration_test.dart",
                    "exit 1",
                    "—",
                ),
                (
                    "GREEN",
                    "flutter test test/integration/flow_integration_test.dart",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "dart format --output=none --set-exit-if-changed lib/dart_flow.dart && dart analyze lib/dart_flow.dart",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "flutter test --machine test/integration/flow_integration_test.dart > build/dart.json",
                    "exit 0; results build/dart.json",
                    "—",
                ),
            ],
        ),
    )
    t_rust = _write(
        repo,
        ".devtool/epic/demo/task_03_rust.md",
        _task_doc(
            "task_03_rust",
            allowed=["crates/crate_a/src/lib.rs"],
            covers=["FLOW-03"],
            rows=[
                (
                    "RED",
                    "cargo nextest run -p crate_a --test flow_integration",
                    "exit 100",
                    "—",
                ),
                (
                    "GREEN",
                    "cargo nextest run -p crate_a --test flow_integration",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "cargo fmt --check && cargo clippy --all-targets -- -D warnings",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "cargo nextest run -p crate_a --test flow_integration --profile ci",
                    "exit 0; results build/rust.xml",
                    "—",
                ),
            ],
        ),
    )
    _commit(repo, env, "init hp01")

    res = _run_py(
        CHECK_TASK_CONTRACT,
        repo,
        env,
        "--design",
        "--hld",
        str(hld.relative_to(repo)),
        "--tasks",
        str(t_py.relative_to(repo)),
        str(t_dart.relative_to(repo)),
        str(t_rust.relative_to(repo)),
    )
    assert res.returncode == 0, f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
    assert res.stdout.splitlines() == ["Result: 0 problems — PASS"]

    # Confirm in-process that check_task_contract actually invoked result_reports.is_valid_integration_provenance
    seen_classnames: list[str] = []
    orig_validator = rr.is_valid_integration_provenance

    def _spy(case: rr.Case, scenario_id: str = "") -> bool:
        seen_classnames.append(case.classname)
        return orig_validator(case, scenario_id)

    monkeypatch.setattr(rr, "is_valid_integration_provenance", _spy)
    monkeypatch.chdir(repo)
    rc = ctc.main(
        [
            "--design",
            "--hld",
            str(hld.relative_to(repo)),
            "--tasks",
            str(t_py.relative_to(repo)),
            str(t_dart.relative_to(repo)),
            str(t_rust.relative_to(repo)),
        ]
    )
    assert rc == 0
    assert py_cls in seen_classnames
    assert dart_cls in seen_classnames
    assert rust_cls in seen_classnames

    post_snapshot = _snapshot_checkout_state(REPO_ROOT)
    assert post_snapshot == pre_snapshot


def test_tpdr_ec_01_multi_crate_nextest_warning_and_tier_a_finalize(
    tmp_path: Path,
) -> None:
    """[TPDR-EC-01] [Tier C - Integration] Multi-crate Rust nextest -p warning and Tier A unit result-proven finalize-slot acceptance."""
    env = _isolated_env(tmp_path)

    # (a) Multi-crate Rust nextest -p warning on HLD Integration results
    repo_a = tmp_path / "ec01_rust"
    _init_repo(repo_a, env)
    for crate in ("crate_a", "crate_b"):
        _write(
            repo_a,
            f"crates/{crate}/Cargo.toml",
            f'[package]\nname = "{crate}"\nversion = "0.1.0"\nedition = "2021"\n',
        )
        _write(repo_a, f"crates/{crate}/src/lib.rs", "pub fn val() -> i32 { 1 }\n")
        _write(
            repo_a,
            f"crates/{crate}/tests/flow_integration.rs",
            "#[test]\nfn test_ec_rust_01() { assert!(true); }\n",
        )
    _write(
        repo_a,
        ".devtool/epic/demo/bdd_scenarios.md",
        _bdd_doc([("RUST-01", "Tier C - Integration", "Multi-crate Rust flow")]),
    )
    hld_a = _write(
        repo_a,
        ".devtool/epic/demo/demo.md",
        _hld_doc(
            roots="crates/crate_a/tests, crates/crate_b/tests",
            results_lines=[
                "cargo nextest run -p crate_a -p crate_b --test flow_integration --profile ci -> build/rust.xml"
            ],
        ),
    )
    task_a = _write(
        repo_a,
        ".devtool/epic/demo/task_01_rust.md",
        _task_doc(
            "task_01_rust",
            allowed=["crates/crate_a/src/lib.rs"],
            covers=["RUST-01"],
            rows=[
                (
                    "RED",
                    "cargo nextest run -p crate_a --test flow_integration",
                    "exit 100",
                    "—",
                ),
                (
                    "GREEN",
                    "cargo nextest run -p crate_a --test flow_integration",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "cargo fmt --check && cargo clippy --all-targets -- -D warnings",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "cargo nextest run -p crate_a -p crate_b --test flow_integration --profile ci",
                    "exit 0; results build/rust.xml",
                    "—",
                ),
            ],
        ),
    )
    _commit(repo_a, env, "rust multi-crate")

    res_a = _run_py(
        CHECK_TASK_CONTRACT,
        repo_a,
        env,
        "--design",
        "--json",
        "--hld",
        str(hld_a.relative_to(repo_a)),
        "--tasks",
        str(task_a.relative_to(repo_a)),
    )
    assert res_a.returncode == 0, res_a.stdout + res_a.stderr
    payload = json.loads(res_a.stdout)
    assert payload["status"] == "PASS"
    assert any(
        "--test" in w and "crate_a" in w and "crate_b" in w for w in payload["warnings"]
    ), f"Expected multi-crate --test warning, got: {payload['warnings']}"

    # (b) Tier A unit scenario tested in-source outside Integration test roots, proven by TIER-C JUnit report
    repo_b = tmp_path / "ec01_tier_a"
    _init_repo(repo_b, env)
    _write(
        repo_b,
        "src/in_source_unit.py",
        "VALUE = 0\n\ndef test_unit_ut_01_in_source() -> None:\n    assert VALUE == 1\n",
    )
    _write(
        repo_b,
        "tests/test_unrelated.py",
        "def test_other() -> None:\n    assert True\n",
    )
    _write(
        repo_b,
        ".devtool/epic/demo/bdd_scenarios.md",
        _bdd_doc([("UNIT-UT-01", "Tier A - Unit", "In-source unit test")]),
    )
    _write(
        repo_b,
        ".devtool/epic/demo/demo.md",
        _hld_doc(
            roots="tests",
            results_lines=[
                "python3 -m pytest -q --junitxml=build/unit.xml src/in_source_unit.py -> build/unit.xml"
            ],
        ),
    )
    task_b_rel = ".devtool/epic/demo/task_01_tier_a.md"
    task_b = _write(
        repo_b,
        task_b_rel,
        _task_doc(
            "task_01_tier_a",
            allowed=["src/in_source_unit.py"],
            covers=["UNIT-UT-01"],
            rows=[
                (
                    "RED",
                    "python3 -m pytest -q src/in_source_unit.py",
                    "exit 1",
                    "—",
                ),
                (
                    "GREEN",
                    "python3 -m pytest -q src/in_source_unit.py",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "python3 -m pytest -q --junitxml=build/unit.xml src/in_source_unit.py",
                    "exit 0; results build/unit.xml",
                    "—",
                ),
            ],
            dod_checked=False,
        ),
    )
    _commit(repo_b, env, "init tier_a repo")

    red_res = _run_py(RUN_TASK_CHECKS, repo_b, env, "red", task_b_rel)
    assert red_res.returncode == 0, red_res.stdout + red_res.stderr

    # Fix implementation and tick DoD
    _write(
        repo_b,
        "src/in_source_unit.py",
        "VALUE = 1\n\ndef test_unit_ut_01_in_source() -> None:\n    assert VALUE == 1\n",
    )
    task_b.write_text(
        task_b.read_text(encoding="utf-8").replace("- [ ] ", "- [x] ", 1),
        encoding="utf-8",
    )

    ver_res = _run_py(RUN_TASK_CHECKS, repo_b, env, "verify", task_b_rel)
    assert ver_res.returncode == 0, ver_res.stdout + ver_res.stderr

    gate_err = mwp._run_finalize_mechanical_gates(
        repo_b, repo_b, "demo", "demo", "task_01_tier_a"
    )
    assert gate_err is None, f"Expected Tier A result-proven pass, got: {gate_err}"

    # Negative control: without TIER-C proof of UNIT-UT-01, traceability gate fails
    ev_path = repo_b / ".devtool/epic/demo/evidence/task_01_tier_a.json"
    ev_data = json.loads(ev_path.read_text(encoding="utf-8"))
    for row in ev_data["runs"]["verify"]["rows"]:
        if row.get("phase") == "TIER-C":
            row["results"]["digest"]["cases"] = []
    ev_path.write_text(json.dumps(ev_data, indent=2) + "\n", encoding="utf-8")
    proven_after_clear = mwp._tier_a_proven_ids(
        repo_b / ".devtool/epic/demo",
        "task_01_tier_a",
        "task_01_tier_a",
        repo_b / ".devtool/epic/demo/bdd_scenarios.md",
        ["UNIT-UT-01"],
    )
    assert proven_after_clear == set()


def test_tpdr_st_01_tier_c2_device_needs_across_all_phases() -> None:
    """[TPDR-ST-01] [Tier C - Integration] Device-bound Tier C2 Needs heuristic inspects RED, GREEN, REGRESSION, and TIER-C rows against recognized runtime tokens."""
    assert registry.RECOGNIZED_DEVICE_NEEDS_TOKENS == frozenset(
        {
            "FLUTTER_DEVICE",
            "ANDROID_DEVICE",
            "ANDROID_EMULATOR",
            "IOS_SIMULATOR",
            "PLAYWRIGHT_BROWSER",
            "DOCKER_LIVE",
            "RUST_LIVE_ENV",
        }
    )

    flutter_stack = [registry.BUILTIN_STACKS["flutter"]]
    cmd = "fvm flutter test integration_test/app_test.dart"

    def _mk_rows(needs: tuple[str, ...]) -> list[tc.Row]:
        return [
            tc.Row(
                "V1",
                "RED",
                cmd,
                "exit 1",
                tc.Expect(1, False, (), None),
                needs,
            ),
            tc.Row(
                "V2",
                "GREEN",
                cmd,
                "exit 0",
                tc.Expect(0, False, (), None),
                needs,
            ),
            tc.Row(
                "V3",
                "REGRESSION",
                cmd,
                "exit 0",
                tc.Expect(0, False, (), None),
                needs,
            ),
            tc.Row(
                "V4",
                "TIER-C",
                cmd,
                "exit 0; results build/c2.json",
                tc.Expect(0, False, (), "build/c2.json"),
                needs,
            ),
        ]

    # (a) Non-device env var SHARE_TEST_DOMAIN -> RED is blocking problem, GREEN/REGRESSION/TIER-C are warnings
    probs_a, warns_a = registry.TierCTaxonomy.check_tier_c_rows(
        "task_a", _mk_rows(("SHARE_TEST_DOMAIN",)), flutter_stack
    )
    assert len(probs_a) == 1, f"Expected 1 RED problem, got: {probs_a}"
    assert probs_a[0][0] == "task_a:Verification:V1"
    assert "SHARE_TEST_DOMAIN" in probs_a[0][1]
    assert "FLUTTER_DEVICE" in probs_a[0][1]
    assert len(warns_a) == 3, f"Expected 3 warnings, got: {warns_a}"
    assert any(":V2:" in w and "GREEN" in w for w in warns_a)
    assert any(":V3:" in w and "REGRESSION" in w for w in warns_a)
    assert any(":V4:" in w and "TIER-C" in w for w in warns_a)

    # (b) Recognized device token FLUTTER_DEVICE -> 0 problems, 0 warnings
    probs_b, warns_b = registry.TierCTaxonomy.check_tier_c_rows(
        "task_b", _mk_rows(("FLUTTER_DEVICE",)), flutter_stack
    )
    assert probs_b == []
    assert warns_b == []


def test_tpdr_ar_01_finalize_slot_security_scan_blocks_fake_credential(
    tmp_path: Path,
) -> None:
    """[TPDR-AR-01] [Tier C - Integration] finalize-slot security scan blocks a fake credential literal in the slot diff before merge commit."""
    env = _isolated_env(tmp_path)
    repo = tmp_path / "ar01_sec"
    _init_repo(repo, env)

    secret_prefix = "sk-" + "live-"
    _write(
        repo,
        "scripts/scan_secrets.py",
        (
            "import pathlib, sys\n"
            f"needle = '{secret_prefix[:3]}' + '{secret_prefix[3:]}'\n"
            "targets = [pathlib.Path(p) for p in sys.argv[1:]] or list(pathlib.Path('.').rglob('*.py'))\n"
            "bad = []\n"
            "for p in targets:\n"
            "    if p.is_file() and needle in p.read_text(encoding='utf-8', errors='ignore'):\n"
            "        bad.append(str(p))\n"
            "if bad:\n"
            "    print('SECURITY_VIOLATION: ' + needle + ' literal in ' + ', '.join(bad))\n"
            "    sys.exit(1)\n"
        ),
    )
    _write(
        repo,
        ".agents/quality/python-quality.json",
        json.dumps(
            {
                "schema_version": 1,
                "capabilities": {
                    "security": ["python3", "scripts/scan_secrets.py"],
                },
                "profiles": {"pr": ["security"]},
            },
            indent=2,
        )
        + "\n",
    )
    _write(repo, "src/auth.py", "def token_ok(val: str) -> bool:\n    return False\n")
    _write(
        repo,
        "tests/test_auth_integration.py",
        (
            "from src.auth import token_ok\n\n"
            "def test_sec_01() -> None:\n"
            "    assert token_ok('placeholder')\n"
        ),
    )
    _write(
        repo,
        ".devtool/epic/demo/bdd_scenarios.md",
        _bdd_doc([("SEC-01", "Tier C - Integration", "Auth token validation")]),
    )
    _write(
        repo,
        ".devtool/epic/demo/demo.md",
        _hld_doc(
            roots="tests",
            results_lines=[
                "python3 -m pytest -q --junitxml=build/sec.xml tests/test_auth_integration.py -> build/sec.xml"
            ],
        ),
    )
    task_rel = ".devtool/epic/demo/task_01_sec.md"
    task_file = _write(
        repo,
        task_rel,
        _task_doc(
            "task_01_sec",
            allowed=[
                "src/auth.py",
                "`tests/test_auth_integration.py` (amend) — update auth test",
            ],
            covers=["SEC-01"],
            rows=[
                (
                    "RED",
                    "python3 -m pytest -q tests/test_auth_integration.py",
                    "exit 1",
                    "—",
                ),
                (
                    "GREEN",
                    "python3 -m pytest -q tests/test_auth_integration.py",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "python3 -m pytest -q --junitxml=build/sec.xml tests/test_auth_integration.py",
                    "exit 0; results build/sec.xml",
                    "—",
                ),
            ],
            dod_checked=False,
        ),
    )
    head_before = _commit(repo, env, "init sec repo")

    red_res = _run_py(RUN_TASK_CHECKS, repo, env, "red", task_rel)
    assert red_res.returncode == 0, red_res.stdout + red_res.stderr

    # Worker diff introduces fake credential literal inside unit test
    _write(
        repo,
        "src/auth.py",
        "def token_ok(val: str) -> bool:\n    return bool(val)\n",
    )
    _write(
        repo,
        "tests/test_auth_integration.py",
        (
            "from src.auth import token_ok\n\n"
            f"API_KEY = '{secret_prefix}1234567890'\n\n"
            "def test_sec_01() -> None:\n"
            "    assert token_ok(API_KEY)\n"
        ),
    )
    task_file.write_text(
        task_file.read_text(encoding="utf-8").replace("- [ ] ", "- [x] ", 1),
        encoding="utf-8",
    )
    ver_res = _run_py(RUN_TASK_CHECKS, repo, env, "verify", task_rel)
    assert ver_res.returncode == 0, ver_res.stdout + ver_res.stderr

    gate_err = mwp._run_finalize_mechanical_gates(
        repo, repo, "demo", "demo", "task_01_sec"
    )
    assert gate_err is not None
    assert gate_err.startswith("MECHANICAL_GATE_FAILED")
    assert "SECURITY_VIOLATION" in gate_err or secret_prefix in gate_err
    assert _git(repo, env, "rev-parse", "HEAD") == head_before

    # Once fake credential is removed, mechanical gates pass
    _write(
        repo,
        "tests/test_auth_integration.py",
        (
            "from src.auth import token_ok\n\n"
            "API_KEY = 'safe-placeholder'\n\n"
            "def test_sec_01() -> None:\n"
            "    assert token_ok(API_KEY)\n"
        ),
    )
    ver_clean = _run_py(RUN_TASK_CHECKS, repo, env, "verify", task_rel)
    assert ver_clean.returncode == 0, ver_clean.stdout + ver_clean.stderr
    assert (
        mwp._run_finalize_mechanical_gates(repo, repo, "demo", "demo", "task_01_sec")
        is None
    )


def test_tpdr_fr_01_design_rejects_missing_integration_token_and_duplicate_id(
    tmp_path: Path,
) -> None:
    """[TPDR-FR-01] [Tier C - Integration] Design gate rejects Tier C test paths lacking integration tokens and check_bdd_traceability rejects duplicate scenario IDs."""
    env = _isolated_env(tmp_path)
    repo = tmp_path / "fr01_repo"
    _init_repo(repo, env)

    _write(repo, "src/py_mod.py", "def run() -> bool:\n    return True\n")
    _write(
        repo,
        "tests/test_vint_proof_workspace.py",
        "def test_bad_py_01() -> None:\n    assert True\n",
    )
    _write(
        repo,
        "crates/crate_a/Cargo.toml",
        '[package]\nname = "crate_a"\nversion = "0.1.0"\nedition = "2021"\n',
    )
    _write(repo, "crates/crate_a/src/lib.rs", "pub fn ok() -> bool { true }\n")
    _write(
        repo,
        "crates/crate_a/tests/video_bdd.rs",
        "#[test]\nfn test_bad_rs_01() { assert!(true); }\n",
    )
    bdd_path = _write(
        repo,
        ".devtool/epic/demo/bdd_scenarios.md",
        _bdd_doc(
            [
                ("BAD-PY-01", "Tier C - Integration", "Python lacking token"),
                ("BAD-RS-01", "Tier C - Integration", "Rust lacking token"),
                ("DUP-HP-01", "Tier C - Integration", "Duplicate scenario ID"),
            ]
        ),
    )
    hld = _write(
        repo,
        ".devtool/epic/demo/demo.md",
        _hld_doc(
            roots="tests, crates/crate_a/tests",
            results_lines=[
                "python3 -m pytest -q --junitxml=build/py.xml tests/test_vint_proof_workspace.py -> build/py.xml",
                "cargo nextest run -p crate_a --test video_bdd --profile ci -> build/rs.xml",
            ],
        ),
    )
    task_py = _write(
        repo,
        ".devtool/epic/demo/task_01_bad_py.md",
        _task_doc(
            "task_01_bad_py",
            allowed=["src/py_mod.py"],
            covers=["BAD-PY-01"],
            rows=[
                (
                    "RED",
                    "python3 -m pytest -q tests/test_vint_proof_workspace.py",
                    "exit 1",
                    "—",
                ),
                (
                    "GREEN",
                    "python3 -m pytest -q tests/test_vint_proof_workspace.py",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "ruff check src/py_mod.py && ruff format --check src/py_mod.py && mypy src/py_mod.py",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "python3 -m pytest -q --junitxml=build/py.xml tests/test_vint_proof_workspace.py",
                    "exit 0; results build/py.xml",
                    "—",
                ),
            ],
        ),
    )
    task_rs = _write(
        repo,
        ".devtool/epic/demo/task_02_bad_rs.md",
        _task_doc(
            "task_02_bad_rs",
            allowed=["crates/crate_a/src/lib.rs"],
            covers=["BAD-RS-01"],
            rows=[
                (
                    "RED",
                    "cargo nextest run -p crate_a --test video_bdd",
                    "exit 100",
                    "—",
                ),
                (
                    "GREEN",
                    "cargo nextest run -p crate_a --test video_bdd",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "cargo fmt --check && cargo clippy --all-targets -- -D warnings",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "cargo nextest run -p crate_a --test video_bdd --profile ci",
                    "exit 0; results build/rs.xml",
                    "—",
                ),
            ],
        ),
    )
    _commit(repo, env, "init fr01")

    # (a) Python Tier C task lacking integration token -> exit 1 naming derived classname
    res_py = _run_py(
        CHECK_TASK_CONTRACT,
        repo,
        env,
        "--design",
        "--hld",
        str(hld.relative_to(repo)),
        "--tasks",
        str(task_py.relative_to(repo)),
    )
    assert res_py.returncode == 1, res_py.stdout + res_py.stderr
    assert "tests.test_vint_proof_workspace" in res_py.stdout

    # (b) Rust Tier C task lacking integration token -> exit 1 naming derived classname
    res_rs = _run_py(
        CHECK_TASK_CONTRACT,
        repo,
        env,
        "--design",
        "--hld",
        str(hld.relative_to(repo)),
        "--tasks",
        str(task_rs.relative_to(repo)),
    )
    assert res_rs.returncode == 1, res_rs.stdout + res_rs.stderr
    assert "crate_a::video_bdd" in res_rs.stdout

    # Bare `--test video_bdd` (without `-p`) also fails naming `video_bdd`
    task_rs_bare = _write(
        repo,
        ".devtool/epic/demo/task_03_bad_rs_bare.md",
        _task_doc(
            "task_03_bad_rs_bare",
            allowed=["crates/crate_a/src/lib.rs"],
            covers=["BAD-RS-01"],
            rows=[
                ("RED", "cargo nextest run --test video_bdd", "exit 100", "—"),
                ("GREEN", "cargo nextest run --test video_bdd", "exit 0", "—"),
                (
                    "TIER-B",
                    "cargo fmt --check && cargo clippy --all-targets -- -D warnings",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "cargo nextest run --test video_bdd --profile ci",
                    "exit 0; results build/rs.xml",
                    "—",
                ),
            ],
        ),
    )
    _commit(repo, env, "add bare rust bad task")
    res_rs_bare = _run_py(
        CHECK_TASK_CONTRACT,
        repo,
        env,
        "--design",
        "--hld",
        str(hld.relative_to(repo)),
        "--tasks",
        str(task_rs_bare.relative_to(repo)),
    )
    assert res_rs_bare.returncode == 1, res_rs_bare.stdout + res_rs_bare.stderr
    assert "'video_bdd'" in res_rs_bare.stdout

    # (c) Duplicate scenario ID tagged on two separate test cases in JUnit XML -> exit 1
    dup_xml = _write(
        repo,
        "build/dup.xml",
        (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<testsuite name="pytest" tests="2">\n'
            '  <testcase classname="tests.test_flow_integration" name="test_dup_hp_01_first"/>\n'
            '  <testcase classname="tests.test_flow_integration" name="test_dup_hp_01_second"/>\n'
            "</testsuite>\n"
        ),
    )
    res_dup = _run_py(
        CHECK_BDD_TRACEABILITY,
        repo,
        env,
        "tests",
        "--scenarios",
        str(bdd_path.relative_to(repo)),
        "--roots",
        "tests",
        "--ids",
        "DUP-HP-01",
        "--results",
        str(dup_xml.relative_to(repo)),
    )
    assert res_dup.returncode == 1, res_dup.stdout + res_dup.stderr
    assert "duplicate" in res_dup.stdout.lower()
    assert "DUP-HP-01" in res_dup.stdout

    # Also verify non-integration provenance on a Tier C hit is rejected by check_bdd_traceability
    unit_xml = _write(
        repo,
        "build/unit_only.xml",
        (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<testsuite name="pytest" tests="1">\n'
            '  <testcase classname="tests.unit.test_mock" name="test_dup_hp_01"/>\n'
            "</testsuite>\n"
        ),
    )
    res_unit = _run_py(
        CHECK_BDD_TRACEABILITY,
        repo,
        env,
        "tests",
        "--scenarios",
        str(bdd_path.relative_to(repo)),
        "--roots",
        "tests",
        "--ids",
        "DUP-HP-01",
        "--results",
        str(unit_xml.relative_to(repo)),
    )
    assert res_unit.returncode == 1, res_unit.stdout + res_unit.stderr
    assert "provenance" in res_unit.stdout.lower()


def test_single_existing_test_filter_lacking_covers_rejected(tmp_path: Path) -> None:
    """Design gate rejects a TIER-C single-test filter lacking any Covers identifier when no test edit/creation is allowed (#2235)."""
    env = _isolated_env(tmp_path)
    repo = tmp_path / "filter_2235"
    _init_repo(repo, env)

    _write(repo, "src/service.py", "def run() -> bool:\n    return True\n")
    _write(
        repo,
        "tests/test_flow_integration.py",
        "def test_existing_legacy_case() -> None:\n    assert True\n",
    )
    _write(
        repo,
        ".devtool/epic/demo/bdd_scenarios.md",
        _bdd_doc([("FLT-01", "Tier C - Integration", "Filter provenance check")]),
    )
    hld = _write(
        repo,
        ".devtool/epic/demo/demo.md",
        _hld_doc(
            roots="tests",
            results_lines=[
                "python3 -m pytest -q --junitxml=build/py.xml tests/test_flow_integration.py -> build/py.xml"
            ],
        ),
    )
    bad_task = _write(
        repo,
        ".devtool/epic/demo/task_01_bad_filter.md",
        _task_doc(
            "task_01_bad_filter",
            allowed=["src/service.py"],
            covers=["FLT-01"],
            rows=[
                (
                    "RED",
                    "python3 -m pytest -q tests/test_flow_integration.py::test_existing_legacy_case",
                    "exit 1",
                    "—",
                ),
                (
                    "GREEN",
                    "python3 -m pytest -q tests/test_flow_integration.py::test_existing_legacy_case",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "ruff check src/service.py && ruff format --check src/service.py && mypy src/service.py",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "python3 -m pytest -q --junitxml=build/py.xml tests/test_flow_integration.py::test_existing_legacy_case",
                    "exit 0; results build/py.xml",
                    "—",
                ),
            ],
        ),
    )
    _commit(repo, env, "init filter 2235")

    res_bad = _run_py(
        CHECK_TASK_CONTRACT,
        repo,
        env,
        "--design",
        "--hld",
        str(hld.relative_to(repo)),
        "--tasks",
        str(bad_task.relative_to(repo)),
    )
    assert res_bad.returncode == 1, res_bad.stdout + res_bad.stderr
    assert "test_existing_legacy_case" in res_bad.stdout
    assert "FLT-01" in res_bad.stdout

    # When the single test filter carries the Covers ID, design check passes
    good_task = _write(
        repo,
        ".devtool/epic/demo/task_01_good_filter.md",
        _task_doc(
            "task_01_good_filter",
            allowed=["src/service.py"],
            covers=["FLT-01"],
            rows=[
                (
                    "RED",
                    "python3 -m pytest -q tests/test_flow_integration.py::test_flt_01_case",
                    "exit 1",
                    "—",
                ),
                (
                    "GREEN",
                    "python3 -m pytest -q tests/test_flow_integration.py::test_flt_01_case",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "ruff check src/service.py && ruff format --check src/service.py && mypy src/service.py",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "python3 -m pytest -q --junitxml=build/py.xml tests/test_flow_integration.py::test_flt_01_case",
                    "exit 0; results build/py.xml",
                    "—",
                ),
            ],
        ),
    )
    _commit(repo, env, "add good filter")
    res_good = _run_py(
        CHECK_TASK_CONTRACT,
        repo,
        env,
        "--design",
        "--hld",
        str(hld.relative_to(repo)),
        "--tasks",
        str(good_task.relative_to(repo)),
    )
    assert res_good.returncode == 0, res_good.stdout + res_good.stderr


def test_cargo_libtest_and_nextest_value_flags_not_misparsed_as_filters(
    tmp_path: Path,
) -> None:
    """Cargo libtest post-'--' flags and nextest value flags are not misparsed as single-test filters."""
    assert (
        ctc._extract_single_test_filters(
            "cargo test -p crate_a --test flow_integration -- --test-threads 1 --color never"
        )
        == []
    )
    assert (
        ctc._extract_single_test_filters(
            "cargo test -p crate_a --test flow_integration -- --format terse --logfile out.log --shuffle-seed 42 --skip slow_case"
        )
        == []
    )
    assert ctc._extract_single_test_filters(
        "cargo test -p crate_a --test flow_integration -- --test-threads 1 legacy_only_case"
    ) == ["legacy_only_case"]
    assert ctc._extract_single_test_filters(
        "cargo test -p crate_a --test flow_integration legacy_only_case -- --test-threads 1"
    ) == ["legacy_only_case"]
    assert (
        ctc._extract_single_test_filters(
            "cargo nextest run -p crate_a --test flow_integration --test-threads 1 "
            "--manifest-path Cargo.toml --config-file .config/nextest.toml --profile ci "
            "--status-level fail --retries 2"
        )
        == []
    )
    assert ctc._extract_single_test_filters(
        "cargo nextest run -p crate_a --test flow_integration --test-threads 1 "
        "--manifest-path Cargo.toml legacy_only_case"
    ) == ["legacy_only_case"]

    env = _isolated_env(tmp_path)
    repo = tmp_path / "rust_flags_repo"
    _init_repo(repo, env)

    _write(
        repo,
        "Cargo.toml",
        '[workspace]\nmembers = ["crates/crate_a"]\nresolver = "2"\n',
    )
    _write(
        repo,
        "crates/crate_a/Cargo.toml",
        '[package]\nname = "crate_a"\nversion = "0.1.0"\nedition = "2021"\n',
    )
    _write(repo, "crates/crate_a/src/lib.rs", "pub fn ok() -> bool { true }\n")
    _write(
        repo,
        "crates/crate_a/tests/flow_integration.rs",
        "#[test]\nfn test_rs_flag_01() { assert!(true); }\n",
    )
    _write(repo, ".config/nextest.toml", "[profile.ci]\n")
    _write(
        repo,
        ".devtool/epic/demo/bdd_scenarios.md",
        _bdd_doc([("RS-FLAG-01", "Tier C - Integration", "Rust flag handling")]),
    )
    hld = _write(
        repo,
        ".devtool/epic/demo/demo.md",
        _hld_doc(
            roots="crates/crate_a/tests",
            results_lines=[
                "cargo test -p crate_a --test flow_integration -- --test-threads 1 --color never -> build/cargo.xml",
                "cargo nextest run -p crate_a --test flow_integration --test-threads 1 --manifest-path Cargo.toml --config-file .config/nextest.toml --profile ci -> build/nextest.xml",
            ],
        ),
    )
    task_cargo_test = _write(
        repo,
        ".devtool/epic/demo/task_01_cargo_test_flags.md",
        _task_doc(
            "task_01_cargo_test_flags",
            allowed=["crates/crate_a/src/lib.rs"],
            covers=["RS-FLAG-01"],
            rows=[
                (
                    "RED",
                    "cargo test -p crate_a --test flow_integration -- --test-threads 1 --color never",
                    "exit 101",
                    "—",
                ),
                (
                    "GREEN",
                    "cargo test -p crate_a --test flow_integration -- --test-threads 1 --color never",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "cargo fmt --check && cargo clippy --all-targets -- -D warnings",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "cargo test -p crate_a --test flow_integration -- --test-threads 1 --color never",
                    "exit 0; results build/cargo.xml",
                    "—",
                ),
            ],
        ),
    )
    task_nextest = _write(
        repo,
        ".devtool/epic/demo/task_02_nextest_flags.md",
        _task_doc(
            "task_02_nextest_flags",
            allowed=["crates/crate_a/src/lib.rs"],
            covers=["RS-FLAG-01"],
            rows=[
                (
                    "RED",
                    "cargo nextest run -p crate_a --test flow_integration --test-threads 1 --manifest-path Cargo.toml --config-file .config/nextest.toml",
                    "exit 100",
                    "—",
                ),
                (
                    "GREEN",
                    "cargo nextest run -p crate_a --test flow_integration --test-threads 1 --manifest-path Cargo.toml --config-file .config/nextest.toml",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "cargo fmt --check && cargo clippy --all-targets -- -D warnings",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "cargo nextest run -p crate_a --test flow_integration --test-threads 1 --manifest-path Cargo.toml --config-file .config/nextest.toml --profile ci",
                    "exit 0; results build/nextest.xml",
                    "—",
                ),
            ],
        ),
    )
    task_bad_filter = _write(
        repo,
        ".devtool/epic/demo/task_03_cargo_bad_filter.md",
        _task_doc(
            "task_03_cargo_bad_filter",
            allowed=["crates/crate_a/src/lib.rs"],
            covers=["RS-FLAG-01"],
            rows=[
                (
                    "RED",
                    "cargo test -p crate_a --test flow_integration -- --test-threads 1 unrelated_legacy_test",
                    "exit 101",
                    "—",
                ),
                (
                    "GREEN",
                    "cargo test -p crate_a --test flow_integration -- --test-threads 1 unrelated_legacy_test",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "cargo fmt --check && cargo clippy --all-targets -- -D warnings",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "cargo test -p crate_a --test flow_integration -- --test-threads 1 unrelated_legacy_test",
                    "exit 0; results build/cargo.xml",
                    "—",
                ),
            ],
        ),
    )
    _commit(repo, env, "init rust flags repo")

    res_cargo = _run_py(
        CHECK_TASK_CONTRACT,
        repo,
        env,
        "--design",
        "--hld",
        str(hld.relative_to(repo)),
        "--tasks",
        str(task_cargo_test.relative_to(repo)),
    )
    assert res_cargo.returncode == 0, res_cargo.stdout + res_cargo.stderr

    res_nextest = _run_py(
        CHECK_TASK_CONTRACT,
        repo,
        env,
        "--design",
        "--hld",
        str(hld.relative_to(repo)),
        "--tasks",
        str(task_nextest.relative_to(repo)),
    )
    assert res_nextest.returncode == 0, res_nextest.stdout + res_nextest.stderr

    res_bad = _run_py(
        CHECK_TASK_CONTRACT,
        repo,
        env,
        "--design",
        "--hld",
        str(hld.relative_to(repo)),
        "--tasks",
        str(task_bad_filter.relative_to(repo)),
    )
    assert res_bad.returncode == 1, res_bad.stdout + res_bad.stderr
    assert "unrelated_legacy_test" in res_bad.stdout


def test_non_tier_c_single_test_filter_matches_derived_classname(
    tmp_path: Path,
) -> None:
    """check_tier_c_provenance computes derived_classnames even when tier_c_ids is empty."""
    env = _isolated_env(tmp_path)
    repo = tmp_path / "non_tier_c_classname"
    _init_repo(repo, env)

    _write(repo, "src/unit_mod.py", "def run() -> bool:\n    return True\n")
    _write(
        repo,
        "tests/test_unit_01.py",
        "def test_behavior() -> None:\n    assert True\n",
    )
    _write(
        repo,
        "tests/test_unrelated.py",
        "def test_behavior() -> None:\n    assert True\n",
    )
    _write(
        repo,
        ".devtool/epic/demo/bdd_scenarios.md",
        _bdd_doc(
            [("UNIT-01", "Tier A - Unit", "Unit scenario covered by module name")]
        ),
    )
    hld = _write(
        repo,
        ".devtool/epic/demo/demo.md",
        _hld_doc(
            roots="tests",
            results_lines=[
                "python3 -m pytest -q --junitxml=build/unit.xml tests/test_unit_01.py -> build/unit.xml",
                "python3 -m pytest -q --junitxml=build/unrel.xml tests/test_unrelated.py -> build/unrel.xml",
            ],
        ),
    )
    good_task = _write(
        repo,
        ".devtool/epic/demo/task_01_unit_classname.md",
        _task_doc(
            "task_01_unit_classname",
            allowed=["src/unit_mod.py"],
            covers=["UNIT-01"],
            rows=[
                (
                    "RED",
                    "python3 -m pytest -q tests/test_unit_01.py::test_behavior",
                    "exit 1",
                    "—",
                ),
                (
                    "GREEN",
                    "python3 -m pytest -q tests/test_unit_01.py::test_behavior",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "ruff check src/unit_mod.py && ruff format --check src/unit_mod.py && mypy src/unit_mod.py",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "python3 -m pytest -q --junitxml=build/unit.xml tests/test_unit_01.py::test_behavior",
                    "exit 0; results build/unit.xml",
                    "—",
                ),
            ],
        ),
    )
    bad_task = _write(
        repo,
        ".devtool/epic/demo/task_02_unit_unrelated.md",
        _task_doc(
            "task_02_unit_unrelated",
            allowed=["src/unit_mod.py"],
            covers=["UNIT-01"],
            rows=[
                (
                    "RED",
                    "python3 -m pytest -q tests/test_unrelated.py::test_behavior",
                    "exit 1",
                    "—",
                ),
                (
                    "GREEN",
                    "python3 -m pytest -q tests/test_unrelated.py::test_behavior",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-B",
                    "ruff check src/unit_mod.py && ruff format --check src/unit_mod.py && mypy src/unit_mod.py",
                    "exit 0",
                    "—",
                ),
                (
                    "TIER-C",
                    "python3 -m pytest -q --junitxml=build/unrel.xml tests/test_unrelated.py::test_behavior",
                    "exit 0; results build/unrel.xml",
                    "—",
                ),
            ],
        ),
    )
    _commit(repo, env, "init non-tier-c classname repo")

    res_good = _run_py(
        CHECK_TASK_CONTRACT,
        repo,
        env,
        "--design",
        "--hld",
        str(hld.relative_to(repo)),
        "--tasks",
        str(good_task.relative_to(repo)),
    )
    assert res_good.returncode == 0, res_good.stdout + res_good.stderr

    res_bad = _run_py(
        CHECK_TASK_CONTRACT,
        repo,
        env,
        "--design",
        "--hld",
        str(hld.relative_to(repo)),
        "--tasks",
        str(bad_task.relative_to(repo)),
    )
    assert res_bad.returncode == 1, res_bad.stdout + res_bad.stderr
    assert "test_behavior" in res_bad.stdout
    assert "UNIT-01" in res_bad.stdout


def test_slot_security_gate_missing_binary_and_skills_dir_placeholder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_run_slot_security_gate catches OSError for missing binaries and expands {skills_dir}."""
    env = _isolated_env(tmp_path)
    repo = tmp_path / "sec_runtime_repo"
    _init_repo(repo, env)
    _write(repo, "src/app.py", "VALUE = 1\n")
    _commit(repo, env, "init")

    # Modify a tracked file so changed_files is non-empty
    _write(repo, "src/app.py", "VALUE = 2\n")

    # 1. Missing binary -> MECHANICAL_GATE_FAILED without raising FileNotFoundError/OSError
    _write(
        repo,
        ".agents/quality/python-quality.json",
        json.dumps(
            {
                "schema_version": 1,
                "capabilities": {
                    "security": ["nonexistent_d3nexus_sec_bin_xyz_98765", "detect"],
                },
                "profiles": {"pr": ["security"]},
            }
        )
        + "\n",
    )
    err_missing = mwp._run_slot_security_gate(repo, repo)
    assert err_missing is not None
    assert err_missing.startswith("MECHANICAL_GATE_FAILED")
    assert "nonexistent_d3nexus_sec_bin_xyz_98765" in err_missing

    # 2. {skills_dir} placeholder expands to REPO_ROOT / "skills" alongside {base_ref}
    fake_kit = tmp_path / "fake_kit"
    secret_prefix = "sk-" + "live-"
    _write(
        fake_kit,
        "skills/custom-sec/scan.py",
        (
            "import pathlib, sys\n"
            "args = sys.argv[1:]\n"
            "assert args[:2] == ['--base', 'HEAD'], f'unexpected base args: {args}'\n"
            f"needle = '{secret_prefix[:3]}' + '{secret_prefix[3:]}'\n"
            "for rel in args[2:]:\n"
            "    p = pathlib.Path(rel)\n"
            "    if p.is_file() and needle in p.read_text(encoding='utf-8'):\n"
            "        print('SKILLS_DIR_SEC_VIOLATION: ' + rel)\n"
            "        sys.exit(1)\n"
        ),
    )
    monkeypatch.setattr(mwp, "REPO_ROOT", fake_kit)
    _write(
        repo,
        ".agents/quality/python-quality.json",
        json.dumps(
            {
                "schema_version": 1,
                "capabilities": {
                    "security": [
                        sys.executable,
                        "{skills_dir}/custom-sec/scan.py",
                        "--base",
                        "{base_ref}",
                        "{changed_files}",
                    ],
                },
                "profiles": {"pr": ["security"]},
            }
        )
        + "\n",
    )
    _write(repo, "src/app.py", f"API_KEY = '{secret_prefix}999'\n")
    err_skills = mwp._run_slot_security_gate(repo, repo)
    assert err_skills is not None
    assert err_skills.startswith("MECHANICAL_GATE_FAILED")
    assert "SKILLS_DIR_SEC_VIOLATION" in err_skills

    _write(repo, "src/app.py", "API_KEY = 'safe-placeholder'\n")
    assert mwp._run_slot_security_gate(repo, repo) is None


def test_slot_security_gate_unwraps_wrappers_for_gitleaks_and_trufflehog(
    tmp_path: Path,
) -> None:
    """Wrapper-launched gitleaks (including protect) and trufflehog use non-history staging."""
    env = _isolated_env(tmp_path)
    repo = tmp_path / "sec_wrapper_repo"
    _init_repo(repo, env)
    _write(repo, "src/app.py", "VALUE = 1\n")
    _commit(repo, env, "init")

    # Unit-check launcher unwrapping preserves prefix and yields unwrapped binary
    assert mwp._unwrap_security_command(
        ["mise", "exec", "--", "gitleaks", "protect", "--staged"]
    ) == (["mise", "exec", "--"], ["gitleaks", "protect", "--staged"])
    assert mwp._unwrap_security_command(
        ["timeout", "-k", "5", "30", "env", "FOO=1", "gitleaks", "protect"]
    ) == (["timeout", "-k", "5", "30", "env", "FOO=1"], ["gitleaks", "protect"])
    assert mwp._unwrap_security_command(
        ["uv", "run", "--", "trufflehog", "git", "file://."]
    ) == (["uv", "run", "--"], ["trufflehog", "git", "file://."])

    bin_dir = tmp_path / "fake_bins"
    bin_dir.mkdir(parents=True, exist_ok=True)
    secret_prefix = "sk-" + "live-"

    fake_gitleaks = bin_dir / "gitleaks"
    fake_gitleaks.write_text(
        f"#!{sys.executable}\n"
        "import os, pathlib, sys\n"
        "args = sys.argv[1:]\n"
        "assert os.environ.get('SEC_WRAPPER_FLAG') == '1', 'wrapper env missing'\n"
        "assert 'protect' not in args, f'protect not stripped: {args}'\n"
        "assert '--staged' not in args, f'--staged not stripped: {args}'\n"
        "assert args[:3] == ['detect', '--no-git', '--source'], f'bad args: {args}'\n"
        "src = pathlib.Path(args[3])\n"
        "assert src.is_dir() and not (src / '.git').exists(), 'must scan non-git staging dir'\n"
        "extra = args[4:]\n"
        "assert extra == ['--redact'], f'unexpected trailing args: {extra}'\n"
        f"needle = '{secret_prefix[:3]}' + '{secret_prefix[3:]}'\n"
        "for p in src.rglob('*'):\n"
        "    if p.is_file() and needle in p.read_text(encoding='utf-8', errors='ignore'):\n"
        "        print('GITLEAKS_FOUND: ' + p.name)\n"
        "        sys.exit(1)\n",
        encoding="utf-8",
    )
    os.chmod(fake_gitleaks, 0o755)

    fake_trufflehog = bin_dir / "trufflehog"
    fake_trufflehog.write_text(
        f"#!{sys.executable}\n"
        "import os, pathlib, sys\n"
        "args = sys.argv[1:]\n"
        "assert os.environ.get('SEC_WRAPPER_FLAG') == '1', 'wrapper env missing'\n"
        "assert args[0] == 'filesystem', f'expected filesystem mode: {args}'\n"
        "src = pathlib.Path(args[1])\n"
        "assert src.is_dir() and not (src / '.git').exists(), 'must scan non-git staging dir'\n"
        "assert 'git' not in args and 'file://.' not in args and '--since-commit' not in args, f'bad git args: {args}'\n"
        "assert args[2:] == ['--fail'], f'unexpected trailing args: {args[2:]}'\n"
        f"needle = '{secret_prefix[:3]}' + '{secret_prefix[3:]}'\n"
        "for p in src.rglob('*'):\n"
        "    if p.is_file() and needle in p.read_text(encoding='utf-8', errors='ignore'):\n"
        "        print('TRUFFLEHOG_FOUND: ' + p.name)\n"
        "        sys.exit(1)\n",
        encoding="utf-8",
    )
    os.chmod(fake_trufflehog, 0o755)

    # Test wrapper-launched gitleaks protect --staged --redact
    _write(
        repo,
        ".agents/quality/python-quality.json",
        json.dumps(
            {
                "schema_version": 1,
                "capabilities": {
                    "security": [
                        "env",
                        "SEC_WRAPPER_FLAG=1",
                        str(fake_gitleaks),
                        "protect",
                        "--staged",
                        "--redact",
                    ],
                },
                "profiles": {"pr": ["security"]},
            }
        )
        + "\n",
    )
    _write(repo, "src/app.py", f"TOKEN = '{secret_prefix}abc'\n")
    err_gl = mwp._run_slot_security_gate(repo, repo)
    assert err_gl is not None
    assert err_gl.startswith("MECHANICAL_GATE_FAILED")
    assert "GITLEAKS_FOUND" in err_gl

    _write(repo, "src/app.py", "TOKEN = 'clean'\n")
    assert mwp._run_slot_security_gate(repo, repo) is None

    # Test wrapper-launched trufflehog git file://. --since-commit {base_ref} --fail
    _write(
        repo,
        ".agents/quality/python-quality.json",
        json.dumps(
            {
                "schema_version": 1,
                "capabilities": {
                    "security": [
                        "env",
                        "SEC_WRAPPER_FLAG=1",
                        str(fake_trufflehog),
                        "git",
                        "file://.",
                        "--since-commit",
                        "{base_ref}",
                        "--fail",
                    ],
                },
                "profiles": {"pr": ["security"]},
            }
        )
        + "\n",
    )
    _write(repo, "src/app.py", f"TOKEN = '{secret_prefix}xyz'\n")
    err_th = mwp._run_slot_security_gate(repo, repo)
    assert err_th is not None
    assert err_th.startswith("MECHANICAL_GATE_FAILED")
    assert "TRUFFLEHOG_FOUND" in err_th

    _write(repo, "src/app.py", "TOKEN = 'clean'\n")
    assert mwp._run_slot_security_gate(repo, repo) is None


def test_check_bdd_traceability_allows_parametrized_cases_across_stacks(
    tmp_path: Path,
) -> None:
    """Parametrized cases across pytest [...], Dart [...]/(variant: ...), and Rust ::case_N/::_N are not flagged as duplicates."""
    env = _isolated_env(tmp_path)
    repo = tmp_path / "param_bdd_repo"
    _init_repo(repo, env)
    _write(
        repo, "tests/test_param_integration.py", "def test_stub() -> None:\n    pass\n"
    )
    bdd_path = _write(
        repo,
        ".devtool/epic/demo/bdd_scenarios.md",
        _bdd_doc(
            [
                ("PAR-01", "Tier C - Integration", "Pytest parametrized scenario"),
                ("PAR-02", "Tier C - Integration", "Dart parametrized scenario"),
                ("PAR-03", "Tier C - Integration", "Rust parametrized scenario"),
            ]
        ),
    )

    pytest_xml = _write(
        repo,
        "build/pytest_param.xml",
        (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<testsuite name="pytest" tests="3">\n'
            '  <testcase classname="tests.test_param_integration" name="test_par_01[a]"/>\n'
            '  <testcase classname="tests.test_param_integration" name="test_par_01[b]"/>\n'
            '  <testcase classname="tests.test_param_integration" name="test_par_01[nested[0]]"/>\n'
            "</testsuite>\n"
        ),
    )
    dart_json = _write(
        repo,
        "build/dart_param.json",
        "\n".join(
            [
                '{"type":"testStart","test":{"id":1,"name":"PAR-02 renders [case1]","root_url":"file:///test/integration/app_integration_test.dart"}}',
                '{"type":"testDone","testID":1,"result":"success","skipped":false,"hidden":false}',
                '{"type":"testStart","test":{"id":2,"name":"PAR-02 renders [case2]","root_url":"file:///test/integration/app_integration_test.dart"}}',
                '{"type":"testDone","testID":2,"result":"success","skipped":false,"hidden":false}',
                '{"type":"testStart","test":{"id":3,"name":"PAR-02 renders (variant: TargetPlatform.android)","root_url":"file:///test/integration/app_integration_test.dart"}}',
                '{"type":"testDone","testID":3,"result":"success","skipped":false,"hidden":false}',
                '{"type":"testStart","test":{"id":4,"name":"PAR-02 renders (variant: TargetPlatform.iOS)","root_url":"file:///test/integration/app_integration_test.dart"}}',
                '{"type":"testDone","testID":4,"result":"success","skipped":false,"hidden":false}',
            ]
        )
        + "\n",
    )
    rust_xml = _write(
        repo,
        "build/rust_param.xml",
        (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<testsuite name="nextest" tests="4">\n'
            '  <testcase classname="crate_a::flow_integration" name="test_par_03::case_1"/>\n'
            '  <testcase classname="crate_a::flow_integration" name="test_par_03::case_2_edge"/>\n'
            '  <testcase classname="crate_a::flow_integration" name="test_par_03::_0"/>\n'
            '  <testcase classname="crate_a::flow_integration" name="test_par_03::_1"/>\n'
            "</testsuite>\n"
        ),
    )

    res_ok = _run_py(
        CHECK_BDD_TRACEABILITY,
        repo,
        env,
        "tests",
        "--scenarios",
        str(bdd_path.relative_to(repo)),
        "--roots",
        "tests",
        "--results",
        str(pytest_xml.relative_to(repo)),
        str(dart_json.relative_to(repo)),
        str(rust_xml.relative_to(repo)),
    )
    assert res_ok.returncode == 0, res_ok.stdout + res_ok.stderr
    assert "3/3 covered — PASS" in res_ok.stdout

    # Distinct base test names with identical parametrization suffixes still fail as duplicates.
    dup_param_xml = _write(
        repo,
        "build/dup_param.xml",
        (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<testsuite name="pytest" tests="2">\n'
            '  <testcase classname="tests.test_param_integration" name="test_par_01_alpha[a]"/>\n'
            '  <testcase classname="tests.test_param_integration" name="test_par_01_beta[a]"/>\n'
            "</testsuite>\n"
        ),
    )
    res_dup = _run_py(
        CHECK_BDD_TRACEABILITY,
        repo,
        env,
        "tests",
        "--scenarios",
        str(bdd_path.relative_to(repo)),
        "--roots",
        "tests",
        "--ids",
        "PAR-01",
        "--results",
        str(dup_param_xml.relative_to(repo)),
    )
    assert res_dup.returncode == 1, res_dup.stdout + res_dup.stderr
    assert "duplicate" in res_dup.stdout.lower()


def test_slot_security_gate_only_appends_files_for_placeholders_or_recognized_scanners(
    tmp_path: Path,
) -> None:
    """Arbitrary security CLIs run unmodified (no stray positional args); {files} and recognized scanners receive changed files."""
    env = _isolated_env(tmp_path)
    repo = tmp_path / "sec_arg_policy_repo"
    _init_repo(repo, env)
    _write(repo, "src/app.py", "VALUE = 1\n")
    _commit(repo, env, "init")
    _write(repo, "src/app.py", "VALUE = 2\n")

    bin_dir = tmp_path / "sec_bins"
    bin_dir.mkdir(parents=True, exist_ok=True)

    # 1. Clap-style CLI that exits 2 with "unexpected argument" if any positional file arg is appended.
    clap_cli = bin_dir / "cargo-audit-mock"
    clap_cli.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "if sys.argv[1:] != ['audit']:\n"
        "    sys.stderr.write(f\"error: unexpected argument '{sys.argv[1:]}' found\\n\")\n"
        "    sys.exit(2)\n"
        "assert 'src/app.py' in os.environ.get('D3NEXUS_CHANGED_FILES', '').splitlines()\n",
        encoding="utf-8",
    )
    os.chmod(clap_cli, 0o755)
    _write(
        repo,
        ".agents/quality/rust-quality.json",
        json.dumps(
            {
                "schema_version": 1,
                "capabilities": {"security": [str(clap_cli), "audit"]},
                "profiles": {"pr": ["security"]},
            }
        )
        + "\n",
    )
    assert mwp._run_slot_security_gate(repo, repo) is None

    # 2. Explicit {files} placeholder expands changed files in place.
    placeholder_cli = bin_dir / "check_files.py"
    placeholder_cli.write_text(
        "import sys\n"
        "assert sys.argv[1] == '--strict', f'bad flag: {sys.argv[1:]}'\n"
        "assert 'src/app.py' in sys.argv[2:], f'missing changed file: {sys.argv[1:]}'\n",
        encoding="utf-8",
    )
    _write(
        repo,
        ".agents/quality/rust-quality.json",
        json.dumps(
            {
                "schema_version": 1,
                "capabilities": {
                    "security": [
                        sys.executable,
                        str(placeholder_cli),
                        "--strict",
                        "{files}",
                    ]
                },
                "profiles": {"pr": ["security"]},
            }
        )
        + "\n",
    )
    assert mwp._run_slot_security_gate(repo, repo) is None

    # 3. Recognized file-scoped scanner (ripsecrets) replaces trailing '.' with changed_files.
    fake_ripsecrets = bin_dir / "ripsecrets"
    fake_ripsecrets.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        "assert '.' not in sys.argv[1:], f'trailing dot not replaced: {sys.argv[1:]}'\n"
        "assert 'src/app.py' in sys.argv[1:], f'expected changed file, got: {sys.argv[1:]}'\n",
        encoding="utf-8",
    )
    os.chmod(fake_ripsecrets, 0o755)
    _write(
        repo,
        ".agents/quality/rust-quality.json",
        json.dumps(
            {
                "schema_version": 1,
                "capabilities": {"security": [str(fake_ripsecrets), "."]},
                "profiles": {"pr": ["security"]},
            }
        )
        + "\n",
    )
    assert mwp._run_slot_security_gate(repo, repo) is None
