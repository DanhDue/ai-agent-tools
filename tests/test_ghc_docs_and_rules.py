"""Contract tests for the wait rule, the settings reference and the suite worker override.

Covers:
- GHC-HP-07: worker-execution-rules.md tells workers to wait on the process
- GHC-HP-08: gate4-speed-guide.md documents every setting and both tokens
- GHC-HP-09: verify.sh reads VERIFY_SH_WORKERS and falls back on invalid values
- GHC-HP-10: every per-repository prompt carries the token adoption step
- GHC-HP-13: the lifecycle documents route host_busy to a rerun, never a fix round
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
RULES = (
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "references"
    / "worker-execution-rules.md"
)
GUIDE = REPO_ROOT / "skills" / "quality_check" / "references" / "gate4-speed-guide.md"
VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
PROMPTS = sorted((REPO_ROOT / "docs" / "tmp").glob("*-gate4-speed-plan-prompt.md"))


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_ghc_hp_07_rules_tell_workers_to_wait_on_the_process() -> None:
    text = _read(RULES)

    assert "## Waiting on Background Commands" in text
    assert "wait for the process to exit" in text
    assert "never wait on a pattern over the log text alone" in text
    assert "liveness check" in text and "deadline" in text


@pytest.mark.parametrize(
    "name",
    [
        "D3NEXUS_HOST_LOAD_MAX",
        "D3NEXUS_HOST_MEMORY_GATE",
        "D3NEXUS_HOST_LOAD_WAIT",
        "D3NEXUS_WORKTREE_ID",
        "D3NEXUS_SLOT",
        "VERIFY_SH_WORKERS",
        "host_busy",
    ],
)
def test_ghc_hp_08_guide_documents_settings_and_tokens(name: str) -> None:
    assert name in _read(GUIDE)


def test_ghc_hp_08_guide_table_of_contents_links_the_new_section() -> None:
    text = _read(GUIDE)

    assert "## Host load gate and worktree tokens" in text
    assert "(#host-load-gate-and-worktree-tokens)" in text


def test_ghc_hp_09_verify_sh_reads_the_worker_override() -> None:
    text = _read(VERIFY_SH)

    assert 'os.environ.get("VERIFY_SH_WORKERS"' in text
    assert "suite_worker_cap" in text
    assert "min(len(scheduled_suites), suite_worker_cap)" in text


def test_ghc_hp_10_every_prompt_carries_the_adoption_step() -> None:
    assert len(PROMPTS) == 5
    for prompt in PROMPTS:
        assert "D3NEXUS_WORKTREE_ID" in _read(prompt), prompt.name


LIFECYCLE_DOCS = [
    REPO_ROOT / "skills" / "quality_check" / "SKILL.md",
    REPO_ROOT / "skills" / "dev-lifecycle" / "references" / "governance-checklists.md",
    REPO_ROOT
    / "skills"
    / "dev-implementation"
    / "references"
    / "gate4-semantic-integrity.md",
]


@pytest.mark.parametrize("path", LIFECYCLE_DOCS, ids=lambda p: p.parent.name)
def test_ghc_hp_13_lifecycle_documents_route_host_busy_to_a_rerun(path: Path) -> None:
    text = " ".join(_read(path).split())

    assert "`host_busy`" in text, path.name
    assert "run the gate again" in text, path.name
    assert "evaluated nothing" in text or "was not evaluated" in text, path.name
    assert "fix round" in text or "`review-fixer`" in text, path.name
