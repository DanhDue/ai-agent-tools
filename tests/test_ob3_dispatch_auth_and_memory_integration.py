"""Integration tests for Task 03 (OB3-HP-03, OB3-FR-02): auth_expired, auto-memory off, and dispatch log redaction."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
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


def test_classify_dispatch_failure_stdout_envelope_and_abort_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stdout auth matching checks only the CLI error envelope and supervisor aborts beat auth_expired."""
    pc, dispatch = _mods()

    early_app_log = "\n".join(
        [
            "Booting login screen",
            "Please log in to continue",
            "401 Unauthorized from mock fixture",
            "not authenticated in preview state",
            *[f"test output line {i}" for i in range(1, 26)],
        ]
    )
    assert pc.classify_dispatch_failure(1, early_app_log, "") == "task_failure"

    late_auth_stdout = "\n".join(
        [
            *[f"line {i}" for i in range(1, 15)],
            "Please log in to continue",
            "tail line",
        ]
    )
    assert pc.classify_dispatch_failure(1, late_auth_stdout, "") == "auth_expired"

    long_stderr_auth = "\n".join(
        [
            "Please log in to continue",
            *[f"stderr detail {i}" for i in range(1, 30)],
        ]
    )
    assert pc.classify_dispatch_failure(1, "", long_stderr_auth) == "auth_expired"

    assert (
        pc.classify_dispatch_failure(
            1,
            json.dumps({"is_error": True, "result": "OAuth session expired"}),
            "",
        )
        == "auth_expired"
    )
    assert (
        pc.classify_dispatch_failure(
            1,
            json.dumps({"error": {"message": "401 Unauthorized"}}),
            "",
        )
        == "auth_expired"
    )
    assert (
        pc.classify_dispatch_failure(
            1,
            json.dumps({"is_error": False, "result": "Please log in"}),
            "",
        )
        == "task_failure"
    )
    assert (
        pc.classify_dispatch_failure(
            1,
            json.dumps(
                {
                    "is_error": True,
                    "result": "AssertionError: login form validation failed",
                    "log": "Please log in",
                }
            ),
            "",
        )
        == "task_failure"
    )

    for abort_rc, abort_err in (
        (124, "Process timeout: exceeded 5s"),
        (124, "idle_stall_timeout: stalled"),
        (124, ""),
        (137, "401 Unauthorized"),
        (143, "OAuth session expired"),
        (-15, "Please log in"),
        (-9, "401 Unauthorized"),
        (1, "Process timeout: exceeded 5s"),
        (1, "idle_stall_timeout: stalled"),
        (1, "disk_check_failed: unavailable"),
        (1, "agy-low-disk-abort=1"),
    ):
        assert (
            pc.classify_dispatch_failure(
                abort_rc, "Please log in\n401 Unauthorized", abort_err
            )
            == "task_failure"
        ), (abort_rc, abort_err)

    fake_home = tmp_path / "home"
    _seed_pool(fake_home, [("synth_a", 1)])
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    repo = tmp_path / "repo"
    repo.mkdir()
    binding = _claude_binding(pc)

    app_log_result = dispatch._dispatch_direct_non_pool(
        binding,
        "write",
        prompt_text="check\n",
        cwd_path=repo,
        log_path=tmp_path / "app_log.log",
        extra_env=None,
        extra_agy_args=[],
        profile_label=_SYNTH_PROFILE,
        launcher=lambda *_a, **_kw: (1, early_app_log, ""),
        real_home=fake_home,
    )
    assert app_log_result.status == "task_failure"
    assert app_log_result.exit_code == 1

    timeout_direct = dispatch._dispatch_direct_non_pool(
        binding,
        "write",
        prompt_text="check\n",
        cwd_path=repo,
        log_path=tmp_path / "timeout_direct.log",
        extra_env=None,
        extra_agy_args=[],
        profile_label=_SYNTH_PROFILE,
        launcher=lambda *_a, **_kw: (
            124,
            "Please log in to the app",
            "Process timeout: exceeded 1s",
        ),
        real_home=fake_home,
    )
    assert timeout_direct.status == "task_failure"
    assert timeout_direct.reason == "timeout"

    orig_execute_launch = dispatch._execute_launch

    def _abort_with_rc1(
        *_a: Any, abort_reason_out: list[str] | None = None, **_kw: Any
    ) -> tuple[int, str, str]:
        if abort_reason_out is not None:
            abort_reason_out.append("timeout")
        return (1, "Please log in", "401 Unauthorized")

    monkeypatch.setattr(dispatch, "_execute_launch", _abort_with_rc1)
    try:
        abort_direct = dispatch._dispatch_direct_non_pool(
            binding,
            "write",
            prompt_text="check\n",
            cwd_path=repo,
            log_path=tmp_path / "abort_direct.log",
            extra_env=None,
            extra_agy_args=[],
            profile_label=_SYNTH_PROFILE,
            launcher=None,
            real_home=fake_home,
        )
    finally:
        monkeypatch.setattr(dispatch, "_execute_launch", orig_execute_launch)
    assert abort_direct.status == "task_failure"
    assert abort_direct.reason == "timeout"

    signal_direct = dispatch._dispatch_direct_non_pool(
        binding,
        "write",
        prompt_text="check\n",
        cwd_path=repo,
        log_path=tmp_path / "signal_direct.log",
        extra_env=None,
        extra_agy_args=[],
        profile_label=_SYNTH_PROFILE,
        launcher=lambda *_a, **_kw: (137, "Please log in", "401 Unauthorized"),
        real_home=fake_home,
    )
    assert signal_direct.status == "task_failure"
    assert signal_direct.exit_code == 137

    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("run\n", encoding="utf-8")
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
    leased_timeout = dispatch.run_on_pool(
        agy_binding,
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "leased_timeout.log",
        owner="test-timeout",
        real_home=fake_home,
        host_profile=None,
        fetcher=_healthy_fetcher,
        resident_probe=lambda _p: False,
        launcher=lambda *_a, **_kw: (
            124,
            "Please log in to the app",
            "Process timeout: exceeded 1s",
        ),
        preflight=lambda: 0,
    )
    assert leased_timeout.status == "task_failure"
    assert leased_timeout.reason == "timeout"


def test_attempt_log_stream_redacts_profile_split_across_chunks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Partial trailing lines are buffered per stream so split profile names are redacted."""
    _pc, dispatch = _mods()
    fake_home = tmp_path / "home"
    (fake_home / "antigravity_homes" / _SYNTH_PROFILE).mkdir(parents=True)
    monkeypatch.setenv("REAL_HOME", str(fake_home))

    log_path = tmp_path / "split.log"
    first_half = _SYNTH_PROFILE[:5]
    second_half = _SYNTH_PROFILE[5:]

    with dispatch._open_attempt_log(
        log_path,
        first_attempt=True,
        profile_label="worker",
        launch_mode="direct",
    ) as stream:
        stream.write_chunk("stdout", f"seen {first_half}")
        mid_text = log_path.read_text(encoding="utf-8")
        assert first_half not in mid_text
        assert _SYNTH_PROFILE not in mid_text

        stream.write_chunk("stderr", "interleaved warning\n")
        inter_text = log_path.read_text(encoding="utf-8")
        assert "interleaved warning\n" in inter_text
        assert first_half not in inter_text

        stream.write_chunk("stdout", f"{second_half}/file\n")
        completed_text = log_path.read_text(encoding="utf-8")
        assert "seen <profile>/file\n" in completed_text
        assert _SYNTH_PROFILE not in completed_text

        stream.write_chunk("stdout", f"tail {first_half}")
        stream.write_chunk("stdout", second_half)
        assert first_half not in log_path.read_text(encoding="utf-8")
        stream.finish(exit_code=0, quota_exhausted=False)

    final_text = log_path.read_text(encoding="utf-8")
    assert _SYNTH_PROFILE not in final_text
    assert "tail <profile>\n" in final_text
    assert "agy-exit=0\n" in final_text


@pytest.mark.parametrize(
    ("stdout", "expected"),
    [
        ("expected text 'Please log in' not found", "task_failure"),
        (
            "running widget test\nexpected text 'Please log in' not found\n1 failed",
            "task_failure",
        ),
        ("AssertionError: expected 'Please log in' to be visible", "task_failure"),
        ("FAIL login.test.ts: mock returned 401 Unauthorized", "task_failure"),
        ("UI snapshot: Please log in to continue", "task_failure"),
        ("build step\nError: Please log in to continue", "auth_expired"),
        ("error: OAuth session expired", "auth_expired"),
        ("API Error: 401 Unauthorized", "auth_expired"),
        ("fatal: not authenticated", "auth_expired"),
        ("AuthError: login required", "auth_expired"),
        ("Please log in to continue", "auth_expired"),
        ("OAuth session expired and could not be refreshed", "auth_expired"),
    ],
)
def test_plain_text_app_output_not_classified_as_auth_expired(
    stdout: str,
    expected: str,
) -> None:
    """Plain-text app or test output is not classified as auth_expired while CLI error lines still are."""
    pc, _dispatch = _mods()
    assert pc.classify_dispatch_failure(1, stdout, "") == expected


def test_signal_exit_preserves_model_unavailable_and_pool_rotation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Signal exits without supervisor abort reasons preserve model_unavailable classification and pool rotation."""
    pc, dispatch = _mods()

    for sig_rc in (137, 143, -15, -9):
        assert (
            pc.classify_dispatch_failure(
                sig_rc, "", "429 Too Many Requests: quota exceeded"
            )
            == "model_unavailable"
        )
        assert (
            pc.classify_dispatch_failure(sig_rc, "", "RESOURCE_EXHAUSTED")
            == "model_unavailable"
        )
        assert (
            pc.classify_dispatch_failure(
                sig_rc, "", "model gemini-test is not available"
            )
            == "model_unavailable"
        )
        assert (
            pc.classify_dispatch_failure(sig_rc, "Please log in", "401 Unauthorized")
            == "task_failure"
        )

    for abort_rc, abort_err in (
        (124, "Process timeout: exceeded 5s"),
        (124, "idle_stall_timeout: stalled"),
        (1, "agy-low-disk-abort=1"),
        (1, "disk_check_failed: unavailable"),
    ):
        assert (
            pc.classify_dispatch_failure(
                abort_rc, "Please log in", f"{abort_err}\nquota exceeded"
            )
            == "task_failure"
        )

    fake_home = tmp_path / "home"
    _seed_pool(fake_home, [("synth_a", 1), ("synth_b", 2)])
    monkeypatch.setenv("REAL_HOME", str(fake_home))
    repo = tmp_path / "repo"
    repo.mkdir()
    git_env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test Author",
        "GIT_AUTHOR_EMAIL": "author@example.com",
        "GIT_COMMITTER_NAME": "Test Author",
        "GIT_COMMITTER_EMAIL": "author@example.com",
    }
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=git_env)
    (repo / "README.md").write_text("demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True, env=git_env)
    subprocess.run(
        ["git", "commit", "-q", "-m", "init"], cwd=repo, check=True, env=git_env
    )
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("run\n", encoding="utf-8")

    direct_quota = dispatch._dispatch_direct_non_pool(
        _claude_binding(pc),
        "write",
        prompt_text="check\n",
        cwd_path=repo,
        log_path=tmp_path / "direct_sig_quota.log",
        extra_env=None,
        extra_agy_args=[],
        profile_label=_SYNTH_PROFILE,
        launcher=lambda *_a, **_kw: (137, "", "429 Too Many Requests: quota exceeded"),
        real_home=fake_home,
    )
    assert direct_quota.status == "model_unavailable"
    assert direct_quota.exit_code == 137

    calls: list[str | None] = []

    def _rotating_launcher(
        _argv: list[str], *, profile: str | None = None, **_kw: Any
    ) -> tuple[int, str, str]:
        calls.append(profile)
        if len(calls) == 1:
            return (137, "", "RESOURCE_EXHAUSTED: quota exceeded")
        return (0, "ok", "")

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
    rotated = dispatch.run_on_pool(
        agy_binding,
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "pooled_sig_rotate.log",
        owner="test-sig-rotate",
        real_home=fake_home,
        host_profile=None,
        fetcher=_healthy_fetcher,
        resident_probe=lambda _p: False,
        launcher=_rotating_launcher,
        preflight=lambda: 0,
    )
    assert rotated.status == "ok"
    assert len(calls) == 2
