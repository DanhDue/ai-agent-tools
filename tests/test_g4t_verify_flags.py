"""Tests for the verify.sh scope flags and the kit quality manifest that uses them.

Covers BDD Scenarios:
- G4T-HP-04: verify.sh --static-only runs the static sections and no suite
- G4T-HP-05: verify.sh --suites-only runs the registered suites and no static section
- G4T-EC-04: verify.sh rejects the two scope flags together
- G4T-EC-05: Every test file under tests is registered in verify.sh exactly once
- G4T-ST-03: The kit manifest keeps its profiles and heavy capability list
- G4T-FR-02: A failing suite fails --suites-only and does not record a passing cache
"""

from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
MANIFEST = REPO_ROOT / ".agents" / "quality" / "python-quality.json"
SUITE_FILE = Path("scripts") / "test_lifecycle_signals.py"
PASSING_SUITE = (
    "import unittest\n\n\n"
    "class SignalsTest(unittest.TestCase):\n"
    "    def test_ok(self) -> None:\n"
    "        self.assertTrue(True)\n\n\n"
    'if __name__ == "__main__":\n'
    "    unittest.main()\n"
)
FAILING_SUITE = PASSING_SUITE.replace("self.assertTrue(True)", 'self.fail("boom")')
SUITE_ENTRY = re.compile(r'\(\s*"\d+",\s*"(?:unittest|pytest|script)",\s*"([^"]+)"')
# Test files that verify.sh leaves out on purpose. Keep this list short and say why.
UNREGISTERED_BY_DESIGN = frozenset(
    {
        # evals/provider_based_quality_check/README.md: evaluation checks stay out of verify.sh.
        "evals/provider_based_quality_check/test_baseline.py",
    }
)


def _run_verify(
    cwd: Path, *args: str, timeout: int = 600
) -> subprocess.CompletedProcess[str]:
    """Run the copy of verify.sh that belongs to cwd without an inherited recursion guard."""
    env = {k: v for k, v in os.environ.items() if k != "VERIFY_SH_ACTIVE"}
    return subprocess.run(
        ["bash", str(cwd / "scripts" / "verify.sh"), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout,
    )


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


def _suite_repo(root: Path, suite_source: str) -> Path:
    """Create a committed git repository holding verify.sh and one lifecycle signals suite."""
    repo = root / "kit"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy2(VERIFY_SH, repo / "scripts" / "verify.sh")
    (repo / SUITE_FILE).write_text(suite_source, encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")
    return repo


def test_g4t_hp_04_static_only_runs_no_suite() -> None:
    """[G4T-HP-04] verify.sh --static-only runs the static sections and no suite."""
    proc = _run_verify(REPO_ROOT, "--static-only")

    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    assert "== 10." in proc.stdout
    assert "PASS — safe to publish" in proc.stdout
    assert "11–16" not in proc.stdout
    assert "test suites" not in proc.stdout


class TestVerifyFlags_Integration:
    """Tier C1 scenarios of the verify.sh scope flags; the class name is the runner provenance."""

    test_g4t_hp_04_static_only_runs_no_suite = staticmethod(
        test_g4t_hp_04_static_only_runs_no_suite
    )

    def test_g4t_hp_05_suites_only_runs_no_static_section(self, tmp_path: Path) -> None:
        """[G4T-HP-05] verify.sh --suites-only runs the registered suites and no static section."""
        repo = _suite_repo(tmp_path, PASSING_SUITE)

        proc = _run_verify(repo, "--suites-only", "--full")

        assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
        assert "Ran 1 test suites" in proc.stdout
        assert "PASS — safe to publish" in proc.stdout
        assert "== 1." not in proc.stdout

    def test_g4t_ec_04_scope_flags_are_mutually_exclusive(self) -> None:
        """[G4T-EC-04] verify.sh rejects the two scope flags together."""
        proc = _run_verify(REPO_ROOT, "--static-only", "--suites-only")

        assert proc.returncode == 2
        assert "mutually exclusive" in proc.stderr
        assert [ln for ln in proc.stdout.splitlines() if ln.startswith("==")] == []

    def test_g4t_ec_05_every_test_file_is_registered_exactly_once(self) -> None:
        """[G4T-EC-05] Every test file under tests is registered in verify.sh exactly once."""
        listed = subprocess.run(
            ["git", "ls-files", "tests/test_*.py"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        registered = Counter(SUITE_ENTRY.findall(VERIFY_SH.read_text(encoding="utf-8")))

        assert listed, "git ls-files returned no tests/test_*.py file"
        wrong = {path: registered[path] for path in listed if registered[path] != 1}
        assert wrong == {}

    def test_g4t_st_03_manifest_keeps_profiles_and_heavy_capabilities(self) -> None:
        """[G4T-ST-03] The kit manifest keeps its profiles and heavy capability list."""
        manifest: dict[str, Any] = json.loads(MANIFEST.read_text(encoding="utf-8"))
        full = ["format", "lint", "type_check", "test", "architecture"]

        assert manifest["heavy_capabilities"] == ["test", "architecture"]
        assert manifest["profiles"] == {
            "pr": ["lint", "test"],
            "epic": full,
            "release": full,
            "scheduled": full,
        }

    def test_g4t_st_03_manifest_commands_use_the_scope_flags(self) -> None:
        """[G4T-ST-03] The manifest test capability runs the suites once and architecture the static sections, both quiet."""
        capabilities = json.loads(MANIFEST.read_text(encoding="utf-8"))["capabilities"]

        assert capabilities["test"] == [
            "bash",
            "scripts/verify.sh",
            "--suites-only",
            "--full",
            "--quiet",
        ]
        assert capabilities["architecture"] == [
            "bash",
            "scripts/verify.sh",
            "--static-only",
            "--quiet",
        ]

    def test_every_tracked_test_file_in_the_repository_is_registered(self) -> None:
        """Obs 2457: a test file outside tests/ that verify.sh never runs fails here."""
        tracked = subprocess.run(
            ["git", "ls-files"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
        test_files = {
            path for path in tracked if re.fullmatch(r"(?:.*/)?test_[^/]*\.py", path)
        }
        registered = set(SUITE_ENTRY.findall(VERIFY_SH.read_text(encoding="utf-8")))

        assert test_files - registered - UNREGISTERED_BY_DESIGN == set()

    def test_every_registered_suite_is_a_file_on_disk(self) -> None:
        """Obs 2457: verify.sh skips a registered path that does not exist, so it must exist."""
        registered = SUITE_ENTRY.findall(VERIFY_SH.read_text(encoding="utf-8"))

        assert [path for path in registered if not (REPO_ROOT / path).is_file()] == []

    def test_g4t_fr_02_failing_suite_fails_and_records_no_cache(
        self, tmp_path: Path
    ) -> None:
        """[G4T-FR-02] A failing suite fails --suites-only and does not record a passing cache."""
        repo = _suite_repo(tmp_path, FAILING_SUITE)

        proc = _run_verify(repo, "--suites-only", "--full")

        assert proc.returncode == 1, proc.stdout[-2000:] + proc.stderr[-2000:]
        assert "FAIL [§11] scripts/test_lifecycle_signals.py" in proc.stdout
        assert "FAILED — fix the above before publishing" in proc.stdout
        assert not (repo / ".git" / ".verify_tests_tree_cache").exists()
