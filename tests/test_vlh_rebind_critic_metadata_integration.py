"""Integration and unit tests for critic metadata allowlisting in Gate 4 receipt rebind (VLH Task 07).

Covers BDD scenarios:
- VLH-HP-06: Fast-path Gate 4 rebinding succeeds when commits modify only critic_measurement.md, critic_review.json, and critic_design.json
- VLH-EC-06: _is_rebind_allowed_metadata_path allows depth-4 critic files and rejects traversal, nested subpaths, and contract files
- VLH-ST-03: Consecutive metadata commits touching critic_measurement.md then GATE_LEDGER.md preserve original verified_code_sha
- VLH-FR-04: Fast-path Gate 4 rebinding rejects commits pairing critic_measurement.md with any modified contract or task file
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any
from unittest.mock import patch

import pytest

import vint_support

REPO_ROOT = Path(__file__).resolve().parents[1]
VERIFY_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "scripts"
    / "verify_polyglot_registry.py"
)

vpr: Any = vint_support.load_script_module("verify_polyglot_registry")

_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

_CRITIC_METADATA_FILES: tuple[str, ...] = (
    ".devtool/epic/demo/critic_design.json",
    ".devtool/epic/demo/critic_measurement.md",
    ".devtool/epic/demo/critic_review.json",
)


@dataclass(frozen=True)
class _RebindRepoFixture:
    """Isolated git repository with a certified Gate 4 receipt rooted inside tmp_path."""

    repo: Path
    sha1: str
    receipt: dict[str, Any]
    receipt_path: Path
    env: dict[str, str]


def _make_hermetic_env(home_dir: Path) -> dict[str, str]:
    home_dir.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env.update(
        {
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "HOME": str(home_dir),
            "REAL_HOME": str(home_dir),
            "D3NEXUS_HEAVY_QUALITY_SLOTS": "0",
            "GIT_AUTHOR_NAME": "VLH Task 07 Test",
            "GIT_AUTHOR_EMAIL": "vlh-task07@example.com",
            "GIT_COMMITTER_NAME": "VLH Task 07 Test",
            "GIT_COMMITTER_EMAIL": "vlh-task07@example.com",
        }
    )
    return env


def _git(repo: Path, env: Mapping[str, str], *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env=dict(env),
    )
    return proc.stdout.strip()


def _run_vpr_cli(
    repo: Path, env: Mapping[str, str], args: list[str]
) -> subprocess.CompletedProcess[str]:
    cli_env = dict(env)
    cli_env.pop("PYTEST_CURRENT_TEST", None)
    return subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
        env=cli_env,
    )


def _write_and_commit(
    repo: Path,
    env: Mapping[str, str],
    files: Mapping[str, str],
    message: str,
) -> str:
    for rel_path, content in files.items():
        target = repo / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", message)
    return _git(repo, env, "rev-parse", "HEAD")


@pytest.fixture(scope="module")
def certified_repo_template(
    tmp_path_factory: pytest.TempPathFactory,
) -> _RebindRepoFixture:
    """Build one read-only certified Gate 4 template repository for fast per-test cloning."""
    root = tmp_path_factory.mktemp("vlh_task07_template")
    env = _make_hermetic_env(root / "home")
    repo = root / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    base_branch = "develop"
    epic_slug = "demo"
    _git(repo, env, "init", "-q", "-b", base_branch)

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
    base_files = {
        ".gitignore": ".devtool/state/\n.devtool/logs/\nbuild/\n",
        "src/app.py": "VALUE = 1\n",
        "tests/test_app.py": "# [DEMO-HP-01]\ndef test_demo_hp_01() -> None:\n    assert True\n",
        ".agents/quality/check_quality.json": json.dumps(registry, indent=2) + "\n",
        ".agents/quality/python-quality.json": json.dumps(manifest, indent=2) + "\n",
        ".devtool/GATE_LEDGER.md": "# Gate Ledger\n\n- Gate 1: PASS\n",
        f".devtool/epic/{epic_slug}/{epic_slug}.md": (
            f"# {epic_slug}\n\nIntegration test roots: tests\n\n"
            "Integration results: true -> build/demo.xml\n"
        ),
        f".devtool/epic/{epic_slug}/bdd_scenarios.md": (
            f"# Scenarios\n\n{ticks}gherkin\n"
            "Scenario: [DEMO-HP-01] [Tier C - Integration] Demo\n"
            "  Given a demo\n"
            f"{ticks}\n"
        ),
        f".devtool/epic/{epic_slug}/2026-12-16-{epic_slug}-design.md": (
            "# Design Spec\n\nInitial design contract.\n"
        ),
        f".devtool/epic/{epic_slug}/task_01_{epic_slug}.md": (
            '---\nid: "task_01_demo"\nstatus: "done"\n---\n\n'
            "# Task 01\n\n## Requirement Analysis\n\nInitial task body.\n"
        ),
    }
    _write_and_commit(repo, env, base_files, "Base commit")

    _git(repo, env, "checkout", "-q", "-b", f"epic/{epic_slug}")
    sha1 = _write_and_commit(
        repo,
        env,
        {"src/app.py": "VALUE = 2\n"},
        "[DEMO] Implement feature",
    )

    reg_file = repo / ".agents" / "quality" / "check_quality.json"
    exec_proc = _run_vpr_cli(
        repo,
        env,
        [str(reg_file), "--profile", "epic", "--execute", "--base-ref", base_branch],
    )
    assert exec_proc.returncode == 0, exec_proc.stdout + exec_proc.stderr
    with patch.dict(
        os.environ,
        {
            "HOME": env["HOME"],
            "REAL_HOME": env["REAL_HOME"],
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "D3NEXUS_HEAVY_QUALITY_SLOTS": "0",
        },
    ):
        vint_support.write_proof_receipt(repo, base=base_branch)
    mark_proc = _run_vpr_cli(
        repo,
        env,
        ["--mark-gate4-complete", "--base-ref", base_branch],
    )
    assert mark_proc.returncode == 0, mark_proc.stdout + mark_proc.stderr

    receipt_path = repo / "build" / "quality" / "gate4_receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["gate4_complete"] is True
    assert receipt["repository_sha"] == sha1
    assert receipt["verified_code_sha"] == sha1
    return _RebindRepoFixture(
        repo=repo,
        sha1=sha1,
        receipt=receipt,
        receipt_path=receipt_path,
        env=env,
    )


def _clone_certified_repo(
    template: _RebindRepoFixture,
    tmp_path: Path,
    *,
    repo_name: str = "repo",
) -> _RebindRepoFixture:
    repo = tmp_path / repo_name
    shutil.copytree(template.repo, repo)
    env = _make_hermetic_env(tmp_path / "home")
    receipt_path = repo / "build" / "quality" / "gate4_receipt.json"
    return _RebindRepoFixture(
        repo=repo,
        sha1=template.sha1,
        receipt=dict(template.receipt),
        receipt_path=receipt_path,
        env=env,
    )


def test_vlh_hp_06_fast_path_rebind_succeeds_on_critic_metadata_commits(
    certified_repo_template: _RebindRepoFixture,
    tmp_path: Path,
) -> None:
    """[VLH-HP-06] [Tier C - Integration] Fast-path Gate 4 rebinding succeeds when commits modify only critic_measurement.md, critic_review.json, and critic_design.json."""
    fixture = _clone_certified_repo(
        certified_repo_template, tmp_path, repo_name="repo_hp06"
    )

    sha2 = _write_and_commit(
        fixture.repo,
        fixture.env,
        {
            ".devtool/epic/demo/critic_design.json": '{"verdict": "PASS", "findings": []}\n',
            ".devtool/epic/demo/critic_review.json": '{"verdict": "PASS", "findings": []}\n',
            ".devtool/epic/demo/critic_measurement.md": (
                "# Critic Measurement\n\n- Disposition: accepted at Gate 5.\n"
            ),
        },
        "[DEMO] Record critic design, review, and measurement metadata",
    )

    rebind_proc = _run_vpr_cli(
        fixture.repo,
        fixture.env,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
    )
    assert rebind_proc.returncode == 0, rebind_proc.stdout + rebind_proc.stderr
    payload = json.loads(rebind_proc.stdout)
    assert payload["status"] == "PASS"
    assert payload["rebound"] is True
    assert payload["repository_sha"] == sha2
    assert payload["verified_code_sha"] == fixture.sha1
    assert payload["rebound_from_sha"] == fixture.sha1
    assert payload["code_tree_sha"] == fixture.receipt["code_tree_sha"]
    assert payload["gate4_complete"] is True
    assert sorted(payload["changed_metadata_files"]) == list(_CRITIC_METADATA_FILES)

    persisted = json.loads(fixture.receipt_path.read_text(encoding="utf-8"))
    assert persisted["repository_sha"] == sha2
    assert persisted["verified_code_sha"] == fixture.sha1
    assert persisted["rebound_from_sha"] == fixture.sha1
    assert persisted["code_tree_sha"] == fixture.receipt["code_tree_sha"]
    assert persisted["gate4_complete"] is True


@pytest.mark.parametrize(
    ("critic_path", "content"),
    [
        (".devtool/epic/demo/critic_measurement.md", "# Critic Measurement\n\nOK\n"),
        (".devtool/epic/demo/critic_review.json", '{"round": 1, "verdict": "PASS"}\n'),
        (".devtool/epic/demo/critic_design.json", '{"round": 1, "verdict": "PASS"}\n'),
    ],
)
def test_vlh_hp_06_single_critic_metadata_artifact_rebinds_cleanly(
    certified_repo_template: _RebindRepoFixture,
    tmp_path: Path,
    critic_path: str,
    content: str,
) -> None:
    """[VLH-HP-06] [Tier C - Integration] Each allowed critic metadata artifact individually satisfies fast-path Gate 4 rebinding."""
    fixture = _clone_certified_repo(
        certified_repo_template, tmp_path, repo_name="repo_single"
    )
    sha2 = _write_and_commit(
        fixture.repo,
        fixture.env,
        {critic_path: content},
        f"[DEMO] Record {Path(critic_path).name}",
    )

    rebind_proc = _run_vpr_cli(
        fixture.repo,
        fixture.env,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
    )
    assert rebind_proc.returncode == 0, rebind_proc.stdout + rebind_proc.stderr
    payload = json.loads(rebind_proc.stdout)
    assert payload["status"] == "PASS"
    assert payload["rebound"] is True
    assert payload["repository_sha"] == sha2
    assert payload["verified_code_sha"] == fixture.sha1
    assert payload["changed_metadata_files"] == [critic_path]


def test_vlh_ec_06_rebind_allowed_metadata_patterns_declares_critic_files() -> None:
    """[VLH-EC-06] [Tier A - Unit] REBIND_ALLOWED_METADATA_PATTERNS lists the three critic artifacts directly after fix_plan_round*.md."""
    patterns: tuple[str, ...] = vpr.REBIND_ALLOWED_METADATA_PATTERNS
    anchor_idx = patterns.index(".devtool/epic/<slug>/fix_plan_round*.md")
    assert patterns[anchor_idx + 1 : anchor_idx + 4] == (
        ".devtool/epic/<slug>/critic_measurement.md",
        ".devtool/epic/<slug>/critic_review.json",
        ".devtool/epic/<slug>/critic_design.json",
    )


@pytest.mark.parametrize(
    ("rel_path", "expected"),
    [
        # VLH-EC-06 allowed depth-4 critic files
        (".devtool/epic/demo/critic_measurement.md", True),
        (".devtool/epic/demo/critic_review.json", True),
        (".devtool/epic/demo/critic_design.json", True),
        # Normalization and alternate slug coverage for critic files
        ("./.devtool/epic/demo/critic_measurement.md", True),
        (r".devtool\epic\other-slug\critic_review.json", True),
        (".devtool/epic/verification_and_ledger_hardening/critic_design.json", True),
        # Existing allowed metadata branches
        (".devtool/epic/demo/review_results.md", True),
        (".devtool/epic/demo/principal_review.md", True),
        (".devtool/epic/demo/fix_plan_round1.md", True),
        (".devtool/GATE_LEDGER.md", True),
        (".devtool/PROJECT_LEDGER.md", True),
        (".devtool/state/quality_active.json", True),
        (".devtool/logs/runner.log", True),
        ("docs/guides/notes.md", True),
        # VLH-EC-06 exact six rejected paths
        (".devtool/epic/demo/sub/critic_measurement.md", False),
        (".devtool/epic/../demo/critic_review.json", False),
        ("/.devtool/epic/demo/critic_design.json", False),
        (".devtool/epic/demo/critic_notes.md", False),
        (".devtool/epic/demo/handoff.md", False),
        (".devtool/epic/demo/2026-12-16-demo-design.md", False),
        # Additional negative and boundary branches for full branch coverage
        ("", False),
        ("./", False),
        (r"\.devtool/epic/demo/critic_design.json", False),
        ("docs/superpowers", False),
        ("docs/superpowers/plans/plan.md", False),
        (".devtool/epic/critic_measurement.md", False),
        (".devtool/epic/demo/critic_measurement.json", False),
        (".devtool/epic/demo/critic_review.md", False),
        (".devtool/epic/demo/critic_design.md", False),
        (".devtool/epic/demo/critic_measurement.md.bak", False),
        (".devtool/epic/demo/task_01_demo.md", False),
        (".devtool/epic/demo/bdd_scenarios.md", False),
        (".devtool/epic/demo/demo.md", False),
        (".devtool/features/task_01_demo.md", False),
        ("src/app.py", False),
    ],
)
def test_vlh_ec_06_rebind_metadata_classifier_allows_depth4_critic_and_rejects_invalid_paths(
    rel_path: str, expected: bool
) -> None:
    """[VLH-EC-06] [Tier A - Unit] _is_rebind_allowed_metadata_path allows depth-4 critic files and rejects traversal, nested subpaths, and contract files."""
    assert vpr._is_rebind_allowed_metadata_path(rel_path) is expected


def test_vlh_st_03_consecutive_critic_then_gate_ledger_commits_preserve_verified_code_sha(
    certified_repo_template: _RebindRepoFixture,
    tmp_path: Path,
) -> None:
    """[VLH-ST-03] [Tier C - Integration] Consecutive metadata commits touching critic_measurement.md then GATE_LEDGER.md preserve original verified_code_sha."""
    fixture = _clone_certified_repo(
        certified_repo_template, tmp_path, repo_name="repo_st03"
    )

    sha2 = _write_and_commit(
        fixture.repo,
        fixture.env,
        {
            ".devtool/epic/demo/critic_measurement.md": (
                "# Critic Measurement\n\n- Round 1: 0 blockers.\n"
            )
        },
        "[DEMO] Record critic measurement",
    )
    rebind1 = _run_vpr_cli(
        fixture.repo,
        fixture.env,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
    )
    assert rebind1.returncode == 0, rebind1.stdout + rebind1.stderr
    payload1 = json.loads(rebind1.stdout)
    assert payload1["status"] == "PASS"
    assert payload1["rebound"] is True
    assert payload1["repository_sha"] == sha2
    assert payload1["verified_code_sha"] == fixture.sha1
    assert payload1["rebound_from_sha"] == fixture.sha1

    sha3 = _write_and_commit(
        fixture.repo,
        fixture.env,
        {
            ".devtool/GATE_LEDGER.md": (
                "# Gate Ledger\n\n- Gate 1: PASS\n- Gate 4: PASS\n"
            )
        },
        "[DEMO] Update gate ledger",
    )
    rebind2 = _run_vpr_cli(
        fixture.repo,
        fixture.env,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
    )
    assert rebind2.returncode == 0, rebind2.stdout + rebind2.stderr
    payload2 = json.loads(rebind2.stdout)
    assert payload2["status"] == "PASS"
    assert payload2["rebound"] is True
    assert payload2["repository_sha"] == sha3
    assert payload2["verified_code_sha"] == fixture.sha1
    assert payload2["rebound_from_sha"] == sha2
    assert payload2["code_tree_sha"] == fixture.receipt["code_tree_sha"]

    persisted = json.loads(fixture.receipt_path.read_text(encoding="utf-8"))
    assert persisted["repository_sha"] == sha3
    assert persisted["verified_code_sha"] == fixture.sha1
    assert persisted["rebound_from_sha"] == sha2
    assert persisted["code_tree_sha"] == fixture.receipt["code_tree_sha"]
    assert persisted["gate4_complete"] is True


def test_vlh_fr_04_rebind_rejects_critic_metadata_paired_with_modified_task_contract(
    certified_repo_template: _RebindRepoFixture,
    tmp_path: Path,
) -> None:
    """[VLH-FR-04] [Tier C - Integration] Fast-path Gate 4 rebinding rejects commits pairing critic_measurement.md with any modified contract or task file."""
    fixture = _clone_certified_repo(
        certified_repo_template, tmp_path, repo_name="repo_fr04"
    )
    receipt_before = fixture.receipt_path.read_bytes()

    _write_and_commit(
        fixture.repo,
        fixture.env,
        {
            ".devtool/epic/demo/critic_measurement.md": (
                "# Critic Measurement\n\n- Added alongside a contract edit.\n"
            ),
            ".devtool/epic/demo/task_01_demo.md": (
                '---\nid: "task_01_demo"\nstatus: "done"\n---\n\n'
                "# Task 01\n\n## Requirement Analysis\n\n"
                "Substantive contract body modification.\n"
            ),
        },
        "[DEMO] Edit critic measurement and task contract body",
    )

    rebind_proc = _run_vpr_cli(
        fixture.repo,
        fixture.env,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
    )
    assert rebind_proc.returncode == 1, rebind_proc.stdout + rebind_proc.stderr
    payload = json.loads(rebind_proc.stdout)
    assert payload["status"] == "REBIND_INELIGIBLE"
    assert payload["rebound"] is False
    assert "non_metadata_paths_changed" in payload["reason"]
    assert ".devtool/epic/demo/task_01_demo.md" in payload["reason"]
    assert fixture.receipt_path.read_bytes() == receipt_before


@pytest.mark.parametrize(
    ("critic_path", "contract_path", "contract_body"),
    [
        (
            ".devtool/epic/demo/critic_review.json",
            ".devtool/epic/demo/bdd_scenarios.md",
            "# Scenarios\n\n```gherkin\nScenario: [DEMO-HP-01] Amended\n  Given changed\n```\n",
        ),
        (
            ".devtool/epic/demo/critic_design.json",
            ".devtool/epic/demo/2026-12-16-demo-design.md",
            "# Design Spec\n\nSubstantive architecture requirement change.\n",
        ),
    ],
)
def test_vlh_fr_04_rebind_rejects_critic_json_paired_with_bdd_or_design_contract(
    certified_repo_template: _RebindRepoFixture,
    tmp_path: Path,
    critic_path: str,
    contract_path: str,
    contract_body: str,
) -> None:
    """[VLH-FR-04] [Tier C - Integration] Fast-path Gate 4 rebinding fails closed when critic JSON accompanies BDD or design spec changes."""
    fixture = _clone_certified_repo(
        certified_repo_template, tmp_path, repo_name="repo_fr04_contracts"
    )
    receipt_before = fixture.receipt_path.read_bytes()

    _write_and_commit(
        fixture.repo,
        fixture.env,
        {
            critic_path: '{"verdict": "PASS"}\n',
            contract_path: contract_body,
        },
        f"[DEMO] Mix {Path(critic_path).name} with {Path(contract_path).name}",
    )

    rebind_proc = _run_vpr_cli(
        fixture.repo,
        fixture.env,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
    )
    assert rebind_proc.returncode == 1, rebind_proc.stdout + rebind_proc.stderr
    payload = json.loads(rebind_proc.stdout)
    assert payload["status"] == "REBIND_INELIGIBLE"
    assert payload["rebound"] is False
    assert "non_metadata_paths_changed" in payload["reason"]
    assert contract_path in payload["reason"]
    assert fixture.receipt_path.read_bytes() == receipt_before
