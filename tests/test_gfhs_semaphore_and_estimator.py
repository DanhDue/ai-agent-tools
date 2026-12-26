"""Unit and integration tests for Task 01: Host Heavy-Capability Semaphore, Schemas, and Wave Estimator.

Covers BDD Scenarios:
- GFHS-HP-01: Host heavy-capability semaphore bounds concurrent processes to K=2 while static checks execute with zero wait
- GFHS-HP-02: Registry/provider schemas accept host_heavy_concurrency and heavy_capabilities, .agents/quality/python-quality.json locks architecture, and estimate_heartbeat computes wave max() batches
- GFHS-EC-01: D3NEXUS_HEAVY_QUALITY_SLOTS=0 disables locking and REAL_HOME unifies lock directory across isolated profile HOME paths
- GFHS-EC-02: estimate_heartbeat preserves legacy linear behavior for flat --tasks-count callers and batches odd task counts cleanly
- GFHS-AR-01: _host_heavy_semaphore maintains 100% Python 3 stdlib purity and zero upward lifecycle imports
- GFHS-FR-01: Lock-infrastructure open/mkdir failure degrades gracefully with stderr warning while normal flock contention continues polling
- GFHS-FR-02: Aborted waiter raises HeavySlotAbortedError within 0.50 seconds without triggering unlocked OSError fallback
- GFHS-FR-03: Validator rejects negative or boolean host_heavy_concurrency and malformed heavy_capabilities
"""

from __future__ import annotations

import ast
import contextlib
import errno
import fcntl
import importlib
import io
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"
SCRIPTS_DIR = REPO_ROOT / "scripts"
QC_SCRIPTS = SKILLS_DIR / "quality_check" / "resources" / "scripts"
SEMAPHORE_SCRIPT = QC_SCRIPTS / "_host_heavy_semaphore.py"
ESTIMATE_SCRIPT = SCRIPTS_DIR / "estimate_heartbeat.py"
ALL_STACKS: tuple[str, ...] = ("flutter", "rust", "web", "python", "android", "ios")


def _load_semaphore_module() -> Any:
    """Import _host_heavy_semaphore lazily inside test bodies."""
    assert SEMAPHORE_SCRIPT.is_file(), f"Missing implementation: {SEMAPHORE_SCRIPT}"
    qc_dir = str(QC_SCRIPTS)
    if qc_dir not in sys.path:
        sys.path.insert(0, qc_dir)
    return importlib.import_module("_host_heavy_semaphore")


def _load_qc_module(name: str) -> Any:
    qc_dir = str(QC_SCRIPTS)
    if qc_dir not in sys.path:
        sys.path.insert(0, qc_dir)
    return importlib.import_module(name)


def _load_estimator_module() -> Any:
    scripts_dir = str(SCRIPTS_DIR)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    return importlib.import_module("estimate_heartbeat")


def _load_stack_validators() -> dict[str, Any]:
    for stack in ALL_STACKS:
        stack_dir = str(SKILLS_DIR / f"{stack}-quality-check" / "resources" / "scripts")
        if stack_dir not in sys.path:
            sys.path.insert(0, stack_dir)
    return {
        "flutter": importlib.import_module(
            "validate_flutter_quality"
        ).validate_flutter_config,
        "rust": importlib.import_module("validate_rust_quality").validate_rust_config,
        "web": importlib.import_module("validate_web_quality").validate_manifest,
        "python": importlib.import_module(
            "validate_python_quality"
        ).validate_python_config,
        "android": importlib.import_module(
            "validate_android_quality"
        ).validate_android_config,
        "ios": importlib.import_module("validate_ios_quality").validate_ios_config,
    }


def _minimal_stack_manifest(stack: str) -> dict[str, Any]:
    if stack == "web":
        return {
            "schema_version": 1,
            "capabilities": {
                "type_check": ["npm", "run", "typecheck"],
                "lint": ["npm", "run", "lint"],
                "test_unit": ["npm", "run", "test:unit"],
                "test_e2e": ["npm", "run", "test:e2e"],
                "coverage": {
                    "command": ["npm", "run", "coverage"],
                    "threshold": 0.8,
                },
            },
            "profiles": {
                "pr": ["type_check", "lint", "test_unit"],
                "epic": ["type_check", "lint", "test_unit", "test_e2e"],
            },
        }
    return {
        "schema_version": 1,
        "capabilities": {
            "lint": ["echo", "lint"],
            "architecture": ["echo", "arch"],
            "boundaries": ["echo", "boundaries"],
            "test": ["echo", "test"],
            "coverage": {
                "command": ["echo", "cov"],
                "threshold": 0.8,
            },
        },
        "profiles": {
            "pr": ["lint", "test"],
            "epic": ["lint", "architecture", "boundaries", "test", "coverage"],
        },
    }


def _clean_env(**overrides: str) -> dict[str, str]:
    """Build an isolated subprocess env without inherited lock/pytest overrides."""
    env = dict(os.environ)
    for key in (
        "D3NEXUS_LOCK_DIR",
        "D3NEXUS_HEAVY_QUALITY_SLOTS",
        "D3NEXUS_HEAVY_SLOT_HELD_DIR",
        "VERIFY_SH_ACTIVE",
        "PYTEST_CURRENT_TEST",
    ):
        env.pop(key, None)
    env.update(overrides)
    return env


def _write_task_md(
    epic_dir: Path,
    task_id: str,
    files: list[str],
    *,
    epic_slug: str = "demo_epic",
    status: str = "todo",
    blockers: list[str] | None = None,
    wave: int | None = None,
) -> Path:
    epic_dir.mkdir(parents=True, exist_ok=True)
    wave_line = f"wave: {wave}\n" if wave is not None else ""
    allowed_lines = "\n".join(f"- `{item}`" for item in files)
    if blockers:
        deps_body = "\n".join(f"- Blocked by [{b}]({b}.md)." for b in blockers)
    else:
        deps_body = "- None."
    content = (
        f"---\nid: {task_id}\nstatus: {status}\nepic: {epic_slug}\n{wave_line}---\n\n"
        f"# {task_id}\n\n"
        f"## Files\n\nAllowed files:\n{allowed_lines}\n\n"
        f"## Dependencies & Blockers\n\n{deps_body}\n"
    )
    path = epic_dir / f"{task_id}.md"
    path.write_text(content, encoding="utf-8")
    return path


def _wait_for_path(path: Path, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return True
        time.sleep(0.01)
    return path.exists()


def test_gfhs_hp_01_semaphore_bounds_concurrency_and_bypasses_static(
    tmp_path: Path,
) -> None:
    """[GFHS-HP-01] Host heavy-capability semaphore bounds concurrent processes to K=2 while static checks execute with zero wait."""
    _verify_gfhs_hp_01_semaphore_bounds_concurrency_and_bypasses_static(tmp_path)


def _verify_gfhs_hp_01_semaphore_bounds_concurrency_and_bypasses_static(
    tmp_path: Path,
) -> None:
    """[GFHS-HP-01] Host heavy-capability semaphore bounds concurrent processes to K=2 while static checks execute with zero wait."""
    sem = _load_semaphore_module()
    assert sem.is_heavy_capability("test") is True
    assert sem.is_heavy_capability("coverage") is True
    assert sem.is_heavy_capability("lint") is False

    lock_dir = tmp_path / "locks"
    active_dir = tmp_path / "active"
    events_dir = tmp_path / "events"
    active_dir.mkdir(parents=True)
    events_dir.mkdir(parents=True)

    worker_script = tmp_path / "heavy_worker.py"
    worker_script.write_text(
        "import json, os, sys, time\n"
        "from pathlib import Path\n"
        f"sys.path.insert(0, {str(QC_SCRIPTS)!r})\n"
        "import _host_heavy_semaphore as sem\n"
        "wid = sys.argv[1]\n"
        "lock_dir = Path(sys.argv[2])\n"
        "active_dir = Path(sys.argv[3])\n"
        "events_dir = Path(sys.argv[4])\n"
        "hold_sec = float(sys.argv[5])\n"
        "with sem.acquire_heavy_capability_slot(\n"
        "    slot_count=2,\n"
        "    lock_dir=lock_dir,\n"
        "    provider_id=f'worker-{wid}',\n"
        "    capability='test',\n"
        "    poll_interval=0.05,\n"
        ") as slot_idx:\n"
        "    marker = active_dir / f'w_{wid}'\n"
        "    enter_ns = time.monotonic_ns()\n"
        "    marker.write_text(str(slot_idx), encoding='utf-8')\n"
        "    try:\n"
        "        observed_active = len(list(active_dir.iterdir()))\n"
        "        time.sleep(hold_sec)\n"
        "        exit_ns = time.monotonic_ns()\n"
        "    finally:\n"
        "        marker.unlink(missing_ok=True)\n"
        "    (events_dir / f'w_{wid}.json').write_text(\n"
        "        json.dumps({\n"
        "            'wid': wid,\n"
        "            'slot_idx': slot_idx,\n"
        "            'enter_ns': enter_ns,\n"
        "            'exit_ns': exit_ns,\n"
        "            'observed_active': observed_active,\n"
        "        }),\n"
        "        encoding='utf-8',\n"
        "    )\n",
        encoding="utf-8",
    )

    # The slot count alone is under test, so the budget must not look at this host.
    env = _clean_env(D3NEXUS_LOCK_DIR=str(lock_dir), D3NEXUS_HEAVY_CPU_BUDGET="0")
    t0 = time.monotonic()
    procs = [
        subprocess.Popen(
            [
                sys.executable,
                str(worker_script),
                str(i),
                str(lock_dir),
                str(active_dir),
                str(events_dir),
                "0.30",
            ],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for i in range(4)
    ]

    # Wait until both heavy slots are simultaneously occupied
    deadline = time.monotonic() + 5.0
    peak_polled_active = 0
    while time.monotonic() < deadline:
        current = len(list(active_dir.iterdir()))
        peak_polled_active = max(peak_polled_active, current)
        if current >= 2:
            break
        time.sleep(0.01)

    assert peak_polled_active == 2, (
        f"Expected 2 simultaneous heavy workers, observed peak={peak_polled_active}"
    )

    # Non-heavy static check ("lint") bypasses flock completely while both slots are occupied
    lint_start = time.monotonic()
    lint_is_heavy = sem.is_heavy_capability("lint")
    cm = (
        sem.acquire_heavy_capability_slot(slot_count=2, lock_dir=lock_dir)
        if lint_is_heavy
        else contextlib.nullcontext(None)
    )
    with cm as lint_slot:
        assert lint_slot is None
    lint_elapsed = time.monotonic() - lint_start
    assert lint_elapsed < 0.10, (
        f"Non-heavy lint check waited unexpectedly: {lint_elapsed:.3f}s"
    )

    # Collect all 4 heavy workers
    for proc in procs:
        stdout, stderr = proc.communicate(timeout=10.0)
        assert proc.returncode == 0, (
            f"Worker failed ({proc.returncode}): {stderr}\n{stdout}"
        )
    total_elapsed = time.monotonic() - t0

    records = [
        json.loads((events_dir / f"w_{i}.json").read_text(encoding="utf-8"))
        for i in range(4)
    ]
    slots_used = {rec["slot_idx"] for rec in records}
    assert slots_used == {1, 2}, f"Expected both slots 1 and 2 used, got {slots_used}"
    assert all(rec["observed_active"] <= 2 for rec in records), records

    # Exact interval sweep-line concurrency check
    sweep: list[tuple[int, int]] = []
    for rec in records:
        sweep.append((rec["enter_ns"], 1))
        sweep.append((rec["exit_ns"], -1))
    sweep.sort(key=lambda item: (item[0], item[1]))
    running = 0
    max_concurrent = 0
    for _, delta in sweep:
        running += delta
        max_concurrent = max(max_concurrent, running)

    assert max_concurrent <= 2, f"Concurrency exceeded K=2: {max_concurrent}"
    assert max_concurrent == 2, f"Expected concurrency 2, got {max_concurrent}"
    assert total_elapsed >= 0.55, (
        f"4 workers of 0.30s with K=2 finished impossibly fast: {total_elapsed:.3f}s"
    )
    assert (lock_dir / "heavy_quality_slot_1.lock").is_file()
    assert (lock_dir / "heavy_quality_slot_2.lock").is_file()
    assert not (lock_dir / "heavy_quality_slot_3.lock").exists()


def _verify_gfhs_hp_02_schemas_validators_repo_python_and_wave_estimator(
    tmp_path: Path,
) -> None:
    """[GFHS-HP-02] Registry/provider schemas accept host_heavy_concurrency and heavy_capabilities, .agents/quality/python-quality.json locks architecture, and estimate_heartbeat computes wave max() batches."""
    sem = _load_semaphore_module()
    vqc = _load_qc_module("validate_quality_contract")
    validators = _load_stack_validators()

    # 1. check-quality.schema.json + validate_quality_contract.py
    reg_schema_path = (
        SKILLS_DIR
        / "quality_check"
        / "resources"
        / "schemas"
        / "check-quality.schema.json"
    )
    reg_schema = json.loads(reg_schema_path.read_text(encoding="utf-8"))
    assert "host_heavy_concurrency" in reg_schema["properties"]
    assert reg_schema["properties"]["host_heavy_concurrency"] == {
        "type": "integer",
        "minimum": 0,
    }

    for valid_hhc in (0, 2):
        reg_result = vqc.validate_registry(
            {
                "schema_version": 1,
                "host_heavy_concurrency": valid_hhc,
                "providers": [
                    {
                        "id": "python-core",
                        "skill": "d3nexus:python-quality-check",
                        "required": True,
                        "profiles": ["pr", "epic"],
                    }
                ],
            },
            "epic",
            available_skills={"d3nexus:python-quality-check"},
        )
        assert reg_result["status"] == "PASS", reg_result
        assert reg_result["findings"] == []

    # 2. All 6 *-quality.schema.json + all 6 validate_*_quality.py validators
    for stack in ALL_STACKS:
        schema_path = (
            SKILLS_DIR
            / f"{stack}-quality-check"
            / "resources"
            / "schemas"
            / f"{stack}-quality.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        assert "heavy_capabilities" in schema["properties"], f"{stack}: missing schema"
        hc_schema = schema["properties"]["heavy_capabilities"]
        assert hc_schema["type"] == "array"
        assert hc_schema["items"]["type"] == "string"
        assert hc_schema["items"]["pattern"] == "^[a-z0-9_]+$"

        manifest = _minimal_stack_manifest(stack)
        manifest["heavy_capabilities"] = ["coverage", "test_e2e"]
        res = validators[stack](manifest, "epic")
        assert res["status"] == "PASS", f"{stack}: {res}"
        assert res["findings"] == [], f"{stack}: {res}"

        cap_res = vqc.validate_capability_manifest(manifest, "epic")
        assert cap_res["status"] == "PASS", f"{stack}: {cap_res}"
        assert cap_res["findings"] == []

    # 3. Repository .agents/quality/python-quality.json locks architecture + test
    repo_py_manifest = json.loads(
        (REPO_ROOT / ".agents" / "quality" / "python-quality.json").read_text(
            encoding="utf-8"
        )
    )
    assert repo_py_manifest.get("heavy_capabilities") == ["test", "architecture"]
    repo_py_val = validators["python"](repo_py_manifest, "epic")
    assert repo_py_val["status"] == "PASS", repo_py_val
    assert repo_py_val["findings"] == []
    assert sem.is_heavy_capability("architecture", repo_py_manifest) is True
    assert sem.is_heavy_capability("test", repo_py_manifest) is True
    assert sem.is_heavy_capability("lint", repo_py_manifest) is False

    # 4. estimate_heartbeat.py --epic-dir <slug> --wave 1 --json with 2 parallel tasks (4 files each)
    slug = "parallel_wave_demo"
    epic_dir = tmp_path / ".devtool" / "epic" / slug
    _write_task_md(
        epic_dir,
        "task_01_alpha",
        ["a1.py", "a2.py", "a3.py", "a4.py"],
        epic_slug=slug,
    )
    _write_task_md(
        epic_dir,
        "task_02_beta",
        ["b1.py", "b2.py", "b3.py", "b4.py"],
        epic_slug=slug,
    )

    proc = subprocess.run(
        [
            sys.executable,
            str(ESTIMATE_SCRIPT),
            "--epic-dir",
            slug,
            "--wave",
            "1",
            "--json",
        ],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["parallel_slots"] == 2
    assert payload["tasks_count"] == 2
    assert payload["files_count"] == 8
    assert payload["estimated_sec"] == 50, payload
    assert payload["tier"] == "light"

    # Explicit --parallel-slots 1 yields legacy linear sum 5 + 2*25 + 8*5 = 95s
    proc_seq = subprocess.run(
        [
            sys.executable,
            str(ESTIMATE_SCRIPT),
            "--epic-dir",
            slug,
            "--wave",
            "1",
            "--parallel-slots",
            "1",
            "--json",
        ],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_seq.returncode == 0, proc_seq.stderr
    payload_seq = json.loads(proc_seq.stdout)
    assert payload_seq["parallel_slots"] == 1
    assert payload_seq["estimated_sec"] == 95


def _verify_gfhs_ec_01_zero_slots_disables_lock_and_real_home_unifies_profiles(
    tmp_path: Path,
) -> None:
    """[GFHS-EC-01] D3NEXUS_HEAVY_QUALITY_SLOTS=0 disables locking and REAL_HOME unifies lock directory across isolated profile HOME paths."""
    sem = _load_semaphore_module()

    shared_host = tmp_path / "shared_host"
    p1_home = tmp_path / "p1"
    p2_home = tmp_path / "p2"
    expected_locks = shared_host / ".d3nexus" / "locks"

    env_p1 = {"HOME": str(p1_home), "REAL_HOME": str(shared_host)}
    env_p2 = {"HOME": str(p2_home), "REAL_HOME": str(shared_host)}

    assert sem.resolve_lock_dir(env_p1) == expected_locks
    assert sem.resolve_lock_dir(env_p2) == expected_locks
    assert sem.resolve_heavy_slot_count(env=env_p1) == 4
    assert sem.resolve_heavy_slot_count(env=env_p2) == 4

    # Explicit D3NEXUS_HEAVY_QUALITY_SLOTS=0 disables locking and opens 0 lock files
    env_zero = {**env_p1, "D3NEXUS_HEAVY_QUALITY_SLOTS": "0"}
    assert sem.resolve_heavy_slot_count(env=env_zero) == 0
    assert (
        sem.resolve_heavy_slot_count(
            registry_data={"host_heavy_concurrency": 4},
            env=env_zero,
        )
        == 0
    )

    zero_lock_dir = tmp_path / "never_created_locks"
    with sem.acquire_heavy_capability_slot(
        slot_count=0,
        lock_dir=zero_lock_dir,
    ) as slot_idx:
        assert slot_idx is None
    assert not zero_lock_dir.exists()

    # Lock-dir-scoped re-entrancy & test-runner isolation contracts
    explicit_dir = tmp_path / "explicit_locks"
    other_dir = tmp_path / "other_locks"
    reentrant_env = {
        "D3NEXUS_LOCK_DIR": str(explicit_dir),
        "D3NEXUS_HEAVY_SLOT_HELD_DIR": str(explicit_dir.resolve()),
        "D3NEXUS_HEAVY_QUALITY_SLOTS": "1",
    }
    assert sem.is_lock_dir_already_held(explicit_dir, env=reentrant_env) is True
    assert sem.is_lock_dir_already_held(env=reentrant_env) is True
    assert sem.is_lock_dir_already_held(explicit_dir, env={}) is False
    assert (
        sem.resolve_heavy_slot_count(
            registry_data={"host_heavy_concurrency": 1},
            env=reentrant_env,
        )
        == 0
    )

    distinct_dir_env = {
        "D3NEXUS_LOCK_DIR": str(explicit_dir),
        "D3NEXUS_HEAVY_SLOT_HELD_DIR": str(other_dir.resolve()),
    }
    assert sem.is_lock_dir_already_held(explicit_dir, env=distinct_dir_env) is False
    assert (
        sem.resolve_heavy_slot_count(
            registry_data={"host_heavy_concurrency": 1},
            env=distinct_dir_env,
        )
        == 1
    )

    # Pytest / verify.sh isolation when no explicit lock overrides exist
    assert sem.resolve_heavy_slot_count(env={"VERIFY_SH_ACTIVE": "1"}) == 0
    assert sem.resolve_heavy_slot_count(env={"PYTEST_CURRENT_TEST": "t::x"}) == 0
    assert (
        sem.resolve_heavy_slot_count(
            env={
                "PYTEST_CURRENT_TEST": "t::x",
                "D3NEXUS_LOCK_DIR": str(explicit_dir),
            }
        )
        == 4
    )
    assert (
        sem.resolve_heavy_slot_count(
            registry_data={"host_heavy_concurrency": 3},
            env={"PYTEST_CURRENT_TEST": "t::x"},
        )
        == 3
    )


def _verify_gfhs_ec_02_estimate_heartbeat_flat_backward_compat_and_odd_wave_batching(
    tmp_path: Path,
) -> None:
    """[GFHS-EC-02] estimate_heartbeat preserves legacy linear behavior for flat --tasks-count callers and batches odd task counts cleanly."""
    eh = _load_estimator_module()

    # 3-task Wave 1 epic with task costs [45s, 35s, 30s] under parallel_slots=2
    epic_dir = tmp_path / ".devtool" / "epic" / "odd_wave"
    _write_task_md(
        epic_dir,
        "task_01_heavy",
        ["f1.py", "f2.py", "f3.py", "f4.py"],  # 25 + 4*5 = 45s
        epic_slug="odd_wave",
    )
    _write_task_md(
        epic_dir,
        "task_02_medium",
        ["g1.py", "g2.py"],  # 25 + 2*5 = 35s
        epic_slug="odd_wave",
    )
    _write_task_md(
        epic_dir,
        "task_03_light",
        ["h1.py"],  # 25 + 1*5 = 30s
        epic_slug="odd_wave",
    )

    wave_est = eh.estimate_workload(epic_dir=epic_dir, wave=1, parallel_slots=2)
    assert wave_est["parallel_slots"] == 2
    assert wave_est["tasks_count"] == 3
    assert wave_est["files_count"] == 7
    assert wave_est["estimated_sec"] == 80  # 5 + max(45, 35) + max(30)
    assert wave_est["tier"] == "medium"

    # Default parallel_slots on epic_dir is also 2
    default_wave_est = eh.estimate_workload(epic_dir=epic_dir, wave=1)
    assert default_wave_est["parallel_slots"] == 2
    assert default_wave_est["estimated_sec"] == 80

    # Standalone flat call without epic_dir preserves backward-compatible parallel_slots=1
    flat_est = eh.estimate_workload(tasks_count=2, files_count=8)
    assert flat_est["parallel_slots"] == 1
    assert flat_est["estimated_sec"] == 95  # 5 + 2*25 + 8*5

    # Explicit parallel_slots on flat call distributes files cleanly across batches
    flat_parallel = eh.estimate_workload(tasks_count=2, files_count=8, parallel_slots=2)
    assert flat_parallel["parallel_slots"] == 2
    assert flat_parallel["estimated_sec"] == 50  # 5 + max(45, 45)

    # Multi-wave epic (wave=None) batches each topological layer separately
    _write_task_md(
        epic_dir,
        "task_04_wave2",
        ["w2_a.py", "w2_b.py"],  # 25 + 2*5 = 35s
        epic_slug="odd_wave",
        blockers=["task_01_heavy"],
    )
    full_epic_est = eh.estimate_workload(epic_dir=epic_dir, parallel_slots=2)
    assert full_epic_est["estimated_sec"] == 115  # 5 + (45 + 30) + 35

    # Explicit wave frontmatter + zero/negative parallel_slots clamping to 1
    fm_epic = tmp_path / ".devtool" / "epic" / "fm_wave"
    _write_task_md(fm_epic, "task_01_w1", ["a.py"], epic_slug="fm_wave", wave=1)
    _write_task_md(fm_epic, "task_02_w1", ["b.py"], epic_slug="fm_wave", wave=1)
    _write_task_md(fm_epic, "task_03_w2", ["c.py"], epic_slug="fm_wave", wave=2)
    assert eh.estimate_workload(epic_dir=fm_epic, wave=1)["estimated_sec"] == 35
    assert eh.estimate_workload(epic_dir=fm_epic)["estimated_sec"] == 65
    clamped = eh.estimate_workload(epic_dir=fm_epic, wave=1, parallel_slots=0)
    assert clamped["parallel_slots"] == 1
    assert clamped["estimated_sec"] == 65  # 5 + 2*25 + 2*5


def _verify_gfhs_ar_01_semaphore_stdlib_purity_and_no_upward_imports() -> None:
    """[GFHS-AR-01] _host_heavy_semaphore maintains 100% Python 3 stdlib purity and zero upward lifecycle imports."""
    assert SEMAPHORE_SCRIPT.is_file()
    source = SEMAPHORE_SCRIPT.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(SEMAPHORE_SCRIPT))

    imported_top_modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_top_modules.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"Unexpected relative import in {SEMAPHORE_SCRIPT}"
            if node.module:
                imported_top_modules.add(node.module.split(".", 1)[0])

    forbidden = {
        "verify_polyglot_registry",
        "validate_web_quality",
        "check_task_contract",
        "lifecycle_runner",
    }
    assert imported_top_modules.isdisjoint(forbidden), (
        f"Forbidden upward import(s): {imported_top_modules & forbidden}"
    )

    non_stdlib = imported_top_modules - sys.stdlib_module_names
    assert not non_stdlib, f"Non-stdlib import(s) found: {sorted(non_stdlib)}"

    # Verify clean isolated Python 3 import with -I
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            (
                f"import sys; sys.path.insert(0, {str(QC_SCRIPTS)!r}); "
                "import _host_heavy_semaphore as m; "
                "assert hasattr(m, 'HeavySlotAbortedError'); "
                "assert hasattr(m, 'DEFAULT_HEAVY_CAPABILITIES'); "
                "assert hasattr(m, 'resolve_lock_dir'); "
                "assert hasattr(m, 'is_lock_dir_already_held'); "
                "assert hasattr(m, 'resolve_heavy_slot_count'); "
                "assert hasattr(m, 'is_heavy_capability'); "
                "assert hasattr(m, 'acquire_heavy_capability_slot'); "
                "print('OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "OK"


def _verify_gfhs_fr_01_infra_error_fallback_vs_flock_contention_polling(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[GFHS-FR-01] Lock-infrastructure open/mkdir failure degrades gracefully with stderr warning while normal flock contention continues polling."""
    sem = _load_semaphore_module()

    # 1. Non-directory file blocking lock_dir mkdir -> warning to stderr, yields None
    blocker_file = tmp_path / "not_a_directory"
    blocker_file.write_text("file-blocking-mkdir", encoding="utf-8")
    stderr_buf = io.StringIO()
    with (
        contextlib.redirect_stderr(stderr_buf),
        sem.acquire_heavy_capability_slot(
            slot_count=2,
            lock_dir=blocker_file,
        ) as slot_idx,
    ):
        assert slot_idx is None
    warn_lines = [ln for ln in stderr_buf.getvalue().splitlines() if ln.strip()]
    assert len(warn_lines) == 1, warn_lines
    assert "warning: host heavy semaphore unavailable" in warn_lines[0]
    assert "proceeding unlocked" in warn_lines[0]

    # 2. Read-only directory blocking lock file open (non-root) -> warning to stderr, yields None
    if os.geteuid() != 0:
        ro_dir = tmp_path / "readonly_locks"
        ro_dir.mkdir()
        ro_dir.chmod(0o555)
        ro_stderr = io.StringIO()
        try:
            with (
                contextlib.redirect_stderr(ro_stderr),
                sem.acquire_heavy_capability_slot(
                    slot_count=1,
                    lock_dir=ro_dir,
                ) as ro_slot,
            ):
                assert ro_slot is None
        finally:
            ro_dir.chmod(0o755)
        ro_lines = [ln for ln in ro_stderr.getvalue().splitlines() if ln.strip()]
        assert len(ro_lines) == 1, ro_lines
        assert "proceeding unlocked" in ro_lines[0]

    # 3. Unsupported flock filesystem (ENOSYS) -> warning to stderr, yields None
    enosys_dir = tmp_path / "enosys_locks"
    orig_flock = sem.fcntl.flock

    def _raise_enosys(_fd: int, _op: int) -> None:
        raise OSError(errno.ENOSYS, "Function not implemented")

    monkeypatch.setattr(sem.fcntl, "flock", _raise_enosys)
    enosys_stderr = io.StringIO()
    with (
        contextlib.redirect_stderr(enosys_stderr),
        sem.acquire_heavy_capability_slot(
            slot_count=1,
            lock_dir=enosys_dir,
        ) as enosys_slot,
    ):
        assert enosys_slot is None
    monkeypatch.setattr(sem.fcntl, "flock", orig_flock)
    assert len([ln for ln in enosys_stderr.getvalue().splitlines() if ln.strip()]) == 1

    # 4. Normal flock EAGAIN/BlockingIOError contention -> NEVER falls back unlocked; polls until released
    contend_dir = tmp_path / "contend_locks"
    contend_dir.mkdir()
    ready_file = tmp_path / "holder_ready"
    holder_script = tmp_path / "holder_short.py"
    holder_script.write_text(
        "import fcntl, os, sys, time\n"
        "from pathlib import Path\n"
        "lock_path = Path(sys.argv[1])\n"
        "ready_path = Path(sys.argv[2])\n"
        "fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)\n"
        "fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
        "ready_path.write_text('ready', encoding='utf-8')\n"
        "time.sleep(0.35)\n"
        "fcntl.flock(fd, fcntl.LOCK_UN)\n"
        "os.close(fd)\n",
        encoding="utf-8",
    )
    holder = subprocess.Popen(
        [
            sys.executable,
            str(holder_script),
            str(contend_dir / "heavy_quality_slot_1.lock"),
            str(ready_file),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert _wait_for_path(ready_file, timeout=5.0), "Holder did not acquire lock"
        wait_ticks: list[float] = []
        contend_stderr = io.StringIO()
        t_start = time.monotonic()
        with (
            contextlib.redirect_stderr(contend_stderr),
            sem.acquire_heavy_capability_slot(
                slot_count=1,
                lock_dir=contend_dir,
                poll_interval=0.05,
                heartbeat_interval=0.10,
                on_wait_tick=lambda: wait_ticks.append(time.monotonic()),
            ) as acquired_slot,
        ):
            waited_sec = time.monotonic() - t_start
            assert acquired_slot == 1
        assert waited_sec >= 0.25, f"Returned too early (unlocked?): {waited_sec:.3f}s"
        assert len(wait_ticks) >= 1, "Expected on_wait_tick callback during contention"
        assert contend_stderr.getvalue() == "", contend_stderr.getvalue()
    finally:
        out, err = holder.communicate(timeout=5.0)
        assert holder.returncode == 0, f"{err}\n{out}"


def _verify_gfhs_fr_02_aborted_waiter_raises_custom_error_without_fallback(
    tmp_path: Path,
) -> None:
    """[GFHS-FR-02] Aborted waiter raises HeavySlotAbortedError within 0.50 seconds without triggering unlocked OSError fallback."""
    sem = _load_semaphore_module()

    assert issubclass(sem.HeavySlotAbortedError, Exception)
    assert not issubclass(sem.HeavySlotAbortedError, OSError)

    lock_dir = tmp_path / "abort_locks"
    lock_dir.mkdir()
    slot_file = lock_dir / "heavy_quality_slot_1.lock"
    ready_file = tmp_path / "indef_ready"
    release_file = tmp_path / "indef_release"
    sentinel_text = "EXTERNAL_HOLDER_LOCK_SENTINEL\n"

    holder_script = tmp_path / "holder_indef.py"
    holder_script.write_text(
        "import fcntl, os, sys, time\n"
        "from pathlib import Path\n"
        "lock_path = Path(sys.argv[1])\n"
        "ready_path = Path(sys.argv[2])\n"
        "release_path = Path(sys.argv[3])\n"
        "sentinel = sys.argv[4]\n"
        "fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)\n"
        "fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
        "os.ftruncate(fd, 0)\n"
        "os.lseek(fd, 0, os.SEEK_SET)\n"
        "os.write(fd, sentinel.encode('utf-8'))\n"
        "ready_path.write_text('ready', encoding='utf-8')\n"
        "deadline = time.monotonic() + 15.0\n"
        "while not release_path.exists() and time.monotonic() < deadline:\n"
        "    time.sleep(0.02)\n"
        "fcntl.flock(fd, fcntl.LOCK_UN)\n"
        "os.close(fd)\n",
        encoding="utf-8",
    )

    holder = subprocess.Popen(
        [
            sys.executable,
            str(holder_script),
            str(slot_file),
            str(ready_file),
            str(release_file),
            sentinel_text,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert _wait_for_path(ready_file, timeout=5.0), "Holder did not start"

        abort_event = threading.Event()
        timer = threading.Timer(0.15, abort_event.set)
        timer.start()

        body_entered = False
        stderr_buf = io.StringIO()
        t0 = time.monotonic()
        try:
            with (
                contextlib.redirect_stderr(stderr_buf),
                pytest.raises(sem.HeavySlotAbortedError) as exc_info,
                sem.acquire_heavy_capability_slot(
                    slot_count=1,
                    lock_dir=lock_dir,
                    poll_interval=0.25,
                    is_aborted=abort_event.is_set,
                ),
            ):
                body_entered = True
        finally:
            timer.cancel()

        elapsed = time.monotonic() - t0
        assert not isinstance(exc_info.value, OSError)
        assert body_entered is False
        assert 0.14 <= elapsed <= 0.50, f"Abort took {elapsed:.3f}s (expected <= 0.50s)"
        assert stderr_buf.getvalue() == "", stderr_buf.getvalue()

        # Verify external holder's lock is intact and its file payload was never modified
        probe_fd = os.open(slot_file, os.O_RDWR)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(probe_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(probe_fd)
        assert slot_file.read_text(encoding="utf-8") == sentinel_text
    finally:
        release_file.write_text("release", encoding="utf-8")
        out, err = holder.communicate(timeout=5.0)
        assert holder.returncode == 0, f"{err}\n{out}"


def _verify_gfhs_fr_03_validators_reject_invalid_concurrency_and_heavy_capabilities() -> (
    None
):
    """[GFHS-FR-03] Validator rejects negative or boolean host_heavy_concurrency and malformed heavy_capabilities."""
    vqc = _load_qc_module("validate_quality_contract")
    common = _load_qc_module("_provider_manifest_common")
    validators = _load_stack_validators()

    # Invalid host_heavy_concurrency in check_quality.json
    for bad_hhc in (-1, True, False, "2", 1.5, None):
        res = vqc.validate_registry(
            {
                "schema_version": 1,
                "host_heavy_concurrency": bad_hhc,
                "providers": [
                    {
                        "id": "python-core",
                        "skill": "d3nexus:python-quality-check",
                        "required": True,
                        "profiles": ["pr", "epic"],
                    }
                ],
            },
            "epic",
            available_skills={"d3nexus:python-quality-check"},
        )
        assert res["status"] == "BLOCKED", f"Expected BLOCKED for {bad_hhc!r}: {res}"
        codes = [f["code"] for f in res["findings"]]
        assert "invalid_host_heavy_concurrency" in codes, (bad_hhc, res)

    # Invalid heavy_capabilities in provider manifests
    bad_heavy_cases: list[Any] = [
        ["../bad"],
        [""],
        ["UPPER_CASE"],
        ["bad-dash"],
        [123],
        "test",
    ]
    for bad_heavy in bad_heavy_cases:
        direct_findings = common.validate_additive_provider_fields(
            {"heavy_capabilities": bad_heavy}
        )
        direct_codes = [f["code"] for f in direct_findings]
        assert "invalid_heavy_capabilities" in direct_codes, (
            bad_heavy,
            direct_findings,
        )

        for stack in ALL_STACKS:
            manifest = _minimal_stack_manifest(stack)
            manifest["heavy_capabilities"] = bad_heavy
            res = validators[stack](manifest, "epic")
            assert res["status"] == "BLOCKED", (stack, bad_heavy, res)
            codes = [f["code"] for f in res["findings"]]
            assert "invalid_heavy_capabilities" in codes, (stack, bad_heavy, res)

        cap_res = vqc.validate_capability_manifest(
            {**_minimal_stack_manifest("python"), "heavy_capabilities": bad_heavy},
            "epic",
        )
        assert cap_res["status"] == "BLOCKED", (bad_heavy, cap_res)
        assert "invalid_heavy_capabilities" in [f["code"] for f in cap_res["findings"]]


class TestGfhsSemaphoreAndEstimator_Integration:
    """Tier C integration suite providing integration provenance for GFHS Task 01 scenarios."""

    def test_gfhs_hp_01_semaphore_bounds_concurrency_and_bypasses_static(
        self, tmp_path: Path
    ) -> None:
        """[GFHS-HP-01] Host heavy-capability semaphore bounds concurrent processes to K=2 while static checks execute with zero wait."""
        _verify_gfhs_hp_01_semaphore_bounds_concurrency_and_bypasses_static(tmp_path)

    def test_gfhs_hp_02_schemas_validators_repo_python_and_wave_estimator(
        self, tmp_path: Path
    ) -> None:
        """[GFHS-HP-02] Registry/provider schemas accept host_heavy_concurrency and heavy_capabilities, .agents/quality/python-quality.json locks architecture, and estimate_heartbeat computes wave max() batches."""
        _verify_gfhs_hp_02_schemas_validators_repo_python_and_wave_estimator(tmp_path)

    def test_gfhs_ec_01_zero_slots_disables_lock_and_real_home_unifies_profiles(
        self, tmp_path: Path
    ) -> None:
        """[GFHS-EC-01] D3NEXUS_HEAVY_QUALITY_SLOTS=0 disables locking and REAL_HOME unifies lock directory across isolated profile HOME paths."""
        _verify_gfhs_ec_01_zero_slots_disables_lock_and_real_home_unifies_profiles(
            tmp_path
        )

    def test_gfhs_ec_02_estimate_heartbeat_flat_backward_compat_and_odd_wave_batching(
        self, tmp_path: Path
    ) -> None:
        """[GFHS-EC-02] estimate_heartbeat preserves legacy linear behavior for flat --tasks-count callers and batches odd task counts cleanly."""
        _verify_gfhs_ec_02_estimate_heartbeat_flat_backward_compat_and_odd_wave_batching(
            tmp_path
        )

    def test_gfhs_ar_01_semaphore_stdlib_purity_and_no_upward_imports(self) -> None:
        """[GFHS-AR-01] _host_heavy_semaphore maintains 100% Python 3 stdlib purity and zero upward lifecycle imports."""
        _verify_gfhs_ar_01_semaphore_stdlib_purity_and_no_upward_imports()

    def test_gfhs_fr_01_infra_error_fallback_vs_flock_contention_polling(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """[GFHS-FR-01] Lock-infrastructure open/mkdir failure degrades gracefully with stderr warning while normal flock contention continues polling."""
        _verify_gfhs_fr_01_infra_error_fallback_vs_flock_contention_polling(
            tmp_path, monkeypatch
        )

    def test_gfhs_fr_02_aborted_waiter_raises_custom_error_without_fallback(
        self, tmp_path: Path
    ) -> None:
        """[GFHS-FR-02] Aborted waiter raises HeavySlotAbortedError within 0.50 seconds without triggering unlocked OSError fallback."""
        _verify_gfhs_fr_02_aborted_waiter_raises_custom_error_without_fallback(tmp_path)

    def test_gfhs_fr_03_validators_reject_invalid_concurrency_and_heavy_capabilities(
        self,
    ) -> None:
        """[GFHS-FR-03] Validator rejects negative or boolean host_heavy_concurrency and malformed heavy_capabilities."""
        _verify_gfhs_fr_03_validators_reject_invalid_concurrency_and_heavy_capabilities()
