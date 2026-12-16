"""Integration tests for the shared production-path classifier (critic and R9 oracle ordering)."""

from __future__ import annotations

from pathlib import Path

import dtrp_support
import pcb_support
import pytest
import vint_support

critic_review = vint_support.load_script_module("critic_review")
design_risks = vint_support.load_script_module("design_risks")
audit_epic = vint_support.load_script_module("audit_epic")


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")


def _subdir(root: Path, name: str) -> Path:
    path = root / name
    path.mkdir()
    return path


def _section_lines(report: str, heading: str) -> list[str]:
    lines = report.splitlines()
    marker = f"### {heading}"
    assert marker in lines, f"missing section {marker!r} in:\n{report}"
    start = lines.index(marker) + 1
    body: list[str] = []
    for line in lines[start:]:
        if line.startswith(("### ", "Result:")):
            break
        if line.strip():
            body.append(line)
    return body


@pytest.fixture(scope="module")
def hp05_epic(tmp_path_factory: pytest.TempPathFactory) -> vint_support.FixtureEpic:
    root = tmp_path_factory.mktemp("pcb_hp05")
    return pcb_support.audit_epic(
        root,
        main_charter=pcb_support.OSS_CHARTER_TEXT,
        files={"skills/demo/SKILL.md": "# Demo Skill\nUpdated behaviour.\n"},
    )


def test_pcb_hp_05_a_declared_behaviour_document_makes_the_critic_required(
    hp05_epic: vint_support.FixtureEpic,
) -> None:
    """[PCB-HP-05] [Tier C - Integration] A declared behaviour document makes the critic required."""
    merge_base = vint_support.git(hp05_epic.worktree, "merge-base", "main", "HEAD")

    changed = critic_review.production_paths_changed(hp05_epic.worktree, merge_base)
    assert changed == ["skills/demo/SKILL.md"]

    result = pcb_support.run_audit(hp05_epic)
    assert result.returncode == 0, result.stdout + result.stderr

    critic_lines = _section_lines(result.stdout, "Red-Team Review")
    assert any(
        "missing — required: 1 production paths changed" in line
        for line in critic_lines
    ), critic_lines
    human_lines = [
        line
        for line in result.stdout.splitlines()
        if line.startswith("HUMAN_READ_REQUIRED:")
    ]
    assert len(human_lines) == 1
    assert "review-missing" in human_lines[0]


@pytest.mark.parametrize(
    ("case_name", "main_charter"),
    [
        ("no-charter", None),
        ("empty-behaviour-key", pcb_support.charter_text(behaviour_doc_paths=[])),
    ],
)
def test_pcb_ar_01_without_the_behaviour_key_the_classification_is_the_one_of_1_45_0(
    tmp_path: Path,
    case_name: str,
    main_charter: str | None,
) -> None:
    """[PCB-AR-01] [Tier C - Integration] Without the behaviour key the classification is the one of 1.45.0."""
    epic = pcb_support.audit_epic(
        _subdir(tmp_path, case_name),
        main_charter=main_charter,
        files={
            "skills/demo/SKILL.md": "# Demo Skill\nUpdated.\n",
            "src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b + 1\n",
        },
    )
    merge_base = vint_support.git(epic.worktree, "merge-base", "main", "HEAD")

    changed = critic_review.production_paths_changed(epic.worktree, merge_base)
    assert changed == ["src/calc.py"]


@pytest.mark.parametrize(
    ("case_name", "charter", "gamma_allowed", "expect_r9_fail", "expect_rc"),
    [
        (
            "oss-exact-doc",
            pcb_support.OSS_CHARTER_TEXT,
            ["skills/demo/SKILL.md"],
            True,
            1,
        ),
        ("no-charter", None, ["skills/demo/SKILL.md"], False, 0),
        (
            "empty-behaviour-key",
            pcb_support.charter_text(behaviour_doc_paths=[]),
            ["skills/demo/SKILL.md"],
            False,
            0,
        ),
        (
            "oss-single-star-glob",
            pcb_support.OSS_CHARTER_TEXT,
            ["skills/*"],
            False,
            None,
        ),
    ],
)
def test_pcb_ar_06_oracle_ordering_sees_a_declared_document_as_production(
    tmp_path: Path,
    case_name: str,
    charter: str | None,
    gamma_allowed: list[str],
    expect_r9_fail: bool,
    expect_rc: int | None,
) -> None:
    """[PCB-AR-06] [Tier C - Integration] Oracle ordering sees a declared document as production."""
    repo = pcb_support.design_repo(
        _subdir(tmp_path, case_name),
        charter=charter,
        hld=dtrp_support.refactor_hld(),
        tasks=dtrp_support.refactor_tasks(gamma_allowed=gamma_allowed),
    )

    result = dtrp_support.readiness(repo)
    oracle_fail = (
        "R9 FAIL task_03_gamma edits existing production code "
        "and is not blocked by oracle task task_01_alpha"
    )
    if expect_rc is not None:
        assert result.returncode == expect_rc, result.stdout + result.stderr
    if expect_r9_fail:
        assert oracle_fail in result.stdout
        assert "unpinned: skills/demo/SKILL.md" not in result.stdout
        assert "unpinned: src/fmt.py" in result.stdout
    else:
        assert "R9 PASS" in result.stdout, result.stdout + result.stderr
        assert "task_03_gamma edits existing production code" not in result.stdout
        assert "unpinned: skills/demo/SKILL.md" not in result.stdout


def test_pcb_fr_06_an_invalid_charter_reaches_the_critic_and_r9_as_an_error_never_as_defaults(
    tmp_path: Path,
) -> None:
    """[PCB-FR-06] [Tier C - Integration] An invalid charter reaches the critic and R9 as an error, never as defaults."""
    epic = pcb_support.audit_epic(
        _subdir(tmp_path, "critic"),
        main_charter=pcb_support.OSS_CHARTER_TEXT,
        files={
            "src/calc.py": "def add(a: int, b: int) -> int:\n    return a + b + 1\n"
        },
    )
    vint_support.commit(
        epic.worktree,
        "[DEMO] Corrupt charter",
        {pcb_support.CHARTER_PATH: "not json"},
    )
    merge_base = vint_support.git(epic.worktree, "merge-base", "main", "HEAD")

    with pytest.raises(RuntimeError, match=r"^charter: "):
        critic_review.production_paths_changed(epic.worktree, merge_base)

    critic_items, critic_code = audit_epic.audit_critic(
        epic.worktree, epic.epic_dir, epic.base
    )
    assert critic_code == "review-missing"
    assert any(
        line.startswith("missing — the review state could not be read: charter: ")
        for line in critic_items
    ), critic_items

    repo = pcb_support.design_repo(
        _subdir(tmp_path, "readiness"),
        charter="not json",
        hld=dtrp_support.refactor_hld(),
        tasks=dtrp_support.refactor_tasks(),
    )
    result = dtrp_support.readiness(repo)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "R9 FAIL charter: charter is not valid JSON" in result.stdout
    assert "DESIGN_RISKS:" not in result.stdout
    assert "unpinned:" not in result.stdout


def test_doc_suffixes_bound_to_charter_and_feature_kind_skips_classifier(
    tmp_path: Path,
) -> None:
    """[PCB-AR-01] [Tier C - Integration] design_risks.DOC_SUFFIXES binds to project_charter and feature kind skips classifier."""
    project_charter = pcb_support.charter_module()
    assert design_risks.DOC_SUFFIXES == project_charter.DOC_SUFFIXES

    repo = pcb_support.design_repo(
        _subdir(tmp_path, "feature_invalid"), charter="not json"
    )
    result = dtrp_support.readiness(repo)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "R9 PASS" in result.stdout
    assert "R9 FAIL charter:" not in result.stdout
    assert "R10 FAIL charter: charter is not valid JSON" in result.stdout
