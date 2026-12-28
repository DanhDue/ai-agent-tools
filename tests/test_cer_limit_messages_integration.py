"""A stopped run says how to get more (epic claim_evidence_rules).

Covers BDD Scenarios:
- CER-HP-07: A run that is stopped for its time says how to get more
- CER-EC-05: A run that is stopped for its memory says how to get more
"""

from __future__ import annotations

import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNNER = REPO_ROOT / "scripts" / "safe_command_runner.py"
NOT_A_FAILURE = "This is a limit of the runner, not a test failure."
HOST_AT_EASE = (
    '{"memorystatus_level": 80, "reclaimable_ram_pct": 80.0,'
    ' "swap_used_gb": 0.0, "swap_free_gb": 50.0}'
)
RUNNER_WAIT_SECS = 20
SLEEPER = [sys.executable, "-c", "import time; time.sleep(30)"]
MEMORY_HOLDER = [
    sys.executable,
    "-c",
    "import time\ntext = 'a' * (120 * 1024 * 1024)\ntime.sleep(30)\n",
]


class Stopped(NamedTuple):
    """What the runner left behind when it stopped a command."""

    code: int
    line: str
    stderr: str


@pytest.fixture(autouse=True)
def _isolated_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test, and each process it starts, away from the host."""
    home = tmp_path / "home"
    home.mkdir()
    for key in ("HOME", "REAL_HOME"):
        monkeypatch.setenv(key, str(home))
    monkeypatch.setenv("D3N_TEST_SLOT_DIR", str(tmp_path / "slots"))
    monkeypatch.setenv("D3N_SIMULATE_HOST_METRICS", HOST_AT_EASE)
    monkeypatch.setenv("D3N_MAX_PGID_RSS_MB", "1500")
    monkeypatch.delenv("D3N_SAFE_RUNNER_HELD_DIR", raising=False)
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")


def _run_runner(runner: Path, args: list[str], command: list[str]) -> Stopped:
    """Start the runner, wait until it has stopped the command, end it by its own id."""
    proc = subprocess.Popen(
        [sys.executable, str(runner), *args, "--", *command],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _, stderr = proc.communicate(timeout=RUNNER_WAIT_SECS)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    lines = [ln for ln in stderr.splitlines() if "KILLED: PGID " in ln]
    return Stopped(proc.returncode, lines[0] if len(lines) == 1 else "", stderr)


def _limit_line(first: str, cap: int, runner: Path, option: str) -> re.Pattern[str]:
    """The whole KILLED line: `first` is a regex for the first sentence."""
    where = re.escape(shlex.quote(str(runner.resolve())))
    return re.compile(
        rf"\[safe_command_runner\] {first}\. {re.escape(NOT_A_FAILURE)}"
        rf" Highest memory seen: (?P<peak>\d+) MB of {cap} MB\."
        rf" To raise the limit: python3 {where} --profile raw"
        rf" {re.escape(option)} -- <command>"
    )


def test_cer_hp_07_a_run_that_is_stopped_for_its_time_says_how_to_get_more(
    tmp_path: Path,
) -> None:
    """[CER-HP-07] [Tier C - Integration] a run that is stopped for its time says how to get more."""
    spaced = tmp_path / "runner dir"
    spaced.mkdir()
    copy = spaced / RUNNER.name
    shutil.copy2(RUNNER, copy)
    cases = [(RUNNER, []), (RUNNER, ["--profile", "raw"]), (copy, ["--profile", "raw"])]
    for runner, profile_args in cases:
        stopped = _run_runner(
            runner, [*profile_args, "--wall-timeout-secs", "1"], SLEEPER
        )
        seen = f"{runner} {profile_args}: {stopped.stderr!r}"
        assert stopped.code == 124, f"exit code is not 124 for {seen}"
        expected = _limit_line(
            r"KILLED: PGID \d+ exceeded 1\.0s wall timeout",
            1500,
            runner,
            "--wall-timeout-secs <seconds>",
        )
        assert expected.fullmatch(stopped.line), f"the KILLED line differs for {seen}"


def test_cer_ec_05_a_run_that_is_stopped_for_its_memory_says_how_to_get_more() -> None:
    """[CER-EC-05] [Tier C - Integration] a run that is stopped for its memory says how to get more."""
    stopped = _run_runner(RUNNER, ["--max-pgid-rss-mb", "32"], MEMORY_HOLDER)
    seen = repr(stopped.stderr)
    assert stopped.code == 137, f"exit code is not 137: {seen}"
    expected = _limit_line(
        r"KILLED: PGID \d+ \((?P<rss>\d+\.\d) MB\) exceeded 32 MB RSS ceiling",
        32,
        RUNNER,
        "--max-pgid-rss-mb <megabytes>",
    )
    found = expected.fullmatch(stopped.line)
    assert found, f"the KILLED line differs: {seen}"
    assert int(found["peak"]) > 32, f"the peak is no real measurement: {seen}"
    assert int(found["peak"]) >= int(float(found["rss"])), f"peak below kill: {seen}"
