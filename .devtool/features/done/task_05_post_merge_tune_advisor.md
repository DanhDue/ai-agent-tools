---
id: "task_05_post_merge_tune_advisor"
status: "done"
priority: "medium"
assignee: null
epic: "lean_factory_workflow_hardening"
dueDate: null
created: "2026-12-16T17:52:00+07:00"
modified: "2026-12-16T14:54:24Z"
completedAt: "2026-12-16T14:54:24Z"
labels: ["architecture", "analytics", "cli"]
order: "a05"
review_tier: "full"
---

# Task 05: Implement Read-Only Post-Merge Drift and Threshold Advisor (scripts/tune_lifecycle.py)

Epic: [lean_factory_workflow_hardening](../../epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)

## Requirement Analysis

Factory Step 6 (`factory-monitor` + `/factory-tune`) and Section 6 of the `ADR 0002` Spike Report require a post-merge feedback loop that identifies **Comprehension Drift** (production modules modified across `>= M` epics without accompanying `docs/**`, `README.md`, or HLD updates), monitors `ADR 0002` two-round review health (average rounds, unbacked `Position: oppose` rate, and Round 2 `[NEW_REGRESSION]` counts), measures `task-reviewer` signal-to-noise from `review_audit_notes.jsonl`, and proposes evidence-backed `TIGHTEN | LOOSEN | HOLD` adjustments without ever mutating repository files or acquiring write locks. This task implements `scripts/tune_lifecycle.py`.

## Files

Allowed files:
- `scripts/tune_lifecycle.py` (new)
- `tests/test_lfwh_tune_integration.py` (new)

Read-only context:
- `.devtool/epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md`
- `.devtool/epic/lean_factory_workflow_hardening/bdd_scenarios.md`
- `scripts/project_charter.py`
- `skills/dev-implementation/resources/scripts/critic_review.py`
- `docs/adr/0002-fold-critic-into-cross-family-reviews.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Keeping `scripts/tune_lifecycle.py` strictly read-only (`open(..., "r")` and `git log` / `git diff-tree` queries only, skipping `*.vi.md` unconditionally) ensures it works even inside read-only sandboxes (`LFWH-AR-03`) and adds zero overhead to active development branches.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/tune_lifecycle.py` (new): `DriftHotspot`, `ReviewTelemetry`, `Recommendation`, `run_tune`, `main`.
- **Downstream Callers**: `tests/test_mrtr_audit_and_fallback_integration.py`, `tests/test_pcb_classifier_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% branch coverage across Comprehension Drift calculation, `ADR 0002` review parsing, read-only directory execution, and recommendation generation.

### BDD SCENARIOS

Covers: LFWH-HP-05, LFWH-EC-05, LFWH-ST-04, LFWH-AR-03

```gherkin
Scenario: [LFWH-HP-05] [Tier C - Integration] d3nexus tune identifies Comprehension Drift hotspots and computes ADR 0002 two-round telemetry without mutating the repository
Given a git repository with 4 landed epic milestones in ".devtool/PROJECT_LEDGER.md" where "scripts/hot_engine.py" changed in 3 epics without any "docs/**" or HLD Maintenance Map edit, and 3 completed ".devtool/epic/*/review_results.md" files recording 2-round convergence with "Position: concerns" and zero Critical escapes
When "scripts/tune_lifecycle.py --repo <repo> --epics 4 --drift-threshold 3" runs
Then the command exits with code 0, leaves "git status --porcelain -uall" completely empty, lists "scripts/hot_engine.py" with epic touch count 3 under Comprehension Drift, reports "avg_code_rounds" <= 2.0 and "unbacked_oppose_rate" equal to 0.0, and ends with "TUNE: status=attention epics_analyzed=4 drift_hotspots=1"

Scenario: [LFWH-EC-05] [Tier C - Integration] d3nexus tune handles empty or pre-ADR-0002 repositories gracefully and skips *.vi.md files
Given a git repository with zero completed epics (or only legacy pre-Position review files and a "*.vi.md" mirror file)
When "scripts/tune_lifecycle.py --repo <repo> --json" runs
Then the command exits with code 0, never opens or counts any "*.vi.md" file, reports "drift_hotspots" equal to [], and emits "TUNE: status=ok epics_analyzed=0 drift_hotspots=0 recommendations=0"

Scenario: [LFWH-ST-04] [Tier C - Integration] d3nexus tune transitions recommendation from HOLD to TIGHTEN when unbacked oppose rate exceeds 20% or a Round 2 regression appears
Given a repository whose completed "review_results.md" records initially have 0 unbacked "Position: oppose" rounds and 0 "[NEW_REGRESSION]" items, and then gain 2 of 5 epics with unbacked "Position: oppose" (40%) plus 1 "[NEW_REGRESSION]" finding
When "scripts/tune_lifecycle.py --repo <repo> --epics 5 --json" runs before and after adding those review records
Then the initial run emits status "ok" with zero "TIGHTEN" recommendations, and the second run transitions to status "attention" with explicit "TIGHTEN" recommendations referencing "unbacked_oppose_rate" and "round2_new_regressions"

Scenario: [LFWH-AR-03] [Tier C - Integration] d3nexus tune operates strictly read-only on repositories and never writes files or acquires exclusive state locks
Given a git repository whose files and ".devtool/" directory permissions disallow writes (read-only directory mode)
When "scripts/tune_lifecycle.py --repo <repo> --epics 5" executes
Then the command succeeds with exit code 0 and produces its complete "TUNE:" report without raising "PermissionError"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_tune_integration.py::test_lfwh_hp_05_tune_identifies_comprehension_drift_and_adr0002_telemetry` | exit 1; contains "ModuleNotFoundError" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_tune_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_audit_and_fallback_integration.py tests/test_pcb_classifier_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/tune_lifecycle.py tests/test_lfwh_tune_integration.py && ruff format --check scripts/tune_lifecycle.py tests/test_lfwh_tune_integration.py && mypy scripts/tune_lifecycle.py tests/test_lfwh_tune_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/lfwh-task-05.xml tests/test_lfwh_tune_integration.py` | exit 0; results build/test-results/lfwh-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract — `scripts/tune_lifecycle.py`**:
  - **RED phase import rule**: In `tests/test_lfwh_tune_integration.py`, import `tune_lifecycle` (`scripts/tune_lifecycle.py`) inside each test function body (function-local import, not module top-level) so `V1` (`RED`) fails inside the test with pytest exit code `1` and `"ModuleNotFoundError"` rather than collection exit code `4`.
  - CLI flags: `--repo <path>` (default `.`), `--epics <int>` (default `10`; exit `2` if `< 1`), `--drift-threshold <int>` (default `3`; exit `2` if `< 1`), `--json` (bool, default `False`). Reject non-existent `--repo` with `exit 2`.
  - **Rule 11 enforcement**: skip every path ending in `.vi.md` before opening or counting any file.
  - **Epic range discovery**: parse recent `- **[YYYY-MM-DD] \`<slug>\`**:` entries from `.devtool/PROJECT_LEDGER.md` (up to `max_epics` most recent slugs). Map each slug to git commits touching `[<SLUG_UPPER>]` or merge commits `Merge epic/<slug>` (falling back when `PROJECT_LEDGER.md` has no entries to `git log --merges` filtered strictly to commit subjects matching `Merge epic/` so worker-pool `Merge slot` commits are excluded, capped at `max_epics`). `epics_analyzed` is the count of discovered epic units (up to `max_epics`; `0` on an empty repo).
  - **Comprehension Drift**: for each analyzed epic's commit set, collect changed paths using `git diff --name-only <m>^1 <m>` for merge commits (since `git show --name-only` on a 2-parent merge outputs empty paths unless `-m` / `^1` is used) and `git diff-tree --no-commit-id --name-only -r <c>` for regular commits. Flag a production file `p` (`project_charter.is_production_path(p, charter, is_test)` and not under `.devtool/`) as a `DriftHotspot(path, epics_touched, doc_updates)` when `len(touching_epics) >= drift_threshold` and `doc_updates == 0` (where `doc_updates` counts touching epics that also modified `README.md` or `docs/**` outside `docs/superpowers/**` and excluding `*.vi.md`).
  - **`ADR 0002` Telemetry**: scan `.devtool/epic/*/review_results.md` (matching analyzed epic slugs when present, else up to `max_epics` sorted epic directories, excluding `*.vi.md`) split into `^## Round\s+\d+` sections. Within each round section, read **only the first** `^- \*\*Position\*\*:\s*(\S+)` metadata line (ignoring repeated `Position:` lines inside trailing `Raw output:` fenced blocks) and parse finding severities from markdown table rows matching `^\|\s*\d+\s*\|\s*(Critical|Important|Minor)\s*\|` (not `[Critical]` bracket tags; construct `LFWH-HP-05` and `LFWH-ST-04` test fixtures in this exact markdown table format). Count rounds per epic (`avg_code_rounds`), epics/rounds where `pos == "oppose"` and `Critical` table-row count `== 0` (`unbacked_oppose_count`, `unbacked_oppose_rate = unbacked_oppose_epics / adr0002_epics` when `adr0002_epics > 0` else `0.0`), and Round `>= 2` table rows containing `[NEW_REGRESSION]` (`round2_new_regressions`).
  - **Task-Reviewer Signal**: scan `.devtool/epic/*/task_*.md` (excluding `*.vi.md`) and `review_audit_notes.jsonl` for analyzed epics to report `total_tasks`, `full_review_tasks`, and `non_blocking_observations`.
  - **Recommendations**:
    - For each `DriftHotspot`: append `Recommendation(action="TIGHTEN", area="comprehension_drift", detail=f"{path} changed in {count} epics with 0 docs/README updates")`.
    - If `unbacked_oppose_rate > 0.20`: append `Recommendation(action="TIGHTEN", area="unbacked_oppose_rate", detail=...)`.
    - If `round2_new_regressions > 0`: append `Recommendation(action="TIGHTEN", area="round2_new_regressions", detail=...)`.
    - When `epics_analyzed > 0` and no `TIGHTEN` items exist, emit zero `TIGHTEN` recommendations (or optional `HOLD` note; note `LFWH-EC-05` requires `recommendations=0` when `epics_analyzed == 0`, and `LFWH-ST-04` requires `status == "ok"` when `0` `TIGHTEN` recommendations exist and `status == "attention"` whenever `len(drift_hotspots) > 0` or any `TIGHTEN` recommendation exists).
  - Final text line: `TUNE: status=<ok|attention> epics_analyzed=<n> drift_hotspots=<k> recommendations=<r>` where `<r>` is the count of actionable recommendations (`0` on clean/empty runs).

## Definition of Done

- [x] `scripts/tune_lifecycle.py` detects Comprehension Drift hotspots (`>= drift_threshold` epic edits without `docs/**` or `README.md` updates) and computes `ADR 0002` two-round telemetry without mutating any repository file (V2) — exit 0, 9 passed
- [x] `tune_lifecycle.py` handles empty/legacy repositories cleanly (`epics_analyzed=0`, `status=ok`), skips `*.vi.md` unconditionally, and runs without error on read-only directories (V2) — exit 0, 9 passed
- [x] `tune_lifecycle.py` transitions from `status=ok` (`0` `TIGHTEN`) to `status=attention` (`TIGHTEN`) when `unbacked_oppose_rate > 0.20` or `round2_new_regressions > 0` (V2) — exit 0, 9 passed
- [x] Existing `ADR 0002` audit and production-classifier regression suites pass cleanly (V3) — exit 0, 19 passed
- [x] Lint, format, and type checks pass across all Allowed files (V4) — exit 0, ruff check/format + mypy clean
- [x] Assigned BDD scenarios pass with a fresh JUnit XML report at `build/test-results/lfwh-task-05.xml` (V5) — exit 0, 9 passed, XML written

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [lean_factory_workflow_hardening.md](../../epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)
- Rollback: Delete `scripts/tune_lifecycle.py` and `tests/test_lfwh_tune_integration.py`.
