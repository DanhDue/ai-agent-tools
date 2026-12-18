"""task-observer log anchoring: id allocation skips date-named files (obs #2060); the kit
SessionStart hook injects the pinned shared log path (obs #2050); the standalone id snippet
takes the kit lock and lives in one reference only."""

from __future__ import annotations

import fcntl
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "task-observer"
HOW_TO_LOG = SKILL_DIR / "references" / "how-to-log.md"
OBSERVATION_LOG = SKILL_DIR / "references" / "observation-log.md"
WHAT_TO_OBSERVE = SKILL_DIR / "references" / "what-to-observe.md"
LOG_REL = "skill-observations/observation-log"


def _id_snippets(doc: Path) -> list[str]:
    blocks = re.findall(
        r"```bash\n(.*?)```", doc.read_text(encoding="utf-8"), re.DOTALL
    )
    return [b for b in blocks if '> "$d/archive/.id-floor"' in b]


def _id_snippet() -> str:
    matches = _id_snippets(OBSERVATION_LOG)
    assert len(matches) == 1, f"expected one id snippet in {OBSERVATION_LOG}"
    return matches[0]


@pytest.fixture()
def workspace(tmp_path: Path) -> Path:
    log = tmp_path / "skill-observations" / "observation-log"
    (log / "archive").mkdir(parents=True)
    (log / "0005-real-entry.md").write_text("---\nid: 5\n---\n", encoding="utf-8")
    (log / "2026-11-25-date-named-entry.md").write_text("---\n---\n", encoding="utf-8")
    (log / "archive" / "0003-old.md").write_text("---\nid: 3\n---\n", encoding="utf-8")
    (log / "archive" / ".id-floor").write_text("4\n", encoding="utf-8")
    return tmp_path


def test_id_snippet_is_kept_in_one_reference_only() -> None:
    assert len(_id_snippets(OBSERVATION_LOG)) == 1
    assert _id_snippets(HOW_TO_LOG) == []
    assert _id_snippets(WHAT_TO_OBSERVE) == []


@pytest.mark.parametrize("doc", [HOW_TO_LOG, OBSERVATION_LOG, WHAT_TO_OBSERVE])
def test_references_send_kit_sessions_to_obs_new(doc: Path) -> None:
    assert "d3nexus obs-new" in doc.read_text(encoding="utf-8")


@pytest.mark.parametrize("shell", ["bash", "zsh", "sh"])
def test_documented_id_snippet_skips_date_prefixed_files(
    workspace: Path, shell: str
) -> None:
    if shutil.which(shell) is None:
        pytest.skip(f"{shell} is not installed")
    proc = subprocess.run(
        [shell, "-c", _id_snippet()],
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "0006"
    floor = workspace / LOG_REL / "archive" / ".id-floor"
    assert floor.read_text(encoding="utf-8").strip() == "6"


@pytest.mark.parametrize("shell", ["bash", "zsh", "sh"])
def test_documented_id_snippet_stops_when_the_log_is_missing(
    tmp_path: Path, shell: str
) -> None:
    if shutil.which(shell) is None:
        pytest.skip(f"{shell} is not installed")
    proc = subprocess.run(
        [shell, "-c", _id_snippet()],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode != 0
    assert "ID COMMAND BROKEN" in proc.stdout
    assert list(tmp_path.iterdir()) == []


def test_documented_id_snippet_reads_zero_padded_ids_as_decimal(
    workspace: Path,
) -> None:
    (workspace / LOG_REL / "0019-zero-padded.md").write_text(
        "---\nid: 19\n---\n", encoding="utf-8"
    )
    proc = subprocess.run(
        ["bash", "-c", _id_snippet()],
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "0020"


def test_documented_id_snippet_waits_for_the_kit_lock(workspace: Path) -> None:
    proc: subprocess.Popen[str] | None = None
    try:
        with (workspace / LOG_REL / ".obs.lock").open("a+", encoding="utf-8") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            proc = subprocess.Popen(
                ["bash", "-c", _id_snippet()],
                cwd=workspace,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            with pytest.raises(subprocess.TimeoutExpired):
                proc.wait(timeout=1.0)
        out, err = proc.communicate(timeout=30)
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0, err
    assert out.strip() == "0006"


def test_concurrent_documented_id_snippets_issue_unique_ids(workspace: Path) -> None:
    writers = 8
    snippet = _id_snippet()
    procs = [
        subprocess.Popen(
            ["bash", "-c", snippet],
            cwd=workspace,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(writers)
    ]
    try:
        results = [proc.communicate(timeout=60) for proc in procs]
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.kill()
    assert [proc.returncode for proc in procs] == [0] * writers, results
    issued = sorted(out.strip() for out, _err in results)
    assert issued == [f"{n:04d}" for n in range(6, 6 + writers)]
    floor = workspace / LOG_REL / "archive" / ".id-floor"
    assert floor.read_text(encoding="utf-8").strip() == str(5 + writers)


def test_migrate_id_floor_skips_date_prefixed_files(workspace: Path) -> None:
    spec = importlib.util.spec_from_file_location(
        "migrate_log", SKILL_DIR / "scripts" / "migrate-log.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.id_floor_from([str(workspace / LOG_REL)]) == 5


@pytest.mark.parametrize("pinned", [True, False])
def test_session_start_hook_injects_pinned_observation_log(
    tmp_path: Path, pinned: bool
) -> None:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("D3NEXUS_OBS_DIR", "D3NEXUS_HEADLESS")
    }
    env["CLAUDE_PLUGIN_ROOT"] = str(REPO_ROOT)
    obs_dir = tmp_path / "shared" / "skill-observations"
    obs_dir.mkdir(parents=True)
    if pinned:
        env["D3NEXUS_OBS_DIR"] = str(obs_dir)
    hook = subprocess.run(
        ["bash", "hooks/session-start"],
        input="{}",
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert hook.returncode == 0, hook.stderr
    context = json.loads(hook.stdout)["hookSpecificOutput"]["additionalContext"]
    assert (f"{obs_dir}/observation-log/" in context) is pinned
