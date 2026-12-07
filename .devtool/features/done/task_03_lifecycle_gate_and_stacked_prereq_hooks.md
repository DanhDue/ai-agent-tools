---
id: "task_03_lifecycle_gate_and_stacked_prereq_hooks"
status: "done"
priority: "high"
assignee: null
epic: "full-auto-mode-skills"
dueDate: null
created: "2026-12-08T00:55:00+07:00"
modified: "2026-12-07T19:58:54Z"
completedAt: "2026-12-07T19:58:54Z"
review_tier: "full"
labels: ["lifecycle", "worktree", "contract"]
order: "b01"
---

# Task 03: Wire Automated Gate 1/2 Stamping, Heartbeat Badges, Arbiter Briefs, and Stacked Prerequisite Checks

Epic: [full_auto_mode_skills](../../epic/full_auto_mode_skills/full_auto_mode_skills.md)

## Requirement Analysis

Extend `scripts/resume_context.py` and `skills/dev-implementation/resources/scripts/sync_task_status.py` to integrate conditionally with `scripts/full_auto_mode.py` while keeping disarmed behavior 100% unchanged:
1. Validate `--gate 1|2 --by full-auto` against `enforce_ttl_or_halt` and bound `is_full_auto_armed(root, epic_slug, allow_stage1_wildcard=False)` (failing closed with exit `2` when disarmed, expired, unbound wildcard, missing `[FULL-AUTO]` in `--approved`, or missing Gate 1 spec file on disk).
2. Prefix `[FULL-AUTO] ` onto heartbeat status strings in `record_state` while armed, and append the Role 2.1 Circuit-Breaker Arbiter JSON contract to `--emit-prompt brief --brief-role fix-planner` while armed.
3. Add `--allow-gate4-worktree` to `sync_task_status.py check-prereqs` so dependent stacked epics (`Depends on epic: <prereq_1>[, <prereq_2>, ...]`) require certification for every unlanded prerequisite (even when inherited task files already carry `status: "done"`), validating `.worktrees/<prereq>` with all tasks `done`, clean non-bookkeeping working tree, and `build/quality/gate4_receipt.json` carrying `profile == "epic"`, `status == "PASS"` (`verify_polyglot_registry.py:2711`), `gate4_complete is True`, and `repository_sha == HEAD`.

## Files

Allowed files:
- `scripts/resume_context.py`
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `tests/test_fam_lifecycle_hooks.py` (new)

Read-only context:
- `.devtool/epic/full_auto_mode_skills/full_auto_mode_skills.md`
- `.devtool/epic/full_auto_mode_skills/bdd_scenarios.md`
- `scripts/full_auto_mode.py`
- `scripts/test_resume_context.py`
- `tests/test_gate_approval_ledger.py`
- `skills/dev-implementation/resources/scripts/test_sync_task_status.py`
- `skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Enforcing Producer–Validator Invariant Symmetry across `full_auto_mode.py`, `resume_context.py`, and `sync_task_status.py` guarantees `--by full-auto` and `--allow-gate4-worktree` can never be abused to bypass human gates or prerequisite checks when Full Auto Mode is off, expired, or looking at a stale/PR-only Gate 4 receipt.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/resume_context.py` (`L1088-L1185`, `L1553-L1746`, `L3705-L3760`, `L3900-L4180`): import/load `scripts/full_auto_mode.py`, guard `--by full-auto` on `--gate` (`1` and `2` only; exit `2` when disarmed/expired/wildcard/missing `[FULL-AUTO]`/missing spec file), prefix `"[FULL-AUTO] "` on heartbeat status when armed, append Role 2.1 Arbiter schema note on `fix-planner` brief emission when armed, and format `scripts/resume_context.py` with `ruff format`.
  - `skills/dev-implementation/resources/scripts/sync_task_status.py` (`L1522-L1559`, `L1802-L1808`, `L1926-L1941`): add `allow_gate4_worktree: bool = False` keyword parameter to `check_epic_prerequisites` and `--allow-gate4-worktree` CLI flag to `check-prereqs`.
  - `tests/test_fam_lifecycle_hooks.py` (new): integration suite covering `FAM-HP-02`, `FAM-ST-02`, `FAM-FR-02`, plus CLI verification of `FAM-EC-02` pre/post `bind-epic`.
- **Downstream Callers**: `scripts/test_resume_context.py`, `tests/test_gate_approval_ledger.py`, `skills/dev-implementation/resources/scripts/test_sync_task_status.py`, `skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py`.
- **Cross-Platform Bridges**: `.devtool/GATE_LEDGER.md`, `.devtool/state/<slug>.heartbeat.json`, and `build/quality/gate4_receipt.json`.
- **Target Coverage Threshold**: >= 90% on new hook functions and 100% on fail-closed `--by full-auto` and `--allow-gate4-worktree` rejection branches.

### BDD SCENARIOS

Covers: FAM-HP-02, FAM-ST-02, FAM-FR-02

```gherkin
Scenario: [FAM-HP-02] [Tier C - Integration] Armed lifecycle stamps Gate 1 and Gate 2 with --by full-auto, prefixes heartbeats, and unlocks Gate-4-certified stacked prerequisites
Given Full Auto Mode is armed for target_epics ["playlist-core", "album-playback"] where "playlist_core" has an approved spec file on disk and a linked worktree ".worktrees/playlist_core" on branch "epic/playlist-core" with HLD Status "In Progress", all tasks status "done", and "build/quality/gate4_receipt.json" certified with profile "epic", status "PASS", gate4_complete True, and repository_sha matching HEAD of ".worktrees/playlist_core"
When "resume_context.py --gate 1 --epic playlist-core --by full-auto --approved '[FULL-AUTO] Spec verified'" and "resume_context.py --state --epic playlist-core --status 'Implementing Wave 1'" run, followed by "sync_task_status.py check-prereqs album_playback --allow-gate4-worktree" for dependent epic "album_playback" ("Depends on epic: playlist_core")
Then GATE_LEDGER.md records Gate 1 for "playlist-core" approved by "full-auto", the heartbeat status for "playlist-core" equals "[FULL-AUTO] Implementing Wave 1", and "check-prereqs album_playback --allow-gate4-worktree" exits 0 printing "0 unfinished prerequisites"

Scenario: [FAM-ST-02] [Tier C - Integration] Manual /full-auto-off disarms mid-run immediately while preserving recorded Decision Ledgers for audit
Given Full Auto Mode is armed for "playlist-core" with one logged decision "FAD-01" in "full_auto_decisions.playlist-core.jsonl"
When "d3nexus full-auto off --reason 'Operator requested interactive review'" executes
Then "d3nexus full-auto status --json" reports armed False and disarmed_reason "Operator requested interactive review", subsequent "resume_context.py --gate 2 --epic playlist-core --by full-auto" exits 2, and "full_auto_decisions.playlist-core.jsonl" retains "FAD-01" intact

Scenario: [FAM-FR-02] [Tier C - Integration] Stacked check-prereqs --allow-gate4-worktree requires certification even when inherited tasks are done and fails closed on missing, pr-only, or stale receipts
Given dependent epic "album_playback" ("Depends on epic: playlist_core") where prerequisite "playlist_core" has HLD Status "In Progress" and inherited task files already marked status "done" in both root and ".worktrees/playlist_core"
When "sync_task_status.py check-prereqs album_playback --allow-gate4-worktree" runs under (a) Full Auto Mode disarmed, (b) armed with missing "gate4_receipt.json", (c) armed with "gate4_receipt.json" having profile "pr" and status "PASS", or (d) armed with profile "epic" and status "PASS" but a new commit moved ".worktrees/playlist_core" HEAD past receipt "repository_sha"
Then all four invocations exit 1 reporting prerequisite "playlist_core" is not certified (never bypassed by inherited task "done" frontmatter)
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_lifecycle_hooks.py::test_fam_hp_02_armed_gate_stamping_heartbeat_prefix_and_stacked_prereq` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_lifecycle_hooks.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 scripts/test_resume_context.py tests/test_gate_approval_ledger.py skills/dev-implementation/resources/scripts/test_sync_task_status.py skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/resume_context.py skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_fam_lifecycle_hooks.py && ruff format --check scripts/resume_context.py skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_fam_lifecycle_hooks.py && mypy scripts/resume_context.py skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_fam_lifecycle_hooks.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/fam_task_03.xml tests/test_fam_lifecycle_hooks.py` | exit 0; results build/test-results/fam_task_03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/resume_context.py` `L1088-L1185`, `L1553-L1746`, `L3705-L3755`; `sync_task_status.py` `L1522-L1559`, `L1802-L1808`, `L1926-L1941`)**: `resume_context.py` accepts `--by` (default `"developer"`) on `--gate 1..5`; `validate_gate1_confirmation` rejects bare replies on Gate 1. `check_epic_prerequisites(root: Path, epic_dir: str) -> list[str]` checks HLD `Status: Done` or all `.devtool/epic/<p_dir>/task_*.md` having `status == "done"` in `root`. Run `ruff format scripts/resume_context.py` so pre-existing formatting hunks in `resume_context.py` pass `ruff format --check` in `V4`.
- **New contract**:
  - When `--by` normalized (`by.strip().lower()`) equals `"full-auto"`:
    - Reject `--gate 5` (Gate 5 is strictly human-only; exit `2`).
    - On `--gate 1` or `--gate 2`, call `expired_halted, _ = full_auto_mode.enforce_ttl_or_halt(root, epic_slug)` **before** branching on `is_full_auto_armed` (exiting `2` immediately if `expired_halted` is `True`), then check `full_auto_mode.is_full_auto_armed(root, epic_slug, allow_stage1_wildcard=False)`; if not armed, print clear error to `stderr` and exit `2`.
    - Require `"[FULL-AUTO]"` in `approved` text (exit `2` if missing).
    - On `--gate 1 --by full-auto`, verify a matching spec Markdown file (`*<slug_or_dir>*.md` or `*-design.md`) exists inside `.devtool/epic/<variant>/` or `docs/superpowers/specs/` (exit `2` if missing).
  - In `record_state`, when `full_auto_mode.is_full_auto_armed(root, epic_slug, allow_stage1_wildcard=True)` is `True` and `status` does not start with `"[FULL-AUTO]"`, prefix `status = f"[FULL-AUTO] {status}"` on the heartbeat update so `check-tasks` displays `[FULL-AUTO]` while armed.
  - In `sync_task_status.py::check_epic_prerequisites(root, epic_dir, *, allow_gate4_worktree: bool = False)`:
    - Separate `hld_is_done` (HLD `- **Status**:` starts with `"done"`) from legacy task-only completion (`sync_task_status.py:1548`).
    - When `allow_gate4_worktree` is `False`: keep legacy behavior unchanged (`hld_is_done` OR all tasks `status == "done"`).
    - When `allow_gate4_worktree` is `True`: only `hld_is_done` counts as already landed without a receipt! Whenever `hld_is_done` is `False` (an unlanded stacked prerequisite, even if inherited `task_*.md` files already have `status == "done"`!), resolve `target_slug = find_epic_slug(root, epic_dir) or sanitize_slug(epic_dir)` and unconditionally require all four checks:
      1. `expired, _ = full_auto_mode.enforce_ttl_or_halt(root, target_slug)` is `False` and `full_auto_mode.is_full_auto_armed(root, target_slug)` is `True`;
      2. Worktree directory `<primary_root>/.worktrees/<p_dir>` (matching `p_dir` or hyphen/underscore variant) exists;
      3. Every `task_*.md` in `<wt>/.devtool/epic/<p_dir>/` (or `<wt>/.devtool/features/done/` matching `<p_slug>`) has `status == "done"`; and
      4. `<wt>/build/quality/gate4_receipt.json` parses as JSON with `gate4_complete is True`, `str(status).upper() == "PASS"` (`verify_polyglot_registry.py:2711`), `str(profile).lower() == "epic"`, and `repository_sha == git -C <wt> rev-parse HEAD` (and `git -C <wt> status --porcelain` ignoring `_bookkeeping_paths` is clean). If any check fails, append `"prerequisite epic '<p_dir>' is not Done or Gate-4-certified"` to `blockers`.

## Definition of Done

- [x] `resume_context.py` enforces `--gate 1|2 --by full-auto` preconditions, prefixes `[FULL-AUTO]` onto armed heartbeats, and emits Arbiter brief instructions when armed (V2, V5) — Verified PASS (7 passed in `tests/test_fam_lifecycle_hooks.py`)
- [x] `sync_task_status.py check-prereqs --allow-gate4-worktree` verifies armed SHA-bound `epic` Gate 4 receipts and fails closed on disarmed, `pr`-profile, or SHA-drifted worktrees (V2, V5) — Verified PASS (7 passed in `tests/test_fam_lifecycle_hooks.py`)
- [x] All 3 assigned scenarios (`FAM-HP-02`, `FAM-ST-02`, `FAM-FR-02`) pass in `tests/test_fam_lifecycle_hooks.py` with JUnit XML written to `build/test-results/fam_task_03.xml` (V2, V5) — Verified PASS (`build/test-results/fam_task_03.xml` generated, exit 0)
- [x] Downstream `resume_context`, `gate_approval_ledger`, `sync_task_status`, and `inter_epic_dependencies` regression suites and `TIER-B` static checks pass with exit 0 (V3, V4) — Verified PASS (V3 111 passed; V4 `ruff check`, `ruff format --check`, `mypy`, `scripts/verify.sh --static-only --quiet` exit 0)

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/full_auto_mode_skills/task_01_full_auto_state_and_decision_ledger.md).

## References & Rollback

- Reference HLD: [full_auto_mode_skills.md](../../epic/full_auto_mode_skills/full_auto_mode_skills.md)
- Rollback: Revert changes to `scripts/resume_context.py` and `skills/dev-implementation/resources/scripts/sync_task_status.py`, and delete `tests/test_fam_lifecycle_hooks.py`.
