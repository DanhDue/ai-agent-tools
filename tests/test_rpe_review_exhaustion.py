"""Unit and integration tests for Task 2: nested review candidate exhaustion, leased launch, and classification."""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any
from unittest import mock

import pytest  # type: ignore[import-not-found,unused-ignore]

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
REVIEW_SCRIPTS_DIR = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
)
for _p in (SCRIPTS_DIR, REVIEW_SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import agy_profile_pool as pool  # noqa: E402
import run_external_review as rer  # noqa: E402

EPIC = ".devtool/epic/demo"
HLD = "# Demo\n\nIntegration test roots: scripts/\n\nIntegration results: true -> build/demo.xml\n"
SCENARIOS = (
    "# Scenarios\n\n```gherkin\n"
    "Scenario: [DEMO-HP-01] [Tier C - Integration] Demo\n  Given a demo\n```\n"
)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _init_epic_repo(tmp_path: Path) -> tuple[Path, str, Path]:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "demo@example.com")
    _git(repo, "config", "user.name", "Demo")
    (repo / ".gitignore").write_text(
        "build/reviews/\n.devtool/state/\n.devtool/logs/\n", encoding="utf-8"
    )
    with (repo / ".gitignore").open("a", encoding="utf-8") as ignore:
        ignore.write("build/quality/\n")
    (repo / "README.md").write_text("demo\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Start")
    base = _git(repo, "rev-parse", "HEAD")

    files = {
        f"{EPIC}/demo.md": HLD,
        f"{EPIC}/bdd_scenarios.md": SCENARIOS,
        f"{EPIC}/design.md": "# Spec\n\n## Section\n\nDetails.\n",
        f"{EPIC}/task_1_demo.md": '---\nid: "task_1_demo"\nstatus: "done"\n---\n\n# Task 1\n',
        "build/demo.xml": (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<testsuites><testsuite name="demo" tests="1">'
            '<testcase name="test_demo_hp_01" classname="test_demo"/>'
            "</testsuite></testsuites>\n"
        ),
        "scripts/test_demo.py": "# [DEMO-HP-01]\ndef test_demo_hp_01() -> None:\n    pass\n",
    }
    for rel, content in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Epic")

    fake_home = tmp_path / "home"
    fake_home.mkdir()
    return repo, base, fake_home


def _seed_pool(
    real_home: Path,
    profiles: list[tuple[str, int]],
    *,
    extra_args: list[str] | None = None,
) -> None:
    d3_dir = real_home / ".d3nexus"
    d3_dir.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, Any]] = []
    for name, prio in profiles:
        (real_home / "antigravity_homes" / name).mkdir(parents=True, exist_ok=True)
        entries.append({"profile": name, "priority": prio, "max_concurrent": 2})
    (d3_dir / "agy_profiles.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "pool": entries,
                "lease_ttl_seconds": 180,
                "heartbeat_seconds": 30,
                "exhausted_recheck_seconds": 600,
                "agy_extra_args": extra_args or [],
            }
        ),
        encoding="utf-8",
    )


def _write_personas(real_home: Path, review_block: dict[str, Any]) -> None:
    d3_dir = real_home / ".d3nexus"
    d3_dir.mkdir(parents=True, exist_ok=True)
    (d3_dir / "personas.json").write_text(
        json.dumps({"schema_version": 1, "review": review_block}),
        encoding="utf-8",
    )


@pytest.fixture(autouse=True)
def _reset_rer_overrides() -> Any:
    yield
    for attr in (
        "_pool_override",
        "_quota_fetcher_override",
        "_launcher_override",
        "_preflight_override",
        "_binary_resolver_override",
        "_resident_probe_override",
    ):
        if hasattr(rer, attr):
            setattr(rer, attr, None)


def _run_main_in_repo(
    repo: Path,
    fake_home: Path,
    argv: list[str],
) -> tuple[int, str, str]:
    out_buf, err_buf = io.StringIO(), io.StringIO()
    old_cwd = Path.cwd()
    env_overrides = {
        "HOME": str(fake_home),
        "REAL_HOME": str(fake_home),
        "AGY_PROFILE": "",
    }
    os.chdir(repo)
    try:
        with (
            mock.patch.dict(os.environ, env_overrides),
            contextlib.redirect_stdout(out_buf),
            contextlib.redirect_stderr(err_buf),
        ):
            rc = rer.main(argv)
    finally:
        os.chdir(old_cwd)
    return rc, out_buf.getvalue(), err_buf.getvalue()


def _candidate_log_lines(repo: Path) -> list[str]:
    """Every line of the git-ignored `*.candidates.log` files under `build/reviews/`."""
    return [
        line
        for log in sorted((repo / "build" / "reviews").glob("*.candidates.log"))
        for line in log.read_text(encoding="utf-8").splitlines()
    ]


def test_flag_validation_rejects_auto_quota_with_model_or_cli(tmp_path: Path) -> None:
    repo, base, fake_home = _init_epic_repo(tmp_path)
    launcher_calls: list[list[str]] = []
    fetcher_calls: list[tuple[str, str | None]] = []

    def _fake_launch(argv: list[str], **_kw: Any) -> tuple[int, str, str]:
        launcher_calls.append(list(argv))
        return (0, "Verdict: PASS\n", "")

    def _fake_fetch(cli: str, profile: str | None = None) -> dict[str, Any]:
        fetcher_calls.append((cli, profile))
        return {}

    rer._launcher_override = _fake_launch
    rer._quota_fetcher_override = _fake_fetch

    rc_model, _, err_model = _run_main_in_repo(
        repo,
        fake_home,
        [
            "run",
            "--epic-dir",
            "demo",
            "--base",
            base,
            "--auto-quota",
            "--model",
            "opus",
        ],
    )
    assert rc_model == 2
    assert "--model cannot be combined with --auto-quota" in err_model
    assert launcher_calls == []
    assert fetcher_calls == []

    rc_cli, _, err_cli = _run_main_in_repo(
        repo,
        fake_home,
        [
            "run",
            "--epic-dir",
            "demo",
            "--base",
            base,
            "--auto-quota",
            "--cli",
            "claude",
        ],
    )
    assert rc_cli == 2
    assert "--auto-quota" in err_cli and "--cli" in err_cli
    assert launcher_calls == []
    assert fetcher_calls == []


def test_nested_provider_and_profile_exhaustion_reaches_leased_agy_pass(
    tmp_path: Path,
) -> None:
    repo, base, fake_home = _init_epic_repo(tmp_path)
    _seed_pool(
        fake_home,
        [
            ("prof_unentitled", 1),
            ("prof_low_headroom", 1),
            ("prof_high_headroom", 1),
        ],
    )

    agy_quotas: dict[str, dict[str, Any]] = {
        "prof_unentitled": {
            "status": "ACTIVE",
            "hasArgon": False,
            "argonWeekly": {"fraction": 0.0, "unavailable": True},
            "gemini5h": {"fraction": 0.90},
        },
        "prof_low_headroom": {
            "status": "ACTIVE",
            "hasArgon": True,
            "availableModels": ["gemini-4-argon-high"],
            "argonWeekly": {"fraction": 0.35},
            "gemini5h": {"fraction": 0.80},
        },
        "prof_high_headroom": {
            "status": "ACTIVE",
            "hasArgon": True,
            "availableModels": ["gemini-4-argon-high"],
            "argonWeekly": {"fraction": 0.85},
            "gemini5h": {"fraction": 0.80},
        },
    }

    def fake_fetcher(cli: str, profile: str | None = None) -> dict[str, Any]:
        if cli == "claude":
            return {
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.04},
                "geminiWeekly": {"fraction": 0.41},
            }
        if cli == "codex":
            return {
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.80},
                "geminiWeekly": {"fraction": 0.75},
            }
        if cli == "agy" and profile is not None:
            return agy_quotas[profile]
        return {}

    rer._quota_fetcher_override = fake_fetcher
    rer._binary_resolver_override = lambda cli: (
        None if cli == "kiro" else f"/fake/bin/{cli}"
    )
    rer._preflight_override = lambda: True
    rer._resident_probe_override = lambda _prof: False

    launch_records: list[dict[str, Any]] = []
    heartbeat_calls: list[str] = []
    orig_heartbeat = pool.heartbeat

    def spy_heartbeat(owner_id: str, **kwargs: Any) -> bool:
        heartbeat_calls.append(owner_id)
        return orig_heartbeat(owner_id, **kwargs)

    def fake_launcher(
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        stdin_text: str,
        profile: str | None,
        via_ag_run: bool,
        **_kw: Any,
    ) -> tuple[int, str, str]:
        _ = (cwd, stdin_text)
        # Verify active lease exists in leases file while agy runs
        leases_doc = (
            json.loads(pool.leases_file_path(fake_home).read_text(encoding="utf-8"))
            if pool.leases_file_path(fake_home).is_file()
            else {}
        )
        active_leases = (
            leases_doc.get("profiles", {}).get(profile or "", {}).get("leases", [])
        )
        launch_records.append(
            {
                "argv": list(argv),
                "profile": profile,
                "via_ag_run": via_ag_run,
                "active_leases_during_run": len(active_leases),
                "real_home_env": env.get("REAL_HOME"),
                "headless_env": env.get("D3NEXUS_HEADLESS"),
            }
        )
        if argv[0] == "codex":
            return (
                1,
                "",
                "ERROR: You've hit your usage limit for GPT-5. Please try again at 6:29 PM.",
            )
        if profile == "prof_high_headroom":
            return (
                1,
                "",
                "RESOURCE_EXHAUSTED (code 429): Individual quota reached for model. Resets in 3h27m.",
            )
        if profile == "prof_low_headroom":
            return (0, "Verdict: PASS\nAll checks verified.\n", "")
        raise AssertionError(f"Unexpected launch: {argv} (profile={profile})")

    rer._launcher_override = fake_launcher

    with mock.patch.object(pool, "heartbeat", side_effect=spy_heartbeat):
        rc, out, err = _run_main_in_repo(
            repo,
            fake_home,
            ["run", "--epic-dir", "demo", "--base", base, "--auto-quota"],
        )

    assert rc == 0, f"Expected exit 0, got {rc}.\nOut:\n{out}\nErr:\n{err}"
    assert [r["profile"] for r in launch_records] == [
        "default",
        "prof_high_headroom",
        "prof_low_headroom",
    ]
    # prof_low_headroom ran via zsh -ic 'ag_run "$0" cli "$@"' with --sandbox --mode plan
    low_rec = launch_records[2]
    assert low_rec["via_ag_run"] is True
    assert low_rec["argv"][:4] == [
        "zsh",
        "-ic",
        'ag_run "$0" cli "$@"',
        "prof_low_headroom",
    ]
    assert "--sandbox" in low_rec["argv"]
    assert "--mode" in low_rec["argv"]
    assert "plan" in low_rec["argv"]
    assert low_rec["active_leases_during_run"] == 1
    assert low_rec["real_home_env"] == str(fake_home)
    assert low_rec["headless_env"] == "1"
    assert len(heartbeat_calls) >= 1

    # Lease must be released after completion, and prof_high_headroom marked exhausted
    leases_after = json.loads(
        pool.leases_file_path(fake_home).read_text(encoding="utf-8")
    )
    assert leases_after["profiles"]["prof_low_headroom"]["leases"] == []
    assert leases_after["profiles"]["prof_high_headroom"]["leases"] == []
    assert leases_after["profiles"]["prof_high_headroom"]["exhausted_until"] is not None

    # Only ONE round persisted, recording CLI: agy and Profile: prof_low_headroom
    results_path = repo / EPIC / "review_results.md"
    assert results_path.is_file()
    results_text = results_path.read_text(encoding="utf-8")
    assert results_text.count("## Round ") == 1
    assert "- **CLI**: agy" in results_text
    assert "- **Profile**: pool" in results_text
    assert "prof_low_headroom" not in results_text
    assert "- **Status**: completed" in results_text
    assert "• Profile: pool" in out
    assert "Profile: prof_low_headroom" in _candidate_log_lines(repo)

    # Failed attempts wrote raw logs under build/reviews/
    attempt_logs = sorted((repo / "build" / "reviews").glob("*_attempt*.raw.log"))
    assert len(attempt_logs) == 2


def test_runtime_exclude_profiles_and_bucket_cooldown_on_claude5h(
    tmp_path: Path,
) -> None:
    repo, base, fake_home = _init_epic_repo(tmp_path)
    _seed_pool(fake_home, [("prof_1", 1), ("prof_2", 2)])
    _write_personas(
        fake_home,
        {
            "providers": {
                "agy": {"model": "claude-opus-5-5-high", "effort": "high"},
            }
        },
    )

    agy_quotas = {
        "prof_1": {
            "status": "ACTIVE",
            "availableModels": ["claude-opus-5-5-high"],
            "claude5h": {"fraction": 0.80},
            "claudeWeekly": {"fraction": 0.60},
            "gemini5h": {"fraction": 0.90},
        },
        "prof_2": {
            "status": "ACTIVE",
            "availableModels": ["claude-opus-5-5-high"],
            "claude5h": {"fraction": 0.60},
            "claudeWeekly": {"fraction": 0.60},
            "gemini5h": {"fraction": 0.90},
        },
    }
    rer._quota_fetcher_override = lambda _cli, profile=None: agy_quotas[str(profile)]
    rer._binary_resolver_override = lambda _cli: "/fake/bin/agy"
    rer._preflight_override = lambda: True
    rer._resident_probe_override = lambda _prof: False

    seen_excludes: list[set[str]] = []
    orig_acquire = pool.acquire

    def spy_acquire(*args: Any, **kwargs: Any) -> Any:
        seen_excludes.append(set(kwargs.get("exclude_profiles") or ()))
        return orig_acquire(*args, **kwargs)

    tried_profiles: list[str] = []

    def fake_launcher(
        _argv: list[str],
        *,
        profile: str | None,
        **_kw: Any,
    ) -> tuple[int, str, str]:
        assert profile is not None
        tried_profiles.append(profile)
        if profile == "prof_1":
            return (1, "", "HTTP 429 RESOURCE_EXHAUSTED: Third-party quota reached")
        return (0, "Verdict: PASS\n", "")

    rer._launcher_override = fake_launcher

    with mock.patch.object(pool, "acquire", side_effect=spy_acquire):
        rc, _out, err = _run_main_in_repo(
            repo,
            fake_home,
            ["run", "--epic-dir", "demo", "--base", base, "--cli", "agy"],
        )

    assert rc == 0, err
    assert tried_profiles == ["prof_1", "prof_2"]
    assert seen_excludes[0] == set()
    assert "prof_1" in seen_excludes[1]

    leases_doc = json.loads(
        pool.leases_file_path(fake_home).read_text(encoding="utf-8")
    )
    prof1_rec = leases_doc["profiles"]["prof_1"]
    assert prof1_rec["exhausted_until"] is None
    assert "claude5h" in prof1_rec["bucket_exhausted"]
    assert prof1_rec["bucket_exhausted"]["claude5h"]["until"] is not None


def test_all_candidates_exhausted_exits_3_with_clean_tree_and_structured_ledger(
    tmp_path: Path,
) -> None:
    repo, base, fake_home = _init_epic_repo(tmp_path)
    _seed_pool(fake_home, [("prof_a", 1), ("prof_b", 2)])

    def fake_fetcher(cli: str, profile: str | None = None) -> dict[str, Any]:
        if cli == "claude":
            return {
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.04},
                "geminiWeekly": {"fraction": 0.41},
            }
        if cli == "codex":
            return {
                "status": "ACTIVE",
                "gemini5h": {"fraction": 0.50},
                "geminiWeekly": {"fraction": 0.50},
            }
        if cli == "agy" and profile == "prof_a":
            return {
                "status": "ACTIVE",
                "hasArgon": True,
                "availableModels": ["gemini-4-hydrogen-xhigh"],
                "argonWeekly": {"fraction": 0.50},
            }
        if cli == "agy" and profile == "prof_b":
            return {
                "status": "ACTIVE",
                "hasArgon": True,
                "availableModels": ["gemini-4-argon-high"],
                "argonWeekly": {"fraction": 0.50},
            }
        return {}

    rer._quota_fetcher_override = fake_fetcher
    rer._binary_resolver_override = lambda cli: (
        None if cli == "kiro" else f"/fake/bin/{cli}"
    )
    rer._preflight_override = lambda: True
    rer._resident_probe_override = lambda _prof: False

    def fake_launcher(
        argv: list[str],
        *,
        profile: str | None,
        **_kw: Any,
    ) -> tuple[int, str, str]:
        if argv[0] == "codex":
            return (1, "", "You've hit your usage limit; try again at 6:29 PM")
        if profile == "prof_b":
            return (
                1,
                "",
                "PERMISSION_DENIED: This service has been disabled in this account for violation of Terms of Service.",
            )
        raise AssertionError(f"Unexpected call: {argv}")

    rer._launcher_override = fake_launcher

    rc, _out, err = _run_main_in_repo(
        repo,
        fake_home,
        ["run", "--epic-dir", "demo", "--base", base, "--auto-quota"],
    )

    assert rc == rer.EXIT_CANDIDATES_EXHAUSTED == 3
    assert "all review provider/profile candidates exhausted" in err
    assert "claude/default: SKIPPED" in err
    assert "codex/default: FAILED at runtime (quota:" in err
    assert "kiro/default: SKIPPED (binary not found on PATH)" in err
    assert (
        "agy/prof_a: SKIPPED (model gemini-4-argon-high not in availableModels)" in err
    )
    assert "agy/prof_b: FAILED at runtime (disabled:" in err
    assert not (repo / EPIC / "review_results.md").exists()
    assert _git(repo, "status", "--porcelain") == ""


def test_explicit_cli_scopes_candidates_and_checks_quota_null_safely(
    tmp_path: Path,
) -> None:
    repo, base, fake_home = _init_epic_repo(tmp_path)
    _seed_pool(fake_home, [("prof_only", 1)])

    # Null-safe & IDLE quota checks
    ok_empty, detail_empty = rer.evaluate_provider_quota("claude", {})
    assert ok_empty is True and detail_empty == "quota_unknown"
    ok_idle, _ = rer.evaluate_provider_quota(
        "claude",
        {
            "status": "IDLE",
            "gemini5h": {"fraction": 1.0},
            "geminiWeekly": {"fraction": None},
        },
    )
    assert ok_idle is True

    # Explicit --cli claude checks quota before launching and exits 3 when spent (Obs 2242)
    launched: list[list[str]] = []

    def _record_launch(argv: list[str], **_kw: Any) -> tuple[int, str, str]:
        launched.append(list(argv))
        return (0, "Verdict: PASS\n", "")

    rer._launcher_override = _record_launch
    rer._binary_resolver_override = lambda _cli: "/fake/bin/cli"
    rer._quota_fetcher_override = lambda cli, _prof=None: (
        {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.05},
            "geminiWeekly": {"fraction": 0.80},
        }
        if cli == "claude"
        else {"status": "ACTIVE", "argonWeekly": {"fraction": 0.90}}
    )

    rc_claude, _, err_claude = _run_main_in_repo(
        repo,
        fake_home,
        ["run", "--epic-dir", "demo", "--base", base, "--cli", "claude"],
    )
    assert rc_claude == 3
    assert launched == []
    assert "claude/default: SKIPPED" in err_claude
    assert "agy/" not in err_claude

    # Explicit --cli agy loops only over agy pool profiles
    rer._preflight_override = lambda: True
    rer._resident_probe_override = lambda _prof: False
    rc_agy, _, err_agy = _run_main_in_repo(
        repo,
        fake_home,
        ["run", "--epic-dir", "demo", "--base", base, "--cli", "agy"],
    )
    assert rc_agy == 0, err_agy
    assert len(launched) == 1
    assert "prof_only" in launched[0]


def test_classification_precedence_and_prose_safety(tmp_path: Path) -> None:
    # 6a. Valid PASS / CHANGES REQUIRED quoting error tokens in stdout -> "verdict"
    prose_pass = (
        "Reviewed retry handler for HTTP 429 Too Many Requests, RESOURCE_EXHAUSTED, "
        "PERMISSION_DENIED, and 'You've hit your usage limit'.\n"
        "Verdict: PASS\n"
    )
    cls_pass = rer.classify_review_attempt(0, prose_pass, "", [])
    assert cls_pass.kind == "verdict"
    assert cls_pass.verdict == "PASS"

    prose_changes = (
        "Verdict: CHANGES REQUIRED\n"
        "- [Important] src/client.py:42 — HTTP 429 RESOURCE_EXHAUSTED retry missing\n"
    )
    cls_changes = rer.classify_review_attempt(0, prose_changes, "", [])
    assert cls_changes.kind == "verdict"
    assert cls_changes.verdict == "CHANGES REQUIRED"
    assert len(cls_changes.findings) == 1

    # 6b. Long stdout (> 8 lines) without Verdict: quoting HTTP 429 RESOURCE_EXHAUSTED -> bad_review (exit 2, no rotation)
    long_essay = "\n".join(
        [
            f"Paragraph {i}: analyzing HTTP 429 RESOURCE_EXHAUSTED handling."
            for i in range(12)
        ]
    )
    cls_long = rer.classify_review_attempt(1, long_essay, "", [])
    assert cls_long.kind == "bad_review"

    repo, base, fake_home = _init_epic_repo(tmp_path)
    rer._binary_resolver_override = lambda _cli: "/fake/bin/cli"
    rer._quota_fetcher_override = lambda _cli, _prof=None: {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.90},
        "geminiWeekly": {"fraction": 0.90},
    }
    calls_long: list[str] = []

    def _long_launch(argv: list[str], **_kw: Any) -> tuple[int, str, str]:
        calls_long.append(argv[0])
        return (1, long_essay, "")

    rer._launcher_override = _long_launch
    rc_long, _, _ = _run_main_in_repo(
        repo,
        fake_home,
        ["run", "--epic-dir", "demo", "--base", base, "--auto-quota"],
    )
    assert rc_long == 2
    assert calls_long == ["claude"]  # did NOT rotate to codex!
    assert not (repo / EPIC / "review_results.md").exists()

    # 6c. Short non-zero claude -p error on stdout -> profile_unusable (quota) -> rotates to codex!
    cls_short = rer.classify_review_attempt(1, "Credit balance is too low\n", "", [])
    assert cls_short.kind == "profile_unusable"
    assert cls_short.category == "quota"

    calls_rot: list[str] = []

    def rot_launcher(argv: list[str], **_kw: Any) -> tuple[int, str, str]:
        calls_rot.append(argv[0])
        if argv[0] == "claude":
            return (1, "Credit balance is too low\n", "")
        return (0, "Verdict: PASS\n", "")

    rer._launcher_override = rot_launcher
    rc_rot, _, _ = _run_main_in_repo(
        repo,
        fake_home,
        ["run", "--epic-dir", "demo", "--base", base, "--auto-quota"],
    )
    assert rc_rot == 0
    assert calls_rot == ["claude", "codex"]
    assert (repo / EPIC / "review_results.md").is_file()

    # 6d. Bare CHANGES REQUIRED, timeout, and tree_modified classify as stopping defects
    assert (
        rer.classify_review_attempt(
            0, "Verdict: CHANGES REQUIRED\nNo bullets.\n", "", []
        ).kind
        == "unparseable_verdict"
    )
    assert rer.classify_review_attempt(None, "", "", []).kind == "timeout"
    assert (
        rer.classify_review_attempt(0, "Verdict: PASS\n", "", ["?? rogue.txt"]).kind
        == "tree_modified"
    )


def test_completed_only_round_numbering_and_candidate_reviewer_prompt(
    tmp_path: Path,
) -> None:
    repo, base, fake_home = _init_epic_repo(tmp_path)
    r1_sha = _git(repo, "rev-parse", "HEAD")

    # Seed Round 1 (completed) + legacy Round 2 (no verdict)
    (repo / EPIC / "review_results.md").write_text(
        f"# Cross-Model Review: demo\n\n"
        f"## Round 1\n\n"
        f"- **SHA**: {r1_sha}\n"
        f"- **CLI**: claude\n"
        f"- **Model**: claude-opus-4-6\n"
        f"- **Thinking**: high\n"
        f"- **Status**: completed\n"
        f"- **Verdict**: CHANGES REQUIRED\n\n"
        f"| # | Severity | Location | Problem | Decision |\n"
        f"|---|----------|----------|---------|----------|\n"
        f"| 1 | Important | scripts/test_demo.py:1 | missing assert | fixed in next |\n\n"
        f"Raw output:\n\n```text\nVerdict: CHANGES REQUIRED\n```\n\n"
        f"## Round 2\n\n"
        f"- **SHA**: {r1_sha}\n"
        f"- **CLI**: codex\n"
        f"- **Model**: gpt-6.1-sol\n"
        f"- **Status**: no verdict\n"
        f"- **Verdict**: none\n\n"
        f"| # | Severity | Location | Problem | Decision |\n"
        f"|---|----------|----------|---------|----------|\n\n"
        f"Raw output:\n\n```text\nusage limit\n```\n",
        encoding="utf-8",
    )
    (repo / "scripts" / "test_demo.py").write_text(
        "# [DEMO-HP-01]\ndef test_demo_hp_01() -> None:\n    assert True\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Fix round 1")

    rer._binary_resolver_override = lambda _cli: "/fake/bin/cli"
    rer._quota_fetcher_override = lambda _cli, _prof=None: {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.90},
        "geminiWeekly": {"fraction": 0.90},
    }

    captured_prompts: list[tuple[str, str]] = []

    def fake_launcher(
        argv: list[str],
        *,
        stdin_text: str,
        **_kw: Any,
    ) -> tuple[int, str, str]:
        captured_prompts.append((argv[0], stdin_text))
        if argv[0] == "claude":
            return (1, "", "rate_limit_error: quota exceeded")
        return (0, "Verdict: PASS\n", "")

    rer._launcher_override = fake_launcher

    rc, _out, err = _run_main_in_repo(
        repo,
        fake_home,
        ["run", "--epic-dir", "demo", "--base", base, "--auto-quota"],
    )
    assert rc == 0, err
    assert [c[0] for c in captured_prompts] == ["claude", "codex"]
    # Both attempts must be numbered Round 2 (Delta Review), NOT Round 3 (Convergence Mode)
    for cli_name, prompt_text in captured_prompts:
        assert "Round Scope: Delta Review (Round 2)" in prompt_text
        assert "Convergence Mode" not in prompt_text
        assert f"- **Current Reviewer**: `{cli_name}`" in prompt_text


def test_adhoc_doc_and_diff_modes_use_nested_exhaustion_and_exit_3(
    tmp_path: Path,
) -> None:
    repo, base, fake_home = _init_epic_repo(tmp_path)
    rer._binary_resolver_override = lambda _cli: "/fake/bin/cli"
    rer._quota_fetcher_override = lambda _cli, _prof=None: {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.02},
        "geminiWeekly": {"fraction": 0.50},
        "creditsPool": {"fraction": 0.01, "limit": 1000.0, "remaining": 5.0},
        "argonWeekly": {"fraction": 0.01},
    }

    rc_doc, _, err_doc = _run_main_in_repo(
        repo,
        fake_home,
        [
            "run",
            "--kind",
            "principal",
            "--doc",
            f"{EPIC}/design.md",
            "--base",
            base,
            "--auto-quota",
        ],
    )
    assert rc_doc == 3
    assert "all review provider/profile candidates exhausted" in err_doc
    assert not (repo / EPIC / "principal_review.md").exists()

    rc_adhoc, _, err_adhoc = _run_main_in_repo(
        repo,
        fake_home,
        ["run", "--base", base, "--auto-quota"],
    )
    assert rc_adhoc == 3
    assert "all review provider/profile candidates exhausted" in err_adhoc
    assert not (repo / EPIC / "review_results.md").exists()


def test_pool_skip_categories_auth_model_not_offered_and_ag_run_preflight(
    tmp_path: Path,
) -> None:
    repo, base, fake_home = _init_epic_repo(tmp_path)
    _seed_pool(
        fake_home,
        [
            ("prof_resident", 1),
            ("prof_auth", 2),
            ("prof_bad_model", 3),
            ("prof_host", 4),
        ],
    )

    rer._quota_fetcher_override = lambda _cli, _prof=None: {
        "status": "ACTIVE",
        "hasArgon": True,
        "argonWeekly": {"fraction": 0.60},
        "gemini5h": {"fraction": 0.80},
    }
    rer._binary_resolver_override = lambda _cli: "/fake/bin/agy"
    rer._resident_probe_override = lambda prof: prof == "prof_resident"
    rer._preflight_override = lambda: True

    def fake_launcher(
        _argv: list[str],
        *,
        profile: str | None,
        via_ag_run: bool,
        **_kw: Any,
    ) -> tuple[int, str, str]:
        if profile == "prof_auth":
            return (1, "", "OAuth token has expired. Please sign in again.")
        if profile == "prof_bad_model":
            return (1, "", "Error: invalid model selection 'gemini-4-argon-high'")
        if profile == "prof_host":
            assert via_ag_run is False
            return (0, "Verdict: PASS\n", "")
        raise AssertionError(f"Unexpected profile {profile}")

    rer._launcher_override = fake_launcher

    out_buf, err_buf = io.StringIO(), io.StringIO()
    old_cwd = Path.cwd()
    os.chdir(repo)
    try:
        with (
            mock.patch.dict(
                os.environ,
                {
                    "HOME": str(fake_home / "antigravity_homes" / "prof_host"),
                    "REAL_HOME": str(fake_home),
                    "AGY_PROFILE": "prof_host",
                },
            ),
            contextlib.redirect_stdout(out_buf),
            contextlib.redirect_stderr(err_buf),
        ):
            rc = rer.main(["run", "--epic-dir", "demo", "--base", base, "--cli", "agy"])
    finally:
        os.chdir(old_cwd)

    assert rc == 0, err_buf.getvalue()
    leases_doc = json.loads(
        pool.leases_file_path(fake_home).read_text(encoding="utf-8")
    )
    # prof_auth marked status:AUTH_NEEDED; prof_bad_model NOT marked exhausted
    assert (
        leases_doc["profiles"]["prof_auth"]["exhausted_reason"] == "status:AUTH_NEEDED"
    )
    assert leases_doc["profiles"]["prof_bad_model"]["exhausted_until"] is None
    results_text = (repo / EPIC / "review_results.md").read_text(encoding="utf-8")
    assert "- **Profile**: pool" in results_text
    assert "prof_host" not in results_text
    assert "Profile: prof_host" in _candidate_log_lines(repo)


def test_catalogue_model_aliases_resolve_and_pass_agy_profile_offers_model(
    tmp_path: Path,
) -> None:
    repo, base, fake_home = _init_epic_repo(tmp_path)
    _seed_pool(fake_home, [("prof_entitled", 1)])

    assert not hasattr(rer, "_REL_DURATION_RE")

    # Direct resolution checks against personas.default.json catalogue
    assert (
        rer._resolve_model_alias(repo, fake_home, "agy", "argon")
        == "gemini-4-argon-high"
    )
    assert (
        rer._resolve_model_alias(repo, fake_home, "agy", "argon", "xhigh")
        == "gemini-4-argon-high"
    )
    assert (
        rer._resolve_model_alias(repo, fake_home, "agy", "orchestrator-argon")
        == "gemini-pro-orchestrator-g1-pro"
    )
    assert (
        rer._resolve_model_alias(repo, fake_home, "codex", "codex-gpt") == "gpt-6.1-sol"
    )
    # Cross-CLI mismatch and raw unknown model IDs pass through verbatim
    assert rer._resolve_model_alias(repo, fake_home, "agy", "codex-gpt") == "codex-gpt"
    assert (
        rer._resolve_model_alias(repo, fake_home, "codex", "gpt-5.4-custom")
        == "gpt-5.4-custom"
    )

    entitled_payload = {
        "status": "ACTIVE",
        "hasArgon": True,
        "availableModels": [
            "gemini-4-argon-high",
            "gemini-pro-orchestrator-g1-pro",
        ],
        "argonWeekly": {"fraction": 0.80},
        "gemini5h": {"fraction": 0.90},
    }
    assert pool.agy_profile_offers_model(
        entitled_payload,
        rer._resolve_model_alias(repo, fake_home, "agy", "argon"),
    ) == (True, "")
    assert pool.agy_profile_offers_model(
        entitled_payload,
        rer._resolve_model_alias(repo, fake_home, "agy", "orchestrator-argon"),
    ) == (True, "")

    # End-to-end runs with --cli agy --model argon, --cli agy --model orchestrator-argon,
    # and --cli codex --model codex-gpt pass availableModels gating and launch concrete IDs.
    rer._quota_fetcher_override = lambda cli, _prof=None: (
        entitled_payload
        if cli == "agy"
        else {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.85},
            "geminiWeekly": {"fraction": 0.85},
        }
    )
    rer._binary_resolver_override = lambda cli: f"/fake/bin/{cli}"
    rer._preflight_override = lambda: True
    rer._resident_probe_override = lambda _prof: False

    launched_argvs: list[list[str]] = []

    def _capture_launch(argv: list[str], **_kw: Any) -> tuple[int, str, str]:
        launched_argvs.append(list(argv))
        return (0, "Verdict: PASS\n", "")

    rer._launcher_override = _capture_launch

    for cli_arg, alias_arg, expected_model, expected_thinking in (
        ("agy", "argon", "gemini-4-argon-high", "high"),
        ("agy", "orchestrator-argon", "gemini-pro-orchestrator-g1-pro", "none"),
        ("codex", "codex-gpt", "gpt-6.1-sol", "high"),
    ):
        (repo / EPIC / "review_results.md").unlink(missing_ok=True)
        launched_argvs.clear()
        rc, _out, err = _run_main_in_repo(
            repo,
            fake_home,
            [
                "run",
                "--epic-dir",
                "demo",
                "--base",
                base,
                "--cli",
                cli_arg,
                "--model",
                alias_arg,
            ],
        )
        assert rc == 0, f"{cli_arg}/{alias_arg} failed: {err}"
        assert len(launched_argvs) == 1
        assert expected_model in launched_argvs[0]
        assert alias_arg not in launched_argvs[0]
        saved = (repo / EPIC / "review_results.md").read_text(encoding="utf-8")
        assert f"- **Model**: {expected_model}" in saved
        assert f"- **Thinking**: {expected_thinking}" in saved


def test_evaluate_provider_quota_prefixes_kiro_and_agy_quota_failures() -> None:
    ok_kiro, det_kiro = rer.evaluate_provider_quota(
        "kiro",
        {
            "status": "ACTIVE (KIRO PRO+)",
            "creditsPool": {"fraction": 0.01, "limit": 1000.0, "remaining": 5.0},
        },
    )
    assert ok_kiro is False
    assert det_kiro.startswith("quota:")

    ok_kiro_login, det_kiro_login = rer.evaluate_provider_quota(
        "kiro",
        {
            "status": "NEED_LOGIN",
            "creditsPool": {"fraction": 0.0, "limit": 1000.0, "remaining": 0.0},
        },
    )
    assert ok_kiro_login is False
    assert "quota" not in det_kiro_login.lower()

    ok_agy_cld, det_agy_cld = rer.evaluate_provider_quota(
        "agy",
        {"status": "ACTIVE", "claude5h": {"fraction": 0.02}},
        model_id="claude-opus-5-5-high",
    )
    assert ok_agy_cld is False
    assert det_agy_cld.startswith("quota:")

    ok_agy_arg, det_agy_arg = rer.evaluate_provider_quota(
        "agy",
        {"status": "ACTIVE", "hasArgon": True, "argonWeekly": {"fraction": 0.02}},
        model_id="gemini-4-argon-high",
    )
    assert ok_agy_arg is False
    assert det_agy_arg.startswith("quota:")
