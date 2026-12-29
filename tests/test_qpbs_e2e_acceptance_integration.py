"""Tier C end-to-end acceptance integration tests for Batch 2B (Task 05).

Covers: QPBS-HP-05, QPBS-EC-05, QPBS-ST-05, QPBS-AR-05, QPBS-FR-05.
"""

from __future__ import annotations

import ast
import fnmatch
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
SKILLS_DIR = REPO_ROOT / "skills"

PLAYWRIGHT_HARNESS_SCRIPT = (
    SKILLS_DIR
    / "web-quality-check"
    / "resources"
    / "scripts"
    / "run_playwright_harness.py"
)
PROVIDER_COMMON_SCRIPT = (
    SKILLS_DIR
    / "quality_check"
    / "resources"
    / "scripts"
    / "_provider_manifest_common.py"
)
SCAFFOLDER_SCRIPT = (
    SKILLS_DIR
    / "setup_quality_check"
    / "resources"
    / "scripts"
    / "scaffold_quality_manifest.py"
)
SYNC_CONTRACTS_SCRIPT = (
    SKILLS_DIR / "sync-shared-contracts" / "resources" / "scripts" / "sync_contracts.py"
)
INTEGRATE_SCRIPT = (
    SKILLS_DIR
    / "finishing-a-development-branch"
    / "resources"
    / "scripts"
    / "integrate_branch.py"
)
SYNC_TASK_STATUS_SCRIPT = (
    SKILLS_DIR / "dev-implementation" / "resources" / "scripts" / "sync_task_status.py"
)
SDD_WORKSPACE_SCRIPT = (
    SKILLS_DIR / "subagent-driven-development" / "scripts" / "sdd-workspace"
)
CHECK_DOCUMENT_SCRIPT = (
    SKILLS_DIR / "doc_quality_check" / "resources" / "scripts" / "check_document.py"
)
BOOKKEEPING_PATHS_SCRIPT = REPO_ROOT / "scripts" / "_bookkeeping_paths.py"

EPIC_SLUG = "quality_providers_bootstrap_and_stage4_integration"
EPIC_BRANCH_PREFIX = f"epic/{EPIC_SLUG}"
EPIC_COMMIT_PREFIX = f"[{EPIC_SLUG.upper()}] "

STATE_SNAPSHOT_EXCLUDES: tuple[str, ...] = (
    "quality_active.json",
    ".quality_active.lock",
    "*.lock",
    "*.tmp",
    ".tmp-*",
)

EXPECTED_SECTION_58_SUITES: tuple[tuple[str, str, str, int, bool], ...] = (
    (
        "58",
        "pytest",
        "tests/test_qpbs_web_harness_and_ui_audit_integration.py",
        20,
        False,
    ),
    (
        "58",
        "pytest",
        "tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py",
        20,
        False,
    ),
    (
        "58",
        "pytest",
        "tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py",
        25,
        False,
    ),
    (
        "58",
        "pytest",
        "tests/test_qpbs_stage4_conflicts_and_sdd_integration.py",
        25,
        False,
    ),
    (
        "58",
        "pytest",
        "tests/test_qpbs_e2e_acceptance_integration.py",
        20,
        True,
    ),
)

BATCH_2B_MODIFIED_SKILL_DOCS: tuple[str, ...] = (
    "skills/sync-shared-contracts/SKILL.md",
    "skills/subagent-driven-development/SKILL.md",
)

BATCH_2B_ALL_MODIFIED_DOCS: tuple[str, ...] = (
    *BATCH_2B_MODIFIED_SKILL_DOCS,
    "skills/finishing-a-development-branch/SKILL.md",
    "skills/quality_check/references/provider-registry-contract.md",
)

BATCH_2B_SHIPPED_FILES: frozenset[str] = frozenset(
    {
        "scripts/_worktree_storage.py",
        "scripts/verify.sh",
        "skills/android-quality-check/resources/scripts/validate_android_quality.py",
        "skills/dev-implementation/resources/scripts/bootstrap_worktree.sh",
        "skills/dev-implementation/resources/scripts/sync_task_status.py",
        "skills/finishing-a-development-branch/SKILL.md",
        "skills/finishing-a-development-branch/resources/scripts/integrate_branch.py",
        "skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py",
        "skills/ios-quality-check/resources/scripts/validate_ios_quality.py",
        "skills/quality_check/references/provider-registry-contract.md",
        "skills/quality_check/resources/scripts/_provider_manifest_common.py",
        "skills/quality_check/resources/scripts/test_validate_quality_contract.py",
        "skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py",
        "skills/subagent-driven-development/SKILL.md",
        "skills/subagent-driven-development/scripts/sdd-workspace",
        "skills/sync-shared-contracts/SKILL.md",
        "skills/sync-shared-contracts/resources/scripts/sync_contracts.py",
        "skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py",
        "skills/web-quality-check/resources/scripts/run_playwright_harness.py",
        "tests/test_qpbs_web_harness_and_ui_audit_integration.py",
        "tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py",
        "tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py",
        "tests/test_qpbs_stage4_conflicts_and_sdd_integration.py",
        "tests/test_qpbs_e2e_acceptance_integration.py",
    }
)

BATCH_2B_OWNED_FILES: frozenset[str] = BATCH_2B_SHIPPED_FILES | frozenset(
    {
        "docs/superpowers/specs/2026-12-21-quality-providers-bootstrap-and-stage4-integration-design.md",
    }
)

SIBLING_OWNED_FORBIDDEN_FILES: frozenset[str] = frozenset(
    {
        "verify_polyglot_registry.py",
        "package_epic.py",
        "scripts/dev_config.py",
        "dev_config.py",
        "scripts/resume_context.py",
        "resume_context.py",
        "check_epic_readiness.py",
        "check_task_contract.py",
        "task_contract.py",
        "manage_worker_pool.py",
    }
)

_MOD_CACHE: dict[str, Any] = {}


def _load_script_module(alias: str, path: Path) -> Any:
    """Load a kit Python script from this checkout under a private alias."""
    cached = _MOD_CACHE.get(alias)
    if cached is not None:
        return cached
    parent_dir = str(path.parent)
    if parent_dir not in sys.path:
        sys.path.insert(0, parent_dir)
    spec = importlib.util.spec_from_file_location(alias, str(path))
    assert spec is not None and spec.loader is not None, f"Cannot load {path}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(alias, None)
        raise
    _MOD_CACHE[alias] = mod
    return mod


def _snapshot_devtool_state(repo_root: Path) -> dict[str, bytes]:
    """Snapshot checkout .devtool/state/ excluding volatile sentinels and locks."""
    state_dir = repo_root / ".devtool" / "state"
    if not state_dir.is_dir():
        return {}
    snap: dict[str, bytes] = {}
    for entry in sorted(state_dir.rglob("*")):
        if not entry.is_file():
            continue
        if any(fnmatch.fnmatch(entry.name, pat) for pat in STATE_SNAPSHOT_EXCLUDES):
            continue
        rel = entry.relative_to(state_dir).as_posix()
        try:
            snap[rel] = entry.read_bytes()
        except OSError:
            continue
    return snap


def _isolated_git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build a hermetic environment isolated from outer GIT_* and SDD_WORKSPACE vars."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.pop("SDD_WORKSPACE", None)
    env.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "QPBS E2E Tester",
            "GIT_AUTHOR_EMAIL": "qpbs-e2e@example.invalid",
            "GIT_COMMITTER_NAME": "QPBS E2E Tester",
            "GIT_COMMITTER_EMAIL": "qpbs-e2e@example.invalid",
        }
    )
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, *args: str) -> str:
    """Execute git inside an isolated temporary repository."""
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed in {repo}: {proc.stderr}"
    return proc.stdout.strip()


def _commit_file(repo: Path, rel_path: str, content: str, message: str) -> str:
    """Write a file inside a temporary git repo, commit it, and return HEAD SHA."""
    target = repo / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    _git(repo, "add", rel_path)
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _write_text(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _section_sort_key(section: str) -> tuple[int, str]:
    """Parse leading decimal digits and optional suffix from a verify.sh section label."""
    match = re.match(r"^(\d+)(.*)$", section.strip())
    assert match is not None, f"Unexpected verify.sh section label: {section!r}"
    return (int(match.group(1)), match.group(2))


def _parse_verify_sh_suites(verify_sh: Path) -> list[tuple[str, str, str, int, bool]]:
    """Parse the SUITES literal from scripts/verify.sh via AST."""
    text = verify_sh.read_text(encoding="utf-8")
    match = re.search(
        r"^SUITES\s*=\s*\[\n(.*?)\n\]$", text, flags=re.MULTILINE | re.DOTALL
    )
    assert match is not None, (
        "Could not locate SUITES = [...] list in scripts/verify.sh"
    )
    parsed = ast.literal_eval("[\n" + match.group(1) + "\n]")
    assert isinstance(parsed, list)
    result: list[tuple[str, str, str, int, bool]] = []
    for entry in parsed:
        assert isinstance(entry, tuple) and len(entry) == 5, (
            f"Unexpected SUITES entry: {entry!r}"
        )
        sec, mode, rel_path, prio, smoke = entry
        result.append((str(sec), str(mode), str(rel_path), int(prio), bool(smoke)))
    return result


def _setup_satellite_workspace(tmp_path: Path, rfc_ids: tuple[str, ...]) -> Path:
    """Create an isolated Hub + symlinked Satellite workspace with the given RFC IDs."""
    hub_dir = tmp_path / "hub"
    domain = "nexus"
    hub_domain = hub_dir / "shared-contracts" / domain
    _write_text(
        hub_domain / "api_contract.md",
        f"# API Contract: {domain}\n\n"
        f"- **Domain**: `{domain}`\n"
        "- **Version**: `1.0.0`\n\n"
        "## 2. Authentication and Headers\n"
        "| Header | Type | Required | Description |\n"
        "|---|---|---|---|\n"
        "| Authorization | String | Yes | Bearer token |\n\n"
        "## 3. Endpoints Matrix\n"
        "| Method | Endpoint | Auth | Purpose |\n"
        "|---|---|---|---|\n"
        f"| GET | /api/v1/{domain}/health | Public | Health check |\n\n"
        "## 4. Payload Schemas\n"
        '```json\n{"status": "ok"}\n```\n',
    )
    _write_text(
        hub_domain / "architecture_and_flow.md",
        f"# Architecture and Flow: {domain}\n\n"
        "## 2. Pipeline Steps\n"
        "1. **Receive**: Accept request.\n",
    )
    rfc_rows = "".join(
        f"| {rfc_id} | Feature {rfc_id} | Hub | Open | 1.1.0 | No |\n"
        for rfc_id in rfc_ids
    )
    _write_text(
        hub_domain / "gaps_and_rfcs.md",
        f"# Gaps and RFCs Ledger: {domain}\n\n"
        "## 2. Active RFC Ledger\n"
        "| RFC ID | Title | Proposing Repo | Status | Target Release | Breaking? |\n"
        "|---|---|---|---|---|---|\n"
        f"{rfc_rows}",
    )
    _git(hub_dir, "init", "-q", "-b", "main")
    _git(hub_dir, "add", "-A")
    _git(hub_dir, "commit", "-q", "-m", "Init hub contracts")

    sat_dir = tmp_path / "satellite"
    sat_dir.mkdir(parents=True, exist_ok=True)
    _git(sat_dir, "init", "-q", "-b", "main")
    os.symlink(os.path.relpath(hub_domain, sat_dir), sat_dir / "shared-contracts")
    return sat_dir


def _run_integrate(cwd: Path, *args: str) -> tuple[int, dict[str, Any] | None, str]:
    proc = subprocess.run(
        [sys.executable, str(INTEGRATE_SCRIPT), *args, "--format", "json"],
        cwd=cwd,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    payload = json.loads(proc.stdout) if proc.stdout.strip() else None
    return proc.returncode, payload, proc.stderr


def _run_sdd_workspace(
    cwd: Path, plan_arg: str, *, extra_env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SDD_WORKSPACE_SCRIPT), plan_arg],
        cwd=cwd,
        env=_isolated_git_env(extra_env),
        capture_output=True,
        text=True,
        check=False,
    )


def _write_task(
    repo: Path,
    epic_dir: str,
    task_id: str,
    *,
    epic_slug: str,
    status: str,
    allowed_files: list[str],
    extra_body: str = "",
) -> None:
    ep_path = repo / ".devtool" / "epic" / epic_dir
    ep_path.mkdir(parents=True, exist_ok=True)
    allowed_lines = "\n".join(f"- `{pat}`" for pat in allowed_files)
    content = (
        f'---\nid: "{task_id}"\nstatus: "{status}"\nepic: "{epic_slug}"\n---\n\n'
        f"# {task_id}\n\n"
        f"{extra_body}\n\n"
        f"## Files\n\nAllowed files:\n{allowed_lines}\n"
    )
    (ep_path / f"{task_id}.md").write_text(content, encoding="utf-8")
    feat_dir = (
        repo / ".devtool" / "features" / "done"
        if status == "done"
        else repo / ".devtool" / "features"
    )
    feat_dir.mkdir(parents=True, exist_ok=True)
    (feat_dir / f"{task_id}.md").write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# QPBS-HP-05 (V1 RED target): Section 58 registration + static checks + E2E
# ---------------------------------------------------------------------------


def test_qpbs_hp_05_verify_section58_and_e2e_acceptance(tmp_path: Path) -> None:
    """Scenario: [QPBS-HP-05] [Tier C - Integration] End-to-end Batch 2B acceptance verifies Section 58 registration in scripts/verify.sh, static kit checks, and cross-subsystem provider/bootstrap/Stage 4 flows."""
    pre_state = _snapshot_devtool_state(REPO_ROOT)

    # 1. Audit Section "58" registration in live scripts/verify.sh
    suites = _parse_verify_sh_suites(VERIFY_SH)
    suite_paths = [entry[2] for entry in suites]
    duplicates = sorted({p for p in suite_paths if suite_paths.count(p) > 1})
    assert duplicates == [], f"Duplicate SUITES entries in verify.sh: {duplicates}"

    sec58_indices = [idx for idx, entry in enumerate(suites) if entry[0] == "58"]
    assert sec58_indices, (
        "Section '58' is not registered in scripts/verify.sh SUITES list"
    )
    start = sec58_indices[0]
    end = start + len(EXPECTED_SECTION_58_SUITES)
    before, block, after = suites[:start], suites[start:end], suites[end:]

    assert all(entry[0] != "58" for entry in before + after), (
        "Section '58' entries must form one contiguous block in scripts/verify.sh"
    )
    assert all(_section_sort_key(entry[0]) < (58, "") for entry in before), (
        "Section '58' must follow all earlier sections in scripts/verify.sh"
    )
    assert all(_section_sort_key(entry[0]) > (58, "") for entry in after), (
        "Section '58' must precede any later sections in scripts/verify.sh"
    )
    assert block == list(EXPECTED_SECTION_58_SUITES), (
        f"Section '58' entries mismatch.\n"
        f"Expected: {list(EXPECTED_SECTION_58_SUITES)}\n"
        f"Actual:   {block}"
    )

    e2e_entries = [
        entry
        for entry in block
        if entry[2] == "tests/test_qpbs_e2e_acceptance_integration.py"
    ]
    assert len(e2e_entries) == 1 and e2e_entries[0][4] is True

    for _sec, _mode, rel_path, _prio, _smoke in block:
        assert (REPO_ROOT / rel_path).is_file(), (
            f"Registered Section 58 suite missing on disk: {rel_path}"
        )

    bash_check = subprocess.run(
        ["bash", "-n", str(VERIFY_SH)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert bash_check.returncode == 0, bash_check.stdout + bash_check.stderr

    # 2. Run static kit checks
    static_env = os.environ.copy()
    static_env["VERIFY_SH_ACTIVE"] = "1"
    static_proc = subprocess.run(
        ["bash", str(VERIFY_SH), "--static-only", "--quiet"],
        cwd=REPO_ROOT,
        env=static_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert static_proc.returncode == 0, static_proc.stdout + static_proc.stderr
    assert "PASS — safe to publish" in static_proc.stdout

    # 3. Cross-subsystem workflow on isolated tmp_path fixtures
    pw_harness = _load_script_module(
        "qpbs_e2e_run_playwright_harness", PLAYWRIGHT_HARNESS_SCRIPT
    )
    pmc = _load_script_module("qpbs_e2e_provider_common", PROVIDER_COMMON_SCRIPT)
    scaffolder = _load_script_module("qpbs_e2e_scaffolder", SCAFFOLDER_SCRIPT)

    # 3a. Playwright harness dashed-flag forwarding via argparse.REMAINDER
    web_dir = tmp_path / "web_app"
    web_dir.mkdir(parents=True)
    captured_args = web_dir / "captured_args.json"
    stub_py = (
        "import json, pathlib, sys; "
        "pathlib.Path(sys.argv[1]).write_text(json.dumps(sys.argv[2:]), encoding='utf-8')"
    )
    pw_rc = pw_harness.main(
        [
            "--cwd",
            str(web_dir),
            "--test-cmd",
            sys.executable,
            "-c",
            stub_py,
            str(captured_args),
            "--no-install",
            "--project",
            "chromium",
        ]
    )
    assert pw_rc == 0
    assert json.loads(captured_args.read_text(encoding="utf-8")) == [
        "--no-install",
        "--project",
        "chromium",
    ]

    # 3b. Mobile pool_mounts validation & scaffolder parity
    assert (
        pmc.validate_pool_mounts(
            [
                {"path": ".gradle", "mode": "cow_copy"},
                {"path": ".build", "mode": "cow_copy"},
                {"path": "ArchTests/.build", "mode": "cow_copy", "optional": True},
                {"path": ".dart_tool", "mode": "cow_copy"},
                {"path": "target", "mode": "cow_copy"},
                {"path": "Pods", "mode": "symlink"},
            ]
        )
        == []
    )
    bad_mounts = pmc.validate_pool_mounts(
        [
            {"path": ".gradle", "mode": "symlink"},
            {"path": "ArchTests/.build", "mode": "symlink"},
        ]
    )
    assert len(bad_mounts) == 2
    assert all(f["code"] == "forbidden_symlink_pool_mount" for f in bad_mounts)

    ios_repo = tmp_path / "ios_e2e"
    ios_repo.mkdir()
    _write_text(ios_repo / "Package.swift", "// swift-tools-version:5.9\n")
    (ios_repo / "ArchTests").mkdir()
    scaffolder.scaffold_quality_manifests(ios_repo)
    ios_registry = json.loads(
        (ios_repo / ".agents" / "quality" / "check_quality.json").read_text(
            encoding="utf-8"
        )
    )
    ios_manifest = json.loads(
        (ios_repo / ".agents" / "quality" / "ios-quality.json").read_text(
            encoding="utf-8"
        )
    )
    assert ios_manifest.get("heavy_capabilities")
    assert {
        "path": "ArchTests/.build",
        "mode": "cow_copy",
        "optional": True,
    } in ios_registry["pool_mounts"]

    # 3c. sync_contracts multi-value --rfc CLI flow
    sat_dir = _setup_satellite_workspace(tmp_path / "contracts", ("RFC-001", "RFC-002"))
    ack_proc = subprocess.run(
        [
            sys.executable,
            str(SYNC_CONTRACTS_SCRIPT),
            "ack",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--allow-on-base",
            "--rfc",
            "RFC-001",
            "RFC-002",
        ],
        cwd=sat_dir,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert ack_proc.returncode == 0, ack_proc.stdout + ack_proc.stderr

    chk_proc = subprocess.run(
        [
            sys.executable,
            str(SYNC_CONTRACTS_SCRIPT),
            "check",
            "--repo-root",
            str(sat_dir),
            "--domain",
            "nexus",
            "--rfc",
            "RFC-001",
            "RFC-002",
            "--strict",
            "--json",
        ],
        cwd=sat_dir,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert chk_proc.returncode == 0, chk_proc.stdout + chk_proc.stderr
    watermark = json.loads(
        (sat_dir / ".agents" / "contract_sync.json").read_text(encoding="utf-8")
    )
    assert sorted(watermark["domains"]["nexus"]["acknowledged_rfcs"]) == [
        "RFC-001",
        "RFC-002",
    ]

    # 3d. integrate_branch --strategy merge + verify-tier + land + sdd-workspace anchoring
    main_repo = tmp_path / "stage4_repo"
    main_repo.mkdir(parents=True)
    _git(main_repo, "init", "-q", "-b", "main")
    _commit_file(main_repo, "README.md", "# Stage 4 E2E\n", "Init repo")

    wt = main_repo / ".worktrees" / "epic-e2e"
    wt.parent.mkdir(parents=True, exist_ok=True)
    _git(main_repo, "worktree", "add", "-q", str(wt), "-b", "epic/e2e-2b", "main")

    _commit_file(wt, "src/e2e_mod.py", "def ready() -> bool:\n    return True\n", "Mod")
    orig_sha = _commit_file(
        wt,
        "tests/test_e2e_mod.py",
        "def test_ready() -> None:\n    assert True\n",
        "Add E2E test",
    )
    _commit_file(main_repo, "src/upstream.py", "UP = 1\n", "Advance main")

    rc_m, m_data, m_err = _run_integrate(
        wt, "rebase", "--base", "main", "--strategy", "merge"
    )
    assert rc_m == 0, m_err
    assert m_data is not None and m_data["result"] == "complete"
    merged_head = m_data["head"]
    anc = subprocess.run(
        ["git", "merge-base", "--is-ancestor", orig_sha, merged_head],
        cwd=wt,
        env=_isolated_git_env(),
        check=False,
    )
    assert anc.returncode == 0

    rc_vt, vt_data, vt_err = _run_integrate(wt, "verify-tier", "--base", "main")
    assert rc_vt == 0, vt_err
    assert vt_data is not None
    assert vt_data["tier"] == "clean"
    assert vt_data["changed_test_files"] == ["tests/test_e2e_mod.py"]

    rc_land, land_data, land_err = _run_integrate(
        wt,
        "land",
        "--base",
        "main",
        "--verified",
        merged_head,
        "--title",
        "[BATCH-2B] End-to-end acceptance",
    )
    assert rc_land == 0, land_err
    assert land_data is not None
    assert _git(main_repo, "rev-parse", "main^{tree}") == _git(
        wt, "rev-parse", f"{merged_head}^{{tree}}"
    )

    plan_rel = "docs/plans/e2e.md"
    for checkout in (main_repo, wt):
        _write_text(checkout / plan_rel, "# E2E Plan\n")
    sdd_main = _run_sdd_workspace(main_repo, plan_rel)
    sdd_wt = _run_sdd_workspace(wt, plan_rel)
    assert sdd_main.returncode == 0, sdd_main.stderr
    assert sdd_wt.returncode == 0, sdd_wt.stderr
    expected_sdd = str((main_repo / ".superpowers" / "sdd" / "e2e").resolve())
    assert sdd_main.stdout.strip() == expected_sdd
    assert sdd_wt.stdout.strip() == expected_sdd
    assert (main_repo / ".superpowers" / "sdd" / ".gitignore").read_text(
        encoding="utf-8"
    ) == "*\n"

    assert _snapshot_devtool_state(REPO_ROOT) == pre_state


# ---------------------------------------------------------------------------
# QPBS-EC-05: SDD_WORKSPACE override, leading -- strip, off-board exclusions
# ---------------------------------------------------------------------------


def test_qpbs_ec_05_sdd_override_playwright_strip_and_offboard_exclusions(
    tmp_path: Path,
) -> None:
    """Scenario: [QPBS-EC-05] [Tier C - Integration] Cross-subsystem edge check confirms SDD_WORKSPACE per-slug override, leading -- stripping in Playwright harness, and off-board plan/state overlap excluding sentinel and ledger files."""
    pw_harness = _load_script_module(
        "qpbs_e2e_run_playwright_harness", PLAYWRIGHT_HARNESS_SCRIPT
    )
    sts = _load_script_module("qpbs_e2e_sync_task_status", SYNC_TASK_STATUS_SCRIPT)

    # 1. SDD_WORKSPACE per-slug override preserves per-plan isolation
    repo = tmp_path / "edge_repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    plan_a = _write_text(repo / "docs" / "plans" / "alpha-plan.md", "# Alpha\n")
    plan_b = _write_text(repo / "docs" / "plans" / "beta-plan.md", "# Beta\n")
    custom_base = tmp_path / "custom_sdd_base"

    res_a = _run_sdd_workspace(
        repo, str(plan_a), extra_env={"SDD_WORKSPACE": str(custom_base)}
    )
    res_b = _run_sdd_workspace(
        repo, str(plan_b), extra_env={"SDD_WORKSPACE": str(custom_base)}
    )
    assert res_a.returncode == 0, res_a.stderr
    assert res_b.returncode == 0, res_b.stderr
    assert res_a.stdout.strip() == str((custom_base / "alpha-plan").resolve())
    assert res_b.stdout.strip() == str((custom_base / "beta-plan").resolve())
    assert res_a.stdout.strip() != res_b.stdout.strip()
    assert (custom_base / ".gitignore").read_text(encoding="utf-8") == "*\n"

    # 2. run_playwright_harness.main() strips leading "--" and forwards --flag
    pw_proj = tmp_path / "pw_strip_proj"
    pw_proj.mkdir(parents=True)
    captured_flag = pw_proj / "captured_flag.json"
    stub_py = (
        "import json, pathlib, sys; "
        "pathlib.Path(sys.argv[1]).write_text(json.dumps(sys.argv[2:]), encoding='utf-8')"
    )
    rc_pw = pw_harness.main(
        [
            "--cwd",
            str(pw_proj),
            "--test-cmd",
            "--",
            sys.executable,
            "-c",
            stub_py,
            str(captured_flag),
            "--flag",
        ]
    )
    assert rc_pw == 0
    assert json.loads(captured_flag.read_text(encoding="utf-8")) == ["--flag"]

    # 3. analyze_epic_conflicts reports off-board plan while excluding sentinel & ledger files
    epic_dir = "epic_ec05"
    _write_task(
        repo,
        epic_dir,
        "task_01_shared",
        epic_slug=epic_dir,
        status="todo",
        allowed_files=["src/shared.py"],
    )
    _write_text(
        repo / "docs" / "superpowers" / "plans" / "p1.md",
        "# Off-board Plan\n\n- Update `src/shared.py`\n",
    )
    state_dir = repo / ".devtool" / "state"
    for excluded_name in (
        "quality_active.json",
        "run.lock",
        "gate_ledger.jsonl",
        f"{epic_dir}.md",
    ):
        _write_text(
            state_dir / excluded_name,
            '{"touched": "src/shared.py"}\n',
        )

    analysis = sts.analyze_epic_conflicts(repo, epic_dir)
    assert analysis["active_conflicts"] == {}
    assert analysis["off_board_overlaps"] == {
        "docs/superpowers/plans/p1.md": ["src/shared.py"]
    }


# ---------------------------------------------------------------------------
# QPBS-ST-05: check-conflicts transition to ordering, backlog & runtime warnings
# ---------------------------------------------------------------------------


def test_qpbs_st_05_check_conflicts_ordering_backlog_and_runtime_surfaces(
    tmp_path: Path,
) -> None:
    """Scenario: [QPBS-ST-05] [Tier C - Integration] check-conflicts transitions from clean active status to reporting sibling HLD ordering notes, skipped backlog epics, and shared runtime-surface warnings."""
    repo = tmp_path / "st05_repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")

    _write_task(
        repo,
        "epic_a",
        "task_01_a",
        epic_slug="epic_a",
        status="todo",
        allowed_files=["lib/features/player/player_sheet.dart"],
        extra_body="Contract: dismiss the open sheet cleanly.",
    )
    _write_text(
        repo / ".devtool" / "epic" / "epic_a" / "epic_a.md",
        "# Epic A\n\n- **Status**: In Progress\n",
    )

    # Initial clean state before sibling epics exist
    clean_proc = subprocess.run(
        [
            sys.executable,
            str(SYNC_TASK_STATUS_SCRIPT),
            "check-conflicts",
            "epic_a",
            "--json",
        ],
        cwd=repo,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert clean_proc.returncode == 0, clean_proc.stderr
    clean_data = json.loads(clean_proc.stdout)
    assert clean_data["active_conflicts"] == {}
    assert clean_data["skipped_backlog_epics"] == []
    assert clean_data["sibling_ordering_notes"] == []
    assert clean_data["runtime_surface_warnings"] == []

    # Introduce queued backlog sibling epic_b and active shared-surface sibling epic_c
    _write_task(
        repo,
        "epic_b",
        "task_01_b",
        epic_slug="epic_b",
        status="backlog",
        allowed_files=["lib/features/settings/theme.dart"],
    )
    _write_text(
        repo / ".devtool" / "epic" / "epic_b" / "epic_b.md",
        "# Epic B\n\n- **Status**: Packaged (queued)\n\n"
        "Ordering constraint: epic_a must rebase on epic_b before landing.\n",
    )

    _write_task(
        repo,
        "epic_c",
        "task_01_c",
        epic_slug="epic_c",
        status="in-progress",
        allowed_files=["lib/features/player/player_header.dart"],
        extra_body="Header action drives navigator to close the current modal.",
    )
    _write_text(
        repo / ".devtool" / "epic" / "epic_c" / "epic_c.md",
        "# Epic C\n\n- **Status**: In Progress\n",
    )

    proc = subprocess.run(
        [
            sys.executable,
            str(SYNC_TASK_STATUS_SCRIPT),
            "check-conflicts",
            "epic_a",
            "--json",
        ],
        cwd=repo,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["active_conflicts"] == {}
    assert "epic_b" in data["skipped_backlog_epics"]
    assert any(
        note["epic"] == "epic_b"
        and note["status"] == "Packaged (queued)"
        and "epic_a must rebase on epic_b" in note["note"]
        for note in data["sibling_ordering_notes"]
    ), data["sibling_ordering_notes"]
    assert any(
        warn["epic"] == "epic_c"
        and "lib/features/player" in warn["shared_dirs"]
        and "navigator" in warn["surfaces"]
        and "sheet" in warn["surfaces"]
        for warn in data["runtime_surface_warnings"]
    ), data["runtime_surface_warnings"]


# ---------------------------------------------------------------------------
# QPBS-AR-05: Batch 2B isolation boundary & check_document on modified docs
# ---------------------------------------------------------------------------


def _run_repo_git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Execute git against a repository checkout with isolated GIT_* env."""
    return subprocess.run(
        ["git", *args],
        cwd=repo_root,
        env=_isolated_git_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _is_shallow_git_repo(repo_root: Path) -> bool:
    proc = _run_repo_git(repo_root, "rev-parse", "--is-shallow-repository")
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def _resolve_base_ref(repo_root: Path) -> str | None:
    for candidate in ("main", "origin/main"):
        if _run_repo_git(repo_root, "rev-parse", "--verify", candidate).returncode == 0:
            return candidate
    return None


def _is_unmerged_epic_detached(repo_root: Path, base_ref: str) -> bool:
    """True when detached HEAD has unmerged commits above base_ref all belonging to this epic."""
    mb_proc = _run_repo_git(repo_root, "merge-base", base_ref, "HEAD")
    if mb_proc.returncode != 0:
        return False
    merge_base = mb_proc.stdout.strip()
    if not merge_base:
        return False
    range_log = _run_repo_git(
        repo_root,
        "log",
        "--no-merges",
        "--format=%H%x00%s",
        f"{merge_base}..HEAD",
    )
    if range_log.returncode != 0:
        return False
    subjects: list[str] = []
    for line in range_log.stdout.splitlines():
        if "\x00" not in line:
            continue
        _sha, subject = line.split("\x00", 1)
        subjects.append(subject)
    return bool(subjects) and all(
        subject.startswith(EPIC_COMMIT_PREFIX) for subject in subjects
    )


def _is_title_only_vscode_change(bookkeeping: Any, repo_root: Path) -> bool:
    saved = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("GIT_")}
    try:
        return bool(bookkeeping.is_title_only_settings_change(repo_root))
    finally:
        os.environ.update(saved)


def _filter_bookkeeping_paths(
    repo_root: Path,
    paths: set[str],
    *,
    allow_title_only_vscode: bool = False,
) -> set[str]:
    """Filter bookkeeping paths and title-only .vscode/settings.json edits."""
    bookkeeping = _load_script_module(
        "qpbs_e2e_bookkeeping_paths", BOOKKEEPING_PATHS_SCRIPT
    )
    title_only_vscode: bool | None = None
    filtered: set[str] = set()
    for raw_path in paths:
        path = raw_path.strip()
        if not path:
            continue
        if bookkeeping.is_bookkeeping_path(path, EPIC_SLUG):
            continue
        if allow_title_only_vscode and path == bookkeeping.VSCODE_SETTINGS:
            if title_only_vscode is None:
                title_only_vscode = _is_title_only_vscode_change(bookkeeping, repo_root)
            if title_only_vscode:
                continue
        filtered.add(path)
    return filtered


def _batch2b_touched_files(repo_root: Path) -> set[str]:
    """Collect files modified by Batch 2B from the active epic branch diff or epic commits."""
    branch_proc = _run_repo_git(repo_root, "rev-parse", "--abbrev-ref", "HEAD")
    assert branch_proc.returncode == 0, branch_proc.stderr
    branch = branch_proc.stdout.strip()

    base_ref = _resolve_base_ref(repo_root)
    is_active_epic_branch = branch.startswith(EPIC_BRANCH_PREFIX)
    use_branch_diff = base_ref is not None and (
        is_active_epic_branch
        or (branch == "HEAD" and _is_unmerged_epic_detached(repo_root, base_ref))
    )

    committed: set[str] = set()
    working_tree: set[str] = set()

    if use_branch_diff:
        assert base_ref is not None
        diff_proc = _run_repo_git(
            repo_root, "diff", "--name-only", f"{base_ref}...HEAD"
        )
        assert diff_proc.returncode == 0, diff_proc.stderr
        committed.update(
            ln.strip() for ln in diff_proc.stdout.splitlines() if ln.strip()
        )
        wt_diff = _run_repo_git(repo_root, "diff", "--name-only", "HEAD")
        assert wt_diff.returncode == 0, wt_diff.stderr
        working_tree.update(
            ln.strip() for ln in wt_diff.stdout.splitlines() if ln.strip()
        )
    else:
        log_proc = _run_repo_git(repo_root, "log", "--no-merges", "--format=%H%x00%s")
        if log_proc.returncode == 0:
            for line in log_proc.stdout.splitlines():
                if "\x00" not in line:
                    continue
                sha, subject = line.split("\x00", 1)
                if not subject.startswith(EPIC_COMMIT_PREFIX):
                    continue
                dt_proc = _run_repo_git(
                    repo_root,
                    "diff-tree",
                    "--no-commit-id",
                    "--name-only",
                    "-r",
                    "-M",
                    "--root",
                    sha,
                )
                if dt_proc.returncode == 0:
                    committed.update(
                        ln.strip() for ln in dt_proc.stdout.splitlines() if ln.strip()
                    )
        if is_active_epic_branch:
            wt_diff = _run_repo_git(repo_root, "diff", "--name-only", "HEAD")
            assert wt_diff.returncode == 0, wt_diff.stderr
            working_tree.update(
                ln.strip() for ln in wt_diff.stdout.splitlines() if ln.strip()
            )

    touched = _filter_bookkeeping_paths(
        repo_root, committed, allow_title_only_vscode=False
    )
    touched.update(
        _filter_bookkeeping_paths(repo_root, working_tree, allow_title_only_vscode=True)
    )
    return touched


def test_qpbs_ar_05_batch2b_isolation_boundary_and_check_document() -> None:
    """Scenario: [QPBS-AR-05] [Tier C - Integration] Batch 2B isolation boundary leaves sibling-owned files untouched and passes check_document across all modified skill docs."""
    # 1. Run check_document.py across the modified skill docs
    lint_proc = subprocess.run(
        [
            sys.executable,
            str(CHECK_DOCUMENT_SCRIPT),
            *BATCH_2B_ALL_MODIFIED_DOCS,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert lint_proc.returncode == 0, lint_proc.stdout + lint_proc.stderr
    assert "0 findings" in lint_proc.stdout, lint_proc.stdout

    # Verify SKILL.md frontmatter purity and documented Batch 2B contracts
    for rel_skill in BATCH_2B_MODIFIED_SKILL_DOCS:
        text = (REPO_ROOT / rel_skill).read_text(encoding="utf-8")
        fm = re.match(r"^---\n(.*?)\n---\n", text, flags=re.DOTALL)
        assert fm is not None, f"{rel_skill} missing YAML frontmatter"
        keys = re.findall(r"^([A-Za-z_][\w-]*):", fm.group(1), flags=re.MULTILINE)
        assert keys == ["name", "description"], (
            f"{rel_skill} frontmatter keys must be ['name', 'description'], got {keys}"
        )

    sync_skill = (REPO_ROOT / "skills/sync-shared-contracts/SKILL.md").read_text(
        encoding="utf-8"
    )
    assert "--rfc <ID1> [<ID2> ...]" in sync_skill

    sdd_skill = (REPO_ROOT / "skills/subagent-driven-development/SKILL.md").read_text(
        encoding="utf-8"
    )
    assert "SDD_WORKSPACE" in sdd_skill
    assert "--git-common-dir" in sdd_skill

    # 2. Inspect git diff against Batch 2B's owned module list and forbidden sibling files
    touched = _batch2b_touched_files(REPO_ROOT)
    if not touched:
        assert _is_shallow_git_repo(REPO_ROOT), (
            "Expected non-empty Batch 2B touched file set in full git history/diff"
        )
        missing_shipped = sorted(
            p for p in BATCH_2B_SHIPPED_FILES if not (REPO_ROOT / p).is_file()
        )
        assert missing_shipped == [], (
            f"Shallow checkout missing Batch 2B shipped file(s): {missing_shipped}"
        )
        return

    non_devtool_touched = {p for p in touched if not p.startswith(".devtool/")}
    forbidden_hits = sorted(
        p
        for p in non_devtool_touched
        if p in SIBLING_OWNED_FORBIDDEN_FILES
        or Path(p).name in SIBLING_OWNED_FORBIDDEN_FILES
    )
    assert forbidden_hits == [], (
        f"Batch 2B modified forbidden sibling-owned file(s): {forbidden_hits}"
    )

    unexpected_files = sorted(non_devtool_touched - BATCH_2B_OWNED_FILES)
    assert unexpected_files == [], (
        f"Batch 2B modified file(s) outside its owned module list: {unexpected_files}"
    )


# ---------------------------------------------------------------------------
# QPBS-FR-05: sdd-workspace non-worktree fallback & missing plan exit 2
# ---------------------------------------------------------------------------


def test_qpbs_fr_05_sdd_workspace_fallback_and_missing_plan_exit_2(
    tmp_path: Path,
) -> None:
    """Scenario: [QPBS-FR-05] [Tier C - Integration] sdd-workspace falls back safely outside a worktree and fails with exit 2 on missing plan files."""
    repo = tmp_path / "plain_git_repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _commit_file(repo, "README.md", "# Plain Repo\n", "Initial commit")

    # 1. Missing plan path exits 2 with 'no such plan file' on stderr
    missing_proc = _run_sdd_workspace(repo, "/nonexistent/plan.md")
    assert missing_proc.returncode == 2
    assert "no such plan file" in missing_proc.stderr

    # 2. Valid plan in non-worktree git repo resolves to <repo_root>/.superpowers/sdd/<slug>
    plan_file = _write_text(
        repo / "docs" / "plans" / "standalone-plan.md", "# Standalone Plan\n"
    )
    valid_proc = _run_sdd_workspace(repo, str(plan_file))
    assert valid_proc.returncode == 0, valid_proc.stderr

    expected_dir = (repo / ".superpowers" / "sdd" / "standalone-plan").resolve()
    assert valid_proc.stdout.strip() == str(expected_dir)
    assert expected_dir.is_dir()

    gitignore_path = repo / ".superpowers" / "sdd" / ".gitignore"
    assert gitignore_path.is_file()
    assert gitignore_path.read_text(encoding="utf-8") == "*\n"

    # Self-ignoring .gitignore keeps .superpowers/sdd/ out of git status
    status_lines = _git(repo, "status", "--porcelain").splitlines()
    assert not any(".superpowers" in ln for ln in status_lines), status_lines
