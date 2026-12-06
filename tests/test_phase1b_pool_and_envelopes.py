"""Phase 1B TDD suite: Cluster C2 (Worker Pool Isolation, Envelope Canonicalization, External Locks & Merge Scope).

Covers observations: #0054, #2070, #2106, #2110, #2205, #2214, #2283, #2294, #2301.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

import pytest  # type: ignore[import-not-found,unused-ignore]

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
IMPL_SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
for _p in (SCRIPTS_DIR, IMPL_SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _state_envelope  # noqa: E402
import dev_config  # noqa: E402
import manage_worker_pool  # noqa: E402
import persona_config as pc  # noqa: E402
import resume_context  # noqa: E402
import sync_task_status  # noqa: E402

POOL_SCRIPT = IMPL_SCRIPTS_DIR / "manage_worker_pool.py"
RUN_TASK_CHECKS_SCRIPT = IMPL_SCRIPTS_DIR / "run_task_checks.py"
SYNC_TASK_SCRIPT = IMPL_SCRIPTS_DIR / "sync_task_status.py"
RESUME_SCRIPT = SCRIPTS_DIR / "resume_context.py"
DEV_CONFIG_SCRIPT = SCRIPTS_DIR / "dev_config.py"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _isolated_env(tmp_path: Path, **extra: str) -> dict[str, str]:
    home = tmp_path / "isolated_home"
    home.mkdir(parents=True, exist_ok=True)
    lock_dir = tmp_path / "external_locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.pop("PYTEST_CURRENT_TEST", None)
    env.pop("VERIFY_SH_ACTIVE", None)
    env["HOME"] = str(home)
    env["REAL_HOME"] = str(home)
    env["D3NEXUS_LOCK_DIR"] = str(lock_dir)
    env["WORKSPACE_ROOT"] = str(tmp_path)
    env.update(extra)
    return env


def _run_cli(
    cwd: Path, cmd: list[str], env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", *cmd],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _seed_packaged_epic_repo(
    tmp_path: Path,
    *,
    epic_dir: str = "studio_llm_quota",
    epic_slug: str = "studio_llm_quota",
    tasks: tuple[str, ...] = ("task_01", "task_02"),
) -> tuple[Path, Path]:
    """Create a real git repo + epic worktree with runnable task contracts and BDD coverage."""
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "phase1b@example.com")
    _git(repo, "config", "user.name", "Phase 1B Tester")

    (repo / ".gitignore").write_text(
        "build/\n.worktrees/\n.devtool/.memory.lock\n.devtool/state/\n.devtool/logs/\n.devtool/assistant_state.md\n__pycache__/\n*.pyc\n",
        encoding="utf-8",
    )
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "tests").mkdir(parents=True, exist_ok=True)

    epic_path = repo / ".devtool" / "epic" / epic_dir
    features_path = repo / ".devtool" / "features"
    epic_path.mkdir(parents=True, exist_ok=True)
    features_path.mkdir(parents=True, exist_ok=True)

    (epic_path / f"{epic_dir}.md").write_text(
        f"# Epic: {epic_dir}\n\n"
        f"- **Epic**: `{epic_slug}`\n"
        "- **Status**: Stage 3\n\n"
        "Integration test roots: tests\n",
        encoding="utf-8",
    )

    gherkin_blocks: list[str] = []
    for idx, task_id in enumerate(tasks, start=1):
        mod_rel = f"src/mod_{idx}.py"
        test_rel = f"tests/test_mod_{idx}.py"
        scen_id = f"P1B-HP-0{idx}"
        (repo / mod_rel).write_text(
            f"def val_{idx}() -> int:\n    return 0\n", encoding="utf-8"
        )
        (repo / test_rel).write_text(
            f"# {scen_id}\n"
            f"from src.mod_{idx} import val_{idx}\n\n"
            f"def test_val_{idx}() -> None:\n"
            f"    assert val_{idx}() >= 0\n",
            encoding="utf-8",
        )
        gherkin_blocks.append(
            f"Scenario: [{scen_id}] [Tier A - Unit] Verify {task_id}\n"
            "  Given module exists\n"
            "  Then value is non-negative\n"
        )
        task_md = (
            "---\n"
            f'id: "{task_id}"\n'
            'status: "todo"\n'
            f'epic: "{epic_slug}"\n'
            'modified: "2026-12-06T00:00:00Z"\n'
            "completedAt: null\n"
            "---\n\n"
            f"# {task_id}\n\n"
            f"- **Covers**: {scen_id}\n\n"
            "## Files\n\n"
            "Allowed files:\n"
            f"- `{mod_rel}`\n"
            f"- `{test_rel}`\n\n"
            "## Verification\n\n"
            "RED: n/a — baseline module seeded for pool isolation test\n\n"
            "| ID | Phase | Command | Expect | Needs |\n"
            "|----|-------|---------|--------|-------|\n"
            f'| V1 | TIER-C | `python3 -c "import pathlib, sys; sys.path.insert(0, \'.\'); from src.mod_{idx} import val_{idx}; assert val_{idx}() >= 1; p = pathlib.Path(\'build/res_{idx}.xml\'); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(\'<testsuite tests=\\"1\\"><testcase classname=\\"tests.test_mod_{idx}\\" name=\\"{scen_id}\\"/></testsuite>\')"` | exit 0; results build/res_{idx}.xml | — |\n\n'
            "## Definition of Done\n\n"
            f"- [ ] Deliver `{mod_rel}`\n"
        )
        (epic_path / f"{task_id}.md").write_text(task_md, encoding="utf-8")
        (features_path / f"{task_id}.md").write_text(task_md, encoding="utf-8")

    (epic_path / "bdd_scenarios.md").write_text(
        "# BDD Scenarios\n\n```gherkin\n" + "\n".join(gherkin_blocks) + "```\n",
        encoding="utf-8",
    )

    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[TOOLS] Seed packaged epic")

    epic_wt = repo / ".worktrees" / epic_dir
    _git(repo, "worktree", "add", "-q", "-b", f"epic/{epic_slug}", str(epic_wt), "main")
    return repo, epic_wt


def test_durable_review_state_and_fallback_when_heartbeat_wiped(
    tmp_path: Path,
) -> None:
    """[#0054, #2070, #2283] Durable <task_id>.review_state.json persists across sync/triage and restores wiped heartbeats."""
    env = _isolated_env(tmp_path)
    repo, epic_wt = _seed_packaged_epic_repo(tmp_path)

    assert (
        _run_cli(
            epic_wt,
            [
                str(POOL_SCRIPT),
                "init",
                "--epic-dir",
                "studio_llm_quota",
                "--epic-slug",
                "studio_llm_quota",
                "--pool-size",
                "2",
            ],
            env,
        ).returncode
        == 0
    )

    slot1 = manage_worker_pool.get_slot_path(repo, "studio_llm_quota", 1)
    assert (
        _run_cli(
            epic_wt,
            [
                str(POOL_SCRIPT),
                "sync",
                "--epic-dir",
                "studio_llm_quota",
                "--epic-slug",
                "studio_llm_quota",
                "--slot",
                "1",
                "--task",
                "task_01",
                "--status",
                "working",
            ],
            env,
        ).returncode
        == 0
    )

    (slot1 / "src" / "mod_1.py").write_text(
        "def val_1() -> int:\n    return 1\n", encoding="utf-8"
    )
    assert (
        _run_cli(
            slot1,
            [
                str(RUN_TASK_CHECKS_SCRIPT),
                "verify",
                ".devtool/epic/studio_llm_quota/task_01.md",
            ],
            env,
        ).returncode
        == 0
    )

    # Enter Review Pass 1 -> must persist .devtool/epic/<epic_dir>/evidence/pool/task_01.review_state.json
    rev_res = _run_cli(
        epic_wt,
        [
            str(POOL_SCRIPT),
            "sync",
            "--epic-dir",
            "studio_llm_quota",
            "--epic-slug",
            "studio_llm_quota",
            "--slot",
            "1",
            "--task",
            "task_01",
            "--status",
            "review",
        ],
        env,
    )
    assert rev_res.returncode == 0, rev_res.stderr

    durable_file = (
        slot1
        / ".devtool"
        / "epic"
        / "studio_llm_quota"
        / "evidence"
        / "pool"
        / "task_01.review_state.json"
    )
    assert durable_file.is_file(), f"Missing durable review state at {durable_file}"
    durable_p1 = json.loads(durable_file.read_text(encoding="utf-8"))
    assert {
        "slot",
        "task_id",
        "pass1_tree_sha",
        "pass1_head_sha",
        "pass1_blockers",
        "review_passes_used",
        "fix_passes_used",
        "triage_fix",
        "updated_at",
    } <= set(durable_p1.keys())
    assert durable_p1["slot"] == 1
    assert durable_p1["task_id"] == "task_01"
    assert durable_p1["review_passes_used"] == 1
    assert durable_p1["fix_passes_used"] == 0
    pass1_sha = durable_p1["pass1_tree_sha"]
    assert isinstance(pass1_sha, str) and len(pass1_sha) >= 7
    assert durable_p1["triage_fix"] is None

    # Enter Fix Pass 1 with a blocker
    blocker_path = tmp_path / "blockers.json"
    blocker_path.write_text(
        json.dumps(
            [{"id": "BLK-1", "category": "BDD_VIOLATION", "summary": "Return 2"}]
        ),
        encoding="utf-8",
    )
    fix_res = _run_cli(
        epic_wt,
        [
            str(POOL_SCRIPT),
            "sync",
            "--epic-dir",
            "studio_llm_quota",
            "--epic-slug",
            "studio_llm_quota",
            "--slot",
            "1",
            "--task",
            "task_01",
            "--status",
            "working",
            "--no-reset",
            "--blockers-file",
            str(blocker_path),
        ],
        env,
    )
    assert fix_res.returncode == 0, fix_res.stderr
    durable_fix = json.loads(durable_file.read_text(encoding="utf-8"))
    assert durable_fix["fix_passes_used"] == 1
    assert durable_fix["pass1_tree_sha"] == pass1_sha
    assert durable_fix["pass1_blockers"][0]["id"] == "BLK-1"

    # Apply small surgical fix and re-run verify + check DoD
    (slot1 / "src" / "mod_1.py").write_text(
        "def val_1() -> int:\n    return 2\n", encoding="utf-8"
    )
    t1_slot = slot1 / ".devtool" / "epic" / "studio_llm_quota" / "task_01.md"
    t1_slot.write_text(
        t1_slot.read_text(encoding="utf-8").replace("- [ ] ", "- [x] "),
        encoding="utf-8",
    )
    assert (
        _run_cli(
            slot1,
            [
                str(RUN_TASK_CHECKS_SCRIPT),
                "verify",
                ".devtool/epic/studio_llm_quota/task_01.md",
            ],
            env,
        ).returncode
        == 0
    )

    # Simulate total wipe of `slots` inside both .heartbeat.json mirrors!
    for base in (repo, epic_wt):
        hb_f = base / ".devtool" / "state" / "studio_llm_quota.heartbeat.json"
        if hb_f.is_file():
            data = json.loads(hb_f.read_text(encoding="utf-8"))
            data["slots"] = {}
            hb_f.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    # triage-fix MUST fall back to task_01.review_state.json and restore slot-1 counters
    triage_res = _run_cli(
        epic_wt,
        [
            str(POOL_SCRIPT),
            "triage-fix",
            "--epic-dir",
            "studio_llm_quota",
            "--epic-slug",
            "studio_llm_quota",
            "--slot",
            "1",
            "--task",
            "task_01",
        ],
        env,
    )
    assert triage_res.returncode == 0, triage_res.stderr
    triage_json = json.loads(triage_res.stdout)
    assert triage_json["tier1_status"] == "ELIGIBLE_FOR_SHORT_CIRCUIT"
    assert triage_json["pass1_tree_sha"] == pass1_sha

    durable_after_triage = json.loads(durable_file.read_text(encoding="utf-8"))
    assert (
        durable_after_triage["triage_fix"]["tier1_status"]
        == "ELIGIBLE_FOR_SHORT_CIRCUIT"
    )

    restored_hb = _state_envelope.read_epic_heartbeat(repo, "studio_llm_quota")
    assert restored_hb["slots"]["slot-1"]["pass1_tree_sha"] == pass1_sha
    assert restored_hb["slots"]["slot-1"]["fix_passes_used"] == 1

    # Wipe `slots` in heartbeat AGAIN before finalize-slot --mode tier2-short-circuit!
    for base in (repo, epic_wt):
        hb_f = base / ".devtool" / "state" / "studio_llm_quota.heartbeat.json"
        if hb_f.is_file():
            data = json.loads(hb_f.read_text(encoding="utf-8"))
            data["slots"] = {}
            hb_f.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    fin_res = _run_cli(
        epic_wt,
        [
            str(POOL_SCRIPT),
            "finalize-slot",
            "--epic-dir",
            "studio_llm_quota",
            "--epic-slug",
            "studio_llm_quota",
            "--slot",
            "1",
            "--task",
            "task_01",
            "--mode",
            "tier2-short-circuit",
            "--risk-level",
            "LOW",
            "--rationale",
            "Surgical 1-line constant update",
        ],
        env,
    )
    assert fin_res.returncode == 0, f"stdout={fin_res.stdout}\nstderr={fin_res.stderr}"
    assert json.loads(fin_res.stdout)["ok"] is True


def test_sync_review_refuses_rebaseline_without_force_and_triage_error_is_safe(
    tmp_path: Path,
) -> None:
    """[#2070, #2205] sync --status review refuses post-fix re-baseline unless --force-rebaseline, and triage-fix error warns against sync --status review."""
    env = _isolated_env(tmp_path)
    repo, epic_wt = _seed_packaged_epic_repo(tmp_path)

    assert (
        _run_cli(
            epic_wt,
            [
                str(POOL_SCRIPT),
                "init",
                "--epic-dir",
                "studio_llm_quota",
                "--epic-slug",
                "studio_llm_quota",
                "--pool-size",
                "1",
            ],
            env,
        ).returncode
        == 0
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "studio_llm_quota", 1)
    assert (
        _run_cli(
            epic_wt,
            [
                str(POOL_SCRIPT),
                "sync",
                "--epic-dir",
                "studio_llm_quota",
                "--epic-slug",
                "studio_llm_quota",
                "--slot",
                "1",
                "--task",
                "task_01",
                "--status",
                "working",
            ],
            env,
        ).returncode
        == 0
    )
    (slot1 / "src" / "mod_1.py").write_text(
        "def val_1() -> int:\n    return 1\n", encoding="utf-8"
    )
    assert (
        _run_cli(
            epic_wt,
            [
                str(POOL_SCRIPT),
                "sync",
                "--epic-dir",
                "studio_llm_quota",
                "--epic-slug",
                "studio_llm_quota",
                "--slot",
                "1",
                "--task",
                "task_01",
                "--status",
                "review",
            ],
            env,
        ).returncode
        == 0
    )

    durable_file = (
        slot1
        / ".devtool"
        / "epic"
        / "studio_llm_quota"
        / "evidence"
        / "pool"
        / "task_01.review_state.json"
    )
    orig_sha = json.loads(durable_file.read_text(encoding="utf-8"))["pass1_tree_sha"]

    # Mutate slot tree (post-fix edit) AND wipe heartbeat slots to mimic lost counters
    (slot1 / "src" / "mod_1.py").write_text(
        "def val_1() -> int:\n    return 99\n", encoding="utf-8"
    )
    for base in (repo, epic_wt):
        hb_f = base / ".devtool" / "state" / "studio_llm_quota.heartbeat.json"
        if hb_f.is_file():
            data = json.loads(hb_f.read_text(encoding="utf-8"))
            data["slots"] = {}
            hb_f.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    # Attempting sync --status review without --force-rebaseline MUST fail with exit 2!
    bad_rebaseline = _run_cli(
        epic_wt,
        [
            str(POOL_SCRIPT),
            "sync",
            "--epic-dir",
            "studio_llm_quota",
            "--epic-slug",
            "studio_llm_quota",
            "--slot",
            "1",
            "--task",
            "task_01",
            "--status",
            "review",
        ],
        env,
    )
    assert bad_rebaseline.returncode == 2, bad_rebaseline.stdout + bad_rebaseline.stderr
    assert (
        json.loads(durable_file.read_text(encoding="utf-8"))["pass1_tree_sha"]
        == orig_sha
    )

    # Explicit --force-rebaseline succeeds and captures new tree SHA
    forced = _run_cli(
        epic_wt,
        [
            str(POOL_SCRIPT),
            "sync",
            "--epic-dir",
            "studio_llm_quota",
            "--epic-slug",
            "studio_llm_quota",
            "--slot",
            "1",
            "--task",
            "task_01",
            "--status",
            "review",
            "--force-rebaseline",
        ],
        env,
    )
    assert forced.returncode == 0, forced.stderr
    new_sha = json.loads(durable_file.read_text(encoding="utf-8"))["pass1_tree_sha"]
    assert new_sha != orig_sha

    # Now delete durable_file AND clear pass1_tree_sha in heartbeat -> triage-fix must emit safe error
    durable_file.unlink()
    for base in (repo, epic_wt):
        hb_f = base / ".devtool" / "state" / "studio_llm_quota.heartbeat.json"
        if hb_f.is_file():
            data = json.loads(hb_f.read_text(encoding="utf-8"))
            data["slots"] = {
                "slot-1": {
                    "status": "working",
                    "task_id": "task_01",
                    "review_passes_used": 1,
                    "fix_passes_used": 1,
                    "pass1_tree_sha": None,
                }
            }
            hb_f.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    missing_triage = _run_cli(
        epic_wt,
        [
            str(POOL_SCRIPT),
            "triage-fix",
            "--epic-dir",
            "studio_llm_quota",
            "--epic-slug",
            "studio_llm_quota",
            "--slot",
            "1",
            "--task",
            "task_01",
        ],
        env,
    )
    assert missing_triage.returncode == 1
    err = missing_triage.stderr
    assert "run sync --status review first" not in err
    assert "NEVER" in err or "do NOT" in err
    assert "0-diff" in err or "short-circuit" in err
    assert (
        ".devtool/epic/studio_llm_quota/evidence/pool/task_01.review_state.json" in err
    )


def test_two_slot_finalize_and_state_sync_preserve_sibling_and_monotonic_generation(
    tmp_path: Path,
) -> None:
    """[#0054, #2106, #2205, #2283, #2294] Finalizing slot-1 + resume_context --state + run_task_checks on an underscore-slug epic preserves slot-2 verbatim and keeps generation monotonic."""
    env = _isolated_env(tmp_path)
    repo, epic_wt = _seed_packaged_epic_repo(tmp_path)

    assert (
        _run_cli(
            epic_wt,
            [
                str(POOL_SCRIPT),
                "init",
                "--epic-dir",
                "studio_llm_quota",
                "--epic-slug",
                "studio_llm_quota",
                "--pool-size",
                "2",
                "--wave",
                "1",
            ],
            env,
        ).returncode
        == 0
    )

    slot1 = manage_worker_pool.get_slot_path(repo, "studio_llm_quota", 1)
    slot2 = manage_worker_pool.get_slot_path(repo, "studio_llm_quota", 2)

    for slot_num, task_id, slot_dir, mod_idx in (
        (1, "task_01", slot1, 1),
        (2, "task_02", slot2, 2),
    ):
        assert (
            _run_cli(
                epic_wt,
                [
                    str(POOL_SCRIPT),
                    "sync",
                    "--epic-dir",
                    "studio_llm_quota",
                    "--epic-slug",
                    "studio_llm_quota",
                    "--slot",
                    str(slot_num),
                    "--task",
                    task_id,
                    "--status",
                    "working",
                    "--wave",
                    "1",
                ],
                env,
            ).returncode
            == 0
        )
        (slot_dir / "src" / f"mod_{mod_idx}.py").write_text(
            f"def val_{mod_idx}() -> int:\n    return 1\n", encoding="utf-8"
        )
        t_md = slot_dir / ".devtool" / "epic" / "studio_llm_quota" / f"{task_id}.md"
        t_md.write_text(
            t_md.read_text(encoding="utf-8").replace("- [ ] ", "- [x] "),
            encoding="utf-8",
        )
        assert (
            _run_cli(
                slot_dir,
                [
                    str(RUN_TASK_CHECKS_SCRIPT),
                    "verify",
                    f".devtool/epic/studio_llm_quota/{task_id}.md",
                ],
                env,
            ).returncode
            == 0
        )
        assert (
            _run_cli(
                epic_wt,
                [
                    str(POOL_SCRIPT),
                    "sync",
                    "--epic-dir",
                    "studio_llm_quota",
                    "--epic-slug",
                    "studio_llm_quota",
                    "--slot",
                    str(slot_num),
                    "--task",
                    task_id,
                    "--status",
                    "review",
                    "--wave",
                    "1",
                ],
                env,
            ).returncode
            == 0
        )

    # Put slot-2 through Fix Pass 1 + run_task_checks + triage-fix BEFORE slot-1 finalizes
    blk_file = tmp_path / "slot2_blk.json"
    blk_file.write_text(
        json.dumps(
            [{"id": "BLK-2", "category": "BDD_VIOLATION", "summary": "Return 5"}]
        ),
        encoding="utf-8",
    )
    assert (
        _run_cli(
            epic_wt,
            [
                str(POOL_SCRIPT),
                "sync",
                "--epic-dir",
                "studio_llm_quota",
                "--epic-slug",
                "studio_llm_quota",
                "--slot",
                "2",
                "--task",
                "task_02",
                "--status",
                "working",
                "--no-reset",
                "--blockers-file",
                str(blk_file),
            ],
            env,
        ).returncode
        == 0
    )
    (slot2 / "src" / "mod_2.py").write_text(
        "def val_2() -> int:\n    return 5\n", encoding="utf-8"
    )
    assert (
        _run_cli(
            slot2,
            [
                str(RUN_TASK_CHECKS_SCRIPT),
                "verify",
                ".devtool/epic/studio_llm_quota/task_02.md",
            ],
            env,
        ).returncode
        == 0
    )
    triage_s2 = _run_cli(
        epic_wt,
        [
            str(POOL_SCRIPT),
            "triage-fix",
            "--epic-dir",
            "studio_llm_quota",
            "--epic-slug",
            "studio_llm_quota",
            "--slot",
            "2",
            "--task",
            "task_02",
        ],
        env,
    )
    assert triage_s2.returncode == 0, triage_s2.stderr

    hb_before = _state_envelope.read_epic_heartbeat(repo, "studio_llm_quota")
    gen_before = hb_before["generation"]
    slot2_before = dict(hb_before["slots"]["slot-2"])
    assert gen_before >= 6
    assert slot2_before["pass1_tree_sha"] is not None
    assert slot2_before["last_triage"]["tier1_status"] == "ELIGIBLE_FOR_SHORT_CIRCUIT"

    # Finalize slot-1 (triggers sync_task_status inside slot-1 + git merge into epic_wt!)
    fin_s1 = _run_cli(
        epic_wt,
        [
            str(POOL_SCRIPT),
            "finalize-slot",
            "--epic-dir",
            "studio_llm_quota",
            "--epic-slug",
            "studio_llm_quota",
            "--slot",
            "1",
            "--task",
            "task_01",
            "--mode",
            "pass1-approved",
            "--wave",
            "1",
        ],
        env,
    )
    assert fin_s1.returncode == 0, f"stdout={fin_s1.stdout}\nstderr={fin_s1.stderr}"

    # Run resume_context.py --state right after slot-1 finalized (exact #2294 reproduction!)
    rc_state = _run_cli(
        epic_wt,
        [
            str(RESUME_SCRIPT),
            "--state",
            "--epic",
            "studio_llm_quota",
            "--status",
            "Stage 3: Wave 1 slot-1 merged, slot-2 awaiting short-circuit finalize",
            "--next",
            "Finalize slot-2",
        ],
        env,
    )
    assert rc_state.returncode == 0, rc_state.stderr

    hb_mid_repo = json.loads(
        (repo / ".devtool" / "state" / "studio_llm_quota.heartbeat.json").read_text(
            encoding="utf-8"
        )
    )
    hb_mid_wt = json.loads(
        (epic_wt / ".devtool" / "state" / "studio_llm_quota.heartbeat.json").read_text(
            encoding="utf-8"
        )
    )
    assert hb_mid_repo == hb_mid_wt
    assert hb_mid_repo["generation"] > gen_before
    assert hb_mid_repo["slots"]["slot-1"]["status"] == "idle"
    assert hb_mid_repo["slots"]["slot-2"] == slot2_before

    # No split hyphenated heartbeat or state file was created!
    for base in (repo, epic_wt):
        assert not (
            base / ".devtool" / "state" / "studio-llm-quota.heartbeat.json"
        ).exists()
        assert not (base / ".devtool" / "state" / "studio-llm-quota.md").exists()

    # Finalizing slot-2 with tier2-short-circuit succeeds cleanly AND creates bracketed merge commit (#2110)
    fin_s2 = _run_cli(
        epic_wt,
        [
            str(POOL_SCRIPT),
            "finalize-slot",
            "--epic-dir",
            "studio_llm_quota",
            "--epic-slug",
            "studio_llm_quota",
            "--slot",
            "2",
            "--task",
            "task_02",
            "--mode",
            "tier2-short-circuit",
            "--risk-level",
            "LOW",
            "--rationale",
            "Surgical 1-line return value fix",
            "--wave",
            "1",
        ],
        env,
    )
    assert fin_s2.returncode == 0, f"stdout={fin_s2.stdout}\nstderr={fin_s2.stderr}"

    subjects = _git(epic_wt, "log", "--format=%s", "-n", "5").splitlines()
    merge_subjects = [s for s in subjects if "Merge slot 2" in s]
    assert merge_subjects == ["[STUDIO_LLM_QUOTA] Merge slot 2 for task_02"]


def test_dual_root_divergent_envelopes_merge_slots_and_max_generation(
    tmp_path: Path,
) -> None:
    """[#2106, #2294] Updating dual-root envelopes merges slots across both roots and uses max(main_gen, wt_gen) + 1."""
    repo, epic_wt = _seed_packaged_epic_repo(
        tmp_path, epic_dir="dual_root_epic", epic_slug="dual_root_epic"
    )
    repo_hb = repo / ".devtool" / "state" / "dual_root_epic.heartbeat.json"
    wt_hb = epic_wt / ".devtool" / "state" / "dual_root_epic.heartbeat.json"
    repo_hb.parent.mkdir(parents=True, exist_ok=True)
    wt_hb.parent.mkdir(parents=True, exist_ok=True)

    slot1_dir = repo / ".worktrees" / "dual_root_epic-slot-1"
    slot2_dir = repo / ".worktrees" / "dual_root_epic-slot-2"
    slot1_dir.mkdir(parents=True, exist_ok=True)
    slot2_dir.mkdir(parents=True, exist_ok=True)

    repo_hb.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "generation": 7,
                "epic_slug": "dual_root_epic",
                "stage": "Stage 3",
                "slots": {
                    "slot-1": {
                        "status": "working",
                        "path": str(slot1_dir),
                        "task_id": "task_01",
                        "review_passes_used": 0,
                        "fix_passes_used": 0,
                        "pass1_tree_sha": None,
                    },
                    "slot-2": {
                        "status": "review",
                        "path": str(slot2_dir),
                        "task_id": "task_02",
                        "review_passes_used": 1,
                        "fix_passes_used": 0,
                        "pass1_tree_sha": "deadbeef1234",
                    },
                },
                "events": [],
            }
        ),
        encoding="utf-8",
    )
    wt_hb.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "generation": 9,
                "epic_slug": "dual_root_epic",
                "stage": "Stage 3 Worker Tick",
                "slots": {},
                "events": [],
            }
        ),
        encoding="utf-8",
    )

    committed = _state_envelope.update_epic_heartbeat(
        epic_wt,
        "dual_root_epic",
        last_event="worker progress tick",
    )
    assert committed["generation"] == 10
    assert committed["slots"]["slot-1"]["task_id"] == "task_01"
    assert committed["slots"]["slot-2"]["pass1_tree_sha"] == "deadbeef1234"
    assert json.loads(repo_hb.read_text(encoding="utf-8")) == json.loads(
        wt_hb.read_text(encoding="utf-8")
    )


def test_canonical_envelope_slug_unifies_writers_and_migrates_split_variants(
    tmp_path: Path,
) -> None:
    """[#2214] sync_epic, pool init, and resume_context --state share one canonical state file and migrate pre-existing hyphen/underscore splits."""
    env = _isolated_env(tmp_path)
    repo, epic_wt = _seed_packaged_epic_repo(
        tmp_path, epic_dir="my_under_epic", epic_slug="my_under_epic"
    )

    # 1. sync_task_status epic -> pool init -> resume_context --state on underscore slug
    assert (
        _run_cli(
            epic_wt,
            [str(SYNC_TASK_SCRIPT), "epic", "my_under_epic", "In Progress"],
            env,
        ).returncode
        == 0
    )
    assert (
        _run_cli(
            epic_wt,
            [str(POOL_SCRIPT), "init", "my_under_epic", "--pool-size", "2"],
            env,
        ).returncode
        == 0
    )
    assert (
        _run_cli(
            epic_wt,
            [
                str(RESUME_SCRIPT),
                "--state",
                "--epic",
                "my_under_epic",
                "--decisions",
                "- Locked contract v1",
                "--status",
                "Stage 3 Wave 1",
                "--next",
                "Run task_01",
            ],
            env,
        ).returncode
        == 0
    )

    for base in (repo, epic_wt):
        st_dir = base / ".devtool" / "state"
        hb_files = sorted(p.name for p in st_dir.glob("*.heartbeat.json"))
        md_files = sorted(
            p.name for p in st_dir.glob("*.md") if p.name != "GATE_LEDGER.md"
        )
        assert hb_files == ["my_under_epic.heartbeat.json"]
        assert md_files == ["my_under_epic.md"]
        hb_data = json.loads(
            (st_dir / "my_under_epic.heartbeat.json").read_text(encoding="utf-8")
        )
        assert "slot-1" in hb_data["slots"]
        assert "slot-2" in hb_data["slots"]
        assert "Locked contract v1" in (st_dir / "my_under_epic.md").read_text(
            encoding="utf-8"
        )

    # 2. Pre-existing split (<hyphen> + <underscore>) reconciles on next write without losing slots or generation
    st_repo = repo / ".devtool" / "state"
    (st_repo / "split-legacy.heartbeat.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "generation": 4,
                "epic_slug": "split-legacy",
                "slots": {"slot-1": {"status": "working", "task_id": "t1"}},
            }
        ),
        encoding="utf-8",
    )
    (st_repo / "split_legacy.heartbeat.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "generation": 6,
                "epic_slug": "split_legacy",
                "slots": {
                    "slot-2": {
                        "status": "review",
                        "task_id": "t2",
                        "pass1_tree_sha": "cafebabe",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (st_repo / "split-legacy.md").write_text(
        "# Active Epic: split-legacy\n- Role: architect | Updated: 2026-12-06 00:00\n\n## Recent Decisions Locked:\n- Legacy hyphen decision\n",
        encoding="utf-8",
    )

    resume_context.write_epic_state(
        repo,
        "split_legacy",
        decisions="",
        status="Stage 3 Merged",
        next_step="Continue t2",
    )
    assert (st_repo / "split_legacy.heartbeat.json").is_file()
    assert not (st_repo / "split-legacy.heartbeat.json").exists()
    assert (st_repo / "split_legacy.md").is_file()
    assert not (st_repo / "split-legacy.md").exists()

    merged_split = json.loads(
        (st_repo / "split_legacy.heartbeat.json").read_text(encoding="utf-8")
    )
    assert merged_split["generation"] == 7
    assert merged_split["slots"]["slot-1"]["task_id"] == "t1"
    assert merged_split["slots"]["slot-2"]["pass1_tree_sha"] == "cafebabe"
    assert "Legacy hyphen decision" in (st_repo / "split_legacy.md").read_text(
        encoding="utf-8"
    )


def test_persona_config_lockfiles_stay_outside_git_worktree(tmp_path: Path) -> None:
    """[#2301] resolve, quota-check, and locked_update_layer never create .lock or untracked .agents/config/ files in a worktree."""
    repo = tmp_path / "clean_repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "lock@example.com")
    _git(repo, "config", "user.name", "Lock Tester")
    # Intentionally empty .gitignore so ANY file written inside repo shows up in `git status --porcelain -uall`!
    (repo / ".gitignore").write_text("", encoding="utf-8")
    (repo / "app.py").write_text("X = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "[TOOLS] Initial clean commit")

    env = _isolated_env(tmp_path)
    real_home = Path(env["REAL_HOME"])
    lock_dir = Path(env["D3NEXUS_LOCK_DIR"])

    # 1. Read-only resolve via CLI leaves worktree 100% clean
    res_resolve = _run_cli(
        repo,
        [
            str(DEV_CONFIG_SCRIPT),
            "resolve",
            "programmer",
            "--format",
            "argv",
            "--mode",
            "write",
        ],
        env,
    )
    assert res_resolve.returncode == 0, res_resolve.stderr
    assert _git(repo, "status", "--porcelain", "-uall") == ""
    assert not (repo / ".agents").exists()

    # 2. Global locked_update_layer leaves worktree 100% clean
    pc.locked_update_layer(
        repo,
        "global",
        lambda layer: (
            layer.setdefault("overrides", {})
            .setdefault("programmer", {})
            .__setitem__("effort", "high")
        ),
        real_home=real_home,
    )
    assert _git(repo, "status", "--porcelain", "-uall") == ""
    assert not (repo / ".agents").exists()

    # 3. Project locked_update_layer writes ONLY .agents/config/personas.json inside repo; .lock is external!
    old_lock_env = os.environ.get("D3NEXUS_LOCK_DIR")
    os.environ["D3NEXUS_LOCK_DIR"] = str(lock_dir)
    try:
        pc.locked_update_layer(
            repo,
            "project",
            lambda layer: (
                layer.setdefault("overrides", {})
                .setdefault("orchestrator", {})
                .__setitem__("effort", "high")
            ),
            real_home=real_home,
        )
    finally:
        if old_lock_env is None:
            os.environ.pop("D3NEXUS_LOCK_DIR", None)
        else:
            os.environ["D3NEXUS_LOCK_DIR"] = old_lock_env

    assert list(repo.rglob("*.lock")) == []
    assert (repo / ".agents" / "config" / "personas.json").is_file()
    external_locks = list(lock_dir.glob("*.lock"))
    assert len(external_locks) >= 1

    # 4. Unwritable REAL_HOME without D3NEXUS_LOCK_DIR falls back to $TMPDIR/d3nexus-locks cleanly
    ro_home = tmp_path / "ro_home"
    ro_home.mkdir()
    ro_home.chmod(0o555)
    old_env = os.environ.pop("D3NEXUS_LOCK_DIR", None)
    try:
        fallback_dir = pc.resolve_persona_lock_dir(ro_home)
        assert fallback_dir == Path(tempfile.gettempdir()) / "d3nexus-locks"
        assert fallback_dir.is_dir()
    finally:
        ro_home.chmod(0o755)
        if old_env is not None:
            os.environ["D3NEXUS_LOCK_DIR"] = old_env


def test_pool_merge_commits_obey_bracketed_uppercase_scope(tmp_path: Path) -> None:
    """[#2110] Non-fast-forward pool merge commits format titles as '[EPIC_SCOPE] Merge slot N[ for task_id]'."""
    repo, epic_wt = _seed_packaged_epic_repo(
        tmp_path, epic_dir="my_pool_scope", epic_slug="my-pool-scope"
    )
    manage_worker_pool.init_slots(
        epic_wt,
        "my_pool_scope",
        "my-pool-scope",
        pool_size=2,
        base_ref="epic/my-pool-scope",
        epic_worktree_root=epic_wt,
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "my_pool_scope", 1)
    slot2 = manage_worker_pool.get_slot_path(repo, "my_pool_scope", 2)

    # Advance epic_wt directly so both slot1 and slot2 require --no-ff merge commits
    (epic_wt / "base_advance.txt").write_text("base\n", encoding="utf-8")
    _git(epic_wt, "add", "base_advance.txt")
    _git(epic_wt, "commit", "-q", "-m", "[MY_POOL_SCOPE] Advance base")

    (slot1 / "s1.txt").write_text("one\n", encoding="utf-8")
    _git(slot1, "add", "s1.txt")
    _git(slot1, "commit", "-q", "-m", "[MY_POOL_SCOPE] Slot 1 commit")
    assert manage_worker_pool.merge_slot(
        epic_wt,
        "my_pool_scope",
        "my-pool-scope",
        slot=1,
        task_id="task_01",
        epic_worktree_root=epic_wt,
    )

    (slot2 / "s2.txt").write_text("two\n", encoding="utf-8")
    _git(slot2, "add", "s2.txt")
    _git(slot2, "commit", "-q", "-m", "[MY_POOL_SCOPE] Slot 2 commit")
    assert manage_worker_pool.merge_slot(
        epic_wt,
        "my_pool_scope",
        "my-pool-scope",
        slot=2,
        task_id=None,
        epic_worktree_root=epic_wt,
    )

    subjects = _git(epic_wt, "log", "--format=%s", "-n", "4").splitlines()
    assert "[MY_POOL_SCOPE] Merge slot 2" in subjects
    assert "[MY_POOL_SCOPE] Merge slot 1 for task_01" in subjects
