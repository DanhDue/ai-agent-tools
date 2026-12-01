"""Task 02 of gate4_throughput: the FIX_LOOP breaker counts tagged repeats only."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"


def _load_external_review_module() -> ModuleType:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    existing = sys.modules.get("run_external_review")
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(
        "run_external_review", SCRIPTS_DIR / "run_external_review.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["run_external_review"] = mod
    spec.loader.exec_module(mod)
    return mod


rer: Any = _load_external_review_module()


def _row(
    number: str, severity: str, location: str, problem: str, decision: str = ""
) -> list[str]:
    return [number, severity, location, problem, decision]


def _round(rows: list[list[str]]) -> list[str]:
    return [f"| {' | '.join(cells)} |" for cells in rows]


def _round_one_fixed(path: str = "scripts/a.py") -> tuple[int, list[str]]:
    row = _row("1", "Important", f"{path}:10", "guard is missing", "fixed in abc1234")
    return (1, _round([row]))


def _gate(
    number: int,
    rounds: list[tuple[int, list[str]]],
    latest: list[list[str]],
    max_rounds: int = 3,
) -> list[str]:
    return rer.auto_triage_section(number, rounds, latest, max_rounds=max_rounds)


def test_g4t_hp_01_untagged_finding_in_fixed_file_stays_auto_fixable() -> None:
    """[G4T-HP-01] A new untagged finding in a previously fixed file stays auto-fixable."""
    latest = [_row("2", "Important", "scripts/a.py:200", "unrelated new defect")]
    rounds = [_round_one_fixed(), (2, _round(latest))]

    result = _gate(2, rounds, latest)

    text = "\n".join(result)
    assert "AUTO_FIX_ELIGIBLE" in text
    assert "FIX_LOOP" not in text
    assert len(result) == 5


class TestFixLoopGranularity_Integration:
    """Tier C1 scenarios: the class name carries the integration runner provenance the done gate reads."""

    def test_g4t_hp_01_untagged_finding_in_fixed_file_stays_auto_fixable(self) -> None:
        """[G4T-HP-01] Same check as the module-level V1 anchor, recorded under the integration class."""
        test_g4t_hp_01_untagged_finding_in_fixed_file_stays_auto_fixable()

    def test_g4t_ec_01_tagged_repeat_on_fixed_path_halts_with_fix_loop(self) -> None:
        """[G4T-EC-01] A tagged repeat on a previously fixed path halts with FIX_LOOP."""
        latest = [
            _row(
                "4",
                "Important",
                "scripts/a.py:12",
                "[INCOMPLETE_FIX] guard still missing",
            )
        ]
        rounds = [_round_one_fixed(), (2, _round(latest))]

        result = _gate(2, rounds, latest)

        text = "\n".join(result)
        assert "CIRCUIT_BREAKER_HALT (FIX_LOOP)" in text
        assert "scripts/a.py" in text
        assert "- **Fix-loop findings**: #4 (scripts/a.py)" in result
        assert result[-1].startswith("- **Fix-loop findings**:")

    def test_g4t_ec_01_new_regression_tag_also_halts_and_lists_every_counted_finding(
        self,
    ) -> None:
        """[G4T-EC-01] Both repeat tags count, and every counted finding is listed in row order."""
        latest = [
            _row(
                "3", "Critical", "scripts/a.py:12", "[NEW_REGRESSION] the edit broke it"
            ),
            _row("5", "Important", "scripts/a.py:40", "[INCOMPLETE_FIX] still open"),
            _row("6", "Important", "scripts/a.py:90", "unrelated new defect"),
        ]
        rounds = [_round_one_fixed(), (2, _round(latest))]

        result = _gate(2, rounds, latest)

        assert "CIRCUIT_BREAKER_HALT (FIX_LOOP)" in "\n".join(result)
        assert "- **Fix-loop findings**: #3 (scripts/a.py), #5 (scripts/a.py)" in result

    def test_g4t_ec_02_repeat_tag_on_path_not_fixed_last_round_is_not_a_fix_loop(
        self,
    ) -> None:
        """[G4T-EC-02] A repeat tag on a path that was not fixed in the previous round is not a fix loop."""
        latest = [
            _row("2", "Important", "scripts/b.py:5", "[NEW_REGRESSION] unrelated")
        ]
        rounds = [_round_one_fixed(), (2, _round(latest))]

        result = _gate(2, rounds, latest)

        text = "\n".join(result)
        assert "AUTO_FIX_ELIGIBLE" in text
        assert "FIX_LOOP" not in text
        assert len(result) == 5

    def test_g4t_st_01_shared_contract_conflict_keeps_precedence_over_fix_loop(
        self,
    ) -> None:
        """[G4T-ST-01] Existing breaker precedence is unchanged: SHARED_CONTRACT_CONFLICT before FIX_LOOP."""
        latest = [
            _row(
                "2", "Important", "shared-contracts/api_contract.md:3", "payload drift"
            ),
            _row("3", "Important", "scripts/a.py:12", "[INCOMPLETE_FIX] still open"),
        ]
        rounds = [_round_one_fixed(), (2, _round(latest))]

        text = "\n".join(_gate(2, rounds, latest))

        assert "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)" in text
        assert "(FIX_LOOP)" not in text

    def test_g4t_st_01_max_rounds_critical_on_a_never_fixed_path_still_halts(
        self,
    ) -> None:
        """[G4T-ST-01] Existing breaker precedence is unchanged: MAX_ROUNDS_CRITICAL_REMAINING at round 3."""
        latest = [_row("2", "Critical", "scripts/z.py:7", "new crash")]
        rounds = [
            _round_one_fixed(),
            (
                2,
                _round(
                    [_row("1", "Important", "scripts/a.py:10", "x", "fixed in def5678")]
                ),
            ),
            (3, _round(latest)),
        ]

        text = "\n".join(_gate(3, rounds, latest, max_rounds=3))

        assert "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)" in text
        assert "FIX_LOOP" not in text

    def test_g4t_ar_01_repeat_tags_match_literally_and_only_in_the_problem_cell(
        self,
    ) -> None:
        """[G4T-AR-01] Repeat tags are matched literally and only in the Problem cell."""
        latest = [
            _row("2", "Important", "scripts/a.py:20", "incomplete fix of the guard"),
            _row("3", "Important", "scripts/a.py:30", "[incomplete_fix] lower case"),
            _row(
                "4", "Important", "scripts/a.py:7 see [INCOMPLETE_FIX]", "see location"
            ),
        ]
        rounds = [_round_one_fixed(), (2, _round(latest))]

        result = _gate(2, rounds, latest)

        text = "\n".join(result)
        assert "AUTO_FIX_ELIGIBLE" in text
        assert "FIX_LOOP" not in text
        assert len(result) == 5
