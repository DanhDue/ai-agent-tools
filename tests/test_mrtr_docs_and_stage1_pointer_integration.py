"""Tier C integration tests for Merged Red-Team Review docs, caps, links, Stage 1 pointer (Obs 2417), and CHANGELOG.

Covers BDD scenarios:
- MRTR-HP-06: dev-brainstorming documents the opt-in Stage 1 pre-Gate-1 cross-family review command and all updated docs pass check_document.py
- MRTR-EC-06: Core rule and skill files satisfy strict UTF-8 byte caps, word ceilings, halt-code lists, and CLI subparser validation
- MRTR-AR-04: Reference documentation preserves charter links, orders load-bearing-path ahead of review reason codes, and documents legacy JSON fallback
- MRTR-ST-05: CHANGELOG.md records the ADR 0002 merged_red_team_review_consolidation contract and migration notes
"""

from __future__ import annotations

import argparse
import importlib.util
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

from _changelog_helper import changelog_entry_for_tokens

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECK_DOCUMENT = (
    REPO_ROOT
    / "skills"
    / "doc_quality_check"
    / "resources"
    / "scripts"
    / "check_document.py"
)

STAGE1_OPT_IN_CMD = (
    "python3 skills/dev-implementation/resources/scripts/run_external_review.py "
    "run --kind principal --doc <spec_path> --base <base_branch> --auto-quota"
)

UPDATED_NON_TOC_DOCS: tuple[str, ...] = (
    "rules/CRITICAL_RULES.md",
    "skills/dev-brainstorming/SKILL.md",
    "skills/dev-designer/SKILL.md",
    "skills/dev-designer/references/design-risk-sections.md",
    "skills/dev-lifecycle/SKILL.md",
    "skills/dev-lifecycle/references/autonomous-mode.md",
    "skills/dev-lifecycle/references/governance-checklists.md",
    "skills/dev-lifecycle/references/principal-review.md",
    "skills/dev-lifecycle/references/orchestration-roles.md",
    "skills/principal-review/SKILL.md",
    "skills/principal-review/references/document-triage.md",
    "skills/cross-model-review/SKILL.md",
    "skills/cross-model-review/references/review-triage.md",
    "skills/dev-implementation/SKILL.md",
    "skills/dev-implementation/references/gate4-semantic-integrity.md",
    "skills/dev-config/SKILL.md",
    "skills/dev-config/references/critic-settings.md",
    "skills/full-auto-on/SKILL.md",
    "skills/full-auto-on/arbiter-and-queue-protocol.md",
    "docs/lifecycles.en.md",
    "CHANGELOG.md",
)

TOC_DOC = "skills/dev-implementation/references/critic-review.md"

REFERENCE_DOCS: tuple[str, ...] = (
    "skills/dev-implementation/references/gate4-semantic-integrity.md",
    "skills/dev-implementation/references/critic-review.md",
    "skills/dev-config/references/critic-settings.md",
    "skills/dev-designer/references/design-risk-sections.md",
    "skills/full-auto-on/arbiter-and-queue-protocol.md",
)

AMBIENT_GIT_KEYS = frozenset({"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"})


def _read(rel_path: str) -> str:
    return (REPO_ROOT / rel_path).read_text(encoding="utf-8")


def _clean_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in AMBIENT_GIT_KEYS}
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    return env


def _section(text: str, heading: str) -> str:
    level = len(heading) - len(heading.lstrip("#"))
    assert heading in text, f"Missing heading {heading!r}"
    body = text.split(heading, 1)[1]
    return re.split(rf"^#{{1,{level}}} ", body, maxsplit=1, flags=re.MULTILINE)[0]


def _strip_code_spans(text: str) -> str:
    no_fences = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    return re.sub(r"`[^`\n]*`", "", no_fences)


class _CapturedParser(Exception):
    def __init__(self, parser: argparse.ArgumentParser) -> None:
        super().__init__("captured parser")
        self.parser = parser


def _load_external_review_parser() -> argparse.ArgumentParser:
    scripts_dir = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
    script_path = scripts_dir / "run_external_review.py"
    added = False
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
        added = True
    mod_name = "_mrtr_run_external_review_probe"
    spec = importlib.util.spec_from_file_location(mod_name, script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    orig_parse_args = argparse.ArgumentParser.parse_args

    def _capture(
        self: argparse.ArgumentParser, *args: object, **kwargs: object
    ) -> object:
        raise _CapturedParser(self)

    try:
        spec.loader.exec_module(mod)
        argparse.ArgumentParser.parse_args = _capture  # type: ignore[method-assign,assignment]
        try:
            mod.main([])
        except _CapturedParser as captured:
            return captured.parser
    finally:
        argparse.ArgumentParser.parse_args = orig_parse_args  # type: ignore[method-assign]
        sys.modules.pop(mod_name, None)
        if added and str(scripts_dir) in sys.path:
            sys.path.remove(str(scripts_dir))
    raise AssertionError("run_external_review.main() did not invoke parse_args")


def _strip_optional_brackets(command: str) -> str:
    stripped = command
    while True:
        updated = re.sub(r"\[[^\[\]]*\]", "", stripped)
        if updated == stripped:
            return updated
        stripped = updated


def _unwrap_continuations(lines: list[str]) -> list[tuple[int, str]]:
    joined: list[tuple[int, str]] = []
    index = 0
    while index < len(lines):
        start_offset = index + 1
        buf = lines[index]
        while buf.rstrip().endswith("\\") and index + 1 < len(lines):
            buf = buf.rstrip()[:-1].rstrip() + " " + lines[index + 1].lstrip()
            index += 1
        joined.append((start_offset, buf))
        index += 1
    return joined


def _extract_quoted_run_commands(text: str) -> list[tuple[int, str]]:
    results: list[tuple[int, str]] = []
    in_fence = False
    fence_lines: list[str] = []
    fence_start = 1
    outside: list[tuple[int, str]] = []
    run_pat = r"(?:^|(?<=[\s/`\"'$(]))(run_external_review\.py\s+run\b[^\n`]*)"

    def _collect(line_no: int, snippet: str) -> None:
        for match in re.finditer(run_pat, snippet):
            cmd = match.group(1).strip()
            tokens = shlex.split(cmd)
            if any(tok.lstrip("[").startswith("-") for tok in tokens[2:]):
                results.append((line_no, cmd))

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        if raw_line.lstrip(" >").startswith("```"):
            if not in_fence:
                in_fence = True
                fence_start = line_no + 1
                fence_lines = []
            else:
                in_fence = False
                for offset, joined_line in _unwrap_continuations(fence_lines):
                    _collect(fence_start + offset - 1, joined_line)
            continue
        if in_fence:
            fence_lines.append(raw_line)
        else:
            outside.append((line_no, raw_line))

    for line_no, raw_line in outside:
        for span in re.finditer(r"`([^`\n]+)`", raw_line):
            _collect(line_no, span.group(1))
    return results


def test_mrtr_hp_06_stage1_opt_in_pointer_and_updated_docs_pass_lint() -> None:
    """[MRTR-HP-06] [Tier C - Integration] dev-brainstorming documents the opt-in Stage 1 pre-Gate-1 cross-family review command and all updated docs pass check_document.py."""
    non_toc_proc = subprocess.run(
        [sys.executable, str(CHECK_DOCUMENT), *UPDATED_NON_TOC_DOCS],
        cwd=REPO_ROOT,
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert non_toc_proc.returncode == 0, non_toc_proc.stdout + non_toc_proc.stderr

    toc_proc = subprocess.run(
        [sys.executable, str(CHECK_DOCUMENT), "--require-toc", TOC_DOC],
        cwd=REPO_ROOT,
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert toc_proc.returncode == 0, toc_proc.stdout + toc_proc.stderr

    brainstorming = _read("skills/dev-brainstorming/SKILL.md")
    assert "**User Review Gate:**" in brainstorming
    gate_block = brainstorming.split("**User Review Gate:**", 1)[1].split(
        "**Implementation:**", 1
    )[0]
    assert "Role 1.0" in gate_block
    assert "default second viewpoint" in gate_block.lower()
    assert "Gate 1" in gate_block
    assert STAGE1_OPT_IN_CMD in gate_block

    for rel, required_tokens in (
        ("skills/dev-lifecycle/SKILL.md", ("max 2 rounds", "review-report")),
        ("skills/principal-review/SKILL.md", ("Phase A", "Phase B", "Shared-State")),
        (
            "skills/cross-model-review/SKILL.md",
            ("Phase A", "Phase B", "Shared-State", "exit `3`", "--strict-cross-family"),
        ),
        (
            "skills/dev-implementation/SKILL.md",
            ("review-report", "MAX_ROUNDS_BLOCKERS_REMAINING"),
        ),
        (
            "skills/dev-config/SKILL.md",
            ("Cross-family review eligible:", "default `2`", "--reset"),
        ),
    ):
        content = _read(rel)
        missing = [tok for tok in required_tokens if tok not in content]
        assert not missing, f"{rel} missing tokens: {missing}"


def test_mrtr_ec_06_core_rule_and_skill_caps_halt_codes_and_cli_subparsers() -> None:
    """[MRTR-EC-06] [Tier C - Integration] Core rule and skill files satisfy strict UTF-8 byte caps, word ceilings, halt-code lists, and CLI subparser validation."""
    critical_bytes = (REPO_ROOT / "rules" / "CRITICAL_RULES.md").read_bytes()
    critical_text = critical_bytes.decode("utf-8")
    assert len(critical_bytes) <= 8192, (
        f"rules/CRITICAL_RULES.md is {len(critical_bytes)} bytes (> 8192)"
    )
    assert len(critical_text.split()) <= 1000, (
        f"rules/CRITICAL_RULES.md is {len(critical_text.split())} words (> 1000)"
    )

    rule_6 = _section(critical_text, "## 6. ")
    assert "2-Round Funnel" in rule_6
    assert "(default 2)" in rule_6
    assert "MAX_ROUNDS_BLOCKERS_REMAINING" in rule_6
    assert "REVIEW_OPPOSE_CRITICAL" in rule_6
    assert "APPROVED" not in rule_6

    designer_bytes = (REPO_ROOT / "skills" / "dev-designer" / "SKILL.md").read_bytes()
    assert len(designer_bytes) <= 22528, (
        f"skills/dev-designer/SKILL.md is {len(designer_bytes)} bytes (> 22528)"
    )

    for rel, word_cap in (
        ("skills/dev-lifecycle/SKILL.md", 2500),
        ("skills/dev-implementation/SKILL.md", 4500),
        ("skills/full-auto-on/SKILL.md", 450),
    ):
        words = len(_read(rel).split())
        assert words <= word_cap, f"{rel} is {words} words (> {word_cap})"

    full_auto_on = _read("skills/full-auto-on/SKILL.md")
    assert "MAX_ROUNDS_BLOCKERS_REMAINING" in full_auto_on
    assert "REVIEW_OPPOSE_CRITICAL" in full_auto_on
    assert "DESIGN_CRITIC_OPPOSE" not in full_auto_on

    governance_checklists = _read(
        "skills/dev-lifecycle/references/governance-checklists.md"
    )
    for token in (
        "max_rounds = 2",
        "Shared-State",
        "MAX_ROUNDS_CRITICAL_REMAINING",
        "MAX_ROUNDS_BLOCKERS_REMAINING",
        "REVIEW_OPPOSE_CRITICAL",
        "PIVOT_EXHAUSTED_FIX_LOOP",
    ):
        assert token in governance_checklists, (
            f"governance-checklists.md missing {token!r}"
        )
    assert "max_rounds = 3" not in governance_checklists
    assert "AUTO_PASS_FINAL_SWEEP" not in governance_checklists

    lifecycles_doc = _read("docs/lifecycles.en.md")
    for token in (
        "Shared-State",
        "MAX_ROUNDS_BLOCKERS_REMAINING",
        "REVIEW_OPPOSE_CRITICAL",
    ):
        assert token in lifecycles_doc, f"docs/lifecycles.en.md missing {token!r}"
    assert "AUTO_PASS_FINAL_SWEEP" not in lifecycles_doc

    parser = _load_external_review_parser()
    scan_paths = [
        REPO_ROOT / "rules" / "CRITICAL_RULES.md",
        *sorted((REPO_ROOT / "skills").glob("*/SKILL.md")),
        *sorted((REPO_ROOT / "skills").glob("*/references/*.md")),
    ]
    checked = 0
    for path in scan_paths:
        rel = path.relative_to(REPO_ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        if rel == "rules/CRITICAL_RULES.md":
            for match in re.finditer(
                r"`(run_external_review\.py\s+(\S+)[^`\n]*)`", text
            ):
                cmd = match.group(1)
                tokens = shlex.split(_strip_optional_brackets(cmd))[1:]
                parsed = parser.parse_args(tokens)
                assert parsed.mode == match.group(2)
                checked += 1
        for line_no, cmd in _extract_quoted_run_commands(text):
            tokens = shlex.split(_strip_optional_brackets(cmd))[1:]
            parsed = parser.parse_args(tokens)
            assert parsed.mode == "run", f"{rel}:{line_no} -> {cmd}"
            checked += 1
    assert checked > 0, "Expected at least one quoted run_external_review.py command"

    for rel in (*UPDATED_NON_TOC_DOCS[:-1], TOC_DOC):
        text = _read(rel)
        for retired_cmd in (
            "run_external_review.py run --kind critic",
            "run_external_review.py critic-eligibility",
            "run_external_review.py critic-decision",
        ):
            assert retired_cmd not in text, (
                f"{rel} must not quote retired runnable CLI command {retired_cmd!r}"
            )


def test_mrtr_ar_04_reference_docs_charter_links_reason_order_and_legacy_fallback() -> (
    None
):
    """[MRTR-AR-04] [Tier C - Integration] Reference documentation preserves charter links, orders load-bearing-path ahead of review reason codes, and documents legacy JSON fallback."""
    tracked_proc = subprocess.run(
        ["git", "ls-files"],
        cwd=REPO_ROOT,
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    tracked_files = {
        (REPO_ROOT / line).resolve()
        for line in tracked_proc.stdout.splitlines()
        if line.strip()
    }
    charter_target = (
        REPO_ROOT / "skills" / "dev-lifecycle" / "references" / "project-charter.md"
    ).resolve()
    assert charter_target in tracked_files

    charter_linked_in: set[str] = set()
    for rel in REFERENCE_DOCS:
        doc_path = REPO_ROOT / rel
        prose = _strip_code_spans(doc_path.read_text(encoding="utf-8"))
        for raw_link in re.findall(r"\]\(([^)#][^)]*)\)", prose):
            if (
                raw_link.startswith(("http://", "https://", "mailto:"))
                or "<" in raw_link
            ):
                continue
            target = (doc_path.parent / raw_link.split("#", 1)[0]).resolve()
            assert target.is_file(), f"{rel} has broken link: {raw_link}"
            assert target in tracked_files, f"{rel} link target not tracked: {raw_link}"
            if target == charter_target:
                charter_linked_in.add(rel)

    assert {
        "skills/dev-implementation/references/gate4-semantic-integrity.md",
        "skills/dev-designer/references/design-risk-sections.md",
        "skills/full-auto-on/arbiter-and-queue-protocol.md",
    } <= charter_linked_in

    gate4 = _read("skills/dev-implementation/references/gate4-semantic-integrity.md")
    audit_section = _section(gate4, "## Audit and the Human-Read Flag")
    lb_idx = audit_section.index("| `load-bearing-path` |")
    concerns_idx = audit_section.index("| `review-concerns` |")
    same_family_idx = audit_section.index("| `same-family-review` |")
    missing_idx = audit_section.index("| `review-missing` |")
    assert lb_idx < concerns_idx < same_family_idx < missing_idx
    assert "critic_review.json" in audit_section
    assert "Red-Team Review" in audit_section

    critic_ref = _read("skills/dev-implementation/references/critic-review.md")
    for token in (
        "ADR 0002",
        "review-report",
        "critic-report",
        "critic_review.json",
        "critic_design.json",
        "review-concerns",
        "same-family-review",
        "review-missing",
    ):
        assert token in critic_ref, f"critic-review.md missing {token!r}"

    critic_settings = _read("skills/dev-config/references/critic-settings.md")
    for token in (
        "Cross-family review eligible:",
        "review.critic_priority",
        "--reset",
        "ADR 0002",
    ):
        assert token in critic_settings, f"critic-settings.md missing {token!r}"

    arbiter = _read("skills/full-auto-on/arbiter-and-queue-protocol.md")
    sec7 = _section(arbiter, "## 7. Merged Red-Team Stance and the Gate 2 Stamp")
    for token in (
        "REVIEW_OPPOSE_CRITICAL",
        "REVIEW_OPPOSE_NON_CRITICAL",
        "REVIEW_CONCERNS_RECORDED",
        "client-production",
        "--by full-auto",
    ):
        assert token in sec7, f"arbiter-and-queue-protocol.md §7 missing {token!r}"


def test_mrtr_st_05_changelog_records_adr0002_consolidation_and_migration() -> None:
    """[MRTR-ST-05] [Tier C - Integration] CHANGELOG.md records the ADR 0002 merged_red_team_review_consolidation contract and migration notes."""
    proc = subprocess.run(
        [sys.executable, str(CHECK_DOCUMENT), "CHANGELOG.md"],
        cwd=REPO_ROOT,
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr

    changelog = _read("CHANGELOG.md")
    mrtr_tokens = (
        "ADR 0002",
        "merged_red_team_review_consolidation",
        "exit 3",
        "Shared-State",
        "REVIEW_OPPOSE_CRITICAL",
        "review-concerns",
        "same-family-review",
        "review-missing",
        "review.critic_priority",
    )
    top_entry = changelog_entry_for_tokens(changelog, mrtr_tokens)
    for token in mrtr_tokens:
        assert token in top_entry, f"CHANGELOG.md entry missing {token!r}"
    assert "2-round" in top_entry.lower() or "two-round" in top_entry.lower()

    release_145 = _section(changelog, "## 1.45.0")
    assert "design_time_risk_prompts" in release_145


class TestMrtrDocsAndStage1PointerIntegration:
    """Tier C1 integration provenance wrapper for MRTR Task 06 scenarios."""

    def test_mrtr_hp_06_integration(self) -> None:
        """[MRTR-HP-06] Stage 1 opt-in pointer and check_document.py across all updated docs."""
        test_mrtr_hp_06_stage1_opt_in_pointer_and_updated_docs_pass_lint()

    def test_mrtr_ec_06_integration(self) -> None:
        """[MRTR-EC-06] Byte/word caps, halt codes, and run_external_review.py subparser validation."""
        test_mrtr_ec_06_core_rule_and_skill_caps_halt_codes_and_cli_subparsers()

    def test_mrtr_ar_04_integration(self) -> None:
        """[MRTR-AR-04] Reference doc charter links, reason-code order, and legacy JSON fallback."""
        test_mrtr_ar_04_reference_docs_charter_links_reason_order_and_legacy_fallback()

    def test_mrtr_st_05_integration(self) -> None:
        """[MRTR-ST-05] CHANGELOG.md ADR 0002 consolidation and migration notes."""
        test_mrtr_st_05_changelog_records_adr0002_consolidation_and_migration()
