"""task-observer log anchoring: id allocation skips date-named files (obs #2060); the kit
SessionStart hook injects the pinned shared log path (obs #2050)."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "task-observer"
DOCS = (
    SKILL_DIR / "references" / "how-to-log.md",
    SKILL_DIR / "references" / "observation-log.md",
)


def _id_snippet(doc: Path) -> str:
    blocks = re.findall(
        r"```bash\n(.*?)```", doc.read_text(encoding="utf-8"), re.DOTALL
    )
    matches = [b for b in blocks if "next_id=$(( hi + 1 ))" in b]
    assert len(matches) == 1, f"expected one id snippet in {doc}"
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


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.name)
def test_documented_id_snippet_skips_date_prefixed_files(
    workspace: Path, doc: Path
) -> None:
    proc = subprocess.run(
        ["bash", "-c", _id_snippet(doc)], cwd=workspace, capture_output=True, text=True
    )
    assert proc.returncode == 0, proc.stderr
    floor = workspace / "skill-observations/observation-log/archive/.id-floor"
    assert floor.read_text(encoding="utf-8").strip() == "6"


def test_migrate_id_floor_skips_date_prefixed_files(workspace: Path) -> None:
    spec = importlib.util.spec_from_file_location(
        "migrate_log", SKILL_DIR / "scripts" / "migrate-log.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert (
        mod.id_floor_from([str(workspace / "skill-observations/observation-log")]) == 5
    )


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
