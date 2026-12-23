"""Integration tests for `obs-close --status` and the parked condition kept on close.

Covers: OCL-HP-01, OCL-EC-01, OCL-ST-01, OCL-AR-01, OCL-FR-01.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
import os
from pathlib import Path
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
OBS_TOOLS_SCRIPT = REPO_ROOT / "scripts" / "observation_log_tools.py"

BODY = "**Issue:** Keep body verbatim.\n"


def _entry(obs_id: int, *, status: str = "open", parked_until: str = "") -> str:
    return (
        "---\n"
        f"id: {obs_id}\n"
        f"title: Entry {obs_id}\n"
        f"status: {status}\n"
        "type: internal\n"
        "skill: [dev-lifecycle]\n"
        "proposes_skill: []\n"
        'siblings_checked: "dev-lifecycle-core: dev-lifecycle - shared"\n'
        "area: Observation tooling\n"
        "date: 2026-12-23\n"
        "session_context: Unit test context\n"
        f"parked_until:{' ' + parked_until if parked_until else ''}\n"
        "resolved:\n"
        "resolution:\n"
        'reference: "scripts/observation_log_tools.py:590"\n'
        "---\n\n"
        f"{BODY}"
    )


@dataclass(frozen=True)
class _Workspace:
    """A git repository and an observation log, both under one temporary directory."""

    repo: Path
    log_dir: Path

    @property
    def archive(self) -> Path:
        return self.log_dir / "archive"

    def run(
        self, *args: str, pinned_by_env: bool = False
    ) -> subprocess.CompletedProcess[str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if key not in {"D3NEXUS_OBS_LOG", "D3NEXUS_OBS_DIR"}
        }
        cmd = [sys.executable, str(OBS_TOOLS_SCRIPT), *args]
        if pinned_by_env:
            env["D3NEXUS_OBS_DIR"] = str(self.log_dir.parent)
        else:
            cmd += ["--log-dir", str(self.log_dir)]
        return subprocess.run(
            cmd,
            cwd=self.repo,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )


def _workspace(tmp_path: Path, entries: Mapping[str, str]) -> _Workspace:
    repo = tmp_path / "repo"
    repo.mkdir()
    ambient_free = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run(
        ["git", "init", "-q"],
        cwd=repo,
        env=ambient_free,
        check=True,
        capture_output=True,
    )
    log_dir = tmp_path / "obs" / "observation-log"
    (log_dir / "archive").mkdir(parents=True)
    for name, text in entries.items():
        (log_dir / name).write_text(text, encoding="utf-8")
    return _Workspace(repo=repo, log_dir=log_dir)


def test_ocl_hp_01_close_status_declined_archives_open_entry(tmp_path: Path) -> None:
    """[OCL-HP-01] obs-close --status declined archives an open entry and prints only temporary paths."""
    ws = _workspace(tmp_path, {"2600-open-entry.md": _entry(2600)})

    proc = ws.run(
        "close",
        "2600",
        "--status",
        "declined",
        "--resolution",
        "Not a kit defect",
        pinned_by_env=True,
    )

    assert proc.returncode == 0, proc.stderr
    assert not (ws.log_dir / "2600-open-entry.md").exists()
    archived = (ws.archive / "2600-open-entry.md").read_text(encoding="utf-8")
    assert "status: declined\n" in archived
    assert f"resolved: {date.today().isoformat()}\n" in archived
    assert 'resolution: "Not a kit defect"\n' in archived
    printed_paths = [tok for tok in proc.stdout.split() if tok.startswith("/")]
    assert printed_paths, proc.stdout
    assert all(tok.startswith(str(tmp_path)) for tok in printed_paths), proc.stdout


def test_ocl_ec_01_close_defaults_to_actioned_and_rejects_unresolved_status(
    tmp_path: Path,
) -> None:
    """[OCL-EC-01] obs-close keeps actioned as the default, accepts superseded and rejects a status that is not a resolved one."""
    ws = _workspace(
        tmp_path,
        {
            "2600-first-entry.md": _entry(2600),
            "2601-second-entry.md": _entry(2601),
            "2602-third-entry.md": _entry(2602),
        },
    )

    default = ws.run("close", "2600", "--resolution", "Fixed in abc1234")
    superseded = ws.run(
        "close", "2601", "--status", "superseded", "--resolution", "by #2600"
    )
    rejected = ws.run("close", "2602", "--status", "open", "--resolution", "x")

    assert default.returncode == 0, default.stderr
    assert superseded.returncode == 0, superseded.stderr
    first = (ws.archive / "2600-first-entry.md").read_text(encoding="utf-8")
    assert "status: actioned\n" in first
    second = (ws.archive / "2601-second-entry.md").read_text(encoding="utf-8")
    assert "status: superseded\n" in second
    assert 'resolution: "by #2600"\n' in second
    assert rejected.returncode == 2
    assert "invalid choice" in rejected.stderr
    third = (ws.log_dir / "2602-third-entry.md").read_text(encoding="utf-8")
    assert "status: open\n" in third


def test_ocl_st_01_close_parked_entry_keeps_condition_and_passes_strict_check(
    tmp_path: Path,
) -> None:
    """[OCL-ST-01] closing a parked entry prints its condition, keeps it in the resolution and leaves a log that passes the strict check."""
    ws = _workspace(
        tmp_path,
        {
            "2080-parked-entry.md": _entry(
                2080, status="parked", parked_until='"Wait for upstream merge"'
            )
        },
    )

    closed = ws.run("close", "2080", "--resolution", "Delivered in abc1234")
    check = ws.run("obs-check")

    assert closed.returncode == 0, closed.stderr
    assert "note: #2080 was parked until: Wait for upstream merge" in closed.stdout
    archived = (ws.archive / "2080-parked-entry.md").read_text(encoding="utf-8")
    assert "status: actioned\n" in archived
    assert "parked_until:\n" in archived
    assert (
        'resolution: "Delivered in abc1234 (was parked until: Wait for upstream merge)"\n'
        in archived
    )
    assert check.returncode == 0, check.stdout + check.stderr


@pytest.mark.parametrize("status", ["actioned", "declined", "superseded"])
def test_ocl_ar_01_close_rewrites_four_frontmatter_keys_and_nothing_else(
    tmp_path: Path, status: str
) -> None:
    """[OCL-AR-01] a close rewrites four frontmatter keys and nothing else, for each resolved status."""
    original = _entry(2600)
    ws = _workspace(tmp_path, {"2600-open-entry.md": original})

    proc = ws.run("close", "2600", "--status", status, "--resolution", "Done")

    assert proc.returncode == 0, proc.stderr
    archived = (ws.archive / "2600-open-entry.md").read_text(encoding="utf-8")
    rewritten = ("status:", "parked_until:", "resolved:", "resolution:")

    def untouched(text: str) -> list[str]:
        return [line for line in text.splitlines() if not line.startswith(rewritten)]

    assert untouched(archived) == untouched(original)
    assert archived.endswith(f"---\n\n{BODY}")
    assert f"status: {status}\n" in archived
    assert "parked_until:\n" in archived
    assert f"resolved: {date.today().isoformat()}\n" in archived
    assert 'resolution: "Done"\n' in archived


def test_ocl_fr_01_batch_with_unknown_id_changes_no_file(tmp_path: Path) -> None:
    """[OCL-FR-01] a batch with one unknown id changes no file, whatever status was asked."""
    ws = _workspace(
        tmp_path,
        {
            "2600-first-entry.md": _entry(2600),
            "2601-second-entry.md": _entry(2601),
        },
    )
    before = {p.name: p.read_bytes() for p in ws.log_dir.glob("*.md")}

    proc = ws.run(
        "close", "2600,2999,2601", "--status", "declined", "--resolution", "x"
    )

    assert proc.returncode == 2
    assert "#2999 not found" in proc.stderr
    assert {p.name: p.read_bytes() for p in ws.log_dir.glob("*.md")} == before
    assert not list(ws.archive.glob("2600*"))
    assert not list(ws.archive.glob("2601*"))
