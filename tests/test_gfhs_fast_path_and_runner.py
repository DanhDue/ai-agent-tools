"""Integration and unit tests for Gate 4 code-tree equivalence fast-path,
polyglot/web host heavy-capability semaphore wiring, and lifecycle_runner fast-path.

Covers BDD scenarios:
- GFHS-HP-04: Complete Gate 4 receipt certification (--mark-gate4-complete) enables lifecycle_runner to skip redundant Gate 4 on AUTO_PASS_CLEAN while provider-only receipts remain ineligible
- GFHS-EC-04: Multi-commit .devtool and docs chain re-binds idempotently while preserving original verified_code_sha
- GFHS-ST-02: Source-file fix or epic BDD/task contract amendment invalidates code-tree equivalence and forces a full Gate 4 run
- GFHS-ST-03: Benign window.title mutation during review restores clean working tree so immediate Unit 1 receipt re-bind succeeds
- GFHS-ST-04: Queued polyglot provider refreshes quality_active.json heartbeat while waiting for a busy host heavy slot
- GFHS-AR-02: validate_web_quality shares the host flock pool across peer processes while nested child executions avoid self-deadlock at K=1 even with explicit D3NEXUS_LOCK_DIR
- GFHS-FR-04: --rebind-if-code-unchanged fails closed on dirty tracked files, non-ignored untracked test files, advanced base_ref commit, base_ref mismatch, or corrupt receipt
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

import vint_support

REPO_ROOT = Path(__file__).resolve().parents[1]
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
WEB_SCRIPTS = REPO_ROOT / "skills" / "web-quality-check" / "resources" / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
LIFECYCLE_SCRIPTS = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"

VERIFY_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"
WEB_SCRIPT = WEB_SCRIPTS / "validate_web_quality.py"
RUNNER_SCRIPT = LIFECYCLE_SCRIPTS / "lifecycle_runner.py"
EXT_REVIEW_SCRIPT = DEV_IMPL_SCRIPTS / "run_external_review.py"

for _p in (QC_SCRIPTS, WEB_SCRIPTS, DEV_IMPL_SCRIPTS, LIFECYCLE_SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def _load_module(name: str, path: Path) -> Any:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    if extra:
        env.update(extra)
    return env


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=True,
        env=_git_env(),
    ).stdout.strip()


def _git_porcelain_uall(root: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain", "-uall"],
        capture_output=True,
        text=True,
        check=True,
        env=_git_env(),
    ).stdout.strip()


def _reap_popen(*procs: subprocess.Popen[Any]) -> None:
    """Terminate and reap any still-running Popen handles without leaking orphans."""
    for proc in procs:
        if proc.poll() is None:
            with contextlib.suppress(OSError):
                proc.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=2.0)


def _init_gfhs_repo(
    repo: Path,
    *,
    base_branch: str = "develop",
    epic_slug: str = "demo",
    vscode_settings_bytes: bytes | None = None,
    host_heavy_concurrency: int | None = None,
    test_cmd: list[str] | None = None,
) -> dict[str, Any]:
    """Create an isolated git repo on a feature branch off base_branch with quality manifests."""
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", base_branch)
    _git(repo, "config", "user.email", "gfhs@example.com")
    _git(repo, "config", "user.name", "GFHS Test")

    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\n.devtool/review_config.json\nbuild/\n",
        encoding="utf-8",
    )
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "test_app.py").write_text(
        "# [DEMO-HP-01]\ndef test_demo_hp_01():\n    assert True\n",
        encoding="utf-8",
    )
    if vscode_settings_bytes is not None:
        settings_path = repo / ".vscode" / "settings.json"
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_bytes(vscode_settings_bytes)

    agents_dir = repo / ".agents" / "quality"
    agents_dir.mkdir(parents=True, exist_ok=True)
    registry: dict[str, Any] = {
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
    if host_heavy_concurrency is not None:
        registry["host_heavy_concurrency"] = host_heavy_concurrency

    manifest = {
        "schema_version": 1,
        "capabilities": {
            "architecture": [sys.executable, "-c", "print('arch ok')"],
            "test": test_cmd or [sys.executable, "-c", "print('test ok')"],
        },
        "profiles": {
            "pr": ["test"],
            "epic": ["architecture", "test"],
            "release": ["architecture", "test"],
        },
    }
    reg_file = agents_dir / "check_quality.json"
    reg_file.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    (agents_dir / "python-quality.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )

    epic_dir = repo / ".devtool" / "epic" / epic_slug
    epic_dir.mkdir(parents=True, exist_ok=True)
    ticks = "`" * 3
    (epic_dir / f"{epic_slug}.md").write_text(
        f"# {epic_slug}\n\nIntegration test roots: tests\n\n"
        "Integration results: true -> build/demo.xml\n",
        encoding="utf-8",
    )
    (epic_dir / "bdd_scenarios.md").write_text(
        f"# Scenarios\n\n{ticks}gherkin\n"
        "Scenario: [DEMO-HP-01] [Tier C - Integration] Demo\n"
        "  Given a demo\n"
        f"{ticks}\n",
        encoding="utf-8",
    )
    (epic_dir / "design.md").write_text("# Spec\n", encoding="utf-8")
    (epic_dir / "task_01_demo.md").write_text(
        '---\nid: "task_01_demo"\nstatus: "done"\n---\n\n# Task 1\n',
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Base commit")
    base_sha = _git(repo, "rev-parse", "HEAD")

    _git(repo, "checkout", "-q", "-b", f"epic/{epic_slug}")
    (repo / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Implement feature")
    sha1 = _git(repo, "rev-parse", "HEAD")

    xml_path = repo / "build" / "demo.xml"
    xml_path.parent.mkdir(parents=True, exist_ok=True)
    xml_path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<testsuites>\n"
        '  <testsuite name="demo" tests="1">\n'
        '    <testcase name="test_demo_hp_01" classname="tests.test_app.TestDemo_Integration"/>\n'
        "  </testsuite>\n"
        "</testsuites>\n",
        encoding="utf-8",
    )

    return {
        "repo": repo,
        "reg_file": reg_file,
        "registry": registry,
        "base_branch": base_branch,
        "base_sha": base_sha,
        "sha1": sha1,
        "epic_slug": epic_slug,
    }


def _run_vpr_cli(
    repo: Path,
    args: list[str],
    *,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    merged_env = _git_env()
    merged_env.pop("PYTEST_CURRENT_TEST", None)
    merged_env.pop("D3NEXUS_HOST_LOAD_MAX", None)
    merged_env.pop("D3NEXUS_HOST_MEMORY_GATE", None)
    merged_env.setdefault("D3NEXUS_HOST_LOAD_MAX", "0")
    merged_env.setdefault("D3NEXUS_HOST_MEMORY_GATE", "0")
    if extra_env:
        merged_env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
        env=merged_env,
    )


def _create_complete_receipt(
    repo: Path,
    reg_file: Path,
    *,
    base_ref: str = "develop",
    profile: str = "epic",
) -> dict[str, Any]:
    exec_proc = _run_vpr_cli(
        repo,
        [str(reg_file), "--profile", profile, "--execute", "--base-ref", base_ref],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert exec_proc.returncode == 0, exec_proc.stdout + exec_proc.stderr
    vint_support.write_proof_receipt(repo, base=base_ref)
    mark_proc = _run_vpr_cli(
        repo,
        ["--mark-gate4-complete", "--base-ref", base_ref],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert mark_proc.returncode == 0, mark_proc.stdout + mark_proc.stderr
    receipt_path = repo / "build" / "quality" / "gate4_receipt.json"
    data = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert data["gate4_complete"] is True
    return data


def _write_clean_review_results(repo: Path, epic_slug: str = "demo") -> Path:
    review_md = repo / ".devtool" / "epic" / epic_slug / "review_results.md"
    review_md.write_text(
        "# Code Review\n\n## Round 1\n\n- **Status**: completed\n- **Verdict**: PASS\n\n"
        "| # | Severity | Target | Problem | Resolution |\n"
        "|---|---|---|---|---|\n",
        encoding="utf-8",
    )
    return review_md


def _fake_auto_pass_clean_subprocess(
    repo: Path | None = None,
    epic_slug: str = "demo",
) -> Any:
    real_run = subprocess.run

    def _side_effect(cmd: Any, **kwargs: Any) -> Any:
        cmd_list = [str(c) for c in cmd]
        if any("run_external_review.py" in c for c in cmd_list):
            if "run" in cmd_list:
                if repo is not None:
                    _write_clean_review_results(repo, epic_slug)
                return MagicMock(returncode=0, stdout="PASS\n", stderr="")
            if "triage" in cmd_list:
                return MagicMock(
                    returncode=0,
                    stdout="## Auto-Triage Gate\n\n- **Action**: AUTO_PASS_CLEAN\n",
                    stderr="",
                )
        return real_run(cmd, **kwargs)

    return _side_effect


def _install_fake_cli_bin(bin_dir: Path, cli_name: str, script_body: str) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    for tool in ("git", "bash", "cat", "sh", "true"):
        tool_path = shutil.which(tool)
        if tool_path is not None:
            link = bin_dir / tool
            if not link.exists():
                link.symlink_to(tool_path)
    py_link = bin_dir / "python3"
    if not py_link.exists():
        py_link.symlink_to(sys.executable)
    cli_path = bin_dir / cli_name
    cli_path.write_text(script_body, encoding="utf-8")
    cli_path.chmod(0o755)
    return cli_path


def _wait_for_path(path: Path, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return True
        time.sleep(0.01)
    return path.exists()


def _wait_for_condition(predicate: Any, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def test_gfhs_hp_04_receipt_code_tree_sha_and_runner_fast_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[GFHS-HP-04] [Tier C - Integration] Complete Gate 4 receipt certification (--mark-gate4-complete)
    enables lifecycle_runner to skip redundant Gate 4 on AUTO_PASS_CLEAN while provider-only receipts remain ineligible.
    """
    vpr = _load_module("verify_polyglot_registry", VERIFY_SCRIPT)
    lr = _load_module("lifecycle_runner", RUNNER_SCRIPT)

    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "0")

    ctx = _init_gfhs_repo(tmp_path / "repo_hp04", base_branch="develop")
    repo: Path = ctx["repo"]
    sha1: str = ctx["sha1"]

    cfg = lr.RunnerConfig(base_branch="develop")
    runner = lr.LifecycleRunner(root=repo, epic_slug="demo", config=cfg)

    prompt = runner._build_gate4_verifier_prompt(1)
    assert (
        "verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute --base-ref develop"
        in prompt
    )
    assert '"quality_check_report": "build/quality/gate4_receipt.json"' in prompt

    # Fallback check: repo without .agents/quality/check_quality.json preserves verify.sh --quiet
    no_reg_root = tmp_path / "no_reg_repo"
    (no_reg_root / ".devtool" / "epic" / "demo").mkdir(parents=True)
    fallback_runner = lr.LifecycleRunner(root=no_reg_root, epic_slug="demo")
    assert (
        "bash scripts/verify.sh --quiet"
        in fallback_runner._build_gate4_verifier_prompt(1)
    )

    # Provider execution alone writes gate4_receipt.json with gate4_complete=False
    exec_res = vpr.verify_polyglot_execution(
        registry_data=ctx["registry"],
        requested_profile="epic",
        repository_sha=sha1,
        repo_root=repo,
        base_ref="develop",
        execute=True,
    )
    assert exec_res["status"] == "PASS"

    receipt_path = repo / "build" / "quality" / "gate4_receipt.json"
    assert receipt_path.is_file()
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["repository_sha"] == sha1
    assert receipt["verified_code_sha"] == sha1
    assert (
        isinstance(receipt["code_tree_sha"], str)
        and len(receipt["code_tree_sha"]) == 64
    )
    assert receipt["base_ref"] == "develop"
    assert receipt["base_sha"] == ctx["base_sha"]
    assert receipt["merge_base_sha"] == ctx["base_sha"]
    assert receipt["gate4_complete"] is False

    # Provider-only receipt (gate4_complete=False) is rejected by --rebind-if-code-unchanged
    raw_before = receipt_path.read_bytes()
    inelig = vpr.rebind_gate4_receipt_if_code_unchanged(
        repo, profile="epic", base_ref="develop"
    )
    assert inelig["status"] == "REBIND_INELIGIBLE"
    assert inelig["rebound"] is False
    assert inelig["reason"] == "gate4_incomplete"
    assert receipt_path.read_bytes() == raw_before

    cli_inelig = _run_vpr_cli(
        repo,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert cli_inelig.returncode == 1
    assert json.loads(cli_inelig.stdout)["status"] == "REBIND_INELIGIBLE"

    # run_gate4 stamps mark_gate4_complete_on_receipt BEFORE sync_gate_ledger(4)
    ledger_saw_complete: list[bool] = []

    def _recording_sync_gate_ledger(
        gate_num: int, approved_text: str, by: str = "lifecycle_runner"
    ) -> bool:
        cur = json.loads(receipt_path.read_text(encoding="utf-8"))
        ledger_saw_complete.append(cur.get("gate4_complete") is True)
        return True

    pass_payload = json.dumps(
        {
            "candidate_sha": sha1,
            "verdict": "PASS",
            "audit_exit": 0,
            "quality_check_report": "build/quality/gate4_receipt.json",
            "failures": [],
        }
    )
    vint_support.write_proof_receipt(repo, base="develop", epic_dir="demo")
    with (
        patch.object(
            runner, "sync_gate_ledger", side_effect=_recording_sync_gate_ledger
        ),
        patch.object(
            runner.dispatcher,
            "dispatch",
            return_value=(0, f"```json\n{pass_payload}\n```\n", ""),
        ),
    ):
        ok, _ = runner.run_gate4()
        assert ok is True
    assert ledger_saw_complete == [True]

    certified = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert certified["gate4_complete"] is True
    assert isinstance(certified.get("gate4_completed_at"), float)

    # Review round writes review_results.md WITHOUT committing (matching live run_external_review.py run);
    # AUTO_PASS_CLEAN must commit ONLY review_results.md -> SHA_2 before fast-path receipt rebind.
    review_md = repo / ".devtool" / "epic" / "demo" / "review_results.md"
    assert not review_md.exists()
    assert _git(repo, "rev-parse", "HEAD") == sha1

    with (
        patch(
            "subprocess.run",
            side_effect=_fake_auto_pass_clean_subprocess(repo=repo, epic_slug="demo"),
        ),
        patch.object(
            runner, "run_gate4", return_value=(True, "Gate 4 PASS")
        ) as mock_g4,
        patch.object(runner, "sync_gate_ledger", return_value=True) as mock_sync,
    ):
        assert runner.step_cross_model_review() is True
        mock_g4.assert_not_called()
        mock_sync.assert_called_once()

    sha2 = _git(repo, "rev-parse", "HEAD")
    assert sha2 != sha1
    assert _git_porcelain_uall(repo) == ""
    assert (
        _git(repo, "diff", "--name-only", f"{sha1}..{sha2}")
        == ".devtool/epic/demo/review_results.md"
    )
    assert runner.state.active_stage == lr.StageName.AWAITING_FINISH.value
    assert runner.state.last_commit_sha == sha2

    rebound = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert rebound["repository_sha"] == sha2
    assert rebound["verified_code_sha"] == sha1
    assert rebound["rebound_from_sha"] == sha1
    assert rebound["code_tree_sha"] == receipt["code_tree_sha"]
    assert rebound["gate4_complete"] is True


def test_auto_pass_clean_commits_only_review_results_and_fails_closed_on_dirty_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: AUTO_PASS_CLEAN commits only review_results.md, leaves unrelated dirty files uncommitted,
    and falls back to full run_gate4() without mutating gate4_receipt.json.
    """
    lr = _load_module("lifecycle_runner", RUNNER_SCRIPT)

    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "0")

    ctx = _init_gfhs_repo(tmp_path / "repo_dirty_auto_pass", base_branch="develop")
    repo: Path = ctx["repo"]
    sha1: str = ctx["sha1"]

    _create_complete_receipt(repo, ctx["reg_file"], base_ref="develop")
    receipt_path = repo / "build" / "quality" / "gate4_receipt.json"
    receipt_before = receipt_path.read_bytes()

    # Introduce an unrelated dirty untracked file and dirty tracked file alongside uncommitted review_results.md
    (repo / "src" / "rogue.py").write_text("ROGUE = 1\n", encoding="utf-8")
    (repo / "src" / "app.py").write_text("VALUE = 99\n", encoding="utf-8")

    runner = lr.LifecycleRunner(
        root=repo,
        epic_slug="demo",
        config=lr.RunnerConfig(base_branch="develop"),
    )
    with (
        patch(
            "subprocess.run",
            side_effect=_fake_auto_pass_clean_subprocess(repo=repo, epic_slug="demo"),
        ),
        patch.object(
            runner, "run_gate4", return_value=(True, "Gate 4 PASS")
        ) as mock_g4,
    ):
        assert runner.step_cross_model_review() is True
        mock_g4.assert_called_once()

    sha2 = _git(repo, "rev-parse", "HEAD")
    assert sha2 != sha1
    assert (
        _git(repo, "diff", "--name-only", f"{sha1}..{sha2}")
        == ".devtool/epic/demo/review_results.md"
    )
    porcelain = _git_porcelain_uall(repo)
    assert "src/rogue.py" in porcelain
    assert "src/app.py" in porcelain
    assert "review_results.md" not in porcelain
    assert receipt_path.read_bytes() == receipt_before


def _run_gfhs_ec_04_multi_commit_metadata_chain_rebind_idempotent(
    tmp_path: Path,
) -> None:
    """[GFHS-EC-04] [Tier C - Integration] Multi-commit .devtool and docs chain re-binds idempotently
    while preserving original verified_code_sha.
    """
    vpr = _load_module("verify_polyglot_registry", VERIFY_SCRIPT)

    # Unit check allow/deny path classification
    for allowed in (
        ".devtool/epic/demo/review_results.md",
        ".devtool/epic/demo/principal_review.md",
        ".devtool/epic/demo/fix_plan_round1.md",
        ".devtool/epic/demo/fix_plan_round_2.md",
        ".devtool/GATE_LEDGER.md",
        ".devtool/PROJECT_LEDGER.md",
        ".devtool/state/quality_active.json",
        ".devtool/logs/runner.log",
        "docs/architecture/notes.md",
    ):
        assert vpr._is_rebind_allowed_metadata_path(allowed) is True, allowed

    for disallowed in (
        ".devtool/epic/demo/bdd_scenarios.md",
        ".devtool/epic/demo/demo.md",
        ".devtool/epic/demo/task_01_demo.md",
        ".devtool/epic/demo/manual_smoke_checklist.md",
        ".devtool/features/task_01_demo.md",
        "docs/superpowers/plans/2026-11-28-plan.md",
        "docs/superpowers/specs/design.md",
        "src/app.py",
        "tests/test_app.py",
        "../docs/notes.md",
        "/docs/notes.md",
    ):
        assert vpr._is_rebind_allowed_metadata_path(disallowed) is False, disallowed

    ctx = _init_gfhs_repo(tmp_path / "repo_ec04", base_branch="develop")
    repo: Path = ctx["repo"]
    sha1: str = ctx["sha1"]

    orig_receipt = _create_complete_receipt(repo, ctx["reg_file"], base_ref="develop")
    orig_code_tree_sha = orig_receipt["code_tree_sha"]
    assert orig_receipt["verified_code_sha"] == sha1

    # Commit SHA_2 modifies .devtool/epic/demo/review_results.md
    _write_clean_review_results(repo, "demo")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Add review results")
    sha2 = _git(repo, "rev-parse", "HEAD")

    rebind1 = _run_vpr_cli(
        repo,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert rebind1.returncode == 0, rebind1.stdout + rebind1.stderr
    p1 = json.loads(rebind1.stdout)
    assert p1["status"] == "PASS"
    assert p1["rebound"] is True
    assert p1["repository_sha"] == sha2
    assert p1["rebound_from_sha"] == sha1
    assert p1["verified_code_sha"] == sha1
    assert p1["code_tree_sha"] == orig_code_tree_sha

    # Commit SHA_3 modifies docs/architecture/notes.md
    notes_path = repo / "docs" / "architecture" / "notes.md"
    notes_path.parent.mkdir(parents=True, exist_ok=True)
    notes_path.write_text("# Architecture Notes\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Add architecture notes")
    sha3 = _git(repo, "rev-parse", "HEAD")

    rebind2 = _run_vpr_cli(
        repo,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert rebind2.returncode == 0, rebind2.stdout + rebind2.stderr
    p2 = json.loads(rebind2.stdout)
    assert p2["status"] == "PASS"
    assert p2["rebound"] is True
    assert p2["repository_sha"] == sha3
    assert p2["rebound_from_sha"] == sha2
    assert p2["verified_code_sha"] == sha1
    assert p2["code_tree_sha"] == orig_code_tree_sha

    persisted = json.loads(
        (repo / "build" / "quality" / "gate4_receipt.json").read_text(encoding="utf-8")
    )
    assert persisted["repository_sha"] == sha3
    assert persisted["rebound_from_sha"] == sha2
    assert persisted["verified_code_sha"] == sha1
    assert persisted["code_tree_sha"] == orig_code_tree_sha
    assert persisted["gate4_complete"] is True


def _run_gfhs_st_02_code_or_contract_edit_invalidates_rebind_and_forces_gate4(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[GFHS-ST-02] [Tier C - Integration] Source-file fix or epic BDD/task contract amendment
    invalidates code-tree equivalence and forces a full Gate 4 run.
    """
    lr = _load_module("lifecycle_runner", RUNNER_SCRIPT)
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "0")

    cases = [
        ("src_edit", "src/app.py", "VALUE = 3\n"),
        (
            "bdd_edit",
            ".devtool/epic/demo/bdd_scenarios.md",
            "# Scenarios\n\n```gherkin\nScenario: [DEMO-HP-01] Amended\n  Given changed\n```\n",
        ),
        (
            "task_edit",
            ".devtool/epic/demo/task_01_demo.md",
            '---\nid: "task_01_demo"\nstatus: "done"\n---\n\n# Task 1 Amended\n',
        ),
    ]
    for case_name, rel_path, new_content in cases:
        ctx = _init_gfhs_repo(tmp_path / f"repo_{case_name}", base_branch="develop")
        repo: Path = ctx["repo"]
        _create_complete_receipt(repo, ctx["reg_file"], base_ref="develop")
        receipt_path = repo / "build" / "quality" / "gate4_receipt.json"
        before_bytes = receipt_path.read_bytes()

        target = repo / rel_path
        target.write_text(new_content, encoding="utf-8")
        _write_clean_review_results(repo, "demo")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", f"[DEMO] Modify {rel_path}")

        rebind_proc = _run_vpr_cli(
            repo,
            ["--rebind-if-code-unchanged", "--base-ref", "develop"],
            extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
        )
        assert rebind_proc.returncode == 1, case_name
        payload = json.loads(rebind_proc.stdout)
        assert payload["status"] == "REBIND_INELIGIBLE", case_name
        assert payload["rebound"] is False, case_name
        assert receipt_path.read_bytes() == before_bytes, case_name

        runner = lr.LifecycleRunner(
            root=repo,
            epic_slug="demo",
            config=lr.RunnerConfig(base_branch="develop"),
        )
        with (
            patch("subprocess.run", side_effect=_fake_auto_pass_clean_subprocess()),
            patch.object(
                runner, "run_gate4", return_value=(True, "Gate 4 PASS")
            ) as mock_g4,
        ):
            assert runner.step_cross_model_review() is True, case_name
            mock_g4.assert_called_once()
            assert runner.state.active_stage == lr.StageName.AWAITING_FINISH.value


def _run_gfhs_st_03_benign_vscode_restore_enables_immediate_receipt_rebind(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[GFHS-ST-03] [Tier C - Integration] Benign window.title mutation during review restores
    clean working tree so immediate Unit 1 receipt re-bind succeeds.
    """
    rer = _load_module("run_external_review", EXT_REVIEW_SCRIPT)
    before_vscode_settings = (
        b'{\n  "editor.formatOnSave": true,\n  "window.title": "Original Title"\n}\n'
    )
    ctx = _init_gfhs_repo(
        tmp_path / "repo_st03",
        base_branch="develop",
        vscode_settings_bytes=before_vscode_settings,
    )
    repo: Path = ctx["repo"]
    sha1: str = ctx["sha1"]

    _create_complete_receipt(repo, ctx["reg_file"], base_ref="develop")

    bin_dir = tmp_path / "bin_st03"
    fake_codex = (
        "#!/bin/bash\n"
        "cat >/dev/null\n"
        "python3 - <<'PY'\n"
        "import json\n"
        "from pathlib import Path\n"
        "p = Path('.vscode/settings.json')\n"
        "data = json.loads(p.read_text(encoding='utf-8'))\n"
        "data['window.title'] = 'Mutated By IDE Hook'\n"
        "p.write_text(json.dumps(data, indent=4) + '\\n', encoding='utf-8')\n"
        "PY\n"
        'echo "Verdict: PASS"\n'
    )
    _install_fake_cli_bin(bin_dir, "codex", fake_codex)

    fake_home = tmp_path / "home_st03"
    fake_home.mkdir()
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "0")

    out, err = io.StringIO(), io.StringIO()
    prev_cwd = os.getcwd()
    os.chdir(repo)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = rer.main(
                [
                    "run",
                    "--kind",
                    "code",
                    "--epic-dir",
                    "demo",
                    "--base",
                    "develop",
                    "--cli",
                    "codex",
                ]
            )
    finally:
        os.chdir(prev_cwd)
    assert rc == 0, out.getvalue() + err.getvalue()

    # Verify .vscode/settings.json was restored byte-for-byte
    settings_path = repo / ".vscode" / "settings.json"
    assert settings_path.read_bytes() == before_vscode_settings

    # Commit review_results.md at SHA_2 and verify working tree is completely clean
    _git(repo, "add", ".devtool/epic/demo/review_results.md")
    _git(repo, "commit", "-q", "-m", "[DEMO] Commit clean code review")
    sha2 = _git(repo, "rev-parse", "HEAD")
    assert sha2 != sha1
    assert _git_porcelain_uall(repo) == ""

    # Immediate --rebind-if-code-unchanged must exit 0 and bind receipt to SHA_2
    rebind_proc = _run_vpr_cli(
        repo,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert rebind_proc.returncode == 0, rebind_proc.stdout + rebind_proc.stderr
    payload = json.loads(rebind_proc.stdout)
    assert payload["status"] == "PASS"
    assert payload["rebound"] is True
    assert payload["repository_sha"] == sha2
    assert payload["verified_code_sha"] == sha1

    receipt = json.loads(
        (repo / "build" / "quality" / "gate4_receipt.json").read_text(encoding="utf-8")
    )
    assert receipt["repository_sha"] == sha2
    assert receipt["verified_code_sha"] == sha1
    assert receipt["gate4_complete"] is True


def _run_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat(
    tmp_path: Path,
) -> None:
    """[GFHS-ST-04] [Tier C - Integration] Queued polyglot provider refreshes quality_active.json
    heartbeat while waiting for a busy host heavy slot.
    """
    lock_dir = tmp_path / "locks_st04"
    lock_dir.mkdir()
    holder_ready = tmp_path / "holder_ready"
    holder_released = tmp_path / "holder_released"
    release_trigger = tmp_path / "holder_release_trigger"
    ctx = _init_gfhs_repo(
        tmp_path / "repo_st04",
        base_branch="develop",
        host_heavy_concurrency=1,
    )
    repo: Path = ctx["repo"]
    reg_file: Path = ctx["reg_file"]
    qa_path = repo / ".devtool" / "state" / "quality_active.json"
    slot1_lock = lock_dir / "heavy_quality_slot_1.lock"

    holder_script = tmp_path / "hold_slot1.py"
    holder_script.write_text(
        "import fcntl, os, pathlib, sys, time\n"
        "lock_path = pathlib.Path(sys.argv[1])\n"
        "ready_path = pathlib.Path(sys.argv[2])\n"
        "qa_path = pathlib.Path(sys.argv[3])\n"
        "released_path = pathlib.Path(sys.argv[4])\n"
        "hold_sec = float(sys.argv[5])\n"
        "release_trigger = pathlib.Path(sys.argv[6])\n"
        "lock_path.parent.mkdir(parents=True, exist_ok=True)\n"
        "fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)\n"
        "fcntl.flock(fd, fcntl.LOCK_EX)\n"
        "ready_path.write_text('held', encoding='utf-8')\n"
        "deadline = time.monotonic() + 5.0\n"
        "while not qa_path.is_file() and time.monotonic() < deadline:\n"
        "    time.sleep(0.01)\n"
        "time.sleep(hold_sec)\n"
        "trigger_deadline = time.monotonic() + 10.0\n"
        "while not release_trigger.exists() and time.monotonic() < trigger_deadline:\n"
        "    time.sleep(0.01)\n"
        "released_path.write_text('released', encoding='utf-8')\n"
        "fcntl.flock(fd, fcntl.LOCK_UN)\n"
        "os.close(fd)\n",
        encoding="utf-8",
    )

    holder = subprocess.Popen(
        [
            sys.executable,
            str(holder_script),
            str(slot1_lock),
            str(holder_ready),
            str(qa_path),
            str(holder_released),
            "0.60",
            str(release_trigger),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert _wait_for_path(holder_ready, timeout=4.0)

        env = _git_env(
            {
                "D3NEXUS_LOCK_DIR": str(lock_dir),
                "D3NEXUS_HEAVY_QUALITY_SLOTS": "1",
                "D3NEXUS_HOST_LOAD_MAX": "0",
                "D3NEXUS_HOST_MEMORY_GATE": "0",
            }
        )
        env.pop("PYTEST_CURRENT_TEST", None)
        env.pop("D3NEXUS_HEAVY_SLOT_HELD_DIR", None)

        proc = subprocess.Popen(
            [
                sys.executable,
                str(VERIFY_SCRIPT),
                str(reg_file),
                "--profile",
                "pr",
                "--execute",
                "--base-ref",
                "develop",
                "--heartbeat-interval",
                "0.15",
            ],
            cwd=str(repo),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        observed_before_release = False
        try:

            def _saw_waiting_heartbeat() -> bool:
                nonlocal observed_before_release
                if not qa_path.is_file():
                    return False
                try:
                    qa = json.loads(qa_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    return False
                runs = qa.get("runs", {})
                if not isinstance(runs, dict):
                    return False
                for entry in runs.values():
                    if (
                        isinstance(entry, dict)
                        and entry.get("status") == "running"
                        and entry.get("waiting_for_host_slot") is True
                    ):
                        if not holder_released.exists():
                            observed_before_release = True
                        return True
                return False

            assert _wait_for_condition(_saw_waiting_heartbeat, timeout=5.0)
            assert observed_before_release is True
            release_trigger.write_text("go", encoding="utf-8")

            stdout, stderr = proc.communicate(timeout=10.0)
        finally:
            _reap_popen(proc)

        assert proc.returncode == 0, stdout + stderr
        payload = json.loads(stdout)
        assert payload["status"] == "PASS"
        assert "[waiting for host slot]" in stderr

        final_qa = json.loads(qa_path.read_text(encoding="utf-8"))
        final_runs = final_qa["runs"]
        assert any(
            r.get("status") == "passed" and r.get("waiting_for_host_slot") is False
            for r in final_runs.values()
        )
    finally:
        _reap_popen(holder)

    # Also verify HeavySlotAbortedError in _run_capability_subprocess returns clean FAIL
    vpr = _load_module("verify_polyglot_registry", VERIFY_SCRIPT)
    coord = vpr._QualityRunCoordinator(
        run_id="abort-test",
        repo_root=repo,
        profile="epic",
        epic_slug="demo",
        heartbeat_interval=0.1,
        step_total=1,
        ttl_sec=60,
    )
    coord.aborted = True
    log_dir = repo / "build" / "quality" / "abort_test"
    status, summary, _ = vpr._run_capability_subprocess(
        substituted_cmd=[sys.executable, "-c", "print('never')"],
        root=repo,
        run_log_file=log_dir / "run.log",
        compat_log_file=log_dir / "compat.log",
        coordinator=coord,
        provider_id="python-core",
        cap_name="test",
        step_idx=1,
        manifest_data=None,
        host_slot_count=1,
    )
    assert status == "FAIL"
    assert summary == "test: aborted by signal"


def _run_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock(
    tmp_path: Path,
) -> None:
    """[GFHS-AR-02] [Tier C - Integration] validate_web_quality shares the host flock pool
    across peer processes while nested child executions avoid self-deadlock at K=1 even with explicit D3NEXUS_LOCK_DIR.
    """
    shared_lock_dir = tmp_path / "shared_locks"
    shared_lock_dir.mkdir()

    # Part 1: Peer verify_polyglot_registry.py and validate_web_quality.run_capabilities() serialize strictly at K=1
    events_log = tmp_path / "peer_events.jsonl"
    critical_script = tmp_path / "critical_work.py"
    critical_script.write_text(
        "import json, os, pathlib, sys, time\n"
        "log_file = pathlib.Path(sys.argv[1])\n"
        "tag = sys.argv[2]\n"
        "sleep_sec = float(sys.argv[3])\n"
        "t0 = time.monotonic()\n"
        "time.sleep(sleep_sec)\n"
        "t1 = time.monotonic()\n"
        "held = os.environ.get('D3NEXUS_HEAVY_SLOT_HELD_DIR', '')\n"
        "with log_file.open('a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps({'tag': tag, 'start': t0, 'end': t1, 'held': held}) + '\\n')\n",
        encoding="utf-8",
    )

    peer_a_ctx = _init_gfhs_repo(
        tmp_path / "peer_a_repo",
        base_branch="develop",
        host_heavy_concurrency=1,
        test_cmd=[
            sys.executable,
            str(critical_script),
            str(events_log),
            "polyglot",
            "0.25",
        ],
    )

    peer_b_root = tmp_path / "peer_b_web"
    peer_b_root.mkdir()
    web_runner_script = tmp_path / "run_web_peer.py"
    web_runner_script.write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        f"sys.path.insert(0, {str(WEB_SCRIPTS)!r})\n"
        "import validate_web_quality as vwq\n"
        "manifest = {\n"
        "    'schema_version': 1,\n"
        "    'capabilities': {\n"
        "        'type_check': [sys.executable, '-c', 'print(1)'],\n"
        "        'lint': [sys.executable, '-c', 'print(2)'],\n"
        f"        'test_unit': [sys.executable, {str(critical_script)!r}, {str(events_log)!r}, 'web', '0.25'],\n"
        "    },\n"
        "    'profiles': {'pr': ['type_check', 'lint', 'test_unit']},\n"
        "}\n"
        f"res = vwq.run_capabilities(config=manifest, profile='pr', repository_sha='a'*40, repo_root=Path({str(peer_b_root)!r}), check_watchdog_evidence=False, host_slot_count=1)\n"
        "print(json.dumps(res))\n"
        "sys.exit(0 if res['status'] == 'PASS' else 1)\n",
        encoding="utf-8",
    )

    peer_env = _git_env(
        {
            "D3NEXUS_LOCK_DIR": str(shared_lock_dir),
            "D3NEXUS_HEAVY_QUALITY_SLOTS": "1",
            "D3NEXUS_HOST_LOAD_MAX": "0",
            "D3NEXUS_HOST_MEMORY_GATE": "0",
        }
    )
    peer_env.pop("PYTEST_CURRENT_TEST", None)
    peer_env.pop("D3NEXUS_HEAVY_SLOT_HELD_DIR", None)

    p_poly = subprocess.Popen(
        [
            sys.executable,
            str(VERIFY_SCRIPT),
            str(peer_a_ctx["reg_file"]),
            "--profile",
            "pr",
            "--execute",
            "--base-ref",
            "develop",
        ],
        cwd=str(peer_a_ctx["repo"]),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=peer_env,
    )
    p_web: subprocess.Popen[str] | None = None
    try:
        p_web = subprocess.Popen(
            [sys.executable, str(web_runner_script)],
            cwd=str(peer_b_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=peer_env,
        )
        out_poly, err_poly = p_poly.communicate(timeout=10.0)
        out_web, err_web = p_web.communicate(timeout=10.0)
    finally:
        _reap_popen(*(p for p in (p_poly, p_web) if p is not None))
    assert p_poly.returncode == 0, out_poly + err_poly
    assert p_web is not None and p_web.returncode == 0, out_web + err_web

    events = [
        json.loads(line)
        for line in events_log.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert {ev["tag"] for ev in events} == {"polyglot", "web"}
    by_tag = {ev["tag"]: ev for ev in events}
    expected_held = str(shared_lock_dir.resolve())
    assert by_tag["polyglot"]["held"] == expected_held
    assert by_tag["web"]["held"] == expected_held
    # Strict non-overlap: one finished before the other entered critical section
    first, second = sorted(events, key=lambda item: item["start"])
    assert first["end"] <= second["start"] + 0.02

    # Part 2: Nested child provider inherits D3NEXUS_LOCK_DIR and D3NEXUS_HEAVY_SLOT_HELD_DIR at K=1 without deadlock
    inner_ctx = _init_gfhs_repo(
        tmp_path / "nested_inner_repo",
        base_branch="develop",
        host_heavy_concurrency=1,
    )
    nested_web_root = tmp_path / "nested_web_root"
    nested_web_root.mkdir()
    nested_results_path = tmp_path / "nested_results.json"
    nested_driver = tmp_path / "nested_driver.py"
    nested_driver.write_text(
        "import json, os, subprocess, sys\n"
        "from pathlib import Path\n"
        f"expected_held = {expected_held!r}\n"
        "actual_held = os.environ.get('D3NEXUS_HEAVY_SLOT_HELD_DIR', '')\n"
        "assert actual_held == expected_held, f'expected {expected_held!r}, got {actual_held!r}'\n"
        f"assert os.environ.get('D3NEXUS_LOCK_DIR') == {str(shared_lock_dir)!r}\n"
        # Nested verify_polyglot_registry.py at K=1 sharing exact same D3NEXUS_LOCK_DIR
        "sub = subprocess.run([\n"
        f"    sys.executable, {str(VERIFY_SCRIPT)!r}, {str(inner_ctx['reg_file'])!r},\n"
        "    '--profile', 'pr', '--execute', '--base-ref', 'develop'\n"
        f"], cwd={str(inner_ctx['repo'])!r}, capture_output=True, text=True, check=False)\n"
        "assert sub.returncode == 0, sub.stdout + sub.stderr\n"
        "sub_payload = json.loads(sub.stdout)\n"
        # Nested validate_web_quality.run_capabilities with explicit host_slot_count=1
        f"sys.path.insert(0, {str(WEB_SCRIPTS)!r})\n"
        "import validate_web_quality as vwq\n"
        "manifest = {\n"
        "    'schema_version': 1,\n"
        "    'capabilities': {\n"
        "        'type_check': [sys.executable, '-c', 'print(1)'],\n"
        "        'lint': [sys.executable, '-c', 'print(2)'],\n"
        "        'test_unit': [sys.executable, '-c', 'print(3)'],\n"
        "    },\n"
        "    'profiles': {'pr': ['type_check', 'lint', 'test_unit']},\n"
        "}\n"
        f"wres = vwq.run_capabilities(config=manifest, profile='pr', repository_sha='a'*40, repo_root=Path({str(nested_web_root)!r}), check_watchdog_evidence=False, host_slot_count=1)\n"
        "assert wres['status'] == 'PASS', wres\n"
        f"Path({str(nested_results_path)!r}).write_text(json.dumps({{'polyglot_checks': sub_payload['aggregated']['providers'][0]['checks'], 'web_checks': wres['checks']}}), encoding='utf-8')\n"
        "print('NESTED_OK')\n",
        encoding="utf-8",
    )
    outer_ctx = _init_gfhs_repo(
        tmp_path / "nested_outer_repo",
        base_branch="develop",
        host_heavy_concurrency=1,
        test_cmd=[sys.executable, str(nested_driver)],
    )
    t_start = time.monotonic()
    nested_proc = _run_vpr_cli(
        outer_ctx["repo"],
        [
            str(outer_ctx["reg_file"]),
            "--profile",
            "pr",
            "--execute",
            "--base-ref",
            "develop",
        ],
        extra_env={
            "D3NEXUS_LOCK_DIR": str(shared_lock_dir),
            "D3NEXUS_HEAVY_QUALITY_SLOTS": "1",
            "D3NEXUS_HOST_LOAD_MAX": "0",
            "D3NEXUS_HOST_MEMORY_GATE": "0",
        },
    )
    elapsed = time.monotonic() - t_start
    assert nested_proc.returncode == 0, nested_proc.stdout + nested_proc.stderr
    assert json.loads(nested_proc.stdout)["status"] == "PASS"
    outer_log = (
        outer_ctx["repo"] / "build" / "quality" / "python-core" / "test.log"
    ).read_text(encoding="utf-8")
    assert "NESTED_OK" in outer_log
    nested_checks = json.loads(nested_results_path.read_text(encoding="utf-8"))
    assert nested_checks["polyglot_checks"]
    for chk in nested_checks["polyglot_checks"]:
        assert "slot_wait_seconds" not in chk
    assert nested_checks["web_checks"]
    for chk in nested_checks["web_checks"]:
        assert "slot_wait_seconds" not in chk
    assert elapsed < 30.0, f"Nested execution took {elapsed:.2f}s (expected < 30.0s)"


def _run_gfhs_fr_04_rebind_fails_closed_on_dirty_untracked_base_move_mismatch_corrupt(
    tmp_path: Path,
) -> None:
    """[GFHS-FR-04] [Tier C - Integration] --rebind-if-code-unchanged fails closed on dirty tracked files,
    non-ignored untracked test files, advanced base_ref commit, base_ref mismatch, or corrupt receipt.
    """
    ctx = _init_gfhs_repo(tmp_path / "repo_fr04", base_branch="develop")
    repo: Path = ctx["repo"]
    base_sha: str = ctx["base_sha"]

    _create_complete_receipt(repo, ctx["reg_file"], base_ref="develop")
    receipt_path = repo / "build" / "quality" / "gate4_receipt.json"

    # Commit review_results.md at SHA_2
    _write_clean_review_results(repo, "demo")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Review round 1")
    sha2 = _git(repo, "rev-parse", "HEAD")

    valid_receipt_bytes = receipt_path.read_bytes()

    # (a) Uncommitted edit to tracked file
    app_py = repo / "src" / "app.py"
    orig_app = app_py.read_text(encoding="utf-8")
    app_py.write_text("VALUE = 999\n", encoding="utf-8")
    res_a = _run_vpr_cli(
        repo,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert res_a.returncode == 1
    assert json.loads(res_a.stdout)["status"] == "REBIND_INELIGIBLE"
    assert "dirty_working_tree" in json.loads(res_a.stdout)["reason"]
    assert receipt_path.read_bytes() == valid_receipt_bytes
    app_py.write_text(orig_app, encoding="utf-8")

    # (b) Non-ignored untracked test file
    rogue_test = repo / "tests" / "test_rogue.py"
    rogue_test.write_text("def test_rogue():\n    assert False\n", encoding="utf-8")
    res_b = _run_vpr_cli(
        repo,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert res_b.returncode == 1
    assert json.loads(res_b.stdout)["status"] == "REBIND_INELIGIBLE"
    assert "dirty_working_tree" in json.loads(res_b.stdout)["reason"]
    assert receipt_path.read_bytes() == valid_receipt_bytes
    rogue_test.unlink()

    # (c) Advanced base_ref ("develop") commit changing base_sha / merge_base_sha
    _git(repo, "checkout", "-q", "develop")
    (repo / "README_BASE.md").write_text("base moved\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Advance develop")
    _git(repo, "checkout", "-q", "epic/demo")
    res_c = _run_vpr_cli(
        repo,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert res_c.returncode == 1
    assert json.loads(res_c.stdout)["status"] == "REBIND_INELIGIBLE"
    assert "base_ref_moved" in json.loads(res_c.stdout)["reason"]
    assert receipt_path.read_bytes() == valid_receipt_bytes
    # Restore develop to original base_sha
    _git(repo, "branch", "-f", "develop", base_sha)

    # (d) Mismatched --base-ref name
    _git(repo, "branch", "main", base_sha)
    res_d = _run_vpr_cli(
        repo,
        ["--rebind-if-code-unchanged", "--base-ref", "main"],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert res_d.returncode == 1
    assert json.loads(res_d.stdout)["status"] == "REBIND_INELIGIBLE"
    assert "base_ref_mismatch" in json.loads(res_d.stdout)["reason"]
    assert receipt_path.read_bytes() == valid_receipt_bytes

    # (e) Corrupt JSON in gate4_receipt.json
    receipt_path.write_text("{corrupt json", encoding="utf-8")
    res_e = _run_vpr_cli(
        repo,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert res_e.returncode == 1
    assert json.loads(res_e.stdout)["status"] == "REBIND_INELIGIBLE"
    assert json.loads(res_e.stdout)["reason"] == "corrupt_receipt"

    # Sanity check: restoring valid receipt + writing runtime .devtool/state/ file still succeeds
    receipt_path.write_bytes(valid_receipt_bytes)
    state_hb = repo / ".devtool" / "state" / "quality_active.json"
    state_hb.parent.mkdir(parents=True, exist_ok=True)
    state_hb.write_text('{"status": "idle"}\n', encoding="utf-8")
    res_ok = _run_vpr_cli(
        repo,
        ["--rebind-if-code-unchanged", "--base-ref", "develop"],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert res_ok.returncode == 0, res_ok.stdout + res_ok.stderr
    assert json.loads(res_ok.stdout)["repository_sha"] == sha2


def test_web_heavy_slot_abort_and_mark_complete_guards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify validate_web_quality HeavySlotAbortedError handling and mark_gate4_complete/fast-path fail-closed guards."""
    vpr = _load_module("verify_polyglot_registry", VERIFY_SCRIPT)
    vwq = _load_module("validate_web_quality", WEB_SCRIPT)
    lr = _load_module("lifecycle_runner", RUNNER_SCRIPT)

    # 1. validate_web_quality handles HeavySlotAbortedError cleanly as FAIL
    lock_dir = tmp_path / "locks_abort_web"
    lock_dir.mkdir()
    monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(lock_dir))
    monkeypatch.delenv("D3NEXUS_HEAVY_SLOT_HELD_DIR", raising=False)
    web_root = tmp_path / "web_abort_root"
    web_root.mkdir()
    manifest = {
        "schema_version": 1,
        "capabilities": {
            "type_check": [sys.executable, "-c", "print(1)"],
            "lint": [sys.executable, "-c", "print(2)"],
            "test_unit": [sys.executable, "-c", "print(3)"],
        },
        "profiles": {"pr": ["type_check", "lint", "test_unit"]},
    }
    aborted_res = vwq.run_capabilities(
        config=manifest,
        profile="pr",
        repository_sha="a" * 40,
        repo_root=web_root,
        check_watchdog_evidence=False,
        host_slot_count=1,
        proc_hooks={
            "register_proc": lambda _p: True,
            "unregister_proc": lambda _p: None,
            "is_aborted": lambda: True,
            "terminate_group": lambda _p: None,
            "heartbeat_interval": 0.1,
        },
    )
    assert aborted_res["status"] == "FAIL"
    unit_check = next(c for c in aborted_res["checks"] if c["id"] == "test_unit")
    assert unit_check["status"] == "FAIL"
    assert unit_check["summary"] == "test_unit: aborted by signal"

    # 2. mark_gate4_complete_on_receipt fail-closed guards
    ctx = _init_gfhs_repo(tmp_path / "repo_mark_guards", base_branch="develop")
    repo: Path = ctx["repo"]
    assert vpr.mark_gate4_complete_on_receipt(repo)["reason"] == "missing_receipt"

    exec_proc = _run_vpr_cli(
        repo,
        [
            str(ctx["reg_file"]),
            "--profile",
            "epic",
            "--execute",
            "--base-ref",
            "develop",
        ],
        extra_env={"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"},
    )
    assert exec_proc.returncode == 0
    assert vpr.mark_gate4_complete_on_receipt(repo, sha="deadbeef")["status"] == "FAIL"
    assert (
        vpr.mark_gate4_complete_on_receipt(repo, base_ref="wrong_branch")["status"]
        == "FAIL"
    )
    (repo / "untracked_dirty.txt").write_text("dirty\n", encoding="utf-8")
    assert (
        "dirty_working_tree"
        in vpr.mark_gate4_complete_on_receipt(repo, base_ref="develop")["reason"]
    )
    (repo / "untracked_dirty.txt").unlink()

    # 3. _try_fast_path_gate4_rebind fails closed when review_results.md has undecided Critical finding
    assert (
        vpr.mark_gate4_complete_on_receipt(repo, base_ref="develop")["status"] == "PASS"
    )
    receipt_path = repo / "build" / "quality" / "gate4_receipt.json"
    before_bytes = receipt_path.read_bytes()
    review_md = repo / ".devtool" / "epic" / "demo" / "review_results.md"
    review_md.write_text(
        "# Code Review\n\n## Round 1\n\n- **Status**: completed\n- **Verdict**: FAIL\n\n"
        "| # | Severity | Target | Problem | Resolution |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Critical | `src/app.py:1` | Unresolved issue | pending |\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Unresolved critical review")
    runner = lr.LifecycleRunner(
        root=repo,
        epic_slug="demo",
        config=lr.RunnerConfig(base_branch="develop"),
    )
    fast_ok, reason = runner._try_fast_path_gate4_rebind()
    assert fast_ok is False
    assert "review_check_failed" in reason
    assert receipt_path.read_bytes() == before_bytes


class TestGfhsFastPathAndRunner_Integration:
    """[Tier C - Integration] Subcutaneous integration suite for GFHS Task 03 scenarios."""

    def test_gfhs_hp_04_receipt_code_tree_sha_and_runner_fast_path_integration(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """[GFHS-HP-04] Complete Gate 4 receipt certification enables lifecycle_runner fast-path."""
        test_gfhs_hp_04_receipt_code_tree_sha_and_runner_fast_path(
            tmp_path, monkeypatch
        )

    def test_gfhs_ec_04_multi_commit_metadata_chain_rebind_idempotent(
        self,
        tmp_path: Path,
    ) -> None:
        """[GFHS-EC-04] Multi-commit .devtool and docs chain re-binds idempotently."""
        _run_gfhs_ec_04_multi_commit_metadata_chain_rebind_idempotent(tmp_path)

    def test_gfhs_st_02_code_or_contract_edit_invalidates_rebind_and_forces_gate4(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """[GFHS-ST-02] Source-file fix or epic BDD/task contract amendment invalidates fast-path."""
        _run_gfhs_st_02_code_or_contract_edit_invalidates_rebind_and_forces_gate4(
            tmp_path, monkeypatch
        )

    def test_gfhs_st_03_benign_vscode_restore_enables_immediate_receipt_rebind(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """[GFHS-ST-03] Benign window.title mutation during review restores clean tree for re-bind."""
        _run_gfhs_st_03_benign_vscode_restore_enables_immediate_receipt_rebind(
            tmp_path, monkeypatch
        )

    def test_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat(
        self,
        tmp_path: Path,
    ) -> None:
        """[GFHS-ST-04] Queued polyglot provider refreshes quality_active.json while waiting."""
        _run_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat(tmp_path)

    def test_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock(
        self,
        tmp_path: Path,
    ) -> None:
        """[GFHS-AR-02] Peer web/polyglot processes serialize while nested children avoid deadlock."""
        _run_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock(
            tmp_path
        )

    def test_gfhs_fr_04_rebind_fails_closed_on_dirty_untracked_base_move_mismatch_corrupt(
        self,
        tmp_path: Path,
    ) -> None:
        """[GFHS-FR-04] --rebind-if-code-unchanged fails closed on dirty/untracked/base/corrupt inputs."""
        _run_gfhs_fr_04_rebind_fails_closed_on_dirty_untracked_base_move_mismatch_corrupt(
            tmp_path
        )
