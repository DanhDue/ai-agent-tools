---
id: "task_03_context_memory_and_worktree_ledger_hardening"
status: "done"
priority: "high"
assignee: null
epic: "kit_foundation_hygiene_and_memory"
dueDate: null
created: "2026-12-17T04:35:00+07:00"
modified: "2026-12-16T23:18:54Z"
completedAt: "2026-12-16T23:18:54Z"
labels: ["architecture", "concurrency", "contract"]
order: "a03"
review_tier: "full"
---

# Task 03: Harden Context Memory Snapshot Priority, Pending-Decision Safety, Title Suppression, Index Untracking, and Worktree Gate Symmetry

Epic: [kit_foundation_hygiene_and_memory](../../epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md)

## Requirement Analysis

Six context-memory and ledger defects in `scripts/resume_context.py` degrade multi-session lifecycle reliability: (1) `_collect_compact_snapshot()` slices `raw_lines[:8]` from the top of `.devtool/state/<slug>.md`, dropping `Next Immediate Step` and `Repo/Task Status` whenever `Recent Decisions Locked` has many bullets (`Obs 2269`); (2) `_is_paused_status()` misses `"stop"`, `"stopped"`, and `"quota"`, and `write_epic_state()` clears pending human decisions without notice or an opt-out flag (`Obs 2263`); (3) callers cannot disable shared-checkout `.vscode/settings.json` `window.title` mutations via `--no-sync-title` or `D3NEXUS_NO_SYNC_TITLE` (`Obs 2262`); (4) `_stamp_status_done_in_doc()` rewrites only the first line of wrapped `Status:` bullets (`Obs 2388`); (5) `complete_feature_and_rotate()` leaves force-added gitignored `.devtool/state/` and `.devtool/logs/` entries in the Git index (`Obs 2064`, `LCD-3`); and (6) `record_gate_approval()` and `revoke_gate_approval()` restrict linked-worktree ledger routing to `gate >= 3`, dirtying parent checkouts on Gate `1` and Gate `2` (`LCD-3`, Principle #2).

## Files

Allowed files:
- `scripts/resume_context.py`
- `tests/test_kfhm_resume_context_memory_integration.py` (new)

Read-only context:
- `.devtool/epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md`
- `.devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md`
- `scripts/_state_envelope.py`
- `scripts/vscode_workspace_sync.py`
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `scripts/test_resume_context.py`
- `tests/test_lte_lean_output.py`
- `tests/test_gate_approval_ledger.py`
- `tests/test_vlh_gate_ledger_utc_integration.py`
- `tests/test_rsdh_orchestration.py`
- `tests/test_fpg_checkpoint_and_briefs.py`
- `tests/test_gfhs_vscode_settings_guard.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Rendering compact snapshot lines in priority order (`header -> Next Immediate Step -> Repo/Task Status -> Recent Decisions Locked -> Custom Prompt / Notes`) ensures `Next Immediate Step` survives even under `build_compact_context()`'s tightest `max_snap=3` / `4096`-byte budget.
- Emitting the pending-decision clearance notice inline on `main()`'s single stdout line (`Recorded state for epic '<slug>' (cleared pending decision; pass --keep-pending to retain)`) only when an active pending decision was actually cleared preserves `tests/test_lte_lean_output.py:206-245` (`LTE-HP-04`).
- Using `git check-ignore --no-index -q` + `git rm -f --cached --quiet` (`LCD-3`) handles tracked index entries and dirty staged entries cleanly without deleting working-tree files before `_safe_archive_move()`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/resume_context.py` (`4858` lines): `sync_window_title` (`L920-L935`), `_is_paused_status` (`L1194-L1211`), `write_epic_state` (`L1270-L1399`), `_stamp_status_done_in_doc` (`L1494-L1535`), `complete_feature_and_rotate` (`L1575-L1730`), `record_gate_approval` (`L1748-L1868`), `revoke_gate_approval` (`L2264-L2325`), `_collect_compact_snapshot` (`L2882-L2914`), `build_compact_context` (`L3253-L3296`), `record_checkpoint_event` (`L4020-L4100`), `build_parser` (`L4103-L4330`), and `main` (`L4489-L4855`).
- **Downstream Callers**: `scripts/test_resume_context.py`, `tests/test_lte_lean_output.py`, `tests/test_gate_approval_ledger.py`, `tests/test_vlh_gate_ledger_utc_integration.py`, `tests/test_rsdh_orchestration.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_gfhs_vscode_settings_guard.py`, `scripts/vscode_workspace_sync.py`, `skills/dev-implementation/resources/scripts/sync_task_status.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% branch coverage across all six modified/new helpers in `scripts/resume_context.py`.

### BDD SCENARIOS

Covers: KFHM-HP-04, KFHM-HP-05, KFHM-EC-04, KFHM-EC-05, KFHM-ST-02, KFHM-ST-03, KFHM-AR-02, KFHM-FR-02

```gherkin
Scenario: [KFHM-HP-04] [Tier C - Integration] Compact context preserves Next Immediate Step and Repo/Task Status ahead of long decisions with an explicit truncation pointer
Given a repository whose ".devtool/state/demo_epic.md" follows canonical "# Active Epic: demo_epic" format containing 14 decision bullets under "## Recent Decisions Locked:", "- Implementing wave 2" under "## Repo/Task Status:", and "- Run task_04 verification" under "## Next Immediate Step:"
When "resume_context.py --compact --no-sync-title --epic demo_epic" runs against the repository
Then the command exits with code 0 and encoded UTF-8 stdout length is <= 4096 bytes
And stdout includes "- Run task_04 verification" and "- Implementing wave 2" ahead of truncated decision bullets, omits raw "## " section-heading lines from the snapshot bullets, and includes a "... (truncated " marker referencing ".devtool/state/demo_epic.md"

Scenario: [KFHM-HP-05] [Tier C - Integration] Completing a standalone plan or spec stamps multi-line wrapped Status list items to Done without leaving dangling continuation lines or deleting nested sub-bullets
Given a repository with a standalone spec "docs/superpowers/specs/2026-12-17-wrap-epic-design.md" containing a wrapped multi-line bullet "- **Status**: Draft (waiting on\n  upstream contract review before commit)\n  - sub note preserved" followed by "- **PIC**: trananh"
When "resume_context.py --complete-standalone wrap_epic 'Completed wrapped status test' --no-sync-title" runs
Then the command exits with code 0, rewrites the status bullet in "docs/superpowers/specs/2026-12-17-wrap-epic-design.md" to start with "- **Status**: Done (", removes the indented continuation line "upstream contract review before commit)", and preserves both "  - sub note preserved" and "- **PIC**: trananh" on the immediately following lines

Scenario: [KFHM-EC-04] [Tier C - Integration] Suppression-wins precedence ensures --no-sync-title and D3NEXUS_NO_SYNC_TITLE override --sync-title and all implicit title syncs regardless of flag order
Given a temporary git repository with a pre-existing ".vscode/settings.json" whose SHA-256 digest is D0 (and a second sibling repository without a ".vscode/" directory)
When "resume_context.py" runs with "--sync-title --no-sync-title", "--no-sync-title --sync-title --all-repos", "--sync-title" under "D3NEXUS_NO_SYNC_TITLE=1", and "--state --no-sync-title --epic e1 --status 'Active'"
Then every invocation exits with code 0, standalone "--sync-title" invocations print "Window title synchronization skipped (--no-sync-title or D3NEXUS_NO_SYNC_TITLE active)", the first repository's ".vscode/settings.json" digest remains equal to D0, and the second repository still has no ".vscode/" directory

Scenario: [KFHM-EC-05] [Tier C - Integration] Paused status detection matches word-bounded stop/stopped and quota, --keep-pending preserves pending decisions, and actual clearance emits a single-line notice
Given a repository with an active pending decision for epic "quota_epic" in ".devtool/state/pending_decision.json"
When "resume_context.py --state --no-sync-title --epic quota_epic" runs sequentially with "--status 'Stopped on quota_low'", "--status 'Working nonstop' --keep-pending", "--status 'Working nonstop'", and a second "--status 'Working nonstop'"
Then the first two calls preserve the pending decision in "pending_decision.json" and print exactly 1 stdout line "Recorded state for epic 'quota_epic'"
And the third call clears "pending_decision.json" and prints exactly 1 stdout line "Recorded state for epic 'quota_epic' (cleared pending decision; pass --keep-pending to retain)", while the fourth call (with no pending decision left) prints "Recorded state for epic 'quota_epic'"

Scenario: [KFHM-ST-02] [Tier C - Integration] --complete untracks both committed and staged-dirty force-added gitignored state and log files via git check-ignore --no-index and git rm -f --cached
Given a temporary git repository whose ".gitignore" ignores ".devtool/state/" and ".devtool/logs/", where ".devtool/state/idx_epic.md" and ".devtool/logs/events_idx_epic.jsonl" were force-added ("git add -f") and committed, and ".devtool/state/idx_epic.md" was subsequently force-staged with content "v2" and modified on disk to "v3" alongside tracked "README.md"
When "resume_context.py --complete idx_epic 'Untrack ignored index ghosts' --no-sync-title" runs
Then the command exits with code 0, archives the "v3" working-tree content of "idx_epic.md" and "events_idx_epic.jsonl" into ".devtool/archive/", removes both paths from the Git index ("git ls-files -- .devtool/state/ .devtool/logs/" outputs empty string), and leaves "README.md" tracked in the Git index

Scenario: [KFHM-ST-03] [Tier C - Integration] Recording and revoking Gate 1 and Gate 2 inside a linked non-slot worktree leaves the parent checkout clean
Given a clean primary git repository on branch "main" with a committed ".gitignore" ignoring ".devtool/state/", ".devtool/logs/", and ".devtool/.memory.lock", and a linked worktree at "<tmp>/wt_epic" on branch "epic/wt_test"
When "resume_context.py --gate 1 --epic wt_test --approved 'Spec approved for wt_test' --confirm-text 'Approve Gate 1 spec'" and "--gate 2 --epic wt_test --approved 'Tasks confirmed'" and "--revoke-gate 2 --epic wt_test" run with cwd set to "<tmp>/wt_epic"
Then every command exits with code 0, "git status --porcelain -uall" in the primary repository remains completely empty, "<tmp>/wt_epic/.devtool/GATE_LEDGER.md" records Gate 1 and omits revoked Gate 2, and "--check-gate 1 --epic wt_test" exits with code 0 from both the worktree and primary repository

Scenario: [KFHM-AR-02] [Tier C - Integration] _untrack_if_ignored refuses to untrack non-ignored tracked files, already-untracked ignored files, or paths outside .devtool/state and .devtool/logs
Given a temporary git repository with tracked non-ignored files "README.md" and ".devtool/PROJECT_LEDGER.md", plus an untracked gitignored file ".devtool/state/untracked_epic.md"
When "resume_context._untrack_if_ignored" is called on "README.md", ".devtool/PROJECT_LEDGER.md", and ".devtool/state/untracked_epic.md"
Then all three calls return False and "git ls-files" still contains both "README.md" and ".devtool/PROJECT_LEDGER.md"

Scenario: [KFHM-FR-02] [Tier C - Integration] Multi-byte UTF-8 emoji and CJK state files (~16 KB) truncate cleanly at <= 4096 UTF-8 bytes without split codepoints while preserving Next Immediate Step
Given a repository whose ".devtool/state/utf8_epic.md" follows canonical "# Active Epic: utf8_epic" format containing 18 KB of 4-byte emoji and 3-byte CJK decision lines under "## Recent Decisions Locked:" plus "- Kiểm tra bước kế tiếp 🚀" under "## Next Immediate Step:"
When "resume_context.py --compact --no-sync-title --epic utf8_epic" runs
Then the command exits with code 0, stdout decodes cleanly as valid UTF-8 with byte length <= 4096, and stdout contains "- Kiểm tra bước kế tiếp 🚀"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_resume_context_memory_integration.py::test_kfhm_hp_04_compact_preserves_next_step_with_truncation_pointer` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_resume_context_memory_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 scripts/test_resume_context.py tests/test_lte_lean_output.py tests/test_gate_approval_ledger.py tests/test_vlh_gate_ledger_utc_integration.py tests/test_rsdh_orchestration.py tests/test_fpg_checkpoint_and_briefs.py tests/test_gfhs_vscode_settings_guard.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py && ruff format --check scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py && mypy scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/kfhm-task-03.xml tests/test_kfhm_resume_context_memory_integration.py` | exit 0; results build/test-results/kfhm-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/resume_context.py`, `L393-L418`, `L1244-L1258`, `L2882-L2914`, `L3253-L3296`, `Obs 2269`) — Priority-ordered compact snapshot**:
  - Canonical `.devtool/state/<slug>.md` files produced by `enforce_state_line_limit()` (`L393-L418`) use `# Active Epic: <slug>`, `- Role: ...`, `## Recent Decisions Locked:`, `## Repo/Task Status:`, `## Next Immediate Step:`, and `## Custom Prompt / Notes:` (with trailing colons, required by `_state_envelope.is_valid_state_markdown_file` at `_state_envelope.py:110-114`). All test fixtures for `KFHM-HP-04` and `KFHM-FR-02` MUST use this canonical format (e.g. via `enforce_state_line_limit` or `write_epic_state`).
  - Add helper `_prioritize_state_snapshot_lines(sf: Path, root: Path, max_lines: int = 8) -> list[str]` parsing non-empty lines of `sf` using `stripped.startswith("## Next Immediate Step")`, `stripped.startswith("## Repo/Task Status")`, `stripped.startswith("## Recent Decisions Locked")`, and `stripped.startswith("## Custom Prompt / Notes")` (matching `_read_existing_epic_state_fields:1244-1256`), capturing `header` (`# Active Epic:...` / `# ...` and `- Role:...`) and body lines of each section while omitting raw `## ` heading lines.
  - Order logical entries so `header[:2]` come first, followed immediately by `next_step` body lines and `status` body lines, then `decisions` and `prompt` body lines (falling back to `raw_lines` if no `## ` sections exist). Truncate each line at `160` characters.
  - Raise `build_compact_context()`'s smallest budget tuple at `L3275` from `(2, 1, 3, 2)` to `(2, 1, 4, 2)` so `header[:2]` + `Next Immediate Step` + `Repo/Task Status` all fit even at the tightest `max_snap` budget.
  - When total non-heading content lines exceed `max_lines`, reserve the last slot (`max_lines - 1` content lines + 1 marker line) for `f"... (truncated {omitted} lines; see {rel_sf})"` where `rel_sf` is `sf.relative_to(root).as_posix()` (falling back to `f".devtool/state/{sf.name}"` on `ValueError`). Ensure `_render_compact_sections()` preserves or emits the truncation marker when `max_snap` trims `snapshot_lines` further, and `_truncate_utf8(rendered, max_bytes)` slices on valid UTF-8 codepoint boundaries (`encoded[:max_bytes].decode("utf-8", errors="ignore")`).
- **Source (`scripts/resume_context.py`, `L1194-L1211`, `L1270-L1399`, `L4656-L4669`, `Obs 2263`) — Paused status & pending-decision clearance**:
  - In `_is_paused_status(status: str) -> bool`, add `"quota"` to `paused_markers` and add `if re.search(r"\bstop(?:ped)?\b", lowered): return True` (so `"nonstop"` does not match).
  - Add `--keep-pending` (`action="store_true"`) to `build_parser()`.
  - Change `write_epic_state(...) -> bool`: initialize `cleared_pending = False`; inside `with file_lock(canonical_lock_dt), _state_envelope._state_lock(canonical_lock_dt):` at `L1380-L1389`, before calling `_state_envelope.clear_pending_decision()`, inspect `<dt>/state/pending_decision.json` across `dict.fromkeys([primary_root / ".devtool", *target_devtool_dirs])` using `_state_envelope.read_json_safe(dt / "state" / "pending_decision.json", default={})` (note: `_state_envelope` has no `read_pending_decision` function). Treat an active pending decision as present when `isinstance(data.get("decisions"), dict)` has any key in `slug_keys = {effective_slug, *_state_envelope.epic_slug_variants(effective_slug)}` whose dict entry has `entry.get("active", True) is not False`, or when legacy `data.get("active") is True` and `data.get("epic") in slug_keys`. Set `cleared_pending = True` only when such an active decision existed and was cleared; return `cleared_pending`.
  - In `main()` (`L4656-L4669`), pass `clear_pending=not args.keep_pending` and `sync_title=effective_sync_title` to `write_epic_state()`, capture `cleared = write_epic_state(...)`, and print `f"Recorded state for epic '{active_epic}' (cleared pending decision; pass --keep-pending to retain)"` when `cleared` is `True`, else `f"Recorded state for epic '{active_epic}'"`.
- **Source (`scripts/resume_context.py`, `L920`, `L1575-L1592`, `L1726-L1730`, `L4020-L4099`, `L4248`, `L4489`, `L4793`, `L4849`, `Obs 2262`) — Suppression-wins `--no-sync-title` & `D3NEXUS_NO_SYNC_TITLE`**:
  - Add `_is_title_sync_disabled() -> bool` returning `os.environ.get("D3NEXUS_NO_SYNC_TITLE", "").strip().lower() in {"1", "true", "yes"}`, and `_should_sync_title(*, cli_no_sync: bool = False) -> bool` returning `not (cli_no_sync or _is_title_sync_disabled())`.
  - Add `if _is_title_sync_disabled(): return` at line 1 of `sync_window_title()` (zero `force` parameter).
  - Add keyword-only `sync_title: bool = True` to `record_checkpoint_event()` (`L4020-L4033`), passing `sync_title=sync_title` into its `write_epic_state(...)` call at `L4087`.
  - Add keyword-only `sync_title: bool = True` to `complete_feature_and_rotate()` (`L1575-L1583`), passing `sync_title=sync_title` into its `checkpoint=True` `write_epic_state(...)` call at `L1585` and wrapping its three `sync_window_title(...)` calls at `L1726-L1730` in `if sync_title:`.
  - Register `--no-sync-title` (`action="store_true"`) in `build_parser()` (not in a mutually exclusive group with `--sync-title`).
  - In `main()`, compute `effective_sync_title = _should_sync_title(cli_no_sync=bool(args.no_sync_title))`. In `if args.sync_title:`, when `not effective_sync_title`, print `"Window title synchronization skipped (--no-sync-title or D3NEXUS_NO_SYNC_TITLE active)"` and `return`. Pass `sync_title=effective_sync_title` to `write_epic_state()`, `record_checkpoint_event()`, `complete_feature_and_rotate()`, and guard `L4793` (`--compact`) and `L4849` (`--full`) with `if effective_sync_title:`.
- **Source (`scripts/resume_context.py`, `L1494-L1535`, `Obs 2388`) — Multi-line wrapped `Status:` stamping**:
  - Define backtrack-proof `_WRAPPED_CONTINUATION_RE = r"(?:\r?\n[ \t]+(?![ \t]|[-*+]\s|\d+\.\s|>\s|#{1,6}\s|\*\*[^*]+\*\*:)\S[^\n\r]*)*"` (including `[ \t]|` inside the negative lookahead so `[ \t]+` cannot backtrack by one space and swallow nested `  - sub note` or `   **Owner**: ...` lines) and append it after `[^\n\r]*` on both body patterns in `_stamp_status_done_in_doc()`.
- **Baseline formatting note (`scripts/resume_context.py:4536`)**: Run `ruff format scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py` before `V4` because `scripts/resume_context.py` has a pre-existing unformatted line on `main` (`L4536`).
- **Source (`scripts/resume_context.py`, `L1690-L1720`, `Obs 2064`, `LCD-3`) — `_untrack_if_ignored(repo_root: Path, file_path: Path) -> bool`**:
  - Strip `("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX")` when invoking `git`.
  - Return `False` immediately unless `(repo_root / ".git").exists()` and `file_path.exists()`, and verify `file_path.resolve()` sits inside `(repo_root / ".devtool" / "state").resolve()` or `(repo_root / ".devtool" / "logs").resolve()`.
  - Compute `rel = file_path.resolve().relative_to(repo_root.resolve()).as_posix()`.
  - Run `git -C <repo_root> ls-files --error-unmatch -- <rel>` (must exit `0`) and `git -C <repo_root> check-ignore --no-index -q -- <rel>` (must exit `0`); if both exit `0`, run `git -C <repo_root> rm -f --cached --quiet -- <rel>` and return `res.returncode == 0` (suppressing `OSError` cleanly). Call `_untrack_if_ignored(devtool_dir.parent, target_file)` right before each of the four `_safe_archive_move()` calls in `complete_feature_and_rotate()`.
- **Source (`scripts/resume_context.py`, `L1762-L1771`, `L2277-L2286`, `LCD-3`) — Linked-worktree Gate `1..5` symmetry**:
  - Remove `and gate >= 3` from `active_wt` in `record_gate_approval()` (`L1767`) and `revoke_gate_approval()` (`L2282`), keeping `L1789`'s `if active_wt is None and repo is None and gate >= 3:` untouched.

## Definition of Done

- [x] Compact context prioritizes `Next Immediate Step` and `Repo/Task Status` ahead of decisions with a file-path truncation marker while staying `<= 4096` UTF-8 bytes even on multi-byte UTF-8 input (V2) — exit 0, 8 passed
- [x] `_is_paused_status()` matches word-bounded `stop`/`stopped` and `quota`, `--keep-pending` retains active decisions, and actual clearance prints a single-line inline notice (V2, V3) — exit 0, 8 passed (V2), 98 passed (V3)
- [x] `--no-sync-title` and `D3NEXUS_NO_SYNC_TITLE` enforce suppression-wins precedence over `--sync-title` and all implicit syncs (V2) — exit 0, 8 passed
- [x] `_stamp_status_done_in_doc()` rewrites wrapped multi-line `Status:` items cleanly, `_untrack_if_ignored()` untracks force-added gitignored state/log files via `git check-ignore --no-index -q` + `git rm -f --cached --quiet`, and Gates `1..2` inside linked worktrees leave the parent checkout clean (V2) — exit 0, 8 passed
- [x] Existing `resume_context`, lean-output, gate-ledger, state-envelope, and window-title regression suites pass cleanly (V3) — exit 0, 98 passed
- [x] `ruff format`, `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (including formatting `scripts/resume_context.py`) (V4) — exit 0, 0 errors across 2 files
- [x] Assigned BDD scenarios pass with a fresh JUnit XML report at `build/test-results/kfhm-task-03.xml` (V5) — exit 0, 8 passed, 8/8 BDD covered, JUnit XML written

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [kit_foundation_hygiene_and_memory.md](../../epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md)
- Rollback: Revert `scripts/resume_context.py` and delete `tests/test_kfhm_resume_context_memory_integration.py`.
