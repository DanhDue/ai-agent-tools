"""Integration tests for Batch 3 review runner fixes (#2624, #2625, #2592, #2539)."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
RER_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"

for _p in (str(SCRIPTS_DIR), str(RER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import reviewer_sandbox  # noqa: E402
import run_external_review as rer  # noqa: E402
from task_contract import IntegrationResultSpec  # noqa: E402


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    run_env = dict(os.environ if env is None else env)
    run_env.update(
        {
            "GIT_AUTHOR_NAME": "Test Author",
            "GIT_AUTHOR_EMAIL": "author@example.com",
            "GIT_COMMITTER_NAME": "Test Author",
            "GIT_COMMITTER_EMAIL": "author@example.com",
        }
    )
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        env=run_env,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("value = 0\n", encoding="utf-8")
    epic_dir = repo / ".devtool" / "epic" / "demo_epic"
    epic_dir.mkdir(parents=True)
    (epic_dir / "demo_epic.md").write_text(
        "# Demo Epic\n\n## Overview\nDemo.\n", encoding="utf-8"
    )
    (epic_dir / "bdd_scenarios.md").write_text(
        "# BDD\n\n- DEMO-HP-01\n", encoding="utf-8"
    )
    (epic_dir / "task_01_demo.md").write_text(
        "---\n"
        'id: "task_01_demo"\n'
        'status: "todo"\n'
        'epic: "demo_epic"\n'
        "---\n\n"
        "# Task 01: Demo\n\n"
        "## Verification\n\n"
        "| ID | Phase | Command | Expect | Needs |\n"
        "|---|---|---|---|---|\n"
        "| V1 | RED | `python3 -m pytest tests/test_red_only.py` | exit 1 | RED_ONLY_VAR |\n"
        "| V2 | MEASURE | `python3 -m pytest tests/test_exec.py` | exit 0 | MEASURE_ONLY_VAR |\n"
        "| V3 | TIER-C | `python3 -m pytest tests/test_exec.py` | exit 0; results build/exec.xml | EXECUTED_DB_URL |\n"
        "| V4 | TIER-C | `python3 -m pytest tests/test_c2.py # tier: C2` | exit 0 | C2_ONLY_VAR |\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Initial commit")
    return repo, _git(repo, "rev-parse", "HEAD")


def _active_quota_stub(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
    return {
        "status": "ACTIVE",
        "five_hour": {"fraction": 0.90},
        "seven_day": {"fraction": 0.90},
        "gemini5h": {"fraction": 0.90},
        "geminiWeekly": {"fraction": 0.90},
        "argonWeekly": {"fraction": 0.90},
    }


def _install_bin(bin_dir: Path, name: str, script: str) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    path = bin_dir / name
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_ob3_hp_02_delta_over_limit_and_measure_needs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[OB3-HP-02] Over-limit Round 2 retains Round 1 findings/decisions and _collect_required_task_needs skips MEASURE and unexecuted rows."""
    repo, r1_sha = _init_repo(tmp_path)
    epic_dir = repo / ".devtool" / "epic" / "demo_epic"

    (epic_dir / "principal_review.md").write_text(
        "# Principal Review: demo_epic\n\n"
        "## Round 1\n\n"
        "- **Status**: completed\n"
        f"- **SHA**: {r1_sha}\n"
        "- **CLI**: codex\n"
        "- **Model**: gpt-test\n"
        "- **Verdict**: CHANGES REQUIRED\n\n"
        "### Findings\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Important | demo_epic.md:3 | Missing timeout contract | fixed in abcdef1 |\n",
        encoding="utf-8",
    )
    (epic_dir / "review_results.md").write_text(
        "# Review Results: demo_epic\n\n"
        "## Round 1\n\n"
        "- **Status**: completed\n"
        f"- **SHA**: {r1_sha}\n"
        "- **CLI**: codex\n"
        "- **Model**: gpt-test\n"
        "- **Verdict**: CHANGES REQUIRED\n\n"
        "### Findings\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Important | src/app.py:1 | Missing timeout guard | fixed in abcdef1 |\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Record round 1")

    large_doc_lines = "\n".join(f"line_{i} = {i}" for i in range(20)) + "\n"
    (epic_dir / "demo_epic.md").write_text(
        "# Demo Epic\n\n## Overview\n" + large_doc_lines, encoding="utf-8"
    )
    (repo / "src" / "app.py").write_text(large_doc_lines, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Large round 2 revision")
    r2_sha = _git(repo, "rev-parse", "HEAD")

    args = argparse.Namespace(epic_dir="demo_epic", diff_limit=5, full=False)

    prompt_p, meta_p = rer.delta_round_context(repo, args, r2_sha, kind="principal")
    err_p = capsys.readouterr().err
    assert meta_p.get("Scope") == "full (diff over the limit)"
    assert "Missing timeout contract" in prompt_p
    assert "fixed in abcdef1" in prompt_p
    assert f"git diff -U5 {r1_sha}..{r2_sha}" in prompt_p
    assert "+line_15 = 15" not in prompt_p
    assert "--diff-limit" in err_p

    prompt_c, meta_c = rer.delta_round_context(repo, args, r2_sha, kind="code")
    err_c = capsys.readouterr().err
    assert meta_c.get("Scope") == "full (diff over the limit)"
    assert "Missing timeout guard" in prompt_c
    assert "fixed in abcdef1" in prompt_c
    assert f"git diff -U5 {r1_sha}..{r2_sha}" in prompt_c
    assert "+line_15 = 15" not in prompt_c
    assert "--diff-limit" in err_c

    specs = [
        IntegrationResultSpec(
            command="python3 -m pytest tests/test_exec.py",
            report="build/exec.xml",
            live=False,
            needs=("SPEC_REQUIRED_VAR",),
        ),
        IntegrationResultSpec(
            command="python3 -m pytest tests/test_live.py",
            report="build/live.xml",
            live=True,
            needs=("LIVE_ONLY_VAR",),
        ),
    ]
    needs = rer._collect_required_task_needs(repo, "demo_epic", specs)
    assert "EXECUTED_DB_URL" in needs
    assert "SPEC_REQUIRED_VAR" in needs
    assert "MEASURE_ONLY_VAR" not in needs
    assert "RED_ONLY_VAR" not in needs
    assert "C2_ONLY_VAR" not in needs
    assert "LIVE_ONLY_VAR" not in needs

    # Verify ERIF-FR-04 report-target overlap remains supported
    report_specs = [
        IntegrationResultSpec(
            command='python3 -c "print(1)"',
            report="build/exec.xml",
            live=False,
            needs=(),
        )
    ]
    report_needs = rer._collect_required_task_needs(repo, "demo_epic", report_specs)
    assert report_needs == ["EXECUTED_DB_URL"]

    for doc_rel in (
        "skills/principal-review/SKILL.md",
        "skills/cross-model-review/SKILL.md",
    ):
        text = (REPO_ROOT / doc_rel).read_text(encoding="utf-8")
        assert "Scope: delta" in text
        assert "does not confirm repair" in text


def test_ob3_ec_02_sandbox_strips_node_options_preload() -> None:
    """[OB3-EC-02] reviewer_sandbox.clean_environment strips preload/loader NODE_OPTIONS while preserving safe flags."""
    caller_env = {
        "PATH": "/usr/bin:/bin",
        "NODE_OPTIONS": (
            "--require /tmp/scratch/preload.cjs "
            "--experimental-loader=/tmp/scratch/ldr.mjs "
            "--max-old-space-size=4096"
        ),
    }
    cleaned = reviewer_sandbox.clean_environment(caller_env, "claude")
    assert cleaned["NODE_OPTIONS"] == "--max-old-space-size=4096"
    assert "--require" in caller_env["NODE_OPTIONS"]

    all_forms_env = {
        "NODE_OPTIONS": (
            "--require /tmp/a.cjs --require=/tmp/b.cjs "
            "-r /tmp/c.cjs -r=/tmp/d.cjs "
            "--import /tmp/e.mjs --import=/tmp/f.mjs "
            "--loader /tmp/g.mjs --loader=/tmp/h.mjs "
            "--experimental-loader /tmp/i.mjs --experimental-loader=/tmp/j.mjs "
            "--enable-source-maps"
        )
    }
    cleaned_all = reviewer_sandbox.clean_environment(all_forms_env, "kiro")
    assert cleaned_all["NODE_OPTIONS"] == "--enable-source-maps"

    preload_only_env = {
        "NODE_OPTIONS": "--require /tmp/a.cjs --import=/tmp/b.mjs -r /tmp/c.cjs"
    }
    cleaned_empty = reviewer_sandbox.clean_environment(preload_only_env, "kiro")
    assert "NODE_OPTIONS" not in cleaned_empty

    malformed_env = {"NODE_OPTIONS": "--require 'unterminated"}
    cleaned_malformed = reviewer_sandbox.clean_environment(malformed_env, "claude")
    assert "NODE_OPTIONS" not in cleaned_malformed


def test_sandbox_strips_node_options_preserves_double_quoted_spaces() -> None:
    """Kept NODE_OPTIONS tokens with spaces use Node-compatible double quotes, never POSIX single quotes."""
    spaced_env = {
        "NODE_OPTIONS": (
            '--require /tmp/a.cjs --title="my app" --max-old-space-size=4096'
        )
    }
    cleaned = reviewer_sandbox.clean_environment(spaced_env, "claude")
    assert cleaned["NODE_OPTIONS"] == '--title="my app" --max-old-space-size=4096'
    assert "'" not in cleaned["NODE_OPTIONS"]

    escaped_env = {
        "NODE_OPTIONS": '--import=/tmp/b.mjs --title="say \\"hi\\"" "extra arg"'
    }
    cleaned_escaped = reviewer_sandbox.clean_environment(escaped_env, "kiro")
    assert cleaned_escaped["NODE_OPTIONS"] == '--title="say \\"hi\\"" "extra arg"'

    apostrophe_env = {"NODE_OPTIONS": '--loader /tmp/c.mjs --title="O\'Brien"'}
    cleaned_apostrophe = reviewer_sandbox.clean_environment(apostrophe_env, "kiro")
    assert cleaned_apostrophe["NODE_OPTIONS"] == '--title="O\'Brien"'

    backslash_env = {"NODE_OPTIONS": '--require /tmp/d.cjs --title="a\\\\b"'}
    cleaned_backslash = reviewer_sandbox.clean_environment(backslash_env, "claude")
    assert cleaned_backslash["NODE_OPTIONS"] == '--title="a\\\\b"'


def test_ob3_st_01_dirty_checkout_linked_worktree_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[OB3-ST-01] Dirty checkout refusal keeps exact prefix and appends clean linked-worktree recovery guidance."""
    repo, base_sha = _init_repo(tmp_path)
    (repo / "notes.tmp").write_text("other session dirty file\n", encoding="utf-8")

    old_cwd = Path.cwd()
    os.chdir(repo)
    try:
        rc = rer.main(
            [
                "run",
                "--kind",
                "principal",
                "--epic-dir",
                "demo_epic",
                "--base",
                base_sha,
                "--cli",
                "codex",
            ]
        )
    finally:
        os.chdir(old_cwd)

    err = capsys.readouterr().err
    assert rc == 2
    assert err.startswith("commit or stash your changes before a review:")
    assert "notes.tmp" in err
    assert "clean linked worktree at HEAD" in err
    assert "git worktree add <path> --detach HEAD" in err

    for doc_rel in (
        "skills/principal-review/SKILL.md",
        "skills/dev-lifecycle/references/principal-review.md",
    ):
        text = (REPO_ROOT / doc_rel).read_text(encoding="utf-8")
        assert "linked worktree" in text
        assert "git worktree add" in text


def test_ob3_fr_01_failed_reviewer_stderr_tail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """[OB3-FR-01] Failed bad_review attempt prints redacted trailing stderr lines beside the error message."""
    repo, sha = _init_repo(tmp_path)
    fake_home = tmp_path / "home"
    prof_name = "synthetic_prof_99"
    (fake_home / "antigravity_homes" / prof_name).mkdir(parents=True)

    fake_key = "sk-ant-api03-FAKEKEY1234567890abcdef"
    fake_bearer = "FAKEBEARER9999XYZ"
    stderr_text = "\n".join(
        [
            "booting reviewer",
            f"home=/Users/test/antigravity_homes/{prof_name}/cfg",
            f"profile={prof_name}",
            f"Authorization: Bearer {fake_bearer}",
            f"ANTHROPIC_API_KEY={fake_key}",
            "Error: EPERM: operation not permitted",
            "ACP initialize failed",
        ]
    )
    cls = rer.classify_review_attempt(1, "", stderr_text, [], "claude")
    assert cls.kind == "bad_review"

    with mock.patch.dict(os.environ, {"REAL_HOME": str(fake_home)}, clear=False):
        rc = rer._handle_stopping_defect(
            cls,
            root=repo,
            target_slug="demo_epic",
            kind="code",
            attempt_num=1,
            provider="claude",
            profile="default",
            sha=sha,
            out="",
            err=stderr_text,
            code=1,
            timeout=60,
        )
    err = capsys.readouterr().err
    assert rc == 2
    assert "produced no valid verdict (exit code 1 without valid verdict)" in err
    assert "EPERM" in err
    assert "ACP initialize failed" in err
    assert fake_key not in err
    assert fake_bearer not in err
    assert prof_name not in err
    assert "<profile>" in err
    assert "<redacted>" in err

    # End-to-end runner check via failing fake codex binary
    bin_dir = tmp_path / "fake_bin"
    _install_bin(
        bin_dir,
        "codex",
        "#!/usr/bin/env python3\n"
        "import sys\n"
        f"sys.stderr.write('token={fake_key}\\nACP initialize failed\\n')\n"
        "sys.exit(1)\n",
    )
    prev_quota = rer._quota_fetcher_override
    rer._quota_fetcher_override = _active_quota_stub
    env_patch = {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "REAL_HOME": str(fake_home),
        "HOME": str(fake_home),
    }
    old_cwd = Path.cwd()
    os.chdir(repo)
    try:
        with mock.patch.dict(os.environ, env_patch, clear=False):
            rc_cli = rer.main(
                [
                    "run",
                    "--epic-dir",
                    "demo_epic",
                    "--base",
                    sha,
                    "--cli",
                    "codex",
                    "--no-receipt-check",
                ]
            )
    finally:
        os.chdir(old_cwd)
        rer._quota_fetcher_override = prev_quota

    err_cli = capsys.readouterr().err
    assert rc_cli == 2
    assert "produced no valid verdict" in err_cli
    assert "ACP initialize failed" in err_cli
    assert fake_key not in err_cli


def test_over_limit_round2_includes_rendered_base_diff_payload(
    tmp_path: Path,
) -> None:
    """Over-limit Round 2 prompts include the rendered base diff payload for both code and principal reviews."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("value = 0\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Initial base commit")
    base_sha = _git(repo, "rev-parse", "HEAD")

    epic_dir = repo / ".devtool" / "epic" / "demo_epic"
    epic_dir.mkdir(parents=True)
    (epic_dir / "demo_epic.md").write_text(
        "# Demo Epic\n\n## Overview\nRound 1 scope.\n", encoding="utf-8"
    )
    (epic_dir / "bdd_scenarios.md").write_text(
        "# BDD\n\n- DEMO-HP-01\n", encoding="utf-8"
    )
    (repo / "src" / "app.py").write_text("value = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Add epic and round 1 code")
    r1_sha = _git(repo, "rev-parse", "HEAD")

    (epic_dir / "principal_review.md").write_text(
        "# Principal Review: demo_epic\n\n"
        "## Round 1\n\n"
        "- **Status**: completed\n"
        f"- **SHA**: {r1_sha}\n"
        "- **CLI**: codex\n"
        "- **Model**: gpt-test\n"
        "- **Verdict**: CHANGES REQUIRED\n\n"
        "### Findings\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Important | demo_epic.md:3 | Missing timeout contract | fixed in abcdef1 |\n",
        encoding="utf-8",
    )
    (epic_dir / "review_results.md").write_text(
        "# Review Results: demo_epic\n\n"
        "## Round 1\n\n"
        "- **Status**: completed\n"
        f"- **SHA**: {r1_sha}\n"
        "- **CLI**: codex\n"
        "- **Model**: gpt-test\n"
        "- **Verdict**: CHANGES REQUIRED\n\n"
        "### Findings\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Important | src/app.py:1 | Missing timeout guard | fixed in abcdef1 |\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Record round 1 reviews")

    large_lines = "\n".join(f"line_{i} = {i}" for i in range(20)) + "\n"
    (epic_dir / "demo_epic.md").write_text(
        "# Demo Epic\n\n## Overview\n" + large_lines, encoding="utf-8"
    )
    (repo / "src" / "app.py").write_text(large_lines, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Large round 2 update")
    r2_sha = _git(repo, "rev-parse", "HEAD")

    captured: dict[str, tuple[str, dict[str, str] | None]] = {}

    def _capture_run(
        *,
        kind: str,
        build_prompt: Any,
        extra_round_meta: dict[str, str] | None = None,
        **_kwargs: Any,
    ) -> int:
        captured[kind] = (build_prompt("codex", "gpt-test"), extra_round_meta)
        return 0

    principal_args = argparse.Namespace(
        kind="principal",
        epic_dir="demo_epic",
        base=r2_sha,
        diff_limit=5,
        full=False,
        cli="codex",
        model="gpt-test",
        facts_timeout=30,
        doc=None,
        new_revision=False,
        developer_note=None,
    )
    code_args = argparse.Namespace(
        kind="code",
        epic_dir="demo_epic",
        base=base_sha,
        diff_limit=5,
        full=False,
        cli="codex",
        model="gpt-test",
        facts_timeout=30,
        timeout=60,
        auto_quota=False,
        new_revision=False,
        no_receipt_check=True,
        developer_note=None,
        commits=None,
        files=None,
    )

    old_cwd = Path.cwd()
    os.chdir(repo)
    try:
        with (
            mock.patch.object(rer, "_quota_fetcher_override", _active_quota_stub),
            mock.patch.object(rer, "_start_problem", return_value=None),
            mock.patch.object(rer, "run_gate", return_value=(0, "OK", "")),
            mock.patch.object(
                rer,
                "_resolve_candidate_providers",
                return_value=([("codex", "gpt-test", None)], {}),
            ),
            mock.patch.object(
                rer, "_run_with_candidate_exhaustion", side_effect=_capture_run
            ),
        ):
            rc_principal = rer.run_principal(
                repo, principal_args, r2_sha, snapshot_root=repo, base_sha=r2_sha
            )
            rc_code = rer.run(code_args)
    finally:
        os.chdir(old_cwd)

    assert rc_principal == 0
    assert rc_code == 0

    principal_prompt, principal_meta = captured["principal"]
    assert principal_meta is not None
    assert principal_meta.get("Scope") == "full (diff over the limit)"
    assert "## Epic Artefact Diff" in principal_prompt
    assert "Full file change summary (`git diff --stat`" in principal_prompt
    assert "demo_epic.md" in principal_prompt
    assert "Missing timeout contract" in principal_prompt

    code_prompt, code_meta = captured["code"]
    assert code_meta is not None
    assert code_meta.get("Scope") == "full (diff over the limit)"
    assert "full base diff omitted in delta round" not in code_prompt
    assert "Full file change summary (`git diff --stat`" in code_prompt
    assert "src/app.py" in code_prompt
    assert "Missing timeout guard" in code_prompt
