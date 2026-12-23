#!/usr/bin/env python3
"""Tests for check_epic_readiness.py (Task 1: Readiness Check Core).

Run:
    python3 -m unittest skills/dev-implementation/resources/scripts/test_check_epic_readiness.py -k ReadinessCoreTest
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))
SCRIPT_PATH = SCRIPTS_DIR / "check_epic_readiness.py"

# Try importing the module under test
try:
    import check_epic_readiness
except ImportError:
    check_epic_readiness = None  # type: ignore[assignment]


def git_cmd(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=True,
    )


def build_ready_epic(root: Path) -> None:
    """Writes the PRV-HP-01 epic demo_epic (slug demo-epic, 2 tasks) into root.

    Commits nothing related to the epic; stages its English docs so R1 link targets are tracked.
    """
    # Ensure baseline repo tracked files exist and are committed
    tracked = subprocess.run(
        ["git", "-C", str(root), "ls-files", "tool.py"],
        check=False,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if not tracked:
        (root / "tool.py").write_text("def run():\n    pass\n", encoding="utf-8")
        (root / "README.md").write_text("# Demo\n", encoding="utf-8")
        (root / "scripts").mkdir(parents=True, exist_ok=True)
        (root / "scripts" / "verify.sh").write_text(
            "#!/bin/sh\nexit 0\n", encoding="utf-8"
        )
        (root / ".gitignore").write_text("build/\n", encoding="utf-8")
        (root / "tests").mkdir(parents=True, exist_ok=True)
        gitkeep = root / "tests" / ".gitkeep"
        if not gitkeep.exists():
            gitkeep.write_text("", encoding="utf-8")
        git_cmd(
            root,
            "add",
            "tool.py",
            "README.md",
            "scripts/verify.sh",
            ".gitignore",
            "tests/.gitkeep",
        )
        git_cmd(root, "commit", "-m", "initial commit", "-q")
    else:
        tracked_tests = subprocess.run(
            ["git", "-C", str(root), "ls-files", "tests"],
            check=False,
            capture_output=True,
            text=True,
        ).stdout.strip()
        if not tracked_tests:
            (root / "tests").mkdir(parents=True, exist_ok=True)
            gitkeep = root / "tests" / ".gitkeep"
            if not gitkeep.exists():
                gitkeep.write_text("", encoding="utf-8")
            git_cmd(root, "add", "tests/.gitkeep")
            git_cmd(
                root,
                "commit",
                "-m",
                "seed tests root",
                "-q",
                "--",
                "tests/.gitkeep",
            )

    epic_dir = root / ".devtool" / "epic" / "demo_epic"
    features_dir = root / ".devtool" / "features"
    epic_dir.mkdir(parents=True, exist_ok=True)
    features_dir.mkdir(parents=True, exist_ok=True)

    # 1. Spec pair
    spec_en = """# Demo Epic Design

## Table of Contents

- [Meta Data](#meta-data)
- [Overview](#overview)

## Meta Data

- **Status**: Approved (Gate 1)

## Overview

Approved spec overview text.
"""
    spec_vi = """# Demo Epic Design

## Table of Contents

- [Meta Data](#meta-data)
- [Overview](#overview)

## Meta Data

- **Status**: Approved (Gate 1)

## Overview

Nội dung tổng quan thiết kế đã được phê duyệt.
"""
    (epic_dir / "2026-10-22-demo-epic-design.en.md").write_text(
        spec_en, encoding="utf-8"
    )
    (epic_dir / "2026-10-22-demo-epic-design.vi.md").write_text(
        spec_vi, encoding="utf-8"
    )

    # 2. HLD pair
    hld_en = """# Demo Epic High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Least-Confident Decisions](#least-confident-decisions)
- [Integration Test Plan](#integration-test-plan)
- [Verification Environment](#verification-environment)
- [Observations Addressed](#observations-addressed)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)

## Meta Data

- **Epic name**: demo_epic
- **Status**: Planned
- **Change kind**: feature
- **Design model**: claude-opus-5-5

## Least-Confident Decisions

### LCD-1: First fixture decision

- **Assumption**: The fixture holds for decision 1.
- **If wrong**: The fixture needs a redesign for decision 1.
- **Tasks**: none — fixture

### LCD-2: Second fixture decision

- **Assumption**: The fixture holds for decision 2.
- **If wrong**: The fixture needs a redesign for decision 2.
- **Tasks**: none — fixture

### LCD-3: Third fixture decision

- **Assumption**: The fixture holds for decision 3.
- **If wrong**: The fixture needs a redesign for decision 3.
- **Tasks**: none — fixture

## Integration Test Plan

Protected paths: scripts/verify.sh

Integration test roots: tests/

Integration results: python3 tool.py int -> build/test-results/int.xml

## Verification Environment

Tests run in temporary directories.

## Observations Addressed

None.

## Kanban Tasks Breakdown

1. [Task 1](task_1.md)
2. [Task 2](task_2.md)
"""
    hld_vi = """# Demo Epic High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Integration Test Plan](#integration-test-plan)
- [Verification Environment](#verification-environment)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)

## Meta Data

- **Epic name**: demo_epic
- **Status**: Planned

## Integration Test Plan

Protected paths: scripts/verify.sh

Integration test roots: tests/

Integration results: python3 tool.py int -> build/test-results/int.xml

## Verification Environment

Các bài kiểm tra chạy trong thư mục tạm.

## Kanban Tasks Breakdown

1. [Task 1](task_1.md)
2. [Task 2](task_2.md)
"""
    (epic_dir / "demo_epic.en.md").write_text(hld_en, encoding="utf-8")
    (epic_dir / "demo_epic.vi.md").write_text(hld_vi, encoding="utf-8")

    # 3. BDD Scenarios pair
    bdd_en = """# Demo Epic BDD Scenarios

## Table of Contents

- [Coverage Matrix](#coverage-matrix)
- [Scenarios](#scenarios)

## Coverage Matrix

| Scenario ID | Dimension | Target Component | Description |
|---|---|---|---|
| `[DEMO-HP-01]` | Happy Path | `tool.py` | Unit scenario description |
| `[DEMO-HP-02]` | Happy Path | `tool.py` | Integration scenario description |

## Scenarios

### DEMO-HP-01: Unit scenario description

```gherkin
Scenario: [DEMO-HP-01] [Tier A - Unit] Unit scenario description
  Given something
  When something happens
  Then it passes
```

### DEMO-HP-02: Integration scenario description

```gherkin
Scenario: [DEMO-HP-02] [Tier C - Integration] Integration scenario description
  Given something
  When integration happens
  Then it passes
```
"""
    bdd_vi = """# Demo Epic BDD Scenarios

## Table of Contents

- [Coverage Matrix](#coverage-matrix)
- [Scenarios](#scenarios)

## Coverage Matrix

| Scenario ID | Dimension | Target Component | Description |
|---|---|---|---|
| `[DEMO-HP-01]` | Happy Path | `tool.py` | Unit scenario description |
| `[DEMO-HP-02]` | Happy Path | `tool.py` | Integration scenario description |

## Scenarios

### DEMO-HP-01: Unit scenario description

```gherkin
Scenario: [DEMO-HP-01] [Tier A - Unit] Unit scenario description
  Given something
  When something happens
  Then it passes
```

### DEMO-HP-02: Integration scenario description

```gherkin
Scenario: [DEMO-HP-02] [Tier C - Integration] Integration scenario description
  Given something
  When integration happens
  Then it passes
```
"""
    (epic_dir / "bdd_scenarios.en.md").write_text(bdd_en, encoding="utf-8")
    (epic_dir / "bdd_scenarios.vi.md").write_text(bdd_vi, encoding="utf-8")

    # 4. Tasks
    task_1_epic = """---
id: "task_1"
status: "todo"
priority: "high"
assignee: null
epic: "demo-epic"
dueDate: null
created: "2026-10-22T09:10:00Z"
modified: "2026-10-22T09:10:00Z"
completedAt: null
labels: ["demo"]
order: "a1"
---

# Task 1: First Task

Epic: [demo_epic](demo_epic.en.md)

Covers: DEMO-HP-01

## Requirement Analysis

Requirement text for task 1.

## Files

Allowed files:
- `tool.py`

Read-only context:
- `README.md` — context note

## Design Rationale

Design rationale for task 1.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `tool.py`: `run`

### BDD SCENARIOS

Covers: DEMO-HP-01

```gherkin
Scenario: [DEMO-HP-01] [Tier A - Unit] Unit scenario description
  Given something
  When something happens
  Then it passes
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 tool.py red` | exit 1 | — |
| V2 | GREEN | `python3 tool.py green` | exit 0 | — |
| V3 | TIER-B | `ruff check tool.py` | exit 0 | — |
| V4 | TIER-B | `mypy tool.py` | exit 0 | — |
| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/test-results/int.xml | — |

## Stop and Report If

- A command fails unexpectedly.

## Decisions Already Made

- Real grounded decision for tool.py.

## Definition of Done

- [ ] All checks pass (V2, V3, V4, V5).
"""

    task_2_epic = """---
id: "task_2"
status: "todo"
priority: "high"
assignee: null
epic: "demo-epic"
dueDate: null
created: "2026-10-22T09:10:00Z"
modified: "2026-10-22T09:10:00Z"
completedAt: null
labels: ["demo"]
order: "a2"
---

# Task 2: Second Task

Epic: [demo_epic](demo_epic.en.md)

Covers: DEMO-HP-02

## Requirement Analysis

Requirement text for task 2.

## Files

Allowed files:
- `tool.py`

Read-only context:
- `README.md` — context note

## Design Rationale

Design rationale for task 2.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `tool.py`: `run`

### BDD SCENARIOS

Covers: DEMO-HP-02

```gherkin
Scenario: [DEMO-HP-02] [Tier C - Integration] Integration scenario description
  Given something
  When integration happens
  Then it passes
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 tool.py red2` | exit 1 | — |
| V2 | GREEN | `python3 tool.py green2` | exit 0 | — |
| V3 | TIER-B | `ruff check tool.py` | exit 0 | — |
| V4 | TIER-B | `mypy tool.py` | exit 0 | — |
| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/test-results/int.xml | — |

## Stop and Report If

- A command fails unexpectedly.

## Decisions Already Made

- Real grounded decision for tool.py.

## Definition of Done

- [ ] All checks pass (V2, V3, V4, V5).

## Dependencies & Blockers

- Blocked by [Task 1](task_1.md)
"""

    (epic_dir / "task_1.md").write_text(task_1_epic, encoding="utf-8")
    (epic_dir / "task_2.md").write_text(task_2_epic, encoding="utf-8")

    # 5. Mirrors in .devtool/features/
    task_1_feature = task_1_epic.replace(
        "](demo_epic.en.md)", "](../epic/demo_epic/demo_epic.en.md)"
    )
    task_2_feature = task_2_epic.replace(
        "](demo_epic.en.md)", "](../epic/demo_epic/demo_epic.en.md)"
    )
    (features_dir / "task_1.md").write_text(task_1_feature, encoding="utf-8")
    (features_dir / "task_2.md").write_text(task_2_feature, encoding="utf-8")

    # 6. R1 passes --check-tracked-links, so the English docs the epic links to must be staged
    git_cmd(
        root,
        "add",
        ".devtool/epic/demo_epic/2026-10-22-demo-epic-design.en.md",
        ".devtool/epic/demo_epic/demo_epic.en.md",
        ".devtool/epic/demo_epic/bdd_scenarios.en.md",
        ".devtool/epic/demo_epic/task_1.md",
        ".devtool/epic/demo_epic/task_2.md",
    )


class ReadinessCoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name).resolve()

        git_cmd(self.root, "init", "-q")
        git_cmd(self.root, "config", "user.email", "tester@example.com")
        git_cmd(self.root, "config", "user.name", "Tester")

        build_ready_epic(self.root)

    def run_check(self, *args: str, cwd: Path | None = None) -> tuple[int, str, str]:
        run_cwd = cwd or self.root
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), *args],
            check=False,
            cwd=run_cwd,
            capture_output=True,
            text=True,
        )
        return proc.returncode, proc.stdout, proc.stderr

    def test_prv_hp_01_ready_fixture_epic_passes_every_check(self) -> None:
        """PRV-HP-01: A ready fixture epic passes every check."""
        code, stdout, stderr = self.run_check("demo_epic")
        self.assertEqual(
            code, 0, f"Expected 0, got {code}.\nStdout:\n{stdout}\nStderr:\n{stderr}"
        )
        lines = [line.strip() for line in stdout.splitlines() if line.strip()]
        self.assertTrue(lines, "No output received")
        self.assertEqual(lines[0], "Epic: demo_epic (demo-epic), 2 tasks")

        expected_checks = [
            "R1 PASS",
            "R2 PASS",
            "R3 PASS",
            "R4 PASS",
            "R5 PASS",
            "R6 PASS",
            "R7 PASS",
            "R8 SKIP",
        ]
        for expected in expected_checks:
            self.assertIn(expected, stdout)

        self.assertEqual(lines[-1], "Result: 0 FAIL, 0 WARN — PASS")

    def test_prv_ec_02_tier_drift_fails_r3_and_tier_b_tag_fails_r4(self) -> None:
        """PRV-EC-02: Tier drift fails R3 and a Tier B tag fails R4."""
        bdd_path = self.root / ".devtool" / "epic" / "demo_epic" / "bdd_scenarios.en.md"
        bdd_text = bdd_path.read_text(encoding="utf-8")
        # Change tag in bdd_scenarios.en.md to [Tier B - Unit]
        bdd_text = bdd_text.replace(
            "Scenario: [DEMO-HP-01] [Tier A - Unit]",
            "Scenario: [DEMO-HP-01] [Tier B - Unit]",
        )
        bdd_path.write_text(bdd_text, encoding="utf-8")

        code, stdout, _stderr = self.run_check("demo_epic")
        self.assertEqual(code, 1, f"Expected 1, got {code}.\nStdout:\n{stdout}")

        # Check for R3 FAIL line mentioning task_1 and DEMO-HP-01
        r3_fails = [line for line in stdout.splitlines() if line.startswith("R3 FAIL")]
        self.assertTrue(r3_fails, f"Expected R3 FAIL line in stdout:\n{stdout}")
        self.assertTrue(
            any("task_1" in line and "DEMO-HP-01" in line for line in r3_fails),
            f"Expected R3 FAIL line containing task_1 and DEMO-HP-01, got:\n{stdout}",
        )

        # Check for R4 FAIL line mentioning DEMO-HP-01 and Tier B - Unit
        r4_fails = [line for line in stdout.splitlines() if line.startswith("R4 FAIL")]
        self.assertTrue(r4_fails, f"Expected R4 FAIL line in stdout:\n{stdout}")
        self.assertTrue(
            any("DEMO-HP-01" in line and "Tier B - Unit" in line for line in r4_fails),
            f"Expected R4 FAIL line containing DEMO-HP-01 and 'Tier B - Unit', got:\n{stdout}",
        )

    def test_prv_ec_04_mirror_drift_fails_and_location_link_passes(self) -> None:
        """PRV-EC-04: Mirror drift fails R2 and location-only link differences pass."""
        # Baseline ready epic already has mirror link pointing to ../epic/demo_epic/demo_epic.en.md
        # while epic copy points to demo_epic.en.md. That should pass R2!
        code, stdout, _stderr = self.run_check("demo_epic")
        self.assertEqual(code, 0, f"Expected 0, got {code}.\nStdout:\n{stdout}")
        self.assertIn("R2 PASS", stdout)

        # Mutate mirror in .devtool/features/task_1.md: add "Stale sentence."
        mirror_path = self.root / ".devtool" / "features" / "task_1.md"
        mirror_text = mirror_path.read_text(encoding="utf-8")
        mirror_text = mirror_text.replace(
            "## Requirement Analysis\n\nRequirement text for task 1.",
            "## Requirement Analysis\n\nRequirement text for task 1.\nStale sentence.",
        )
        mirror_path.write_text(mirror_text, encoding="utf-8")

        code2, stdout2, _stderr2 = self.run_check("demo_epic")
        self.assertEqual(code2, 1, f"Expected 1, got {code2}.\nStdout:\n{stdout2}")
        r2_fails = [line for line in stdout2.splitlines() if line.startswith("R2 FAIL")]
        self.assertTrue(r2_fails, f"Expected R2 FAIL in output:\n{stdout2}")
        self.assertTrue(
            any("task_1" in line and "Stale sentence." in line for line in r2_fails),
            f"Expected R2 FAIL containing 'task_1' and 'Stale sentence.', got:\n{stdout2}",
        )

    def test_prv_ec_05_metadata_packaged_without_handoff_and_draft_spec(self) -> None:
        """PRV-EC-05: Packaged without a handoff fails R7 and a draft spec warns R7b."""
        hld_path = self.root / ".devtool" / "epic" / "demo_epic" / "demo_epic.en.md"
        hld_text = hld_path.read_text(encoding="utf-8").replace(
            "- **Status**: Planned", "- **Status**: Packaged"
        )
        hld_path.write_text(hld_text, encoding="utf-8")

        spec_path = (
            self.root
            / ".devtool"
            / "epic"
            / "demo_epic"
            / "2026-10-22-demo-epic-design.en.md"
        )
        spec_text = spec_path.read_text(encoding="utf-8").replace(
            "- **Status**: Approved (Gate 1)",
            "- **Status**: Draft, awaiting Gate 1 review",
        )
        spec_path.write_text(spec_text, encoding="utf-8")

        code, stdout, _stderr = self.run_check("demo_epic")
        self.assertEqual(code, 1, f"Expected 1, got {code}.\nStdout:\n{stdout}")
        self.assertTrue(
            any(
                line.startswith("R7 FAIL") and "handoff.md" in line
                for line in stdout.splitlines()
            )
        )
        self.assertTrue(
            any(
                line.startswith("R7b WARN") and "Draft, awaiting Gate 1 review" in line
                for line in stdout.splitlines()
            )
        )

        # Test missing Design commit in handoff
        bad_handoff = """# Handoff: demo_epic

## Table of Contents

- [Status](#status)

## Status

- **Base branch**: main
"""
        (self.root / ".devtool" / "epic" / "demo_epic" / "handoff.md").write_text(
            bad_handoff, encoding="utf-8"
        )
        code_bad, stdout_bad, _ = self.run_check("demo_epic")
        self.assertEqual(code_bad, 1)
        self.assertTrue(
            any(
                "missing 'Design commit' line" in line
                for line in stdout_bad.splitlines()
            )
        )

    def test_prv_fr_02_failing_preflight_subcheck_and_missing_dir(self) -> None:
        """PRV-FR-02: A failing preflight sub-check fails R1 by name; missing dir exits 2."""
        bdd_path = self.root / ".devtool" / "epic" / "demo_epic" / "bdd_scenarios.en.md"
        bdd_text = bdd_path.read_text(encoding="utf-8")
        extra_scenario = """
### DEMO-EC-09: Uncovered scenario

```gherkin
Scenario: [DEMO-EC-09] [Tier C - Integration] Uncovered scenario
  Given something
  When something happens
  Then it passes
```
"""
        bdd_path.write_text(bdd_text + extra_scenario, encoding="utf-8")
        # Also mirror in bdd_scenarios.vi.md so R3 doesn't fail on missing vi ID before R1
        bdd_vi_path = (
            self.root / ".devtool" / "epic" / "demo_epic" / "bdd_scenarios.vi.md"
        )
        bdd_vi_path.write_text(
            bdd_vi_path.read_text(encoding="utf-8") + extra_scenario, encoding="utf-8"
        )

        code, stdout, _stderr = self.run_check("demo_epic")
        self.assertEqual(code, 1, f"Expected 1, got {code}.\nStdout:\n{stdout}")
        r1_fails = [line for line in stdout.splitlines() if line.startswith("R1 FAIL")]
        self.assertTrue(r1_fails, f"Expected R1 FAIL in stdout:\n{stdout}")
        self.assertTrue(
            any("check_bdd_traceability.py plan" in line for line in r1_fails),
            f"Expected R1 FAIL mentioning 'check_bdd_traceability.py plan', got:\n{stdout}",
        )

        # Unpaired docs and --strict-bilingual are tolerated; --strict-bilingual prints one deprecation warning
        unpaired = self.root / ".devtool" / "epic" / "demo_epic" / "unpaired-doc.en.md"
        unpaired.write_text(
            "# Unpaired\n\n## Table of Contents\n\n- [Section](#section)\n\n## Section\n\nText\n",
            encoding="utf-8",
        )
        _code_default, stdout_default, _ = self.run_check("demo_epic")
        self.assertFalse(
            any("check_document.py" in line for line in stdout_default.splitlines())
        )
        code_unpaired, stdout_unpaired, stderr_unpaired = self.run_check(
            "demo_epic", "--strict-bilingual"
        )
        self.assertEqual(code_unpaired, 1)
        self.assertEqual(
            stderr_unpaired.count(
                "warning: --strict-bilingual is deprecated and ignored"
            ),
            1,
        )
        self.assertFalse(
            any("check_document.py" in line for line in stdout_unpaired.splitlines())
        )
        unpaired.unlink()

        # Missing directory exits 2
        code2, _stdout2, stderr2 = self.run_check("nonexistent_epic_dir")
        self.assertEqual(code2, 2, f"Expected 2 for nonexistent dir, got {code2}")
        self.assertTrue(
            stderr2.strip() != "", "Expected stderr output for nonexistent dir"
        )


class ReadinessGroundingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name).resolve()

        git_cmd(self.root, "init", "-q")
        git_cmd(self.root, "config", "user.email", "tester@example.com")
        git_cmd(self.root, "config", "user.name", "Tester")

        build_ready_epic(self.root)

    def run_check(self, *args: str, cwd: Path | None = None) -> tuple[int, str, str]:
        run_cwd = cwd or self.root
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), *args],
            check=False,
            cwd=run_cwd,
            capture_output=True,
            text=True,
        )
        return proc.returncode, proc.stdout, proc.stderr

    def update_task_both(self, task_name: str, updater: Any) -> None:
        epic_file = self.root / ".devtool" / "epic" / "demo_epic" / task_name
        feat_file = self.root / ".devtool" / "features" / task_name
        text = epic_file.read_text(encoding="utf-8")
        new_text = updater(text)
        epic_file.write_text(new_text, encoding="utf-8")
        feat_text = new_text.replace(
            "](demo_epic.en.md)", "](../epic/demo_epic/demo_epic.en.md)"
        )
        feat_file.write_text(feat_text, encoding="utf-8")

    def test_prv_ec_01_symbol_missing_from_file_fails_r5(self) -> None:
        """PRV-EC-01: A symbol missing from its file fails R5."""
        (self.root / "src").mkdir(parents=True, exist_ok=True)
        (self.root / "src" / "app.py").write_text(
            "def other():\n    pass\n", encoding="utf-8"
        )

        def modify_task(text: str) -> str:
            text = text.replace(
                "Allowed files:\n- `tool.py`",
                "Allowed files:\n- `tool.py`\n- `src/app.py`",
            )
            text = text.replace(
                "- **Target Files & Symbols**:\n  - `tool.py`: `run`",
                "- **Target Files & Symbols**:\n  - `tool.py`: `run`\n  - `src/app.py`: `build_payload()`, new `render()`",
            )
            return text

        self.update_task_both("task_2.md", modify_task)

        code, stdout, _stderr = self.run_check("demo_epic")
        self.assertEqual(code, 1, f"Expected 1, got {code}.\nStdout:\n{stdout}")
        r5_fails = [line for line in stdout.splitlines() if line.startswith("R5 FAIL")]
        self.assertTrue(r5_fails, f"Expected R5 FAIL in stdout:\n{stdout}")
        self.assertTrue(
            any(
                "task_2" in line and "build_payload" in line and "src/app.py" in line
                for line in r5_fails
            ),
            f"Expected R5 FAIL containing task_2, build_payload, src/app.py. Got:\n{stdout}",
        )
        self.assertFalse(
            any(
                "render" in line
                for line in stdout.splitlines()
                if line.startswith("R5")
            ),
            f"Render should not be mentioned in R5:\n{stdout}",
        )
        self.assertTrue(stdout.strip().splitlines()[-1].endswith("— FAIL"))

    def test_prv_ec_03_tier_c_test_outside_integration_results_fails_r6(self) -> None:
        """PRV-EC-03: A TIER-C test outside every Integration results command fails R6."""
        hld_path = self.root / ".devtool" / "epic" / "demo_epic" / "demo_epic.en.md"
        hld_text = hld_path.read_text(encoding="utf-8")
        hld_text = hld_text.replace(
            "Integration results: python3 tool.py int -> build/test-results/int.xml",
            "Integration results: python3 scripts/run_unittest_junit.py --junitxml build/test-results/int.xml tests/test_core.py",
        )
        hld_path.write_text(hld_text, encoding="utf-8")

        def modify_task(text: str) -> str:
            return text.replace(
                "`python3 tool.py int`",
                "`python3 scripts/run_unittest_junit.py --junitxml build/test-results/task_2.xml tests/test_extra.py`",
            )

        self.update_task_both("task_2.md", modify_task)

        code, stdout, _stderr = self.run_check("demo_epic")
        self.assertEqual(code, 1, f"Expected 1, got {code}.\nStdout:\n{stdout}")
        r6_fails = [line for line in stdout.splitlines() if line.startswith("R6 FAIL")]
        self.assertTrue(r6_fails, f"Expected R6 FAIL in stdout:\n{stdout}")
        self.assertTrue(
            any(
                "task_2" in line and "tests/test_extra.py" in line for line in r6_fails
            ),
            f"Expected R6 FAIL containing task_2 and tests/test_extra.py. Got:\n{stdout}",
        )

    def test_prv_ec_06_route_not_found_warns_r5b(self) -> None:
        """PRV-EC-06: A route found in no source file warns R5b without failing."""
        (self.root / "tool.py").write_text(
            'ENDPOINT = "/api/studio/extract/start"\ndef run():\n    pass\n',
            encoding="utf-8",
        )
        git_cmd(self.root, "add", "tool.py")
        git_cmd(self.root, "commit", "-m", "update tool.py with endpoint", "-q")

        def modify_task(text: str) -> str:
            return text.replace(
                "Requirement text for task 1.",
                "Requirement text for task 1 calling /api/tts/ocr-upload endpoint.",
            )

        self.update_task_both("task_1.md", modify_task)

        code, stdout, _stderr = self.run_check("demo_epic")
        self.assertEqual(code, 0, f"Expected 0, got {code}.\nStdout:\n{stdout}")
        r5b_warns = [
            line for line in stdout.splitlines() if line.startswith("R5b WARN")
        ]
        self.assertTrue(r5b_warns, f"Expected R5b WARN in stdout:\n{stdout}")
        self.assertTrue(
            any("/api/tts/ocr-upload" in line for line in r5b_warns),
            f"Expected R5b WARN containing /api/tts/ocr-upload. Got:\n{stdout}",
        )
        self.assertFalse(
            any("/api/studio/extract/start" in line for line in stdout.splitlines())
        )
        self.assertEqual(
            stdout.strip().splitlines()[-1], "Result: 0 FAIL, 1 WARN — PASS"
        )

    def test_prv_fr_01_baseline_failures_and_timeouts_warn(self) -> None:
        """PRV-FR-01: Baseline failures and timeouts warn and other rows still run."""
        # Ensure clean git tree by committing existing files
        git_cmd(self.root, "add", "-A")
        git_cmd(self.root, "commit", "-m", "setup baseline clean tree", "-q")

        # 1. Update task_1 with rows:
        # V2 GREEN: python3 -c 'raise SystemExit(1)' expecting exit 0
        # V3 TIER-B: sleep 5 expecting exit 0
        # V4 GREEN: python3 -c 'print(1)' expecting exit 0
        def modify_task_1(text: str) -> str:
            text = text.replace(
                "| V2 | GREEN | `python3 tool.py green` | exit 0 | — |",
                "| V2 | GREEN | `python3 -c 'raise SystemExit(1)'` | exit 0 | — |\n| V3 | TIER-B | `sleep 5` | exit 0 | — |\n| V4 | GREEN | `python3 -c 'print(1)'` | exit 0 | — |",
            )
            text = text.replace(
                "| V3 | TIER-B | `ruff check tool.py` | exit 0 | — |\n| V4 | TIER-B | `mypy tool.py` | exit 0 | — |",
                "| V5 | TIER-B | `ruff check tool.py` | exit 0 | — |\n| V6 | TIER-B | `mypy tool.py` | exit 0 | — |",
            )
            text = text.replace(
                "| V5 | TIER-C | `python3 tool.py int` | exit 0; results build/test-results/int.xml | — |",
                "| V7 | TIER-C | `python3 tool.py int` | exit 0; results build/test-results/int.xml | — |",
            )
            return text

        self.update_task_both("task_1.md", modify_task_1)

        # 2. Update task_2 with a GREEN row whose command names a path marked (new)
        def modify_task_2(text: str) -> str:
            text = text.replace(
                "Allowed files:\n- `tool.py`",
                "Allowed files:\n- `tool.py`\n- `new_file.py` (new)",
            )
            text = text.replace(
                "| V2 | GREEN | `python3 tool.py green2` | exit 0 | — |",
                "| V2 | GREEN | `python3 new_file.py` | exit 0 | — |",
            )
            return text

        self.update_task_both("task_2.md", modify_task_2)

        # Commit these task files so the tree is clean for baseline run
        git_cmd(self.root, "add", "-A")
        git_cmd(self.root, "commit", "-m", "commit tasks for baseline", "-q")

        code, stdout, _stderr = self.run_check(
            "demo_epic", "--baseline", "--row-timeout", "2"
        )
        self.assertEqual(code, 0, f"Expected 0, got {code}.\nStdout:\n{stdout}")
        r8_warns = [line for line in stdout.splitlines() if line.startswith("R8 WARN")]
        self.assertTrue(
            any("task_1:V2" in line for line in r8_warns),
            f"Expected task_1:V2 in R8 WARN:\n{stdout}",
        )
        self.assertTrue(
            any("task_1:V3" in line and "timeout" in line for line in r8_warns),
            f"Expected task_1:V3 timeout in R8 WARN:\n{stdout}",
        )
        self.assertFalse(
            any("task_1:V4" in line for line in r8_warns),
            f"task_1:V4 should pass:\n{stdout}",
        )
        self.assertFalse(
            any("task_2" in line for line in r8_warns),
            f"task_2 should be skipped:\n{stdout}",
        )

        # When dirty tree:
        (self.root / "README.md").write_text("# Dirty\n", encoding="utf-8")
        code_dirty, stdout_dirty, _stderr_dirty = self.run_check(
            "demo_epic", "--baseline", "--row-timeout", "2"
        )
        self.assertEqual(
            code_dirty,
            0,
            f"Expected 0 for dirty tree, got {code_dirty}.\nStdout:\n{stdout_dirty}",
        )
        self.assertTrue(
            any(
                "R8 WARN baseline skipped: dirty tree" in line
                for line in stdout_dirty.splitlines()
            ),
            f"Expected 'R8 WARN baseline skipped: dirty tree', got:\n{stdout_dirty}",
        )

    def test_EVI_HP_03_live_integration_results_and_gate4(self) -> None:
        """[EVI-HP-03] Opt-in live integration results satisfy R6 and skip cleanly in Gate 4."""
        import os
        from unittest import mock
        from run_external_review import collect_facts
        from task_contract import (
            parse_integration_result_specs,
            parse_integration_results,
        )

        # 1. Spec parsing
        hld_text = (
            "Integration results: python3 tool.py int -> build/test-results/int.xml\n"
            "Integration results (live, needs: EVI_LIVE_MODEL, OTHER_VAR): python3 scripts/run_unittest_junit.py --junitxml build/test-results/live.xml tests/test_live.py -> build/test-results/live.xml\n"
        )
        specs = parse_integration_result_specs(hld_text)
        self.assertEqual(len(specs), 2)
        self.assertFalse(specs[0].live)
        self.assertTrue(specs[1].live)
        self.assertEqual(specs[1].needs, ("EVI_LIVE_MODEL", "OTHER_VAR"))
        self.assertEqual(specs[1].report, "build/test-results/live.xml")

        results = parse_integration_results(hld_text)
        self.assertEqual(len(results), 2)
        self.assertIn(
            "python3 scripts/run_unittest_junit.py --junitxml build/test-results/live.xml tests/test_live.py -> build/test-results/live.xml",
            results,
        )

        # 2. R6 coverage check in check_epic_readiness.py
        hld_path = self.root / ".devtool" / "epic" / "demo_epic" / "demo_epic.en.md"
        updated_hld = hld_path.read_text(encoding="utf-8")
        updated_hld = updated_hld.replace(
            "Integration results: python3 tool.py int -> build/test-results/int.xml",
            "Integration results: python3 tool.py int -> build/test-results/int.xml\nIntegration results (live, needs: EVI_LIVE_MODEL): python3 scripts/run_unittest_junit.py --junitxml build/test-results/live.xml tests/test_live.py\n",
        )
        updated_hld = updated_hld.replace(
            "Tests run in temporary directories.",
            "Tests run in temporary directories. Optional live model env: EVI_LIVE_MODEL.",
        )
        hld_path.write_text(updated_hld, encoding="utf-8")

        def modify_task(text: str) -> str:
            return text.replace(
                "`python3 tool.py int`",
                "`python3 scripts/run_unittest_junit.py --junitxml build/test-results/live.xml tests/test_live.py`",
            )

        self.update_task_both("task_2.md", modify_task)

        code, stdout, _stderr = self.run_check("demo_epic")
        r6_lines = [line for line in stdout.splitlines() if line.startswith("R6 ")]
        self.assertTrue(
            any("R6 PASS" in line for line in r6_lines),
            f"Expected R6 PASS, got:\n{stdout}",
        )

        # 3. Gate 4 collect_facts: when EVI_LIVE_MODEL is unset, live command is skipped
        env_without_live = {
            k: v for k, v in os.environ.items() if k != "EVI_LIVE_MODEL"
        }
        with (
            mock.patch.dict(os.environ, env_without_live, clear=True),
            mock.patch("run_external_review.run_gate", return_value=(0, "ok", "")),
        ):
            _audit_out, facts_str = collect_facts(
                self.root, "demo_epic", "HEAD", updated_hld, timeout=10
            )
            self.assertIn("SKIPPED (missing env: EVI_LIVE_MODEL)", facts_str)

        # When EVI_LIVE_MODEL is set:
        env_with_live = dict(env_without_live)
        env_with_live["EVI_LIVE_MODEL"] = "1"
        with (
            mock.patch.dict(os.environ, env_with_live, clear=True),
            mock.patch(
                "run_external_review.run_gate", return_value=(0, "ok", "")
            ) as mock_gate,
        ):
            _audit_out, facts_str = collect_facts(
                self.root, "demo_epic", "HEAD", updated_hld, timeout=10
            )
            invoked_cmds = [call_args[0][0] for call_args in mock_gate.call_args_list]
            self.assertTrue(
                any(
                    "Integration: python3 scripts/run_unittest_junit.py" in str(c)
                    for c in invoked_cmds
                )
            )

    def test_EVI_EC_03_route_drift_matches_parameterized_templates(self) -> None:
        """[EVI-EC-03] [Tier A - Unit] R5b route drift check matches concrete route literals against parameterized route templates without false-positive warnings."""
        from check_epic_readiness import route_matches_codebase

        # Unit level route_matches_codebase test with {}, <>, and : syntax
        templates = [
            'ENDPOINT = "http://localhost/api/align/stream/{job_id}"\n',
            'USER_ROUTE = "/api/users/<user_id>/profile"\n',
            'ITEM_ROUTE = "/api/items/:item_id"\n',
        ]
        self.assertTrue(
            route_matches_codebase(
                "http://localhost/api/align/stream/job_plt", templates
            )
        )
        self.assertTrue(route_matches_codebase("/api/users/123/profile", templates))
        self.assertTrue(route_matches_codebase("/api/items/abc-def", templates))
        self.assertFalse(route_matches_codebase("/api/other/unmatched", templates))

        # Integration with check_epic_readiness R5b check
        (self.root / "tool.py").write_text(
            'ENDPOINT = "http://localhost/api/align/stream/{job_id}"\ndef run():\n    pass\n',
            encoding="utf-8",
        )
        git_cmd(self.root, "add", "tool.py")
        git_cmd(
            self.root,
            "commit",
            "-m",
            "update tool.py with parameterized template",
            "-q",
        )

        def modify_task(text: str) -> str:
            return text.replace(
                "Requirement text for task 1.",
                "Requirement text for task 1 calling http://localhost/api/align/stream/job_plt endpoint.",
            )

        self.update_task_both("task_1.md", modify_task)

        code, stdout, _stderr = self.run_check("demo_epic")
        self.assertEqual(code, 0, f"Expected 0, got {code}.\nStdout:\n{stdout}")
        r5b_lines = [line for line in stdout.splitlines() if line.startswith("R5b")]
        self.assertFalse(
            any("WARN" in line for line in r5b_lines),
            f"Expected 0 R5b warnings, got:\n{stdout}",
        )

    def test_grounding_fails_r5_when_verify_task_edit_anchors_is_none(self) -> None:
        """When verify_task_edit_anchors is None, check_grounding reports an R5 FAIL finding."""
        import check_epic_readiness

        cer: Any = check_epic_readiness
        orig = cer.verify_task_edit_anchors
        try:
            cer.verify_task_edit_anchors = None
            ctx = cer.Context(
                root=self.root,
                epic_dir="demo_epic",
                epic_slug="demo-epic",
                hld_text="",
                tasks={Path("task_1.md"): "some text"},
                results=[],
                roots=[],
            )
            findings = cer.check_grounding(ctx)
            r5_fails = [f for f in findings if f.check == "R5" and f.severity == "FAIL"]
            self.assertTrue(any("could not be imported" in f.message for f in r5_fails))
        finally:
            cer.verify_task_edit_anchors = orig

    def test_tto_same_heading_prose_drift_and_strict_bilingual_provenance(self) -> None:
        """[FPG-EC-04] --strict-bilingual is a deprecated no-op and stale/missing .vi.md files are ignored."""
        epic_dir = self.root / ".devtool" / "epic" / "demo_epic"
        hld_en = epic_dir / "demo_epic.en.md"
        hld_vi = epic_dir / "demo_epic.vi.md"
        bdd_vi = epic_dir / "bdd_scenarios.vi.md"
        review_en = epic_dir / "review_report.en.md"

        # Unpaired English report passes in both default and --strict-bilingual modes
        review_en.write_text(
            "# Review\n\n## Table of Contents\n\n- [Summary](#summary)\n\n## Summary\n\nClean.\n",
            encoding="utf-8",
        )
        code_def, stdout_def, _ = self.run_check("demo_epic")
        self.assertEqual(code_def, 0, stdout_def)

        code_strict, stdout_strict, stderr_strict = self.run_check(
            "demo_epic", "--strict-bilingual"
        )
        self.assertEqual(code_strict, 0, stdout_strict + stderr_strict)
        self.assertEqual(
            stderr_strict.count(
                "warning: --strict-bilingual is deprecated and ignored"
            ),
            1,
        )
        review_en.unlink()

        # Stale/missing .vi.md files and drifted HLD prose pass under --strict-bilingual
        hld_en.write_text(
            hld_en.read_text(encoding="utf-8") + "\nUpdated English prose.\n",
            encoding="utf-8",
        )
        hld_vi.write_text("# Broken stale VI\n", encoding="utf-8")
        bdd_vi.unlink()
        code_after, stdout_after, stderr_after = self.run_check(
            "demo_epic", "--strict-bilingual"
        )
        self.assertEqual(code_after, 0, stdout_after + stderr_after)
        self.assertIn("R3 PASS", stdout_after)
        self.assertIn("R7 PASS", stdout_after)
        self.assertEqual(
            stderr_after.count("warning: --strict-bilingual is deprecated and ignored"),
            1,
        )

    def test_r7_reanchoring_skips_only_ancestor_check(self) -> None:
        """--reanchoring skips only git merge-base --is-ancestor while preserving other R7 checks."""
        epic_dir = self.root / ".devtool" / "epic" / "demo_epic"
        hld_path = epic_dir / "demo_epic.en.md"
        hld_path.write_text(
            hld_path.read_text(encoding="utf-8").replace(
                "- **Status**: Planned", "- **Status**: Packaged (2026-11-26)"
            ),
            encoding="utf-8",
        )
        handoff_path = epic_dir / "handoff.md"
        valid_handoff = (
            "# Handoff\n\n"
            "## Table of Contents\n\n"
            "- [Summary](#summary)\n\n"
            "## Summary\n\n"
            "- **Design commit**: `deadbeef`\n"
        )
        handoff_path.write_text(valid_handoff, encoding="utf-8")

        # Normal mode fails R7 on non-ancestor Design commit
        code_norm, stdout_norm, _ = self.run_check("demo_epic")
        self.assertEqual(code_norm, 1, stdout_norm)
        self.assertIn("R7 FAIL", stdout_norm)
        self.assertIn("is not an ancestor of HEAD", stdout_norm)

        # --reanchoring skips the ancestor check and passes R7
        code_reanchor, stdout_reanchor, _ = self.run_check("demo_epic", "--reanchoring")
        self.assertEqual(code_reanchor, 0, stdout_reanchor)
        self.assertIn("R7 PASS", stdout_reanchor)

        # --reanchoring still fails if 'Design commit' line is missing
        handoff_path.write_text(
            "# Handoff\n\n"
            "## Table of Contents\n\n"
            "- [Summary](#summary)\n\n"
            "## Summary\n\n"
            "- **Packaged**: 2026-11-26\n",
            encoding="utf-8",
        )
        code_missing, stdout_missing, _ = self.run_check("demo_epic", "--reanchoring")
        self.assertEqual(code_missing, 1, stdout_missing)
        self.assertIn("missing 'Design commit' line", stdout_missing)

        # --reanchoring still fails if HLD status is incompatible with handoff.md
        handoff_path.write_text(valid_handoff, encoding="utf-8")
        hld_path.write_text(
            hld_path.read_text(encoding="utf-8").replace(
                "- **Status**: Packaged (2026-11-26)", "- **Status**: Planned"
            ),
            encoding="utf-8",
        )
        code_status, stdout_status, _ = self.run_check("demo_epic", "--reanchoring")
        self.assertEqual(code_status, 1, stdout_status)
        self.assertIn("handoff.md exists but Status is", stdout_status)

    def test_r7_initial_status_before_handoff_requires_valid_token(self) -> None:
        """Unpackaged HLD Status accepts documented Stage 2 tokens and rejects arbitrary labels."""
        hld_path = self.root / ".devtool" / "epic" / "demo_epic" / "demo_epic.en.md"
        original = hld_path.read_text(encoding="utf-8")
        for valid_status in (
            "Draft (Gate 2 Review)",
            "Design (Stage 2)",
            "Proposed (Gate 2 Review)",
            "Queued (backlog) — behind other_epic",
        ):
            with self.subTest(valid_status=valid_status):
                hld_path.write_text(
                    original.replace(
                        "- **Status**: Planned", f"- **Status**: {valid_status}"
                    ),
                    encoding="utf-8",
                )
                code, stdout, _ = self.run_check("demo_epic")
                self.assertEqual(
                    code,
                    0,
                    f"Expected valid Status '{valid_status}' to pass:\n{stdout}",
                )

        hld_path.write_text(
            original.replace(
                "- **Status**: Planned", "- **Status**: Arbitrary Review Label"
            ),
            encoding="utf-8",
        )
        code_bad, stdout_bad, _ = self.run_check("demo_epic")
        self.assertEqual(code_bad, 1, stdout_bad)
        self.assertTrue(
            any(
                line.startswith("R7 FAIL") and "Initial Status before packaging" in line
                for line in stdout_bad.splitlines()
            ),
            f"Expected R7 FAIL for invalid initial Status, got:\n{stdout_bad}",
        )

    def test_r8_replay_skips_uncreated_new_test_targets(self) -> None:
        """has_uncreated_new_test_targets and --replay emit R8 SKIP for contract-based (new) tasks."""
        import replay_task_text as rtt

        contract_text = (
            "## Files\n\nAllowed files:\n- `tool.py`\n- `tests/test_future.py` (new)\n"
        )
        self.assertTrue(
            rtt.has_uncreated_new_test_targets(self.root, contract_text, [])
        )
        self.assertFalse(
            rtt.has_uncreated_new_test_targets(
                self.root,
                contract_text,
                [
                    rtt.CreateDirective(
                        path="tests/test_future.py", content="def test_x(): pass\n"
                    )
                ],
            )
        )
        non_test_new = "## Files\n\nAllowed files:\n- `src/helper.py` (new)\n"
        self.assertFalse(
            rtt.has_uncreated_new_test_targets(self.root, non_test_new, [])
        )

        glob_test_text = "## Files\n\nAllowed files:\n- `tests/test_unit_*.py` (new)\n"
        self.assertTrue(
            rtt.has_uncreated_new_test_targets(self.root, glob_test_text, [])
        )
        self.assertFalse(
            rtt.has_uncreated_new_test_targets(
                self.root,
                glob_test_text,
                [rtt.CreateDirective(path="tests/test_unit_a.py", content="pass\n")],
            )
        )

        # Convert demo_epic tasks to contract-based (new) test targets without directives
        for task_name, test_rel in (
            ("task_1.md", "tests/test_demo_one.py"),
            ("task_2.md", "tests/test_demo_two.py"),
        ):

            def _make_contract(text: str, rel: str = test_rel) -> str:
                text = text.replace(
                    "Allowed files:\n- `tool.py`\n",
                    f"Allowed files:\n- `tool.py`\n- `{rel}` (new)\n",
                )
                text = text.replace(
                    "`python3 tool.py red`",
                    f"`python3 -m pytest -q {rel}`",
                )
                text = text.replace(
                    "`python3 tool.py red2`",
                    f"`python3 -m pytest -q {rel}`",
                )
                text = text.replace(
                    "`ruff check tool.py`",
                    f"`ruff check tool.py {rel}`",
                )
                text = text.replace(
                    "`mypy tool.py`",
                    f"`mypy tool.py {rel}`",
                )
                return text

            self.update_task_both(task_name, _make_contract)

        git_cmd(self.root, "add", "-A")
        git_cmd(self.root, "commit", "-m", "commit contract tasks", "-q")

        # Standalone replay_task returns clean SKIP diagnostic
        t1_path = self.root / ".devtool" / "epic" / "demo_epic" / "task_1.md"
        t1_code, t1_msgs = rtt.replay_task(
            self.root, t1_path, t1_path.read_text(encoding="utf-8"), run_rows=True
        )
        self.assertEqual(t1_code, 0)
        self.assertTrue(any(m.startswith("SKIP:") for m in t1_msgs), t1_msgs)

        # check_epic_readiness.py --replay exits 0 with R8 SKIP
        code, stdout, stderr = self.run_check("demo_epic", "--replay")
        self.assertEqual(code, 0, f"stdout:\n{stdout}\nstderr:\n{stderr}")
        self.assertIn(
            "R8 SKIP (no literal test-creation directives for (new) test files)", stdout
        )
        self.assertNotIn("R8 PASS", stdout)
        self.assertNotIn("R8 FAIL", stdout)


class Test_Check_Epic_Readiness_Integration(unittest.TestCase):
    def test_EVI_HP_03_live_integration_provenance(self) -> None:
        """[EVI-HP-03] [Tier C - Integration] Opt-in live integration results satisfy R6 and skip cleanly in Gate 4."""
        test_case = ReadinessGroundingTest()
        test_case.setUp()
        try:
            test_case.test_EVI_HP_03_live_integration_results_and_gate4()
        finally:
            test_case.tearDown()
            test_case.temp_dir.cleanup()


if __name__ == "__main__":
    unittest.main()
