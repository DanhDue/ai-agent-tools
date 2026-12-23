"""Tier C integration tests for Task 04: Worker pool slug guard, merge diagnostics,
idempotent resume-merge, crash-safe Pass 1 observations journal, and observation sweep.

Covers BDD Scenarios:
- DSPF-HP-04: manage_worker_pool retains a crash-safe Pass 1 observations journal across
  merge_slot into review_audit_notes.jsonl under both tier2-short-circuit and pass2-complete
- DSPF-EC-04: finalize-slot --resume-merge recovers pre-merge, post-merge, and
  pre-audit-commit crashes idempotently without losing Pass 1 observations
- DSPF-ST-04: sweep-observations dispositions transition audit_epic.py from
  HUMAN_READ_REQUIRED unswept-task-observations to reasons=none while keeping exit code 0
- DSPF-AR-04: sweep-observations refuses DEFER on fail-open verification observations
  with explicit FIX_NOW and DISMISS CLI guidance
- DSPF-FR-04: manage_worker_pool enforces dual metadata/branch EPIC_SLUG_MISMATCH guards,
  guards preserved failed slots on sync, and includes git merge stderr in MERGE_FAILED
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
POOL_SCRIPT = SCRIPTS_DIR / "manage_worker_pool.py"
AUDIT_SCRIPT = SCRIPTS_DIR / "audit_epic.py"
RUN_TASK_CHECKS_SCRIPT = SCRIPTS_DIR / "run_task_checks.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import audit_epic  # noqa: E402
import manage_worker_pool  # noqa: E402


def _git_env(home: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["REAL_HOME"] = str(home)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    for key in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "AGY_PROFILE",
        "ANTIGRAVITY_PROFILE",
    ):
        env.pop(key, None)
    return env


def _git(cwd: Path, *args: str, home: Path | None = None) -> str:
    env = _git_env(home) if home is not None else None
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def _run_pool_cli(
    cwd: Path,
    args: list[str],
    *,
    home: Path,
) -> subprocess.CompletedProcess[str]:
    env = _git_env(home)
    env["WORKSPACE_ROOT"] = str(cwd)
    return subprocess.run(
        [sys.executable, "-B", str(POOL_SCRIPT), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _run_audit_cli(
    cwd: Path,
    args: list[str],
    *,
    home: Path,
) -> subprocess.CompletedProcess[str]:
    env = _git_env(home)
    return subprocess.run(
        [sys.executable, "-B", str(AUDIT_SCRIPT), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def _read_heartbeat(repo: Path, epic_slug: str) -> dict[str, Any]:
    hb_path = repo / ".devtool" / "state" / f"{epic_slug}.heartbeat.json"
    return dict(json.loads(hb_path.read_text(encoding="utf-8")))


def _init_pool_repo(
    tmp_path: Path,
    *,
    epic_dir: str = "demo_epic",
    epic_slug: str = "demo-epic",
) -> tuple[Path, Path, Path]:
    """Create an isolated git repo with an epic worktree and isolated HOME."""
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)

    _git(repo, "init", "-q", "-b", "main", home=home)
    _git(repo, "config", "user.name", "DSPF Test User", home=home)
    _git(repo, "config", "user.email", "dspf@example.invalid", home=home)

    (repo / ".gitignore").write_text(
        ".worktrees/\n.devtool/.memory.lock\n.devtool/state/\n.devtool/logs/\nbuild/\n",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("# DSPF Test Repo\n", encoding="utf-8")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "__init__.py").write_text("", encoding="utf-8")
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Initial commit", home=home)

    main_wt = repo / ".worktrees" / epic_dir
    main_wt.parent.mkdir(parents=True, exist_ok=True)
    _git(
        repo,
        "worktree",
        "add",
        "-q",
        str(main_wt),
        "-b",
        f"epic/{epic_slug}",
        "main",
        home=home,
    )
    return repo, main_wt, home


def _seed_tasks_in_epic(
    main_wt: Path,
    *,
    epic_dir: str,
    epic_slug: str,
    task_ids: list[str],
    home: Path,
    frontmatter_slug: str | None = None,
) -> None:
    """Seed HLD, BDD scenarios, task mirrors, and deterministic finalize stubs."""
    epic_root = main_wt / ".devtool" / "epic" / epic_dir
    features_dir = main_wt / ".devtool" / "features"
    epic_root.mkdir(parents=True, exist_ok=True)
    features_dir.mkdir(parents=True, exist_ok=True)

    meta_slug = frontmatter_slug if frontmatter_slug is not None else epic_slug
    (epic_root / f"{epic_dir}.md").write_text(
        f"# Epic {epic_dir}\n\n"
        f"- **Epic name**: `{meta_slug}`\n"
        "- **Status**: Packaged\n\n"
        "Integration test roots: tests\n",
        encoding="utf-8",
    )
    scenarios_blocks = "\n".join(
        f"Scenario: [DSPF-HP-{idx:02d}] [Tier C - Integration] Task {tid}\n"
        "Given a repo\nWhen it runs\nThen it passes\n"
        for idx, tid in enumerate(task_ids, start=1)
    )
    (epic_root / "bdd_scenarios.md").write_text(
        f"# BDD\n\n```gherkin\n{scenarios_blocks}```\n",
        encoding="utf-8",
    )

    for idx, tid in enumerate(task_ids, start=1):
        scen_id = f"DSPF-HP-{idx:02d}"
        task_md = (
            f'---\nid: "{tid}"\nstatus: "in-progress"\nepic: "{meta_slug}"\n'
            'completedAt: null\nmodified: "2026-12-18T00:00:00Z"\n---\n\n'
            f"# {tid}\n\nCovers: {scen_id}\n\n"
            "## Files\n\nAllowed files:\n"
            f"- `src/{tid}.py`\n- `tests/test_{tid}.py`\n\n"
            "## Verification\n\n"
            "| ID | Phase | Command | Expect | Needs |\n"
            "|---|---|---|---|---|\n"
            "| V1 | GREEN | `true` | exit 0 | — |\n\n"
            "## Definition of Done\n\n"
            f"- [x] {tid} verified (V1)\n"
        )
        (epic_root / f"{tid}.md").write_text(task_md, encoding="utf-8")
        (features_dir / f"{tid}.md").write_text(task_md, encoding="utf-8")
        (main_wt / "src" / f"{tid}.py").write_text(
            f"def _impl_{tid}(x: int) -> int:\n    return x\n",
            encoding="utf-8",
        )
        (main_wt / "tests" / f"test_{tid}.py").write_text(
            f"# Covers {scen_id}\ndef test_{tid}():\n    assert True\n",
            encoding="utf-8",
        )

    scripts_dir = main_wt / "skills" / "dev-implementation" / "resources" / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    (scripts_dir / "run_task_checks.py").write_text(
        "import sys\nprint('done gate: PASS')\nsys.exit(0)\n",
        encoding="utf-8",
    )
    (scripts_dir / "check_bdd_traceability.py").write_text(
        "import sys\nprint('PASS')\nsys.exit(0)\n",
        encoding="utf-8",
    )
    (scripts_dir / "sync_task_status.py").write_text(
        "import pathlib, re, sys\n"
        "task_id, new_status = sys.argv[2], sys.argv[3]\n"
        "root = pathlib.Path.cwd()\n"
        "for p in list(root.glob(f'.devtool/epic/*/{task_id}.md')):\n"
        "    t = re.sub(r'^status:.*$', f'status: \"{new_status}\"', p.read_text(encoding='utf-8'), flags=re.M)\n"
        "    p.write_text(t, encoding='utf-8')\n"
        "feat = root / '.devtool' / 'features' / f'{task_id}.md'\n"
        "if feat.is_file():\n"
        "    t = re.sub(r'^status:.*$', f'status: \"{new_status}\"', feat.read_text(encoding='utf-8'), flags=re.M)\n"
        "    if new_status == 'done':\n"
        "        done_dir = root / '.devtool' / 'features' / 'done'\n"
        "        done_dir.mkdir(parents=True, exist_ok=True)\n"
        "        (done_dir / f'{task_id}.md').write_text(t, encoding='utf-8')\n"
        "        feat.unlink()\n"
        "    else:\n"
        "        feat.write_text(t, encoding='utf-8')\n",
        encoding="utf-8",
    )
    _git(main_wt, "add", "-A", home=home)
    _git(main_wt, "commit", "-q", "-m", f"Seed tasks for {epic_dir}", home=home)


def _seed_clean_audit_repo(
    tmp_path: Path,
    *,
    epic_dir: str = "demo_epic",
    epic_slug: str = "demo-epic",
    audit_lines: list[dict[str, Any]] | None = None,
) -> tuple[Path, Path]:
    """Create a self-contained single-checkout epic repo with valid Gate 4 task evidence."""
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    repo = tmp_path / "audit_repo"
    repo.mkdir(parents=True, exist_ok=True)

    _git(repo, "init", "-q", "-b", "main", home=home)
    _git(repo, "config", "user.name", "Audit Tester", home=home)
    _git(repo, "config", "user.email", "audit@example.invalid", home=home)
    (repo / ".gitignore").write_text("build/\n.devtool/state/\n", encoding="utf-8")
    (repo / "README.md").write_text("# Audit Repo\n", encoding="utf-8")
    epic_root = repo / ".devtool" / "epic" / epic_dir
    epic_root.mkdir(parents=True, exist_ok=True)
    (epic_root / f"{epic_dir}.md").write_text(
        f"# Epic {epic_dir}\n\n"
        f"- **Epic name**: `{epic_slug}`\n"
        "- **Status**: Packaged\n"
        "- **Design model**: `claude-opus-5-5`\n\n"
        "Integration test roots: tests\n",
        encoding="utf-8",
    )
    (epic_root / "bdd_scenarios.md").write_text(
        "# BDD\n\n```gherkin\n"
        "Scenario: [DSPF-ST-04] [Tier C - Integration] Observation sweep\n"
        "Given an epic\nWhen swept\nThen clean\n"
        "```\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "Base commit", home=home)
    _git(repo, "checkout", "-q", "-b", f"epic/{epic_slug}", home=home)

    task_rel = f".devtool/epic/{epic_dir}/task_01.md"
    task_md = (
        '---\nid: "task_01"\nstatus: "in-progress"\n'
        f'epic: "{epic_slug}"\n---\n\n'
        "# Task 01\n\nCovers: DSPF-ST-04\n\n"
        "## Files\n\nAllowed files:\n- `docs/notes.md` (new)\n\n"
        "## Verification\n\n"
        "| ID | Phase | Command | Expect | Needs |\n"
        "|---|---|---|---|---|\n"
        "| V1 | GREEN | `true` | exit 0 | — |\n\n"
        "## Definition of Done\n\n"
        "- [x] notes written (V1)\n"
    )
    (repo / task_rel).write_text(task_md, encoding="utf-8")
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "[DEMO] Seed task_01", home=home)

    (repo / "docs").mkdir(parents=True, exist_ok=True)
    (repo / "docs" / "notes.md").write_text("# Notes\n", encoding="utf-8")
    rtc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(RUN_TASK_CHECKS_SCRIPT),
            "verify",
            str(repo / task_rel),
        ],
        cwd=repo,
        env=_git_env(home),
        capture_output=True,
        text=True,
        check=False,
    )
    assert rtc.returncode == 0, rtc.stdout + rtc.stderr
    (repo / task_rel).write_text(
        task_md.replace('status: "in-progress"', 'status: "done"'),
        encoding="utf-8",
    )
    if audit_lines is not None:
        audit_file = epic_root / "review_audit_notes.jsonl"
        audit_file.write_text(
            "".join(json.dumps(line) + "\n" for line in audit_lines),
            encoding="utf-8",
        )
    _git(repo, "add", "-A", home=home)
    _git(repo, "commit", "-q", "-m", "[DEMO] Complete task_01", home=home)
    return repo, home


def test_dspf_hp_04_pass1_observations_preserved_across_fix_pass1(
    tmp_path: Path,
) -> None:
    """[DSPF-HP-04] [Tier C - Integration] Pass 1 observations survive Fix Pass 1 and merge_slot under both tier2-short-circuit and pass2-complete."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01", "task_02"],
        home=home,
    )

    init_res = _run_pool_cli(
        main_wt,
        [
            "init",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--pool-size",
            "2",
        ],
        home=home,
    )
    assert init_res.returncode == 0, init_res.stderr

    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    slot2 = manage_worker_pool.get_slot_path(repo, "demo_epic", 2)

    for slot_num, task_id in ((1, "task_01"), (2, "task_02")):
        assert (
            _run_pool_cli(
                main_wt,
                [
                    "sync",
                    "--epic-dir",
                    "demo_epic",
                    "--epic-slug",
                    "demo-epic",
                    "--slot",
                    str(slot_num),
                    "--task",
                    task_id,
                    "--status",
                    "working",
                ],
                home=home,
            ).returncode
            == 0
        )

    (slot1 / "src" / "task_01.py").write_text(
        "def _impl_task_01(x: int) -> int:\n    return x + 1\n", encoding="utf-8"
    )
    (slot2 / "src" / "task_02.py").write_text(
        "def _impl_task_02(x: int) -> int:\n    return x + 1\n", encoding="utf-8"
    )

    for slot_num, task_id in ((1, "task_01"), (2, "task_02")):
        assert (
            _run_pool_cli(
                main_wt,
                [
                    "sync",
                    "--epic-dir",
                    "demo_epic",
                    "--epic-slug",
                    "demo-epic",
                    "--slot",
                    str(slot_num),
                    "--task",
                    task_id,
                    "--status",
                    "review",
                ],
                home=home,
            ).returncode
            == 0
        )

    p1_slot1 = _write_json(
        tmp_path / "pass1_slot1.json",
        {
            "task_id": "task_01",
            "pass": 1,
            "verdict": "CHANGES_REQUESTED",
            "done_gate": "PASS",
            "blockers": [
                {
                    "id": "BLK-1",
                    "category": "BDD_VIOLATION",
                    "file": "src/task_01.py",
                    "summary": "Return x + 2 instead of x + 1",
                }
            ],
            "observations": [
                {
                    "id": "OBS-1",
                    "file": "src/task_01.py",
                    "summary": "Add brief docstring",
                },
                {
                    "id": "OBS-2",
                    "file": "src/task_01.py",
                    "summary": "Consider naming x as value",
                },
            ],
        },
    )
    p1_slot2 = _write_json(
        tmp_path / "pass1_slot2.json",
        {
            "task_id": "task_02",
            "pass": 1,
            "verdict": "CHANGES_REQUESTED",
            "done_gate": "PASS",
            "blockers": [
                {
                    "id": "BLK-2",
                    "category": "BDD_VIOLATION",
                    "file": "src/task_02.py",
                    "summary": "Return x + 3 instead of x + 1",
                }
            ],
            "observations": [
                {
                    "id": "OBS-A",
                    "file": "src/task_02.py",
                    "summary": "Clarify helper comment",
                },
                {
                    "id": "OBS-B",
                    "file": "src/task_02.py",
                    "summary": "Avoid magic constant 3",
                },
            ],
        },
    )

    for slot_num, rev_file in ((1, p1_slot1), (2, p1_slot2)):
        res_fix = _run_pool_cli(
            main_wt,
            [
                "sync",
                "--epic-dir",
                "demo_epic",
                "--epic-slug",
                "demo-epic",
                "--slot",
                str(slot_num),
                "--status",
                "working",
                "--no-reset",
                "--review-file",
                str(rev_file),
            ],
            home=home,
        )
        assert res_fix.returncode == 0, res_fix.stderr

    # Verify git-clean-exempt journals exist right after Fix Pass 1 sync
    journal1 = (
        repo / ".devtool" / "state" / "pool_review_state" / "demo-epic" / "task_01.json"
    )
    journal2 = (
        repo / ".devtool" / "state" / "pool_review_state" / "demo-epic" / "task_02.json"
    )
    assert journal1.is_file(), f"Missing Pass 1 observation journal at {journal1}"
    assert journal2.is_file(), f"Missing Pass 1 observation journal at {journal2}"
    assert (
        len(json.loads(journal1.read_text(encoding="utf-8"))["pass1_observations"]) == 2
    )
    assert (
        len(json.loads(journal2.read_text(encoding="utf-8"))["pass1_observations"]) == 2
    )

    hb_mid = _read_heartbeat(repo, "demo-epic")
    assert len(hb_mid["slots"]["slot-1"].get("pass1_observations", [])) == 2
    assert len(hb_mid["slots"]["slot-2"].get("pass1_observations", [])) == 2

    # Apply surgical fix on slot 1 -> triage-fix -> finalize-slot tier2-short-circuit
    (slot1 / "src" / "task_01.py").write_text(
        "def _impl_task_01(x: int) -> int:\n    return x + 2\n", encoding="utf-8"
    )
    tr1 = _run_pool_cli(
        main_wt,
        [
            "triage-fix",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--slot",
            "1",
            "--task",
            "task_01",
        ],
        home=home,
    )
    assert tr1.returncode == 0, tr1.stderr
    assert json.loads(tr1.stdout)["tier1_status"] == "ELIGIBLE_FOR_SHORT_CIRCUIT"

    fin1 = _run_pool_cli(
        main_wt,
        [
            "finalize-slot",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--slot",
            "1",
            "--task",
            "task_01",
            "--mode",
            "tier2-short-circuit",
            "--risk-level",
            "LOW",
            "--rationale",
            "small fix",
        ],
        home=home,
    )
    assert fin1.returncode == 0, fin1.stderr
    assert not journal1.exists(), (
        "Journal for task_01 must be unlinked after audit commit"
    )

    # Apply fix on slot 2 -> Pass 2 review -> finalize-slot pass2-complete (1 duplicate + 1 new obs)
    (slot2 / "src" / "task_02.py").write_text(
        "def _impl_task_02(x: int) -> int:\n    return x + 3\n", encoding="utf-8"
    )
    assert (
        _run_pool_cli(
            main_wt,
            [
                "sync",
                "--epic-dir",
                "demo_epic",
                "--epic-slug",
                "demo-epic",
                "--slot",
                "2",
                "--status",
                "review",
            ],
            home=home,
        ).returncode
        == 0
    )
    p2_slot2 = _write_json(
        tmp_path / "pass2_slot2.json",
        {
            "task_id": "task_02",
            "pass": 2,
            "verdict": "APPROVED",
            "done_gate": "PASS",
            "blockers": [],
            "observations": [
                {
                    "id": "OBS-B",
                    "file": "src/task_02.py",
                    "summary": "Avoid magic constant 3",
                },
                {
                    "id": "OBS-C",
                    "file": "src/task_02.py",
                    "summary": "Pass 2 follow-up note",
                },
            ],
        },
    )
    fin2 = _run_pool_cli(
        main_wt,
        [
            "finalize-slot",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--slot",
            "2",
            "--task",
            "task_02",
            "--mode",
            "pass2-complete",
            "--review-file",
            str(p2_slot2),
        ],
        home=home,
    )
    assert fin2.returncode == 0, fin2.stderr
    assert not journal2.exists(), (
        "Journal for task_02 must be unlinked after audit commit"
    )

    audit_path = (
        main_wt / ".devtool" / "epic" / "demo_epic" / "review_audit_notes.jsonl"
    )
    assert audit_path.is_file()
    records = [
        json.loads(line)
        for line in audit_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    by_task = {rec["task_id"]: rec for rec in records}
    assert set(by_task) == {"task_01", "task_02"}

    obs1 = by_task["task_01"]["observations"]
    assert len(obs1) == 2
    assert all(item["origin_pass"] == 1 for item in obs1)
    assert [item["note_id"] for item in obs1] == ["task_01:p1:0", "task_01:p1:1"]

    obs2 = by_task["task_02"]["observations"]
    assert len(obs2) == 3
    assert [item["origin_pass"] for item in obs2] == [1, 1, 2]
    assert [item["note_id"] for item in obs2] == [
        "task_02:p1:0",
        "task_02:p1:1",
        "task_02:p2:0",
    ]

    # Zero dirty files in main epic worktree and both slot worktrees
    assert _git(main_wt, "status", "--porcelain", home=home) == ""
    assert _git(slot1, "status", "--porcelain", home=home) == ""
    assert _git(slot2, "status", "--porcelain", home=home) == ""


def test_dspf_ec_04_resume_merge_recovers_pre_and_post_merge_crashes_idempotently(
    tmp_path: Path,
) -> None:
    """[DSPF-EC-04] [Tier C - Integration] finalize-slot --resume-merge recovers pre-merge and post-merge crashes idempotently without losing Pass 1 observations."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01", "task_02"],
        home=home,
    )
    assert (
        _run_pool_cli(
            main_wt,
            [
                "init",
                "--epic-dir",
                "demo_epic",
                "--epic-slug",
                "demo-epic",
                "--pool-size",
                "2",
            ],
            home=home,
        ).returncode
        == 0
    )

    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    slot2 = manage_worker_pool.get_slot_path(repo, "demo_epic", 2)

    # Set up Pass 1 journals via sync --no-reset --review-file for both slots
    for slot_num, task_id, obs_text in (
        (1, "task_01", "Slot 1 Pass 1 observation"),
        (2, "task_02", "Slot 2 Pass 1 observation"),
    ):
        assert (
            _run_pool_cli(
                main_wt,
                [
                    "sync",
                    "--epic-dir",
                    "demo_epic",
                    "--epic-slug",
                    "demo-epic",
                    "--slot",
                    str(slot_num),
                    "--task",
                    task_id,
                    "--status",
                    "working",
                ],
                home=home,
            ).returncode
            == 0
        )
        assert (
            _run_pool_cli(
                main_wt,
                [
                    "sync",
                    "--epic-dir",
                    "demo_epic",
                    "--epic-slug",
                    "demo-epic",
                    "--slot",
                    str(slot_num),
                    "--task",
                    task_id,
                    "--status",
                    "review",
                ],
                home=home,
            ).returncode
            == 0
        )
        p1_file = _write_json(
            tmp_path / f"p1_{task_id}.json",
            {
                "task_id": task_id,
                "pass": 1,
                "verdict": "CHANGES_REQUESTED",
                "done_gate": "PASS",
                "blockers": [{"id": "BLK-1", "summary": f"Fix {task_id}"}],
                "observations": [{"id": "OBS-1", "summary": obs_text}],
            },
        )
        assert (
            _run_pool_cli(
                main_wt,
                [
                    "sync",
                    "--epic-dir",
                    "demo_epic",
                    "--epic-slug",
                    "demo-epic",
                    "--slot",
                    str(slot_num),
                    "--status",
                    "working",
                    "--no-reset",
                    "--review-file",
                    str(p1_file),
                ],
                home=home,
            ).returncode
            == 0
        )

    # Slot 1: simulate crash AFTER task_01 marked done & committed on slot branch, BEFORE merge
    (slot1 / "src" / "task_01.py").write_text(
        "def _impl_task_01(x: int) -> int:\n    return x + 10\n", encoding="utf-8"
    )
    t1_epic = slot1 / ".devtool" / "epic" / "demo_epic" / "task_01.md"
    t1_epic.write_text(
        t1_epic.read_text(encoding="utf-8").replace(
            'status: "in-progress"', 'status: "done"'
        ),
        encoding="utf-8",
    )
    t1_feat = slot1 / ".devtool" / "features" / "task_01.md"
    done_dir1 = slot1 / ".devtool" / "features" / "done"
    done_dir1.mkdir(parents=True, exist_ok=True)
    (done_dir1 / "task_01.md").write_text(
        t1_feat.read_text(encoding="utf-8").replace(
            'status: "in-progress"', 'status: "done"'
        ),
        encoding="utf-8",
    )
    t1_feat.unlink()
    rev_state1 = (
        slot1
        / ".devtool"
        / "epic"
        / "demo_epic"
        / "evidence"
        / "pool"
        / "task_01.review_state.json"
    )
    if rev_state1.exists():
        rev_state1.unlink()
    _git(slot1, "add", "-A", home=home)
    _git(slot1, "commit", "-q", "-m", "[DEMO-EPIC] Complete task_01", home=home)
    slot1_commit_sha = _git(slot1, "rev-parse", "HEAD", home=home)

    # Slot 2: simulate crash AFTER merge_slot() merged task_02 (clearing counters), BEFORE audit commit & reset
    (slot2 / "src" / "task_02.py").write_text(
        "def _impl_task_02(x: int) -> int:\n    return x + 20\n", encoding="utf-8"
    )
    t2_epic = slot2 / ".devtool" / "epic" / "demo_epic" / "task_02.md"
    t2_epic.write_text(
        t2_epic.read_text(encoding="utf-8").replace(
            'status: "in-progress"', 'status: "done"'
        ),
        encoding="utf-8",
    )
    t2_feat = slot2 / ".devtool" / "features" / "task_02.md"
    done_dir2 = slot2 / ".devtool" / "features" / "done"
    done_dir2.mkdir(parents=True, exist_ok=True)
    (done_dir2 / "task_02.md").write_text(
        t2_feat.read_text(encoding="utf-8").replace(
            'status: "in-progress"', 'status: "done"'
        ),
        encoding="utf-8",
    )
    t2_feat.unlink()
    rev_state2 = (
        slot2
        / ".devtool"
        / "epic"
        / "demo_epic"
        / "evidence"
        / "pool"
        / "task_02.review_state.json"
    )
    if rev_state2.exists():
        rev_state2.unlink()
    _git(slot2, "add", "-A", home=home)
    _git(slot2, "commit", "-q", "-m", "[DEMO-EPIC] Complete task_02", home=home)

    # Merge slot 2 directly (clears slot-2 heartbeat counters, simulates crash before audit commit)
    assert manage_worker_pool.merge_slot(
        repo,
        "demo_epic",
        "demo-epic",
        slot=2,
        task_id="task_02",
        epic_worktree_root=main_wt,
    )
    # Journal for task_02 MUST survive merge_slot()!
    journal2 = (
        repo / ".devtool" / "state" / "pool_review_state" / "demo-epic" / "task_02.json"
    )
    assert journal2.is_file()
    # Mark slot 2 heartbeat back to working to simulate pre-reset crash as well
    hb_crash = _read_heartbeat(repo, "demo-epic")
    hb_crash["slots"]["slot-2"]["status"] = "working"
    hb_crash["slots"]["slot-2"]["task_id"] = "task_02"
    (repo / ".devtool" / "state" / "demo-epic.heartbeat.json").write_text(
        json.dumps(hb_crash, indent=2) + "\n", encoding="utf-8"
    )

    # Recover slot 1 (pre-merge crash)
    res1 = _run_pool_cli(
        main_wt,
        [
            "finalize-slot",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--slot",
            "1",
            "--task",
            "task_01",
            "--mode",
            "tier2-short-circuit",
            "--risk-level",
            "LOW",
            "--rationale",
            "fix",
            "--resume-merge",
        ],
        home=home,
    )
    assert res1.returncode == 0, res1.stderr
    assert _git(slot1, "rev-parse", "HEAD", home=home) == slot1_commit_sha
    assert (
        (main_wt / "src" / "task_01.py")
        .read_text(encoding="utf-8")
        .endswith("return x + 10\n")
    )

    # Recover slot 2 (post-merge, pre-audit-commit crash)
    p2_slot2 = _write_json(
        tmp_path / "p2_slot2.json",
        {
            "task_id": "task_02",
            "pass": 2,
            "verdict": "APPROVED",
            "done_gate": "PASS",
            "blockers": [],
            "observations": [{"id": "OBS-2", "summary": "Slot 2 Pass 2 observation"}],
        },
    )
    res2 = _run_pool_cli(
        main_wt,
        [
            "finalize-slot",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--slot",
            "2",
            "--task",
            "task_02",
            "--mode",
            "pass2-complete",
            "--review-file",
            str(p2_slot2),
            "--resume-merge",
        ],
        home=home,
    )
    assert res2.returncode == 0, res2.stderr
    assert not journal2.exists()

    head_after_first_resume = _git(main_wt, "rev-parse", "HEAD", home=home)
    audit_path = (
        main_wt / ".devtool" / "epic" / "demo_epic" / "review_audit_notes.jsonl"
    )
    lines_first = [
        json.loads(ln)
        for ln in audit_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    assert len(lines_first) == 2

    # Repeat idempotent invocations on both slots must NOT duplicate audit entries or commits
    res1_dup = _run_pool_cli(
        main_wt,
        [
            "finalize-slot",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--slot",
            "1",
            "--task",
            "task_01",
            "--mode",
            "tier2-short-circuit",
            "--risk-level",
            "LOW",
            "--rationale",
            "fix",
            "--resume-merge",
        ],
        home=home,
    )
    assert res1_dup.returncode == 0, res1_dup.stderr
    res2_dup = _run_pool_cli(
        main_wt,
        [
            "finalize-slot",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--slot",
            "2",
            "--task",
            "task_02",
            "--mode",
            "pass2-complete",
            "--review-file",
            str(p2_slot2),
            "--resume-merge",
        ],
        home=home,
    )
    assert res2_dup.returncode == 0, res2_dup.stderr

    assert _git(main_wt, "rev-parse", "HEAD", home=home) == head_after_first_resume
    lines_after = [
        json.loads(ln)
        for ln in audit_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    assert len(lines_after) == 2
    by_task = {rec["task_id"]: rec for rec in lines_after}
    assert [o["note_id"] for o in by_task["task_01"]["observations"]] == [
        "task_01:p1:0"
    ]
    assert [o["note_id"] for o in by_task["task_02"]["observations"]] == [
        "task_02:p1:0",
        "task_02:p2:0",
    ]
    hb_final = _read_heartbeat(repo, "demo-epic")
    assert hb_final["slots"]["slot-1"]["status"] == "idle"
    assert hb_final["slots"]["slot-2"]["status"] == "idle"


def test_dspf_st_04_sweep_observations_transitions_audit_epic_human_read_flag(
    tmp_path: Path,
) -> None:
    """[DSPF-ST-04] [Tier C - Integration] sweep-observations transitions audit_epic.py from unswept-task-observations to reasons=none with exit 0."""
    repo, home = _seed_clean_audit_repo(
        tmp_path,
        audit_lines=[
            {
                "event": "tier2_short_circuit",
                "mode": "tier2-short-circuit",
                "task_id": "task_01",
                "observations": [
                    {
                        "note_id": "task_01:p1:0",
                        "origin_pass": 1,
                        "text": "Tighten boundary validation on empty list",
                    }
                ],
            },
            {
                "event": "pass2_observations",
                "mode": "pass2-complete",
                "task_id": "task_02",
                "observations": [
                    {
                        "note_id": "task_02:p2:0",
                        "origin_pass": 2,
                        "text": "Minor docstring typo in helper",
                    }
                ],
            },
        ],
    )
    head_sha = _git(repo, "rev-parse", "HEAD", home=home)

    pre = _run_audit_cli(
        repo,
        ["--epic-dir", "demo_epic", "--base", "main", "--critic-not-due"],
        home=home,
    )
    assert pre.returncode == 0, pre.stdout + pre.stderr
    assert "### Task review observations" in pre.stdout
    assert "task_01:p1:0" in pre.stdout
    assert "task_02:p2:0" in pre.stdout
    assert "unswept=2" in pre.stdout
    assert "HUMAN_READ_REQUIRED: yes reasons=unswept-task-observations" in pre.stdout

    # List observations in JSON mode
    ls_res = _run_pool_cli(
        repo,
        ["sweep-observations", "--epic-dir", "demo_epic", "--list", "--json"],
        home=home,
    )
    assert ls_res.returncode == 0, ls_res.stderr
    ls_data = json.loads(ls_res.stdout)
    assert ls_data["total"] == 2
    assert ls_data["unswept"] == 2

    # Record FIX_NOW for task_01:p1:0 and DEFER for task_02:p2:0
    rec1 = _run_pool_cli(
        repo,
        [
            "sweep-observations",
            "--epic-dir",
            "demo_epic",
            "--record",
            "task_01:p1:0",
            "--disposition",
            "FIX_NOW",
            "--ref",
            head_sha,
            "--rationale",
            "fixed",
        ],
        home=home,
    )
    assert rec1.returncode == 0, rec1.stderr

    rec2 = _run_pool_cli(
        repo,
        [
            "sweep-observations",
            "--epic-dir",
            "demo_epic",
            "--record",
            "task_02:p2:0",
            "--disposition",
            "DEFER",
            "--rationale",
            "doc nit",
        ],
        home=home,
    )
    assert rec2.returncode == 0, rec2.stderr

    post = _run_audit_cli(
        repo,
        ["--epic-dir", "demo_epic", "--base", "main", "--critic-not-due"],
        home=home,
    )
    assert post.returncode == 0, post.stdout + post.stderr
    assert "### Task review observations" in post.stdout
    assert "swept=2" in post.stdout
    assert "unswept=0" in post.stdout
    assert "HUMAN_READ_REQUIRED: no reasons=none" in post.stdout

    # Clean repo with no review_audit_notes.jsonl renders None and reasons=none
    clean_repo, clean_home = _seed_clean_audit_repo(
        tmp_path / "clean", audit_lines=None
    )
    clean_res = _run_audit_cli(
        clean_repo,
        ["--epic-dir", "demo_epic", "--base", "main", "--critic-not-due"],
        home=clean_home,
    )
    assert clean_res.returncode == 0, clean_res.stdout + clean_res.stderr
    obs_section = clean_res.stdout.split("### Task review observations\n", 1)[1].split(
        "\n\n", 1
    )[0]
    assert obs_section == "None"
    assert "HUMAN_READ_REQUIRED: no reasons=none" in clean_res.stdout
    # Also verify audit_task_review_observations helper directly
    clean_items, clean_codes = audit_epic.audit_task_review_observations(
        clean_repo, "demo_epic"
    )
    assert clean_items == []
    assert clean_codes == []


def test_dspf_ar_04_sweep_observations_rejects_defer_on_fail_open_pattern(
    tmp_path: Path,
) -> None:
    """[DSPF-AR-04] [Tier C - Integration] sweep-observations refuses DEFER on fail-open verification observations with FIX_NOW and DISMISS CLI guidance."""
    repo, home = _seed_clean_audit_repo(
        tmp_path,
        audit_lines=[
            {
                "note_id": "task_03:p1:0",
                "task_id": "task_03",
                "origin_pass": 1,
                "text": "Fallback catch block is fail-open and silently skips signature verification on error",
            }
        ],
    )
    head_sha = _git(repo, "rev-parse", "HEAD", home=home)
    disp_file = (
        repo
        / ".devtool"
        / "epic"
        / "demo_epic"
        / "review_observation_dispositions.jsonl"
    )

    rejected = _run_pool_cli(
        repo,
        [
            "sweep-observations",
            "--epic-dir",
            "demo_epic",
            "--record",
            "task_03:p1:0",
            "--disposition",
            "DEFER",
            "--rationale",
            "later",
        ],
        home=home,
    )
    assert rejected.returncode != 0
    assert "--disposition FIX_NOW --ref <commit_sha>" in rejected.stderr
    assert "--disposition DISMISS --rationale" in rejected.stderr
    assert not disp_file.exists()

    # FIX_NOW without --ref must also be rejected
    no_ref = _run_pool_cli(
        repo,
        [
            "sweep-observations",
            "--epic-dir",
            "demo_epic",
            "--record",
            "task_03:p1:0",
            "--disposition",
            "FIX_NOW",
            "--rationale",
            "fixed",
        ],
        home=home,
    )
    assert no_ref.returncode != 0
    assert not disp_file.exists()

    # DISMISS with verified code evidence succeeds; FIX_NOW with --ref also succeeds
    dismissed = _run_pool_cli(
        repo,
        [
            "sweep-observations",
            "--epic-dir",
            "demo_epic",
            "--record",
            "task_03:p1:0",
            "--disposition",
            "DISMISS",
            "--rationale",
            "Verified signature verifier raises SignatureError on catch",
        ],
        home=home,
    )
    assert dismissed.returncode == 0, dismissed.stderr

    fixed = _run_pool_cli(
        repo,
        [
            "sweep-observations",
            "--epic-dir",
            "demo_epic",
            "--record",
            "task_03:p1:0",
            "--disposition",
            "FIX_NOW",
            "--ref",
            head_sha,
            "--rationale",
            "Patched fallback catch block",
        ],
        home=home,
    )
    assert fixed.returncode == 0, fixed.stderr
    lines = [
        json.loads(ln)
        for ln in disp_file.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    assert len(lines) == 1
    assert lines[0]["disposition"] == "FIX_NOW"
    assert lines[0]["ref"] == head_sha


def test_dspf_fr_04_slug_guard_failed_slot_guard_and_merge_failed_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[DSPF-FR-04] [Tier C - Integration] Dual metadata/branch EPIC_SLUG_MISMATCH guards, failed-slot reset guard, and MERGE_FAILED git stderr."""
    # (a.1) Branch-only checkout (no task files or HLD) rejects mismatched --epic-slug
    repo_branch_only, wt_branch_only, home_bo = _init_pool_repo(
        tmp_path / "branch_only"
    )
    monkeypatch.chdir(wt_branch_only)
    parser = argparse.ArgumentParser()
    args_wrong = argparse.Namespace(
        epic=None, epic_dir="demo_epic", epic_slug="wrong-slug"
    )
    with pytest.raises(manage_worker_pool.PoolError, match="EPIC_SLUG_MISMATCH"):
        manage_worker_pool._resolve_cli_epic(parser, args_wrong)

    args_underscore = argparse.Namespace(
        epic=None, epic_dir="demo_epic", epic_slug="demo_epic"
    )
    with pytest.raises(manage_worker_pool.PoolError, match="EPIC_SLUG_MISMATCH"):
        manage_worker_pool._resolve_cli_epic(parser, args_underscore)

    args_ok = argparse.Namespace(epic=None, epic_dir="demo_epic", epic_slug="demo-epic")
    assert manage_worker_pool._resolve_cli_epic(parser, args_ok) == (
        "demo_epic",
        "demo-epic",
    )

    # (a.2) Frontmatter + branch matching rejects wrong --epic-slug via CLI sync
    repo, main_wt, home = _init_pool_repo(tmp_path / "full_pool")
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01"],
        home=home,
    )
    bad_sync = _run_pool_cli(
        main_wt,
        [
            "sync",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "wrong-slug",
            "--slot",
            "1",
            "--task",
            "task_01",
        ],
        home=home,
    )
    assert bad_sync.returncode != 0
    assert "EPIC_SLUG_MISMATCH" in bad_sync.stderr

    # (a.3) Conflicting frontmatter vs branch rejects even without --epic-slug
    repo_conflict, wt_conflict, home_cf = _init_pool_repo(
        tmp_path / "meta_branch_conflict"
    )
    _seed_tasks_in_epic(
        wt_conflict,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01"],
        home=home_cf,
        frontmatter_slug="other-slug",
    )
    monkeypatch.chdir(wt_conflict)
    args_auto = argparse.Namespace(epic=None, epic_dir="demo_epic", epic_slug=None)
    with pytest.raises(manage_worker_pool.PoolError, match="EPIC_SLUG_MISMATCH"):
        manage_worker_pool._resolve_cli_epic(parser, args_auto)

    # (b) Dirty status='failed' slot refuses destructive sync reset without --force-reset
    monkeypatch.chdir(main_wt)
    assert (
        _run_pool_cli(
            main_wt,
            [
                "init",
                "--epic-dir",
                "demo_epic",
                "--epic-slug",
                "demo-epic",
                "--pool-size",
                "2",
            ],
            home=home,
        ).returncode
        == 0
    )
    assert (
        _run_pool_cli(
            main_wt,
            [
                "sync",
                "--epic-dir",
                "demo_epic",
                "--epic-slug",
                "demo-epic",
                "--slot",
                "1",
                "--task",
                "task_01",
                "--status",
                "working",
            ],
            home=home,
        ).returncode
        == 0
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    dirty_file = slot1 / "src" / "uncommitted.py"
    dirty_file.write_text("KEEP_ME = True\n", encoding="utf-8")

    mark_failed = _run_pool_cli(
        main_wt,
        [
            "sync",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--slot",
            "1",
            "--status",
            "failed",
        ],
        home=home,
    )
    assert mark_failed.returncode == 0, mark_failed.stderr
    assert dirty_file.read_text(encoding="utf-8") == "KEEP_ME = True\n"
    hb_failed = _read_heartbeat(repo, "demo-epic")
    assert hb_failed["slots"]["slot-1"]["status"] == "failed"
    assert hb_failed["slots"]["slot-1"]["preserved_failed"] is True

    # Destructive sync without --force-reset must fail closed with SLOT_PRESERVED_FAILED
    blocked_reset = _run_pool_cli(
        main_wt,
        [
            "sync",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--slot",
            "1",
            "--task",
            "task_01",
            "--status",
            "working",
        ],
        home=home,
    )
    assert blocked_reset.returncode != 0
    assert "SLOT_PRESERVED_FAILED" in blocked_reset.stderr
    assert dirty_file.read_text(encoding="utf-8") == "KEEP_ME = True\n"

    # Explicit --force-reset clears the failed slot cleanly
    forced_reset = _run_pool_cli(
        main_wt,
        [
            "sync",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--slot",
            "1",
            "--task",
            "task_01",
            "--status",
            "working",
            "--force-reset",
        ],
        home=home,
    )
    assert forced_reset.returncode == 0, forced_reset.stderr
    assert not dirty_file.exists()
    assert (
        _read_heartbeat(repo, "demo-epic")["slots"]["slot-1"]["preserved_failed"]
        is False
    )

    # (c) Conflicting merge_slot includes concrete git conflict/stderr inside MERGE_FAILED
    (main_wt / "src" / "task_01.py").write_text("CONFLICT = 'epic'\n", encoding="utf-8")
    _git(main_wt, "add", "src/task_01.py", home=home)
    _git(main_wt, "commit", "-q", "-m", "Epic conflicting edit", home=home)

    (slot1 / "src" / "task_01.py").write_text("CONFLICT = 'slot'\n", encoding="utf-8")
    _git(slot1, "add", "src/task_01.py", home=home)
    _git(slot1, "commit", "-q", "-m", "Slot conflicting edit", home=home)

    with pytest.raises(manage_worker_pool.PoolError) as merge_exc:
        manage_worker_pool.merge_slot(
            repo,
            "demo_epic",
            "demo-epic",
            slot=1,
            task_id="task_01",
            epic_worktree_root=main_wt,
            raise_on_error=True,
        )
    err_text = str(merge_exc.value)
    assert "MERGE_FAILED" in err_text
    assert "CONFLICT" in err_text or "Automatic merge failed" in err_text
    # Ensure git merge --abort cleaned up MERGE_HEAD
    merge_head = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"],
        cwd=main_wt,
        env=_git_env(home),
        capture_output=True,
        text=True,
        check=False,
    )
    assert merge_head.returncode != 0

    # CLI merge must also print MERGE_FAILED with git conflict detail to stderr
    cli_merge = _run_pool_cli(
        main_wt,
        [
            "merge",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--slot",
            "1",
            "--task",
            "task_01",
        ],
        home=home,
    )
    assert cli_merge.returncode != 0
    assert "MERGE_FAILED" in cli_merge.stderr
    assert (
        "CONFLICT" in cli_merge.stderr or "Automatic merge failed" in cli_merge.stderr
    )

    # Default raise_on_error=False returns False and aborts merge cleanly for legacy callers
    assert (
        manage_worker_pool.merge_slot(
            repo,
            "demo_epic",
            "demo-epic",
            slot=1,
            task_id="task_01",
            epic_worktree_root=main_wt,
        )
        is False
    )


def test_dspf_edge_cases_crash_journal_resume_guards_and_audit_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Additional edge coverage for pre-audit crash journal durability, failed-slot unmerged guard, HLD slug authority, and malformed/incomplete dispositions."""
    # 1. Pre-audit-commit crash leaves journal intact; --resume-merge completes & unlinks journal
    repo, main_wt, home = _init_pool_repo(tmp_path / "crash_audit")
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01"],
        home=home,
    )
    manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=1)
    manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    (slot1 / "src" / "task_01.py").write_text(
        "def _impl_task_01(x: int) -> int:\n    return x + 1\n", encoding="utf-8"
    )
    manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="review"
    )
    manage_worker_pool.sync_slot(
        repo,
        "demo_epic",
        "demo-epic",
        1,
        status="working",
        reset_worktree=False,
        review_payload={
            "task_id": "task_01",
            "pass": 1,
            "verdict": "CHANGES_REQUESTED",
            "done_gate": "PASS",
            "blockers": [{"id": "BLK-1", "summary": "Fix"}],
            "observations": [{"id": "OBS-1", "summary": "Keep across crash"}],
        },
    )
    (slot1 / "src" / "task_01.py").write_text(
        "def _impl_task_01(x: int) -> int:\n    return x + 2\n", encoding="utf-8"
    )
    manage_worker_pool.sync_slot(repo, "demo_epic", "demo-epic", 1, status="review")

    journal1 = (
        repo / ".devtool" / "state" / "pool_review_state" / "demo-epic" / "task_01.json"
    )
    assert journal1.is_file()

    # --resume-merge rejects dirty slot tree before commit
    dirty_resume = manage_worker_pool.finalize_slot(
        repo,
        "demo_epic",
        "demo-epic",
        1,
        "task_01",
        mode="pass2-complete",
        resume_merge=True,
    )
    assert dirty_resume["ok"] is False
    assert dirty_resume["code"] == "RESUME_MERGE_DIRTY_SLOT"

    # Inject crash inside append_review_audit_note during normal pass2-complete (with empty pass2 obs)
    real_append = manage_worker_pool.append_review_audit_note

    def _boom(*args: Any, **kwargs: Any) -> Path:
        raise RuntimeError("simulated crash before audit commit")

    monkeypatch.setattr(manage_worker_pool, "append_review_audit_note", _boom)
    with pytest.raises(RuntimeError, match="simulated crash before audit commit"):
        manage_worker_pool.finalize_slot(
            repo,
            "demo_epic",
            "demo-epic",
            1,
            "task_01",
            mode="pass2-complete",
            review_payload={
                "task_id": "task_01",
                "pass": 2,
                "verdict": "APPROVED",
                "done_gate": "PASS",
                "blockers": [],
                "observations": [],
            },
        )
    # Journal MUST still exist because audit commit did not succeed!
    assert journal1.is_file()

    monkeypatch.setattr(manage_worker_pool, "append_review_audit_note", real_append)
    resumed = manage_worker_pool.finalize_slot(
        repo,
        "demo_epic",
        "demo-epic",
        1,
        "task_01",
        mode="pass2-complete",
        review_payload={
            "task_id": "task_01",
            "pass": 2,
            "verdict": "APPROVED",
            "done_gate": "PASS",
            "blockers": [],
            "observations": [],
        },
        resume_merge=True,
    )
    assert resumed["ok"] is True
    assert resumed["already_merged"] is True
    assert resumed["audit_note_recorded"] is True
    assert not journal1.exists()

    audit_path = (
        main_wt / ".devtool" / "epic" / "demo_epic" / "review_audit_notes.jsonl"
    )
    recs = [
        json.loads(ln)
        for ln in audit_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    assert len(recs) == 1
    assert [o["note_id"] for o in recs[0]["observations"]] == ["task_01:p1:0"]
    assert recs[0]["observations"][0]["origin_pass"] == 1

    # 2. Failed-slot guard blocks unmerged commits and persists across idle --no-reset
    manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
    )
    (slot1 / "src" / "unmerged_commit.py").write_text("X = 1\n", encoding="utf-8")
    _git(slot1, "add", "src/unmerged_commit.py", home=home)
    _git(slot1, "commit", "-q", "-m", "Unmerged slot commit", home=home)
    manage_worker_pool.sync_slot(repo, "demo_epic", "demo-epic", 1, status="failed")
    # Transitioning to idle --no-reset must keep preserved_failed=True
    manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, status="idle", reset_worktree=False
    )
    assert (
        _read_heartbeat(repo, "demo-epic")["slots"]["slot-1"]["preserved_failed"]
        is True
    )
    with pytest.raises(manage_worker_pool.PoolError, match="SLOT_PRESERVED_FAILED"):
        manage_worker_pool.sync_slot(
            repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
        )
    # Clean + merged failed slot allows normal reset
    manage_worker_pool.sync_slot(
        repo,
        "demo_epic",
        "demo-epic",
        1,
        status="idle",
        force_reset=True,
    )
    manage_worker_pool.sync_slot(repo, "demo_epic", "demo-epic", 1, status="failed")
    assert manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
    )

    # 3. --resume-merge rejects task whose status is not done
    not_done_res = manage_worker_pool.finalize_slot(
        repo,
        "demo_epic",
        "demo-epic",
        1,
        "task_missing_done",
        mode="pass1-approved",
        resume_merge=True,
    )
    assert not_done_res["ok"] is False
    assert not_done_res["code"] == "RESUME_MERGE_TASK_NOT_DONE"

    # 4. HLD-only metadata authority & task frontmatter taking precedence over HLD epic_dir name
    repo_hld, wt_hld, home_hld = _init_pool_repo(tmp_path / "hld_only")
    hld_dir = wt_hld / ".devtool" / "epic" / "demo_epic"
    hld_dir.mkdir(parents=True, exist_ok=True)
    (hld_dir / "demo_epic.md").write_text(
        "# Demo\n\n- **Epic name**: `demo-epic`\n", encoding="utf-8"
    )
    monkeypatch.chdir(wt_hld)
    parser = argparse.ArgumentParser()
    with pytest.raises(manage_worker_pool.PoolError, match="EPIC_SLUG_MISMATCH"):
        manage_worker_pool._resolve_cli_epic(
            parser,
            argparse.Namespace(epic=None, epic_dir="demo_epic", epic_slug="bad-slug"),
        )
    # When HLD has underscore epic_dir name but task frontmatter matches branch slug, succeed
    (hld_dir / "demo_epic.md").write_text(
        "# Demo\n\n- **Epic name**: demo_epic\n", encoding="utf-8"
    )
    (hld_dir / "task_01.md").write_text(
        '---\nid: "task_01"\nepic: "demo-epic"\nstatus: "todo"\n---\n',
        encoding="utf-8",
    )
    assert manage_worker_pool._resolve_cli_epic(
        parser,
        argparse.Namespace(epic=None, epic_dir="demo_epic", epic_slug="demo-epic"),
    ) == ("demo_epic", "demo-epic")

    # 5. sweep-observations validation errors + audit_epic missing ref on FIX_NOW & pass2_cap_reached
    audit_repo, audit_home = _seed_clean_audit_repo(
        tmp_path / "audit_edge",
        audit_lines=[
            {
                "event": "pass2_residual_logged_on_cap",
                "mode": "pass2-complete",
                "task_id": "task_01",
                "blockers": [{"id": "BLK-R", "summary": "Residual"}],
                "observations": [
                    {
                        "note_id": "task_01:p1:0",
                        "origin_pass": 1,
                        "text": "Unverified fallback path skips verification silently",
                    }
                ],
            }
        ],
    )
    with pytest.raises(manage_worker_pool.PoolError, match="OBSERVATION_NOT_FOUND"):
        manage_worker_pool.sweep_observations(
            audit_repo,
            "demo_epic",
            record_note_id="nonexistent:p1:0",
            disposition="DEFER",
            rationale="nope",
        )
    with pytest.raises(manage_worker_pool.PoolError, match="RATIONALE_REQUIRED"):
        manage_worker_pool.sweep_observations(
            audit_repo,
            "demo_epic",
            record_note_id="task_01:p1:0",
            disposition="DISMISS",
            rationale="   ",
        )
    # Hand-write FIX_NOW disposition missing ref -> audit_epic still flags unswept
    disp_file = (
        audit_repo
        / ".devtool"
        / "epic"
        / "demo_epic"
        / "review_observation_dispositions.jsonl"
    )
    disp_file.write_text(
        "not-json\n"
        + json.dumps(
            {
                "note_id": "task_01:p1:0",
                "disposition": "FIX_NOW",
                "rationale": "missing sha",
                "ref": "",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    edge_items, edge_codes = audit_epic.audit_task_review_observations(
        audit_repo, "demo_epic"
    )
    assert edge_codes == ["unswept-task-observations"]
    assert any("unswept=1" in item for item in edge_items)
    assert any("pass2_cap_reached: task_01" in item for item in edge_items)


def test_sync_slot_fresh_working_reset_drops_stale_pass1_journal(
    tmp_path: Path,
) -> None:
    """A fresh reset `working` sync discards the Pass 1 journal of an aborted attempt."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01"],
        home=home,
    )
    sync_base = [
        "sync",
        "--epic-dir",
        "demo_epic",
        "--epic-slug",
        "demo-epic",
        "--slot",
        "1",
    ]
    init_res = _run_pool_cli(
        main_wt,
        [
            "init",
            "--epic-dir",
            "demo_epic",
            "--epic-slug",
            "demo-epic",
            "--pool-size",
            "1",
        ],
        home=home,
    )
    assert init_res.returncode == 0, init_res.stderr

    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    first = _run_pool_cli(
        main_wt,
        [*sync_base, "--task", "task_01", "--status", "working"],
        home=home,
    )
    assert first.returncode == 0, first.stderr
    (slot1 / "src" / "task_01.py").write_text(
        "def _impl_task_01(x: int) -> int:\n    return x + 1\n", encoding="utf-8"
    )
    review = _run_pool_cli(
        main_wt,
        [*sync_base, "--task", "task_01", "--status", "review"],
        home=home,
    )
    assert review.returncode == 0, review.stderr

    p1_file = _write_json(
        tmp_path / "pass1.json",
        {
            "task_id": "task_01",
            "pass": 1,
            "verdict": "CHANGES_REQUESTED",
            "done_gate": "PASS",
            "blockers": [
                {
                    "id": "BLK-1",
                    "category": "BDD_VIOLATION",
                    "file": "src/task_01.py",
                    "summary": "Return x + 2 instead of x + 1",
                }
            ],
            "observations": [
                {
                    "id": "OBS-1",
                    "file": "src/task_01.py",
                    "summary": "Add brief docstring",
                }
            ],
        },
    )
    fix_pass = _run_pool_cli(
        main_wt,
        [
            *sync_base,
            "--status",
            "working",
            "--no-reset",
            "--review-file",
            str(p1_file),
        ],
        home=home,
    )
    assert fix_pass.returncode == 0, fix_pass.stderr
    journal = (
        repo / ".devtool" / "state" / "pool_review_state" / "demo-epic" / "task_01.json"
    )
    assert journal.is_file()

    restart = _run_pool_cli(
        main_wt,
        [*sync_base, "--task", "task_01", "--status", "working"],
        home=home,
    )
    assert restart.returncode == 0, restart.stderr
    assert not journal.exists()
    assert (
        _read_heartbeat(repo, "demo-epic")["slots"]["slot-1"].get(
            "pass1_observations", []
        )
        == []
    )


_AUDIT_REL = ".devtool/epic/demo_epic/review_audit_notes.jsonl"
_PASS2_APPROVED: dict[str, Any] = {
    "task_id": "task_01",
    "pass": 2,
    "verdict": "APPROVED",
    "done_gate": "PASS",
    "blockers": [],
    "observations": [],
}


def _seed_merged_slot_awaiting_audit(
    tmp_path: Path,
) -> tuple[Path, Path, Path, Path]:
    """Merge task_01 from slot 1 with a Pass 1 observation journal, stopping before its audit note."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01"],
        home=home,
    )
    manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=1)
    manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    (slot1 / "src" / "task_01.py").write_text(
        "def _impl_task_01(x: int) -> int:\n    return x + 1\n", encoding="utf-8"
    )
    manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="review"
    )
    manage_worker_pool.sync_slot(
        repo,
        "demo_epic",
        "demo-epic",
        1,
        status="working",
        reset_worktree=False,
        review_payload={
            "task_id": "task_01",
            "pass": 1,
            "verdict": "CHANGES_REQUESTED",
            "done_gate": "PASS",
            "blockers": [{"id": "BLK-1", "summary": "Fix"}],
            "observations": [{"id": "OBS-1", "summary": "Keep across crash"}],
        },
    )
    journal = (
        repo / ".devtool" / "state" / "pool_review_state" / "demo-epic" / "task_01.json"
    )
    assert journal.is_file()
    epic_task = slot1 / ".devtool" / "epic" / "demo_epic" / "task_01.md"
    epic_task.write_text(
        epic_task.read_text(encoding="utf-8").replace(
            'status: "in-progress"', 'status: "done"'
        ),
        encoding="utf-8",
    )
    feature = slot1 / ".devtool" / "features" / "task_01.md"
    done_dir = slot1 / ".devtool" / "features" / "done"
    done_dir.mkdir(parents=True, exist_ok=True)
    (done_dir / "task_01.md").write_text(
        feature.read_text(encoding="utf-8").replace(
            'status: "in-progress"', 'status: "done"'
        ),
        encoding="utf-8",
    )
    feature.unlink()
    sidecar = (
        slot1
        / ".devtool"
        / "epic"
        / "demo_epic"
        / "evidence"
        / "pool"
        / "task_01.review_state.json"
    )
    if sidecar.exists():
        sidecar.unlink()
    _git(slot1, "add", "-A", home=home)
    _git(slot1, "commit", "-q", "-m", "[DEMO-EPIC] Complete task_01", home=home)
    assert manage_worker_pool.merge_slot(
        repo,
        "demo_epic",
        "demo-epic",
        slot=1,
        task_id="task_01",
        epic_worktree_root=main_wt,
    )
    return repo, main_wt, home, journal


def _committed_audit_records(main_wt: Path, home: Path) -> list[dict[str, Any]]:
    """Parse the audit notes committed at HEAD, skipping lines that are not JSON objects."""
    shown = subprocess.run(
        ["git", "show", f"HEAD:{_AUDIT_REL}"],
        cwd=main_wt,
        env=_git_env(home),
        capture_output=True,
        text=True,
        check=False,
    )
    if shown.returncode != 0:
        return []
    records: list[dict[str, Any]] = []
    for line in shown.stdout.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            records.append(row)
    return records


def _resume_finalize(repo: Path) -> dict[str, Any]:
    return manage_worker_pool.finalize_slot(
        repo,
        "demo_epic",
        "demo-epic",
        1,
        "task_01",
        mode="pass2-complete",
        review_payload=_PASS2_APPROVED,
        resume_merge=True,
    )


def _pool_cli_args(command: str, *extra: str) -> list[str]:
    return [command, "--epic-dir", "demo_epic", "--epic-slug", "demo-epic", *extra]


def test_pool_init_refuses_while_a_failed_slot_holds_work(tmp_path: Path) -> None:
    """`init` must not erase a failed slot's marker while the slot still holds work."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01"],
        home=home,
    )

    def pool(*args: str) -> subprocess.CompletedProcess[str]:
        return _run_pool_cli(main_wt, _pool_cli_args(*args), home=home)

    assert pool("init", "--pool-size", "1").returncode == 0
    assert (
        pool(
            "sync", "--slot", "1", "--task", "task_01", "--status", "working"
        ).returncode
        == 0
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    kept = slot1 / "src" / "task_01.py"
    kept.write_text("KEEP_ME = True\n", encoding="utf-8")
    assert pool("sync", "--slot", "1", "--status", "failed").returncode == 0

    refused = pool("init", "--pool-size", "1")
    assert refused.returncode != 0
    assert "SLOT_PRESERVED_FAILED" in refused.stderr
    slot_meta = _read_heartbeat(repo, "demo-epic")["slots"]["slot-1"]
    assert slot_meta["status"] == "failed"
    assert slot_meta["preserved_failed"] is True

    blocked = pool("sync", "--slot", "1", "--task", "task_01", "--status", "working")
    assert blocked.returncode != 0
    assert "SLOT_PRESERVED_FAILED" in (blocked.stderr + blocked.stdout)
    assert kept.read_text(encoding="utf-8") == "KEEP_ME = True\n"

    wiped = pool("sync", "--slot", "1", "--status", "idle", "--force-reset")
    assert wiped.returncode == 0, wiped.stderr
    assert pool("init", "--pool-size", "1").returncode == 0


def test_sync_reset_refuses_dirty_slot_when_heartbeat_entry_is_unreadable(
    tmp_path: Path,
) -> None:
    """A dirty slot with no readable heartbeat entry is not reset; a clean slot still is."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01", "task_02"],
        home=home,
    )
    manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=2)
    assert manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    kept = slot1 / "src" / "task_01.py"
    kept.write_text("KEEP_ME = True\n", encoding="utf-8")
    for hb_file in repo.rglob("*.heartbeat.json"):
        hb_file.write_text("{not json", encoding="utf-8")

    with pytest.raises(manage_worker_pool.PoolError, match="SLOT_PRESERVED_FAILED"):
        manage_worker_pool.sync_slot(
            repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
        )
    assert kept.read_text(encoding="utf-8") == "KEEP_ME = True\n"
    assert (
        manage_worker_pool.sync_slot(
            repo, "demo_epic", "demo-epic", 2, task_id="task_02", status="working"
        )
        is True
    )


def test_resume_merge_commits_audit_note_left_uncommitted_by_a_crash(
    tmp_path: Path,
) -> None:
    """`--resume-merge` commits a note that was appended but never committed before it drops the journal."""
    repo, main_wt, home, journal = _seed_merged_slot_awaiting_audit(tmp_path)
    unrelated: dict[str, Any] = {
        "event": "pass1_observations",
        "mode": "pass1-approved",
        "task_id": "task_99",
        "observations": [
            {
                "note_id": "task_99:p1:0",
                "origin_pass": 1,
                "text": "Unrelated pending note",
            }
        ],
    }
    mine: dict[str, Any] = {
        "event": "pass2_observations",
        "mode": "pass2-complete",
        "task_id": "task_01",
        "slot": 1,
        "observations": [
            {"note_id": "task_01:p1:0", "origin_pass": 1, "text": "Keep across crash"}
        ],
    }
    for task_id, entry in (("task_99", unrelated), ("task_01", mine)):
        manage_worker_pool.append_review_audit_note(
            repo, main_wt, "demo_epic", "demo-epic", task_id, entry, commit=False
        )

    resumed = _resume_finalize(repo)
    assert resumed["ok"] is True
    assert resumed["already_merged"] is True
    assert not journal.exists()
    assert [
        (row["task_id"], row.get("mode"))
        for row in _committed_audit_records(main_wt, home)
    ] == [("task_99", "pass1-approved"), ("task_01", "pass2-complete")]
    assert _git(main_wt, "status", "--porcelain", "--", _AUDIT_REL, home=home) == ""


def test_resume_merge_keeps_journal_until_a_failed_audit_commit_succeeds(
    tmp_path: Path,
) -> None:
    """A failed audit commit keeps the Pass 1 journal; the retry commits the note exactly once."""
    repo, main_wt, home, journal = _seed_merged_slot_awaiting_audit(tmp_path)
    rejecting = tmp_path / "rejecting_hooks"
    rejecting.mkdir()
    hook = rejecting / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    _git(repo, "config", "core.hooksPath", str(rejecting), home=home)

    with pytest.raises(subprocess.CalledProcessError):
        _resume_finalize(repo)
    assert journal.is_file()
    assert _committed_audit_records(main_wt, home) == []

    no_hooks = tmp_path / "no_hooks"
    no_hooks.mkdir()
    _git(repo, "config", "core.hooksPath", str(no_hooks), home=home)
    retried = _resume_finalize(repo)
    assert retried["ok"] is True
    assert not journal.exists()
    records = _committed_audit_records(main_wt, home)
    assert len(records) == 1
    assert [
        obs["note_id"] for row in records for obs in row.get("observations", [])
    ] == ["task_01:p1:0"]

    head = _git(main_wt, "rev-parse", "HEAD", home=home)
    third = _resume_finalize(repo)
    assert third["ok"] is True
    assert third["audit_note_already_present"] is True
    assert _git(main_wt, "rev-parse", "HEAD", home=home) == head
    assert len(_committed_audit_records(main_wt, home)) == 1


def test_audit_note_append_starts_a_new_line_after_a_truncated_record(
    tmp_path: Path,
) -> None:
    """A truncated earlier record cannot swallow the next note."""
    repo, main_wt, home, journal = _seed_merged_slot_awaiting_audit(tmp_path)
    (main_wt / _AUDIT_REL).write_text(
        '{"event": "pass2_observations", "task_id": "task_01", "observ',
        encoding="utf-8",
    )

    resumed = _resume_finalize(repo)
    assert resumed["ok"] is True
    assert not journal.exists()
    mine = [
        row
        for row in _committed_audit_records(main_wt, home)
        if row.get("task_id") == "task_01"
    ]
    assert len(mine) == 1
    assert [obs["note_id"] for obs in mine[0].get("observations", [])] == [
        "task_01:p1:0"
    ]


def test_pool_init_reclaims_metadata_only_ghost_slot_in_a_dirty_checkout(
    tmp_path: Path,
) -> None:
    """A metadata-only ghost holds no work, even when the enclosing checkout is dirty."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01"],
        home=home,
    )
    (repo / "README.md").write_text("# Edited and uncommitted\n", encoding="utf-8")
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    (slot1 / ".devtool" / "features" / "done").mkdir(parents=True)

    initialised = _run_pool_cli(
        main_wt, _pool_cli_args("init", "--pool-size", "1"), home=home
    )
    assert initialised.returncode == 0, initialised.stderr
    assert (slot1 / ".git").is_file()


def test_runner_owned_working_slot_keeps_its_work_through_init_and_sync(
    tmp_path: Path,
) -> None:
    """A `working` slot stamped by a lifecycle runner is judged by its git state, not its status."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01", "task_02"],
        home=home,
    )
    manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=2)
    for slot, task_id in ((1, "task_01"), (2, "task_02")):
        assert manage_worker_pool.sync_slot(
            repo,
            "demo_epic",
            "demo-epic",
            slot,
            task_id=task_id,
            status="working",
            runner_pid=os.getpid(),
        )
    assert (
        _read_heartbeat(repo, "demo-epic")["slots"]["slot-1"]["runner_pid"]
        == os.getpid()
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    kept = slot1 / "src" / "task_01.py"
    kept.write_text("KEEP_ME = True\n", encoding="utf-8")

    with pytest.raises(manage_worker_pool.PoolError, match="SLOT_PRESERVED_FAILED"):
        manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=2)
    assert _read_heartbeat(repo, "demo-epic")["slots"]["slot-1"]["status"] == "working"
    with pytest.raises(manage_worker_pool.PoolError, match="lifecycle runner"):
        manage_worker_pool.sync_slot(
            repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
        )

    _git(slot1, "add", "-A", home=home)
    _git(slot1, "commit", "-q", "-m", "[DEMO] Unmerged slot work", home=home)
    with pytest.raises(manage_worker_pool.PoolError, match="SLOT_PRESERVED_FAILED"):
        manage_worker_pool.sync_slot(repo, "demo_epic", "demo-epic", 1, status="idle")
    assert kept.read_text(encoding="utf-8") == "KEEP_ME = True\n"

    # A runner-stamped slot that holds no work is reused without --force-reset.
    assert (
        manage_worker_pool.sync_slot(
            repo, "demo_epic", "demo-epic", 2, task_id="task_02", status="working"
        )
        is True
    )


def test_failed_slot_whose_only_untracked_entry_is_a_cache_mount_is_reusable(
    tmp_path: Path,
) -> None:
    """A materialized cache mount is not work, so a clean failed slot still resets."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01"],
        home=home,
    )
    (main_wt / "node_modules" / "pkg").mkdir(parents=True)
    (main_wt / "node_modules" / "pkg" / "index.js").write_text(
        "module.exports = 1;\n", encoding="utf-8"
    )
    manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=1)
    assert manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    assert (slot1 / "node_modules").is_symlink()
    assert (
        "?? node_modules"
        in _git(slot1, "status", "--porcelain", home=home).splitlines()
    )
    assert manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="failed"
    )
    assert (
        manage_worker_pool.sync_slot(
            repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
        )
        is True
    )


_MAIN_EDIT = "# Edited and uncommitted\n"


def _dirty_the_main_checkout(repo: Path, home: Path) -> tuple[str, str, str]:
    """Leave a tracked edit and an untracked file in the main checkout; return its state."""
    (repo / "README.md").write_text(_MAIN_EDIT, encoding="utf-8")
    (repo / "scratch.txt").write_text("untracked\n", encoding="utf-8")
    state = _main_checkout_state(repo, home)
    assert "README.md" in state[2] and "scratch.txt" in state[2]
    return state


def _main_checkout_state(repo: Path, home: Path) -> tuple[str, str, str]:
    """Tip of `main`, the branch checked out in the main checkout, and its `git status`."""
    return (
        _git(repo, "rev-parse", "refs/heads/main", home=home),
        _git(repo, "symbolic-ref", "HEAD", home=home),
        _git(repo, "status", "--porcelain", home=home),
    )


def _slot_that_lost_its_worktree(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    """Return (repo, main_wt, home, slot1): slot 1 keeps its task files but has no `.git`."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01"],
        home=home,
    )
    manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=1)
    assert manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    (slot1 / "src" / "task_01.py").write_text(
        "def _impl_task_01(x: int) -> int:\n    return x + 1\n", encoding="utf-8"
    )
    return repo, main_wt, home, slot1


def _recreate_slot_as_the_refusal_advises(
    repo: Path, home: Path, slot: Path, refusal: str
) -> None:
    """Do exactly what the refusal names: delete the directory, prune, then run `init`."""
    assert "`git worktree prune`" in refusal
    assert "`init`" in refusal
    shutil.rmtree(slot)
    _git(repo, "worktree", "prune", home=home)
    manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=1)
    assert (slot / ".git").is_file()


@pytest.mark.parametrize(
    ("idle_in_heartbeat", "via_cli", "force_reset"),
    [
        pytest.param(False, False, False, id="empty-directory"),
        pytest.param(True, False, False, id="idle-heartbeat-status"),
        pytest.param(False, False, True, id="force-reset"),
        pytest.param(False, True, False, id="sync-command"),
        pytest.param(True, True, True, id="sync-command-force-reset"),
    ],
)
def test_sync_reset_refuses_a_slot_directory_that_is_not_its_own_worktree(
    tmp_path: Path, idle_in_heartbeat: bool, via_cli: bool, force_reset: bool
) -> None:
    """A reset never runs git in a plain slot directory, where git acts on the main checkout."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt,
        epic_dir="demo_epic",
        epic_slug="demo-epic",
        task_ids=["task_01"],
        home=home,
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    if idle_in_heartbeat:
        # The slot was initialised, then lost its worktree; a file was left in its place.
        manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=1)
        _git(repo, "worktree", "remove", "--force", str(slot1), home=home)
        slot1.mkdir()
        (slot1 / "notes.txt").write_text("left behind\n", encoding="utf-8")
        assert _read_heartbeat(repo, "demo-epic")["slots"]["slot-1"]["status"] == "idle"
    else:
        slot1.mkdir(parents=True)
    slot_entries = sorted(p.name for p in slot1.iterdir())
    before = _dirty_the_main_checkout(repo, home)

    refusal = ""
    if via_cli:
        cli = _run_pool_cli(
            main_wt,
            _pool_cli_args(
                "sync",
                "--slot",
                "1",
                "--task",
                "task_01",
                "--status",
                "working",
                *(["--force-reset"] if force_reset else []),
            ),
            home=home,
        )
        if cli.returncode != 0:
            refusal = cli.stderr
    else:
        try:
            manage_worker_pool.sync_slot(
                repo,
                "demo_epic",
                "demo-epic",
                1,
                task_id="task_01",
                status="working",
                force_reset=force_reset,
            )
        except manage_worker_pool.PoolError as exc:
            assert exc.code == "SLOT_NOT_A_WORKTREE"
            refusal = str(exc)

    assert _main_checkout_state(repo, home) == before
    assert (repo / "README.md").read_text(encoding="utf-8") == _MAIN_EDIT
    assert sorted(p.name for p in slot1.iterdir()) == slot_entries
    assert "SLOT_NOT_A_WORKTREE" in refusal
    _recreate_slot_as_the_refusal_advises(repo, home, slot1, refusal)
    assert manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
    )
    assert _main_checkout_state(repo, home) == before


def test_finalize_refuses_a_slot_directory_that_is_not_its_own_worktree(
    tmp_path: Path,
) -> None:
    """finalize-slot never stages or commits from a plain slot directory: that commits to `main`."""
    repo, _main_wt, home, slot1 = _slot_that_lost_its_worktree(tmp_path)
    (slot1 / ".git").unlink()
    before = _dirty_the_main_checkout(repo, home)

    refusal = ""
    try:
        manage_worker_pool.finalize_slot(repo, "demo_epic", "demo-epic", 1, "task_01")
    except manage_worker_pool.PoolError as exc:
        assert exc.code == "SLOT_NOT_A_WORKTREE"
        refusal = str(exc)

    assert _main_checkout_state(repo, home) == before
    assert (repo / "README.md").read_text(encoding="utf-8") == _MAIN_EDIT
    assert "SLOT_NOT_A_WORKTREE" in refusal
    # The slot is still registered with git here, so `init` needs the prune step.
    _recreate_slot_as_the_refusal_advises(repo, home, slot1, refusal)
    assert _main_checkout_state(repo, home) == before


def test_triage_fix_refuses_a_slot_directory_that_is_not_its_own_worktree(
    tmp_path: Path,
) -> None:
    """triage-fix never rates the enclosing checkout's tree as the slot's fix."""
    repo, _main_wt, home, slot1 = _slot_that_lost_its_worktree(tmp_path)
    assert manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="review"
    )
    assert manage_worker_pool.sync_slot(
        repo,
        "demo_epic",
        "demo-epic",
        1,
        task_id="task_01",
        status="working",
        reset_worktree=False,
        review_payload={
            "task_id": "task_01",
            "pass": 1,
            "verdict": "CHANGES_REQUESTED",
            "done_gate": "PASS",
            "blockers": [
                {
                    "id": "BLK-1",
                    "category": "BDD_VIOLATION",
                    "file": "src/task_01.py",
                    "summary": "Return x + 2 instead of x + 1",
                }
            ],
        },
    )
    (slot1 / "src" / "task_01.py").write_text(
        "def _impl_task_01(x: int) -> int:\n    return x + 2\n", encoding="utf-8"
    )
    (slot1 / ".git").unlink()
    before = _dirty_the_main_checkout(repo, home)

    refusal = ""
    try:
        manage_worker_pool.triage_fix_slot(repo, "demo_epic", "demo-epic", 1)
    except manage_worker_pool.PoolError as exc:
        assert exc.code == "SLOT_NOT_A_WORKTREE"
        refusal = str(exc)

    assert _read_heartbeat(repo, "demo-epic")["slots"]["slot-1"]["last_triage"] is None
    assert "SLOT_NOT_A_WORKTREE" in refusal
    assert _main_checkout_state(repo, home) == before


def test_cleanup_only_reads_a_slot_directory_that_is_not_its_own_worktree(
    tmp_path: Path,
) -> None:
    """cleanup carries no worktree guard because it does not write to the main checkout."""
    repo, _main_wt, home, slot1 = _slot_that_lost_its_worktree(tmp_path)
    (slot1 / ".git").unlink()
    slot_entries = sorted(p.name for p in slot1.iterdir())
    before = _dirty_the_main_checkout(repo, home)

    for discard_unmerged in (False, True):
        manage_worker_pool.cleanup_slots(
            repo,
            "demo_epic",
            "demo-epic",
            pool_size=1,
            discard_unmerged=discard_unmerged,
        )
        assert _main_checkout_state(repo, home) == before
    assert (repo / "README.md").read_text(encoding="utf-8") == _MAIN_EDIT
    assert sorted(p.name for p in slot1.iterdir()) == slot_entries


@pytest.mark.parametrize(
    ("epic_dir", "positional", "only_a_slot_is_left", "expected"),
    [
        # The epic directory itself holds hyphens: the positional value is the directory.
        ("demo-epic", "demo-epic", False, ("demo-epic", "demo-epic")),
        # The positional value is the slug of an epic whose directory uses underscores.
        ("demo_epic", "demo-epic", False, ("demo_epic", "demo-epic")),
        # The epic worktree is gone and one of its slots is left: the slot names the directory.
        ("demo-epic", "demo-epic", True, ("demo-epic", "demo-epic")),
    ],
)
def test_positional_epic_resolves_to_the_directory_that_exists(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    epic_dir: str,
    positional: str,
    only_a_slot_is_left: bool,
    expected: tuple[str, str],
) -> None:
    """Obs 2501: `triage-fix <epic>` must find the slot of an epic whose directory holds hyphens."""
    repo, main_wt, home = _init_pool_repo(
        tmp_path, epic_dir=epic_dir, epic_slug="demo-epic"
    )
    if only_a_slot_is_left:
        _git(repo, "worktree", "remove", str(main_wt), home=home)
        (repo / ".worktrees" / f"{epic_dir}-slot-1").mkdir()
        main_wt = repo
    monkeypatch.chdir(main_wt)
    args = argparse.Namespace(epic=positional, epic_dir=None, epic_slug=None)

    resolved = manage_worker_pool._resolve_cli_epic(argparse.ArgumentParser(), args)

    assert resolved == expected
    assert manage_worker_pool.get_slot_path(main_wt, resolved[0], 1).name == (
        f"{epic_dir}-slot-1"
    )
