---
id: "task_10_critic_design_pass_and_overrule"
status: "done"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T23:30:10Z"
completedAt: "2026-12-13T23:30:10Z"
labels: ["architecture", "contract"]
order: "a10"
review_tier: "full"
---

# Task 10: Critic Design Pass, the First-Review-Provider Exclusion and the Overrule Command

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

Under Full Auto Mode the critic also reads the HLD and the BDD suite before any task file exists. This task adds the design target to the kind `critic`, keeps the provider that will run the Principal Review out of the design pass, connects the outcome to Full Auto Mode, and adds the command by which Role 1.0 overrules an `oppose`.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/dtrp_support.py`
- `tests/test_dtrp_critic_design_pass_integration.py` (new)

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/critic_review.py` (new)
- `scripts/full_auto_mode.py`
- `scripts/persona_config.py`
- `scripts/agy_profile_pool.py`
- `tests/test_dtrp_critic_run_integration.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The design pass and the Principal Review read the same documents. If the same provider ran both, the design would again have one outside viewpoint, so the derived order drops the provider the review would pick first.
- That provider is predicted by calling what the review walker calls, not by restating its rules: for the agy pool that is `acquire` with `dry_run=True`, which applies every skip rule the pool has now or gains later. `select_provider_by_quota` asks one profile and passes no model, and a hand-written copy of the pool's rules missed disabled, leased and busy profiles.
- A design pass run by hand informs and halts nothing; only an armed Full Auto run gives it a consequence.
- Exit code 4 lets a caller tell a halt from a missing record (HLD SE-10).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (6122 lines): `_call_quota_fetcher` (L399), `evaluate_provider_quota` (L434), `blocking_changes` (L969), `_resolve_candidate_providers` (L2961-L3068), `_make_agy_pool_fetcher` (L3184), the pre-launch tests of `_run_with_candidate_exhaustion` (L3277-L3293 for `claude`, `codex` and `kiro`; L3399-L3470 for `agy` with a pool, the `pool_mod.acquire` call at L3441-L3453; L3624-L3638 for `agy` without one), `main` (L5981-L6122); new `first_review_provider`, `critic_decision`. The functions that Task 09 adds for the kind `critic` are extended.
  - `tests/dtrp_support.py`: helpers to arm Full Auto Mode in a fixture and to read its state, appended to the module of `make_design_repo` and `readiness` (Task 03).
  - `tests/test_dtrp_critic_design_pass_integration.py` (new).
- **Downstream Callers**: `tests/test_dtrp_critic_run_integration.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_urc_external_review_integration.py`, `tests/test_dtrp_full_auto_design_pass_integration.py`, `tests/test_fam_state_and_ledger.py`.
- **Cross-Platform Bridges**: `.devtool/epic/<epic_dir>/critic_design.json`; the line `DESIGN_CRITIC_OPPOSE:` and exit code 4; the Full Auto state, ledger and pending decisions written through `full_auto_mode.apply_design_critic_outcome`.
- **Target Coverage Threshold**: the halt, the overrule and its reuse, the exclusion in both of its outcomes with a depleted host profile beside a usable pool profile and with a disabled pool profile, and the unarmed run have a test.

### BDD SCENARIOS

Covers: DTRP-ST-04, DTRP-ST-06, DTRP-AR-03, DTRP-AR-04, DTRP-AR-08, DTRP-AR-09

```gherkin
Scenario: [DTRP-ST-04] [Tier C - Integration] A design oppose under Full Auto Mode disarms and stops
Given the fixture repository with a valid feature HLD, no task file, Full Auto Mode armed for "demo" and the stub provider replying "oppose" with strongest_objection "two services own the same table"
When "run_external_review.py run --kind critic --target design --epic-dir demo --base main --auto-quota" runs
Then it exits with code 4 and stdout contains a line beginning "DESIGN_CRITIC_OPPOSE: provider="
And ".devtool/epic/demo/critic_design.json" has "position" "oppose" and a "design_sha"
And the Full Auto state has "armed" false and "disarmed_reason" "DESIGN_CRITIC_OPPOSE"
And the state envelope holds a pending decision of kind "blocker" for "demo" whose text contains "two services own the same table"

Scenario: [DTRP-ST-06] [Tier C - Integration] An overruled oppose does not halt a re-armed run
Given the state after DTRP-ST-04 with the record committed
When "run_external_review.py critic-decision --epic-dir demo --decision \"Proceed: the table split is planned in the next epic\"" runs
Then it exits with code 0 and the record has "overrule.words" equal to that text and "overrule.design_sha" equal to the record's "design_sha"
When the changed record is committed, Full Auto Mode is armed again, the stub provider list of calls is cleared and the design pass command runs again
Then it exits with code 0, the list of calls is empty and Full Auto Mode is still armed
And "run_external_review.py critic-report --epic-dir demo --base main" prints a line containing "overruled by Role 1.0" and "Proceed: the table split is planned in the next epic"

Scenario: [DTRP-AR-03] [Tier C - Integration] The design pass leaves the first review provider alone
Given the fixture repository with a valid feature HLD, the review settings with every quota sufficient, no "critic_priority" and the stub provider replying "no-objection"
When the design pass runs with "--target design --auto-quota"
Then the only provider called is "codex" and the record has "provider" "codex"
Given the same repository with "review.provider_priority" set to ["codex", "claude", "kiro"]
When the design pass runs again with "--force"
Then it exits with code 3, no provider is called and stdout contains a line beginning "CRITIC_REVIEW: missing"

Scenario: [DTRP-AR-04] [Tier C - Integration] A design pass run by hand halts nothing
Given the fixture repository with a valid feature HLD, no Full Auto state file and the stub provider replying "oppose"
When the design pass runs with "--target design --auto-quota"
Then it exits with code 0, "critic_design.json" has "position" "oppose", no decision ledger file exists and the state envelope holds no pending decision for "demo"

Scenario: [DTRP-AR-08] [Tier C - Integration] The exclusion follows the agy pool, not the host profile
Given the fixture repository with a valid feature HLD, the review settings, no "critic_priority", an agy pool holding "poolA", a stub quota fetcher that reports the agy host profile below its thresholds and "poolA" sufficient, and the stub provider replying "no-objection"
When the design pass runs with "--target design --auto-quota"
Then the only provider called is "codex"
And "run_external_review.py critic-eligibility --epic-dir demo --target design" prints the line "CRITIC_ELIGIBLE: codex design_family=anthropic order=derived"

Scenario: [DTRP-AR-09] [Tier C - Integration] A disabled pool profile does not make agy the first review provider
Given the fixture repository with a valid feature HLD, the review settings with every quota sufficient, no "critic_priority", an agy pool whose only entry "poolA" has "max_concurrent" 0, and the stub provider replying "no-objection"
When "run_external_review.py critic-eligibility --epic-dir demo --target design" runs
Then stdout contains the line "CRITIC_ELIGIBLE: agy design_family=anthropic order=derived" and the agy pool leases file is the same before and after the command
When the design pass runs with "--target design --auto-quota"
Then it exits with code 3, no provider is called, "codex" in particular is not called, and stdout contains a line beginning "CRITIC_REVIEW: missing"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_design_pass_integration.py::test_dtrp_st_04_a_design_oppose_under_full_auto_mode_disarms_and_stops` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_design_pass_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_run_integration.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_urc_external_review_integration.py tests/test_dtrp_full_auto_design_pass_integration.py tests/test_fam_state_and_ledger.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_external_review.py tests/dtrp_support.py tests/test_dtrp_critic_design_pass_integration.py && ruff format --check tests/dtrp_support.py tests/test_dtrp_critic_design_pass_integration.py && mypy skills/dev-implementation/resources/scripts/run_external_review.py tests/dtrp_support.py tests/test_dtrp_critic_design_pass_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-10.xml tests/test_dtrp_critic_design_pass_integration.py` | exit 0; results build/test-results/dtrp-task-10.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source**: Task 09 left `run_critic(args)` handling the code target. `_resolve_candidate_providers(root, args, kind, real_home)` returns the review candidates as `(provider, model_id, thinking)` in priority order, with the thresholds. The review walker launches a provider only when its binary resolves and then, for `claude`, `codex` and `kiro`, when `evaluate_provider_quota(provider, quota, thresholds=..., model_id=...)` accepts the quota read through `_call_quota_fetcher`; for `agy` with pool entries it asks `agy_profile_pool.acquire(owner, real_home=..., host_profile=..., quota_pool=..., thresholds=..., fetcher=<from _make_agy_pool_fetcher>, resident_probe=..., wait_seconds=0, exclude_profiles=..., required_model=model_id, selection_strategy="max_headroom")`, which skips a profile as `disabled` (`max_concurrent <= 0`), `exhausted`, `leased`, `resident_process`, `model_not_offered` or for quota (`scripts/agy_profile_pool.py` L1484-L1545) and returns an `Acquisition` whose `profile` is `None` when none is left; `acquire` also takes `dry_run`, under which every write of the leases file is skipped (L1040-L1068, L1542, L1605, L1632). For `agy` with no pool entry the walker evaluates the quota of the configured `providers.agy.profile`, else the host profile, else `default` (L3624-L3638). `blocking_changes` treats the files of the active epic, its JSON records included, as changes that block a run. `full_auto_mode.is_full_auto_armed` and `apply_design_critic_outcome` (Task 07) are loaded by path from `scripts/full_auto_mode.py`. `critic_review.design_fingerprint`, `read_design_record` and `DESIGN_RECORD` come from Task 06.
- **New contract — target**: `run` gains `--target code|design`, default `code`; `--target design` with a kind other than `critic` is a usage error, exit code 2. For the design target `run_critic` skips the production-change check, renders the prompt with `target="design"`, binds the record to `design_sha = critic_review.design_fingerprint(root, epic_dir)`, writes `.devtool/epic/<epic_dir>/critic_design.json` and prints `CRITIC_REVIEW: position=<position> provider=<provider> family=<family> design=<sha12>`. A design record whose `design_sha` equals the current fingerprint is reused when `--force` is absent: its line is printed and no provider is called. The dirty-tree refusal, the candidate walk, the exit codes 0, 2 and 3 and the `missing` lines are those of the code target. The refusal is deliberate: the caller commits the checkpoint documents before the pass and commits the record after it (the sequence in `design-risk-sections.md`, Task 05).
- **New contract — exclusion**: `first_review_provider(root, args, real_home, *, quota_fetcher, binary_resolver, pool_mod) -> str | None` takes no lease and leaves the pool's leases file unchanged. It walks `_resolve_candidate_providers` for the kind `principal` in order and returns the first provider the walker would launch for an unpinned `--auto-quota` review: the binary resolves; for `claude`, `codex` and `kiro`, `evaluate_provider_quota` with the resolved model accepts the fetched quota (a quota read that raises fails the test); for `agy` with pool entries, the walker's own `pool_mod.acquire(...)` call with the same arguments, no excluded profile and `dry_run=True` returns an `Acquisition` whose `profile` is not `None`; for `agy` with no pool entry, the walker's non-pool test on the configured profile, else the host profile, else `default`. Do not restate any skip rule of the pool in this function. It returns `None` when no provider passes. It is a prediction at call time. For the design target with a derived order, pass `exclude_provider=first_review_provider(...)`. Do not use `select_provider_by_quota` for this. An explicit `review.critic_priority` is followed as written, with no exclusion. `critic-eligibility` gains `--target code|design`; with `design` it applies the same exclusion and therefore reads quota (HLD SE-12).
- **New contract — Full Auto consequence**: after the design target has produced, reused or failed to produce a record, and only when `full_auto_mode.is_full_auto_armed` is true for the epic, call `apply_design_critic_outcome` with the record's `position` (or `None` when there is no record), its `provider`, its `strongest_objection`, `design_sha` set to the current `critic_review.design_fingerprint` (so a missing pass is logged for the design it was attempted on) and `overruled=True` when the record holds an `overrule`. A record of an earlier design is not an outcome of this pass: when no provider produced a record for the current fingerprint, the position passed is `None`. When it returns `halt`, print `DESIGN_CRITIC_OPPOSE: provider=<provider> family=<family> design=<sha12>` and exit 4. Otherwise keep the exit code the pass already has. When Full Auto Mode is not armed nothing else happens, whatever the position: no ledger file is created and no pending decision is recorded.
- **New contract — overrule**: `critic-decision --epic-dir <dir> --decision "<Role 1.0's words>"` adds `overrule: {"words", "design_sha", "recorded_at"}` to a design record whose `position` is `oppose`, with `design_sha` copied from the record, and exits 0. For a missing record, a record with another position, or empty words it writes nothing and exits 2. The command never commits; the caller commits the changed record before the next design pass, which refuses a dirty tree. A new provider call replaces the record and with it the overrule, so an overrule covers only the design it was given for.
- **New contract — `tests/dtrp_support.py`**: add helpers that arm Full Auto Mode for `demo` in a fixture repository through `full_auto_mode.arm_full_auto` and read its state, ledger and pending decisions, all inside `tmp_path`.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] A design `oppose` under armed Full Auto Mode writes the record, disarms with `DESIGN_CRITIC_OPPOSE`, records a `blocker` pending decision that holds the objection and exits 4 (V2) — exit 0, 21 passed
- [x] `critic-decision` records the overrule; once the record is committed a re-armed run reuses it without a call and stays armed, and `critic-report` shows the overrule (V2) — exit 0, 21 passed
- [x] The derived order never uses the first review provider, and exits 3 with a `missing` line when no other provider is eligible (V2) — exit 0, 21 passed
- [x] With the agy host profile depleted and a pool profile sufficient, `agy` is still the excluded provider and `codex` runs the design pass (V2) — exit 0, 21 passed
- [x] With a pool whose only profile is disabled, `codex` is the excluded provider, the design pass exits 3 without a call, and `critic-eligibility` leaves the leases file unchanged (V2) — exit 0, 21 passed
- [x] An unarmed design pass with `oppose` exits 0 and writes neither a ledger nor a pending decision (V2) — exit 0, 21 passed
- [x] The code pass suite, the review suites and the Full Auto suites still pass (V3) — exit 0, 173 passed, 3 subtests passed
- [x] Lint and type checks pass on all three files and the format check passes on the two test files (V4) — exit 0, ruff check clean, 2 files already formatted, mypy no issues in 3 files
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 21 passed, build/test-results/dtrp-task-10.xml fresh

## Dependencies & Blockers

- Blocked by [Task 07](task_07_full_auto_design_pass.md) and [Task 09](task_09_critic_code_pass_and_eligibility.md).

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/run_external_review.py` and `tests/dtrp_support.py` to their state after Task 09; delete `tests/test_dtrp_critic_design_pass_integration.py`.
