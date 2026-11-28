"""Tier C end-to-end acceptance tests for Gate 4 Fast-Path and Host Heavy-Capability Semaphore (Task 04).

Covers BDD Scenarios:
- GFHS-HP-05: Lifecycle skills synchronize fast-path and noop rules, register verify.sh Section 28, and pass caps and reachability
- GFHS-AR-03: Tracked repository files contain zero personal path leaks and preserve all lifecycle and governance document contracts
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = REPO_ROOT / "skills"
CHECK_DOC_SCRIPT = (
    SKILLS_DIR / "doc_quality_check" / "resources" / "scripts" / "check_document.py"
)

GFHS_DOC_FILES: tuple[str, ...] = (
    "skills/quality_check/SKILL.md",
    "skills/dev-implementation/SKILL.md",
    "skills/cross-model-review/SKILL.md",
    "skills/cross-model-review/references/review-triage.md",
    "skills/finishing-a-development-branch/SKILL.md",
    "skills/dev-lifecycle/SKILL.md",
    "skills/dev-lifecycle/references/governance-checklists.md",
    "skills/dev-lifecycle/references/orchestration-roles.md",
    "rules/CRITICAL_RULES.md",
)

GFHS_SKILL_FILES: tuple[str, ...] = (
    "skills/quality_check/SKILL.md",
    "skills/dev-implementation/SKILL.md",
    "skills/cross-model-review/SKILL.md",
    "skills/finishing-a-development-branch/SKILL.md",
    "skills/dev-lifecycle/SKILL.md",
)

GFHS_SECTION_28_SUITES: tuple[tuple[str, bool], ...] = (
    ("tests/test_gfhs_semaphore_and_estimator.py", False),
    ("tests/test_gfhs_vscode_settings_guard.py", False),
    ("tests/test_gfhs_fast_path_and_runner.py", False),
    ("tests/test_gfhs_end_to_end_acceptance.py", True),
)

GFHS_STRICT_CONFIDENTIALITY_FILES: tuple[str, ...] = (
    *GFHS_DOC_FILES,
    ".agents/quality/python-quality.json",
    "skills/quality_check/resources/schemas/check-quality.schema.json",
    "skills/android-quality-check/resources/schemas/android-quality.schema.json",
    "skills/flutter-quality-check/resources/schemas/flutter-quality.schema.json",
    "skills/ios-quality-check/resources/schemas/ios-quality.schema.json",
    "skills/python-quality-check/resources/schemas/python-quality.schema.json",
    "skills/rust-quality-check/resources/schemas/rust-quality.schema.json",
    "skills/web-quality-check/resources/schemas/web-quality.schema.json",
    "skills/quality_check/resources/scripts/_host_heavy_semaphore.py",
    "skills/quality_check/resources/scripts/_provider_manifest_common.py",
    "skills/quality_check/resources/scripts/validate_quality_contract.py",
    "skills/quality_check/resources/scripts/verify_polyglot_registry.py",
    "skills/web-quality-check/resources/scripts/validate_web_quality.py",
    "scripts/estimate_heartbeat.py",
    "skills/dev-lifecycle/resources/scripts/lifecycle_runner.py",
    "tests/test_gfhs_semaphore_and_estimator.py",
    "tests/test_gfhs_vscode_settings_guard.py",
    "tests/test_gfhs_fast_path_and_runner.py",
    "tests/test_gfhs_end_to_end_acceptance.py",
)

GFHS_HOST_PATH_ONLY_FILES: tuple[str, ...] = (
    "scripts/resume_context.py",
    "skills/dev-implementation/resources/scripts/run_external_review.py",
    "scripts/verify.sh",
)

ASSET_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".pdf"}
LEGAL_PREFIXES = ("LICENSE", "COPYING", "NOTICE")
TEXT_SUFFIXES = {".md", ".py", ".sh", ".json", ".yaml", ".yml", ""}


def _build_personal_leak_patterns() -> tuple[
    tuple[re.Pattern[str], ...], re.Pattern[str]
]:
    """Construct confidentiality regexes dynamically without embedding personal-path literals."""
    unix_home = "/" + "Us" + "ers/"
    win_home = r"[A-Za-z]:\\" + "Us" + r"ers\\"
    profile_homes = "antigravity" + "_" + "homes/"
    handle_prefix = "danh" + "due"
    full_username = handle_prefix + "exoictif"
    base_patterns = (
        re.compile(unix_home + r"[A-Za-z0-9._-]+"),
        re.compile(win_home + r"[A-Za-z0-9._-]+"),
        re.compile(profile_homes + r"[A-Za-z0-9._-]+"),
        re.compile(r"\b" + full_username, re.IGNORECASE),
    )
    author_handle_pattern = re.compile(r"\b" + handle_prefix, re.IGNORECASE)
    return base_patterns, author_handle_pattern


def _read(rel_path: str) -> str:
    return (REPO_ROOT / rel_path).read_text(encoding="utf-8")


def _parse_frontmatter_keys(text: str) -> list[str]:
    match = re.match(r"^---\n(.*?)\n---\n", text, flags=re.DOTALL)
    assert match is not None, "Expected YAML frontmatter delimited by --- lines"
    return re.findall(r"^([A-Za-z_][\w-]*):", match.group(1), flags=re.MULTILINE)


def _strip_fences_and_inline_code(text: str) -> str:
    no_fences = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    return re.sub(r"`[^`\n]*`", "", no_fences)


def _is_skill_supporting_file(path: Path) -> bool:
    if path.name == "SKILL.md" or "__pycache__" in path.parts:
        return False
    if path.suffix.lower() in ASSET_SUFFIXES:
        return False
    if path.name.upper().startswith(LEGAL_PREFIXES):
        return False
    return not any(part.startswith(".") for part in path.parts)


def _run_py(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


def test_gfhs_hp_05_skills_sync_verify_section_28_and_caps() -> None:
    """[GFHS-HP-05] [Tier C - Integration] Lifecycle skills synchronize fast-path and noop rules, register verify.sh Section 28, and pass caps and reachability."""
    # 1. Word/byte caps, YAML frontmatter, diagram hygiene, and namespace purity
    dev_lifecycle = _read("skills/dev-lifecycle/SKILL.md")
    lc_words = len(dev_lifecycle.split())
    assert lc_words <= 2500, (
        f"skills/dev-lifecycle/SKILL.md exceeds 2500-word cap: {lc_words}"
    )
    assert "```mermaid" not in dev_lifecycle and "```dot" not in dev_lifecycle, (
        "skills/dev-lifecycle/SKILL.md must not contain Mermaid or DOT fences"
    )

    dev_impl = _read("skills/dev-implementation/SKILL.md")
    impl_words = len(dev_impl.split())
    assert impl_words <= 4500, (
        f"skills/dev-implementation/SKILL.md exceeds 4500-word cap: {impl_words}"
    )
    assert "```mermaid" not in dev_impl and "```dot" not in dev_impl, (
        "skills/dev-implementation/SKILL.md must not contain Mermaid or DOT fences"
    )

    critical_rules = _read("rules/CRITICAL_RULES.md")
    assert critical_rules.startswith("---\ntrigger: always_on\n---"), (
        "rules/CRITICAL_RULES.md must preserve YAML frontmatter at line 1"
    )
    cr_bytes = len(critical_rules.encode("utf-8"))
    cr_words = len(critical_rules.split())
    assert cr_bytes <= 8192, (
        f"rules/CRITICAL_RULES.md exceeds 8192-byte cap: {cr_bytes}"
    )
    assert cr_words <= 1000, (
        f"rules/CRITICAL_RULES.md exceeds 1000-word cap: {cr_words}"
    )

    for rel_path in GFHS_SKILL_FILES:
        text = _read(rel_path)
        assert _parse_frontmatter_keys(text) == ["name", "description"], (
            f"{rel_path}: frontmatter keys must be exclusively ['name', 'description']"
        )
        assert "superpowers:" not in text, f"{rel_path}: forbidden 'superpowers:'"

    # 2. quality_check/SKILL.md documents host semaphore + fast-path receipt flags
    quality_check = _read("skills/quality_check/SKILL.md")
    for token in (
        "_host_heavy_semaphore.py",
        "host_heavy_concurrency",
        "D3NEXUS_HEAVY_QUALITY_SLOTS",
        "heavy_capabilities",
        "D3NEXUS_HEAVY_SLOT_HELD_DIR",
        "--mark-gate4-complete",
        "--rebind-if-code-unchanged",
        "gate4_complete",
        "verified_code_sha",
        "code_tree_sha",
        "base_sha",
        "merge_base_sha",
    ):
        assert token in quality_check, (
            f"skills/quality_check/SKILL.md missing required token {token!r}"
        )

    # 3. dev-implementation/SKILL.md documents --mark-gate4-complete and fast-path rebind while keeping Gate 4 in full
    for token in (
        "--mark-gate4-complete",
        "--rebind-if-code-unchanged",
        "REBIND_ALLOWED_METADATA_PATTERNS",
        "gate4_complete",
        "git status --porcelain -uall",
        "Gate 4 in full",
        "run_external_review.py check",
        "audit_epic.py",
    ):
        assert token in dev_impl, (
            f"skills/dev-implementation/SKILL.md missing required token {token!r}"
        )

    # 4. cross-model-review/SKILL.md and references/review-triage.md remove contradictory intermediate Gate 4 prose
    cmr_skill = _read("skills/cross-model-review/SKILL.md")
    cmr_triage = _read("skills/cross-model-review/references/review-triage.md")
    for forbidden_cmr in (
        "After every fix a fresh `gate4-verifier` reruns Gate 4 in full",
        "After every fix a fresh gate4-verifier reruns Gate 4 in full",
    ):
        assert forbidden_cmr not in cmr_skill, (
            f"Contradictory intermediate Gate 4 prose still in cross-model-review/SKILL.md: {forbidden_cmr!r}"
        )
    for token in (
        "--rebind-if-code-unchanged",
        "gate4_complete",
        "verified_code_sha",
        "gate4-verifier",
    ):
        assert token in cmr_skill, (
            f"skills/cross-model-review/SKILL.md missing required token {token!r}"
        )
        assert token in cmr_triage or token == "gate4-verifier", (
            f"skills/cross-model-review/references/review-triage.md missing required token {token!r}"
        )

    # 5. finishing-a-development-branch/SKILL.md uses tier-accurate noop receipt reuse prose
    finishing = _read("skills/finishing-a-development-branch/SKILL.md")
    for forbidden_finish in (
        "The single full-repository **Level 3 `Test All`** run executes **once** in Step 5",
        "The single full-repository Level 3 Test All run executes once in Step 5",
    ):
        assert forbidden_finish not in finishing, (
            f"Contradictory unconditional Test All prose remains in finishing-a-development-branch/SKILL.md: {forbidden_finish!r}"
        )
    for token in ("verify-tier", "noop", "gate4_receipt.json", "clean", "conflicts"):
        assert token in finishing, (
            f"skills/finishing-a-development-branch/SKILL.md missing token {token!r}"
        )

    # 6. dev-lifecycle/SKILL.md, governance-checklists.md, orchestration-roles.md, CRITICAL_RULES.md synchronization
    for forbidden_lc in (
        "verify by tier (`Test All` once)",
        "verify by tier (Test All once)",
    ):
        assert forbidden_lc not in dev_lifecycle, (
            f"Contradictory unconditional Test All prose remains in dev-lifecycle/SKILL.md: {forbidden_lc!r}"
        )
    for token in (
        "Gate 4 in full",
        "--mark-gate4-complete",
        "--rebind-if-code-unchanged",
    ):
        assert token in dev_lifecycle, (
            f"skills/dev-lifecycle/SKILL.md missing required token {token!r}"
        )

    checklists = _read("skills/dev-lifecycle/references/governance-checklists.md")
    for forbidden_cl in (
        "After every fix, a fresh `gate4-verifier` reruns Gate 4 in full.",
        "After every fix, a fresh gate4-verifier reruns Gate 4 in full",
    ):
        assert forbidden_cl not in checklists, (
            f"Contradictory intermediate Gate 4 prose remains in governance-checklists.md: {forbidden_cl!r}"
        )
    for token in (
        "--mark-gate4-complete",
        "--rebind-if-code-unchanged",
        "Gate 4 in full",
    ):
        assert token in checklists, (
            f"skills/dev-lifecycle/references/governance-checklists.md missing token {token!r}"
        )

    roles = _read("skills/dev-lifecycle/references/orchestration-roles.md")
    for token in ("--mark-gate4-complete", "--rebind-if-code-unchanged"):
        assert token in roles, (
            f"skills/dev-lifecycle/references/orchestration-roles.md missing token {token!r}"
        )

    for token in (
        "after Gate 4 passes",
        "Cross-model review must return to a full Gate 4 run",
        "--mark-gate4-complete",
        "--rebind-if-code-unchanged",
    ):
        assert token in critical_rules, (
            f"rules/CRITICAL_RULES.md missing required token {token!r}"
        )

    # 7. _host_heavy_semaphore.py reachability + full verify.sh §8 supporting-file reachability
    sem_path = (
        REPO_ROOT
        / "skills"
        / "quality_check"
        / "resources"
        / "scripts"
        / "_host_heavy_semaphore.py"
    )
    assert sem_path.is_file(), "Missing _host_heavy_semaphore.py"
    assert "_host_heavy_semaphore.py" in quality_check

    tracked_output = subprocess.check_output(
        ["git", "ls-files"], cwd=str(REPO_ROOT), text=True
    )
    tracked = [Path(line) for line in tracked_output.splitlines() if line.strip()]
    corpus = [
        REPO_ROOT / p
        for p in tracked
        if (REPO_ROOT / p).is_file() and p.suffix in TEXT_SUFFIXES
    ]
    texts = {c: c.read_text(encoding="utf-8", errors="ignore") for c in corpus}
    supporting = [
        REPO_ROOT / p
        for p in tracked
        if len(p.parts) >= 3
        and p.parts[0] == "skills"
        and (REPO_ROOT / p).is_file()
        and _is_skill_supporting_file(p)
    ]
    unreferenced = [
        f.relative_to(REPO_ROOT).as_posix()
        for f in sorted(supporting)
        if not any(other != f and f.name in body for other, body in texts.items())
    ]
    assert not unreferenced, f"Unreferenced supporting skill files (§8): {unreferenced}"

    # 8. scripts/verify.sh Section 28 registration for all 4 GFHS suites
    verify_sh = _read("scripts/verify.sh")
    suites_block = verify_sh.split("SUITES = [", 1)[1].split("]\n", 1)[0]
    for suite_rel, doc_only in GFHS_SECTION_28_SUITES:
        assert (REPO_ROOT / suite_rel).is_file(), (
            f"Missing GFHS test suite: {suite_rel}"
        )
        expected_pattern = re.compile(
            rf'\("28",\s*"pytest",\s*"{re.escape(suite_rel)}",\s*\d+,\s*{doc_only}\)'
        )
        assert expected_pattern.search(suites_block) is not None, (
            f"scripts/verify.sh SUITES missing Section 28 entry for {suite_rel} (doc_only={doc_only})"
        )

    # 9. check_document.py mechanical lint across all 9 modified markdown docs
    doc_proc = _run_py([str(CHECK_DOC_SCRIPT), *GFHS_DOC_FILES])
    assert doc_proc.returncode == 0, (
        f"check_document.py failed:\n{doc_proc.stdout}\n{doc_proc.stderr}"
    )


def _verify_gfhs_ar_03_zero_personal_path_leaks_and_governance_contracts() -> None:
    """[GFHS-AR-03] [Tier C - Integration] Tracked repository files contain zero personal path leaks and preserve all lifecycle and governance document contracts."""
    base_patterns, author_handle_pattern = _build_personal_leak_patterns()
    strict_patterns = (*base_patterns, author_handle_pattern)

    # 1. Verify zero personal-path leaks across all GFHS-modified skill, rule, reference, schema, script, and test files
    leaks: list[str] = []
    for rel_path in GFHS_STRICT_CONFIDENTIALITY_FILES:
        file_path = REPO_ROOT / rel_path
        assert file_path.is_file(), f"Missing tracked GFHS file: {rel_path}"
        text = file_path.read_text(encoding="utf-8")
        for line_no, line in enumerate(text.splitlines(), start=1):
            for pat in strict_patterns:
                match = pat.search(line)
                if match is not None:
                    leaks.append(f"{rel_path}:{line_no}: matched {match.group(0)!r}")

    for rel_path in GFHS_HOST_PATH_ONLY_FILES:
        file_path = REPO_ROOT / rel_path
        assert file_path.is_file(), f"Missing tracked GFHS script: {rel_path}"
        text = file_path.read_text(encoding="utf-8")
        for line_no, line in enumerate(text.splitlines(), start=1):
            for pat in base_patterns:
                match = pat.search(line)
                if match is not None:
                    leaks.append(f"{rel_path}:{line_no}: matched {match.group(0)!r}")

    assert not leaks, "Personal-path leaks detected:\n" + "\n".join(leaks)

    # 2. Verify all relative markdown links inside modified GFHS docs resolve
    for rel_path in GFHS_DOC_FILES:
        doc_path = REPO_ROOT / rel_path
        text = doc_path.read_text(encoding="utf-8")
        for link in re.findall(
            r"\]\(([^)#][^)]*)\)", _strip_fences_and_inline_code(text)
        ):
            if link.startswith(("http://", "https://", "mailto:")) or "<" in link:
                continue
            target = doc_path.parent / link.split("#", 1)[0]
            assert target.exists(), f"{rel_path}: broken relative link {link!r}"

    # 3. Verify lifecycle & governance document contract test suites pass 100%
    contract_proc = _run_py(["scripts/test_lifecycle_document_contract.py"])
    assert contract_proc.returncode == 0, (
        f"scripts/test_lifecycle_document_contract.py failed:\n{contract_proc.stdout}\n{contract_proc.stderr}"
    )

    gov_proc = _run_py(
        [
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            "tests/test_fpg_governance_text.py",
            "tests/test_trc_reviewer_briefs_and_governance.py",
            "tests/test_fpg_english_only_text.py",
        ]
    )
    assert gov_proc.returncode == 0, (
        f"Governance contract pytest suites failed:\n{gov_proc.stdout}\n{gov_proc.stderr}"
    )


class TestGFHSEndToEndAcceptance_Integration:
    """Tier C integration provenance suite for Task 04 BDD scenarios GFHS-HP-05 and GFHS-AR-03."""

    def test_gfhs_hp_05_integration(self) -> None:
        """[GFHS-HP-05] [Tier C - Integration] Lifecycle skills synchronize fast-path and noop rules, register verify.sh Section 28, and pass caps and reachability."""
        test_gfhs_hp_05_skills_sync_verify_section_28_and_caps()

    def test_gfhs_ar_03_zero_personal_path_leaks_and_governance_contracts(self) -> None:
        """[GFHS-AR-03] [Tier C - Integration] Tracked repository files contain zero personal path leaks and preserve all lifecycle and governance document contracts."""
        _verify_gfhs_ar_03_zero_personal_path_leaks_and_governance_contracts()
