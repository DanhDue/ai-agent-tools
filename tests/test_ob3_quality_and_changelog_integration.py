"""Tier C integration tests for Task 06 of obs_batch3_code_fixes.

Covers BDD Scenarios:
- OB3-HP-06: Kit root ruff.toml pins deterministic lint settings and shared changelog helper survives release rename
- OB3-AR-02: scripts/verify.sh sec_3 validates cross-file path.md#anchor links using the shared sec_4 heading normalizer
- OB3-FR-03: setup_quality_check warns when scaffolding Python ruff provider in a repo without ruff config
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib

REPO_ROOT = Path(__file__).resolve().parents[1]
VERIFY_SH = REPO_ROOT / "scripts" / "verify.sh"
PYTHON_QUALITY_JSON = REPO_ROOT / ".agents" / "quality" / "python-quality.json"
SCAFFOLD_SCRIPT = (
    REPO_ROOT
    / "skills"
    / "setup_quality_check"
    / "resources"
    / "scripts"
    / "scaffold_quality_manifest.py"
)
SETUP_QUALITY_SKILL = REPO_ROOT / "skills" / "setup_quality_check" / "SKILL.md"
DESIGN_CHECKLIST = (
    REPO_ROOT
    / "skills"
    / "dev-designer"
    / "references"
    / "design-grounding-checklists.md"
)
CHANGELOG = REPO_ROOT / "CHANGELOG.md"
CHANGELOG_HELPER = REPO_ROOT / "tests" / "_changelog_helper.py"

MIGRATED_CHANGELOG_TESTS: tuple[str, ...] = (
    "tests/test_dtf_end_to_end_integration.py",
    "tests/test_gpr_end_to_end_integration.py",
    "tests/test_lfwh_e2e_acceptance.py",
    "tests/test_mrtr_docs_and_stage1_pointer_integration.py",
    "tests/test_rvi_end_to_end_integration.py",
    "tests/test_vlh_e2e_acceptance.py",
)

EXPECTED_OB3_SUITES: tuple[str, ...] = (
    "tests/test_ob3_dispatch_auth_and_memory_integration.py",
    "tests/test_ob3_exposure_and_rebind_integration.py",
    "tests/test_ob3_lifecycle_and_companion_integration.py",
    "tests/test_ob3_quality_and_changelog_integration.py",
    "tests/test_ob3_review_runner_integration.py",
    "tests/test_ob3_task_checks_and_sweep_integration.py",
)

OB3_REGISTRY_SECTION = "73"
OB3_SECTION_HEADER = "# 73. Batch 3 Observations: Targeted Code Fixes suites"
_SUITE_ENTRY_RE = re.compile(
    r'^[ \t]*\(\s*"(?P<section>\d+)",\s*"pytest",\s*"(?P<path>tests/test_ob3_[a-z0-9_]+_integration\.py)",'
    r"\s*(?P<seconds>\d+),\s*(?P<quick>True|False)\s*\)",
    re.MULTILINE,
)


def _extract_bash_function(script_text: str, name: str) -> str:
    """Extract a top-level bash function definition ending in a column-0 '}'."""
    match = re.search(rf"^{re.escape(name)}\(\) \{{.*?^\}}", script_text, re.S | re.M)
    if match is None:
        return ""
    return match.group(0)


def _run_sec_3_in_repo(repo_dir: Path) -> subprocess.CompletedProcess[str]:
    """Run verify.sh's sec_3 (plus shared heading helper if present) in repo_dir."""
    verify_text = VERIFY_SH.read_text(encoding="utf-8")
    helper_fn = _extract_bash_function(verify_text, "md_heading_anchor_py")
    sec_3_fn = _extract_bash_function(verify_text, "sec_3")
    assert sec_3_fn, "scripts/verify.sh is missing sec_3()"
    harness = (
        f'set -uo pipefail\nFAILED=0\n{helper_fn}\n{sec_3_fn}\nsec_3\nexit "$FAILED"\n'
    )
    return subprocess.run(
        ["bash", "-c", harness],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def _isolated_ruff_env(tmp_path: Path) -> dict[str, str]:
    """Build an isolated environment with no user ruff config."""
    home = tmp_path / "isolated_home"
    xdg = tmp_path / "isolated_xdg"
    home.mkdir(exist_ok=True)
    xdg.mkdir(exist_ok=True)
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["XDG_CONFIG_HOME"] = str(xdg)
    return env


def test_ob3_hp_06_ruff_toml_and_changelog_helper(tmp_path: Path) -> None:
    """[OB3-HP-06] [Tier C - Integration] Root ruff.toml pins lint settings and changelog helper survives release rename."""
    ruff_toml = REPO_ROOT / "ruff.toml"
    assert ruff_toml.is_file(), "root ruff.toml is missing"
    cfg = tomllib.loads(ruff_toml.read_text(encoding="utf-8"))
    assert cfg.get("line-length") == 88
    assert cfg.get("target-version") == "py311"
    assert cfg.get("lint", {}).get("select") == ["E4", "E7", "E9", "F"]

    manifest = json.loads(PYTHON_QUALITY_JSON.read_text(encoding="utf-8"))
    format_cmd: list[str] = manifest["capabilities"]["format"]
    lint_cmd: list[str] = manifest["capabilities"]["lint"]

    isolated_env = _isolated_ruff_env(tmp_path)
    for label, cmd in (("format", format_cmd), ("lint", lint_cmd)):
        iso_proc = subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            env=isolated_env,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert iso_proc.returncode == 0, f"isolated ruff {label} failed"
        host_proc = subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert host_proc.returncode == iso_proc.returncode, (
            f"ruff {label} diverged between isolated and host HOME"
        )

    long_line_sample = tmp_path / "sample_long_line.py"
    long_line_sample.write_text('TEXT = "' + ("x" * 100) + '"\n', encoding="utf-8")
    e501_proc = subprocess.run(
        ["ruff", "check", "--config", str(ruff_toml), str(long_line_sample)],
        cwd=tmp_path,
        env=isolated_env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert e501_proc.returncode == 0, "E501 should not fire under root ruff.toml"

    assert CHANGELOG_HELPER.is_file(), "tests/_changelog_helper.py is missing"
    tests_dir = str(REPO_ROOT / "tests")
    if tests_dir not in sys.path:
        sys.path.insert(0, tests_dir)
    import _changelog_helper  # type: ignore[import-not-found]

    unreleased_doc = (
        "# Changelog\n\n"
        "## Unreleased\n\n"
        "### Added\n\n"
        "- epic `demo_epic` added `alpha_token` and `beta_token`\n\n"
        "---\n\n"
        "## 1.49.0 — 2026-12-26\n\n"
        "- older `other_token`\n"
    )
    released_doc = unreleased_doc.replace("## Unreleased", "## 1.50.0 — 2026-12-29", 1)
    tokens = ("alpha_token", "beta_token")
    sec_unreleased = _changelog_helper.changelog_entry_for_tokens(
        unreleased_doc, tokens
    )
    sec_released = _changelog_helper.changelog_entry_for_tokens(released_doc, tokens)
    assert sec_unreleased == sec_released
    assert "alpha_token" in sec_released
    assert "other_token" not in sec_released

    by_marker = _changelog_helper.changelog_section_containing(
        released_doc, "other_token"
    )
    assert "other_token" in by_marker
    assert "alpha_token" not in by_marker

    missing_raised = False
    try:
        _changelog_helper.changelog_entry_for_tokens(released_doc, ("no_such_token",))
    except LookupError:
        missing_raised = True
    assert missing_raised, "missing tokens should raise LookupError"

    live_changelog = CHANGELOG.read_text(encoding="utf-8")
    for marker in (
        "refs/d3nexus/saved/",
        "base_behind",
        "lean_factory_workflow_hardening",
        "merged_red_team_review_consolidation",
        "reviewer_sandbox",
        "back_pressure.py",
    ):
        found = _changelog_helper.changelog_section_containing(live_changelog, marker)
        assert marker in found

    for rel_path in MIGRATED_CHANGELOG_TESTS:
        content = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        assert "## Unreleased" not in content, (
            f"{rel_path} still hardcodes '## Unreleased'"
        )
        assert "_changelog_helper" in content, (
            f"{rel_path} does not use tests/_changelog_helper.py"
        )

    checklist = DESIGN_CHECKLIST.read_text(encoding="utf-8")
    assert "CHANGELOG.md" in checklist and "## Unreleased" in checklist, (
        "design-grounding-checklists.md missing #2586 CHANGELOG release-rename reminder"
    )


def test_ob3_ar_02_verify_sh_cross_file_anchors(tmp_path: Path) -> None:
    """[OB3-AR-02] [Tier C - Integration] verify.sh sec_3 checks cross-file #anchor links using sec_4's normalizer."""
    verify_text = VERIFY_SH.read_text(encoding="utf-8")
    helper_fn = _extract_bash_function(verify_text, "md_heading_anchor_py")
    sec_3_fn = _extract_bash_function(verify_text, "sec_3")
    sec_4_fn = _extract_bash_function(verify_text, "sec_4")
    assert helper_fn, "scripts/verify.sh must define shared md_heading_anchor_py()"
    assert "md_heading_anchor_py" in sec_3_fn, "sec_3 must reuse md_heading_anchor_py()"
    assert "md_heading_anchor_py" in sec_4_fn, "sec_4 must reuse md_heading_anchor_py()"

    skill_dir = tmp_path / "skills" / "demo"
    skill_dir.mkdir(parents=True)
    target_md = skill_dir / "other.md"
    target_md.write_text(
        "# Top Title\n\n"
        "## Existing Heading 1\n\n"
        "## Code & Symbols\n\n"
        "```markdown\n"
        "## Fenced Heading\n"
        "```\n",
        encoding="utf-8",
    )
    source_md = skill_dir / "SKILL.md"
    source_md.write_text(
        "---\nname: demo\ndescription: demo\n---\n\n"
        "- [valid h1](other.md#top-title)\n"
        "- [valid h2](other.md#existing-heading-1)\n"
        "- [valid punct](other.md#code--symbols)\n"
        "- inline `[ignored](other.md#not-real-inline)`\n\n"
        "```markdown\n"
        "- [ignored](other.md#not-real-fence)\n"
        "```\n",
        encoding="utf-8",
    )

    ok_proc = _run_sec_3_in_repo(tmp_path)
    assert ok_proc.returncode == 0, "sec_3 failed on valid cross-file anchors"

    source_md.write_text(
        source_md.read_text(encoding="utf-8") + "- [broken](other.md#does-not-exist)\n",
        encoding="utf-8",
    )
    bad_proc = _run_sec_3_in_repo(tmp_path)
    assert bad_proc.returncode != 0, "sec_3 passed on missing #does-not-exist anchor"
    assert "does-not-exist" in (bad_proc.stdout + bad_proc.stderr)

    source_md.write_text(
        "---\nname: demo\ndescription: demo\n---\n\n"
        "- [fenced](other.md#fenced-heading)\n",
        encoding="utf-8",
    )
    fenced_proc = _run_sec_3_in_repo(tmp_path)
    assert fenced_proc.returncode != 0, (
        "sec_3 accepted a heading inside a fenced code block"
    )
    assert "fenced-heading" in (fenced_proc.stdout + fenced_proc.stderr)

    assert OB3_SECTION_HEADER in verify_text, (
        "scripts/verify.sh missing section 73 OB3 header"
    )
    entries = [m.groupdict() for m in _SUITE_ENTRY_RE.finditer(verify_text)]
    on_disk = sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for p in (REPO_ROOT / "tests").glob("test_ob3_*_integration.py")
    )
    assert on_disk == list(EXPECTED_OB3_SUITES)
    assert sorted(e["path"] for e in entries) == on_disk
    assert {e["section"] for e in entries} == {OB3_REGISTRY_SECTION}


def _scaffold_repo(
    repo_dir: Path, extra_args: tuple[str, ...] = ()
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCAFFOLD_SCRIPT), "--root", str(repo_dir), *extra_args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def test_ob3_fr_03_scaffold_warns_missing_ruff_config(tmp_path: Path) -> None:
    """[OB3-FR-03] [Tier C - Integration] setup_quality_check warns when scaffolding Python ruff provider without ruff config."""
    no_cfg = tmp_path / "no_cfg"
    no_cfg.mkdir()
    (no_cfg / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n', encoding="utf-8"
    )
    proc = _scaffold_repo(no_cfg)
    assert proc.returncode == 0
    assert (no_cfg / ".agents" / "quality" / "python-quality.json").is_file()
    warn_text = proc.stderr
    assert "ruff.toml" in warn_text, "expected warning advising project ruff.toml"
    assert ".ruff.toml" in warn_text
    assert "[tool.ruff]" in warn_text
    assert "host" in warn_text.lower()

    dry_proc = _scaffold_repo(no_cfg, ("--dry-run", "--force"))
    assert dry_proc.returncode == 0
    assert "ruff.toml" in dry_proc.stderr

    commented = tmp_path / "commented"
    commented.mkdir()
    (commented / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n# [tool.ruff]\n', encoding="utf-8"
    )
    commented_proc = _scaffold_repo(commented)
    assert commented_proc.returncode == 0
    assert "ruff.toml" in commented_proc.stderr

    with_ruff_toml = tmp_path / "with_ruff_toml"
    with_ruff_toml.mkdir()
    (with_ruff_toml / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n', encoding="utf-8"
    )
    (with_ruff_toml / "ruff.toml").write_text("line-length = 88\n", encoding="utf-8")
    ok_toml = _scaffold_repo(with_ruff_toml)
    assert ok_toml.returncode == 0
    assert "ruff.toml" not in ok_toml.stderr

    with_dot_ruff = tmp_path / "with_dot_ruff"
    with_dot_ruff.mkdir()
    (with_dot_ruff / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n', encoding="utf-8"
    )
    (with_dot_ruff / ".ruff.toml").write_text("line-length = 88\n", encoding="utf-8")
    ok_dot = _scaffold_repo(with_dot_ruff)
    assert ok_dot.returncode == 0
    assert "ruff.toml" not in ok_dot.stderr

    with_pyproject_ruff = tmp_path / "with_pyproject_ruff"
    with_pyproject_ruff.mkdir()
    (with_pyproject_ruff / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n\n[tool.ruff]\nline-length = 88\n',
        encoding="utf-8",
    )
    ok_pyproject = _scaffold_repo(with_pyproject_ruff)
    assert ok_pyproject.returncode == 0
    assert "ruff.toml" not in ok_pyproject.stderr

    skill_text = SETUP_QUALITY_SKILL.read_text(encoding="utf-8")
    assert "ruff.toml" in skill_text, (
        "skills/setup_quality_check/SKILL.md missing ruff.toml warning note"
    )
