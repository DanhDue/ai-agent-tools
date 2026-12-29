---
id: "task_06_impact_analysis_base_mode_and_hot_docs"
status: "done"
priority: "medium"
assignee: null
epic: "multi-epic-landing-queue"
dueDate: null
created: "2026-12-29T15:45:00+07:00"
modified: "2026-12-29T12:00:18Z"
completedAt: "2026-12-29T12:00:18Z"
labels: ["impact-analysis", "observability"]
order: "06"
review_tier: "standard"
---

# Task 06: Report base_mode and Classify Hot Shared Docs in check_code_impact.py

## Epic Reference

- **HLD**: [multi_epic_landing_queue.md](../../epic/multi_epic_landing_queue/multi_epic_landing_queue.md)
- **Source Spec**: [2026-12-29-multi-epic-landing-queue-design.md](../../epic/multi_epic_landing_queue/2026-12-29-multi-epic-landing-queue-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/multi_epic_landing_queue/bdd_scenarios.md)
- **Observations**: `#2538`

## Requirement Analysis

1. Update `DivergenceResult` (`skills/impact-analysis/resources/scripts/check_code_impact.py:98-105`) with additive fields:
   - `base_mode: str = "branch"` (`"pinned"` when `resolved_base` resolves to a raw commit SHA rather than a branch/tag ref, else `"branch"`).
   - `classified_files: dict[str, str] = field(default_factory=dict)` mapping each divergent file to `"hot_shared_doc"` or `"code"`.
2. Classify hot shared documentation paths deterministically (`docs/planning/**`, `CHANGELOG.md`, `.devtool/GATE_LEDGER.md`, `.devtool/PROJECT_LEDGER.md`, `.agents/contract_sync.json`, `*contract_brief*.md`) as `"hot_shared_doc"` and all other divergent files as `"code"`.
3. Render `base_mode` and file class labels in both JSON and Markdown (`format_markdown_report`, `L816-L860`) **without** suppressing `has_divergence` or changing exit code `1` when divergence exists.
4. Keep `resolve_base_ref()` (`L118-L132`) honoring explicit `--base-ref <pin_sha>` verbatim and computing `merge_base` against that exact commit.

## Impact Analysis & Blast Radius

- `skills/impact-analysis/resources/scripts/check_code_impact.py` (`L98-L105`: `DivergenceResult`, `L118-L190`: `resolve_base_ref` and `check_upstream_divergence`, `L816-L860`: `format_markdown_report`).
- Downstream regression suites: `skills/impact-analysis/resources/scripts/test_check_code_impact.py`, `tests/test_asdl_check_code_impact_integration.py`.

## Files

Allowed files:
- `skills/impact-analysis/resources/scripts/check_code_impact.py`
- `tests/test_mlq_impact_hot_docs_integration.py` (new)

Read-only context:
- `skills/impact-analysis/resources/scripts/test_check_code_impact.py`
- `tests/test_asdl_check_code_impact_integration.py`

## Decisions Already Made

- **Source (`skills/impact-analysis/resources/scripts/check_code_impact.py:118-190`)**: `resolve_base_ref` returns explicit `candidate` verbatim, and `check_upstream_divergence` runs `git merge-base HEAD <resolved_base>` and `git log <merge_base>..<resolved_base> -- <file_path>`. Treat symbolic `"HEAD"` and any ref matching `git show-ref --verify --quiet <ref>` (in addition to `refs/heads/<ref>`, `refs/remotes/<ref>`, and `refs/tags/<ref>`) as `"branch"`; classify as `"pinned"` only when all ref checks return non-zero while `git rev-parse --verify <ref>^{commit}` succeeds.
- **New contract (`check_code_impact.py`)**: Additive fields `base_mode` and `classified_files` never alter `has_divergence` or exit status `1`.

### BDD SCENARIOS

Covers: MLQ-HP-08, MLQ-EC-07

```gherkin
Scenario: [MLQ-HP-08] [Tier C - Integration] Impact checker reports base_mode and separates hot shared docs from code divergence
  Given an epic branch and a develop branch that moved on both docs/planning/backlog.md and src/core/service.py
  When check_code_impact.py --files docs/planning/backlog.md src/core/service.py --base-ref develop --format json runs
  Then the JSON report includes base_mode: "branch", classifies docs/planning/backlog.md as hot_shared_doc and src/core/service.py as code, keeps has_divergence: true, and still exits 1

Scenario: [MLQ-EC-07] [Tier C - Integration] Pinned SHA passed to check_code_impact reports base_mode pinned and ignores later base commits
  Given develop advanced on src/app.py after pin_sha
  When check_code_impact.py --files src/app.py --base-ref <pin_sha> --format json runs
  Then divergence.base_mode is "pinned", divergence.base_ref is <pin_sha>, and divergence.has_divergence is false
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_mlq_impact_hot_docs_integration.py::test_mlq_hp_08_hot_doc_classification_keeps_exit_1` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short tests/test_mlq_impact_hot_docs_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short skills/impact-analysis/resources/scripts/test_check_code_impact.py tests/test_asdl_check_code_impact_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff format --check skills/impact-analysis/resources/scripts/check_code_impact.py tests/test_mlq_impact_hot_docs_integration.py && ruff check skills/impact-analysis/resources/scripts/check_code_impact.py tests/test_mlq_impact_hot_docs_integration.py && mypy --ignore-missing-imports skills/impact-analysis/resources/scripts/check_code_impact.py tests/test_mlq_impact_hot_docs_integration.py` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mlq_impact_hot_docs_integration.py --junitxml=build/test-results/task_06_mlq.xml` | exit 0; results build/test-results/task_06_mlq.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- Any existing `test_check_code_impact.py` or `test_asdl_check_code_impact_integration.py` assertion fails unexpectedly.
- Hot-doc classification suppresses `has_divergence` or changes exit code `1`.
- Verification requires raising a size cap or weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: None (Wave 1)

## Definition of Done

- [x] `check_code_impact.py` emits `base_mode` (`"pinned"` vs `"branch"`) in JSON and Markdown reports (V1, V2, V5) — V1 exit 1 FAILED, V2 exit 0 25 passed, V5 exit 0 25 passed
- [x] Divergent files are classified as `hot_shared_doc` vs `code` without suppressing divergence or exit code `1` (V1, V2, V5) — V1 exit 1 FAILED, V2 exit 0 25 passed, V5 exit 0 25 passed
- [x] Regression suites and `TIER-B` checks pass cleanly (V3, V4) — V3 exit 0 15 passed, V4 exit 0 ruff format/check + mypy clean
- [ ] Human review of `task_06` diff completes (Gate 5)
