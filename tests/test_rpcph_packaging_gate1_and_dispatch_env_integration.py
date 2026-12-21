"""Tier C integration tests for Task 02: queued packaging symmetry, Gate 1 filler guard, and dispatch env/role CLI.

Covers BDD Scenarios:
- RPCPH-HP-02: package_epic transitions Queued HLD status to Packaged so R7 passes and emits promote guidance for backlog tasks
- RPCPH-EC-02: dev_config.py dispatch --role exposes choices and help, and --print-env supports both json and shell formats
- RPCPH-ST-02: package_epic --revise drops queued promote guidance once backlog tasks are promoted to todo
- RPCPH-AR-02: dev_config.py dispatch --print-env matches agy_dispatch._isolate_launch_env identically
- RPCPH-FR-02: validate_gate1_confirmation rejects compound bare filler replies and dev_config.py dispatch rejects invalid --role values
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
PACKAGE_SCRIPT = DEV_IMPL_SCRIPTS / "package_epic.py"
READINESS_SCRIPT = DEV_IMPL_SCRIPTS / "check_epic_readiness.py"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"

for _p in (SCRIPTS_DIR, DEV_IMPL_SCRIPTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import agy_dispatch  # noqa: E402
import package_epic  # type: ignore[import-not-found]  # noqa: E402
import resume_context  # noqa: E402
from test_check_epic_readiness import build_ready_epic  # type: ignore[import-not-found]  # noqa: E402

PROMOTE_NOTE = "Queued: run promote first"
PROMOTE_CMD = "sync_task_status.py promote"
WORKER_ENV_KEYS = (
    "CARGO_BUILD_JOBS",
    "RUST_TEST_THREADS",
    "NEXTEST_TEST_THREADS",
    "D3NEXUS_KIT",
    "PAGER",
    "GIT_PAGER",
)
QUEUED_STATUS = "Queued (backlog) — behind alpha_epic"


def _git_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_AUTHOR_NAME"] = "Test Dev"
    env["GIT_AUTHOR_EMAIL"] = "test@example.com"
    env["GIT_COMMITTER_NAME"] = "Test Dev"
    env["GIT_COMMITTER_EMAIL"] = "test@example.com"
    env.pop("AGY_PROFILE", None)
    env.pop("ANTIGRAVITY_PROFILE", None)
    return env


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=True,
        env=_git_env(),
    ).stdout.strip()


def _cli_env(tmp_path: Path) -> dict[str, str]:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    env = _git_env()
    env.update(
        {
            "HOME": str(home),
            "REAL_HOME": str(home),
            "WORKSPACE_ROOT": str(tmp_path),
            "USER": "nobody",
            "COLUMNS": "200",
        }
    )
    return env


def _run(
    script: Path, args: list[str], cwd: Path, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _set_task_status(repo: Path, status: str) -> None:
    epic_dir = repo / ".devtool" / "epic" / "demo_epic"
    features_dir = repo / ".devtool" / "features"
    for task in [*epic_dir.glob("task_*.md"), *features_dir.glob("task_*.md")]:
        task.write_text(
            re.sub(
                r"^status:.*$",
                f'status: "{status}"',
                task.read_text(encoding="utf-8"),
                count=1,
                flags=re.MULTILINE,
            ),
            encoding="utf-8",
        )


def _hld_path(repo: Path) -> Path:
    return repo / ".devtool" / "epic" / "demo_epic" / "demo_epic.en.md"


def _hld_status(repo: Path) -> str:
    match = re.search(
        r"^- \*\*Status\*\*:\s*(.*)$",
        _hld_path(repo).read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert match is not None
    return match.group(1).strip()


def _seed_queued_epic(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Test Dev")
    _git(repo, "config", "user.email", "test@example.com")
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\n.worktrees/\nbuild/\n.vscode/\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("# Satellite Repo\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Initial commit")
    build_ready_epic(repo)
    hld = _hld_path(repo)
    hld.write_text(
        hld.read_text(encoding="utf-8").replace(
            "- **Status**: Planned", f"- **Status**: {QUEUED_STATUS}"
        ),
        encoding="utf-8",
    )
    _set_task_status(repo, "backlog")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Seed queued epic")


def _package(repo: Path, env: dict[str, str], *extra: str) -> None:
    res = _run(PACKAGE_SCRIPT, ["demo_epic", *extra], repo, env)
    assert res.returncode == 0, res.stderr


def _emit_implement(repo: Path, env: dict[str, str]) -> str:
    res = _run(
        RESUME_SCRIPT, ["--emit-prompt", "implement", "--epic", "demo_epic"], repo, env
    )
    assert res.returncode == 0, res.stderr
    return res.stdout


def _print_env_json(cwd: Path, env: dict[str, str]) -> dict[str, str]:
    res = _run(
        DEV_CONFIG_SCRIPT, ["dispatch", "--print-env", "--cwd", str(cwd)], cwd, env
    )
    assert res.returncode == 0, res.stderr
    decoded = json.loads(res.stdout)
    assert isinstance(decoded, dict)
    return decoded


def test_rpcph_hp_02_queued_packaging_and_promote_guidance(tmp_path: Path) -> None:
    """[RPCPH-HP-02] [Tier C - Integration] package_epic transitions Queued HLD status to Packaged so R7 passes and emits promote guidance for backlog tasks."""
    repo = tmp_path / "repo"
    env = _cli_env(tmp_path)
    _seed_queued_epic(repo)

    _package(repo, env)

    assert re.fullmatch(
        r"Packaged \(\d{4}-\d{2}-\d{2}\) — queued behind alpha_epic", _hld_status(repo)
    ), _hld_status(repo)

    readiness = _run(READINESS_SCRIPT, ["demo_epic"], repo, env)
    assert readiness.returncode == 0, readiness.stdout + readiness.stderr
    assert "R7 PASS" in readiness.stdout

    handoff = (repo / ".devtool" / "epic" / "demo_epic" / "handoff.md").read_text(
        encoding="utf-8"
    )
    assert PROMOTE_NOTE in handoff
    assert PROMOTE_CMD in handoff
    assert "check-prereqs" in handoff and "check-conflicts" in handoff

    prompt = _emit_implement(repo, env)
    assert PROMOTE_CMD in prompt
    assert "check-prereqs" in prompt and "check-conflicts" in prompt


def test_rpcph_ec_02_dispatch_role_choices_and_print_env_formats(
    tmp_path: Path,
) -> None:
    """[RPCPH-EC-02] [Tier C - Integration] dev_config.py dispatch --role exposes choices and help, and --print-env supports both json and shell formats."""
    env = _cli_env(tmp_path)
    repo = tmp_path / "repo"
    repo.mkdir()

    for sub in ("dispatch", "dispatch-wave"):
        helped = _run(DEV_CONFIG_SCRIPT, [sub, "--help"], repo, env)
        assert helped.returncode == 0, helped.stderr
        assert "{orchestrator,runner}" in helped.stdout
        assert "Caller governance role" in helped.stdout

    decoded = _print_env_json(repo, env)
    assert "CARGO_BUILD_JOBS" in decoded
    assert "RUST_TEST_THREADS" in decoded

    shell = _run(
        DEV_CONFIG_SCRIPT,
        ["dispatch", "--print-env", "--env-format", "shell", "--cwd", str(repo)],
        repo,
        env,
    )
    assert shell.returncode == 0, shell.stderr
    exported: dict[str, str] = {}
    for line in shell.stdout.splitlines():
        assert line.startswith("export "), line
        words = shlex.split(line)
        assert len(words) == 2, line
        key, _, value = words[1].partition("=")
        exported[key] = value
    assert exported["CARGO_BUILD_JOBS"] == decoded["CARGO_BUILD_JOBS"]
    assert exported["RUST_TEST_THREADS"] == decoded["RUST_TEST_THREADS"]
    assert {k: v for k, v in decoded.items() if k.isidentifier()} == exported

    default_cwd = _run(DEV_CONFIG_SCRIPT, ["dispatch", "--print-env"], repo, env)
    assert default_cwd.returncode == 0, default_cwd.stderr
    assert "CARGO_BUILD_JOBS" in json.loads(default_cwd.stdout)


def test_rpcph_st_02_revise_drops_promote_guidance_after_promotion(
    tmp_path: Path,
) -> None:
    """[RPCPH-ST-02] [Tier C - Integration] package_epic --revise drops queued promote guidance once backlog tasks are promoted to todo."""
    repo = tmp_path / "repo"
    env = _cli_env(tmp_path)
    _seed_queued_epic(repo)
    _package(repo, env)
    handoff_file = repo / ".devtool" / "epic" / "demo_epic" / "handoff.md"
    assert PROMOTE_NOTE in handoff_file.read_text(encoding="utf-8")
    assert PROMOTE_CMD in _emit_implement(repo, env)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Package queued epic")

    _set_task_status(repo, "todo")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[DEMO] Promote tasks to todo")
    _package(repo, env, "--revise", "--reason", "Promoted to todo")

    revised = handoff_file.read_text(encoding="utf-8")
    assert "Promoted to todo" in revised
    assert PROMOTE_NOTE not in revised
    assert PROMOTE_CMD not in revised
    assert PROMOTE_CMD not in _emit_implement(repo, env)


def test_rpcph_ar_02_print_env_matches_isolate_launch_env(tmp_path: Path) -> None:
    """[RPCPH-AR-02] [Tier C - Integration] dev_config.py dispatch --print-env matches agy_dispatch._isolate_launch_env identically."""
    env = _cli_env(tmp_path)
    for key in WORKER_ENV_KEYS:
        env.pop(key, None)

    printed = _print_env_json(REPO_ROOT, env)
    expected = agy_dispatch._isolate_launch_env(REPO_ROOT, dict(env))

    for key in WORKER_ENV_KEYS:
        assert key in expected, key
        assert printed[key] == expected[key], key
    assert printed == expected


def test_rpcph_fr_02_compound_filler_and_invalid_role_rejected(tmp_path: Path) -> None:
    """[RPCPH-FR-02] [Tier C - Integration] validate_gate1_confirmation rejects compound bare filler replies and dev_config.py dispatch rejects invalid --role values."""
    for filler in ("okay, continue", "ok, go ahead", "yes, proceed", "ok, tiếp tục"):
        for kwargs in (
            {"confirm_text": filler, "approved_text": "x"},
            {"confirm_text": None, "approved_text": filler},
        ):
            ok, message = resume_context.validate_gate1_confirmation(**kwargs)
            assert ok is False, filler
            assert message.startswith("AMBIGUOUS_GATE1_CONFIRMATION"), message

    env = _cli_env(tmp_path)
    prompt = tmp_path / "prompt.md"
    prompt.write_text("hello\n", encoding="utf-8")
    res = _run(
        DEV_CONFIG_SCRIPT,
        [
            "dispatch",
            "--persona",
            "programmer",
            "--prompt-file",
            str(prompt),
            "--cwd",
            str(tmp_path),
            "--log",
            str(tmp_path / "log.txt"),
            "--role",
            "stage4-verifier",
        ],
        tmp_path,
        env,
    )
    # _DevConfigParser maps every argparse usage error to exit 1 (test_urc_dev_config_cli.py pins it).
    assert res.returncode == 1, res.stdout + res.stderr
    assert "invalid choice" in res.stderr
    assert "orchestrator" in res.stderr and "runner" in res.stderr


@pytest.mark.parametrize(
    "reply",
    [
        "Spec approved",
        "Approve Gate 1",
        "yes, spec approved",
        "ok, approved - go ahead with the HLD",
        "continue with the approved spec",
    ],
)
def test_gate1_explicit_approvals_are_still_accepted(reply: str) -> None:
    """Explicit Gate 1 / spec approvals still record Gate 1 after the compound filler guard."""
    assert resume_context.validate_gate1_confirmation(reply, "approved") == (True, "")


@pytest.mark.parametrize(
    "reply",
    [
        "okay,continue",
        "ok;go ahead",
        "Yes. Proceed!",
        "please go ahead",
        "vâng, tiếp tục",
        "ok ok ok",
    ],
)
def test_gate1_filler_variants_are_rejected(reply: str) -> None:
    """Punctuation-joined, polite and Vietnamese filler combinations never record Gate 1."""
    ok, message = resume_context.validate_gate1_confirmation(reply, "")
    assert ok is False
    assert message.startswith("AMBIGUOUS_GATE1_CONFIRMATION")


@pytest.mark.parametrize(
    ("current", "expected"),
    [
        (QUEUED_STATUS, "Packaged (2026-12-21) — queued behind alpha_epic"),
        ("Queued (backlog)", "Packaged (2026-12-21) — queued"),
        (
            "Queued behind core_epic (Handoff Mode)",
            "Packaged (2026-12-21) — queued behind core_epic (Handoff Mode)",
        ),
        ("Packaged (2026-01-01) — queued behind alpha_epic", None),
        ("In Progress", None),
        ("Done (2026-01-01)", None),
        ("Planned", "Packaged (2026-12-21)"),
    ],
)
def test_update_epic_status_to_packaged_status_transitions(
    tmp_path: Path, current: str, expected: str | None
) -> None:
    """update_epic_status_to_packaged rewrites Queued, keeps Packaged/In Progress/Done, and stamps other statuses."""
    epic = tmp_path / ".devtool" / "epic" / "e"
    epic.mkdir(parents=True)
    hld = epic / "e.md"
    hld.write_text(f"# E\n\n- **Status**: {current}\n", encoding="utf-8")

    package_epic.update_epic_status_to_packaged(tmp_path, "e", "2026-12-21")

    assert (
        hld.read_text(encoding="utf-8")
        == f"# E\n\n- **Status**: {expected or current}\n"
    )


def test_package_epic_restores_prior_state_when_post_write_r7_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[#2072] A post-write R7 failure restores the HLD, removes the new handoff.md, and a retry succeeds."""
    repo = tmp_path / "repo"
    _seed_queued_epic(repo)
    monkeypatch.chdir(repo)
    hld_before = _hld_path(repo).read_text(encoding="utf-8")
    handoff_file = repo / ".devtool" / "epic" / "demo_epic" / "handoff.md"

    with monkeypatch.context() as broken:
        broken.setattr(
            package_epic, "update_epic_status_to_packaged", lambda *_a, **_k: None
        )
        with pytest.raises(RuntimeError, match="R7"):
            package_epic.package_epic(repo, "demo_epic")

    assert _hld_path(repo).read_text(encoding="utf-8") == hld_before
    assert not handoff_file.exists()

    package_epic.package_epic(repo, "demo_epic")
    assert _hld_status(repo).startswith("Packaged (")
    assert handoff_file.is_file()


def test_dispatch_requires_launch_options_unless_print_env(tmp_path: Path) -> None:
    """dispatch without --print-env still requires --persona, --prompt-file, --cwd and --log."""
    res = _run(DEV_CONFIG_SCRIPT, ["dispatch"], tmp_path, _cli_env(tmp_path))
    assert res.returncode == 1, res.stdout + res.stderr
    for flag in ("--persona", "--prompt-file", "--cwd", "--log"):
        assert flag in res.stderr, res.stderr


def test_print_env_rejects_missing_cwd(tmp_path: Path) -> None:
    """dispatch --print-env fails with a clear error when --cwd does not exist."""
    missing = tmp_path / "does-not-exist"
    res = _run(
        DEV_CONFIG_SCRIPT,
        ["dispatch", "--print-env", "--cwd", str(missing)],
        tmp_path,
        _cli_env(tmp_path),
    )
    assert res.returncode == 1, res.stdout + res.stderr
    assert "Working directory does not exist" in res.stderr
