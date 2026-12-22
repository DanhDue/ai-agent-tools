---
id: "task_03_stage3_revise_links_and_readiness_gates"
status: "todo"
priority: "high"
assignee: null
epic: "tierc_provenance_done_gate_and_shift_left_replay"
dueDate: null
created: "2026-12-22T08:10:00+07:00"
modified: null
completedAt: null
labels: ["feature", "contract"]
order: "a03"
review_tier: "full"
---

# Task 03: Stage 3 Revise Heartbeat, `--check-only`, Paragraph-Scoped Links, Anchor Exemption & Readiness Gates

Epic: [tierc_provenance_done_gate_and_shift_left_replay](../epic/tierc_provenance_done_gate_and_shift_left_replay/tierc_provenance_done_gate_and_shift_left_replay.md)

## Requirement Analysis

Resolve seven mid-Stage-3 revision, link-rewriting, analyzer-scope, and readiness-gate defects (`#2191` heartbeat, `#2203`, `#2374`, `#2350`, `#2117`, `#2153`, and packaging staleness from `#2137`):

1. **`package_epic.py` Stage 3 heartbeat preservation, `--check-only`, errata heading guard, & `replay_proof.json` staleness (`#2191`, `#2203`, `#2137`)**:
   - Add `--check-only` CLI flag to `package_epic.py` (`L809-L840`): run full readiness (`check_epic_readiness.py`), HLD Spec Errata single-line bold-heading validation, and `replay_proof.json` staleness check without modifying `handoff.md`, HLD status, or heartbeat.
   - When `stage3_post_design` is `True` during `--revise` (`L797-L804`), read the existing epic heartbeat and preserve its active `stage` (e.g. `"Stage 3: ..."`) and slot records instead of overwriting with `"Stage 2: Packaged & Ready"`.
   - If `.devtool/epic/<epic_dir>/replay_proof.json` exists, check whether its `base_commit` is an ancestor-equal of `HEAD` for every path in the epic's `Allowed files`; emit a clear warning (or fail under `--strict-replay-proof`) when any Allowed file changed after `base_commit` (`#2137`).
2. **Paragraph-scoped backtick link rewriting in `sync_task_status.py` (`#2374`)**:
   - In `skills/dev-implementation/resources/scripts/sync_task_status.py` (`_transform_outside_inline_spans`, `L141-L152`), split `chunk` by blank-line paragraph boundaries (`\n\n`) before matching inline code spans so an unmatched backtick in one paragraph can never pair across paragraphs and expose inline code like `routers[action](call)` to `rewrite_mirror_links`.
3. **`done` task exemption from `check_surgical_anchors`, `MEASURE` unwritten-input check, & whole-package `dart analyze` warning in `check_task_contract.py` (`#2374`, `#2115`, `#2350`)**:
   - In `check_task_contract.py` (`check_task`, `L5465-L5466`), skip `check_surgical_anchors` when `allow_hist` is `True` (exempting `done` tasks during Stage 3 `--revise`).
   - Add a `--design` check flagging any `MEASURE` row whose command references an `Evidence files:` path not written by an earlier row and not tracked at `HEAD` (`#2115`).
   - In `check_task_contract.py --design`, warn when a `TIER-B` static-analysis row (e.g. `dart analyze`, `ruff`, `mypy`) passes a directory argument that contains only a subset of the task's `Allowed files` and holds gitignored generated files (`git check-ignore`, `#2350`).
4. **`contract_map.json` & `pr_impact` lockstep readiness gates in `check_epic_readiness.py` (`#2117`, `#2153`)**:
   - In `skills/dev-implementation/resources/scripts/check_epic_readiness.py` (`check_baseline`, `L1232-L1330`), when `.agents/contract_map.json` exists, intersect all task `Allowed files` with its mapped domains and fail unless a task's `Allowed files` includes `.agents/contract_sync.json` or `.agents/contract_map.json` (or HLD declares an explicit exemption).
   - When `.agents/quality/*-quality.json` or `.agents/quality/standards_catalog.json` defines `pr_impact` lockstep path pairs, fail readiness when an epic's planned `Allowed files` match a trigger glob without any planned file matching its counterpart glob (especially when the counterpart is in `Non-Goals`).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/package_epic.py`
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `tests/test_tpdr_revise_links_and_readiness_integration.py` (new)

Read-only context:
- `.devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/tierc_provenance_done_gate_and_shift_left_replay.md`
- `.devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/bdd_scenarios.md`
- `tests/test_ohk_revise_and_replay.py`
- `tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py`
- `tests/test_rpcph_readiness_traceability_and_baseline_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Splitting `_transform_outside_inline_spans` on `\n\n` matches CommonMark paragraph isolation while preserving multi-line inline spans within a single paragraph.
- `--check-only` lets orchestrators validate mid-Stage-3 amendments before committing, eliminating broken-errata extra commits.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/package_epic.py` (`883` lines): `package_epic` (`L575-L806`), `main` (`L809-L883`), plus new `_check_replay_proof_staleness` and new `_validate_errata_headings`.
  - `skills/dev-implementation/resources/scripts/sync_task_status.py` (`2761` lines): `transform_outside_code` (`L102-L138`), `_transform_outside_inline_spans` (`L141-L152`), `rewrite_mirror_links` (`L1498-L1525`).
  - `skills/dev-implementation/resources/scripts/check_task_contract.py` (`5767` lines): `check_surgical_anchors` (`L3276-L3310`), `check_task` (`L5330-L5478`), plus new `check_measure_evidence_ordering` and new `check_tier_b_dir_scope_warning`.
  - `skills/dev-implementation/resources/scripts/check_epic_readiness.py` (`1662` lines): `check_baseline` (`L1232-L1330`), plus new `_check_contract_map_coverage` and new `_check_pr_impact_lockstep`.
- **Downstream Callers**: `tests/test_ohk_revise_and_replay.py`, `tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py`, `tests/test_rpcph_readiness_traceability_and_baseline_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: TPDR-HP-03, TPDR-EC-03, TPDR-ST-03, TPDR-AR-03, TPDR-FR-03

```gherkin
Scenario: [TPDR-HP-03] [Tier C - Integration] package_epic --revise preserves Stage 3 heartbeat, --check-only validates without writes, and mirror links keep paragraph-scoped inline code intact
Given a temporary git repository with an active Stage 3 epic heartbeat ("Stage 3: Executing Wave 1") and a completed task containing an unmatched backtick in paragraph 1 and inline code "`routers[action](call)`" in paragraph 2
When "package_epic.py --check-only", "package_epic.py --revise --reason 'SE-01'", and "sync_task_status.py render" execute
Then "--check-only" exits 0 without modifying "handoff.md", "--revise" preserves "Stage 3: Executing Wave 1" in the heartbeat, and the rendered mirror keeps "`routers[action](call)`" verbatim

Scenario: [TPDR-EC-03] [Tier C - Integration] Done tasks are exempted from check_surgical_anchors and dart analyze whole-package dir triggers a gitignored-codegen warning
Given a temporary git repository with (a) a completed ("status: done") task touching a 250-line file without line anchors under "--allow-existing-done-new", and (b) an active Flutter task touching 2 files under "packages/core/lib/" with gitignored "packages/core/lib/generated/translations.g.dart" while running "fvm dart analyze packages/core/lib"
When "check_task_contract.py --design --allow-existing-done-new" executes
Then task (a) passes with 0 anchor errors and task (b) emits a warning recommending file-scoped "dart analyze" arguments

Scenario: [TPDR-ST-03] [Tier C - Integration] Mid-Stage-3 contract amendment passes readiness --post-design and package_epic --revise without rewinding Stage 3
Given a temporary git repository with Task 01 "status: done" (having created a "(new)" file), Task 02 "status: todo" amended with a new scenario, and an active Stage 3 heartbeat
When "package_epic.py --revise --reason 'Mid-Stage-3 amendment'" executes
Then "check_epic_readiness.py --post-design" exits 0, "handoff.md" updates its task/revision anchor, and the epic heartbeat remains in Stage 3

Scenario: [TPDR-AR-03] [Tier C - Integration] package_epic --check-only rejects wrapped errata headings and refuses to mutate handoff.md
Given a temporary git repository whose HLD contains a malformed multi-line wrapped Spec Errata bold heading
When "package_epic.py --check-only" runs
Then it exits non-zero reporting the malformed errata heading and leaves "handoff.md" untouched on disk

Scenario: [TPDR-FR-03] [Tier C - Integration] Mirror link rewriter recovers cleanly from unmatched backticks without failing R2 mirror parity
Given a temporary git repository with a task file containing an odd number of backticks in one paragraph followed by a code span "`routers[action](call)`" in the next paragraph
When "sync_task_status.py render" writes the mirror and "check_epic_readiness.py" checks R2 mirror parity
Then R2 passes with 0 findings and the mirror file matches the canonical task text after prefix normalization
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_revise_links_and_readiness_integration.py::test_tpdr_hp_03_revise_preserves_stage3_check_only_and_links` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_revise_links_and_readiness_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ohk_revise_and_replay.py tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py tests/test_rpcph_readiness_traceability_and_baseline_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/package_epic.py skills/dev-implementation/resources/scripts/sync_task_status.py skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_tpdr_revise_links_and_readiness_integration.py && ruff format --check skills/dev-implementation/resources/scripts/package_epic.py skills/dev-implementation/resources/scripts/sync_task_status.py skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_tpdr_revise_links_and_readiness_integration.py && mypy skills/dev-implementation/resources/scripts/package_epic.py skills/dev-implementation/resources/scripts/sync_task_status.py skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_tpdr_revise_links_and_readiness_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/tpdr-task-03.xml tests/test_tpdr_revise_links_and_readiness_integration.py` | exit 0; results build/test-results/tpdr-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/package_epic.py:575-883`)**:
  - Add `--check-only` and `--strict-replay-proof` flags to `main()`. When `--check-only` is set, run readiness + `_validate_errata_headings()` + `_check_replay_proof_staleness()` and return before mutating `handoff.md`, HLD, or heartbeat.
  - When `stage3_post_design` is `True`, preserve existing heartbeat `stage` from `_state_envelope` instead of writing `"Stage 2: Packaged & Ready"`.
- **Source (`skills/dev-implementation/resources/scripts/sync_task_status.py:141-152`)**:
  - Split `chunk` on `(\n[ \t]*\n)` preserving separators, and apply inline backtick span matching strictly inside each paragraph segment.
- **Source (`skills/dev-implementation/resources/scripts/check_task_contract.py:5465-5466`)**:
  - Guard `if design and not allow_hist: check_surgical_anchors(check, stem, text)`.

## Definition of Done

- [ ] `package_epic.py` preserves Stage 3 heartbeat on `--revise`, supports `--check-only`, validates single-line errata headings, and checks `replay_proof.json` staleness (V2, V3, V5)
- [ ] `sync_task_status.py` protects paragraph-scoped inline code spans during mirror link rewriting and passes R2 parity (V2, V5)
- [ ] `check_task_contract.py` exempts `done` tasks from `check_surgical_anchors`, flags unwritten `MEASURE` inputs, and warns on whole-package `dart analyze` dirs with gitignored codegen (V2, V5)
- [ ] `check_epic_readiness.py --baseline` enforces `contract_map.json` and `pr_impact` lockstep coverage (V2, V3, V5)
- [ ] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4)

## Dependencies & Blockers

- Blocked by: [Task 01](../epic/tierc_provenance_done_gate_and_shift_left_replay/task_01_tierc_provenance_and_c2_gating.md), [Task 02](../epic/tierc_provenance_done_gate_and_shift_left_replay/task_02_done_gate_measure_rerun_and_same_epic_scope.md)

## References & Rollback

- Rollback: revert the Task 03 commit.
