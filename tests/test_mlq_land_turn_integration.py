"""Integration tests for Task 04: integrate_branch.py land turn enforcement & certified receipts.

Covers: MLQ-HP-06, MLQ-EC-05, MLQ-AR-04, MLQ-FR-04.
"""

from __future__ import annotations

import importlib.util
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
INTEGRATE_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "finishing-a-development-branch"
    / "resources"
    / "scripts"
    / "integrate_branch.py"
)
LANDING_QUEUE_SCRIPT = REPO_ROOT / "scripts" / "landing_queue.py"
GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test Dev",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test Dev",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    locks = tmp_path / "locks"
    workers = tmp_path / "workers"
    for folder in (home, locks, workers):
        folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("D3NEXUS_LOCK_DIR", str(locks))
    monkeypatch.setenv("D3NEXUS_WORKER_DIR", str(workers))
    monkeypatch.delenv("D3NEXUS_LANDING_TOKEN", raising=False)
    for key, value in GIT_ENV.items():
        monkeypatch.setenv(key, value)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(key, raising=False)


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _commit(cwd: Path, rel_path: str, content: str, message: str) -> str:
    target = cwd / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    _git(cwd, "add", rel_path)
    _git(cwd, "commit", "-q", "-m", message)
    return _git(cwd, "rev-parse", "HEAD")


def _init_repo(tmp_path: Path, base: str = "develop") -> Path:
    main = tmp_path.resolve() / "main"
    main.mkdir()
    _git(main, "init", "-q", "-b", base)
    _commit(main, "src/app.py", "print('init')\n", "Initial commit")
    return main


def _add_epic(
    main: Path, name: str, *, base: str = "develop", branch: str | None = None
) -> Path:
    br = branch or f"epic/{name}"
    wt = main.parent / f"wt-{name.replace('/', '-')}"
    _git(main, "worktree", "add", "-q", str(wt), "-b", br, base)
    return wt


def _common_dir(repo: Path) -> Path:
    raw = _git(repo, "rev-parse", "--git-common-dir")
    p = Path(raw)
    return p.resolve() if p.is_absolute() else (repo / p).resolve()


def _state_file(repo: Path) -> Path:
    return _common_dir(repo) / "d3nexus" / "landing-queue" / "state.json"


def _read_state(repo: Path) -> dict[str, Any]:
    return json.loads(_state_file(repo).read_text(encoding="utf-8"))


def _pin_file(repo: Path, epic: str) -> Path:
    return _common_dir(repo) / "d3nexus" / "landing-queue" / "pins" / f"{epic}.json"


def _lq(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(LANDING_QUEUE_SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def _land(
    cwd: Path,
    verified: str,
    title: str,
    *extra: str,
    base: str = "develop",
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(INTEGRATE_SCRIPT),
            "land",
            "--base",
            base,
            "--no-fetch",
            "--verified",
            verified,
            "--title",
            title,
            "--format",
            "json",
            *extra,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def _write_receipt(cwd: Path, payload: dict[str, Any]) -> Path:
    path = cwd / "build" / "quality" / "gate4_receipt.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def _load_integrate_module() -> Any:
    spec = importlib.util.spec_from_file_location(
        "integrate_branch_under_test", INTEGRATE_SCRIPT
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _install_hook(repo: Path, name: str, script: str) -> Path:
    raw = _git(repo, "rev-parse", "--git-path", f"hooks/{name}")
    hook = Path(raw)
    if not hook.is_absolute():
        hook = repo / hook
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(script, encoding="utf-8")
    hook.chmod(0o755)
    return hook


def test_mlq_hp_06_authorized_turn_holder_lands_and_updates_pass_over_and_pin(
    tmp_path: Path,
) -> None:
    """[MLQ-HP-06] Authorized turn holder lands cleanly, updates pass_over_count, prunes pin, and passes token."""
    main = _init_repo(tmp_path)
    base_sha = _git(main, "rev-parse", "develop")
    wt_a = _add_epic(main, "epic-a")
    wt_b = _add_epic(main, "epic-b")
    _commit(wt_a, "src/a.py", "a = 1\n", "Epic A work")
    sha_b = _commit(wt_b, "src/b.py", "b = 2\n", "Epic B work")

    assert (
        _lq(wt_b, "pin-base", "--epic", "epic-b", "--base", "develop").returncode == 0
    )
    assert _pin_file(main, "epic-b").is_file()

    assert (
        _lq(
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
        ).returncode
        == 0
    )
    assert (
        _lq(
            wt_b,
            "enqueue",
            "--epic",
            "epic-b",
            "--branch",
            "epic/epic-b",
            "--base",
            "develop",
            "--priority",
            "5",
            "--review-done-at",
            "2026-12-29T14:05:00Z",
        ).returncode
        == 0
    )
    assert _lq(wt_b, "claim", "--epic", "epic-b", "--base", "develop").returncode == 0
    assert (
        _lq(
            wt_b,
            "set-state",
            "--epic",
            "epic-b",
            "--state",
            "AWAITING_OWNER",
            "--base",
            "develop",
            "--verified-base-sha",
            base_sha,
            "--verified-head-sha",
            sha_b,
        ).returncode
        == 0
    )

    state_before = _read_state(main)
    expected_tok = state_before["branches"]["develop"]["active_turn"]["token"]
    assert isinstance(expected_tok, str) and expected_tok

    assert _lq(main, "install-hook", "--base", "develop").returncode == 0
    token_check_log = tmp_path / "hook_env.json"
    _install_hook(
        main,
        "pre-merge-commit.d3nexus-orig",
        (
            "#!/usr/bin/env python3\n"
            "import json, os, pathlib\n"
            f"state = json.loads(pathlib.Path({str(_state_file(main))!r}).read_text())\n"
            "act = state['branches']['develop']['active_turn']\n"
            "tok = os.environ.get('D3NEXUS_LANDING_TOKEN', '')\n"
            f"pathlib.Path({str(token_check_log)!r}).write_text(json.dumps({{\n"
            "    'state': act['state'],\n"
            "    'tok_match': tok == act['token'],\n"
            "    'has_tok': bool(tok),\n"
            "}))\n"
        ),
    )

    _write_receipt(
        wt_b,
        {
            "status": "PASS",
            "profile": "epic",
            "repository_sha": sha_b,
            "base_sha": base_sha,
            "base_mode": "branch",
            "base_moved_during_run": False,
            "landing_certified": True,
            "gate4_complete": True,
        },
    )

    proc = _land(wt_b, sha_b, "[EPIC_B] Land epic-b")
    assert proc.returncode == 0, proc.stderr
    assert expected_tok not in proc.stdout
    assert expected_tok not in proc.stderr
    assert _git(main, "rev-parse", "develop^2") == sha_b

    observed = json.loads(token_check_log.read_text(encoding="utf-8"))
    assert observed == {"state": "LANDING", "tok_match": True, "has_tok": True}

    state_after = _read_state(main)
    bstate = state_after["branches"]["develop"]
    assert bstate["active_turn"] is None
    assert not _pin_file(main, "epic-b").exists()
    assert [item["epic"] for item in bstate["queue"]] == ["epic-a"]
    assert bstate["queue"][0]["pass_over_count"] == 1
    assert any(
        ev["event"] == "LANDED" and ev["epic"] == "epic-b"
        for ev in state_after["history"]
    )
    assert expected_tok not in json.dumps(state_after)


def test_mlq_ec_05_empty_queue_single_epic_land_ephemeral_turn(
    tmp_path: Path,
) -> None:
    """[MLQ-EC-05] Empty-queue land succeeds with ephemeral turn, including non-epic/* and plumbing paths."""
    main = _init_repo(tmp_path)
    base_sha = _git(main, "rev-parse", "develop")
    solo = _add_epic(main, "solo", branch="feature/solo")
    sha_solo = _commit(solo, "src/solo.py", "solo = True\n", "Solo change")
    assert _lq(main, "install-hook", "--base", "develop").returncode == 0
    _write_receipt(
        solo,
        {
            "status": "PASS",
            "profile": "epic",
            "repository_sha": sha_solo,
            "base_sha": base_sha,
            "base_mode": "branch",
            "base_moved_during_run": False,
            "landing_certified": True,
            "gate4_complete": True,
        },
    )

    proc = _land(solo, sha_solo, "[SOLO] Land feature/solo")
    assert proc.returncode == 0, proc.stderr
    assert _git(main, "rev-parse", "develop^2") == sha_solo
    assert _read_state(main)["branches"]["develop"]["active_turn"] is None

    # Plumbing path (base not checked out) still runs cleanly with empty queue
    bare_wt = tmp_path / "plumbing"
    bare_wt.mkdir()
    _git(bare_wt, "init", "-q", "-b", "develop")
    _commit(bare_wt, "src/init.py", "x = 0\n", "Init")
    _git(bare_wt, "checkout", "-q", "-b", "feature/plumbing")
    sha_p = _commit(bare_wt, "src/p.py", "p = 1\n", "Plumbing change")
    proc_p = _land(bare_wt, sha_p, "[PLUMB] Land plumbing")
    assert proc_p.returncode == 0, proc_p.stderr
    assert _git(bare_wt, "rev-parse", "develop^2") == sha_p
    assert _read_state(bare_wt)["branches"]["develop"]["active_turn"] is None


def test_mlq_ar_04_refuse_out_of_turn_and_pinned_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[MLQ-AR-04] Refuse out-of-turn landings, pinned/uncertified/moved receipts, and unconfirmed break-turn."""
    main = _init_repo(tmp_path)
    base_sha = _git(main, "rev-parse", "develop")
    wt_1 = _add_epic(main, "epic-1")
    wt_2 = _add_epic(main, "epic-2")
    sha_1 = _commit(wt_1, "src/e1.py", "e1 = 1\n", "Epic 1")
    sha_2 = _commit(wt_2, "src/e2.py", "e2 = 2\n", "Epic 2")

    assert (
        _lq(
            wt_1,
            "enqueue",
            "--epic",
            "epic-1",
            "--branch",
            "epic/epic-1",
            "--base",
            "develop",
        ).returncode
        == 0
    )
    assert _lq(wt_1, "claim", "--epic", "epic-1", "--base", "develop").returncode == 0
    assert (
        _lq(
            wt_1,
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
            sha_1,
        ).returncode
        == 0
    )

    # 1. Out-of-turn epic-2 refused with exit 3 naming holder, state, since, TTL
    refused_turn = _land(wt_2, sha_2, "[EPIC_2] Out of turn")
    assert refused_turn.returncode == 3, refused_turn.stderr
    assert "epic-1" in refused_turn.stderr
    assert "AWAITING_OWNER" in refused_turn.stderr
    assert "since=" in refused_turn.stderr
    assert "remaining_ttl=" in refused_turn.stderr
    assert _git(main, "rev-parse", "develop") == base_sha

    # 2. --break-turn without --confirm-text is refused exit 3
    refused_break = _land(wt_2, sha_2, "[EPIC_2] Break", "--break-turn")
    assert refused_break.returncode == 3, refused_break.stderr
    assert "--confirm-text" in refused_break.stderr

    # 3. Holder epic-1 refused with pinned, landing_certified=False, base_moved_during_run=True, wrong base_sha
    bad_receipts = [
        {"base_mode": "pinned", "landing_certified": False, "base_sha": base_sha},
        {"base_mode": "branch", "landing_certified": False, "base_sha": base_sha},
        {
            "base_mode": "branch",
            "landing_certified": True,
            "base_moved_during_run": True,
            "base_sha": base_sha,
        },
        {
            "base_mode": "branch",
            "landing_certified": True,
            "base_moved_during_run": False,
            "base_sha": "0" * 40,
        },
    ]
    for bad in bad_receipts:
        _write_receipt(
            wt_1,
            {"status": "PASS", "repository_sha": sha_1, "gate4_complete": True, **bad},
        )
        res = _land(wt_1, sha_1, "[EPIC_1] Bad receipt")
        assert res.returncode == 3, f"expected 3 for {bad}: {res.stderr}"
        assert _git(main, "rev-parse", "develop") == base_sha
        assert _read_state(main)["branches"]["develop"]["active_turn"]["state"] == (
            "AWAITING_OWNER"
        )

    # 4. _has_valid_post_rebase_receipt refuses bad receipts and accepts legacy receipt
    ib = _load_integrate_module()
    monkeypatch.chdir(wt_1)
    for bad in (
        {"base_mode": "pinned", "landing_certified": False},
        {"base_mode": "branch", "landing_certified": False},
        {
            "base_mode": "branch",
            "landing_certified": True,
            "base_moved_during_run": True,
        },
    ):
        _write_receipt(
            wt_1,
            {"status": "PASS", "repository_sha": sha_1, "gate4_complete": True, **bad},
        )
        assert ib._has_valid_post_rebase_receipt(base_sha, sha_1) is False

    _write_receipt(
        wt_1,
        {"status": "PASS", "repository_sha": sha_1, "gate4_complete": True},
    )
    assert ib._has_valid_post_rebase_receipt(base_sha, sha_1) is True

    # 5. Plumbing path (base not checked out) still enforces turn ownership
    _git(main, "checkout", "-q", "--detach", base_sha)
    refused_plumbing = _land(wt_2, sha_2, "[EPIC_2] Plumbing out of turn")
    assert refused_plumbing.returncode == 3, refused_plumbing.stderr
    assert "epic-1" in refused_plumbing.stderr
    _git(main, "checkout", "-q", "develop")

    # 6. Explicit --break-turn --confirm-text succeeds and logs auditable override entry in history
    override_text = "owner emergency hotfix approval"
    ok_break = _land(
        wt_2,
        sha_2,
        "[EPIC_2] Emergency land",
        "--break-turn",
        "--confirm-text",
        override_text,
    )
    assert ok_break.returncode == 0, ok_break.stderr
    assert _git(main, "rev-parse", "develop^2") == sha_2
    state_after = _read_state(main)
    assert any(
        ev["event"] == "BREAK_TURN"
        and ev["epic"] == "epic-2"
        and "epic-1" in ev["detail"]
        and override_text in ev["detail"]
        for ev in state_after["history"]
    )
    bstate = state_after["branches"]["develop"]
    assert bstate["active_turn"] is None
    assert any(item["epic"] == "epic-1" for item in bstate["parked"])


def test_empty_active_turn_with_waiting_queue_and_slug_matching(
    tmp_path: Path,
) -> None:
    """Empty active_turn with waiting queue prompts claim; underscore/hyphen slugs and --epic match."""
    main = _init_repo(tmp_path)
    base_sha = _git(main, "rev-parse", "develop")
    wt_a = _add_epic(main, "my-epic", branch="epic/my_epic")
    wt_b = _add_epic(main, "other")
    sha_a = _commit(wt_a, "src/a.py", "a = 1\n", "A")
    sha_b = _commit(wt_b, "src/b.py", "b = 2\n", "B")

    assert (
        _lq(
            wt_a,
            "enqueue",
            "--epic",
            "my-epic",
            "--branch",
            "epic/my-epic",
            "--base",
            "develop",
        ).returncode
        == 0
    )
    res_unclaimed = _land(wt_b, sha_b, "[OTHER] Unclaimed")
    assert res_unclaimed.returncode == 3, res_unclaimed.stderr
    assert "d3nexus landing-queue claim" in res_unclaimed.stderr

    assert _lq(wt_a, "claim", "--epic", "my-epic", "--base", "develop").returncode == 0
    assert (
        _lq(
            wt_a,
            "set-state",
            "--epic",
            "my-epic",
            "--state",
            "AWAITING_OWNER",
            "--base",
            "develop",
            "--verified-base-sha",
            base_sha,
            "--verified-head-sha",
            sha_a,
        ).returncode
        == 0
    )
    # Explicit wrong --epic is refused even when on matching branch
    res_wrong_epic = _land(wt_a, sha_a, "[MY_EPIC] Wrong epic", "--epic", "other")
    assert res_wrong_epic.returncode == 3, res_wrong_epic.stderr
    assert "my-epic" in res_wrong_epic.stderr

    # Underscore branch epic/my_epic matches hyphen active_turn.epic my-epic
    _write_receipt(
        wt_a,
        {"status": "PASS", "repository_sha": sha_a, "gate4_complete": True},
    )
    res_ok = _land(wt_a, sha_a, "[MY_EPIC] Land legacy receipt")
    assert res_ok.returncode == 0, res_ok.stderr
    assert _git(main, "rev-parse", "develop^2") == sha_a
    assert _read_state(main)["branches"]["develop"]["active_turn"] is None


def test_mlq_fr_04_rollback_landing_state_on_hook_failure(tmp_path: Path) -> None:
    """[MLQ-FR-04] Rejecting pre-merge-commit hook rolls active_turn back from LANDING to AWAITING_OWNER."""
    main = _init_repo(tmp_path)
    base_sha = _git(main, "rev-parse", "develop")
    wt_1 = _add_epic(main, "epic-1")
    sha_1 = _commit(wt_1, "src/e1.py", "e1 = 1\n", "Epic 1")

    assert (
        _lq(
            wt_1,
            "enqueue",
            "--epic",
            "epic-1",
            "--branch",
            "epic/epic-1",
            "--base",
            "develop",
        ).returncode
        == 0
    )
    assert _lq(wt_1, "claim", "--epic", "epic-1", "--base", "develop").returncode == 0
    assert (
        _lq(
            wt_1,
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
            sha_1,
        ).returncode
        == 0
    )
    orig_tok = _read_state(main)["branches"]["develop"]["active_turn"]["token"]
    hook_state = tmp_path / "during_merge.json"
    _install_hook(
        main,
        "pre-merge-commit",
        (
            "#!/usr/bin/env python3\n"
            "import json, os, pathlib, sys\n"
            f"state = json.loads(pathlib.Path({str(_state_file(main))!r}).read_text())\n"
            "act = state['branches']['develop']['active_turn']\n"
            f"pathlib.Path({str(hook_state)!r}).write_text(json.dumps({{\n"
            "    'state': act['state'],\n"
            "    'tok_match': os.environ.get('D3NEXUS_LANDING_TOKEN', '') == act['token'],\n"
            "}))\n"
            "sys.stderr.write('hook rejected merge\\n')\n"
            "sys.exit(1)\n"
        ),
    )

    proc = _land(wt_1, sha_1, "[EPIC_1] Hook fails")
    assert proc.returncode == 1
    assert "hook rejected merge" in proc.stderr
    assert orig_tok not in proc.stdout
    assert orig_tok not in proc.stderr
    assert _git(main, "rev-parse", "develop") == base_sha

    during = json.loads(hook_state.read_text(encoding="utf-8"))
    assert during == {"state": "LANDING", "tok_match": True}

    after = _read_state(main)["branches"]["develop"]["active_turn"]
    assert after is not None
    assert after["epic"] == "epic-1"
    assert after["state"] == "AWAITING_OWNER"
    assert after["token"] == orig_tok
    assert os.environ.get("D3NEXUS_LANDING_TOKEN") is None


def test_ephemeral_hook_failure_and_break_turn_failure_restore_state(
    tmp_path: Path,
) -> None:
    """Failed ephemeral merge clears active_turn; failed --break-turn restores displaced turn."""
    main = _init_repo(tmp_path)
    base_sha = _git(main, "rev-parse", "develop")
    wt_1 = _add_epic(main, "epic-1")
    wt_2 = _add_epic(main, "epic-2")
    sha_1 = _commit(wt_1, "src/e1.py", "e1 = 1\n", "Epic 1")
    sha_2 = _commit(wt_2, "src/e2.py", "e2 = 2\n", "Epic 2")
    _install_hook(main, "pre-merge-commit", "#!/bin/sh\nexit 1\n")

    # 1. Empty-queue ephemeral failure clears active_turn
    res_eph = _land(wt_1, sha_1, "[EPIC_1] Ephemeral fails")
    assert res_eph.returncode == 1
    assert _read_state(main)["branches"]["develop"]["active_turn"] is None

    # 2. Failed --break-turn restores epic-1's original turn
    assert (
        _lq(
            wt_1,
            "enqueue",
            "--epic",
            "epic-1",
            "--branch",
            "epic/epic-1",
            "--base",
            "develop",
        ).returncode
        == 0
    )
    assert _lq(wt_1, "claim", "--epic", "epic-1", "--base", "develop").returncode == 0
    assert (
        _lq(
            wt_1,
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
            sha_1,
        ).returncode
        == 0
    )
    orig_turn = _read_state(main)["branches"]["develop"]["active_turn"]

    res_brk = _land(
        wt_2,
        sha_2,
        "[EPIC_2] Break fails",
        "--break-turn",
        "--confirm-text",
        "emergency attempt",
    )
    assert res_brk.returncode == 1
    restored = _read_state(main)["branches"]["develop"]["active_turn"]
    assert restored == orig_turn
    assert _git(main, "rev-parse", "develop") == base_sha

    # Ensure token was not leaked in git() extra_env helper check (synthetic token)
    ib = _load_integrate_module()
    fake_tok = f"tok_{secrets.token_hex(8)}"
    env_out = ib.git(
        "version",
        extra_env={"D3NEXUS_LANDING_TOKEN": fake_tok},
    )
    assert env_out.returncode == 0
    assert "D3NEXUS_LANDING_TOKEN" not in os.environ


def test_postcondition_rollback_and_store_base_gate_env_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """check_landed rollback reverts LANDING to AWAITING_OWNER; store_base_gate never receives landing token."""
    main = _init_repo(tmp_path)
    base_sha = _git(main, "rev-parse", "develop")
    wt_1 = _add_epic(main, "epic-1")
    sha_1 = _commit(wt_1, "src/e1.py", "e1 = 1\n", "Epic 1")

    assert (
        _lq(
            wt_1,
            "enqueue",
            "--epic",
            "epic-1",
            "--branch",
            "epic/epic-1",
            "--base",
            "develop",
        ).returncode
        == 0
    )
    assert _lq(wt_1, "claim", "--epic", "epic-1", "--base", "develop").returncode == 0
    assert (
        _lq(
            wt_1,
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
            sha_1,
        ).returncode
        == 0
    )
    orig_tok = _read_state(main)["branches"]["develop"]["active_turn"]["token"]

    post_hook = _install_hook(
        main,
        "post-merge",
        "#!/bin/sh\necho extra > extra.txt && git add extra.txt && git commit -q -m 'Hook commit'\n",
    )
    rolled = _land(wt_1, sha_1, "[EPIC_1] Postcondition fails")
    assert rolled.returncode == 4, rolled.stderr
    assert "rolled back" in rolled.stderr
    assert _git(main, "rev-parse", "develop") == base_sha
    after_rb = _read_state(main)["branches"]["develop"]["active_turn"]
    assert after_rb is not None
    assert after_rb["state"] == "AWAITING_OWNER"
    assert after_rb["token"] == orig_tok

    # Verify store_base_gate subprocess env never contains D3NEXUS_LANDING_TOKEN
    post_hook.unlink()
    env_dump = tmp_path / "base_gate_env.json"
    fake_bg = tmp_path / "fake_base_gate.py"
    fake_bg.write_text(
        "import json, os, pathlib\n"
        f"pathlib.Path({str(env_dump)!r}).write_text(json.dumps({{'has_tok': 'D3NEXUS_LANDING_TOKEN' in os.environ}}))\n"
        "print('base-gate: stored')\n",
        encoding="utf-8",
    )
    ib = _load_integrate_module()
    monkeypatch.setattr(ib, "BASE_GATE_SCRIPT", fake_bg)
    monkeypatch.chdir(wt_1)
    args = ib.build_parser().parse_args(
        [
            "land",
            "--base",
            "develop",
            "--no-fetch",
            "--verified",
            sha_1,
            "--title",
            "[EPIC_1] Land ok",
            "--format",
            "json",
        ]
    )
    code, _report = ib.cmd_land(args)
    assert code == 0
    assert json.loads(env_dump.read_text(encoding="utf-8")) == {"has_tok": False}
    assert "D3NEXUS_LANDING_TOKEN" not in os.environ
    assert _read_state(main)["branches"]["develop"]["active_turn"] is None


def test_acquire_landing_lease_refuses_stale_old_base(tmp_path: Path) -> None:
    """Stale old_base is refused (exit 3) under queue.lock without mutating base or state.json."""
    main = _init_repo(tmp_path)
    base_sha = _git(main, "rev-parse", "develop")
    wt_1 = _add_epic(main, "epic-1")
    sha_1 = _commit(wt_1, "src/e1.py", "e1 = 1\n", "Epic 1")

    assert (
        _lq(
            wt_1,
            "enqueue",
            "--epic",
            "epic-1",
            "--branch",
            "epic/epic-1",
            "--base",
            "develop",
        ).returncode
        == 0
    )
    assert _lq(wt_1, "claim", "--epic", "epic-1", "--base", "develop").returncode == 0
    assert (
        _lq(
            wt_1,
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
            sha_1,
        ).returncode
        == 0
    )

    moved_base = _commit(main, "src/other.py", "other = 1\n", "Advance develop")
    assert moved_base != base_sha
    state_before = _state_file(main).read_text(encoding="utf-8")

    ib = _load_integrate_module()
    with pytest.raises(ib.Refusal) as exc_info:
        ib._acquire_landing_lease(
            wt_1,
            "develop",
            "epic/epic-1",
            "epic-1",
            False,
            False,
            "",
            base_sha,
            sha_1,
        )

    assert exc_info.value.code == ib.EXIT_PRECONDITION == 3
    assert base_sha[:12] in str(exc_info.value)
    assert moved_base[:12] in str(exc_info.value)
    assert _git(main, "rev-parse", "develop") == moved_base
    assert _state_file(main).read_text(encoding="utf-8") == state_before
    assert (
        _read_state(main)["branches"]["develop"]["active_turn"]["state"]
        == "AWAITING_OWNER"
    )


def test_post_merge_token_mismatch_applies_landed_side_effects_and_refreshes_heartbeat(
    tmp_path: Path,
) -> None:
    main = _init_repo(tmp_path)
    base_sha = _git(main, "rev-parse", "develop")
    wt_a = _add_epic(main, "epic-a")
    wt_1 = _add_epic(main, "epic-1")
    _commit(wt_a, "src/a.py", "a = 1\n", "Epic A")
    sha_1 = _commit(wt_1, "src/e1.py", "e1 = 1\n", "Epic 1")

    assert (
        _lq(wt_1, "pin-base", "--epic", "epic-1", "--base", "develop").returncode == 0
    )
    assert (
        _lq(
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
        ).returncode
        == 0
    )
    assert (
        _lq(
            wt_1,
            "enqueue",
            "--epic",
            "epic-1",
            "--branch",
            "epic/epic-1",
            "--base",
            "develop",
            "--priority",
            "5",
            "--review-done-at",
            "2026-12-29T14:05:00Z",
        ).returncode
        == 0
    )
    assert _lq(wt_1, "claim", "--epic", "epic-1", "--base", "develop").returncode == 0
    assert (
        _lq(
            wt_1,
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
            sha_1,
        ).returncode
        == 0
    )
    from datetime import datetime, timedelta, timezone

    stale_hb = (
        (datetime.now(timezone.utc) - timedelta(minutes=10))
        .isoformat()
        .replace("+00:00", "Z")
    )
    st = _read_state(main)
    act = st["branches"]["develop"]["active_turn"]
    act["heartbeat_at"] = stale_hb
    tok = act["token"]
    _state_file(main).write_text(json.dumps(st, indent=2), encoding="utf-8")

    ib = _load_integrate_module()
    probe_lease = ib._LandingTurnLease(
        common_dir=_common_dir(main),
        base="develop",
        epic="epic-1",
        branch="epic/epic-1",
        token=tok,
        ephemeral=False,
        override_applied=False,
        previous_turn=None,
        landed_entry={},
    )
    ib._refresh_landing_heartbeat(probe_lease)
    assert (
        _read_state(main)["branches"]["develop"]["active_turn"]["heartbeat_at"]
        != stale_hb
    )
    # Reset heartbeat back to stale_hb (< 55m TTL) to verify cmd_land refreshes it before merge.
    st = _read_state(main)
    st["branches"]["develop"]["active_turn"]["heartbeat_at"] = stale_hb
    _state_file(main).write_text(json.dumps(st, indent=2), encoding="utf-8")

    observed_hb = tmp_path / "observed_hb.json"
    _install_hook(
        main,
        "post-merge",
        (
            "#!/usr/bin/env python3\n"
            "import json, pathlib\n"
            f"sp = pathlib.Path({str(_state_file(main))!r})\n"
            "data = json.loads(sp.read_text(encoding='utf-8'))\n"
            "bs = data['branches']['develop']\n"
            "act = bs['active_turn']\n"
            f"pathlib.Path({str(observed_hb)!r}).write_text(json.dumps({{'hb': act['heartbeat_at']}}), encoding='utf-8')\n"
            "act['state'] = 'PARKED_READY'\n"
            "act['token'] = 'expired'\n"
            "bs['parked'].append(act)\n"
            "bs['active_turn'] = None\n"
            "sp.write_text(json.dumps(data, indent=2), encoding='utf-8')\n"
        ),
    )

    _write_receipt(
        wt_1,
        {
            "status": "PASS",
            "profile": "epic",
            "repository_sha": sha_1,
            "base_sha": base_sha,
            "base_mode": "branch",
            "base_moved_during_run": False,
            "landing_certified": True,
            "gate4_complete": True,
        },
    )

    proc = _land(wt_1, sha_1, "[EPIC_1] Land with mid-merge park")
    assert proc.returncode == 0, proc.stderr
    assert "warning:" in proc.stderr
    assert "epic-1" in proc.stderr
    assert json.loads(observed_hb.read_text(encoding="utf-8"))["hb"] != stale_hb

    after = _read_state(main)
    bstate = after["branches"]["develop"]
    assert bstate["active_turn"] is None
    assert bstate["parked"] == []
    assert bstate["queue"][0]["pass_over_count"] == 1
    assert not _pin_file(main, "epic-1").exists()
    assert any(
        ev["event"] == "LANDED" and ev["epic"] == "epic-1" for ev in after["history"]
    )


def test_post_merge_token_mismatch_skips_duplicate_landed_side_effects(
    tmp_path: Path,
) -> None:
    """Concurrent LANDING-TTL ancestry landing prevents duplicate LANDED and pass_over_count bump."""
    main = _init_repo(tmp_path)
    base_sha = _git(main, "rev-parse", "develop")
    wt_a = _add_epic(main, "epic-a")
    wt_1 = _add_epic(main, "epic-1")
    _commit(wt_a, "src/a.py", "a = 1\n", "Epic A")
    sha_1 = _commit(wt_1, "src/e1.py", "e1 = 1\n", "Epic 1")

    assert (
        _lq(wt_1, "pin-base", "--epic", "epic-1", "--base", "develop").returncode == 0
    )
    assert (
        _lq(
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
        ).returncode
        == 0
    )
    assert (
        _lq(
            wt_1,
            "enqueue",
            "--epic",
            "epic-1",
            "--branch",
            "epic/epic-1",
            "--base",
            "develop",
            "--priority",
            "5",
            "--review-done-at",
            "2026-12-29T14:05:00Z",
        ).returncode
        == 0
    )
    assert _lq(wt_1, "claim", "--epic", "epic-1", "--base", "develop").returncode == 0
    assert (
        _lq(
            wt_1,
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
            sha_1,
        ).returncode
        == 0
    )

    state_snapshot = tmp_path / "state_after_ttl.json"
    _install_hook(
        main,
        "post-merge",
        (
            "#!/usr/bin/env python3\n"
            "from datetime import timedelta\n"
            "import pathlib, sys\n"
            f"sys.path.insert(0, {str(REPO_ROOT / 'scripts')!r})\n"
            "import landing_queue\n"
            f"repo_root = pathlib.Path({str(main)!r})\n"
            f"common_dir = pathlib.Path({str(_common_dir(main))!r})\n"
            "now = landing_queue._utc_now() + timedelta(seconds=landing_queue.LANDING_TTL_SECONDS + 60)\n"
            "with landing_queue.queue_lock(common_dir):\n"
            "    state = landing_queue.load_state(common_dir)\n"
            "    changed = landing_queue.evaluate_lazy_ttls(\n"
            "        state, repo_root, 'develop', now=now, common_dir=common_dir\n"
            "    )\n"
            "    assert changed, 'expected LANDING TTL to record LANDED'\n"
            "    landing_queue.save_state(common_dir, state)\n"
            f"pathlib.Path({str(state_snapshot)!r}).write_text(\n"
            f"    pathlib.Path({str(_state_file(main))!r}).read_text(encoding='utf-8'),\n"
            "    encoding='utf-8',\n"
            ")\n"
        ),
    )

    _write_receipt(
        wt_1,
        {
            "status": "PASS",
            "profile": "epic",
            "repository_sha": sha_1,
            "base_sha": base_sha,
            "base_mode": "branch",
            "base_moved_during_run": False,
            "landing_certified": True,
            "gate4_complete": True,
        },
    )

    proc = _land(wt_1, sha_1, "[EPIC_1] Land with concurrent TTL landing")
    assert proc.returncode == 0, proc.stderr
    assert "warning:" in proc.stderr
    assert "epic-1" in proc.stderr
    assert _state_file(main).read_text(encoding="utf-8") == state_snapshot.read_text(
        encoding="utf-8"
    )

    after = _read_state(main)
    bstate = after["branches"]["develop"]
    assert bstate["active_turn"] is None
    assert bstate["parked"] == []
    assert [item["epic"] for item in bstate["queue"]] == ["epic-a"]
    assert bstate["queue"][0]["pass_over_count"] == 1
    assert not _pin_file(main, "epic-1").exists()
    landed_events = [
        ev
        for ev in after["history"]
        if ev["event"] == "LANDED" and ev["epic"] == "epic-1"
    ]
    assert len(landed_events) == 1
