"""End-to-end acceptance suite and Section 49 registration checks (VLH Task 08).

Covers BDD scenarios:
- VLH-HP-07: All seven VLH test suites are registered in Section 49 of scripts/verify.sh and static verification passes
- VLH-EC-07: Cross-component pipeline keeps nested manifests on revert, admits untracked build/quality receipts, and rebinds critic_measurement.md
- VLH-ST-04: End-to-end gate ledger lifecycle across approval, +07:00 revocation, and read-only query keeps all three readers consistent
- VLH-AR-04: Updated gate4-speed-guide.md and CHANGELOG.md pass document linting and state per-signal host-gate and nested keep-glob contracts
- VLH-AR-05: Epic B backlog card task_04_drop_design_critic_fold_into_principal_review.md remains preserved in .devtool/features/
- VLH-FR-05: Combined fault guard rejects corrupt timestamps, rogue build files, and mixed contract rebind attempts simultaneously
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import vint_support

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
CHECK_TASKS_DIR = REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"

for _mod_dir in (SCRIPTS_DIR, CHECK_TASKS_DIR):
    if str(_mod_dir) not in sys.path:
        sys.path.insert(0, str(_mod_dir))

import check_tasks  # noqa: E402

proof_revert: Any = vint_support.load_script_module("proof_revert")
run_external_review: Any = vint_support.load_script_module("run_external_review")
vpr: Any = vint_support.load_script_module("verify_polyglot_registry")

VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
BACK_PRESSURE_SCRIPT = SCRIPTS_DIR / "back_pressure.py"
VERIFY_REGISTRY_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "scripts"
    / "verify_polyglot_registry.py"
)
CHECK_DOCUMENT_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)
GATE4_SPEED_GUIDE = (
    REPO_ROOT / "skills" / "quality_check" / "references" / "gate4-speed-guide.md"
)
CHANGELOG_PATH = REPO_ROOT / "CHANGELOG.md"
TASK_04_BACKLOG = (
    REPO_ROOT
    / ".devtool"
    / "features"
    / "task_04_drop_design_critic_fold_into_principal_review.md"
)
ADR_0002_PATH = (
    REPO_ROOT / "docs" / "adr" / "0002-fold-critic-into-cross-family-reviews.md"
)
EPIC_B_HLD_PATH = (
    REPO_ROOT
    / ".devtool"
    / "epic"
    / "merged_red_team_review_consolidation"
    / "merged_red_team_review_consolidation.md"
)

_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

SECTION_49_ENTRY = re.compile(
    r'\(\s*"49"\s*,\s*"pytest"\s*,\s*"([^"]+)"\s*,\s*20\s*,\s*False\s*\)'
)
EXPECTED_VLH_SUITES: tuple[str, ...] = (
    "tests/test_vlh_proof_keep_globs_integration.py",
    "tests/test_vlh_review_dirty_check_integration.py",
    "tests/test_vlh_rust_report_docs_integration.py",
    "tests/test_vlh_gate_ledger_utc_integration.py",
    "tests/test_vlh_host_gate_and_contract_warn_integration.py",
    "tests/test_vlh_rebind_critic_metadata_integration.py",
    "tests/test_vlh_e2e_acceptance.py",
)

_MD_LEDGER_HEADER = (
    "# Gate Approval Ledger (Permanent)\n\n"
    "| Timestamp | Epic | Gate | Commit | Approved Scope | Deviations | By |\n"
    "|---|---|---|---|---|---|---|\n"
)
_OSS_CHARTER = (
    json.dumps(
        {
            "schema_version": 1,
            "tier": "oss",
            "load_bearing_paths": ["scripts/verify.sh"],
            "behaviour_doc_paths": ["skills/**/*.md"],
            "max_epics_awaiting_finish": 3,
        },
        indent=2,
    )
    + "\n"
)


def _hermetic_env(base_dir: Path) -> dict[str, str]:
    home = base_dir / "home"
    home.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env.update(
        {
            "HOME": str(home),
            "REAL_HOME": str(home),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "D3NEXUS_HEAVY_QUALITY_SLOTS": "0",
            "GIT_AUTHOR_NAME": "VLH E2E Test",
            "GIT_AUTHOR_EMAIL": "vlh-e2e@example.com",
            "GIT_COMMITTER_NAME": "VLH E2E Test",
            "GIT_COMMITTER_EMAIL": "vlh-e2e@example.com",
        }
    )
    return env


def _apply_env(monkeypatch: pytest.MonkeyPatch, env: Mapping[str, str]) -> None:
    for var in _AMBIENT_GIT_VARS:
        monkeypatch.delenv(var, raising=False)
    for key in (
        "HOME",
        "REAL_HOME",
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_NOSYSTEM",
        "D3NEXUS_HEAVY_QUALITY_SLOTS",
        "GIT_AUTHOR_NAME",
        "GIT_AUTHOR_EMAIL",
        "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL",
    ):
        monkeypatch.setenv(key, env[key])


def _git(repo: Path, env: Mapping[str, str], *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env=dict(env),
    )
    return proc.stdout.strip()


def _write_files(repo: Path, files: Mapping[str, str]) -> None:
    for rel_path, content in files.items():
        target = repo / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _commit_paths(
    repo: Path,
    env: Mapping[str, str],
    files: Mapping[str, str],
    message: str,
) -> str:
    _write_files(repo, files)
    _git(repo, env, "add", "--", *files.keys())
    _git(repo, env, "commit", "-q", "-m", message)
    return _git(repo, env, "rev-parse", "HEAD")


def _run_cli(
    script: Path,
    repo: Path,
    env: Mapping[str, str],
    args: list[str],
) -> subprocess.CompletedProcess[str]:
    cli_env = dict(env)
    cli_env.pop("PYTEST_CURRENT_TEST", None)
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
        env=cli_env,
    )


def _init_certified_unignored_repo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    with_oss_charter: bool = False,
) -> tuple[Path, dict[str, str], str]:
    """Create a repo on epic/demo branched from develop with NO .gitignore and certified Gate 4."""
    env = _hermetic_env(tmp_path)
    _apply_env(monkeypatch, env)
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, env, "init", "-q", "-b", "develop")

    registry = {
        "schema_version": 1,
        "providers": [
            {
                "id": "python-core",
                "skill": "d3nexus:python-quality-check",
                "required": True,
                "profiles": ["pr", "epic", "release"],
            }
        ],
    }
    manifest = {
        "schema_version": 1,
        "capabilities": {
            "architecture": [sys.executable, "-c", "print('arch ok')"],
            "test": [sys.executable, "-c", "print('test ok')"],
        },
        "profiles": {
            "pr": ["test"],
            "epic": ["architecture", "test"],
            "release": ["architecture", "test"],
        },
    }
    ticks = "`" * 3
    base_files: dict[str, str] = {
        "android/gradle/libs.versions.toml": "[versions]\nkotlin = '2.0.0'\n",
        "src/feature.py": "VALUE = 1\n",
        "tests/test_feature.py": "# [DEMO-HP-01]\ndef test_demo() -> None:\n    assert True\n",
        ".agents/quality/check_quality.json": json.dumps(registry, indent=2) + "\n",
        ".agents/quality/python-quality.json": json.dumps(manifest, indent=2) + "\n",
        ".devtool/GATE_LEDGER.md": _MD_LEDGER_HEADER,
        ".devtool/epic/demo/demo.md": (
            "# demo\n\n- **Epic name**: `demo`\n- **Status**: Packaged\n"
        ),
        ".devtool/epic/demo/bdd_scenarios.md": (
            f"# Scenarios\n\n{ticks}gherkin\n"
            "Scenario: [DEMO-HP-01] [Tier C - Integration] Demo\n"
            "  Given a demo\n"
            f"{ticks}\n"
        ),
    }
    if with_oss_charter:
        base_files[".agents/config/charter.json"] = _OSS_CHARTER
        base_files[".devtool/epic/alpha/alpha.md"] = (
            "# alpha\n\n- **Epic name**: `alpha`\n- **Status**: Packaged\n"
        )

    _commit_paths(repo, env, base_files, "Base commit on develop")
    _git(repo, env, "checkout", "-q", "-b", "epic/demo")
    sha1 = _commit_paths(
        repo,
        env,
        {
            "android/gradle/libs.versions.toml": "[versions]\nkotlin = '2.1.0'\n",
            "src/feature.py": "VALUE = 2\n",
        },
        "[DEMO] Update nested gradle catalog and feature",
    )

    reg_file = repo / ".agents" / "quality" / "check_quality.json"
    exec_proc = _run_cli(
        VERIFY_REGISTRY_SCRIPT,
        repo,
        env,
        [str(reg_file), "--profile", "epic", "--execute", "--base-ref", "develop"],
    )
    assert exec_proc.returncode == 0, exec_proc.stdout + exec_proc.stderr

    with patch.dict(os.environ, env):
        vint_support.write_proof_receipt(repo, base="develop")

    mark_proc = _run_cli(
        VERIFY_REGISTRY_SCRIPT,
        repo,
        env,
        ["--mark-gate4-complete", "--base-ref", "develop"],
    )
    assert mark_proc.returncode == 0, mark_proc.stdout + mark_proc.stderr
    assert not (repo / ".gitignore").exists()
    assert _git(repo, env, "ls-files", "build/quality/gate4_receipt.json") == ""
    receipt = json.loads(
        (repo / "build" / "quality" / "gate4_receipt.json").read_text(encoding="utf-8")
    )
    assert receipt["gate4_complete"] is True
    assert receipt["repository_sha"] == sha1
    return repo, env, sha1


def _parse_frontmatter(text: str) -> dict[str, str]:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match is not None, "missing YAML frontmatter"
    parsed: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, raw_val = line.split(":", 1)
        parsed[key.strip()] = raw_val.strip().strip("\"'")
    return parsed


def test_vlh_hp_07_all_seven_vlh_suites_registered_in_verify_sh(
    tmp_path: Path,
) -> None:
    """[VLH-HP-07] [Tier C - Integration] All seven VLH test suites are registered in Section 49 of scripts/verify.sh and static verification passes."""
    text = VERIFY_SH.read_text(encoding="utf-8")
    registered = SECTION_49_ENTRY.findall(text)
    on_disk = sorted(
        path.relative_to(REPO_ROOT).as_posix()
        for path in (REPO_ROOT / "tests").glob("test_vlh_*.py")
    )

    assert registered, 'no ("49", "pytest", ..., 20, False) entry found in verify.sh'
    assert tuple(registered) == EXPECTED_VLH_SUITES
    assert sorted(registered) == on_disk
    assert {path: text.count(f'"{path}"') for path in EXPECTED_VLH_SUITES} == (
        dict.fromkeys(EXPECTED_VLH_SUITES, 1)
    )
    assert [path for path in registered if not (REPO_ROOT / path).is_file()] == []

    env = _hermetic_env(tmp_path)
    proc = subprocess.run(
        ["bash", "scripts/verify.sh", "--static-only", "--quiet"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "PASS — safe to publish" in proc.stdout


def test_vlh_ec_07_cross_component_keep_globs_untracked_quality_and_critic_rebind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VLH-EC-07] [Tier C - Integration] Cross-component pipeline keeps nested manifests on revert, admits untracked build/quality receipts, and rebinds critic_measurement.md."""
    repo, env, sha1 = _init_certified_unignored_repo(tmp_path, monkeypatch)

    plan = proof_revert.compute_revert_set(repo, "develop")
    assert "android/gradle/libs.versions.toml" in plan.kept_paths
    assert "src/feature.py" in plan.revert_paths

    assert run_external_review.blocking_changes(repo) == []

    sha2 = _commit_paths(
        repo,
        env,
        {
            ".devtool/epic/demo/critic_measurement.md": (
                "# Critic Measurement\n\n- Recorded code critic pass.\n"
            )
        },
        "[DEMO] Record critic measurement",
    )

    rebind_proc = _run_cli(
        VERIFY_REGISTRY_SCRIPT,
        repo,
        env,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
    )
    assert rebind_proc.returncode == 0, rebind_proc.stdout + rebind_proc.stderr
    payload = json.loads(rebind_proc.stdout)
    assert payload["status"] == "PASS"
    assert payload["rebound"] is True
    assert payload["repository_sha"] == sha2
    assert payload["verified_code_sha"] == sha1


def test_vlh_st_04_gate_ledger_lifecycle_mixed_tz_and_readonly_consistency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VLH-ST-04] [Tier C - Integration] End-to-end gate ledger lifecycle across approval, +07:00 revocation, and read-only query keeps all three readers consistent."""
    env = _hermetic_env(tmp_path)
    _apply_env(monkeypatch, env)
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, env, "init", "-q", "-b", "main")
    _commit_paths(
        repo,
        env,
        {
            "README.md": "# VLH Gate Ledger E2E\n",
            ".devtool/epic/alpha/alpha.md": (
                "# alpha High-Level Design\n\n- **Epic name**: `alpha`\n- **Status**: Packaged\n"
            ),
        },
        "Initial commit",
    )

    devtool_dir = repo / ".devtool"
    state_dir = devtool_dir / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    md_path = devtool_dir / "GATE_LEDGER.md"
    jsonl_path = state_dir / "gate_ledger.jsonl"

    md_path.write_text(
        _MD_LEDGER_HEADER
        + "| 2026-12-15T10:00:00Z | alpha | 4 | aaa1111 | Gate 4 passed |  | developer |\n",
        encoding="utf-8",
    )
    revocation_entry = {
        "timestamp": "2026-12-15T17:00:01+07:00",
        "epic": "alpha",
        "gate": 4,
        "commit": "aaa2222",
        "approved": "REVOKED: Gate 4 withdrawn",
        "deviations": "withdrawn",
        "by": "developer",
        "status": "REVOKED",
    }
    jsonl_path.write_text(json.dumps(revocation_entry) + "\n", encoding="utf-8")

    try:
        md_path.chmod(0o444)
        jsonl_path.chmod(0o444)
        state_dir.chmod(0o555)
        devtool_dir.chmod(0o555)

        check_proc = _run_cli(
            RESUME_SCRIPT,
            repo,
            env,
            ["--check-gate", "4", "--epic", "alpha"],
        )
        assert check_proc.returncode == 1, check_proc.stdout + check_proc.stderr
        assert "PermissionError" not in check_proc.stderr
        assert "PermissionError" not in check_proc.stdout

        bp_proc = _run_cli(
            BACK_PRESSURE_SCRIPT,
            repo,
            env,
            ["--epic", "demo"],
        )
        assert bp_proc.returncode == 0, bp_proc.stdout + bp_proc.stderr
        assert "awaiting=0" in bp_proc.stdout
        assert "epics=none" in bp_proc.stdout

        entries = check_tasks.parse_gate_ledger_entries(repo)
        alpha_g4 = [
            e for e in entries if e.get("epic") == "alpha" and e.get("gate") == 4
        ]
        assert alpha_g4, f"expected Gate 4 entries for alpha, got {entries!r}"
        assert alpha_g4[-1].get("status") == "REVOKED"
        assert alpha_g4[-1].get("timestamp") == "2026-12-15T17:00:01+07:00"
    finally:
        devtool_dir.chmod(0o755)
        state_dir.chmod(0o755)
        md_path.chmod(0o644)
        jsonl_path.chmod(0o644)


def test_vlh_ar_04_gate4_speed_guide_and_changelog_pass_lint_and_state_contracts() -> (
    None
):
    """[VLH-AR-04] [Tier C - Integration] Updated gate4-speed-guide.md and CHANGELOG.md pass document linting and state per-signal host-gate and nested keep-glob contracts."""
    doc_check = subprocess.run(
        [
            sys.executable,
            str(CHECK_DOCUMENT_SCRIPT),
            str(GATE4_SPEED_GUIDE),
            str(CHANGELOG_PATH),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert doc_check.returncode == 0, doc_check.stdout + doc_check.stderr

    guide_collapsed = " ".join(GATE4_SPEED_GUIDE.read_text(encoding="utf-8").split())
    assert (
        "Under `VERIFY_SH_ACTIVE=1` or pytest, `D3NEXUS_HOST_LOAD_MAX` and "
        "`D3NEXUS_HOST_MEMORY_GATE` each default to off (`0`) independently "
        "and remain off unless that specific variable is set explicitly."
    ) in guide_collapsed

    changelog_text = CHANGELOG_PATH.read_text(encoding="utf-8")
    assert "**/.cargo/config.toml" in changelog_text
    assert "**/gradle/**" in changelog_text
    assert "**/*.xcodeproj/**" in changelog_text


def test_changelog_unreleased_documents_vlh_behaviour_changes() -> None:
    """CHANGELOG.md Unreleased section documents all user-visible VLH behaviour changes."""
    changelog_text = CHANGELOG_PATH.read_text(encoding="utf-8")
    heading = "## 1.46.0" if "## 1.46.0" in changelog_text else "## Unreleased"
    unreleased = changelog_text.split(heading, 1)[1].split("\n## ", 1)[0]
    changed_section = unreleased.split("### Changed", 1)[1]
    for token in (
        "**/.cargo/config.toml",
        "back_pressure.py",
        "VERIFY_SH_ACTIVE=1",
        "D3NEXUS_HOST_LOAD_MAX",
        "D3NEXUS_HOST_MEMORY_GATE",
        "--untracked-files=all",
        "critic_measurement.md",
        "critic_review.json",
        "critic_design.json",
        "build/quality",
        "build/reviews",
        ".devtool/logs",
        "scan_gate_ledger",
    ):
        assert token in changed_section, (
            f"CHANGELOG Unreleased/Changed missing {token!r}"
        )


def test_vlh_ar_05_epic_b_backlog_card_task_04_preserved() -> None:
    """[VLH-AR-05] [Tier C - Integration] Epic B backlog card task_04_drop_design_critic_fold_into_principal_review.md remains preserved in .devtool/features/ until retired by ADR 0002 and merged_red_team_review_consolidation."""
    if TASK_04_BACKLOG.is_file():
        frontmatter = _parse_frontmatter(TASK_04_BACKLOG.read_text(encoding="utf-8"))
        assert frontmatter.get("status") == "backlog"
        assert frontmatter.get("epic") == "project_charter_backpressure_followups"
        return
    assert ADR_0002_PATH.is_file(), (
        "task_04 backlog card removed without ADR 0002 superseding it"
    )
    assert EPIC_B_HLD_PATH.is_file(), (
        "task_04 backlog card removed without merged_red_team_review_consolidation HLD"
    )
    assert "task_04" in ADR_0002_PATH.read_text(encoding="utf-8")
    assert "task_04_drop_design_critic_fold_into_principal_review.md" in (
        EPIC_B_HLD_PATH.read_text(encoding="utf-8")
    )


def test_vlh_fr_05_combined_fault_guard_rejects_corrupt_ts_rogue_build_and_contract_rebind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[VLH-FR-05] [Tier C - Integration] Combined fault guard rejects corrupt timestamps, rogue build files, and mixed contract rebind attempts simultaneously."""
    repo, env, _sha1 = _init_certified_unignored_repo(
        tmp_path, monkeypatch, with_oss_charter=True
    )

    _commit_paths(
        repo,
        env,
        {
            ".devtool/epic/demo/bdd_scenarios.md": (
                "# Scenarios\n\n```gherkin\n"
                "Scenario: [DEMO-HP-01] [Tier C - Integration] Modified contract\n"
                "  Given mutated contract\n```\n"
            )
        },
        "[DEMO] Mutate bdd_scenarios contract after certification",
    )

    rogue_file = repo / "build" / "dist" / "bundle.js"
    rogue_file.parent.mkdir(parents=True, exist_ok=True)
    rogue_file.write_text("console.log('rogue');\n", encoding="utf-8")

    corrupt_ledger = repo / ".devtool" / "state" / "gate_ledger.jsonl"
    corrupt_ledger.parent.mkdir(parents=True, exist_ok=True)
    corrupt_ledger.write_text(
        json.dumps(
            {
                "timestamp": "not-an-iso-timestamp",
                "epic": "alpha",
                "gate": 4,
                "commit": "deadbeef",
                "approved": "Gate 4 passed",
                "deviations": "",
                "by": "developer",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    assert run_external_review.blocking_changes(repo) == ["?? build/dist/bundle.js"]

    bp_proc = _run_cli(BACK_PRESSURE_SCRIPT, repo, env, ["--epic", "demo"])
    assert bp_proc.returncode == 2, bp_proc.stdout + bp_proc.stderr
    assert "status=stop" in bp_proc.stdout

    rebind_proc = _run_cli(
        VERIFY_REGISTRY_SCRIPT,
        repo,
        env,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
    )
    assert rebind_proc.returncode == 1, rebind_proc.stdout + rebind_proc.stderr
    assert "REBIND_INELIGIBLE" in rebind_proc.stdout

    # Removing only the rogue build file confirms build/quality/gate4_receipt.json stays
    # exempt while the bdd_scenarios.md commit still fails closed as REBIND_INELIGIBLE.
    rogue_file.unlink()
    rebind_contract_proc = _run_cli(
        VERIFY_REGISTRY_SCRIPT,
        repo,
        env,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
    )
    assert rebind_contract_proc.returncode == 1, (
        rebind_contract_proc.stdout + rebind_contract_proc.stderr
    )
    contract_payload = json.loads(rebind_contract_proc.stdout)
    assert contract_payload["status"] == "REBIND_INELIGIBLE"
    assert contract_payload["rebound"] is False
    assert ".devtool/epic/demo/bdd_scenarios.md" in contract_payload["reason"]


class TestVlhCleanCheckExemptIntegration:
    """[VLH-EC-07] [VLH-FR-05] Direct SE-06 contract checks for verify_polyglot_registry._is_clean_check_exempt."""

    @pytest.mark.parametrize(
        ("rel_path", "expected"),
        [
            ("build/quality", True),
            ("build/quality/", True),
            ("build/quality/gate4_receipt.json", True),
            ("./build/quality/negative_proof.json", True),
            (r"build\quality\gate4_receipt.json", True),
            ("build/reviews", True),
            ("build/reviews/round1.raw.log", True),
            (".devtool/logs", True),
            (".devtool/logs/dispatch.log", True),
            ("build/dist/bundle.js", False),
            ("build/rogue.txt", False),
            ("build/quality_evil/gate4_receipt.json", False),
            ("build/quality/../rogue.txt", False),
            ("src/feature.py", False),
        ],
    )
    def test_se_06_clean_check_exempt_prefixes(
        self, tmp_path: Path, rel_path: str, expected: bool
    ) -> None:
        """[VLH-EC-07] [Tier A - Unit] _is_clean_check_exempt admits build/quality, build/reviews, and .devtool/logs while rejecting other build/ files."""
        assert vpr._is_clean_check_exempt(tmp_path, rel_path) is expected
