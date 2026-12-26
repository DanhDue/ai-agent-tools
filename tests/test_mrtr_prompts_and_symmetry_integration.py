"""Integration and unit tests for Task 04: Two-phase Merged Red-Team prompts,
Position/Risks parser, Round 2 Shared-State Symmetry, and 2-round blocker halt.

Covers BDD Scenarios:
- MRTR-HP-03: Two-phase Merged Red-Team prompts render Phase A before Phase B and persist Position, Strongest-Objection, and Top-3-Risks
- MRTR-EC-03: parse_merged_verdict defaults omitted Position conservatively, tolerates echoed templates and punctuation, and rejects invalid Position tokens
- MRTR-ST-01: Round 2 injects Rule 4 Shared-State Symmetry, halts open Important blockers with MAX_ROUNDS_BLOCKERS_REMAINING, and blocks unforced Round 3
- MRTR-ST-02: Round 2 with zero Critical and zero Important findings converges without Round 3 and record-decision upserts Post-Sweep-SHA
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "dev-implementation" / "resources" / "scripts"
ROOT_SCRIPTS_DIR = REPO_ROOT / "scripts"
RUN_EXTERNAL_REVIEW_SCRIPT = SCRIPTS_DIR / "run_external_review.py"

AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")


def _load_module(name: str, path: Path) -> ModuleType:
    parent = str(path.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) == str(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rer: Any = _load_module("run_external_review", RUN_EXTERNAL_REVIEW_SCRIPT)
fam: Any = _load_module("full_auto_mode", ROOT_SCRIPTS_DIR / "full_auto_mode.py")


def _isolated_env(
    home_dir: Path,
    bin_dir: Path | None = None,
    extra: dict[str, str] | None = None,
) -> dict[str, str]:
    home_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    for var in (*AMBIENT_GIT_VARS, "AGY_PROFILE", "ANTIGRAVITY_PROFILE"):
        env.pop(var, None)
    env["HOME"] = str(home_dir)
    env["REAL_HOME"] = str(home_dir)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["D3NEXUS_KIT"] = str(REPO_ROOT)
    if bin_dir is not None:
        env["PATH"] = str(bin_dir)
    if extra:
        env.update(extra)
    return env


def _git(repo: Path, env: dict[str, str], *args: str) -> str:
    res = subprocess.run(
        ["git", "-C", str(repo), *args],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def _make_tool_bin(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for tool in ("git", "bash", "cat", "sh", "sed", "tr", "wc", "true", "false"):
        found = shutil.which(tool)
        if found is not None and not (bin_dir / tool).exists():
            (bin_dir / tool).symlink_to(found)
    py_link = bin_dir / "python3"
    if not py_link.exists():
        py_link.symlink_to(sys.executable)
    for linter in ("ruff", "mypy"):
        stub = bin_dir / linter
        if not stub.exists():
            stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            stub.chmod(0o755)
    return bin_dir


def _install_stub_cli(bin_dir: Path, name: str, script_body: str) -> Path:
    cli_path = bin_dir / name
    cli_path.write_text(script_body, encoding="utf-8")
    cli_path.chmod(0o755)
    return cli_path


def _commit_all(repo: Path, env: dict[str, str], message: str) -> str:
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-q", "-m", message)
    # A review accepts a result file only when it is at most 5 s older than the last commit. On a busy host the steps
    # between writing the file and this commit take longer.
    report = repo / "build" / "demo.xml"
    if report.exists():
        report.touch()
    return _git(repo, env, "rev-parse", "HEAD")


def _seed_dual_ready_epic(
    tmp_path: Path,
    *,
    epic_slug: str = "demo",
) -> tuple[Path, dict[str, str], Path]:
    """Create a hermetic git repo ready for both --kind principal and --kind code."""
    home_dir = tmp_path / "home"
    bin_dir = _make_tool_bin(tmp_path)
    env = _isolated_env(home_dir, bin_dir=bin_dir)

    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, env, "init", "-q", "-b", "main")
    _git(repo, env, "config", "user.name", "MRTR Test")
    _git(repo, env, "config", "user.email", "mrtr@example.com")

    (repo / ".gitignore").write_text("build/\n", encoding="utf-8")
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "lock.py").write_text(
        "def acquire_lock() -> bool:\n    return True\n",
        encoding="utf-8",
    )
    (repo / "tests").mkdir(parents=True, exist_ok=True)
    (repo / "tests" / "test_demo_integration.py").write_text(
        '"""Integration smoke test."""\n\n'
        "def test_demo_hp_01() -> None:\n"
        '    """[DEMO-HP-01] Acquire lock returns True."""\n'
        "    assert True\n\n"
        "class TestDemoIntegration:\n"
        "    def test_demo_hp_01_integration(self) -> None:\n"
        '        """[DEMO-HP-01] Integration wrapper."""\n'
        "        test_demo_hp_01()\n",
        encoding="utf-8",
    )
    _commit_all(repo, env, "Initial base commit")
    _git(repo, env, "checkout", "-q", "-b", f"epic/{epic_slug}")

    epic_dir = repo / ".devtool" / "epic" / epic_slug
    features_dir = repo / ".devtool" / "features"
    epic_dir.mkdir(parents=True, exist_ok=True)
    features_dir.mkdir(parents=True, exist_ok=True)

    (epic_dir / f"2026-12-16-{epic_slug}-design.md").write_text(
        "# Demo Design Spec\n\n"
        "## Table of Contents\n\n"
        "- [Goal](#goal)\n"
        "- [Acceptance](#acceptance)\n\n"
        "## Goal\n\n"
        "Add retry backoff around lock acquisition.\n\n"
        "## Acceptance\n\n"
        "Lock acquisition succeeds deterministically.\n",
        encoding="utf-8",
    )
    (epic_dir / f"{epic_slug}.md").write_text(
        "# Demo High-Level Design\n\n"
        "## Table of Contents\n\n"
        "- [Meta Data](#meta-data)\n"
        "- [Least-Confident Decisions](#least-confident-decisions)\n"
        "- [Impact Analysis](#impact-analysis)\n"
        "- [Shared Contract Impact](#shared-contract-impact)\n"
        "- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)\n"
        "- [Verification Environment](#verification-environment)\n"
        "- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)\n"
        "- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)\n\n"
        "## Meta Data\n\n"
        f"- **Epic name**: `{epic_slug}`\n"
        "- **Status**: In Progress\n"
        "- **Change kind**: feature\n"
        "- **Design model**: `gemini-4-carbon-high`\n\n"
        "## Least-Confident Decisions\n\n"
        "### LCD-1: Bounded lock backoff default\n\n"
        "- **Assumption**: `acquire_lock` returns without sleeping in single-thread mode.\n"
        "- **If wrong**: `test_demo_hp_01` fails immediately during V2.\n"
        "- **Tasks**: `task_01_lock_backoff.md`\n\n"
        "### LCD-2: Positive retry threshold\n\n"
        "- **Assumption**: `retries > 0` matches caller expectations.\n"
        "- **If wrong**: `test_demo_hp_01` fails immediately during V2.\n"
        "- **Tasks**: `task_01_lock_backoff.md`\n\n"
        "### LCD-3: Zero external dependencies\n\n"
        "- **Assumption**: Standard library Python suffices for `src/lock.py`.\n"
        "- **If wrong**: Import failure surfaces immediately during V2.\n"
        "- **Tasks**: `task_01_lock_backoff.md`\n\n"
        "## Impact Analysis\n\n"
        "| File | Change |\n"
        "| --- | --- |\n"
        "| `src/lock.py` | Update `acquire_lock` |\n\n"
        "## Shared Contract Impact\n\n"
        "None.\n\n"
        "## Integration Test Plan and Boundary Matrix\n\n"
        "Integration test roots: tests\n"
        "Protected paths: .devtool/epic/demo/bdd_scenarios.md\n"
        "Integration results: true -> build/demo.xml\n\n"
        "## Verification Environment\n\n"
        "- **Data Isolation**: tmp_path only.\n"
        "- **Forbidden Live Stores**: None.\n\n"
        "## Comprehensive BDD Scenario Coverage\n\n"
        "Covers `DEMO-HP-01` in [bdd_scenarios.md](bdd_scenarios.md).\n\n"
        "## Kanban Tasks Breakdown\n\n"
        "1. [Task 01](task_01_lock_backoff.md) — Update `acquire_lock` (`DEMO-HP-01`).\n",
        encoding="utf-8",
    )
    (epic_dir / "bdd_scenarios.md").write_text(
        "# BDD Scenarios: Demo\n\n"
        "## Table of Contents\n\n"
        "- [Happy Path](#happy-path)\n\n"
        "## Happy Path\n\n"
        "```gherkin\n"
        "Scenario: [DEMO-HP-01] [Tier C - Integration] Lock acquisition returns True\n"
        "Given a lock module\n"
        "When acquire_lock runs\n"
        "Then it returns True\n"
        "```\n",
        encoding="utf-8",
    )
    task_body = (
        "---\n"
        'id: "task_01_lock_backoff"\n'
        'status: "todo"\n'
        'priority: "high"\n'
        "assignee: null\n"
        f'epic: "{epic_slug}"\n'
        "dueDate: null\n"
        'created: "2026-12-16T10:00:00+07:00"\n'
        'modified: "2026-12-16T10:00:00+07:00"\n'
        "completedAt: null\n"
        'labels: ["lock"]\n'
        'order: "a01"\n'
        'review_tier: "full"\n'
        "---\n\n"
        "# Task 01: Lock Backoff\n\n"
        f"Epic: [{epic_slug}]({epic_slug}.md)\n\n"
        "## Requirement Analysis\n\n"
        "Keep `acquire_lock` deterministic while honoring `LCD-1`, `LCD-2`, and `LCD-3`.\n\n"
        "## Files\n\n"
        "Allowed files:\n"
        "- `src/lock.py`\n"
        "- `tests/test_demo_integration.py`\n\n"
        "Read-only context:\n"
        f"- `.devtool/epic/{epic_slug}/{epic_slug}.md`\n\n"
        "## Impact Analysis & Blast Radius\n\n"
        "- **Target Files & Symbols**:\n"
        "  - `src/lock.py`: `acquire_lock`\n\n"
        "## BDD Scenarios\n\n"
        "Covers: DEMO-HP-01\n\n"
        "```gherkin\n"
        "Scenario: [DEMO-HP-01] [Tier C - Integration] Lock acquisition returns True\n"
        "Given a lock module\n"
        "When acquire_lock runs\n"
        "Then it returns True\n"
        "```\n\n"
        "## Verification\n\n"
        "| ID | Phase | Command | Expect | Needs |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| V1 | RED | `false` | exit 1 | — |\n"
        "| V2 | GREEN | `true` | exit 0 | — |\n"
        "| V3 | TIER-B | `ruff check src/lock.py && mypy src/lock.py` | exit 0 | — |\n"
        "| V4 | TIER-C | `true` | exit 0; results build/demo.xml | — |\n\n"
        "## Stop and Report If\n\n"
        "- A path does not match.\n\n"
        "## Decisions Already Made\n\n"
        "- Keep `acquire_lock` in `src/lock.py` (`LCD-1`, `LCD-2`, `LCD-3`).\n\n"
        "## Definition of Done\n\n"
        "- [x] `acquire_lock` implemented (V2, V3, V4)\n"
    )
    (epic_dir / "task_01_lock_backoff.md").write_text(task_body, encoding="utf-8")
    (features_dir / "task_01_lock_backoff.md").write_text(
        task_body.replace(
            f"]({epic_slug}.md)", f"](../epic/{epic_slug}/{epic_slug}.md)"
        ),
        encoding="utf-8",
    )
    (repo / "src" / "lock.py").write_text(
        "def acquire_lock(retries: int = 1) -> bool:\n    return retries > 0\n",
        encoding="utf-8",
    )
    (repo / "build").mkdir(parents=True, exist_ok=True)
    (repo / "build" / "demo.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<testsuites><testsuite name="demo" tests="1">'
        '<testcase name="test_demo_hp_01" classname="tests.test_demo_integration.TestDemoIntegration"/>'
        "</testsuite></testsuites>\n",
        encoding="utf-8",
    )
    _commit_all(repo, env, "Add ready demo epic")
    return repo, env, bin_dir


def _run_rer_cli(
    repo: Path,
    env: dict[str, str],
    args: list[str],
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RUN_EXTERNAL_REVIEW_SCRIPT), *args],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_mrtr_hp_03_two_phase_prompts_persist_position_objection_and_top3_risks(
    tmp_path: Path,
) -> None:
    """[MRTR-HP-03] [Tier C - Integration] Two-phase Merged Red-Team prompts render Phase A before Phase B and persist Position, Strongest-Objection, and Top-3-Risks."""
    repo, env, bin_dir = _seed_dual_ready_epic(tmp_path)
    prompt_dir = tmp_path / "prompts"
    prompt_dir.mkdir(parents=True, exist_ok=True)
    count_file = tmp_path / "codex_count.txt"

    _install_stub_cli(
        bin_dir,
        "codex",
        "#!/bin/bash\n"
        "set -euo pipefail\n"
        "count=0\n"
        'if [ -f "$STUB_COUNT" ]; then count=$(cat "$STUB_COUNT"); fi\n'
        "count=$((count + 1))\n"
        'echo "$count" > "$STUB_COUNT"\n'
        'cat > "${STUB_PROMPT_DIR}/prompt_${count}.txt"\n'
        'cat << "EOF"\n'
        "Position: concerns\n"
        "Strongest-Objection: Retry lock has no bounded backoff under contention.\n"
        "Top-3-Risks:\n"
        "1. Retry lock contention can starve worker threads under burst load.\n"
        "2. Stale lock recovery lacks monotonic lease expiry checks.\n"
        "Verdict: PASS\n"
        "EOF\n",
    )
    run_env = dict(
        env,
        STUB_COUNT=str(count_file),
        STUB_PROMPT_DIR=str(prompt_dir),
    )

    pr_proc = _run_rer_cli(
        repo,
        run_env,
        [
            "run",
            "--kind",
            "principal",
            "--epic-dir",
            "demo",
            "--base",
            "main",
            "--cli",
            "codex",
        ],
    )
    assert pr_proc.returncode == 0, (
        f"stdout:\n{pr_proc.stdout}\nstderr:\n{pr_proc.stderr}"
    )

    _commit_all(repo, env, "Record principal review round 1")

    code_proc = _run_rer_cli(
        repo,
        run_env,
        [
            "run",
            "--kind",
            "code",
            "--epic-dir",
            "demo",
            "--base",
            "main",
            "--cli",
            "codex",
            "--no-receipt-check",
        ],
    )
    assert code_proc.returncode == 0, (
        f"stdout:\n{code_proc.stdout}\nstderr:\n{code_proc.stderr}"
    )

    phase_a = "## Phase A — Red-Team / Adversarial Critique"
    phase_b = "## Phase B — Contract, Dynamic Probing & Traceability Audit"
    for prompt_idx in (1, 2):
        prompt_text = (prompt_dir / f"prompt_{prompt_idx}.txt").read_text(
            encoding="utf-8"
        )
        assert phase_a in prompt_text
        assert phase_b in prompt_text
        assert prompt_text.index(phase_a) < prompt_text.index(phase_b)
        assert "Position: approve | concerns | oppose" in prompt_text
        assert "Strongest-Objection:" in prompt_text
        assert "Top-3-Risks:" in prompt_text

    for record_name in ("principal_review.md", "review_results.md"):
        record_text = (repo / ".devtool" / "epic" / "demo" / record_name).read_text(
            encoding="utf-8"
        )
        assert "- **Position**: concerns" in record_text
        assert (
            "- **Strongest-Objection**: Retry lock has no bounded backoff under contention."
            in record_text
        )
        risks_heading = "### Red-Team Top-3 Risks"
        table_header = "| # | Severity | Location | Problem | Decision |"
        assert risks_heading in record_text
        assert table_header in record_text
        assert record_text.index(risks_heading) < record_text.index(table_header)
        assert (
            "1. Retry lock contention can starve worker threads under burst load."
            in record_text
        )
        assert (
            "2. Stale lock recovery lacks monotonic lease expiry checks." in record_text
        )
        raw_block = record_text.split("Raw output:", 1)[1]
        assert "Position: concerns" in raw_block
        assert (
            "Strongest-Objection: Retry lock has no bounded backoff under contention."
            in raw_block
        )


def test_mrtr_ec_03_parse_merged_verdict_defaults_tolerances_and_invalid_rejection() -> (
    None
):
    """[MRTR-EC-03] [Tier A - Unit] parse_merged_verdict defaults omitted Position conservatively, tolerates echoed templates and punctuation, and rejects invalid Position tokens."""
    # (1) Legacy "Verdict: PASS" with 0 findings
    out1 = "Verdict: PASS\n"
    parsed1, err1 = rer.parse_merged_verdict(out1, "PASS", [])
    assert err1 == ""
    assert parsed1 == {
        "position": "approve",
        "strongest_objection": "none",
        "top_risks": ["none"],
    }
    cls1 = rer.classify_review_attempt(0, out1, "", [])
    assert cls1.kind == "verdict"

    # (2) Legacy "Verdict: CHANGES REQUIRED" with 1 Important finding and no "Position:" line
    out2 = (
        "Verdict: CHANGES REQUIRED\n"
        "[Important] src/lock.py:12 — missing timeout guard on acquire\n"
    )
    findings2 = [("Important", "src/lock.py:12", "missing timeout guard on acquire")]
    parsed2, err2 = rer.parse_merged_verdict(out2, "CHANGES REQUIRED", findings2)
    assert err2 == ""
    assert parsed2 is not None
    assert parsed2["position"] == "concerns"
    assert parsed2["strongest_objection"] == (
        "src/lock.py:12 — missing timeout guard on acquire"
    )
    assert parsed2["top_risks"] == [
        "Important: src/lock.py:12 — missing timeout guard on acquire"
    ]
    cls2 = rer.classify_review_attempt(0, out2, "", [])
    assert cls2.kind == "verdict"

    # (3) Echoed pipe template + "Concerns.", "no objection", "approve (minor caveats)."
    out3a = (
        "Position: approve | concerns | oppose\n"
        "Position: Concerns.\n"
        "Strongest-Objection: Lock release skips finally block.\n"
        "Top-3-Risks:\n"
        "1. Lock leak on KeyboardInterrupt.\n"
        "Verdict: PASS\n"
    )
    parsed3a, err3a = rer.parse_merged_verdict(out3a, "PASS", [])
    assert err3a == ""
    assert parsed3a is not None
    assert parsed3a["position"] == "concerns"
    assert parsed3a["strongest_objection"] == "Lock release skips finally block."
    assert parsed3a["top_risks"] == ["Lock leak on KeyboardInterrupt."]

    out3b = "Position: no objection\nVerdict: PASS\n"
    parsed3b, err3b = rer.parse_merged_verdict(out3b, "PASS", [])
    assert err3b == ""
    assert parsed3b is not None
    assert parsed3b["position"] == "approve"

    out3c = "Position: approve (minor caveats).\nVerdict: PASS\n"
    parsed3c, err3c = rer.parse_merged_verdict(out3c, "PASS", [])
    assert err3c == ""
    assert parsed3c is not None
    assert parsed3c["position"] == "approve"

    out3d = (
        "```text\n"
        "Position: bogus_inside_fence\n"
        "```\n"
        "**Position**: `no-objection` (editorial nits only)!\n"
        "Verdict: PASS\n"
    )
    parsed3d, err3d = rer.parse_merged_verdict(out3d, "PASS", [])
    assert err3d == ""
    assert parsed3d is not None
    assert parsed3d["position"] == "approve"

    # Explicit "approve" with blocking finding upgrades conservatively to "concerns"
    out3e = (
        "Position: approve\n"
        "Verdict: CHANGES REQUIRED\n"
        "[Critical] src/lock.py:4 — deadlock under nested calls\n"
    )
    parsed3e, err3e = rer.parse_merged_verdict(
        out3e,
        "CHANGES REQUIRED",
        [("Critical", "src/lock.py:4", "deadlock under nested calls")],
    )
    assert err3e == ""
    assert parsed3e is not None
    assert parsed3e["position"] == "concerns"

    # Explicit "approve" with "Strongest-Objection: none" upgraded to "concerns" falls back to highest-severity finding
    out3f = "Position: approve\nStrongest-Objection: none\nVerdict: CHANGES REQUIRED\n"
    parsed3f, err3f = rer.parse_merged_verdict(
        out3f,
        "CHANGES REQUIRED",
        [
            ("Important", "src/lock.py:9", "unbounded wait"),
            ("Critical", "src/lock.py:4", "deadlock under nested calls"),
        ],
    )
    assert err3f == ""
    assert parsed3f is not None
    assert parsed3f["position"] == "concerns"
    assert (
        parsed3f["strongest_objection"] == "src/lock.py:4 — deadlock under nested calls"
    )

    # Trailing dash/semicolon explanation clauses on explicit Position lines
    for raw_output, verdict_val, expected_pos in (
        (
            "Position: concerns — see findings below\nVerdict: CHANGES REQUIRED\n",
            "CHANGES REQUIRED",
            "concerns",
        ),
        (
            "Position: concerns – en-dash detail\nVerdict: PASS\n",
            "PASS",
            "concerns",
        ),
        (
            "Position: concerns - spaced hyphen detail\nVerdict: PASS\n",
            "PASS",
            "concerns",
        ),
        (
            "Position: no-objection; editorial nits\nVerdict: PASS\n",
            "PASS",
            "approve",
        ),
        (
            "Position: `oppose` — critical flaw\nVerdict: CHANGES REQUIRED\n",
            "CHANGES REQUIRED",
            "oppose",
        ),
        (
            "Position: concerns (minor - nits)\nVerdict: PASS\n",
            "PASS",
            "concerns",
        ),
        (
            "Position: concerns (non-blocking; see below).\nVerdict: PASS\n",
            "PASS",
            "concerns",
        ),
        (
            "Position: concerns (see A–B)\nVerdict: PASS\n",
            "PASS",
            "concerns",
        ),
        (
            "Position: concerns (minor - nits) — extra note\nVerdict: PASS\n",
            "PASS",
            "concerns",
        ),
        (
            "Position: concerns — see (a; b) and more\nVerdict: PASS\n",
            "PASS",
            "concerns",
        ),
    ):
        parsed_clause, err_clause = rer.parse_merged_verdict(
            raw_output, verdict_val, []
        )
        assert err_clause == "", f"Failed on {raw_output!r}: {err_clause}"
        assert parsed_clause is not None
        assert parsed_clause["position"] == expected_pos

    # (4) Malformed explicit Position token rejected as unparseable_verdict
    out4 = "Position: maybe\nVerdict: PASS\n"
    parsed4, err4 = rer.parse_merged_verdict(out4, "PASS", [])
    assert parsed4 is None
    assert "invalid Position" in err4
    cls4 = rer.classify_review_attempt(0, out4, "", [])
    assert cls4.kind == "unparseable_verdict"
    assert "invalid Position" in cls4.reason

    out4_clause = "Position: maybe — unsure\nVerdict: PASS\n"
    parsed4_clause, err4_clause = rer.parse_merged_verdict(out4_clause, "PASS", [])
    assert parsed4_clause is None
    assert "invalid Position" in err4_clause
    cls4_clause = rer.classify_review_attempt(0, out4_clause, "", [])
    assert cls4_clause.kind == "unparseable_verdict"

    # Module docstring reflects active review-report and ADR 0002 retirement contract
    assert (
        rer.__doc__ is not None
        and "review-report" in rer.__doc__
        and "ADR 0002" in rer.__doc__
    )

    # Extra branch coverage: missing verdict with no Position, template echoes in objection/risks, >3 risks cap
    parsed_missing, err_missing = rer.parse_merged_verdict("No verdict here", None, [])
    assert parsed_missing is None
    assert "missing Verdict" in err_missing

    out_many_risks = (
        "Position: oppose\n"
        'Strongest-Objection: <one concise sentence, or "none" when Position is approve>\n'
        "Top-3-Risks:\n"
        '1. <highest-risk assumption, edge case, or defect — or "none">\n\n'
        "Strongest-Objection: Lock upgrade path can deadlock under concurrent reloads.\n"
        "Top-3-Risks:\n"
        "1. Deadlock on lock upgrade.\n"
        "2. Orphan temp files after crash.\n"
        "3. Missing retry jitter.\n"
        "4. Fourth risk should be trimmed.\n"
        "Verdict: PASS\n"
    )
    parsed_many, err_many = rer.parse_merged_verdict(out_many_risks, "PASS", [])
    assert err_many == ""
    assert parsed_many == {
        "position": "oppose",
        "strongest_objection": "Lock upgrade path can deadlock under concurrent reloads.",
        "top_risks": [
            "Deadlock on lock upgrade.",
            "Orphan temp files after crash.",
            "Missing retry jitter.",
        ],
    }

    # Inline Top-3-Risks: none and oppose with omitted objection/risks fallback
    parsed_inline, err_inline = rer.parse_merged_verdict(
        "Position: approve\nStrongest-Objection: N/A\nTop-3-Risks: none\nVerdict: PASS\n",
        "PASS",
        [],
    )
    assert err_inline == ""
    assert parsed_inline == {
        "position": "approve",
        "strongest_objection": "none",
        "top_risks": ["none"],
    }

    parsed_oppose_empty, err_oppose_empty = rer.parse_merged_verdict(
        "Position: oppose\nVerdict: PASS\n",
        "PASS",
        [],
    )
    assert err_oppose_empty == ""
    assert parsed_oppose_empty == {
        "position": "oppose",
        "strongest_objection": "none",
        "top_risks": ["none"],
    }

    # render_round formats ### Red-Team Top-3 Risks above the table and caps at 3
    rendered = rer.render_round(
        1,
        {
            "Status": "completed",
            "Verdict": "PASS",
            "Position": "concerns",
            "Strongest-Objection": "Single risk.",
        },
        [],
        "Position: concerns\nStrongest-Objection: Single risk.\nVerdict: PASS\n",
        top_risks=["First risk", "Second risk", "Third risk", "Trimmed fourth"],
    )
    assert (
        "### Red-Team Top-3 Risks\n\n1. First risk\n2. Second risk\n3. Third risk\n\n|"
        in rendered
    )
    assert "Trimmed fourth" not in rendered


def test_mrtr_st_01_round2_symmetry_rule_blocker_halt_and_round3_block(
    tmp_path: Path,
) -> None:
    """[MRTR-ST-01] [Tier C - Integration] Round 2 injects Rule 4 Shared-State Symmetry, halts open Important blockers with MAX_ROUNDS_BLOCKERS_REMAINING, and blocks unforced Round 3."""
    repo, env, bin_dir = _seed_dual_ready_epic(tmp_path)
    sha1 = _git(repo, env, "rev-parse", "HEAD")

    # Seed Round 1 with 1 Important finding fixed in commit SHA_2.
    (repo / "src" / "lock.py").write_text(
        "def acquire_lock(retries: int = 2) -> bool:\n    return retries > 0\n",
        encoding="utf-8",
    )
    sha2 = _commit_all(repo, env, "Fix round 1 important finding")

    review_results = repo / ".devtool" / "epic" / "demo" / "review_results.md"
    review_results.write_text(
        "# Cross-Model Review: demo\n\n"
        "## Round 1\n\n"
        f"- **SHA**: {sha1}\n"
        "- **Base**: main\n"
        "- **CLI**: claude\n"
        "- **Model**: opus\n"
        "- **Thinking**: high\n"
        "- **Status**: completed\n"
        "- **Verdict**: CHANGES REQUIRED\n"
        "- **Position**: concerns\n"
        "- **Strongest-Objection**: Lock retry count is hardcoded.\n\n"
        "### Red-Team Top-3 Risks\n\n"
        "1. Lock retry count is hardcoded.\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|----------|----------|---------|----------|\n"
        f"| 1 | Important | src/lock.py:1 | Hardcoded retries | fixed in {sha2[:7]} |\n\n"
        "Raw output:\n\n```text\nPosition: concerns\nVerdict: CHANGES REQUIRED\n```\n",
        encoding="utf-8",
    )
    _commit_all(repo, env, "Record round 1 decision")

    prompt_file = tmp_path / "round2_prompt.txt"
    count_file = tmp_path / "round2_count.txt"
    _install_stub_cli(
        bin_dir,
        "codex",
        "#!/bin/bash\n"
        "set -euo pipefail\n"
        "count=0\n"
        'if [ -f "$STUB_COUNT" ]; then count=$(cat "$STUB_COUNT"); fi\n'
        "count=$((count + 1))\n"
        'echo "$count" > "$STUB_COUNT"\n'
        'cat > "$STUB_PROMPT"\n'
        'cat << "EOF"\n'
        "Position: concerns\n"
        "Strongest-Objection: Sibling reader in src/state.py still assumes retries=1.\n"
        "Top-3-Risks:\n"
        "1. Sibling reader drift on shared lock retry constant.\n"
        "Verdict: CHANGES REQUIRED\n"
        "[Important] src/state.py:4 — Sibling reader assumes retries=1. Proposed: import DEFAULT_RETRIES.\n"
        "EOF\n",
    )
    run_env = dict(
        env,
        STUB_COUNT=str(count_file),
        STUB_PROMPT=str(prompt_file),
    )

    r2_proc = _run_rer_cli(
        repo,
        run_env,
        [
            "run",
            "--epic-dir",
            "demo",
            "--base",
            "main",
            "--cli",
            "codex",
            "--no-receipt-check",
        ],
    )
    assert r2_proc.returncode == 1, (
        f"stdout:\n{r2_proc.stdout}\nstderr:\n{r2_proc.stderr}"
    )

    prompt2 = prompt_file.read_text(encoding="utf-8")
    assert "4. **Shared-State & Sibling-Reader/Writer Symmetry Rule**:" in prompt2
    assert "5. Do not re-raise a finding marked `dismissed:` or `deferred:`" in prompt2

    triage_proc = _run_rer_cli(repo, run_env, ["triage", "--epic-dir", "demo"])
    assert triage_proc.returncode == 0, triage_proc.stderr
    assert (
        "- **Action**: CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"
        in triage_proc.stdout
    )
    assert "- **Round**: 2 / 2" in triage_proc.stdout
    assert "- **Position**: concerns" in triage_proc.stdout
    assert "- **Oppose-Hard-Halt**: no" in triage_proc.stdout

    # Commit Round 2 record so working tree is clean, then attempt unforced Round 3.
    _commit_all(repo, env, "Record round 2")
    r3_proc = _run_rer_cli(
        repo,
        run_env,
        [
            "run",
            "--epic-dir",
            "demo",
            "--base",
            "main",
            "--cli",
            "codex",
            "--no-receipt-check",
        ],
    )
    assert r3_proc.returncode == 2
    assert "Max review rounds (2) reached" in r3_proc.stderr
    assert count_file.read_text(encoding="utf-8").strip() == "1"


def test_mrtr_st_02_round2_zero_blockers_converges_and_upserts_post_sweep_sha(
    tmp_path: Path,
) -> None:
    """[MRTR-ST-02] [Tier C - Integration] Round 2 with zero Critical and zero Important findings converges without Round 3 and record-decision upserts Post-Sweep-SHA."""
    repo, env, _bin_dir = _seed_dual_ready_epic(tmp_path)
    sha_r2 = _git(repo, env, "rev-parse", "HEAD")

    review_results = repo / ".devtool" / "epic" / "demo" / "review_results.md"
    review_results.write_text(
        "# Cross-Model Review: demo\n\n"
        "## Round 1\n\n"
        "- **SHA**: 1111111\n"
        "- **Base**: main\n"
        "- **CLI**: claude\n"
        "- **Model**: opus\n"
        "- **Thinking**: high\n"
        "- **Status**: completed\n"
        "- **Verdict**: CHANGES REQUIRED\n"
        "- **Position**: concerns\n"
        "- **Strongest-Objection**: Missing retry limit.\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|----------|----------|---------|----------|\n"
        "| 1 | Important | src/lock.py:1 | Missing retry limit | fixed in 2222222 |\n\n"
        "Raw output:\n\n```text\nPosition: concerns\nVerdict: CHANGES REQUIRED\n```\n\n"
        "## Round 2\n\n"
        f"- **SHA**: {sha_r2}\n"
        "- **Base**: main\n"
        "- **CLI**: codex\n"
        "- **Model**: gpt-6.1-sol\n"
        "- **Thinking**: high\n"
        "- **Status**: completed\n"
        "- **Verdict**: PASS\n"
        "- **Position**: oppose\n"
        "- **Strongest-Objection**: Architecture uses polling instead of kqueue.\n\n"
        "### Red-Team Top-3 Risks\n\n"
        "1. Polling loop adds idle wakeups on battery devices.\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|----------|----------|---------|----------|\n"
        "| 1 | Minor | src/lock.py:2 | Rename retries parameter for clarity. Proposed: use max_retries. |  |\n\n"
        "Raw output:\n\n```text\nPosition: oppose\nStrongest-Objection: Architecture uses polling instead of kqueue.\nVerdict: PASS\n```\n",
        encoding="utf-8",
    )
    _commit_all(repo, env, "Record round 2 minor sweep")

    triage_proc = _run_rer_cli(repo, env, ["triage", "--epic-dir", "demo"])
    assert triage_proc.returncode == 0, triage_proc.stderr
    assert "- **Action**: AUTO_PASS_FINAL_MINOR_SWEEP" in triage_proc.stdout
    assert "- **Round**: 2 / 2" in triage_proc.stdout
    assert "- **Position**: oppose" in triage_proc.stdout
    assert (
        "- **Strongest-Objection**: Architecture uses polling instead of kqueue."
        in triage_proc.stdout
    )
    assert "- **Oppose-Hard-Halt**: no" in triage_proc.stdout

    # Create a minor fix commit and record-decision with --require-epic-head.
    (repo / "src" / "lock.py").write_text(
        "def acquire_lock(max_retries: int = 1) -> bool:\n    return max_retries > 0\n",
        encoding="utf-8",
    )
    minor_fix_sha = _commit_all(repo, env, "Apply round 2 minor rename")

    dec_proc = _run_rer_cli(
        repo,
        env,
        [
            "record-decision",
            "--epic-dir",
            "demo",
            "--round",
            "2",
            "--finding",
            "1",
            "--decision",
            "fixed in HEAD",
            "--require-epic-head",
        ],
    )
    assert dec_proc.returncode == 0, (
        f"stdout:\n{dec_proc.stdout}\nstderr:\n{dec_proc.stderr}"
    )

    updated_md = review_results.read_text(encoding="utf-8")
    rounds = dict(rer.rounds_in(updated_md))
    r2_meta = rer.round_meta(rounds[2])
    assert r2_meta.get("Post-Sweep-SHA") == minor_fix_sha
    assert f"fixed in {minor_fix_sha[:7]}" in "\n".join(rounds[2])

    # Second record-decision updates Post-Sweep-SHA in place without duplicating metadata.
    (repo / "src" / "lock.py").write_text(
        "def acquire_lock(max_retries: int = 2) -> bool:\n    return max_retries > 0\n",
        encoding="utf-8",
    )
    minor_fix_sha_2 = _commit_all(repo, env, "Follow-up minor adjustment")
    dec_proc_2 = _run_rer_cli(
        repo,
        env,
        [
            "record-decision",
            "--epic-dir",
            "demo",
            "--round",
            "2",
            "--finding",
            "1",
            "--decision",
            "fixed in HEAD",
            "--require-epic-head",
        ],
    )
    assert dec_proc_2.returncode == 0, dec_proc_2.stderr
    updated_md_2 = review_results.read_text(encoding="utf-8")
    rounds_2 = dict(rer.rounds_in(updated_md_2))
    r2_lines_2 = rounds_2[2]
    assert rer.round_meta(r2_lines_2).get("Post-Sweep-SHA") == minor_fix_sha_2
    assert sum(1 for ln in r2_lines_2 if ln.startswith("- **Post-Sweep-SHA**:")) == 1

    # Verify critic_review.evaluate_review_record accepts Post-Sweep-SHA as current (no review-missing).
    base_sha = _git(repo, env, "rev-parse", "main")
    summary_line, reason_codes, _details = rer.critic_review.evaluate_review_record(
        repo, "demo", base_sha
    )
    assert "(current)" in summary_line
    assert "review-missing" not in reason_codes

    # Verify --kind principal does NOT upsert Post-Sweep-SHA.
    pr_results = repo / ".devtool" / "epic" / "demo" / "principal_review.md"
    pr_results.write_text(
        "# Principal Review: demo\n\n"
        "## Round 1\n\n"
        f"- **SHA**: {sha_r2}\n"
        "- **Base**: main\n"
        "- **CLI**: codex\n"
        "- **Model**: gpt-6.1-sol\n"
        "- **Thinking**: high\n"
        "- **Kind**: principal\n"
        "- **Status**: completed\n"
        "- **Verdict**: PASS\n"
        "- **Position**: concerns\n"
        "- **Strongest-Objection**: Minor doc nit.\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|----------|----------|---------|----------|\n"
        "| 1 | Minor | demo.md:5 | Minor wording nit |  |\n\n"
        "Raw output:\n\n```text\nPosition: concerns\nVerdict: PASS\n```\n",
        encoding="utf-8",
    )
    pr_dec = _run_rer_cli(
        repo,
        env,
        [
            "record-decision",
            "--kind",
            "principal",
            "--epic-dir",
            "demo",
            "--round",
            "1",
            "--finding",
            "1",
            "--decision",
            f"fixed in {minor_fix_sha_2[:7]}",
        ],
    )
    assert pr_dec.returncode == 0, pr_dec.stderr
    assert "Post-Sweep-SHA" not in pr_results.read_text(encoding="utf-8")


def test_mrtr_armed_full_auto_oppose_critical_halts_in_triage(
    tmp_path: Path,
) -> None:
    """Armed Full Auto + Position oppose + >=1 Critical triggers REVIEW_OPPOSE_CRITICAL in auto_triage_section."""
    repo, env, _bin_dir = _seed_dual_ready_epic(tmp_path)
    fam.arm_full_auto(repo, epics=["demo"], base_branch="main", ttl_hours=1.0)
    sha = _git(repo, env, "rev-parse", "HEAD")

    review_results = repo / ".devtool" / "epic" / "demo" / "review_results.md"
    review_results.write_text(
        "# Cross-Model Review: demo\n\n"
        "## Round 1\n\n"
        f"- **SHA**: {sha}\n"
        "- **Base**: main\n"
        "- **CLI**: codex\n"
        "- **Model**: gpt-6.1-sol\n"
        "- **Thinking**: high\n"
        "- **Status**: completed\n"
        "- **Verdict**: CHANGES REQUIRED\n"
        "- **Position**: oppose\n"
        "- **Strongest-Objection**: Unauthenticated write endpoint corrupts tenant ledger.\n\n"
        "| # | Severity | Location | Problem | Decision |\n"
        "|---|----------|----------|---------|----------|\n"
        "| 1 | Critical | src/lock.py:1 | Unauthenticated write path |  |\n\n"
        "Raw output:\n\n```text\nPosition: oppose\nVerdict: CHANGES REQUIRED\n```\n",
        encoding="utf-8",
    )

    triage_proc = _run_rer_cli(repo, env, ["triage", "--epic-dir", "demo"])
    assert triage_proc.returncode == 0, triage_proc.stderr
    assert (
        "- **Action**: CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)"
        in triage_proc.stdout
    )
    assert "- **Position**: oppose" in triage_proc.stdout
    assert "- **Oppose-Hard-Halt**: yes" in triage_proc.stdout

    # Precedence: SHARED_CONTRACT_CONFLICT still outranks REVIEW_OPPOSE_CRITICAL even when armed.
    contract_rows = [
        [
            "1",
            "Critical",
            "shared-contracts/api_contract.md:5",
            "Breaking schema drift",
            "",
        ]
    ]
    contract_round = (
        1,
        [
            "- **Status**: completed",
            "- **Verdict**: CHANGES REQUIRED",
            "- **Position**: oppose",
            "- **Strongest-Objection**: Breaking wire contract.",
            "| 1 | Critical | shared-contracts/api_contract.md:5 | Breaking schema drift |  |",
        ],
    )
    gate_lines = rer.auto_triage_section(
        1,
        [contract_round],
        contract_rows,
        max_rounds=2,
        kind="code",
        epic_dir="demo",
        root=repo,
    )
    gate_text = "\n".join(gate_lines)
    assert "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)" in gate_text
    assert "- **Oppose-Hard-Halt**: yes" in gate_text

    # Disarmed Full Auto with oppose + Critical stays AUTO_FIX_ELIGIBLE on Round 1 (still reports Oppose-Hard-Halt: yes).
    fam.disarm_full_auto(repo, reason="manual_off")
    triage_disarmed = _run_rer_cli(repo, env, ["triage", "--epic-dir", "demo"])
    assert triage_disarmed.returncode == 0, triage_disarmed.stderr
    assert "- **Action**: AUTO_FIX_ELIGIBLE" in triage_disarmed.stdout
    assert "- **Oppose-Hard-Halt**: yes" in triage_disarmed.stdout


class TestMrtrPromptsAndSymmetryIntegration:
    """Integration class wrapper for Task 04 BDD scenarios (MRTR-HP-03, MRTR-EC-03, MRTR-ST-01, MRTR-ST-02)."""

    def test_mrtr_hp_03_integration(self, tmp_path: Path) -> None:
        """[MRTR-HP-03] Two-phase prompts and persisted Red-Team metadata."""
        test_mrtr_hp_03_two_phase_prompts_persist_position_objection_and_top3_risks(
            tmp_path
        )

    def test_mrtr_ec_03_integration(self) -> None:
        """[MRTR-EC-03] parse_merged_verdict defaults, tolerances, and invalid rejection."""
        test_mrtr_ec_03_parse_merged_verdict_defaults_tolerances_and_invalid_rejection()

    def test_mrtr_st_01_integration(self, tmp_path: Path) -> None:
        """[MRTR-ST-01] Round 2 Rule 4 symmetry, blocker halt, and unforced Round 3 block."""
        test_mrtr_st_01_round2_symmetry_rule_blocker_halt_and_round3_block(tmp_path)

    def test_mrtr_st_02_integration(self, tmp_path: Path) -> None:
        """[MRTR-ST-02] Round 2 zero-blocker convergence and Post-Sweep-SHA upsert."""
        test_mrtr_st_02_round2_zero_blockers_converges_and_upserts_post_sweep_sha(
            tmp_path
        )

    def test_mrtr_armed_oppose_critical_integration(self, tmp_path: Path) -> None:
        """Armed Full Auto oppose + Critical emits REVIEW_OPPOSE_CRITICAL."""
        test_mrtr_armed_full_auto_oppose_critical_halts_in_triage(tmp_path)
