"""Tier C integration tests for Task 05: verify.sh scheduling/load-gate hardening,
spawns_full_suite pytest guards, C2b skill/reference docs, and Section 55 registration.

Covers BDD scenarios:
- QGCCH-HP-07: scripts/verify.sh schedules CDP and host-gate suites in TIMING_SENSITIVE_SUITES, scrubs outer D3NEXUS_HOST_* overrides, and logs start load
- QGCCH-EC-06: scripts/verify.sh --host-load-gate exits 75 without caching when overloaded and bypasses automatically under nested VERIFY_SH_ACTIVE=1 or held heavy slot
- QGCCH-ST-04: pytest spawns_full_suite marker deselects full-suite-spawning acceptance tests without editing test_token_throttling_acceptance.py and guards live OHK full-suite runs with a heavy slot
- QGCCH-AR-03: Updated quality, coverage, verifier, designer, and parallel-dispatch skill/reference docs codify all C2b contracts and pass check_document.py
- QGCCH-AR-04: scripts/verify.sh isolates Section 55 at the tail of SUITES with all 5 QGCCH integration suites and passes --static-only
"""

from __future__ import annotations

import ast
import fcntl
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFY_SH_PATH = REPO_ROOT / "scripts" / "verify.sh"
CONFTEST_PATH = REPO_ROOT / "tests" / "conftest.py"
OHK_TEST_PATH = REPO_ROOT / "tests" / "test_ohk_docs_and_acceptance.py"
CEHM_TEST_PATH = REPO_ROOT / "tests" / "test_cehm_e2e_cdp.py"
CHECK_DOCUMENT_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)

C2B_DOC_FILES: tuple[str, ...] = (
    "skills/quality_check/SKILL.md",
    "skills/quality_check/references/gate4-speed-guide.md",
    "skills/quality_check/references/executive-report-format.md",
    "skills/python-quality-check/SKILL.md",
    "skills/dev-implementation/references/gate4-semantic-integrity.md",
    "skills/dev-designer/references/design-risk-sections.md",
    "skills/dispatching-parallel-agents/SKILL.md",
)

SECTION_55_EXPECTED_SUITES: tuple[tuple[str, bool], ...] = (
    ("tests/test_qgcch_cache_and_contract_provenance_integration.py", False),
    ("tests/test_qgcch_coverage_and_executive_report_integration.py", False),
    ("tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py", False),
    ("tests/test_qgcch_polyglot_runner_integration.py", False),
    ("tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py", True),
)


def _load_module(name: str, file_path: Path) -> Any:
    """Dynamically load a Python module from disk."""
    spec = importlib.util.spec_from_file_location(name, file_path)
    assert spec is not None and spec.loader is not None, (
        f"Could not load module from {file_path}"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _parse_verify_suites(verify_text: str) -> list[tuple[str, str, str, int, bool]]:
    """Parse the SUITES list literal embedded in scripts/verify.sh."""
    match = re.search(
        r"^SUITES\s*=\s*(\[.*?\n\])",
        verify_text,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert match is not None, "Could not locate SUITES = [...] in scripts/verify.sh"
    parsed = ast.literal_eval(match.group(1))
    assert isinstance(parsed, list)
    return [
        (str(item[0]), str(item[1]), str(item[2]), int(item[3]), bool(item[4]))
        for item in parsed
    ]


def _parse_timing_sensitive_suites(verify_text: str) -> set[str]:
    """Parse the TIMING_SENSITIVE_SUITES frozenset literal embedded in scripts/verify.sh."""
    match = re.search(
        r"^TIMING_SENSITIVE_SUITES\s*=\s*frozenset\(\s*(\{.*?\})\s*\)",
        verify_text,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert match is not None, (
        "Could not locate TIMING_SENSITIVE_SUITES = frozenset({...}) in scripts/verify.sh"
    )
    parsed = ast.literal_eval(match.group(1))
    assert isinstance(parsed, set)
    return {str(item) for item in parsed}


def _parse_frontmatter_keys(text: str) -> list[str]:
    """Extract top-level YAML frontmatter keys from a SKILL.md document."""
    match = re.match(r"^---\n(.*?)\n---\n", text, flags=re.DOTALL)
    assert match is not None, "Missing YAML frontmatter delimited by --- lines"
    return re.findall(r"^([A-Za-z_][\w-]*):", match.group(1), flags=re.MULTILINE)


def _git(cwd: Path, *args: str) -> str:
    """Execute git inside cwd with isolated global/system config."""
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, (
        f"git {' '.join(args)} failed: {proc.stderr or proc.stdout}"
    )
    return proc.stdout.strip()


def _create_synthetic_verify_kit(kit_dir: Path) -> Path:
    """Create a hermetic single-suite git repository using real scripts/verify.sh."""
    (kit_dir / "scripts").mkdir(parents=True, exist_ok=True)
    shutil.copy2(VERIFY_SH_PATH, kit_dir / "scripts" / "verify.sh")
    probe_suite = kit_dir / "scripts" / "test_lifecycle_signals.py"
    probe_suite.write_text(
        "import json\n"
        "import os\n"
        "import pathlib\n"
        "import unittest\n\n"
        "class SyntheticEnvProbe(unittest.TestCase):\n"
        "    def test_dump_env(self) -> None:\n"
        '        out = os.environ.get("SYNTHETIC_ENV_DUMP")\n'
        "        if out:\n"
        "            payload = {\n"
        '                "VERIFY_SH_ACTIVE": os.environ.get("VERIFY_SH_ACTIVE"),\n'
        '                "D3NEXUS_HOST_MEMORY_GATE": os.environ.get("D3NEXUS_HOST_MEMORY_GATE"),\n'
        '                "D3NEXUS_HOST_LOAD_MAX": os.environ.get("D3NEXUS_HOST_LOAD_MAX"),\n'
        '                "D3NEXUS_HOST_LOAD_WAIT": os.environ.get("D3NEXUS_HOST_LOAD_WAIT"),\n'
        '                "D3NEXUS_VERIFY_HOST_LOAD_MAX": os.environ.get("D3NEXUS_VERIFY_HOST_LOAD_MAX"),\n'
        '                "D3NEXUS_VERIFY_HOST_LOAD_WAIT": os.environ.get("D3NEXUS_VERIFY_HOST_LOAD_WAIT"),\n'
        "            }\n"
        '            pathlib.Path(out).write_text(json.dumps(payload), encoding="utf-8")\n'
        "        self.assertTrue(True)\n",
        encoding="utf-8",
    )
    _git(kit_dir, "init", "-q", "-b", "main")
    _git(kit_dir, "config", "user.email", "qgcch@example.com")
    _git(kit_dir, "config", "user.name", "QGCCH Test")
    _git(kit_dir, "add", "-A")
    _git(kit_dir, "commit", "-q", "-m", "Init synthetic verify kit")
    return kit_dir


def _clean_verify_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build a sanitized environment for synthetic scripts/verify.sh invocations."""
    env = dict(os.environ)
    for key in (
        "VERIFY_SH_ACTIVE",
        "D3NEXUS_HEAVY_SLOT_HELD_DIR",
        "D3NEXUS_VERIFY_KEEP_HOST_GATE",
        "D3NEXUS_HOST_MEMORY_GATE",
        "D3NEXUS_HOST_LOAD_MAX",
        "D3NEXUS_HOST_LOAD_WAIT",
        "D3NEXUS_VERIFY_HOST_LOAD_MAX",
        "D3NEXUS_VERIFY_HOST_LOAD_WAIT",
    ):
        env.pop(key, None)
    if extra:
        env.update(extra)
    return env


def test_qgcch_hp_07_verify_sh_timing_sensitive_suites_host_env_scrub_and_start_load(
    tmp_path: Path,
) -> None:
    """[QGCCH-HP-07] [Tier C - Integration] scripts/verify.sh schedules CDP and host-gate
    suites in TIMING_SENSITIVE_SUITES, scrubs outer D3NEXUS_HOST_* overrides, and logs start load.
    """
    verify_text = VERIFY_SH_PATH.read_text(encoding="utf-8")
    timing_suites = _parse_timing_sensitive_suites(verify_text)
    assert "tests/test_cehm_e2e_cdp.py" in timing_suites
    assert "tests/test_vlh_host_gate_and_contract_warn_integration.py" in timing_suites
    assert "tests/test_gfhs_fast_path_and_runner.py" in timing_suites
    assert "tests/test_phase3_watchdog_se12_and_c7.py" in timing_suites
    assert (
        "tests/test_erif_runner_isolation_and_preflight_integration.py" in timing_suites
    )
    assert "tests/test_check_tasks_kanban_and_telemetry_fixes.py" in timing_suites
    assert (
        verify_text.count('"tests/test_vlh_host_gate_and_contract_warn_integration.py"')
        == 1
    )

    cehm_text = CEHM_TEST_PATH.read_text(encoding="utf-8")
    assert "async function waitFor(cdp, expr, label, timeoutMs = 30000)" in cehm_text
    assert (
        "async function waitFor(cdp, expr, label, timeoutMs = 15000)" not in cehm_text
    )

    kit = _create_synthetic_verify_kit(tmp_path / "mini_kit")
    dump_normal = tmp_path / "env_normal.json"
    env_scrub = _clean_verify_env(
        {
            "D3NEXUS_HOST_MEMORY_GATE": "4",
            "D3NEXUS_HOST_LOAD_MAX": "0.01",
            "D3NEXUS_HOST_LOAD_WAIT": "1",
            "SYNTHETIC_ENV_DUMP": str(dump_normal),
        }
    )

    normal_proc = subprocess.run(
        ["bash", "scripts/verify.sh", "--suites-only", "--full"],
        cwd=kit,
        env=env_scrub,
        capture_output=True,
        text=True,
        check=False,
    )
    assert normal_proc.returncode == 0, normal_proc.stdout + normal_proc.stderr
    assert dump_normal.is_file(), "Synthetic suite did not execute and dump environment"
    captured = json.loads(dump_normal.read_text(encoding="utf-8"))
    assert captured["VERIFY_SH_ACTIVE"] == "1"
    assert captured["D3NEXUS_HOST_MEMORY_GATE"] is None
    assert captured["D3NEXUS_HOST_LOAD_MAX"] is None
    assert captured["D3NEXUS_HOST_LOAD_WAIT"] is None
    assert "Ran " in normal_proc.stdout
    assert "(start load " in normal_proc.stdout
    assert re.search(
        r"Ran 1 test suites in [0-9]+\.[0-9]{2}s across [0-9]+ workers \(start load (?:[0-9]+\.[0-9]{2}|n/a)/[0-9]+\)\.",
        normal_proc.stdout,
    ), normal_proc.stdout

    # Quiet mode preserves "  ok   == 11–16." and includes "(start load "
    dump_quiet = tmp_path / "env_quiet.json"
    env_quiet = _clean_verify_env(
        {
            "D3NEXUS_HOST_MEMORY_GATE": "4",
            "D3NEXUS_HOST_LOAD_MAX": "0.01",
            "SYNTHETIC_ENV_DUMP": str(dump_quiet),
        }
    )
    quiet_proc = subprocess.run(
        ["bash", "scripts/verify.sh", "--suites-only", "--full", "--quiet"],
        cwd=kit,
        env=env_quiet,
        capture_output=True,
        text=True,
        check=False,
    )
    assert quiet_proc.returncode == 0, quiet_proc.stdout + quiet_proc.stderr
    assert "  ok   == 11–16." in quiet_proc.stdout
    assert "(start load " in quiet_proc.stdout

    # Opt-in D3NEXUS_VERIFY_KEEP_HOST_GATE=1 preserves D3NEXUS_HOST_* into child suites
    dump_keep = tmp_path / "env_keep.json"
    env_keep = _clean_verify_env(
        {
            "D3NEXUS_VERIFY_KEEP_HOST_GATE": "1",
            "D3NEXUS_HOST_MEMORY_GATE": "4",
            "D3NEXUS_HOST_LOAD_MAX": "2.5",
            "SYNTHETIC_ENV_DUMP": str(dump_keep),
        }
    )
    keep_proc = subprocess.run(
        ["bash", "scripts/verify.sh", "--suites-only", "--full", "--quiet"],
        cwd=kit,
        env=env_keep,
        capture_output=True,
        text=True,
        check=False,
    )
    assert keep_proc.returncode == 0, keep_proc.stdout + keep_proc.stderr
    kept = json.loads(dump_keep.read_text(encoding="utf-8"))
    assert kept["D3NEXUS_HOST_MEMORY_GATE"] == "4"
    assert kept["D3NEXUS_HOST_LOAD_MAX"] == "2.5"


def test_qgcch_ec_06_verify_sh_host_load_gate_exit_75_and_nested_bypass(
    tmp_path: Path,
) -> None:
    """[QGCCH-EC-06] [Tier C - Integration] scripts/verify.sh --host-load-gate exits 75
    without caching when overloaded and bypasses automatically under nested VERIFY_SH_ACTIVE=1
    or held heavy slot.
    """
    kit = _create_synthetic_verify_kit(tmp_path / "gate_kit")
    cache_file = kit / ".git" / ".verify_tests_tree_cache"
    assert not cache_file.exists()

    # (a) Top-level outer invocation with tight threshold -> exit 75, BLOCKED: host_busy, no cache write
    dump_outer = tmp_path / "env_outer.json"
    env_outer = _clean_verify_env(
        {
            "D3NEXUS_VERIFY_HOST_LOAD_MAX": "0.01",
            "D3NEXUS_VERIFY_HOST_LOAD_WAIT": "0",
            "SYNTHETIC_ENV_DUMP": str(dump_outer),
        }
    )
    proc_outer = subprocess.run(
        ["bash", "scripts/verify.sh", "--suites-only", "--host-load-gate"],
        cwd=kit,
        env=env_outer,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_outer.returncode == 75, proc_outer.stdout + proc_outer.stderr
    assert "BLOCKED: host_busy" in proc_outer.stderr
    assert not cache_file.exists(), (
        "Blocked --host-load-gate run must not write .verify_tests_tree_cache"
    )
    assert not dump_outer.exists(), "Blocked --host-load-gate run must not run suites"

    # (b) Inherited VERIFY_SH_ACTIVE=1 -> bypasses load gate, unsets D3NEXUS_VERIFY_HOST_LOAD_* for children, exits 0
    dump_nested_active = tmp_path / "env_nested_active.json"
    env_nested_active = _clean_verify_env(
        {
            "VERIFY_SH_ACTIVE": "1",
            "D3NEXUS_VERIFY_HOST_LOAD_MAX": "0.01",
            "D3NEXUS_VERIFY_HOST_LOAD_WAIT": "0",
            "SYNTHETIC_ENV_DUMP": str(dump_nested_active),
        }
    )
    proc_active = subprocess.run(
        ["bash", "scripts/verify.sh", "--suites-only", "--full", "--host-load-gate"],
        cwd=kit,
        env=env_nested_active,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_active.returncode == 0, proc_active.stdout + proc_active.stderr
    active_env = json.loads(dump_nested_active.read_text(encoding="utf-8"))
    assert active_env["D3NEXUS_VERIFY_HOST_LOAD_MAX"] is None
    assert active_env["D3NEXUS_VERIFY_HOST_LOAD_WAIT"] is None

    # (c) Non-empty D3NEXUS_HEAVY_SLOT_HELD_DIR -> bypasses load gate, unsets D3NEXUS_VERIFY_HOST_LOAD_* for children, exits 0
    dump_nested_slot = tmp_path / "env_nested_slot.json"
    held_dir = tmp_path / "held_slot_dir"
    held_dir.mkdir(parents=True, exist_ok=True)
    env_nested_slot = _clean_verify_env(
        {
            "D3NEXUS_HEAVY_SLOT_HELD_DIR": str(held_dir),
            "D3NEXUS_VERIFY_HOST_LOAD_MAX": "0.01",
            "D3NEXUS_VERIFY_HOST_LOAD_WAIT": "0",
            "SYNTHETIC_ENV_DUMP": str(dump_nested_slot),
        }
    )
    proc_slot = subprocess.run(
        ["bash", "scripts/verify.sh", "--suites-only", "--full", "--host-load-gate"],
        cwd=kit,
        env=env_nested_slot,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_slot.returncode == 0, proc_slot.stdout + proc_slot.stderr
    slot_env = json.loads(dump_nested_slot.read_text(encoding="utf-8"))
    assert slot_env["D3NEXUS_VERIFY_HOST_LOAD_MAX"] is None
    assert slot_env["D3NEXUS_VERIFY_HOST_LOAD_WAIT"] is None


def test_qgcch_st_04_spawns_full_suite_marker_and_ohk_heavy_slot_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[QGCCH-ST-04] [Tier C - Integration] pytest spawns_full_suite marker deselects
    full-suite-spawning acceptance tests without editing test_token_throttling_acceptance.py
    and guards live OHK full-suite runs with a heavy slot.
    """
    conftest_mod = _load_module("qgcch_tests_conftest", CONFTEST_PATH)
    assert getattr(conftest_mod, "FULL_SUITE_SPAWNING_TESTS", None) == (
        "tests/test_ohk_docs_and_acceptance.py",
        "tests/test_token_throttling_acceptance.py",
    )

    verify_text = VERIFY_SH_PATH.read_text(encoding="utf-8")
    assert (
        'FULL_SUITE_SPAWNING_TESTS=("tests/test_ohk_docs_and_acceptance.py" '
        '"tests/test_token_throttling_acceptance.py")'
    ) in verify_text

    # Deselect spawns_full_suite across both modules
    deselect_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-m",
            "not spawns_full_suite",
            "tests/test_ohk_docs_and_acceptance.py",
            "tests/test_token_throttling_acceptance.py",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert deselect_proc.returncode == 0, deselect_proc.stdout + deselect_proc.stderr
    collected_lines = [
        ln.strip() for ln in deselect_proc.stdout.splitlines() if "::" in ln
    ]
    for spawning_name in (
        "test_ohk_ar_03_verify_sh_passes",
        "test_ohk_ar_03_integration",
        "test_tto_ec_06_verify_suite_registration",
        "test_tto_ec_06_integration",
    ):
        assert not any(spawning_name in ln for ln in collected_lines), (
            f"Expected {spawning_name} to be deselected by -m 'not spawns_full_suite': {collected_lines}"
        )
    assert any(
        "test_ohk_hp_06_skill_contracts_and_directives" in ln for ln in collected_lines
    )
    assert any("test_tto_hp_08_end_to_end_pipeline" in ln for ln in collected_lines)

    # Confirm -m spawns_full_suite selects the 4 full-suite-spawning acceptance tests
    select_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-m",
            "spawns_full_suite",
            "tests/test_ohk_docs_and_acceptance.py",
            "tests/test_token_throttling_acceptance.py",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert select_proc.returncode == 0, select_proc.stdout + select_proc.stderr
    selected_lines = [
        ln.strip() for ln in select_proc.stdout.splitlines() if "::" in ln
    ]
    for spawning_name in (
        "test_ohk_ar_03_verify_sh_passes",
        "test_ohk_ar_03_integration",
        "test_tto_ec_06_verify_suite_registration",
        "test_tto_ec_06_integration",
    ):
        assert any(spawning_name in ln for ln in selected_lines), (
            f"Expected {spawning_name} to be selected by -m 'spawns_full_suite': {selected_lines}"
        )

    # Strict sibling isolation: tests/test_token_throttling_acceptance.py has zero git diff
    diff_proc = subprocess.run(
        ["git", "diff", "--", "tests/test_token_throttling_acceptance.py"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert diff_proc.returncode == 0, diff_proc.stderr
    assert diff_proc.stdout == "", (
        f"Expected empty git diff on tests/test_token_throttling_acceptance.py:\n{diff_proc.stdout}"
    )

    # verify_sh_full_result() acquires heavy_quality_slot_1.lock and exports D3NEXUS_HEAVY_SLOT_HELD_DIR
    ohk_mod = _load_module("qgcch_ohk_acceptance", OHK_TEST_PATH)
    lock_dir = tmp_path / "heavy_locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("VERIFY_SH_ACTIVE", raising=False)
    monkeypatch.delenv("D3NEXUS_HEAVY_SLOT_HELD_DIR", raising=False)
    monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(lock_dir))
    monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "1")

    observed: dict[str, Any] = {}

    def _fake_subprocess_run(
        cmd: list[str], *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        del args
        slot_file = lock_dir / "heavy_quality_slot_1.lock"
        observed["cmd"] = list(cmd)
        observed["slot_exists"] = slot_file.is_file()
        observed["slot_metadata"] = (
            json.loads(slot_file.read_text(encoding="utf-8"))
            if slot_file.is_file()
            else None
        )
        observed["held_env"] = (kwargs.get("env") or {}).get(
            "D3NEXUS_HEAVY_SLOT_HELD_DIR"
        )
        with slot_file.open("a+", encoding="utf-8") as probe_fh:
            try:
                fcntl.flock(probe_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                observed["lock_was_held"] = False
                fcntl.flock(probe_fh.fileno(), fcntl.LOCK_UN)
            except BlockingIOError:
                observed["lock_was_held"] = True
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout="PASS — safe to publish\n", stderr=""
        )

    monkeypatch.setattr(ohk_mod.subprocess, "run", _fake_subprocess_run)
    fixture_fn = getattr(
        ohk_mod.verify_sh_full_result, "__wrapped__", ohk_mod.verify_sh_full_result
    )
    result = fixture_fn()

    assert result is not None and result.returncode == 0
    assert observed["cmd"] == ["bash", "scripts/verify.sh", "--full"]
    assert observed["slot_exists"] is True
    assert observed["lock_was_held"] is True
    assert observed["slot_metadata"]["provider_id"] == "pytest"
    assert observed["slot_metadata"]["capability"] == "verify_sh_full"
    assert observed["held_env"] == str(lock_dir.resolve())

    # Confirm the heavy slot lock is cleanly released after verify_sh_full_result() exits
    slot_file = lock_dir / "heavy_quality_slot_1.lock"
    with slot_file.open("a+", encoding="utf-8") as release_fh:
        fcntl.flock(release_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(release_fh.fileno(), fcntl.LOCK_UN)


def test_qgcch_ar_03_skill_and_reference_docs_codify_c2b_contracts_and_pass_lint() -> (
    None
):
    """[QGCCH-AR-03] [Tier C - Integration] Updated quality, coverage, verifier, designer,
    and parallel-dispatch skill/reference docs codify all C2b contracts and pass check_document.py.
    """
    texts = {
        rel: (REPO_ROOT / rel).read_text(encoding="utf-8") for rel in C2B_DOC_FILES
    }

    # Verify SKILL.md frontmatter purity across all touched skills
    for skill_rel in (
        "skills/quality_check/SKILL.md",
        "skills/python-quality-check/SKILL.md",
        "skills/dispatching-parallel-agents/SKILL.md",
    ):
        assert _parse_frontmatter_keys(texts[skill_rel]) == ["name", "description"], (
            f"{skill_rel} frontmatter keys must remain strictly ['name', 'description']"
        )

    # 1. skills/quality_check/SKILL.md
    qc_skill = texts["skills/quality_check/SKILL.md"]
    for token in (
        "--plan",
        "--no-cache",
        "--base-ref",
        "base_ref",
        "required_outputs",
        "--host-memory-gate",
        "--host-load-max",
        "host_low_swap_disk",
        "KIT_PROVENANCE_HINT",
        "BRANCH_HISTORY_HINT",
        "Check Details",
    ):
        assert token in qc_skill, (
            f"skills/quality_check/SKILL.md missing required C2b token {token!r}"
        )

    # 2. skills/quality_check/references/gate4-speed-guide.md
    speed_guide = texts["skills/quality_check/references/gate4-speed-guide.md"]
    for token in (
        "required_outputs",
        "--plan",
        "--no-cache",
        "--host-memory-gate",
        "--host-load-max",
        "host_low_swap_disk",
        "--host-load-gate",
        "D3NEXUS_VERIFY_HOST_LOAD_MAX",
    ):
        assert token in speed_guide, (
            f"skills/quality_check/references/gate4-speed-guide.md missing token {token!r}"
        )

    # 3. skills/quality_check/references/executive-report-format.md
    exec_report = texts["skills/quality_check/references/executive-report-format.md"]
    for token in (
        "## Check Details",
        "cache_hit",
        "NOT_APPLICABLE",
        "KIT_PROVENANCE_HINT",
    ):
        assert token in exec_report, (
            f"skills/quality_check/references/executive-report-format.md missing token {token!r}"
        )

    # 4. skills/python-quality-check/SKILL.md
    py_skill = texts["skills/python-quality-check/SKILL.md"]
    for token in (
        "--write-package-floors",
        "ROUND_FLOOR",
        "NOT_APPLICABLE",
        "check_diff_coverage.py",
        "pytest",
    ):
        assert token in py_skill, (
            f"skills/python-quality-check/SKILL.md missing required C2b token {token!r}"
        )
    assert "ratchet" in py_skill.lower(), (
        "skills/python-quality-check/SKILL.md must document unmasked ratchet verification"
    )

    # 5. skills/dev-implementation/references/gate4-semantic-integrity.md
    semantic_ref = texts[
        "skills/dev-implementation/references/gate4-semantic-integrity.md"
    ]
    for token in (
        "git log",
        "git diff",
        "<base_ref>...HEAD",
        "BRANCH_HISTORY_HINT",
        "unrelated",
        "pre-existing",
        "flaky",
        "host_low_swap_disk",
    ):
        assert token in semantic_ref, (
            f"skills/dev-implementation/references/gate4-semantic-integrity.md missing token {token!r}"
        )

    # 6. skills/dev-designer/references/design-risk-sections.md
    risk_ref = texts["skills/dev-designer/references/design-risk-sections.md"]
    for token in (
        ".devtool/state/",
        "quality_active.json",
        ".quality_active.lock",
        "*.lock",
        "*.tmp",
        ".tmp-*",
    ):
        assert token in risk_ref, (
            f"skills/dev-designer/references/design-risk-sections.md missing sentinel exclusion {token!r}"
        )

    # 7. skills/dispatching-parallel-agents/SKILL.md
    dispatch_skill = texts["skills/dispatching-parallel-agents/SKILL.md"]
    assert '-m "not spawns_full_suite"' in dispatch_skill, (
        'skills/dispatching-parallel-agents/SKILL.md must document -m "not spawns_full_suite"'
    )

    # Mechanical lint via check_document.py must report 0 findings across all 7 files
    lint_proc = subprocess.run(
        [sys.executable, str(CHECK_DOCUMENT_SCRIPT), *C2B_DOC_FILES],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert lint_proc.returncode == 0, lint_proc.stdout + lint_proc.stderr
    assert "0 findings" in lint_proc.stdout, lint_proc.stdout


def test_qgcch_ar_04_verify_sh_isolates_section_55_at_suites_tail_and_passes_static_only() -> (
    None
):
    """[QGCCH-AR-04] [Tier C - Integration] scripts/verify.sh isolates Section 55 at the
    tail of SUITES with all 5 QGCCH integration suites and passes --static-only.
    """
    verify_text = VERIFY_SH_PATH.read_text(encoding="utf-8")
    suites = _parse_verify_suites(verify_text)

    start = next((i for i, entry in enumerate(suites) if entry[0] == "55"), len(suites))
    end = start + len(SECTION_55_EXPECTED_SUITES)
    before, block, after = suites[:start], suites[start:end], suites[end:]

    assert all(sec != "55" for sec, *_ in before + after), (
        "Section 55 entries must form one contiguous block in SUITES"
    )
    assert all(int(sec) < 55 for sec, *_ in before) and all(
        int(sec) > 55 for sec, *_ in after
    ), "Section 55 block must follow earlier sections and precede later ones in SUITES"
    actual_block = [
        (sec, mode, path, doc_only) for sec, mode, path, _prio, doc_only in block
    ]
    expected_block = [
        ("55", "pytest", path, doc_only)
        for path, doc_only in SECTION_55_EXPECTED_SUITES
    ]
    assert actual_block == expected_block, (
        f"Expected Section 55 block {expected_block!r}, got {actual_block!r}"
    )

    for suite_rel, _doc_only in SECTION_55_EXPECTED_SUITES:
        assert (REPO_ROOT / suite_rel).is_file(), f"Missing QGCCH suite: {suite_rel}"

    static_proc = subprocess.run(
        ["bash", "scripts/verify.sh", "--static-only", "--quiet"],
        cwd=REPO_ROOT,
        env={**os.environ, "VERIFY_SH_ACTIVE": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert static_proc.returncode == 0, static_proc.stdout + static_proc.stderr
    assert "PASS — safe to publish" in static_proc.stdout
