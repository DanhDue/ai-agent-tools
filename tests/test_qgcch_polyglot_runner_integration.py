"""Integration tests for Task 04: polyglot and web runner base_ref resolution,
--plan, --no-cache, outer host-gate scrubbing, NOT_APPLICABLE roll-up, exit 75 / OOM
BLOCKED propagation, and compact failure attribution hints.

Covers BDD scenarios:
- QGCCH-HP-05: 5-step ancestor-aware resolve_default_base_ref and receipt base_ref rebinding
- QGCCH-HP-06: --plan dry-run cache preview without side effects and --no-cache live refresh
- QGCCH-EC-05: Outer --host-memory-gate / D3NEXUS_HOST_* scrubbing and memory_pressure escalation
- QGCCH-ST-03: Non-cached NOT_APPLICABLE roll-up, gate4_receipt certification, and exit 75 / OOM BLOCKED
- QGCCH-FR-04: Fail-closed BLOCKED unresolved_base_ref and BRANCH_HISTORY_HINT / KIT_PROVENANCE_HINT
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
WEB_SCRIPTS = REPO_ROOT / "skills" / "web-quality-check" / "resources" / "scripts"
VERIFY_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"
WEB_SCRIPT = WEB_SCRIPTS / "validate_web_quality.py"

for _scripts_dir in (QC_SCRIPTS, WEB_SCRIPTS):
    if str(_scripts_dir) not in sys.path:
        sys.path.insert(0, str(_scripts_dir))


def _load_module(name: str, path: Path) -> Any:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _base_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env.pop("PYTEST_CURRENT_TEST", None)
    env.pop("VERIFY_SH_ACTIVE", None)
    env.pop("D3NEXUS_HEAVY_SLOT_HELD_DIR", None)
    env["D3NEXUS_HOST_LOAD_MAX"] = "0"
    env["D3NEXUS_HOST_MEMORY_GATE"] = "0"
    env["D3NEXUS_HEAVY_QUALITY_SLOTS"] = "0"
    env["D3NEXUS_GATE_MIN_FREE_DISK_GB"] = "0"
    env["D3NEXUS_GATE_MIN_FREE_MEMORY_GB"] = "0"
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env=_base_env(),
    )
    return proc.stdout.strip()


def _init_git_repo(repo: Path, *, branch: str = "main") -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", branch)
    _git(repo, "config", "user.email", "qgcch@example.com")
    _git(repo, "config", "user.name", "QGCCH Test")
    (repo / ".gitignore").write_text(
        ".devtool/state/\n.devtool/logs/\nbuild/\n",
        encoding="utf-8",
    )
    return repo


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _run_vpr(
    repo: Path,
    args: list[str],
    *,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(VERIFY_SCRIPT), *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
        env=_base_env(extra_env),
    )


def _write_quality_repo(
    repo: Path,
    *,
    registry: dict[str, Any],
    manifests: dict[str, dict[str, Any]],
) -> Path:
    qdir = repo / ".agents" / "quality"
    qdir.mkdir(parents=True, exist_ok=True)
    reg_file = qdir / "check_quality.json"
    reg_file.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    for fname, body in manifests.items():
        (qdir / fname).write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    return reg_file


def _write_valid_negative_proof(repo: Path) -> Path:
    vpr = _load_module("verify_polyglot_registry", VERIFY_SCRIPT)
    code_tree = vpr.compute_code_tree_fingerprint(repo, "HEAD")
    proof_path = repo / "build" / "quality" / "negative_proof.json"
    proof_path.parent.mkdir(parents=True, exist_ok=True)
    proof_path.write_text(
        json.dumps(
            {
                "status": "PASS",
                "code_tree_sha": code_tree,
                "repository_sha": _git(repo, "rev-parse", "HEAD"),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return proof_path


def _expected_kit_version() -> str:
    plugin = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))
    return str(plugin["version"])


def test_qgcch_hp_05_resolve_default_base_ref_priority_and_ancestor_aware_origin_head(
    tmp_path: Path,
) -> None:
    """[QGCCH-HP-05] [Tier C - Integration] verify_polyglot_registry resolve_default_base_ref
    honors 5-step priority with ancestor-aware origin/HEAD and receipt base_ref rebinding.
    """
    vpr = _load_module("verify_polyglot_registry", VERIFY_SCRIPT)

    # Case (1): explicit --base-ref beats check_quality.json and contract_map.json
    repo1 = _init_git_repo(tmp_path / "repo_explicit", branch="main")
    (repo1 / "src.txt").write_text("base\n", encoding="utf-8")
    _commit_all(repo1, "Base commit")
    _git(repo1, "branch", "custom-trunk")
    reg1 = {
        "schema_version": 1,
        "base_ref": "main",
        "providers": [
            {
                "id": "core",
                "skill": "d3nexus:python-quality-check",
                "required": True,
                "profiles": ["pr", "epic"],
            }
        ],
    }
    (repo1 / ".agents").mkdir(parents=True, exist_ok=True)
    (repo1 / ".agents" / "contract_map.json").write_text(
        json.dumps({"base_ref": "release/v1"}), encoding="utf-8"
    )
    resolved1, err1 = vpr.resolve_default_base_ref(repo1, reg1, "custom-trunk")
    assert (resolved1, err1) == ("custom-trunk", None)

    # Case (2): check_quality.json base_ref beats contract_map.json
    repo2 = _init_git_repo(tmp_path / "repo_registry", branch="develop")
    (repo2 / "src.txt").write_text("base\n", encoding="utf-8")
    _commit_all(repo2, "Init develop")
    (repo2 / ".agents").mkdir(parents=True, exist_ok=True)
    (repo2 / ".agents" / "contract_map.json").write_text(
        json.dumps({"base_ref": "release/v1"}), encoding="utf-8"
    )
    reg2 = {"schema_version": 1, "base_ref": "develop", "providers": []}
    resolved2, err2 = vpr.resolve_default_base_ref(repo2, reg2, None)
    assert (resolved2, err2) == ("develop", None)

    # Case (3): contract_map.json base_ref + malformed JSON fallback to Step 4
    repo3 = _init_git_repo(tmp_path / "repo_contract_map", branch="main")
    (repo3 / "src.txt").write_text("base\n", encoding="utf-8")
    _commit_all(repo3, "Init main")
    _git(repo3, "branch", "release/v1")
    (repo3 / ".agents").mkdir(parents=True, exist_ok=True)
    cm_path = repo3 / ".agents" / "contract_map.json"
    cm_path.write_text(json.dumps({"base_ref": "release/v1"}), encoding="utf-8")
    resolved3, err3 = vpr.resolve_default_base_ref(
        repo3, {"schema_version": 1, "providers": []}, None
    )
    assert (resolved3, err3) == ("release/v1", None)

    # Malformed contract_map.json falls through cleanly to Step 4 (origin/HEAD)
    cm_path.write_text("{malformed-json", encoding="utf-8")
    _git(
        repo3,
        "update-ref",
        "refs/remotes/origin/main",
        _git(repo3, "rev-parse", "HEAD"),
    )
    _git(repo3, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    resolved3_fallback, err3_fallback = vpr.resolve_default_base_ref(
        repo3, {"schema_version": 1, "providers": []}, None
    )
    assert (resolved3_fallback, err3_fallback) == ("main", None)

    # Case (4): ancestor-aware refs/remotes/origin/HEAD -> refs/remotes/origin/develop
    repo4 = _init_git_repo(tmp_path / "repo_origin_head", branch="develop")
    (repo4 / "app.py").write_text("v = 1\n", encoding="utf-8")
    c1 = _commit_all(repo4, "Commit 1")
    (repo4 / "app.py").write_text("v = 2\n", encoding="utf-8")
    c2 = _commit_all(repo4, "Commit 2")
    _git(
        repo4, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/develop"
    )

    # 4a: local develop is 1 commit behind origin/develop (strict ancestor) -> origin/develop
    _git(repo4, "update-ref", "refs/remotes/origin/develop", c2)
    _git(repo4, "reset", "--hard", "-q", c1)
    resolved4_behind, err4_behind = vpr.resolve_default_base_ref(repo4, {}, None)
    assert (resolved4_behind, err4_behind) == ("origin/develop", None)

    # 4b: local develop is 1 commit ahead of origin/develop -> develop
    _git(repo4, "reset", "--hard", "-q", c2)
    _git(repo4, "update-ref", "refs/remotes/origin/develop", c1)
    resolved4_ahead, err4_ahead = vpr.resolve_default_base_ref(repo4, {}, None)
    assert (resolved4_ahead, err4_ahead) == ("develop", None)

    # 4c: local develop equal to origin/develop -> develop; remote-only -> origin/develop
    _git(repo4, "update-ref", "refs/remotes/origin/develop", c2)
    assert vpr.resolve_default_base_ref(repo4, {}, None) == ("develop", None)
    _git(repo4, "checkout", "-q", "--detach", c2)
    _git(repo4, "branch", "-D", "develop")
    assert vpr.resolve_default_base_ref(repo4, {}, None) == ("origin/develop", None)

    # Case (5): local-only git init -b develop without origin remote + CLI & rebind
    repo5 = _init_git_repo(tmp_path / "repo_local_develop", branch="develop")
    base_capture = tmp_path / "captured_base_ref.txt"
    cap_script = (
        "import pathlib, sys; "
        f"pathlib.Path({str(base_capture)!r}).write_text(sys.argv[1], encoding='utf-8')"
    )
    reg_file5 = _write_quality_repo(
        repo5,
        registry={
            "schema_version": 1,
            "providers": [
                {
                    "id": "core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr", "epic"],
                }
            ],
        },
        manifests={
            "python-quality.json": {
                "schema_version": 1,
                "capabilities": {
                    "architecture": [sys.executable, "-c", "print('arch ok')"],
                    "lint": [sys.executable, "-c", cap_script, "{base_ref}"],
                },
                "profiles": {"pr": ["lint"], "epic": ["architecture", "lint"]},
            }
        },
    )
    (repo5 / "pkg.py").write_text("X = 1\n", encoding="utf-8")
    _commit_all(repo5, "Base develop commit")

    resolved5, err5 = vpr.resolve_default_base_ref(repo5, {}, None)
    assert (resolved5, err5) == ("develop", None)

    _git(repo5, "checkout", "-q", "-b", "epic/demo")
    (repo5 / "pkg.py").write_text("X = 2\n", encoding="utf-8")
    _commit_all(repo5, "[DEMO] Feature change")

    # Execute epic profile without --base-ref: must auto-resolve "develop"
    exec_proc = _run_vpr(
        repo5,
        [str(reg_file5), "--profile", "epic", "--execute"],
    )
    assert exec_proc.returncode == 0, exec_proc.stdout + exec_proc.stderr
    assert base_capture.read_text(encoding="utf-8") == "develop"

    receipt_file = repo5 / "build" / "quality" / "gate4_receipt.json"
    receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    assert receipt["status"] == "PASS"
    assert receipt["base_ref"] == "develop"

    _write_valid_negative_proof(repo5)
    mark_proc = _run_vpr(repo5, ["--mark-gate4-complete"])
    assert mark_proc.returncode == 0, mark_proc.stdout + mark_proc.stderr

    # Commit metadata-only file and run --rebind-if-code-unchanged WITHOUT --base-ref
    review_md = repo5 / ".devtool" / "epic" / "demo" / "review_results.md"
    review_md.parent.mkdir(parents=True, exist_ok=True)
    review_md.write_text("# Review round 1\n", encoding="utf-8")
    new_head = _commit_all(repo5, "[DEMO] Add review results")

    rebind_proc = _run_vpr(repo5, ["--rebind-if-code-unchanged"])
    assert rebind_proc.returncode == 0, rebind_proc.stdout + rebind_proc.stderr
    rebind_payload = json.loads(rebind_proc.stdout)
    assert rebind_payload["status"] == "PASS"
    assert rebind_payload["rebound"] is True
    assert rebind_payload["base_ref"] == "develop"
    assert rebind_payload["repository_sha"] == new_head


def test_qgcch_hp_06_plan_preview_zero_side_effects_and_no_cache_refresh(
    tmp_path: Path,
) -> None:
    """[QGCCH-HP-06] [Tier C - Integration] verify_polyglot_registry --plan previews
    dry-run cache status without side effects and --no-cache forces live execution
    while refreshing cache records.
    """
    repo = _init_git_repo(tmp_path / "repo_plan_nocache", branch="main")
    counters_dir = tmp_path / "counters"
    counters_dir.mkdir(parents=True, exist_ok=True)
    key_cmd_marker = tmp_path / "key_cmd_ran.txt"

    def _counting_cmd(tag: str) -> list[str]:
        counter_file = counters_dir / f"{tag}.count"
        code = (
            "from pathlib import Path\n"
            f"p = Path({str(counter_file)!r})\n"
            "n = int(p.read_text()) if p.is_file() else 0\n"
            "p.write_text(str(n + 1))\n"
            f"print('{tag} ok')\n"
        )
        return [sys.executable, "-c", code]

    def _count(tag: str) -> int:
        p = counters_dir / f"{tag}.count"
        return int(p.read_text()) if p.is_file() else 0

    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "app.py").write_text("VAL = 1\n", encoding="utf-8")
    (repo / "web").mkdir(parents=True, exist_ok=True)
    (repo / "web" / "index.ts").write_text("export const x = 1;\n", encoding="utf-8")

    reg_file = _write_quality_repo(
        repo,
        registry={
            "schema_version": 1,
            "providers": [
                {
                    "id": "core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr", "epic"],
                },
                {
                    "id": "web",
                    "skill": "d3nexus:web-quality-check",
                    "required": True,
                    "profiles": ["pr"],
                },
            ],
        },
        manifests={
            "python-quality.json": {
                "schema_version": 1,
                "capabilities": {
                    "lint": _counting_cmd("core_lint"),
                    "type_check": _counting_cmd("core_type"),
                    "architecture": _counting_cmd("core_arch"),
                },
                "profiles": {
                    "pr": ["lint", "type_check"],
                    "epic": ["lint", "architecture"],
                },
                "capability_cache": {
                    "lint": {"closure": ["src"]},
                    "type_check": {
                        "closure": ["src"],
                        "key_commands": [
                            [
                                sys.executable,
                                "-c",
                                f"from pathlib import Path; Path({str(key_cmd_marker)!r}).write_text('ran'); print('v1')",
                            ]
                        ],
                    },
                },
            },
            "web-quality.json": {
                "schema_version": 1,
                "capabilities": {
                    "type_check": _counting_cmd("web_type"),
                    "lint": _counting_cmd("web_lint"),
                    "test_unit": _counting_cmd("web_unit"),
                },
                "profiles": {"pr": ["type_check", "lint", "test_unit"]},
                "capability_cache": {
                    "lint": {"closure": ["web"]},
                },
            },
        },
    )
    head_sha = _commit_all(repo, "Initial repo with core and web providers")

    # Warm the cache with an initial live run
    warm_proc = _run_vpr(repo, [str(reg_file), "--profile", "pr", "--execute"])
    assert warm_proc.returncode == 0, warm_proc.stdout + warm_proc.stderr
    assert _count("core_lint") == 1
    assert _count("web_lint") == 1
    assert key_cmd_marker.is_file()
    key_cmd_marker.unlink()

    # Clear receipt and state so we can verify --plan creates ZERO side effects
    receipt_file = repo / "build" / "quality" / "gate4_receipt.json"
    state_file = repo / ".devtool" / "state" / "quality_active.json"
    if receipt_file.exists():
        receipt_file.unlink()
    if state_file.exists():
        state_file.unlink()

    # 1. --plan --compact must be read-only and report would_hit + key_commands_unprobed
    plan_proc = _run_vpr(
        repo, [str(reg_file), "--profile", "pr", "--plan", "--compact"]
    )
    assert plan_proc.returncode == 0, plan_proc.stdout + plan_proc.stderr
    assert "PLAN:" in plan_proc.stdout
    assert "core:lint" in plan_proc.stdout and "would_hit" in plan_proc.stdout
    assert "core:type_check" in plan_proc.stdout
    assert "key_commands_unprobed" in plan_proc.stdout
    assert "web:lint" in plan_proc.stdout
    assert _count("core_lint") == 1
    assert _count("web_lint") == 1
    assert not key_cmd_marker.exists()
    assert not receipt_file.exists()
    assert not state_file.exists()

    # Verify --plan JSON output, --plan --no-cache (miss:cache_disabled), and --execute --help
    plan_json_proc = _run_vpr(
        repo, [str(reg_file), "--profile", "pr", "--plan", "--no-cache"]
    )
    assert plan_json_proc.returncode == 0, plan_json_proc.stdout + plan_json_proc.stderr
    plan_json = json.loads(plan_json_proc.stdout)
    assert plan_json["mode"] == "plan"
    lint_step = next(
        s
        for s in plan_json["steps"]
        if s["provider_id"] == "core" and s["capability"] == "lint"
    )
    assert lint_step["cache_status"] == "miss:cache_disabled"
    help_proc = _run_vpr(repo, ["--help"])
    assert help_proc.returncode == 0
    assert "default unless --plan or --results" in " ".join(help_proc.stdout.split())

    # Verify --plan mutual exclusivity with --results / --mark-gate4-complete / --rebind-if-code-unchanged
    for conflict in (
        ["--results"],
        ["--mark-gate4-complete"],
        ["--rebind-if-code-unchanged"],
    ):
        bad_proc = _run_vpr(repo, [str(reg_file), "--plan", *conflict])
        assert bad_proc.returncode == 2

    # 2. --execute --no-cache --compact runs BOTH core:lint and web:lint live and refreshes cache
    nocache_proc = _run_vpr(
        repo, [str(reg_file), "--profile", "pr", "--execute", "--no-cache", "--compact"]
    )
    assert nocache_proc.returncode == 0, nocache_proc.stdout + nocache_proc.stderr
    assert _count("core_lint") == 2
    assert _count("web_lint") == 2
    assert "(cache_hit:" not in nocache_proc.stdout

    # 3. Subsequent normal run hits the refreshed cache and prints (cache_hit: <short_sha>)
    hit_proc = _run_vpr(
        repo, [str(reg_file), "--profile", "pr", "--execute", "--compact"]
    )
    assert hit_proc.returncode == 0, hit_proc.stdout + hit_proc.stderr
    assert _count("core_lint") == 2
    assert _count("web_lint") == 2
    assert f"GATE_PASS: core:lint (cache_hit: {head_sha[:7]})" in hit_proc.stdout
    assert f"GATE_PASS: web:lint (cache_hit: {head_sha[:7]})" in hit_proc.stdout


def test_qgcch_ec_05_outer_host_gate_env_scrubbing_and_memory_pressure_escalation(
    tmp_path: Path,
) -> None:
    """[QGCCH-EC-05] [Tier C - Integration] Outer --host-memory-gate and D3NEXUS_HOST_*
    overrides do not leak into child capabilities and memory_pressure host_busy emits
    1-run escalation guidance.
    """
    vpr = _load_module("verify_polyglot_registry", VERIFY_SCRIPT)
    vwq = _load_module("validate_web_quality", WEB_SCRIPT)
    hhs = _load_module("_host_heavy_semaphore", QC_SCRIPTS / "_host_heavy_semaphore.py")

    repo = _init_git_repo(tmp_path / "repo_scrub", branch="main")
    gen_env_out = tmp_path / "gen_child_env.json"
    web_env_out = tmp_path / "web_child_env.json"

    def _dump_env_cmd(out_file: Path) -> list[str]:
        code = (
            "import json, os; from pathlib import Path\n"
            "keys = ['D3NEXUS_HOST_MEMORY_GATE', 'D3NEXUS_HOST_LOAD_MAX', 'D3NEXUS_HOST_LOAD_WAIT']\n"
            "data = {k: (k in os.environ) for k in keys}\n"
            f"Path({str(out_file)!r}).write_text(json.dumps(data), encoding='utf-8')\n"
            "print('env dumped')\n"
        )
        return [sys.executable, "-c", code]

    reg_file = _write_quality_repo(
        repo,
        registry={
            "schema_version": 1,
            "providers": [
                {
                    "id": "core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr"],
                },
                {
                    "id": "web",
                    "skill": "d3nexus:web-quality-check",
                    "required": True,
                    "profiles": ["pr"],
                },
            ],
        },
        manifests={
            "python-quality.json": {
                "schema_version": 1,
                "capabilities": {"lint": _dump_env_cmd(gen_env_out)},
                "profiles": {"pr": ["lint"]},
            },
            "web-quality.json": {
                "schema_version": 1,
                "capabilities": {
                    "type_check": [sys.executable, "-c", "print('tc')"],
                    "lint": _dump_env_cmd(web_env_out),
                    "test_unit": [sys.executable, "-c", "print('unit')"],
                },
                "profiles": {"pr": ["type_check", "lint", "test_unit"]},
            },
        },
    )
    _commit_all(repo, "Init env scrub repo")

    proc = _run_vpr(
        repo,
        [
            str(reg_file),
            "--profile",
            "pr",
            "--execute",
            "--host-memory-gate",
            "4",
            "--host-load-max",
            "0.85",
        ],
        extra_env={
            "D3NEXUS_HOST_MEMORY_GATE": "4",
            "D3NEXUS_HOST_LOAD_MAX": "0.85",
            "D3NEXUS_HOST_LOAD_WAIT": "15",
            "D3NEXUS_HEAVY_QUALITY_SLOTS": "0",
        },
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    for dump_file in (gen_env_out, web_env_out):
        observed = json.loads(dump_file.read_text(encoding="utf-8"))
        assert observed == {
            "D3NEXUS_HOST_MEMORY_GATE": False,
            "D3NEXUS_HOST_LOAD_MAX": False,
            "D3NEXUS_HOST_LOAD_WAIT": False,
        }

    # Simulated memory-pressure level 2 block vs load-ratio block in generic and web loops
    mem_busy = hhs.HostBusyError(
        "memory pressure level 2 at or above 2 [top RSS: node(pid=410, 2000MB)]",
        0.0,
        kind="memory_pressure",
        top_rss=("node(pid=410, 2000MB)",),
    )
    load_busy = hhs.HostBusyError(
        "load ratio 2.00 above 1.00",
        0.0,
        kind="load_ratio",
    )

    repo_busy = _init_git_repo(tmp_path / "repo_busy", branch="main")
    _write_quality_repo(
        repo_busy,
        registry={
            "schema_version": 1,
            "providers": [
                {
                    "id": "core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr"],
                }
            ],
        },
        manifests={
            "python-quality.json": {
                "schema_version": 1,
                "capabilities": {"test": [sys.executable, "-c", "print('never')"]},
                "profiles": {"pr": ["test"]},
            }
        },
    )
    sha_busy = _commit_all(repo_busy, "Busy repo")

    class _RaisingSlot:
        def __init__(self, err: Exception) -> None:
            self._err = err

        def __enter__(self) -> int:
            raise self._err

        def __exit__(self, *_args: object) -> None:
            return None

    provider_item = {
        "id": "core",
        "skill": "d3nexus:python-quality-check",
        "required": True,
        "profiles": ["pr"],
    }
    web_manifest = {
        "schema_version": 1,
        "capabilities": {
            "type_check": [sys.executable, "-c", "print('ok')"],
            "lint": [sys.executable, "-c", "print('ok')"],
            "test_unit": [sys.executable, "-c", "print('never')"],
        },
        "profiles": {"pr": ["type_check", "lint", "test_unit"]},
    }

    with (
        patch.object(vpr, "resolve_heavy_slot_count", return_value=1),
        patch.object(vpr, "is_lock_dir_already_held", return_value=False),
        patch.object(
            vpr, "acquire_heavy_capability_slot", return_value=_RaisingSlot(mem_busy)
        ),
    ):
        res_mem = vpr.execute_provider(
            provider_item, "pr", sha_busy, base_ref="main", repo_root=repo_busy
        )
    assert res_mem["status"] == "BLOCKED"
    mem_summary = res_mem["checks"][0]["summary"]
    assert "[top RSS:" in mem_summary
    assert "stop after 1 blocked run and ask Role 1.0" in mem_summary

    with (
        patch.object(vpr, "resolve_heavy_slot_count", return_value=1),
        patch.object(vpr, "is_lock_dir_already_held", return_value=False),
        patch.object(
            vpr, "acquire_heavy_capability_slot", return_value=_RaisingSlot(load_busy)
        ),
    ):
        res_load = vpr.execute_provider(
            provider_item, "pr", sha_busy, base_ref="main", repo_root=repo_busy
        )
    assert res_load["status"] == "BLOCKED"
    load_summary = res_load["checks"][0]["summary"]
    assert load_summary.endswith("retry when the host is idle")

    with (
        patch.object(vwq, "is_lock_dir_already_held", return_value=False),
        patch.object(
            vwq, "acquire_heavy_capability_slot", return_value=_RaisingSlot(mem_busy)
        ),
    ):
        web_mem = vwq.run_capabilities(
            config=web_manifest,
            profile="pr",
            repository_sha=sha_busy,
            repo_root=repo_busy,
            host_slot_count=1,
            check_watchdog_evidence=False,
        )
    web_mem_check = next(c for c in web_mem["checks"] if c["id"] == "test_unit")
    assert web_mem_check["status"] == "BLOCKED"
    assert "[top RSS:" in web_mem_check["summary"]
    assert "stop after 1 blocked run and ask Role 1.0" in web_mem_check["summary"]

    # Verify outer gate resolver honors CLI overrides and _build_capability_env scrubs cleanly
    with patch.dict(os.environ, {}, clear=True):
        gate = vpr._resolve_outer_host_load_gate(host_memory_gate=4, host_load_max=0.85)
        assert gate is not None
        assert gate.memory_level == 4
        assert gate.max_load_ratio == pytest.approx(0.85)
    scrubbed = vpr._build_capability_env(
        ["python3", "-m", "pytest"],
        base_env={
            "KEEP": "1",
            "D3NEXUS_HOST_MEMORY_GATE": "4",
            "D3NEXUS_HOST_LOAD_MAX": "0.85",
            "D3NEXUS_HOST_LOAD_WAIT": "10",
        },
    )
    assert scrubbed == {"KEEP": "1"}
    assert (
        vpr._build_capability_env(["python3", "-m", "pytest"], base_env={"KEEP": "1"})
        is None
    )


def test_qgcch_st_03_not_applicable_non_cached_receipt_and_exit75_oom_blocked(
    tmp_path: Path,
) -> None:
    """[QGCCH-ST-03] [Tier C - Integration] verify_polyglot_registry keeps NOT_APPLICABLE
    out of capability cache, writes and certifies gate4_receipt.json on mixed
    PASS+NOT_APPLICABLE, and maps exit 75 and OOM SIGKILL to BLOCKED.
    """
    vqc = _load_module(
        "validate_quality_contract", QC_SCRIPTS / "validate_quality_contract.py"
    )

    # 1. Mixed PASS + NOT_APPLICABLE required provider with capability cache enabled
    repo_mix = _init_git_repo(tmp_path / "repo_mixed_na", branch="main")
    (repo_mix / "src").mkdir(parents=True, exist_ok=True)
    (repo_mix / "src" / "a.py").write_text("A = 1\n", encoding="utf-8")
    reg_mix = _write_quality_repo(
        repo_mix,
        registry={
            "schema_version": 1,
            "providers": [
                {
                    "id": "core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr", "epic"],
                }
            ],
        },
        manifests={
            "python-quality.json": {
                "schema_version": 1,
                "capabilities": {
                    "architecture": [sys.executable, "-c", "print('arch ok')"],
                    "lint": [sys.executable, "-c", "print('lint ok')"],
                    "diff_cov": [
                        sys.executable,
                        "-c",
                        "print('NOT_APPLICABLE: diff=n/a (0 measurable lines in scope)')",
                    ],
                },
                "profiles": {
                    "pr": ["lint", "diff_cov"],
                    "epic": ["architecture", "lint", "diff_cov"],
                },
                "capability_cache": {
                    "lint": {"closure": ["src"]},
                    "diff_cov": {"closure": ["src"]},
                },
            }
        },
    )
    _commit_all(repo_mix, "Init mixed PASS + NOT_APPLICABLE repo")
    _write_valid_negative_proof(repo_mix)

    # Step 1a: execute --profile epic --compact first
    mix_compact = _run_vpr(
        repo_mix, [str(reg_mix), "--profile", "epic", "--execute", "--compact"]
    )
    assert mix_compact.returncode == 0, mix_compact.stdout + mix_compact.stderr
    assert "GATE_NOT_APPLICABLE: core:diff_cov" in mix_compact.stdout
    assert "GATE_VERDICT: PASS" in mix_compact.stdout

    receipt = json.loads(
        (repo_mix / "build" / "quality" / "gate4_receipt.json").read_text(
            encoding="utf-8"
        )
    )
    assert receipt["status"] == "PASS"
    assert receipt["profile"] == "epic"

    git_common = Path(_git(repo_mix, "rev-parse", "--git-common-dir"))
    cache_dir = (repo_mix / git_common).resolve() / "d3nexus" / "quality-cache"
    assert (cache_dir / "core__lint.json").is_file()
    assert not (cache_dir / "core__diff_cov.json").exists()

    # Verify JSON provider result passes validate_provider_result
    mix_json_proc = _run_vpr(repo_mix, [str(reg_mix), "--profile", "epic", "--execute"])
    assert mix_json_proc.returncode == 0, mix_json_proc.stdout + mix_json_proc.stderr
    mix_payload = json.loads(mix_json_proc.stdout)
    core_provider = mix_payload["aggregated"]["providers"][0]
    mix_inv = {
        "contract_version": 1,
        "profile": "epic",
        "repository_sha": _git(repo_mix, "rev-parse", "HEAD"),
        "base_ref": "main",
    }
    pv_res = vqc.validate_provider_result(core_provider, mix_inv)
    assert pv_res["status"] == "PASS", pv_res

    # Step 1b: separate --mark-gate4-complete call certifies receipt
    mark_proc = _run_vpr(repo_mix, ["--mark-gate4-complete"])
    assert mark_proc.returncode == 0, mark_proc.stdout + mark_proc.stderr
    cert_receipt = json.loads(
        (repo_mix / "build" / "quality" / "gate4_receipt.json").read_text(
            encoding="utf-8"
        )
    )
    assert cert_receipt["gate4_complete"] is True

    # 2. All-NOT_APPLICABLE optional provider includes type="applicability" evidence
    repo_opt = _init_git_repo(tmp_path / "repo_opt_na", branch="main")
    reg_opt = _write_quality_repo(
        repo_opt,
        registry={
            "schema_version": 1,
            "providers": [
                {
                    "id": "core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr"],
                },
                {
                    "id": "opt-diff",
                    "skill": "d3nexus:python-quality-check",
                    "required": False,
                    "profiles": ["pr"],
                },
            ],
        },
        manifests={
            "core.json": {
                "schema_version": 1,
                "capabilities": {"lint": [sys.executable, "-c", "print('ok')"]},
                "profiles": {"pr": ["lint"]},
            },
            "opt-diff.json": {
                "schema_version": 1,
                "capabilities": {
                    "diff_cov": [
                        sys.executable,
                        "-c",
                        "import json; print(json.dumps({'status': 'NOT_APPLICABLE', 'not_applicable_reason': {'code': 'scope_unmodified', 'detail': '0 lines in scope'}}))",
                    ]
                },
                "profiles": {"pr": ["diff_cov"]},
            },
        },
    )
    _commit_all(repo_opt, "Init optional all-NA repo")
    opt_proc = _run_vpr(repo_opt, [str(reg_opt), "--profile", "pr", "--execute"])
    assert opt_proc.returncode == 0, opt_proc.stdout + opt_proc.stderr
    opt_payload = json.loads(opt_proc.stdout)
    assert opt_payload["status"] == "PASS"
    opt_provider = next(
        p
        for p in opt_payload["aggregated"]["providers"]
        if p["provider_id"] == "opt-diff"
    )
    assert opt_provider["status"] == "NOT_APPLICABLE"
    assert any(
        isinstance(ev, dict) and ev.get("type") == "applicability"
        for ev in opt_provider["evidence"]
    )
    opt_inv = {
        "contract_version": 1,
        "profile": "pr",
        "repository_sha": _git(repo_opt, "rev-parse", "HEAD"),
        "base_ref": "main",
    }
    opt_pv_res = vqc.validate_provider_result(opt_provider, opt_inv)
    assert opt_pv_res["status"] == "PASS", opt_pv_res

    # 3. Exit 75 (EX_TEMPFAIL) maps to overall BLOCKED (exit code 2) with code="host_busy"
    repo_75 = _init_git_repo(tmp_path / "repo_exit75", branch="main")
    reg_75 = _write_quality_repo(
        repo_75,
        registry={
            "schema_version": 1,
            "providers": [
                {
                    "id": "core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr"],
                }
            ],
        },
        manifests={
            "python-quality.json": {
                "schema_version": 1,
                "capabilities": {
                    "test": [sys.executable, "-c", "import sys; sys.exit(75)"]
                },
                "profiles": {"pr": ["test"]},
            }
        },
    )
    _commit_all(repo_75, "Init exit 75 repo")
    proc_75 = _run_vpr(repo_75, [str(reg_75), "--profile", "pr", "--execute"])
    assert proc_75.returncode == 2, proc_75.stdout + proc_75.stderr
    payload_75 = json.loads(proc_75.stdout)
    assert payload_75["status"] == "BLOCKED"
    prov_75 = payload_75["aggregated"]["providers"][0]
    assert prov_75["status"] == "BLOCKED"
    assert any(
        isinstance(b, dict) and b.get("code") == "host_busy"
        for b in prov_75["blockers"]
    )

    # 4. OOM-guard SIGKILL (-9 with PID-matched rule_b_critical entry) maps to BLOCKED (exit 2)
    repo_oom = _init_git_repo(tmp_path / "repo_oom_sigkill", branch="main")
    oom_log = tmp_path / "d3nexus-oom-guard.jsonl"
    sigkill_script = (
        "import datetime, json, os, signal\n"
        "from pathlib import Path\n"
        "rec = {\n"
        "    'timestamp': datetime.datetime.now(datetime.timezone.utc).isoformat(),\n"
        "    'event_kind': 'kill_rule_b',\n"
        "    'rule': 'rule_b_critical',\n"
        "    'pid': os.getpid(),\n"
        "    'pgid': os.getpgrp(),\n"
        "    'killed_pids': [os.getpid()],\n"
        "    'command': 'pytest',\n"
        "    'host_snapshot': {'swap_free_gb': 4.4},\n"
        "}\n"
        "with Path(os.environ['D3NEXUS_OOM_GUARD_LOG']).open('a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps(rec) + '\\n')\n"
        "    fh.flush()\n"
        "os.kill(os.getpid(), signal.SIGKILL)\n"
    )
    reg_oom = _write_quality_repo(
        repo_oom,
        registry={
            "schema_version": 1,
            "providers": [
                {
                    "id": "core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr"],
                }
            ],
        },
        manifests={
            "python-quality.json": {
                "schema_version": 1,
                "capabilities": {"test": [sys.executable, "-c", sigkill_script]},
                "profiles": {"pr": ["test"]},
            }
        },
    )
    _commit_all(repo_oom, "Init OOM SIGKILL repo")
    proc_oom = _run_vpr(
        repo_oom,
        [str(reg_oom), "--profile", "pr", "--execute"],
        extra_env={
            "D3NEXUS_OOM_GUARD_LOG": str(oom_log),
            "D3NEXUS_SIMULATE_FREE_DISK_GB": "4.4",
            "D3NEXUS_SIMULATE_SWAP_USED_GB": "2.5",
        },
    )
    assert proc_oom.returncode == 2, proc_oom.stdout + proc_oom.stderr
    payload_oom = json.loads(proc_oom.stdout)
    assert payload_oom["status"] == "BLOCKED"
    prov_oom = payload_oom["aggregated"]["providers"][0]
    assert prov_oom["status"] == "BLOCKED"
    assert any(
        isinstance(b, dict) and b.get("code") == "host_low_swap_disk"
        for b in prov_oom["blockers"]
    )

    # 5. Web runner parity: exit 75 -> host_busy BLOCKED and all-NOT_APPLICABLE -> applicability evidence
    vwq = _load_module("validate_web_quality", WEB_SCRIPT)
    web_75_manifest = {
        "schema_version": 1,
        "capabilities": {
            "type_check": [sys.executable, "-c", "print('ok')"],
            "lint": [sys.executable, "-c", "import sys; sys.exit(75)"],
            "test_unit": [sys.executable, "-c", "print('ok')"],
        },
        "profiles": {"pr": ["type_check", "lint", "test_unit"]},
    }
    web_75_res = vwq.run_capabilities(
        config=web_75_manifest,
        profile="pr",
        repository_sha=_git(repo_75, "rev-parse", "HEAD"),
        repo_root=repo_75,
        host_slot_count=0,
        check_watchdog_evidence=False,
    )
    assert web_75_res["status"] == "BLOCKED"
    assert any(
        isinstance(b, dict) and b.get("code") == "host_busy"
        for b in web_75_res["blockers"]
    )

    web_na_manifest = {
        "schema_version": 1,
        "capabilities": {
            "type_check": [
                sys.executable,
                "-c",
                "print('NOT_APPLICABLE: diff=n/a (0 lines)')",
            ],
            "lint": [
                sys.executable,
                "-c",
                "print('NOT_APPLICABLE: diff=n/a (0 lines)')",
            ],
            "test_unit": [
                sys.executable,
                "-c",
                "print('NOT_APPLICABLE: diff=n/a (0 lines)')",
            ],
        },
        "profiles": {"pr": ["type_check", "lint", "test_unit"]},
    }
    web_na_res = vwq.run_capabilities(
        config=web_na_manifest,
        profile="pr",
        repository_sha=_git(repo_opt, "rev-parse", "HEAD"),
        repo_root=repo_opt,
        host_slot_count=0,
        check_watchdog_evidence=False,
    )
    assert web_na_res["status"] == "NOT_APPLICABLE"
    assert any(
        isinstance(ev, dict) and ev.get("type") == "applicability"
        for ev in web_na_res["evidence"]
    )

    # 6. Legacy manifest/registry validation BLOCKED outcomes preserve exit code 1
    repo_empty = _init_git_repo(tmp_path / "repo_empty_providers", branch="main")
    reg_empty = _write_quality_repo(
        repo_empty,
        registry={"schema_version": 1, "providers": []},
        manifests={},
    )
    _commit_all(repo_empty, "Init empty providers repo")
    proc_empty = _run_vpr(repo_empty, [str(reg_empty), "--profile", "pr", "--execute"])
    assert proc_empty.returncode == 1, proc_empty.stdout + proc_empty.stderr
    payload_empty = json.loads(proc_empty.stdout)
    assert payload_empty["status"] == "BLOCKED"
    assert any(
        isinstance(f, dict) and f.get("code") == "empty_providers"
        for f in payload_empty.get("findings", [])
    )

    repo_missing_cap = _init_git_repo(tmp_path / "repo_missing_cap", branch="main")
    reg_missing_cap = _write_quality_repo(
        repo_missing_cap,
        registry={
            "schema_version": 1,
            "providers": [
                {
                    "id": "core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["epic"],
                }
            ],
        },
        manifests={
            "python-quality.json": {
                "schema_version": 1,
                "capabilities": {"test": [sys.executable, "-c", "print('ok')"]},
                "profiles": {"epic": ["test"]},
            }
        },
    )
    _commit_all(repo_missing_cap, "Init missing mandatory capability repo")
    proc_missing_cap = _run_vpr(
        repo_missing_cap, [str(reg_missing_cap), "--profile", "epic", "--execute"]
    )
    assert proc_missing_cap.returncode == 1, (
        proc_missing_cap.stdout + proc_missing_cap.stderr
    )
    payload_missing_cap = json.loads(proc_missing_cap.stdout)
    assert payload_missing_cap["status"] == "BLOCKED"
    prov_missing_cap = payload_missing_cap["aggregated"]["providers"][0]
    assert any(
        isinstance(b, dict) and b.get("code") == "missing_architecture_authority"
        for b in prov_missing_cap.get("blockers", [])
    )


@pytest.mark.parametrize(
    ("start", "merged", "expected"),
    [
        ("develop", None, "develop"),
        ("main", None, "main"),
        ("shared", None, "develop"),
        ("develop", "main", None),
        (None, None, None),
    ],
    ids=[
        "branch-off-develop",
        "hotfix-off-main",
        "branch-off-the-shared-commit",
        "branch-holding-both-trunks",
        "on-a-trunk",
    ],
)
def test_two_local_trunks_resolve_to_the_one_the_branch_forked_from(
    tmp_path: Path, start: str | None, merged: str | None, expected: str | None
) -> None:
    """With main and develop and no configured base, the nearer fork point decides."""
    vpr = _load_module("verify_polyglot_registry", VERIFY_SCRIPT)
    repo = _init_git_repo(tmp_path / "repo", branch="main")
    (repo / "shared.txt").write_text("1\n", encoding="utf-8")
    _commit_all(repo, "Shared commit")
    _git(repo, "branch", "shared")
    _git(repo, "branch", "develop")
    for trunk in ("main", "develop"):
        _git(repo, "checkout", "-q", trunk)
        (repo / f"{trunk}.txt").write_text("1\n", encoding="utf-8")
        _commit_all(repo, f"Only on {trunk}")
    if start is not None:
        _git(repo, "checkout", "-q", "-b", "work", start)
        (repo / "work.txt").write_text("1\n", encoding="utf-8")
        _commit_all(repo, "Work")
    if merged is not None:
        _git(repo, "merge", "-q", "--no-edit", merged)

    resolved, error = vpr.resolve_default_base_ref(repo, {}, None)

    assert resolved == expected
    assert (error is None) == (expected is not None)


def test_qgcch_fr_04_unresolved_base_ref_blocked_and_failure_attribution_hints(
    tmp_path: Path,
) -> None:
    """[QGCCH-FR-04] [Tier C - Integration] verify_polyglot_registry fails closed with
    BLOCKED unresolved_base_ref on ambiguous dual trunks and emits BRANCH_HISTORY_HINT
    and KIT_PROVENANCE_HINT on failures.
    """
    # (a) Ambiguous dual local trunks (main + develop) without config or origin/HEAD
    repo_a = _init_git_repo(tmp_path / "repo_dual_trunk", branch="main")
    marker_a = tmp_path / "should_not_execute.txt"
    reg_a = _write_quality_repo(
        repo_a,
        registry={
            "schema_version": 1,
            "providers": [
                {
                    "id": "core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr"],
                }
            ],
        },
        manifests={
            "python-quality.json": {
                "schema_version": 1,
                "capabilities": {
                    "lint": [
                        sys.executable,
                        "-c",
                        f"from pathlib import Path; Path({str(marker_a)!r}).write_text('ran')",
                    ]
                },
                "profiles": {"pr": ["lint"]},
            }
        },
    )
    _commit_all(repo_a, "Init main")
    _git(repo_a, "branch", "develop")

    proc_a = _run_vpr(repo_a, [str(reg_a), "--profile", "pr", "--execute"])
    assert proc_a.returncode == 2, proc_a.stdout + proc_a.stderr
    payload_a = json.loads(proc_a.stdout)
    assert payload_a["status"] == "BLOCKED"
    assert payload_a["aggregated"] is None
    assert any(
        isinstance(f, dict) and f.get("code") == "unresolved_base_ref"
        for f in payload_a.get("findings", [])
    )
    assert isinstance(payload_a.get("kit_provenance"), dict)
    assert payload_a["kit_provenance"]["name"] == "d3nexus"
    assert payload_a["kit_provenance"]["version"] == _expected_kit_version()
    assert not marker_a.exists()

    # (b) Feature branch modifying pkg/calc.py whose failing test output references
    # pkg/calc.py and _resolve_d3nexus_kit / D3NEXUS_KIT
    repo_b = _init_git_repo(tmp_path / "repo_fail_hints", branch="main")
    (repo_b / "pkg").mkdir(parents=True, exist_ok=True)
    (repo_b / "pkg" / "calc.py").write_text(
        "def add(a, b): return a + b\n", encoding="utf-8"
    )
    fail_script = (
        "import sys\n"
        "print('FAILED tests/test_calc.py::test_add - AssertionError in pkg/calc.py:1')\n"
        "print('Note: _resolve_d3nexus_kit failed to match D3NEXUS_KIT contract')\n"
        "sys.exit(1)\n"
    )
    reg_b = _write_quality_repo(
        repo_b,
        registry={
            "schema_version": 1,
            "providers": [
                {
                    "id": "core",
                    "skill": "d3nexus:python-quality-check",
                    "required": True,
                    "profiles": ["pr"],
                }
            ],
        },
        manifests={
            "python-quality.json": {
                "schema_version": 1,
                "capabilities": {"test": [sys.executable, "-c", fail_script]},
                "profiles": {"pr": ["test"]},
            }
        },
    )
    _commit_all(repo_b, "Base main commit")
    _git(repo_b, "checkout", "-q", "-b", "epic/calc-fix")
    (repo_b / "pkg" / "calc.py").write_text(
        "def add(a, b): return a - b\n", encoding="utf-8"
    )
    _commit_all(repo_b, "[CALC] Modify pkg/calc.py")

    proc_b = _run_vpr(
        repo_b,
        [str(reg_b), "--profile", "pr", "--execute", "--compact", "--base-ref", "main"],
    )
    assert proc_b.returncode == 1, proc_b.stdout + proc_b.stderr
    out_b = proc_b.stdout
    assert "GATE_FAIL: core:test" in out_b
    assert "BRANCH_HISTORY_HINT:" in out_b
    assert "pkg/calc.py" in out_b
    assert "KIT_PROVENANCE_HINT:" in out_b
    assert f"d3nexus@{_expected_kit_version()}" in out_b
    assert out_b.index("GATE_FAIL:") < out_b.index("BRANCH_HISTORY_HINT:")
    assert out_b.index("GATE_FAIL:") < out_b.index("KIT_PROVENANCE_HINT:")

    # (a2) Explicit missing --base-ref fails closed with unresolved_base_ref
    proc_missing_base = _run_vpr(
        repo_b,
        [str(reg_b), "--profile", "pr", "--execute", "--base-ref", "does-not-exist"],
    )
    assert proc_missing_base.returncode == 2
    payload_missing = json.loads(proc_missing_base.stdout)
    assert payload_missing["status"] == "BLOCKED"
    assert any(
        isinstance(f, dict) and f.get("code") == "unresolved_base_ref"
        for f in payload_missing.get("findings", [])
    )

    # (c) Failure whose log references unrelated paths emits FAILURE_ATTRIBUTION_RULE
    vpr = _load_module("verify_polyglot_registry", VERIFY_SCRIPT)
    fallback_hint = vpr._format_branch_history_hint(
        repo_b, "main", ["FAILED other/unrelated.py::test_x"]
    )
    assert fallback_hint.startswith("FAILURE_ATTRIBUTION_RULE:")
    sibling_hint = vpr._format_branch_history_hint(
        repo_b, "main", ["FAILED pkg/other.py::test_sibling"]
    )
    assert sibling_hint.startswith("BRANCH_HISTORY_HINT:")
    assert "pkg/calc.py" in sibling_hint


@pytest.mark.parametrize(
    ("module_name", "module_path"),
    [
        ("verify_polyglot_registry", VERIFY_SCRIPT),
        ("validate_web_quality", WEB_SCRIPT),
    ],
)
def test_runner_not_applicable_codes_follow_the_provider_contract_set(
    module_name: str, module_path: Path
) -> None:
    """Both runners pass through exactly the codes `validate_quality_contract` accepts."""
    contract = _load_module(
        "validate_quality_contract", QC_SCRIPTS / "validate_quality_contract.py"
    )
    runner = _load_module(module_name, module_path)

    def _resolved_code(raw_code: str) -> str:
        body = json.dumps(
            {
                "status": "NOT_APPLICABLE",
                "not_applicable_reason": {"code": raw_code, "detail": "nothing to do"},
            }
        )
        is_na, code, detail = runner._parse_not_applicable_output(body)
        assert (is_na, detail) == (True, "nothing to do")
        return str(code)

    for accepted in sorted(contract.VALID_NOT_APPLICABLE_CODES):
        assert _resolved_code(accepted) == accepted
    for rejected in (
        "platform_absent",
        "feature_disabled",
        "profile_excluded",
        "made_up",
    ):
        assert rejected not in contract.VALID_NOT_APPLICABLE_CODES
        assert _resolved_code(rejected) == "scope_unmodified"


@pytest.mark.parametrize("script", [VERIFY_SCRIPT, WEB_SCRIPT], ids=lambda p: p.name)
def test_runner_script_starts_from_a_foreign_working_directory(
    script: Path, tmp_path: Path
) -> None:
    """Sibling-script imports resolve from the script's own directory, not the cwd."""
    proc = subprocess.run(
        [sys.executable, str(script), "--help"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
        env=_base_env(),
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("usage:"), proc.stdout
