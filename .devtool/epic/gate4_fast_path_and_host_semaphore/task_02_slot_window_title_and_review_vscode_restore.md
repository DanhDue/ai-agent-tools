---
id: "task_02_slot_window_title_and_review_vscode_restore"
status: "done"
priority: "high"
assignee: null
epic: "gate4_fast_path_and_host_semaphore"
dueDate: null
created: "2026-11-28T14:26:30+07:00"
modified: "2026-11-28T08:36:54Z"
completedAt: "2026-11-28T08:36:54Z"
labels: ["architecture", "contract", "review", "worktree"]
order: "a02"
review_tier: "full"
---

# Task 02: Worker-Slot Window-Title Isolation and Mandatory External-Review VS Code Settings Restore

Epic: [gate4_fast_path_and_host_semaphore](gate4_fast_path_and_host_semaphore.md)

## Requirement Analysis

Update `scripts/resume_context.py::sync_window_title()` to skip ephemeral `-slot-<N>` pool worktrees so tracked `.vscode/settings.json` files inside worker slots never dirty verification fingerprints, and update `skills/dev-implementation/resources/scripts/run_external_review.py` across all five review execution sites (`run_principal_doc`, `run_principal`, `run_adhoc_code`, `run`, `run_local`) to snapshot `VsCodeSettingsSnapshot` and **mandatorily restore `.vscode/settings.json` on disk** when a concurrent hook mutates solely `"window.title"`, keeping `git status --porcelain -uall` clean for downstream fast-path receipt re-binding while still discarding any non-`"window.title"` or JSON-type mutations (`#2035`, `[SE-01]`).

## Files

Allowed files:
- `scripts/resume_context.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_gfhs_vscode_settings_guard.py` (new)

Read-only context:
- `.devtool/epic/gate4_fast_path_and_host_semaphore/gate4_fast_path_and_host_semaphore.md`
- `.devtool/epic/gate4_fast_path_and_host_semaphore/bdd_scenarios.md`
- `scripts/test_resume_context.py`
- `skills/dev-implementation/resources/scripts/test_run_external_review.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Per `[SE-01]` (Role 1.0 Gate 1 constraint), merely ignoring `.vscode/settings.json` in `tree_changes()` is forbidden because leaving `.vscode/settings.json` dirty in the working tree causes `verify_polyglot_registry.py --rebind-if-code-unchanged` (`git status --porcelain -uall` empty check) to fail closed immediately after review. Restoring `VsCodeSettingsSnapshot.raw_bytes` on disk before re-computing `status_lines(root)` solves both the false review discard and the clean-tree precondition atomically.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/resume_context.py` (`L649-L710`): add `_is_pool_slot_worktree(root: Path) -> bool` and guard `sync_window_title()` to return immediately when `_is_pool_slot_worktree(root)` is `True`.
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (`L1500-L1520`, `L1855-L1910`, `L2095-L2250`): add `@dataclass(frozen=True) class VsCodeSettingsSnapshot`, `snapshot_vscode_settings(root: Path) -> VsCodeSettingsSnapshot`, `_json_strict_equal(a: Any, b: Any) -> bool`, and `restore_benign_vscode_window_title(root: Path, snapshot: VsCodeSettingsSnapshot) -> bool`; capture `before_vscode = snapshot_vscode_settings(root)` and pass `before_vscode_settings=before_vscode` into `tree_changes(root, before, sha, before_vscode_settings=before_vscode)` across all five actual execution sites (`run_principal_doc:L1505`, `run_principal:L1862`, `run_adhoc_code:L1896`, `run:L2102`, `run_local:L2165`), keeping `before_vscode_settings: VsCodeSettingsSnapshot | None = None` optional default on `tree_changes` so existing direct unit-test callers of `tree_changes(root, before, sha)` remain 100% compatible.
  - `tests/test_gfhs_vscode_settings_guard.py` (new): Tier A + Tier C1 tests covering `GFHS-HP-03`, `GFHS-EC-03`, `GFHS-ST-01`.
- **Downstream Callers**: `scripts/test_resume_context.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_tto_external_review.py`, `tests/test_urc_external_review_integration.py`.
- **Cross-Platform Bridges**: None.
- **Target Coverage Threshold**: >= 95% across `_is_pool_slot_worktree`, `snapshot_vscode_settings`, `_json_strict_equal`, `restore_benign_vscode_window_title`, and `tree_changes`.

### BDD SCENARIOS

Covers: GFHS-HP-03, GFHS-EC-03, GFHS-ST-01

```gherkin
Scenario: [GFHS-HP-03] [Tier C - Integration] Worker-slot sync_window_title skips -slot-N checkouts and run_external_review restores benign window.title edits
Given a tracked ".vscode/settings.json" containing {"editor.formatOnSave": true, "window.title": "Original"} in both a "-slot-1" pool worktree and an epic review worktree
When resume_context.py::sync_window_title() runs against the "-slot-1" worktree and a fake review CLI mutates only "window.title" to "Updated By Hook" during run_external_review.py
Then the "-slot-1/.vscode/settings.json" file remains byte-for-byte unchanged
And run_external_review.py restores ".vscode/settings.json" to exact before_vscode_settings bytes, records round status "completed" with verdict "PASS", and leaves "git status --porcelain -uall" empty

Scenario: [GFHS-EC-03] [Tier C - Integration] run_external_review unlinks newly created window.title-only .vscode/settings.json when absent before review
Given a clean git repository where ".vscode/settings.json" does not exist prior to launching run_external_review.py
When a concurrent hook creates ".vscode/settings.json" containing solely {"window.title": "Transient Title"} during the review CLI execution
Then restore_benign_vscode_window_title() unlinks ".vscode/settings.json" (and removes the empty ".vscode" directory), reports 0 tree_changes, and keeps the review round status "completed"

Scenario: [GFHS-ST-01] [Tier C - Integration] Non-window.title key, JSON scalar-type, high-precision float, or exponent-overflow mutation in .vscode/settings.json is never overwritten and discards the review round
Given a tracked ".vscode/settings.json" containing {"editor.tabSize": 1, "zoom": 9007199254740992.0, "huge": 1e400, "window.title": "Original"}
When a rogue review subprocess modifies ".vscode/settings.json" to (a) {"editor.tabSize": 4, ...}, (b) {"editor.tabSize": true, ...} (int-to-bool), (c) {"zoom": 9007199254740993.0, ...} (>2^53 float precision edit), or (d) {"huge": 2e400, ...} (IEEE-754 float overflow range edit)
Then in all four cases run_external_review.py does NOT overwrite the modified ".vscode/settings.json", records round status containing "discarded: tree modified (.vscode/settings.json)", and leaves the dirty file visible to git status
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_vscode_settings_guard.py::test_gfhs_hp_03_slot_skip_and_mandatory_vscode_restore` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_vscode_settings_guard.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m unittest scripts/test_resume_context.py skills/dev-implementation/resources/scripts/test_run_external_review.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_tto_external_review.py tests/test_urc_external_review_integration.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/resume_context.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_gfhs_vscode_settings_guard.py && ruff format --check scripts/resume_context.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_gfhs_vscode_settings_guard.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/resume_context.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_gfhs_vscode_settings_guard.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_vscode_settings_guard.py --junitxml=build/test-results/gfhs_task_02.xml` | exit 0; results build/test-results/gfhs_task_02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/resume_context.py` `L649-L710`, `skills/dev-implementation/resources/scripts/run_external_review.py` `L675-L682`, `L1505-L1517`, `L1862-L1877`, `L1896-L1908`, `L2102-L2114`, `L2165-L2247`)**: `sync_window_title` unconditionally writes `root / ".vscode" / "settings.json"`; `status_lines(root)` uses default `git status --porcelain` (which collapses untracked directories to `?? .vscode/`); `tree_changes(root, before, sha)` returns `sorted(set(status_lines(root)) ^ set(before))` plus `"HEAD"` when `head_of(root) != sha`.
- **New contract**:
  - `_is_pool_slot_worktree(root: Path) -> bool`: checks `bool(re.search(r"-slot-\d+$", root.resolve().name))` OR, when `(root / ".git").is_file()`, reads the `gitdir:` line and checks `bool(re.search(r"-slot-\d+(/|$)", gitdir_text))`. When `True`, `sync_window_title()` returns immediately before `mkdir` or file writes.
  - `@dataclass(frozen=True) class VsCodeSettingsSnapshot`: fields `existed: bool`, `raw_bytes: bytes | None`, `vscode_dir_existed: bool`. `snapshot_vscode_settings(root: Path) -> VsCodeSettingsSnapshot` captures `(settings_path.is_file(), settings_path.read_bytes() if settings_path.is_file() else None, vscode_dir.exists())`.
  - `_parse_strict_json_decimal(token: str) -> Decimal` and `_json_strict_equal(a: Any, b: Any) -> bool`: pass `parse_float=_parse_strict_json_decimal` and `parse_constant=_reject_nonstandard_json_constant` into `json.loads(...)`. `_parse_strict_json_decimal` constructs `d = Decimal(token)` (preserving exact arbitrary-length significand and exponent up to `Decimal` limits so `Decimal("9007199254740992.0") != Decimal("9007199254740993.0")` and `Decimal("1e400") != Decimal("2e400")`, catching `InvalidOperation`/`Overflow` as `ValueError`) and raises `ValueError("non-finite JSON number")` if `not d.is_finite()`. `_json_strict_equal` requires `type(a) is type(b)` at every node (`1` != `True`, `0` != `False`, `1` != `Decimal("1.0")`), recursively comparing `dict` keys/values and `list` items.
  - `tree_changes(root: Path, before: list[str], sha: str, before_vscode_settings: VsCodeSettingsSnapshot | None = None) -> list[str]`: when `before_vscode_settings is not None` and `head_of(root) == sha`, call `restore_benign_vscode_window_title(root, before_vscode_settings)` directly against disk (`settings_path = root / ".vscode" / "settings.json"`) BEFORE computing `status_lines(root)` (never gating on `".vscode/settings.json"` appearing in `status_lines(root)` so `?? .vscode/` in `GFHS-EC-03` is handled cleanly while unrelated `.vscode/other.json` files remain untouched!):
    1. Read `cur_bytes = settings_path.read_bytes() if settings_path.is_file() else None`. If `cur_bytes == before_vscode_settings.raw_bytes`, do nothing.
    2. Otherwise `cur_bytes` must be non-None and parse strictly as `dict` (`cur_obj`), and if `"window.title"` is in `cur_obj`, `isinstance(cur_obj["window.title"], str)` must be `True`.
    3. If `before_vscode_settings.existed` (`before_vscode_settings.raw_bytes is not None`): `before_vscode_settings.raw_bytes` must parse strictly as `dict` (`prev_obj`), and `_json_strict_equal({k: v for k, v in cur_obj.items() if k != "window.title"}, {k: v for k, v in prev_obj.items() if k != "window.title"})` must be `True` -> write exact `before_vscode_settings.raw_bytes` back to `settings_path`.
    4. If `not before_vscode_settings.existed`: `set(cur_obj.keys()) <= {"window.title"}` must be `True` -> unlink `settings_path`, and if `not before_vscode_settings.vscode_dir_existed` and `(root / ".vscode").is_dir()` and `not any((root / ".vscode").iterdir())`, remove `root / ".vscode"`.
    5. Finally compute `changed = sorted(set(status_lines(root)) ^ set(before))`. If any non-`window.title` key or JSON scalar type changed (`1` -> `true`), `settings.json` was deleted, or JSON is invalid/nonstandard, `.vscode/settings.json` is never overwritten and `changed` discards the round.

## Definition of Done

- [x] `scripts/resume_context.py::sync_window_title()` skips `-slot-<N>` pool worktrees without creating or mutating `.vscode/settings.json` (V2, V3, V5) — exit 0, 11 passed in `tests/test_gfhs_vscode_settings_guard.py`
- [x] `run_external_review.py` captures `VsCodeSettingsSnapshot` across all 5 review execution sites (`run_principal_doc`, `run_principal`, `run_adhoc_code`, `run`, `run_local`) and mandatorily restores `raw_bytes` (or unlinks newly created title-only file without clobbering sibling `.vscode/*` files) using strict type-exact JSON comparison while discarding key/type mutations (V2, V3, V5) — exit 0, 11 passed across all 5 execution sites and 4 mutation cases
- [x] All 3 assigned scenarios (`GFHS-HP-03`, `GFHS-EC-03`, `GFHS-ST-01`) pass with JUnit XML written to `build/test-results/gfhs_task_02.xml` (V2, V5) — exit 0, 11 passed, JUnit XML verified
- [x] Existing `test_resume_context.py`, `test_run_external_review.py`, and `test_urc_external_review_integration.py` regression suites pass (V3) — exit 0, 101 unittest OK + 12 pytest passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed Python files (V4) — exit 0, All checks passed, 3 files formatted, 0 mypy issues

## Dependencies & Blockers

- None (Wave 1 root task, parallel with Task 01).

## References & Rollback

- Reference HLD: [gate4_fast_path_and_host_semaphore.md](gate4_fast_path_and_host_semaphore.md)
- Rollback: Revert changes to `scripts/resume_context.py` and `skills/dev-implementation/resources/scripts/run_external_review.py`, and delete `tests/test_gfhs_vscode_settings_guard.py`.
