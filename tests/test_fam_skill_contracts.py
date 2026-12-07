"""Tier C integration contract tests for Full Auto Mode skills and narrow armed governance exceptions.

Covers BDD scenarios:
- FAM-AR-02: New Full Auto skills and narrow armed governance exceptions satisfy SDO frontmatter, reference links, and byte/word caps
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

FULL_AUTO_ON_SKILL = REPO_ROOT / "skills" / "full-auto-on" / "SKILL.md"
ARBITER_PROTOCOL_REF = (
    REPO_ROOT / "skills" / "full-auto-on" / "arbiter-and-queue-protocol.md"
)
FULL_AUTO_OFF_SKILL = REPO_ROOT / "skills" / "full-auto-off" / "SKILL.md"
CRITICAL_RULES = REPO_ROOT / "rules" / "CRITICAL_RULES.md"
PRINCIPAL_REVIEW_SKILL = REPO_ROOT / "skills" / "principal-review" / "SKILL.md"
CROSS_MODEL_REVIEW_SKILL = REPO_ROOT / "skills" / "cross-model-review" / "SKILL.md"
DEV_LIFECYCLE_SKILL = REPO_ROOT / "skills" / "dev-lifecycle" / "SKILL.md"
DEV_IMPLEMENTATION_SKILL = REPO_ROOT / "skills" / "dev-implementation" / "SKILL.md"

FULL_AUTO_ON_WORD_CAP = 450
FULL_AUTO_OFF_WORD_CAP = 250
CRITICAL_RULES_BYTE_CAP = 8192
CRITICAL_RULES_WORD_CAP = 1000
DEV_LIFECYCLE_WORD_CAP = 2500
DEV_IMPLEMENTATION_WORD_CAP = 4500
DESCRIPTION_CHAR_CAP = 500
FRONTMATTER_CHAR_CAP = 1024

HARD_HALT_CODES = (
    "TIER1_CRITICAL_CONFLICT",
    "PIVOT_EXHAUSTED_FIX_LOOP",
    "TTL_EXPIRED",
    "INFRA_QUOTA_OR_MODEL_STOP",
    "CYCLIC_OR_BROKEN_DAG",
)

WORKFLOW_SUMMARY_PATTERNS = (
    r"\b(?:step\s*1|first\s+run|then\s+run|followed\s+by)\b",
    r"->",
    r"\b(?:bind-epic|log-decision|bind-sha|complete-epic|render-report|apply-plan)\b",
)

FIRST_OR_SECOND_PERSON = re.compile(r"\b(?:I|we|you|your|my|our)\b")


def _parse_frontmatter(path: Path) -> tuple[str, list[str], dict[str, str]]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, flags=re.DOTALL)
    assert match is not None, f"{path.relative_to(REPO_ROOT)} has no YAML frontmatter"
    block = match.group(1)
    keys = re.findall(r"^([A-Za-z_][\w-]*):", block, flags=re.MULTILINE)
    parsed: dict[str, str] = {}
    for line in block.splitlines():
        if ":" in line and not line.startswith((" ", "\t")):
            key, value = line.split(":", 1)
            parsed[key.strip()] = value.strip().strip("\"'")
    return block, keys, parsed


def _section(text: str, heading_prefix: str) -> str:
    match = re.search(
        rf"^{re.escape(heading_prefix)}.*?(?=^## |\Z)",
        text,
        flags=re.DOTALL | re.MULTILINE,
    )
    assert match is not None, f"Missing section {heading_prefix!r}"
    return match.group(0)


def _strip_code_spans(text: str) -> str:
    no_fences = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    return re.sub(r"`[^`\n]*`", "", no_fences)


def _assert_relative_links_resolve(path: Path) -> None:
    prose = _strip_code_spans(path.read_text(encoding="utf-8"))
    for link in re.findall(r"\]\(([^)#][^)]*)\)", prose):
        if link.startswith(("http://", "https://", "mailto:")) or "<" in link:
            continue
        target = (path.parent / link.split("#", 1)[0]).resolve()
        assert target.exists(), (
            f"{path.relative_to(REPO_ROOT)} contains broken relative link: {link}"
        )


def test_fam_ar_02_full_auto_skills_frontmatter_links_and_word_caps() -> None:
    """[FAM-AR-02] New Full Auto skills and narrow armed governance exceptions satisfy SDO frontmatter, reference links, and byte/word caps."""
    for required_path in (
        FULL_AUTO_ON_SKILL,
        ARBITER_PROTOCOL_REF,
        FULL_AUTO_OFF_SKILL,
        CRITICAL_RULES,
        PRINCIPAL_REVIEW_SKILL,
        CROSS_MODEL_REVIEW_SKILL,
    ):
        assert required_path.is_file(), (
            f"Missing required file: {required_path.relative_to(REPO_ROOT)}"
        )

    # 1. Both new SKILL.md files satisfy SDO frontmatter and word caps.
    for skill_path, expected_name, word_cap in (
        (FULL_AUTO_ON_SKILL, "full-auto-on", FULL_AUTO_ON_WORD_CAP),
        (FULL_AUTO_OFF_SKILL, "full-auto-off", FULL_AUTO_OFF_WORD_CAP),
    ):
        block, keys, fields = _parse_frontmatter(skill_path)
        assert keys == ["name", "description"], (
            f"{skill_path.relative_to(REPO_ROOT)} frontmatter keys must be ['name', 'description'], got {keys}"
        )
        assert len(block) <= FRONTMATTER_CHAR_CAP, (
            f"{skill_path.relative_to(REPO_ROOT)} frontmatter exceeds {FRONTMATTER_CHAR_CAP} chars"
        )
        assert fields["name"] == expected_name
        desc = fields["description"]
        assert desc.startswith("Use when "), (
            f"{expected_name} description must start with 'Use when ': {desc!r}"
        )
        assert len(desc) < DESCRIPTION_CHAR_CAP, (
            f"{expected_name} description must be < {DESCRIPTION_CHAR_CAP} chars, got {len(desc)}"
        )
        assert not FIRST_OR_SECOND_PERSON.search(desc), (
            f"{expected_name} description must be written in third person: {desc!r}"
        )
        for wf_pattern in WORKFLOW_SUMMARY_PATTERNS:
            assert not re.search(wf_pattern, desc, flags=re.IGNORECASE), (
                f"{expected_name} description must not summarize workflow ({wf_pattern!r}): {desc!r}"
            )
        words = len(skill_path.read_text(encoding="utf-8").split())
        assert words <= word_cap, (
            f"{skill_path.relative_to(REPO_ROOT)} has {words} words, cap {word_cap}"
        )

    # 2. full-auto-on/SKILL.md links sibling arbiter-and-queue-protocol.md with mandatory trigger and required contracts.
    on_text = FULL_AUTO_ON_SKILL.read_text(encoding="utf-8")
    assert "(arbiter-and-queue-protocol.md)" in on_text, (
        "skills/full-auto-on/SKILL.md must link arbiter-and-queue-protocol.md"
    )
    assert re.search(
        r"MANDATORY.*arbiter-and-queue-protocol\.md", on_text, flags=re.IGNORECASE
    ), (
        "skills/full-auto-on/SKILL.md must mark arbiter-and-queue-protocol.md as MANDATORY"
    )
    for token in (
        "d3nexus full-auto on",
        "bind-epic",
        "log-decision",
        "bind-sha",
        "complete-epic",
        "render-report",
        "ai_architect_reviewer",
        "Gate 5",
        *HARD_HALT_CODES,
    ):
        assert token in on_text, f"skills/full-auto-on/SKILL.md missing {token!r}"

    # 3. full-auto-off/SKILL.md documents disarm, status, report rendering, ledger retention, and mid-run halt.
    off_text = FULL_AUTO_OFF_SKILL.read_text(encoding="utf-8")
    for token in (
        "d3nexus full-auto off --reason",
        "d3nexus full-auto status",
        "d3nexus full-auto render-report",
        "FULL_AUTO_DISARMED",
        "d3nexus:dev-lifecycle",
    ):
        assert token in off_text, f"skills/full-auto-off/SKILL.md missing {token!r}"

    # 4. Narrow armed governance exceptions in CRITICAL_RULES.md, principal-review, and cross-model-review.
    rules_bytes = CRITICAL_RULES.read_bytes()
    assert len(rules_bytes) <= CRITICAL_RULES_BYTE_CAP, (
        f"rules/CRITICAL_RULES.md is {len(rules_bytes)} bytes, cap {CRITICAL_RULES_BYTE_CAP}"
    )
    rules_text = rules_bytes.decode("utf-8")
    rules_words = len(rules_text.split())
    assert rules_words <= CRITICAL_RULES_WORD_CAP, (
        f"rules/CRITICAL_RULES.md is {rules_words} words, cap {CRITICAL_RULES_WORD_CAP}"
    )
    rule_1 = _section(rules_text, "## 1. ")
    rule_3 = _section(rules_text, "## 3. ")
    assert (
        "After any workflow/skill, run its quality gate and fix all issues:" in rule_1
    ), "rules/CRITICAL_RULES.md Rule 1 wording must remain intact"
    assert (
        "**`git push` is STRICTLY PROHIBITED** without explicit permission." in rule_3
    ), "rules/CRITICAL_RULES.md Rule 3 wording must remain intact"
    rule_5 = _section(rules_text, "## 5. ")
    rule_6 = _section(rules_text, "## 6. ")
    for baseline_phrase in (
        "present provider priority:",
        "pausing only on",
        ", no Review Choice prompt;",
        "unified Gate 5 + Finish menu (never double-prompt)",
    ):
        assert baseline_phrase in rule_5, (
            f"rules/CRITICAL_RULES.md Rule 5 baseline wording missing {baseline_phrase!r}"
        )
    for baseline_phrase in (
        "(Gate 2 `Triển khai (tự động)` or runner; zero pause between rounds)",
        "or the same check failing twice",
        "stop for Role 1.0.",
    ):
        assert baseline_phrase in rule_6, (
            f"rules/CRITICAL_RULES.md Rule 6 baseline wording missing {baseline_phrase!r}"
        )
    assert (
        "d3nexus:full-auto-on" in rule_6
        and "Role 2.1" in rule_6
        and "log-decision" in rule_6
    ), (
        "rules/CRITICAL_RULES.md Rule 6 must document the narrow d3nexus:full-auto-on armed exception"
    )

    for review_path in (PRINCIPAL_REVIEW_SKILL, CROSS_MODEL_REVIEW_SKILL):
        review_text = review_path.read_text(encoding="utf-8")
        for token in (
            "d3nexus:full-auto-on",
            "d3nexus full-auto log-decision",
            "Hard-Halt Safety Floor",
        ):
            assert token in review_text, (
                f"{review_path.relative_to(REPO_ROOT)} missing armed arbiter clause token {token!r}"
            )

    # 5. Always-loaded lifecycle and implementation skills stay within strict word caps.
    for path, cap in (
        (DEV_LIFECYCLE_SKILL, DEV_LIFECYCLE_WORD_CAP),
        (DEV_IMPLEMENTATION_SKILL, DEV_IMPLEMENTATION_WORD_CAP),
    ):
        words = len(path.read_text(encoding="utf-8").split())
        assert words <= cap, (
            f"{path.relative_to(REPO_ROOT)} has {words} words, cap {cap}"
        )

    # 6. Relative links resolve and static verify.sh exits 0.
    for doc_path in (
        FULL_AUTO_ON_SKILL,
        ARBITER_PROTOCOL_REF,
        FULL_AUTO_OFF_SKILL,
        CRITICAL_RULES,
        PRINCIPAL_REVIEW_SKILL,
        CROSS_MODEL_REVIEW_SKILL,
    ):
        _assert_relative_links_resolve(doc_path)
        assert "superpowers:" not in doc_path.read_text(encoding="utf-8"), (
            f"{doc_path.relative_to(REPO_ROOT)} must not reference superpowers: namespace"
        )

    env = {k: v for k, v in os.environ.items() if k != "VERIFY_SH_ACTIVE"}
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    proc = subprocess.run(
        ["bash", "scripts/verify.sh", "--static-only", "--quiet"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]


@pytest.mark.parametrize(
    "required_token",
    [
        "d3nexus full-auto bind-epic",
        "--gate 1 --by full-auto",
        "ai_architect_reviewer",
        "autonomous_decisions",
        "pivot_key",
        "arbiter_extra_round_used",
        "--allow-gate4-worktree",
        "--base-ref epic/",
        "## Ready-to-Land Completed Epics (Partial Queue Recovery)",
        "dev-lifecycle-core",
    ],
)
def test_fam_ar_02_arbiter_protocol_reference_contracts(required_token: str) -> None:
    """[FAM-AR-02] Sibling arbiter-and-queue-protocol.md carries Stage 1 alignment, Arbiter JSON, stacked queue, partial recovery, and family reconciliation."""
    assert ARBITER_PROTOCOL_REF.is_file(), (
        "skills/full-auto-on/arbiter-and-queue-protocol.md must exist"
    )
    text = ARBITER_PROTOCOL_REF.read_text(encoding="utf-8")
    assert required_token in text, (
        f"skills/full-auto-on/arbiter-and-queue-protocol.md missing {required_token!r}"
    )


class TestFamSkillContracts_Integration:
    """Tier C1 integration runner provenance for FAM-AR-02 skill and governance contracts."""

    test_fam_ar_02_full_auto_skills_frontmatter_links_and_word_caps = staticmethod(
        test_fam_ar_02_full_auto_skills_frontmatter_links_and_word_caps
    )
