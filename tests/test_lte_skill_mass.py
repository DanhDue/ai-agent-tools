"""Tier C1 integration tests for Task 03: the two always-loaded skills shed bulk into references.

Covers BDD scenarios:
- LTE-HP-05: The slimmed skills stay under their byte caps
- LTE-ST-05: Sections moved out of a skill exist once in its references and are linked
- LTE-AR-07: Links and anchors resolve after the skill text moves
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess

REPO_ROOT = Path(__file__).resolve().parents[1]
TASK_OBSERVER = REPO_ROOT / "skills" / "task-observer"
SUBAGENT_DRIVEN = REPO_ROOT / "skills" / "subagent-driven-development"

TASK_OBSERVER_CAP = 6144
SUBAGENT_DRIVEN_CAP = 20480

TASK_OBSERVER_MOVED = (
    "How to Log",
    "Session Start Protocol",
    "Surfacing Protocol",
    "Acting on Observations",
)
SUBAGENT_DRIVEN_MOVED = ("Setup", "Model Selection", "Example Workflow")

RELATIVE_REFERENCE_LINK = re.compile(r"\]\((references/[^)#\s]+\.md)(?:#[^)]*)?\)")


def _frontmatter_keys(text: str) -> list[str]:
    match = re.match(r"^---\n(.*?)\n---\n", text, flags=re.DOTALL)
    assert match is not None, "SKILL.md has no YAML frontmatter"
    return re.findall(r"^([A-Za-z_][\w-]*):", match.group(1), flags=re.MULTILINE)


def _reference_files(skill_dir: Path) -> list[Path]:
    files = sorted((skill_dir / "references").glob("*.md"))
    assert files, f"{skill_dir.name}/references holds no Markdown file"
    return files


def _headings_by_file(skill_dir: Path, heading: str) -> dict[str, int]:
    """Count the headings whose text is exactly `heading`, per reference file, outside code fences."""
    pattern = re.compile(rf"^#{{1,6}}\s+{re.escape(heading)}\s*$")
    found: dict[str, int] = {}
    for path in _reference_files(skill_dir):
        in_fence = False
        count = 0
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("```"):
                in_fence = not in_fence
            elif not in_fence and pattern.match(line):
                count += 1
        if count:
            found[path.name] = count
    return found


def _linked_references(skill_md: Path) -> set[str]:
    return set(RELATIVE_REFERENCE_LINK.findall(skill_md.read_text(encoding="utf-8")))


class TestLteSkillMass_Integration:
    """Tier C1 scenarios of the skill mass reduction; the class name is the runner provenance."""

    def test_lte_hp_05_slimmed_skills_stay_under_their_caps(self) -> None:
        """[LTE-HP-05] The slimmed skills stay under their byte caps."""
        for skill_md, cap in (
            (TASK_OBSERVER / "SKILL.md", TASK_OBSERVER_CAP),
            (SUBAGENT_DRIVEN / "SKILL.md", SUBAGENT_DRIVEN_CAP),
        ):
            data = skill_md.read_bytes()
            assert len(data) <= cap, (
                f"{skill_md.relative_to(REPO_ROOT)} is {len(data)} bytes, cap {cap}"
            )
            keys = _frontmatter_keys(data.decode("utf-8"))
            assert keys == ["name", "description"], (
                f"{skill_md.relative_to(REPO_ROOT)} frontmatter keys {keys}"
            )

    def test_lte_st_05_moved_sections_exist_once_and_are_linked(self) -> None:
        """[LTE-ST-05] Sections moved out of a skill exist once in its references and are linked."""
        for skill_dir, moved in (
            (TASK_OBSERVER, TASK_OBSERVER_MOVED),
            (SUBAGENT_DRIVEN, SUBAGENT_DRIVEN_MOVED),
        ):
            linked = _linked_references(skill_dir / "SKILL.md")
            holders: set[str] = set()
            for heading in moved:
                found = _headings_by_file(skill_dir, heading)
                assert len(found) == 1, (
                    f"{skill_dir.name}: heading {heading!r} is in {found or 'no reference file'}"
                )
                (name, count), *_ = found.items()
                assert count == 1, (
                    f"{skill_dir.name}: heading {heading!r} occurs {count} times in {name}"
                )
                holders.add(name)
            for name in sorted(holders):
                assert f"references/{name}" in linked, (
                    f"{skill_dir.name}/SKILL.md has no relative link to references/{name}"
                )

    def test_lte_ar_07_links_and_anchors_resolve_after_the_skill_text_moves(
        self,
    ) -> None:
        """[LTE-AR-07] Links and anchors resolve after the skill text moves."""
        env = {k: v for k, v in os.environ.items() if k != "VERIFY_SH_ACTIVE"}
        env["GIT_CONFIG_GLOBAL"] = "/dev/null"
        proc = subprocess.run(
            ["bash", "scripts/verify.sh", "--static-only", "--quiet"],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
