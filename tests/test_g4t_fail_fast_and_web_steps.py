"""Tests for fail-fast capability loops and per-capability web steps in the quality runner.

Covers BDD Scenarios:
- G4T-HP-06: A failed static capability stops the provider before its first heavy capability
- G4T-HP-07: The web provider applies the same fail-fast rule in its own capability loop
- G4T-HP-08: Web capabilities are planned and reported as individual steps
- G4T-EC-06: A failed heavy capability skips every later capability of the provider
- G4T-EC-07: A failure after the last heavy capability skips nothing
- G4T-EC-13: Android- and iOS-shaped manifests follow the same fail-fast rule through the generic loop
- G4T-ST-04: Profiles scheduled and release run every capability despite failures
- G4T-AR-02: --no-fail-fast restores run-everything behaviour for profile epic
- G4T-FR-03: A web capability that cannot start still closes its step
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
QC_SCRIPTS = REPO_ROOT / "skills" / "quality_check" / "resources" / "scripts"
WEB_SCRIPTS = REPO_ROOT / "skills" / "web-quality-check" / "resources" / "scripts"
VERIFY_SCRIPT = QC_SCRIPTS / "verify_polyglot_registry.py"
COMMON_SCRIPT = QC_SCRIPTS / "_provider_manifest_common.py"
WEB_SCRIPT = WEB_SCRIPTS / "validate_web_quality.py"

PYTHON_SKILL = "d3nexus:python-quality-check"
WEB_SKILL = "d3nexus:web-quality-check"
ALL_PROFILES = ["pr", "epic", "scheduled", "release"]
PYTHON_CAPABILITIES = ["format", "lint", "test", "coverage", "contracts", "docs"]


def _load_by_path(name: str, path: Path) -> ModuleType:
    """Load a kit script under a private name so patches cannot leak to other suites."""
    for directory in (QC_SCRIPTS, WEB_SCRIPTS):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def _command(name: str, exit_code: int) -> list[str]:
    """Return a capability command that writes build/markers/<name> and exits with exit_code."""
    script = (
        "import pathlib, sys\n"
        "marks = pathlib.Path('build/markers')\n"
        "marks.mkdir(parents=True, exist_ok=True)\n"
        f"(marks / '{name}').write_text('ran')\n"
        f"sys.exit({exit_code})\n"
    )
    return [sys.executable, "-c", script]


def _capabilities(names: Sequence[str], failing: Mapping[str, int]) -> dict[str, Any]:
    caps: dict[str, Any] = {}
    for name in names:
        command = _command(name, failing.get(name, 0))
        caps[name] = (
            {"command": command, "threshold": 0.0} if name == "coverage" else command
        )
    return caps


def _make_repo(
    root: Path,
    *,
    provider_id: str,
    skill: str,
    manifest_name: str,
    manifest: dict[str, Any],
    branch: str | None = None,
) -> Path:
    """Create a committed fixture repository with one provider and, optionally, an epic branch."""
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
    if branch is not None:
        _git(root, "checkout", "-q", "-b", branch)
    return root


def _python_repo(
    root: Path,
    *,
    heavy: Sequence[str],
    epic: Sequence[str],
    failing: Mapping[str, int],
    release: Sequence[str] | None = None,
) -> Path:
    """Python provider fixture; `release` and `scheduled` default to the epic profile."""
    other = list(release if release is not None else epic)
    return _make_repo(
        root,
        provider_id="python-core",
        skill=PYTHON_SKILL,
        manifest_name="python-quality.json",
        manifest={
            "heavy_capabilities": list(heavy),
            "capabilities": {
                **_capabilities(PYTHON_CAPABILITIES, failing),
                "architecture": _command("architecture", 0),
            },
            "profiles": {
                "pr": ["format"],
                "epic": list(epic),
                "scheduled": other,
                "release": other,
            },
        },
    )


def _web_repo(
    root: Path,
    *,
    profile: str,
    capabilities: Mapping[str, Any],
    branch: str | None = None,
) -> Path:
    return _make_repo(
        root,
        provider_id="web-quality",
        skill=WEB_SKILL,
        manifest_name="web-quality.json",
        manifest={
            "capabilities": dict(capabilities),
            "profiles": {profile: list(capabilities)},
        },
        branch=branch,
    )


def _run(
    repo: Path, profile: str, *flags: str
) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    """Run the quality runner in repo and return the process with its parsed JSON result."""
    env = {**os.environ, "D3NEXUS_LOCK_DIR": str(repo.parent / "locks")}
    proc = subprocess.run(
        [
            sys.executable,
            str(VERIFY_SCRIPT),
            str(repo / ".agents" / "quality" / "check_quality.json"),
            "--profile",
            profile,
            "--execute",
            *flags,
        ],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.stdout.strip(), proc.stderr
    return proc, json.loads(proc.stdout)


def _provider(result: dict[str, Any], provider_id: str) -> dict[str, Any]:
    providers: list[dict[str, Any]] = result["aggregated"]["providers"]
    return next(p for p in providers if p["provider_id"] == provider_id)


def _checks(provider: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["id"]: c for c in provider["checks"]}


def _skip_blockers(provider: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        b
        for b in provider["blockers"]
        if isinstance(b, dict) and b.get("code") == "skipped_after_failure"
    ]


def _blockers_with_code(provider: Mapping[str, Any], code: str) -> list[dict[str, Any]]:
    return [
        b for b in provider["blockers"] if isinstance(b, dict) and b.get("code") == code
    ]


def _head(repo: Path) -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _markers(repo: Path) -> set[str]:
    return {p.name for p in (repo / "build" / "markers").glob("*")}


def _events(repo: Path, slug: str = "demo") -> list[dict[str, Any]]:
    log = repo / ".devtool" / "logs" / f"events_{slug}.jsonl"
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def _assert_skipped(
    provider: Mapping[str, Any], skipped: Sequence[str], first_failed: str
) -> None:
    checks = _checks(provider)
    for name in skipped:
        assert checks[name]["status"] == "BLOCKED", name
    blockers = _skip_blockers(provider)
    assert sorted(b["capability"] for b in blockers) == sorted(skipped)
    for blocker in blockers:
        assert blocker["message"] == (
            f"{blocker['capability']}: skipped after {first_failed} failed"
        )


def _assert_none_blocked(provider: Mapping[str, Any]) -> None:
    assert all(c["status"] != "BLOCKED" for c in provider["checks"])
    assert _skip_blockers(provider) == []


FIVE = ["format", "lint", "test", "coverage", "contracts"]


def test_g4t_hp_06_static_failure_stops_before_first_heavy_capability(
    tmp_path: Path,
) -> None:
    """[G4T-HP-06] A failed static capability stops the provider before its first heavy capability."""
    repo = _python_repo(
        tmp_path / "repo", heavy=["test", "coverage"], epic=FIVE, failing={"format": 1}
    )

    proc, result = _run(repo, "epic")

    provider = _provider(result, "python-core")
    assert proc.returncode == 1
    assert _markers(repo) == {"format", "lint"}
    assert provider["status"] == "FAIL"
    _assert_skipped(provider, ["test", "coverage", "contracts"], "format")


class TestFailFastCapabilityLoops_Integration:
    """Tier C1 scenarios of the fail-fast rule; the class name is the runner provenance."""

    test_g4t_hp_06_static_failure_stops_before_first_heavy_capability = staticmethod(
        test_g4t_hp_06_static_failure_stops_before_first_heavy_capability
    )

    def test_g4t_hp_07_web_provider_applies_the_same_rule(self, tmp_path: Path) -> None:
        """[G4T-HP-07] The web provider applies the same fail-fast rule in its own capability loop."""
        names = ["type_check", "lint", "test_unit", "test_e2e"]
        repo = _web_repo(
            tmp_path / "repo",
            profile="epic",
            capabilities=_capabilities(names, {"type_check": 1}),
        )

        proc, result = _run(repo, "epic")

        provider = _provider(result, "web-quality")
        assert proc.returncode == 1
        assert _markers(repo) == {"type_check", "lint"}
        assert provider["status"] == "FAIL"
        _assert_skipped(provider, ["test_unit", "test_e2e"], "type_check")

    def test_g4t_hp_08_web_capabilities_are_individual_steps(
        self, tmp_path: Path
    ) -> None:
        """[G4T-HP-08] Web capabilities are planned and reported as individual steps."""
        names = ["type_check", "lint", "test_unit"]
        repo = _web_repo(
            tmp_path / "repo",
            profile="pr",
            capabilities=_capabilities(names, {}),
            branch="epic/demo",
        )

        proc, _ = _run(repo, "pr")

        messages = [
            str(e["message"])
            for e in _events(repo)
            if str(e["message"]).startswith("Quality Check")
        ]
        assert proc.returncode == 0
        for name in names:
            assert any(f"(web-quality:{name}) -> passed" in m for m in messages), name
        assert not any("(web-quality:web)" in m for m in messages)
        assert messages
        assert all(re.search(r"\[\d+/3\]", m) for m in messages)

    def test_g4t_ec_06_failed_heavy_capability_skips_later_ones(
        self, tmp_path: Path
    ) -> None:
        """[G4T-EC-06] A failed heavy capability skips every later capability of the provider."""
        repo = _python_repo(
            tmp_path / "repo",
            heavy=["test", "coverage"],
            epic=["format", "test", "coverage", "contracts"],
            failing={"test": 1},
        )

        proc, result = _run(repo, "epic")

        assert proc.returncode == 1
        assert _markers(repo) == {"format", "test"}
        _assert_skipped(
            _provider(result, "python-core"), ["coverage", "contracts"], "test"
        )

    def test_g4t_ec_07_failure_after_last_heavy_capability_skips_nothing(
        self, tmp_path: Path
    ) -> None:
        """[G4T-EC-07] A failure after the last heavy capability skips nothing."""
        epic = ["format", "test", "contracts", "docs"]
        repo = _python_repo(
            tmp_path / "repo", heavy=["test"], epic=epic, failing={"contracts": 1}
        )

        _, result = _run(repo, "epic")

        provider = _provider(result, "python-core")
        assert _markers(repo) == set(epic)
        _assert_none_blocked(provider)
        assert provider["status"] == "FAIL"

    def test_g4t_ec_13_android_and_ios_shaped_manifests_follow_the_rule(
        self, tmp_path: Path
    ) -> None:
        """[G4T-EC-13] Android- and iOS-shaped manifests follow the same fail-fast rule through the generic loop."""
        android_names = [
            "license",
            "format",
            "lint",
            "bcv",
            "architecture",
            "test",
            "coverage",
        ]
        android = _make_repo(
            tmp_path / "android",
            provider_id="android-quality",
            skill="d3nexus:android-quality-check",
            manifest_name="android-quality.json",
            manifest={
                "capabilities": _capabilities(android_names, {"lint": 1}),
                "profiles": {"epic": android_names},
            },
        )
        ios_names = ["format", "lint", "architecture", "boundaries", "test", "coverage"]
        ios = _make_repo(
            tmp_path / "ios",
            provider_id="ios-quality",
            skill="d3nexus:ios-quality-check",
            manifest_name="ios-quality.json",
            manifest={
                "heavy_capabilities": ["architecture", "test", "coverage"],
                "capabilities": _capabilities(ios_names, {"format": 1}),
                "profiles": {"epic": ios_names},
            },
        )

        _, android_result = _run(android, "epic")
        _, ios_result = _run(ios, "epic")

        assert _markers(android) == {"license", "format", "lint", "bcv", "architecture"}
        _assert_skipped(
            _provider(android_result, "android-quality"), ["test", "coverage"], "lint"
        )
        assert _markers(ios) == {"format", "lint"}
        _assert_skipped(
            _provider(ios_result, "ios-quality"),
            ["architecture", "boundaries", "test", "coverage"],
            "format",
        )

    def test_g4t_st_04_release_and_scheduled_run_every_capability(
        self, tmp_path: Path
    ) -> None:
        """[G4T-ST-04] Profiles scheduled and release run every capability despite failures."""
        repo = _python_repo(
            tmp_path / "repo",
            heavy=["test", "coverage"],
            epic=FIVE,
            failing={"format": 1},
        )

        for profile in ("release", "scheduled"):
            shutil.rmtree(repo / "build" / "markers", ignore_errors=True)

            _, result = _run(repo, profile)

            assert _markers(repo) == set(FIVE), profile
            _assert_none_blocked(_provider(result, "python-core"))

    def test_g4t_ar_02_no_fail_fast_runs_every_capability(self, tmp_path: Path) -> None:
        """[G4T-AR-02] --no-fail-fast restores run-everything behaviour for profile epic."""
        repo = _python_repo(
            tmp_path / "repo",
            heavy=["test", "coverage"],
            epic=FIVE,
            failing={"format": 1},
        )

        _, result = _run(repo, "epic", "--no-fail-fast")

        assert _markers(repo) == set(FIVE)
        _assert_none_blocked(_provider(result, "python-core"))

    def test_g4t_fr_03_unstartable_web_capability_closes_its_step(
        self, tmp_path: Path
    ) -> None:
        """[G4T-FR-03] A web capability that cannot start still closes its step."""
        names = ["type_check", "lint", "test_unit"]
        capabilities = _capabilities(names, {})
        capabilities["type_check"] = ["definitely-not-a-binary-g4t"]
        repo = _web_repo(
            tmp_path / "repo",
            profile="pr",
            capabilities=capabilities,
            branch="epic/demo",
        )

        _, result = _run(repo, "pr")

        provider = _provider(result, "web-quality")
        checks = _checks(provider)
        assert provider["status"] == "BLOCKED"
        assert checks["type_check"]["status"] == "BLOCKED"
        assert len(_blockers_with_code(provider, "binary_execution_blocker")) == 1
        assert checks["test_unit"]["status"] == "BLOCKED"
        _assert_skipped(provider, ["test_unit"], "type_check")
        runs = json.loads(
            (repo / ".devtool" / "state" / "quality_active.json").read_text(
                encoding="utf-8"
            )
        )["runs"]
        assert [r["status"] for r in runs.values()] != []
        assert all(r["status"] != "running" for r in runs.values())
        assert any(
            "(web-quality:type_check) -> failed" in str(e["message"])
            for e in _events(repo)
        )


@pytest.fixture(scope="module")
def rule() -> Any:
    return _load_by_path(
        "_g4t_provider_manifest_common", COMMON_SCRIPT
    ).should_skip_after_failure


class TestShouldSkipAfterFailure:
    """Truth table of the shared skip rule."""

    @pytest.mark.parametrize(
        ("heavy", "prior", "profile", "fail_fast", "already", "expected"),
        [
            (True, ["PASS", "FAIL"], "epic", True, False, True),
            (True, ["BLOCKED"], "pr", True, False, True),
            (True, ["PASS", "NOT_APPLICABLE"], "epic", True, False, False),
            (True, [], "epic", True, False, False),
            (False, ["FAIL"], "epic", True, False, False),
            (True, ["FAIL"], "epic", False, False, False),
            (True, ["FAIL"], "release", True, False, False),
            (True, ["FAIL"], "scheduled", True, False, False),
            (False, ["PASS"], "scheduled", False, True, True),
        ],
    )
    def test_rule(
        self,
        rule: Any,
        heavy: bool,
        prior: list[str],
        profile: str,
        fail_fast: bool,
        already: bool,
        expected: bool,
    ) -> None:
        assert (
            rule(
                cap_is_heavy=heavy,
                prior_statuses=prior,
                profile=profile,
                fail_fast=fail_fast,
                already_skipping=already,
            )
            is expected
        )


class TestWebStepClosing:
    """Web steps reported through proc_hooks and the standalone web loop."""

    def test_unexpected_exception_closes_the_started_step(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        verify = _load_by_path("_g4t_verify_polyglot", VERIFY_SCRIPT)

        def run_capabilities(
            *, proc_hooks: Any = None, fail_fast: bool = True, **_: Any
        ) -> dict[str, Any]:
            proc_hooks["on_capability_start"]("type_check")
            raise RuntimeError("boom")

        fake_web = ModuleType("validate_web_quality")
        fake_web.run_capabilities = run_capabilities  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "validate_web_quality", fake_web)
        coordinator = MagicMock()
        coordinator.heartbeat_interval = 60.0
        coordinator.aborted = False
        coordinator.run_id = "g4t-run"
        coordinator.start_step.return_value = 1

        result = verify._execute_web_provider(
            provider_item={"id": "web-quality"},
            manifest_data={},
            profile="pr",
            sha="0" * 40,
            base_ref="main",
            root=tmp_path,
            skills_dir=REPO_ROOT / "skills",
            coordinator=coordinator,
        )

        assert result["status"] == "FAIL"
        coordinator.start_step.assert_called_once_with("web-quality", "type_check")
        coordinator.complete_step.assert_called_once_with(
            "web-quality", "type_check", status="failed", elapsed_sec=0.0
        )

    @pytest.mark.parametrize("fail_fast", [True, False])
    def test_standalone_loop_without_hooks(
        self, tmp_path: Path, fail_fast: bool
    ) -> None:
        web = _load_by_path("_g4t_validate_web_quality", WEB_SCRIPT)
        names = ["type_check", "lint", "test_unit"]
        capabilities = _capabilities(names, {})
        capabilities["type_check"] = ["definitely-not-a-binary-g4t"]
        repo = _web_repo(tmp_path / "repo", profile="pr", capabilities=capabilities)

        result = web.run_capabilities(
            {
                "schema_version": 1,
                "capabilities": capabilities,
                "profiles": {"pr": names},
            },
            "pr",
            _head(repo),
            repo,
            fail_fast=fail_fast,
            check_watchdog_evidence=False,
        )

        checks = {c["id"]: c["status"] for c in result["checks"]}
        assert result["status"] == "BLOCKED"
        assert checks["lint"] == "PASS"
        assert ("test_unit" in _markers(repo)) is (not fail_fast)
        assert checks["test_unit"] == ("BLOCKED" if fail_fast else "PASS")

    def test_aborted_run_reports_every_capability_as_aborted(
        self, tmp_path: Path
    ) -> None:
        web = _load_by_path("_g4t_validate_web_quality", WEB_SCRIPT)
        names = ["type_check", "lint", "test_unit"]
        capabilities = _capabilities(names, {})
        repo = _web_repo(tmp_path / "repo", profile="pr", capabilities=capabilities)

        result = web.run_capabilities(
            {
                "schema_version": 1,
                "capabilities": capabilities,
                "profiles": {"pr": names},
            },
            "pr",
            _head(repo),
            repo,
            check_watchdog_evidence=False,
            proc_hooks={
                "register_proc": lambda _proc: True,
                "unregister_proc": lambda _proc: None,
                "is_aborted": lambda: True,
                "terminate_group": lambda _proc: None,
                "heartbeat_interval": 0.1,
            },
        )

        assert [c["status"] for c in result["checks"]] == ["FAIL"] * 3
        assert all("aborted by signal" in c["summary"] for c in result["checks"])
        assert _skip_blockers(result) == []
