"""Integration tests for unified task-review policy and frontmatter review_tier validation.

Covers: LFWH-HP-01, LFWH-EC-01, LFWH-AR-01, LFWH-FR-01.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

KIT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = KIT_ROOT / "scripts"
CHECK_TASK_CONTRACT = (
    KIT_ROOT
    / "skills"
    / "dev-implementation"
    / "resources"
    / "scripts"
    / "check_task_contract.py"
)

if str(SCRIPTS_DIR) in sys.path:
    sys.path.remove(str(SCRIPTS_DIR))
sys.path.insert(0, str(SCRIPTS_DIR))

_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

_MINIMAL_HLD = """# Demo Epic

## Integration Test Plan

Protected paths: scripts/verify.sh

Integration results: python3 tool.py all -> build/all.xml

## Verification Environment

Tests run in isolated temporary directories.
"""


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    real_home = tmp_path / "real_home"
    home.mkdir(exist_ok=True)
    real_home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("REAL_HOME", str(real_home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    for var in _AMBIENT_GIT_VARS:
        monkeypatch.delenv(var, raising=False)


def _clean_env() -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in _AMBIENT_GIT_VARS and k != "PYTHONPATH"
    }
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    return env


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=True,
    )


def _init_git_repo(
    repo: Path,
    *,
    charter: Mapping[str, Any] | None = None,
    files: Mapping[str, str] | None = None,
) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "lfwh@example.com")
    _git(repo, "config", "user.name", "LFWH Test")
    (repo / ".gitignore").write_text("build/\n", encoding="utf-8")
    (repo / "tool.py").write_text("print('ok')\n", encoding="utf-8")
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    if charter is not None:
        charter_file = repo / ".agents" / "config" / "charter.json"
        charter_file.parent.mkdir(parents=True, exist_ok=True)
        charter_file.write_text(json.dumps(charter, indent=2), encoding="utf-8")
    if files:
        for rel, content in files.items():
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "initial fixture")
    return repo


def _render_task_md(
    *,
    task_id: str = "task_01_demo",
    review_tier_line: str | None = 'review_tier: "standard"',
    labels_block: str = 'labels: ["cli"]',
) -> str:
    fm_lines = [
        "---",
        f'id: "{task_id}"',
        'status: "todo"',
    ]
    if labels_block:
        fm_lines.append(labels_block)
    if review_tier_line is not None:
        fm_lines.append(review_tier_line)
    fm_lines.append("---")
    fm = "\n".join(fm_lines)
    return (
        f"{fm}\n\n"
        "# Task 01: Demo\n\n"
        "## Files\n\n"
        "Allowed files:\n"
        "- `tool.py`\n\n"
        "Read-only context:\n"
        "- `README.md`\n\n"
        "## Verification\n\n"
        "| ID | Phase | Command | Expect | Needs |\n"
        "|----|-------|---------|--------|-------|\n"
        "| V1 | RED | `python3 tool.py red` | exit 1 | — |\n"
        "| V2 | GREEN | `python3 tool.py green` | exit 0 | — |\n"
        "| V3 | TIER-B | `ruff check tool.py` | exit 0 | — |\n"
        "| V4 | TIER-B | `mypy tool.py` | exit 0 | — |\n"
        "| V5 | TIER-C | `python3 tool.py int --out=build/out.xml` | exit 0; results build/out.xml | — |\n\n"
        "## Definition of Done\n\n"
        "- [ ] Verified end to end (V2, V3, V4, V5)\n\n"
        "## Stop and Report If\n\n"
        "- A command does not match.\n\n"
        "## Decisions Already Made\n\n"
        "- Grounded design decision for `tool.py`.\n"
    )


def _run_check_task_contract(
    repo: Path,
    hld: Path,
    task: Path,
    *,
    as_json: bool = False,
) -> subprocess.CompletedProcess[str]:
    cmd = [
        sys.executable,
        str(CHECK_TASK_CONTRACT),
        "--design",
        "--hld",
        str(hld),
        "--tasks",
        str(task),
    ]
    if as_json:
        cmd.append("--json")
    return subprocess.run(
        cmd,
        cwd=repo,
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=False,
    )


def test_lfwh_hp_01_unified_task_review_policy_labels_and_doc_exclusion(
    tmp_path: Path,
) -> None:
    """[LFWH-HP-01] [Tier C - Integration] Unified task-review policy gates on 4 high-risk labels and >2 production modules while excluding ordinary Markdown docs."""
    import _task_review_policy as policy
    import project_charter

    assert policy.ALLOWED_REVIEW_TIERS == ("full", "standard", "skip")
    assert policy.HIGH_RISK_LABELS == frozenset(
        {"security", "architecture", "concurrency", "contract"}
    )

    repo_no_charter = _init_git_repo(tmp_path / "repo_no_charter")
    repo_with_charter = _init_git_repo(
        tmp_path / "repo_with_charter",
        charter={
            "schema_version": 1,
            "tier": "oss",
            "load_bearing_paths": [],
            "behaviour_doc_paths": ["skills/**/*.md"],
        },
    )

    charter_none = project_charter.load_charter(repo_no_charter)
    charter_skills = project_charter.load_charter(repo_with_charter)
    assert charter_none is None
    assert charter_skills is not None

    routine_paths = ["scripts/a.py", "scripts/b.py", "README.md", "CHANGELOG.md"]
    for charter in (charter_none, charter_skills):
        assert policy.count_non_test_production_modules(
            routine_paths, charter=charter
        ) == ["scripts/a.py", "scripts/b.py"]
        assert (
            policy.needs_task_review(
                review_tier="standard",
                labels=["cli", "acceptance"],
                changed_paths=routine_paths,
                charter=charter,
            )
            is False
        )

    # Deduplication and leading "./" normalization plus test-file exclusion.
    assert policy.count_non_test_production_modules(
        [
            "./scripts/a.py",
            "scripts/a.py",
            "scripts/b.py",
            "tests/test_a.py",
            "scripts/test_b.py",
            "",
        ],
        charter=charter_none,
    ) == ["scripts/a.py", "scripts/b.py"]

    # Every canonical high-risk label triggers review (case-insensitive).
    for label in ("security", "Architecture", "CONCURRENCY", " contract "):
        assert (
            policy.needs_task_review(
                review_tier="standard",
                labels=[label],
                changed_paths=["scripts/a.py"],
                charter=charter_none,
            )
            is True
        )

    # Retired labels outside the 4 canonical high-risk labels do not trigger on their own.
    assert (
        policy.needs_task_review(
            review_tier="standard",
            labels=["performance", "migration", "cli"],
            changed_paths=["scripts/a.py"],
            charter=charter_none,
        )
        is False
    )

    # A declared behaviour doc pushes count from 2 to 3 (>2) under that charter, but not without charter.
    skill_paths = ["scripts/a.py", "scripts/b.py", "skills/dev-config/SKILL.md"]
    assert (
        policy.needs_task_review(
            review_tier="standard",
            labels=["cli"],
            changed_paths=skill_paths,
            charter=charter_skills,
        )
        is True
    )
    assert (
        policy.needs_task_review(
            review_tier="standard",
            labels=["cli"],
            changed_paths=skill_paths,
            charter=charter_none,
        )
        is False
    )

    # Explicit "full" always requires review.
    assert (
        policy.needs_task_review(
            review_tier="full",
            labels=[],
            changed_paths=[],
            charter=charter_none,
        )
        is True
    )


def test_lfwh_ec_01_review_tier_skip_deviations_coercion_and_contract_acceptance(
    tmp_path: Path,
) -> None:
    """[LFWH-EC-01] [Tier C - Integration] Explicit review_tier skip suppresses routine count/label review unless deviations_from_task is non-empty while runtime coercion handles empty or legacy values without raising."""
    import _task_review_policy as policy

    four_py = ["scripts/a.py", "scripts/b.py", "scripts/c.py", "scripts/d.py"]
    assert (
        policy.needs_task_review(
            review_tier="skip",
            labels=["architecture"],
            changed_paths=four_py,
            deviations_from_task=(),
        )
        is False
    )
    assert (
        policy.needs_task_review(
            review_tier="skip",
            labels=["architecture"],
            changed_paths=four_py,
            deviations_from_task=["   "],
        )
        is False
    )
    assert (
        policy.needs_task_review(
            review_tier="skip",
            labels=["architecture"],
            changed_paths=four_py,
            deviations_from_task=["changed CLI flag fallback"],
        )
        is True
    )

    # Runtime coercion never raises ValueError on omitted, empty, or legacy values.
    assert policy.coerce_review_tier(None) == "standard"
    assert policy.coerce_review_tier("") == "standard"
    assert policy.coerce_review_tier('""') == "standard"
    assert policy.coerce_review_tier("''") == "standard"
    assert policy.coerce_review_tier("#not-comment") == "standard"
    assert policy.coerce_review_tier("urgent") == "standard"
    assert policy.coerce_review_tier(' "FULL" ') == "full"
    assert policy.coerce_review_tier("'Skip'") == "skip"

    for raw_tier in ("", "#not-comment"):
        assert (
            policy.needs_task_review(
                review_tier=raw_tier,
                labels=["#keep"],
                changed_paths=["scripts/a.py"],
            )
            is False
        )

    # Contract acceptance in check_task_contract.py across omitted, full, standard, and skip.
    cases: list[tuple[str, str | None, str, str | None]] = [
        ("omitted", None, 'labels: ["cli"]', None),
        ("full", 'review_tier: "full"', 'labels: ["architecture"]', None),
        (
            "standard_comment",
            'review_tier: "standard" # routine task',
            'labels: ["cli"]',
            None,
        ),
        ("skip_clean", 'review_tier: "skip"', 'labels: ["cli"]', None),
        (
            "skip_high_risk_inline",
            'review_tier: "skip"',
            'labels: ["architecture", "cli"]',
            "review_tier 'skip' suppresses routine label review on high-risk labels ['architecture']",
        ),
        (
            "skip_high_risk_block",
            "review_tier: skip # opt-out",
            "labels:\n  # grouped labels\n  - security\n  - 'contract' # wire\n  - docs",
            "review_tier 'skip' suppresses routine label review on high-risk labels ['contract', 'security']",
        ),
        (
            "skip_high_risk_scalar",
            "review_tier: 'skip'",
            "labels: concurrency",
            "review_tier 'skip' suppresses routine label review on high-risk labels ['concurrency']",
        ),
        (
            "skip_empty_labels",
            'review_tier: "skip"',
            "labels: []",
            None,
        ),
        (
            "skip_no_labels",
            'review_tier: "skip"',
            "",
            None,
        ),
    ]

    for name, tier_line, labels_block, expected_warning in cases:
        repo = _init_git_repo(
            tmp_path / f"repo_{name}",
            files={
                ".devtool/epic/demo/demo.md": _MINIMAL_HLD,
                f".devtool/epic/demo/task_01_{name}.md": _render_task_md(
                    task_id=f"task_01_{name}",
                    review_tier_line=tier_line,
                    labels_block=labels_block,
                ),
            },
        )
        hld = repo / ".devtool" / "epic" / "demo" / "demo.md"
        task = repo / ".devtool" / "epic" / "demo" / f"task_01_{name}.md"
        proc = _run_check_task_contract(repo, hld, task)
        assert proc.returncode == 0, f"{name}: {proc.stdout}\n{proc.stderr}"
        if expected_warning is None:
            assert "review_tier 'skip'" not in proc.stderr
        else:
            assert f"task_01_{name}:frontmatter: {expected_warning}" in proc.stderr


def test_lfwh_ar_01_isolated_tmp_path_sentinel_and_behaviour_doc_counting(
    tmp_path: Path,
) -> None:
    """[LFWH-AR-01] [Tier C - Integration] Temporary fixtures stay strictly inside tmp_path and behaviour_doc_paths alters module counting deterministically."""
    import _task_review_policy as policy
    import project_charter

    resolved_tmp = tmp_path.resolve()
    assert Path(os.environ["HOME"]).resolve().is_relative_to(resolved_tmp)
    assert Path(os.environ["REAL_HOME"]).resolve().is_relative_to(resolved_tmp)

    repo_a = _init_git_repo(tmp_path / "repo_a_no_charter")
    repo_b = _init_git_repo(
        tmp_path / "repo_b_with_charter",
        charter={
            "schema_version": 1,
            "tier": "oss",
            "load_bearing_paths": [],
            "behaviour_doc_paths": ["skills/**/*.md", "rules/**/*.md"],
        },
    )

    assert repo_a.resolve().is_relative_to(resolved_tmp)
    assert repo_b.resolve().is_relative_to(resolved_tmp)
    charter_b_file = (repo_b / project_charter.CHARTER_PATH).resolve()
    assert charter_b_file.is_relative_to(resolved_tmp)

    charter_a = project_charter.load_charter(repo_a)
    charter_b = project_charter.load_charter(repo_b)
    assert charter_a is None
    assert charter_b is not None

    candidates = [
        "scripts/x.py",
        "skills/a/SKILL.md",
        "rules/r.md",
        "skills/a/SKILL.vi.md",
        ".devtool/epic/e/e.md",
    ]
    assert policy.count_non_test_production_modules(candidates, charter=charter_a) == [
        "scripts/x.py"
    ]
    assert policy.count_non_test_production_modules(candidates, charter=charter_b) == [
        "scripts/x.py",
        "skills/a/SKILL.md",
        "rules/r.md",
    ]


def test_lfwh_fr_01_check_task_contract_rejects_invalid_and_empty_review_tier(
    tmp_path: Path,
) -> None:
    """[LFWH-FR-01] [Tier C - Integration] check_task_contract.py rejects invalid review_tier values in task frontmatter with exit code 1."""
    import _task_review_policy as policy

    assert policy.validate_review_tier(None) == "standard"
    assert policy.validate_review_tier("full") == "full"
    assert policy.validate_review_tier(' "Standard" ') == "standard"
    assert policy.validate_review_tier("'Skip'") == "skip"

    for bad_raw in (
        "",
        '""',
        "''",
        "   ",
        '"   "',
        '"urgent"',
        "urgent",
        '"#not-comment"',
    ):
        with pytest.raises(ValueError, match="full, standard, skip"):
            policy.validate_review_tier(bad_raw)

    invalid_cases = [
        ("urgent", 'review_tier: "urgent"'),
        ("empty_quotes", 'review_tier: ""'),
        ("empty_single_quotes", "review_tier: ''"),
        ("blank", "review_tier:"),
        ("comment_only", "review_tier: # missing tier"),
        ("hash_quoted", 'review_tier: "#not-comment"'),
    ]

    for suffix, tier_line in invalid_cases:
        stem = f"task_01_{suffix}"
        repo = _init_git_repo(
            tmp_path / f"repo_bad_{suffix}",
            files={
                ".devtool/epic/demo/demo.md": _MINIMAL_HLD,
                f".devtool/epic/demo/{stem}.md": _render_task_md(
                    task_id=stem,
                    review_tier_line=tier_line,
                ),
            },
        )
        hld = repo / ".devtool" / "epic" / "demo" / "demo.md"
        task = repo / ".devtool" / "epic" / "demo" / f"{stem}.md"
        proc = _run_check_task_contract(repo, hld, task)
        assert proc.returncode == 1, f"{suffix}: expected rc=1, got {proc.returncode}"
        assert f"{stem}:frontmatter: review_tier" in proc.stdout, proc.stdout
        assert "full, standard, skip" in proc.stdout, proc.stdout


def test_lfwh_policy_fallback_is_test_and_custom_predicate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fallback test classifier, custom is_test predicates, and direct frontmatter helper branches."""
    import _task_review_policy as policy

    spec = importlib.util.spec_from_file_location(
        "lfwh_check_task_contract", CHECK_TASK_CONTRACT
    )
    assert spec is not None and spec.loader is not None
    check_task_contract = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "lfwh_check_task_contract", check_task_contract)
    spec.loader.exec_module(check_task_contract)

    monkeypatch.setattr(policy, "_REGISTRY_IS_TEST", None)
    paths = [
        "scripts/core.py",
        "tests/test_core.py",
        "scripts/test_helper.py",
        "crates/lib/foo_test.rs",
        "web/app.spec.ts",
        "web/app.test.tsx",
        "",
    ]
    assert policy.count_non_test_production_modules(paths) == ["scripts/core.py"]
    assert policy._fallback_is_test("") is False

    custom_filtered = policy.count_non_test_production_modules(
        ["scripts/core.py", "scripts/generated.py"],
        is_test=lambda p: p.endswith("generated.py"),
    )
    assert custom_filtered == ["scripts/core.py"]

    repo = _init_git_repo(tmp_path / "direct_frontmatter")
    checker = check_task_contract.Checker(repo)
    check_task_contract.check_frontmatter_review_tier(
        checker, "task_no_fm", "# Task without frontmatter\n"
    )
    check_task_contract.check_frontmatter_review_tier(
        checker,
        "task_skip_warn",
        '---\nlabels: ["architecture", "cli"]\nreview_tier: "skip"\n---\n# Body\n',
    )
    check_task_contract.check_frontmatter_review_tier(
        checker,
        "task_skip_block",
        "---\nlabels:\n  # note\n  - security\n  - contract\norder: a01\nreview_tier: skip # ok\n---\n",
    )
    check_task_contract.check_frontmatter_review_tier(
        checker,
        "task_skip_empty",
        '---\nlabels: []\nreview_tier: "skip"\n---\n',
    )
    check_task_contract.check_frontmatter_review_tier(
        checker,
        "task_skip_scalar",
        "---\nlabels: concurrency\nreview_tier: 'skip'\n---\n",
    )
    check_task_contract.check_frontmatter_review_tier(
        checker,
        "task_skip_no_labels",
        '---\nstatus: "todo"\nreview_tier: "skip"\n---\n',
    )
    check_task_contract.check_frontmatter_review_tier(
        checker,
        "task_bad",
        '---\nreview_tier: "urgent"\n---\n',
    )
    assert len(checker.problems) == 1
    assert "task_bad:frontmatter: review_tier 'urgent'" in checker.problems[0]
    assert len(checker.warnings) == 3


def test_check_frontmatter_review_tier_normalizes_crlf_line_endings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """check_frontmatter_review_tier validates review_tier and warns on high-risk skip under CRLF line endings."""
    spec = importlib.util.spec_from_file_location(
        "lfwh_check_task_contract_crlf", CHECK_TASK_CONTRACT
    )
    assert spec is not None and spec.loader is not None
    check_task_contract = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(
        sys.modules, "lfwh_check_task_contract_crlf", check_task_contract
    )
    spec.loader.exec_module(check_task_contract)

    repo = _init_git_repo(tmp_path / "crlf_frontmatter_repo")
    checker = check_task_contract.Checker(repo)

    check_task_contract.check_frontmatter_review_tier(
        checker,
        "task_crlf_bad",
        '---\r\nid: "task_crlf_bad"\r\nreview_tier: "urgent"\r\n---\r\n# Body\r\n',
    )
    check_task_contract.check_frontmatter_review_tier(
        checker,
        "task_crlf_skip",
        '---\r\nid: "task_crlf_skip"\r\nlabels: ["security"]\r\nreview_tier: "skip"\r\n---\r\n# Body\r\n',
    )
    assert len(checker.problems) == 1
    assert "task_crlf_bad:frontmatter: review_tier 'urgent'" in checker.problems[0]
    assert "full, standard, skip" in checker.problems[0]
    assert len(checker.warnings) == 1
    assert "task_crlf_skip:frontmatter: review_tier 'skip'" in checker.warnings[0]

    # End-to-end CLI rejection on a CRLF-encoded task file on disk
    cli_repo = _init_git_repo(
        tmp_path / "crlf_cli_repo",
        files={".devtool/epic/demo/demo.md": _MINIMAL_HLD},
    )
    crlf_task = cli_repo / ".devtool" / "epic" / "demo" / "task_01_crlf.md"
    crlf_content = _render_task_md(
        task_id="task_01_crlf",
        review_tier_line='review_tier: "urgent"',
    ).replace("\n", "\r\n")
    crlf_task.write_bytes(crlf_content.encode("utf-8"))
    hld = cli_repo / ".devtool" / "epic" / "demo" / "demo.md"
    proc = _run_check_task_contract(cli_repo, hld, crlf_task)
    assert proc.returncode == 1
    assert "task_01_crlf:frontmatter: review_tier 'urgent'" in proc.stdout
