"""Integration tests for review records without pool profile names and section 63 of the verify script.

Covers BDD scenarios:
- AEH-HP-06
- AEH-EC-06
- AEH-ST-06
- AEH-AR-06
- AEH-FR-06
"""

from __future__ import annotations

from collections.abc import Iterator
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import re
import sys
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNNER = (
    REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
) / "run_external_review.py"
OBSERVATION_TOOLS = REPO_ROOT / "scripts" / "observation_log_tools.py"
VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
HLD = (
    REPO_ROOT
    / ".devtool"
    / "epic"
    / "account_exposure_hardening"
    / "account_exposure_hardening.md"
)
SKILLS = (
    REPO_ROOT / "skills" / "cross-model-review" / "SKILL.md",
    REPO_ROOT / "skills" / "principal-review" / "SKILL.md",
)
SECTION_63_ENTRY = re.compile(r'\(\s*"63",\s*"pytest",\s*"([^"]+)"')


@pytest.fixture(autouse=True)
def aeh_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point REAL_HOME and HOME at a temporary folder and keep git inside `tmp_path`."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("REAL_HOME", str(home))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(name, raising=False)
    return home


def _load(name: str, path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Load the module at `path` under `name`; `sys.modules` is restored after the test."""
    spec = spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def rer(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    """The review runner, loaded from its path."""
    yield _load("aeh_run_external_review", RUNNER, monkeypatch)


def test_aeh_hp_06_skipped_pool_profiles_become_counts_per_reason(
    rer: ModuleType,
) -> None:
    """[AEH-HP-06] the skipped pool profiles of a review are summarised as counts per reason."""
    entries = [
        "claude/default: SKIPPED (quota 5H 3%)",
        "agy/prof_a: SKIPPED (disabled)",
        "agy/prof_b: SKIPPED (disabled)",
        "agy/prof_c: SKIPPED (auth needed: token missing)",
    ]

    result = rer.summarise_skipped_ledger(entries)

    assert result == (
        "claude/default: SKIPPED (quota 5H 3%); "
        "3 agy pool profiles (2 disabled, 1 auth needed)"
    )
    assert "prof_" not in result


def test_aeh_ec_06_summary_handles_empty_plain_single_and_digit_reasons(
    rer: ModuleType,
) -> None:
    """[AEH-EC-06] an empty ledger, no pool profile, one profile and a digit-led reason."""
    assert rer.summarise_skipped_ledger([]) == ""
    assert rer.summarise_skipped_ledger(
        ["codex/default: SKIPPED (binary not found on PATH)"]
    ) == ("codex/default: SKIPPED (binary not found on PATH)")
    assert (
        rer.summarise_skipped_ledger(["agy/prof_a: SKIPPED (leased)"])
        == "1 agy pool profile (1 leased)"
    )
    assert (
        rer.summarise_skipped_ledger(
            [
                "agy/prof_a: SKIPPED (5H 3% below 15%)",
                "agy/prof_b: SKIPPED (exhausted)",
            ]
        )
        == "2 agy pool profiles (1 exhausted, 1 other)"
    )


def test_aeh_st_06_recorded_round_names_the_pool_and_the_log_keeps_the_profile(
    rer: ModuleType, tmp_path: Path
) -> None:
    """[AEH-ST-06] the label of a round is `pool` or `default`; the profile name goes to the log only."""
    root = tmp_path / "repo"
    root.mkdir()

    labels = [
        rer.record_profile_label("agy", "prof_a"),
        rer.record_profile_label("agy", "default"),
        rer.record_profile_label("agy", None),
        rer.record_profile_label("claude", "default"),
    ]
    written = rer.write_candidate_log(
        root, "principal", "prof_a", ["agy/prof_b: SKIPPED (disabled)"]
    )

    assert labels == ["pool", "default", "default", "default"]
    logs = list((root / "build" / "reviews").iterdir())
    assert logs == [written]
    assert written.name.endswith(".candidates.log")
    lines = written.read_text(encoding="utf-8").splitlines()
    assert "Profile: prof_a" in lines
    assert "agy/prof_b: SKIPPED (disabled)" in lines


def test_aeh_ar_06_section_63_skills_and_observation_table_agree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """[AEH-AR-06] section 63 lists the six suites, the skills describe the fields, the table parses."""
    registered = SECTION_63_ENTRY.findall(VERIFY_SH.read_text(encoding="utf-8"))
    on_disk = {
        path.relative_to(REPO_ROOT).as_posix()
        for path in (REPO_ROOT / "tests").glob("test_aeh_*_integration.py")
    }
    assert len(registered) == 6
    assert set(registered) == on_disk
    assert len(on_disk) == 6

    for skill in SKILLS:
        text = skill.read_text(encoding="utf-8")
        assert "- **Profile**: default|pool" in text, skill.name
        assert "- **Profile**: <profile>" not in text, skill.name

    tools = _load("aeh_observation_log_tools", OBSERVATION_TOOLS, monkeypatch)
    addressed = tools.parse_observations_addressed(HLD.read_text(encoding="utf-8"))
    assert addressed.errors == ()
    assert addressed.resolved == (2511, 2520)


def test_aeh_fr_06_malformed_pool_entry_is_counted_and_its_name_is_not_written(
    rer: ModuleType,
) -> None:
    """[AEH-FR-06] a pool entry without a reason is counted and no profile name is written."""
    entries = [
        "agy/prof_a SKIPPED",
        "agy/prof_b: FAILED (timeout after 600s)",
        "kiro/default: SKIPPED (credits 2.0 below 15.0)",
    ]

    result = rer.summarise_skipped_ledger(entries)

    assert result == (
        "kiro/default: SKIPPED (credits 2.0 below 15.0); "
        "2 agy pool profiles (1 other, 1 timeout after)"
    )
    assert "prof_a" not in result
    assert "prof_b" not in result
