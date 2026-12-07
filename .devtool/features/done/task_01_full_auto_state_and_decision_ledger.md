---
id: "task_01_full_auto_state_and_decision_ledger"
status: "done"
priority: "high"
assignee: null
epic: "full-auto-mode-skills"
dueDate: null
created: "2026-12-08T00:55:00+07:00"
modified: "2026-12-07T19:07:54Z"
completedAt: "2026-12-07T19:07:54Z"
review_tier: "full"
labels: ["architecture", "concurrency", "state"]
order: "a01"
---

# Task 01: Implement Lock-Safe Full Auto Mode State Engine, Pivot Key Resolver, and Decision Ledger CLI

Epic: [full_auto_mode_skills](../../epic/full_auto_mode_skills/full_auto_mode_skills.md)

## Requirement Analysis

Create `scripts/full_auto_mode.py` and register `"full-auto"` in `bin/d3nexus` to manage lock-safe Full Auto Mode state (`<primary_root>/.devtool/state/full_auto_mode.json`) and Role 2.1 Circuit-Breaker Decision Ledgers (`<primary_root>/.devtool/state/full_auto_decisions.<safe_slug>.jsonl`) across primary checkouts and linked `.worktrees/` checkouts. Enforce a single shared `fcntl.flock` (`.devtool/state/.full_auto.lock`), Stage 1 wildcard containment (`bind-epic`), line-shift-resilient `(file_path, symbol_or_category)` `compute_pivot_key` resolution, clean `TTL_EXPIRED` Hard-Halts (`enforce_ttl_or_halt`), monotonic `FAD-<NN>` allocation, atomic `bind-sha` updates, deterministic `complete-epic` auto-disarm, and `render-report` (including partial-queue recovery for completed parent epics).

## Files

Allowed files:
- `scripts/full_auto_mode.py` (new)
- `bin/d3nexus`
- `tests/test_fam_state_and_ledger.py` (new)

Read-only context:
- `.devtool/epic/full_auto_mode_skills/full_auto_mode_skills.md`
- `.devtool/epic/full_auto_mode_skills/bdd_scenarios.md`
- `scripts/_state_envelope.py`
- `scripts/_bookkeeping_paths.py`
- `tests/test_phase3_watchdog_se12_and_c7.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check` (Python 3 stdlib only, zero external runtime dependencies).
- Storing both `full_auto_mode.json` and `full_auto_decisions.<safe_slug>.jsonl` under `<primary_root>/.devtool/state/` (resolved via `git rev-parse --path-format=absolute --git-common-dir`) satisfies the Linked-Worktree Clean-Parent Invariant and `_bookkeeping_paths.py` `ALWAYS_EXEMPT` dirty-tree rules automatically.
- Serializing `on`, `bind-epic`, `off`, `log-decision`, `bind-sha`, `record_pivot_attempt`, `consume_arbiter_extra_round`, and `complete-epic` through one exclusive `fcntl.flock` on `.devtool/state/.full_auto.lock` prevents duplicate `FAD-XX` IDs and lost SHA updates under multi-slot concurrency.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/full_auto_mode.py` (new): implement primary-root resolution, shared `.full_auto.lock`, `arm_full_auto`, `bind_stage1_epic`, `disarm_full_auto`, `is_full_auto_armed`, `enforce_ttl_or_halt`, purely structural `compute_pivot_key` (zero source-file reads), `resolve_stacked_base_for_epic` (single- and multi-parent ancestry & synthetic base merge), `record_pivot_attempt`, `consume_arbiter_extra_round`, `log_decision`, `bind_decision_sha`, `complete_epic`, `render_decisions_report`, and CLI `main()`.
  - `bin/d3nexus` (`L12-L38`): add `"full-auto": "scripts/full_auto_mode.py"` to `SUBCOMMANDS` in alphabetical order and format `bin/d3nexus` with `ruff format`.
  - `tests/test_fam_state_and_ledger.py` (new): unit and subcutaneous multi-process/worktree tests covering `FAM-HP-01`, `FAM-EC-01`, `FAM-EC-02`, `FAM-ST-01`, `FAM-AR-01`, and `FAM-FR-01`.
- **Downstream Callers**: `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_bookkeeping_paths.py`, `tests/test_rsdh_state_envelope.py`.
- **Cross-Platform Bridges**: CLI `d3nexus full-auto` and Python API consumed by `resume_context.py`, `sync_task_status.py`, and `lifecycle_runner.py` in Wave 2.
- **Target Coverage Threshold**: >= 90% across `scripts/full_auto_mode.py`, 100% on lock serialization, wildcard rejection, `compute_pivot_key` line-shift stability, and `TTL_EXPIRED` disarm paths.

### BDD SCENARIOS

Covers: FAM-HP-01, FAM-EC-01, FAM-EC-02, FAM-ST-01, FAM-AR-01, FAM-FR-01

```gherkin
Scenario: [FAM-HP-01] [Tier C - Integration] Arming Full Auto Mode resolves primary repo state across linked worktrees and records monotonic Role 2.1 decisions
Given a Git repository with primary checkout root and a linked epic worktree at ".worktrees/playlist_core" on branch "epic/playlist-core"
When "d3nexus full-auto on --epics playlist-core,album-playback --base main --for 12" runs from the primary root and "d3nexus full-auto log-decision --epic playlist-core" runs twice from inside ".worktrees/playlist_core" with Role 2.1 payloads followed by "bind-sha" on "FAD-01" with commit "a1b2c3d4"
Then "<primary_root>/.devtool/state/full_auto_mode.json" has armed equal to True and target_epics equal to ["playlist-core", "album-playback"] while ".worktrees/playlist_core" has zero untracked git-dirty tracked files
And "<primary_root>/.devtool/state/full_auto_decisions.playlist-core.jsonl" contains two records with decision_id values "FAD-01" (applied_commit_sha "a1b2c3d4") and "FAD-02", and "render-report --epics playlist-core" outputs a Markdown section titled "## Autonomous Circuit-Breaker Decisions" containing both FAD IDs and Role 2.1 rationales

Scenario: [FAM-EC-01] [Tier C - Integration] Line-shifted FIX_LOOP with Role 2.1 structural symbol or category maps to identical pivot_key without Role 2.2 source reads
Given Round 2 Role 2.1 Arbiter returned symbol "reduce_shuffle_queue" for reported_location "src/playlist/queue_reducer.py:142" and recorded 1 Root-Cause Pivot (with no "src/playlist/queue_reducer.py" file needed on disk for structural normalization)
When Round 3 reports "[INCOMPLETE_FIX]" at shifted reported_location "src/playlist/queue_reducer.py:168" with Role 2.1 symbol "reduce_shuffle_queue" (and a non-symbol Markdown target "docs/spec.md:10" vs "docs/spec.md:45" with category "CONTRACT_SCHEMA_VIOLATION")
Then compute_pivot_key performs zero filesystem reads of "src/" or "tests/", resolves both Python targets to "src/playlist/queue_reducer.py::reduce_shuffle_queue" and both Markdown targets to "docs/spec.md::CONTRACT_SCHEMA_VIOLATION", and record_pivot_attempt returns (False, 1) triggering PIVOT_EXHAUSTED_FIX_LOOP

Scenario: [FAM-EC-02] [Tier C - Integration] Stage 1 wildcard bootstrap blocks Gate 1 stamping and cross-epic leakage until bind-epic locks the concrete slug
Given Full Auto Mode is armed via "d3nexus full-auto on --stage1-bootstrap" with target_epics equal to [] and bootstrap_stage1_wildcard equal to True
When an unrelated epic "other-epic" queries is_full_auto_armed(root, "other-epic") or "resume_context.py --gate 1 --epic new-audio-epic --by full-auto --approved '[FULL-AUTO] Spec verified'" runs before "bind-epic", and then "d3nexus full-auto bind-epic --epic new-audio-epic" runs followed by "--gate 1 --epic new-audio-epic --by full-auto"
Then is_full_auto_armed(root, "other-epic") returns False, the pre-bind "--gate 1 --by full-auto" call exits 2 without writing GATE_LEDGER.md, "bind-epic" sets target_epics to ["new-audio-epic"] and bootstrap_stage1_wildcard to False, and the post-bind "--gate 1 --by full-auto" call exits 0

Scenario: [FAM-ST-01] [Tier C - Integration] TTL expiry at a transition boundary triggers a clean TTL_EXPIRED Hard-Halt preserving completed_epics and checkpoints
Given Full Auto Mode was armed at "2026-12-08T00:00:00+00:00" with "--for 4" ("expires_at": "2026-12-08T04:00:00+00:00") for target_epics ["playlist-core", "album-playback"] with completed_epics ["playlist-core"]
When enforce_ttl_or_halt(root, "album-playback", now_utc=datetime(2026, 12, 8, 4, 0, 1, tzinfo=timezone.utc)) runs before starting "album-playback"
Then full_auto_mode.json transitions to armed False and disarmed_reason "TTL_EXPIRED" while preserving completed_epics ["playlist-core"] and target_epics ["playlist-core", "album-playback"], and pending_decision.json records a blocker for "album-playback" containing "/full-auto-on --for"

Scenario: [FAM-AR-01] [Tier C - Integration] Concurrent log-decision and bind-sha processes serialize on .full_auto.lock without duplicate FAD IDs or lost SHA bindings
Given Full Auto Mode is armed for "playlist-core" in a temporary Git repository
When 6 parallel worker subprocesses concurrently execute "d3nexus full-auto log-decision --epic playlist-core" followed by concurrent "bind-sha" updates across those 6 decisions
Then "full_auto_decisions.playlist-core.jsonl" contains exactly 6 valid JSON lines with unique sequential IDs ["FAD-01", "FAD-02", "FAD-03", "FAD-04", "FAD-05", "FAD-06"] and all 6 applied_commit_sha fields populated with zero corrupt lines or leftover ".tmp" files

Scenario: [FAM-FR-01] [Tier C - Integration] Decision Ledger rejects non-Role-2.1 personas, out-of-range option counts, and empty rationales
Given Full Auto Mode is armed for "playlist-core"
When "log-decision" is invoked with (a) decided_by_persona "orchestrator", (b) only 1 option in options, (c) 4 options in options, or (d) an empty whitespace rationale
Then all four calls fail closed with a non-zero exit code / ValueError and append 0 records to "full_auto_decisions.playlist-core.jsonl"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_state_and_ledger.py::test_fam_hp_01_arming_worktree_resolution_and_monotonic_decisions` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_state_and_ledger.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_phase3_watchdog_se12_and_c7.py tests/test_bookkeeping_paths.py tests/test_rsdh_state_envelope.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/full_auto_mode.py tests/test_fam_state_and_ledger.py && ruff format --check scripts/full_auto_mode.py tests/test_fam_state_and_ledger.py && mypy scripts/full_auto_mode.py tests/test_fam_state_and_ledger.py --ignore-missing-imports --follow-imports=silent && python3 -m py_compile bin/d3nexus && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/fam_task_01.xml tests/test_fam_state_and_ledger.py` | exit 0; results build/test-results/fam_task_01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`bin/d3nexus` `L12-L74`; `scripts/_state_envelope.py` `L846-L1156`; `scripts/_bookkeeping_paths.py` `L15-L18`)**: `bin/d3nexus` dispatches `SUBCOMMANDS[subcmd]` with `D3NEXUS_KIT` set in `env`. `.devtool/state` is listed in `ALWAYS_EXEMPT` (`_bookkeeping_paths.py:16`), and `_state_envelope.record_pending_decision` (`L1178`) and `_state_envelope.update_epic_checkpoint(primary_root, epic_slug, checkpoint)` (`_state_envelope.py:1092`) write pending decisions and checkpoints across primary and worktree mirrors. Run `ruff format bin/d3nexus` so `bin/d3nexus` stays formatted cleanly.
- **New contract (`scripts/full_auto_mode.py`)**:
  - Normalize epic slugs via `normalize_epic_slug(raw: str) -> str` (`raw.strip().lower().replace("_", "-")`, stripping non-`[a-z0-9-]`).
  - `resolve_primary_repo_root(start_path: Path) -> Path`: runs `git -C <dir> rev-parse --path-format=absolute --git-common-dir`; when `returncode == 0` and common-dir ends in `/.git` (or `.git`), returns its parent directory; otherwise climbs out of `.worktrees/<name>` if present, falling back to `start_path.resolve()`.
  - `_full_auto_lock(primary_root: Path)`: creates `<primary_root>/.devtool/state/` (`parents=True, exist_ok=True`), opens `.devtool/state/.full_auto.lock`, and holds `fcntl.flock(fd, fcntl.LOCK_EX)` until exit.
  - `arm_full_auto`, `bind_stage1_epic`, `disarm_full_auto`, `is_full_auto_armed`, `enforce_ttl_or_halt`, `compute_pivot_key`, `record_pivot_attempt`, `consume_arbiter_extra_round`, `log_decision`, `bind_decision_sha`, `complete_epic`, and `render_decisions_report` match the exact signatures and invariants specified in HLD `## Module Contracts and Interfaces` item 1.
  - For `FAM-EC-02` inside Task 01 (before Task 03 wires `resume_context.py`), `test_fam_ec_02_*` verifies `is_full_auto_armed(root, "other-epic", allow_stage1_wildcard=False) is False`, `is_full_auto_armed(root, "new-audio-epic", allow_stage1_wildcard=False) is False`, `is_full_auto_armed(root, None, allow_stage1_wildcard=True) is True`, `complete_epic` raises `ValueError` while `target_epics` is empty, and `bind_stage1_epic(root, "new-audio-epic")` transitions `target_epics` to `["new-audio-epic"]` and `bootstrap_stage1_wildcard` to `False` so `is_full_auto_armed(root, "new-audio-epic", allow_stage1_wildcard=False)` becomes `True` (while Task 03 exercises the end-to-end `resume_context.py --gate 1 --by full-auto` CLI pre/post `bind-epic` as well).
  - `compute_pivot_key(reported_location: str, *, symbol: str | None = None, category: str | None = None) -> str`: **purely structural string normalizer with zero filesystem reads** (preserving Role 2.2's strict zero-`src/`/`tests/`-read boundary). Strips surrounding backticks, extracts `#symbol` if embedded in `reported_location`, strips `:line` / `:start-end` / `#L...` suffixes to obtain repo-relative `normalized_file_path`, and resolves `<discriminator>` strictly from explicit `symbol` or `#symbol` -> normalized uppercase `category` -> `"<file-scope>"`. `log_decision` rejects `FIX_LOOP` entries when both `symbol` (including `#symbol`) and `category` are empty.
  - `resolve_stacked_base_for_epic(primary_root: Path, child_slug: str, prereq_branches: Sequence[str]) -> tuple[str | None, str | None]`: checks pairwise `git -C <primary_root> merge-base --is-ancestor`; returns `(descendant_tip, None)` when one branch contains all required prerequisite tips; for incomparable tips, deterministically creates/updates `epic/<norm_child>-base` from the first tip and merges each remaining tip (`git merge --no-edit --no-ff`), verifying ancestry for every prerequisite tip and aborting cleanly returning `(None, "INCOMPARABLE_PREREQ_CONFLICT: ...")` on conflict.
  - `is_raw_armed_for_epic(root: Path, epic_slug: str | None = None, *, allow_stage1_wildcard: bool = False) -> bool`: pure raw-membership check ignoring `expires_at` — returns `True` only when `raw.get("armed") is True` and either (`allow_stage1_wildcard and bootstrap_stage1_wildcard and not target_epics`) or (`bool(target_epics)` and (`epic_slug is None` or `normalize_epic_slug(epic_slug) in {normalize_epic_slug(t) for t in target_epics}`)).
  - `enforce_ttl_or_halt(root: Path, epic_slug: str | None = None, *, allow_stage1_wildcard: bool = False, now_utc: datetime | None = None) -> tuple[bool, dict[str, Any] | None]` reads raw `full_auto_mode.json` under `.full_auto.lock` (called **before** `is_full_auto_armed`), and ONLY when `is_raw_armed_for_epic` holds for `epic_slug` AND `now >= expires_at`, atomically disarms with `disarmed_reason="TTL_EXPIRED"`, calls `_state_envelope.update_epic_checkpoint(primary_root, target_slug, {"event": "full_auto_ttl_expired", "persona": "orchestrator", "next_step": "TTL_EXPIRED"})` (`_state_envelope.py:1092`) and `_state_envelope.record_pending_decision` (`kind="blocker"`, message including `/full-auto-on --for`), and returns `(True, halt_payload)` (`(False, None)` when not expired or when `epic_slug` is not a member of `target_epics`).

## Definition of Done

- [x] `scripts/full_auto_mode.py` implements all state, `.full_auto.lock` concurrency, `bind-epic`, `compute_pivot_key`, `enforce_ttl_or_halt`, Decision Ledger `.jsonl`, and report rendering contracts, and `bin/d3nexus` exposes `d3nexus full-auto` (V2, V5) — exit 0, 23 passed
- [x] All 6 assigned scenarios (`FAM-HP-01`, `FAM-EC-01`, `FAM-EC-02`, `FAM-ST-01`, `FAM-AR-01`, `FAM-FR-01`) pass in `tests/test_fam_state_and_ledger.py` with JUnit XML written to `build/test-results/fam_task_01.xml` (V2, V5) — exit 0, 23 passed, XML emitted
- [x] Downstream `d3nexus` CLI, bookkeeping path, and state envelope regression suites pass without regressions (V3) — exit 0, 39 passed
- [x] `ruff check`, `ruff format --check`, `mypy`, and `scripts/verify.sh --static-only --quiet` pass with exit 0 across all Allowed files (V4) — exit 0

## Dependencies & Blockers

- None (Wave 1 root task, parallel with Task 02).

## References & Rollback

- Reference HLD: [full_auto_mode_skills.md](../../epic/full_auto_mode_skills/full_auto_mode_skills.md)
- Rollback: Revert `bin/d3nexus` and delete `scripts/full_auto_mode.py` and `tests/test_fam_state_and_ledger.py`.
