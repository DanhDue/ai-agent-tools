"""Tier C integration tests for git-ref charter loading in `scripts/project_charter.py`."""

from __future__ import annotations

from pathlib import Path

import pcb_support as ps
import pytest
import vint_support


@pytest.fixture(scope="module")
def charter_history_repo(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, str, str, str]:
    """Read-only git repository with three commits: A (no charter), B (oss charter), C (invalid JSON)."""
    repo = vint_support.make_repo(
        tmp_path_factory.mktemp("pcb_charter_git"),
        {"README.md": "# Demo\n"},
    )
    sha_a = vint_support.git(repo, "rev-parse", "HEAD")
    sha_b = vint_support.commit(
        repo,
        "[PCB] Add oss charter",
        {ps.CHARTER_PATH: ps.charter_text()},
    )
    sha_c = vint_support.commit(
        repo,
        "[PCB] Break charter",
        {ps.CHARTER_PATH: "not json"},
    )
    return repo, sha_a, sha_b, sha_c


def test_pcb_fr_09_reading_the_charter_at_a_git_ref_distinguishes_absent_from_unreadable(
    charter_history_repo: tuple[Path, str, str, str],
) -> None:
    """[PCB-FR-09] [Tier C - Integration] Reading the charter at a git ref distinguishes absent from unreadable."""
    pc = ps.charter_module()
    repo, sha_a, sha_b, sha_c = charter_history_repo

    assert pc.load_charter(repo, sha_a) is None

    charter_b = pc.load_charter(repo, sha_b)
    assert charter_b is not None
    assert charter_b.tier == "oss"
    assert charter_b.load_bearing_paths == ("src/pay/**", "scripts/verify.sh")
    assert charter_b.behaviour_doc_paths == ("skills/**/*.md",)
    assert charter_b.max_epics_awaiting_finish == 3

    with pytest.raises(pc.CharterError) as missing_ref_exc:
        pc.load_charter(repo, "no-such-ref")
    assert str(missing_ref_exc.value) == "cannot read the charter at no-such-ref"

    with pytest.raises(pc.CharterError) as invalid_exc:
        pc.load_charter(repo, sha_c)
    assert str(invalid_exc.value) == "charter is not valid JSON"
