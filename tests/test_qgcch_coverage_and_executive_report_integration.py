"""Tier C integration tests for Task 02: diff coverage NOT_APPLICABLE, Decimal ROUND_FLOOR, and Executive Report details."""

from __future__ import annotations

import decimal
import importlib.util
import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
CHECK_DIFF_SCRIPT = SCRIPTS_DIR / "check_diff_coverage.py"
AGGREGATE_SCRIPT = SCRIPTS_DIR / "aggregate_quality_results.py"
SHA = "a" * 40


def _load_script_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _isolated_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["D3NEXUS_HOST_LOAD_MAX"] = "0"
    env["D3NEXUS_HOST_MEMORY_GATE"] = "0"
    return env


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        env=_isolated_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


def _init_git_repo(repo: Path, branch: str = "main") -> None:
    _git(repo, "init", "-b", branch)
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")


def _run_diff_cov_cli(
    args: list[str], cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CHECK_DIFF_SCRIPT), *args],
        cwd=cwd or REPO_ROOT,
        env=_isolated_env(),
        capture_output=True,
        text=True,
        check=False,
    )


def _write_lcov_counts(path: Path, entries: list[tuple[str, int, int]]) -> None:
    lines: list[str] = ["TN:"]
    for sf, covered, total in entries:
        lines.append(f"SF:{sf}")
        for idx in range(1, total + 1):
            lines.append(f"DA:{idx},{1 if idx <= covered else 0}")
        lines.append(f"LF:{total}")
        lines.append(f"LH:{covered}")
        lines.append("end_of_record")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _make_check(
    check_id: str,
    status: str = "PASS",
    summary: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    val: dict[str, Any] = {
        "id": check_id,
        "category": "lint",
        "status": status,
        "source": "tool",
        "duration": 1.0,
        "summary": summary if summary is not None else f"Check {check_id} {status}",
        "evidence_refs": ["ev-1"],
    }
    val.update(extra)
    return val


def _make_provider_result(
    provider_id: str,
    status: str = "PASS",
    required: bool = True,
    checks: list[dict[str, Any]] | None = None,
    blockers: list[str] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "provider_id": provider_id,
        "contract_version": 1,
        "profile": "epic",
        "repository_sha": SHA,
        "status": status,
        "required": required,
        "checks": checks
        if checks is not None
        else [_make_check(f"{provider_id}-chk", status)],
        "coverage": {"lines": {"measured": 0.9, "threshold": 0.8}},
        "evidence": [
            {"id": "ev-1", "type": "command", "source": "tool", "location": "log.txt"}
        ],
        "started_head": SHA,
        "finished_head": SHA,
        "duration": 2.5,
        "blockers": blockers or [],
        "warnings": warnings or [],
    }


def test_qgcch_hp_03_zero_line_diff_coverage_returns_not_applicable_with_unmeasured_files(
    tmp_path: Path,
) -> None:
    """[QGCCH-HP-03] [Tier C - Integration] check_diff_coverage returns NOT_APPLICABLE with unmeasured_source_files when 0 executable lines match --source-ext instead of PASS 100.0%."""
    repo = tmp_path / "dart_repo"
    repo.mkdir()
    _init_git_repo(repo, branch="main")

    dart_file = repo / "lib" / "main.dart"
    dart_file.parent.mkdir(parents=True, exist_ok=True)
    dart_file.write_text(
        "\n".join(f"int f{i}() => {i};" for i in range(1, 11)) + "\n",
        encoding="utf-8",
    )
    py_helper = repo / "scripts" / "helper.py"
    py_helper.parent.mkdir(parents=True, exist_ok=True)
    py_helper.write_text("def helper() -> int:\n    return 1\n", encoding="utf-8")
    doc_file = repo / "docs" / "guide.md"
    doc_file.parent.mkdir(parents=True, exist_ok=True)
    doc_file.write_text("# Guide\n", encoding="utf-8")

    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial")

    _git(repo, "checkout", "-b", "feature")
    py_helper.write_text(
        "def helper() -> int:\n    value = 42\n    return value\n",
        encoding="utf-8",
    )
    doc_file.write_text("# Guide\n\nUpdated guide notes.\n", encoding="utf-8")
    _git(repo, "add", "scripts/helper.py", "docs/guide.md")
    _git(repo, "commit", "-m", "modify python helper and docs only")

    lcov_path = repo / "coverage" / "lcov.info"
    _write_lcov_counts(lcov_path, [("lib/main.dart", 10, 10)])

    base_args = [
        "coverage/lcov.info",
        "--diff-base",
        "main",
        "--source-ext",
        ".dart",
        "--min-diff-coverage",
        "90",
    ]

    # Diff-only JSON mode -> NOT_APPLICABLE, diff_coverage_pct=None, scope_unmodified, unmeasured_source_files
    diff_json_proc = _run_diff_cov_cli([*base_args, "--json"], cwd=repo)
    assert diff_json_proc.returncode == 0, diff_json_proc.stdout + diff_json_proc.stderr
    diff_payload: dict[str, Any] = json.loads(diff_json_proc.stdout)
    assert diff_payload["status"] == "NOT_APPLICABLE"
    assert diff_payload["diff_coverage_pct"] is None
    assert diff_payload["not_applicable_reason"]["code"] == "scope_unmodified"
    assert "scripts/helper.py" in diff_payload["unmeasured_source_files"]
    assert "docs/guide.md" not in diff_payload["unmeasured_source_files"]

    # Diff-only text mode -> starts with NOT_APPLICABLE: diff=n/a, never diff=100.0%
    diff_text_proc = _run_diff_cov_cli(base_args, cwd=repo)
    assert diff_text_proc.returncode == 0, diff_text_proc.stdout + diff_text_proc.stderr
    assert diff_text_proc.stdout.startswith("NOT_APPLICABLE: diff=n/a"), (
        diff_text_proc.stdout
    )
    assert "diff=100.0%" not in diff_text_proc.stdout
    assert "scripts/helper.py" in diff_text_proc.stdout

    # Combined --min-coverage 80 JSON mode -> PASS, coverage_pct=100.0, diff_coverage_pct=None
    comb_json_proc = _run_diff_cov_cli(
        [*base_args, "--min-coverage", "80", "--json"], cwd=repo
    )
    assert comb_json_proc.returncode == 0, comb_json_proc.stdout + comb_json_proc.stderr
    comb_payload: dict[str, Any] = json.loads(comb_json_proc.stdout)
    assert comb_payload["status"] == "PASS"
    assert comb_payload["coverage_pct"] == 100.0
    assert comb_payload["diff_coverage_pct"] is None
    assert "scripts/helper.py" in comb_payload["unmeasured_source_files"]

    # Combined --min-coverage 80 text mode -> PASS with diff=n/a
    comb_text_proc = _run_diff_cov_cli([*base_args, "--min-coverage", "80"], cwd=repo)
    assert comb_text_proc.returncode == 0, comb_text_proc.stdout + comb_text_proc.stderr
    assert comb_text_proc.stdout.startswith("PASS:"), comb_text_proc.stdout
    assert "diff=n/a" in comb_text_proc.stdout
    assert "diff=100.0%" not in comb_text_proc.stdout

    # Explicit --diff-files outside --source-ext also tracks unmeasured_source_files
    explicit_proc = _run_diff_cov_cli(
        [
            "coverage/lcov.info",
            "--diff-files",
            "scripts/helper.py",
            "--source-ext",
            ".dart",
            "--min-diff-coverage",
            "90",
            "--json",
        ],
        cwd=repo,
    )
    assert explicit_proc.returncode == 0, explicit_proc.stdout + explicit_proc.stderr
    explicit_payload = json.loads(explicit_proc.stdout)
    assert explicit_payload["status"] == "NOT_APPLICABLE"
    assert "scripts/helper.py" in explicit_payload["unmeasured_source_files"]


def test_qgcch_ec_02_exact_decimal_round_floor_boundaries_write_floors_and_two_decimal_breach(
    tmp_path: Path,
) -> None:
    """[QGCCH-EC-02] [Tier C - Integration] Exact Decimal ROUND_FLOOR preserves 0.29 and 0.57 IEEE-754 boundaries while truncating 89.02999999999999 and 1761/1978 to 89.02% and formatting 2-decimal breach diagnostics."""
    mod = _load_script_module("check_diff_coverage_ec02", CHECK_DIFF_SCRIPT)

    # Exact integer count truncation and IEEE-754 boundary preservation
    assert mod.truncate_pct_from_counts(0, 0) == 0.0
    assert mod.truncate_pct_from_counts(29, 100) == 29.0
    assert mod.truncate_pct_from_counts(57, 100) == 57.0
    assert mod.truncate_pct_from_counts(1761, 1978) == 89.02
    assert mod.truncate_pct("57.00") == 57.0
    assert mod.truncate_pct(Decimal("57.00")) == 57.0
    assert mod.truncate_pct(29) == 29.0
    assert mod.truncate_pct(89.02999999999999) == 89.02

    # Baseline scaling of IEEE-754 floats 0.29 and 0.57 must never drop to 28.99 or 56.99
    assert mod._normalize_threshold_decimal(0.29, "baseline") == Decimal("29.00")
    assert mod._normalize_threshold_decimal(0.57, "baseline") == Decimal("57.00")
    assert (
        mod._extract_floor_pct({"floor": 0.29, "baseline": 0.29}, "packages.b29")
        == 29.0
    )
    assert (
        mod._extract_floor_pct({"floor": 0.57, "baseline": 0.57}, "packages.b57")
        == 57.0
    )

    # Real LCOV coverage reports for (29, 100), (57, 100), and (1761, 1978)
    repo = tmp_path / "ratchet_repo"
    repo.mkdir()
    lcov_path = repo / "coverage" / "lcov.info"
    _write_lcov_counts(
        lcov_path,
        [
            ("packages/core/lib/engine.dart", 1761, 1978),
            ("packages/b29/lib/a.dart", 29, 100),
            ("packages/b57/lib/b.dart", 57, 100),
        ],
    )
    floors_out = repo / "floors.json"
    write_proc = _run_diff_cov_cli(
        [
            str(lcov_path),
            "--repo-root",
            str(repo),
            "--write-package-floors",
            str(floors_out),
        ],
        cwd=repo,
    )
    assert write_proc.returncode == 0, write_proc.stdout + write_proc.stderr
    assert floors_out.is_file()
    raw_floors_text = floors_out.read_text(encoding="utf-8")
    assert "0.8902" in raw_floors_text
    assert "0.8903" not in raw_floors_text
    assert "89.03" not in raw_floors_text
    assert "0.2899" not in raw_floors_text
    assert "0.5699" not in raw_floors_text

    floors_data = json.loads(raw_floors_text)
    assert floors_data["packages"]["packages/core"]["floor"] == 0.8902
    assert floors_data["packages"]["packages/b29"]["floor"] == 0.29
    assert floors_data["packages"]["packages/b57"]["floor"] == 0.57

    # Round-trip the generated floors.json back into --package-floors -> must PASS
    roundtrip_proc = _run_diff_cov_cli(
        [
            str(lcov_path),
            "--repo-root",
            str(repo),
            "--package-floors",
            str(floors_out),
        ],
        cwd=repo,
    )
    assert roundtrip_proc.returncode == 0, roundtrip_proc.stdout + roundtrip_proc.stderr

    # Evaluating (1761, 1978) against 0.8903 (89.03%) floor must FAIL with 2-decimal diagnostic
    core_only_lcov = repo / "coverage" / "core_only.info"
    _write_lcov_counts(core_only_lcov, [("packages/core/lib/engine.dart", 1761, 1978)])
    breach_proc = _run_diff_cov_cli(
        [
            str(core_only_lcov),
            "--repo-root",
            str(repo),
            "--min-coverage",
            "0.8903",
        ],
        cwd=repo,
    )
    assert breach_proc.returncode == 1, breach_proc.stdout
    assert "89.02%" in breach_proc.stdout
    assert "89.03%" in breach_proc.stdout
    assert "89.0% is below floor 89.0%" not in breach_proc.stdout

    # Also verify custom package floor breach formats at 2 decimals (89.02% vs 89.03%)
    pkg_floor_file = repo / "strict_floor.json"
    pkg_floor_file.write_text(
        json.dumps({"packages": {"core": {"floor": 0.8903}}}),
        encoding="utf-8",
    )
    pkg_breach_proc = _run_diff_cov_cli(
        [
            str(core_only_lcov),
            "--repo-root",
            str(repo),
            "--package-floors",
            str(pkg_floor_file),
        ],
        cwd=repo,
    )
    assert pkg_breach_proc.returncode == 1, pkg_breach_proc.stdout
    assert "89.02%" in pkg_breach_proc.stdout
    assert "89.03%" in pkg_breach_proc.stdout
    assert "89.0% is below floor 89.0%" not in pkg_breach_proc.stdout

    # Root-only LCOV --write-package-floors writes top-level group floor cleanly
    root_lcov = repo / "coverage" / "root_only.info"
    _write_lcov_counts(root_lcov, [("lib/engine.dart", 1761, 1978)])
    root_floors_out = repo / "root_floors.json"
    root_write_proc = _run_diff_cov_cli(
        [
            str(root_lcov),
            "--repo-root",
            str(repo),
            "--write-package-floors",
            str(root_floors_out),
        ],
        cwd=repo,
    )
    assert root_write_proc.returncode == 0, root_write_proc.stdout
    assert (
        json.loads(root_floors_out.read_text(encoding="utf-8"))["packages"]["lib"][
            "floor"
        ]
        == 0.8902
    )


def test_qgcch_ec_03_package_floors_rejects_rounded_up_floor_and_permits_lowered_floor(
    tmp_path: Path,
) -> None:
    """[QGCCH-EC-03] [Tier C - Integration] --package-floors rejects rounded-up floor exceeding truncated baseline while permitting intentionally lowered floors."""
    repo = tmp_path / "floors_repo"
    repo.mkdir()

    lcov_path = repo / "coverage" / "lcov.info"
    _write_lcov_counts(lcov_path, [("packages/core/lib/service.dart", 90, 100)])

    json_a = repo / "floors_a.json"
    json_a.write_text(
        json.dumps({"packages": {"core": {"floor": 0.8903, "baseline": 0.89026}}}),
        encoding="utf-8",
    )
    json_b = repo / "floors_b.json"
    json_b.write_text(
        json.dumps({"packages": {"core": {"floor": 0.8800, "baseline": 0.89026}}}),
        encoding="utf-8",
    )

    # JSON A: rounded-up floor 0.8903 > truncated baseline 0.8902 -> exit 2 BlockedError
    proc_a = _run_diff_cov_cli(
        [
            str(lcov_path),
            "--repo-root",
            str(repo),
            "--package-floors",
            str(json_a),
        ],
        cwd=repo,
    )
    assert proc_a.returncode == 2, proc_a.stdout + proc_a.stderr
    assert proc_a.stdout.startswith("BLOCKED:"), proc_a.stdout
    assert "exceeds truncated baseline (89.02%)" in proc_a.stdout
    assert "Traceback" not in proc_a.stdout
    assert "Traceback" not in proc_a.stderr

    # JSON B: intentionally lowered floor 0.8800 <= truncated baseline 0.8902 -> exit 0 PASS
    proc_b = _run_diff_cov_cli(
        [
            str(lcov_path),
            "--repo-root",
            str(repo),
            "--package-floors",
            str(json_b),
            "--json",
        ],
        cwd=repo,
    )
    assert proc_b.returncode == 0, proc_b.stdout + proc_b.stderr
    payload_b = json.loads(proc_b.stdout)
    assert payload_b["status"] == "PASS"
    assert len(payload_b["custom_floor_results"]) == 1
    assert payload_b["custom_floor_results"][0]["floor_pct"] == 88.0
    assert payload_b["custom_floor_results"][0]["passed"] is True

    # Confirm JSON B floor 88.00% is actively enforced when coverage drops below 88%
    low_lcov = repo / "coverage" / "low.info"
    _write_lcov_counts(low_lcov, [("packages/core/lib/service.dart", 87, 100)])
    proc_b_fail = _run_diff_cov_cli(
        [
            str(low_lcov),
            "--repo-root",
            str(repo),
            "--package-floors",
            str(json_b),
        ],
        cwd=repo,
    )
    assert proc_b_fail.returncode == 1
    assert "87.00%" in proc_b_fail.stdout
    assert "88.00%" in proc_b_fail.stdout

    # Also verify covered/total baseline counts reject floor > truncate(covered/total)
    json_counts = repo / "floors_counts.json"
    json_counts.write_text(
        json.dumps(
            {"packages": {"core": {"floor": 0.8903, "covered": 1761, "total": 1978}}}
        ),
        encoding="utf-8",
    )
    proc_counts = _run_diff_cov_cli(
        [
            str(lcov_path),
            "--repo-root",
            str(repo),
            "--package-floors",
            str(json_counts),
        ],
        cwd=repo,
    )
    assert proc_counts.returncode == 2
    assert "exceeds truncated baseline (89.02%)" in proc_counts.stdout


def test_qgcch_st_01_aggregate_quality_results_not_applicable_rollup_cache_hit_and_check_details() -> (
    None
):
    """[QGCCH-ST-01] [Tier C - Integration] aggregate_quality_results rolls up NOT_APPLICABLE providers deterministically and renders cache_hit counts plus ## Check Details."""
    agg = _load_script_module("aggregate_quality_results_st01", AGGREGATE_SCRIPT)

    # Fixture (1): required provider "py" with lint=PASS (cache_hit) and diff_cov=NOT_APPLICABLE
    p_py_mixed = _make_provider_result(
        "py",
        status="PASS",
        required=True,
        checks=[
            _make_check(
                "lint",
                status="PASS",
                summary="cache_hit: reused PASS from abc1234",
            ),
            _make_check(
                "diff_cov",
                status="NOT_APPLICABLE",
                summary="0 measurable changed lines",
                not_applicable_reason={
                    "code": "scope_unmodified",
                    "detail": "0 measurable changed lines",
                },
            ),
        ],
    )
    res1 = agg.aggregate_results([{"id": "py", "required": True}], [p_py_mixed])
    assert res1["status"] == "PASS"
    md1 = agg.render_executive_report(res1)
    assert "| 2 (1 cache_hit) |" in md1, md1
    assert "## Check Details" in md1, md1
    assert "| Provider | Check | Status | Origin / Summary |" in md1, md1
    details1 = md1.split("## Check Details", 1)[1]
    assert "`lint`" in details1 and "cache_hit: reused PASS from abc1234" in details1
    assert "`diff_cov`" in details1 and "NOT_APPLICABLE" in details1

    # Fixture (2): required provider "dart" where every check is NOT_APPLICABLE -> BLOCKED
    p_dart_na = _make_provider_result(
        "dart",
        status="NOT_APPLICABLE",
        required=True,
        checks=[
            _make_check(
                "diff_cov",
                status="NOT_APPLICABLE",
                not_applicable_reason={
                    "code": "scope_unmodified",
                    "detail": "no dart changes",
                },
            )
        ],
    )
    res2 = agg.aggregate_results([{"id": "dart", "required": True}], [p_dart_na])
    assert res2["status"] == "BLOCKED"
    assert (
        "Required provider 'dart' has only NOT_APPLICABLE checks"
        in res2["decision_trace"]
    )

    # Fixture (3): required provider "py" PASS + optional provider "rust" all NOT_APPLICABLE -> PASS
    p_py_pass = _make_provider_result(
        "py",
        status="PASS",
        required=True,
        checks=[_make_check("unit", status="PASS", summary="All unit tests passed")],
    )
    p_rust_na = _make_provider_result(
        "rust",
        status="NOT_APPLICABLE",
        required=False,
        checks=[
            _make_check(
                "cargo_diff",
                status="NOT_APPLICABLE",
                not_applicable_reason={
                    "code": "scope_unmodified",
                    "detail": "no rust changes",
                },
            )
        ],
    )
    res3 = agg.aggregate_results(
        [{"id": "py", "required": True}, {"id": "rust", "required": False}],
        [p_py_pass, p_rust_na],
    )
    assert res3["status"] == "PASS"
    rust_entry = next(p for p in res3["providers"] if p["provider_id"] == "rust")
    assert rust_entry["status"] == "NOT_APPLICABLE"

    # Fixture (4): required provider "py" fails sub-checks ratchet and type_check
    p_py_fail = _make_provider_result(
        "py",
        status="FAIL",
        required=True,
        checks=[
            _make_check("lint", status="PASS", summary="Clean lint"),
            _make_check("ratchet", status="FAIL", summary="Coverage 89.02% < 89.03%"),
            _make_check("type_check", status="FAIL", summary="mypy: 2 errors"),
        ],
        blockers=["ratchet failed", "type_check failed"],
    )
    res4 = agg.aggregate_results([{"id": "py", "required": True}], [p_py_fail])
    assert res4["status"] == "FAIL"
    assert "ratchet" in res4["decision_trace"]
    assert "type_check" in res4["decision_trace"]
    assert "provider 'py' failed checks: ratchet, type_check" in res4["decision_trace"]
    md4 = agg.render_executive_report(res4)
    assert "## Check Details" in md4
    details4 = md4.split("## Check Details", 1)[1]
    assert "`ratchet`" in details4 and "FAIL" in details4
    assert "`type_check`" in details4 and "mypy: 2 errors" in details4
    assert "`lint`" not in details4

    # Clean live all-PASS fixture omits ## Check Details and cache_hit annotation
    res_clean = agg.aggregate_results([{"id": "py", "required": True}], [p_py_pass])
    assert res_clean["status"] == "PASS"
    md_clean = agg.render_executive_report(res_clean)
    assert "| 1 |" in md_clean
    assert "cache_hit" not in md_clean
    assert "## Check Details" not in md_clean


def test_qgcch_fr_02_to_exact_decimal_rejects_non_finite_and_malformed_floor_values(
    tmp_path: Path,
) -> None:
    """[QGCCH-FR-02] [Tier C - Integration] _to_exact_decimal rejects NaN, Infinity, and malformed floor values with BlockedError before Decimal quantize."""
    mod = _load_script_module("check_diff_coverage_fr02", CHECK_DIFF_SCRIPT)

    # Direct _to_exact_decimal checks on non-finite floats, strings, Decimals, bools, malformed strings
    for bad_non_finite in (
        float("nan"),
        float("inf"),
        float("-inf"),
        "NaN",
        "Infinity",
        "-Infinity",
        Decimal("NaN"),
        Decimal("Infinity"),
    ):
        with pytest.raises(mod.BlockedError) as exc_info:
            mod._to_exact_decimal(bad_non_finite, label="floor")
        msg = str(exc_info.value)
        assert "Invalid" in msg and "non-finite" in msg, msg

    for bad_malformed in ("not-a-number", "", True, False, None):
        with pytest.raises(mod.BlockedError) as exc_info:
            mod._to_exact_decimal(bad_malformed, label="floor")
        assert "Invalid" in str(exc_info.value)

    # Ensure truncate_pct also raises BlockedError (never decimal.InvalidOperation)
    for bad_val in (float("nan"), float("inf"), "NaN", "not-a-number"):
        try:
            mod.truncate_pct(bad_val)
        except mod.BlockedError as exc:
            assert "Invalid" in str(exc)
        except decimal.InvalidOperation as exc:
            pytest.fail(f"Uncaught decimal.InvalidOperation for {bad_val!r}: {exc}")
        else:
            pytest.fail(f"Expected BlockedError for {bad_val!r}")

    # CLI checks across malformed --package-floors JSON fixtures
    repo = tmp_path / "bad_floors_repo"
    repo.mkdir()
    lcov_path = repo / "coverage" / "lcov.info"
    _write_lcov_counts(lcov_path, [("packages/core/lib/a.dart", 90, 100)])

    fixtures: list[tuple[str, dict[str, Any], bool]] = [
        ("nan.json", {"packages": {"core": {"floor": "NaN"}}}, True),
        ("inf.json", {"packages": {"core": {"floor": "Infinity"}}}, True),
        (
            "neg_inf_baseline.json",
            {"packages": {"core": {"floor": 0.85, "baseline": "-Infinity"}}},
            True,
        ),
        ("malformed.json", {"packages": {"core": {"floor": "not-a-number"}}}, False),
    ]
    for fname, payload, expect_non_finite in fixtures:
        fpath = repo / fname
        fpath.write_text(json.dumps(payload), encoding="utf-8")
        proc = _run_diff_cov_cli(
            [
                str(lcov_path),
                "--repo-root",
                str(repo),
                "--package-floors",
                str(fpath),
            ],
            cwd=repo,
        )
        assert proc.returncode == 2, f"{fname}: {proc.stdout}\n{proc.stderr}"
        assert proc.stdout.startswith("BLOCKED:"), f"{fname}: {proc.stdout}"
        assert "Invalid" in proc.stdout, f"{fname}: {proc.stdout}"
        if expect_non_finite:
            assert "non-finite" in proc.stdout, f"{fname}: {proc.stdout}"
        assert "Traceback" not in proc.stdout
        assert "Traceback" not in proc.stderr
        assert "InvalidOperation" not in proc.stdout
        assert "InvalidOperation" not in proc.stderr


def test_qgcch_summary_line_never_prints_a_truncated_percentage_equal_to_its_floor(
    tmp_path: Path,
) -> None:
    """The headline summary prints coverage and diff values and floors with up to two decimals, so a truncated 89.99% never reads as the 90.0% floor it misses."""
    repo = tmp_path / "summary_repo"
    repo.mkdir()
    _init_git_repo(repo, branch="main")
    lcov_path = repo / "coverage" / "lcov.info"

    def summary(covered: int, args: list[str]) -> tuple[int, str]:
        _write_lcov_counts(lcov_path, [("lib/engine.dart", covered, 10000)])
        proc = _run_diff_cov_cli(
            [str(lcov_path), "--repo-root", str(repo), *args], cwd=repo
        )
        assert proc.stderr == "", proc.stderr
        return proc.returncode, proc.stdout.splitlines()[0]

    # 8999/10000 truncates to 89.99% and must not print as the 90.0% floor
    code, line = summary(8999, ["--min-coverage", "90"])
    assert code == 1, line
    assert line == "FAIL: coverage=89.99% (floor>=90.0%)"

    # Values with a trailing zero keep exactly one decimal
    code, line = summary(9000, ["--min-coverage", "90"])
    assert code == 0, line
    assert line == "PASS: coverage=90.0% (floor>=90.0%)"
    code, line = summary(10000, ["--min-coverage", "100"])
    assert code == 0, line
    assert line == "PASS: coverage=100.0% (floor>=100.0%)"
    code, line = summary(8250, ["--min-coverage", "82.5"])
    assert code == 0, line
    assert line == "PASS: coverage=82.5% (floor>=82.5%)"

    # A floor with more than two decimals rounds up, so a missed floor never reads as met
    code, line = summary(9000, ["--min-coverage", "90.005"])
    assert code == 1, line
    assert line == "FAIL: coverage=90.0% (floor>=90.01%)"

    # The diff headline follows the same formatting for its value and floor
    code, line = summary(
        8999,
        ["--diff-files", "lib/engine.dart", "--min-diff-coverage", "90"],
    )
    assert code == 1, line
    assert line.startswith("FAIL: diff=89.99% (floor>=90.0%, "), line
