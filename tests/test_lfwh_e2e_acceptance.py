"""End-to-end CLI, documentation budget, stdlib-only, and fault-resilience tests for Task 06."""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from types import ModuleType

import pytest

from _changelog_helper import changelog_entry_for_tokens

KIT_ROOT = Path(__file__).resolve().parent.parent
BIN = KIT_ROOT / "bin" / "d3nexus"
VERIFY_SH = KIT_ROOT / "scripts" / "verify.sh"
CHECK_DOCUMENT = (
    KIT_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)

_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

_EXPECTED_SECTION_51_SUITES: tuple[tuple[str, bool], ...] = (
    ("tests/test_lfwh_task_review_policy_integration.py", False),
    ("tests/test_lfwh_runner_worktree_and_release_integration.py", False),
    ("tests/test_lfwh_charter_init_and_quota_integration.py", False),
    ("tests/test_lfwh_doctor_integration.py", False),
    ("tests/test_lfwh_tune_integration.py", False),
    ("tests/test_lfwh_e2e_acceptance.py", True),
)

_STDLIB_CHECK_TARGETS: tuple[str, ...] = (
    "scripts/_task_review_policy.py",
    "scripts/project_charter.py",
    "scripts/doctor.py",
    "scripts/tune_lifecycle.py",
    "bin/d3nexus",
)

_SYNCHRONIZED_DOCS: tuple[str, ...] = (
    "rules/CRITICAL_RULES.md",
    "skills/dev-designer/SKILL.md",
    "skills/dev-lifecycle/SKILL.md",
    "skills/dev-lifecycle/references/orchestration-roles.md",
    "skills/dev-lifecycle/references/project-charter.md",
    "skills/dev-config/SKILL.md",
    "skills/check-tasks/SKILL.md",
    "README.md",
    "CHANGELOG.md",
)


def _isolated_env(
    home_dir: Path, *, extra: dict[str, str] | None = None
) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env["HOME"] = str(home_dir)
    env["REAL_HOME"] = str(home_dir)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    if extra:
        env.update(extra)
    return env


def _git(
    repo: Path, env: dict[str, str], *args: str
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc


def _init_temp_repo(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    home_dir = tmp_path / "home"
    home_dir.mkdir(parents=True, exist_ok=True)
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    env = _isolated_env(home_dir)

    _git(repo, env, "init", "-b", "main")
    _git(repo, env, "config", "user.name", "Test User")
    _git(repo, env, "config", "user.email", "test@example.com")

    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "core.py").write_text("VALUE = 1\n", encoding="utf-8")

    charter_dir = repo / ".agents" / "config"
    charter_dir.mkdir(parents=True, exist_ok=True)
    (charter_dir / "charter.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "tier": "oss",
                "load_bearing_paths": ["src/core.py"],
                "behaviour_doc_paths": [],
                "max_epics_awaiting_finish": 3,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    quality_dir = repo / ".agents" / "quality"
    quality_dir.mkdir(parents=True, exist_ok=True)
    (quality_dir / "python-quality.json").write_text(
        json.dumps(
            {
                "capabilities": {"lint": ["python3", "-V"]},
                "profiles": {"pr": ["lint"]},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    _git(repo, env, "add", ".")
    _git(repo, env, "commit", "-m", "Initial fixture commit")
    return repo, env


def _load_d3nexus_module() -> ModuleType:
    loader = SourceFileLoader("d3nexus_cli_lfwh", str(BIN))
    spec = spec_from_loader("d3nexus_cli_lfwh", loader)
    assert spec is not None
    module = module_from_spec(spec)
    loader.exec_module(module)
    return module


def _extract_verify_suites() -> list[tuple[str, str, str, int, bool]]:
    text = VERIFY_SH.read_text(encoding="utf-8")
    match = re.search(r"SUITES\s*=\s*(\[\n.*?\n\])", text, flags=re.DOTALL)
    assert match is not None, "Could not locate SUITES list in scripts/verify.sh"
    suites = ast.literal_eval(match.group(1))
    assert isinstance(suites, list)
    return suites


def _collect_top_level_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                imports.add(node.module.split(".", 1)[0])
    return imports


def test_lfwh_hp_06_d3nexus_cli_dispatches_charter_doctor_tune_and_registers_section_51(
    tmp_path: Path,
) -> None:
    """[LFWH-HP-06] [Tier C - Integration] bin/d3nexus dispatches charter, doctor, and tune in alphabetical order and verify.sh registers Section 51."""
    cli = _load_d3nexus_module()
    subcommands: dict[str, str] = cli.SUBCOMMANDS
    names = list(subcommands.keys())
    assert names == sorted(names), (
        "bin/d3nexus SUBCOMMANDS keys must stay strictly sorted"
    )

    expected_mapping = {
        "charter": "scripts/project_charter.py",
        "doctor": "scripts/doctor.py",
        "tune": "scripts/tune_lifecycle.py",
    }
    for name, rel_script in expected_mapping.items():
        assert subcommands.get(name) == rel_script, (
            f"Missing or wrong mapping for {name}"
        )
        assert (cli.KIT_ROOT / rel_script).is_file(), (
            f"Missing target script: {rel_script}"
        )

    repo, env = _init_temp_repo(tmp_path)

    help_proc = subprocess.run(
        [str(BIN), "--help"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert help_proc.returncode == 0, help_proc.stderr
    for name in expected_mapping:
        assert name in help_proc.stdout

    charter_proc = subprocess.run(
        [str(BIN), "charter", "show", "--json"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert charter_proc.returncode == 0, charter_proc.stderr
    charter_payload = json.loads(charter_proc.stdout)
    assert charter_payload["present"] is True
    assert charter_payload["tier"] == "oss"
    assert charter_payload["load_bearing_paths"] == ["src/core.py"]

    doctor_proc = subprocess.run(
        [str(BIN), "doctor", "--base", "main", "--json"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert doctor_proc.returncode == 0, doctor_proc.stderr
    doctor_payload = json.loads(doctor_proc.stdout)
    assert doctor_payload["status"] == "ok"
    assert doctor_payload["failed"] == 0
    assert doctor_payload["tier"] == "oss"
    assert doctor_payload["base"] == "main"
    assert str(doctor_payload["verdict"]).startswith("DOCTOR: status=ok")

    tune_proc = subprocess.run(
        [str(BIN), "tune", "--epics", "3", "--json"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert tune_proc.returncode == 0, tune_proc.stderr
    tune_payload = json.loads(tune_proc.stdout)
    assert tune_payload["status"] == "ok"
    assert tune_payload["epics_analyzed"] == 0
    assert tune_payload["drift_hotspots"] == []
    assert str(tune_payload["summary"]).startswith("TUNE: status=ok")

    suites = _extract_verify_suites()
    sec_51 = [
        (path, doc_flag)
        for sec, mode, path, _prio, doc_flag in suites
        if sec == "51" and mode == "pytest"
    ]
    assert sec_51 == list(_EXPECTED_SECTION_51_SUITES), (
        f"Section 51 suite registration mismatch: {sec_51}"
    )
    for rel_suite, _doc_flag in _EXPECTED_SECTION_51_SUITES:
        assert (KIT_ROOT / rel_suite).is_file(), (
            f"Missing Section 51 suite: {rel_suite}"
        )


def test_lfwh_ec_06_synchronized_docs_stay_within_budgets_and_pass_check_document() -> (
    None
):
    """[LFWH-EC-06] [Tier C - Integration] Synchronized docs stay within UTF-8 byte/word caps and pass check_document.py with 0 findings."""
    critical_rules_bytes = (KIT_ROOT / "rules/CRITICAL_RULES.md").read_bytes()
    assert len(critical_rules_bytes) <= 8192, (
        f"rules/CRITICAL_RULES.md exceeds 8192 bytes: {len(critical_rules_bytes)}"
    )

    dev_designer_path = KIT_ROOT / "skills/dev-designer/SKILL.md"
    dev_designer_bytes = dev_designer_path.read_bytes()
    assert len(dev_designer_bytes) <= 22528, (
        f"skills/dev-designer/SKILL.md exceeds 22528 bytes: {len(dev_designer_bytes)}"
    )
    dev_designer_text = dev_designer_bytes.decode("utf-8")

    dev_lifecycle_words = len(
        (KIT_ROOT / "skills/dev-lifecycle/SKILL.md").read_text(encoding="utf-8").split()
    )
    assert dev_lifecycle_words <= 2500, (
        f"skills/dev-lifecycle/SKILL.md exceeds 2500 words: {dev_lifecycle_words}"
    )

    gating_lines = [
        line
        for line in dev_designer_text.splitlines()
        if "Frontmatter & Selective `task-reviewer` Gating" in line
    ]
    assert len(gating_lines) == 1, (
        "Expected selective task-reviewer gating bullet in dev-designer/SKILL.md"
    )
    gating_line = gating_lines[0]
    for label in ("`security`", "`architecture`", "`concurrency`", "`contract`"):
        assert label in gating_line, f"Missing canonical high-risk label {label}"
    for retired in ("`acceptance`", "`quality_gate`"):
        assert retired not in gating_line, f"Retired label {retired} must be removed"
    for token in (
        '"full"',
        '"standard"',
        '"skip"',
        "check_task_contract.py",
        "behaviour_doc_paths",
    ):
        assert token in gating_line, (
            f"Missing expected policy token {token} in dev-designer gating line"
        )

    orch_roles = (
        KIT_ROOT / "skills/dev-lifecycle/references/orchestration-roles.md"
    ).read_text(encoding="utf-8")
    for token in (
        "_task_review_policy.py",
        "is_production_path",
        '"full"',
        '"standard"',
        '"skip"',
    ):
        assert token in orch_roles, f"orchestration-roles.md missing {token}"

    charter_ref = (
        KIT_ROOT / "skills/dev-lifecycle/references/project-charter.md"
    ).read_text(encoding="utf-8")
    for token in ("d3nexus charter", "d3nexus doctor", "d3nexus tune"):
        assert token in charter_ref, f"project-charter.md missing {token}"

    dev_config_doc = (KIT_ROOT / "skills/dev-config/SKILL.md").read_text(
        encoding="utf-8"
    )
    assert "resets" in dev_config_doc
    assert "5h" in dev_config_doc.lower() and "7d" in dev_config_doc.lower()

    check_tasks_doc = (KIT_ROOT / "skills/check-tasks/SKILL.md").read_text(
        encoding="utf-8"
    )
    assert "Charter: tier=" in check_tasks_doc
    assert "Back-Pressure:" in check_tasks_doc

    readme_text = (KIT_ROOT / "README.md").read_text(encoding="utf-8")
    for token in ("d3nexus charter", "d3nexus doctor", "d3nexus tune", "--local-only"):
        assert token in readme_text, f"README.md missing {token}"

    changelog_text = (KIT_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    epic_section = changelog_entry_for_tokens(
        changelog_text, ("lean_factory_workflow_hardening",)
    )
    assert "lean_factory_workflow_hardening" in epic_section

    doc_check = subprocess.run(
        [sys.executable, str(CHECK_DOCUMENT), *_SYNCHRONIZED_DOCS],
        cwd=KIT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert doc_check.returncode == 0, (
        f"check_document.py failed:\n{doc_check.stdout}\n{doc_check.stderr}"
    )
    assert "0 findings" in doc_check.stdout


def test_lfwh_ar_04_cli_modules_stdlib_only_and_static_verify_passes() -> None:
    """[LFWH-AR-04] [Tier C - Integration] New CLI modules import stdlib + kit siblings only and verify.sh --static-only passes."""
    kit_siblings: set[str] = {p.stem for p in (KIT_ROOT / "scripts").glob("*.py")} | {
        p.stem
        for p in (
            KIT_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
        ).glob("*.py")
    }
    allowed_modules = (
        set(sys.stdlib_module_names)
        | set(sys.builtin_module_names)
        | {"__future__"}
        | kit_siblings
    )

    for rel_path in _STDLIB_CHECK_TARGETS:
        target = KIT_ROOT / rel_path
        assert target.is_file(), f"Missing module: {rel_path}"
        imported = _collect_top_level_imports(target)
        disallowed = sorted(imported - allowed_modules)
        assert not disallowed, (
            f"{rel_path} imports non-stdlib third-party modules: {disallowed}"
        )

    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    env["VERIFY_SH_ACTIVE"] = "1"
    proc = subprocess.run(
        ["bash", str(VERIFY_SH), "--static-only", "--quiet"],
        cwd=KIT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, (
        f"verify.sh --static-only failed:\n{proc.stdout}\n{proc.stderr}"
    )
    assert "PASS" in proc.stdout


@pytest.mark.parametrize(
    ("cli_args", "expected_stderr_token"),
    [
        (("doctor", "--base", ""), "--base"),
        (("charter", "init", "--max-awaiting", "0"), "--max-awaiting"),
        (("tune", "--epics", "0"), "--epics"),
    ],
    ids=["doctor-empty-base", "charter-init-zero-max-awaiting", "tune-zero-epics"],
)
def test_lfwh_fr_04_invalid_cli_flags_exit_2_without_tracebacks(
    tmp_path: Path, cli_args: tuple[str, ...], expected_stderr_token: str
) -> None:
    """[LFWH-FR-04] [Tier C - Integration] doctor, charter, and tune reject invalid CLI flags with exit 2 and no tracebacks."""
    repo, env = _init_temp_repo(tmp_path)
    proc = subprocess.run(
        [str(BIN), *cli_args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2, (
        f"Expected exit 2 for {cli_args}, got {proc.returncode}; "
        f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )
    assert proc.stderr.strip(), f"Expected concise stderr error message for {cli_args}"
    assert "unknown subcommand" not in proc.stderr.lower(), proc.stderr
    assert expected_stderr_token in proc.stderr, (
        f"Expected {expected_stderr_token!r} in stderr, got: {proc.stderr!r}"
    )
    assert "Traceback (most recent call last)" not in proc.stderr
    assert "Traceback (most recent call last)" not in proc.stdout
