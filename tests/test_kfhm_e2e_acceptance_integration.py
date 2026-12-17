"""End-to-end Tier C acceptance tests for CLI wiring, docs sync, and Section 52 registration.

Covers BDD scenarios:
- KFHM-HP-07: bin/d3nexus dispatches obs-next-id in alphabetical registry order, project-charter docs list native mobile detection, and scripts/verify.sh registers Section 52 suites
- KFHM-ST-04: End-to-end d3nexus obs-next-id creation and resume-context --close-obs archival advance .id-floor monotonically
- KFHM-AR-04: hooks/session-start degrades non-fatally and d3nexus doctor preserves its 5-check contract when D3NEXUS_OBS_DIR is missing
- KFHM-FR-04: d3nexus resume-context --complete --close-obs aborts with exit 2 before rotating epic state when D3NEXUS_OBS_DIR is invalid
"""

from __future__ import annotations

from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import json
import os
from pathlib import Path
import re
import subprocess

REPO_ROOT = Path(__file__).resolve().parent.parent
D3NEXUS_BIN = REPO_ROOT / "bin" / "d3nexus"
CHARTER_DOC = (
    REPO_ROOT / "skills" / "dev-lifecycle" / "references" / "project-charter.md"
)
DEV_DESIGNER_SKILL = REPO_ROOT / "skills" / "dev-designer" / "SKILL.md"
HOW_TO_LOG_DOC = REPO_ROOT / "skills" / "task-observer" / "references" / "how-to-log.md"
OBS_LOG_DOC = (
    REPO_ROOT / "skills" / "task-observer" / "references" / "observation-log.md"
)
VERIFY_SCRIPT = REPO_ROOT / "scripts" / "verify.sh"
SESSION_START_HOOK = REPO_ROOT / "hooks" / "session-start"

EXPECTED_SECTION_52_SUITES: tuple[str, ...] = (
    "tests/test_kfhm_charter_mobile_globs_integration.py",
    "tests/test_kfhm_observation_log_tooling_integration.py",
    "tests/test_kfhm_resume_context_memory_integration.py",
    "tests/test_kfhm_git_env_isolation_integration.py",
    "tests/test_kfhm_e2e_acceptance_integration.py",
)

_AMBIENT_GIT_VARS: tuple[str, ...] = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
)


def _isolated_env(
    tmp_path: Path,
    *,
    extra: dict[str, str] | None = None,
) -> dict[str, str]:
    """Return an isolated subprocess environment free of ambient Git/obs vars."""
    home_dir = tmp_path / "home"
    real_home = tmp_path / "real_home"
    home_dir.mkdir(parents=True, exist_ok=True)
    real_home.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    for key in (
        "D3NEXUS_OBS_DIR",
        "D3NEXUS_OBS_LOG",
        "D3NEXUS_HEADLESS",
        "D3NEXUS_NO_SYNC_TITLE",
        "CLAUDE_PLUGIN_ROOT",
        "WORKSPACE_ROOT",
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
    ):
        env.pop(key, None)
    env["HOME"] = str(home_dir)
    env["REAL_HOME"] = str(real_home)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    if extra:
        env.update(extra)
    return env


def _run_git(
    repo: Path, env: dict[str, str], *args: str
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, (
        f"git {' '.join(args)} failed in {repo}: {proc.stderr or proc.stdout}"
    )
    return proc


def _init_git_repo(
    repo: Path,
    env: dict[str, str],
    *,
    branch: str = "main",
) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _run_git(repo, env, "init", "-q", "-b", branch)
    _run_git(repo, env, "config", "user.name", "KFHM E2E Test")
    _run_git(repo, env, "config", "user.email", "kfhm-e2e@example.com")
    _run_git(repo, env, "config", "commit.gpgsign", "false")
    (repo / "README.md").write_text("# KFHM E2E Repo\n", encoding="utf-8")
    _run_git(repo, env, "add", "-A")
    _run_git(repo, env, "commit", "-q", "-m", "init")
    return repo


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _create_healthy_doctor_repo(tmp_path: Path, env: dict[str, str]) -> Path:
    repo = tmp_path / "healthy_repo"
    repo.mkdir(parents=True, exist_ok=True)
    _run_git(repo, env, "init", "-q", "-b", "main")
    _run_git(repo, env, "config", "user.name", "KFHM E2E Test")
    _run_git(repo, env, "config", "user.email", "kfhm-e2e@example.com")
    _run_git(repo, env, "config", "commit.gpgsign", "false")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    _write_json(
        repo / ".agents" / "config" / "charter.json",
        {
            "schema_version": 1,
            "tier": "oss",
            "load_bearing_paths": ["src/**"],
            "behaviour_doc_paths": ["AGENTS.md"],
            "max_epics_awaiting_finish": 3,
        },
    )
    _write_json(
        repo / ".agents" / "quality" / "check_quality.json",
        {"schema_version": 1, "providers": ["python"]},
    )
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "schema_version": 1,
            "capabilities": {
                "lint": "ruff check src",
                "todo_audit": {"command": "grep -rn TODO src"},
                "test": "pytest -q",
            },
            "profiles": {"pr": ["lint", "test"]},
            "heavy_capabilities": ["test"],
        },
    )
    _run_git(repo, env, "add", "-A")
    _run_git(repo, env, "commit", "-q", "-m", "initial healthy repository")
    return repo


def _valid_observation_markdown(obs_id: int, title: str) -> str:
    return (
        "---\n"
        f"id: {obs_id}\n"
        f"title: {title}\n"
        "status: open\n"
        "type: open-source\n"
        "skill: [dev-lifecycle]\n"
        "proposes_skill: []\n"
        'siblings_checked: "none"\n'
        "area: CLI integration\n"
        "date: 2026-12-17\n"
        "session_context: KFHM E2E acceptance test\n"
        "parked_until:\n"
        "resolved:\n"
        "resolution:\n"
        "---\n\n"
        "**Issue:** End-to-end allocation and closure lifecycle test.\n\n"
        "**Suggested improvement:** Route through d3nexus obs-next-id and resume-context --close-obs.\n\n"
        "**Principle:** Keep ID allocation and archival monotonic.\n"
    )


def _load_d3nexus_registries() -> tuple[dict[str, str], dict[str, list[str]]]:
    loader = SourceFileLoader("d3nexus_cli_kfhm", str(D3NEXUS_BIN))
    spec = spec_from_loader("d3nexus_cli_kfhm", loader)
    assert spec is not None
    cli_mod = module_from_spec(spec)
    loader.exec_module(cli_mod)
    subcommands_obj: object = cli_mod.SUBCOMMANDS
    prefix_obj: object = cli_mod.SUBCOMMAND_PREFIX_ARGS
    assert isinstance(subcommands_obj, dict)
    assert isinstance(prefix_obj, dict)
    subcommands: dict[str, str] = {str(k): str(v) for k, v in subcommands_obj.items()}
    prefix_args: dict[str, list[str]] = {
        str(k): [str(item) for item in v]
        for k, v in prefix_obj.items()
        if isinstance(v, list)
    }
    return subcommands, prefix_args


def test_kfhm_hp_07_d3nexus_obs_next_id_cli_docs_and_section52(
    tmp_path: Path,
) -> None:
    """[KFHM-HP-07] [Tier C - Integration] bin/d3nexus dispatches obs-next-id in alphabetical registry order, project-charter docs list native mobile detection, and scripts/verify.sh registers Section 52 suites."""
    temp_obs_log = tmp_path / "skill-observations" / "observation-log"
    (temp_obs_log / "archive").mkdir(parents=True)
    (temp_obs_log / "0007-sample.md").write_text(
        _valid_observation_markdown(7, "Sample seed observation"),
        encoding="utf-8",
    )

    env = _isolated_env(tmp_path)
    proc = subprocess.run(
        [str(D3NEXUS_BIN), "obs-next-id", "--log-dir", str(temp_obs_log)],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert proc.stdout.strip() == "0008"
    assert (temp_obs_log / "archive" / ".id-floor").read_text(
        encoding="utf-8"
    ).strip() == "8"

    subcommands, prefix_args = _load_d3nexus_registries()
    keys = list(subcommands.keys())
    assert keys == sorted(keys), f"SUBCOMMANDS keys out of alphabetical order: {keys}"
    assert subcommands.get("obs-next-id") == "scripts/observation_log_tools.py"
    assert prefix_args.get("obs-next-id") == ["next-id"]

    charter_doc = CHARTER_DOC.read_text(encoding="utf-8")
    for token in (
        "Android Native",
        "Gradle",
        "buildSrc",
        "konsist-test",
        "api/",
        "iOS Native",
        "Tuist",
        "SwiftPM",
        "ArchTests",
        ".entitlements",
        "PROJECT_RULES.md",
        ".agents/rules/**",
    ):
        assert token in charter_doc, f"project-charter.md missing token {token!r}"

    dev_designer_text = DEV_DESIGNER_SKILL.read_text(encoding="utf-8")
    assert "## Least-Confident Decisions" in dev_designer_text
    assert "(exactly three entries)" in dev_designer_text

    for obs_doc_path in (HOW_TO_LOG_DOC, OBS_LOG_DOC):
        obs_doc_text = obs_doc_path.read_text(encoding="utf-8")
        assert "d3nexus obs-next-id" in obs_doc_text, (
            f"{obs_doc_path.name} missing d3nexus obs-next-id"
        )
        assert ".obs.lock" in obs_doc_text, f"{obs_doc_path.name} missing .obs.lock"
    assert ".gitignore" in OBS_LOG_DOC.read_text(encoding="utf-8")
    assert "skill-observations/observation-log/.obs.lock" in OBS_LOG_DOC.read_text(
        encoding="utf-8"
    )

    verify_text = VERIFY_SCRIPT.read_text(encoding="utf-8")
    section52_suites = re.findall(
        r'\("52",\s*"pytest",\s*"([^"]+)"',
        verify_text,
    )
    assert section52_suites == list(EXPECTED_SECTION_52_SUITES), (
        f"Section 52 suites mismatch: got {section52_suites!r}"
    )
    for rel_suite in EXPECTED_SECTION_52_SUITES:
        assert (REPO_ROOT / rel_suite).is_file(), f"Missing suite file: {rel_suite}"


def test_kfhm_st_04_end_to_end_obs_next_id_and_resume_context_close_obs(
    tmp_path: Path,
) -> None:
    """[KFHM-ST-04] [Tier C - Integration] End-to-end d3nexus obs-next-id creation and resume-context --close-obs archival advance .id-floor monotonically."""
    obs_root = tmp_path / "shared" / "skill-observations"
    obs_log = obs_root / "observation-log"
    archive_dir = obs_log / "archive"
    archive_dir.mkdir(parents=True)
    floor_path = archive_dir / ".id-floor"
    floor_path.write_text("50\n", encoding="utf-8")

    env = _isolated_env(
        tmp_path,
        extra={
            "D3NEXUS_OBS_DIR": str(obs_root),
            "D3NEXUS_NO_SYNC_TITLE": "1",
        },
    )
    repo = _init_git_repo(tmp_path / "repo", env)
    env["WORKSPACE_ROOT"] = str(repo)

    next_proc = subprocess.run(
        [str(D3NEXUS_BIN), "obs-next-id"],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert next_proc.returncode == 0, next_proc.stderr or next_proc.stdout
    assert next_proc.stdout.strip() == "0051"

    obs_file = obs_log / "0051-end-to-end-item.md"
    obs_file.write_text(
        _valid_observation_markdown(51, "End to end item"),
        encoding="utf-8",
    )

    close_proc = subprocess.run(
        [
            str(D3NEXUS_BIN),
            "resume-context",
            "--close-obs",
            "51",
            "--obs-resolution",
            "Resolved in Stage 4",
        ],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert close_proc.returncode == 0, close_proc.stderr or close_proc.stdout
    assert not obs_file.exists()

    archived_file = archive_dir / "0051-end-to-end-item.md"
    assert archived_file.is_file()
    archived_text = archived_file.read_text(encoding="utf-8")
    assert "status: actioned" in archived_text
    assert "Resolved in Stage 4" in archived_text

    floor_after = int(floor_path.read_text(encoding="utf-8").strip())
    assert floor_after >= 51


def test_kfhm_ar_04_session_start_degrades_and_doctor_preserves_5_checks_on_missing_obs_dir(
    tmp_path: Path,
) -> None:
    """[KFHM-AR-04] [Tier C - Integration] hooks/session-start degrades non-fatally and d3nexus doctor preserves its 5-check contract when D3NEXUS_OBS_DIR is missing."""
    missing_obs = tmp_path / "missing_shared_obs"
    assert not missing_obs.exists()

    env = _isolated_env(
        tmp_path,
        extra={
            "D3NEXUS_OBS_DIR": str(missing_obs),
            "CLAUDE_PLUGIN_ROOT": str(REPO_ROOT),
        },
    )
    repo = _create_healthy_doctor_repo(tmp_path, env)

    hook_proc = subprocess.run(
        ["bash", str(SESSION_START_HOOK)],
        input="{}",
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert hook_proc.returncode == 0, hook_proc.stderr
    hook_payload: object = json.loads(hook_proc.stdout)
    assert isinstance(hook_payload, dict)
    hook_specific: object = hook_payload.get("hookSpecificOutput")
    assert isinstance(hook_specific, dict)
    additional_context: object = hook_specific.get("additionalContext")
    assert isinstance(additional_context, str)
    assert "task-observer log (pinned):" not in additional_context

    doctor_proc = subprocess.run(
        [str(D3NEXUS_BIN), "doctor", "--repo", str(repo), "--base", "main", "--json"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert doctor_proc.returncode == 0, doctor_proc.stderr or doctor_proc.stdout
    doctor_payload: object = json.loads(doctor_proc.stdout)
    assert isinstance(doctor_payload, dict)
    assert doctor_payload.get("passed") == 5
    assert doctor_payload.get("failed") == 0
    verdict: object = doctor_payload.get("verdict")
    assert isinstance(verdict, str)
    assert verdict.startswith("DOCTOR: status=ok passed=5")
    assert not missing_obs.exists()


def test_kfhm_fr_04_resume_context_complete_close_obs_aborts_before_rotating_on_invalid_obs_dir(
    tmp_path: Path,
) -> None:
    """[KFHM-FR-04] [Tier C - Integration] d3nexus resume-context --complete --close-obs aborts with exit 2 before rotating epic state when D3NEXUS_OBS_DIR is invalid."""
    nonexistent_obs_root = tmp_path / "nonexistent_obs_root"
    assert not nonexistent_obs_root.exists()

    env = _isolated_env(
        tmp_path,
        extra={
            "D3NEXUS_OBS_DIR": str(nonexistent_obs_root),
        },
    )
    repo = _init_git_repo(tmp_path / "repo", env)
    env["WORKSPACE_ROOT"] = str(repo)

    state_file = repo / ".devtool" / "state" / "abort_epic.md"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    initial_state = (
        "# Active Epic: abort_epic\n"
        "- Role: programmer\n\n"
        "## Repo/Task Status:\n"
        "- Active task\n\n"
        "## Next Immediate Step:\n"
        "- Complete epic safely\n"
    )
    state_file.write_text(initial_state, encoding="utf-8")

    proc = subprocess.run(
        [
            str(D3NEXUS_BIN),
            "resume-context",
            "--complete",
            "abort_epic",
            "Done",
            "--close-obs",
            "42",
            "--no-sync-title",
        ],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2, (
        f"Expected exit 2, got {proc.returncode}: {proc.stdout}"
    )
    assert "invalid D3NEXUS_OBS_DIR (root directory not found)" in proc.stderr
    assert state_file.is_file()
    assert state_file.read_text(encoding="utf-8") == initial_state
    assert not nonexistent_obs_root.exists()
    archive_dir = repo / ".devtool" / "archive"
    if archive_dir.is_dir():
        assert not list(archive_dir.glob("*abort_epic*"))
