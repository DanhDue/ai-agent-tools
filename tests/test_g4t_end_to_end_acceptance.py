"""Task 08 of gate4_throughput: kit manifest, speed guide and documents describe the new Gate 4."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST = REPO_ROOT / ".agents" / "quality" / "python-quality.json"
VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
QC_SKILL = REPO_ROOT / "skills" / "quality_check" / "SKILL.md"
SETUP_SKILL = REPO_ROOT / "skills" / "setup_quality_check" / "SKILL.md"
SPEED_GUIDE = (
    REPO_ROOT / "skills" / "quality_check" / "references" / "gate4-speed-guide.md"
)
RELEASE_NOTES = REPO_ROOT / "RELEASE_NOTES.md"
LIFECYCLES = REPO_ROOT / "docs" / "lifecycles.en.md"
AUTONOMOUS_MODE = (
    REPO_ROOT / "skills" / "dev-lifecycle" / "references" / "autonomous-mode.md"
)

SUITE_ARGUMENTS = ("pytest", "unittest", "scripts/verify.sh")
REPOSITORY_HEADINGS = (
    "D3Nexus",
    "lyrics-sync",
    "nexus",
    "android_digital_wallet",
    "ios_digital_wallet",
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _flat(text: str) -> str:
    """Collapse whitespace so assertions survive line wrapping."""
    return " ".join(text.split())


def _manifest() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(_read(MANIFEST))
    return data


def test_g4t_hp_12_kit_manifest_runs_every_suite_once_per_gate_4() -> None:
    """[G4T-HP-12] The kit manifest runs every suite once per Gate 4."""
    manifest = _manifest()
    capabilities = manifest["capabilities"]
    epic = manifest["profiles"]["epic"]

    assert capabilities["test"] == [
        "bash",
        "scripts/verify.sh",
        "--suites-only",
        "--full",
        "--quiet",
    ]
    assert capabilities["architecture"] == [
        "bash",
        "scripts/verify.sh",
        "--static-only",
        "--quiet",
    ]
    assert epic.count("test") == 1
    assert epic.count("architecture") == 1

    verify_text = _read(VERIFY_SH)
    for flag in ("--static-only", "--suites-only", "--full", "--quiet"):
        assert flag in verify_text, flag

    referenced = {name for names in manifest["profiles"].values() for name in names}
    assert referenced <= set(capabilities)
    for name in sorted(referenced - {"test", "architecture"}):
        command = capabilities[name]
        for argument in SUITE_ARGUMENTS:
            assert argument not in command, (name, argument)


def test_g4t_ec_12_speed_guide_names_each_repository() -> None:
    """[G4T-EC-12] The consumer rollout reference names each repository's measured bottleneck."""
    guide = _read(SPEED_GUIDE)
    flat = _flat(guide)

    headings = re.findall(r"^## (.+?)\s*$", guide, flags=re.MULTILINE)
    for name in REPOSITORY_HEADINGS:
        assert name in headings, name
    for word in ("closure", "key_commands", "heavy_capabilities"):
        assert word in guide, word
    assert (
        "Repository-local manifest key whitelists must accept `capability_cache`"
        in flat
    )
    assert "tracked directories or files" in flat

    assert "references/gate4-speed-guide.md" in _read(QC_SKILL)


def test_g4t_ar_08_documentation_and_templates_describe_fail_fast_and_the_cache_block() -> (
    None
):
    """[G4T-AR-08] Documentation and templates describe fail-fast and the cache block."""
    quality = _read(QC_SKILL)
    for phrase in ("skipped_after_failure", "--no-fail-fast", "capability_cache"):
        assert phrase in quality, phrase

    setup = _read(SETUP_SKILL)
    for phrase in ("capability_cache", "closure"):
        assert phrase in setup, phrase

    assert "key whitelist" in _read(RELEASE_NOTES)

    lifecycles = _read(LIFECYCLES)
    assert "Pre-Review Gate" in lifecycles
    assert "EXEC --> PRG" in lifecycles
    assert "EXEC --> G4" not in lifecycles

    assert "Pre-Review Gate" in _read(AUTONOMOUS_MODE)


class TestEndToEndAcceptance_Integration:
    """Tier C1 scenarios of the epic acceptance; the class name is the runner provenance the done gate reads."""

    test_g4t_hp_12_kit_manifest_runs_every_suite_once_per_gate_4 = staticmethod(
        test_g4t_hp_12_kit_manifest_runs_every_suite_once_per_gate_4
    )
    test_g4t_ec_12_speed_guide_names_each_repository = staticmethod(
        test_g4t_ec_12_speed_guide_names_each_repository
    )
    test_g4t_ar_08_documentation_and_templates_describe_fail_fast_and_the_cache_block = staticmethod(
        test_g4t_ar_08_documentation_and_templates_describe_fail_fast_and_the_cache_block
    )
