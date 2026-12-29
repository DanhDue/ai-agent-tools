"""Pure unit tests for scripts/landing_queue.py (no duplicate scenario tags)."""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

KIT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = KIT_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _make_repo(tmp_path: Path, name: str = "unit-repo") -> Path:
    repo = tmp_path / name
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "develop")
    _git(repo, "config", "user.name", "Unit Runner")
    _git(repo, "config", "user.email", "unit@" + "example.invalid")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "base.txt")
    _git(repo, "commit", "-m", "initial")
    return repo


def test_resolve_lock_dir_precedence(tmp_path: Path) -> None:
    import landing_queue  # type: ignore[import-not-found]

    explicit = tmp_path / "explicit-locks"
    real = tmp_path / "real-home"
    prof_home = tmp_path / "antigravity_homes" / ("sim-" + "prof")

    assert (
        landing_queue.resolve_lock_dir(
            {
                "D3NEXUS_LOCK_DIR": str(explicit),
                "REAL_HOME": str(real),
                "HOME": str(prof_home),
            }
        )
        == explicit
    )
    assert (
        landing_queue.resolve_lock_dir(
            {
                "REAL_HOME": str(real),
                "HOME": str(prof_home),
            }
        )
        == real / ".d3nexus" / "locks"
    )
    assert (
        landing_queue.resolve_lock_dir(
            {
                "HOME": str(prof_home),
            }
        )
        == tmp_path / ".d3nexus" / "locks"
    )
    assert (
        landing_queue.resolve_lock_dir(
            {
                "HOME": str(tmp_path / "plain-home"),
            }
        )
        == tmp_path / "plain-home" / ".d3nexus" / "locks"
    )


def test_slug_normalization_and_validation() -> None:
    import landing_queue  # type: ignore[import-not-found]

    assert landing_queue.normalize_slug("my_epic_name") == "my-epic-name"
    assert landing_queue.normalize_slug("  My-Epic_01 ") == "my-epic-01"
    for bad in ("", "../escape", "a/b", ".hidden", "bad space"):
        try:
            landing_queue.validate_slug(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Expected ValueError for invalid slug {bad!r}")


def test_verifying_ttl_held_then_post_exit_grace(tmp_path: Path) -> None:
    import landing_queue  # type: ignore[import-not-found]

    repo = _make_repo(tmp_path)
    lock_dir = tmp_path / "locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_file = lock_dir / "heavy_gate_turn.lock"
    holder_file = lock_dir / "heavy_gate_holder.json"

    t0 = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)
    state: dict[str, Any] = {
        "schema_version": 1,
        "branches": {
            "develop": {
                "active_turn": {
                    "epic": "epic-v",
                    "branch": "epic/epic-v",
                    "state": "VERIFYING",
                    "token": "a" * 32,
                    "since": t0.isoformat().replace("+00:00", "Z"),
                    "state_since": t0.isoformat().replace("+00:00", "Z"),
                    "heartbeat_at": t0.isoformat().replace("+00:00", "Z"),
                    "runner_pid": 99999,
                    "runner_started": "Tue Dec 29 12:00:00 2026",
                    "verified_base_sha": None,
                    "verified_head_sha": None,
                    "receipt_path": None,
                    "review_done_at": t0.isoformat().replace("+00:00", "Z"),
                    "owner_priority": 0,
                    "pass_over_count": 0,
                    "depends_on": [],
                },
                "queue": [],
                "parked": [],
                "owner_overrides": [],
            }
        },
        "history": [],
    }
    holder_file.write_text(
        json.dumps(
            {
                "pid": 99999,
                "started": "Tue Dec 29 12:00:00 2026",
                "repo_name": "unit-repo",
                "epic_slug": "epic-v",
                "profile": "epic",
                "phase": "VERIFYING",
                "started_at": t0.isoformat().replace("+00:00", "Z"),
            }
        ),
        encoding="utf-8",
    )

    with lock_file.open("a+", encoding="utf-8") as lfh:
        fcntl.flock(lfh.fileno(), fcntl.LOCK_EX)
        changed = landing_queue.evaluate_lazy_ttls(
            state,
            repo,
            "develop",
            now=t0 + timedelta(minutes=90),
            lock_dir=lock_dir,
        )
        assert state["branches"]["develop"]["active_turn"] is not None
        assert state["branches"]["develop"]["active_turn"]["state"] == "VERIFYING"
        assert changed is True  # updated last_lock_held_at
        fcntl.flock(lfh.fileno(), fcntl.LOCK_UN)

    # 10 min after lock exit -> still VERIFYING
    landing_queue.evaluate_lazy_ttls(
        state,
        repo,
        "develop",
        now=t0 + timedelta(minutes=100),
        lock_dir=lock_dir,
    )
    assert state["branches"]["develop"]["active_turn"] is not None

    # 16 min after lock exit (no receipt) -> released back to QUEUED
    landing_queue.evaluate_lazy_ttls(
        state,
        repo,
        "develop",
        now=t0 + timedelta(minutes=106),
        lock_dir=lock_dir,
    )
    assert state["branches"]["develop"]["active_turn"] is None
    assert state["branches"]["develop"]["queue"][0]["epic"] == "epic-v"
    assert state["branches"]["develop"]["queue"][0]["state"] == "QUEUED"


def test_landing_ttl_merged_vs_unmerged(tmp_path: Path) -> None:
    import landing_queue  # type: ignore[import-not-found]

    repo = _make_repo(tmp_path)
    _git(repo, "checkout", "-b", "epic/m1")
    (repo / "m1.txt").write_text("merged\n", encoding="utf-8")
    _git(repo, "add", "m1.txt")
    _git(repo, "commit", "-m", "m1 commit")
    m1_sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "develop")
    _git(repo, "merge", "--no-ff", "-m", "merge m1", "epic/m1")

    _git(repo, "checkout", "-b", "epic/u1")
    (repo / "u1.txt").write_text("unmerged\n", encoding="utf-8")
    _git(repo, "add", "u1.txt")
    _git(repo, "commit", "-m", "u1 commit")
    u1_sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "develop")

    t0 = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)
    t_exp = t0 + timedelta(minutes=11)

    state_merged: dict[str, Any] = {
        "schema_version": 1,
        "branches": {
            "develop": {
                "active_turn": {
                    "epic": "epic-m1",
                    "branch": "epic/m1",
                    "state": "LANDING",
                    "token": "b" * 32,
                    "since": t0.isoformat().replace("+00:00", "Z"),
                    "state_since": t0.isoformat().replace("+00:00", "Z"),
                    "heartbeat_at": t0.isoformat().replace("+00:00", "Z"),
                    "verified_head_sha": m1_sha,
                    "review_done_at": "2026-12-29T12:05:00Z",
                },
                "queue": [
                    {
                        "epic": "epic-earlier",
                        "branch": "epic/e",
                        "state": "QUEUED",
                        "review_done_at": "2026-12-29T11:55:00Z",
                        "pass_over_count": 0,
                        "depends_on": [],
                    }
                ],
                "parked": [],
                "owner_overrides": [],
            }
        },
        "history": [],
    }
    landing_queue.evaluate_lazy_ttls(
        state_merged,
        repo,
        "develop",
        now=t_exp,
        lock_dir=tmp_path / "locks",
    )
    assert state_merged["branches"]["develop"]["active_turn"] is None
    assert state_merged["branches"]["develop"]["queue"][0]["pass_over_count"] == 1
    assert state_merged["history"][-1]["event"] == "LANDED"

    state_unmerged: dict[str, Any] = {
        "schema_version": 1,
        "branches": {
            "develop": {
                "active_turn": {
                    "epic": "epic-u1",
                    "branch": "epic/u1",
                    "state": "LANDING",
                    "token": "c" * 32,
                    "since": t0.isoformat().replace("+00:00", "Z"),
                    "state_since": t0.isoformat().replace("+00:00", "Z"),
                    "heartbeat_at": t0.isoformat().replace("+00:00", "Z"),
                    "verified_head_sha": u1_sha,
                    "review_done_at": "2026-12-29T12:05:00Z",
                },
                "queue": [],
                "parked": [],
                "owner_overrides": [],
            }
        },
        "history": [],
    }
    landing_queue.evaluate_lazy_ttls(
        state_unmerged,
        repo,
        "develop",
        now=t_exp,
        lock_dir=tmp_path / "locks",
    )
    assert state_unmerged["branches"]["develop"]["active_turn"] is None
    assert state_unmerged["branches"]["develop"]["parked"][0]["epic"] == "epic-u1"
    assert state_unmerged["branches"]["develop"]["parked"][0]["state"] == "PARKED_READY"


def test_history_capped_at_200() -> None:
    import landing_queue  # type: ignore[import-not-found]

    state: dict[str, Any] = {"schema_version": 1, "branches": {}, "history": []}
    now = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)
    for idx in range(250):
        landing_queue.append_history(
            state,
            "develop",
            "TEST_EVENT",
            f"epic-{idx}",
            f"detail {idx}",
            now=now + timedelta(seconds=idx),
        )
    assert len(state["history"]) == 200
    assert state["history"][0]["epic"] == "epic-50"
    assert state["history"][-1]["epic"] == "epic-249"


def test_sanitize_active_turn_strips_token() -> None:
    import landing_queue  # type: ignore[import-not-found]

    tok = "d" * 32
    clean = landing_queue.sanitize_active_turn(
        {
            "epic": "e1",
            "state": "SYNCING",
            "token": tok,
            "since": "2026-12-29T12:00:00Z",
        }
    )
    assert clean is not None
    assert "token" not in clean
    assert clean["epic"] == "e1"
    assert landing_queue.sanitize_active_turn(None) is None


def test_unit0_detection_and_migration_matching() -> None:
    import landing_queue  # type: ignore[import-not-found]

    assert landing_queue.is_migration_file("db/migrations/001.sql") is True
    assert landing_queue.is_migration_file("src/alembic/versions/v1.py") is True
    assert landing_queue.is_migration_file("schema/init.sql") is True
    assert landing_queue.is_migration_file("src/app.py") is False
    assert landing_queue.is_unit0_shared_only(
        ["shared-contracts/core/api_contract.md", ".agents/contract_sync.json"]
    )
    assert landing_queue.is_unit0_shared_only(["db/migrations/001.sql"])
    assert not landing_queue.is_unit0_shared_only(
        ["shared-contracts/core/api_contract.md", "src/app.py"]
    )
    assert not landing_queue.is_unit0_shared_only([])


def test_advise_explain_llm_fails_open_on_quota(tmp_path: Path) -> None:
    import landing_queue  # type: ignore[import-not-found]

    repo = _make_repo(tmp_path)
    common = Path(_git(repo, "rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = (repo / common).resolve()
    state = landing_queue.default_state()
    state["branches"]["develop"] = {
        "active_turn": None,
        "queue": [
            {
                "epic": "e1",
                "branch": "epic/e1",
                "state": "QUEUED",
                "review_done_at": "2026-12-29T14:00:00Z",
                "owner_priority": 0,
                "pass_over_count": 0,
                "depends_on": [],
                "changed_files": ["shared.py"],
                "contract_domains": [],
                "migration_files": [],
                "is_unit0_shared_only": False,
            },
            {
                "epic": "e2",
                "branch": "epic/e2",
                "state": "QUEUED",
                "review_done_at": "2026-12-29T14:05:00Z",
                "owner_priority": 0,
                "pass_over_count": 0,
                "depends_on": [],
                "changed_files": ["shared.py"],
                "contract_domains": [],
                "migration_files": [],
                "is_unit0_shared_only": False,
            },
        ],
        "parked": [],
        "owner_overrides": [],
    }
    landing_queue.save_state(common, state)

    called_cmds: list[list[str]] = []

    def _quota_fail(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        called_cmds.append(cmd)
        return subprocess.CompletedProcess(cmd, 2, stdout="", stderr="quota exhausted")

    payload = landing_queue.build_advise_result(
        repo, base="develop", explain_llm=True, llm_runner=_quota_fail
    )
    assert payload["overlap"] is True
    assert payload["llm_status"] == "skipped_unavailable"
    assert payload["llm_explanation"] is None
    assert len(called_cmds) == 1
    cmd = called_cmds[0]
    assert any("dev_config.py" in part for part in cmd)
    assert "dispatch" in cmd
    assert "--persona" in cmd and "ai_architect_reviewer" in cmd
    assert "--mode" in cmd and "read-only" in cmd
    assert os.path.basename(cmd[0]) != "agy"


def test_advise_explain_llm_reads_log_and_ignores_dispatch_stdout(
    tmp_path: Path, capsys: Any
) -> None:
    import landing_queue  # type: ignore[import-not-found]

    repo = _make_repo(tmp_path)
    common = Path(_git(repo, "rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = (repo / common).resolve()
    state = landing_queue.default_state()
    state["branches"]["develop"] = {
        "active_turn": None,
        "queue": [
            {
                "epic": "e1",
                "branch": "epic/e1",
                "state": "QUEUED",
                "review_done_at": "2026-12-29T14:00:00Z",
                "owner_priority": 0,
                "pass_over_count": 0,
                "depends_on": [],
                "changed_files": ["shared.py"],
                "contract_domains": [],
                "migration_files": [],
                "is_unit0_shared_only": False,
            },
            {
                "epic": "e2",
                "branch": "epic/e2",
                "state": "QUEUED",
                "review_done_at": "2026-12-29T14:05:00Z",
                "owner_priority": 0,
                "pass_over_count": 0,
                "depends_on": [],
                "changed_files": ["shared.py"],
                "contract_domains": [],
                "migration_files": [],
                "is_unit0_shared_only": False,
            },
        ],
        "parked": [],
        "owner_overrides": [],
    }
    landing_queue.save_state(common, state)

    secret_profile = "synth-secret-profile-99"
    explanation = "Both epics modify shared.py; review merge order carefully."

    def _ok_dispatch(
        cmd: list[str], **_kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        log_path = Path(cmd[cmd.index("--log") + 1])
        log_path.write_text(
            f"dispatch-profile: {secret_profile} (pool)\n"
            f"{explanation}\n"
            f"agy-profile={secret_profile}\n"
            "agy-exit=0\n",
            encoding="utf-8",
        )
        stdout_json = json.dumps(
            {
                "status": "ok",
                "profile_used": secret_profile,
                "attempts": 1,
                "exit_code": 0,
                "reason": None,
                "report": [],
            }
        )
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout_json, stderr="")

    rc = landing_queue.run_advise(
        repo,
        base="develop",
        explain_llm=True,
        as_json=True,
        llm_runner=_ok_dispatch,
    )
    captured = capsys.readouterr()
    assert rc == 0
    payload = json.loads(captured.out)
    assert payload["llm_status"] == "ok"
    assert payload["llm_explanation"] == explanation
    assert secret_profile not in captured.out
    assert "profile_used" not in captured.out
    assert secret_profile not in captured.err

    # Even if DispatchResult JSON accidentally lands in log_file, ignore it.
    secret_log_profile = "synth-log-profile-77"

    def _json_in_log(
        cmd: list[str], **_kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        log_path = Path(cmd[cmd.index("--log") + 1])
        log_path.write_text(
            json.dumps(
                {
                    "status": "ok",
                    "profile_used": secret_log_profile,
                    "attempts": 1,
                    "exit_code": 0,
                    "reason": None,
                    "report": [],
                }
            ),
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    payload_meta = landing_queue.build_advise_result(
        repo, base="develop", explain_llm=True, llm_runner=_json_in_log
    )
    assert payload_meta["llm_status"] == "empty"
    assert payload_meta["llm_explanation"] is None
    assert secret_log_profile not in json.dumps(payload_meta)


def test_landed_prerequisite_does_not_bump_dependent_pass_over() -> None:
    import landing_queue  # type: ignore[import-not-found]

    prereq = {
        "epic": "epic-prereq",
        "branch": "epic/prereq",
        "state": "LANDING",
        "review_done_at": "2026-12-29T14:10:00Z",
        "pass_over_count": 0,
        "depends_on": [],
    }
    state: dict[str, Any] = {
        "schema_version": 1,
        "branches": {
            "develop": {
                "active_turn": dict(prereq),
                "queue": [
                    {
                        "epic": "epic-waiting",
                        "branch": "epic/waiting",
                        "state": "QUEUED",
                        "review_done_at": "2026-12-29T14:00:00Z",
                        "pass_over_count": 0,
                        "depends_on": ["epic-prereq"],
                    },
                    {
                        "epic": "epic-independent",
                        "branch": "epic/independent",
                        "state": "QUEUED",
                        "review_done_at": "2026-12-29T14:00:00Z",
                        "pass_over_count": 0,
                        "depends_on": [],
                    },
                ],
                "parked": [],
                "owner_overrides": [],
            }
        },
        "history": [],
    }
    incremented = landing_queue.apply_landed_side_effects(
        None,
        state,
        "develop",
        prereq,
        now=datetime(2026, 12, 29, 14, 12, 0, tzinfo=timezone.utc),
    )
    bstate = state["branches"]["develop"]
    by_epic = {item["epic"]: item for item in bstate["queue"]}
    assert bstate["active_turn"] is None
    assert by_epic["epic-waiting"]["pass_over_count"] == 0
    assert by_epic["epic-independent"]["pass_over_count"] == 1
    assert incremented == ["epic-independent"]


def test_pair_overlaps_matches_shared_migration_directory_and_ignores_root(
    tmp_path: Path,
) -> None:
    import landing_queue  # type: ignore[import-not-found]

    left = {
        "changed_files": ["db/migrations/001_create_a.sql"],
        "contract_domains": [],
        "migration_files": ["db/migrations/001_create_a.sql"],
    }
    right = {
        "changed_files": ["db/migrations/002_create_b.sql"],
        "contract_domains": [],
        "migration_files": ["db/migrations/002_create_b.sql"],
    }
    ov = landing_queue._pair_overlaps(left, right)
    assert ov["files"] == []
    assert ov["domains"] == []
    assert ov["migrations"] == ["db/migrations"]

    root_ov = landing_queue._pair_overlaps(
        {
            "changed_files": ["001.sql"],
            "contract_domains": [],
            "migration_files": ["001.sql"],
        },
        {
            "changed_files": ["002.sql"],
            "contract_domains": [],
            "migration_files": ["002.sql"],
        },
    )
    assert root_ov["migrations"] == []

    diff_dir_ov = landing_queue._pair_overlaps(
        {
            "changed_files": ["svc-a/migrations/001.sql"],
            "contract_domains": [],
            "migration_files": ["svc-a/migrations/001.sql"],
        },
        {
            "changed_files": ["svc-b/migrations/002.sql"],
            "contract_domains": [],
            "migration_files": ["svc-b/migrations/002.sql"],
        },
    )
    assert diff_dir_ov["migrations"] == []

    repo = _make_repo(tmp_path)
    common = Path(_git(repo, "rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = (repo / common).resolve()
    state = landing_queue.default_state()
    state["branches"]["develop"] = {
        "active_turn": None,
        "queue": [
            {
                "epic": "mig-a",
                "branch": "epic/mig-a",
                "state": "QUEUED",
                "review_done_at": "2026-12-29T14:00:00Z",
                "owner_priority": 0,
                "pass_over_count": 0,
                "depends_on": [],
                "changed_files": ["db/migrations/001_create_a.sql"],
                "contract_domains": [],
                "migration_files": ["db/migrations/001_create_a.sql"],
                "is_unit0_shared_only": True,
            },
            {
                "epic": "mig-b",
                "branch": "epic/mig-b",
                "state": "QUEUED",
                "review_done_at": "2026-12-29T14:05:00Z",
                "owner_priority": 0,
                "pass_over_count": 0,
                "depends_on": [],
                "changed_files": ["db/migrations/002_create_b.sql"],
                "contract_domains": [],
                "migration_files": ["db/migrations/002_create_b.sql"],
                "is_unit0_shared_only": True,
            },
        ],
        "parked": [],
        "owner_overrides": [],
    }
    landing_queue.save_state(common, state)

    advice = landing_queue.build_advise_result(repo, base="develop")
    assert advice["overlap"] is True
    assert [row["epic"] for row in advice["order"]] == ["mig-a", "mig-b"]
    assert all(row["overlapped_peers"] == 1 for row in advice["order"])


def test_evaluate_lazy_ttls_keeps_lease_when_ps_start_time_unreadable(
    tmp_path: Path, monkeypatch: Any, capsys: Any
) -> None:
    import argparse

    import landing_queue  # type: ignore[import-not-found]

    repo = _make_repo(tmp_path)
    common = Path(_git(repo, "rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = (repo / common).resolve()
    t0 = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)
    now_iso = t0.isoformat().replace("+00:00", "Z")

    def _make_state(recorded_started: str) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "branches": {
                "develop": {
                    "active_turn": {
                        "epic": "epic-live",
                        "branch": "epic/live",
                        "state": "SYNCING",
                        "token": "e" * 32,
                        "since": now_iso,
                        "state_since": now_iso,
                        "heartbeat_at": now_iso,
                        "owner_pid": 424242,
                        "owner_started": recorded_started,
                        "review_done_at": now_iso,
                        "depends_on": [],
                    },
                    "queue": [],
                    "parked": [],
                    "owner_overrides": [],
                }
            },
            "history": [],
        }

    # Unreadable ps start time ("") with live PID (os.kill succeeds) keeps the lease.
    monkeypatch.setattr(
        landing_queue._worker_records, "process_start_time", lambda _pid: ""
    )
    monkeypatch.setattr(os, "kill", lambda _pid, _sig: None)
    for recorded in ("Tue Dec 29 12:00:00 2026", ""):
        state = _make_state(recorded)
        changed = landing_queue.evaluate_lazy_ttls(
            state, repo, "develop", now=t0 + timedelta(seconds=5)
        )
        assert changed is False
        assert state["branches"]["develop"]["active_turn"] is not None

    # claim warns on stderr when owner_pid is given and owner_started is "".
    claim_state = landing_queue.default_state()
    claim_state["branches"]["develop"] = {
        "active_turn": None,
        "queue": [
            {
                "epic": "epic-warn",
                "branch": "epic/warn",
                "state": "QUEUED",
                "review_done_at": now_iso,
                "owner_priority": 0,
                "pass_over_count": 0,
                "depends_on": [],
            }
        ],
        "parked": [],
        "owner_overrides": [],
    }
    landing_queue.save_state(common, claim_state)
    ns = argparse.Namespace(
        base="develop",
        epic="epic-warn",
        owner_pid=424242,
        now=now_iso,
        json=False,
    )
    assert landing_queue._cmd_claim(ns, repo) == 0
    captured = capsys.readouterr()
    assert "warning:" in captured.err
    assert "424242" in captured.err

    # ProcessLookupError releases the lease even when ps start time is "".
    def _raise_missing(_pid: int, _sig: int) -> None:
        raise ProcessLookupError

    monkeypatch.setattr(os, "kill", _raise_missing)
    state_dead = _make_state("Tue Dec 29 12:00:00 2026")
    changed_dead = landing_queue.evaluate_lazy_ttls(
        state_dead, repo, "develop", now=t0 + timedelta(seconds=5)
    )
    assert changed_dead is True
    assert state_dead["branches"]["develop"]["active_turn"] is None

    # Recycled PID (both non-empty and different) releases the lease.
    monkeypatch.setattr(os, "kill", lambda _pid, _sig: None)
    monkeypatch.setattr(
        landing_queue._worker_records,
        "process_start_time",
        lambda _pid: "Wed Dec 30 01:00:00 2026",
    )
    state_recycled = _make_state("Tue Dec 29 12:00:00 2026")
    changed_recycled = landing_queue.evaluate_lazy_ttls(
        state_recycled, repo, "develop", now=t0 + timedelta(seconds=5)
    )
    assert changed_recycled is True
    assert state_recycled["branches"]["develop"]["active_turn"] is None


def test_parked_priority_ttl_expires_and_block_message_omits_epic_flag(
    tmp_path: Path, capsys: Any
) -> None:
    import argparse

    import landing_queue  # type: ignore[import-not-found]

    repo = _make_repo(tmp_path)
    common = Path(_git(repo, "rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = (repo / common).resolve()
    t0 = datetime(2026, 12, 29, 12, 0, 0, tzinfo=timezone.utc)
    t0_iso = landing_queue._format_iso(t0)
    later_iso = landing_queue._format_iso(t0 + timedelta(minutes=10))
    expired_dt = t0 + timedelta(seconds=landing_queue.PARKED_PRIORITY_TTL_SECONDS + 1)
    expired_iso = landing_queue._format_iso(expired_dt)

    state = landing_queue.default_state()
    state["branches"]["develop"] = {
        "active_turn": None,
        "queue": [
            {
                "epic": "epic-waiter",
                "branch": "epic/epic-waiter",
                "state": "QUEUED",
                "review_done_at": later_iso,
                "enqueued_at": later_iso,
                "owner_priority": 0,
                "pass_over_count": 0,
                "depends_on": [],
                "changed_files": ["a.py"],
                "contract_domains": [],
                "migration_files": [],
                "is_unit0_shared_only": False,
            }
        ],
        "parked": [
            {
                "epic": "epic-parked",
                "branch": "epic/epic-parked",
                "state": "PARKED_READY",
                "parked_at": t0_iso,
                "review_done_at": t0_iso,
                "owner_priority": 0,
                "pass_over_count": 0,
                "depends_on": [],
                "changed_files": ["b.py"],
                "contract_domains": [],
                "migration_files": [],
                "is_unit0_shared_only": False,
                "resume_priority": True,
                "parked_reason": "auto_park_ttl_55m",
                "verified_head_sha": "deadbeef" * 5,
            }
        ],
        "owner_overrides": [],
    }
    landing_queue.save_state(common, state)

    ns_blocked = argparse.Namespace(
        base="develop", epic=None, owner_pid=None, now=later_iso, json=False
    )
    assert landing_queue._cmd_claim(ns_blocked, repo) == 2
    err = capsys.readouterr().err
    assert "holds resume_priority" in err
    assert "--epic" not in err

    ns_after_ttl = argparse.Namespace(
        base="develop", epic=None, owner_pid=None, now=expired_iso, json=False
    )
    assert landing_queue._cmd_claim(ns_after_ttl, repo) == 0
    saved = landing_queue.load_state(common)
    bstate = saved["branches"]["develop"]
    assert bstate["active_turn"]["epic"] == "epic-waiter"
    parked = bstate["parked"]
    assert len(parked) == 1
    assert parked[0]["epic"] == "epic-parked"
    assert parked[0]["resume_priority"] is False
    assert parked[0]["verified_head_sha"] == "deadbeef" * 5
    assert parked[0]["priority_expired_at"] == expired_iso
    assert any(h["event"] == "PRIORITY_EXPIRED" for h in saved["history"])


def test_sync_contracts_brief_omits_all_rfcs() -> None:
    sc_dir = KIT_ROOT / "skills" / "sync-shared-contracts" / "resources" / "scripts"
    if str(sc_dir) not in sys.path:
        sys.path.insert(0, str(sc_dir))
    import sync_contracts  # type: ignore[import-not-found]

    tmpl = (
        KIT_ROOT
        / "skills"
        / "sync-shared-contracts"
        / "resources"
        / "templates"
        / "contract_delta_brief.md.tmpl"
    )
    brief = sync_contracts.render_brief(
        template_path=tmpl,
        domain="demo",
        mode="Satellite",
        sync_status="OUT_OF_SYNC",
        snapshot_id="sha256:abc123",
        previous_version="1.0",
        current_version="1.1",
        hub_commit_range="a..b",
        changed_files=["api_contract.md"],
        endpoints=[],
        payload_keys=[],
        payload_fields={},
        pipeline_steps=[],
        rfcs={},
    )
    assert "--all-rfcs" not in brief
    assert "--rfc <ID>" in brief


def test_landing_queue_gate_link_sets_common_dir_without_state_file(
    tmp_path: Path,
) -> None:
    qc_dir = KIT_ROOT / "skills" / "quality_check" / "resources" / "scripts"
    if str(qc_dir) not in sys.path:
        sys.path.insert(0, str(qc_dir))
    import verify_polyglot_registry as vpr  # type: ignore[import-not-found]

    repo = _make_repo(tmp_path)
    link = vpr._LandingQueueGateLink(repo, base_branch="develop", epic_slug="e1")
    assert link.common_dir is not None
    assert link._has_state is False
    link.enter_verifying()
    assert not (link.common_dir / "d3nexus" / "landing-queue" / "state.json").exists()


def test_handoff_template_and_oss_charter_omit_profile_identifiers() -> None:
    tpl = (
        KIT_ROOT / "skills" / "dev-lifecycle" / "references" / "handoff-template.md"
    ).read_text(encoding="utf-8")
    assert "(e.g." not in tpl
    assert "PIC / Assigned Profile" in tpl
    package_src = (
        KIT_ROOT
        / "skills"
        / "dev-implementation"
        / "resources"
        / "scripts"
        / "package_epic.py"
    ).read_text(encoding="utf-8")
    assert '"role-2.1-architect"' in package_src
    assert 'charter_data.get("tier") == "oss"' in package_src


def test_read_heavy_gate_status_disk_floor_precedence(tmp_path: Path) -> None:
    import landing_queue as lq  # type: ignore[import-not-found]

    lock_dir = tmp_path / "locks"
    lock_dir.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()

    # 1. Default single (no live heavy slot, no repo config, no env) -> 10.0 GiB
    solo = lq.read_heavy_gate_status(lock_dir, repo, env={})
    assert solo["disk_floor_gib"] == 10.0

    # 2. Concurrent heavy slot held -> 20.0 GiB
    slot_path = lock_dir / "heavy_quality_slot_1.lock"
    fd = os.open(slot_path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        concurrent = lq.read_heavy_gate_status(lock_dir, repo, env={})
        assert concurrent["disk_floor_gib"] == 20.0

        # 3. Repo check_quality.json gate_min_free_disk_gb overrides auto rule
        cfg = repo / ".agents" / "quality" / "check_quality.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({"gate_min_free_disk_gb": 5.0}), encoding="utf-8")
        per_repo = lq.read_heavy_gate_status(lock_dir, repo, env={})
        assert per_repo["disk_floor_gib"] == 5.0

        # 4. Env D3NEXUS_GATE_MIN_FREE_DISK_GB overrides repo config
        env_override = lq.read_heavy_gate_status(
            lock_dir, repo, env={"D3NEXUS_GATE_MIN_FREE_DISK_GB": "15.0"}
        )
        assert env_override["disk_floor_gib"] == 15.0
    finally:
        os.close(fd)
