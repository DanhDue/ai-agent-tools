---
id: "task_08_runner_back_pressure_gate_and_gate5_lines"
status: "done"
priority: "high"
assignee: null
epic: "project_charter_backpressure"
dueDate: null
created: "2026-12-14T16:30:00+07:00"
modified: "2026-12-15T13:14:11Z"
completedAt: "2026-12-15T13:14:11Z"
labels: ["architecture", "concurrency", "back_pressure"]
order: "a08"
review_tier: "full"
---

# Task 08: Runner: the Back-Pressure Gate Before Stage 3 and the Load-Bearing Lines at Gate 5

Epic: [project_charter_backpressure](../../epic/project_charter_backpressure/project_charter_backpressure.md)

## Requirement Analysis

The lifecycle runner opens Stage 3 on its own, and under Full Auto it does so for a queue of epics. This task makes the runner run the back-pressure check once per epic before Stage 3 and halt on `stop`, and makes its final report print, under the `HUMAN_READ_REQUIRED:` line, the load-bearing paths the audit recorded.

## Files

Allowed files:
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_pcb_runner_integration.py` (new)

Read-only context:
- `.devtool/epic/project_charter_backpressure/project_charter_backpressure.md`
- `.devtool/epic/project_charter_backpressure/bdd_scenarios.md`
- `scripts/back_pressure.py` (new)
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `scripts/_state_envelope.py`
- `tests/pcb_support.py` (new)
- `tests/dtrp_support.py`
- `tests/test_dtrp_runner_critic_and_reports_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The gate runs once per epic: the same branch of `_run_stages` serves a fresh entry and a resume, so the state remembers that the check passed.
- A check that cannot be evaluated is a stop, never a pass.
- `_human_read_line` is not changed: the audit already places `load-bearing-path` before the critic code, which is the order the runner rebuilds.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (7709 lines): `_dev_config` (L100-L101), `PipelineState` and `from_dict` (L631-L671), `self.quota_gate` in `__init__` (L1075), `_halt_with_decision` (L1441-L1482), the `IMPLEMENTATION` branch of `_run_stages` (L1992-L1998), `_human_read_line` (L6537-L6560), `render_final_executive_report` (L6562-L6645, the call of `_human_read_line` at L6589); `render_unified_gate5_report` (L6959-L7041, the per-epic loop that calls `_critic_gate5_block` at L7014-L7023); `sync_gate_ledger` (L1854-L1877) and its two Gate 4 call sites (L4646, L5924); new `_back_pressure`, `_back_pressure_gate`, module-level `_load_bearing_gate5_lines`.
- **Downstream Callers**: `tests/test_lifecycle_runner.py` and the runner suites of the REGRESSION rows; `d3nexus lifecycle-runner`.
- **Cross-Platform Bridges**: the runner state file (one new key), the pending decision of kind `blocker`, the final executive report and the unified queue report.
- **Target Coverage Threshold**: the gate has a test for `ok` or `warn`, `stop`, a raising evaluation, a resumed state and an old state file; the report has a test with and without recorded paths.

### BDD SCENARIOS

Covers: PCB-HP-10, PCB-HP-14, PCB-ST-05, PCB-ST-06, PCB-ST-07, PCB-ST-10, PCB-FR-08, PCB-FR-10, PCB-FR-11, PCB-FR-12

```gherkin
Scenario: [PCB-HP-10] [Tier C - Integration] The runner's Gate 5 report names the load-bearing paths
Given a runner on the fixture repository and a current "build/quality/epic_audit.json" with "human_read" true, "reasons" ["load-bearing-path"] and "load_bearing" ["scripts/verify.sh", "src/pay/ledger.py"]
When "render_final_executive_report" runs
Then the report contains the line "HUMAN_READ_REQUIRED: yes reasons=load-bearing-path"
And the next non-blank lines are "This epic changed load-bearing paths; read these diffs line by line:", "- scripts/verify.sh" and "- src/pay/ledger.py"
When the receipt is still current and its "head_sha" names an earlier commit than HEAD
Then the report also contains a line that begins "Load-bearing paths: commits after the audit at "

Scenario: [PCB-HP-14] [Tier C - Integration] The unified Gate 5 report names the load-bearing paths of each epic
Given a summary of one queue epic whose worktree holds a current "build/quality/epic_audit.json" with "load_bearing" ["scripts/verify.sh", "src/pay/ledger.py"]
When "render_unified_gate5_report" runs for that summary
Then the report contains the line "This epic changed load-bearing paths; read these diffs line by line:" followed by "- scripts/verify.sh" and "- src/pay/ledger.py"
When the receipt holds an empty "load_bearing" list
Then the report does not contain "This epic changed load-bearing paths"
When the worktree holds no "build/quality/epic_audit.json"
Then the report contains the line "Load-bearing paths: unknown (no current audit receipt)"

Scenario: [PCB-ST-05] [Tier C - Integration] The runner checks the queue once per epic
Given a runner whose state is in the stage "implementation" with "back_pressure_checked" false, a back-pressure evaluation that returns the status "warn", and a stubbed "step_implementation" that returns true
When the runner runs
Then stdout contains one line that begins "BACK_PRESSURE: status=warn", "step_implementation" was called once and the saved state has "back_pressure_checked" true
When the runner runs again with that state
Then the back-pressure evaluation is not called a second time

Scenario: [PCB-ST-06] [Tier C - Integration] A stop halts the runner before Stage 3
Given a runner whose state is in the stage "implementation" with "back_pressure_checked" false and a back-pressure evaluation that returns the status "stop"
When the runner runs
Then it returns 1, "step_implementation" was not called, the halt reason is "BACK_PRESSURE_STOP" and the saved state has the stage "implementation" and "back_pressure_checked" false
And the pending decision of "demo" has the kind "blocker" and a reason that names "--release"
When the back-pressure evaluation then returns the status "warn" without a release and the runner runs again with that state
Then it returns 1 and "step_implementation" was not called
When the evaluation returns the status "warn" with a recorded release and the runner runs again
Then "step_implementation" is called once, the saved state has no halt reason and "demo" has no pending decision

Scenario: [PCB-ST-07] [Tier C - Integration] A runner state written before this epic loads with the check pending
Given a runner state file that holds no key "back_pressure_checked"
When the runner loads it
Then the loaded state has "back_pressure_checked" false

Scenario: [PCB-ST-10] [Tier C - Integration] An expired Full Auto window halts before the queue is checked
Given a runner whose state is in the stage "implementation" with "back_pressure_checked" false and whose Full Auto TTL check halts
When the runner runs
Then it returns 1, the back-pressure evaluation was not called and the saved state has "back_pressure_checked" false

Scenario: [PCB-FR-08] [Tier C - Integration] A failing evaluation stops the runner
Given a runner whose state is in the stage "implementation" with "back_pressure_checked" false and a back-pressure evaluation that raises "OSError"
When the runner runs
Then it returns 1, "step_implementation" was not called and the halt reason is "BACK_PRESSURE_STOP"

Scenario: [PCB-FR-10] [Tier C - Integration] An error stop reaches the halt with its reason and without the release advice
Given a runner whose state is in the stage "implementation" with "back_pressure_checked" false and a back-pressure evaluation that returns the status "stop" with the error "charter is not valid JSON"
When the runner runs
Then it returns 1 and the reason of the pending decision of "demo" contains "charter is not valid JSON" and does not contain "--release"

Scenario: [PCB-FR-11] [Tier C - Integration] The runner records a gate in a repository that has no scripts directory of its own
Given a runner on the fixture repository, which holds no "scripts/resume_context.py", has a committed ".devtool/GATE_LEDGER.md" with one Gate 4 row for "alpha", no ".devtool/state/gate_ledger.jsonl" and a clean tree
When "sync_gate_ledger" runs for gate 4 with the text "Gate 4 passed"
Then it returns true, ".devtool/state/gate_ledger.jsonl" of the repository holds the Gate 4 row of "alpha" and a Gate 4 entry for "demo", and "git status --porcelain" prints nothing there

Scenario: [PCB-FR-12] [Tier C - Integration] A Gate 4 that cannot be recorded halts the runner
Given a runner at the point where Gate 4 has passed and a "sync_gate_ledger" that returns false
When the runner completes Gate 4, on the verification path and on the fast path
Then each run halts with the reason "GATE_LEDGER_SYNC_FAILED" and the pending decision of "demo" has the kind "blocker"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_runner_integration.py::test_pcb_st_06_a_stop_halts_the_runner_before_stage_3` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_runner_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_vint_reports_and_briefs_integration.py tests/test_fam_runner_arbiter.py tests/test_fam_end_to_end_acceptance.py tests/test_fam_skill_contracts.py tests/test_fpg_runner_personas.py tests/test_fpg_acceptance.py tests/test_gfhs_fast_path_and_runner.py tests/test_rpe_lifecycle_and_docs.py tests/test_phase3_watchdog_se12_and_c7.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 -k "not test_tto_ec_06" tests/test_urc_lifecycle_runner_review_config.py tests/test_rpe_review_exhaustion.py tests/test_trc_runner_and_acceptance.py tests/test_g4t_pre_review_gate.py tests/test_token_throttling_acceptance.py scripts/test_resume_context.py tests/test_dtrp_critic_run_integration.py tests/test_dtrp_critic_design_pass_integration.py tests/test_dtrp_runner_critic_and_reports_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_pcb_runner_integration.py && ruff format --check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_pcb_runner_integration.py && mypy skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_pcb_runner_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/pcb-task-08.xml tests/test_pcb_runner_integration.py` | exit 0; results build/test-results/pcb-task-08.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`lifecycle_runner.py`)**: `PipelineState` is a dataclass whose `from_dict` reads each key with `data.get(<key>, <default>)`. `__init__` stores `self.quota_gate = _dev_config().cmd_quota_check` so that tests replace it. In `_run_stages` the branch `if self.state.active_stage == StageName.IMPLEMENTATION.value:` prints a dry-run line when `dry_run`, otherwise returns 1 when `self._check_full_auto_ttl_or_halt()` is true and then calls `self.step_implementation()`. `_halt_with_decision(*, halt_reason, checkpoint_event, decision_kind, decision_reason, ...)` disarms Full Auto when armed, writes the checkpoint, records the pending decision, sets the stage `halted` with the halt reason and saves the state; generic halts pass `checkpoint_event="runner_halted"`. `_read_quality_receipt("epic_audit.json")` returns a pair whose second value is the receipt dict when it is current. `render_final_executive_report` builds a list of lines that holds `self._human_read_line(),` followed by `"",` and the critic block.
- **Source (`back_pressure.py`, Task 06)**: `evaluate(primary_root, epic) -> Evaluation` with `status`, `line()` and `exit_code()`.
- **New contract — state**: `PipelineState.back_pressure_checked: bool = False`, read in `from_dict` with `bool(data.get("back_pressure_checked", False))`.
- **New contract — loader and attribute**: `_back_pressure()` returns `_load_kit_module("back_pressure", "scripts/back_pressure.py")`, as `_dev_config()` does for `dev_config`. `__init__` stores `self.back_pressure_eval: Any = _back_pressure().evaluate`.
- **New contract — `_back_pressure_gate(self) -> bool`**: return True at once when `self.state.back_pressure_checked` is true. Otherwise call `self.back_pressure_eval(<primary root>, self.epic_slug)`, where the primary root is `_load_full_auto_module().resolve_primary_repo_root(self.root)`, as in `_check_full_auto_ttl_or_halt` (L1189-L1199). On an exception, or a result whose status is `stop`, call `self._halt_with_decision(halt_reason="BACK_PRESSURE_STOP", checkpoint_event="runner_halted", decision_kind="blocker", decision_reason=<reason>)`, then set `self.state.active_stage = StageName.IMPLEMENTATION.value`, save the state and return False. `<reason>` is the line (for an exception: its text); then, when the result has a non-empty `error`, a newline and `error: <error>`; then a newline and the module constant `BACK_PRESSURE_RECOVERY`, or `BACK_PRESSURE_ERROR_RECOVERY` for an exception or a non-empty `error`. `BACK_PRESSURE_RECOVERY` is `To continue: finish an epic of the queue, or run "d3nexus back-pressure --epic <slug> --release --confirm-text <words>"; then re-arm Full Auto Mode if it was armed and run the runner again.` `BACK_PRESSURE_ERROR_RECOVERY` is `To continue: repair the charter or the gate ledger named above; then re-arm Full Auto Mode if it was armed and run the runner again.` The stage is put back because `_halt_with_decision` sets it to `halted`, which a re-run does not leave (L2039-L2041), and `--reset-stage` in a queue is passed to every epic (L7394-L7402). The kind is `blocker` because the task dashboard raises only `quota` and `blocker` decisions (`check_tasks.py` L5688). When `self.state.halt_reason` is `BACK_PRESSURE_STOP` and the result is `warn` with `released` false, halt again in the same way: after a stop of this epic only `ok` or a recorded release passes, because the halt disarmed Full Auto Mode and the queue reads `warn` on a lenient tier from then on. Otherwise print the line, set `back_pressure_checked` true and, when `self.state.halt_reason` is `BACK_PRESSURE_STOP`, set `halt_reason` and `last_error` to None and clear the epic's pending decision with `_state_envelope().clear_pending_decision` (`scripts/_state_envelope.py` L1245; take its arguments from there); save the state and return True.
- **New contract — `_run_stages`**: in the `IMPLEMENTATION` branch, when not `dry_run`, keep `self._check_full_auto_ttl_or_halt()` first and return 1 when it is true, as today; then call `self._back_pressure_gate()` and return 1 when it is False; then `self.step_implementation()`. The TTL check comes first because with an expired window the queue reads `warn`, the flag would be saved, and the stop would be skipped after a re-arm.
- **New contract — `_load_bearing_gate5_lines(root: Path) -> list[str] | None`**, a module-level function beside `_critic_gate5_block` (L177): read `<root>/build/quality/epic_audit.json`; it is current when it is a JSON object whose `code_tree_sha` equals `_verify_polyglot_registry().compute_code_tree_fingerprint(root)`, the test of `_read_quality_receipt` (L6505-L6526); without a current receipt (absent, unreadable, not an object, stale, or a fingerprint error) return None. When the current receipt's `load_bearing` is a non-empty list of strings return `["This epic changed load-bearing paths; read these diffs line by line:", *[f"- {path}" for path in sorted(paths)]]`, else `[]`. In both cases, when the current receipt holds a `head_sha` that differs from `git rev-parse HEAD` in `root`, append `Load-bearing paths: commits after the audit at <first 8 characters of head_sha> are not listed`: a receipt stays current across commits under `docs/**`, which the fingerprint leaves out. In `render_final_executive_report` insert `*(_load_bearing_gate5_lines(self.root) or []),` directly after `self._human_read_line(),`. In `render_unified_gate5_report`, inside the per-epic loop, extend the lines with `_load_bearing_gate5_lines(Path(str(item.get("worktree") or primary_root)))` directly after the `_critic_gate5_block(...)` lines of that epic; when it returns None, add the single line `Load-bearing paths: unknown (no current audit receipt)` instead.
- **New contract — `sync_gate_ledger`**: when `self.root / "scripts" / "resume_context.py"` is not a file, do not return False and do not run a script: append one entry to `<primary_root>/.devtool/state/gate_ledger.jsonl`, with `primary_root = _load_full_auto_module().resolve_primary_repo_root(self.root)` (the call at L1198). The entry is one JSON object on one line with the keys `record_gate_approval` writes (`scripts/resume_context.py` L1688-L1696): `timestamp` (UTC ISO), `epic` (`self.epic_slug`), `gate` (the integer), `commit` (`git rev-parse --short HEAD` in `self.root`, or `unknown`), `approved`, `deviations` (an empty string) and `by`. Create the `state` directory when it is missing, open the file in append mode and hold an exclusive `fcntl.flock` on that handle. Under the lock first call `_resume_context().hydrate_gate_ledger_jsonl_if_needed(...)` (the loader at L116-L117; `scripts/resume_context.py` L462-L511) with the `.devtool` directory of `primary_root`: it copies into the jsonl file the rows of `.devtool/GATE_LEDGER.md` that the file lacks and writes nothing else. Then write the entry and return True; return False on `OSError`. The hydration comes first because it is count-based (L485): a jsonl file that the fallback created with as many rows as the Markdown ledger holds would never receive the Markdown rows, and the next render would drop them. The fallback never creates or changes `.devtool/GATE_LEDGER.md` or `.devtool/.memory.lock`: the first is tracked in consumer repositories, the second is not ignored in the runner fixtures (`RUNNER_IGNORE`, `tests/dtrp_support.py` L582, ignores `.devtool/state/` only), and `run_gate4` requires an empty `git status --porcelain` (L4578-L4585). Neither file loses a row: the queue check reads the jsonl file together with the Markdown ledger, and the next `resume_context.py --gate` renders the Markdown ledger from the jsonl file (`render_gate_ledger_markdown`, L513), which after the hydration holds every Markdown row. The path with a script under `self.root` does not change. Without the fallback a runner in a consumer repository records no gate and the queue count stays 0.
- **New contract — a Gate 4 that is not recorded**: at the two places that call `self.sync_gate_ledger(4, ...)` after Gate 4 has passed (L4646, the verification path, and L5924, the fast path), a return value of False calls `self._halt_with_decision(halt_reason="GATE_LEDGER_SYNC_FAILED", checkpoint_event="runner_halted", decision_kind="blocker", decision_reason="Gate 4 passed but could not be recorded in the gate ledger; record it with resume_context.py --gate 4 and run the runner again.")` and the enclosing method returns its failure value. The other callers of `sync_gate_ledger` do not change. Six test files name `sync_gate_ledger`; with the fallback above a fixture repository that does not mock it gets a line in `.devtool/state/gate_ledger.jsonl`, which the fixtures ignore, so `tests/test_dtrp_runner_critic_and_reports_integration.py` (`test_dtrp_st_08` and `test_dtrp_fr_09` complete Gate 4 twice without a mock) keeps a clean tree. If an existing runner suite fails because of the recording, stop and report; do not edit that suite.
- **Decision — fixtures**: build the runner the way `tests/test_dtrp_runner_critic_and_reports_integration.py` does, with `dtrp_support.lifecycle_runner_module()`; write the receipt with `dtrp_support.write_audit_receipt(repo, human_read=True, reasons=["load-bearing-path"])` and add the key `load_bearing` to the file it returns; replace `runner.back_pressure_eval` and `runner.step_implementation` with recording stubs; read the pending decision with `dtrp_support.pending_decision(repo)`. The stub evaluation returns a `types.SimpleNamespace` with `status`, `error`, `released` and `line`. For PCB-ST-10 replace `runner._check_full_auto_ttl_or_halt` with a stub that returns True. For PCB-HP-14 build the summary the way that test file's `summary()` helper does, with `worktree` pointing at the fixture repository.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_pcb_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[PCB-EC-04] [Tier C - Integration]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies and give read-only git fixtures module scope.

## Definition of Done

- [x] With `ok` or `warn` the runner prints the line once, starts Stage 3 and saves `back_pressure_checked` true; a second run does not evaluate again (V2) — exit 0, 14 passed
- [x] With `stop`, and with a raising evaluation, the runner returns 1, does not start Stage 3, records the halt reason `BACK_PRESSURE_STOP` and a pending decision of kind `blocker` whose reason names `--release`, puts the stage back to `implementation` and leaves the flag false; a re-run repeats the check, halts again on `warn` without a release and, when it passes, clears the halt reason and the pending decision (V2) — exit 0, 14 passed
- [x] An error stop puts its error and no release advice into the reason; an expired Full Auto window halts before the queue is evaluated (V2) — exit 0, 14 passed
- [x] A state file without the key loads with the flag false (V2) — exit 0, 14 passed
- [x] `sync_gate_ledger` records a gate in a repository without `scripts/resume_context.py`, writing only `.devtool/state/gate_ledger.jsonl` after copying into it the Markdown ledger rows it lacks, and a Gate 4 that cannot be recorded halts with `GATE_LEDGER_SYNC_FAILED` on both paths; a receipt older than `HEAD` adds the line about commits after the audit (V2) — exit 0, 14 passed
- [x] The final report prints the sentence and the sorted paths directly under the `HUMAN_READ_REQUIRED:` line, the unified queue report prints them for each epic and one `unknown` line without a current receipt, and neither prints the sentence when the receipt holds no path (V2) — exit 0, 14 passed
- [x] Every existing runner suite passes unchanged (V3, V4) — exit 0, V3 237 passed (4 subtests), V4 160 passed (2 deselected)
- [x] Lint, format and type checks pass on both files (V5) — exit 0, ruff check/format and mypy clean
- [x] The assigned scenarios pass with a fresh JUnit report (V6) — exit 0, 14 passed, fresh build/test-results/pcb-task-08.xml

## Dependencies & Blockers

- Blocked by [Task 05](task_05_audit_load_bearing_section.md).
- Blocked by [Task 06](task_06_back_pressure_check.md).

## References & Rollback

- Reference HLD: [project_charter_backpressure.md](../../epic/project_charter_backpressure/project_charter_backpressure.md)
- Rollback: Revert `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`; delete `tests/test_pcb_runner_integration.py`.
