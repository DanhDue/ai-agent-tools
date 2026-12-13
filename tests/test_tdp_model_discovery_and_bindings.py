from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import urllib.error
import urllib.request

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "skills" / "check-tasks" / "resources" / "scripts"))

import model_discovery
import persona_config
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


@pytest.mark.parametrize(
    ("raw_name", "expected_id"),
    [
        ("Claude Opus 4.6", "claude-opus-4-6"),
        ("Claude Sonnet 4.6", "claude-sonnet-4-6"),
        ("Claude Haiku 4.5", "claude-haiku-4-5"),
        ("Claude Opus 5.5", "claude-opus-5-5"),
        ("Claude Sonnet 5.5", "claude-sonnet-5-5"),
        ("Claude Opus 6.0", "claude-opus-6-0"),
        ("claude sonnet 10.2", "claude-sonnet-10-2"),
        ("opus", "opus"),
        ("claude-sonnet-4-6", "claude-sonnet-4-6"),
        ("Claude Fable 5.2", "claude-fable-5-2"),
        # Bare family names from per-model usage limits are `claude --model` aliases
        ("Fable", "fable"),
        ("Opus", "opus"),
    ],
)
def test_normalize_claude_model_name_dynamic_regex(
    raw_name: str, expected_id: str
) -> None:
    assert model_discovery.normalize_claude_model_name(raw_name) == expected_id


def test_discover_available_models_scans_only_chosen_agy_profile_plus_claude_codex(
    tmp_path: Path,
) -> None:
    homes = tmp_path / "antigravity_homes"
    (homes / "danhdue" / ".gemini").mkdir(parents=True)
    (homes / "mau" / ".gemini").mkdir(parents=True)
    codex_dir = tmp_path / ".codex"
    codex_dir.mkdir(parents=True)
    (codex_dir / "models_cache.json").write_text(
        json.dumps(
            {
                "models": [
                    {
                        "slug": "gpt-6.2-sol",
                        "visibility": "list",
                        "supported_reasoning_levels": [
                            {"effort": "low"},
                            {"effort": "medium"},
                            {"effort": "high"},
                            {"effort": "xhigh"},
                        ],
                    },
                    {
                        "slug": "gpt-hidden",
                        "visibility": "hide",
                        "supported_reasoning_levels": [{"effort": "high"}],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    scanned_profiles: list[str] = []

    def fake_agy_scanner(profile: str) -> list[str]:
        scanned_profiles.append(profile)
        if profile == "danhdue":
            return [
                "gemini-4-carbon-low",
                "gemini-4-carbon-medium",
                "gemini-4-carbon-high",
                "gemini-pro-orchestrator-neon",
                "claude-sonnet-4-6",
            ]
        return ["gemini-4-hydrogen-high"]

    res = model_discovery.discover_available_models(
        repo,
        agy_profile="danhdue",
        live_scan=True,
        real_home=tmp_path,
        agy_scanner=fake_agy_scanner,
        claude_scanner=lambda: ["Claude Opus 5.5", "Claude Sonnet 4.6"],
        codex_scanner=list,
    )
    assert scanned_profiles == ["danhdue"]
    assert res["agy_profile"] == "danhdue"
    assert res["agy_profiles_available"] == ["danhdue", "mau"]

    agy_by_id = {m["id"]: m for m in res["models_by_cli"]["agy"]}
    assert "gemini-4-carbon-{effort}" in agy_by_id
    assert agy_by_id["gemini-4-carbon-{effort}"]["efforts"] == ["low", "medium", "high"]
    assert "gemini-pro-orchestrator-neon" in agy_by_id
    assert agy_by_id["gemini-pro-orchestrator-neon"]["efforts"] == ["none"]

    codex_by_id = {m["id"]: m for m in res["models_by_cli"]["codex"]}
    assert "gpt-6.2-sol" in codex_by_id
    assert codex_by_id["gpt-6.2-sol"]["efforts"] == ["low", "medium", "high", "xhigh"]
    assert "gpt-hidden" not in codex_by_id

    claude_ids = {m["id"] for m in res["models_by_cli"]["claude"]}
    assert {"claude-opus-5-5", "claude-sonnet-4-6", "opus", "sonnet"}.issubset(
        claude_ids
    )

    # Cached fast read must reuse preference ("danhdue") without invoking live scanner
    cached_res = model_discovery.discover_available_models(
        repo,
        live_scan=False,
        real_home=tmp_path,
        cached_profiles={
            "danhdue": {
                "status": "ACTIVE",
                "availableModels": ["gemini-4-carbon-medium", "gemini-4-carbon-high"],
            },
            "mau": {
                "status": "ACTIVE",
                "availableModels": ["gemini-4-hydrogen-high"],
            },
        },
        agy_scanner=lambda _p: pytest.fail(
            "cached read must not invoke live agy_scanner"
        ),
    )
    assert cached_res["agy_profile"] == "danhdue"
    assert "gemini-4-carbon-{effort}" in {
        m["id"] for m in cached_res["models_by_cli"]["agy"]
    }


def test_discover_claude_efforts_follow_model_support(tmp_path: Path) -> None:
    (tmp_path / "antigravity_homes" / "peter" / ".gemini").mkdir(parents=True)
    repo = tmp_path / "repo"
    repo.mkdir()

    res = model_discovery.discover_available_models(
        repo,
        agy_profile="peter",
        live_scan=True,
        real_home=tmp_path,
        cached_profiles={},
        agy_scanner=lambda _p: [],
        claude_scanner=lambda: [
            "Claude Opus 5.5",
            "Claude Sonnet 4.6",
            "Claude Haiku 4.5",
        ],
        codex_scanner=list,
    )

    claude = {m["id"]: m["efforts"] for m in res["models_by_cli"]["claude"]}
    all_levels = ["low", "medium", "high", "xhigh", "max"]
    assert claude["claude-opus-5-5"] == all_levels
    # Catalogue aliases resolve to the current models, so they offer every level too
    assert claude["opus"] == all_levels
    assert claude["sonnet"] == all_levels
    assert claude["claude-sonnet-4-6"] == ["low", "medium", "high", "max"]
    assert claude["claude-haiku-4-5"] == ["none"]


def test_discover_available_models_falls_back_gracefully_on_scanner_errors(
    tmp_path: Path,
) -> None:
    homes = tmp_path / "antigravity_homes"
    (homes / "peter" / ".gemini").mkdir(parents=True)
    repo = tmp_path / "repo"
    repo.mkdir()

    def boom_agy(_profile: str) -> list[str]:
        raise TimeoutError("agy models timed out")

    def boom_claude() -> list[str]:
        raise RuntimeError("claude offline")

    def boom_codex() -> list[str]:
        raise RuntimeError("codex offline")

    res = model_discovery.discover_available_models(
        repo,
        agy_profile="peter",
        live_scan=True,
        real_home=tmp_path,
        agy_scanner=boom_agy,
        claude_scanner=boom_claude,
        codex_scanner=boom_codex,
    )
    assert res["cli_status"]["agy"]["status"] == "fallback"
    assert res["cli_status"]["claude"]["status"] == "fallback"
    assert res["cli_status"]["codex"]["status"] == "fallback"
    # Personas default catalogue remains available
    assert "gemini-4-hydrogen-{effort}" in {
        m["id"] for m in res["models_by_cli"]["agy"]
    }
    assert "opus" in {m["id"] for m in res["models_by_cli"]["claude"]}
    assert "gpt-6.1-sol" in {m["id"] for m in res["models_by_cli"]["codex"]}


def test_update_persona_binding_reuses_alias_auto_registers_and_warns_on_project_mask(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()

    # 1. Auto-register uncatalogued Codex model
    res = model_discovery.update_persona_binding(
        repo,
        persona="programmer",
        cli="codex",
        model_id="gpt-6.2-sol",
        efforts=["low", "medium", "high", "xhigh"],
        effort="high",
        scope="global",
        real_home=tmp_path,
    )
    assert res["status"] == "ok"
    resolved = persona_config.resolve_all_personas(repo, real_home=tmp_path)
    assert resolved["programmer"].cli == "codex"
    assert resolved["programmer"].model_id == "gpt-6.2-sol"
    assert resolved["programmer"].effort == "high"
    # Existing default fallback_model on programmer is preserved
    assert resolved["programmer"].fallback_alias == "claude-sonnet"

    # 2. Auto-register uncatalogued Agy {effort} template model
    res2 = model_discovery.update_persona_binding(
        repo,
        persona="ai_architect_reviewer",
        cli="agy",
        model_id="gemini-4-carbon-{effort}",
        efforts=["low", "medium", "high"],
        effort="medium",
        scope="global",
        real_home=tmp_path,
    )
    assert res2["status"] == "ok"
    resolved2 = persona_config.resolve_all_personas(repo, real_home=tmp_path)
    assert resolved2["ai_architect_reviewer"].model_id == "gemini-4-carbon-medium"
    assert resolved2["ai_architect_reviewer"].quota_pool == "gemini5h"

    # 3. Project override masks subsequent global write with clear warning
    res_proj = model_discovery.update_persona_binding(
        repo,
        persona="orchestrator",
        cli="claude",
        model_id="opus",
        effort="high",
        scope="project",
        real_home=tmp_path,
    )
    assert res_proj["status"] == "ok"
    res_masked = model_discovery.update_persona_binding(
        repo,
        persona="orchestrator",
        cli="agy",
        model_id="gemini-4-hydrogen-{effort}",
        effort="xhigh",
        scope="global",
        real_home=tmp_path,
    )
    assert res_masked["status"] == "ok"
    assert res_masked.get("warning")
    assert "project" in res_masked["warning"].lower()


def test_update_persona_binding_accepts_model_id_offered_by_two_clis(
    tmp_path: Path,
) -> None:
    # agy profiles list the literal `claude-sonnet-4-6`, which is also a `claude --model` id.
    repo = tmp_path / "repo"
    repo.mkdir()
    for persona, cli in (("programmer", "claude"), ("orchestrator", "agy")):
        res = model_discovery.update_persona_binding(
            repo,
            persona=persona,
            cli=cli,
            model_id="claude-sonnet-4-6",
            effort="none" if cli == "agy" else "high",
            scope="global",
            real_home=tmp_path,
        )
        assert res["status"] == "ok"

    resolved = persona_config.resolve_all_personas(repo, real_home=tmp_path)
    assert (resolved["programmer"].cli, resolved["programmer"].model_id) == (
        "claude",
        "claude-sonnet-4-6",
    )
    assert (resolved["orchestrator"].cli, resolved["orchestrator"].model_id) == (
        "agy",
        "claude-sonnet-4-6",
    )


def test_http_persona_models_rescan_and_binding_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    homes = tmp_path / "antigravity_homes"
    (homes / "danhdue" / ".gemini").mkdir(parents=True)
    (homes / "mau" / ".gemini").mkdir(parents=True)
    (homes / "sym_bad").symlink_to(homes / "danhdue")
    ws = tmp_path / "ws"
    repo = ws / "demo_repo"
    (repo / ".git").mkdir(parents=True)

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
        code, models_payload = _get_json(f"{base}/api/personas/models")
        assert code == 200
        assert models_payload["status"] == "ok"
        assert "agy" in models_payload["models_by_cli"]
        assert "claude" in models_payload["models_by_cli"]
        assert "codex" in models_payload["models_by_cli"]

        # Rescan rejects symlinked agy profile
        bad_scan, _ = _post_json(
            f"{base}/api/personas/models/rescan", {"agy_profile": "sym_bad"}
        )
        assert bad_scan == 400

        # Valid rescan persists selected profile and refreshes
        monkeypatch.setattr(
            tasks_server.model_discovery
            if hasattr(tasks_server, "model_discovery")
            else model_discovery,
            "discover_available_models",
            lambda *a, **kw: {
                "status": "ok",
                "agy_profile": kw.get("agy_profile") or "danhdue",
                "agy_profiles_available": ["danhdue", "mau"],
                "models_by_cli": {
                    "agy": [
                        {
                            "alias": "carbon",
                            "id": "gemini-4-carbon-{effort}",
                            "label": "Gemini 4 Carbon",
                            "efforts": ["low", "medium", "high"],
                            "quota_pool": "gemini5h",
                            "source": "live",
                        }
                    ],
                    "claude": [],
                    "codex": [],
                    "kiro": [],
                },
                "cli_status": {
                    "agy": {"status": "ok"},
                    "claude": {"status": "ok"},
                    "codex": {"status": "ok"},
                },
                "scanned_at": "2026-11-30T12:00:00Z",
            },
        )
        ok_scan, scan_data = _post_json(
            f"{base}/api/personas/models/rescan", {"agy_profile": "danhdue"}
        )
        assert ok_scan == 200
        assert scan_data["agy_profile"] == "danhdue"

        # Invalid binding returns 400
        bad_bind, _ = _post_json(
            f"{base}/api/personas/binding",
            {"persona": "unknown", "cli": "agy", "model_id": "x", "effort": "high"},
        )
        assert bad_bind == 400

        # Valid binding persists and shows up on /api/tasks
        bind_code, bind_data = _post_json(
            f"{base}/api/personas/binding",
            {
                "persona": "programmer",
                "cli": "claude",
                "model_id": "claude-opus-5-5",
                "effort": "high",
                "scope": "global",
                "repo": "demo_repo",
            },
        )
        assert bind_code == 200
        assert bind_data["status"] == "ok"
        prog = next(
            b for b in bind_data["persona_bindings"] if b["persona"] == "programmer"
        )
        assert prog["cli"] == "claude"
        assert prog["model_id"] == "claude-opus-5-5"
    finally:
        srv.shutdown()
        srv.server_close()


def test_selectable_profiles_and_scan_isolation_guards(tmp_path: Path) -> None:
    """Selectable profile discovery and live scan guard against reserved dirs, ToS disabled, rogue symlinks, and Keychain leaks."""
    homes = tmp_path / "antigravity_homes"
    for name in ("AllProjects", "Library", "fvm", "Projects", "clean_prof"):
        (homes / name).mkdir(parents=True)

    disabled = homes / "blocked_prof" / ".gemini" / "antigravity"
    disabled.mkdir(parents=True)
    (disabled / "tos_disabled.json").write_text(
        '{"error_id":"tos-1"}', encoding="utf-8"
    )

    assert model_discovery.list_selectable_agy_profiles(tmp_path) == ["clean_prof"]

    with pytest.raises(RuntimeError, match="disabled"):
        model_discovery._validate_profile_scan_isolation(
            homes / "blocked_prof", "blocked_prof"
        )

    rogue = homes / "rogue_prof"
    (rogue / ".gemini").mkdir(parents=True)
    host_gemini = tmp_path / ".gemini" / "antigravity"
    host_gemini.mkdir(parents=True)
    (rogue / ".gemini" / "antigravity").symlink_to(host_gemini)
    with pytest.raises(RuntimeError, match="symlink isolation"):
        model_discovery._validate_profile_scan_isolation(rogue, "rogue_prof")

    leaked = homes / "leaked_prof"
    plist_dir = leaked / "Library" / "Preferences"
    plist_dir.mkdir(parents=True)
    (plist_dir / "com.apple.security.plist").write_text(
        "<plist><string>/Users/test/Library/Keychains/login.keychain-db</string></plist>",
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="Keychain search-list isolation"):
        model_discovery._validate_profile_scan_isolation(leaked, "leaked_prof")


def test_claude_and_codex_scanners_never_invoke_security_keychain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Claude and Codex scanners read local JSON caches without invoking macOS `security`."""
    import subprocess

    real_run = subprocess.run

    def _forbid_security(cmd: object, *args: object, **kwargs: object) -> object:
        if isinstance(cmd, (list, tuple)) and cmd and str(cmd[0]) == "security":
            raise AssertionError(f"Unexpected macOS security invocation: {cmd}")
        return real_run(cmd, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(subprocess, "run", _forbid_security)

    (tmp_path / ".claude.json").write_text(
        json.dumps(
            {
                "oauthAccount": {"subscriptionType": "max_20x"},
                "cachedUsageUtilization": {
                    "utilization": {
                        "limits": [
                            {"scope": {"model": {"display_name": "Claude Opus 5.5"}}}
                        ]
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / ".codex").mkdir(parents=True)
    (tmp_path / ".codex" / "models_cache.json").write_text(
        json.dumps({"models": [{"slug": "gpt-5.4", "supported_reasoning_levels": []}]}),
        encoding="utf-8",
    )

    claude_models = model_discovery._default_claude_scanner(tmp_path)
    codex_models = model_discovery._default_codex_scanner(tmp_path)
    assert "Claude Opus 5.5" in claude_models
    assert "gpt-5.4" in codex_models
