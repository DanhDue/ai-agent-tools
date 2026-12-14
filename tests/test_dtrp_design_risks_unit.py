"""Tier A tests of the design-risk parsers and the R9 evaluation in design_risks.py."""

from __future__ import annotations

import re
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn

import pytest
import vint_support

import dtrp_support as ds

LEGACY = ("NOTE", "legacy HLD — design-risk sections not required")
ALPHA, BETA, GAMMA = ds.STEMS


@pytest.fixture(scope="module")
def design_risks() -> ModuleType:
    return vint_support.load_script_module("design_risks")


@pytest.fixture(scope="module")
def repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The fixture repository: `src/calc.py` has a paired test, `src/fmt.py` has none."""
    return ds.make_design_repo(tmp_path_factory.mktemp("dtrp_unit"))


def evaluate(
    design_risks: ModuleType,
    repo: Path,
    hld: str | None = None,
    tasks: Mapping[str, str] | None = None,
    *,
    packaged: bool = False,
    models: Mapping[str, Any] | None = None,
) -> tuple[list[tuple[str, str]], list[str]]:
    mirrors = tasks if tasks is not None else ds.default_tasks()
    return design_risks.evaluate(
        repo,
        hld if hld is not None else ds.feature_hld(),
        {Path(f"{stem}.md"): text for stem, text in mirrors.items()},
        packaged=packaged,
        models=models or {},
    )


def fails(findings: list[tuple[str, str]]) -> list[str]:
    return [message for severity, message in findings if severity == "FAIL"]


def drop_lcd(hld: str, number: int) -> str:
    return re.sub(rf"### LCD-{number}: .*?(?=\n### |\n## )\n", "", hld, flags=re.DOTALL)


def blank_field(hld: str, number: int, label: str) -> str:
    heading = hld.index(f"### LCD-{number}:")
    marker = f"- **{label}**:"
    start = hld.index(marker, heading)
    end = hld.index("\n", start)
    return hld[:start] + marker + hld[end:]


def test_dtrp_hp_02_the_meta_data_parsers_read_the_kind_and_the_design_models(
    design_risks: ModuleType,
) -> None:
    """[DTRP-HP-02] [Tier A - Unit] The Meta Data parsers ignore backticks and compare the kind lower-case."""
    assert design_risks.CHANGE_KINDS == ("feature", "migration", "refactor")
    cases = [
        ("- **Change kind**: Refactor", "refactor"),
        ("- **Change kind**: `migration`", "migration"),
        ("- **Change kind**:", ""),
        ("- **Status**: Planned", None),
    ]
    for text, kind in cases:
        assert design_risks.parse_change_kind(f"## Meta Data\n\n{text}\n") == kind
    models = [
        ("- **Design model**: claude-opus-5-5", ["claude-opus-5-5"]),
        (
            "- **Design model**: `gpt-6.1-sol`, claude-opus-5-5",
            ["gpt-6.1-sol", "claude-opus-5-5"],
        ),
        ("- **Design model**:", []),
        ("- **Status**: Planned", []),
    ]
    for text, identifiers in models:
        assert design_risks.parse_design_models(f"{text}\n") == identifiers


@pytest.mark.parametrize(
    ("value", "stems"),
    [
        ("`task_01_alpha.md`", (ALPHA,)),
        ("`task_01_alpha.md`, `task_02_beta.md`", (ALPHA, BETA)),
        ("[Task 01](task_01_alpha.md) and [Task 02](task_02_beta.md)", (ALPHA, BETA)),
        ("[`task_01_alpha.md`](task_01_alpha.md)", (ALPHA,)),
        ("none — documentation only", ()),
        ("none - a hyphen works", ()),
        ("", ()),
    ],
)
def test_dtrp_hp_02_the_lcd_parser_reads_task_names_in_every_accepted_form(
    design_risks: ModuleType, value: str, stems: tuple[str, ...]
) -> None:
    """[DTRP-HP-02] [Tier A - Unit] An LCD names tasks as code spans, as links or as none with a reason."""
    hld = ds.feature_hld(lcd_tasks=(value, "`task_02_beta.md`", "none — x"))
    lcds = design_risks.parse_lcds(hld)

    assert [lcd.number for lcd in lcds] == [1, 2, 3]
    assert lcds[0].title == "Cache key shape"
    assert lcds[0].tasks == stems
    assert lcds[0].assumption == "The cache key shape holds for every caller."
    assert lcds[0].if_wrong == "The cache key shape needs a second design pass."


def test_dtrp_hp_02_a_bullet_value_runs_to_the_next_bullet(
    design_risks: ModuleType,
) -> None:
    """[DTRP-HP-02] [Tier A - Unit] A bullet value spans continuation lines up to the next bullet or heading."""
    hld = (
        "## Least-Confident Decisions\n\n### LCD-1: Wrapped\n\n"
        "- **Assumption**: first line\n  second line\n\n"
        "- **If wrong**: breaks\n- **Tasks**: `task_01_alpha.md`,\n  `task_02_beta.md`\n\n"
        "## Next\n"
    )

    (lcd,) = design_risks.parse_lcds(hld)

    assert lcd.assumption == "first line second line"
    assert lcd.tasks == (ALPHA, BETA)


def test_dtrp_hp_03_the_oracle_parser_returns_the_three_fields(
    design_risks: ModuleType,
) -> None:
    """[DTRP-HP-03] [Tier A - Unit] The Behaviour Oracle parser returns its fields, or None when the section is absent."""
    assert design_risks.parse_oracle(ds.feature_hld()) is None
    assert design_risks.parse_oracle(ds.refactor_hld()) == {
        "Oracle": "Characterization tests pin the output of calc.",
        "Oracle tasks": "`task_01_alpha.md`",
        "Pinned by": "`tests/test_calc.py`",
    }


def test_dtrp_hp_02_a_valid_feature_epic_yields_the_block_and_no_failure(
    design_risks: ModuleType, repo: Path
) -> None:
    """[DTRP-HP-02] [Tier A - Unit] A valid feature HLD yields no finding and the four block lines."""
    hld = ds.feature_hld(
        design_model="claude-opus-5-5, gpt-6.1-sol",
        lcd_tasks=(
            "`task_01_alpha.md`, `task_02_beta.md`",
            "`task_02_beta.md`",
            "none — x",
        ),
    )
    tasks = {**ds.default_tasks(), BETA: ds.task_text(BETA, mention="LCD-1 and LCD-2.")}

    findings, block = evaluate(design_risks, repo, hld, tasks)

    assert findings == []
    assert block == [
        "DESIGN_RISKS: kind=feature design_model=claude-opus-5-5,gpt-6.1-sol lcd=3 "
        "oracle=n/a unpinned=n/a",
        "LCD-1: Cache key shape [task_01_alpha, task_02_beta]",
        "LCD-2: Retry budget [task_02_beta]",
        "LCD-3: Log format [none]",
    ]


def test_dtrp_ec_03_the_lcd_section_must_hold_exactly_three_entries(
    design_risks: ModuleType, repo: Path
) -> None:
    """[DTRP-EC-03] [Tier A - Unit] The LCD section must hold exactly three entries."""
    findings, block = evaluate(design_risks, repo, drop_lcd(ds.feature_hld(), 3))

    assert (
        "FAIL",
        "Least-Confident Decisions must hold exactly LCD-1, LCD-2, LCD-3 (found: LCD-1, LCD-2)",
    ) in findings
    assert block == []


@pytest.mark.parametrize(
    ("hld", "found"),
    [
        pytest.param(
            ds.feature_hld().replace("### LCD-3:", "### LCD-4:"),
            "LCD-1, LCD-2, LCD-4",
            id="wrong-number",
        ),
        pytest.param(
            ds.feature_hld().replace("### LCD-3:", "### LCD-2:"),
            "LCD-1, LCD-2, LCD-2",
            id="duplicate",
        ),
        pytest.param(
            ds.feature_hld().replace("## Least-Confident Decisions", "## Other"),
            "none",
            id="section-absent",
        ),
    ],
)
def test_dtrp_ec_03_entries_that_are_not_one_two_and_three_fail(
    design_risks: ModuleType, repo: Path, hld: str, found: str
) -> None:
    """[DTRP-EC-03] [Tier A - Unit] Any set of entries other than LCD-1, LCD-2 and LCD-3 fails, listing what was found."""
    findings, block = evaluate(design_risks, repo, hld)

    assert (
        "Least-Confident Decisions must hold exactly LCD-1, LCD-2, LCD-3 "
        f"(found: {found})" in fails(findings)
    )
    assert block == []


@pytest.mark.parametrize(
    ("hld", "message"),
    [
        pytest.param(
            blank_field(ds.feature_hld(), 1, "Assumption"),
            "LCD-1: field 'Assumption' is empty",
            id="assumption",
        ),
        pytest.param(
            blank_field(ds.feature_hld(), 2, "If wrong"),
            "LCD-2: field 'If wrong' is empty",
            id="if-wrong",
        ),
        pytest.param(
            ds.feature_hld(lcd_tasks=("", "`task_02_beta.md`", "none — x")),
            "LCD-1: field 'Tasks' is empty",
            id="tasks-blank",
        ),
        pytest.param(
            ds.feature_hld(
                lcd_tasks=("`task_01_alpha.md`", "`task_02_beta.md`", "none")
            ),
            "LCD-3: field 'Tasks' is empty",
            id="none-without-reason",
        ),
        pytest.param(
            ds.feature_hld(lcd_tasks=("`task_01_alpha.md`", "task two", "none — x")),
            "LCD-2: field 'Tasks' is empty",
            id="no-task-file",
        ),
    ],
)
def test_dtrp_ec_03_an_lcd_field_that_is_empty_fails(
    design_risks: ModuleType, repo: Path, hld: str, message: str
) -> None:
    """[DTRP-EC-03] [Tier A - Unit] An LCD field that is empty or absent fails."""
    findings, block = evaluate(design_risks, repo, hld)

    assert fails(findings) == [message]
    assert block == []


@pytest.mark.parametrize(
    ("tasks", "lcd_tasks", "message"),
    [
        pytest.param(
            {ALPHA: ds.task_text(ALPHA, review_tier=None, mention="LCD-1.")},
            None,
            'LCD-1: task task_01_alpha is not review_tier "full"',
            id="no-tier-line",
        ),
        pytest.param(
            {ALPHA: ds.task_text(ALPHA, review_tier="standard", mention="LCD-1.")},
            None,
            'LCD-1: task task_01_alpha is not review_tier "full"',
            id="standard-tier",
        ),
        pytest.param(
            {ALPHA: ds.task_text(ALPHA)},
            None,
            "LCD-1: task task_01_alpha does not mention LCD-1",
            id="no-token",
        ),
        pytest.param(
            {ALPHA: ds.task_text(ALPHA, mention="Carries LCD-10.")},
            None,
            "LCD-1: task task_01_alpha does not mention LCD-1",
            id="token-is-a-prefix-of-another",
        ),
        pytest.param(
            {},
            None,
            "LCD-1: task task_01_alpha does not exist",
            id="no-mirror",
        ),
        pytest.param(
            {ALPHA: ds.task_text(ALPHA, mention="LCD-1.")},
            ("`task_01_alpha.md`, `task_09_missing.md`", "none — x", "none — x"),
            "LCD-1: task task_09_missing does not exist",
            id="second-task-has-no-mirror",
        ),
    ],
)
def test_dtrp_ec_04_a_task_named_by_an_lcd_must_exist_be_full_tier_and_mention_it(
    design_risks: ModuleType,
    repo: Path,
    tasks: dict[str, str],
    lcd_tasks: tuple[str, str, str] | None,
    message: str,
) -> None:
    """[DTRP-EC-04] [Tier A - Unit] A task named by an LCD must have a mirror, be full tier and mention the LCD."""
    hld = ds.feature_hld(
        lcd_tasks=lcd_tasks or ("`task_01_alpha.md`", "none — x", "none — x")
    )

    findings, block = evaluate(design_risks, repo, hld, tasks)

    assert fails(findings) == [message]
    assert block == []


@pytest.mark.parametrize(
    ("hld", "messages"),
    [
        pytest.param(
            ds.feature_hld(kind=None),
            ['Meta Data line "- **Change kind**:" is missing'],
            id="kind-missing",
        ),
        pytest.param(
            ds.feature_hld(kind="rewrite"),
            ["Change kind 'rewrite' is not one of feature, migration, refactor"],
            id="kind-unknown",
        ),
        pytest.param(
            ds.feature_hld(design_model=None),
            ['Meta Data line "- **Design model**:" is missing'],
            id="model-line-missing",
        ),
        pytest.param(
            ds.feature_hld(design_model=""),
            ['Meta Data line "- **Design model**:" is missing'],
            id="model-blank",
        ),
        pytest.param(
            ds.feature_hld(design_model="claude-opus-5-5, zeta-9"),
            ["Design model 'zeta-9' maps to no model family"],
            id="one-model-without-family",
        ),
    ],
)
def test_dtrp_ec_07_the_meta_data_lines_must_be_present_and_valid(
    design_risks: ModuleType, repo: Path, hld: str, messages: list[str]
) -> None:
    """[DTRP-EC-07] [Tier A - Unit] An unpackaged HLD fails when a Meta Data line is missing, unknown or has no family."""
    findings, block = evaluate(design_risks, repo, hld)

    assert fails(findings) == messages
    assert block == []


def test_dtrp_ec_07_a_catalogue_alias_resolves_its_family(
    design_risks: ModuleType, repo: Path
) -> None:
    """[DTRP-EC-07] [Tier A - Unit] An identifier that only the catalogue maps to a family passes."""
    hld = ds.feature_hld(design_model="zeta-9")
    catalogue = {"zeta-9": {"id": "gemini-4-zeta", "cli": "agy", "efforts": ["high"]}}

    findings, block = evaluate(design_risks, repo, hld, models=catalogue)

    assert findings == []
    assert block[0].startswith("DESIGN_RISKS: kind=feature design_model=zeta-9 ")


def test_dtrp_st_01_a_packaged_hld_without_the_lines_passes_with_the_legacy_note(
    design_risks: ModuleType, repo: Path
) -> None:
    """[DTRP-ST-01] [Tier A - Unit] A packaged HLD with no Change kind line yields the legacy note and block."""
    hld = ds.feature_hld(kind=None, design_model=None)

    assert evaluate(design_risks, repo, hld, packaged=True) == (
        [LEGACY],
        ["DESIGN_RISKS: legacy"],
    )


def test_dtrp_st_01_a_packaged_hld_that_declares_a_kind_is_checked_in_full(
    design_risks: ModuleType, repo: Path
) -> None:
    """[DTRP-ST-01] [Tier A - Unit] A packaged HLD that has a Change kind line is evaluated like an unpackaged one."""
    findings, block = evaluate(
        design_risks, repo, ds.feature_hld(design_model="zeta-9"), packaged=True
    )

    assert fails(findings) == ["Design model 'zeta-9' maps to no model family"]
    assert block == []


def gamma_as_oracle_candidate() -> dict[str, str]:
    tasks = ds.refactor_tasks()
    tasks[GAMMA] = ds.task_text(GAMMA, blocked_by=[BETA])
    return tasks


@pytest.mark.parametrize(
    ("hld", "tasks", "message"),
    [
        pytest.param(
            ds.feature_hld(kind="migration"),
            ds.default_tasks(),
            "Behaviour Oracle section is missing for a migration epic",
            id="section-missing",
        ),
        pytest.param(
            ds.refactor_hld(oracle=""),
            ds.refactor_tasks(),
            "Behaviour Oracle: field 'Oracle' is empty",
            id="oracle-blank",
        ),
        pytest.param(
            ds.refactor_hld(tasks=""),
            ds.refactor_tasks(),
            "Behaviour Oracle: field 'Oracle tasks' is empty",
            id="oracle-tasks-blank",
        ),
        pytest.param(
            ds.refactor_hld(pinned=""),
            ds.refactor_tasks(),
            "Behaviour Oracle: field 'Pinned by' is empty",
            id="pinned-blank",
        ),
        pytest.param(
            ds.refactor_hld(tasks="`task_09_missing.md`"),
            ds.refactor_tasks(),
            "Behaviour Oracle: task task_09_missing does not exist",
            id="oracle-task-has-no-mirror",
        ),
        pytest.param(
            ds.refactor_hld(tasks="`task_03_gamma.md`"),
            gamma_as_oracle_candidate(),
            "Behaviour Oracle: task task_03_gamma lacks the label 'oracle'",
            id="oracle-task-without-label",
        ),
        pytest.param(
            ds.refactor_hld(
                tasks="none — existing suite", pinned="`tests/test_missing.py`"
            ),
            ds.refactor_tasks(),
            "Behaviour Oracle: pinned path tests/test_missing.py does not exist",
            id="pinned-path-missing",
        ),
    ],
)
def test_dtrp_ec_06_a_migration_or_refactor_needs_a_valid_behaviour_oracle(
    design_risks: ModuleType,
    repo: Path,
    hld: str,
    tasks: dict[str, str],
    message: str,
) -> None:
    """[DTRP-EC-06] [Tier A - Unit] A migration or refactor fails when its Behaviour Oracle is absent or invalid."""
    findings, block = evaluate(design_risks, repo, hld, tasks)

    assert message in fails(findings)
    assert block == []


@pytest.mark.parametrize(
    "pinned", ["`tests/test_calc.py`", "`tests/`", "`tests/test_calc.py`, `src/`"]
)
def test_dtrp_ec_06_an_existing_suite_oracle_accepts_tracked_files_and_directories(
    design_risks: ModuleType, repo: Path, pinned: str
) -> None:
    """[DTRP-EC-06] [Tier A - Unit] Pinned paths that are tracked files or directories pass; the block reads existing-suite."""
    hld = ds.refactor_hld(tasks="none — existing suite", pinned=pinned)

    findings, block = evaluate(design_risks, repo, hld, ds.refactor_tasks())

    assert fails(findings) == []
    assert "oracle=existing-suite" in block[0]


def test_dtrp_ec_05_a_task_that_edits_production_code_must_follow_the_oracle_task(
    design_risks: ModuleType, repo: Path
) -> None:
    """[DTRP-EC-05] [Tier A - Unit] A non-oracle task with an existing production file must be blocked by an oracle task."""
    tasks = ds.refactor_tasks(gamma_allowed=["src/calc.py"])

    findings, _ = evaluate(design_risks, repo, ds.refactor_hld(), tasks)

    assert fails(findings) == [
        "task_03_gamma edits existing production code and is not blocked by oracle task task_01_alpha"
    ]


def test_dtrp_ec_05_a_transitive_blocker_satisfies_the_ordering_rule(
    design_risks: ModuleType, repo: Path
) -> None:
    """[DTRP-EC-05] [Tier A - Unit] Gamma allowing production code passes when it is blocked by beta, which is blocked by alpha."""
    tasks = ds.refactor_tasks()
    tasks[GAMMA] = ds.task_text(GAMMA, allowed=["src/calc.py"], blocked_by=[BETA])

    findings, block = evaluate(design_risks, repo, ds.refactor_hld(), tasks)

    assert fails(findings) == []
    assert "oracle=task_01_alpha" in block[0]


def test_dtrp_ec_05_a_dependency_cycle_skips_the_ordering_rule(
    design_risks: ModuleType, repo: Path
) -> None:
    """[DTRP-EC-05] [Tier A - Unit] When the dependency graph has a cycle the ordering rule is skipped; R1 reports the cycle."""
    tasks = ds.refactor_tasks(gamma_allowed=["src/calc.py"])
    tasks[ALPHA] = ds.task_text(
        ALPHA,
        allowed=["tests/test_calc_characterization.py (new)"],
        labels=("demo", "oracle"),
        blocked_by=[GAMMA],
        mention="LCD-1.",
    )
    tasks[GAMMA] = ds.task_text(GAMMA, allowed=["src/calc.py"], blocked_by=[BETA])

    findings, _ = evaluate(design_risks, repo, ds.refactor_hld(), tasks)

    assert fails(findings) == []


@pytest.mark.parametrize(
    ("allowed", "unpinned"),
    [
        pytest.param(["src/calc.py", "src/fmt.py"], ["src/fmt.py"], id="literal"),
        pytest.param(["src/*.py"], ["src/fmt.py"], id="glob"),
        pytest.param(["src/"], ["src/fmt.py"], id="directory"),
        pytest.param(
            ["src/calc.py", "src/fmt.py (new)"], [], id="new-entries-are-skipped"
        ),
        pytest.param(
            ["tests/test_calc.py", "README.md", ".devtool/note.md"],
            [],
            id="tests-docs-and-devtool",
        ),
        pytest.param(["src/missing.py"], [], id="untracked-entry"),
    ],
)
def test_dtrp_hp_03_the_unpinned_list_holds_existing_production_files_without_a_paired_test(
    design_risks: ModuleType, repo: Path, allowed: list[str], unpinned: list[str]
) -> None:
    """[DTRP-HP-03] [Tier A - Unit] Each existing production file without a paired test is one unpinned warning."""
    tasks = ds.refactor_tasks()
    tasks[BETA] = ds.task_text(
        BETA, allowed=allowed, blocked_by=[ALPHA], mention="LCD-2."
    )

    findings, block = evaluate(design_risks, repo, ds.refactor_hld(), tasks)

    assert findings == [("WARN", f"unpinned: {path}") for path in unpinned]
    assert f"unpinned={len(unpinned)}" in block[0]


def test_dtrp_hp_03_two_oracle_tasks_are_listed_in_the_block(
    design_risks: ModuleType, repo: Path
) -> None:
    """[DTRP-HP-03] [Tier A - Unit] The oracle value of the block lists every oracle task."""
    tasks = ds.refactor_tasks()
    tasks[BETA] = ds.task_text(
        BETA,
        allowed=["src/calc.py", "src/fmt.py"],
        blocked_by=[ALPHA, GAMMA],
        mention="LCD-2.",
    )
    tasks[GAMMA] = ds.task_text(GAMMA, labels=("demo", "Oracle"))
    hld = ds.refactor_hld(tasks="`task_01_alpha.md`, `task_03_gamma.md`")

    findings, block = evaluate(design_risks, repo, hld, tasks)

    assert fails(findings) == []
    assert "oracle=task_01_alpha,task_03_gamma" in block[0]


def test_dtrp_ec_05_a_task_blocked_by_only_one_of_two_oracle_tasks_fails_naming_the_other(
    design_risks: ModuleType, repo: Path
) -> None:
    """[DTRP-EC-05] [Tier A - Unit] The ordering rule requires every oracle task; each one missing from the blockers is one FAIL."""
    tasks = ds.refactor_tasks()
    tasks[GAMMA] = ds.task_text(GAMMA, labels=("demo", "Oracle"))
    hld = ds.refactor_hld(tasks="`task_01_alpha.md`, `task_03_gamma.md`")

    findings, _ = evaluate(design_risks, repo, hld, tasks)

    assert fails(findings) == [
        "task_02_beta edits existing production code and is not blocked by oracle task task_03_gamma"
    ]


def test_dtrp_ec_05_a_task_blocked_by_neither_oracle_task_fails_once_per_oracle_task(
    design_risks: ModuleType, repo: Path
) -> None:
    """[DTRP-EC-05] [Tier A - Unit] A task with no oracle blocker yields one FAIL for each of the two oracle tasks."""
    tasks = ds.refactor_tasks()
    tasks[BETA] = ds.task_text(
        BETA, allowed=["src/calc.py", "src/fmt.py"], mention="LCD-2."
    )
    tasks[GAMMA] = ds.task_text(GAMMA, labels=("demo", "Oracle"))
    hld = ds.refactor_hld(tasks="`task_01_alpha.md`, `task_03_gamma.md`")

    findings, _ = evaluate(design_risks, repo, hld, tasks)

    assert fails(findings) == [
        "task_02_beta edits existing production code and is not blocked by oracle task task_01_alpha",
        "task_02_beta edits existing production code and is not blocked by oracle task task_03_gamma",
    ]


@pytest.mark.parametrize("break_at", ["load", "call"])
def test_dtrp_fr_06_a_pairing_helper_that_fails_degrades_to_a_warning(
    design_risks: ModuleType,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    break_at: str,
) -> None:
    """[DTRP-FR-06] [Tier A - Unit] A pairing helper that cannot load or raises when called yields one warning and unpinned=?."""

    def unavailable() -> Any:
        raise ImportError("check_code_impact.py cannot be loaded")

    def explodes(root: Path, source: Path) -> Path | None:
        raise OSError("disk unavailable")

    monkeypatch.setattr(
        design_risks,
        "load_find_paired_test",
        unavailable if break_at == "load" else (lambda: explodes),
    )

    findings, block = evaluate(
        design_risks, repo, ds.refactor_hld(), ds.refactor_tasks()
    )

    assert findings == [("WARN", "unpinned list unavailable")]
    assert block[0].endswith("oracle=task_01_alpha unpinned=?")


def test_dtrp_fr_06_a_feature_epic_never_loads_the_pairing_helper(
    design_risks: ModuleType, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """[DTRP-FR-06] [Tier A - Unit] A feature epic reports n/a for the unpinned count without loading the helper."""

    def unexpected() -> NoReturn:
        raise AssertionError("the pairing helper must not be loaded for a feature epic")

    monkeypatch.setattr(design_risks, "load_find_paired_test", unexpected)

    findings, block = evaluate(design_risks, repo)

    assert findings == []
    assert block[0].endswith("oracle=n/a unpinned=n/a")


def test_dtrp_fr_06_the_real_pairing_helper_loads_by_path(
    design_risks: ModuleType,
) -> None:
    """[DTRP-FR-06] [Tier A - Unit] load_find_paired_test returns the find_paired_test of check_code_impact.py."""
    find_paired_test = design_risks.load_find_paired_test()

    assert find_paired_test.__name__ == "find_paired_test"


def test_dtrp_fr_06_a_helper_that_fails_to_load_is_not_left_registered(
    design_risks: ModuleType, tmp_path: Path
) -> None:
    """[DTRP-FR-06] [Tier A - Unit] A helper file that raises while loading leaves no module behind."""
    broken = tmp_path / "broken_helper.py"
    broken.write_text("raise ImportError('missing dependency')\n", encoding="utf-8")

    with pytest.raises(ImportError, match="missing dependency"):
        design_risks._load_module(broken, "_dtrp_broken_helper")

    assert "_dtrp_broken_helper" not in sys.modules


@pytest.mark.parametrize(
    "form",
    [
        pytest.param("```markdown\n{}\n```\n\n", id="fenced"),
        pytest.param("~~~\n{}\n~~~\n\n", id="tilde-fenced"),
        pytest.param("<!--\n{}\n-->\n\n", id="comment"),
    ],
)
def test_an_example_in_a_fence_or_a_comment_is_not_a_declaration(
    design_risks: ModuleType, form: str
) -> None:
    """[Tier A - Unit] The parsers skip Meta Data lines and sections inside a fenced block or an HTML comment."""
    meta = form.format("- **Change kind**: feature\n- **Design model**: gpt-6.1-sol")
    declared = meta + ds.feature_hld(kind="refactor")
    undeclared = meta + ds.feature_hld(kind=None, design_model=None)
    oracle = form.format(
        ds.ORACLE_SECTION.format(
            oracle="x", tasks="`task_01_alpha.md`", pinned="`tests/test_calc.py`"
        ).strip()
    )
    decisions = form.format(
        "## Least-Confident Decisions\n\n### LCD-9: Example\n\n"
        "- **Assumption**: a\n- **If wrong**: b\n- **Tasks**: none — example"
    )

    assert design_risks.parse_change_kind(declared) == "refactor"
    assert design_risks.parse_design_models(declared) == ["claude-opus-5-5"]
    assert design_risks.parse_change_kind(undeclared) is None
    assert design_risks.parse_design_models(undeclared) == []
    assert design_risks.parse_oracle(oracle + ds.feature_hld()) is None
    lcds = design_risks.parse_lcds(decisions + ds.feature_hld())
    assert [lcd.number for lcd in lcds] == [1, 2, 3]


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("```mermaid``` blocks render in the viewer.", id="inline-span"),
        pytest.param("    ```python", id="indented-fence-marker"),
        pytest.param("    <!-- an example comment", id="indented-comment"),
    ],
)
def test_a_line_that_opens_no_block_in_commonmark_hides_no_declaration(
    design_risks: ModuleType, line: str
) -> None:
    """[Tier A - Unit] An inline triple-backtick span or a marker indented four spaces opens no fence or comment."""
    hld = f"{line}\n\n" + ds.refactor_hld()

    assert design_risks.parse_change_kind(hld) == "refactor"
    assert design_risks.parse_design_models(hld) == ["claude-opus-5-5"]
    assert [lcd.number for lcd in design_risks.parse_lcds(hld)] == [1, 2, 3]
    assert design_risks.parse_oracle(hld) is not None


def test_a_marker_indented_four_spaces_does_not_close_a_fence(
    design_risks: ModuleType,
) -> None:
    """[Tier A - Unit] Inside a fence, a marker indented four spaces is content, so the example after it stays hidden."""
    example = "```markdown\n1. Step\n\n    ```\n- **Change kind**: feature\n```\n\n"

    assert design_risks.parse_change_kind(example + ds.refactor_hld()) == "refactor"
