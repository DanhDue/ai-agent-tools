"""Integration tests for principal auto-base derivation, scope-disclaimer guard, and --new-revision epoch archival.

Covers BDD scenarios:
- ERIF-HP-05: Principal review auto-derives pre-epic parent base commit when --base equals HEAD.
- ERIF-EC-04: Scope-disclaiming empty-diff PASS prose is rejected as unparseable_verdict while concise Verdict: PASS succeeds.
- ERIF-EC-05: rounds_in, critic_review, lifecycle_runner, and check_tasks ignore fenced ## Round headings in archives
  and preserve findings below embedded ## Summary or ## Findings headings.
- ERIF-ST-03: --new-revision archives committed rounds monotonically with K = max(existing_revs) + 1 using post-archival
  source history and resets downstream parsers to active Round 1 while serializing lifecycle_runner writers on canonical target locks.
- ERIF-AR-03: --new-revision on a fresh epic without existing rounds is an idempotent no-op.
"""

from __future__ import annotations

from collections.abc import Mapping
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import ModuleType
from typing import Any
from unittest import mock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
REVIEW_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)
RUNNER_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-lifecycle" / "resources" / "scripts"
CHECK_TASKS_SCRIPTS_DIR = REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"

for _p in (REVIEW_SCRIPTS_DIR, RUNNER_SCRIPTS_DIR, CHECK_TASKS_SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rer: Any = _load_module(
    "run_external_review", REVIEW_SCRIPTS_DIR / "run_external_review.py"
)
critic_review: Any = _load_module(
    "critic_review", REVIEW_SCRIPTS_DIR / "critic_review.py"
)
lifecycle_runner: Any = _load_module(
    "lifecycle_runner", RUNNER_SCRIPTS_DIR / "lifecycle_runner.py"
)
check_tasks: Any = _load_module(
    "check_tasks", CHECK_TASKS_SCRIPTS_DIR / "check_tasks.py"
)


@pytest.fixture(autouse=True)
def _reset_rer_overrides() -> Any:
    yield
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


def _active_quota_stub(_cli: str, _profile: str | None = None) -> dict[str, Any]:
    return {
        "status": "ACTIVE",
        "five_hour": {"fraction": 0.90},
        "seven_day": {"fraction": 0.90},
        "gemini5h": {"fraction": 0.90},
        "geminiWeekly": {"fraction": 0.90},
    }


def _hermetic_env(
    home_dir: Path,
    bin_dir: Path | None = None,
    extra: Mapping[str, str] | None = None,
) -> dict[str, str]:
    base = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    path_val = (
        f"{bin_dir}{os.pathsep}{base.get('PATH', '')}"
        if bin_dir is not None
        else base.get("PATH", "")
    )
    env = {
        **base,
        "PATH": path_val,
        "HOME": str(home_dir),
        "REAL_HOME": str(home_dir),
        "AGY_PROFILE": "",
        "ANTIGRAVITY_PROFILE": "",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "ERIF Test",
        "GIT_AUTHOR_EMAIL": "erif@example.com",
        "GIT_COMMITTER_NAME": "ERIF Test",
        "GIT_COMMITTER_EMAIL": "erif@example.com",
    }
    if extra:
        env.update(extra)
    return env


def _git(cwd: Path, env: Mapping[str, str], *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=dict(env),
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def _install_bin(bin_dir: Path, name: str, script: str) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    target = bin_dir / name
    target.write_text(script, encoding="utf-8")
    target.chmod(0o755)
    return target


def _write_ready_epic_files(
    repo: Path,
    epic_slug: str = "demo_epic",
    *,
    design_model: str = "qwen2.5-coder:32b",
) -> None:
    epic_dir = repo / ".devtool" / "epic" / epic_slug
    features_dir = repo / ".devtool" / "features"
    epic_dir.mkdir(parents=True, exist_ok=True)
    features_dir.mkdir(parents=True, exist_ok=True)

    (epic_dir / f"2026-12-17-{epic_slug}-design.md").write_text(
        "# Demo Design Spec\n\n"
        "## Table of Contents\n\n"
        "- [Goal](#goal)\n"
        "- [Acceptance](#acceptance)\n\n"
        "## Goal\n\n"
        "Keep lock acquisition deterministic.\n\n"
        "## Acceptance\n\n"
        "Lock acquisition returns True.\n",
        encoding="utf-8",
    )
    (epic_dir / f"{epic_slug}.md").write_text(
        "# Demo High-Level Design\n\n"
        "## Table of Contents\n\n"
        "- [Meta Data](#meta-data)\n"
        "- [Least-Confident Decisions](#least-confident-decisions)\n"
        "- [Impact Analysis](#impact-analysis)\n"
        "- [Shared Contract Impact](#shared-contract-impact)\n"
        "- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)\n"
        "- [Verification Environment](#verification-environment)\n"
        "- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)\n"
        "- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)\n\n"
        "## Meta Data\n\n"
        f"- **Epic name**: `{epic_slug}`\n"
        "- **Status**: In Progress\n"
        "- **Change kind**: feature\n"
        f"- **Design model**: `{design_model}`\n\n"
        "## Least-Confident Decisions\n\n"
        "### LCD-1: Bounded lock backoff default\n\n"
        "- **Assumption**: `acquire_lock` returns without sleeping.\n"
        "- **If wrong**: `test_demo_hp_01` fails immediately.\n"
        "- **Tasks**: `task_01_sample.md`\n\n"
        "### LCD-2: Positive retry threshold\n\n"
        "- **Assumption**: `retries > 0` matches callers.\n"
        "- **If wrong**: `test_demo_hp_01` fails immediately.\n"
        "- **Tasks**: `task_01_sample.md`\n\n"
        "### LCD-3: Zero external dependencies\n\n"
        "- **Assumption**: Stdlib suffices for `src/lock.py`.\n"
        "- **If wrong**: Import failure surfaces immediately.\n"
        "- **Tasks**: `task_01_sample.md`\n\n"
        "## Impact Analysis\n\n"
        "| File | Change |\n"
        "| --- | --- |\n"
        "| `src/lock.py` | Update `acquire_lock` |\n\n"
        "## Shared Contract Impact\n\n"
        "None.\n\n"
        "## Integration Test Plan and Boundary Matrix\n\n"
        "Integration test roots: tests\n"
        f"Protected paths: .devtool/epic/{epic_slug}/bdd_scenarios.md\n"
        "Integration results: true -> build/demo.xml\n\n"
        "## Verification Environment\n\n"
        "- **Data Isolation**: tmp_path only.\n"
        "- **Forbidden Live Stores**: None.\n\n"
        "## Comprehensive BDD Scenario Coverage\n\n"
        "Covers `DEMO-HP-01` in [bdd_scenarios.md](bdd_scenarios.md).\n\n"
        "## Kanban Tasks Breakdown\n\n"
        "1. [Task 01](task_01_sample.md) — Update `acquire_lock` (`DEMO-HP-01`).\n",
        encoding="utf-8",
    )
    (epic_dir / "bdd_scenarios.md").write_text(
        "# BDD Scenarios: Demo\n\n"
        "## Table of Contents\n\n"
        "- [Happy Path](#happy-path)\n\n"
        "## Happy Path\n\n"
        "```gherkin\n"
        "Scenario: [DEMO-HP-01] [Tier C - Integration] Lock acquisition returns True\n"
        "Given a lock module\n"
        "When acquire_lock runs\n"
        "Then it returns True\n"
        "```\n",
        encoding="utf-8",
    )
    task_body = (
        "---\n"
        'id: "task_01_sample"\n'
        'status: "todo"\n'
        'priority: "high"\n'
        "assignee: null\n"
        f'epic: "{epic_slug}"\n'
        "dueDate: null\n"
        'created: "2026-12-17T10:00:00+07:00"\n'
        'modified: "2026-12-17T10:00:00+07:00"\n'
        "completedAt: null\n"
        'labels: ["lock"]\n'
        'order: "a01"\n'
        'review_tier: "full"\n'
        "---\n\n"
        "# Task 01: Sample Lock Backoff\n\n"
        f"Epic: [{epic_slug}]({epic_slug}.md)\n\n"
        "## Requirement Analysis\n\n"
        "Keep `acquire_lock` deterministic while honoring `LCD-1`, `LCD-2`, and `LCD-3`.\n\n"
        "## Files\n\n"
        "Allowed files:\n"
        "- `src/lock.py`\n"
        "- `tests/test_demo_integration.py`\n\n"
        "Read-only context:\n"
        f"- `.devtool/epic/{epic_slug}/{epic_slug}.md`\n\n"
        "## Impact Analysis & Blast Radius\n\n"
        "- **Target Files & Symbols**:\n"
        "  - `src/lock.py`: `acquire_lock`\n\n"
        "## BDD Scenarios\n\n"
        "Covers: DEMO-HP-01\n\n"
        "```gherkin\n"
        "Scenario: [DEMO-HP-01] [Tier C - Integration] Lock acquisition returns True\n"
        "Given a lock module\n"
        "When acquire_lock runs\n"
        "Then it returns True\n"
        "```\n\n"
        "## Verification\n\n"
        "| ID | Phase | Command | Expect | Needs |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| V1 | RED | `false` | exit 1 | — |\n"
        "| V2 | GREEN | `true` | exit 0 | — |\n"
        "| V3 | TIER-B | `ruff check src/lock.py tests/test_demo_integration.py && mypy src/lock.py tests/test_demo_integration.py` | exit 0 | — |\n"
        "| V4 | TIER-C | `true` | exit 0; results build/demo.xml | — |\n\n"
        "## Stop and Report If\n\n"
        "- A path does not match.\n\n"
        "## Decisions Already Made\n\n"
        "- Keep `acquire_lock` in `src/lock.py` (`LCD-1`, `LCD-2`, `LCD-3`).\n\n"
        "## Definition of Done\n\n"
        "- [x] `acquire_lock` implemented (V2, V3, V4)\n"
    )
    (epic_dir / "task_01_sample.md").write_text(task_body, encoding="utf-8")
    (features_dir / "task_01_sample.md").write_text(
        task_body.replace(
            f"]({epic_slug}.md)", f"](../epic/{epic_slug}/{epic_slug}.md)"
        ),
        encoding="utf-8",
    )


def _init_ready_epic_repo(
    tmp_path: Path,
    *,
    repo_name: str = "repo",
    epic_slug: str = "demo_epic",
    single_root_commit: bool = False,
) -> tuple[Path, Path, str, str, dict[str, str]]:
    """Create a hermetic git repo strictly in tmp_path where C0=README on main and C1=epic on main."""
    home_dir = tmp_path / f"home_{repo_name}"
    home_dir.mkdir(parents=True, exist_ok=True)
    env = _hermetic_env(home_dir)

    repo = tmp_path / repo_name
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, env, "init", "-q", "-b", "main")
    _git(repo, env, "config", "user.name", "ERIF Test")
    _git(repo, env, "config", "user.email", "erif@example.com")
    (repo / ".gitignore").write_text(
        "build/\n.devtool/state/\n.devtool/logs/\n.worktrees/\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "lock.py").write_text(
        "def acquire_lock(retries: int = 1) -> bool:\n    return retries > 0\n",
        encoding="utf-8",
    )
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "test_demo_integration.py").write_text(
        "def test_demo_hp_01() -> None:\n"
        '    """[DEMO-HP-01] Acquire lock returns True."""\n'
        "    assert True\n",
        encoding="utf-8",
    )
    if single_root_commit:
        _write_ready_epic_files(repo, epic_slug=epic_slug)
        _git(repo, env, "add", "-A")
        _git(repo, env, "commit", "-q", "-m", "Root commit with epic")
        c0 = _git(repo, env, "rev-parse", "HEAD")
        return repo, home_dir, c0, c0, env

    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Initial README on main")
    c0 = _git(repo, env, "rev-parse", "HEAD")

    _write_ready_epic_files(repo, epic_slug=epic_slug)
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Add demo_epic artefacts on main")
    c1 = _git(repo, env, "rev-parse", "HEAD")
    return repo, home_dir, c0, c1, env


def _run_rer_in_process(
    repo: Path,
    home_dir: Path,
    argv: list[str],
    *,
    bin_dir: Path | None = None,
    extra_env: Mapping[str, str] | None = None,
) -> tuple[int, str, str]:
    out_buf, err_buf = io.StringIO(), io.StringIO()
    env = _hermetic_env(home_dir, bin_dir=bin_dir, extra=extra_env)
    old_cwd = Path.cwd()
    os.chdir(repo)
    try:
        with (
            mock.patch.dict(os.environ, env, clear=True),
            contextlib.redirect_stdout(out_buf),
            contextlib.redirect_stderr(err_buf),
        ):
            rc = int(rer.main(argv))
    finally:
        os.chdir(old_cwd)
    return rc, out_buf.getvalue(), err_buf.getvalue()


def _install_capturing_reviewer(
    bin_dir: Path,
    name: str,
    prompt_out: Path,
    reply_text: str,
) -> Path:
    script = (
        f"#!{sys.executable}\n"
        "import pathlib, sys\n"
        f"pathlib.Path({str(prompt_out)!r}).write_text(sys.stdin.read(), encoding='utf-8')\n"
        f"sys.stdout.write({reply_text!r})\n"
    )
    return _install_bin(bin_dir, name, script)


def _claude_cache(home_dir: Path) -> Path:
    """The cache folder of the Claude CLI under `home_dir`, the one place outside its copy where the sandbox lets a stand-in `claude` write."""
    folder = home_dir / "Library" / "Caches" / "claude-cli-nodejs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


_CLEAN_PASS_REPLY = (
    "Position: approve\n"
    "Strongest-Objection: none\n"
    "Top-3-Risks:\n"
    "1. none\n"
    "Verdict: PASS\n"
)


# ---------------------------------------------------------------------------
# ERIF-HP-05: Principal auto-base derivation when --base equals HEAD
# ---------------------------------------------------------------------------


def test_erif_hp_05_principal_auto_derives_pre_epic_parent_base_when_base_equals_head(
    tmp_path: Path,
) -> None:
    """[ERIF-HP-05] Principal review auto-derives pre-epic parent base C0 when --base main equals HEAD (C1)."""
    repo, home_dir, c0, c1, _env = _init_ready_epic_repo(tmp_path)
    assert c0 != c1

    bin_dir = tmp_path / "bin"
    prompt_file = _claude_cache(home_dir) / "captured_claude_prompt.txt"
    _install_capturing_reviewer(bin_dir, "claude", prompt_file, _CLEAN_PASS_REPLY)
    rer._quota_fetcher_override = _active_quota_stub

    rc, _out, err = _run_rer_in_process(
        repo,
        home_dir,
        [
            "run",
            "--kind",
            "principal",
            "--epic-dir",
            "demo_epic",
            "--base",
            "main",
            "--cli",
            "claude",
        ],
        bin_dir=bin_dir,
    )

    assert rc == 0, f"Expected exit 0, got {rc}.\nStderr:\n{err}"
    assert "auto-derived pre-epic base" in err
    assert c0[:7] in err

    captured_prompt = prompt_file.read_text(encoding="utf-8")
    assert f"Base commit: `{c0}`" in captured_prompt
    assert "Non-Interactive Empty-Diff Notice" not in captured_prompt
    assert "diff --git" in captured_prompt
    assert ".devtool/epic/demo_epic/demo_epic.md" in captured_prompt
    assert "task_01_sample.md" in captured_prompt


def test_erif_hp_05_root_commit_fallback_and_code_mode_isolation(
    tmp_path: Path,
) -> None:
    """[ERIF-HP-05] Root-commit epic falls back gracefully without raising ContractError; missing history returns fallback."""
    repo, home_dir, c0, _c1, _env = _init_ready_epic_repo(
        tmp_path, repo_name="root_repo", single_root_commit=True
    )
    derived_sha, was_derived = rer._derive_epic_parent_base(repo, "demo_epic", c0)
    assert derived_sha == c0
    assert was_derived is False

    # When fallback_sha already equals the derived parent, return (fallback_sha, False)
    two_commit_repo, _home2, two_c0, _two_c1, _env2 = _init_ready_epic_repo(
        tmp_path, repo_name="two_commit_same_fallback"
    )
    same_sha, same_derived = rer._derive_epic_parent_base(
        two_commit_repo, "demo_epic", two_c0
    )
    assert same_sha == two_c0
    assert same_derived is False

    missing_sha, missing_derived = rer._derive_epic_parent_base(
        repo, "nonexistent_epic", c0
    )
    assert missing_sha == c0
    assert missing_derived is False

    bin_dir = tmp_path / "bin_root"
    prompt_file = _claude_cache(home_dir) / "captured_root_prompt.txt"
    _install_capturing_reviewer(bin_dir, "claude", prompt_file, _CLEAN_PASS_REPLY)
    rer._quota_fetcher_override = _active_quota_stub

    rc, _out, err = _run_rer_in_process(
        repo,
        home_dir,
        [
            "run",
            "--kind",
            "principal",
            "--epic-dir",
            "demo_epic",
            "--base",
            "main",
            "--cli",
            "claude",
        ],
        bin_dir=bin_dir,
    )
    assert rc == 0, f"Root-commit fallback should exit 0, got {rc}.\nStderr:\n{err}"
    assert "auto-derived pre-epic base" not in err
    assert "non-interactive" in prompt_file.read_text(encoding="utf-8").lower()


# ---------------------------------------------------------------------------
# ERIF-EC-04: Scope-disclaiming empty-diff PASS guard
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "disclaimer_output",
    [
        (
            "The commit diff is empty. This verdict covers that empty delta only; "
            "it does not sign off the architecture.\n"
            "Position: approve\n"
            "Strongest-Objection: none\n"
            "Top-3-Risks:\n"
            "1. none\n"
            "Verdict: PASS"
        ),
        (
            "Nothing to review in an empty diff.\n"
            "Position: approve\n"
            "Strongest-Objection: none\n"
            "Top-3-Risks:\n"
            "1. none\n"
            "Verdict: PASS\n"
        ),
        (
            "This pass applies to only this empty diff.\n"
            "Position: approve\n"
            "Strongest-Objection: none\n"
            "Top-3-Risks:\n"
            "1. none\n"
            "Verdict: PASS\n"
        ),
    ],
)
def test_erif_ec_04_scope_disclaimer_empty_diff_pass_rejected_and_concise_pass_accepted(
    tmp_path: Path,
    disclaimer_output: str,
) -> None:
    """[ERIF-EC-04] Scope-disclaiming empty-diff PASS prose is rejected as unparseable_verdict while concise PASS succeeds."""
    cls_bad = rer.classify_review_attempt(0, disclaimer_output, "", [])
    assert cls_bad.kind == "unparseable_verdict"
    assert cls_bad.verdict == "PASS"
    assert "scope-disclaiming PASS" in cls_bad.reason

    cls_ok = rer.classify_review_attempt(0, _CLEAN_PASS_REPLY, "", [])
    assert cls_ok.kind == "verdict"
    assert cls_ok.verdict == "PASS"

    # End-to-end single-CLI verification on the canonical BDD disclaimer payload
    if "does not sign off the architecture" in disclaimer_output:
        repo, home_dir, _c0, _c1, _env = _init_ready_epic_repo(
            tmp_path, repo_name="disclaimer_repo"
        )
        bin_dir = tmp_path / "bin_disc"
        prompt_file = _claude_cache(home_dir) / "disc_prompt.txt"
        _install_capturing_reviewer(bin_dir, "claude", prompt_file, disclaimer_output)
        rer._quota_fetcher_override = _active_quota_stub

        rc, _out, err = _run_rer_in_process(
            repo,
            home_dir,
            [
                "run",
                "--kind",
                "principal",
                "--epic-dir",
                "demo_epic",
                "--base",
                "HEAD^",
                "--cli",
                "claude",
            ],
            bin_dir=bin_dir,
        )
        assert rc == 2, f"Expected exit 2 on scope-disclaiming PASS, got {rc}.\n{err}"
        assert "scope-disclaiming PASS" in err
        assert not (
            repo / ".devtool" / "epic" / "demo_epic" / "principal_review.md"
        ).exists()


# ---------------------------------------------------------------------------
# ERIF-EC-05: Fence-aware parsing & _SYSTEM_LEVEL2_HEADING_RE across 4 consumers
# ---------------------------------------------------------------------------


def test_erif_ec_05_four_consumers_ignore_fenced_archive_rounds_and_preserve_embedded_headings(
    tmp_path: Path,
) -> None:
    """[ERIF-EC-05] All four review consumers ignore fenced ## Round headings in archives and preserve findings below ### Summary / ### Findings."""
    repo, home_dir, _c0, c1, _env = _init_ready_epic_repo(tmp_path, repo_name="ec05")
    epic_dir = repo / ".devtool" / "epic" / "demo_epic"
    review_path = epic_dir / "review_results.md"

    review_md = (
        "# Cross-Model Review: demo_epic\n\n"
        "## Superseded Rounds\n\n"
        "### Revision 1 — Round 1\n\n"
        "- **Archived-At**: 2026-12-17T10:00:00Z (superseded by --new-revision)\n"
        "- **Status**: completed\n"
        "- **Verdict**: CHANGES REQUIRED\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Critical | `scripts/old.py:9` | Old archived bug | fixed in 1111111 |\n\n"
        "Raw output:\n\n"
        "```text\n"
        "## Round 1\n"
        "## Round 2\n"
        "- **Status**: completed\n"
        "- **Verdict**: PASS\n"
        "```\n\n"
        "~~~text\n"
        "## Round 99\n"
        "~~~\n\n"
        "## Round 1\n\n"
        "- **Date**: 2026-12-17T11:30:00Z\n"
        f"- **SHA**: {c1}\n"
        "- **CLI**: codex\n"
        "- **Model**: gpt-5\n"
        "- **Status**: completed\n"
        "- **Verdict**: CHANGES REQUIRED\n\n"
        "### Summary\n\n"
        "Active round summary paragraph mentioning ```inline_code```.\n\n"
        "### Findings\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Important | `scripts/foo.py:12` | Bug | open |\n\n"
        "Raw output:\n\n"
        "```text\n"
        "[Important] scripts/foo.py:12 — Bug\n"
        "Verdict: CHANGES REQUIRED\n"
        "```\n"
    )
    review_path.write_text(review_md, encoding="utf-8")

    # 1. run_external_review.rounds_in()
    rer_rounds = rer.rounds_in(review_md)
    assert [num for num, _lines in rer_rounds] == [1]
    findings_rows = rer.table_findings(rer_rounds[0][1])
    assert len(findings_rows) == 1
    assert findings_rows[0][1] == [
        "1",
        "Important",
        "`scripts/foo.py:12`",
        "Bug",
        "open",
    ]

    # 2. critic_review._parse_review_rounds()
    critic_rounds = critic_review._parse_review_rounds(review_md)
    assert [r.number for r in critic_rounds] == [1]
    assert critic_rounds[0].blocking_findings == 1

    # 3. lifecycle_runner._recorded_review_rounds() and _record_review_decisions()
    cfg = lifecycle_runner.RunnerConfig(real_home=home_dir)
    runner = lifecycle_runner.LifecycleRunner(
        root=repo, epic_slug="demo_epic", config=cfg
    )
    assert runner._recorded_review_rounds("code") == 1

    # 4. check_tasks._parse_review_rounds_summary()
    ct_summary = check_tasks._parse_review_rounds_summary(
        review_path, c1, None, None, "code"
    )
    assert ct_summary["active"] is True
    assert ct_summary["round"] == 1
    assert ct_summary["converged"] is False
    assert ct_summary["phase"] == "triage"

    # Also verify blank-Verdict active round still detects the Important row below ## Findings
    review_no_verdict = epic_dir / "review_no_verdict.md"
    review_no_verdict.write_text(
        review_md.replace("- **Verdict**: CHANGES REQUIRED\n", "", 2).replace(
            "- **Verdict**: CHANGES REQUIRED", ""
        ),
        encoding="utf-8",
    )
    ct_no_verdict = check_tasks._parse_review_rounds_summary(
        review_no_verdict, c1, None, None, "code"
    )
    assert ct_no_verdict["round"] == 1
    assert ct_no_verdict["converged"] is False

    # Also verify archive-only file with fenced ## Round 1 reports 0 active rounds everywhere
    archive_only_md = (
        "# Cross-Model Review: demo_epic\n\n"
        "## Superseded Rounds\n\n"
        "### Revision 1 — Round 1\n\n"
        "Raw output:\n\n"
        "```text\n"
        "## Round 1\n"
        "```\n"
    )
    archive_only_path = epic_dir / "archive_only.md"
    archive_only_path.write_text(archive_only_md, encoding="utf-8")
    assert rer.rounds_in(archive_only_md) == []
    assert critic_review._parse_review_rounds(archive_only_md) == []
    ct_empty = check_tasks._parse_review_rounds_summary(
        archive_only_path, c1, None, None, "code"
    )
    assert ct_empty["active"] is False
    assert ct_empty["round"] == 0

    # Verify _record_review_decisions updates the row below ## Findings without touching archive
    assert runner._record_review_decisions(1) is True
    updated_text = review_path.read_text(encoding="utf-8")
    assert (
        f"| 1 | Important | `scripts/foo.py:12` | Bug | fixed in {c1[:7]} |"
        in updated_text
    )
    assert (
        "| 1 | Critical | `scripts/old.py:9` | Old archived bug | fixed in 1111111 |"
        in updated_text
    )

    # Verify trailing ## Superseded Rounds closes active round cleanly without sweeping archived rows
    trailing_archive_md = (
        "# Cross-Model Review: demo_epic\n\n"
        "## Round 1\n\n"
        "- **Status**: completed\n"
        "- **Verdict**: PASS\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n\n"
        "## Superseded Rounds\n\n"
        "### Revision 1 — Round 1\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Critical | `scripts/old.py:9` | Archived | open |\n"
    )
    assert rer.table_findings(rer.rounds_in(trailing_archive_md)[0][1]) == []
    assert (
        critic_review._parse_review_rounds(trailing_archive_md)[0].blocking_findings
        == 0
    )

    # A finding below `## Notes` behind the round does not count.
    notes_md = trailing_archive_md.replace("## Superseded Rounds", "## Notes")
    assert rer.table_findings(rer.rounds_in(notes_md)[0][1]) == []
    assert critic_review._parse_review_rounds(notes_md)[0].blocking_findings == 0


# ---------------------------------------------------------------------------
# ERIF-ST-03: --new-revision monotonic archival, post-archival source history & lock serialization
# ---------------------------------------------------------------------------


def test_erif_st_03_new_revision_archives_monotonically_with_lock_serialization_and_resets_parsers(
    tmp_path: Path,
) -> None:
    """[ERIF-ST-03] --new-revision archives committed rounds monotonically (K = max + 1), uses post-archival source history, resets all 4 parsers, and serializes lifecycle_runner writers."""
    repo, home_dir, _c0, c1, env = _init_ready_epic_repo(tmp_path, repo_name="st03")
    epic_dir = repo / ".devtool" / "epic" / "demo_epic"
    pr_path = epic_dir / "principal_review.md"

    # Reject --new-revision without --epic-dir (exit 2)
    rc_bad, _out_bad, err_bad = _run_rer_in_process(
        repo,
        home_dir,
        ["run", "--base", "HEAD^", "--new-revision"],
    )
    assert rc_bad == 2
    assert "--new-revision requires --epic-dir" in err_bad

    # Seed committed 2-round principal_review.md in HEAD (MAX_REVIEW_ROUNDS = 2)
    initial_two_rounds = (
        "# Principal Review: demo_epic\n\n"
        "## Round 1\n\n"
        "- **Date**: 2026-12-17T09:00:00Z\n"
        f"- **SHA**: {c1}\n"
        "- **Base**: main\n"
        "- **CLI**: codex\n"
        "- **Model**: gpt-5\n"
        "- **Status**: completed\n"
        "- **Verdict**: CHANGES REQUIRED\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Important | `demo_epic.md:10` | Initial defect | fixed in abc1234 |\n\n"
        "Raw output:\n\n"
        "```text\n"
        "## Round 1\n"
        "### Revision 99 — Round 1\n"
        "Verdict: CHANGES REQUIRED\n"
        "```\n\n"
        "## Round 2\n\n"
        "- **Date**: 2026-12-17T09:30:00Z\n"
        f"- **SHA**: {c1}\n"
        "- **Base**: main\n"
        "- **CLI**: codex\n"
        "- **Model**: gpt-5\n"
        "- **Status**: completed\n"
        "- **Verdict**: PASS\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n\n"
        "Raw output:\n\n"
        "```text\n"
        "Verdict: PASS\n"
        "```\n"
    )
    pr_path.write_text(initial_two_rounds, encoding="utf-8")
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Commit 2 completed principal rounds")

    # Revise epic design so HEAD advances past Round 2's SHA (proving pinned HEAD worktree
    # still holds committed 2 rounds while post-archival source_root holds 0 active rounds!)
    hld_path = epic_dir / "demo_epic.md"
    hld_path.write_text(
        hld_path.read_text(encoding="utf-8") + "\n<!-- Redesign v2 -->\n",
        encoding="utf-8",
    )
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Redesign epic for Revision 2")

    bin_dir = tmp_path / "bin_st03"
    prompt_file = tmp_path / "captured_codex_prompt.txt"
    _install_capturing_reviewer(bin_dir, "codex", prompt_file, _CLEAN_PASS_REPLY)
    rer._quota_fetcher_override = _active_quota_stub

    # 1st --new-revision: archives original rounds as Revision 1 — Round 1/2, runs full-scope Round 1
    rc1, _out1, err1 = _run_rer_in_process(
        repo,
        home_dir,
        [
            "run",
            "--kind",
            "principal",
            "--epic-dir",
            "demo_epic",
            "--base",
            "HEAD^",
            "--cli",
            "codex",
            "--new-revision",
        ],
        bin_dir=bin_dir,
    )
    assert rc1 == 0, f"1st --new-revision failed ({rc1}):\n{err1}"

    rev2_r1_prompt = prompt_file.read_text(encoding="utf-8")
    assert "Delta Review" not in rev2_r1_prompt
    assert "Revision diff since round" not in rev2_r1_prompt

    after_rev1_text = pr_path.read_text(encoding="utf-8")
    unfenced_rev1 = rer._strip_fenced_code_blocks(after_rev1_text)
    assert unfenced_rev1.index("# Principal Review: demo_epic") < unfenced_rev1.index(
        "## Superseded Rounds"
    )
    assert unfenced_rev1.index("## Superseded Rounds") < unfenced_rev1.index(
        "### Revision 1 — Round 2"
    )
    assert unfenced_rev1.index("### Revision 1 — Round 2") < unfenced_rev1.index(
        "## Round 1"
    )
    assert "### Revision 1 — Round 1" in unfenced_rev1
    assert "### Revision 1 — Round 2" in unfenced_rev1
    assert "(superseded by --new-revision)" in unfenced_rev1
    assert "### Revision 100" not in unfenced_rev1
    assert [n for n, _ in rer.rounds_in(after_rev1_text)] == [1]

    # Commit Rev 2 Round 1 and run Rev 2 Round 2
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Record Revision 2 Round 1")

    rc2, _out2, err2 = _run_rer_in_process(
        repo,
        home_dir,
        [
            "run",
            "--kind",
            "principal",
            "--epic-dir",
            "demo_epic",
            "--base",
            "HEAD^",
            "--cli",
            "codex",
        ],
        bin_dir=bin_dir,
    )
    assert rc2 == 0, f"Revision 2 Round 2 failed ({rc2}):\n{err2}"
    assert [n for n, _ in rer.rounds_in(pr_path.read_text(encoding="utf-8"))] == [1, 2]

    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Record Revision 2 Round 2")

    # 2nd --new-revision: archives second pair as Revision 2 — Round 1/2 (never Revision 3!)
    rc3, _out3, err3 = _run_rer_in_process(
        repo,
        home_dir,
        [
            "run",
            "--kind",
            "principal",
            "--epic-dir",
            "demo_epic",
            "--base",
            "HEAD^",
            "--cli",
            "codex",
            "--new-revision",
        ],
        bin_dir=bin_dir,
    )
    assert rc3 == 0, f"2nd --new-revision failed ({rc3}):\n{err3}"

    after_rev2_text = pr_path.read_text(encoding="utf-8")
    unfenced_rev2 = rer._strip_fenced_code_blocks(after_rev2_text)
    assert unfenced_rev2.count("## Superseded Rounds") == 1
    assert "### Revision 1 — Round 1" in unfenced_rev2
    assert "### Revision 1 — Round 2" in unfenced_rev2
    assert "### Revision 2 — Round 1" in unfenced_rev2
    assert "### Revision 2 — Round 2" in unfenced_rev2
    assert "### Revision 3 — Round" not in unfenced_rev2
    assert unfenced_rev2.count("## Round 1") == 1
    assert unfenced_rev2.index("### Revision 2 — Round 2") < unfenced_rev2.index(
        "## Round 1"
    )

    # All 4 downstream parsers strictly see active Round 1 only
    head_sha = _git(repo, env, "rev-parse", "HEAD")
    assert [n for n, _ in rer.rounds_in(after_rev2_text)] == [1]
    assert [r.number for r in critic_review._parse_review_rounds(after_rev2_text)] == [
        1
    ]
    cfg = lifecycle_runner.RunnerConfig(real_home=home_dir)
    runner = lifecycle_runner.LifecycleRunner(
        root=repo, epic_slug="demo_epic", config=cfg
    )
    assert runner._recorded_review_rounds("principal") == 1
    ct_pr = check_tasks._parse_review_rounds_summary(
        pr_path, head_sha, None, None, "principal"
    )
    assert ct_pr["active"] is True
    assert ct_pr["round"] == 1

    # Concurrent lock serialization + revision-identity validation across ALL 3 lifecycle_runner writers:
    # (a) valid same-revision concurrent lock serialization
    # (b) stale pre-archival fixer rejection after concurrent --new-revision archival
    # (c) same-revision SHA mismatch rejection
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Commit Revision 3 Round 1")

    def _seed_active_round(
        target_file: Path,
        *,
        round_sha: str,
        finding_loc: str,
        archive_existing: bool = False,
    ) -> None:
        if archive_existing and target_file.exists():
            rer.archive_superseded_rounds(target_file)
            cur = target_file.read_text(encoding="utf-8").rstrip("\n")
        elif target_file.exists():
            # Keep existing ## Superseded Rounds prefix while replacing unfenced active round body
            raw_lines = target_file.read_text(encoding="utf-8").splitlines()
            kept_lines: list[str] = []
            fence: tuple[str, int] | None = None
            for ln in raw_lines:
                fence, inside_fence = lifecycle_runner._advance_markdown_fence(
                    ln, fence
                )
                if not inside_fence and lifecycle_runner._ACTIVE_ROUND_HEADING_RE.match(
                    ln.strip()
                ):
                    break
                kept_lines.append(ln)
            cur = "\n".join(kept_lines).rstrip("\n")
        else:
            cur = "# Review: demo_epic"
        target_file.write_text(
            cur + "\n\n## Round 1\n\n"
            f"- **SHA**: {round_sha}\n"
            "- **Status**: completed\n"
            "- **Verdict**: CHANGES REQUIRED\n\n"
            "### Findings\n\n"
            "| # | Severity | Location | Problem | Decision |\n"
            "|---|---|---|---|---|\n"
            f"| 1 | Minor | `{finding_loc}` | Lock test finding | open |\n",
            encoding="utf-8",
        )

    def _assert_same_revision_writer_serializes(
        target_key: str,
        target_file: Path,
        writer_factory: Any,
        *,
        finding_loc: str,
    ) -> None:
        round_sha = _git(repo, env, "rev-parse", "HEAD")
        _seed_active_round(target_file, round_sha=round_sha, finding_loc=finding_loc)
        _git(repo, env, "add", str(target_file))
        _git(repo, env, "commit", "-q", "-m", f"Seed active round for {finding_loc}")
        expected_sha = _git(repo, env, "rev-parse", "HEAD")[:7]
        exp_rev, exp_sha = lifecycle_runner._capture_active_round_identity(
            target_file, 1
        )
        assert exp_sha == round_sha.lower()

        lock_acquired = threading.Event()
        release_lock = threading.Event()
        writer_started = threading.Event()
        writer_finished = threading.Event()
        writer_errors: list[BaseException] = []
        holder_errors: list[BaseException] = []
        writer_result: list[bool] = []

        def _holder() -> None:
            try:
                with rer.review_target_lock(repo, target_key, blocking=False):
                    lock_acquired.set()
                    assert writer_started.wait(timeout=5.0)
                    time.sleep(0.15)
                    # Writer must still be blocked on flock while holder updates same revision
                    assert not writer_finished.is_set()
                    _seed_active_round(
                        target_file,
                        round_sha=round_sha,
                        finding_loc=finding_loc,
                        archive_existing=False,
                    )
                    release_lock.set()
            except BaseException as exc:  # noqa: BLE001
                holder_errors.append(exc)
                lock_acquired.set()
                release_lock.set()

        def _writer() -> None:
            try:
                writer_started.set()
                writer_result.append(bool(writer_factory(exp_rev, exp_sha)))
            except BaseException as exc:  # noqa: BLE001
                writer_errors.append(exc)
            finally:
                writer_finished.set()

        t_hold = threading.Thread(target=_holder)
        t_hold.start()
        assert lock_acquired.wait(timeout=5.0)

        t_write = threading.Thread(target=_writer)
        t_write.start()
        assert release_lock.wait(timeout=5.0)
        t_hold.join(timeout=5.0)
        t_write.join(timeout=10.0)

        assert not holder_errors, f"Holder raised: {holder_errors}"
        assert not writer_errors, f"Writer raised: {writer_errors}"
        assert writer_result == [True]
        final_text = target_file.read_text(encoding="utf-8")
        assert (
            f"| 1 | Minor | `{finding_loc}` | Lock test finding | fixed in {expected_sha} |"
            in final_text
        )

    def _assert_stale_pre_archival_writer_rejected(
        target_key: str,
        target_file: Path,
        writer_factory: Any,
        *,
        finding_loc: str,
    ) -> None:
        old_sha = "1" * 40
        new_sha = "2" * 40
        _seed_active_round(target_file, round_sha=old_sha, finding_loc="old.py:1")
        _git(repo, env, "add", str(target_file))
        _git(
            repo,
            env,
            "commit",
            "-q",
            "-m",
            f"Seed pre-archival round for {finding_loc}",
        )
        stale_rev, stale_sha = lifecycle_runner._capture_active_round_identity(
            target_file, 1
        )
        assert stale_sha == old_sha

        lock_acquired = threading.Event()
        release_lock = threading.Event()
        writer_started = threading.Event()
        writer_finished = threading.Event()
        writer_errors: list[BaseException] = []
        holder_errors: list[BaseException] = []
        writer_result: list[bool] = []

        def _holder() -> None:
            try:
                with rer.review_target_lock(repo, target_key, blocking=False):
                    lock_acquired.set()
                    assert writer_started.wait(timeout=5.0)
                    time.sleep(0.15)
                    # Writer must still be blocked on flock while holder archives + writes fresh Round 1
                    assert not writer_finished.is_set()
                    _seed_active_round(
                        target_file,
                        round_sha=new_sha,
                        finding_loc=finding_loc,
                        archive_existing=True,
                    )
                    release_lock.set()
            except BaseException as exc:  # noqa: BLE001
                holder_errors.append(exc)
                lock_acquired.set()
                release_lock.set()

        def _writer() -> None:
            try:
                writer_started.set()
                writer_result.append(bool(writer_factory(stale_rev, stale_sha)))
            except BaseException as exc:  # noqa: BLE001
                writer_errors.append(exc)
            finally:
                writer_finished.set()

        t_hold = threading.Thread(target=_holder)
        t_hold.start()
        assert lock_acquired.wait(timeout=5.0)

        t_write = threading.Thread(target=_writer)
        t_write.start()
        assert release_lock.wait(timeout=5.0)
        t_hold.join(timeout=5.0)
        t_write.join(timeout=10.0)

        assert not holder_errors, f"Holder raised: {holder_errors}"
        assert not writer_errors, f"Writer raised: {writer_errors}"
        assert writer_result == [False]
        final_text = target_file.read_text(encoding="utf-8")
        assert "## Superseded Rounds" in final_text
        # New replacement Round 1 finding MUST stay open and MUST NOT be stamped fixed
        assert (
            f"| 1 | Minor | `{finding_loc}` | Lock test finding | open |" in final_text
        )
        assert f"`{finding_loc}` | Lock test finding | fixed in " not in final_text

    with mock.patch.object(
        runner, "_dispatch_persona", return_value=(0, "ok", "", True)
    ):
        # (a) Valid same-revision lock serialization across principal writers
        _assert_same_revision_writer_serializes(
            "demo_epic:principal",
            pr_path,
            lambda rev, rsha: runner._apply_minor_fixes(
                1, expected_revision=rev, expected_round_sha=rsha
            ),
            finding_loc="demo_epic.md:minor_lock",
        )
        _assert_same_revision_writer_serializes(
            "demo_epic:principal",
            pr_path,
            lambda rev, rsha: runner._apply_aligned_fixes(
                1,
                plan_text="Align lock",
                expected_revision=rev,
                expected_round_sha=rsha,
            ),
            finding_loc="demo_epic.md:aligned_lock",
        )
        # (b) Stale pre-archival fixer rejection across principal writers
        _assert_stale_pre_archival_writer_rejected(
            "demo_epic:principal",
            pr_path,
            lambda rev, rsha: runner._apply_minor_fixes(
                1, expected_revision=rev, expected_round_sha=rsha
            ),
            finding_loc="demo_epic.md:minor_new_rev",
        )
        _assert_stale_pre_archival_writer_rejected(
            "demo_epic:principal",
            pr_path,
            lambda rev, rsha: runner._apply_aligned_fixes(
                1,
                plan_text="Align stale",
                expected_revision=rev,
                expected_round_sha=rsha,
            ),
            finding_loc="demo_epic.md:aligned_new_rev",
        )

    code_rev_path = epic_dir / "review_results.md"
    # (a) Valid same-revision lock serialization on code review writer
    _assert_same_revision_writer_serializes(
        "demo_epic:code",
        code_rev_path,
        lambda rev, rsha: runner._record_review_decisions(
            1, expected_revision=rev, expected_round_sha=rsha
        ),
        finding_loc="src/lock.py:code_lock",
    )
    # (b) Stale pre-archival fixer rejection on code review writer
    _assert_stale_pre_archival_writer_rejected(
        "demo_epic:code",
        code_rev_path,
        lambda rev, rsha: runner._record_review_decisions(
            1, expected_revision=rev, expected_round_sha=rsha
        ),
        finding_loc="src/lock.py:code_new_rev",
    )
    # (c) Same-revision SHA mismatch rejection without archival
    curr_rev, curr_sha = lifecycle_runner._capture_active_round_identity(
        code_rev_path, 1
    )
    assert curr_sha is not None
    assert (
        runner._record_review_decisions(
            1, expected_revision=curr_rev, expected_round_sha="f" * 40
        )
        is False
    )
    assert "| 1 | Minor | `src/lock.py:code_new_rev` | Lock test finding | open |" in (
        code_rev_path.read_text(encoding="utf-8")
    )


# ---------------------------------------------------------------------------
# ERIF-AR-03: --new-revision on a fresh epic is an idempotent no-op
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("seed_header_only", [False, True])
def test_erif_ar_03_new_revision_on_fresh_epic_is_idempotent_noop(
    tmp_path: Path,
    seed_header_only: bool,
) -> None:
    """[ERIF-AR-03] --new-revision on a fresh epic without existing rounds writes ## Round 1 cleanly without ## Superseded Rounds."""
    repo, home_dir, _c0, _c1, env = _init_ready_epic_repo(
        tmp_path, repo_name=f"ar03_{int(seed_header_only)}"
    )
    pr_path = repo / ".devtool" / "epic" / "demo_epic" / "principal_review.md"
    if seed_header_only:
        pr_path.write_text("# Principal Review: demo_epic\n", encoding="utf-8")
        _git(repo, env, "add", "-A")
        _git(repo, env, "commit", "-q", "-m", "Add header-only principal_review.md")

    assert rer.archive_superseded_rounds(pr_path) == 0

    bin_dir = tmp_path / f"bin_ar03_{int(seed_header_only)}"
    prompt_file = tmp_path / f"prompt_ar03_{int(seed_header_only)}.txt"
    _install_capturing_reviewer(bin_dir, "codex", prompt_file, _CLEAN_PASS_REPLY)
    rer._quota_fetcher_override = _active_quota_stub

    rc, _out, err = _run_rer_in_process(
        repo,
        home_dir,
        [
            "run",
            "--kind",
            "principal",
            "--epic-dir",
            "demo_epic",
            "--base",
            "HEAD^",
            "--cli",
            "codex",
            "--new-revision",
        ],
        bin_dir=bin_dir,
    )
    assert rc == 0, f"Expected exit 0, got {rc}.\nStderr:\n{err}"
    assert pr_path.is_file()
    content = pr_path.read_text(encoding="utf-8")
    assert "## Round 1" in content
    assert "## Superseded Rounds" not in content


# ---------------------------------------------------------------------------
# Round 2 Regressions: record-decision epoch/SHA guard & lock-timeout handling
# ---------------------------------------------------------------------------


def test_record_decision_expected_revision_and_round_sha_guard(
    tmp_path: Path,
) -> None:
    """record-decision rejects stale --expected-revision / --expected-round-sha under lock without mutating the file."""
    repo, home_dir, _c0, _c1, env = _init_ready_epic_repo(
        tmp_path, repo_name="r2_record_decision_epoch"
    )
    rev_path = repo / ".devtool" / "epic" / "demo_epic" / "review_results.md"
    old_sha = "1111111aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    new_sha = "2222222bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    rev_path.write_text(
        "# Cross-Model Review: demo_epic\n\n"
        "## Round 1\n\n"
        f"- **SHA**: {old_sha}\n"
        "- **Status**: completed\n"
        "- **Verdict**: CHANGES REQUIRED\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Critical | `old.py:1` | Old bug |  |\n",
        encoding="utf-8",
    )
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", "Seed review round 1")

    # Matching revision=0 + 7-char SHA prefix succeeds
    rc_ok0, _o0, err0 = _run_rer_in_process(
        repo,
        home_dir,
        [
            "record-decision",
            "--epic-dir",
            "demo_epic",
            "--round",
            "1",
            "--finding",
            "1",
            "--decision",
            "fixed in abc1234",
            "--expected-revision",
            "0",
            "--expected-round-sha",
            old_sha[:7],
        ],
    )
    assert rc_ok0 == 0, err0
    assert "| 1 | Critical | `old.py:1` | Old bug | fixed in abc1234 |" in (
        rev_path.read_text(encoding="utf-8")
    )

    # Archive into Revision 1 and append fresh Round 1 with new_sha + new Critical finding
    assert rer.archive_superseded_rounds(rev_path) == 1
    rev_path.write_text(
        rev_path.read_text(encoding="utf-8").rstrip("\n") + "\n\n## Round 1\n\n"
        f"- **SHA**: {new_sha}\n"
        "- **Status**: completed\n"
        "- **Verdict**: CHANGES REQUIRED\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Critical | `new.py:9` | Fresh critical |  |\n",
        encoding="utf-8",
    )
    before_bytes = rev_path.read_bytes()

    # Stale revision (0 vs live 1) -> exit 2, file untouched
    rc_rev, _o1, err_rev = _run_rer_in_process(
        repo,
        home_dir,
        [
            "record-decision",
            "--epic-dir",
            "demo_epic",
            "--round",
            "1",
            "--finding",
            "1",
            "--decision",
            "fixed in abc1234",
            "--expected-revision",
            "0",
        ],
    )
    assert rc_rev == 2
    assert "superseded revision changed (0 -> 1)" in err_rev
    assert rev_path.read_bytes() == before_bytes

    # Stale round SHA -> exit 2, file untouched
    rc_sha, _o2, err_sha = _run_rer_in_process(
        repo,
        home_dir,
        [
            "record-decision",
            "--epic-dir",
            "demo_epic",
            "--round",
            "1",
            "--finding",
            "1",
            "--decision",
            "fixed in abc1234",
            "--expected-round-sha",
            old_sha[:7],
        ],
    )
    assert rc_sha == 2
    assert "SHA changed" in err_sha
    assert rev_path.read_bytes() == before_bytes

    # Invalid short --expected-round-sha (< 7 hex chars) -> exit 2, file untouched
    rc_short, _o3, err_short = _run_rer_in_process(
        repo,
        home_dir,
        [
            "record-decision",
            "--epic-dir",
            "demo_epic",
            "--round",
            "1",
            "--finding",
            "1",
            "--decision",
            "fixed in abc1234",
            "--expected-round-sha",
            "22222",
        ],
    )
    assert rc_short == 2
    assert "expected 7-40 hex characters" in err_short
    assert rev_path.read_bytes() == before_bytes

    # Missing - **SHA**: metadata in active Round 1 -> exit 2, file untouched
    no_sha_text = before_bytes.decode("utf-8").replace(f"- **SHA**: {new_sha}\n", "")
    rev_path.write_text(no_sha_text, encoding="utf-8")
    rc_missing, _o_miss, err_missing = _run_rer_in_process(
        repo,
        home_dir,
        [
            "record-decision",
            "--epic-dir",
            "demo_epic",
            "--round",
            "1",
            "--finding",
            "1",
            "--decision",
            "fixed in abc1234",
            "--expected-round-sha",
            new_sha[:7],
        ],
    )
    assert rc_missing == 2
    assert "SHA missing" in err_missing
    assert rev_path.read_text(encoding="utf-8") == no_sha_text
    rev_path.write_bytes(before_bytes)

    # Matching revision=1 + 10-char new_sha prefix -> exit 0
    rc_ok1, _o4, err4 = _run_rer_in_process(
        repo,
        home_dir,
        [
            "record-decision",
            "--epic-dir",
            "demo_epic",
            "--round",
            "1",
            "--finding",
            "1",
            "--decision",
            "fixed in def5678",
            "--expected-revision",
            "1",
            "--expected-round-sha",
            new_sha[:10],
        ],
    )
    assert rc_ok1 == 0, err4
    assert "| 1 | Critical | `new.py:9` | Fresh critical | fixed in def5678 |" in (
        rev_path.read_text(encoding="utf-8")
    )

    # Omitting both flags remains 100% backward compatible
    rc_compat, _o5, err5 = _run_rer_in_process(
        repo,
        home_dir,
        [
            "record-decision",
            "--epic-dir",
            "demo_epic",
            "--round",
            "1",
            "--finding",
            "1",
            "--decision",
            "dismissed: backward compat check",
        ],
    )
    assert rc_compat == 0, err5
    assert "dismissed: backward compat check" in rev_path.read_text(encoding="utf-8")


def test_lifecycle_runner_writers_catch_review_target_lock_error(
    tmp_path: Path,
) -> None:
    """_apply_minor_fixes, _apply_aligned_fixes, and _record_review_decisions catch ReviewTargetLockError and persist state."""
    repo, home_dir, _c0, _c1, _env = _init_ready_epic_repo(
        tmp_path, repo_name="r2_lock_error_catch"
    )
    cfg = lifecycle_runner.RunnerConfig(real_home=home_dir)
    runner = lifecycle_runner.LifecycleRunner(
        root=repo, epic_slug="demo_epic", config=cfg
    )

    @contextlib.contextmanager
    def _failing_lock(*_args: Any, **_kwargs: Any) -> Any:
        raise rer.ReviewTargetLockError("timed out waiting 30s for review lock")
        yield  # pragma: no cover

    with (
        mock.patch.object(
            runner, "_dispatch_persona", return_value=(0, "ok", "", True)
        ),
        mock.patch.object(rer, "review_target_lock", side_effect=_failing_lock),
    ):
        for call in (
            lambda: runner._apply_minor_fixes(1),
            lambda: runner._apply_aligned_fixes(1, plan_text="plan"),
            lambda: runner._record_review_decisions(1),
        ):
            runner.state.last_error = ""
            assert call() is False
            assert "timed out waiting 30s for review lock" in runner.state.last_error
            saved = json.loads(runner.state_file().read_text(encoding="utf-8"))
            assert "timed out waiting 30s for review lock" in saved["last_error"]
