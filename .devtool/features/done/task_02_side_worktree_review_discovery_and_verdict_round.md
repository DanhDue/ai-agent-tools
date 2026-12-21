---
id: "task_02_side_worktree_review_discovery_and_verdict_round"
status: "done"
priority: "high"
assignee: null
epic: "tasks_dashboard_parallel_telemetry_and_timing"
dueDate: null
created: "2026-12-21T13:30:00+07:00"
modified: "2026-12-21T07:28:00Z"
completedAt: "2026-12-21T07:28:00Z"
labels: ["architecture", "telemetry"]
order: "a2"
review_tier: "full"
---

# Task 2: Linked Side-Worktree Review Discovery and Default Latest Verdicted Round

Epic: [tasks_dashboard_parallel_telemetry_and_timing](../../epic/tasks_dashboard_parallel_telemetry_and_timing/tasks_dashboard_parallel_telemetry_and_timing.md)

## Requirement Analysis

Close observation `#2265` (`LCD-2`):

1. Expand review checkout-root discovery in `skills/check-tasks/resources/scripts/tasks_server.py` (`_build_epic_review_roots`) and `skills/check-tasks/resources/scripts/check_tasks.py` (`build_epic_pipeline_telemetry` / `principal_review.md` & `review_results.md` lookup) to include linked worktrees matching `_worktree_matches_slug` or holding untracked/modified review files against `HEAD`, ranking candidate files by content first (highest verdicted round, then highest available round, `mtime` tie-break) so stale tracked copies in freshly checked-out unrelated worktrees never shadow newer rounds.
2. Update `parse_review_results` in `tasks_server.py` so that when `target_round is None` and the filename does not pin a round, it defaults to the **highest round number holding a completed verdict** across both inline `## Round N` headings and sibling `*_round_N.md` files (falling back to the highest available round when no round holds a verdict).
3. Update pinned test `tests/test_cehm_history_aggregator.py:L412` (`mixed_epic`) where default round shifts from `1` (`🔴 REVISE`) to `2` (`🟢 LGTM`).

## Files

Allowed files:
- `skills/check-tasks/resources/scripts/tasks_server.py`
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `tests/test_cehm_history_aggregator.py` (amend) — TDPT-HP-03 changes default round on mixed_epic from Round 1 to latest verdicted Round 2
- `tests/test_cqra_review_action_e2e.py` (amend) — TDPT-HP-03 changes default review round in test_cqra_hp_05 from Round 1 to latest verdicted round
- `tests/test_cehm_e2e_cdp.py` (amend) — TDPT-HP-03 changes default review round in multi-round history fixture from Round 1 to latest verdicted round
- `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py` (new)

Read-only context:
- `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/tasks_dashboard_parallel_telemetry_and_timing.md`
- `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/bdd_scenarios.md`
- `tests/test_check_tasks_server.py`

## Design Rationale & Applicable Skills

- Applicable skills: `d3nexus:python-quality-check`, `d3nexus:test-driven-development`, `d3nexus:verification-before-completion`.
- Selecting the freshest review file across linked worktrees + main checkout ensures side-worktree reviews are immediately visible without stale worktrees shadowing newer main-branch commits, while including all discovered candidate paths in `_REVIEW_PARSE_CACHE` `watch_sigs` preserves cache correctness (`LCD-2`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/check-tasks/resources/scripts/tasks_server.py`: `_build_epic_review_roots` (`L726-L742`), `_collect_review_candidates` (`L792-L832`), `parse_review_results` (`L1212-L1390`)
  - `skills/check-tasks/resources/scripts/check_tasks.py`: `build_epic_pipeline_telemetry` (`L3435-L3455`, `L4011-L4095`)
  - `tests/test_cehm_history_aggregator.py`: `test_cehm_hp_03_history_endpoint_multi_round_reviews` (`L360-L420`)
- **Downstream Callers**: `tests/test_check_tasks_server.py`, `tests/test_cehm_history_aggregator.py`, `tests/test_cqra_review_action_e2e.py`, `tests/test_check_tasks_harvester.py`
- **Cross-Platform Bridges**: None
- **Target Coverage Threshold**: >= 85% on modified functions

### BDD SCENARIOS

Covers: TDPT-HP-03, TDPT-EC-01


```gherkin
Scenario: [TDPT-HP-03] [Tier C - Integration] Side-worktree review files are discovered and parse_review_results defaults to the latest verdicted round
  Given a git repository with a detached side worktree ".worktrees/beta_epic_review_side" holding ".devtool/epic/beta_epic/principal_review.md"
  And the side-worktree "principal_review.md" contains "## Round 1" with verdict "🔴 REVISE" and "## Round 2" with verdict "🟢 LGTM"
  And the main checkout does not yet contain "principal_review.md"
  When tasks_server.parse_review_results(repo, active_epic="beta_epic", kind="principal") is called without target_round
  Then result["present"] is True
  And result["round"] == 2
  And result["available_rounds"] == [1, 2]
  And "LGTM" is in result["verdict"]
  And check_tasks.build_epic_pipeline_telemetry locates the same side-worktree review file

Scenario: [TDPT-EC-01] [Tier C - Integration] Unverdicted Round 1 is skipped, stale checked-out worktree copies do not shadow higher rounds, and side-worktree writes invalidate the parse cache
  Given a repository with ".devtool/epic/ec_rev/principal_review.md" containing "## Round 1" with no verdict line and "## Round 2" with "- **Overall Verdict**: 🟢 LGTM"
  And a freshly created unrelated worktree holding a stale tracked Round 1 copy with a newer filesystem mtime
  And a second epic "ec_empty" with "## Round 1" and "## Round 2" both having no verdict line
  When tasks_server.parse_review_results runs without target_round on both epics
  Then "ec_rev" returns round == 2 and verdict containing "LGTM" despite the unrelated worktree's newer mtime
  And "ec_empty" returns round == 2 and verdict == "UNKNOWN"
  And passing target_round=1 on "ec_rev" still returns round == 1 explicitly
  And after priming the cache from root while a clean non-slug-matching detached worktree already exists, writing a new Round 3 verdict in-place inside that pre-existing detached worktree is returned on the very next parse_review_results call
```

#### Scenario: [TDPT-HP-03] [Tier C - Integration] Side-worktree review files are discovered and parse_review_results defaults to the latest verdicted round

```gherkin
Given a git repository with a detached side worktree ".worktrees/beta_epic_review_side" holding ".devtool/epic/beta_epic/principal_review.md"
And the side-worktree "principal_review.md" contains "## Round 1" with verdict "🔴 REVISE" and "## Round 2" with verdict "🟢 LGTM"
And the main checkout does not yet contain "principal_review.md"
When tasks_server.parse_review_results(repo, active_epic="beta_epic", kind="principal") is called without target_round
Then result["present"] is True
And result["round"] == 2
And result["available_rounds"] == [1, 2]
And "LGTM" is in result["verdict"]
And check_tasks.build_epic_pipeline_telemetry locates the same side-worktree review file
```

#### Scenario: [TDPT-EC-01] [Tier C - Integration] Unverdicted Round 1 is skipped, stale checked-out worktree copies do not shadow higher rounds, and side-worktree writes invalidate the parse cache

```gherkin
Given a repository with ".devtool/epic/ec_rev/principal_review.md" containing "## Round 1" with no verdict line and "## Round 2" with "- **Overall Verdict**: 🟢 LGTM"
And a freshly created unrelated worktree holding a stale tracked Round 1 copy with a newer filesystem mtime
And a second epic "ec_empty" with "## Round 1" and "## Round 2" both having no verdict line
When tasks_server.parse_review_results runs without target_round on both epics
Then "ec_rev" returns round == 2 and verdict containing "LGTM" despite the unrelated worktree's newer mtime
And "ec_empty" returns round == 2 and verdict == "UNKNOWN"
And passing target_round=1 on "ec_rev" still returns round == 1 explicitly
And after priming the cache from root while a clean non-slug-matching detached worktree already exists, writing a new Round 3 verdict in-place inside that pre-existing detached worktree is returned on the very next parse_review_results call
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `pytest -q --tb=short tests/test_tdpt_review_worktree_and_sdd_plans_integration.py::test_tdpt_hp_03_side_worktree_review_discovery_and_latest_verdict` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `pytest -q --tb=short tests/test_tdpt_review_worktree_and_sdd_plans_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `pytest -q --tb=short tests/test_check_tasks_server.py tests/test_cehm_history_aggregator.py tests/test_cqra_review_action_e2e.py tests/test_check_tasks_harvester.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff format --check skills/check-tasks/resources/scripts/tasks_server.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_cehm_history_aggregator.py tests/test_cqra_review_action_e2e.py tests/test_cehm_e2e_cdp.py tests/test_tdpt_review_worktree_and_sdd_plans_integration.py && ruff check skills/check-tasks/resources/scripts/tasks_server.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_cehm_history_aggregator.py tests/test_cqra_review_action_e2e.py tests/test_cehm_e2e_cdp.py tests/test_tdpt_review_worktree_and_sdd_plans_integration.py && mypy skills/check-tasks/resources/scripts/tasks_server.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_cehm_history_aggregator.py tests/test_cqra_review_action_e2e.py tests/test_cehm_e2e_cdp.py tests/test_tdpt_review_worktree_and_sdd_plans_integration.py` | exit 0 | — |
| V5 | TIER-C | `pytest -q --tb=short tests/test_tdpt_review_worktree_and_sdd_plans_integration.py --junitxml=build/test-results/task_02.xml` | exit 0; results build/test-results/task_02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or
  Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source** (`tasks_server.py:L726-L742`): `_build_epic_review_roots` currently checks only `repo_dir / ".worktrees" / v` for exact `_epic_slug_variants(active_epic)` and `repo_dir`.
- **Source** (`tasks_server.py:L1318-L1326`): `parse_review_results` currently picks `result["available_rounds"][0]` when `target_round is None`.
- **New contract (`LCD-2`)**:
  - `_build_epic_review_roots` includes exact slug-variant worktrees, linked worktrees from `check_tasks.scan_worktrees(repo_dir)` matching `_worktree_matches_slug`, and any other linked worktree where the epic's review file is untracked or modified relative to `HEAD` (checked via `git -C <wt> status --porcelain -- <rel_epic_dir>`), plus `repo_dir`.
  - Across all existing candidate review files (in both `tasks_server.py` and `check_tasks.py:L4045-L4085`), rank candidates by content first: `(max_verdicted_round, max_available_round, stat().st_mtime)` so freshly checked-out stale tracked copies in unrelated worktrees never beat higher verdicted rounds.
  - Add `_has_completed_verdict(text: str) -> bool` checking the existing verdict regex and rejecting empty or placeholder values (`unknown`, `pending`, `none`, `tbd`, `n/a`, `-`, `—`).
  - When `target_round is None` and `m_file_round is None`, evaluate every round across `parsed_rounds` and sibling `*_round_N.md` files; select `max(verdicted_rounds)` if non-empty, else `max(available_rounds)`. If the selected round resides in a sibling `*_round_N.md` file, load `round_content` from that sibling file.
  - In `_REVIEW_PARSE_CACHE` `watch_sigs`, watch **every** path returned by `_collect_review_candidates` (existing or not), all discovered sibling round files, `<git-common-dir>/worktrees` and `repo_dir / ".worktrees"` directory signatures, **and** stat-only (zero git calls) the `.devtool/epic/<variant>/` directory plus `principal_review.md` / `review_results.md` paths of **every** linked worktree returned by `scan_worktrees(repo_dir)` that contains `.devtool/epic/<variant>/` — even when that worktree was clean and excluded from selected roots at cache-prime time — so an in-place review write in a pre-existing detached side worktree invalidates the cache immediately.

## Definition of Done

- [x] Linked and suffixed side-worktree review files are discovered by `tasks_server.py` and `check_tasks.py` (V2, V5) — V2 exit 0, 17 passed; V5 exit 0, junit written
- [x] `parse_review_results` defaults to the latest round with a completed verdict and falls back cleanly when all rounds are unverdicted (V2, V5) — V2 exit 0, 17 passed; V5 exit 0
- [x] Pinned assertion in `tests/test_cehm_history_aggregator.py` updated and all regression suites pass (V3) — V3 exit 0, 65 passed, 15 subtests passed; `test_cqra_review_action_e2e.py` 13 passed, `test_cehm_e2e_cdp.py` 1 passed
- [x] `ruff format --check`, `ruff check`, and `mypy` pass across all Allowed files (V4) — exit 0; 6 files formatted, ruff clean, mypy no issues in 6 source files

## Dependencies & Blockers

None (Wave 1 parallel task — zero file overlap with Task 01).

## References & Rollback

- Spec: `.devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/2026-12-21-tasks-dashboard-parallel-telemetry-and-timing-design.md`
- Rollback: Revert this task's commit to restore exact-slug worktree matching and Round 1 default selection.
