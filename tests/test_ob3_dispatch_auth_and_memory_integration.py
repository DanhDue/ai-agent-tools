"""Integration tests for Task 03 (OB3-HP-03, OB3-FR-02): auth_expired, auto-memory off, and dispatch log redaction."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
IMPL_SKILL = REPO_ROOT / "skills" / "dev-implementation" / "SKILL.md"
WORKER_RULES = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "references"
    / "worker-execution-rules.md"
)
DEV_CONFIG_SKILL = REPO_ROOT / "skills" / "dev-config" / "SKILL.md"

_SYNTH_PROFILE = "synthprof01"


def _load_module(name: str, path: Path) -> ModuleType:
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _mods() -> tuple[Any, Any]:
    pc = _load_module("persona_config", SCRIPTS_DIR / "persona_config.py")
    dispatch = _load_module("agy_dispatch", SCRIPTS_DIR / "agy_dispatch.py")
    return pc, dispatch


def _claude_binding(pc: Any) -> Any:
    return pc.PersonaBinding(
        persona="programmer",
        alias="claude-sonnet",
        cli="claude",
        model_id="claude-sonnet-4-5",
        effort="high",
        quota_pool="provider",
        fallback_alias=None,
        sources={"alias": "test"},
    )


def _healthy_fetcher(_profile: str) -> dict[str, Any]:
    return {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.90, "resetTime": "2026-12-30T12:00:00Z"},
        "geminiWeekly": {"fraction": 0.90, "resetTime": "2026-12-31T12:00:00Z"},
        "availableModels": ["gemini-4-hydrogen-xhigh"],
    }


def _seed_pool(real_home: Path, profiles: list[tuple[str, int]]) -> None:
    cfg = real_home / ".d3nexus" / "agy_profiles.json"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    for prof, _prio in profiles:
        (real_home / "antigravity_homes" / prof).mkdir(parents=True, exist_ok=True)
    cfg.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pool": [
                    {"profile": prof, "priority": prio} for prof, prio in profiles
                ],
                "heartbeat_seconds": 0.05,
            }
        ),
        encoding="utf-8",
    )


def test_ob3_hp_03_claude_auto_memory_disabled_via_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[OB3-HP-03] [Tier C - Integration] Force CLAUDE_CODE_DISABLE_AUTO_MEMORY=1, preserve headless_flags, and redact profile names in dispatch logs."""
    pc, dispatch = _mods()
    fake_home = tmp_path / "home"
    (fake_home / "antigravity_homes" / _SYNTH_PROFILE).mkdir(parents=True)
    monkeypatch.setenv("REAL_HOME", str(fake_home))

    for pager_guard in ("0", "1", ""):
        base_env: dict[str, str] = {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "0"}
        if pager_guard:
            base_env["D3NEXUS_PAGER_GUARD"] = pager_guard
        applied = dispatch._apply_headless_cli_env_defaults(base_env)
        assert applied.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY") == "1", (
            f"expected CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 for pager_guard={pager_guard!r}"
        )

    binding = _claude_binding(pc)
    expected_flags = ["--strict-mcp-config", "--tools", "Bash"]
    argv = pc.build_dispatch_argv(binding, "write", headless_flags=expected_flags)
    for flag in expected_flags:
        assert flag in argv
    assert "CLAUDE_CODE_DISABLE_AUTO_MEMORY" not in " ".join(argv)

    repo = tmp_path / "repo"
    repo.mkdir()
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("check\n", encoding="utf-8")
    log_file = tmp_path / "dispatch.log"
    seen_env: dict[str, str] = {}

    def fake_launcher(
        argv_in: list[str],
        *,
        env: dict[str, str],
        log_stream: Any = None,
        **_kw: Any,
    ) -> tuple[int, str, str]:
        _ = argv_in
        seen_env.update(env)
        out = f"stdout saw {_SYNTH_PROFILE} path\n"
        err = f"stderr saw {_SYNTH_PROFILE} detail\n"
        if log_stream is not None:
            log_stream.write_chunk("stdout", out)
            log_stream.write_chunk("stderr", err)
        return (0, out, err)

    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "0")
    monkeypatch.setenv("D3NEXUS_PAGER_GUARD", "0")
    result = dispatch._dispatch_direct_non_pool(
        binding,
        "write",
        prompt_text="check\n",
        cwd_path=repo,
        log_path=log_file,
        extra_env=None,
        extra_agy_args=[],
        profile_label=_SYNTH_PROFILE,
        launcher=fake_launcher,
        real_home=fake_home,
    )
    assert result.exit_code == 0
    assert seen_env.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY") == "1"

    log_text = log_file.read_text(encoding="utf-8")
    assert _SYNTH_PROFILE not in log_text, "profile name leaked in dispatch log"
    assert "dispatch-profile: <profile> (direct)" in log_text
    assert "stdout saw <profile> path" in log_text
    assert "stderr saw <profile> detail" in log_text
    assert "agy-profile=<profile>" in log_text


def test_ob3_fr_02_auth_expired_classification_and_docs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[OB3-FR-02] [Tier C - Integration] Expired CLI OAuth session on stdout or stderr classifies as auth_expired with login hint and skill rules."""
    pc, dispatch = _mods()
    oauth_msg = "OAuth session expired and could not be refreshed"

    assert pc.classify_dispatch_failure(1, oauth_msg, "") == "auth_expired", (
        "stdout OAuth expiry must classify as auth_expired"
    )
    assert pc.classify_dispatch_failure(1, "", oauth_msg) == "auth_expired", (
        "stderr OAuth expiry must classify as auth_expired"
    )
    assert pc.classify_dispatch_failure(1, "NEED_LOGIN", "") == "auth_expired"
    assert (
        pc.classify_dispatch_failure(1, "", "403 Forbidden: access denied")
        == "model_unavailable"
    )
    assert (
        pc.classify_dispatch_failure(
            1, "HTTP 429 Too Many Requests", "AssertionError: boom"
        )
        == "task_failure"
    )

    fake_home = tmp_path / "home"
    _seed_pool(fake_home, [("synth_a", 1), ("synth_b", 2)])
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    repo = tmp_path / "repo"
    repo.mkdir()
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("run\n", encoding="utf-8")

    # Direct non-pool CLIs return auth_expired (exit 1) with actionable login hint
    for cli, expected_hint in (
        ("claude", "claude auth login"),
        ("codex", "codex login"),
        ("kiro", "kiro-cli login"),
    ):
        binding = pc.PersonaBinding(
            persona="programmer",
            alias=f"{cli}-test",
            cli=cli,
            model_id="test-model",
            effort="high",
            quota_pool="provider",
            fallback_alias=None,
            sources={"alias": "test"},
        )
        result = dispatch.run_on_pool(
            binding,
            "write",
            prompt_file=prompt_file,
            cwd=repo,
            log=tmp_path / f"{cli}.log",
            owner="test-ob3",
            real_home=fake_home,
            launcher=lambda *_a, **_kw: (2, oauth_msg, ""),
        )
        assert result.status == "auth_expired"
        assert result.exit_code == 1
        assert result.reason is not None and expected_hint in result.reason

    # Pooled agy CLI halts in one attempt without rotating on auth_expired
    agy_calls: list[str | None] = []

    def agy_auth_launcher(
        _argv: list[str], *, profile: str | None = None, **_kw: Any
    ) -> tuple[int, str, str]:
        agy_calls.append(profile)
        return (2, oauth_msg, "")

    agy_binding = pc.PersonaBinding(
        persona="programmer",
        alias="hydrogen",
        cli="agy",
        model_id="gemini-4-hydrogen-xhigh",
        effort="xhigh",
        quota_pool="gemini5h",
        fallback_alias=None,
        sources={"alias": "test"},
    )
    agy_result = dispatch.run_on_pool(
        agy_binding,
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "agy.log",
        owner="test-ob3",
        real_home=fake_home,
        host_profile=None,
        fetcher=_healthy_fetcher,
        resident_probe=lambda _p: False,
        launcher=agy_auth_launcher,
        preflight=lambda: 0,
    )
    assert agy_result.status == "auth_expired"
    assert agy_result.exit_code == 1
    assert len(agy_calls) == 1
    assert agy_result.reason is not None and "agy auth" in agy_result.reason

    impl_text = IMPL_SKILL.read_text(encoding="utf-8")
    assert len(impl_text.split()) <= 4470
    assert "auth_expired" in impl_text
    assert "in-session subagent" in impl_text

    rules_text = WORKER_RULES.read_text(encoding="utf-8")
    assert "auth_expired" in rules_text
    assert "in-session subagent" in rules_text
    assert "NOT permitted" in rules_text

    dev_cfg_text = DEV_CONFIG_SKILL.read_text(encoding="utf-8")
    assert "auth_expired" in dev_cfg_text
    assert "CLAUDE_CODE_DISABLE_AUTO_MEMORY" in dev_cfg_text


@pytest.mark.parametrize(
    ("text", "stream", "expected"),
    [
        ("OAuth token expired", "stdout", "auth_expired"),
        ("OAuth session has expired", "stderr", "auth_expired"),
        ("Failed to authenticate user", "stdout", "auth_expired"),
        ("NEED_LOGIN", "stderr", "auth_expired"),
        ("Please log in to continue", "stdout", "auth_expired"),
        ("Session token could not be refreshed", "stdout", "auth_expired"),
        ("401 Unauthorized", "stdout", "auth_expired"),
        ("not authenticated", "stderr", "auth_expired"),
        ("login required", "stdout", "auth_expired"),
        ("403 Forbidden: access denied", "stderr", "model_unavailable"),
        ("401 failed, 403 passed", "stdout", "task_failure"),
        ("materialized view cache could not be refreshed", "stderr", "task_failure"),
    ],
)
def test_ob3_auth_patterns_separated_from_model_failure_patterns(
    text: str,
    stream: str,
    expected: str,
) -> None:
    """Auth/OAuth patterns live exclusively in _AUTH_EXPIRED_PATTERNS, never _MODEL_FAILURE_PATTERNS."""
    pc, _dispatch = _mods()
    stdout = text if stream == "stdout" else ""
    stderr = text if stream == "stderr" else ""
    assert pc.classify_dispatch_failure(1, stdout, stderr) == expected

    auth_hit = any(p.search(text) for p in pc._AUTH_EXPIRED_PATTERNS)
    model_hit = any(p.search(text) for p in pc._MODEL_FAILURE_PATTERNS)
    assert auth_hit is (expected == "auth_expired")
    assert not (auth_hit and model_hit)
