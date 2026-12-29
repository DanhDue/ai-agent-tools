"""Integration tests for heavy-gate turn locking, disk preflight, pinned bases, and cache diagnostics.

Covers: MLQ-HP-05, MLQ-EC-04, MLQ-ST-03, MLQ-ST-04, MLQ-AR-03, MLQ-FR-03.
"""

from __future__ import annotations

import datetime
import fcntl
import importlib
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any
from unittest import mock

import gpr_support
import pytest
import vint_support as support

KIT_ROOT = Path(__file__).resolve().parents[1]
LANDING_QUEUE_SCRIPT = KIT_ROOT / "scripts" / "landing_queue.py"
QC_SCRIPTS = KIT_ROOT / "skills" / "quality_check" / "resources" / "scripts"

vpr = support.load_script_module("verify_polyglot_registry")


def _load_qc_module(name: str) -> Any:
    if str(QC_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(QC_SCRIPTS))
    return importlib.import_module(name)


def _load_landing_queue() -> Any:
    scripts_dir = str(KIT_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    return importlib.import_module("landing_queue")


def _audited_epic_with_develop(tmp_path: Path) -> tuple[Path, str]:
    orig_quality_files = gpr_support.quality_files

    def _quality_with_develop(checks: Any, profiles: Any = None) -> dict[str, str]:
        files = orig_quality_files(checks, profiles)
        reg = json.loads(files[gpr_support.REGISTRY])
        reg["base_ref"] = "develop"
        files[gpr_support.REGISTRY] = json.dumps(reg, indent=2) + "\n"
        return files

    with mock.patch.object(gpr_support, "quality_files", _quality_with_develop):
        worktree = gpr_support.audited_epic(tmp_path).worktree
    pin_sha = _setup_develop_branch(worktree)
    return worktree, pin_sha


def _iso_after(base_iso: str, *, minutes: int) -> str:
    dt = datetime.datetime.fromisoformat(base_iso.replace("Z", "+00:00"))
    return (
        (dt + datetime.timedelta(minutes=minutes))
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _base_env(tmp_path: Path, **overrides: str | None) -> dict[str, str]:
    lock_dir = tmp_path / "_locks"
    lock_dir.mkdir(exist_ok=True)
    return gpr_support.env(
        tmp_path,
        D3NEXUS_LOCK_DIR=str(lock_dir),
        **overrides,
    )


def _run_vpr(
    tmp_path: Path,
    repo: Path,
    *args: str,
    **env_overrides: str | None,
) -> subprocess.CompletedProcess[str]:
    lock_dir = tmp_path / "_locks"
    lock_dir.mkdir(exist_ok=True)
    return gpr_support.run(
        tmp_path,
        repo,
        gpr_support.VERIFY,
        *args,
        D3NEXUS_LOCK_DIR=str(lock_dir),
        **env_overrides,
    )


def _run_lq(
    tmp_path: Path,
    repo: Path,
    *args: str,
    **env_overrides: str | None,
) -> subprocess.CompletedProcess[str]:
    lock_dir = tmp_path / "_locks"
    lock_dir.mkdir(exist_ok=True)
    return gpr_support.run(
        tmp_path,
        repo,
        LANDING_QUEUE_SCRIPT,
        *args,
        D3NEXUS_LOCK_DIR=str(lock_dir),
        **env_overrides,
    )


def _setup_develop_branch(repo: Path) -> str:
    pin_sha = support.git(repo, "rev-parse", "main")
    support.git(repo, "branch", "develop", pin_sha)
    return pin_sha


def _write_manifest(repo: Path, manifest: dict[str, Any]) -> None:
    support.write_files(
        repo,
        {".agents/quality/python-quality.json": json.dumps(manifest, indent=2) + "\n"},
    )


def _commit_on_branch_via_worktree(
    tmp_path: Path,
    repo: Path,
    branch: str,
    message: str,
    files: dict[str, str],
) -> str:
    wt = tmp_path / f"_wt_{branch.replace('/', '_')}_{int(time.time() * 1000)}"
    support.git(repo, "worktree", "add", "-q", str(wt), branch)
    try:
        support.commit(wt, message, files)
        return support.git(wt, "rev-parse", "HEAD")
    finally:
        support.git(repo, "worktree", "remove", "--force", str(wt))


def _set_registry_base_ref(repo: Path, base_ref: str) -> None:
    reg_path = repo / gpr_support.REGISTRY
    reg_data = json.loads(reg_path.read_text(encoding="utf-8"))
    reg_data["base_ref"] = base_ref
    reg_path.write_text(json.dumps(reg_data, indent=2) + "\n", encoding="utf-8")


@pytest.fixture(autouse=True)
def _isolate_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, folder in (
        ("HOME", "home"),
        ("REAL_HOME", "home"),
        ("D3NEXUS_LOCK_DIR", "_locks"),
        ("D3NEXUS_WORKER_DIR", "_workers"),
    ):
        path = tmp_path / folder
        path.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(path))
    for name in gpr_support.AMBIENT:
        monkeypatch.delenv(name, raising=False)


def test_mlq_hp_05_pinned_receipt_upgrade_when_base_unchanged(
    tmp_path: Path,
) -> None:
    """[MLQ-HP-05] [Tier C - Integration] Pinned Pre-Review Gate passes with pinned metadata and upgrades only when live base matches."""
    worktree, pin_sha = _audited_epic_with_develop(tmp_path)

    ran = _run_vpr(
        tmp_path,
        worktree,
        gpr_support.REGISTRY,
        "--profile",
        "epic",
        "--execute",
        "--base-ref",
        pin_sha,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    support.write_proof_receipt(worktree, epic_dir="demo")

    receipt = gpr_support.receipt(worktree)
    assert receipt["base_mode"] == "pinned"
    assert receipt["base_branch"] == "develop"
    assert receipt["base_moved_during_run"] is False
    assert receipt["landing_certified"] is False
    assert receipt["gate4_complete"] is False

    marked = _run_vpr(
        tmp_path,
        worktree,
        "--mark-pre-review-complete",
        "--base-ref",
        pin_sha,
    )
    assert marked.returncode == 0, marked.stdout + marked.stderr
    receipt = gpr_support.receipt(worktree)
    assert receipt["pre_review_complete"] is True
    assert receipt["base_mode"] == "pinned"
    assert receipt["landing_certified"] is False
    assert receipt["gate4_complete"] is False

    gpr_support.record_review(tmp_path, worktree)
    finalized = _run_vpr(
        tmp_path,
        worktree,
        "--finalize-pre-review",
        "--epic-dir",
        "demo",
        "--base-ref",
        "develop",
    )
    assert finalized.returncode == 0, finalized.stdout + finalized.stderr
    upgraded = gpr_support.receipt(worktree)
    assert upgraded["base_mode"] == "branch"
    assert upgraded["base_ref"] == "develop"
    assert upgraded["base_branch"] == "develop"
    assert upgraded["landing_certified"] is True
    assert upgraded["gate4_complete"] is True


def test_mlq_ec_04_heavy_base_ref_warns_and_reports_base_ref_moved(
    tmp_path: Path,
) -> None:
    """[MLQ-EC-04] [Tier C - Integration] Heavy capability embedding base_ref warns on --plan and reports base_ref_moved on cache miss."""
    cache_mod = _load_qc_module("_capability_cache")
    repo = gpr_support.epic_repo(
        tmp_path,
        checks={
            "coverage": gpr_support.check(
                "import pathlib; pathlib.Path('build/cov.xml').parent.mkdir(parents=True, exist_ok=True); "
                "pathlib.Path('build/cov.xml').write_text('<cov/>')"
            )
        },
        profiles={"pr": ["coverage"], "epic": ["coverage"]},
    )
    _setup_develop_branch(repo)
    _set_registry_base_ref(repo, "develop")
    manifest_path = repo / ".agents" / "quality" / "python-quality.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["capabilities"]["coverage"] = {
        "command": [
            sys.executable,
            "-c",
            (
                "import pathlib, sys; "
                "assert sys.argv[1]; "
                "p = pathlib.Path('build/cov.xml'); "
                "p.parent.mkdir(parents=True, exist_ok=True); "
                "p.write_text('<cov/>')"
            ),
            "{base_ref}",
        ],
        "threshold": 0.0,
    }
    manifest["heavy_capabilities"] = ["coverage"]
    cache_entry = {
        "closure": ["src/app.py"],
        "artifacts": ["build/cov.xml"],
    }
    manifest["capability_cache"] = {"coverage": cache_entry}
    _write_manifest(repo, manifest)
    support.git(repo, "add", ".")
    support.git(repo, "commit", "-q", "-m", "[DEMO] Add cached heavy coverage")

    first_run = _run_vpr(
        tmp_path,
        repo,
        gpr_support.REGISTRY,
        "--profile",
        "epic",
        "--execute",
        "--base-ref",
        "develop",
    )
    assert first_run.returncode == 0, first_run.stdout + first_run.stderr

    # Advance develop to base_sha_2 without touching src/app.py on the epic branch.
    _commit_on_branch_via_worktree(
        tmp_path,
        repo,
        "develop",
        "[BASE] Advance develop",
        {"docs/base_note.md": "advance\n"},
    )

    plan_json = _run_vpr(
        tmp_path,
        repo,
        gpr_support.REGISTRY,
        "--profile",
        "epic",
        "--plan",
        "--base-ref",
        "develop",
    )
    assert plan_json.returncode == 0, plan_json.stdout + plan_json.stderr
    plan_data = json.loads(plan_json.stdout)
    assert any(
        "coverage" in w and "{base_ref}" in w for w in plan_data.get("warnings", [])
    ), plan_data

    plan_compact = _run_vpr(
        tmp_path,
        repo,
        gpr_support.REGISTRY,
        "--profile",
        "epic",
        "--plan",
        "--compact",
        "--base-ref",
        "develop",
    )
    assert plan_compact.returncode == 0, plan_compact.stdout + plan_compact.stderr
    assert "PLAN_WARN:" in plan_compact.stdout
    assert "coverage" in plan_compact.stdout
    cov_step = next(s for s in plan_data["steps"] if s["capability"] == "coverage")
    assert cov_step["cache_status"] == "miss:base_ref_moved", cov_step

    substituted = [
        arg.replace("{base_ref}", "develop")
        for arg in manifest["capabilities"]["coverage"]["command"]
    ]
    miss = cache_mod.lookup(
        repo,
        "python",
        "coverage",
        cache_entry,
        substituted,
        "develop",
        "epic",
        uses_base_ref=True,
    )
    assert miss["hit"] is False
    assert miss["reason"] == "base_ref_moved"


def test_mlq_st_03_verifying_lease_holds_while_lock_live_and_expires_after_exit(
    tmp_path: Path,
) -> None:
    """[MLQ-ST-03] [Tier C - Integration] VERIFYING lease does not expire while matching heavy_gate_turn.lock is live, and expires 15m after lock exit."""
    sem = _load_qc_module("_host_heavy_semaphore")
    lock_dir = tmp_path / "_locks"
    lock_dir.mkdir(exist_ok=True)
    t0 = "2026-12-29T10:00:00Z"

    # Case A: with receipt -> releases to PARKED_READY 16m after lock exit.
    (tmp_path / "case_a").mkdir()
    repo_a = gpr_support.epic_repo(tmp_path / "case_a")
    _setup_develop_branch(repo_a)
    _enqueue_and_claim(tmp_path, repo_a, epic="epic-1", t0=t0)
    receipt_path = repo_a / gpr_support.RECEIPT
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text('{"status":"PASS"}\n', encoding="utf-8")

    _verify_lock_live_and_expiry(
        tmp_path=tmp_path,
        repo=repo_a,
        sem=sem,
        lock_dir=lock_dir,
        t0=t0,
        set_receipt=str(receipt_path),
        expected_after_exit="PARKED_READY",
    )

    # Case B: without receipt -> releases to QUEUED 16m after lock exit.
    (tmp_path / "case_b").mkdir()
    repo_b = gpr_support.epic_repo(tmp_path / "case_b")
    _setup_develop_branch(repo_b)
    _enqueue_and_claim(tmp_path, repo_b, epic="epic-1", t0=t0)

    _verify_lock_live_and_expiry(
        tmp_path=tmp_path,
        repo=repo_b,
        sem=sem,
        lock_dir=lock_dir,
        t0=t0,
        set_receipt=None,
        expected_after_exit="QUEUED",
    )


def _enqueue_and_claim(
    tmp_path: Path,
    repo: Path,
    *,
    epic: str,
    t0: str,
) -> None:
    enq = _run_lq(
        tmp_path,
        repo,
        "enqueue",
        "--epic",
        epic,
        "--branch",
        "epic/demo",
        "--base",
        "develop",
        "--review-done-at",
        t0,
        "--now",
        t0,
    )
    assert enq.returncode == 0, enq.stdout + enq.stderr
    clm = _run_lq(
        tmp_path,
        repo,
        "claim",
        "--epic",
        epic,
        "--base",
        "develop",
        "--now",
        t0,
    )
    assert clm.returncode == 0, clm.stdout + clm.stderr


def _verify_lock_live_and_expiry(
    *,
    tmp_path: Path,
    repo: Path,
    sem: Any,
    lock_dir: Path,
    t0: str,
    set_receipt: str | None,
    expected_after_exit: str,
) -> None:
    ready_file = repo.parent / "holder_ready"
    release_file = repo.parent / "holder_release"
    child_code = (
        "import pathlib, sys, time\n"
        f"sys.path.insert(0, {str(QC_SCRIPTS)!r})\n"
        "import _host_heavy_semaphore as sem\n"
        f"ready = pathlib.Path({str(ready_file)!r})\n"
        f"release = pathlib.Path({str(release_file)!r})\n"
        f"with sem.acquire_heavy_gate_turn(lock_dir=pathlib.Path({str(lock_dir)!r}), repo_name='demo', epic_slug='epic-1', profile='epic', phase='VERIFYING'):\n"
        "    ready.write_text('ok', encoding='utf-8')\n"
        "    deadline = time.monotonic() + 30\n"
        "    while not release.exists() and time.monotonic() < deadline:\n"
        "        time.sleep(0.05)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", child_code],
        env=_base_env(tmp_path),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        gpr_support.until(ready_file.exists, limit=15)
        holder = sem.read_heavy_gate_holder(lock_dir)["holder"]
        assert holder is not None and holder["pid"] == proc.pid

        set_args = [
            "set-state",
            "--epic",
            "epic-1",
            "--state",
            "VERIFYING",
            "--base",
            "develop",
            "--runner-pid",
            str(holder["pid"]),
            "--runner-started",
            str(holder["started"]),
            "--now",
            t0,
        ]
        if set_receipt is not None:
            set_args.extend(["--receipt-path", set_receipt])
        st = _run_lq(tmp_path, repo, *set_args)
        assert st.returncode == 0, st.stdout + st.stderr

        # At +90m with lock still held, VERIFYING does not expire.
        t90 = _iso_after(t0, minutes=90)
        s90 = _run_lq(
            tmp_path,
            repo,
            "status",
            "--base",
            "develop",
            "--now",
            t90,
            "--json",
        )
        assert s90.returncode == 0, s90.stdout + s90.stderr
        data90 = json.loads(s90.stdout)
        assert data90["active_turn"] is not None
        assert data90["active_turn"]["state"] == "VERIFYING"
        assert data90["active_turn"]["remaining_ttl_seconds"] is None
    finally:
        release_file.write_text("go", encoding="utf-8")
        proc.wait(timeout=15)

    # At +16m after last_lock_held_at (t90) with lock closed, releases cleanly.
    t106 = _iso_after(t0, minutes=106)
    s106 = _run_lq(
        tmp_path,
        repo,
        "status",
        "--base",
        "develop",
        "--now",
        t106,
        "--json",
    )
    assert s106.returncode == 0, s106.stdout + s106.stderr
    data106 = json.loads(s106.stdout)
    assert data106["active_turn"] is None
    if expected_after_exit == "PARKED_READY":
        assert any(p["epic"] == "epic-1" for p in data106["parked"])
    else:
        assert any(q["epic"] == "epic-1" for q in data106["queue"])


def test_mlq_st_04_base_moved_during_run_blocks_landing_certified(
    tmp_path: Path,
) -> None:
    """[MLQ-ST-04] [Tier C - Integration] Base branch moving mid-run emits BASE_MOVED_DURING_RUN and prevents landing_certified."""
    repo = gpr_support.epic_repo(tmp_path)
    _setup_develop_branch(repo)
    _set_registry_base_ref(repo, "develop")
    # Modify src/app.py on epic/demo so base move overlaps.
    support.commit(repo, "[DEMO] Update app", {"src/app.py": "VALUE = 2\n"})

    adv_wt = tmp_path / "adv_wt"
    support.git(repo, "worktree", "add", "-q", str(adv_wt), "develop")
    try:
        manifest_path = repo / ".agents" / "quality" / "python-quality.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["capabilities"]["test"] = [
            sys.executable,
            "-c",
            (
                "import pathlib, subprocess\n"
                f"wt = pathlib.Path({str(adv_wt)!r})\n"
                "(wt / 'src' / 'app.py').write_text('VALUE = 99\\n', encoding='utf-8')\n"
                "subprocess.run(['git', '-C', str(wt), 'add', 'src/app.py'], check=True)\n"
                "subprocess.run(['git', '-C', str(wt), 'commit', '-q', '-m', 'Advance develop app.py'], check=True)\n"
            ),
        ]
        _write_manifest(repo, manifest)
        support.git(repo, "add", ".")
        support.git(repo, "commit", "-q", "-m", "[DEMO] Wire mid-run base move test")

        ran = _run_vpr(
            tmp_path,
            repo,
            gpr_support.REGISTRY,
            "--profile",
            "epic",
            "--execute",
            "--base-ref",
            "develop",
        )
        assert ran.returncode == 0, ran.stdout + ran.stderr
        combined = ran.stdout + ran.stderr
        assert "BASE_MOVED_DURING_RUN:" in combined
        assert "src/app.py" in combined

        receipt = gpr_support.receipt(repo)
        assert receipt["base_moved_during_run"] is True
        assert receipt["landing_certified"] is False

        marked = vpr.mark_gate4_complete_on_receipt(
            repo, base_ref="develop", pre_review=False
        )
        assert marked["status"] == "FAIL"
        assert marked["reason"] == "base_moved_during_run"
    finally:
        support.git(repo, "worktree", "remove", "--force", str(adv_wt))


def test_mlq_ar_03_pinned_receipt_refused_when_live_base_moved(
    tmp_path: Path,
) -> None:
    """[MLQ-AR-03] [Tier C - Integration] Pinned-base receipts cannot be landing-certified when live base moved."""
    worktree = gpr_support.audited_epic(tmp_path).worktree
    pin_sha = _setup_develop_branch(worktree)
    _set_registry_base_ref(worktree, "develop")
    support.git(worktree, "add", gpr_support.REGISTRY)
    support.git(worktree, "commit", "-q", "-m", "[DEMO] Configure develop base_ref")

    ran = _run_vpr(
        tmp_path,
        worktree,
        gpr_support.REGISTRY,
        "--profile",
        "epic",
        "--execute",
        "--base-ref",
        pin_sha,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    support.write_proof_receipt(worktree, epic_dir="demo")

    _commit_on_branch_via_worktree(
        tmp_path,
        worktree,
        "develop",
        "[BASE] Advance develop past pin",
        {"docs/moved.md": "moved\n"},
    )

    marked = vpr.mark_gate4_complete_on_receipt(
        worktree, base_ref=pin_sha, pre_review=False
    )
    assert marked["status"] == "FAIL"
    assert marked["reason"] == "pinned_base_not_landing_certified"
    assert gpr_support.receipt(worktree)["landing_certified"] is False

    finalized = vpr.finalize_pre_review_receipt(
        worktree, epic_dir="demo", base_ref="develop"
    )
    assert finalized["status"] == "REBIND_INELIGIBLE"
    assert finalized["reason"] == "pinned_base_not_landing_certified"
    assert gpr_support.receipt(worktree)["landing_certified"] is False


def test_mlq_fr_03_disk_preflight_blocks_before_commands(
    tmp_path: Path,
) -> None:
    """[MLQ-FR-03] [Tier C - Integration] Preflight disk/memory failure unlinks no valid prior PR receipt and exits BLOCKED without running commands."""
    sem = _load_qc_module("_host_heavy_semaphore")
    marker = tmp_path / "sentinel_ran.txt"
    repo = gpr_support.epic_repo(
        tmp_path,
        checks={
            "sentinel": gpr_support.check(
                f"import pathlib; pathlib.Path({str(marker)!r}).write_text('ran', encoding='utf-8')"
            )
        },
        profiles={"pr": ["sentinel"], "epic": ["sentinel"]},
    )
    _setup_develop_branch(repo)
    _set_registry_base_ref(repo, "develop")
    support.git(repo, "add", gpr_support.REGISTRY)
    support.git(repo, "commit", "-q", "-m", "[DEMO] Configure develop base_ref")

    # Seed a valid prior PR receipt on disk.
    pr_receipt = {
        "status": "PASS",
        "profile": "pr",
        "repository_sha": support.git(repo, "rev-parse", "HEAD"),
        "base_ref": "develop",
        "base_mode": "branch",
        "landing_certified": False,
        "gate4_complete": False,
    }
    receipt_file = repo / gpr_support.RECEIPT
    receipt_file.parent.mkdir(parents=True, exist_ok=True)
    receipt_file.write_text(json.dumps(pr_receipt, indent=2) + "\n", encoding="utf-8")

    proc = _run_vpr(
        tmp_path,
        repo,
        gpr_support.REGISTRY,
        "--profile",
        "epic",
        "--execute",
        "--base-ref",
        "develop",
        D3NEXUS_SIMULATE_FREE_DISK_GB="10.0",
        D3NEXUS_GATE_MIN_FREE_DISK_GB="20.0",
    )
    assert proc.returncode == 2, proc.stdout + proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["status"] == "BLOCKED"
    assert any(
        isinstance(f, dict) and f.get("code") == "host_low_swap_disk"
        for f in payload.get("findings", [])
    ), payload
    assert not marker.exists()
    assert receipt_file.is_file()
    assert gpr_support.receipt(repo)["profile"] == "pr"
    assert sem.read_heavy_gate_holder(tmp_path / "_locks")["held"] is False


def test_classify_base_mode_head_and_full_refnames_vs_sha(tmp_path: Path) -> None:
    """Symbolic HEAD and full refnames classify as branch; raw commit SHAs classify as pinned."""
    repo = gpr_support.epic_repo(tmp_path)
    pin_sha = _setup_develop_branch(repo)

    assert vpr._classify_base_mode(repo, "HEAD") == "branch"
    assert vpr._classify_base_mode(repo, "develop") == "branch"
    assert vpr._classify_base_mode(repo, "refs/heads/develop") == "branch"
    assert vpr._classify_base_mode(repo, pin_sha) == "pinned"
    assert vpr._classify_base_mode(repo, pin_sha[:12]) == "pinned"
    assert vpr._classify_base_mode(repo, pin_sha, explicit_mode="branch") == "branch"
    assert vpr._classify_base_mode(repo, "develop", explicit_mode="pinned") == "pinned"


def test_finalize_pre_review_without_base_ref_resolves_live_branch_not_pin(
    tmp_path: Path,
) -> None:
    """Omitting --base-ref on --finalize-pre-review checks receipt['base_branch'], never <pin_sha>."""
    worktree, pin_sha = _audited_epic_with_develop(tmp_path)

    ran = _run_vpr(
        tmp_path,
        worktree,
        gpr_support.REGISTRY,
        "--profile",
        "epic",
        "--execute",
        "--base-ref",
        pin_sha,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    support.write_proof_receipt(worktree, epic_dir="demo")
    marked = _run_vpr(
        tmp_path,
        worktree,
        "--mark-pre-review-complete",
        "--base-ref",
        pin_sha,
    )
    assert marked.returncode == 0, marked.stdout + marked.stderr
    gpr_support.record_review(tmp_path, worktree)

    # Explicitly passing raw pin_sha is refused.
    refused_sha = _run_vpr(
        tmp_path,
        worktree,
        "--finalize-pre-review",
        "--epic-dir",
        "demo",
        "--base-ref",
        pin_sha,
    )
    assert refused_sha.returncode == 1
    assert (
        json.loads(refused_sha.stdout)["reason"] == "pinned_base_not_landing_certified"
    )

    # Advancing develop causes omitted --base-ref to refuse (it never re-checks pin_sha).
    _commit_on_branch_via_worktree(
        tmp_path,
        worktree,
        "develop",
        "[BASE] Move develop",
        {"docs/moved2.md": "moved\n"},
    )
    refused_default = _run_vpr(
        tmp_path,
        worktree,
        "--finalize-pre-review",
        "--epic-dir",
        "demo",
    )
    assert refused_default.returncode == 1, (
        refused_default.stdout + refused_default.stderr
    )
    assert (
        json.loads(refused_default.stdout)["reason"]
        == "pinned_base_not_landing_certified"
    )


def test_cache_closure_edit_plus_base_move_reports_key_mismatch(
    tmp_path: Path,
) -> None:
    """When closure changes AND base advances, cache reports key_mismatch rather than base_ref_moved."""
    cache_mod = _load_qc_module("_capability_cache")
    repo = gpr_support.epic_repo(tmp_path)
    _setup_develop_branch(repo)
    cmd = [sys.executable, "-c", "pass", "develop"]
    entry = {"closure": ["src/app.py"], "artifacts": ["build/out.txt"]}
    out = repo / "build" / "out.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("ok\n", encoding="utf-8")

    stored = cache_mod.store(
        repo,
        "python",
        "coverage",
        entry,
        cmd,
        "develop",
        1.0,
        uses_base_ref=True,
    )
    assert stored["stored"] is True

    support.commit(repo, "[DEMO] Edit closure", {"src/app.py": "VALUE = 42\n"})
    _commit_on_branch_via_worktree(
        tmp_path,
        repo,
        "develop",
        "[BASE] Advance develop",
        {"docs/base2.md": "advance\n"},
    )

    miss = cache_mod.lookup(
        repo,
        "python",
        "coverage",
        entry,
        cmd,
        "develop",
        "epic",
        uses_base_ref=True,
    )
    assert miss["hit"] is False
    assert miss["reason"] == "key_mismatch"

    peeked = cache_mod.peek(
        repo,
        "python",
        "coverage",
        entry,
        cmd,
        "develop",
        "epic",
        uses_base_ref=True,
    )
    assert peeked["would_hit"] is False
    assert peeked["reason"] == "key_mismatch"


def test_syncing_transitions_to_verifying_heartbeats_and_clears_runner(
    tmp_path: Path,
) -> None:
    """verify_polyglot_execution transitions SYNCING -> VERIFYING without holding queue.lock across gate wait."""
    sem = _load_qc_module("_host_heavy_semaphore")
    lq = _load_landing_queue()
    repo = gpr_support.epic_repo(tmp_path)
    _setup_develop_branch(repo)
    _set_registry_base_ref(repo, "develop")
    support.git(repo, "add", gpr_support.REGISTRY)
    support.git(repo, "commit", "-q", "-m", "[DEMO] Configure develop base_ref")

    t0 = "2026-12-29T10:00:00Z"
    _enqueue_and_claim(tmp_path, repo, epic="demo", t0=t0)
    common_dir = lq.get_git_common_dir(repo)
    lock_dir = tmp_path / "_locks"
    seen_verifying: list[dict[str, Any]] = []
    queue_lock_free_during_run: list[bool] = []

    def _probe_cmd() -> str:
        return (
            "import fcntl, json, pathlib\n"
            f"state_p = pathlib.Path({str(lq.state_path(common_dir))!r})\n"
            f"qlock_p = pathlib.Path({str(lq.lock_path(common_dir))!r})\n"
            f"out_p = pathlib.Path({str(tmp_path / 'probe.json')!r})\n"
            "with qlock_p.open('a+') as fh:\n"
            "    try:\n"
            "        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
            "        free = True\n"
            "        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)\n"
            "    except BlockingIOError:\n"
            "        free = False\n"
            "st = json.loads(state_p.read_text(encoding='utf-8'))\n"
            "out_p.write_text(json.dumps({'free': free, 'turn': st['branches']['develop']['active_turn']}), encoding='utf-8')\n"
        )

    manifest_path = repo / ".agents" / "quality" / "python-quality.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["capabilities"]["test"] = [sys.executable, "-c", _probe_cmd()]
    _write_manifest(repo, manifest)
    support.git(repo, "add", ".")
    support.git(repo, "commit", "-q", "-m", "[DEMO] Probe queue lock during gate")

    # Hold heavy_gate_turn briefly so runner waits before entering, then release.
    release_holder = threading.Event()
    holder_ready = threading.Event()

    def _hold_briefly() -> None:
        with sem.acquire_heavy_gate_turn(
            lock_dir=lock_dir,
            repo_name="other",
            epic_slug="other-epic",
            profile="epic",
            phase="VERIFYING",
        ):
            holder_ready.set()
            release_holder.wait(timeout=10)

    t = threading.Thread(target=_hold_briefly)
    t.start()
    assert holder_ready.wait(timeout=5)
    try:
        proc = subprocess.Popen(
            [
                sys.executable,
                str(gpr_support.VERIFY),
                gpr_support.REGISTRY,
                "--profile",
                "epic",
                "--execute",
                "--base-ref",
                "develop",
                "--heartbeat-interval",
                "0.1",
            ],
            cwd=repo,
            env=_base_env(tmp_path),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        gpr_support.until(
            lambda: (
                lq.load_state(common_dir)["branches"]["develop"]["active_turn"]["state"]
                == "VERIFYING"
            ),
            limit=10,
        )
        waiting_turn = lq.load_state(common_dir)["branches"]["develop"]["active_turn"]
        seen_verifying.append(waiting_turn)
        assert waiting_turn["runner_pid"] == proc.pid
        assert waiting_turn["runner_started"]
        # queue.lock must NOT be held while waiting for heavy_gate_turn.lock.
        with lq.lock_path(common_dir).open("a+", encoding="utf-8") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        release_holder.set()
        stdout, stderr = proc.communicate(timeout=30)
        assert proc.returncode == 0, stdout + stderr
    finally:
        release_holder.set()
        t.join(timeout=10)

    probe = json.loads((tmp_path / "probe.json").read_text(encoding="utf-8"))
    queue_lock_free_during_run.append(probe["free"])
    assert queue_lock_free_during_run == [True]
    assert probe["turn"]["state"] == "VERIFYING"
    assert probe["turn"]["runner_pid"] == seen_verifying[0]["runner_pid"]

    final_turn = lq.load_state(common_dir)["branches"]["develop"]["active_turn"]
    assert final_turn["runner_pid"] is None
    assert final_turn["runner_started"] is None
    assert final_turn["runner_lock_exited_at"] is not None


def test_receipt_reuse_failure_refuses_pinned_and_moved_in_branch_mode(
    tmp_path: Path,
) -> None:
    """receipt_reuse_failure refuses pinned, landing_certified=False, and base_moved_during_run in branch mode."""
    repo = gpr_support.epic_repo(tmp_path)
    pin_sha = _setup_develop_branch(repo)
    head_sha = support.git(repo, "rev-parse", "HEAD")
    now_dt = datetime.datetime.now(datetime.timezone.utc)
    since_dt = now_dt - datetime.timedelta(minutes=5)
    base_receipt = {
        "status": "PASS",
        "profile": "epic",
        "repository_sha": head_sha,
        "verified_code_sha": head_sha,
        "code_tree_sha": vpr.compute_code_tree_fingerprint(repo, head_sha),
        "base_ref": pin_sha,
        "base_sha": pin_sha,
        "merge_base_sha": support.git(repo, "merge-base", pin_sha, head_sha),
        "base_mode": "pinned",
        "base_branch": "develop",
        "base_moved_during_run": False,
        "landing_certified": False,
        "gate4_complete": False,
        "timestamp": now_dt.timestamp(),
    }
    receipt_file = repo / gpr_support.RECEIPT
    receipt_file.parent.mkdir(parents=True, exist_ok=True)
    receipt_file.write_text(json.dumps(base_receipt, indent=2) + "\n", encoding="utf-8")

    # Pinned reuse against pin_sha itself is allowed.
    assert (
        vpr.receipt_reuse_failure(
            repo, profile="epic", base_ref=pin_sha, since=since_dt
        )
        is None
    )
    # Branch reuse against develop is refused.
    assert (
        vpr.receipt_reuse_failure(
            repo, profile="epic", base_ref="develop", since=since_dt
        )
        == "pinned_base_not_landing_certified"
    )

    # Branch receipt with base_moved_during_run=True is refused.
    moved_receipt = {
        **base_receipt,
        "base_ref": "develop",
        "base_mode": "branch",
        "base_moved_during_run": True,
        "landing_certified": False,
    }
    receipt_file.write_text(
        json.dumps(moved_receipt, indent=2) + "\n", encoding="utf-8"
    )
    assert (
        vpr.receipt_reuse_failure(
            repo, profile="epic", base_ref="develop", since=since_dt
        )
        == "base_moved_during_run"
    )
    # Ensure pr profile is not broken when landing_certified is False.
    pr_receipt = {
        **base_receipt,
        "profile": "pr",
        "base_ref": "develop",
        "base_mode": "branch",
        "base_moved_during_run": False,
        "landing_certified": False,
    }
    receipt_file.write_text(json.dumps(pr_receipt, indent=2) + "\n", encoding="utf-8")
    assert (
        vpr.receipt_reuse_failure(
            repo, profile="pr", base_ref="develop", since=since_dt
        )
        is None
    )


def test_tag_ref_classifies_as_pinned_and_not_landing_certified(
    tmp_path: Path,
) -> None:
    worktree = gpr_support.audited_epic(tmp_path).worktree
    pin_sha = _setup_develop_branch(worktree)
    _set_registry_base_ref(worktree, "develop")
    support.git(worktree, "add", gpr_support.REGISTRY)
    support.git(worktree, "commit", "-q", "-m", "[DEMO] Configure develop base_ref")
    support.git(worktree, "tag", "v1.0.0", pin_sha)

    assert vpr._is_branch_or_named_ref(worktree, "v1.0.0") is False
    assert vpr._is_branch_or_named_ref(worktree, "refs/tags/v1.0.0") is False
    assert vpr._classify_base_mode(worktree, "v1.0.0") == "pinned"
    assert vpr._classify_base_mode(worktree, "refs/tags/v1.0.0") == "pinned"

    ran = _run_vpr(
        tmp_path,
        worktree,
        gpr_support.REGISTRY,
        "--profile",
        "epic",
        "--execute",
        "--base-ref",
        "v1.0.0",
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    support.write_proof_receipt(worktree, epic_dir="demo")
    receipt = gpr_support.receipt(worktree)
    assert receipt["base_mode"] == "pinned"
    assert receipt["landing_certified"] is False

    marked = vpr.mark_gate4_complete_on_receipt(
        worktree, base_ref="v1.0.0", pre_review=False
    )
    assert marked["status"] == "FAIL"
    assert marked["reason"] == "pinned_base_not_landing_certified"
    assert gpr_support.receipt(worktree)["landing_certified"] is False
