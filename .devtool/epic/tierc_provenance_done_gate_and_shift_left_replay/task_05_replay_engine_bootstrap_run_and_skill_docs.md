---
id: "task_05_replay_engine_bootstrap_run_and_skill_docs"
status: "done"
priority: "high"
assignee: null
epic: "tierc_provenance_done_gate_and_shift_left_replay"
dueDate: null
created: "2026-12-22T08:10:00+07:00"
modified: "2026-12-22T14:35:13Z"
completedAt: "2026-12-22T14:35:13Z"
labels: ["feature", "contract"]
order: "a05"
review_tier: "full"
---

# Task 05: Replay Engine Bootstrap, `Run:` Directives, `replay_proof.json` & Skill Authoring Docs

Epic: [tierc_provenance_done_gate_and_shift_left_replay](tierc_provenance_done_gate_and_shift_left_replay.md)

## Requirement Analysis

Resolve four replay-engine defects (`#2076`, `#2099`, `#2134`, `#2137`; `LCD-1`) and propagate the new authoring and execution rules into `dev-designer` and `dev-implementation` docs (`#0052`, `#2111`, `#2115`, `#2149`, `#2191`, `#2196`, `#2199`, `#2203`, `#2350`, `#2362`, `#2373`, `#2374`, `#2399`, `#2401`, `#2471`):

1. **Worktree bootstrap, `--replay-worktree`, & preflight-proven `R8 SKIP (environment)` (`#2076`)**:
   - In `skills/dev-implementation/resources/scripts/replay_task_text.py` (`replay_epic_in_worktree`, `L361-L445`), accept optional `replay_worktree: Path | None = None`: when provided, verify its `HEAD` matches `root`'s `HEAD` (and refuse dirty non-epic changes) and run inside it without removing it in `finally:`; when omitted, create the temporary detached worktree, run project `bootstrap_worktree.sh` or manifest `bootstrap` commands if present, and classify a failing row as `SKIP_ENV` (`R8 SKIP (environment)`) ONLY when explicit preflight confirms the row's required tool/runtime executable is missing (`shutil.which(tool)` is `None`, exit `127`, or missing `node_modules/.bin/<bin>` for `npx --no-install`). Missing repository scripts or test targets when the interpreter exists MUST remain `R8 FAIL`.
   - Expose `--replay-worktree <path>` in `skills/dev-implementation/resources/scripts/check_epic_readiness.py` (`L1559-L1620`) and wire `R8 SKIP (environment)` formatting.
2. **`Run:` directives, scope guard, `(derived)` evidence ordering & distinct exit code `3` (`#2099`, `#2115`, `#2134`, `LCD-1`)**:
   - In `replay_task_text.py`, parse `Run:` or `Run after edits:` followed by a fenced `bash`/`sh`/`shell` block into executable command directives.
   - In `replay_task()` (`L294-L359`), execute `Run:` directives after test directives + `RED` rows and before `MEASURE`/`GREEN` rows, failing closed if a `Run:` command exits non-zero OR if a pre/post `git status --porcelain` diff shows an exit-0 `Run:` command created/modified any path outside the task's `Allowed files` or in protected paths (including inside `--replay-worktree`).
   - Verify non-derived `Evidence files:` immediately after `MEASURE` rows (`L345-L349`), and verify `(derived)` `Evidence files:` after `GREEN`/`verify` rows complete (`#2115`).
   - Define `EXIT_SKIPPED = 3`. When standalone `replay_task_text.py --run-rows` encounters a task with zero patch directives AND zero `Run:` directives, emit `"SKIPPED: <task>: <reason>"` and return `EXIT_SKIPPED` (`3`). In `replay_epic_in_worktree`, map `EXIT_SKIPPED` to `R8 SKIP` (`exit 0`) so `tests/test_ohk_revise_and_replay.py` (`OHK-EC-02`) stays green.
3. **SHA-bound `replay_proof.json` writer using shared helper (`#2137`)**:
   - Filter worktree task overlays/globs in `replay_task_text.py` (`L391-L403`) through `_epic_docs.is_task_markdown` / `_epic_docs.iter_task_files()` (excluding `*.vi.md`).
   - Import and call `package_epic.compute_replay_proof_digests(root, epic_dir, base_commit)` on successful `replay_epic_in_worktree` to write `.devtool/epic/<epic_dir>/replay_proof.json` (`schema_version: 1`, `base_commit`, `replayed_tasks`, `skipped_tasks`, `skipped_env_tasks`, `allowed_files`, `allowed_files_sha`, `task_contracts_sha`). Do NOT write a passing proof (or record non-empty `skipped_env_tasks` so `--strict-replay-proof` fails closed) when any task hit `SKIP_ENV`.
4. **Skill doc updates**:
   - `skills/dev-designer/SKILL.md`, `skills/dev-designer/references/task-template-examples.md` (`L87-L96`), & `skills/dev-designer/references/verification-rows.md`: update Hub Mode `task_01` template to own `.agents/contract_sync.json` ack and verification (`#2099`), and document Tier C classname provenance (`#0052`, `#2399`), device-bound Tier C2 `Needs:` rules (`#2149`), atomic `MEASURE` batch + `(derived)` evidence + measurement-only rules (`#2115`, `#2401`), file-scoped `dart analyze` (`#2350`), single-line errata headings (`#2203`), and `(amend)` vs same-epic `(new)` test rules (`#2471`).
   - `skills/dev-implementation/SKILL.md` & `skills/dev-implementation/references/worker-execution-rules.md`: document Phase 0 open-observation replay (`#2196`), unique scenario ID tagging (`#2199`), mid-Stage-3 amendment & resume procedure (`#2191`, `#2362`, `#2374`), parallel-slot rerun-and-classify rule (`#2111`), and runtime construction of fake key values in tests (`#2373`).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/replay_task_text.py`
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `skills/dev-designer/SKILL.md`
- `skills/dev-designer/references/task-template-examples.md`
- `skills/dev-designer/references/verification-rows.md`
- `skills/dev-implementation/SKILL.md`
- `skills/dev-implementation/references/worker-execution-rules.md`
- `tests/test_execution_infra_acceptance.py` (amend) — Role 1.0 authorized: allow generated .devtool/epic/demo_epic/replay_proof.json in EVI-AR-01 clean-tree assertion required by TPDR-HP-05/EC-06/ST-06
- `tests/test_tpdr_replay_engine_integration.py` (new)

Read-only context:
- `.devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/tierc_provenance_done_gate_and_shift_left_replay.md`
- `.devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/bdd_scenarios.md`
- `tests/test_ohk_revise_and_replay.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Separating `EXIT_SKIPPED = 3` in standalone `replay_task_text.py --run-rows` from `R8 SKIP` (`exit 0`) in `check_epic_readiness.py --replay` satisfies `#2134` without breaking `OHK-EC-02` (`LCD-1`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/replay_task_text.py` (`474` lines): `_task_skip_reason` (`L280-L291`), `replay_task` (`L294-L359`), `replay_epic_in_worktree` (`L361-L445`), `main` (`L448-L474`), plus new `EXIT_SKIPPED`, new `parse_run_directives`, and new `_write_replay_proof`.
  - `skills/dev-implementation/resources/scripts/check_epic_readiness.py` (`1662` lines): `check_baseline` (`L1232-L1330`), `main` (`L1559-L1620`).
  - `skills/dev-designer/SKILL.md` (`105` lines): Step 1, Checkpoint, Step 2, Step 3.
  - `skills/dev-designer/references/task-template-examples.md` (`200+` lines): `Case A — Hub Mode` (`L87-L96`).
  - `skills/dev-designer/references/verification-rows.md` (`221` lines): `How to Read the Examples`, `Tier C1 vs. Tier C2 Standard Across All 6 Stacks`, `Rust`, `Flutter`.
  - `skills/dev-implementation/SKILL.md` (`200+` lines): Phase 0 (`L1-L80`), Phase 2 (`L81-L160`).
  - `skills/dev-implementation/references/worker-execution-rules.md` (`200+` lines): Verification & Rerun Rules (`L1-L120`).
- **Downstream Callers**: `tests/test_ohk_revise_and_replay.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: TPDR-HP-05, TPDR-EC-05, TPDR-ST-05, TPDR-AR-05, TPDR-FR-05

```gherkin
Scenario: [TPDR-HP-05] [Tier C - Integration] replay_task_text executes Run: directives between RED and GREEN and writes a SHA-bound replay_proof.json
Given a temporary git repository with a command-driven task declaring a "Run:" fenced bash block that generates a tracked output file after RED and before GREEN
When "replay_task_text.py --run-rows" and "check_epic_readiness.py --replay" execute
Then the "Run:" command executes after RED and before GREEN, both commands exit 0, and ".devtool/epic/demo/replay_proof.json" records the current HEAD "base_commit" and task list

Scenario: [TPDR-EC-05] [Tier C - Integration] replay_epic_in_worktree classifies missing-toolchain BLOCKED rows as R8 SKIP (environment) and supports --replay-worktree
Given a temporary git repository whose TIER-B row fails with missing toolchain ("exit 2" / "command not found") inside an unbootstrapped temporary worktree and a pre-bootstrapped worktree passed via "--replay-worktree"
When "check_epic_readiness.py --replay" runs without bootstrap and then with "--replay-worktree"
Then the unbootstrapped run reports "R8 SKIP (environment)" instead of "R8 FAIL", and the "--replay-worktree" run executes inside the supplied worktree without deleting it

Scenario: [TPDR-ST-05] [Tier C - Integration] Standalone replay_task_text --run-rows exits 3 with SKIPPED summary while check_epic_readiness --replay maps it to R8 SKIP exit 0
Given a temporary git repository with a command-driven task containing zero literal patch directives and zero "Run:" directives
When "replay_task_text.py --run-rows" runs directly and then "check_epic_readiness.py --replay" runs on the same epic
Then standalone "replay_task_text.py --run-rows" prints "SKIPPED:" and exits 3, while "check_epic_readiness.py --replay" emits "R8 SKIP" and exits 0

Scenario: [TPDR-AR-05] [Tier C - Integration] Replay engine rejects an exit-0 Run: directive writing outside Allowed files and cleans up temporary worktrees on non-zero failures
Given a temporary git repository with (a) a task whose exit-0 "Run:" directive creates an undeclared file outside Allowed files (including inside "--replay-worktree"), and (b) a task whose "Run:" directive exits non-zero inside "replay_epic_in_worktree"
When "replay_task" and "replay_epic_in_worktree" execute on (a) and (b)
Then (a) fails closed reporting the out-of-scope write, and (b) returns a non-zero exit code while removing the temporary detached git worktree cleanly

Scenario: [TPDR-FR-05] [Tier C - Integration] Unbootstrapped replay failure recovers cleanly when re-run with --replay-worktree on a bootstrapped checkout
Given a temporary git repository where bare "replay_epic_in_worktree" reports "R8 SKIP (environment)" due to a missing local binary
When the author supplies a bootstrapped worktree via "--replay-worktree <path>"
Then every task row executes and passes, updating "replay_proof.json" with the current HEAD commit
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_replay_engine_integration.py::test_tpdr_hp_05_replay_run_directive_and_proof_json` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_replay_engine_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ohk_revise_and_replay.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/replay_task_text.py skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_tpdr_replay_engine_integration.py && ruff format --check skills/dev-implementation/resources/scripts/replay_task_text.py skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_tpdr_replay_engine_integration.py && mypy skills/dev-implementation/resources/scripts/replay_task_text.py skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_tpdr_replay_engine_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/tpdr-task-05.xml tests/test_tpdr_replay_engine_integration.py` | exit 0; results build/test-results/tpdr-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/replay_task_text.py:280-474`, `LCD-1`)**:
  - Define `EXIT_SKIPPED = 3`.
  - Add `parse_run_directives(task_text: str) -> list[str]` matching `Run:` or `Run after edits:` immediately followed by a fenced `bash`/`sh`/`shell` code block.
  - Add `_write_replay_proof(root: Path, epic_dir: str, replayed: list[str], skipped: list[str], skipped_env: list[str], *, base_commit: str) -> Path` calling `package_epic.compute_replay_proof_digests()` (excluding `*.vi.md` via `_epic_docs.iter_task_files()`) and writing `.devtool/epic/<epic_dir>/replay_proof.json` with `schema_version`, `base_commit`, `replayed_tasks`, `skipped_tasks`, `skipped_env_tasks`, `allowed_files`, `allowed_files_sha`, and `task_contracts_sha`.
  - In `replay_epic_in_worktree`, accept `replay_worktree: Path | None = None`; validate HEAD equivalence against `root` when supplied, only remove the worktree in `finally:` when `replay_worktree is None`, and enforce Allowed/protected-path diff checks around every `Run:` directive.

## Definition of Done

- [x] `replay_task_text.py` bootstraps temp worktrees, supports `--replay-worktree`, and classifies missing-toolchain failures as `R8 SKIP (environment)` (V2, V5) — exit 0, 26 passed
- [x] `replay_task_text.py` executes `Run:` directives between RED and GREEN, exits `3` (`SKIPPED:`) on standalone skipped `--run-rows`, and writes `replay_proof.json` (V2, V3, V5) — exit 0, 26 passed (V2/V5), 7 passed (V3)
- [x] Skill docs (`dev-designer` and `dev-implementation`) updated concisely without breaking frontmatter or markdown lint (V2, V5) — exit 0, 5 docs checked with 0 findings
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Python Allowed files (V4) — exit 0, 0 issues

## Dependencies & Blockers

- Blocked by: [Task 03](task_03_stage3_revise_links_and_readiness_gates.md), [Task 04](task_04_shift_left_resolver_and_pre_review_gates.md)

## References & Rollback

- Rollback: revert the Task 05 commit.
