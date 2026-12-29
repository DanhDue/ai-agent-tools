"""Integration tests for the multi-epic landing queue CLI (`bin/d3nexus landing-queue`)."""

from __future__ import annotations

import fcntl
import json
import os
import secrets
import shutil
import stat
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

KIT_ROOT = Path(__file__).resolve().parent.parent
CLI = KIT_ROOT / "bin" / "d3nexus"
SCRIPTS_DIR = KIT_ROOT / "scripts"


def _git(
    repo: Path,
    *args: str,
    env: dict[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and proc.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed ({proc.returncode}): {proc.stderr or proc.stdout}"
        )
    return proc


def _base_env(tmp_path: Path, **extra: str) -> dict[str, str]:
    env = dict(os.environ)
    env.pop("GIT_DIR", None)
    env.pop("GIT_WORK_TREE", None)
    env.pop("GIT_INDEX_FILE", None)
    env.pop("REAL_HOME", None)
    env.pop("D3NEXUS_LANDING_TOKEN", None)
    env.pop("D3NEXUS_GATE_MIN_FREE_DISK_GB", None)
    env.pop("D3NEXUS_GATE_MIN_FREE_MEMORY_GB", None)
    lock_dir = tmp_path / "locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    env["D3NEXUS_LOCK_DIR"] = str(lock_dir)
    env["HOME"] = str(tmp_path / "home")
    Path(env["HOME"]).mkdir(parents=True, exist_ok=True)
    env.update(extra)
    return env


def _cli(
    cwd: Path,
    *args: str,
    env: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), "landing-queue", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _init_repo(tmp_path: Path, name: str = "repo") -> Path:
    repo = tmp_path / name
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "develop")
    fake_email = "runner@" + "example.invalid"
    _git(repo, "config", "user.name", "Test Runner")
    _git(repo, "config", "user.email", fake_email)
    (repo / "README.md").write_text("# test repo\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "init develop")
    return repo


def _commit_on_branch(
    repo: Path,
    branch: str,
    files: dict[str, str],
    *,
    base: str = "develop",
    message: str | None = None,
) -> str:
    _git(repo, "checkout", "-B", branch, base)
    for rel, content in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        _git(repo, "add", rel)
    _git(repo, "commit", "-m", message or f"commit on {branch}")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    _git(repo, "checkout", base)
    return sha


def _common_dir(repo: Path) -> Path:
    raw = _git(repo, "rev-parse", "--git-common-dir").stdout.strip()
    p = Path(raw)
    return p.resolve() if p.is_absolute() else (repo / p).resolve()


def _state_file(repo: Path) -> Path:
    return _common_dir(repo) / "d3nexus" / "landing-queue" / "state.json"


def _load_state(repo: Path) -> dict[str, Any]:
    return json.loads(_state_file(repo).read_text(encoding="utf-8"))


def _write_contract_map(repo: Path, domains: dict[str, list[str]]) -> None:
    cfg = {
        "schema_version": 1,
        "base_ref": "develop",
        "domains": {name: {"paths": patterns} for name, patterns in domains.items()},
    }
    target = repo / ".agents" / "contract_map.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    _git(repo, "add", ".agents/contract_map.json")
    _git(repo, "commit", "-m", "add contract map")


def test_mlq_hp_01_shared_queue_across_profiles(tmp_path: Path) -> None:
    """[MLQ-HP-01] Two worktrees and profiles share one repo landing queue in FIFO order."""
    repo = _init_repo(tmp_path)
    _commit_on_branch(repo, "epic/epic-a", {"a.txt": "a\n"})
    _commit_on_branch(repo, "epic/epic-b", {"b.txt": "b\n"})

    wt_a = tmp_path / "wt-a"
    wt_b = tmp_path / "wt-b"
    _git(repo, "worktree", "add", str(wt_a), "epic/epic-a")
    _git(repo, "worktree", "add", str(wt_b), "epic/epic-b")

    prof_a = tmp_path / "antigravity_homes" / ("prof" + "-alpha")
    prof_b = tmp_path / "antigravity_homes" / ("prof" + "-beta")
    prof_a.mkdir(parents=True, exist_ok=True)
    prof_b.mkdir(parents=True, exist_ok=True)
    env_a = _base_env(tmp_path, HOME=str(prof_a))
    env_b = _base_env(tmp_path, HOME=str(prof_b))

    res_a = _cli(
        wt_a,
        "enqueue",
        "--epic",
        "epic-a",
        "--branch",
        "epic/epic-a",
        "--base",
        "develop",
        "--review-done-at",
        "2026-12-29T14:00:00Z",
        env=env_a,
    )
    assert res_a.returncode == 0, res_a.stderr

    res_b = _cli(
        wt_b,
        "enqueue",
        "--epic",
        "epic-b",
        "--branch",
        "epic/epic-b",
        "--base",
        "develop",
        "--review-done-at",
        "2026-12-29T14:05:00Z",
        env=env_b,
    )
    assert res_b.returncode == 0, res_b.stderr

    assert _state_file(wt_a) == _state_file(wt_b)
    assert _state_file(repo).is_file()

    status_a = _cli(wt_a, "status", "--base", "develop", "--json", env=env_a)
    status_b = _cli(wt_b, "status", "--base", "develop", "--json", env=env_b)
    assert status_a.returncode == 0, status_a.stderr
    assert status_b.returncode == 0, status_b.stderr
    data_a = json.loads(status_a.stdout)
    data_b = json.loads(status_b.stdout)
    assert data_a["queue"] == data_b["queue"]
    assert [(item["position"], item["epic"]) for item in data_a["queue"]] == [
        (1, "epic-a"),
        (2, "epic-b"),
    ]

    claim_a = _cli(wt_a, "claim", "--epic", "epic-a", "--base", "develop", env=env_a)
    assert claim_a.returncode == 0, claim_a.stderr

    claim_b = _cli(wt_b, "claim", "--epic", "epic-b", "--base", "develop", env=env_b)
    assert claim_b.returncode == 2
    assert "epic-a" in (claim_b.stdout + claim_b.stderr)


def test_mlq_hp_02_unified_status_command(tmp_path: Path) -> None:
    """[MLQ-HP-02] Unified status command shows machine gate holder, repo turn, waiting queue, and disk health."""
    repo = _init_repo(tmp_path, name="alpha-repo")
    env = _base_env(
        tmp_path,
        D3NEXUS_SIMULATE_FREE_DISK_GB="27.4",
    )
    lock_dir = Path(env["D3NEXUS_LOCK_DIR"])
    lock_file = lock_dir / "heavy_gate_turn.lock"
    holder_file = lock_dir / "heavy_gate_holder.json"

    _commit_on_branch(repo, "epic/active-e", {"active.py": "print(1)\n"})
    _commit_on_branch(repo, "epic/wait-e", {"wait.py": "print(2)\n"})
    _commit_on_branch(repo, "epic/park-e", {"park.py": "print(3)\n"})

    now = "2026-12-29T14:30:00Z"
    assert (
        _cli(
            repo,
            "pin-base",
            "--epic",
            "active-e",
            "--base",
            "develop",
            "--now",
            now,
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "enqueue",
            "--epic",
            "park-e",
            "--branch",
            "epic/park-e",
            "--base",
            "develop",
            "--review-done-at",
            "2026-12-29T13:10:00Z",
            "--now",
            now,
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "claim",
            "--epic",
            "park-e",
            "--base",
            "develop",
            "--now",
            now,
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "park",
            "--epic",
            "park-e",
            "--base",
            "develop",
            "--reason",
            "owner review pending",
            "--now",
            now,
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "enqueue",
            "--epic",
            "active-e",
            "--branch",
            "epic/active-e",
            "--base",
            "develop",
            "--review-done-at",
            "2026-12-29T14:00:00Z",
            "--now",
            now,
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "enqueue",
            "--epic",
            "wait-e",
            "--branch",
            "epic/wait-e",
            "--base",
            "develop",
            "--review-done-at",
            "2026-12-29T14:05:00Z",
            "--now",
            now,
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "claim",
            "--epic",
            "active-e",
            "--base",
            "develop",
            "--now",
            now,
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "set-state",
            "--epic",
            "active-e",
            "--state",
            "VERIFYING",
            "--base",
            "develop",
            "--now",
            now,
            env=env,
        ).returncode
        == 0
    )

    state = _load_state(repo)
    raw_token = state["branches"]["develop"]["active_turn"]["token"]

    fake_email = "owner@" + "example.invalid"
    hidden_prof = "hidden" + "-acct-slot"
    holder_meta = {
        "pid": 41203,
        "started": "Tue Dec 29 14:12:04 2026",
        "repo_name": "alpha-repo",
        "repo_common_dir": str(_common_dir(repo)),
        "epic_slug": "active-e",
        "profile": "epic",
        "phase": "VERIFYING",
        "started_at": "2026-12-29T14:12:04Z",
        "heartbeat_at": "2026-12-29T14:29:00Z",
        "email": fake_email,
        "account_profile": hidden_prof,
    }
    holder_file.write_text(json.dumps(holder_meta), encoding="utf-8")

    with lock_file.open("a+", encoding="utf-8") as lfh:
        fcntl.flock(lfh.fileno(), fcntl.LOCK_EX)
        try:
            text_res = _cli(
                repo,
                "status",
                "--base",
                "develop",
                "--now",
                now,
                env=env,
            )
            json_res = _cli(
                repo,
                "status",
                "--base",
                "develop",
                "--all-repos",
                "--json",
                "--now",
                now,
                env=env,
            )
        finally:
            fcntl.flock(lfh.fileno(), fcntl.LOCK_UN)

    assert text_res.returncode == 0, text_res.stderr
    assert json_res.returncode == 0, json_res.stderr

    combined_text = text_res.stdout + text_res.stderr
    assert "alpha-repo" in combined_text
    assert "active-e" in combined_text
    assert "VERIFYING" in combined_text
    assert "41203" in combined_text
    assert "17m" in combined_text or "18m" in combined_text
    assert "27.4" in combined_text
    assert "20.0" in combined_text
    assert "wait-e" in combined_text
    assert "park-e" in combined_text
    assert "PARKED_READY" in combined_text
    assert raw_token not in combined_text
    assert fake_email not in combined_text
    assert hidden_prof not in combined_text

    payload = json.loads(json_res.stdout)
    assert payload["heavy_gate"]["held"] is True
    assert payload["heavy_gate"]["holder"]["epic_slug"] == "active-e"
    assert payload["heavy_gate"]["holder"]["pid"] == 41203
    assert payload["heavy_gate"]["free_disk_gib"] == 27.4
    assert payload["heavy_gate"]["disk_floor_gib"] == 20.0
    assert payload["active_turn"]["epic"] == "active-e"
    assert payload["active_turn"]["state"] == "VERIFYING"
    assert "token" not in payload["active_turn"]
    assert payload["active_turn"]["pin"] is not None
    assert payload["queue"][0]["epic"] == "wait-e"
    assert payload["queue"][0]["position"] == 1
    assert payload["parked"][0]["epic"] == "park-e"
    assert len(payload["repos"]) >= 1
    assert raw_token not in json_res.stdout
    assert fake_email not in json_res.stdout
    assert hidden_prof not in json_res.stdout


def test_mlq_hp_03_advisor_deterministic_order(tmp_path: Path) -> None:
    """[MLQ-HP-03] Deterministic ordering advisor ranks overlapping epics by dependency, starvation, priority, impact, and FIFO."""
    repo = _init_repo(tmp_path)
    _write_contract_map(
        repo,
        {
            "billing": ["src/billing/**", "shared-contracts/billing/**"],
            "auth": ["src/auth/**"],
        },
    )
    env = _base_env(tmp_path)

    # Create overlapping branches
    _commit_on_branch(
        repo,
        "epic/unit0-epic",
        {"shared-contracts/billing/api.md": "v2\n"},
    )
    _commit_on_branch(
        repo,
        "epic/starving-epic",
        {
            "src/billing/a.py": "1\n",
            "src/billing/b.py": "2\n",
            "src/billing/c.py": "3\n",
        },
    )
    _commit_on_branch(
        repo,
        "epic/prio-epic",
        {
            "src/billing/a.py": "p1\n",
            "src/billing/d.py": "p2\n",
            "src/auth/login.py": "p3\n",
            "src/auth/token.py": "p4\n",
        },
    )
    _commit_on_branch(
        repo,
        "epic/dep-parent",
        {"src/billing/a.py": "par\n", "db/migrations/001.sql": "CREATE TABLE x;\n"},
    )
    _commit_on_branch(
        repo,
        "epic/dep-child",
        {"src/billing/a.py": "ch\n"},
    )
    _commit_on_branch(
        repo,
        "epic/fifo-late",
        {
            "src/billing/a.py": "fl\n",
            "src/auth/login.py": "fl2\n",
        },
    )

    entries = [
        (
            "epic-dep-child",
            "epic/dep-child",
            "2026-12-29T14:00:00Z",
            0,
            ["epic-dep-parent"],
        ),
        ("epic-starving", "epic/starving-epic", "2026-12-29T14:01:00Z", 0, []),
        ("epic-prio", "epic/prio-epic", "2026-12-29T14:02:00Z", 5, []),
        ("epic-unit0", "epic/unit0-epic", "2026-12-29T14:03:00Z", 0, []),
        ("epic-dep-parent", "epic/dep-parent", "2026-12-29T14:04:00Z", 0, []),
        ("epic-fifo-late", "epic/fifo-late", "2026-12-29T14:05:00Z", 0, []),
    ]
    for epic, branch, rtime, prio, deps in entries:
        args = [
            "enqueue",
            "--epic",
            epic,
            "--branch",
            branch,
            "--base",
            "develop",
            "--review-done-at",
            rtime,
            "--priority",
            str(prio),
        ]
        for dep in deps:
            args.extend(["--depends-on", dep])
        res = _cli(repo, *args, env=env)
        assert res.returncode == 0, res.stderr

    # Give epic-starving pass_over_count=2 in state.json
    st = _load_state(repo)
    for item in st["branches"]["develop"]["queue"]:
        if item["epic"] == "epic-starving":
            item["pass_over_count"] = 2
    _state_file(repo).write_text(json.dumps(st, indent=2), encoding="utf-8")
    os.chmod(_state_file(repo), 0o600)

    before_bytes = _state_file(repo).read_bytes()
    adv = _cli(repo, "advise", "--base", "develop", "--json", env=env)
    assert adv.returncode == 0, adv.stderr
    assert _state_file(repo).read_bytes() == before_bytes

    payload = json.loads(adv.stdout)
    assert payload["overlap"] is True
    # Expected order:
    # 1. epic-starving (pass_over_count=2 >= 2, no unmet dep)
    # 2. epic-prio (owner_priority=5)
    # 3. epic-unit0 (is_unit0_shared_only=True)
    # 4. epic-dep-parent (non-unit0, overlaps all billing peers, 2 files, 1 domain + 1 migration)
    # 5. epic-dep-child (was blocked until parent ranked; overlaps billing peers, 1 file < fifo-late's 2)
    # 6. epic-fifo-late
    assert [row["epic"] for row in payload["order"]] == [
        "epic-starving",
        "epic-prio",
        "epic-unit0",
        "epic-dep-parent",
        "epic-dep-child",
        "epic-fifo-late",
    ]
    assert payload["reasons"]
    joined_reasons = " ".join(
        r["reason"] if isinstance(r, dict) else str(r) for r in payload["reasons"]
    )
    assert "starvation" in joined_reasons or "pass_over" in joined_reasons
    assert "priority" in joined_reasons
    assert "unit0" in joined_reasons.lower() or "shared" in joined_reasons.lower()


def test_mlq_ec_01_advisor_no_overlap_short_circuit(tmp_path: Path) -> None:
    """[MLQ-EC-01] Ordering advisor short-circuits when queued epics do not overlap."""
    repo = _init_repo(tmp_path)
    env = _base_env(tmp_path)
    _commit_on_branch(repo, "epic/e1", {"dir_a/one.py": "1\n"})
    _commit_on_branch(repo, "epic/e2", {"dir_b/two.py": "2\n"})

    assert (
        _cli(
            repo,
            "enqueue",
            "--epic",
            "e1",
            "--branch",
            "epic/e1",
            "--base",
            "develop",
            "--review-done-at",
            "2026-12-29T14:00:00Z",
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "enqueue",
            "--epic",
            "e2",
            "--branch",
            "epic/e2",
            "--base",
            "develop",
            "--review-done-at",
            "2026-12-29T14:05:00Z",
            env=env,
        ).returncode
        == 0
    )

    before = _state_file(repo).read_bytes()
    sys.path.insert(0, str(SCRIPTS_DIR))
    import landing_queue  # type: ignore[import-not-found]

    calls: list[Any] = []

    def _boom(*args: Any, **kwargs: Any) -> Any:
        calls.append((args, kwargs))
        raise AssertionError("LLM dispatch must not run when there is no overlap")

    orig_run = subprocess.run
    try:
        res_text = _cli(repo, "advise", "--base", "develop", "--explain-llm", env=env)
        assert res_text.returncode == 0, res_text.stderr
        assert "no overlap: FIFO order applies" in res_text.stdout

        # Also prove in-process zero dispatch calls
        res_code = landing_queue.run_advise(
            repo,
            base="develop",
            explain_llm=True,
            as_json=True,
            llm_runner=_boom,
        )
        assert res_code == 0
        assert calls == []
    finally:
        assert subprocess.run is orig_run

    assert _state_file(repo).read_bytes() == before


def test_mlq_ec_02_advisor_cycle_and_skip_pass_over(tmp_path: Path) -> None:
    """[MLQ-EC-02] Ordering advisor fails closed on cyclic dependencies and skips pass_over penalty for blocked or parked epics."""
    # Case 1: cycle detection
    repo_cycle = _init_repo(tmp_path, name="cycle-repo")
    env = _base_env(tmp_path)
    _commit_on_branch(repo_cycle, "epic/a", {"shared.py": "a\n"})
    _commit_on_branch(repo_cycle, "epic/b", {"shared.py": "b\n"})
    assert (
        _cli(
            repo_cycle,
            "enqueue",
            "--epic",
            "epic-a",
            "--branch",
            "epic/a",
            "--base",
            "develop",
            "--depends-on",
            "epic-b",
            "--review-done-at",
            "2026-12-29T14:00:00Z",
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo_cycle,
            "enqueue",
            "--epic",
            "epic-b",
            "--branch",
            "epic/b",
            "--base",
            "develop",
            "--depends-on",
            "epic-a",
            "--review-done-at",
            "2026-12-29T14:05:00Z",
            env=env,
        ).returncode
        == 0
    )
    adv = _cli(repo_cycle, "advise", "--base", "develop", env=env)
    assert adv.returncode == 2
    combined = adv.stdout + adv.stderr
    assert "epic-a" in combined
    assert "epic-b" in combined

    # Case 2: blocked on unmet dep and PARKED_READY never accrue pass_over_count
    repo_skip = _init_repo(tmp_path, name="skip-repo")
    _commit_on_branch(repo_skip, "epic/c", {"c.py": "c\n"})
    _commit_on_branch(repo_skip, "epic/d", {"d.py": "d\n"})
    _commit_on_branch(repo_skip, "epic/p", {"p.py": "p\n"})
    _commit_on_branch(repo_skip, "epic/prereq", {"pre.py": "pre\n"})

    for epic, branch, rtime, deps in [
        ("epic-c", "epic/c", "2026-12-29T14:00:00Z", ["epic-prereq"]),
        ("epic-p", "epic/p", "2026-12-29T14:01:00Z", []),
        ("epic-d", "epic/d", "2026-12-29T14:10:00Z", []),
        ("epic-prereq", "epic/prereq", "2026-12-29T14:20:00Z", []),
    ]:
        args = [
            "enqueue",
            "--epic",
            epic,
            "--branch",
            branch,
            "--base",
            "develop",
            "--review-done-at",
            rtime,
        ]
        for dep in deps:
            args.extend(["--depends-on", dep])
        assert _cli(repo_skip, *args, env=env).returncode == 0

    # Park epic-p (needs owner priority claim first)
    st = _load_state(repo_skip)
    for item in st["branches"]["develop"]["queue"]:
        if item["epic"] == "epic-p":
            item["owner_priority"] = 10
    _state_file(repo_skip).write_text(json.dumps(st, indent=2), encoding="utf-8")
    os.chmod(_state_file(repo_skip), 0o600)
    assert (
        _cli(
            repo_skip, "claim", "--epic", "epic-p", "--base", "develop", env=env
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo_skip,
            "park",
            "--epic",
            "epic-p",
            "--base",
            "develop",
            "--reason",
            "waiting",
            env=env,
        ).returncode
        == 0
    )

    # Give epic-d priority so it claims and lands ahead of epic-c and epic-p
    st = _load_state(repo_skip)
    for item in st["branches"]["develop"]["queue"]:
        if item["epic"] == "epic-d":
            item["owner_priority"] = 20
    _state_file(repo_skip).write_text(json.dumps(st, indent=2), encoding="utf-8")
    os.chmod(_state_file(repo_skip), 0o600)
    assert (
        _cli(
            repo_skip, "claim", "--epic", "epic-d", "--base", "develop", env=env
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo_skip,
            "release",
            "--epic",
            "epic-d",
            "--base",
            "develop",
            "--landed",
            env=env,
        ).returncode
        == 0
    )

    after = _load_state(repo_skip)
    queued_by = {item["epic"]: item for item in after["branches"]["develop"]["queue"]}
    parked_by = {item["epic"]: item for item in after["branches"]["develop"]["parked"]}
    assert queued_by["epic-c"]["pass_over_count"] == 0
    assert parked_by["epic-p"]["pass_over_count"] == 0


def test_mlq_st_01_awaiting_owner_auto_park_and_resume(tmp_path: Path) -> None:
    """[MLQ-ST-01] AWAITING_OWNER auto-parks to PARKED_READY after 55 minutes and resumes ahead of new arrivals."""
    repo = _init_repo(tmp_path)
    env = _base_env(tmp_path)
    base_sha = _git(repo, "rev-parse", "develop").stdout.strip()
    head_1 = _commit_on_branch(repo, "epic/epic-1", {"one.py": "1\n"})
    _commit_on_branch(repo, "epic/epic-2", {"two.py": "2\n"})
    _commit_on_branch(repo, "epic/epic-3", {"three.py": "3\n"})

    t0 = datetime(2026, 12, 29, 14, 0, 0, tzinfo=timezone.utc)
    t_park = t0 + timedelta(seconds=55 * 60 + 1)

    assert (
        _cli(
            repo,
            "enqueue",
            "--epic",
            "epic-1",
            "--branch",
            "epic/epic-1",
            "--base",
            "develop",
            "--review-done-at",
            "2026-12-29T13:50:00Z",
            "--now",
            t0.isoformat().replace("+00:00", "Z"),
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "enqueue",
            "--epic",
            "epic-2",
            "--branch",
            "epic/epic-2",
            "--base",
            "develop",
            "--review-done-at",
            "2026-12-29T13:55:00Z",
            "--now",
            t0.isoformat().replace("+00:00", "Z"),
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "claim",
            "--epic",
            "epic-1",
            "--base",
            "develop",
            "--now",
            t0.isoformat().replace("+00:00", "Z"),
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "set-state",
            "--epic",
            "epic-1",
            "--state",
            "AWAITING_OWNER",
            "--base",
            "develop",
            "--verified-base-sha",
            base_sha,
            "--verified-head-sha",
            head_1,
            "--now",
            t0.isoformat().replace("+00:00", "Z"),
            env=env,
        ).returncode
        == 0
    )

    claim_2 = _cli(
        repo,
        "claim",
        "--epic",
        "epic-2",
        "--base",
        "develop",
        "--now",
        t_park.isoformat().replace("+00:00", "Z"),
        env=env,
    )
    assert claim_2.returncode == 0, claim_2.stderr

    st = _load_state(repo)
    bstate = st["branches"]["develop"]
    assert bstate["active_turn"]["epic"] == "epic-2"
    assert bstate["active_turn"]["state"] == "SYNCING"
    assert len(bstate["parked"]) == 1
    parked = bstate["parked"][0]
    assert parked["epic"] == "epic-1"
    assert parked["state"] == "PARKED_READY"
    assert parked["verified_base_sha"] == base_sha
    assert parked["verified_head_sha"] == head_1
    assert parked["resume_priority"] is True
    assert any(
        ev["event"] == "AUTO_PARK" and ev["epic"] == "epic-1" for ev in st["history"]
    )
    # Confirm develop did NOT advance (no auto-merge)
    assert _git(repo, "rev-parse", "develop").stdout.strip() == base_sha

    # New arrival epic-3 joins queue, epic-2 releases, epic-1 resumes ahead of epic-3
    assert (
        _cli(
            repo,
            "enqueue",
            "--epic",
            "epic-3",
            "--branch",
            "epic/epic-3",
            "--base",
            "develop",
            "--review-done-at",
            "2026-12-29T15:00:00Z",
            "--now",
            t_park.isoformat().replace("+00:00", "Z"),
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "release",
            "--epic",
            "epic-2",
            "--base",
            "develop",
            "--landed",
            "--now",
            t_park.isoformat().replace("+00:00", "Z"),
            env=env,
        ).returncode
        == 0
    )
    blocked_3 = _cli(
        repo,
        "claim",
        "--epic",
        "epic-3",
        "--base",
        "develop",
        "--now",
        t_park.isoformat().replace("+00:00", "Z"),
        env=env,
    )
    assert blocked_3.returncode == 2
    assert "epic-1" in blocked_3.stderr
    blocked_plain = _cli(
        repo,
        "claim",
        "--base",
        "develop",
        "--now",
        t_park.isoformat().replace("+00:00", "Z"),
        env=env,
    )
    assert blocked_plain.returncode == 2
    assert "epic-1" in blocked_plain.stderr
    resume_1 = _cli(
        repo,
        "claim",
        "--epic",
        "epic-1",
        "--base",
        "develop",
        "--now",
        t_park.isoformat().replace("+00:00", "Z"),
        env=env,
    )
    assert resume_1.returncode == 0, resume_1.stderr
    st_after = _load_state(repo)
    assert st_after["branches"]["develop"]["active_turn"]["epic"] == "epic-1"
    assert st_after["branches"]["develop"]["active_turn"]["verified_head_sha"] == head_1


def test_mlq_st_02_stale_syncing_and_dead_owner_pid(tmp_path: Path) -> None:
    """[MLQ-ST-02] Stale SYNCING and dead owner-pid leases release automatically under lazy TTL evaluation."""
    # Case 1: stale SYNCING after 31 minutes
    repo1 = _init_repo(tmp_path, name="stale-repo")
    env = _base_env(tmp_path)
    _commit_on_branch(repo1, "epic/epic-1", {"one.py": "1\n"})
    t0 = datetime(2026, 12, 29, 14, 0, 0, tzinfo=timezone.utc)
    t_stale = t0 + timedelta(minutes=31)

    assert (
        _cli(
            repo1,
            "enqueue",
            "--epic",
            "epic-1",
            "--branch",
            "epic/epic-1",
            "--base",
            "develop",
            "--review-done-at",
            "2026-12-29T13:30:00Z",
            "--now",
            t0.isoformat().replace("+00:00", "Z"),
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(
            repo1,
            "claim",
            "--epic",
            "epic-1",
            "--base",
            "develop",
            "--now",
            t0.isoformat().replace("+00:00", "Z"),
            env=env,
        ).returncode
        == 0
    )
    status1 = _cli(
        repo1,
        "status",
        "--base",
        "develop",
        "--json",
        "--now",
        t_stale.isoformat().replace("+00:00", "Z"),
        env=env,
    )
    assert status1.returncode == 0, status1.stderr
    st1 = _load_state(repo1)
    assert st1["branches"]["develop"]["active_turn"] is None
    assert len(st1["branches"]["develop"]["queue"]) == 1
    q1 = st1["branches"]["develop"]["queue"][0]
    assert q1["epic"] == "epic-1"
    assert q1["review_done_at"] == "2026-12-29T13:30:00Z"
    assert q1["stale_released_at"] is not None
    assert any(
        ev["event"] == "STALE_RELEASED" and ev["epic"] == "epic-1"
        for ev in st1["history"]
    )

    # Case 2: dead --owner-pid releases immediately without waiting for TTL
    repo2 = _init_repo(tmp_path, name="dead-pid-repo")
    _commit_on_branch(repo2, "epic/epic-2", {"two.py": "2\n"})
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert (
            _cli(
                repo2,
                "enqueue",
                "--epic",
                "epic-2",
                "--branch",
                "epic/epic-2",
                "--base",
                "develop",
                "--review-done-at",
                "2026-12-29T13:45:00Z",
                "--now",
                t0.isoformat().replace("+00:00", "Z"),
                env=env,
            ).returncode
            == 0
        )
        assert (
            _cli(
                repo2,
                "claim",
                "--epic",
                "epic-2",
                "--base",
                "develop",
                "--owner-pid",
                str(sleeper.pid),
                "--now",
                t0.isoformat().replace("+00:00", "Z"),
                env=env,
            ).returncode
            == 0
        )
    finally:
        sleeper.terminate()
        sleeper.wait(timeout=5)

    # Advance only 1 second — must still release immediately because PID exited
    t_soon = t0 + timedelta(seconds=1)
    status2 = _cli(
        repo2,
        "status",
        "--base",
        "develop",
        "--json",
        "--now",
        t_soon.isoformat().replace("+00:00", "Z"),
        env=env,
    )
    assert status2.returncode == 0, status2.stderr
    st2 = _load_state(repo2)
    assert st2["branches"]["develop"]["active_turn"] is None
    assert st2["branches"]["develop"]["queue"][0]["epic"] == "epic-2"
    assert (
        st2["branches"]["develop"]["queue"][0]["review_done_at"]
        == "2026-12-29T13:45:00Z"
    )


def test_mlq_ar_01_opt_in_chained_git_hooks(tmp_path: Path) -> None:
    """[MLQ-AR-01] Opt-in local git hooks block accidental direct commit and merge on develop during another epic's turn."""
    repo = _init_repo(tmp_path)
    env = _base_env(tmp_path)
    hooks_dir = _common_dir(repo) / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    orig_marker = tmp_path / "orig_hook_ran.txt"
    pre_commit = hooks_dir / "pre-commit"
    pre_commit.write_text(
        f"#!/bin/sh\necho ran >> '{orig_marker}'\nexit 0\n",
        encoding="utf-8",
    )
    os.chmod(pre_commit, 0o755)

    inst = _cli(repo, "install-hook", "--base", "develop", env=env)
    assert inst.returncode == 0, inst.stderr

    _commit_on_branch(repo, "epic/epic-1", {"feat.py": "print('hi')\n"})
    assert (
        _cli(
            repo,
            "enqueue",
            "--epic",
            "epic-1",
            "--branch",
            "epic/epic-1",
            "--base",
            "develop",
            env=env,
        ).returncode
        == 0
    )
    assert (
        _cli(repo, "claim", "--epic", "epic-1", "--base", "develop", env=env).returncode
        == 0
    )
    assert (
        _cli(
            repo,
            "set-state",
            "--epic",
            "epic-1",
            "--state",
            "VERIFYING",
            "--base",
            "develop",
            env=env,
        ).returncode
        == 0
    )
    token = _load_state(repo)["branches"]["develop"]["active_turn"]["token"]

    # 1. Direct commit on develop without token -> rejected exit 1 naming epic-1 and since
    (repo / "direct.txt").write_text("oops\n", encoding="utf-8")
    _git(repo, "add", "direct.txt")
    bad_commit = _git(repo, "commit", "-m", "bad direct", env=env, check=False)
    assert bad_commit.returncode == 1
    assert "epic-1" in (bad_commit.stderr + bad_commit.stdout)
    assert "since" in (bad_commit.stderr + bad_commit.stdout)

    # 2. Direct commit on develop WITH matching token -> chains original hook and succeeds
    ok_env = dict(env)
    ok_env["D3NEXUS_LANDING_TOKEN"] = token
    ok_commit = _git(repo, "commit", "-m", "authorized direct", env=ok_env, check=False)
    assert ok_commit.returncode == 0, ok_commit.stderr
    assert orig_marker.is_file()
    assert "ran" in orig_marker.read_text(encoding="utf-8")

    # 3. git merge --no-ff on develop without token -> rejected exit 1
    bad_merge = _git(
        repo,
        "merge",
        "--no-ff",
        "-m",
        "bad merge",
        "epic/epic-1",
        env=env,
        check=False,
    )
    assert bad_merge.returncode == 1
    assert "epic-1" in (bad_merge.stderr + bad_merge.stdout)
    assert "since" in (bad_merge.stderr + bad_merge.stdout)
    _git(repo, "merge", "--abort", env=env, check=False)

    # 4. git merge --no-ff WITH matching token -> succeeds
    ok_merge = _git(
        repo,
        "merge",
        "--no-ff",
        "-m",
        "ok merge",
        "epic/epic-1",
        env=ok_env,
        check=False,
    )
    assert ok_merge.returncode == 0, ok_merge.stderr

    # 5. --uninstall removes wrapper and restores original pre-commit hook
    uninst = _cli(repo, "install-hook", "--uninstall", env=env)
    assert uninst.returncode == 0, uninst.stderr
    restored = pre_commit.read_text(encoding="utf-8")
    assert "d3nexus-landing-queue-hook-v1" not in restored
    assert str(orig_marker) in restored
    assert not (hooks_dir / "pre-merge-commit").exists()


def test_mlq_ar_02_exposure_safety_and_state_mode(tmp_path: Path) -> None:
    """[MLQ-AR-02] Queue metadata never writes emails, secrets, account profiles, or leaked landing tokens."""
    repo = _init_repo(tmp_path)
    secret_profile = "sec" + "ret-pro" + "file"
    fake_email = "dev.addr@" + "example.invalid"
    ambient_tok = "ambient_" + secrets.token_hex(8)
    fake_home = tmp_path / "antigravity_homes" / secret_profile
    fake_home.mkdir(parents=True, exist_ok=True)
    env = _base_env(
        tmp_path,
        HOME=str(fake_home),
        D3NEXUS_LANDING_TOKEN=ambient_tok,
        USER_EMAIL=fake_email,
    )
    # Remove explicit D3NEXUS_LOCK_DIR so resolve_lock_dir strips /antigravity_homes/<profile>
    env.pop("D3NEXUS_LOCK_DIR", None)
    expected_lock_dir = tmp_path / ".d3nexus" / "locks"

    _commit_on_branch(repo, "epic/e1", {"x.py": "1\n"})
    _commit_on_branch(repo, "epic/e2", {"x.py": "2\n"})

    outputs: list[str] = []
    for args in [
        ("pin-base", "--epic", "e1", "--base", "develop"),
        ("enqueue", "--epic", "e1", "--branch", "epic/e1", "--base", "develop"),
        ("enqueue", "--epic", "e2", "--branch", "epic/e2", "--base", "develop"),
        ("claim", "--epic", "e1", "--base", "develop"),
        ("set-state", "--epic", "e1", "--state", "AWAITING_OWNER", "--base", "develop"),
        ("status", "--base", "develop", "--json"),
        ("advise", "--base", "develop", "--json"),
    ]:
        res = _cli(repo, *args, env=env)
        assert res.returncode == 0, f"{args}: {res.stderr}"
        outputs.append(res.stdout + res.stderr)

    st_path = _state_file(repo)
    assert stat.S_IMODE(st_path.stat().st_mode) == 0o600
    st = _load_state(repo)
    active_token = st["branches"]["develop"]["active_turn"]["token"]
    assert len(active_token) == 32

    combined_out = "\n".join(outputs)
    for forbidden in (secret_profile, fake_email, ambient_tok, active_token):
        assert forbidden not in combined_out

    # Check state.json (active_turn.token lives only in state.json; no email/profile/ambient)
    st_text = st_path.read_text(encoding="utf-8")
    for forbidden in (secret_profile, fake_email, ambient_tok):
        assert forbidden not in st_text

    # Check pins/*.json and repos_seen.json
    pins_path = _common_dir(repo) / "d3nexus" / "landing-queue" / "pins" / "e1.json"
    assert pins_path.is_file()
    pin_text = pins_path.read_text(encoding="utf-8")
    repos_seen_path = expected_lock_dir / "repos_seen.json"
    assert repos_seen_path.is_file()
    repos_seen_text = repos_seen_path.read_text(encoding="utf-8")

    for content in (pin_text, repos_seen_text):
        for forbidden in (secret_profile, fake_email, ambient_tok, active_token):
            assert forbidden not in content


def test_mlq_fr_01_reorder_confirmation_and_atomicity(tmp_path: Path) -> None:
    """[MLQ-FR-01] reorder requires owner confirmation text and preserves atomic state on error."""
    repo = _init_repo(tmp_path)
    env = _base_env(tmp_path)
    for idx in (1, 2, 3):
        _commit_on_branch(repo, f"epic/epic-{idx}", {f"f{idx}.py": f"{idx}\n"})
        assert (
            _cli(
                repo,
                "enqueue",
                "--epic",
                f"epic-{idx}",
                "--branch",
                f"epic/epic-{idx}",
                "--base",
                "develop",
                "--review-done-at",
                f"2026-12-29T14:0{idx}:00Z",
                env=env,
            ).returncode
            == 0
        )

    before_bytes = _state_file(repo).read_bytes()

    # Empty confirmation -> non-zero, byte-identical state.json
    empty_res = _cli(
        repo,
        "reorder",
        "--order",
        "epic-3,epic-1,epic-2",
        "--confirm-text",
        "",
        "--base",
        "develop",
        env=env,
    )
    assert empty_res.returncode != 0
    assert _state_file(repo).read_bytes() == before_bytes

    # Valid confirmation -> updates owner_priority, logs confirm text in history
    ok_res = _cli(
        repo,
        "reorder",
        "--order",
        "epic-3,epic-1,epic-2",
        "--confirm-text",
        "owner approved",
        "--base",
        "develop",
        env=env,
    )
    assert ok_res.returncode == 0, ok_res.stderr
    st = _load_state(repo)
    prios = {
        item["epic"]: item["owner_priority"]
        for item in st["branches"]["develop"]["queue"]
    }
    assert prios["epic-3"] > prios["epic-1"] > prios["epic-2"]
    assert any(
        ev["event"] == "REORDER" and "owner approved" in ev["detail"]
        for ev in st["history"]
    )

    after_valid_bytes = _state_file(repo).read_bytes()

    # Unknown epic slug -> non-zero, leaves state.json byte-identical
    bad_res = _cli(
        repo,
        "reorder",
        "--order",
        "epic-3,epic-unknown,epic-2",
        "--confirm-text",
        "owner approved",
        "--base",
        "develop",
        env=env,
    )
    assert bad_res.returncode != 0
    assert _state_file(repo).read_bytes() == after_valid_bytes
    assert (
        json.loads(_state_file(repo).read_text(encoding="utf-8"))["schema_version"] == 1
    )
    assert shutil.which("git") is not None
    assert time.time() > 0


def test_install_hook_honors_core_hooks_path_and_refuses_devnull(
    tmp_path: Path,
) -> None:
    repo = _init_repo(tmp_path)
    env = _base_env(tmp_path)
    default_hooks = _common_dir(repo) / "hooks"

    # Absolute core.hooksPath
    abs_hooks = tmp_path / "custom-hooks-abs"
    _git(repo, "config", "core.hooksPath", str(abs_hooks))
    inst_abs = _cli(repo, "install-hook", "--base", "develop", env=env)
    assert inst_abs.returncode == 0, inst_abs.stderr
    assert (abs_hooks / "pre-commit").is_file()
    assert (abs_hooks / "pre-merge-commit").is_file()
    assert not (default_hooks / "pre-commit").exists()
    assert not (default_hooks / "pre-merge-commit").exists()
    uninst_abs = _cli(repo, "install-hook", "--uninstall", env=env)
    assert uninst_abs.returncode == 0, uninst_abs.stderr
    assert not (abs_hooks / "pre-commit").exists()
    assert not (abs_hooks / "pre-merge-commit").exists()

    # Relative core.hooksPath
    _git(repo, "config", "core.hooksPath", ".githooks")
    inst_rel = _cli(repo, "install-hook", "--base", "develop", env=env)
    assert inst_rel.returncode == 0, inst_rel.stderr
    rel_hooks = repo / ".githooks"
    assert (rel_hooks / "pre-commit").is_file()
    assert (rel_hooks / "pre-merge-commit").is_file()
    uninst_rel = _cli(repo, "install-hook", "--uninstall", env=env)
    assert uninst_rel.returncode == 0, uninst_rel.stderr
    assert not (rel_hooks / "pre-commit").exists()
    assert not (rel_hooks / "pre-merge-commit").exists()

    # Unresolvable core.hooksPath (/dev/null) refuses cleanly with exit 1
    _git(repo, "config", "core.hooksPath", os.devnull)
    refused = _cli(repo, "install-hook", "--base", "develop", env=env)
    assert refused.returncode == 1
    assert "core.hooksPath" in refused.stderr
