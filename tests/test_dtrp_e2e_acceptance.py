"""End-to-end acceptance of the Design-Time Risk Prompts chain and the registration of its suites.

Covers BDD scenario:
- DTRP-HP-11: End to end from a failing HLD to the Gate 5 block

The chain is the one Role 1.0 walks: readiness with rule R9, the critic code pass, the epic
audit and the Gate 5 block, each run by its real command on one repository. Only the provider
call of the critic pass is stubbed. Every repository and home directory lives in `tmp_path`, and
a shim for each provider CLI on `PATH` records a start, so the test fails if one is ever reached.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
import vint_support

import dtrp_support as ds

VERIFY_SH = vint_support.KIT_ROOT / "scripts" / "verify.sh"
SECTION_47_ENTRY = re.compile(r'\(\s*"47"\s*,\s*"[^"]*"\s*,\s*"([^"]+)"')
PROVIDER_CLIS = ("claude", "codex", "kiro", "kiro-cli", "agy", "ollama")
OBJECTION = "the cache is never invalidated"
CHANGE_KIND_FAILURE = 'R9 FAIL Meta Data line "- **Change kind**:" is missing'
BLOCK_FEATURE = "DESIGN_RISKS: kind=feature design_model=claude-opus-5-5 lcd=3 oracle=n/a unpinned=n/a"
REVIEW_PRIORITY = ["agy", "codex", "claude", "kiro"]


def rer() -> ModuleType:
    """`run_external_review.py`, imported in the test body so a missing symbol fails the test."""
    return vint_support.load_script_module("run_external_review")


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every configuration read inside `tmp_path` and start with the review settings."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for name in (*vint_support.AMBIENT_GIT, "AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    settings = home / ".d3nexus" / "personas.json"
    settings.parent.mkdir()
    settings.write_text(
        json.dumps(
            {"schema_version": 1, "review": {"provider_priority": REVIEW_PRIORITY}}
        ),
        encoding="utf-8",
    )


@pytest.fixture
def provider_starts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """The marker file that a start of any provider CLI creates; it must not exist when the test ends."""
    shims = tmp_path / "provider-shims"
    shims.mkdir()
    marker = tmp_path / "provider-started"
    for cli in PROVIDER_CLIS:
        shim = shims / cli
        shim.write_text(f"#!/bin/sh\necho {cli} >> '{marker}'\nexit 99\n", "utf-8")
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{shims}:{os.environ['PATH']}")
    yield marker


def registered_paths(text: str) -> list[str]:
    """The path of every `("47", ...)` tuple of `scripts/verify.sh`, in file order."""
    return SECTION_47_ENTRY.findall(text)


def test_dtrp_suites_are_registered_in_verify_script() -> None:
    """[Tier A - Unit] Every `tests/test_dtrp_*.py` file is registered once, and every section-47 path exists."""
    text = VERIFY_SH.read_text(encoding="utf-8")
    root = vint_support.KIT_ROOT
    on_disk = sorted(
        path.relative_to(root).as_posix()
        for path in (root / "tests").glob("test_dtrp_*.py")
    )
    registered = registered_paths(text)

    assert on_disk, "no tests/test_dtrp_*.py file found"
    assert registered, 'no ("47", ...) tuple found in scripts/verify.sh'
    assert {path: text.count(f'"{path}"') for path in on_disk} == dict.fromkeys(
        on_disk, 1
    )
    assert [path for path in registered if not (root / path).is_file()] == []


def run_audit(repo: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    """`audit_epic.py --epic-dir demo --base main` in `repo`."""
    return vint_support.run_script(
        "audit_epic.py", "--epic-dir", ds.EPIC, "--base", "main", *extra, cwd=repo
    )


def line_starting(output: str, prefix: str) -> str:
    return next(line for line in output.splitlines() if line.startswith(prefix))


def test_dtrp_hp_11_end_to_end_from_a_failing_hld_to_the_gate_5_block(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    provider_starts: Path,
) -> None:
    """[DTRP-HP-11] [Tier C - Integration] End to end from a failing HLD to the Gate 5 block."""
    repo = ds.make_design_repo(tmp_path, hld=ds.feature_hld(kind=None))

    failing = ds.readiness(repo)

    assert failing.returncode == 1, failing.stdout
    assert CHANGE_KIND_FAILURE in failing.stdout.splitlines()

    vint_support.commit(
        repo,
        "[DEMO] Declare the change kind",
        {f"{ds.EPIC_PATH}/{ds.EPIC}.md": ds.feature_hld()},
    )
    passing = ds.readiness(repo)

    assert passing.returncode == 0, passing.stdout
    assert BLOCK_FEATURE in passing.stdout.splitlines()
    lines = passing.stdout.splitlines()
    start = lines.index(BLOCK_FEATURE)
    assert lines[start + 1 : start + 4] == [
        "LCD-1: Cache key shape [task_01_alpha]",
        "LCD-2: Retry budget [task_02_beta]",
        "LCD-3: Log format [none]",
    ]

    ds.production_change(repo)
    monkeypatch.chdir(repo)
    capsys.readouterr()
    mod = rer()
    calls: list[tuple[str, str]] = []

    def _passing_quota(provider: str) -> dict[str, object]:
        if provider == "kiro":
            return {
                "status": "ACTIVE",
                "creditsPool": {
                    "fraction": 0.9,
                    "remaining": 900.0,
                    "limit": 1000.0,
                },
            }
        if provider == "agy":
            return {
                "status": "ACTIVE",
                "success": True,
                "gemini5h": {"fraction": 0.9},
                "argonWeekly": {"fraction": 0.9},
                "claude5h": {"fraction": 0.9},
            }
        return {
            "status": "ACTIVE",
            "gemini5h": {"fraction": 0.9},
            "geminiWeekly": {"fraction": 0.9},
        }

    def _stub_launcher(
        cmd: list[str],
        *,
        profile: str = "default",
        **_kwargs: object,
    ) -> tuple[int, str, str]:
        calls.append((Path(cmd[0]).name, profile))
        reply = (
            "Position: concerns\n"
            f"Strongest-Objection: {OBJECTION}\n"
            "Top-3-Risks:\n"
            "1. Stale cache entries survive after write commits.\n"
            "2. Unbounded cache memory growth.\n"
            "Verdict: PASS\n"
        )
        return 0, reply, ""

    monkeypatch.setattr(mod, "_binary_resolver_override", lambda _prov: True)
    monkeypatch.setattr(mod, "_quota_fetcher_override", _passing_quota)
    monkeypatch.setattr(mod, "_launcher_override", _stub_launcher)
    monkeypatch.setattr(
        mod,
        "collect_facts",
        lambda root, _epic_dir, _base, _hld, _timeout: (
            run_audit(root, "--critic-not-due").stdout,
            "integration ok",
        ),
    )
    review_exit = mod.main(
        [
            "run",
            "--kind",
            "code",
            "--epic-dir",
            ds.EPIC,
            "--base",
            "main",
            "--auto-quota",
            "--no-receipt-check",
        ]
    )

    review_out = capsys.readouterr()
    assert review_exit == 0, review_out.err
    assert calls == [("codex", "default")]
    review_md = (repo / ds.EPIC_PATH / "review_results.md").read_text(encoding="utf-8")
    assert "- **Position**: concerns" in review_md
    assert f"- **Strongest-Objection**: {OBJECTION}" in review_md

    vint_support.git(repo, "add", "-A")
    vint_support.git(
        repo, "commit", "-q", "-m", "[DEMO] Record cross-family code review"
    )
    audited = run_audit(repo)
    not_due = run_audit(repo, "--critic-not-due")

    flag = line_starting(audited.stdout, "HUMAN_READ_REQUIRED:")
    assert flag.startswith("HUMAN_READ_REQUIRED: yes reasons=")
    assert "review-concerns" in flag.split("reasons=", 1)[1].split(",")
    assert "review-concerns" not in line_starting(
        not_due.stdout, "HUMAN_READ_REQUIRED:"
    )
    assert audited.returncode == not_due.returncode, audited.stdout + not_due.stdout
    assert line_starting(audited.stdout, "Result:") == line_starting(
        not_due.stdout, "Result:"
    )

    review_report = vint_support.run_script(
        "run_external_review.py",
        "review-report",
        "--epic-dir",
        ds.EPIC,
        "--base",
        "main",
        cwd=repo,
    )
    critic_report = vint_support.run_script(
        "run_external_review.py",
        "critic-report",
        "--epic-dir",
        ds.EPIC,
        "--base",
        "main",
        cwd=repo,
    )

    assert review_report.returncode == 0, review_report.stderr
    assert critic_report.returncode == 0, critic_report.stderr
    assert review_report.stdout == critic_report.stdout
    lines = review_report.stdout.splitlines()
    assert "**Red-Team Review**" in lines
    assert "**Least-Confident Decisions**" in lines
    assert any("position=concerns" in line for line in lines), review_report.stdout
    assert f"  - Strongest objection: {OBJECTION}" in lines
    assert "- LCD-1: Cache key shape" in lines
    assert not provider_starts.exists()
