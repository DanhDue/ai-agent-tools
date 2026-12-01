---
id: "task_02_lean_tool_output"
status: "done"
priority: "high"
assignee: null
epic: "lifecycle_token_economy"
dueDate: null
created: "2026-12-02T01:00:00+07:00"
modified: "2026-12-01T18:38:56Z"
completedAt: "2026-12-01T18:38:56Z"
labels: ["tooling", "token-economy"]
order: "a02"
---

# Task 02: Lean Tool Output

Epic: [lifecycle_token_economy](lifecycle_token_economy.md)

## Requirement Analysis

`scripts/resume_context.py` prints 25,307 bytes by default and 1,850 bytes with `--compact`, and it was invoked 275
times in the reviewed transcripts. Make the compact summary the default, keep the full output
behind `--full`, and make every state-writing mode print exactly one line.

## Files

Allowed files:
- `scripts/resume_context.py`
- `scripts/test_resume_context.py`
- `tests/test_fpg_checkpoint_and_briefs.py`
- `skills/resume-context/SKILL.md`
- `tests/test_lte_lean_output.py` (new)

Read-only context:
- `.devtool/epic/lifecycle_token_economy/lifecycle_token_economy.md`
- `.devtool/epic/lifecycle_token_economy/bdd_scenarios.md`
- `rules/CRITICAL_RULES.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The startup rule asks the agent to condense the output into five to ten bullets; the compact
  summary is already that size, so the default should be the cheap form.
- `--compact` stays as an alias so existing prompts and skills keep working.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/resume_context.py` (3597 lines): `build_parser` (`L3023-L3231`), the `--compact` argument
    (`L3048-L3052`), `main` (`L3265-L3597`) with the compact branch (`L3537-L3560`) and the default
    harvest after it; `build_compact_context` (`L2273-L2315`).
  - `scripts/resume_context.py` also: `migrate_legacy_storage` (`L259-L278`), `write_epic_state` (`L1022-L1107`),
    the role banner call (`L3327-L3328`) and the `--state` branch (`L3465-L3477`).
  - `scripts/test_resume_context.py` (1073 lines): the full-output title assertions (`L116-L118`,
    `L468-L470`) and the invocations that feed them; `test_cmm_fr_01_legacy_migration`
    (`L330-L349`, read to confirm it still passes unchanged).
  - `tests/test_fpg_checkpoint_and_briefs.py` (1031 lines): the harvest assertion (`L168-L171`)
    and the invocation that feeds it.
  - `skills/resume-context/SKILL.md`: usage text.
  - `tests/test_lte_lean_output.py` (new): Tier C1 tests for the three covered scenarios.
- **Downstream Callers**: every skill that says "run `scripts/resume_context.py` once"; suites
  `scripts/test_resume_context.py`, `tests/test_fpg_checkpoint_and_briefs.py`,
  `tests/test_rsdh_harvester_and_pic.py`, `tests/test_ltsp_harvester_pipeline.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of the changed argument handling.

### BDD SCENARIOS

Covers: LTE-HP-03, LTE-HP-04, LTE-EC-04

```gherkin
Scenario: [LTE-HP-03] [Tier C - Integration] resume_context prints the compact summary by default and the full output on request
Given a fixture repository whose ".devtool/PROJECT_LEDGER.md" holds 40 milestone lines and one active epic state
When "python3 scripts/resume_context.py" runs there, then again with "--compact", then again with "--full"
Then the first two stdout values are identical and shorter than 2500 bytes
And the third stdout contains "PROJECT ARCHITECTURAL LEDGER", "ACTIVE EPIC STATE" and "RECENT PROGRAMMER ACTIVITY"
And the first stdout contains none of those three strings

Scenario: [LTE-HP-04] [Tier C - Integration] State-writing modes print one line
Given a fixture repository
When resume_context.py runs in turn with "--state --epic demo --status S", "--gate 1 --epic demo --approved A", "--checkpoint subagent_returned --epic demo", "--pending-decision D --decision-kind blocker --epic demo" and "--clear-decision --epic demo"
Then every invocation exits 0 and its stdout has exactly 1 line
And the "--state" invocation repeated with "--role orchestrator" prints exactly the 1 stdout line "Recorded state for epic 'demo'"

Scenario: [LTE-EC-04] [Tier C - Integration] The compact alias and the full flag cannot be combined
Given a fixture repository
When "python3 scripts/resume_context.py --full --compact" runs
Then the exit code is 2 and stderr contains "not allowed with argument"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_lean_output.py::TestLteLeanOutput_Integration::test_lte_hp_03_default_output_is_compact` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_lean_output.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m unittest scripts/test_resume_context.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_checkpoint_and_briefs.py tests/test_rsdh_harvester_and_pic.py tests/test_ltsp_harvester_pipeline.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/resume_context.py scripts/test_resume_context.py && ruff format --check scripts/resume_context.py tests/test_fpg_checkpoint_and_briefs.py tests/test_lte_lean_output.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/resume_context.py scripts/test_resume_context.py tests/test_fpg_checkpoint_and_briefs.py tests/test_lte_lean_output.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_lean_output.py --junitxml=build/test-results/lte_task_02.xml` | exit 0; results build/test-results/lte_task_02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/resume_context.py` `L3048-L3052`)**: `--compact` is `action="store_true"` with help "Emit
  epic-scoped compact context bounded to <= 4096 UTF-8 bytes".
- **Source (`scripts/resume_context.py` `L3537-L3560`)**: `main` prints the compact context when `args.compact` is set
  and otherwise falls through to the full harvest, whose sections are printed with
  `print_section` (`L118`) under the titles "0. PROJECT ARCHITECTURAL LEDGER", "1. ACTIVE EPIC
  STATE" and "2. RECENT PROGRAMMER ACTIVITY".
- **New contract — flags**: add `--full` (`action="store_true"`) in a mutually exclusive argparse
  group with `--compact`, so passing both exits 2 with argparse's "not allowed with argument"
  message. With neither flag and no other mode flag, `main` takes the compact branch. With
  `--full` it runs the previous default harvest unchanged. `--json` keeps its current behaviour.
- **Source (`scripts/resume_context.py` `L3327-L3328`, `L3465-L3477`)**: `main` prints the role banner with
  `print_role_banner(args.role)` (five stdout lines) before the mode branches when `--role` is
  given, and the `--state` branch calls `write_epic_state(...)` and returns without printing.
  `--gate`, `--checkpoint`, `--pending-decision` and `--clear-decision` already end with one
  confirmation line each ("Recorded Gate <n> approval for epic '<slug>' at <sha>", "Recorded
  checkpoint '<event>' for epic '<slug>'", "Recorded pending decision for epic '<slug>'",
  "Cleared pending decision for epic '<slug>'").
- **Source (`scripts/resume_context.py` `L259-L278`)**: `migrate_legacy_storage(devtool_dir)` moves a legacy
  `assistant_state.md` and `activity_stream.log` into `state/` and `logs/`. The full harvest runs
  it; `build_compact_context` does not, and `test_cmm_fr_01_legacy_migration` runs the script
  with no mode flag and asserts the migration.
- **New contract — one line**: when the invocation is `--state`, `--gate`, `--checkpoint`,
  `--pending-decision` or `--clear-decision` and it succeeds, stdout holds exactly one line. For
  `--state` that line is new: `Recorded state for epic '<slug>'`. For the other four it is the
  confirmation line quoted above. When one of these five flags is present the role banner and any
  other informational output go to stderr. Failure output and exit codes are unchanged.
- **Source (formatting)**: `scripts/test_resume_context.py` fails `ruff format --check` on the base
  commit, so the TIER-B format check omits that file. Do not reformat it; keep the edit to the
  lines that need `--full`.
- **New contract — side effects**: the no-flag (compact) path keeps every side effect the previous
  default had before rendering, in the same order: the legacy migration below and the
  `sync_window_title` call. Only what is printed changes.
- **New contract — migration**: the no-flag (compact) path calls `migrate_legacy_storage` on the
  same `.devtool` directories the full harvest migrates, before it renders, so
  `test_cmm_fr_01_legacy_migration` passes without being edited.
- **New contract — existing tests**: a test in the two existing test files that runs the script
  with no mode flag and asserts full-output content passes `--full` instead. No assertion is
  removed or weakened.
- **New contract — skill text**: `skills/resume-context/SKILL.md` states that the default is the
  compact summary and that `--full` prints the complete harvest. The file's frontmatter is not
  changed.
- **New contract — tests**: every test is a method of the named `_Integration` class and its
  docstring starts with its bracketed scenario ID. Everything is built under `tmp_path` with
  `GIT_CONFIG_GLOBAL=/dev/null`; production modules are loaded by path under a private name so a
  patch cannot leak to other suites; no test starts a model CLI or reads the real
  `~/.claude/projects`.

## Definition of Done

- [x] With no mode flag the script prints the compact summary, identical to `--compact` and under 2500 bytes on the fixture (V2, V5) — V2 exit 0, 7 passed; V5 exit 0, 7 passed
- [x] `--full` prints the three previous section titles; `--full --compact` exits 2 (V2, V5) — V2 exit 0, 7 passed; V5 exit 0, 7 passed
- [x] The five state-writing modes exit 0 with exactly one stdout line, also with `--role`; legacy storage is still migrated by the default path (V2, V3, V5) — V2 7 passed; V3 exit 0, 42 passed (incl. test_cmm_fr_01_legacy_migration); V5 7 passed
- [x] Existing resume-context and harvester suites pass (V3) — exit 0, unittest OK and 42 passed
- [x] `ruff`, `ruff format --check`, `mypy` and the static verify sections pass (V4) — exit 0, PASS — safe to publish

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [lifecycle_token_economy.md](lifecycle_token_economy.md)
- Rollback: revert `scripts/resume_context.py`, the two existing test files and `skills/resume-context/SKILL.md`; delete `tests/test_lte_lean_output.py`.
