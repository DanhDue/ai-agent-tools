"""Tier C integration tests for cross-family routing, load-bearing exit 3, and critic CLI retirement.

Covers BDD scenarios:
- MRTR-HP-02: Auto-quota partitions cross-family providers ahead of same-family authors across Stage 2 and Stage 3
- MRTR-EC-02: Non-load-bearing epic falls back to same-family only after cross-family exhaustion with explicit stderr and round disclosure
- MRTR-AR-02: Load-bearing epics fail closed with exit 3 on cross-family exhaustion at both Stage 2 R10 and Stage 3 diff boundaries and reject unknown-family models
- MRTR-FR-03: Retired standalone critic CLI subcommands fail closed with exit 2 and ADR 0002 migration guidance without calling providers
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
REVIEW_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)
for _p in (SCRIPTS_DIR, REVIEW_SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import critic_review  # noqa: E402
import run_external_review as rer  # noqa: E402
from task_contract import ContractError  # noqa: E402

EPIC = "demo"
EPIC_REL = f".devtool/epic/{EPIC}"
AMBIENT_GIT = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
PASS_REPLY = (
    "Position: approve\n"
    "Strongest-Objection: none\n"
    "Top-3-Risks:\n"
    "1. none\n"
    "Verdict: PASS\n"
)
FULL_QUOTA: dict[str, Any] = {
    "status": "ACTIVE",
    "hasArgon": True,
    "argonWeekly": {"fraction": 0.90},
    "gemini5h": {"fraction": 0.90},
    "geminiWeekly": {"fraction": 0.90},
    "claude5h": {"fraction": 0.90},
    "creditsPool": {"fraction": 0.90, "limit": 1000.0, "remaining": 900.0},
}
LOW_QUOTA: dict[str, Any] = {
    "status": "ACTIVE",
    "hasArgon": True,
    "argonWeekly": {"fraction": 0.01},
    "gemini5h": {"fraction": 0.01},
    "geminiWeekly": {"fraction": 0.01},
    "claude5h": {"fraction": 0.01},
    "creditsPool": {"fraction": 0.01, "limit": 1000.0, "remaining": 1.0},
}


def _clean_git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in AMBIENT_GIT}
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    return env


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _write_files(root: Path, files: Mapping[str, str]) -> None:
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _commit(root: Path, message: str, files: Mapping[str, str]) -> str:
    _write_files(root, files)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


def _build_hld(design_model: str = "claude-opus-5-5") -> str:
    return (
        "# Demo Epic High-Level Design\n\n"
        "## Table of Contents\n\n"
        "- [Meta Data](#meta-data)\n"
        "- [Architecture](#architecture)\n"
        "- [Least-Confident Decisions](#least-confident-decisions)\n"
        "- [Integration Test Plan](#integration-test-plan)\n"
        "- [Verification Environment](#verification-environment)\n"
        "- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)\n\n"
        "## Meta Data\n\n"
        "- **Epic name**: `demo`\n"
        "- **Status**: In Progress\n"
        "- **Change kind**: feature\n"
        f"- **Design model**: `{design_model}`\n\n"
        "## Architecture\n\n"
        "Demo architecture description.\n\n"
        "## Least-Confident Decisions\n\n"
        "### LCD-1: Minimal demo decision one\n\n"
        "- **Assumption**: Demo assumption one holds.\n"
        "- **If wrong**: Demo test catches drift one.\n"
        "- **Tasks**: `task_01_demo.md`\n\n"
        "### LCD-2: Minimal demo decision two\n\n"
        "- **Assumption**: Demo assumption two holds.\n"
        "- **If wrong**: Demo test catches drift two.\n"
        "- **Tasks**: `task_01_demo.md`\n\n"
        "### LCD-3: Minimal demo decision three\n\n"
        "- **Assumption**: Demo assumption three holds.\n"
        "- **If wrong**: Demo test catches drift three.\n"
        "- **Tasks**: `task_01_demo.md`\n\n"
        "## Integration Test Plan\n\n"
        "Integration test roots: tests\n"
        "Protected paths: .agents/quality/**\n"
        "Integration results: python3 -m pytest -q --junitxml=build/test-results/demo.xml tests/test_demo_integration.py -> build/test-results/demo.xml\n\n"
        "## Verification Environment\n\n"
        "- **Data Isolation**: Hermetic pytest tmp_path git fixture.\n"
        "- **Forbidden Live Stores**: None.\n\n"
        "## Kanban Tasks Breakdown\n\n"
        '1. [Task 01](task_01_demo.md) — Implement demo service (`DEMO-HP-01`; `review_tier: "full"`).\n'
    )


def _build_bdd() -> str:
    return (
        "# BDD Scenarios: Demo\n\n"
        "## Table of Contents\n\n"
        "- [Happy Path](#happy-path)\n\n"
        "## Happy Path\n\n"
        "```gherkin\n"
        "Scenario: [DEMO-HP-01] [Tier C - Integration] Demo happy path\n"
        "Given a demo repository\n"
        "When demo runs\n"
        "Then demo succeeds\n"
        "```\n"
    )


def _build_design_spec() -> str:
    return (
        "# Demo Design Specification\n\n"
        "## Table of Contents\n\n"
        "- [Overview](#overview)\n\n"
        "## Overview\n\n"
        "Approved demo specification.\n"
    )


def _build_task(
    *,
    allowed_files: Sequence[str],
    status: str = "todo",
    for_features: bool = False,
) -> str:
    hld_link = f"../epic/{EPIC}/{EPIC}.md" if for_features else f"{EPIC}.md"
    allowed_lines = "\n".join(f"- `{item}`" for item in allowed_files)
    return (
        "---\n"
        'id: "task_01_demo"\n'
        f'status: "{status}"\n'
        'priority: "high"\n'
        f'epic: "{EPIC}"\n'
        'labels: ["architecture"]\n'
        'order: "a01"\n'
        'review_tier: "full"\n'
        "---\n\n"
        "# Task 01: Implement demo service\n\n"
        f"Epic: [{EPIC}]({hld_link})\n\n"
        "## Requirement Analysis\n\n"
        "Implement the demo service respecting LCD-1, LCD-2, and LCD-3.\n\n"
        "## Files\n\n"
        "Allowed files:\n"
        f"{allowed_lines}\n\n"
        "Read-only context:\n"
        f"- `{EPIC_REL}/{EPIC}.md`\n\n"
        "### BDD SCENARIOS\n\n"
        "Covers: DEMO-HP-01\n\n"
        "```gherkin\n"
        "Scenario: [DEMO-HP-01] [Tier C - Integration] Demo happy path\n"
        "Given a demo repository\n"
        "When demo runs\n"
        "Then demo succeeds\n"
        "```\n\n"
        "## Verification\n\n"
        "| ID | Phase | Command | Expect | Needs |\n"
        "|----|-------|---------|--------|-------|\n"
        '| V1 | RED | `python3 -m pytest -q tests/test_demo_integration.py` | exit 1; contains "FAILED" | — |\n'
        '| V2 | GREEN | `python3 -m pytest -q tests/test_demo_integration.py` | exit 0; contains "passed" | — |\n'
        "| V3 | TIER-B | `ruff check src/service.py && mypy src/service.py` | exit 0 | — |\n"
        "| V4 | TIER-C | `python3 -m pytest -q --junitxml=build/test-results/demo.xml tests/test_demo_integration.py` | exit 0; results build/test-results/demo.xml | — |\n\n"
        "## Stop and Report If\n\n"
        "- A verification command fails unexpectedly.\n\n"
        "## Decisions Already Made\n\n"
        "- Follow LCD-1, LCD-2, and LCD-3 in `src/service.py`.\n\n"
        "## Definition of Done\n\n"
        "- [ ] Demo service passes verification (V2)\n"
        "- [ ] Lint and type checks pass (V3)\n"
        "- [ ] Integration results are recorded (V4)\n"
    )


def _write_personas(
    home: Path,
    *,
    priority: Sequence[str],
    programmer: str | None = None,
    architect: str | None = None,
    providers: Mapping[str, Mapping[str, Any]] | None = None,
) -> None:
    review: dict[str, Any] = {"provider_priority": list(priority)}
    if providers:
        review["providers"] = {k: dict(v) for k, v in providers.items()}
    layer: dict[str, Any] = {"schema_version": 1, "review": review}
    overrides: dict[str, Any] = {}
    if programmer is not None:
        overrides["programmer"] = {"model": programmer, "effort": "high"}
    if architect is not None:
        overrides["ai_architect_reviewer"] = {"model": architect, "effort": "high"}
    if overrides:
        layer["overrides"] = overrides
    target = home / ".d3nexus" / "personas.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(layer, indent=2) + "\n", encoding="utf-8")


def _init_epic_repo(
    tmp_path: Path,
    *,
    name: str = "repo",
    design_model: str = "claude-opus-5-5",
    allowed_files: Sequence[str] = ("src/service.py",),
    charter: Mapping[str, Any] | None = None,
    extra_base_files: Mapping[str, str] | None = None,
    with_code_change: bool = False,
    code_change_files: Mapping[str, str] | None = None,
) -> Path:
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "demo@example.com")
    _git(repo, "config", "user.name", "Demo")

    base_files: dict[str, str] = {
        ".gitignore": "build/\n.devtool/state/\n.devtool/logs/\n.pytest_cache/\n__pycache__/\n",
        "README.md": "# Demo Repo\n",
        "src/service.py": "def run() -> int:\n    return 1\n",
        "tests/test_demo_integration.py": (
            "# [DEMO-HP-01]\ndef test_demo_hp_01() -> None:\n    assert True\n"
        ),
    }
    if extra_base_files:
        base_files.update(extra_base_files)
    if charter is not None:
        base_files[".agents/config/charter.json"] = json.dumps(charter, indent=2) + "\n"
    _commit(repo, "[INIT] Initial commit", base_files)
    _git(repo, "checkout", "-q", "-b", "epic/demo")

    epic_files = {
        f"{EPIC_REL}/2026-12-16-demo-design.md": _build_design_spec(),
        f"{EPIC_REL}/{EPIC}.md": _build_hld(design_model=design_model),
        f"{EPIC_REL}/bdd_scenarios.md": _build_bdd(),
        f"{EPIC_REL}/task_01_demo.md": _build_task(
            allowed_files=allowed_files, for_features=False
        ),
        ".devtool/features/task_01_demo.md": _build_task(
            allowed_files=allowed_files, for_features=True
        ),
    }
    _commit(repo, "[DEMO] Add epic design artefacts", epic_files)

    if with_code_change:
        changes = dict(
            code_change_files or {"src/service.py": "def run() -> int:\n    return 2\n"}
        )
        _commit(repo, "[DEMO] Implement demo service", changes)

    xml_path = repo / "build" / "test-results" / "demo.xml"
    xml_path.parent.mkdir(parents=True, exist_ok=True)
    xml_path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<testsuites><testsuite name="demo" tests="1">'
        '<testcase name="test_demo_hp_01" classname="tests.test_demo_integration"/>'
        "</testsuite></testsuites>\n",
        encoding="utf-8",
    )
    return repo


def _provider_from_argv(argv: Sequence[str]) -> str:
    head = Path(argv[0]).name if argv else "unknown"
    if head == "zsh":
        return "agy"
    if head in ("kiro-cli", "kiro"):
        return "kiro"
    return head


def _run_rer(
    repo: Path,
    home: Path,
    argv: Sequence[str],
) -> tuple[int, str, str]:
    out_buf, err_buf = io.StringIO(), io.StringIO()
    old_cwd = Path.cwd()
    env = {
        "HOME": str(home),
        "REAL_HOME": str(home),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "AGY_PROFILE": "",
        "ANTIGRAVITY_PROFILE": "",
    }
    os.chdir(repo)
    try:
        with (
            mock.patch.dict(os.environ, env),
            contextlib.redirect_stdout(out_buf),
            contextlib.redirect_stderr(err_buf),
        ):
            for var in AMBIENT_GIT:
                os.environ.pop(var, None)
            rc = rer.main(list(argv))
    finally:
        os.chdir(old_cwd)
    return rc, out_buf.getvalue(), err_buf.getvalue()


@pytest.fixture(autouse=True)
def _isolated_env_and_hooks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for var in (*AMBIENT_GIT, "AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    try:
        yield home
    finally:
        for attr in (
            "_pool_override",
            "_quota_fetcher_override",
            "_launcher_override",
            "_preflight_override",
            "_binary_resolver_override",
            "_resident_probe_override",
        ):
            if hasattr(rer, attr):
                setattr(rer, attr, None)


def _install_stubs(
    *,
    quota_by_cli: Mapping[str, Mapping[str, Any]] | None = None,
    launcher: Callable[..., tuple[int | None, str, str]] | None = None,
) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []
    rer._binary_resolver_override = lambda cli: f"/fake/bin/{cli}"
    rer._preflight_override = lambda: True
    rer._resident_probe_override = lambda _prof: False
    rer._quota_fetcher_override = lambda cli, _prof=None: dict(
        (quota_by_cli or {}).get(cli, FULL_QUOTA)
    )

    def _default_launcher(
        argv: Sequence[str], *, profile: str | None = None, **_kw: Any
    ) -> tuple[int | None, str, str]:
        prov = _provider_from_argv(argv)
        prof = str(profile or "default")
        calls.append((prov, prof))
        if launcher is not None:
            return launcher(prov, prof, argv)
        return (0, PASS_REPLY, "")

    rer._launcher_override = _default_launcher
    return calls


# ---------------------------------------------------------------------------
# Top-level BDD Scenario Functions (MRTR-HP-02, MRTR-EC-02, MRTR-AR-02, MRTR-FR-03)
# ---------------------------------------------------------------------------


def test_mrtr_hp_02_auto_quota_prioritizes_cross_family_across_stage2_and_stage3(
    tmp_path: Path,
) -> None:
    """[MRTR-HP-02] [Tier C - Integration] Auto-quota partitions cross-family providers ahead of same-family authors across Stage 2 and Stage 3."""
    home = tmp_path / "home"
    _write_personas(
        home,
        priority=["claude", "codex", "agy"],
        programmer="codex-gpt",
    )
    repo = _init_epic_repo(
        tmp_path,
        design_model="claude-opus-5-5",
        with_code_change=True,
    )
    calls = _install_stubs()

    rc_p, _out_p, err_p = _run_rer(
        repo,
        home,
        [
            "run",
            "--kind",
            "principal",
            "--epic-dir",
            EPIC,
            "--base",
            "main",
            "--auto-quota",
            "--strict-cross-family",
        ],
    )
    assert rc_p == 0, err_p
    assert calls == [("codex", "default")]
    principal_md = (repo / EPIC_REL / "principal_review.md").read_text(encoding="utf-8")
    assert "- **CLI**: codex" in principal_md
    assert "- **Family**: openai" in principal_md
    assert "- **Skipped**:" in principal_md
    assert "claude" in principal_md and "deferred" in principal_md

    _git(repo, "add", f"{EPIC_REL}/principal_review.md")
    _git(repo, "commit", "-q", "-m", "[DEMO] Record Stage 2 principal review")
    calls.clear()
    rc_c, _out_c, err_c = _run_rer(
        repo,
        home,
        [
            "run",
            "--kind",
            "code",
            "--epic-dir",
            EPIC,
            "--base",
            "main",
            "--auto-quota",
            "--no-receipt-check",
            "--strict-cross-family",
        ],
    )
    assert rc_c == 0, err_c
    assert len(calls) == 1 and calls[0][0] == "agy"
    code_md = (repo / EPIC_REL / "review_results.md").read_text(encoding="utf-8")
    assert "- **CLI**: agy" in code_md
    assert "- **Family**: google" in code_md
    skipped_lines = [
        ln for ln in code_md.splitlines() if ln.startswith("- **Skipped**:")
    ]
    assert len(skipped_lines) == 1
    assert "claude" in skipped_lines[0]
    assert "codex" in skipped_lines[0]


def test_mrtr_ec_02_non_load_bearing_falls_back_to_same_family_with_stderr_and_metadata(
    tmp_path: Path,
) -> None:
    """[MRTR-EC-02] [Tier C - Integration] Non-load-bearing epic falls back to same-family only after cross-family exhaustion with explicit stderr and round disclosure."""
    home = tmp_path / "home"
    _write_personas(
        home,
        priority=["codex", "agy", "claude"],
        programmer="claude-opus",
    )
    repo = _init_epic_repo(
        tmp_path,
        design_model="claude-opus-5-5",
        with_code_change=True,
    )

    def _launcher(
        prov: str, _prof: str, _argv: Sequence[str]
    ) -> tuple[int | None, str, str]:
        if prov == "agy":
            return (1, "", "HTTP 429 Too Many Requests: quota exhausted")
        return (0, PASS_REPLY, "")

    calls = _install_stubs(
        quota_by_cli={"codex": LOW_QUOTA, "agy": FULL_QUOTA, "claude": FULL_QUOTA},
        launcher=_launcher,
    )

    rc, _out, err = _run_rer(
        repo,
        home,
        [
            "run",
            "--kind",
            "code",
            "--epic-dir",
            EPIC,
            "--base",
            "main",
            "--auto-quota",
            "--no-receipt-check",
            "--strict-cross-family",
        ],
    )
    assert rc == 0, err
    assert [prov for prov, _ in calls] == ["agy", "claude"]
    assert (
        "warning: all cross-family review candidates exhausted; "
        "falling back to same-family claude/default (anthropic)"
    ) in err
    code_md = (repo / EPIC_REL / "review_results.md").read_text(encoding="utf-8")
    assert "- **Family**: anthropic (same-family fallback)" in code_md
    skipped_lines = [
        ln for ln in code_md.splitlines() if ln.startswith("- **Skipped**:")
    ]
    assert len(skipped_lines) == 1
    assert "codex/default: SKIPPED" in skipped_lines[0]
    assert "agy/" in skipped_lines[0]
    assert "quota" in skipped_lines[0].lower()


def test_mrtr_ar_02_load_bearing_fails_closed_exit_3_and_rejects_unknown_family_models(
    tmp_path: Path,
) -> None:
    """[MRTR-AR-02] [Tier C - Integration] Load-bearing epics fail closed with exit 3 on cross-family exhaustion at both Stage 2 R10 and Stage 3 diff boundaries and reject unknown-family models."""
    home = tmp_path / "home"
    charter = {
        "schema_version": 1,
        "tier": "oss",
        "load_bearing_paths": ["rules/**", "scripts/verify.sh"],
    }

    # Repo A: Stage 2 (no code diff yet, task_01 lists rules/CRITICAL_RULES.md)
    _write_personas(home, priority=["claude", "codex", "agy"])
    repo_a = _init_epic_repo(
        tmp_path,
        name="repo_a",
        design_model="gemini-4-carbon-high",
        allowed_files=("rules/CRITICAL_RULES.md",),
        charter=charter,
        extra_base_files={"rules/CRITICAL_RULES.md": "# Rules\n"},
        with_code_change=False,
    )
    calls_a = _install_stubs(
        quota_by_cli={"claude": LOW_QUOTA, "codex": LOW_QUOTA, "agy": FULL_QUOTA}
    )

    rc_a, _out_a, err_a = _run_rer(
        repo_a,
        home,
        [
            "run",
            "--kind",
            "principal",
            "--epic-dir",
            EPIC,
            "--base",
            "main",
            "--auto-quota",
            "--strict-cross-family",
        ],
    )
    assert rc_a == rer.EXIT_CANDIDATES_EXHAUSTED == 3, err_a
    assert all(prov != "agy" for prov, _ in calls_a)
    assert calls_a == []
    assert "load-bearing epic (same-family fallback forbidden)" in err_a
    assert (
        "agy/default: SKIPPED (same-family 'google' fallback forbidden on load-bearing epic)"
        in err_a
    )

    # Repo B: Stage 3 (committed diff touches scripts/verify.sh; codex bound to mystery-llm-v1)
    _write_personas(
        home,
        priority=["claude", "codex", "agy"],
        providers={"codex": {"model": "mystery-llm-v1", "effort": "high"}},
    )
    repo_b = _init_epic_repo(
        tmp_path,
        name="repo_b",
        design_model="gemini-4-carbon-high",
        allowed_files=("scripts/verify.sh",),
        charter=charter,
        extra_base_files={"scripts/verify.sh": "#!/usr/bin/env bash\nexit 0\n"},
        with_code_change=True,
        code_change_files={
            "scripts/verify.sh": "#!/usr/bin/env bash\necho ok\nexit 0\n"
        },
    )
    calls_b = _install_stubs(
        quota_by_cli={"claude": LOW_QUOTA, "codex": FULL_QUOTA, "agy": FULL_QUOTA}
    )

    rc_b, _out_b, err_b = _run_rer(
        repo_b,
        home,
        [
            "run",
            "--kind",
            "code",
            "--epic-dir",
            EPIC,
            "--base",
            "main",
            "--auto-quota",
            "--no-receipt-check",
            "--strict-cross-family",
        ],
    )
    assert rc_b == rer.EXIT_CANDIDATES_EXHAUSTED == 3, err_b
    assert calls_b == []
    assert (
        "codex/default: SKIPPED (model 'mystery-llm-v1' has unknown model family)"
        in err_b
    )
    assert (
        "agy/default: SKIPPED (same-family 'google' fallback forbidden on load-bearing epic)"
        in err_b
    )


def test_mrtr_fr_03_retired_critic_cli_commands_exit_2_without_calling_providers(
    tmp_path: Path,
) -> None:
    """[MRTR-FR-03] [Tier C - Integration] Retired standalone critic CLI subcommands fail closed with exit 2 and ADR 0002 migration guidance without calling providers."""
    home = tmp_path / "home"
    _write_personas(home, priority=["claude", "codex", "agy"])
    repo = _init_epic_repo(tmp_path, with_code_change=True)

    def _forbid(*_args: Any, **_kwargs: Any) -> tuple[int, str, str]:
        raise AssertionError("provider launcher must never be invoked for retired CLI")

    rer._binary_resolver_override = lambda cli: f"/fake/bin/{cli}"
    rer._quota_fetcher_override = lambda _cli, _prof=None: dict(FULL_QUOTA)
    rer._launcher_override = _forbid

    invocations = (
        ["run", "--kind", "critic", "--epic-dir", EPIC, "--base", "main"],
        [
            "run",
            "--kind",
            "critic",
            "--target",
            "design",
            "--epic-dir",
            EPIC,
            "--base",
            "main",
        ],
        ["critic-eligibility", "--epic-dir", EPIC],
        ["critic-decision", "--epic-dir", EPIC, "--decision", "overrule"],
    )
    for argv in invocations:
        rc, _out, err = _run_rer(repo, home, argv)
        assert rc == 2, f"expected exit 2 for {argv}, got {rc}; stderr={err}"
        assert "retired under ADR 0002" in err, err
        assert list((repo / EPIC_REL).glob("critic_*.json")) == []


# ---------------------------------------------------------------------------
# Class-based Integration & Branch Coverage Suite
# ---------------------------------------------------------------------------


class TestMrtrCrossFamilyRoutingIntegration:
    """Additional branch coverage for cross-family routing, load-bearing guards, and report aliases."""

    def test_max_review_rounds_default_is_two(self) -> None:
        assert rer.MAX_REVIEW_ROUNDS == 2
        assert rer.DEFAULT_REVIEW_CONFIG["max_rounds"] == 2
        assert rer.DEFAULT_REVIEW_CONFIG["max_principal_review_passes"] == 2
        assert rer.DEFAULT_REVIEW_CONFIG["max_cross_model_review_passes"] == 2

    def test_excluded_author_families_relaxes_programmer_when_no_third_family_exists(
        self, tmp_path: Path
    ) -> None:
        home = tmp_path / "home"
        _write_personas(
            home,
            priority=["claude", "codex"],
            programmer="codex-gpt",
        )
        repo = _init_epic_repo(
            tmp_path,
            design_model="claude-opus-5-5",
            with_code_change=True,
        )
        cfg = rer.load_review_config(repo, real_home=home)
        design_fams, excluded = rer._excluded_author_families(
            repo, EPIC, "code", ["claude", "codex"], cfg, home
        )
        assert design_fams == ["anthropic"]
        assert excluded == ["anthropic"]

        # Without an HLD, falls back to ai_architect_reviewer binding.
        _write_personas(home, priority=["claude", "codex"], architect="claude-opus")
        cfg_no_hld = rer.load_review_config(repo, real_home=home)
        design_none, excluded_none = rer._excluded_author_families(
            repo, None, "principal", ["claude", "codex"], cfg_no_hld, home
        )
        assert design_none == ["anthropic"]
        assert excluded_none == ["anthropic"]

    def test_is_load_bearing_epic_handles_absent_doc_invalid_base_and_corrupt_charter(
        self, tmp_path: Path
    ) -> None:
        # 1. Absent charter -> False
        repo_plain = _init_epic_repo(tmp_path, name="plain", with_code_change=True)
        assert rer.is_load_bearing_epic(repo_plain, EPIC, "main") is False

        # 2. Valid charter: doc_path match & unresolvable base (merge_base=None guard)
        charter = {
            "schema_version": 1,
            "tier": "oss",
            "load_bearing_paths": ["rules/**"],
        }
        repo_doc = _init_epic_repo(
            tmp_path,
            name="doc_lb",
            charter=charter,
            allowed_files=("src/service.py",),
            extra_base_files={"rules/CRITICAL_RULES.md": "# Rules\n"},
        )
        assert rer.is_load_bearing_epic(repo_doc, EPIC, "no-such-base") is False
        assert (
            rer.is_load_bearing_epic(
                repo_doc, None, "no-such-base", doc_path="rules/CRITICAL_RULES.md"
            )
            is True
        )
        assert (
            rer.is_load_bearing_epic(
                repo_doc, None, "main", doc_path=".agents/config/charter.json"
            )
            is True
        )

        # 3. Corrupt charter at HEAD raises ContractError (fails closed with exit 2)
        _commit(
            repo_doc,
            "[DEMO] Corrupt charter",
            {".agents/config/charter.json": "{not valid json"},
        )
        with pytest.raises(ContractError, match="charter:"):
            rer.is_load_bearing_epic(repo_doc, EPIC, "main")

    def test_explicit_cli_tags_same_family_and_unknown_family_without_blocking(
        self, tmp_path: Path
    ) -> None:
        home = tmp_path / "home"
        _write_personas(
            home,
            priority=["claude", "codex", "agy"],
            programmer="codex-gpt",
        )
        charter = {
            "schema_version": 1,
            "tier": "oss",
            "load_bearing_paths": ["rules/**"],
        }
        repo = _init_epic_repo(
            tmp_path,
            design_model="claude-opus-5-5",
            allowed_files=("rules/CRITICAL_RULES.md",),
            charter=charter,
            extra_base_files={"rules/CRITICAL_RULES.md": "# Rules\n"},
            with_code_change=True,
            code_change_files={"rules/CRITICAL_RULES.md": "# Rules v2\n"},
        )
        _install_stubs()

        # Explicit --cli codex shares programmer family ("openai") -> tagged (same-family)
        rc1, _out1, err1 = _run_rer(
            repo,
            home,
            [
                "run",
                "--kind",
                "code",
                "--epic-dir",
                EPIC,
                "--base",
                "main",
                "--cli",
                "codex",
                "--no-receipt-check",
            ],
        )
        assert rc1 == 0, err1
        md = (repo / EPIC_REL / "review_results.md").read_text(encoding="utf-8")
        assert "- **Family**: openai (same-family)" in md
        _git(repo, "add", f"{EPIC_REL}/review_results.md")
        _git(repo, "commit", "-q", "-m", "[DEMO] Record round 1")

        # Explicit --cli agy is cross-family ("google") -> tagged cleanly
        rc2, _out2, err2 = _run_rer(
            repo,
            home,
            [
                "run",
                "--kind",
                "code",
                "--epic-dir",
                EPIC,
                "--base",
                "main",
                "--cli",
                "agy",
                "--no-receipt-check",
            ],
        )
        assert rc2 == 0, err2
        md2 = (repo / EPIC_REL / "review_results.md").read_text(encoding="utf-8")
        assert "- **Family**: google\n" in md2
        _git(repo, "add", f"{EPIC_REL}/review_results.md")
        _git(repo, "commit", "-q", "-m", "[DEMO] Record round 2")

        # Explicit --cli codex --model mystery-llm-v1 -> tagged unknown (same-family)
        rc3, _out3, err3 = _run_rer(
            repo,
            home,
            [
                "run",
                "--kind",
                "code",
                "--epic-dir",
                EPIC,
                "--base",
                "main",
                "--cli",
                "codex",
                "--model",
                "mystery-llm-v1",
                "--force",
                "--no-receipt-check",
            ],
        )
        assert rc3 == 0, err3
        md3 = (repo / EPIC_REL / "review_results.md").read_text(encoding="utf-8")
        assert "- **Family**: unknown (same-family)" in md3

    def test_review_report_and_critic_report_alias_share_gate5_output(
        self, tmp_path: Path
    ) -> None:
        home = tmp_path / "home"
        _write_personas(home, priority=["claude", "codex", "agy"])
        repo = _init_epic_repo(tmp_path, with_code_change=True)

        rc_rev, out_rev, err_rev = _run_rer(
            repo, home, ["review-report", "--epic-dir", EPIC, "--base", "main"]
        )
        rc_cri, out_cri, err_cri = _run_rer(
            repo, home, ["critic-report", "--epic-dir", EPIC, "--base", "main"]
        )
        assert rc_rev == 0, err_rev
        assert rc_cri == 0, err_cri
        assert out_rev == out_cri
        expected = "\n".join(critic_review.render_gate5_block(repo, EPIC, "main"))
        assert out_rev.rstrip("\n") == expected
        assert "**Red-Team Review**" in out_rev
        assert "**Least-Confident Decisions**" in out_rev

        rc_miss, out_miss, err_miss = _run_rer(
            repo,
            home,
            ["review-report", "--epic-dir", "no_such_epic", "--base", "main"],
        )
        assert rc_miss == 2
        assert out_miss == ""
        assert err_miss.startswith("error: epic directory not found")

    def test_resolve_candidate_providers_keeps_3_tuple_contract_and_partition_metadata(
        self, tmp_path: Path
    ) -> None:
        home = tmp_path / "home"
        _write_personas(
            home,
            priority=["claude", "codex", "agy"],
            providers={"codex": {"model": "mystery-llm-v1", "effort": "high"}},
        )
        repo = _init_epic_repo(tmp_path, design_model="claude-opus-5-5")
        args = argparse.Namespace(
            auto_quota=True,
            cli=None,
            model=None,
            thinking_level=None,
            provider_priority=None,
            epic_dir=EPIC,
        )
        candidates, _thresholds = rer._resolve_candidate_providers(
            repo, args, "principal", home
        )
        assert all(len(entry) == 3 for entry in candidates)
        assert [prov for prov, _, _ in candidates] == ["agy", "claude"]
        partition = getattr(args, "_candidate_partition", None)
        assert isinstance(partition, dict)
        assert [e[0] for e in partition["cross_entries"]] == ["agy"]
        assert [e[0] for e in partition["same_entries"]] == ["claude"]
        assert any("mystery-llm-v1" in item for item in partition["unknown_skips"])
        assert partition["design_fams"] == ["anthropic"]
