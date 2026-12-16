"""Phase 1A TDD suite: Cluster C1 (External Review & Triage) + #2290 (Streaming Dispatch Logs)."""

from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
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
import dev_config  # noqa: E402
import persona_config as pc  # noqa: E402
import run_external_review as rer  # noqa: E402

EPIC = ".devtool/epic/demo"
HLD = "# Demo\n\nIntegration test roots: scripts/\n\nIntegration results: true -> build/demo.xml\n"
SCENARIOS = (
    "# Scenarios\n\n```gherkin\n"
    "Scenario: [DEMO-HP-01] [Tier C - Integration] Demo\n  Given a demo\n```\n"
)
THRESHOLDS = {
    "5h_min_fraction": 0.15,
    "7d_min_fraction": 0.02,
    "agy_argon_min_fraction": 0.10,
}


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


def _seed_pool(real_home: Path, profiles: list[tuple[str, int]]) -> None:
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
                "agy_extra_args": [],
            }
        ),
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


def _run_rer_in_repo(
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


# ---------------------------------------------------------------------------
# 1. Antigravity Eligibility Rejection, Priority Ranking & --profile Pinning
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "err_msg",
    [
        "error: Eligibility check failed: Your current account is not eligible for Antigravity. Verify your account to continue.",
        "Account is NOT ELIGIBLE FOR ANTIGRAVITY on this tier.",
        "Action required: verify your account in browser to continue.",
    ],
)
def test_agy_eligibility_patterns_classified_profile_unusable_and_rotate(
    tmp_path: Path, err_msg: str
) -> None:
    cls = rer.classify_review_attempt(1, "", err_msg, [])
    assert cls.kind == "profile_unusable"
    assert cls.category in ("disabled", "auth")
    assert pc.classify_dispatch_failure(1, "", err_msg) == "model_unavailable"
    assert pool.is_ineligible_account_error(err_msg) is True

    repo, base, fake_home = _init_epic_repo(tmp_path)
    (repo / EPIC / "demo.md").write_text(
        HLD + "\n- **Design model**: claude-opus-5-5\n", encoding="utf-8"
    )
    _git(repo, "add", f"{EPIC}/demo.md")
    _git(repo, "commit", "-q", "-m", "Declare non-google design model")
    _seed_pool(fake_home, [("p1_ineligible", 1), ("p2_good", 1)])
    (fake_home / ".d3nexus" / "personas.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "overrides": {
                    "programmer": {"model": "claude-opus", "effort": "high"},
                },
            }
        ),
        encoding="utf-8",
    )

    rer._quota_fetcher_override = lambda _cli, _prof=None: {
        "status": "ACTIVE",
        "hasArgon": True,
        "argonWeekly": {"fraction": 0.80},
        "gemini5h": {"fraction": 0.85},
    }
    rer._binary_resolver_override = lambda cli: f"/fake/bin/{cli}"
    rer._preflight_override = lambda: True
    rer._resident_probe_override = lambda _prof: False

    tried: list[str] = []

    def fake_launcher(
        _argv: list[str], *, profile: str | None, **_kw: Any
    ) -> tuple[int, str, str]:
        tried.append(str(profile))
        if profile == "p1_ineligible":
            return (1, "", err_msg)
        return (0, "Verdict: PASS\n", "")

    rer._launcher_override = fake_launcher
    rc, _out, err = _run_rer_in_repo(
        repo,
        fake_home,
        [
            "run",
            "--epic-dir",
            "demo",
            "--base",
            base,
            "--auto-quota",
            "--provider-priority",
            "agy,codex",
        ],
    )
    assert rc == 0, err
    assert tried == ["p1_ineligible", "p2_good"]
    leases_doc = json.loads(
        pool.leases_file_path(fake_home).read_text(encoding="utf-8")
    )
    assert leases_doc["profiles"]["p1_ineligible"]["exhausted_until"] is not None


def test_max_headroom_ranks_by_priority_probed_status_headroom_and_pool_order(
    tmp_path: Path,
) -> None:
    _seed_pool(
        tmp_path,
        [
            ("p1_low", 1),
            ("p1_unprobed", 1),
            ("p1_high", 1),
            ("p3_highest", 3),
        ],
    )
    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    payloads: dict[str, dict[str, Any]] = {
        "p1_low": {
            "status": "ACTIVE",
            "hasArgon": True,
            "argonWeekly": {"fraction": 0.40},
        },
        # Unprobed / cold cache (quota: null -> empty dict)
        "p1_unprobed": {},
        "p1_high": {
            "status": "ACTIVE",
            "hasArgon": True,
            "argonWeekly": {"fraction": 0.75},
        },
        # Priority 3 has 99% headroom, but priority=1 probed accounts MUST beat priority=3!
        "p3_highest": {
            "status": "ACTIVE",
            "hasArgon": True,
            "argonWeekly": {"fraction": 0.99},
        },
    }

    order: list[str] = []
    excluded: set[str] = set()
    for idx in range(4):
        acq = pool.acquire(
            f"rev-{idx}",
            real_home=tmp_path,
            quota_pool="argonWeekly",
            thresholds=THRESHOLDS,
            fetcher=lambda p: payloads[p],
            resident_probe=lambda _p: False,
            now=now,
            exclude_profiles=excluded,
            required_model="gemini-4-argon-high",
            selection_strategy="max_headroom",
        )
        assert acq.profile is not None
        order.append(acq.profile)
        excluded.add(acq.profile)
        pool.release(acq.owner_id, real_home=tmp_path, now=now)

    assert order == ["p1_high", "p1_low", "p1_unprobed", "p3_highest"]


def test_explicit_agy_profile_pinning_in_review_config_and_cli(
    tmp_path: Path,
) -> None:
    repo, base, fake_home = _init_epic_repo(tmp_path)
    _seed_pool(fake_home, [("alpha", 1), ("trananh", 2)])

    # 1. dev_config.py review set agy --profile trananh (without --model preserves default model)
    old_env = {k: os.environ.get(k) for k in ("HOME", "REAL_HOME", "AGY_PROFILE")}
    os.environ["HOME"] = str(fake_home)
    os.environ["REAL_HOME"] = str(fake_home)
    os.environ["AGY_PROFILE"] = ""
    try:
        assert (
            dev_config.main(
                [
                    "--project-root",
                    str(repo),
                    "review",
                    "set",
                    "agy",
                    "--profile",
                    "trananh",
                    "--scope",
                    "global",
                ]
            )
            == 0
        )
        resolved_cfg = pc.resolve_review_config(repo, real_home=fake_home)
        assert resolved_cfg.providers["agy"].profile == "trananh"
        assert resolved_cfg.providers["agy"].model == "argon"

        # Non-agy provider rejects --profile
        assert (
            dev_config.main(
                [
                    "--project-root",
                    str(repo),
                    "review",
                    "set",
                    "claude",
                    "--model",
                    "claude-opus",
                    "--profile",
                    "trananh",
                ]
            )
            == 1
        )
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    # 2. Configured agy profile ("trananh") is tried FIRST even though "alpha" has priority=1 and higher headroom,
    #    then falls back to "alpha" if "trananh" fails with runtime quota!
    rer._quota_fetcher_override = lambda _cli, prof=None: {
        "status": "ACTIVE",
        "hasArgon": True,
        "argonWeekly": {"fraction": 0.95 if prof == "alpha" else 0.50},
        "gemini5h": {"fraction": 0.90},
    }
    rer._binary_resolver_override = lambda cli: f"/fake/bin/{cli}"
    rer._preflight_override = lambda: True
    rer._resident_probe_override = lambda _prof: False

    tried_cfg: list[str] = []

    def launcher_cfg(
        _argv: list[str], *, profile: str | None, **_kw: Any
    ) -> tuple[int, str, str]:
        tried_cfg.append(str(profile))
        if profile == "trananh":
            return (1, "", "RESOURCE_EXHAUSTED: Individual quota reached")
        return (0, "Verdict: PASS\n", "")

    rer._launcher_override = launcher_cfg
    rc_cfg, _, err_cfg = _run_rer_in_repo(
        repo,
        fake_home,
        ["run", "--epic-dir", "demo", "--base", base, "--cli", "agy"],
    )
    assert rc_cfg == 0, err_cfg
    assert tried_cfg == ["trananh", "alpha"]

    # 3. Explicit CLI --profile pins strictly to that profile (no fallback to alpha)
    pool.clear_exhausted(real_home=fake_home)
    (repo / EPIC / "review_results.md").unlink(missing_ok=True)
    tried_pin: list[str] = []

    def launcher_pin(
        _argv: list[str], *, profile: str | None, **_kw: Any
    ) -> tuple[int, str, str]:
        tried_pin.append(str(profile))
        return (1, "", "RESOURCE_EXHAUSTED: Individual quota reached")

    rer._launcher_override = launcher_pin
    rc_pin, _, err_pin = _run_rer_in_repo(
        repo,
        fake_home,
        [
            "run",
            "--epic-dir",
            "demo",
            "--base",
            base,
            "--cli",
            "agy",
            "--profile",
            "trananh",
        ],
    )
    assert rc_pin == 3, err_pin
    assert tried_pin == ["trananh"]

    # Reject --profile with non-agy --cli
    rc_bad_cli, _, err_bad_cli = _run_rer_in_repo(
        repo,
        fake_home,
        [
            "run",
            "--epic-dir",
            "demo",
            "--base",
            base,
            "--cli",
            "claude",
            "--profile",
            "trananh",
        ],
    )
    assert rc_bad_cli == 2
    assert "--profile" in err_bad_cli


# ---------------------------------------------------------------------------
# 2. Triage Gate Status: completed Guard (#2085, #2238)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status_val", "verdict_val"),
    [
        ("no verdict", "none"),
        ("incomplete", "PASS"),
        ("completed", "none"),
        ("discarded: tree modified (foo.py)", "PASS"),
    ],
)
def test_triage_gate_status_completed_and_valid_verdict_guard(
    tmp_path: Path, status_val: str, verdict_val: str
) -> None:
    repo, _base, fake_home = _init_epic_repo(tmp_path)
    (repo / EPIC / "principal_review.md").write_text(
        "# Principal Review: demo\n\n"
        "## Round 1\n\n"
        "- **SHA**: 1111111\n"
        "- **CLI**: codex\n"
        "- **Model**: gpt-6.1-sol\n"
        "- **Thinking**: high\n"
        "- **Kind**: principal\n"
        f"- **Status**: {status_val}\n"
        f"- **Verdict**: {verdict_val}\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|----------|----------|---------|----------|\n\n"
        "Raw output:\n\n```text\nusage limit reached\n```\n",
        encoding="utf-8",
    )

    rc, out, _err = _run_rer_in_repo(
        repo, fake_home, ["triage", "--kind", "principal", "--epic-dir", "demo"]
    )
    assert rc == 2
    assert "- **Action**: REVIEW_INCOMPLETE_RERUN" in out
    assert status_val in out
    assert "AUTO_PASS_CLEAN" not in out
    assert "AUTO_PASS_FINAL_MINOR_SWEEP" not in out


# ---------------------------------------------------------------------------
# 3. Parser Hardening, Deduplication, binary_missing, Timeout, record-decision
# ---------------------------------------------------------------------------


def test_parser_normalizes_verdict_fail_and_parses_header_keyed_tables() -> None:
    raw_out = (
        "## Architectural Review\n\n"
        "| # | Severity | Tag | Location | Problem | Proposed action |\n"
        "|---|----------|-----|----------|---------|-----------------|\n"
        "| 1 | Critical | P2 | `src/config.py:12` | Missing `AppConfig.max_jobs` field | Add `max_jobs: int = 4` to `AppConfig` |\n"
        "| 2 | Minor | P1 | `docs/design.md:40` | Stale step count label | Update 7 to 5 |\n\n"
        "Verdict: FAIL\n"
    )
    cls = rer.classify_review_attempt(0, raw_out, "", [])
    assert cls.kind == "verdict"
    assert cls.verdict == "CHANGES REQUIRED"
    assert len(cls.findings) == 2
    assert cls.findings[0][0] == "Critical"
    assert cls.findings[0][1] == "src/config.py:12"
    assert "Missing `AppConfig.max_jobs` field" in cls.findings[0][2]
    assert "Proposed: Add `max_jobs: int = 4` to `AppConfig`" in cls.findings[0][2]
    assert cls.findings[1][0] == "Minor"


def test_deduplicate_repeated_verdict_blocks_across_providers(tmp_path: Path) -> None:
    repo, base, fake_home = _init_epic_repo(tmp_path)
    repeated_block = (
        "Verdict: CHANGES REQUIRED\n"
        "- [Important] src/a.py:10 — Missing null check. Proposed: guard None\n"
        "- [Minor] src/b.py:20 — Unused import. Proposed: remove import\n"
    )
    double_output = (
        "### Detailed Findings\n\n"
        + repeated_block
        + "\n### Concluding Summary\n\n"
        + repeated_block
    )

    rer._binary_resolver_override = lambda _cli: "/fake/bin/claude"
    rer._quota_fetcher_override = lambda _cli, _prof=None: {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.90},
        "geminiWeekly": {"fraction": 0.90},
    }
    rer._launcher_override = lambda *_a, **_kw: (0, double_output, "")

    rc, _out, err = _run_rer_in_repo(
        repo,
        fake_home,
        ["run", "--epic-dir", "demo", "--base", base, "--cli", "claude"],
    )
    assert rc == 1, err
    saved = (repo / EPIC / "review_results.md").read_text(encoding="utf-8")
    rows = rer.finding_rows(rer.rounds_in(saved)[0][1])
    assert len(rows) == 2
    assert rows[0][1] == "Important"
    assert rows[1][1] == "Minor"


def test_restrict_binary_missing_to_exit_127_and_warn_empty_base_diff(
    tmp_path: Path,
) -> None:
    # 30k-char reviewer transcript with zsh:1: command not found in stderr MUST NOT be binary_missing
    big_transcript = (
        "Inspecting repository artefacts and running read-only probes...\n" * 600
        + "Which commit range should I review?\n"
    )
    cls_transcript = rer.classify_review_attempt(
        0, big_transcript, "zsh:1: command not found: -v\n", []
    )
    assert cls_transcript.kind == "bad_review"
    assert cls_transcript.category != "binary_missing"

    cls_nonzero_transcript = rer.classify_review_attempt(
        1, big_transcript, "zsh:1: command not found: rg\n", []
    )
    assert cls_nonzero_transcript.kind == "bad_review"
    assert cls_nonzero_transcript.category != "binary_missing"

    # Real launcher exit 127 with empty stdout IS binary_missing
    cls_127 = rer.classify_review_attempt(
        127, "", "CLI binary 'codex' not found on PATH", []
    )
    assert cls_127.kind == "profile_unusable"
    assert cls_127.category == "binary_missing"

    # --base HEAD warns on empty diff and injects non-interactive guidance
    repo, _base, fake_home = _init_epic_repo(tmp_path)
    rer._binary_resolver_override = lambda _cli: "/fake/bin/codex"
    rer._quota_fetcher_override = lambda _cli, _prof=None: {
        "status": "ACTIVE",
        "gemini5h": {"fraction": 0.90},
        "geminiWeekly": {"fraction": 0.90},
    }
    captured_prompt: list[str] = []

    def capture_launch(
        _argv: list[str], *, stdin_text: str, **_kw: Any
    ) -> tuple[int, str, str]:
        captured_prompt.append(stdin_text)
        return (0, "Verdict: PASS\n", "")

    rer._launcher_override = capture_launch
    rc, _out, err = _run_rer_in_repo(
        repo,
        fake_home,
        ["run", "--epic-dir", "demo", "--base", "HEAD", "--cli", "codex"],
    )
    assert rc == 0
    assert "empty" in err.lower() or "resolves to" in err.lower()
    assert "non-interactive" in captured_prompt[0].lower()


def test_auto_quota_rotates_on_single_candidate_timeout(tmp_path: Path) -> None:
    repo, base, fake_home = _init_epic_repo(tmp_path)
    (repo / EPIC / "demo.md").write_text(
        HLD + "\n- **Design model**: claude-opus-5-5\n", encoding="utf-8"
    )
    _git(repo, "add", f"{EPIC}/demo.md")
    _git(repo, "commit", "-q", "-m", "Declare non-google design model")
    _seed_pool(fake_home, [("hau", 1)])
    (fake_home / ".d3nexus" / "personas.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "overrides": {
                    "programmer": {"model": "claude-opus", "effort": "high"},
                },
            }
        ),
        encoding="utf-8",
    )

    rer._binary_resolver_override = lambda cli: f"/fake/bin/{cli}"
    rer._preflight_override = lambda: True
    rer._resident_probe_override = lambda _prof: False
    rer._quota_fetcher_override = lambda _cli, _prof=None: {
        "status": "ACTIVE",
        "hasArgon": True,
        "argonWeekly": {"fraction": 0.80},
        "gemini5h": {"fraction": 0.80},
        "geminiWeekly": {"fraction": 0.80},
    }

    calls: list[tuple[str, str | None]] = []

    def fake_launcher(
        argv: list[str], *, profile: str | None, **_kw: Any
    ) -> tuple[int | None, str, str]:
        prov = "agy" if argv[0] == "zsh" else argv[0]
        calls.append((prov, profile))
        if prov == "agy":
            return (None, "partial workflow hang...", "")
        return (0, "Verdict: PASS\n", "")

    rer._launcher_override = fake_launcher
    rc, _out, err = _run_rer_in_repo(
        repo,
        fake_home,
        [
            "run",
            "--epic-dir",
            "demo",
            "--base",
            base,
            "--auto-quota",
            "--provider-priority",
            "agy,codex",
            "--timeout",
            "5",
        ],
    )
    assert rc == 0, err
    assert calls == [("agy", "hau"), ("codex", "default")]
    leases_doc = json.loads(
        pool.leases_file_path(fake_home).read_text(encoding="utf-8")
    )
    assert leases_doc["profiles"]["hau"]["leases"] == []


def test_record_decision_subcommand_rewrites_cells_safely_and_verifies_head(
    tmp_path: Path,
) -> None:
    repo, _base, fake_home = _init_epic_repo(tmp_path)
    results_file = repo / EPIC / "review_results.md"
    results_file.write_text(
        "# Cross-Model Review: demo\n\n"
        "## Round 1\n\n"
        "- **SHA**: 1111111\n"
        "- **CLI**: claude\n"
        "- **Model**: opus\n"
        "- **Thinking**: high\n"
        "- **Status**: completed\n"
        "- **Verdict**: CHANGES REQUIRED\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|----------|----------|---------|----------|\n"
        r"| 1 | Important | scripts/test_demo.py:2 | use `a \| b` union |  |" + "\n"
        "| 2 | Important | scripts/test_demo.py:3 | missing assert |  |\n\n"
        "Raw output:\n\n```text\n## Round 1\n| 1 | Important | untouched | raw |  |\n```\n",
        encoding="utf-8",
    )
    _git(repo, "add", str(results_file))
    _git(repo, "commit", "-q", "-m", "Record round 1")

    # --require-epic-head fails when HEAD only touched review_results.md
    rc_refuse, _, err_refuse = _run_rer_in_repo(
        repo,
        fake_home,
        [
            "record-decision",
            "--epic-dir",
            "demo",
            "--round",
            "1",
            "--finding",
            "all",
            "--decision",
            "fixed in HEAD",
            "--require-epic-head",
        ],
    )
    assert rc_refuse == 2
    assert "HEAD" in err_refuse

    # Now make a real code fix commit and record decisions with --require-epic-head
    (repo / "scripts" / "test_demo.py").write_text(
        "# [DEMO-HP-01]\ndef test_demo_hp_01() -> None:\n    assert (1 | 2) == 3\n",
        encoding="utf-8",
    )
    _git(repo, "add", "scripts/test_demo.py")
    _git(repo, "commit", "-q", "-m", "[DEMO] Fix assertions")
    fix_sha7 = _git(repo, "rev-parse", "--short", "HEAD")

    rc_ok, _, err_ok = _run_rer_in_repo(
        repo,
        fake_home,
        [
            "record-decision",
            "--epic-dir",
            "demo",
            "--round",
            "1",
            "--finding",
            "1",
            "--decision",
            f"fixed in {fix_sha7}",
            "--require-epic-head",
        ],
    )
    assert rc_ok == 0, err_ok

    rc_ok2, _, err_ok2 = _run_rer_in_repo(
        repo,
        fake_home,
        [
            "record-decision",
            "--epic-dir",
            "demo",
            "--round",
            "1",
            "--finding",
            "2",
            "--decision",
            "dismissed: verified with pipe | char",
        ],
    )
    assert rc_ok2 == 0, err_ok2

    # Check must pass (0 undecided, 0 unreadable rows!) and fenced raw output stays untouched
    rc_chk, chk_out, _ = _run_rer_in_repo(
        repo, fake_home, ["check", "--epic-dir", "demo"]
    )
    assert rc_chk == 0, chk_out
    updated_md = results_file.read_text(encoding="utf-8")
    assert f"fixed in {fix_sha7}" in updated_md
    assert r"dismissed: verified with pipe \| char" in updated_md
    assert "| 1 | Important | untouched | raw |  |" in updated_md


# ---------------------------------------------------------------------------
# 4. #2287 Reinforcement: Prompt Guard, <SUBAGENT-STOP>, and Process Watchdog
# ---------------------------------------------------------------------------


def test_nested_subagent_and_workflow_watchdog_and_skill_subagent_stop(
    tmp_path: Path,
) -> None:
    for skill_rel in (
        "skills/principal-review/SKILL.md",
        "skills/cross-model-review/SKILL.md",
    ):
        skill_text = (REPO_ROOT / skill_rel).read_text(encoding="utf-8")
        assert "<SUBAGENT-STOP>" in skill_text
        assert "D3NEXUS_EXTERNAL_REVIEW" in skill_text

    for prompt_rel in (
        "skills/dev-implementation/references/external-review-prompt.md",
        "skills/principal-review/references/principal-review-prompt.md",
    ):
        p_text = (REPO_ROOT / prompt_rel).read_text(encoding="utf-8")
        assert "run_workflow" in p_text
        assert "invoke_subagent" in p_text

    child_env = rer._build_child_env(["agy", "--sandbox"])
    assert child_env.get("D3NEXUS_EXTERNAL_REVIEW") == "1"

    # Real subprocess watchdog test: parent spawns a nested runaway `run_workflow` child;
    # watchdog kills the nested child so parent unblocks and emits Verdict: PASS!
    nested_pid_file = tmp_path / "nested.pid"
    parent_script = tmp_path / "fake_reviewer.py"
    parent_script.write_text(
        f"import subprocess, sys, time\n"
        f"child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30) # run_workflow subagent'])\n"
        f"open({str(nested_pid_file)!r}, 'w').write(str(child.pid))\n"
        f"child.wait()\n"
        f"print('Verdict: PASS')\n",
        encoding="utf-8",
    )

    old_poll = getattr(rer, "_WATCHDOG_POLL_SECONDS", 0.5)
    rer._WATCHDOG_POLL_SECONDS = 0.05
    try:
        t0 = time.monotonic()
        code, out, _err = rer._spawn_managed_process(
            [sys.executable, str(parent_script)],
            root=tmp_path,
            env=dict(os.environ, D3NEXUS_EXTERNAL_REVIEW="1"),
            timeout=10,
            prompt="review",
        )
        elapsed = time.monotonic() - t0
    finally:
        rer._WATCHDOG_POLL_SECONDS = old_poll

    assert code == 0
    assert "Verdict: PASS" in out
    assert elapsed < 5.0
    assert nested_pid_file.is_file()


# ---------------------------------------------------------------------------
# 5. #2288 Reinforcement: Anchored SHARED_CONTRACT_CONFLICT + CW-* Exemption
# ---------------------------------------------------------------------------


def test_anchored_shared_contract_conflict_and_cw_spec_exemption(
    tmp_path: Path,
) -> None:
    # 1. Substring in test filename MUST NOT trigger SHARED_CONTRACT_CONFLICT
    e2e_row = [
        "9",
        "Important",
        "apps/learning-web/tests/e2e/shared-contracts-freeze.e2e.spec.ts:530",
        "flaky selector timeout in shared-contracts-freeze spec",
        "",
    ]
    assert rer.is_shared_contract_conflict(e2e_row) is False

    # 2. Canonical shared-contracts/ path DOES trigger when unapproved
    contract_row = [
        "1",
        "Important",
        "shared-contracts/lyrics-sync/api_contract.md:42",
        "missing optional field under CW-02",
        "",
    ]
    assert rer.is_shared_contract_conflict(contract_row) is True

    repo, _base, fake_home = _init_epic_repo(tmp_path)
    (repo / EPIC / "review_results.md").write_text(
        "# Cross-Model Review: demo\n\n"
        "## Round 1\n\n"
        "- **SHA**: 1111111\n"
        "- **CLI**: claude\n"
        "- **Model**: opus\n"
        "- **Thinking**: high\n"
        "- **Status**: completed\n"
        "- **Verdict**: CHANGES REQUIRED\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|----------|----------|---------|----------|\n"
        "| 1 | Important | shared-contracts/lyrics-sync/api_contract.md:42 | missing optional field under CW-02 |  |\n\n"
        "Raw output:\n\n```text\nVerdict: CHANGES REQUIRED\n```\n",
        encoding="utf-8",
    )

    # Unapproved -> CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)
    rc_halt, out_halt, _ = _run_rer_in_repo(
        repo, fake_home, ["triage", "--epic-dir", "demo"]
    )
    assert rc_halt == 0
    assert "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)" in out_halt

    # Approved in Gate 1 Spec CW-* table and/or HLD Shared Contract Impact -> exempted (AUTO_FIX_ELIGIBLE)!
    spec_dir = repo / "docs" / "superpowers" / "specs"
    spec_dir.mkdir(parents=True, exist_ok=True)
    (spec_dir / "2026-12-06-demo-design.md").write_text(
        "# Demo Spec\n\n"
        "## Contract Watch\n\n"
        "| ID | Target | Status |\n"
        "|----|--------|--------|\n"
        "| CW-02 | `shared-contracts/lyrics-sync/api_contract.md` | Approved in-scope |\n",
        encoding="utf-8",
    )
    rc_exempt, out_exempt, _ = _run_rer_in_repo(
        repo, fake_home, ["triage", "--epic-dir", "demo"]
    )
    assert rc_exempt == 0
    assert "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)" not in out_exempt
    assert "- **Action**: AUTO_FIX_ELIGIBLE" in out_exempt


# ---------------------------------------------------------------------------
# 6. #2290: dev_config.py dispatch --log Line-Buffered Real-Time Streaming
# ---------------------------------------------------------------------------


def test_dev_config_dispatch_streams_log_incrementally_in_real_time(
    tmp_path: Path,
) -> None:
    repo, _base, fake_home = _init_epic_repo(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prompt_file = tmp_path / "prompt.md"
    prompt_file.write_text("Fix finding #1\n", encoding="utf-8")
    log_file = tmp_path / "logs" / "dispatch_stream.log"

    # Configure programmer to use codex so it runs our fake codex executable via Popen
    (fake_home / ".d3nexus").mkdir(parents=True, exist_ok=True)
    (fake_home / ".d3nexus" / "personas.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "overrides": {
                    "programmer": {"model": "codex-gpt", "effort": "high"},
                },
            }
        ),
        encoding="utf-8",
    )

    fake_codex = bin_dir / "codex"
    fake_codex.write_text(
        f"#!{sys.executable}\n"
        "import sys, time\n"
        "_ = sys.stdin.read()\n"
        "print('STREAM_STEP_1_LIVE', flush=True)\n"
        "sys.stderr.write('STREAM_ERR_1_LIVE\\n')\n"
        "sys.stderr.flush()\n"
        "time.sleep(0.5)\n"
        "print('STREAM_STEP_2_DONE', flush=True)\n",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)

    midrun_snapshots: list[str] = []
    done_event = threading.Event()

    def observer() -> None:
        deadline = time.monotonic() + 3.0
        while not done_event.is_set() and time.monotonic() < deadline:
            if log_file.is_file():
                txt = log_file.read_text(encoding="utf-8")
                if "STREAM_STEP_1_LIVE" in txt and "STREAM_STEP_2_DONE" not in txt:
                    midrun_snapshots.append(txt)
                    return
            time.sleep(0.03)

    obs_thread = threading.Thread(target=observer, daemon=True)
    obs_thread.start()
    try:
        env = dict(os.environ)
        env["HOME"] = str(fake_home)
        env["REAL_HOME"] = str(fake_home)
        env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS_DIR / "dev_config.py"),
                "dispatch",
                "--persona",
                "programmer",
                "--mode",
                "write",
                "--prompt-file",
                str(prompt_file),
                "--cwd",
                str(repo),
                "--log",
                str(log_file),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    finally:
        done_event.set()
        obs_thread.join(timeout=2.0)

    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["status"] == "ok"
    assert len(midrun_snapshots) >= 1, (
        "Expected --log to contain dispatch-profile header and STREAM_STEP_1_LIVE BEFORE child exited"
    )
    assert midrun_snapshots[0].startswith("dispatch-profile:")
    final_log = log_file.read_text(encoding="utf-8")
    assert "STREAM_STEP_1_LIVE" in final_log
    assert "STREAM_ERR_1_LIVE" in final_log
    assert "STREAM_STEP_2_DONE" in final_log
    assert "agy-exit=0" in final_log
