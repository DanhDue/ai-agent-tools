"""Integration tests for Rust negative-proof measurement report accuracy and anonymization.

Covers BDD scenarios VLH-HP-03 and VLH-AR-02:
- `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` states exact
  withheld-input, empty-list `revert_compiling`, and timeout `null` exit semantics, carries a
  dated erratum note, and anonymizes the measured repository header.
- `.devtool/epic/verification_integrity/rust_proof_measurement.md` anonymizes the measured
  repository header.
- Both Markdown documents pass `check_document.py`.
- `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json` remains git-clean
  and parses with the historical run-of-record values intact.
- Runtime semantics in `prove_epic_tests.py` match the documented `[]` and timeout `null` rules.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = (
    REPO_ROOT
    / "docs"
    / "reports"
    / "2026-12-13-verification-integrity-rust-proof-measurement.md"
)
RUN_OF_RECORD_PATH = (
    REPO_ROOT
    / ".devtool"
    / "epic"
    / "verification_integrity"
    / "rust_proof_measurement.md"
)
EVIDENCE_REL = ".devtool/epic/verification_integrity/evidence/rust_proof_measure.json"
EVIDENCE_PATH = REPO_ROOT / EVIDENCE_REL
CHECK_DOCUMENT_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)
PROVE_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "prove_epic_tests.py"
)

ANONYMIZED_REPO_LINE = "- **Measured repository**: a private Rust workspace"
OLD_REPO_NAME = "D3Nexus (a private Rust workspace)"
EXPECTED_ERRATUM = (
    "*Erratum (2026-12-16): Anonymized the measured repository header and corrected "
    "the prose descriptions of input-value disclosure and `[]` / timeout-`null` field "
    "semantics below; all measured numbers and the run-of-record evidence JSON remain "
    "unchanged.*"
)
EXPECTED_INPUT_DISCLOSURE = (
    "Three inputs, set by Role 1.0, select what is measured; the report withholds the "
    "repository path (`VINT_RUST_REPO`) while stating the test command "
    "(`VINT_RUST_TEST_CMD`) and the merge base resolved from `VINT_RUST_BASE`:"
)
OLD_INPUT_DISCLOSURE = "the report names them and never gives their values:"
EXPECTED_KEYS_INTRO = (
    "Its keys are the following; when no revert run happened, scalar fields of the "
    "revert run (`revert_exit`, `revert_seconds`) are `null` while `revert_compiling` "
    "is an empty list `[]`, and `control_exit` or `revert_exit` is also `null` when "
    "its run timed out."
)
OLD_KEYS_INTRO = "a field that belongs to a run that did not happen is `null`."
EXPECTED_CONTROL_EXIT_ROW = (
    "| `control_exit` | Exit code of the control run; `null` when the control run "
    "timed out. |"
)
EXPECTED_REVERT_EXIT_ROW = (
    "| `revert_exit` | Exit code of the revert run; `null` when no revert run was "
    "made or when the revert run timed out. |"
)
EXPECTED_REVERT_COMPILING_ROW = (
    "| `revert_compiling` | The same for the revert run; `[]` when no revert run "
    "was made. |"
)


def _clean_git_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _run_check_document(*paths: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CHECK_DOCUMENT_SCRIPT), *(str(p) for p in paths)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _load_prove_epic_tests() -> ModuleType:
    spec = importlib.util.spec_from_file_location("vlh_prove_epic_tests", PROVE_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_vlh_hp_03_rust_proof_measurement_reports_state_exact_facts_and_anonymize_workspace() -> (
    None
):
    """[VLH-HP-03] [Tier C - Integration] Rust proof measurement reports state exact empty-list, null-timeout, and withheld-path facts with anonymized workspace metadata."""
    # Assert on docs/reports/... first so Gate 4 negative-proof revert observes FAILED on main.
    report_text = REPORT_PATH.read_text(encoding="utf-8")
    report_lines = report_text.splitlines()

    assert ANONYMIZED_REPO_LINE in report_lines
    assert OLD_REPO_NAME not in report_text
    assert EXPECTED_ERRATUM in report_lines
    assert EXPECTED_INPUT_DISCLOSURE in report_text
    assert OLD_INPUT_DISCLOSURE not in report_text
    assert EXPECTED_KEYS_INTRO in report_text
    assert OLD_KEYS_INTRO not in report_text
    assert EXPECTED_CONTROL_EXIT_ROW in report_lines
    assert EXPECTED_REVERT_EXIT_ROW in report_lines
    assert EXPECTED_REVERT_COMPILING_ROW in report_lines

    run_of_record_text = RUN_OF_RECORD_PATH.read_text(encoding="utf-8")
    run_of_record_lines = run_of_record_text.splitlines()
    assert ANONYMIZED_REPO_LINE in run_of_record_lines
    assert OLD_REPO_NAME not in run_of_record_text

    doc_check = _run_check_document(REPORT_PATH, RUN_OF_RECORD_PATH)
    assert doc_check.returncode == 0, (
        f"check_document.py failed (exit {doc_check.returncode}):\n"
        f"stdout:\n{doc_check.stdout}\nstderr:\n{doc_check.stderr}"
    )


def test_vlh_ar_02_rust_proof_evidence_json_untouched_and_reports_pass_check_document() -> (
    None
):
    """[VLH-AR-02] [Tier C - Integration] Rust proof measurement evidence JSON remains untouched while measurement Markdown files pass check_document.py."""
    git_status = subprocess.run(
        ["git", "status", "--porcelain", "--", EVIDENCE_REL],
        cwd=REPO_ROOT,
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert git_status.returncode == 0, git_status.stderr
    assert git_status.stdout.strip() == "", (
        f"{EVIDENCE_REL} must remain untouched; got git status:\n{git_status.stdout}"
    )

    payload = json.loads(EVIDENCE_PATH.read_text(encoding="utf-8"))
    assert payload["schema"] == 1
    assert payload["status"] == "PROVEN"
    assert payload["revert_set_size"] == 103
    assert payload["control_exit"] == 0
    assert payload["revert_exit"] == 101
    assert payload["revert_compiling"] == ["learning-domain"]
    assert payload["worktree_removed"] is True

    doc_check = _run_check_document(REPORT_PATH, RUN_OF_RECORD_PATH)
    assert doc_check.returncode == 0, (
        f"check_document.py failed (exit {doc_check.returncode}):\n"
        f"stdout:\n{doc_check.stdout}\nstderr:\n{doc_check.stderr}"
    )


def test_prove_epic_tests_runtime_semantics_match_report_prose() -> None:
    """Cross-check that prove_epic_tests.py emits [] for missing revert_compiling and null for timeouts."""
    prove_mod = _load_prove_epic_tests()

    assert prove_mod._compiling(None) == []

    unit = prove_mod.ProofUnit(
        task="adhoc",
        row="C1",
        command="cargo test -p demo --lib sample",
        needs=(),
        expect_text="exit non-zero",
        exempt_reason=None,
    )
    timed_out_control = prove_mod.RunResult(exit_code=None, output="", seconds=800.0)
    control_timeout_row = prove_mod._row_record(
        unit,
        timed_out_control,
        None,
        timeout=800,
        unsplittable=(),
        probe_failures={},
    )
    assert control_timeout_row["status"] == "BLOCKED"
    assert control_timeout_row["control_exit"] is None
    assert control_timeout_row["revert_exit"] is None
    assert control_timeout_row["revert_seconds"] is None

    passing_control = prove_mod.RunResult(
        exit_code=0,
        output="test result: ok. 1 passed; 0 failed; 0 ignored;",
        seconds=1.25,
    )
    timed_out_revert = prove_mod.RunResult(exit_code=None, output="", seconds=800.0)
    revert_timeout_row = prove_mod._row_record(
        unit,
        passing_control,
        timed_out_revert,
        timeout=800,
        unsplittable=(),
        probe_failures={},
    )
    assert revert_timeout_row["status"] == "BLOCKED"
    assert revert_timeout_row["control_exit"] == 0
    assert revert_timeout_row["revert_exit"] is None
