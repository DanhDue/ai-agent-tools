"""Runner-level tests: a busy host yields BLOCKED / host_busy in both capability loops.

Covers:
- GHC-HP-03: an idle host runs heavy capabilities normally (generic and web loops)
- GHC-EC-04: a busy host blocks the first heavy capability with code host_busy and
  never starts it (generic and web loops)
- GHC-EC-05: later heavy capabilities are skipped after the host_busy capability
- GHC-HP-04: the heartbeat line carries the host-load marker
- GHC-HP-12: capability children get fresh worktree tokens
"""

from __future__ import annotations

from collections.abc import Mapping
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
WEB_SCRIPTS = REPO_ROOT / "skills" / "web-quality-check" / "resources" / "scripts"
VERIFY_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"

PYTHON_SKILL = "d3nexus:python-quality-check"
WEB_SKILL = "d3nexus:web-quality-check"
ALL_PROFILES = ["pr", "epic", "scheduled", "release"]
BUSY = {
    "D3NEXUS_HOST_LOAD_MAX": "0.000000001",
    "D3NEXUS_HOST_MEMORY_GATE": "0",
    "D3NEXUS_HOST_LOAD_WAIT": "0",
}
IDLE = {
    "D3NEXUS_HOST_LOAD_MAX": "1000000",
    "D3NEXUS_HOST_MEMORY_GATE": "0",
    "D3NEXUS_HOST_LOAD_WAIT": "0",
}


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test Engineer",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )


def _command(name: str) -> list[str]:
    """Return a capability command that writes build/markers/<name> and exits 0."""
    script = (
        "import pathlib\n"
        "marks = pathlib.Path('build/markers')\n"
        "marks.mkdir(parents=True, exist_ok=True)\n"
        f"(marks / '{name}').write_text('ran')\n"
    )
    return [sys.executable, "-c", script]


def _make_repo(
    root: Path,
    *,
    provider_id: str,
    skill: str,
    manifest_name: str,
    manifest: Mapping[str, Any],
) -> Path:
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    quality = root / ".agents" / "quality"
    quality.mkdir(parents=True)
    registry = {
        "schema_version": 1,
        "providers": [
            {
                "id": provider_id,
                "skill": skill,
                "required": True,
                "profiles": ALL_PROFILES,
            }
        ],
    }
    (quality / "check_quality.json").write_text(json.dumps(registry), encoding="utf-8")
    (quality / manifest_name).write_text(
        json.dumps({"schema_version": 1, **manifest}), encoding="utf-8"
    )
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "Initial fixture")
    return root


def _python_repo(root: Path) -> Path:
    names = ["format", "lint", "test", "coverage", "contracts"]
    caps: dict[str, Any] = {name: _command(name) for name in names}
    caps["coverage"] = {"command": _command("coverage"), "threshold": 0.0}
    # The epic profile needs an architecture authority defined; it is not scheduled.
    caps["architecture"] = _command("architecture")
    return _make_repo(
        root,
        provider_id="python-core",
        skill=PYTHON_SKILL,
        manifest_name="python-quality.json",
        manifest={
            "heavy_capabilities": ["test", "coverage"],
            "capabilities": caps,
            "profiles": {profile: names for profile in ALL_PROFILES},
        },
    )


def _web_repo(root: Path) -> Path:
    names = ["type_check", "lint", "test_unit", "test_e2e"]
    return _make_repo(
        root,
        provider_id="web-quality",
        skill=WEB_SKILL,
        manifest_name="web-quality.json",
        manifest={
            "capabilities": {name: _command(name) for name in names},
            "profiles": {"epic": names},
        },
    )


def _run(
    repo: Path, profile: str, extra_env: Mapping[str, str]
) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    env = {
        **os.environ,
        "D3NEXUS_LOCK_DIR": str(repo.parent / "locks"),
        **extra_env,
    }
    env.pop("D3NEXUS_HEAVY_SLOT_HELD_DIR", None)
    proc = subprocess.run(
        [
            sys.executable,
            str(VERIFY_SCRIPT),
            str(repo / ".agents" / "quality" / "check_quality.json"),
            "--profile",
            profile,
            "--execute",
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.stdout.strip(), proc.stderr
    return proc, json.loads(proc.stdout)


def _provider(result: Mapping[str, Any], provider_id: str) -> dict[str, Any]:
    providers: list[dict[str, Any]] = result["aggregated"]["providers"]
    return next(p for p in providers if p["provider_id"] == provider_id)


def _checks(provider: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["id"]: c for c in provider["checks"]}


def _codes(provider: Mapping[str, Any], capability: str) -> list[str]:
    return [
        str(b.get("code"))
        for b in provider["blockers"]
        if isinstance(b, dict) and b.get("capability") == capability
    ]


def _markers(repo: Path) -> set[str]:
    return {p.name for p in (repo / "build" / "markers").glob("*")}


def _require_positive_load() -> None:
    if not hasattr(os, "getloadavg") or os.getloadavg()[0] <= 0.0:
        pytest.skip("host reports no positive load average")


def test_ghc_hp_03_idle_host_runs_generic_loop(tmp_path: Path) -> None:
    repo = _python_repo(tmp_path / "repo")

    proc, result = _run(repo, "epic", IDLE)

    provider = _provider(result, "python-core")
    assert proc.returncode == 0, proc.stderr
    assert provider["status"] == "PASS"
    assert _markers(repo) == {"format", "lint", "test", "coverage", "contracts"}


def test_ghc_hp_03_idle_host_runs_web_loop(tmp_path: Path) -> None:
    repo = _web_repo(tmp_path / "repo")

    _, result = _run(repo, "epic", IDLE)

    assert {"test_unit", "test_e2e"} <= _markers(repo)
    checks = _checks(_provider(result, "web-quality"))
    assert checks["test_unit"]["status"] == "PASS"


def test_ghc_ec_04_busy_host_blocks_generic_loop(tmp_path: Path) -> None:
    _require_positive_load()
    repo = _python_repo(tmp_path / "repo")

    proc, result = _run(repo, "epic", BUSY)

    provider = _provider(result, "python-core")
    checks = _checks(provider)
    assert proc.returncode != 0
    assert provider["status"] == "BLOCKED"
    assert checks["test"]["status"] == "BLOCKED"
    assert checks["test"]["summary"].startswith("host_busy: test not evaluated; ")
    assert checks["test"]["summary"].endswith("retry when the host is idle")
    assert _codes(provider, "test") == ["host_busy"]
    assert _markers(repo) == {"format", "lint", "contracts"}


def test_ghc_ec_05_later_heavy_capability_is_skipped(tmp_path: Path) -> None:
    _require_positive_load()
    repo = _python_repo(tmp_path / "repo")

    _, result = _run(repo, "epic", BUSY)

    provider = _provider(result, "python-core")
    assert _checks(provider)["coverage"]["status"] == "BLOCKED"
    assert _codes(provider, "coverage") == ["skipped_after_failure"]


def test_ghc_ec_04_busy_host_blocks_web_loop(tmp_path: Path) -> None:
    _require_positive_load()
    repo = _web_repo(tmp_path / "repo")

    _, result = _run(repo, "epic", BUSY)

    provider = _provider(result, "web-quality")
    checks = _checks(provider)
    assert checks["test_unit"]["status"] == "BLOCKED"
    assert checks["test_unit"]["summary"].startswith(
        "host_busy: test_unit not evaluated; "
    )
    assert "host_busy" in _codes(provider, "test_unit")
    assert _markers(repo) == {"type_check", "lint"}


def test_ghc_hp_12_capability_children_get_fresh_worktree_tokens(
    tmp_path: Path,
) -> None:
    script = (
        "import os, pathlib\n"
        "marks = pathlib.Path('build/markers')\n"
        "marks.mkdir(parents=True, exist_ok=True)\n"
        "(marks / 'tokens').write_text(\n"
        "    os.environ.get('D3NEXUS_WORKTREE_ID', 'unset')\n"
        "    + ' '\n"
        "    + os.environ.get('D3NEXUS_SLOT', 'unset')\n"
        ")\n"
    )
    repo = _make_repo(
        tmp_path / "demo_epic-slot-4",
        provider_id="python-core",
        skill=PYTHON_SKILL,
        manifest_name="python-quality.json",
        manifest={
            "capabilities": {
                "format": [sys.executable, "-c", script],
                "architecture": _command("architecture"),
            },
            "profiles": {profile: ["format"] for profile in ALL_PROFILES},
        },
    )

    _run(
        repo,
        "epic",
        {**IDLE, "D3NEXUS_WORKTREE_ID": "stale000", "D3NEXUS_SLOT": "9"},
    )

    worktree_id, slot = (repo / "build" / "markers" / "tokens").read_text().split()
    assert re.fullmatch(r"[0-9a-f]{8}", worktree_id)
    assert worktree_id != "stale000"
    assert slot == "4"


def test_ghc_hp_04_heartbeat_line_carries_the_host_load_marker(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for directory in (QC_SCRIPTS, WEB_SCRIPTS):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    spec = importlib.util.spec_from_file_location("_ghc_vpr", VERIFY_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    coordinator = object.__new__(module._QualityRunCoordinator)
    coordinator.start_monotonic = 0.0
    coordinator.heartbeat_interval = 15.0
    coordinator.step_total = 3
    coordinator.repo_root = None

    coordinator.emit_heartbeat("python-core", "test", 2, waiting_for_host_load=True)
    coordinator.emit_heartbeat("python-core", "test", 2)

    lines = capsys.readouterr().err.strip().splitlines()
    assert lines[0].endswith(" [waiting for host load]")
    assert "waiting for host" not in lines[1]
