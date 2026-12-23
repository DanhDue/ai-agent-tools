"""Integration and unit tests for Task 04: Shift-Left Quality Resolver & Pre-Review Fast Gates.

Covers BDD Scenarios:
- TPDR-HP-04: resolve_task_quality_plan relativizes out-of-wrapper paths and emits
  contract_map, pr_impact, source-audit, and security shift-left guidance
- TPDR-EC-04: Pre-Review Gate runs fast static epic-only capabilities by default and
  executes unfiltered downstream test targets for changed source files
- TPDR-ST-04: resolve_task_quality_plan surfaces contract_map.json domain hits and
  pr_impact lockstep counterparts for planned Allowed files
- TPDR-AR-04: Out-of-wrapper relpath never escapes repository root or corrupts
  in-wrapper targets
- TPDR-FR-04: Pre-Review Gate fails fast when a fast static epic-only capability fails
  so fixes land before Cross-Model Review
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = REPO_ROOT / "skills"
IMPL_SCRIPTS_DIR = SKILLS_DIR / "dev-implementation" / "resources" / "scripts"
QC_SCRIPTS_DIR = SKILLS_DIR / "quality_check" / "resources" / "scripts"
RESOLVER_SCRIPT = IMPL_SCRIPTS_DIR / "resolve_task_quality_plan.py"
VERIFY_SCRIPT = QC_SCRIPTS_DIR / "verify_polyglot_registry.py"
PYTHON_VALIDATOR_SCRIPT = (
    SKILLS_DIR
    / "python-quality-check"
    / "resources"
    / "scripts"
    / "validate_python_quality.py"
)

ALL_STACKS: tuple[str, ...] = ("android", "flutter", "ios", "python", "rust", "web")


def _load_module(name: str, path: Path) -> ModuleType:
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_resolver() -> Any:
    if str(IMPL_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(IMPL_SCRIPTS_DIR))
    return importlib.import_module("resolve_task_quality_plan")


def _load_check_task_contract() -> Any:
    if str(IMPL_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(IMPL_SCRIPTS_DIR))
    return importlib.import_module("check_task_contract")


def _load_verify_polyglot() -> Any:
    if str(QC_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(QC_SCRIPTS_DIR))
    return importlib.import_module("verify_polyglot_registry")


def _stack_validator(stack: str) -> Any:
    scripts_dir = SKILLS_DIR / f"{stack}-quality-check" / "resources" / "scripts"
    if str(QC_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(QC_SCRIPTS_DIR))
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    mod = importlib.import_module(f"validate_{stack}_quality")
    if stack == "web":
        return lambda cfg, prof: mod.validate_manifest(
            cfg, requested_profile=prof, require_watchdog_evidence=False
        )
    return getattr(mod, f"validate_{stack}_config")


def _minimal_stack_manifest(stack: str) -> dict[str, Any]:
    if stack == "web":
        return {
            "schema_version": 1,
            "capabilities": {
                "type_check": ["echo", "tc"],
                "lint": ["echo", "lint"],
                "test_unit": ["echo", "unit"],
                "test_e2e": ["echo", "e2e"],
                "style_audit": ["echo", "style"],
            },
            "profiles": {
                "pr": ["type_check", "lint", "test_unit"],
                "epic": ["type_check", "lint", "test_unit", "test_e2e", "style_audit"],
            },
        }
    return {
        "schema_version": 1,
        "capabilities": {
            "lint": ["echo", "lint"],
            "architecture": ["echo", "arch"],
            "boundaries": ["echo", "boundaries"],
            "test": ["echo", "test"],
            "style_audit": ["echo", "style"],
        },
        "profiles": {
            "pr": ["lint", "test"],
            "epic": ["lint", "architecture", "boundaries", "test", "style_audit"],
        },
    }


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _isolated_env(tmp_path: Path) -> dict[str, str]:
    env = dict(os.environ)
    fake_home = tmp_path / "_home"
    fake_xdg = tmp_path / "_xdg"
    fake_home.mkdir(parents=True, exist_ok=True)
    fake_xdg.mkdir(parents=True, exist_ok=True)
    env["HOME"] = str(fake_home)
    env["XDG_CONFIG_HOME"] = str(fake_xdg)
    env["D3NEXUS_HOST_LOAD_MAX"] = "0"
    env["D3NEXUS_HOST_MEMORY_GATE"] = "0"
    return env


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_git_repo(repo: Path, env: dict[str, str]) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main", env=env)
    _git(repo, "config", "user.email", "tpdr@example.com", env=env)
    _git(repo, "config", "user.name", "TPDR Test", env=env)


def _run_py(
    script: Path,
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _setup_prereview_python_repo(
    tmp_path: Path,
    *,
    fast_static_exit_code: int = 0,
    failing_downstream_test: bool = False,
    narrow_test_filter: str = "-k",
    include_heavy_on_fast: bool = False,
) -> tuple[Path, Path, dict[str, str]]:
    """Build an isolated git repo with valid python-quality.json and a feature branch."""
    env = _isolated_env(tmp_path)
    repo = tmp_path / "prereview_repo"
    _init_git_repo(repo, env)

    _write_text(
        repo / "scripts" / "style_audit.py",
        "from pathlib import Path\n"
        "import sys\n"
        "Path('build/style_audit.ran').parent.mkdir(parents=True, exist_ok=True)\n"
        "Path('build/style_audit.ran').write_text('ran\\n', encoding='utf-8')\n"
        f"print('style_audit exit {fast_static_exit_code}')\n"
        f"raise SystemExit({fast_static_exit_code})\n",
    )
    _write_text(
        repo / "scripts" / "arch_check.py",
        "print('arch ok')\n",
    )
    _write_text(
        repo / "src" / "__init__.py",
        "",
    )
    _write_text(
        repo / "src" / "auth" / "__init__.py",
        "",
    )
    _write_text(
        repo / "src" / "auth" / "cancel.py",
        "def can_cancel(role: str) -> bool:\n    return role == 'admin'\n",
    )
    rbac_assertion = (
        "assert can_cancel('guest') is True"
        if failing_downstream_test
        else "assert can_cancel('guest') is False"
    )
    _write_text(
        repo / "tests" / "test_cancel_rbac.py",
        "import sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))\n"
        "from auth.cancel import can_cancel\n\n\n"
        "def test_happy_admin() -> None:\n"
        "    assert can_cancel('admin') is True\n\n\n"
        "def test_rbac_denied() -> None:\n"
        f"    {rbac_assertion}\n",
    )

    if narrow_test_filter == "-k":
        test_cmd = [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-k",
            "test_happy_admin",
            "tests/test_cancel_rbac.py",
        ]
    elif narrow_test_filter == "::":
        test_cmd = [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "tests/test_cancel_rbac.py::test_happy_admin",
        ]
    else:
        test_cmd = [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "tests/test_cancel_rbac.py",
        ]

    py_manifest: dict[str, Any] = {
        "schema_version": 1,
        "run_before_review": ["style_audit"],
        "capabilities": {
            "lint": [sys.executable, "-c", "print('lint ok')"],
            "test": test_cmd,
            "architecture": [sys.executable, "scripts/arch_check.py"],
            "style_audit": [sys.executable, "scripts/style_audit.py"],
        },
        "profiles": {
            "pr": ["lint", "test"],
            "epic": ["lint", "architecture", "style_audit", "test"],
        },
    }
    if include_heavy_on_fast:
        py_manifest["heavy_capabilities"] = ["style_audit"]

    _write_json(repo / ".agents" / "quality" / "python-quality.json", py_manifest)
    registry_path = repo / ".agents" / "quality" / "check_quality.json"
    _write_json(
        registry_path,
        {
            "schema_version": 1,
            "base_ref": "main",
            "providers": [
                {
                    "id": "python-quality",
                    "skill": "d3nexus:python-quality-check",
                    "profiles": ["pr", "epic"],
                    "required": True,
                }
            ],
        },
    )

    _git(repo, "add", "-A", env=env)
    _git(repo, "commit", "-q", "-m", "initial commit", env=env)

    # Create feature branch with change to src/auth/cancel.py
    _git(repo, "checkout", "-q", "-b", "feat/cancel-rbac", env=env)
    _write_text(
        repo / "src" / "auth" / "cancel.py",
        "def can_cancel(role: str) -> bool:\n    return role in {'admin', 'owner'}\n",
    )
    _git(repo, "add", "src/auth/cancel.py", env=env)
    _git(repo, "commit", "-q", "-m", "update cancel policy", env=env)

    return repo, registry_path, env


# ---------------------------------------------------------------------------
# BDD Scenario Tests (Each [TPDR-*-04] tag appears on exactly ONE test)
# ---------------------------------------------------------------------------


def test_tpdr_hp_04_resolver_relpath_and_shift_left_guidance(tmp_path: Path) -> None:
    """[TPDR-HP-04] resolve_task_quality_plan relativizes out-of-wrapper paths and emits contract_map, pr_impact, source-audit, and security shift-left guidance."""
    env = _isolated_env(tmp_path)
    repo = tmp_path / "hp04_repo"
    _init_git_repo(repo, env)

    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "schema_version": 1,
            "standards_catalog": ".agents/quality/standards_catalog.json",
            "capabilities": {
                "format": [
                    "uv",
                    "--directory",
                    "apps/worker",
                    "run",
                    "ruff",
                    "format",
                    "--check",
                    ".",
                ],
                "lint": [
                    "uv",
                    "--directory",
                    "apps/worker",
                    "run",
                    "ruff",
                    "check",
                    ".",
                ],
                "anti_stub": [
                    "python3",
                    "{skills_dir}/quality_check/resources/scripts/anti_stub.py",
                    "--root",
                    "scripts",
                ],
                "license": [
                    "python3",
                    "scripts/check_license.py",
                    ".",
                ],
                "security": [
                    "gitleaks",
                    "detect",
                    "--source",
                    ".",
                ],
                "pr_impact": [
                    "python3",
                    "scripts/check_pr_impact.py",
                    "--base-ref",
                    "{base_ref}",
                ],
            },
            "profiles": {
                "pr": [
                    "format",
                    "lint",
                    "anti_stub",
                    "license",
                    "security",
                    "pr_impact",
                ],
                "epic": ["format", "lint", "anti_stub", "license", "security"],
            },
        },
    )
    _write_json(
        repo / ".agents" / "contract_map.json",
        {
            "schema_version": 1,
            "ack_file": ".agents/contract_sync.json",
            "domains": {
                "quality_tools": {
                    "patterns": ["scripts/quality/**"],
                    "ack_file": ".agents/contract_sync.json",
                }
            },
        },
    )
    _write_json(
        repo / ".agents" / "quality" / "standards_catalog.json",
        {
            "schema_version": 1,
            "pr_impact": {
                "lockstep_rules": [
                    {
                        "id": "quality-tool-docs",
                        "trigger": ["scripts/quality/**"],
                        "counterpart": ["docs/quality/**"],
                    }
                ]
            },
        },
    )
    _write_text(
        repo / "scripts" / "quality" / "tool.py", "def run() -> int:\n    return 0\n"
    )

    proc = _run_py(
        RESOLVER_SCRIPT,
        [
            "--repo-root",
            str(repo),
            "--files",
            "scripts/quality/tool.py",
            "--base-ref",
            "main",
        ],
        cwd=repo,
        env=env,
    )
    assert proc.returncode == 0, f"Resolver failed ({proc.returncode}): {proc.stderr}"
    out = proc.stdout

    # Out-of-wrapper relpath rewrite
    assert "../../scripts/quality/tool.py" in out
    assert (
        "uv --directory apps/worker run ruff check ../../scripts/quality/tool.py" in out
    )

    # JSON output carries structured contract_map, pr_impact, source-audit, and security items
    json_proc = _run_py(
        RESOLVER_SCRIPT,
        [
            "--repo-root",
            str(repo),
            "--files",
            "scripts/quality/tool.py",
            "--base-ref",
            "main",
            "--json",
        ],
        cwd=repo,
        env=env,
    )
    assert json_proc.returncode == 0, json_proc.stderr
    payload = json.loads(json_proc.stdout)

    assert payload["contract_map_hits"], f"Missing contract_map_hits: {payload}"
    assert payload["contract_map_hits"][0]["domain"] == "quality_tools"
    assert (
        ".agents/contract_sync.json" in payload["contract_map_hits"][0]["ack_carrier"]
    )

    assert payload["pr_impact_hits"], f"Missing pr_impact_hits: {payload}"
    assert "docs/quality/**" in payload["pr_impact_hits"][0]["missing_counterparts"]

    audit_caps = {row["capability"]: row for row in payload["audit_security_rows"]}
    assert "anti_stub" in audit_caps
    assert "license" in audit_caps
    assert "security" in audit_caps
    assert audit_caps["security"]["kind"] == "security"
    assert "--no-git" in audit_caps["security"]["command"]

    # Compact text also renders all four shift-left signals
    assert "CONTRACT-MAP:" in out
    assert "PR-IMPACT:" in out
    assert "anti_stub" in out
    assert "license" in out
    assert "security" in out


def test_tpdr_ec_04_prereview_fast_epic_static_and_downstream_tests(
    tmp_path: Path,
) -> None:
    """[TPDR-EC-04] Pre-Review Gate runs fast static epic-only capabilities by default and executes unfiltered downstream test targets for changed source files."""
    repo, registry_path, env = _setup_prereview_python_repo(
        tmp_path,
        fast_static_exit_code=0,
        failing_downstream_test=True,
        narrow_test_filter="-k",
    )

    # Confirm manifest passes validate_python_quality.py for both pr and epic
    for prof in ("pr", "epic"):
        val_proc = _run_py(
            PYTHON_VALIDATOR_SCRIPT,
            [
                str(repo / ".agents" / "quality" / "python-quality.json"),
                "--profile",
                prof,
            ],
            cwd=repo,
            env=env,
        )
        assert val_proc.returncode == 0, (
            f"validate_python_quality failed for {prof}: {val_proc.stdout}\n{val_proc.stderr}"
        )

    proc = _run_py(
        VERIFY_SCRIPT,
        [str(registry_path), "--profile", "pr", "--execute"],
        cwd=repo,
        env=env,
    )
    assert proc.returncode == 1, (
        f"Expected FAIL (exit 1), got {proc.returncode}:\n{proc.stdout}\n{proc.stderr}"
    )
    assert (repo / "build" / "style_audit.ran").is_file(), (
        "Fast static epic-only capability 'style_audit' did not execute during default --profile pr"
    )

    result = json.loads(proc.stdout)
    assert result["status"] == "FAIL"
    providers = result["aggregated"]["providers"]
    assert len(providers) == 1
    checks = {c["id"]: c for c in providers[0]["checks"]}
    assert "style_audit" in checks
    assert checks["style_audit"]["status"] == "PASS"
    assert "downstream_tests" in checks
    assert checks["downstream_tests"]["status"] == "FAIL"
    assert "tests/test_cancel_rbac.py" in checks["downstream_tests"]["summary"]
    assert any(
        "tests/test_cancel_rbac.py" in str(b.get("message", ""))
        for b in providers[0]["blockers"]
    )


def test_tpdr_st_04_contract_map_and_pr_impact_lockstep(tmp_path: Path) -> None:
    """[TPDR-ST-04] resolve_task_quality_plan surfaces contract_map.json domain hits and pr_impact lockstep counterparts for planned Allowed files."""
    env = _isolated_env(tmp_path)
    repo = tmp_path / "st04_repo"
    _init_git_repo(repo, env)

    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "schema_version": 1,
            "capabilities": {"lint": ["uv", "run", "ruff", "check", "."]},
            "profiles": {"pr": ["lint"], "epic": ["lint"]},
        },
    )
    _write_json(
        repo / ".agents" / "quality" / "rust-quality.json",
        {
            "schema_version": 1,
            "capabilities": {"clippy": ["cargo", "clippy"]},
            "profiles": {"pr": ["clippy"], "epic": ["clippy"]},
        },
    )
    _write_json(
        repo / ".agents" / "contract_map.json",
        {
            "schema_version": 1,
            "domains": {
                "public_api": {
                    "patterns": ["src/api/**"],
                    "ack_file": ".agents/contract_sync.json",
                }
            },
        },
    )
    _write_json(
        repo / ".agents" / "quality" / "standards_catalog.json",
        {
            "schema_version": 1,
            "lockstep_rules": [
                {
                    "id": "wasm-bindings-web-lockstep",
                    "trigger": ["apps/bindings-wasm/src/**"],
                    "counterpart": ["apps/web-app/src/wasm/**"],
                }
            ],
        },
    )

    resolver = _load_resolver()
    plan = resolver.resolve_quality_plan(
        repo,
        ["src/api/routes.py", "apps/bindings-wasm/src/lib.rs"],
        base_ref="main",
    )

    assert len(plan.contract_map_hits) == 1
    cm_hit = plan.contract_map_hits[0]
    assert cm_hit.domain == "public_api"
    assert cm_hit.matched_files == ("src/api/routes.py",)
    assert cm_hit.ack_carrier == ".agents/contract_sync.json"
    assert cm_hit.ack_owned is False

    assert len(plan.pr_impact_hits) == 1
    pi_hit = plan.pr_impact_hits[0]
    assert pi_hit.rule_id == "wasm-bindings-web-lockstep"
    assert pi_hit.matched_files == ("apps/bindings-wasm/src/lib.rs",)
    assert pi_hit.missing_counterparts == ("apps/web-app/src/wasm/**",)

    rendered = resolver.format_compact_plan(plan)
    assert "CONTRACT-MAP:" in rendered
    assert "public_api" in rendered
    assert "ack/waiver" in rendered
    assert "PR-IMPACT:" in rendered
    assert "apps/web-app/src/wasm/**" in rendered


def test_tpdr_ar_04_out_of_wrapper_relpath_roundtrip_and_no_escape(
    tmp_path: Path,
) -> None:
    """[TPDR-AR-04] Out-of-wrapper relpath never escapes repository root or corrupts in-wrapper targets."""
    resolver = _load_resolver()
    ctc = _load_check_task_contract()
    wrapper = "apps/align-worker"

    in_wrapper = "apps/align-worker/src/core.py"
    sibling = "scripts/quality/check.py"

    rewritten_in = resolver._rewrite_for_wrapper_dir(in_wrapper, wrapper)
    rewritten_out = resolver._rewrite_for_wrapper_dir(sibling, wrapper)

    assert rewritten_in == "src/core.py"
    assert rewritten_out == "../../scripts/quality/check.py"

    assert ctc._resolve_target_with_wrapper_dir(rewritten_in, wrapper) == in_wrapper
    assert ctc._resolve_target_with_wrapper_dir(rewritten_out, wrapper) == sibling

    # Adversarial escaping paths must never emit a path escaping repository root
    for bad in (
        "../../etc/passwd",
        "apps/align-worker/../../../etc/passwd",
        "/etc/passwd",
    ):
        rewritten_bad = resolver._rewrite_for_wrapper_dir(bad, wrapper)
        assert not rewritten_bad.startswith("../../../")


def test_tpdr_fr_04_prereview_fails_fast_on_fast_static_epic_capability(
    tmp_path: Path,
) -> None:
    """[TPDR-FR-04] Pre-Review Gate fails fast when a fast static epic-only capability fails so fixes land before Cross-Model Review."""
    repo, registry_path, env = _setup_prereview_python_repo(
        tmp_path,
        fast_static_exit_code=1,
        failing_downstream_test=False,
        narrow_test_filter="none",
    )

    proc = _run_py(
        VERIFY_SCRIPT,
        [str(registry_path), "--profile", "pr", "--execute"],
        cwd=repo,
        env=env,
    )
    assert proc.returncode == 1, (
        f"Expected exit 1, got {proc.returncode}:\n{proc.stdout}"
    )
    result = json.loads(proc.stdout)
    assert result["status"] == "FAIL"
    provider = result["aggregated"]["providers"][0]
    checks = {c["id"]: c for c in provider["checks"]}
    assert "style_audit" in checks
    assert checks["style_audit"]["status"] == "FAIL"
    assert any(b.get("capability") == "style_audit" for b in provider["blockers"])


# ---------------------------------------------------------------------------
# Additional Unit & Contract Coverage (No duplicate [TPDR-*] tags)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("stack", ALL_STACKS)
def test_run_before_review_schema_order_and_validator_enforcement(stack: str) -> None:
    """All 6 stack schemas declare top-level run_before_review after proof_keep_globs and validators enforce it."""
    schema_path = (
        SKILLS_DIR
        / f"{stack}-quality-check"
        / "resources"
        / "schemas"
        / f"{stack}-quality.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    props = schema["properties"]
    order = list(props)
    assert "run_before_review" in props
    assert order.index("run_before_review") == order.index("proof_keep_globs") + 1
    assert order.index("capability_cache") == order.index("heavy_capabilities") + 1

    validate = _stack_validator(stack)
    valid = _minimal_stack_manifest(stack)
    valid["run_before_review"] = ["style_audit"]
    res_ok = validate(valid, "pr")
    assert res_ok["status"] == "PASS", res_ok

    bad_values: tuple[Any, ...] = (
        True,
        False,
        "style_audit",
        42,
        {},
        [True],
        ["nonexistent_cap"],
        ["BAD-NAME"],
    )
    for bad_value in bad_values:
        bad_manifest = _minimal_stack_manifest(stack)
        bad_manifest["run_before_review"] = bad_value
        res_bad = validate(bad_manifest, "pr")
        assert res_bad["status"] == "BLOCKED", f"Expected BLOCKED for {bad_value!r}"
        assert any(
            f.get("code") == "invalid_run_before_review" for f in res_bad["findings"]
        ), res_bad


def test_no_fast_epic_static_opt_out_and_heavy_exclusion(tmp_path: Path) -> None:
    """--no-fast-epic-static disables fast static expansion on --plan and --execute; heavy_capabilities excludes caps."""
    repo, registry_path, env = _setup_prereview_python_repo(
        tmp_path / "opt_out",
        fast_static_exit_code=1,
        failing_downstream_test=False,
        narrow_test_filter="none",
    )

    plan_default = _run_py(
        VERIFY_SCRIPT,
        [str(registry_path), "--profile", "pr", "--plan"],
        cwd=repo,
        env=env,
    )
    assert plan_default.returncode == 0, plan_default.stdout
    default_caps = [s["capability"] for s in json.loads(plan_default.stdout)["steps"]]
    assert "style_audit" in default_caps

    plan_opt_out = _run_py(
        VERIFY_SCRIPT,
        [str(registry_path), "--profile", "pr", "--plan", "--no-fast-epic-static"],
        cwd=repo,
        env=env,
    )
    assert plan_opt_out.returncode == 0, plan_opt_out.stdout
    opt_out_caps = [s["capability"] for s in json.loads(plan_opt_out.stdout)["steps"]]
    assert "style_audit" not in opt_out_caps

    exec_opt_out = _run_py(
        VERIFY_SCRIPT,
        [str(registry_path), "--profile", "pr", "--execute", "--no-fast-epic-static"],
        cwd=repo,
        env=env,
    )
    assert exec_opt_out.returncode == 0, exec_opt_out.stdout
    assert not (repo / "build" / "style_audit.ran").exists()

    # Heavy capability exclusion prevents style_audit from running on pr even without opt-out flag
    heavy_repo, heavy_reg, heavy_env = _setup_prereview_python_repo(
        tmp_path / "heavy_excl",
        fast_static_exit_code=1,
        failing_downstream_test=False,
        narrow_test_filter="none",
        include_heavy_on_fast=True,
    )
    exec_heavy = _run_py(
        VERIFY_SCRIPT,
        [str(heavy_reg), "--profile", "pr", "--execute"],
        cwd=heavy_repo,
        env=heavy_env,
    )
    assert exec_heavy.returncode == 0, exec_heavy.stdout
    assert not (heavy_repo / "build" / "style_audit.ran").exists()


def test_web_provider_executes_fast_static_epic_capability_without_mutating_manifest(
    tmp_path: Path,
) -> None:
    """_execute_web_provider shallow-copies manifest with expanded pr profile for run_before_review/FAST_STATIC."""
    env = _isolated_env(tmp_path)
    repo = tmp_path / "web_prereview_repo"
    _init_git_repo(repo, env)

    _write_text(
        repo / "scripts" / "ui_audit.py",
        "from pathlib import Path\n"
        "Path('build/ui_audit.ran').parent.mkdir(parents=True, exist_ok=True)\n"
        "Path('build/ui_audit.ran').write_text('ran\\n', encoding='utf-8')\n"
        "print('ui_audit ok')\n",
    )
    _write_json(
        repo / ".agents" / "quality" / "web-quality.json",
        {
            "schema_version": 1,
            "capabilities": {
                "type_check": [sys.executable, "-c", "print('tc ok')"],
                "lint": [sys.executable, "-c", "print('lint ok')"],
                "test_unit": [sys.executable, "-c", "print('unit ok')"],
                "test_e2e": [sys.executable, "-c", "raise SystemExit(99)"],
                "ui_audit": [sys.executable, "scripts/ui_audit.py"],
            },
            "profiles": {
                "pr": ["type_check", "lint", "test_unit"],
                "epic": ["type_check", "lint", "test_unit", "test_e2e", "ui_audit"],
            },
        },
    )
    registry_path = repo / ".agents" / "quality" / "check_quality.json"
    _write_json(
        registry_path,
        {
            "schema_version": 1,
            "base_ref": "main",
            "providers": [
                {
                    "id": "web-quality",
                    "skill": "d3nexus:web-quality-check",
                    "profiles": ["pr", "epic"],
                    "required": True,
                }
            ],
        },
    )
    _git(repo, "add", "-A", env=env)
    _git(repo, "commit", "-q", "-m", "init web repo", env=env)

    proc = _run_py(
        VERIFY_SCRIPT,
        [str(registry_path), "--profile", "pr", "--execute"],
        cwd=repo,
        env=env,
    )
    assert proc.returncode == 0, f"Web pr run failed:\n{proc.stdout}\n{proc.stderr}"
    assert (repo / "build" / "ui_audit.ran").is_file()
    res = json.loads(proc.stdout)
    check_ids = [c["id"] for c in res["aggregated"]["providers"][0]["checks"]]
    assert "ui_audit" in check_ids
    assert "test_e2e" not in check_ids


def test_downstream_test_discovery_and_filtered_vs_unfiltered_detection(
    tmp_path: Path,
) -> None:
    """discover_downstream_test_targets finds AST-imported and stem-matched tests and skips covered targets."""
    vpr = _load_verify_polyglot()
    repo = tmp_path / "discover_repo"
    _write_text(
        repo / "src" / "auth" / "cancel.py",
        "def can_cancel() -> bool:\n    return True\n",
    )
    _write_text(
        repo / "tests" / "test_cancel_rbac.py",
        "def test_ok() -> None:\n    assert True\n",
    )
    _write_text(
        repo / "tests" / "test_billing_flow.py",
        "from auth.cancel import can_cancel\n\ndef test_bill() -> None:\n    assert can_cancel()\n",
    )
    _write_text(
        repo / "tests" / "test_unrelated.py",
        "def test_other() -> None:\n    assert True\n",
    )

    discovered = vpr.discover_downstream_test_targets(repo, ["src/auth/cancel.py"])
    assert discovered == ["tests/test_billing_flow.py", "tests/test_cancel_rbac.py"]
    assert vpr.discover_downstream_test_targets(repo, ["README.md"]) == []

    # Verify :: filter also triggers synthetic downstream_tests run
    repo_colon, reg_colon, env_colon = _setup_prereview_python_repo(
        tmp_path / "colon_filter",
        fast_static_exit_code=0,
        failing_downstream_test=True,
        narrow_test_filter="::",
    )
    proc_colon = _run_py(
        VERIFY_SCRIPT,
        [str(reg_colon), "--profile", "pr", "--execute"],
        cwd=repo_colon,
        env=env_colon,
    )
    assert proc_colon.returncode == 1, proc_colon.stdout
    checks_colon = {
        c["id"]: c
        for c in json.loads(proc_colon.stdout)["aggregated"]["providers"][0]["checks"]
    }
    assert "downstream_tests" in checks_colon
    assert checks_colon["downstream_tests"]["status"] == "FAIL"

    # Verify unfiltered pytest covering the target does NOT duplicate a synthetic downstream_tests step
    repo_unfiltered, reg_unfiltered, env_unfiltered = _setup_prereview_python_repo(
        tmp_path / "unfiltered",
        fast_static_exit_code=0,
        failing_downstream_test=False,
        narrow_test_filter="none",
    )
    proc_unfiltered = _run_py(
        VERIFY_SCRIPT,
        [str(reg_unfiltered), "--profile", "pr", "--execute"],
        cwd=repo_unfiltered,
        env=env_unfiltered,
    )
    assert proc_unfiltered.returncode == 0, proc_unfiltered.stdout
    check_ids_unfiltered = [
        c["id"]
        for c in json.loads(proc_unfiltered.stdout)["aggregated"]["providers"][0][
            "checks"
        ]
    ]
    assert "downstream_tests" not in check_ids_unfiltered


def test_source_audit_root_filtering_and_security_no_history(tmp_path: Path) -> None:
    """Source audits only emit when Allowed files intersect scanned roots; security strips history flags."""
    resolver = _load_resolver()
    repo = tmp_path / "audit_scope_repo"
    _write_json(
        repo / ".agents" / "quality" / "python-quality.json",
        {
            "schema_version": 1,
            "capabilities": {
                "lint": ["uv", "run", "ruff", "check", "."],
                "anti_stub": ["python3", "scripts/anti_stub.py", "--root", "apps/api"],
                "pr_diff_audit": [
                    "python3",
                    "{skills_dir}/quality_check/resources/scripts/pr_diff_audit.py",
                    "--base-ref",
                    "{base_ref}",
                ],
                "security": [
                    "python3",
                    "scripts/scan_secrets.py",
                    "--history",
                    ".",
                ],
            },
            "profiles": {
                "pr": ["lint", "anti_stub", "pr_diff_audit", "security"],
                "epic": ["lint", "anti_stub", "security"],
            },
        },
    )

    plan_outside = resolver.resolve_quality_plan(
        repo, ["scripts/helper.py"], base_ref="main"
    )
    caps_outside = {r.capability: r for r in plan_outside.audit_security_rows}
    assert "anti_stub" not in caps_outside
    assert "pr_diff_audit" in caps_outside
    assert "security" in caps_outside
    assert "--history" not in caps_outside["security"].command
    assert "scripts/helper.py" in caps_outside["security"].command

    plan_inside = resolver.resolve_quality_plan(
        repo, ["apps/api/handler.py"], base_ref="main"
    )
    caps_inside = {r.capability: r for r in plan_inside.audit_security_rows}
    assert "anti_stub" in caps_inside
    assert caps_inside["anti_stub"].scanned_files == ("apps/api/handler.py",)


def test_contract_map_respects_domain_excludes_and_top_level_waivers(
    tmp_path: Path,
) -> None:
    """_resolve_contract_map_hits enforces domain exclude patterns and domain-scoped top-level waivers."""
    resolver = _load_resolver()
    repo = tmp_path / "contract_map_excl_waiver"
    _write_json(
        repo / ".agents" / "contract_map.json",
        {
            "schema_version": 1,
            "base_ref": "main",
            "domains": {
                "api_wire": {
                    "paths": ["src/api/**"],
                    "exclude": ["src/api/internal/**", "src/api/**/*_test.py"],
                },
                "billing_wire": {
                    "paths": ["src/billing/**"],
                },
            },
            "waivers": [
                {
                    "id": "W-API-01",
                    "domain": "api_wire",
                    "paths": ["src/api/legacy.py", "src/api/shims/**"],
                    "reason": "Legacy shim exempt from wire contract ack",
                    "gap": None,
                },
                {
                    "id": "W-WRONG-DOMAIN",
                    "domain": "billing_wire",
                    "paths": ["src/api/routes.py"],
                    "reason": "Waiver for billing_wire must not suppress api_wire",
                    "gap": None,
                },
            ],
        },
    )

    # Excluded paths produce no contract_map hit.
    assert (
        resolver._resolve_contract_map_hits(
            repo,
            ["src/api/internal/helper.py", "src/api/v1/routes_test.py"],
        )
        == ()
    )

    # Waived paths matching the same domain produce no contract_map hit.
    assert (
        resolver._resolve_contract_map_hits(
            repo,
            ["src/api/legacy.py", "src/api/shims/compat.py"],
        )
        == ()
    )

    # Mixed excluded, waived, and unwaived files report ONLY the unwaived non-excluded file;
    # a waiver targeting another domain (`billing_wire`) does not suppress `api_wire`.
    hits = resolver._resolve_contract_map_hits(
        repo,
        [
            "src/api/internal/helper.py",
            "src/api/legacy.py",
            "src/api/routes.py",
        ],
    )
    assert len(hits) == 1
    assert hits[0].domain == "api_wire"
    assert hits[0].matched_files == ("src/api/routes.py",)


def test_contract_map_waivers_ignore_baseline_committed_and_invalid_gap_waivers(
    tmp_path: Path,
) -> None:
    """_resolve_contract_map_hits honours only waivers absent from merge-base and with null or active gap."""
    resolver = _load_resolver()
    env = _isolated_env(tmp_path)
    repo = tmp_path / "contract_map_waiver_base"
    _init_git_repo(repo, env)

    _write_text(
        repo / "shared-contracts" / "api_wire" / "gaps_and_rfcs.md",
        "# Gaps and RFCs\n\n"
        "| ID | Title | Owner | Status | Target | Breaking |\n"
        "|---|---|---|---|---|---|\n"
        "| GAP-01 | Pending wire gap | Hub | Actionable Pending | 1.0 | No |\n"
        "| GAP-02 | Active wire gap | Hub | Accepted | 1.0 | No |\n"
        "| GAP-03 | Rejected wire gap | Hub | Rejected | 1.0 | No |\n",
    )
    base_map: dict[str, Any] = {
        "schema_version": 1,
        "base_ref": "main",
        "domains": {
            "api_wire": {"paths": ["src/api/**"]},
        },
        "waivers": [
            {
                "id": "W-BASE-OLD",
                "domain": "api_wire",
                "paths": ["src/api/old.py"],
                "reason": "Old waiver already committed at base",
                "gap": None,
            }
        ],
    }
    _write_json(repo / ".agents" / "contract_map.json", base_map)
    _git(repo, "add", "-A", env=env)
    _git(
        repo,
        "commit",
        "-q",
        "-m",
        "Commit baseline contract_map with W-BASE-OLD",
        env=env,
    )

    # Even while HEAD == main, a waiver committed at base must NOT suppress the hit.
    hits_on_base = resolver._resolve_contract_map_hits(repo, ["src/api/old.py"])
    assert len(hits_on_base) == 1
    assert hits_on_base[0].matched_files == ("src/api/old.py",)

    # Branch off main and add new waivers with null, active, inactive, and missing gaps,
    # plus a mutated copy of W-BASE-OLD.
    _git(repo, "checkout", "-q", "-b", "feat/waiver-parity", env=env)
    branch_map = dict(base_map)
    branch_map["waivers"] = [
        {
            "id": "W-BASE-OLD",
            "domain": "api_wire",
            "paths": ["src/api/old.py", "src/api/mutated.py"],
            "reason": "Mutated historical waiver must still be ignored",
            "gap": None,
        },
        {
            "id": "W-NEW-NULL",
            "domain": "api_wire",
            "paths": ["src/api/null_ok.py"],
            "reason": "New waiver with null gap",
            "gap": None,
        },
        {
            "id": "W-NEW-PENDING",
            "domain": "api_wire",
            "paths": ["src/api/pending_ok.py"],
            "reason": "New waiver with ACTIONABLE_PENDING gap",
            "gap": "GAP-01",
        },
        {
            "id": "W-NEW-ACTIVE",
            "domain": "api_wire",
            "paths": ["src/api/active_ok.py"],
            "reason": "New waiver with ACKNOWLEDGED_ACTIVE gap",
            "gap": "GAP-02",
        },
        {
            "id": "W-NEW-INACTIVE",
            "domain": "api_wire",
            "paths": ["src/api/inactive_fail.py"],
            "reason": "New waiver citing INACTIVE gap",
            "gap": "GAP-03",
        },
        {
            "id": "W-NEW-MISSING",
            "domain": "api_wire",
            "paths": ["src/api/missing_fail.py"],
            "reason": "New waiver citing non-existent gap",
            "gap": "GAP-999",
        },
    ]
    _write_json(repo / ".agents" / "contract_map.json", branch_map)
    _git(repo, "add", ".agents/contract_map.json", env=env)
    _git(repo, "commit", "-q", "-m", "Add post-base waivers", env=env)

    hits_branch = resolver._resolve_contract_map_hits(
        repo,
        [
            "src/api/old.py",
            "src/api/mutated.py",
            "src/api/null_ok.py",
            "src/api/pending_ok.py",
            "src/api/active_ok.py",
            "src/api/inactive_fail.py",
            "src/api/missing_fail.py",
        ],
    )
    assert len(hits_branch) == 1
    assert hits_branch[0].domain == "api_wire"
    assert hits_branch[0].matched_files == (
        "src/api/old.py",
        "src/api/mutated.py",
        "src/api/inactive_fail.py",
        "src/api/missing_fail.py",
    )


def test_contract_map_waivers_fail_closed_on_unresolvable_base_ref(
    tmp_path: Path,
) -> None:
    """Inside a git repo an unresolvable `base_ref` raises like canonical BLOCKED instead of honouring waivers."""
    resolver = _load_resolver()
    env = _isolated_env(tmp_path)
    repo = tmp_path / "contract_map_waiver_bad_base"
    _init_git_repo(repo, env)
    contract_map: dict[str, Any] = {
        "schema_version": 1,
        "base_ref": "no-such-base-ref",
        "domains": {"api_wire": {"paths": ["src/api/**"]}},
        "waivers": [
            {
                "id": "W-LEGACY",
                "domain": "api_wire",
                "paths": ["src/api/legacy.py"],
                "reason": "Waiver whose baseline cannot be resolved",
                "gap": None,
            }
        ],
    }
    _write_json(repo / ".agents" / "contract_map.json", contract_map)
    _git(repo, "add", "-A", env=env)
    _git(repo, "commit", "-q", "-m", "Commit contract_map with W-LEGACY", env=env)

    with pytest.raises(resolver.QualityPlanError, match="no-such-base-ref"):
        resolver._resolve_contract_map_hits(repo, ["src/api/legacy.py"])

    # Control: with a resolvable base_ref the baseline-committed waiver is ignored, not honoured.
    contract_map["base_ref"] = "main"
    _write_json(repo / ".agents" / "contract_map.json", contract_map)
    hits = resolver._resolve_contract_map_hits(repo, ["src/api/legacy.py"])
    assert [hit.matched_files for hit in hits] == [("src/api/legacy.py",)]


def test_contract_map_excludes_and_waivers_use_canonical_compile_glob_semantics(
    tmp_path: Path,
) -> None:
    """Exclude and waiver entries match using sync_contracts.compile_glob (bare dir, dir/, [...] do not over-match)."""
    resolver = _load_resolver()
    sync_mod = _load_module(
        "test_sync_contracts_ref",
        SKILLS_DIR
        / "sync-shared-contracts"
        / "resources"
        / "scripts"
        / "sync_contracts.py",
    )
    repo = tmp_path / "contract_map_glob_symmetry"
    _write_json(
        repo / ".agents" / "contract_map.json",
        {
            "schema_version": 1,
            "base_ref": "main",
            "domains": {
                "api_wire": {
                    "paths": ["src/api/**"],
                    "exclude": ["src/api", "src/api/", "src/api/[a-z].py"],
                },
                "waived_wire": {
                    "paths": ["src/waived/**"],
                },
            },
            "waivers": [
                {
                    "id": "W-BARE-DIR",
                    "domain": "waived_wire",
                    "paths": ["src/waived", "src/waived/", "src/waived/[a-z].py"],
                    "reason": "Non-glob bare dir and bracket patterns must match compile_glob strictly",
                    "gap": None,
                }
            ],
        },
    )

    # Confirm canonical compile_glob rejects bare dir, trailing-slash dir, and [...] for child paths.
    for pat in ("src/api", "src/api/", "src/api/[a-z].py"):
        assert sync_mod.compile_glob(pat).search("src/api/x.py") is None
    assert sync_mod.compile_glob("src/api").search("src/api") is not None

    hits = resolver._resolve_contract_map_hits(
        repo,
        ["src/api", "src/api/x.py", "src/waived", "src/waived/x.py"],
    )
    hits_by_domain = {hit.domain: hit.matched_files for hit in hits}
    assert hits_by_domain == {
        "api_wire": ("src/api/x.py",),
        "waived_wire": ("src/waived/x.py",),
    }
