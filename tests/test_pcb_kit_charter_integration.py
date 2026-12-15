"""Integration tests for the kit's own charter and the charter template."""

from __future__ import annotations

import os
import subprocess

import pcb_support
import pytest

_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

_EXPECTED_LOAD_BEARING = (
    "rules/**",
    ".agents/**",
    "hooks/**",
    "hooks.json",
    "plugin.json",
    ".claude-plugin/**",
    ".codex-plugin/**",
    "scripts/verify.sh",
)
_EXPECTED_BEHAVIOUR_DOCS = (
    "skills/**/*.md",
    "rules/**/*.md",
)


@pytest.fixture(scope="module")
def tracked_kit_files() -> tuple[str, ...]:
    """Return all tracked paths in the kit repository via `git ls-files`."""
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS}
    result = subprocess.run(
        ["git", "-C", str(pcb_support.KIT_ROOT), "ls-files"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return tuple(line for line in result.stdout.splitlines() if line)


def test_pcb_hp_11_the_kits_own_charter_and_the_template_are_valid(
    tracked_kit_files: tuple[str, ...],
) -> None:
    """[PCB-HP-11] [Tier C - Integration] The kit's own charter and the template are valid."""
    charter_mod = pcb_support.charter_module()

    kit_charter_path = pcb_support.KIT_ROOT / ".agents" / "config" / "charter.json"
    template_path = pcb_support.KIT_ROOT / "templates" / "charter.json"

    assert kit_charter_path.is_file(), f"missing kit charter: {kit_charter_path}"
    assert template_path.is_file(), f"missing charter template: {template_path}"

    kit_charter = charter_mod.parse_charter(
        kit_charter_path.read_text(encoding="utf-8")
    )
    template_charter = charter_mod.parse_charter(
        template_path.read_text(encoding="utf-8")
    )

    assert kit_charter.tier == "oss"
    assert kit_charter.max_epics_awaiting_finish == 3
    assert kit_charter.load_bearing_paths == _EXPECTED_LOAD_BEARING
    assert kit_charter.behaviour_doc_paths == _EXPECTED_BEHAVIOUR_DOCS
    assert charter_mod.load_charter(pcb_support.KIT_ROOT) == kit_charter

    assert tracked_kit_files, "git ls-files returned no tracked files"
    for glob in kit_charter.load_bearing_paths + kit_charter.behaviour_doc_paths:
        assert any(
            charter_mod.path_matches(glob, tracked) for tracked in tracked_kit_files
        ), f"kit charter glob matches no tracked file: {glob}"

    assert template_charter.tier == "greenfield"
    assert template_charter.load_bearing_paths == ()
    assert template_charter.behaviour_doc_paths == ()
    assert template_charter.max_epics_awaiting_finish == 3
