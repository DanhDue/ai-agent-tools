"""Contract tests for Task 07: seven skill and reference updates for landing queue and two-phase ack.

Covers BDD scenario:
- MLQ-FR-05: Updated skill files satisfy markdown lint, links, and byte-cap suite
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

TASK_07_FILES: tuple[str, ...] = (
    "skills/dev-lifecycle/SKILL.md",
    "skills/dev-lifecycle/references/governance-checklists.md",
    "skills/dev-lifecycle/references/orchestration-roles.md",
    "skills/dev-designer/SKILL.md",
    "skills/dev-designer/references/task-template-examples.md",
    "skills/dev-implementation/SKILL.md",
    "skills/dev-implementation/references/worker-execution-rules.md",
    "skills/dev-implementation/references/entry-point-and-resume.md",
    "skills/quality_check/SKILL.md",
    "skills/quality_check/references/gate4-speed-guide.md",
    "skills/impact-analysis/SKILL.md",
    "skills/sync-shared-contracts/SKILL.md",
    "skills/finishing-a-development-branch/SKILL.md",
)

SKILL_FILES: tuple[str, ...] = (
    "skills/dev-lifecycle/SKILL.md",
    "skills/dev-designer/SKILL.md",
    "skills/dev-implementation/SKILL.md",
    "skills/quality_check/SKILL.md",
    "skills/impact-analysis/SKILL.md",
    "skills/sync-shared-contracts/SKILL.md",
    "skills/finishing-a-development-branch/SKILL.md",
)

REQUIRED_CLAUSES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "skills/dev-lifecycle/SKILL.md",
        ("d3nexus landing-queue", "d3nexus back-pressure", "no peer-chat"),
    ),
    (
        "skills/dev-lifecycle/references/governance-checklists.md",
        (
            "Option A",
            "d3nexus landing-queue",
            "d3nexus back-pressure",
            "55 min",
            "PARKED_READY",
            "heavy_gate_turn.lock",
            "10.0 GiB",
            "20.0 GiB",
            "D3NEXUS_GATE_MIN_FREE_DISK_GB",
            "2619",
            "peer chat",
        ),
    ),
    (
        "skills/dev-lifecycle/references/orchestration-roles.md",
        ("d3nexus landing-queue", "peer-chat", "2619"),
    ),
    (
        "skills/dev-designer/SKILL.md",
        ("## Shared & Hot Surfaces", "Unit 0", "Version:"),
    ),
    (
        "skills/dev-designer/references/task-template-examples.md",
        ("## Shared & Hot Surfaces", "Unit 0", "--allow-on-base", "Version:"),
    ),
    (
        "skills/dev-implementation/SKILL.md",
        (
            "base_pin_sha",
            "pin-base",
            "landing-queue enqueue",
            "AWAITING_OWNER",
            "55 min",
            "2619",
        ),
    ),
    (
        "skills/dev-implementation/references/worker-execution-rules.md",
        (
            "base_pin_sha",
            "AWAITING_OWNER",
            "PARKED_READY",
            "55 min",
            "2619",
            "peer-chat",
        ),
    ),
    (
        "skills/dev-implementation/references/entry-point-and-resume.md",
        ("d3nexus back-pressure", "d3nexus landing-queue", "base_pin_sha", "2619"),
    ),
    (
        "skills/quality_check/SKILL.md",
        (
            "heavy_gate_turn.lock",
            "10.0 GiB",
            "20.0 GiB",
            "D3NEXUS_GATE_MIN_FREE_DISK_GB",
            "base_pin_sha",
            "diff_coverage",
            "base_ref_moved",
            "BASE_MOVED_DURING_RUN",
            "2538",
        ),
    ),
    (
        "skills/quality_check/references/gate4-speed-guide.md",
        (
            "heavy_gate_turn.lock",
            "10.0 GiB",
            "20.0 GiB",
            "D3NEXUS_GATE_MIN_FREE_DISK_GB",
            "diff_coverage",
            "base_ref_moved",
            "BASE_MOVED_DURING_RUN",
            "2538",
        ),
    ),
    (
        "skills/impact-analysis/SKILL.md",
        (
            "base_pin_sha",
            'base_mode: "pinned"',
            'base_mode: "branch"',
            "hot_shared_doc",
            "has_divergence",
        ),
    ),
    (
        "skills/sync-shared-contracts/SKILL.md",
        (
            "Unit 0",
            "Version:",
            "--allow-on-base",
            "BASE_BRANCH_ACK_REFUSED",
            "pre_acknowledged_live_snapshot",
            "STALE_SNAPSHOT_REFERENCES",
            "2629",
            "2533",
            "2534",
            "--all-rfcs",
        ),
    ),
    (
        "skills/finishing-a-development-branch/SKILL.md",
        (
            "cmd_land",
            "D3NEXUS_LANDING_TOKEN",
            "pinned_base_not_landing_certified",
            "--break-turn",
            "pass_over_count",
            "park",
            "55 min",
            "PARKED_READY",
            "install-hook",
            "--uninstall",
        ),
    ),
)


def _read(rel_path: str) -> str:
    return (REPO_ROOT / rel_path).read_text(encoding="utf-8")


def _frontmatter_keys(text: str) -> list[str]:
    match = re.match(r"^---\n(.*?)\n---\n", text, flags=re.DOTALL)
    assert match is not None, "Missing YAML frontmatter"
    return re.findall(r"^([A-Za-z_][\w-]*):", match.group(1), flags=re.MULTILINE)


def test_mlq_fr_05_skills_lint_caps_and_policy_clauses() -> None:
    """[MLQ-FR-05] [Tier A - Unit] Updated skill files satisfy markdown lint, links, caps, and required policy clauses."""
    proc = subprocess.run(
        [
            sys.executable,
            "skills/doc_quality_check/resources/scripts/check_document.py",
            *TASK_07_FILES,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "0 findings" in proc.stdout

    assert len(_read("skills/dev-designer/SKILL.md").encode("utf-8")) <= 22528
    assert len(_read("skills/dev-implementation/SKILL.md").split()) <= 4470
    assert len(_read("skills/dev-lifecycle/SKILL.md").split()) <= 2500

    for skill_rel in SKILL_FILES:
        assert _frontmatter_keys(_read(skill_rel)) == ["name", "description"], skill_rel

    sync_text = _read("skills/sync-shared-contracts/SKILL.md")
    assert "forbidden in lifecycle workflows" in sync_text
    assert "never recommend or invoke `--all-rfcs`" in sync_text
    for line in sync_text.splitlines():
        if line.strip().startswith("python3 sync_contracts.py ack"):
            assert "--all-rfcs" not in line, line

    designer_text = _read("skills/dev-designer/SKILL.md")
    assert "## Shared & Hot Surfaces" in designer_text
    assert "Unit 0" in designer_text


@pytest.mark.parametrize(("rel_path", "clauses"), REQUIRED_CLAUSES)
def test_mlq_skill_and_reference_clauses(
    rel_path: str, clauses: tuple[str, ...]
) -> None:
    """Each updated skill and reference document carries its required MLQ policy clauses."""
    text = _read(rel_path)
    missing = [clause for clause in clauses if clause not in text]
    assert missing == [], f"{rel_path} missing clauses: {missing}"
    assert "superpowers:" not in text, f"{rel_path}: stale 'superpowers:' reference"
