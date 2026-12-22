"""End-to-end acceptance suite and Section 50 registration checks (MRTR Task 07).

Covers BDD scenarios:
- MRTR-HP-07: All seven MRTR test suites are registered in Section 50 of scripts/verify.sh and static verification passes
- MRTR-EC-07: End-to-end two-round Merged Red-Team pipeline preserves Gate 4 SHA and renders Gate 5 Red-Team Review + LCD summary
- MRTR-AR-05: Superseded task_04 backlog card is retired from .devtool/features/ and superseded by merged_red_team_review_consolidation and ADR 0002
- MRTR-FR-04: Combined fault guard enforces load-bearing cross-family exit 3, retired critic exit 2, and armed Full Auto oppose+Critical hard-halt simultaneously

Every runtime scenario executes inside a hermetic pytest `tmp_path` with `HOME`,
`REAL_HOME`, and `GIT_CONFIG_GLOBAL=/dev/null` isolated from the host environment
and zero live external LLM CLI calls.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import stat
import subprocess
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import vint_support

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
LIFECYCLE_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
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
TASK_04_BACKLOG = (
    REPO_ROOT
    / ".devtool"
    / "features"
    / "task_04_drop_design_critic_fold_into_principal_review.md"
)
VERIFY_REGISTRY_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "scripts"
    / "verify_polyglot_registry.py"
)

for _mod_dir in (SCRIPTS_DIR, LIFECYCLE_SCRIPTS_DIR):
    if str(_mod_dir) not in sys.path:
        sys.path.insert(0, str(_mod_dir))

import full_auto_mode as fam  # noqa: E402
import lifecycle_runner as lr  # noqa: E402

SECTION_50_ENTRY = re.compile(
    r'\(\s*"50"\s*,\s*"pytest"\s*,\s*"([^"]+)"\s*,\s*20\s*,\s*False\s*\)'
)
EXPECTED_MRTR_SUITES: tuple[str, ...] = (
    "tests/test_mrtr_config_and_limits_integration.py",
    "tests/test_mrtr_audit_and_fallback_integration.py",
    "tests/test_mrtr_cross_family_routing_integration.py",
    "tests/test_mrtr_prompts_and_symmetry_integration.py",
    "tests/test_mrtr_full_auto_oppose_and_stamp_integration.py",
    "tests/test_mrtr_docs_and_stage1_pointer_integration.py",
    "tests/test_mrtr_e2e_acceptance.py",
)
PROVIDER_CLIS: tuple[str, ...] = (
    "claude",
    "codex",
    "kiro",
    "kiro-cli",
    "agy",
    "ollama",
)
_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
ROUND_2_OBJECTION = "Retry backoff ceiling remains hardcoded to 3 without jitter."
CRITICAL_OBJECTION = "Unauthenticated rule override bypasses Gate 4 safety boundary."


def _rer() -> Any:
    return vint_support.load_script_module("run_external_review")


def _hermetic_env(base_dir: Path) -> dict[str, str]:
    home = base_dir / "home"
    home.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env.pop("AGY_PROFILE", None)
    env.pop("ANTIGRAVITY_PROFILE", None)
    env.update(
        {
            "HOME": str(home),
            "REAL_HOME": str(home),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "D3NEXUS_HEAVY_QUALITY_SLOTS": "0",
            "GIT_AUTHOR_NAME": "MRTR E2E Test",
            "GIT_AUTHOR_EMAIL": "mrtr-e2e@example.com",
            "GIT_COMMITTER_NAME": "MRTR E2E Test",
            "GIT_COMMITTER_EMAIL": "mrtr-e2e@example.com",
        }
    )
    return env


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Keep HOME, REAL_HOME, and git configuration strictly inside `tmp_path`."""
    env = _hermetic_env(tmp_path)
    for var in (*_AMBIENT_GIT_VARS, "AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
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
    return env


@pytest.fixture
def provider_starts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Fail-trip shims on PATH so any live provider CLI invocation creates a marker file."""
    shims = tmp_path / "provider-shims"
    shims.mkdir()
    marker = tmp_path / "provider-started"
    for cli in PROVIDER_CLIS:
        shim = shims / cli
        shim.write_text(f"#!/bin/sh\necho {cli} >> '{marker}'\nexit 99\n", "utf-8")
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{shims}:{os.environ['PATH']}")
    yield marker


def _git(repo: Path, env: Mapping[str, str], *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env=dict(env),
    )
    return proc.stdout.strip()


def _commit_files(
    repo: Path,
    env: Mapping[str, str],
    files: Mapping[str, str],
    message: str,
) -> str:
    for rel_path, content in files.items():
        target = repo / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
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


def _write_personas(home: Path, priority: list[str]) -> None:
    cfg_path = home / ".d3nexus" / "personas.json"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        json.dumps(
            {"schema_version": 1, "review": {"provider_priority": priority}},
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _passing_quota(provider: str) -> dict[str, Any]:
    if provider == "kiro":
        return {
            "status": "ACTIVE",
            "creditsPool": {"fraction": 0.9, "remaining": 900.0, "limit": 1000.0},
        }
    if provider == "agy":
        return {
            "status": "ACTIVE",
            "success": True,
            "gemini5h": {"fraction": 0.9},
            "argonWeekly": {"fraction": 0.9},
            "claude5h": {"fraction": 0.9},
        }
    return {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.9},
        "geminiWeekly": {"fraction": 0.9},
    }


def _exhausted_quota(provider: str) -> dict[str, Any]:
    if provider == "kiro":
        return {
            "status": "EXHAUSTED",
            "creditsPool": {"fraction": 0.0, "remaining": 0.0, "limit": 1000.0},
        }
    return {
        "status": "EXHAUSTED",
        "gemini5h": {"fraction": 0.0},
        "geminiWeekly": {"fraction": 0.0},
    }


def _hld_text(
    epic_slug: str = "demo", *, design_model: str = "gemini-4-carbon-high"
) -> str:
    return (
        f"# {epic_slug} High-Level Design\n\n"
        "## Meta Data\n\n"
        f"- **Epic name**: `{epic_slug}`\n"
        "- **Status**: In Progress\n"
        "- **Change kind**: feature\n"
        f"- **Design model**: `{design_model}`\n\n"
        "## Least-Confident Decisions\n\n"
        "### LCD-1: Engine lock ordering\n\n"
        "- **Assumption**: Single writer lock orders engine cache updates.\n"
        "- **If wrong**: Concurrent readers observe torn entries.\n"
        "- **Tasks**: `task_01_engine`\n\n"
        "### LCD-2: Retry backoff ceiling\n\n"
        "- **Assumption**: Bounded retry cap keeps latency predictable.\n"
        "- **If wrong**: Tail latency spikes under transient errors.\n"
        "- **Tasks**: `task_01_engine`\n\n"
        "### LCD-3: Audit log truncation\n\n"
        "- **Assumption**: Truncating stale records preserves replay order.\n"
        "- **If wrong**: Replay diverges after restart.\n"
        "- **Tasks**: `none`\n"
    )


def _task_contract(
    task_id: str, *, allowed: list[str], review_tier: str = "full"
) -> str:
    allowed_lines = "\n".join(f"- `{path}`" for path in allowed)
    return (
        "---\n"
        f'id: "{task_id}"\n'
        'status: "todo"\n'
        'priority: "high"\n'
        'epic: "demo"\n'
        f'review_tier: "{review_tier}"\n'
        "---\n\n"
        f"# {task_id}\n\n"
        "## Files\n\n"
        "Allowed files:\n"
        f"{allowed_lines}\n\n"
        "## Definition of Done\n\n"
        "- [x] Implemented and verified (V1)\n"
    )


def _line_starting(output: str, prefix: str) -> str:
    return next(line for line in output.splitlines() if line.startswith(prefix))


def _make_e2e_repo(
    tmp_path: Path,
    env: Mapping[str, str],
    *,
    with_quality_registry: bool = True,
    with_load_bearing_charter: bool = False,
    allowed_files: list[str] | None = None,
) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, env, "init", "-q", "-b", "main")

    ticks = "`" * 3
    base_files: dict[str, str] = {
        "src/engine.py": "MAX_RETRIES = 0\n\ndef run_engine() -> int:\n    return MAX_RETRIES\n",
        "tests/test_engine.py": "# [DEMO-HP-01]\ndef test_engine() -> None:\n    assert True\n",
        ".devtool/epic/demo/demo.md": _hld_text("demo"),
        ".devtool/epic/demo/bdd_scenarios.md": (
            f"# Scenarios\n\n{ticks}gherkin\n"
            "Scenario: [DEMO-HP-01] [Tier C - Integration] Engine baseline\n"
            "  Given a baseline engine\n"
            f"{ticks}\n"
        ),
        ".devtool/epic/demo/task_01_engine.md": _task_contract(
            "task_01_engine",
            allowed=allowed_files or ["src/engine.py"],
        ),
    }
    if with_quality_registry:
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
        base_files[".agents/quality/check_quality.json"] = (
            json.dumps(registry, indent=2) + "\n"
        )
        base_files[".agents/quality/python-quality.json"] = (
            json.dumps(manifest, indent=2) + "\n"
        )
    if with_load_bearing_charter:
        charter = {
            "schema_version": 1,
            "tier": "oss",
            "load_bearing_paths": ["rules/**"],
            "behaviour_doc_paths": ["rules/**/*.md"],
            "max_epics_awaiting_finish": 3,
        }
        base_files[".agents/config/charter.json"] = json.dumps(charter, indent=2) + "\n"
        base_files["rules/CRITICAL_RULES.md"] = (
            "# Critical Rules\n\n1. Mandatory quality gate.\n"
        )

    _commit_files(repo, env, base_files, "Base commit on main")
    _git(repo, env, "checkout", "-q", "-b", "epic/demo")
    return repo


def test_mrtr_hp_07_all_seven_mrtr_suites_registered_in_verify_sh_section_50(
    tmp_path: Path,
) -> None:
    """[MRTR-HP-07] [Tier C - Integration] All seven MRTR test suites are registered in Section 50 of scripts/verify.sh and static verification passes."""
    text = VERIFY_SH.read_text(encoding="utf-8")
    registered = SECTION_50_ENTRY.findall(text)
    on_disk = sorted(
        path.relative_to(REPO_ROOT).as_posix()
        for path in (REPO_ROOT / "tests").glob("test_mrtr_*.py")
    )

    assert registered, 'no ("50", "pytest", ..., 20, False) entry found in verify.sh'
    assert tuple(registered) == EXPECTED_MRTR_SUITES
    assert sorted(registered) == on_disk
    assert {path: text.count(f'"{path}"') for path in EXPECTED_MRTR_SUITES} == (
        dict.fromkeys(EXPECTED_MRTR_SUITES, 1)
    )
    assert [path for path in registered if not (REPO_ROOT / path).is_file()] == []

    proc = subprocess.run(
        ["bash", "scripts/verify.sh", "--static-only", "--quiet"],
        cwd=REPO_ROOT,
        env=_hermetic_env(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "PASS — safe to publish" in proc.stdout


def test_mrtr_ec_07_two_round_merged_red_team_pipeline_preserves_gate4_sha_and_renders_gate5_block(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_env: dict[str, str],
    provider_starts: Path,
) -> None:
    """[MRTR-EC-07] [Tier C - Integration] End-to-end two-round Merged Red-Team pipeline preserves Gate 4 SHA and renders Gate 5 Red-Team Review + LCD summary."""
    home = Path(isolated_env["HOME"])
    _write_personas(home, ["claude", "codex", "agy"])
    repo = _make_e2e_repo(tmp_path, isolated_env, with_quality_registry=True)

    _commit_files(
        repo,
        isolated_env,
        {
            "src/engine.py": (
                "MAX_RETRIES = 0\n\n"
                "def run_engine() -> int:\n"
                "    return MAX_RETRIES + 1\n"
            )
        },
        "[DEMO] Implement initial engine retry path",
    )

    rer = _rer()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(rer, "_binary_resolver_override", lambda _prov: True)

    round1_calls: list[str] = []

    def _round1_launcher(
        cmd: list[str],
        *,
        cwd: Path,
        env: Mapping[str, str],
        stdin_text: str,
        profile: str,
        via_ag_run: bool,
        timeout: int,
    ) -> tuple[int, str, str]:
        _ = (cwd, env, stdin_text, profile, via_ag_run, timeout)
        round1_calls.append(Path(cmd[0]).name)
        reply = (
            "Position: concerns\n"
            "Strongest-Objection: Retry counter lacks an upper bound in src/engine.py.\n"
            "Top-3-Risks:\n"
            "1. Unbounded retry loop on transient failure.\n"
            "2. Lock re-entry under exception path.\n"
            "3. Missing metric flush on timeout.\n"
            "Verdict: CHANGES REQUIRED\n"
            "[Important] src/engine.py:3 — Retry loop lacks max attempt cap. "
            "Proposed: Set MAX_RETRIES = 3 and enforce cap.\n"
        )
        return 0, reply, ""

    monkeypatch.setattr(rer, "_quota_fetcher_override", _passing_quota)
    monkeypatch.setattr(rer, "_launcher_override", _round1_launcher)
    rc1 = rer.main(
        [
            "run",
            "--kind",
            "code",
            "--epic-dir",
            "demo",
            "--base",
            "main",
            "--auto-quota",
            "--no-receipt-check",
            "--strict-cross-family",
        ]
    )
    assert rc1 == 1
    assert round1_calls == ["claude"]

    fix_sha = _commit_files(
        repo,
        isolated_env,
        {
            "src/engine.py": (
                "MAX_RETRIES = 3\n\ndef run_engine() -> int:\n    return MAX_RETRIES\n"
            )
        },
        "[DEMO] Cap engine retries at MAX_RETRIES = 3",
    )
    rc_dec = rer.main(
        [
            "record-decision",
            "--kind",
            "code",
            "--epic-dir",
            "demo",
            "--round",
            "1",
            "--finding",
            "1",
            "--decision",
            f"fixed in {fix_sha[:7]}",
        ]
    )
    assert rc_dec == 0
    _git(repo, isolated_env, "add", ".devtool/epic/demo/review_results.md")
    _git(
        repo,
        isolated_env,
        "commit",
        "-q",
        "-m",
        "[DEMO] Record Round 1 code review decision",
    )

    round2_prompts: list[str] = []
    round2_calls: list[str] = []

    def _round2_quota(provider: str) -> dict[str, Any]:
        if provider == "claude":
            return _exhausted_quota("claude")
        return _passing_quota(provider)

    def _round2_launcher(
        cmd: list[str],
        *,
        cwd: Path,
        env: Mapping[str, str],
        stdin_text: str,
        profile: str,
        via_ag_run: bool,
        timeout: int,
    ) -> tuple[int, str, str]:
        _ = (cwd, env, profile, via_ag_run, timeout)
        round2_calls.append(Path(cmd[0]).name)
        round2_prompts.append(stdin_text)
        reply = (
            "Position: concerns\n"
            f"Strongest-Objection: {ROUND_2_OBJECTION}\n"
            "Top-3-Risks:\n"
            "1. Thundering herd without backoff jitter.\n"
            "2. Unlogged dropped retries on shutdown.\n"
            "3. Single global retry cap shared across callers.\n"
            "Verdict: PASS\n"
        )
        return 0, reply, ""

    monkeypatch.setattr(rer, "_quota_fetcher_override", _round2_quota)
    monkeypatch.setattr(rer, "_launcher_override", _round2_launcher)
    rc2 = rer.main(
        [
            "run",
            "--kind",
            "code",
            "--epic-dir",
            "demo",
            "--base",
            "main",
            "--auto-quota",
            "--no-receipt-check",
            "--strict-cross-family",
        ]
    )
    assert rc2 == 0
    assert round2_calls == ["codex"]
    assert len(round2_prompts) == 1
    assert "Verify-Then-Close" in round2_prompts[0]
    assert (
        "4. **Shared-State & Sibling-Reader/Writer Symmetry Rule**:"
        in round2_prompts[0]
    )

    _git(repo, isolated_env, "add", ".devtool/epic/demo/review_results.md")
    _git(
        repo,
        isolated_env,
        "commit",
        "-q",
        "-m",
        "[DEMO] Record Round 2 converged code review",
    )
    post_round2_head = _git(repo, isolated_env, "rev-parse", "HEAD")

    review_log = (repo / ".devtool" / "epic" / "demo" / "review_results.md").read_text(
        encoding="utf-8"
    )
    assert "- **Family**: anthropic" in review_log
    assert "- **Family**: openai" in review_log
    assert f"- **Strongest-Objection**: {ROUND_2_OBJECTION}" in review_log

    audit_proc = vint_support.run_script(
        "audit_epic.py", "--epic-dir", "demo", "--base", "main", cwd=repo
    )
    assert audit_proc.returncode == 0, audit_proc.stdout + audit_proc.stderr
    human_read_line = _line_starting(audit_proc.stdout, "HUMAN_READ_REQUIRED:")
    assert human_read_line == "HUMAN_READ_REQUIRED: yes reasons=review-concerns"
    assert "same-family-review" not in human_read_line
    assert "review-missing" not in human_read_line
    audit_receipt = json.loads(
        (repo / "build" / "quality" / "epic_audit.json").read_text(encoding="utf-8")
    )
    assert audit_receipt["reasons"] == ["review-concerns"]

    reg_file = repo / ".agents" / "quality" / "check_quality.json"
    exec_proc = _run_cli(
        VERIFY_REGISTRY_SCRIPT,
        repo,
        isolated_env,
        [str(reg_file), "--profile", "epic", "--execute", "--base-ref", "main"],
    )
    assert exec_proc.returncode == 0, exec_proc.stdout + exec_proc.stderr
    with patch.dict(os.environ, isolated_env):
        vint_support.write_proof_receipt(repo, base="main")
    mark_proc = _run_cli(
        VERIFY_REGISTRY_SCRIPT,
        repo,
        isolated_env,
        ["--mark-gate4-complete", "--base-ref", "main"],
    )
    assert mark_proc.returncode == 0, mark_proc.stdout + mark_proc.stderr

    gate4_receipt = json.loads(
        (repo / "build" / "quality" / "gate4_receipt.json").read_text(encoding="utf-8")
    )
    assert gate4_receipt["gate4_complete"] is True
    assert gate4_receipt["repository_sha"] == post_round2_head
    assert _git(repo, isolated_env, "rev-parse", "HEAD") == post_round2_head
    assert not (repo / ".devtool" / "epic" / "demo" / "critic_review.json").exists()
    assert not (repo / ".devtool" / "epic" / "demo" / "critic_design.json").exists()

    review_report_proc = vint_support.run_script(
        "run_external_review.py",
        "review-report",
        "--epic-dir",
        "demo",
        "--base",
        "main",
        cwd=repo,
    )
    critic_report_proc = vint_support.run_script(
        "run_external_review.py",
        "critic-report",
        "--epic-dir",
        "demo",
        "--base",
        "main",
        cwd=repo,
    )
    assert review_report_proc.returncode == 0, review_report_proc.stderr
    assert critic_report_proc.returncode == 0, critic_report_proc.stderr
    assert review_report_proc.stdout == critic_report_proc.stdout

    report_lines = review_report_proc.stdout.splitlines()
    assert "**Red-Team Review**" in report_lines
    assert "**Least-Confident Decisions**" in report_lines
    assert f"  - Strongest objection: {ROUND_2_OBJECTION}" in report_lines
    assert "- LCD-1: Engine lock ordering" in report_lines
    assert "- LCD-2: Retry backoff ceiling" in report_lines
    assert "- LCD-3: Audit log truncation" in report_lines
    assert not provider_starts.exists()


def test_mrtr_ar_05_superseded_task_04_retired_by_epic_b_and_adr_0002() -> None:
    """[MRTR-AR-05] [Tier C - Integration] Superseded task_04 backlog card is retired from .devtool/features/ and superseded by merged_red_team_review_consolidation and ADR 0002."""
    assert not TASK_04_BACKLOG.exists(), (
        f"Superseded backlog card still exists: {TASK_04_BACKLOG}"
    )
    assert ADR_0002_PATH.is_file(), f"Missing ADR 0002: {ADR_0002_PATH}"
    assert EPIC_B_HLD_PATH.is_file(), f"Missing Epic B HLD: {EPIC_B_HLD_PATH}"

    adr_text = ADR_0002_PATH.read_text(encoding="utf-8")
    hld_text = EPIC_B_HLD_PATH.read_text(encoding="utf-8")
    assert "task_04" in adr_text
    assert "Option A" in adr_text
    assert "full consolidation" in adr_text.lower()
    assert "`accepted`" in adr_text
    assert "task_04_drop_design_critic_fold_into_principal_review.md" in hld_text
    assert "ADR 0002" in hld_text
    assert "full consolidation" in hld_text.lower()


def test_mrtr_fr_04_combined_fault_guard_load_bearing_exit3_retired_critic_exit2_and_full_auto_oppose_halt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    provider_starts: Path,
) -> None:
    """[MRTR-FR-04] [Tier C - Integration] Combined fault guard enforces load-bearing cross-family exit 3, retired critic exit 2, and armed Full Auto oppose+Critical hard-halt simultaneously."""
    home = Path(isolated_env["HOME"])
    _write_personas(home, ["claude", "codex", "kiro", "agy"])
    repo = _make_e2e_repo(
        tmp_path,
        isolated_env,
        with_quality_registry=False,
        with_load_bearing_charter=True,
        allowed_files=["rules/CRITICAL_RULES.md"],
    )
    _commit_files(
        repo,
        isolated_env,
        {
            "rules/CRITICAL_RULES.md": (
                "# Critical Rules\n\n1. Mandatory quality gate.\n"
                "2. Load-bearing cross-family rule.\n"
            )
        },
        "[DEMO] Update load-bearing critical rules",
    )

    fam.arm_full_auto(repo, epics=["demo"], base_branch="main")
    assert fam.is_full_auto_armed(repo, "demo") is True

    rer = _rer()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(rer, "_binary_resolver_override", lambda _prov: True)

    launched_step1_and_2: list[str] = []

    def _only_agy_quota(provider: str) -> dict[str, Any]:
        if provider == "agy":
            return _passing_quota("agy")
        return _exhausted_quota(provider)

    def _forbid_launch(
        cmd: list[str],
        *,
        cwd: Path,
        env: Mapping[str, str],
        stdin_text: str,
        profile: str,
        via_ag_run: bool,
        timeout: int,
    ) -> tuple[int, str, str]:
        _ = (cwd, env, stdin_text, profile, via_ag_run, timeout)
        launched_step1_and_2.append(Path(cmd[0]).name)
        raise AssertionError(f"Unexpected provider launch: {cmd!r}")

    monkeypatch.setattr(rer, "_quota_fetcher_override", _only_agy_quota)
    monkeypatch.setattr(rer, "_launcher_override", _forbid_launch)

    capsys.readouterr()
    rc_step1 = rer.main(
        [
            "run",
            "--kind",
            "code",
            "--epic-dir",
            "demo",
            "--base",
            "main",
            "--auto-quota",
            "--no-receipt-check",
            "--strict-cross-family",
        ]
    )
    out_step1 = capsys.readouterr()
    assert rc_step1 == 3, out_step1.err
    assert launched_step1_and_2 == []
    assert "same-family fallback forbidden" in out_step1.err
    assert "agy" in out_step1.err

    capsys.readouterr()
    rc_step2 = rer.main(
        [
            "run",
            "--kind",
            "critic",
            "--epic-dir",
            "demo",
            "--base",
            "main",
        ]
    )
    out_step2 = capsys.readouterr()
    assert rc_step2 == 2, out_step2.err
    assert "retired under ADR 0002" in out_step2.err
    assert launched_step1_and_2 == []
    assert not (repo / ".devtool" / "epic" / "demo" / "critic_review.json").exists()

    def _oppose_critical_launcher(
        cmd: list[str],
        *,
        cwd: Path,
        env: Mapping[str, str],
        stdin_text: str,
        profile: str,
        via_ag_run: bool,
        timeout: int,
    ) -> tuple[int, str, str]:
        _ = (cwd, env, stdin_text, profile, via_ag_run, timeout)
        assert Path(cmd[0]).name == "claude"
        reply = (
            "Position: oppose\n"
            f"Strongest-Objection: {CRITICAL_OBJECTION}\n"
            "Top-3-Risks:\n"
            "1. Gate 4 bypass on load-bearing rule edits.\n"
            "Verdict: CHANGES REQUIRED\n"
            "[Critical] rules/CRITICAL_RULES.md:2 — Unauthenticated rule override weakens Gate 4. "
            "Proposed: Restore mandatory cross-family gate clause.\n"
        )
        return 0, reply, ""

    monkeypatch.setattr(rer, "_quota_fetcher_override", _passing_quota)
    monkeypatch.setattr(rer, "_launcher_override", _oppose_critical_launcher)

    real_subprocess_run = subprocess.run

    def _intercept_runner_subprocess(
        cmd: list[str] | str, *args: Any, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        if (
            isinstance(cmd, list)
            and len(cmd) >= 3
            and str(cmd[1]).endswith("run_external_review.py")
            and cmd[2] == "run"
        ):
            buf_out = io.StringIO()
            buf_err = io.StringIO()
            with (
                contextlib.redirect_stdout(buf_out),
                contextlib.redirect_stderr(buf_err),
            ):
                code = rer.main([*cmd[2:], "--no-receipt-check"])
            return subprocess.CompletedProcess(
                cmd, code, buf_out.getvalue(), buf_err.getvalue()
            )
        return real_subprocess_run(cmd, *args, **kwargs)

    runner = lr.LifecycleRunner(
        root=repo,
        epic_slug="demo",
        config=lr.RunnerConfig(base_branch="main", real_home=home),
    )

    def _forbid_arbiter(*_a: Any, **_kw: Any) -> Any:
        raise AssertionError("Role 2.1 Arbiter must not run on REVIEW_OPPOSE_CRITICAL")

    monkeypatch.setattr(runner, "_draft_fix_plan", _forbid_arbiter)
    monkeypatch.setattr(lr.subprocess, "run", _intercept_runner_subprocess)

    step3_ok = runner.step_cross_model_review()
    assert step3_ok is False
    state = fam.read_full_auto_state(repo)
    assert state["armed"] is False
    assert state["disarmed_reason"] == "REVIEW_OPPOSE_CRITICAL"
    assert runner.state.halt_reason == "REVIEW_OPPOSE_CRITICAL"
    assert not provider_starts.exists()


class TestMrtrEndToEndAcceptanceIntegration:
    """[MRTR-EC-07] [MRTR-FR-04] Additional end-to-end boundary checks for Gate 5 reports and retired critic commands."""

    def test_mrtr_ec_07_doc_only_review_report_and_critic_report_parity(
        self,
        tmp_path: Path,
        isolated_env: dict[str, str],
        provider_starts: Path,
    ) -> None:
        """[MRTR-EC-07] [Tier C - Integration] review-report and critic-report stay identical on doc-only branches and exit 2 on missing epics."""
        repo = _make_e2e_repo(tmp_path, isolated_env, with_quality_registry=False)
        _commit_files(
            repo,
            isolated_env,
            {"docs/notes.md": "# Notes\n\nNon-production documentation note.\n"},
            "[DEMO] Add non-production note",
        )
        review_proc = vint_support.run_script(
            "run_external_review.py",
            "review-report",
            "--epic-dir",
            "demo",
            "--base",
            "main",
            cwd=repo,
        )
        critic_proc = vint_support.run_script(
            "run_external_review.py",
            "critic-report",
            "--epic-dir",
            "demo",
            "--base",
            "main",
            cwd=repo,
        )
        assert review_proc.returncode == 0, review_proc.stderr
        assert critic_proc.returncode == 0, critic_proc.stderr
        assert review_proc.stdout == critic_proc.stdout
        assert "**Red-Team Review**" in review_proc.stdout
        assert "not required — no production change" in review_proc.stdout
        assert "- LCD-1: Engine lock ordering" in review_proc.stdout

        missing_proc = vint_support.run_script(
            "run_external_review.py",
            "review-report",
            "--epic-dir",
            "nonexistent_epic",
            "--base",
            "main",
            cwd=repo,
        )
        assert missing_proc.returncode == 2
        assert not provider_starts.exists()

    def test_mrtr_fr_04_retired_critic_subcommands_fail_closed_without_provider_calls(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        isolated_env: dict[str, str],
        capsys: pytest.CaptureFixture[str],
        provider_starts: Path,
    ) -> None:
        """[MRTR-FR-04] [Tier C - Integration] Retired critic-eligibility, critic-decision, and design critic invocations exit 2 with ADR 0002 error."""
        repo = _make_e2e_repo(tmp_path, isolated_env, with_quality_registry=False)
        rer = _rer()
        monkeypatch.chdir(repo)

        def _forbid(*_a: Any, **_kw: Any) -> Any:
            raise AssertionError("Retired critic command must never launch a provider")

        monkeypatch.setattr(rer, "_launcher_override", _forbid)
        for argv in (
            [
                "run",
                "--kind",
                "critic",
                "--target",
                "design",
                "--epic-dir",
                "demo",
                "--base",
                "main",
            ],
            ["critic-eligibility", "--epic-dir", "demo"],
            ["critic-decision", "--epic-dir", "demo", "--decision", "overrule"],
        ):
            capsys.readouterr()
            rc = rer.main(argv)
            captured = capsys.readouterr()
            assert rc == 2, f"{argv}: {captured.err}"
            assert "retired under ADR 0002" in captured.err

        assert not provider_starts.exists()
