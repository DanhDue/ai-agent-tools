"""Tier C tests of the critic record outcome, both fingerprints, both prompts and the Gate 5 block.

Covers BDD scenarios:
- DTRP-ST-02: A code commit makes the record stale and a record or review-log commit does not
- DTRP-AR-01: The critic prompt supplies no gate result as context
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

import pytest
import vint_support

import dtrp_support as ds

HLD_PATH = f"{ds.EPIC_PATH}/{ds.EPIC}.md"
BDD_PATH = f"{ds.EPIC_PATH}/bdd_scenarios.md"
SPEC_PATH = f"{ds.EPIC_PATH}/2026-01-01-demo-design.md"
CODE_RECORD_PATH = f"{ds.EPIC_PATH}/critic_review.json"
KANBAN = "## Kanban Tasks Breakdown"
GATE_RESULTS = (
    "audit_epic",
    "EPIC_AUDIT",
    "NEGATIVE_PROOF",
    "review_results.md",
    "principal_review.md",
    "Result:",
)
SENTENCE = "Contract conformance and evidence quality are not your subject."
CONCERNS_SENTENCE = (
    "A critic from another model family argues against this change; "
    "read its objection before the diff."
)
MISSING_SENTENCE = "No critic covers this code tree; read the diff as the critic would."
REVIEW_MISSING_SENTENCE = (
    "No current Red-Team review record covers this code tree; "
    "read the diff as an adversarial reviewer would."
)
LCD_LINES = [f"- LCD-{n}: {title}" for n, title in enumerate(ds.LCD_TITLES, start=1)]
DIFF_BLOCK = re.compile(r"^(`{3,})diff\n(.*?)\n\1$", re.MULTILINE | re.DOTALL)
LEGACY_HLD = "# Demo High-Level Design\n\n## Meta Data\n\n- **Epic name**: demo\n"


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep every persona-configuration and git-configuration read inside `tmp_path`."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    yield


def critic() -> ModuleType:
    """`critic_review.py`, imported in the test body so a missing module fails the test."""
    return vint_support.load_script_module("critic_review")


def base_of(repo: Path) -> str:
    return vint_support.git(repo, "merge-base", "main", "HEAD")


def outcome(repo: Path) -> tuple[str, str | None, list[str]]:
    return critic().evaluate_code_record(repo, ds.EPIC, base_of(repo))


def store_record(repo: Path, text: str) -> None:
    vint_support.commit(repo, "[DEMO] Store record", {CODE_RECORD_PATH: text})


def with_change(tmp_path: Path) -> Path:
    """The fixture repository with one production change committed."""
    repo = ds.make_design_repo(tmp_path)
    ds.production_change(repo)
    return repo


def test_dtrp_st_02_a_code_commit_makes_the_record_stale_and_a_record_or_review_log_commit_does_not(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] A code commit makes the record stale and a record or review-log commit does not."""
    repo = with_change(tmp_path)
    ds.commit_critic_record(repo, position="no-objection")

    line, reason, _ = outcome(repo)
    assert line.endswith("(current)") and reason is None

    hld = (repo / HLD_PATH).read_text(encoding="utf-8")
    vint_support.commit(
        repo,
        "[DEMO] Log the review",
        {f"{ds.EPIC_PATH}/review_results.md": "Round 1\n", HLD_PATH: hld + "Note.\n"},
    )
    line, reason, _ = outcome(repo)
    assert line.endswith("(current)") and reason is None

    ds.production_change(repo)
    line, reason, _ = outcome(repo)
    assert line.startswith("stale — recorded for code tree ")
    assert reason == "critic-missing"


STATE_CASES: list[tuple[str, Callable[[Path], object], str, str | None, list[str]]] = [
    (
        "missing",
        lambda repo: None,
        "missing — required: 1 production paths changed",
        "critic-missing",
        [],
    ),
    (
        "not-an-object",
        lambda repo: store_record(repo, "[]"),
        "invalid — record is not an object",
        "critic-missing",
        [],
    ),
    (
        "rejected-by-validate-record",
        lambda repo: ds.commit_critic_record(repo, assumptions_introduced=17),
        "invalid — field 'assumptions_introduced' is missing or has the wrong type",
        "critic-missing",
        [],
    ),
    (
        "no-objection",
        lambda repo: ds.commit_critic_record(repo),
        "position=no-objection provider=codex family=openai (current)",
        None,
        [],
    ),
    (
        "concerns",
        lambda repo: ds.commit_critic_record(
            repo, position="concerns", strongest_objection="calc hides rounding"
        ),
        "position=concerns provider=codex family=openai (current)",
        "critic-concerns",
        ["strongest objection: calc hides rounding"],
    ),
    (
        "oppose",
        lambda repo: ds.commit_critic_record(
            repo,
            position="oppose",
            provider="agy",
            family="google",
            strongest_objection="two layers",
        ),
        "position=oppose provider=agy family=google (current)",
        "critic-concerns",
        ["strongest objection: two layers"],
    ),
]


@pytest.mark.parametrize(
    ("setup", "line", "code", "details"),
    [pytest.param(s, ln, c, d, id=name) for name, s, ln, c, d in STATE_CASES],
)
def test_dtrp_st_02_b_evaluate_code_record_returns_each_state_of_the_table(
    tmp_path: Path,
    setup: Callable[[Path], object],
    line: str,
    code: str | None,
    details: list[str],
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] evaluate_code_record returns each state of the outcome table."""
    repo = with_change(tmp_path)
    setup(repo)

    assert outcome(repo) == (line, code, details)


def test_dtrp_st_02_c_an_unreadable_record_is_invalid(tmp_path: Path) -> None:
    """[DTRP-ST-02] [Tier C - Integration] An unreadable stored record is invalid and never raises."""
    repo = with_change(tmp_path)
    store_record(repo, "{not json")

    line, reason, details = outcome(repo)

    assert line.startswith("invalid — ")
    assert (reason, details) == ("critic-missing", [])


@pytest.mark.parametrize(
    ("family", "valid"),
    [("anthropic", False), ("openai", True), ("mystery", True)],
)
def test_dtrp_st_02_c_a_record_of_a_design_family_is_invalid(
    tmp_path: Path, family: str, valid: bool
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] A record whose family is a design family is invalid and names it."""
    repo = with_change(tmp_path)
    ds.commit_critic_record(repo, family=family)

    line, reason, _ = outcome(repo)

    if valid:
        assert line.endswith("(current)") and reason is None
    else:
        assert line.startswith("invalid — ") and family in line
        assert reason == "critic-missing"


def test_dtrp_st_02_d_a_stale_record_names_the_tree_it_was_recorded_for(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] A stale record reports the first twelve characters of its code tree."""
    repo = with_change(tmp_path)
    recorded = critic().critic_tree_fingerprint(repo)
    ds.commit_critic_record(repo)
    ds.production_change(repo)

    assert outcome(repo) == (
        f"stale — recorded for code tree {recorded[:12]}",
        "critic-missing",
        [],
    )


NOT_REQUIRED_CHANGES = [
    pytest.param({}, id="nothing"),
    pytest.param(
        {"tests/test_calc.py": "def test_add():\n    assert 2 == 2\n"}, id="test"
    ),
    pytest.param({"README.md": "# Changed\n"}, id="markdown"),
    pytest.param(
        {"docs/guide.txt": "text\n", "notes.rst": "notes\n", "a.adoc": "a\n"},
        id="documents",
    ),
    pytest.param({f"{ds.EPIC_PATH}/x.json": "{}\n"}, id="devtool"),
    pytest.param({"docs/guide.vi.md": "xin chao\n"}, id="mirror"),
]


@pytest.mark.parametrize("changes", NOT_REQUIRED_CHANGES)
def test_dtrp_st_02_e_a_range_without_a_production_change_needs_no_critic(
    tmp_path: Path, changes: dict[str, str | None]
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] Tests, documents and .devtool files are not production paths."""
    repo = ds.make_design_repo(tmp_path)
    if changes:
        vint_support.commit(repo, "[DEMO] Change non-production files", changes)
    base = base_of(repo)

    assert outcome(repo) == (
        f"not required — no production change in {base[:12]}..HEAD",
        None,
        [],
    )
    assert critic().production_paths_changed(repo, base) == []


def test_dtrp_st_02_f_production_paths_changed_lists_every_changed_production_path(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] production_paths_changed lists changed, added and deleted production paths."""
    repo = ds.make_design_repo(tmp_path)
    vint_support.commit(
        repo,
        "[DEMO] Change everything",
        {
            "src/calc.py": "def add(a, b):\n    return b + a\n",
            "src/new.py": "VALUE = 1\n",
            "src/fmt.py": None,
            "tests/test_calc.py": "def test_add():\n    assert True\n",
            "docs/guide.md": "# Guide\n",
            f"{ds.EPIC_PATH}/x.json": "{}\n",
        },
    )

    assert critic().production_paths_changed(repo, base_of(repo)) == [
        "src/calc.py",
        "src/fmt.py",
        "src/new.py",
    ]
    assert critic().production_paths_changed(repo, "HEAD") == []


def test_dtrp_st_02_f_a_production_file_moved_to_a_test_path_still_counts(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] Moving a production file under tests/ still lists its old path."""
    repo = ds.make_design_repo(tmp_path)
    base = base_of(repo)
    vint_support.commit(
        repo,
        "[DEMO] Move a production file under tests",
        {
            "src/fmt.py": None,
            "tests/test_fmt_moved.py": "def show(value):\n    return str(value)\n",
        },
    )

    assert critic().production_paths_changed(repo, base) == ["src/fmt.py"]


FINGERPRINT_CHANGES = [
    pytest.param({"src/calc.py": "VALUE = 2\n"}, True, id="source"),
    pytest.param({"README.md": "# Changed\n"}, True, id="readme"),
    pytest.param({"docs/guide.md": "# Guide\n"}, True, id="docs-are-in-the-tree"),
    pytest.param({"tool2.py": "x = 1\n"}, True, id="new-file"),
    pytest.param({f"{ds.EPIC_PATH}/critic_review.json": "{}\n"}, False, id="record"),
    pytest.param({HLD_PATH: "# Rewritten\n"}, False, id="hld"),
    pytest.param(
        {f"{ds.EPIC_PATH}/review_results.md": "Round 1\n"}, False, id="review-log"
    ),
    pytest.param({"docs/guide.vi.md": "xin chao\n"}, False, id="mirror"),
    pytest.param(
        {f"{ds.EPIC_PATH}/notes.vi.md": "xin chao\n"}, False, id="devtool-mirror"
    ),
]


@pytest.mark.parametrize(("changes", "moves"), FINGERPRINT_CHANGES)
def test_dtrp_st_02_g_the_critic_fingerprint_follows_the_tree_outside_devtool(
    tmp_path: Path, changes: dict[str, str | None], moves: bool
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] The critic fingerprint ignores .devtool and .vi.md files and nothing else."""
    cr = critic()
    repo = ds.make_design_repo(tmp_path)
    before = cr.critic_tree_fingerprint(repo)

    vint_support.commit(repo, "[DEMO] Change", changes)

    assert re.fullmatch(r"[0-9a-f]{64}", before)
    assert (cr.critic_tree_fingerprint(repo) != before) is moves
    assert cr.critic_tree_fingerprint(repo, "HEAD~1") == before


def committed_design(repo: Path) -> tuple[str, str]:
    return (
        (repo / HLD_PATH).read_text(encoding="utf-8"),
        (repo / BDD_PATH).read_text(encoding="utf-8"),
    )


def test_dtrp_st_02_h_the_design_fingerprint_leaves_out_only_the_kanban_section(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] design_fingerprint ignores the Kanban section and nothing else of the design."""
    cr = critic()
    repo = ds.make_design_repo(
        tmp_path, hld=ds.refactor_hld(), tasks=ds.refactor_tasks()
    )
    hld, bdd = committed_design(repo)
    head, _, rest = hld.partition(KANBAN)
    _, _, tail = rest.partition("\n## ")
    expected = hashlib.sha256(
        (head + "## " + tail).encode() + b"\0" + bdd.encode()
    ).hexdigest()
    before = cr.design_fingerprint(repo, ds.EPIC)

    (repo / HLD_PATH).write_text(
        hld.replace("1. [Task 01]", "9. [Task 09]"), encoding="utf-8"
    )
    after_kanban = cr.design_fingerprint(repo, ds.EPIC)
    (repo / HLD_PATH).write_text(
        hld.replace("Characterization tests", "Other tests"), encoding="utf-8"
    )
    after_oracle = cr.design_fingerprint(repo, ds.EPIC)
    (repo / HLD_PATH).write_text(hld, encoding="utf-8")
    (repo / BDD_PATH).write_text(bdd + "\nExtra.\n", encoding="utf-8")
    after_bdd = cr.design_fingerprint(repo, ds.EPIC)

    assert before == expected
    assert after_kanban == before
    assert after_oracle != before
    assert after_bdd not in (before, after_oracle)


def test_dtrp_st_02_i_an_absent_design_document_contributes_no_byte(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] design_fingerprint of absent documents is the hash of the zero byte alone."""
    cr = critic()
    repo = ds.make_design_repo(tmp_path)
    hld, _ = committed_design(repo)
    (repo / BDD_PATH).unlink()

    without_bdd = cr.design_fingerprint(repo, ds.EPIC)
    (repo / HLD_PATH).unlink()
    without_both = cr.design_fingerprint(repo, ds.EPIC)

    assert (
        without_bdd
        == hashlib.sha256(hld.partition(KANBAN)[0].encode() + b"\0").hexdigest()
    )
    assert without_both == hashlib.sha256(b"\0").hexdigest()


def use_legacy_names(repo: Path) -> None:
    """Rename the HLD and the BDD suite to `.en.md` and add a spec with a legacy name."""
    for stem in (ds.EPIC, "bdd_scenarios"):
        vint_support.git(
            repo,
            "mv",
            f"{ds.EPIC_PATH}/{stem}.md",
            f"{ds.EPIC_PATH}/{stem}.en.md",
        )
    vint_support.commit(
        repo,
        "[DEMO] Use legacy document names",
        {f"{ds.EPIC_PATH}/2026-01-01-demo-design.en.md": "# Demo design\n"},
    )


def test_dtrp_st_02_j_a_legacy_named_epic_has_a_fingerprint_and_both_prompts(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] The legacy .en.md document names are resolved by the fingerprint and the prompts."""
    cr = critic()
    repo = ds.make_design_repo(tmp_path)
    use_legacy_names(repo)
    head, base = vint_support.git(repo, "rev-parse", "HEAD"), base_of(repo)
    legacy_hld = f"{ds.EPIC_PATH}/{ds.EPIC}.en.md"
    before = cr.design_fingerprint(repo, ds.EPIC)

    (repo / legacy_hld).write_text(
        (repo / legacy_hld)
        .read_text(encoding="utf-8")
        .replace("Tests run in temporary", "Tests run in scratch"),
        encoding="utf-8",
    )

    assert before != hashlib.sha256(b"\0").hexdigest()
    assert cr.design_fingerprint(repo, ds.EPIC) != before
    for target in ("code", "design"):
        prompt = cr.render_prompt(
            target, sha=head, base=base, epic_dir=ds.EPIC, root=repo
        )
        assert legacy_hld in prompt
        assert f"{ds.EPIC_PATH}/2026-01-01-demo-design.en.md" in prompt
    design = cr.render_prompt(
        "design", sha=head, base=base, epic_dir=ds.EPIC, root=repo
    )
    assert f"{ds.EPIC_PATH}/bdd_scenarios.en.md" in design


def split_prompt(prompt: str) -> tuple[str, list[str]]:
    """The prompt outside its fenced `diff` blocks and the content of those blocks."""
    return DIFF_BLOCK.sub("", prompt), [m.group(2) for m in DIFF_BLOCK.finditer(prompt)]


def prompt_repo(tmp_path: Path) -> tuple[Path, str, str]:
    """A repository with a spec and a production change that names `audit_epic.py` in a comment."""
    repo = ds.make_design_repo(tmp_path)
    vint_support.commit(
        repo, "[DEMO] Add the design spec", {SPEC_PATH: "# Demo design\n"}
    )
    ds.production_change(repo, line="# see audit_epic.py")
    return repo, vint_support.git(repo, "rev-parse", "HEAD"), base_of(repo)


def test_dtrp_ar_01_the_critic_prompt_supplies_no_gate_result_as_context(
    tmp_path: Path,
) -> None:
    """[DTRP-AR-01] [Tier C - Integration] The critic prompt supplies no gate result as context."""
    cr = critic()
    repo, head, base = prompt_repo(tmp_path)
    code = cr.render_prompt("code", sha=head, base=base, epic_dir=ds.EPIC, root=repo)
    design = cr.render_prompt(
        "design", sha=head, base=base, epic_dir=ds.EPIC, root=repo
    )
    code_outside, code_blocks = split_prompt(code)
    design_outside, design_blocks = split_prompt(design)

    for outside in (code_outside, design_outside):
        assert [name for name in GATE_RESULTS if name in outside] == []
        assert SENTENCE in outside
        assert "$" not in outside
    assert len(code_blocks) == 1
    assert "diff --git a/src/calc.py b/src/calc.py" in code_blocks[0]
    assert "\n@@ " in code_blocks[0]
    assert "+# see audit_epic.py" in code_blocks[0]
    assert ".devtool" not in code_blocks[0]
    assert SPEC_PATH in code_outside and HLD_PATH in code_outside
    assert design_blocks == [] and "```diff" not in design
    assert all(path in design_outside for path in (SPEC_PATH, HLD_PATH, BDD_PATH))
    assert head in code_outside and base in code_outside


def test_dtrp_ar_01_b_a_diff_over_the_limit_is_replaced_by_its_stat_and_command(
    tmp_path: Path,
) -> None:
    """[DTRP-AR-01] [Tier C - Integration] A diff longer than diff_limit becomes the stat summary and the git diff command."""
    cr = critic()
    repo, head, base = prompt_repo(tmp_path)

    _, within = split_prompt(
        cr.render_prompt(
            "code", sha=head, base=base, epic_dir=ds.EPIC, root=repo, diff_limit=500
        )
    )
    _, over = split_prompt(
        cr.render_prompt(
            "code", sha=head, base=base, epic_dir=ds.EPIC, root=repo, diff_limit=3
        )
    )

    assert "+# see audit_epic.py" in within[0]
    assert len(over) == 1
    assert "src/calc.py" in over[0] and "1 file changed" in over[0]
    assert f"git diff {base}...{head}" in over[0]
    assert "+# see audit_epic.py" not in over[0]


def test_dtrp_ar_01_c_a_diff_with_a_fenced_context_line_gets_a_longer_fence(
    tmp_path: Path,
) -> None:
    """[DTRP-AR-01] [Tier C - Integration] A context line " ```" cannot close the diff block early."""
    cr = critic()
    guide = "# Guide\n\n```\n{}\n```\n"
    repo = ds.make_design_repo(
        tmp_path, base_files={"docs/guide.md": guide.format("code")}
    )
    vint_support.commit(
        repo, "[DEMO] Edit guide", {"docs/guide.md": guide.format("other")}
    )
    head = vint_support.git(repo, "rev-parse", "HEAD")

    prompt = cr.render_prompt(
        "code", sha=head, base=base_of(repo), epic_dir=ds.EPIC, root=repo
    )
    _, blocks = split_prompt(prompt)

    assert "\n ```\n" in blocks[0]
    assert "````diff\n" in prompt
    assert len(blocks) == 1


def gate5(repo: Path) -> list[str]:
    return critic().render_gate5_block(repo, ds.EPIC, "main")


def test_dtrp_st_02_k_the_gate5_block_prints_both_passes_the_sentence_and_the_lcds(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] The Gate 5 block prints the code pass, the overruled design pass, the sentence and the LCD titles."""
    repo = with_change(tmp_path)
    assumptions = [
        {"assumption": "Callers pass ints", "breaks_if_wrong": "add truncates"},
        {"assumption": "One thread", "breaks_if_wrong": "totals drift"},
    ]
    recorded = ds.commit_critic_record(
        repo,
        position="concerns",
        strongest_objection="calc hides rounding",
        assumptions_introduced=assumptions,
        simpler_alternative="Round in the caller.",
        would_a_stranger_understand="no",
        stranger_missing="why the default is 2",
    )
    design_sha = critic().design_fingerprint(repo, ds.EPIC)
    ds.commit_critic_record(
        repo,
        target="design",
        position="oppose",
        strongest_objection="two layers for one caller",
        overrule={
            "words": "Accepted: Task 9 needs the layer",
            "design_sha": design_sha,
        },
    )

    assert gate5(repo) == [
        "**Red-Team Review**",
        "- Code review: position=concerns provider=codex family=openai (current)",
        "  - Strongest objection: calc hides rounding",
        "  - Assumptions: Callers pass ints — breaks if wrong: add truncates; "
        "One thread — breaks if wrong: totals drift",
        "  - Simpler alternative: Round in the caller.",
        "  - Stranger test: no — why the default is 2",
        f"- Design pass: position=oppose provider=codex family=openai at {recorded[:12]}"
        ' — overruled by Role 1.0: "Accepted: Task 9 needs the layer"',
        f"- {CONCERNS_SENTENCE}",
        "",
        "**Least-Confident Decisions**",
        *LCD_LINES,
    ]


def test_dtrp_st_02_l_the_gate5_block_for_each_other_outcome(tmp_path: Path) -> None:
    """[DTRP-ST-02] [Tier C - Integration] The Gate 5 block shows a missing, current and not-required code pass."""
    repo = ds.make_design_repo(tmp_path)
    base12 = base_of(repo)[:12]
    not_required = gate5(repo)
    ds.production_change(repo)
    missing = gate5(repo)
    ds.commit_critic_record(repo, assumptions_introduced=[], position="concerns")
    empty_assumptions = gate5(repo)
    ds.commit_critic_record(repo)
    current = gate5(repo)
    ds.commit_critic_record(repo, target="design", position="no-objection")
    with_design = gate5(repo)

    assert not_required[:2] == [
        "**Red-Team Review**",
        f"- Code review: not required — no production change in {base12}..HEAD",
    ]
    assert not_required[2:] == ["", "**Least-Confident Decisions**", *LCD_LINES]
    assert missing[:3] == [
        "**Red-Team Review**",
        "- Code review: missing — required: 1 production paths changed",
        f"- {REVIEW_MISSING_SENTENCE}",
    ]
    assert "  - Assumptions: none" in empty_assumptions
    assert current[:3] == [
        "**Red-Team Review**",
        "- Code review: position=no-objection provider=codex family=openai (current)",
        "",
    ]
    assert re.fullmatch(
        r"- Design pass: position=no-objection provider=codex family=openai at [0-9a-f]{12}",
        with_design[2],
    )
    assert with_design[3] == ""


def test_dtrp_st_02_m_a_stale_record_and_a_legacy_hld_are_shown_as_such(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] A stale record gets the missing sentence and an HLD without LCDs says so."""
    repo = ds.make_design_repo(tmp_path, hld=LEGACY_HLD)
    ds.production_change(repo)
    ds.commit_critic_record(repo)
    ds.production_change(repo)

    block = gate5(repo)

    assert re.fullmatch(
        r"- Code review: stale — recorded for code tree [0-9a-f]{12}", block[1]
    )
    assert block[2:] == [
        f"- {MISSING_SENTENCE}",
        "",
        "**Least-Confident Decisions**",
        "- not declared (legacy HLD)",
    ]


def test_dtrp_st_02_n_a_malformed_record_never_reaches_the_renderer(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] A stored record with assumptions_introduced 17 is invalid and the Gate 5 block does not raise."""
    cr = critic()
    repo = with_change(tmp_path)
    ds.commit_critic_record(repo, position="oppose", assumptions_introduced=17)
    ds.commit_critic_record(repo, target="design", position="maybe")

    line, reason, details = outcome(repo)
    block = gate5(repo)

    assert line.startswith("invalid — field 'assumptions_introduced'")
    assert (reason, details) == ("critic-missing", [])
    assert block[1] == f"- Code review: {line}"
    assert block[2] == f"- {MISSING_SENTENCE}"
    assert not any(entry.startswith("- Design pass") for entry in block)
    assert cr.read_design_record(repo, ds.EPIC) is None


def test_dtrp_st_02_o_read_design_record_accepts_only_a_valid_design_record(
    tmp_path: Path,
) -> None:
    """[DTRP-ST-02] [Tier C - Integration] read_design_record returns a valid design record, with or without an overrule, and None otherwise."""
    cr = critic()
    repo = ds.make_design_repo(tmp_path)
    design_path = f"{ds.EPIC_PATH}/critic_design.json"
    assert cr.read_design_record(repo, ds.EPIC) is None

    ds.commit_critic_record(
        repo, target="design", position="oppose", overrule={"words": "ok"}
    )
    overruled = cr.read_design_record(repo, ds.EPIC)
    ds.commit_critic_record(repo, target="design", position="oppose")
    plain = cr.read_design_record(repo, ds.EPIC)
    vint_support.commit(repo, "[DEMO] Break it", {design_path: "{not json"})
    unreadable = cr.read_design_record(repo, ds.EPIC)
    ds.commit_critic_record(repo, target="code")
    code_text = (repo / CODE_RECORD_PATH).read_text(encoding="utf-8")
    vint_support.commit(repo, "[DEMO] Wrong target", {design_path: code_text})
    wrong_target = cr.read_design_record(repo, ds.EPIC)

    assert overruled is not None and overruled["overrule"] == {"words": "ok"}
    assert (
        plain is not None and plain["position"] == "oppose" and "overrule" not in plain
    )
    assert unreadable is None
    assert wrong_target is None


@pytest.mark.parametrize(
    "example",
    [
        pytest.param(
            "```markdown\n## Kanban Tasks Breakdown\n\n1. Example\n```\n\n", id="fenced"
        ),
        pytest.param("<!--\n## Kanban Tasks Breakdown\n-->\n\n", id="comment"),
    ],
)
def test_a_kanban_heading_inside_an_example_leaves_the_prose_after_it_in_the_fingerprint(
    tmp_path: Path, example: str
) -> None:
    """[Tier C - Integration] A Kanban heading inside a fenced block or a comment starts no excluded section."""
    cr = critic()
    heading = "## Verification Environment\n\n"
    hld = ds.feature_hld().replace(heading, heading + example, 1)
    repo = ds.make_design_repo(tmp_path, hld=hld)
    before = cr.design_fingerprint(repo, ds.EPIC)

    (repo / HLD_PATH).write_text(
        hld.replace("Tests run in temporary", "Tests run in scratch"), encoding="utf-8"
    )
    after_prose = cr.design_fingerprint(repo, ds.EPIC)
    (repo / HLD_PATH).write_text(
        hld.replace("1. [Task 01]", "9. [Task 09]"), encoding="utf-8"
    )
    after_kanban = cr.design_fingerprint(repo, ds.EPIC)

    assert after_prose != before
    assert after_kanban == before


CRITIC_LENSES = (
    "Assumption propagation",
    "Abstraction bloat",
    "Behaviour change behind a green suite",
    "Dead code and orphans",
    "Maintainability",
    "Blast radius",
)
CRITIC_PROHIBITIONS = (
    "Do not run tests, linters, builds or gates",
    "Do not comment on formatting, naming or style.",
    "Do not manufacture objections",
    "after one round of pushback",
)


def test_both_critic_prompts_carry_the_lenses_the_prohibitions_and_the_oppose_threshold(
    tmp_path: Path,
) -> None:
    """[Tier C - Integration] Both critic prompts carry the six lenses, the prohibitions and the pushback threshold for oppose."""
    cr = critic()
    repo, head, base = prompt_repo(tmp_path)

    for target in ("code", "design"):
        prompt = cr.render_prompt(
            target, sha=head, base=base, epic_dir=ds.EPIC, root=repo
        )
        outside, _ = split_prompt(prompt)

        assert [lens for lens in CRITIC_LENSES if lens not in outside] == []
        assert [text for text in CRITIC_PROHIBITIONS if text not in outside] == []
        assert "would not merge the change as it stands" not in outside


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("```mermaid``` blocks render in the viewer.", id="inline-span"),
        pytest.param("    ```python", id="indented-fence-marker"),
        pytest.param("    <!-- an example comment", id="indented-comment"),
    ],
)
def test_an_inline_span_or_an_indented_marker_leaves_the_kanban_section_out_of_the_fingerprint(
    tmp_path: Path, line: str
) -> None:
    """[Tier C - Integration] A line that opens no block in CommonMark does not hide the Kanban heading from the fingerprint."""
    cr = critic()
    heading = "## Verification Environment\n\n"
    hld = ds.feature_hld().replace(heading, f"{heading}{line}\n\n", 1)
    repo = ds.make_design_repo(tmp_path, hld=hld)
    before = cr.design_fingerprint(repo, ds.EPIC)

    (repo / HLD_PATH).write_text(
        hld.replace("1. [Task 01]", "9. [Task 09]"), encoding="utf-8"
    )
    after_kanban = cr.design_fingerprint(repo, ds.EPIC)
    (repo / HLD_PATH).write_text(
        hld.replace("Tests run in temporary", "Tests run in scratch"), encoding="utf-8"
    )
    after_prose = cr.design_fingerprint(repo, ds.EPIC)

    assert after_kanban == before
    assert after_prose != before


@pytest.mark.parametrize(
    ("position", "for_the_record", "overruled"),
    [
        pytest.param("oppose", True, True, id="oppose-overruled-for-its-design"),
        pytest.param("oppose", False, False, id="overrule-of-another-design"),
        pytest.param("concerns", True, False, id="overrule-beside-concerns"),
    ],
)
def test_the_design_pass_line_names_only_an_overrule_given_for_the_records_design(
    tmp_path: Path, position: str, for_the_record: bool, overruled: bool
) -> None:
    """[Tier C - Integration] The Gate 5 design pass line names an overrule only on an oppose whose overrule was given for the record's design."""
    repo = ds.make_design_repo(tmp_path)
    design_sha = (
        critic().design_fingerprint(repo, ds.EPIC) if for_the_record else "f" * 64
    )
    ds.commit_critic_record(
        repo,
        target="design",
        position=position,
        overrule={"words": "Proceed", "design_sha": design_sha},
    )

    line = next(entry for entry in gate5(repo) if entry.startswith("- Design pass:"))

    assert line.endswith(' — overruled by Role 1.0: "Proceed"') is overruled
