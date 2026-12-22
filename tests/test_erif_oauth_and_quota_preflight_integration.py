"""Integration tests for Task 02: OAuth 401/403 quota failover and persona failure patterns.

Covers BDD Scenarios:
- ERIF-HP-03: fetch_claude_quota and fetch_codex_quota return NEED_LOGIN on HTTP 401 and 403
  despite cached utilization.
- ERIF-EC-02: Network URLError and HTTP 503 preserve offline quota cache fallback in
  fetch_claude_quota and fetch_codex_quota.
- ERIF-AR-01: persona_config._MODEL_FAILURE_PATTERNS detects OAuth session expiry while
  preserving Sub-Epic C1b build_dispatch_argv boundary.
- ERIF-FR-02: fetch_claude_quota sets clear Vietnamese OAuth expiry countdown on HTTP 401
  without raising uncaught exceptions.
"""

from __future__ import annotations

import http.client
import importlib.util
import inspect
import io
import json
import sqlite3
import sys
import time
import urllib.error
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
AGY_QUOTA_SCRIPT = SCRIPTS_DIR / "agy_quota.py"
PERSONA_CONFIG_SCRIPT = SCRIPTS_DIR / "persona_config.py"

EXPECTED_EXPIRED_COUNTDOWN = "Phiên OAuth hết hạn (401/403)"


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _seed_isolated_home(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    agy_quota: ModuleType,
    *,
    claude_five_hour_util: float,
    claude_seven_day_util: float,
    codex_age_seconds: int = 3600,
) -> Path:
    """Create isolated HOME with Claude and Codex OAuth + cache fixtures inside tmp_path."""
    fake_home = tmp_path / "isolated_home"
    fake_home.mkdir(parents=True, exist_ok=True)

    # Claude cached utilization + account metadata
    claude_json = {
        "oauthAccount": {
            "emailAddress": "oauth-test@anthropic.example",
            "accountUuid": "acc-erif-001",
        },
        "cachedUsageUtilization": {
            "utilization": {
                "five_hour": {
                    "utilization": claude_five_hour_util,
                    "resets_at": "2026-12-17T18:00:00Z",
                },
                "seven_day": {
                    "utilization": claude_seven_day_util,
                    "resets_at": "2026-12-23T00:00:00Z",
                },
            }
        },
    }
    (fake_home / ".claude.json").write_text(json.dumps(claude_json), encoding="utf-8")

    # Claude local plaintext OAuth fixture (read natively by get_claude_oauth_token)
    claude_dir = fake_home / ".claude"
    claude_dir.mkdir(parents=True, exist_ok=True)
    claude_creds = {
        "claudeAiOauth": {
            "accessToken": "sk-ant-erif-fixture-token",
            "refreshToken": "ref-erif-fixture",
            "expiresAt": int(time.time() * 1000) + 3_600_000,
            "subscriptionType": "max",
            "rateLimitTier": "default_claude_ai",
        }
    }
    (claude_dir / ".credentials.json").write_text(
        json.dumps(claude_creds), encoding="utf-8"
    )

    # Codex OAuth fixture + local SQLite rate-limit rolling session cache
    codex_dir = fake_home / ".codex"
    codex_dir.mkdir(parents=True, exist_ok=True)
    codex_auth = {
        "tokens": {
            "access_token": "codex-erif-fixture-token",
            "account_id": "acc-codex-erif-001",
        }
    }
    (codex_dir / "auth.json").write_text(json.dumps(codex_auth), encoding="utf-8")

    sqlite_path = codex_dir / "logs_2.sqlite"
    con = sqlite3.connect(str(sqlite_path))
    try:
        con.execute("CREATE TABLE logs (ts INTEGER NOT NULL);")
        con.execute(
            "INSERT INTO logs (ts) VALUES (?);",
            (int(time.time()) - codex_age_seconds,),
        )
        con.commit()
    finally:
        con.close()

    # Strictly isolate HOME, REAL_HOME, SESSION_STORE_DB, and prevent host Keychain probes
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.setattr(agy_quota, "REAL_HOME", str(fake_home))
    monkeypatch.setattr(
        agy_quota,
        "SESSION_STORE_DB",
        fake_home / ".devtool" / "state" / ".session_store.db",
    )
    monkeypatch.setattr(
        agy_quota,
        "_probe_claude_keychain_json",
        lambda *_args, **_kwargs: None,
    )
    return fake_home


def _make_http_error(
    url: str,
    code: int,
    reason: str,
    *,
    with_body: bool = True,
) -> urllib.error.HTTPError:
    body = io.BytesIO(b'{"error":"oauth_failure"}') if with_body else None
    return urllib.error.HTTPError(
        url=url,
        code=code,
        msg=reason,
        hdrs=http.client.HTTPMessage(),
        fp=body,
    )


@pytest.mark.parametrize(
    ("http_status", "reason"),
    [
        (401, "Unauthorized"),
        (403, "Forbidden"),
    ],
)
def test_erif_hp_03_claude_and_codex_http_401_403_return_need_login(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    http_status: int,
    reason: str,
) -> None:
    """[ERIF-HP-03] [Tier C - Integration] fetch_claude_quota and fetch_codex_quota return NEED_LOGIN on HTTP 401 and 403 despite cached utilization."""
    agy_quota = _load_module("agy_quota", AGY_QUOTA_SCRIPT)
    _seed_isolated_home(
        tmp_path,
        monkeypatch,
        agy_quota,
        claude_five_hour_util=22.0,
        claude_seven_day_util=10.0,
        codex_age_seconds=600,
    )

    def _raise_auth_error(req: Any, *_args: Any, **_kwargs: Any) -> Any:
        url = getattr(req, "full_url", str(req))
        raise _make_http_error(url, http_status, reason, with_body=True)

    monkeypatch.setattr(agy_quota.urllib.request, "urlopen", _raise_auth_error)

    claude_quota = agy_quota.fetch_claude_quota()
    codex_quota = agy_quota.fetch_codex_quota()

    for provider_name, payload in (("claude", claude_quota), ("codex", codex_quota)):
        assert payload["status"] == "NEED_LOGIN", (
            f"{provider_name} returned {payload['status']!r} instead of NEED_LOGIN on HTTP {http_status}"
        )
        assert payload["isLive"] is False
        assert payload["gemini5h"]["isLive"] is False
        assert payload["isSessionActive"] is False
        assert payload["remainingCountdown"] == EXPECTED_EXPIRED_COUNTDOWN


@pytest.mark.parametrize(
    "error_kind",
    ["url_error", "http_503"],
)
def test_erif_ec_02_network_urlerror_and_http_503_preserve_offline_cache_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error_kind: str,
) -> None:
    """[ERIF-EC-02] [Tier C - Integration] Network URLError and HTTP 503 preserve offline quota cache fallback in fetch_claude_quota and fetch_codex_quota."""
    agy_quota = _load_module("agy_quota", AGY_QUOTA_SCRIPT)
    _seed_isolated_home(
        tmp_path,
        monkeypatch,
        agy_quota,
        claude_five_hour_util=20.0,
        claude_seven_day_util=15.0,
        codex_age_seconds=3600,
    )

    def _raise_transient_error(req: Any, *_args: Any, **_kwargs: Any) -> Any:
        if error_kind == "url_error":
            raise urllib.error.URLError("offline")
        url = getattr(req, "full_url", str(req))
        raise _make_http_error(url, 503, "Service Unavailable", with_body=True)

    monkeypatch.setattr(agy_quota.urllib.request, "urlopen", _raise_transient_error)

    claude_quota = agy_quota.fetch_claude_quota()
    codex_quota = agy_quota.fetch_codex_quota()

    assert claude_quota["status"] != "NEED_LOGIN"
    assert claude_quota["status"] == "ACTIVE"
    assert claude_quota["isLive"] is False
    assert claude_quota["gemini5h"]["isLive"] is False
    assert claude_quota["gemini5h"]["fraction"] == pytest.approx(0.80)
    assert claude_quota["geminiWeekly"]["fraction"] == pytest.approx(0.85)

    assert codex_quota["status"] != "NEED_LOGIN"
    assert codex_quota["status"] == "ACTIVE"
    assert codex_quota["isLive"] is False
    assert codex_quota["gemini5h"]["isLive"] is False
    assert 0.75 <= codex_quota["gemini5h"]["fraction"] <= 0.85


@pytest.mark.parametrize(
    ("stderr_text", "expected_classification"),
    [
        (
            "Error: Failed to authenticate: OAuth session expired and could not be refreshed",
            "model_unavailable",
        ),
        ("OAuth token expired", "model_unavailable"),
        ("OAuth session has expired", "model_unavailable"),
        ("Session token could not be refreshed", "model_unavailable"),
        ("OAuth credential could not be refreshed", "model_unavailable"),
        ("Error: materialized view cache could not be refreshed", "task_failure"),
        ("AssertionError: expected 1 == 2", "task_failure"),
    ],
)
def test_erif_ar_01_persona_config_oauth_failure_patterns_and_c1b_boundary(
    stderr_text: str,
    expected_classification: str,
) -> None:
    """[ERIF-AR-01] [Tier C - Integration] persona_config._MODEL_FAILURE_PATTERNS detects OAuth session expiry while preserving Sub-Epic C1b build_dispatch_argv boundary."""
    persona_config = _load_module("persona_config", PERSONA_CONFIG_SCRIPT)

    matched = any(
        pattern.search(stderr_text)
        for pattern in persona_config._MODEL_FAILURE_PATTERNS
    )
    expected_match = expected_classification == "model_unavailable"
    assert matched is expected_match
    assert (
        persona_config.classify_dispatch_failure(1, "", stderr_text)
        == expected_classification
    )

    # Obs 2039: build_dispatch_argv signature stays intact and matches run_external_review by omitting --effort on suffixed agy models
    sig = inspect.signature(persona_config.build_dispatch_argv)
    assert list(sig.parameters.keys()) == ["binding", "mode", "headless_flags"]
    binding = persona_config.PersonaBinding(
        persona="ai_architect_reviewer",
        alias="gemini-4-argon-high",
        cli="agy",
        model_id="gemini-4-argon-high",
        effort="high",
        quota_pool="argon",
        fallback_alias=None,
        sources={"alias": "default"},
    )
    assert persona_config.build_dispatch_argv(binding, "read-only") == [
        "agy",
        "--sandbox",
        "--mode",
        "plan",
        "--model",
        "gemini-4-argon-high",
        "--settings",
        persona_config.AGY_READ_ONLY_PLAN_SETTINGS_JSON,
    ]


def test_erif_fr_02_fetch_claude_quota_sets_vietnamese_oauth_expiry_countdown_on_401(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[ERIF-FR-02] [Tier C - Integration] fetch_claude_quota sets clear Vietnamese OAuth expiry countdown on HTTP 401 without raising uncaught exceptions."""
    agy_quota = _load_module("agy_quota", AGY_QUOTA_SCRIPT)
    _seed_isolated_home(
        tmp_path,
        monkeypatch,
        agy_quota,
        claude_five_hour_util=22.0,
        claude_seven_day_util=12.0,
    )

    def _raise_401_without_fp(req: Any, *_args: Any, **_kwargs: Any) -> Any:
        url = getattr(req, "full_url", str(req))
        raise _make_http_error(url, 401, "Unauthorized", with_body=False)

    monkeypatch.setattr(agy_quota.urllib.request, "urlopen", _raise_401_without_fp)

    result = agy_quota.fetch_claude_quota()

    assert result["status"] == "NEED_LOGIN"
    assert result["isLive"] is False
    assert result["gemini5h"]["isLive"] is False
    assert result["remainingCountdown"] == EXPECTED_EXPIRED_COUNTDOWN
