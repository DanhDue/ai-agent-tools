"""Tier C tests of readiness rule R9 and the DESIGN_RISKS block on the fixture repository."""

from __future__ import annotations

from pathlib import Path

import pytest
import vint_support

import dtrp_support as ds

BLOCK_FEATURE = "DESIGN_RISKS: kind=feature design_model=claude-opus-5-5 lcd=3 oracle=n/a unpinned=n/a"


def test_dtrp_hp_02_a_feature_epic_passes_r9_and_prints_the_block_before_the_result_line(
    tmp_path: Path,
) -> None:
    """[DTRP-HP-02] [Tier C - Integration] A feature epic passes R9 and prints the block before the result line."""
    done = ds.readiness(ds.make_design_repo(tmp_path))
    lines = done.stdout.splitlines()

    assert done.returncode == 0, done.stdout
    assert "R9 PASS" in lines
    assert BLOCK_FEATURE in lines
    start = lines.index(BLOCK_FEATURE)
    assert lines[start + 1 : start + 4] == [
        "LCD-1: Cache key shape [task_01_alpha]",
        "LCD-2: Retry budget [task_02_beta]",
        "LCD-3: Log format [none]",
    ]
    assert lines[-1] == f"Result: 0 FAIL, {ds.DEFAULT_DESIGN_WARNINGS} WARN — PASS"
    assert start + 4 == len(lines) - 1


def test_dtrp_hp_03_a_refactor_epic_with_an_oracle_task_lists_unpinned_files(
    tmp_path: Path,
) -> None:
    """[DTRP-HP-03] [Tier C - Integration] A refactor epic with an oracle task passes and lists unpinned files."""
    repo = ds.make_design_repo(
        tmp_path, hld=ds.refactor_hld(), tasks=ds.refactor_tasks()
    )
    done = ds.readiness(repo)
    lines = done.stdout.splitlines()

    assert done.returncode == 0, done.stdout
    assert "R9 WARN unpinned: src/fmt.py" in lines
    assert (
        "DESIGN_RISKS: kind=refactor design_model=claude-opus-5-5 lcd=3 "
        "oracle=task_01_alpha unpinned=1" in lines
    )
    assert "R9 WARN unpinned: src/calc.py" not in lines


def test_dtrp_ec_04_a_task_named_by_an_lcd_must_be_full_tier_and_mention_the_lcd(
    tmp_path: Path,
) -> None:
    """[DTRP-EC-04] [Tier C - Integration] A task named by an LCD must be full tier and mention the LCD."""
    alpha, beta, _ = ds.STEMS
    tasks = {
        **ds.default_tasks(),
        alpha: ds.task_text(alpha, review_tier=None, mention="Carries LCD-1."),
        beta: ds.task_text(beta, blocked_by=[alpha], mention="No token here."),
    }
    done = ds.readiness(ds.make_design_repo(tmp_path, tasks=tasks))
    lines = done.stdout.splitlines()

    assert done.returncode == 1, done.stdout
    assert 'R9 FAIL LCD-1: task task_01_alpha is not review_tier "full"' in lines
    assert "R9 FAIL LCD-2: task task_02_beta does not mention LCD-2" in lines
    assert not any(line.startswith("DESIGN_RISKS:") for line in lines)


def test_dtrp_ec_05_a_refactor_task_not_blocked_by_the_oracle_task_fails_readiness(
    tmp_path: Path,
) -> None:
    """[DTRP-EC-05] [Tier C - Integration] A refactor task that is not blocked by the oracle task fails readiness."""
    repo = ds.make_design_repo(
        tmp_path,
        hld=ds.refactor_hld(),
        tasks=ds.refactor_tasks(gamma_allowed=["src/calc.py"]),
    )
    done = ds.readiness(repo)

    assert done.returncode == 1, done.stdout
    assert (
        "R9 FAIL task_03_gamma edits existing production code and is not blocked "
        "by oracle task task_01_alpha" in done.stdout.splitlines()
    )


def test_dtrp_ec_05_an_allowed_entry_with_an_inner_line_range_is_existing_production_code(
    tmp_path: Path,
) -> None:
    """[DTRP-EC-05] [Tier C - Integration] An Allowed files entry with a line range inside its code span still counts as existing production code."""
    repo = ds.make_design_repo(
        tmp_path,
        hld=ds.refactor_hld(),
        tasks=ds.refactor_tasks(gamma_allowed=["src/calc.py (L1-L2)"]),
    )
    done = ds.readiness(repo)

    assert done.returncode == 1, done.stdout
    assert (
        "R9 FAIL task_03_gamma edits existing production code and is not blocked "
        "by oracle task task_01_alpha" in done.stdout.splitlines()
    )


def test_dtrp_ec_06_an_existing_suite_oracle_needs_pinned_paths_that_exist(
    tmp_path: Path,
) -> None:
    """[DTRP-EC-06] [Tier C - Integration] An existing-suite oracle needs pinned paths that exist."""
    existing_suite = "none — existing suite"
    repo = ds.make_design_repo(
        tmp_path,
        hld=ds.refactor_hld(tasks=existing_suite, pinned="`tests/test_missing.py`"),
        tasks=ds.refactor_tasks(),
    )
    missing = ds.readiness(repo)

    assert missing.returncode == 1, missing.stdout
    assert (
        "R9 FAIL Behaviour Oracle: pinned path tests/test_missing.py does not exist"
        in missing.stdout.splitlines()
    )

    hld_path = repo / ds.EPIC_PATH / f"{ds.EPIC}.md"
    hld_path.write_text(
        ds.refactor_hld(tasks=existing_suite, pinned="`tests/test_calc.py`"),
        encoding="utf-8",
    )
    present = ds.readiness(repo)

    assert present.returncode == 0, present.stdout
    block = [
        line for line in present.stdout.splitlines() if line.startswith("DESIGN_RISKS:")
    ]
    assert len(block) == 1
    assert "oracle=existing-suite" in block[0]


def test_dtrp_ec_07_a_design_model_with_no_known_family_fails_readiness(
    tmp_path: Path,
) -> None:
    """[DTRP-EC-07] [Tier C - Integration] A design model with no known family fails readiness."""
    repo = ds.make_design_repo(tmp_path, hld=ds.feature_hld(design_model="zeta-9"))
    done = ds.readiness(repo)

    assert done.returncode == 1, done.stdout
    assert (
        "R9 FAIL Design model 'zeta-9' maps to no model family"
        in done.stdout.splitlines()
    )


def test_dtrp_ec_07_a_catalogue_only_alias_maps_to_its_family(
    tmp_path: Path,
) -> None:
    """[DTRP-EC-07] [Tier C - Integration] A design model known only to the merged catalogue has a family and passes R9."""
    repo = ds.make_design_repo(tmp_path, hld=ds.feature_hld(design_model="hydrogen"))
    done = ds.readiness(repo)

    assert done.returncode == 0, done.stdout
    lines = done.stdout.splitlines()
    assert any(line.startswith("R9 PASS") for line in lines), done.stdout
    assert (
        "DESIGN_RISKS: kind=feature design_model=hydrogen lcd=3 oracle=n/a unpinned=n/a"
        in lines
    )


def test_dtrp_st_01_packaging_state_decides_whether_a_missing_change_kind_fails(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-01] [Tier C - Integration] Packaging state decides whether a missing Change kind line fails."""
    repo = ds.make_design_repo(
        tmp_path, hld=ds.feature_hld(kind=None, status="Packaged"), packaged=True
    )
    packaged = ds.readiness(repo)
    lines = packaged.stdout.splitlines()

    assert packaged.returncode == 0, packaged.stdout
    assert "R9 NOTE legacy HLD — design-risk sections not required" in lines
    assert "DESIGN_RISKS: legacy" in lines
    assert lines[-1] == f"Result: 0 FAIL, {ds.DEFAULT_DESIGN_WARNINGS} WARN — PASS"

    (repo / ds.EPIC_PATH / "handoff.md").unlink()
    (repo / ds.EPIC_PATH / f"{ds.EPIC}.md").write_text(
        ds.feature_hld(kind=None, status="Design"), encoding="utf-8"
    )
    unpackaged = ds.readiness(repo)

    assert unpackaged.returncode == 1, unpackaged.stdout
    assert (
        'R9 FAIL Meta Data line "- **Change kind**:" is missing'
        in unpackaged.stdout.splitlines()
    )
    assert "DESIGN_RISKS: legacy" not in unpackaged.stdout


def test_dtrp_fr_06_an_unavailable_pairing_helper_degrades_to_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTRP-FR-06] [Tier C - Integration] An unavailable pairing helper degrades to a warning."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    repo = ds.make_design_repo(
        tmp_path, hld=ds.refactor_hld(), tasks=ds.refactor_tasks()
    )
    design_risks = vint_support.load_script_module("design_risks")
    readiness = vint_support.load_script_module("check_epic_readiness")

    def unavailable() -> object:
        raise ImportError("check_code_impact.py cannot be loaded")

    monkeypatch.setattr(design_risks, "load_find_paired_test", unavailable)
    ctx = readiness.load_context(repo, ds.EPIC)
    findings = readiness.check_design_risks(ctx)
    report = readiness.render_report(ctx, findings).splitlines()

    assert ("R9", "WARN", "unpinned list unavailable") in [
        (f.check, f.severity, f.message) for f in findings
    ]
    assert not any(f.severity == "FAIL" for f in findings)
    assert "R9 WARN unpinned list unavailable" in report
    block = [line for line in report if line.startswith("DESIGN_RISKS:")]
    assert len(block) == 1
    assert block[0].endswith("unpinned=?")


@pytest.mark.parametrize(
    "example",
    [
        pytest.param("```markdown\n- **Change kind**: feature\n```\n\n", id="fenced"),
        pytest.param("<!--\n- **Change kind**: feature\n-->\n\n", id="comment"),
    ],
)
@pytest.mark.parametrize(
    ("kind", "failure"),
    [
        pytest.param(
            "refactor",
            "R9 FAIL Behaviour Oracle section is missing for a refactor epic",
            id="declared-refactor",
        ),
        pytest.param(
            None,
            'R9 FAIL Meta Data line "- **Change kind**:" is missing',
            id="undeclared",
        ),
    ],
)
def test_an_example_change_kind_line_neither_replaces_nor_supplies_the_declaration(
    tmp_path: Path, example: str, kind: str | None, failure: str
) -> None:
    """[Tier C - Integration] A Change kind line in a fenced block or a comment neither replaces nor supplies the declaration."""
    hld = ds.feature_hld(kind=kind).replace(
        "## Table of Contents", example + "## Table of Contents", 1
    )
    tasks = ds.refactor_tasks() if kind else None
    done = ds.readiness(ds.make_design_repo(tmp_path, hld=hld, tasks=tasks))
    lines = done.stdout.splitlines()

    assert done.returncode == 1, done.stdout
    assert failure in lines
    assert not any(line.startswith("DESIGN_RISKS:") for line in lines)
