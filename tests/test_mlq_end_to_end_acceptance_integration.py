"""End-to-end acceptance tests for Multi-Epic Verification Turn and Landing Queue.

Covers: MLQ-HP-09.
"""

from __future__ import annotations

import ast
import datetime
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import vint_support

KIT_ROOT = Path(__file__).resolve().parents[1]
VERIFY_SH = KIT_ROOT / "scripts" / "verify.sh"
LANDING_QUEUE_CLI = KIT_ROOT / "bin" / "d3nexus"
VPR_SCRIPT = (
    KIT_ROOT
    / "skills"
    / "quality_check"
    / "resources"
    / "scripts"
    / "verify_polyglot_registry.py"
)
INTEGRATE_SCRIPT = (
    KIT_ROOT
    / "skills"
    / "finishing-a-development-branch"
    / "resources"
    / "scripts"
    / "integrate_branch.py"
)
REGISTRY_REL = ".agents/quality/check_quality.json"
MANIFEST_REL = ".agents/quality/python-quality.json"
RECEIPT_REL = "build/quality/gate4_receipt.json"

EXPECTED_SECTION_74_SUITES: tuple[tuple[str, bool], ...] = (
    ("tests/test_mlq_landing_queue_unit.py", False),
    ("tests/test_mlq_landing_queue_integration.py", False),
    ("tests/test_mlq_gate_turn_and_preflight_integration.py", False),
    ("tests/test_mlq_pinned_base_and_cache_integration.py", False),
    ("tests/test_mlq_land_turn_integration.py", False),
    ("tests/test_mlq_sync_contracts_integration.py", False),
    ("tests/test_mlq_impact_hot_docs_integration.py", False),
    ("tests/test_mlq_skills_contract_integration.py", True),
    ("tests/test_mlq_end_to_end_acceptance_integration.py", False),
)

AMBIENT_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
    "D3NEXUS_HEAVY_SLOT_HELD_DIR",
    "D3NEXUS_LANDING_TOKEN",
)


def _iso_after(base_iso: str, *, minutes: int) -> str:
    dt = datetime.datetime.fromisoformat(base_iso.replace("Z", "+00:00"))
    return (
        (dt + datetime.timedelta(minutes=minutes))
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _parse_verify_sh_suites() -> list[tuple[str, str, str, int, bool]]:
    text = VERIFY_SH.read_text(encoding="utf-8")
    match = re.search(
        r"^SUITES\s*=\s*(\[.*?\n\])", text, flags=re.MULTILINE | re.DOTALL
    )
    assert match is not None, "SUITES list not found in scripts/verify.sh"
    parsed = ast.literal_eval(match.group(1))
    assert isinstance(parsed, list)
    return parsed


def _assert_verify_sh_section_74() -> None:
    text = VERIFY_SH.read_text(encoding="utf-8")
    assert "# 74. Multi-Epic Verification Turn and Landing Queue suites" in text, (
        "scripts/verify.sh is missing section # 74 header"
    )
    suites = _parse_verify_sh_suites()
    sec74 = [entry for entry in suites if entry[0] == "74"]
    assert [(entry[1], entry[2], entry[4]) for entry in sec74] == [
        ("pytest", path, doc_only) for path, doc_only in EXPECTED_SECTION_74_SUITES
    ]
    on_disk = sorted(
        p.relative_to(KIT_ROOT).as_posix()
        for p in (KIT_ROOT / "tests").glob("test_mlq_*.py")
    )
    registered = sorted(entry[2] for entry in sec74)
    assert registered == on_disk


def _make_env(tmp_path: Path, profile_home: Path) -> dict[str, str]:
    locks = tmp_path / "locks"
    workers = tmp_path / "workers"
    real_home = tmp_path / "real_home"
    for folder in (locks, workers, real_home, profile_home):
        folder.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in AMBIENT_VARS}
    env.update(
        {
            "HOME": str(profile_home),
            "REAL_HOME": str(real_home),
            "D3NEXUS_LOCK_DIR": str(locks),
            "D3NEXUS_WORKER_DIR": str(workers),
            "D3NEXUS_HOST_LOAD_MAX": "0",
            "D3NEXUS_HOST_MEMORY_GATE": "0",
            "D3NEXUS_HEAVY_QUALITY_SLOTS": "0",
            "D3NEXUS_SIMULATE_FREE_DISK_GB": "40.0",
            "D3NEXUS_GATE_MIN_FREE_DISK_GB": "20.0",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test Dev",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test Dev",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        }
    )
    return env


def _run(
    cwd: Path, cmd: list[str], env: dict[str, str], *, timeout: int = 120
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )


def _git(cwd: Path, env: dict[str, str], *args: str) -> str:
    proc = _run(cwd, ["git", *args], env)
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc.stdout.strip()


def _lq(cwd: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return _run(
        cwd, [sys.executable, str(LANDING_QUEUE_CLI), "landing-queue", *args], env
    )


def _vpr(
    cwd: Path, env: dict[str, str], *args: str
) -> subprocess.CompletedProcess[str]:
    return _run(cwd, [sys.executable, str(VPR_SCRIPT), *args], env, timeout=240)


def _land(
    cwd: Path, env: dict[str, str], verified: str, title: str
) -> subprocess.CompletedProcess[str]:
    return _run(
        cwd,
        [
            sys.executable,
            str(INTEGRATE_SCRIPT),
            "land",
            "--base",
            "develop",
            "--no-fetch",
            "--verified",
            verified,
            "--title",
            title,
            "--format",
            "json",
        ],
        env,
    )


def _read_receipt(repo: Path) -> dict[str, Any]:
    return json.loads((repo / RECEIPT_REL).read_text(encoding="utf-8"))


def _state_file(repo: Path, env: dict[str, str]) -> Path:
    raw = _git(repo, env, "rev-parse", "--git-common-dir")
    common = Path(raw)
    common = common.resolve() if common.is_absolute() else (repo / common).resolve()
    return common / "d3nexus" / "landing-queue" / "state.json"


def _pin_file(repo: Path, env: dict[str, str], epic: str) -> Path:
    return _state_file(repo, env).parent / "pins" / f"{epic}.json"


def _read_state(repo: Path, env: dict[str, str]) -> dict[str, Any]:
    return json.loads(_state_file(repo, env).read_text(encoding="utf-8"))


def _write_file(repo: Path, rel_path: str, content: str) -> None:
    target = repo / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _commit_files(
    repo: Path, env: dict[str, str], files: dict[str, str], message: str
) -> str:
    for rel_path, content in files.items():
        _write_file(repo, rel_path, content)
    _git(repo, env, "add", *files.keys())
    _git(repo, env, "commit", "-q", "-m", message)
    return _git(repo, env, "rev-parse", "HEAD")


def _init_quality_repo(tmp_path: Path, env: dict[str, str]) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, env, "init", "-q", "-b", "develop")
    registry = {
        "schema_version": 1,
        "base_ref": "develop",
        "providers": [
            {
                "id": "python",
                "skill": "d3nexus:python-quality-check",
                "required": True,
                "profiles": ["pr", "epic"],
            }
        ],
    }
    manifest = {
        "schema_version": 1,
        "capabilities": {
            "architecture": [sys.executable, "-c", "print('architecture ok')"],
            "test": [sys.executable, "-c", "print('tests ok')"],
        },
        "profiles": {
            "pr": ["test"],
            "epic": ["architecture", "test"],
        },
    }
    hot_lines = [f"LINE_{i} = 0" for i in range(1, 21)]
    pin_sha = _commit_files(
        repo,
        env,
        {
            ".gitignore": "build/\n.devtool/state/\n.devtool/logs/\n.worktrees/\n",
            "src/hot.py": "\n".join(hot_lines) + "\n",
            REGISTRY_REL: json.dumps(registry, indent=2) + "\n",
            MANIFEST_REL: json.dumps(manifest, indent=2) + "\n",
        },
        "Initial develop commit",
    )
    return repo, pin_sha


def _replace_hot_line(base_text: str, old: str, new: str) -> str:
    assert old in base_text
    return base_text.replace(old, new, 1)


def _assert_no_leaks(state_path: Path, forbidden: tuple[str, ...]) -> None:
    mode = stat.S_IMODE(state_path.stat().st_mode)
    assert mode == 0o600, f"expected 0o600 on {state_path}, got {oct(mode)}"
    raw = state_path.read_text(encoding="utf-8")
    for token in forbidden:
        assert token not in raw, f"leaked {token!r} in {state_path}"


def test_verify_sh_section_74_registers_all_mlq_suites() -> None:
    """Section # 74 in scripts/verify.sh registers all 9 tests/test_mlq_*.py suites with zero drift."""
    _assert_verify_sh_section_74()


def test_mlq_hp_09_multi_epic_full_lifecycle(tmp_path: Path) -> None:
    """[MLQ-HP-09] [Tier C - Integration] End-to-end multi-epic lifecycle runs parallel pinned reviews, serial turns, 55m park, resume, and landing."""
    _assert_verify_sh_section_74()

    prof_1 = tmp_path / "antigravity_homes" / "profile-alpha"
    prof_2 = tmp_path / "antigravity_homes" / "profile-beta"
    env_1 = _make_env(tmp_path, prof_1)
    env_2 = _make_env(tmp_path, prof_2)

    repo, pin_sha = _init_quality_repo(tmp_path, env_1)
    base_hot = (repo / "src" / "hot.py").read_text(encoding="utf-8")

    wt_1 = tmp_path / "wt-epic-1"
    wt_2 = tmp_path / "wt-epic-2"
    _git(
        repo, env_1, "worktree", "add", "-q", str(wt_1), "-b", "epic/epic-1", "develop"
    )
    _git(
        repo, env_2, "worktree", "add", "-q", str(wt_2), "-b", "epic/epic-2", "develop"
    )

    sha_1 = _commit_files(
        wt_1,
        env_1,
        {
            "src/hot.py": _replace_hot_line(base_hot, "LINE_1 = 0", "LINE_1 = 1"),
            "src/epic1.py": "EPIC_1 = True\n",
        },
        "[EPIC_1] Change top of hot file",
    )
    sha_2 = _commit_files(
        wt_2,
        env_2,
        {
            "src/hot.py": _replace_hot_line(base_hot, "LINE_20 = 0", "LINE_20 = 2"),
            "src/epic2.py": "EPIC_2 = True\n",
        },
        "[EPIC_2] Change bottom of hot file",
    )

    now_utc = (
        datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    t0 = _iso_after(now_utc, minutes=-65)
    assert (
        _lq(
            wt_1,
            env_1,
            "pin-base",
            "--epic",
            "epic-1",
            "--base",
            "develop",
            "--now",
            t0,
        ).returncode
        == 0
    )
    assert (
        _lq(
            wt_2,
            env_2,
            "pin-base",
            "--epic",
            "epic-2",
            "--base",
            "develop",
            "--now",
            t0,
        ).returncode
        == 0
    )
    assert (
        json.loads(_pin_file(repo, env_1, "epic-1").read_text())["base_pin_sha"]
        == pin_sha
    )
    assert (
        json.loads(_pin_file(repo, env_2, "epic-2").read_text())["base_pin_sha"]
        == pin_sha
    )

    for wt, env in ((wt_1, env_1), (wt_2, env_2)):
        pre = _vpr(
            wt,
            env,
            REGISTRY_REL,
            "--profile",
            "epic",
            "--execute",
            "--base-ref",
            pin_sha,
        )
        assert pre.returncode == 0, pre.stdout + pre.stderr
        vint_support.write_proof_receipt(wt, base="develop")
        marked = _vpr(wt, env, "--mark-pre-review-complete", "--base-ref", pin_sha)
        assert marked.returncode == 0, marked.stdout + marked.stderr
        receipt = _read_receipt(wt)
        assert receipt["base_mode"] == "pinned"
        assert receipt["landing_certified"] is False
        assert receipt["pre_review_complete"] is True

    # Enqueue across linked worktrees / simulated profile HOMEs sharing one queue.
    assert _state_file(wt_1, env_1) == _state_file(wt_2, env_2)
    enq_1 = _lq(
        wt_1,
        env_1,
        "enqueue",
        "--epic",
        "epic-1",
        "--branch",
        "epic/epic-1",
        "--base",
        "develop",
        "--review-done-at",
        t0,
        "--now",
        t0,
    )
    enq_2 = _lq(
        wt_2,
        env_2,
        "enqueue",
        "--epic",
        "epic-2",
        "--branch",
        "epic/epic-2",
        "--base",
        "develop",
        "--review-done-at",
        _iso_after(t0, minutes=1),
        "--now",
        _iso_after(t0, minutes=1),
    )
    assert enq_1.returncode == 0, enq_1.stderr
    assert enq_2.returncode == 0, enq_2.stderr

    # epic-1 claims turn and enters AWAITING_OWNER retaining verified_head_sha.
    assert (
        _lq(
            wt_1,
            env_1,
            "claim",
            "--epic",
            "epic-1",
            "--base",
            "develop",
            "--now",
            _iso_after(t0, minutes=2),
        ).returncode
        == 0
    )
    assert (
        _lq(
            wt_1,
            env_1,
            "set-state",
            "--epic",
            "epic-1",
            "--state",
            "AWAITING_OWNER",
            "--base",
            "develop",
            "--verified-base-sha",
            pin_sha,
            "--verified-head-sha",
            sha_1,
            "--receipt-path",
            str(wt_1 / RECEIPT_REL),
            "--now",
            _iso_after(t0, minutes=2),
        ).returncode
        == 0
    )

    # Advance 56 minutes past AWAITING_OWNER -> epic-1 auto-parks to PARKED_READY.
    t_park = _iso_after(t0, minutes=58)
    clm_2 = _lq(
        wt_2, env_2, "claim", "--epic", "epic-2", "--base", "develop", "--now", t_park
    )
    assert clm_2.returncode == 0, clm_2.stderr
    state_parked = _read_state(repo, env_2)
    bstate_parked = state_parked["branches"]["develop"]
    assert bstate_parked["active_turn"]["epic"] == "epic-2"
    parked_e1 = next(
        item for item in bstate_parked["parked"] if item["epic"] == "epic-1"
    )
    assert parked_e1["state"] == "PARKED_READY"
    assert parked_e1["verified_head_sha"] == sha_1
    assert parked_e1["verified_base_sha"] == pin_sha

    # Out-of-turn landing attempt by parked epic-1 is refused exit 3 naming epic-2.
    refused_e1 = _land(wt_1, env_1, sha_1, "[EPIC_1] Out of turn")
    assert refused_e1.returncode == 3, refused_e1.stderr
    assert "epic-2" in refused_e1.stderr

    # epic-2 verifies on live develop, enters AWAITING_OWNER, and lands cleanly.
    live_2 = _vpr(
        wt_2,
        env_2,
        REGISTRY_REL,
        "--profile",
        "epic",
        "--execute",
        "--base-ref",
        "develop",
    )
    assert live_2.returncode == 0, live_2.stdout + live_2.stderr
    cert_2 = _vpr(wt_2, env_2, "--mark-gate4-complete", "--base-ref", "develop")
    assert cert_2.returncode == 0, cert_2.stdout + cert_2.stderr
    assert _read_receipt(wt_2)["base_mode"] == "branch"
    assert _read_receipt(wt_2)["landing_certified"] is True
    assert (
        _lq(
            wt_2,
            env_2,
            "set-state",
            "--epic",
            "epic-2",
            "--state",
            "AWAITING_OWNER",
            "--base",
            "develop",
            "--verified-base-sha",
            pin_sha,
            "--verified-head-sha",
            sha_2,
            "--receipt-path",
            str(wt_2 / RECEIPT_REL),
        ).returncode
        == 0
    )
    land_2 = _land(wt_2, env_2, sha_2, "[EPIC_2] Land epic-2")
    assert land_2.returncode == 0, land_2.stderr
    dev_after_e2 = _git(repo, env_2, "rev-parse", "develop")
    assert dev_after_e2 != pin_sha
    assert not _pin_file(repo, env_2, "epic-2").exists()

    # Parked epic-1 receives no pass_over penalty and retains verified_head_sha.
    state_after_e2 = _read_state(repo, env_1)
    parked_after_e2 = state_after_e2["branches"]["develop"]["parked"]
    assert len(parked_after_e2) == 1
    assert parked_after_e2[0]["epic"] == "epic-1"
    assert parked_after_e2[0]["pass_over_count"] == 0
    assert parked_after_e2[0]["verified_head_sha"] == sha_1

    # epic-1 resumes at queue front and sees develop moved while parked.
    clm_1_resume = _lq(wt_1, env_1, "claim", "--epic", "epic-1", "--base", "develop")
    assert clm_1_resume.returncode == 0, clm_1_resume.stderr
    status_1 = json.loads(
        _lq(wt_1, env_1, "status", "--base", "develop", "--json").stdout
    )
    assert status_1["active_turn"]["epic"] == "epic-1"
    assert status_1["active_turn"]["pin"]["behind_commits"] >= 1
    assert status_1["parked"] == []

    # Old pinned receipt cannot certify or land now that develop moved.
    stale_cert = _vpr(wt_1, env_1, "--mark-gate4-complete", "--base-ref", pin_sha)
    assert stale_cert.returncode != 0
    assert "pinned_base_not_landing_certified" in (
        stale_cert.stdout + stale_cert.stderr
    )
    stale_land = _land(wt_1, env_1, sha_1, "[EPIC_1] Stale pinned land")
    assert stale_land.returncode == 3, stale_land.stderr

    # epic-1 merges live develop, re-verifies on live develop tip, and lands cleanly.
    merge_res = _run(wt_1, ["git", "merge", "--no-ff", "--no-edit", "develop"], env_1)
    assert merge_res.returncode == 0, merge_res.stderr
    new_sha_1 = _git(wt_1, env_1, "rev-parse", "HEAD")
    live_1 = _vpr(
        wt_1,
        env_1,
        REGISTRY_REL,
        "--profile",
        "epic",
        "--execute",
        "--base-ref",
        "develop",
    )
    assert live_1.returncode == 0, live_1.stdout + live_1.stderr
    vint_support.write_proof_receipt(wt_1, base="develop")
    cert_1 = _vpr(wt_1, env_1, "--mark-gate4-complete", "--base-ref", "develop")
    assert cert_1.returncode == 0, cert_1.stdout + cert_1.stderr
    assert _read_receipt(wt_1)["base_mode"] == "branch"
    assert _read_receipt(wt_1)["landing_certified"] is True
    assert (
        _lq(
            wt_1,
            env_1,
            "set-state",
            "--epic",
            "epic-1",
            "--state",
            "AWAITING_OWNER",
            "--base",
            "develop",
            "--verified-base-sha",
            dev_after_e2,
            "--verified-head-sha",
            new_sha_1,
            "--receipt-path",
            str(wt_1 / RECEIPT_REL),
        ).returncode
        == 0
    )
    land_1 = _land(wt_1, env_1, new_sha_1, "[EPIC_1] Land epic-1")
    assert land_1.returncode == 0, land_1.stderr

    # Both epics' changes and both hunks of the shared hot file are now on develop.
    final_hot = _git(repo, env_1, "show", "develop:src/hot.py")
    assert "LINE_1 = 1" in final_hot
    assert "LINE_20 = 2" in final_hot
    assert "EPIC_1 = True" in _git(repo, env_1, "show", "develop:src/epic1.py")
    assert "EPIC_2 = True" in _git(repo, env_1, "show", "develop:src/epic2.py")

    final_state_file = _state_file(repo, env_1)
    final_state = _read_state(repo, env_1)
    final_branch = final_state["branches"]["develop"]
    assert final_branch["active_turn"] is None
    assert final_branch["queue"] == []
    assert final_branch["parked"] == []
    assert not _pin_file(repo, env_1, "epic-1").exists()
    events = {(ev["event"], ev["epic"]) for ev in final_state["history"]}
    assert ("AUTO_PARK", "epic-1") in events
    assert ("LANDED", "epic-2") in events
    assert ("LANDED", "epic-1") in events
    _assert_no_leaks(
        final_state_file, ("profile-alpha", "profile-beta", "test@example.com")
    )
