"""Tier C integration tests for Task 06: base_mode reporting and hot shared doc classification.

Covers BDD Scenarios:
- MLQ-HP-08: Impact checker reports base_mode and separates hot shared docs from code divergence
- MLQ-EC-07: Pinned SHA passed to check_code_impact reports base_mode pinned and ignores later base commits
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECK_CODE_IMPACT_PATH = (
    REPO_ROOT
    / "skills"
    / "impact-analysis"
    / "resources"
    / "scripts"
    / "check_code_impact.py"
)


def _load_impact_module() -> Any:
    """Load check_code_impact.py directly from this worktree."""
    spec = importlib.util.spec_from_file_location(
        "mlq_check_code_impact", str(CHECK_CODE_IMPACT_PATH)
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["mlq_check_code_impact"] = mod
    spec.loader.exec_module(mod)
    return mod


check_code_impact = _load_impact_module()


def _isolated_git_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=True,
    )


def _write_file(root: Path, rel_path: str, content: str) -> Path:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def _init_repo_on_develop(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "develop")
    _git(repo, "config", "user.email", "mlq-test@example.com")
    _git(repo, "config", "user.name", "MLQ Test")


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD").stdout.strip()


def _run_cli(
    repo: Path, files: list[str], base_ref: str, fmt: str = "json"
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(CHECK_CODE_IMPACT_PATH),
            "--files",
            *files,
            "--base-ref",
            base_ref,
            "--format",
            fmt,
        ],
        cwd=repo,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )


_HOT_AND_CODE_PATHS: tuple[tuple[str, str], ...] = (
    ("docs/planning/backlog.md", "hot_shared_doc"),
    ("docs/planning/nested/roadmap.md", "hot_shared_doc"),
    ("CHANGELOG.md", "hot_shared_doc"),
    (".devtool/GATE_LEDGER.md", "hot_shared_doc"),
    (".devtool/PROJECT_LEDGER.md", "hot_shared_doc"),
    (".agents/contract_sync.json", "hot_shared_doc"),
    ("docs/contract_brief.md", "hot_shared_doc"),
    ("docs/v2_contract_brief_notes.md", "hot_shared_doc"),
    ("contract_brief.md", "hot_shared_doc"),
    ("./CHANGELOG.md", "hot_shared_doc"),
    ("docs/planning_other/notes.md", "code"),
    ("docs/contract_brief_dir/notes.md", "code"),
    ("src/core/service.py", "code"),
    ("README.md", "code"),
)


@pytest.fixture(scope="module")
def diverged_repo(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Create a read-only repo where develop moved on hot docs and code files."""
    repo = tmp_path_factory.mktemp("mlq_impact_diverged")
    _init_repo_on_develop(repo)

    tracked_files = sorted({rel.removeprefix("./") for rel, _ in _HOT_AND_CODE_PATHS})
    for rel in tracked_files:
        _write_file(repo, rel, f"base content for {rel}\n")
    _write_file(
        repo,
        "tests/test_service.py",
        "def test_service() -> None:\n    assert True\n",
    )
    base_sha = _commit_all(repo, "Initial develop commit")

    _git(repo, "tag", "v1.0.0")
    _git(repo, "branch", "deadbeef", base_sha)
    _git(repo, "update-ref", "refs/remotes/origin/develop", base_sha)
    _git(repo, "checkout", "-q", "-b", "epic/mlq-impact")

    _git(repo, "checkout", "-q", "develop")
    for rel in tracked_files:
        _write_file(repo, rel, f"updated develop content for {rel}\n")
    develop_tip = _commit_all(repo, "Advance develop on hot docs and code")

    _git(repo, "checkout", "-q", "epic/mlq-impact")
    return {
        "repo": repo,
        "base_sha": base_sha,
        "develop_tip": develop_tip,
    }


@pytest.fixture(scope="module")
def pinned_repo(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Create a read-only repo where develop advanced on src/app.py after pin_sha."""
    repo = tmp_path_factory.mktemp("mlq_impact_pinned")
    _init_repo_on_develop(repo)

    _write_file(repo, "src/app.py", "def run() -> str:\n    return 'v1'\n")
    _write_file(repo, "tests/test_app.py", "def test_app() -> None:\n    assert True\n")
    pin_sha = _commit_all(repo, "Base commit at pin_sha")

    _git(repo, "checkout", "-q", "-b", "epic/mlq-pinned")
    _git(repo, "checkout", "-q", "develop")
    _write_file(repo, "src/app.py", "def run() -> str:\n    return 'v2'\n")
    _commit_all(repo, "Advance develop after pin_sha")
    _git(repo, "checkout", "-q", "epic/mlq-pinned")

    return {"repo": repo, "pin_sha": pin_sha}


def test_mlq_hp_08_hot_doc_classification_keeps_exit_1(
    diverged_repo: dict[str, Any],
) -> None:
    """[MLQ-HP-08] [Tier C - Integration] Impact checker reports base_mode and separates hot shared docs from code divergence."""
    repo: Path = diverged_repo["repo"]
    files = ["docs/planning/backlog.md", "src/core/service.py"]

    cli_json = _run_cli(repo, files, "develop", fmt="json")
    assert cli_json.returncode == 1, cli_json.stdout + cli_json.stderr
    payload = json.loads(cli_json.stdout)
    div = payload["divergence"]
    assert div["base_mode"] == "branch"
    assert div["base_ref"] == "develop"
    assert div["has_divergence"] is True
    assert div["classified_files"] == {
        "docs/planning/backlog.md": "hot_shared_doc",
        "src/core/service.py": "code",
    }

    cli_md = _run_cli(repo, files, "develop", fmt="markdown")
    assert cli_md.returncode == 1, cli_md.stdout + cli_md.stderr
    assert "base_mode" in cli_md.stdout
    assert "branch" in cli_md.stdout
    assert "hot_shared_doc" in cli_md.stdout
    assert "`code`" in cli_md.stdout

    # Hot-doc-only divergence must still report has_divergence=True and exit 1
    hot_only_cli = _run_cli(repo, ["docs/planning/backlog.md"], "develop", fmt="json")
    assert hot_only_cli.returncode == 1
    hot_only_div = json.loads(hot_only_cli.stdout)["divergence"]
    assert hot_only_div["has_divergence"] is True
    assert hot_only_div["classified_files"] == {
        "docs/planning/backlog.md": "hot_shared_doc"
    }


@pytest.mark.parametrize(("rel_path", "expected_class"), _HOT_AND_CODE_PATHS)
def test_divergent_path_classification_matrix(
    diverged_repo: dict[str, Any], rel_path: str, expected_class: str
) -> None:
    """Every divergent path matches the deterministic hot_shared_doc vs code rules."""
    repo: Path = diverged_repo["repo"]
    result = check_code_impact.check_upstream_divergence(
        repo, [rel_path], base_ref="develop"
    )
    assert result.has_divergence is True
    assert result.base_mode == "branch"
    assert result.classified_files == {rel_path: expected_class}


@pytest.mark.parametrize(
    ("ref_key", "expected_mode"),
    [
        ("develop", "branch"),
        ("refs/heads/develop", "branch"),
        ("origin/develop", "branch"),
        ("v1.0.0", "branch"),
        ("HEAD", "branch"),
        ("deadbeef", "branch"),
        ("missing-ref-xyz", "branch"),
        ("base_sha", "pinned"),
        ("short_base_sha", "pinned"),
    ],
)
def test_base_mode_ref_resolution_matrix(
    diverged_repo: dict[str, Any], ref_key: str, expected_mode: str
) -> None:
    """Refs and symbolic HEAD classify as branch while raw commit SHAs classify as pinned."""
    repo: Path = diverged_repo["repo"]
    if ref_key == "base_sha":
        base_ref = diverged_repo["base_sha"]
    elif ref_key == "short_base_sha":
        base_ref = diverged_repo["base_sha"][:10]
    else:
        base_ref = ref_key

    result = check_code_impact.check_upstream_divergence(
        repo, ["src/core/service.py"], base_ref=base_ref
    )
    assert result.base_ref == base_ref
    assert result.base_mode == expected_mode


def test_mlq_ec_07_pinned_sha_reports_base_mode_pinned_and_ignores_later_base_commits(
    pinned_repo: dict[str, Any],
) -> None:
    """[MLQ-EC-07] [Tier C - Integration] Pinned SHA passed to check_code_impact reports base_mode pinned and ignores later base commits."""
    repo: Path = pinned_repo["repo"]
    pin_sha: str = pinned_repo["pin_sha"]

    cli_json = _run_cli(repo, ["src/app.py"], pin_sha, fmt="json")
    assert cli_json.returncode == 0, cli_json.stdout + cli_json.stderr
    div = json.loads(cli_json.stdout)["divergence"]
    assert div["base_mode"] == "pinned"
    assert div["base_ref"] == pin_sha
    assert div["has_divergence"] is False
    assert div["classified_files"] == {}

    cli_md = _run_cli(repo, ["src/app.py"], pin_sha, fmt="markdown")
    assert cli_md.returncode == 0, cli_md.stdout + cli_md.stderr
    assert "base_mode" in cli_md.stdout
    assert "pinned" in cli_md.stdout
    assert pin_sha in cli_md.stdout
