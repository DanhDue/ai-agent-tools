"""Task 07 of gate_parity_round2: the skill texts state the new order, the new commands and the three routes of Stage 3.

Covers: GPR-HP-07, GPR-EC-07, GPR-ST-07, GPR-AR-07, GPR-FR-07.

The tests read text files of the kit and start only `check_document.py`; they need no test repository.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

import gpr_support

DEV_LIFECYCLE = "skills/dev-lifecycle/SKILL.md"
DEV_IMPLEMENTATION = "skills/dev-implementation/SKILL.md"
CROSS_MODEL_REVIEW = "skills/cross-model-review/SKILL.md"
QUALITY_CHECK = "skills/quality_check/SKILL.md"
PR_REVIEW = "skills/pr_review/SKILL.md"
ENTRY_POINT = "skills/dev-implementation/references/entry-point-and-resume.md"
WORKER_RULES = "skills/dev-implementation/references/worker-execution-rules.md"
ORCHESTRATION_ROLES = "skills/dev-lifecycle/references/orchestration-roles.md"
FINISHING = "skills/finishing-a-development-branch/SKILL.md"
GROUNDING = "skills/dev-designer/references/design-grounding-checklists.md"
REVIEW_RULES = "skills/principal-review/references/principal-review-rules.md"
CRITICAL_RULES = "rules/CRITICAL_RULES.md"
LIFECYCLES = "docs/lifecycles.en.md"
README = "README.md"
CHECK_DOCUMENT = (
    gpr_support.KIT_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)

# The 20 text files that the patch of the epic edits.
TEXT_FILES = (
    README,
    LIFECYCLES,
    CRITICAL_RULES,
    CROSS_MODEL_REVIEW,
    "skills/cross-model-review/references/review-triage.md",
    GROUNDING,
    "skills/dev-designer/references/design-risk-sections.md",
    "skills/dev-designer/references/verification-row-grammar.md",
    DEV_IMPLEMENTATION,
    ENTRY_POINT,
    WORKER_RULES,
    DEV_LIFECYCLE,
    "skills/dev-lifecycle/references/autonomous-mode.md",
    "skills/dev-lifecycle/references/governance-checklists.md",
    ORCHESTRATION_ROLES,
    FINISHING,
    "skills/principal-review/SKILL.md",
    REVIEW_RULES,
    QUALITY_CHECK,
    "skills/sync-shared-contracts/SKILL.md",
)

LIFECYCLE_FOLDERS = (
    "skills/dev-lifecycle",
    "skills/dev-implementation",
    "skills/cross-model-review",
    "skills/sync-shared-contracts",
    "skills/principal-review",
)
SMALLER_PROFILE = ("--profile pr", "(`pr`)", "quality_check profile pr")
BASE_GATE_RUN = "d3nexus base-gate run"


@pytest.fixture(autouse=True)
def isolated_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """HOME, REAL_HOME and the lock and worker folders are folders of `tmp_path`; no git pointer of the caller leaks in."""
    for name, folder in (
        ("HOME", "_home"),
        ("REAL_HOME", "_home"),
        ("D3NEXUS_LOCK_DIR", "_locks"),
        ("D3NEXUS_WORKER_DIR", "_workers"),
    ):
        path = tmp_path / folder
        path.mkdir(exist_ok=True)
        monkeypatch.setenv(name, str(path))
    for name in gpr_support.AMBIENT:
        monkeypatch.delenv(name, raising=False)


def _read(relative: str) -> str:
    return (gpr_support.KIT_ROOT / relative).read_text(encoding="utf-8")


def _missing(requirements: Mapping[str, Sequence[str]]) -> list[str]:
    """`file: phrase` for each phrase that its file does not hold."""
    return [
        f"{relative}: {phrase}"
        for relative, phrases in requirements.items()
        for phrase in phrases
        if phrase not in _read(relative)
    ]


def _lifecycle_texts() -> dict[str, str]:
    """The Markdown files of the lifecycle folders and of the two single files; `.vi.md` mirrors are skipped before a file is opened."""
    root = gpr_support.KIT_ROOT
    paths = [
        path
        for folder in LIFECYCLE_FOLDERS
        for path in sorted((root / folder).rglob("*.md"))
        if not path.name.endswith(".vi.md")
    ]
    paths += [root / CRITICAL_RULES, root / LIFECYCLES]
    return {
        str(path.relative_to(root)): path.read_text(encoding="utf-8") for path in paths
    }


def test_gpr_hp_07_the_texts_tell_the_orchestrator_to_test_the_base_and_to_complete_the_receipt() -> (
    None
):
    """[GPR-HP-07] [Tier C - Integration] the texts tell the orchestrator to test the base, to mark the receipt and to complete it after the review"""
    states = ("PASS", "RED", "UNKNOWN", "NOT_CONFIGURED")
    entry_point = _read(ENTRY_POINT)

    missing = _missing(
        {
            DEV_IMPLEMENTATION: [
                f"{BASE_GATE_RUN} --base develop --epic-dir <epic_dir>",
                "--mark-pre-review-complete",
                "--finalize-pre-review --epic-dir <epic_dir>",
                "--mark-gate4-complete",
            ],
            ENTRY_POINT: [
                "Base gate owner: <provider>:<capability> -> task_NN",
                "--force",
                *(f"BASE_GATE: {state}" for state in states),
            ],
            QUALITY_CHECK: ["--finalize-pre-review", "--mark-pre-review-complete"],
            ORCHESTRATION_ROLES: ["--finalize-pre-review", BASE_GATE_RUN],
            CROSS_MODEL_REVIEW: ["--finalize-pre-review"],
            README: [BASE_GATE_RUN],
        }
    )

    assert not missing, missing
    assert re.search(r"^## Base Gate$", entry_point, flags=re.MULTILINE)


def test_gpr_ec_07_the_edited_texts_keep_their_size_limits_and_their_links(
    tmp_path: Path,
) -> None:
    """[GPR-EC-07] [Tier C - Integration] the edited texts keep their size limits and their links"""
    rules = _read(CRITICAL_RULES)
    words = {
        CRITICAL_RULES: (len(rules.split()), 1000),
        DEV_LIFECYCLE: (len(_read(DEV_LIFECYCLE).split()), 2495),
        DEV_IMPLEMENTATION: (len(_read(DEV_IMPLEMENTATION).split()), 4470),
    }

    proc = gpr_support.run(tmp_path, gpr_support.KIT_ROOT, CHECK_DOCUMENT, *TEXT_FILES)

    assert len(TEXT_FILES) == len(set(TEXT_FILES)) == 20
    assert len(rules.encode("utf-8")) <= 8192
    assert {k: v for k, v in words.items() if v[0] > v[1]} == {}
    assert proc.returncode == 0, f"{proc.stdout}{proc.stderr}"


def test_gpr_st_07_the_texts_hold_the_three_missing_routes_of_stage_3() -> None:
    """[GPR-ST-07] [Tier C - Integration] the texts hold the three missing routes of Stage 3"""
    missing = _missing(
        {
            ORCHESTRATION_ROLES: [
                "A fixer that needs a new `(amend)` bullet",
                "A blocker that contradicts a frozen fact",
            ],
            WORKER_RULES: [
                "The order is fixed: the fixer stops",
                "A commit of `.agents/contract_sync.json`",
            ],
            FINISHING: [
                "`base_behind` is the number of commits on the base that the branch lacks"
            ],
        }
    )

    assert not missing, missing


def test_gpr_ar_07_no_lifecycle_text_sends_the_gate_before_the_review_to_the_smaller_profile() -> (
    None
):
    """[GPR-AR-07] [Tier C - Integration] no lifecycle text sends the gate before the review to the smaller profile"""
    texts = _lifecycle_texts()
    skills = (DEV_LIFECYCLE, DEV_IMPLEMENTATION, CROSS_MODEL_REVIEW)

    offenders = [
        f"{relative}: {phrase}"
        for relative, text in texts.items()
        for phrase in SMALLER_PROFILE
        if phrase in text
    ]
    without_epic = [
        relative for relative in skills if "--profile epic" not in texts[relative]
    ]

    assert set(skills) <= set(texts)
    assert not any(relative.endswith(".vi.md") for relative in texts)
    assert not offenders, offenders
    assert not without_epic, without_epic
    assert "profile pr" in _read(PR_REVIEW)


def test_gpr_fr_07_the_author_and_the_reviewer_are_asked_the_same_four_questions() -> (
    None
):
    """[GPR-FR-07] [Tier C - Integration] the author and the reviewer are asked the same four questions"""
    missing = _missing(
        {
            GROUNDING: [
                "Exact File Sets",
                "Old Values of a Changed Rule",
                "Scope of a Check",
                "Comparison Experiments",
            ],
            REVIEW_RULES: [
                "Exact File Sets & Old Rule Values",
                "Scope of a Check",
                "Comparison Experiments",
            ],
        }
    )

    assert not missing, missing


def test_gate_4_criteria_and_command_table_match_the_commands() -> None:
    """The Gate 4 criteria name both ways to certify an `epic` receipt, and the README row offers `--force` for `run` alone."""
    criteria = next(
        line
        for line in _read(DEV_LIFECYCLE).splitlines()
        if line.startswith("3. `@quality_check` returns")
    )
    row = next(
        line for line in _read(README).splitlines() if "d3nexus base-gate" in line
    )
    spans = row.split("`")[1::2]
    after_show = [span.split("show", 1)[1] for span in spans if "show" in span]

    assert "--mark-gate4-complete" in criteria
    assert "--finalize-pre-review" in criteria
    assert after_show
    assert not [tail for tail in after_show if "--force" in tail]
    assert any("base-gate run" in span and "--force" in span for span in spans)
