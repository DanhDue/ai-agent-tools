"""Integration tests for Unit 2 of dispatch_truthfulness: an agy reviewer that is refused a tool is a refusal, not a bad review."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DEV_IMPL_SCRIPTS = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
for _p in (str(DEV_IMPL_SCRIPTS), str(REPO_ROOT / "scripts"), str(REPO_ROOT / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

AMBIENT_GIT = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
REFUSAL_LINE = 'jetski: no output produced — a tool required the "command" permission'
REFUSAL_REASON = "agy refused a tool in plan mode"
RUNTIME_ENTRY = (
    rf"agy/\S+: FAILED at runtime \(permission_denied_plan_mode: {REFUSAL_REASON}\)"
)
_OVERRIDES = (
    "_pool_override",
    "_quota_fetcher_override",
    "_launcher_override",
    "_preflight_override",
    "_binary_resolver_override",
    "_resident_probe_override",
)
_PRINCIPAL = ("run", "--kind", "principal", "--epic-dir", "demo", "--base", "main")


def _mrtr() -> Any:
    import test_mrtr_cross_family_routing_integration as mrtr

    return mrtr


def _rer() -> Any:
    import run_external_review as rer

    return rer


@pytest.fixture(autouse=True)
def _isolated_env_and_hooks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for var in (*AMBIENT_GIT, "AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    try:
        yield home
    finally:
        rer = _rer()
        for attr in _OVERRIDES:
            if hasattr(rer, attr):
                setattr(rer, attr, None)


def _install_launcher(
    reply_for: Callable[[str], tuple[int | None, str, str]],
) -> list[tuple[str, str]]:
    """Stub every provider; `reply_for(provider)` returns `(code, out, err)`. Returns `(provider, prompt)` per attempt."""
    mrtr = _mrtr()
    mrtr._install_stubs()
    attempts: list[tuple[str, str]] = []

    def launcher(
        argv: Sequence[str], *, stdin_text: str = "", **_kw: Any
    ) -> tuple[int | None, str, str]:
        provider = mrtr._provider_from_argv(argv)
        attempts.append((provider, stdin_text))
        return reply_for(provider)

    _rer()._launcher_override = launcher
    return attempts


def _refusing_agy(provider: str) -> tuple[int | None, str, str]:
    if provider == "agy":
        return (0, "", REFUSAL_LINE + "\n")
    return (0, _mrtr().PASS_REPLY, "")


def _critic_reply(head: str) -> str:
    fields = {
        "candidate_sha": head,
        "position": "no-objection",
        "strongest_objection": "none that blocks the change",
        "assumptions_introduced": [],
        "maintainability_cost": "none material",
        "simpler_alternative": "none",
        "would_a_stranger_understand": "yes",
        "stranger_missing": "none",
    }
    return f"Reviewed the change.\n\n```json\n{json.dumps(fields, indent=2)}\n```\n"


def test_dtf_hp_02_agy_prompt_starts_with_the_tool_prohibition_and_others_do_not(
    tmp_path: Path,
) -> None:
    """[DTF-HP-02] [Tier C - Integration] every agy review prompt starts with the tool prohibition and no other prompt changes."""
    import _dispatch_answer

    mrtr = _mrtr()
    home = tmp_path / "home"
    mrtr._write_personas(home, priority=["agy", "codex"])
    attempts = _install_launcher(lambda _provider: (0, mrtr.PASS_REPLY, ""))
    for cli in ("agy", "codex"):
        repo = mrtr._init_epic_repo(tmp_path, name=f"repo_{cli}")
        rc, _out, err = mrtr._run_rer(repo, home, [*_PRINCIPAL, "--cli", cli])
        assert rc == 0, err

    prompts = {provider: prompt for provider, prompt in attempts}
    assert sorted(prompts) == ["agy", "codex"], attempts
    rule = _dispatch_answer.AGY_READ_ONLY_RULE
    assert prompts["agy"].startswith(rule + "\n\n")
    assert "NEVER invoke shell/command tools" in rule
    assert "read_file" in rule and "grep" in rule
    assert "NEVER invoke shell/command tools" not in prompts["codex"]


def test_dtf_ec_02_refusal_counts_only_without_a_verdict() -> None:
    """[DTF-EC-02] [Tier C - Integration] a refusal counts only when the reply holds no verdict."""
    rer = _rer()
    pass_reply = _mrtr().PASS_REPLY
    assert pass_reply.rstrip().splitlines()[-1] == "Verdict: PASS"
    refusal = REFUSAL_LINE + "\n"
    attempts = [
        (0, "", refusal),
        (1, refusal, ""),
        (0, pass_reply, refusal),
        (0, "", refusal + "RESOURCE_EXHAUSTED: quota exceeded\n"),
        (0, "", ""),
    ]

    results = [rer.classify_review_attempt(c, o, e, []) for c, o, e in attempts]

    assert [r.kind for r in results] == [
        "permission_denied_plan_mode",
        "permission_denied_plan_mode",
        "verdict",
        "profile_unusable",
        "bad_review",
    ]
    assert results[0].reason == REFUSAL_REASON
    assert results[1].reason == REFUSAL_REASON


def test_dtf_st_02_refused_reviewer_is_followed_by_the_next_candidate(
    tmp_path: Path,
) -> None:
    """[DTF-ST-02] [Tier C - Integration] under --auto-quota a refused reviewer is followed by the next candidate."""
    mrtr = _mrtr()
    home = tmp_path / "home"
    mrtr._write_personas(home, priority=["agy", "codex"])
    repo = mrtr._init_epic_repo(tmp_path)
    attempts = _install_launcher(_refusing_agy)

    rc, _out, err = mrtr._run_rer(repo, home, [*_PRINCIPAL, "--auto-quota"])

    assert rc == 0, err
    assert [provider for provider, _prompt in attempts] == ["agy", "codex"]
    candidate_logs = sorted((repo / "build" / "reviews").glob("*.candidates.log"))
    assert len(candidate_logs) == 1
    entries = [
        line
        for line in candidate_logs[0].read_text(encoding="utf-8").splitlines()
        if re.fullmatch(RUNTIME_ENTRY, line)
    ]
    assert len(entries) == 1, candidate_logs[0].read_text(encoding="utf-8")
    principal_md = (repo / mrtr.EPIC_REL / "principal_review.md").read_text(
        encoding="utf-8"
    )
    assert len(re.findall(r"^## Round ", principal_md, re.MULTILINE)) == 1
    cli_lines = [ln for ln in principal_md.splitlines() if ln.startswith("- **CLI**:")]
    assert len(cli_lines) == 1 and "codex" in cli_lines[0]
    first_log = sorted((repo / "build" / "reviews").glob("*attempt1_agy_*.raw.log"))
    assert len(first_log) == 1
    assert "permission_denied_plan_mode" in first_log[0].read_text(encoding="utf-8")


def test_dtf_ar_02_critic_reports_the_refusal_and_keeps_a_reply_that_parses(
    tmp_path: Path,
) -> None:
    """[DTF-AR-02] [Tier C - Integration] the critic review reports the refusal and keeps a reply that parses."""
    rer = _rer()
    head = "a" * 40
    candidate = SimpleNamespace(
        provider="agy", model_id="gemini-4-carbon-high", family="google", profile=None
    )
    eligibility: Any = SimpleNamespace(
        design_models=[], design_family=[], design_model_source="hld"
    )
    classify, _finish = rer._critic_hooks(
        tmp_path, "demo", head, candidate, eligibility, "code"
    )
    refusal = REFUSAL_LINE + "\n"

    refused = classify(0, "", refusal, [])
    parsed = classify(0, _critic_reply(head), refusal, [])

    assert refused.kind == "permission_denied_plan_mode"
    assert parsed.kind == "verdict"


def test_dtf_fr_02_refused_candidates_never_write_a_round(tmp_path: Path) -> None:
    """[DTF-FR-02] [Tier C - Integration] refused candidates never write a round."""
    mrtr = _mrtr()
    home = tmp_path / "home"
    mrtr._write_personas(home, priority=["agy"])
    repo = mrtr._init_epic_repo(tmp_path)
    _install_launcher(_refusing_agy)
    principal_md = repo / mrtr.EPIC_REL / "principal_review.md"

    rc_auto, _out, err_auto = mrtr._run_rer(repo, home, [*_PRINCIPAL, "--auto-quota"])
    assert rc_auto == 3, err_auto
    stderr_entries = [
        line.strip()
        for line in err_auto.splitlines()
        if re.fullmatch(RUNTIME_ENTRY, line.strip().removeprefix("- "))
    ]
    assert len(stderr_entries) == 1, err_auto
    assert not principal_md.exists()

    rc_cli, _out, err_cli = mrtr._run_rer(repo, home, [*_PRINCIPAL, "--cli", "agy"])
    assert rc_cli == 2, err_cli
    assert f"produced no valid verdict ({REFUSAL_REASON})" in err_cli
    assert not principal_md.exists()
