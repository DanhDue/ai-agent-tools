from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
import urllib.error
import urllib.request

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"))

import tasks_server


def _get_json(url: str) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def _post_json(url: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def test_agy_pool_discover_add_seed_quota_and_remove_lifecycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    homes = tmp_path / "antigravity_homes"
    (homes / "alpha" / ".gemini").mkdir(parents=True)
    (homes / "beta" / ".gemini").mkdir(parents=True)
    (homes / "sym_bad").symlink_to(homes / "alpha")
    d3 = tmp_path / ".d3nexus"
    d3.mkdir(parents=True)
    ws = tmp_path / "ws"
    ws.mkdir()

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("REAL_HOME", str(tmp_path))
    monkeypatch.setattr(
        tasks_server,
        "_load_cached_quota_profiles_map",
        lambda *_args, **_kwargs: {
            "alpha": {
                "tier": "PRO",
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.77, "resetTime": "2026-11-30T17:00:00Z"},
                "geminiWeekly": {"fraction": 0.55, "resetTime": "2026-12-06T12:00:00Z"},
            }
        },
    )

    srv = tasks_server.TasksServer(
        port=0,
        workspace_root=ws,
        pid_file=tmp_path / "srv.pid",
        agy_pool_real_home=tmp_path,
    )
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        code, disc = _get_json(f"{base}/api/agy-pool/discover")
        assert code == 200
        assert disc["status"] == "ok"
        assert disc["available"] == ["alpha", "beta"]
        alpha_meta = next(p for p in disc["profiles"] if p["profile"] == "alpha")
        assert alpha_meta["in_pool"] is False
        assert alpha_meta["has_quota_cache"] is True
        assert alpha_meta["tier"] == "PRO"

        add_code, added = _post_json(
            f"{base}/api/agy-pool/add",
            {"profile": "alpha", "priority": 2, "max_concurrent": 3},
        )
        assert add_code == 200
        assert added["status"] == "ok"
        assert [e["profile"] for e in added["pool"]] == ["alpha"]
        assert added["pool"][0]["priority"] == 2
        assert added["pool"][0]["max_concurrent"] == 3

        # Cached quota from Check Quota must be seeded into leases file immediately
        leases = json.loads(
            (d3 / "agy_profile_leases.json").read_text(encoding="utf-8")
        )
        assert leases["profiles"]["alpha"]["quota"]["gemini5h"][
            "fraction"
        ] == pytest.approx(0.77)

        # Discover now marks alpha as in_pool and leaves only beta available
        code2, disc2 = _get_json(f"{base}/api/agy-pool/discover")
        assert code2 == 200
        assert disc2["available"] == ["beta"]

        # Duplicate add returns 409
        dup_code, dup_err = _post_json(f"{base}/api/agy-pool/add", {"profile": "alpha"})
        assert dup_code == 409
        assert "already in the pool" in dup_err["error"].lower()

        # Remove idle alpha succeeds
        rem_code, rem = _post_json(f"{base}/api/agy-pool/remove", {"profile": "alpha"})
        assert rem_code == 200
        assert rem["status"] == "ok"
        assert rem["pool"] == []
    finally:
        srv.shutdown()
        srv.server_close()


def test_agy_pool_add_and_remove_error_boundaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    homes = tmp_path / "antigravity_homes"
    (homes / "alpha" / ".gemini").mkdir(parents=True)
    (homes / "busy_prof" / ".gemini").mkdir(parents=True)
    (homes / "sym_link").symlink_to(homes / "alpha")
    d3 = tmp_path / ".d3nexus"
    d3.mkdir(parents=True)
    (d3 / "agy_profiles.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pool": [{"profile": "busy_prof", "priority": 1, "max_concurrent": 2}],
            }
        ),
        encoding="utf-8",
    )
    import socket

    (d3 / "agy_profile_leases.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "profiles": {
                    "busy_prof": {
                        "leases": [
                            {
                                "lease_id": "lease-1",
                                "owner_id": "runner-1",
                                "pid": os.getpid(),
                                "host": socket.gethostname(),
                                "role": "runner",
                                "epic": "demo_epic",
                                "task": "task_01",
                                "slot": 1,
                                "acquired_at": "2026-11-30T11:00:00Z",
                                "heartbeat_at": "2099-01-01T00:00:00Z",
                            }
                        ]
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("REAL_HOME", str(tmp_path))

    srv = tasks_server.TasksServer(
        port=0,
        workspace_root=ws,
        pid_file=tmp_path / "srv.pid",
        agy_pool_real_home=tmp_path,
    )
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        # Symlinked profile rejected with 400
        sym_code, _ = _post_json(f"{base}/api/agy-pool/add", {"profile": "sym_link"})
        assert sym_code == 400

        # Non-existent directory rejected with 400
        miss_code, _ = _post_json(f"{base}/api/agy-pool/add", {"profile": "ghost"})
        assert miss_code == 400

        # Invalid priority rejected with 400
        bad_prio, _ = _post_json(
            f"{base}/api/agy-pool/add", {"profile": "alpha", "priority": 0}
        )
        assert bad_prio == 400

        # Remove profile not in pool returns 404
        not_found, _ = _post_json(f"{base}/api/agy-pool/remove", {"profile": "alpha"})
        assert not_found == 404

        # Remove profile with missing field returns 400
        bad_req, _ = _post_json(f"{base}/api/agy-pool/remove", {})
        assert bad_req == 400

        # Remove profile holding live lease returns 409 and preserves pool entry
        conflict, err_body = _post_json(
            f"{base}/api/agy-pool/remove", {"profile": "busy_prof"}
        )
        assert conflict == 409
        assert "live lease" in err_body["error"].lower()
        pool_cfg = json.loads((d3 / "agy_profiles.json").read_text(encoding="utf-8"))
        assert [p["profile"] for p in pool_cfg["pool"]] == ["busy_prof"]
    finally:
        srv.shutdown()
        srv.server_close()
