"""The compact gate shows only logs of the current run (epic gate_message_truthfulness).

Covers BDD Scenarios:
- GMT-HP-02: A capability that did not run shows its own reason and no old log
- GMT-EC-02: A check with a log shows the end of this log and nothing else
- GMT-FR-01: A failed web capability shows the log of this run
"""

from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
VERIFY_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"


@pytest.fixture(autouse=True)
def _isolated_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test, and each process it starts, away from the host."""
    home = tmp_path / "home"
    home.mkdir()
    for key in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(key, str(home))
    for key in (
        "D3NEXUS_HOST_LOAD_MAX",
        "D3NEXUS_HOST_MEMORY_GATE",
        "D3NEXUS_HEAVY_QUALITY_SLOTS",
    ):
        monkeypatch.setenv(key, "0")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def _shell(script: str) -> list[str]:
    return ["sh", "-c", script]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _git(repo: Path, *args: str) -> None:
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    subprocess.run(
        ["git", *identity, "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _make_repo(
    root: Path, *, provider_id: str, stack: str, manifest: dict[str, Any]
) -> Path:
    """A committed repository with one quality provider."""
    quality = root / ".agents" / "quality"
    provider = {
        "id": provider_id,
        "skill": f"d3nexus:{stack}-quality-check",
        "required": True,
        "profiles": ["epic"],
    }
    registry = {"schema_version": 1, "providers": [provider]}
    _write(quality / "check_quality.json", json.dumps(registry))
    _write(
        quality / f"{stack}-quality.json",
        json.dumps({"schema_version": 1, **manifest}),
    )
    _write(root / ".gitignore", "build/\n.devtool/\n")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "Initial fixture")
    return root


def _run_gate(repo: Path) -> tuple[int, list[str], str]:
    """Exit code, printed lines and all output of the gate, run as a program."""
    proc = subprocess.run(
        [
            sys.executable,
            str(VERIFY_SCRIPT),
            str(repo / ".agents" / "quality" / "check_quality.json"),
            "--profile",
            "epic",
            "--execute",
            "--compact",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    return proc.returncode, proc.stdout.splitlines(), proc.stdout + proc.stderr


def _lines_under(lines: list[str], header: str) -> list[str]:
    """The lines printed under one check: all up to the next GATE_ line."""
    assert header in lines, lines
    start = lines.index(header) + 1
    end = next(i for i in range(start, len(lines)) if lines[i].startswith("GATE_"))
    return lines[start:end]


def test_gmt_hp_02_a_capability_that_did_not_run_shows_its_own_reason_and_no_old_log(
    tmp_path: Path,
) -> None:
    """[GMT-HP-02] [Tier C - Integration] a capability that did not run shows its own reason and no old log."""
    repo = _make_repo(
        tmp_path / "repo",
        provider_id="rust-core",
        stack="rust",
        manifest={
            "heavy_capabilities": ["coverage"],
            "capabilities": {
                "clippy": _shell("exit 1"),
                "coverage": {"command": _shell("exit 0"), "threshold": 0.0},
                "architecture": _shell("exit 0"),
            },
            "profiles": {"epic": ["clippy", "coverage"]},
        },
    )
    _write(
        repo / "build" / "quality" / "rust-core" / "coverage.log",
        "error[E0432]: unresolved import\n",
    )

    code, lines, output = _run_gate(repo)

    assert code == 1, output
    assert _lines_under(lines, "GATE_BLOCKED: rust-core:coverage") == [
        "  skipped_after_failure: clippy"
    ]
    assert "E0432" not in output


def test_gmt_ec_02_a_check_with_a_log_shows_the_end_of_this_log_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[GMT-EC-02] [Tier C - Integration] a check with a log shows the end of this log and nothing else."""
    monkeypatch.syspath_prepend(str(QC_SCRIPTS))
    gate = importlib.import_module("verify_polyglot_registry")
    rows = [f"row-{number:02d}" for number in range(1, 41)]
    checks = []
    evidence = []
    for name in ("clippy", "coverage"):
        checks.append(
            {
                "id": name,
                "status": "FAIL",
                "summary": f"{name} exited 1",
                "evidence_refs": [f"{name}-evidence"],
            }
        )
        evidence.append(
            {
                "id": f"{name}-evidence",
                "location": f"build/quality/rust-core/runs/this-run/{name}.log",
            }
        )
        _write(tmp_path / "build" / "quality" / "rust-core" / f"{name}.log", "OLD RUN")
    # Only clippy still has its log; the log of coverage was deleted.
    _write(tmp_path / evidence[0]["location"], "\n".join(rows) + "\n")
    provider = {
        "provider_id": "rust-core",
        "status": "FAIL",
        "checks": checks,
        "evidence": evidence,
    }
    result = {"status": "FAIL", "aggregated": {"providers": [provider]}}

    lines = gate.format_compact_output(result, tmp_path, "main").splitlines()

    *tail, hint = _lines_under(lines, "GATE_FAIL: rust-core:clippy")
    assert tail == rows[15:]
    assert hint.startswith("FAILURE_ATTRIBUTION_RULE:")
    *shown, _ = _lines_under(lines, "GATE_FAIL: rust-core:coverage")
    assert shown == ["  coverage exited 1"]
    assert not any("OLD RUN" in line for line in lines)


def test_gmt_fr_01_a_failed_web_capability_shows_the_log_of_this_run(
    tmp_path: Path,
) -> None:
    """[GMT-FR-01] [Tier C - Integration] a failed web capability shows the log of this run."""
    # The web validator wants these names in an epic profile; they pass before "lint".
    mandatory = ["type_check", "test_unit", "test_e2e"]
    repo = _make_repo(
        tmp_path / "repo",
        provider_id="web-quality",
        stack="web",
        manifest={
            "heavy_capabilities": ["unit_test"],
            "capabilities": {
                **{name: _shell("exit 0") for name in mandatory},
                # Two arguments: the command line in the log lacks the printed text.
                "lint": _shell("printf '%s %s\\n' 'lint broke' 'now'; exit 1"),
                "unit_test": _shell("exit 0"),
            },
            "profiles": {"epic": [*mandatory, "lint", "unit_test"]},
        },
    )
    _write(repo / "build" / "quality" / "web" / "unit_test.log", "OLD RUN\n")

    code, lines, output = _run_gate(repo)

    assert code == 1, output
    assert "lint broke now" in _lines_under(lines, "GATE_FAIL: web-quality:lint")
    skipped = _lines_under(lines, "GATE_BLOCKED: web-quality:unit_test")
    assert "SKIPPED: lint failed" in skipped
    assert "OLD RUN" not in output
