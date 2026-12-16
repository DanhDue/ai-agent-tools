"""Tier C integration tests for Full Auto Anti-False-Oppose Guard, runner critic removal, and Gate 2 stamp simplification.

Covers BDD scenarios:
- MRTR-HP-04: Armed Full Auto stamps Gate 2 without critic_design.json, records Post-Sweep-SHA on minor sweeps, and runs Gate 4 with zero post-convergence critic commits
- MRTR-EC-04: Armed Full Auto logs rule entries and continues without halting when Position is oppose or concerns with zero Critical findings
- MRTR-ST-04: Armed Full Auto immediately hard-halts and disarms on Position oppose accompanied by at least one Critical finding
- MRTR-AR-03: Armed Full Auto post-cap +1 Arbiter Convergence Pass operates at the 2-round default cap and halts after Round 3 if blockers persist
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import vint_support

KIT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = KIT_ROOT / "scripts"
LIFECYCLE_SCRIPTS = KIT_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
DEV_IMPL_SCRIPTS = KIT_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
QC_SCRIPTS = KIT_ROOT / "skills" / "quality_check" / "resources" / "scripts"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
VERIFY_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"

for _dir in (
    str(SCRIPTS_DIR),
    str(LIFECYCLE_SCRIPTS),
    str(DEV_IMPL_SCRIPTS),
    str(QC_SCRIPTS),
):
    if _dir not in sys.path:
        sys.path.insert(0, _dir)

AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
PROFILE_ENV_VARS = (
    "AGY_PROFILE",
    "ANTIGRAVITY_PROFILE",
    "AGY_PROGRAMMER_MODEL",
    "AGY_PROGRAMMER_EFFORT",
    "AGY_ASSISTANT_MODEL",
)


def _load_module(name: str, path: Path) -> Any:
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(str(existing.__file__)).resolve() == path.resolve():
            return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None, f"Cannot load {path}"
    mod: ModuleType = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return mod


full_auto_mode = _load_module("full_auto_mode", SCRIPTS_DIR / "full_auto_mode.py")
lifecycle_runner = _load_module(
    "lifecycle_runner", LIFECYCLE_SCRIPTS / "lifecycle_runner.py"
)
run_external_review = _load_module(
    "run_external_review", DEV_IMPL_SCRIPTS / "run_external_review.py"
)
critic_review = _load_module("critic_review", DEV_IMPL_SCRIPTS / "critic_review.py")
verify_polyglot_registry = _load_module(
    "verify_polyglot_registry", QC_SCRIPTS / "verify_polyglot_registry.py"
)


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Isolate HOME, REAL_HOME, git global config, and ambient git/profile vars inside tmp_path."""
    fake_home = tmp_path / "_home"
    fake_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("D3NEXUS_CACHE_ROOT", str(tmp_path / "_cache"))
    monkeypatch.setenv("D3NEXUS_HEAVY_QUALITY_SLOTS", "0")
    for var in (*AMBIENT_GIT_VARS, *PROFILE_ENV_VARS):
        monkeypatch.delenv(var, raising=False)
    yield


def _clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in (*AMBIENT_GIT_VARS, *PROFILE_ENV_VARS)
    }
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env.pop("PYTEST_CURRENT_TEST", None)
    if extra:
        env.update(extra)
    return env


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        [
            "git",
            "-c",
            "user.name=MRTR Test",
            "-c",
            "user.email=mrtr@example.invalid",
            *args,
        ],
        cwd=cwd,
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"git {' '.join(args)} failed: {res.stderr}"
    return res.stdout.strip()


def _run_resume(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RESUME_SCRIPT), *args],
        cwd=repo,
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
    )


def _persona_from_cli_args(cli: str, args: list[str]) -> tuple[str, str]:
    mode = (
        "read-only"
        if ("--sandbox" in args or "plan" in args or "read-only" in args)
        else "write"
    )
    model_val = args[args.index("--model") + 1] if "--model" in args else ""
    persona = (
        "ai_architect_reviewer"
        if "argon" in model_val or mode == "read-only"
        else "programmer"
    )
    return persona, mode


def _format_merged_round(
    round_num: int,
    *,
    verdict: str,
    position: str,
    strongest_objection: str = "none",
    cli: str = "codex",
    model: str = "gpt-6.1-sol",
    family: str = "openai",
    sha: str = "abcdef1234567",
    top_risks: Sequence[str] = ("none",),
    rows: Sequence[tuple[int, str, str, str, str]] = (),
) -> str:
    """Format a completed merged Red-Team review round matching run_external_review.py."""
    lines = [
        f"## Round {round_num}",
        "",
        "- **Date**: 2026-12-16T00:00:00Z",
        f"- **SHA**: {sha}",
        "- **Base**: main",
        f"- **CLI**: {cli}",
        "- **Profile**: default",
        f"- **Model**: {model}",
        f"- **Family**: {family}",
        "- **Thinking**: high",
        "- **Status**: completed",
        f"- **Position**: {position}",
        f"- **Strongest-Objection**: {strongest_objection}",
        f"- **Verdict**: {verdict}",
        "",
        "### Red-Team Top-3 Risks",
        "",
    ]
    for idx, risk in enumerate(top_risks, start=1):
        lines.append(f"{idx}. {risk}")
    lines.append("")
    if rows:
        lines.extend(
            [
                "| # | Severity | Location | Problem | Decision |",
                "|---|----------|----------|---------|----------|",
            ]
        )
        for num, sev, loc, prob, decision in rows:
            lines.append(f"| {num} | {sev} | {loc} | {prob} | {decision} |")
        lines.append("")
    lines.extend(
        [
            "Raw output:",
            "",
            "```text",
            f"Position: {position}",
            f"Strongest-Objection: {strongest_objection}",
            f"Verdict: {verdict}",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def _run_real_triage(
    repo: Path,
    epic: str,
    *,
    kind: str = "code",
    max_rounds: int | None = None,
) -> str:
    """Invoke genuine run_external_review.py triage inside `repo`."""
    prev_cwd = Path.cwd()
    buf = io.StringIO()
    argv = ["triage", "--kind", kind, "--epic-dir", epic]
    if max_rounds is not None:
        argv.extend(["--max-rounds", str(max_rounds)])
    try:
        os.chdir(repo)
        with contextlib.redirect_stdout(buf):
            rc = run_external_review.main(argv)
    finally:
        os.chdir(prev_cwd)
    assert rc == 0, f"triage exited {rc}: {buf.getvalue()}"
    return buf.getvalue()


def _read_ledger(repo: Path, epic: str) -> list[dict[str, Any]]:
    norm = full_auto_mode.normalize_epic_slug(epic)
    path = repo / ".devtool" / "state" / f"full_auto_decisions.{norm}.jsonl"
    if not path.is_file():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _read_pending(repo: Path, epic: str) -> dict[str, Any] | None:
    path = repo / ".devtool" / "state" / "pending_decision.json"
    if not path.is_file():
        return None
    decisions = json.loads(path.read_text(encoding="utf-8")).get("decisions", {})
    for key in (epic, full_auto_mode.normalize_epic_slug(epic)):
        if key in decisions:
            return dict(decisions[key])
    return None


def _seed_demo_repo(
    repo: Path,
    *,
    epic: str = "demo",
    tier: str = "oss",
    load_bearing_paths: Sequence[str] = ("src/pay/**",),
    task_allowed: Sequence[str] = ("src/service.py",),
    with_quality_registry: bool = False,
) -> Path:
    """Seed an isolated git repo with Stage 1 spec, Stage 2 HLD + BDD + task mirrors, and Gate 1."""
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\n.worktrees/\nbuild/\n",
        encoding="utf-8",
    )

    charter = {
        "schema_version": 1,
        "tier": tier,
        "load_bearing_paths": list(load_bearing_paths),
        "behaviour_doc_paths": ["skills/**/*.md", "rules/**/*.md"],
    }
    charter_path = repo / ".agents" / "config" / "charter.json"
    charter_path.parent.mkdir(parents=True, exist_ok=True)
    charter_path.write_text(json.dumps(charter, indent=2) + "\n", encoding="utf-8")

    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "service.py").write_text(
        "def compute(x: int) -> int:\n    return x + 1\n",
        encoding="utf-8",
    )
    (repo / "src" / "pay").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "pay" / "ledger.py").write_text("LEDGER = []\n", encoding="utf-8")
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "test_service.py").write_text(
        "# [DEMO-HP-01]\ndef test_demo_hp_01() -> None:\n    assert True\n",
        encoding="utf-8",
    )

    if with_quality_registry:
        agents_q = repo / ".agents" / "quality"
        agents_q.mkdir(parents=True, exist_ok=True)
        (agents_q / "check_quality.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "providers": [
                        {
                            "id": "python-core",
                            "skill": "d3nexus:python-quality-check",
                            "required": True,
                            "profiles": ["pr", "epic", "release"],
                        }
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (agents_q / "python-quality.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "capabilities": {
                        "architecture": [sys.executable, "-c", "print('arch ok')"],
                        "test": [sys.executable, "-c", "print('ok')"],
                    },
                    "profiles": {
                        "pr": ["test"],
                        "epic": ["architecture", "test"],
                        "release": ["architecture", "test"],
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    epic_dir = repo / ".devtool" / "epic" / epic
    epic_dir.mkdir(parents=True, exist_ok=True)
    (epic_dir / f"2026-12-16-{epic}-design.md").write_text(
        f"# {epic} Design Spec\n\nApproved specification.\n",
        encoding="utf-8",
    )
    (epic_dir / f"{epic}.md").write_text(
        f"# {epic} High-Level Design\n\n"
        "- **Design model**: `gemini-4-carbon-high`\n\n"
        "## Least-Confident Decisions\n\n"
        "### LCD-1: Storage layout\n\n"
        "- **Assumption**: Flat append-only ledger suffices.\n"
        "- **If wrong**: Switch to WAL table.\n"
        "- **Tasks**: `task_01_service.md`\n\n"
        "## Integration Test Plan and Boundary Matrix\n\n"
        "Integration test roots: tests\n"
        "Integration results: true -> build/demo.xml\n\n"
        "## Kanban Tasks Breakdown\n\n"
        "1. [Task 01](task_01_service.md)\n",
        encoding="utf-8",
    )
    ticks = "`" * 3
    (epic_dir / "bdd_scenarios.md").write_text(
        f"# {epic} BDD Scenarios\n\n"
        f"{ticks}gherkin\n"
        "Scenario: [DEMO-HP-01] [Tier C - Integration] Basic compute\n"
        "Given service\n"
        "When compute runs\n"
        "Then it returns x + 1\n"
        f"{ticks}\n",
        encoding="utf-8",
    )
    allowed_lines = "\n".join(f"- `{p}`" for p in task_allowed)
    task_body = (
        '---\nid: "task_01_service"\nstatus: "done"\nreview_tier: "full"\n---\n\n'
        "# Task 01: Service\n\n"
        "## Files\n\n"
        f"Allowed files:\n{allowed_lines}\n\n"
        "### BDD SCENARIOS\n\nCovers: DEMO-HP-01\n\n"
        "## Verification\n\n"
        "| ID | Phase | Command | Expect | Needs |\n"
        "|----|-------|---------|--------|-------|\n"
        "| V1 | GREEN | `true` | exit 0 | — |\n\n"
        "## Definition of Done\n\n"
        "- [x] Service verified (V1)\n"
    )
    (epic_dir / "task_01_service.md").write_text(task_body, encoding="utf-8")
    features_dir = repo / ".devtool" / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    (features_dir / "task_01_service.md").write_text(task_body, encoding="utf-8")

    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"[{epic.upper()}] Seed base epic")

    gate1 = _run_resume(
        repo,
        "--gate",
        "1",
        "--epic",
        epic,
        "--by",
        "developer",
        "--approved",
        "Spec approved",
    )
    assert gate1.returncode == 0, gate1.stderr
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"[{epic.upper()}] Record Gate 1")
    if with_quality_registry:
        run_checks = DEV_IMPL_SCRIPTS / "run_task_checks.py"
        ev_proc = subprocess.run(
            [
                sys.executable,
                str(run_checks),
                "verify",
                f".devtool/epic/{epic}/task_01_service.md",
            ],
            cwd=repo,
            env=_clean_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        assert ev_proc.returncode == 0, ev_proc.stdout + ev_proc.stderr
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", f"[{epic.upper()}] Record task evidence")
    return epic_dir


def _certify_current_gate4_receipt(repo: Path, *, epic: str = "demo") -> dict[str, Any]:
    """Create a complete certified gate4_receipt.json + negative_proof.json for current HEAD."""
    base_sha = _git(repo, "rev-parse", "main")
    quality_dir = repo / "build" / "quality"
    quality_dir.mkdir(parents=True, exist_ok=True)
    vint_support.write_proof_receipt(repo, base="main", epic_dir=epic)
    reg_file = repo / ".agents" / "quality" / "check_quality.json"
    exec_proc = subprocess.run(
        [
            sys.executable,
            str(VERIFY_SCRIPT),
            str(reg_file),
            "--profile",
            "epic",
            "--execute",
            "--base-ref",
            "main",
        ],
        cwd=repo,
        env=_clean_env({"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert exec_proc.returncode == 0, exec_proc.stdout + exec_proc.stderr
    mark_proc = subprocess.run(
        [
            sys.executable,
            str(VERIFY_SCRIPT),
            "--mark-gate4-complete",
            "--base-ref",
            "main",
        ],
        cwd=repo,
        env=_clean_env({"D3NEXUS_HEAVY_QUALITY_SLOTS": "0"}),
        capture_output=True,
        text=True,
        check=False,
    )
    assert mark_proc.returncode == 0, mark_proc.stdout + mark_proc.stderr
    data = json.loads((quality_dir / "gate4_receipt.json").read_text(encoding="utf-8"))
    assert data["gate4_complete"] is True
    assert data["base_sha"] == base_sha
    return dict(data)


# =============================================================================
# Top-level BDD Scenario Tests (MRTR-HP-04, MRTR-EC-04, MRTR-ST-04, MRTR-AR-03)
# =============================================================================


def test_mrtr_hp_04_full_auto_stamps_gate2_without_critic_json_and_skips_runner_critic(
    tmp_path: Path,
) -> None:
    """[MRTR-HP-04] [Tier C - Integration] Armed Full Auto stamps Gate 2 without critic_design.json, records Post-Sweep-SHA on minor sweeps, and runs Gate 4 with zero post-convergence critic commits."""
    repo = tmp_path / "repo_hp04"
    epic = "demo"
    epic_dir = _seed_demo_repo(repo, epic=epic, tier="oss", with_quality_registry=True)
    assert not (epic_dir / "critic_design.json").exists()

    full_auto_mode.arm_full_auto(repo, epics=[epic], base_branch="main", ttl_hours=12.0)

    # 1. Gate 2 stamp succeeds without critic_design.json and records Gate 2 in GATE_LEDGER.md
    gate2_res = _run_resume(
        repo,
        "--gate",
        "2",
        "--epic",
        epic,
        "--by",
        "full-auto",
        "--approved",
        "[FULL-AUTO] Gate 2 ready",
    )
    assert gate2_res.returncode == 0, gate2_res.stderr
    ledger_md = (repo / ".devtool" / "GATE_LEDGER.md").read_text(encoding="utf-8")
    assert "Gate 2" in ledger_md and "[FULL-AUTO] Gate 2 ready" in ledger_md
    chk = _run_resume(repo, "--check-gate", "2", "--epic", epic)
    assert chk.returncode == 0, chk.stderr
    assert json.loads(chk.stdout)["by"] == "full-auto"

    # Commit Gate 2 bookkeeping on main, then branch for Stage 3 production work
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Record Gate 2")
    _git(repo, "checkout", "-q", "-b", f"epic/{epic}")

    (repo / "src" / "service.py").write_text(
        "def compute(x: int) -> int:\n    return x + 2\n",
        encoding="utf-8",
    )
    _git(repo, "add", "src/service.py")
    _git(repo, "commit", "-q", "-m", "[DEMO] Update service compute")
    round1_sha = _git(repo, "rev-parse", "HEAD")

    # 2. Minor-only Round 1 review_results.md swept via _apply_code_fixes + _record_review_decisions
    review_path = epic_dir / "review_results.md"
    review_path.write_text(
        f"# Cross-Model Review: {epic}\n\n"
        + _format_merged_round(
            1,
            verdict="PASS",
            position="approve",
            strongest_objection="none",
            cli="codex",
            family="openai",
            sha=round1_sha,
            rows=(
                (
                    1,
                    "Minor",
                    "src/service.py:1",
                    "Add docstring to compute()",
                    "",
                ),
            ),
        ),
        encoding="utf-8",
    )

    runner = lifecycle_runner.LifecycleRunner(
        root=repo,
        epic_slug=epic,
        config=lifecycle_runner.RunnerConfig(base_branch="main"),
    )
    runner.quota_gate = lambda *_a, **_kw: 0

    def minor_fix_dispatch(
        cli: str, args: list[str], prompt: str
    ) -> tuple[int, str, str]:
        _ = (cli, args, prompt)
        (repo / "src" / "service.py").write_text(
            'def compute(x: int) -> int:\n    """Return x + 2."""\n    return x + 2\n',
            encoding="utf-8",
        )
        return 0, '{"status": "FIXED"}', ""

    with (
        patch.object(runner.dispatcher, "dispatch", side_effect=minor_fix_dispatch),
        patch.object(runner, "_run_scoped_tests", return_value=(True, "ok")),
    ):
        assert runner._apply_code_fixes(1, mode="fast-track") is True

    minor_fix_sha = _git(repo, "rev-parse", "HEAD")
    assert minor_fix_sha != round1_sha

    # Certify Gate 4 receipt at minor_fix_sha before _record_review_decisions commits review_results.md
    _certify_current_gate4_receipt(repo, epic=epic)

    assert runner._record_review_decisions(1) is True
    updated_review = review_path.read_text(encoding="utf-8")
    assert f"- **Post-Sweep-SHA**: {minor_fix_sha}" in updated_review
    sha_idx = updated_review.index(f"- **SHA**: {round1_sha}")
    post_idx = updated_review.index(f"- **Post-Sweep-SHA**: {minor_fix_sha}")
    assert post_idx > sha_idx

    merge_base = _git(repo, "merge-base", "main", "HEAD")
    eval_line, eval_codes, _ = critic_review.evaluate_review_record(
        repo, epic, merge_base
    )
    assert "(current)" in eval_line, eval_line
    assert "review-missing" not in eval_codes, eval_codes

    # 3. _complete_post_review_gate4 executes with zero --kind critic subprocesses and leaves HEAD unchanged
    head_before_gate4 = _git(repo, "rev-parse", "HEAD")
    recorded_cmds: list[list[str]] = []
    real_run = subprocess.run

    def spy_subprocess_run(cmd: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, list):
            recorded_cmds.append([str(c) for c in cmd])
        return real_run(cmd, **kwargs)

    with patch.object(
        lifecycle_runner.subprocess, "run", side_effect=spy_subprocess_run
    ):
        assert runner._complete_post_review_gate4() is True

    critic_invocations = [
        cmd for cmd in recorded_cmds if "--kind" in cmd and "critic" in cmd
    ]
    assert critic_invocations == [], (
        f"Unexpected --kind critic calls: {critic_invocations}"
    )
    assert not (epic_dir / "critic_review.json").exists()
    assert _git(repo, "rev-parse", "HEAD") == head_before_gate4
    assert runner.state.active_stage == lifecycle_runner.StageName.AWAITING_FINISH.value


def test_mrtr_ec_04_armed_full_auto_logs_rule_entry_and_continues_on_non_critical_oppose(
    tmp_path: Path,
) -> None:
    """[MRTR-EC-04] [Tier C - Integration] Armed Full Auto logs rule entries and continues without halting when Position is oppose or concerns with zero Critical findings."""
    repo = tmp_path / "repo_ec04"
    epic = "demo"
    epic_dir = _seed_demo_repo(repo, epic=epic, tier="oss")
    full_auto_mode.arm_full_auto(repo, epics=[epic], base_branch="main", ttl_hours=12.0)

    head_sha = _git(repo, "rev-parse", "HEAD")
    objection = "Prefer SQLite WAL table over JSONL file."
    principal_md = epic_dir / "principal_review.md"

    runner = lifecycle_runner.LifecycleRunner(
        root=repo,
        epic_slug=epic,
        config=lifecycle_runner.RunnerConfig(base_branch="main"),
    )
    runner.quota_gate = lambda *_a, **_kw: 0

    real_run = subprocess.run

    def route_run(cmd: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, list) and any(
            "run_external_review.py" in str(c) for c in cmd
        ):
            if "run" in cmd:
                principal_md.write_text(
                    f"# Principal Review: {epic}\n\n"
                    + _format_merged_round(
                        1,
                        verdict="PASS",
                        position="oppose",
                        strongest_objection=objection,
                        cli="codex",
                        family="openai",
                        sha=head_sha,
                        top_risks=("JSONL lock contention under parallel slots",),
                        rows=(),
                    ),
                    encoding="utf-8",
                )
                return MagicMock(returncode=0, stdout="", stderr="")
            if "triage" in cmd:
                out = _run_real_triage(repo, epic, kind="principal", max_rounds=2)
                return MagicMock(returncode=0, stdout=out, stderr="")
        return real_run(cmd, **kwargs)

    with (
        patch.object(lifecycle_runner.subprocess, "run", side_effect=route_run),
        patch.object(runner, "_run_package_epic_revise", return_value=True),
    ):
        ok = runner.step_principal_review()

    assert ok is True
    assert runner.state.active_stage == lifecycle_runner.StageName.IMPLEMENTATION.value
    assert runner.state.halt_reason is None

    fam_state = full_auto_mode.read_full_auto_state(repo)
    assert fam_state["armed"] is True
    assert fam_state["disarmed_reason"] is None

    entries = _read_ledger(repo, epic)
    assert len(entries) == 1
    entry = entries[0]
    assert entry["decided_by_persona"] == "rule"
    assert entry["trigger"] == "REVIEW_OPPOSE_NON_CRITICAL"
    assert entry["selected_option"] == "continue"
    assert entry["reported_location"] == f"principal-round1@{head_sha[:12]}"
    assert objection in entry["rationale"]
    assert "codex" in entry["rationale"]


def test_mrtr_st_04_armed_full_auto_hard_halts_on_oppose_with_critical_and_renders_historical_ledger(
    tmp_path: Path,
) -> None:
    """[MRTR-ST-04] [Tier C - Integration] Armed Full Auto immediately hard-halts and disarms on Position oppose accompanied by at least one Critical finding."""
    repo = tmp_path / "repo_st04"
    epic = "demo"
    epic_dir = _seed_demo_repo(repo, epic=epic, tier="oss")
    full_auto_mode.arm_full_auto(repo, epics=[epic], base_branch="main", ttl_hours=12.0)

    # Pre-seed a historical DESIGN_CRITIC_CONCERNS ledger entry to verify backward-compatible rendering
    historical = full_auto_mode.log_rule_entry(
        repo,
        epic,
        trigger="DESIGN_CRITIC_CONCERNS",
        rationale="Historical design critic noted retry cap trade-off.",
        reported_location="design@111122223333",
    )
    assert historical["trigger"] == "DESIGN_CRITIC_CONCERNS"

    head_sha = _git(repo, "rev-parse", "HEAD")
    objection = "Unauthenticated write endpoint corrupts tenant ledger."
    review_md = epic_dir / "review_results.md"
    round1_content = f"# Cross-Model Review: {epic}\n\n" + _format_merged_round(
        1,
        verdict="CHANGES REQUIRED",
        position="oppose",
        strongest_objection=objection,
        cli="codex",
        family="openai",
        sha=head_sha,
        top_risks=("Tenant ledger write lacks authentication guard",),
        rows=(
            (
                1,
                "Critical",
                "src/service.py:1",
                "Unauthenticated write endpoint corrupts tenant ledger. Proposed: Require tenant auth token.",
                "",
            ),
        ),
    )
    review_md.write_text(round1_content, encoding="utf-8")

    # 1. Verify real triage output emits REVIEW_OPPOSE_CRITICAL + Oppose-Hard-Halt: yes
    triage_out = _run_real_triage(repo, epic, kind="code")
    assert "- **Action**: CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)" in triage_out
    assert "- **Oppose-Hard-Halt**: yes" in triage_out

    # Remove review_results.md so the runner's Round 1 `run` call records a fresh round
    review_md.unlink()

    # 2. Verify step_cross_model_review hard-halts immediately with ZERO Role 2.1 Arbiter dispatch
    runner = lifecycle_runner.LifecycleRunner(
        root=repo,
        epic_slug=epic,
        config=lifecycle_runner.RunnerConfig(base_branch="main"),
    )
    runner.quota_gate = lambda *_a, **_kw: 0
    dispatches: list[str] = []

    def forbidden_dispatch(
        cli: str, args: list[str], prompt: str
    ) -> tuple[int, str, str]:
        _ = prompt
        persona, _ = _persona_from_cli_args(cli, args)
        dispatches.append(persona)
        raise AssertionError(
            f"Role 2.1 Arbiter/fixer must not be dispatched on REVIEW_OPPOSE_CRITICAL: {persona}"
        )

    real_run = subprocess.run

    def route_run(cmd: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, list) and any(
            "run_external_review.py" in str(c) for c in cmd
        ):
            if "run" in cmd:
                review_md.write_text(round1_content, encoding="utf-8")
                return MagicMock(returncode=1, stdout="", stderr="")
            if "triage" in cmd:
                return MagicMock(returncode=0, stdout=triage_out, stderr="")
        return real_run(cmd, **kwargs)

    with (
        patch.object(lifecycle_runner.subprocess, "run", side_effect=route_run),
        patch.object(runner.dispatcher, "dispatch", side_effect=forbidden_dispatch),
    ):
        ok = runner.step_cross_model_review()

    assert ok is False
    assert dispatches == []
    assert runner.state.active_stage == lifecycle_runner.StageName.HALTED.value
    assert runner.state.halt_reason == "REVIEW_OPPOSE_CRITICAL"

    fam_state = full_auto_mode.read_full_auto_state(repo)
    assert fam_state["armed"] is False
    assert fam_state["disarmed_reason"] == "REVIEW_OPPOSE_CRITICAL"

    pending = _read_pending(repo, epic)
    assert pending is not None
    assert pending["kind"] == "blocker"
    assert objection in pending["reason"]

    # 3. Historical DESIGN_CRITIC_CONCERNS ledger entry renders cleanly
    report = full_auto_mode.render_decisions_report(repo, epics=[epic])
    assert "DESIGN_CRITIC_CONCERNS" in report
    assert "Historical design critic noted retry cap trade-off." in report


def test_mrtr_ar_03_armed_full_auto_extra_arbiter_round_at_2_round_cap_halts_after_round_3(
    tmp_path: Path,
) -> None:
    """[MRTR-AR-03] [Tier C - Integration] Armed Full Auto post-cap +1 Arbiter Convergence Pass operates at the 2-round default cap and halts after Round 3 if blockers persist."""
    repo = tmp_path / "repo_ar03"
    epic = "demo"
    epic_dir = _seed_demo_repo(repo, epic=epic, tier="oss")
    full_auto_mode.arm_full_auto(repo, epics=[epic], base_branch="main", ttl_hours=12.0)

    head_sha = _git(repo, "rev-parse", "HEAD")
    review_md = epic_dir / "review_results.md"
    review_md.write_text(
        f"# Cross-Model Review: {epic}\n\n"
        + _format_merged_round(
            1,
            verdict="CHANGES REQUIRED",
            position="concerns",
            strongest_objection="Initial boundary guard missing.",
            cli="claude",
            family="anthropic",
            sha=head_sha,
            rows=(
                (
                    1,
                    "Important",
                    "src/service.py:1",
                    "Guard negative inputs",
                    f"fixed in {head_sha[:7]}",
                ),
            ),
        ),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Seed Round 1 review")

    runner = lifecycle_runner.LifecycleRunner(
        root=repo,
        epic_slug=epic,
        config=lifecycle_runner.RunnerConfig(base_branch="main"),
    )
    runner.quota_gate = lambda *_a, **_kw: 0
    assert runner._resolve_external_review_bounds("code") == 2
    runner.state.cross_model_round = (
        1  # Next iteration executes Round 2 (the 2-round cap)
    )

    run_cmds: list[list[str]] = []
    dispatches: list[tuple[int, str]] = []

    def arbiter_and_fixer_dispatch(
        cli: str, args: list[str], prompt: str
    ) -> tuple[int, str, str]:
        _ = prompt
        persona, _ = _persona_from_cli_args(cli, args)
        dispatches.append((runner.state.cross_model_round, persona))
        if persona == "ai_architect_reviewer":
            summary = {
                "round": runner.state.cross_model_round,
                "status": "PLANNED",
                "halt_criteria": [],
                "autonomous_decisions": [
                    {
                        "trigger": "MAX_ROUNDS_BLOCKERS_REMAINING",
                        "reported_location": "src/service.py:2",
                        "symbol": "compute",
                        "category": "VALIDATION",
                        "options": [
                            {
                                "id": "A",
                                "summary": "Raise ValueError on negative x",
                                "tradeoffs": "Strict boundary enforcement",
                            },
                            {
                                "id": "B",
                                "summary": "Clamp negative x to zero",
                                "tradeoffs": "Silent clamping masks caller bug",
                            },
                        ],
                        "selected_option": "A",
                        "rationale": "Single +1 Arbiter convergence pass at 2-round cap.",
                        "contract_gap_note": None,
                    }
                ],
                "plan_markdown": "# Convergence Plan Round 2\n\n- Validate x >= 0.\n",
            }
            return 0, f"```json\n{json.dumps(summary)}\n```\n", ""
        (repo / "src" / "service.py").write_text(
            "def compute(x: int) -> int:\n    if x < 0:\n        raise ValueError('x')\n    return x + 1\n",
            encoding="utf-8",
        )
        return 0, '{"status": "FIXED"}', ""

    real_run = subprocess.run

    def route_run(cmd: Any, **kwargs: Any) -> Any:
        if isinstance(cmd, list) and any(
            "run_external_review.py" in str(c) for c in cmd
        ):
            if "run" in cmd:
                run_cmds.append([str(c) for c in cmd])
                rnd = runner.state.cross_model_round
                cur_sha = _git(repo, "rev-parse", "HEAD")
                with review_md.open("a", encoding="utf-8") as fh:
                    fh.write(
                        "\n"
                        + _format_merged_round(
                            rnd,
                            verdict="CHANGES REQUIRED",
                            position="concerns",
                            strongest_objection="Overflow check still missing.",
                            cli="codex",
                            family="openai",
                            sha=cur_sha,
                            rows=(
                                (
                                    1,
                                    "Important",
                                    "src/service.py:2",
                                    "Overflow check missing on compute()",
                                    "",
                                ),
                            ),
                        )
                    )
                return MagicMock(returncode=1, stdout="", stderr="")
            if "triage" in cmd:
                out = _run_real_triage(repo, epic, kind="code", max_rounds=2)
                return MagicMock(returncode=0, stdout=out, stderr="")
        return real_run(cmd, **kwargs)

    with (
        patch.object(lifecycle_runner.subprocess, "run", side_effect=route_run),
        patch.object(
            runner.dispatcher, "dispatch", side_effect=arbiter_and_fixer_dispatch
        ),
        patch.object(runner, "_run_scoped_tests", return_value=(True, "ok")),
        patch.object(runner, "run_intermediate_check", return_value=(True, "ok")),
    ):
        ok = runner.step_cross_model_review()

    assert ok is False
    assert len(run_cmds) == 2
    assert "--force" not in run_cmds[0]
    assert "--force" in run_cmds[1]
    assert runner.state.cross_model_round == 3
    # Zero Round 4 dispatches: Role 2.1 + Role 2.3 ran strictly for Round 2
    assert dispatches == [(2, "ai_architect_reviewer"), (2, "programmer")]
    assert runner.state.active_stage == lifecycle_runner.StageName.HALTED.value
    assert runner.state.halt_reason == "PIVOT_EXHAUSTED_FIX_LOOP"

    fam_state = full_auto_mode.read_full_auto_state(repo)
    assert fam_state["arbiter_extra_round_used"].get(epic) is True
    assert fam_state["armed"] is False
    assert fam_state["disarmed_reason"] == "PIVOT_EXHAUSTED_FIX_LOOP"


# =============================================================================
# Class-based Integration & Branch Coverage Suite
# =============================================================================


class TestMrtrFullAutoOpposeAndStampIntegration:
    """[Tier C - Integration] Full Auto Anti-False-Oppose Guard, Gate 2 stamp, and runner reporting."""

    def test_mrtr_hp_04_client_production_still_refuses_load_bearing_gate2_stamp(
        self, tmp_path: Path
    ) -> None:
        """[MRTR-HP-04] Removing critic_design.json check preserves strict client-production load-bearing Gate 2 refusal."""
        repo = tmp_path / "repo_strict_g2"
        epic = "demo"
        _seed_demo_repo(
            repo,
            epic=epic,
            tier="client-production",
            load_bearing_paths=("src/pay/**",),
            task_allowed=("src/pay/ledger.py",),
        )
        full_auto_mode.arm_full_auto(
            repo, epics=[epic], base_branch="main", ttl_hours=12.0
        )

        refused = _run_resume(
            repo,
            "--gate",
            "2",
            "--epic",
            epic,
            "--by",
            "full-auto",
            "--approved",
            "[FULL-AUTO] Gate 2 ready",
        )
        assert refused.returncode != 0
        assert "client-production" in refused.stderr
        assert "task_01_service" in refused.stderr

    def test_mrtr_ec_04_apply_review_position_outcome_all_branches(
        self, tmp_path: Path
    ) -> None:
        """[MRTR-EC-04] apply_review_position_outcome handles approve, concerns, non-critical oppose, critical oppose, and invalid positions."""
        repo = tmp_path / "repo_outcome"
        epic = "demo"
        _seed_demo_repo(repo, epic=epic, tier="oss")
        full_auto_mode.arm_full_auto(
            repo, epics=["parent", epic], base_branch="main", ttl_hours=12.0
        )
        full_auto_mode.complete_epic(repo, "parent")
        sha = "abcdef1234567890"

        for neutral in (None, "", "approve", "no-objection", "no objection"):
            res = full_auto_mode.apply_review_position_outcome(
                repo,
                epic,
                kind="principal",
                round_num=1,
                sha=sha,
                position=neutral,
                critical_count=0,
                provider="codex",
                strongest_objection="none",
            )
            assert res == {"action": "continue", "decision_id": None}
        assert _read_ledger(repo, epic) == []

        concerns_res = full_auto_mode.apply_review_position_outcome(
            repo,
            epic,
            kind="code",
            round_num=1,
            sha=sha,
            position="concerns",
            critical_count=0,
            provider="claude",
            strongest_objection="Cache invalidation is coarse.",
        )
        assert concerns_res == {"action": "continue", "decision_id": "FAD-01"}
        # Deduplicated on repeated invocation
        assert (
            full_auto_mode.apply_review_position_outcome(
                repo,
                epic,
                kind="code",
                round_num=1,
                sha=sha,
                position="concerns",
                critical_count=0,
                provider="claude",
                strongest_objection="Cache invalidation is coarse.",
            )
            == concerns_res
        )

        oppose_non_crit = full_auto_mode.apply_review_position_outcome(
            repo,
            epic,
            kind="principal",
            round_num=2,
            sha=sha,
            position="oppose",
            critical_count=0,
            provider="codex",
            strongest_objection="Prefer explicit state enum.",
        )
        assert oppose_non_crit == {"action": "continue", "decision_id": "FAD-02"}

        entries = _read_ledger(repo, epic)
        assert [e["trigger"] for e in entries] == [
            "REVIEW_CONCERNS_RECORDED",
            "REVIEW_OPPOSE_NON_CRITICAL",
        ]
        assert entries[0]["reported_location"] == "code-round1@abcdef123456"
        assert entries[1]["reported_location"] == "principal-round2@abcdef123456"
        assert full_auto_mode.is_full_auto_armed(repo, epic) is True

        with pytest.raises(ValueError, match="Unknown review position"):
            full_auto_mode.apply_review_position_outcome(
                repo,
                epic,
                kind="code",
                round_num=1,
                sha=sha,
                position="maybe",
                critical_count=0,
                provider="codex",
            )

        oppose_crit = full_auto_mode.apply_review_position_outcome(
            repo,
            epic,
            kind="code",
            round_num=2,
            sha=sha,
            position="oppose",
            critical_count=1,
            provider="codex",
            strongest_objection="Data loss on concurrent write.",
        )
        assert oppose_crit == {
            "action": "halt",
            "halt_code": "REVIEW_OPPOSE_CRITICAL",
            "decision_id": None,
        }
        state = full_auto_mode.read_full_auto_state(repo)
        assert state["armed"] is False
        assert state["disarmed_reason"] == "REVIEW_OPPOSE_CRITICAL"
        pending = _read_pending(repo, epic)
        assert pending is not None
        assert pending["kind"] == "blocker"
        assert "Data loss on concurrent write." in pending["reason"]
        assert "Partial Queue Recovery" in pending["reason"]

    def test_mrtr_st_04_principal_oppose_critical_and_live_human_read_line(
        self, tmp_path: Path
    ) -> None:
        """[MRTR-ST-04] Principal Review oppose+Critical hard-halts without Arbiter, and _human_read_line replaces stale review/critic codes with live evaluate_review_record codes."""
        repo = tmp_path / "repo_st04_pr"
        epic = "demo"
        epic_dir = _seed_demo_repo(repo, epic=epic, tier="oss")
        full_auto_mode.arm_full_auto(
            repo, epics=[epic], base_branch="main", ttl_hours=12.0
        )

        head_sha = _git(repo, "rev-parse", "HEAD")
        principal_md = epic_dir / "principal_review.md"
        pr_round1 = f"# Principal Review: {epic}\n\n" + _format_merged_round(
            1,
            verdict="CHANGES REQUIRED",
            position="oppose",
            strongest_objection="HLD allows unsynchronized lock-file deletion.",
            cli="claude",
            family="anthropic",
            sha=head_sha,
            rows=(
                (
                    1,
                    "Critical",
                    f".devtool/epic/{epic}/{epic}.md:5",
                    "Lock-file deletion breaks mutual exclusion.",
                    "",
                ),
            ),
        )
        principal_md.write_text(pr_round1, encoding="utf-8")
        triage_out = _run_real_triage(repo, epic, kind="principal")
        assert (
            "- **Action**: CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)" in triage_out
        )
        principal_md.unlink()

        runner = lifecycle_runner.LifecycleRunner(
            root=repo,
            epic_slug=epic,
            config=lifecycle_runner.RunnerConfig(base_branch="main"),
        )
        runner.quota_gate = lambda *_a, **_kw: 0
        real_run = subprocess.run

        def route_pr(cmd: Any, **kwargs: Any) -> Any:
            if isinstance(cmd, list) and any(
                "run_external_review.py" in str(c) for c in cmd
            ):
                if "run" in cmd:
                    principal_md.write_text(pr_round1, encoding="utf-8")
                    return MagicMock(returncode=1, stdout="", stderr="")
                if "triage" in cmd:
                    return MagicMock(returncode=0, stdout=triage_out, stderr="")
            return real_run(cmd, **kwargs)

        with (
            patch.object(lifecycle_runner.subprocess, "run", side_effect=route_pr),
            patch.object(
                runner.dispatcher,
                "dispatch",
                side_effect=AssertionError("Arbiter must not run"),
            ),
        ):
            assert runner.step_principal_review() is False

        assert runner.state.halt_reason == "REVIEW_OPPOSE_CRITICAL"
        assert (
            full_auto_mode.read_full_auto_state(repo)["disarmed_reason"]
            == "REVIEW_OPPOSE_CRITICAL"
        )

        # Verify _human_read_line strips stale critic-*/review-* codes and appends live review-concerns + same-family-review
        _git(repo, "checkout", "-q", "-b", f"epic/{epic}")
        (repo / "src" / "service.py").write_text(
            "def compute(x: int) -> int:\n    return x + 10\n",
            encoding="utf-8",
        )
        _git(repo, "add", "src/service.py")
        _git(repo, "commit", "-q", "-m", "[DEMO] Modify service")
        prod_sha = _git(repo, "rev-parse", "HEAD")

        (epic_dir / "review_results.md").write_text(
            f"# Cross-Model Review: {epic}\n\n"
            + _format_merged_round(
                1,
                verdict="PASS",
                position="concerns",
                strongest_objection="Same-family fallback review.",
                cli="agy",
                model="gemini-4-carbon-high",
                family="google (same-family fallback)",
                sha=prod_sha,
                rows=(),
            ),
            encoding="utf-8",
        )
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "[DEMO] Commit review_results")

        tree_fp = verify_polyglot_registry.compute_code_tree_fingerprint(repo)
        audit_path = repo / "build" / "quality" / "epic_audit.json"
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        audit_path.write_text(
            json.dumps(
                {
                    "human_read": False,
                    "reasons": [
                        "load-bearing-path",
                        "critic-missing",
                        "review-missing",
                    ],
                    "code_tree_sha": tree_fp,
                }
            ),
            encoding="utf-8",
        )
        assert (
            runner._human_read_line()
            == "HUMAN_READ_REQUIRED: yes reasons=load-bearing-path,review-concerns,same-family-review"
        )

        # Verify _critic_gate5_block fallback on RuntimeError renders **Red-Team Review** + review-missing sentence
        fallback_block = lifecycle_runner._critic_gate5_block(
            repo, epic, "no-such-base-ref"
        )
        assert fallback_block[0] == "**Red-Team Review**"
        assert critic_review.REVIEW_REASON_SENTENCES["review-missing"] in "\n".join(
            fallback_block
        )

    def test_mrtr_ar_03_circuit_breakers_map_blockers_without_false_zero_critical_match(
        self, tmp_path: Path
    ) -> None:
        """[MRTR-AR-03] evaluate_circuit_breakers and _evaluate_armed_circuit_breaker handle MAX_ROUNDS_BLOCKERS_REMAINING, REVIEW_OPPOSE_CRITICAL, and never false-match '0 Critical'."""
        repo = tmp_path / "repo_cb"
        epic = "demo"
        _seed_demo_repo(repo, epic=epic, tier="oss")
        runner = lifecycle_runner.LifecycleRunner(
            root=repo,
            epic_slug=epic,
            config=lifecycle_runner.RunnerConfig(base_branch="main"),
        )
        assert runner._resolve_external_review_bounds("code") == 2

        minor_sweep_triage = (
            "## Findings\n\n"
            "| # | Severity | Location | Problem | Assessment | Evidence | Proposed action |\n"
            "|---|----------|----------|---------|------------|----------|-----------------|\n"
            "| 1 | Minor | src/service.py:1 | Nit | ? | ? | Fix |\n\n"
            "## Auto-Triage Gate\n\n"
            "- **Action**: AUTO_PASS_FINAL_MINOR_SWEEP\n"
            "- **Directive**: 0 Critical and 0 Important findings (1 Minor).\n"
        )
        assert (
            runner.evaluate_circuit_breakers(
                "code", 2, triage_stdout=minor_sweep_triage
            )
            is None
        )
        assert (
            runner._evaluate_armed_circuit_breaker(
                "code", 2, triage_stdout=minor_sweep_triage
            )
            is None
        )

        important_triage = (
            "## Findings\n\n"
            "| # | Severity | Location | Problem | Assessment | Evidence | Proposed action |\n"
            "|---|----------|----------|---------|------------|----------|-----------------|\n"
            "| 1 | Important | src/service.py:1 | Missing validation | ? | ? | Add guard |\n\n"
            "## Auto-Triage Gate\n\n"
            "- **Action**: AUTO_FIX_ELIGIBLE\n"
            "- **Directive**: 1 Important finding remaining.\n"
        )
        assert (
            runner.evaluate_circuit_breakers("code", 2, triage_stdout=important_triage)
            == "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"
        )
        assert (
            runner._evaluate_armed_circuit_breaker(
                "code", 2, triage_stdout=important_triage
            )
            == "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"
        )

        oppose_crit_triage = (
            "## Auto-Triage Gate\n\n"
            "- **Action**: CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)\n"
        )
        assert (
            runner.evaluate_circuit_breakers(
                "code", 1, triage_stdout=oppose_crit_triage
            )
            == "CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)"
        )
        assert (
            runner._evaluate_armed_circuit_breaker(
                "code", 1, triage_stdout=oppose_crit_triage
            )
            == "CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)"
        )
