---
id: "task_09_critic_code_pass_and_eligibility"
status: "done"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T23:01:28Z"
completedAt: "2026-12-13T23:01:28Z"
labels: ["architecture", "contract"]
order: "a09"
review_tier: "full"
---

# Task 09: Review Kind critic for the Code Target, Candidate Order, Eligibility and Report

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

This task makes the critic run: a fourth kind of `run_external_review.py` that selects a provider from a model family other than the design author's, records one position on the finished code, and moves to the next candidate when a reply cannot be parsed. It adds the commands `critic-eligibility` and `critic-report`. It carries the HLD's LCD-2: the assumption that the candidate loop can serve the critic through three injected arguments without changing the existing kinds.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/dtrp_support.py`
- `tests/test_dtrp_critic_run_integration.py` (new)

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/critic_review.py` (new)
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `scripts/persona_config.py`
- `skills/dev-implementation/resources/scripts/test_run_external_review.py`
- `tests/test_urc_external_review_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The critic reuses the candidate loop because quota checks, profile rotation, transcript isolation and the modified-tree check are already correct there; a second loop would drift.
- The three new arguments default to today's behaviour, so the three round-based kinds are untouched: they still stop on an unparsable reply (HLD SE-06).
- The critic has no rounds, no receipt and no fix loop. It is dispatched from `main` before `run` so none of that logic applies to it.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (6122 lines): `KINDS` (L72), `EXIT_CANDIDATES_EXHAUSTED` (L84), the override hooks (L86-L90), `select_provider_by_quota` (L600-L625), `collect_facts` (L1578-L1590), `classify_review_attempt` (L2525-L2595), `_resolve_candidate_providers` (L2961-L3068), `_handle_stopping_defect` (L3120-L3169), `_run_with_candidate_exhaustion` (L3196-L3753), `run` (L4218-L4451), `tree_changes` (L4689-L4703), `main` (L5981-L6122); new `CRITIC_KIND`, `run_critic`, `critic_eligibility`, `critic_report`.
  - `tests/dtrp_support.py`: new `StubProvider`, appended to the module of `make_design_repo` and `readiness` (Task 03).
  - `tests/test_dtrp_critic_run_integration.py` (new).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_urc_external_review_integration.py`, `tests/test_tto_external_review.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_rpe_review_exhaustion.py`, `tests/test_phase2a_validator_parity.py`, `tests/test_v142_review_contracts_and_title.py`, `tests/test_cqra_external_review_proposed.py`, and `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, which runs the script as a subprocess.
- **Cross-Platform Bridges**: the lines `CRITIC_REVIEW:` and `CRITIC_ELIGIBLE:` on stdout; the exit codes 0, 2 and 3; `.devtool/epic/<epic_dir>/critic_review.json`.
- **Target Coverage Threshold**: each exit code, the derived and the explicit order, reuse and `--force`, and the unchanged stopping behaviour of kind `code` have a test.

### BDD SCENARIOS

Covers: DTRP-HP-07, DTRP-HP-12, DTRP-EC-14, DTRP-ST-03, DTRP-AR-02, DTRP-AR-05, DTRP-FR-01, DTRP-FR-02, DTRP-FR-03, DTRP-FR-04, DTRP-FR-07

```gherkin
Scenario: [DTRP-HP-07] [Tier C - Integration] A critic code pass records a position bound to the code tree
Given the fixture repository with a valid feature HLD, a production change, a clean tree and the review settings
And the stub provider replies "concerns" with strongest_objection "src/calc.py:4 retries forever"
When "run_external_review.py run --kind critic --epic-dir demo --base main --auto-quota" runs
Then it exits with code 0 and the only provider called is "codex"
And ".devtool/epic/demo/critic_review.json" has "position" "concerns", "provider" "codex", "profile" "default", "family" "openai", "design_model" ["claude-opus-5-5"], "design_model_source" "hld" and "code_tree_sha" equal to the critic fingerprint of HEAD
And stdout contains a line matching "CRITIC_REVIEW: position=concerns provider=codex family=openai code_tree=[0-9a-f]{12}"
And "git status --porcelain" lists only that file

Scenario: [DTRP-HP-12] [Tier C - Integration] critic-eligibility lists the eligible providers without calling any
Given the fixture repository with a valid feature HLD, the review settings and the stub provider
When "run_external_review.py critic-eligibility --epic-dir demo" runs
Then it exits with code 0, the stub provider list of calls is empty and stdout contains the line "CRITIC_ELIGIBLE: codex,agy design_family=anthropic order=derived"

Scenario: [DTRP-EC-14] [Tier C - Integration] An HLD without a Design model line falls back to the architect binding
Given the fixture repository whose packaged HLD has no "Design model" line, "ai_architect_reviewer" bound to "claude-opus", a production change and the stub provider replying "no-objection"
When "run_external_review.py run --kind critic --epic-dir demo --base main --auto-quota" runs
Then it exits with code 0, the only provider called is "codex" and the record has "design_model_source" "binding" and "design_family" ["anthropic"]

Scenario: [DTRP-ST-03] [Tier C - Integration] A current record is reused and --force calls a provider again
Given the state after DTRP-HP-07 with the record committed and the stub provider list of calls cleared
When "run_external_review.py run --kind critic --epic-dir demo --base main --auto-quota" runs
Then it exits with code 0, the list of calls is empty and stdout contains a line beginning "CRITIC_REVIEW: position=concerns provider=codex"
When the same command runs with "--force"
Then the list of calls holds exactly one call, to "codex"

Scenario: [DTRP-AR-02] [Tier C - Integration] An explicit list is followed in order and never overrides the family rule
Given the fixture repository with a valid feature HLD, a production change, an agy pool holding "poolA", and "review.critic_priority" set to ["claude", "agy:poolA", "codex"]
And the stub provider replies "no-objection"
When the critic code pass runs with "--auto-quota"
Then exactly one provider call is made, to "agy" with the profile "poolA"
And stderr contains a notice that "claude" is skipped because its family "anthropic" is the design family
And the record has "provider" "agy", "profile" "poolA" and "family" "google"

Scenario: [DTRP-AR-05] [Tier C - Integration] Existing review kinds keep their stopping behaviour
Given the fixture repository prepared for a code review round and the stub provider returning exit code 0 with output that has no Verdict line
When "run_external_review.py run --kind code --epic-dir demo --base main --cli codex --no-receipt-check" runs
Then it exits with code 2, exactly one provider call is made and no "critic_review.json" exists

Scenario: [DTRP-FR-01] [Tier C - Integration] No eligible provider yields exit 3 and no record
Given the fixture repository with a valid feature HLD, a production change and "review.provider_priority" set to ["claude", "kiro"]
When the critic code pass runs with "--auto-quota"
Then it exits with code 3, no provider is called, no "critic_review.json" exists and stdout contains a line beginning "CRITIC_REVIEW: missing — no eligible provider"

Scenario: [DTRP-FR-02] [Tier C - Integration] An unparsable reply moves on to the next candidate
Given the fixture repository with a valid feature HLD, a production change and the review settings
And the stub provider returns for "codex" output with no fenced json block and for "agy" a reply with position "no-objection"
When the critic code pass runs with "--auto-quota"
Then it exits with code 0, the providers called are "codex" then "agy" and the record has "provider" "agy"

Scenario: [DTRP-FR-03] [Tier C - Integration] A critic that modifies the working tree is rejected
Given the fixture repository with a valid feature HLD, a production change and a stub provider whose call to "codex" appends a line to "src/calc.py" before returning a valid reply
When the critic code pass runs with "--auto-quota"
Then it exits with code 2, stderr contains "reviewer modified working tree", no "critic_review.json" exists and "agy" is not called

Scenario: [DTRP-FR-04] [Tier C - Integration] A dirty tree is refused before any call
Given the fixture repository with a valid feature HLD, a production change and an uncommitted edit to "src/calc.py"
When the critic code pass runs with "--auto-quota"
Then it exits with code 2, stderr contains "commit or stash your changes before a review" and no provider is called

Scenario: [DTRP-FR-07] [Tier C - Integration] An exhausted explicit list never reaches a provider outside it
Given the fixture repository with a valid feature HLD, a production change, "review.critic_priority" set to ["codex"] and a stub quota fetcher that reports "codex" below its thresholds
When the critic code pass runs with "--auto-quota"
Then it exits with code 3, no provider is called, no record exists and stderr names "codex" with a quota reason and does not name "agy"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_run_integration.py::test_dtrp_hp_07_a_critic_code_pass_records_a_position_bound_to_the_code_tree` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_run_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_urc_external_review_integration.py tests/test_tto_external_review.py tests/test_phase1a_review_and_streaming.py tests/test_rpe_review_exhaustion.py tests/test_phase2a_validator_parity.py tests/test_v142_review_contracts_and_title.py tests/test_cqra_external_review_proposed.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_core_unit.py tests/test_dtrp_critic_record_integration.py tests/test_dtrp_audit_critic_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_external_review.py tests/dtrp_support.py tests/test_dtrp_critic_run_integration.py && ruff format --check tests/dtrp_support.py tests/test_dtrp_critic_run_integration.py && mypy skills/dev-implementation/resources/scripts/run_external_review.py tests/dtrp_support.py tests/test_dtrp_critic_run_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-09.xml tests/test_dtrp_critic_run_integration.py` | exit 0; results build/test-results/dtrp-task-09.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`run_external_review.py`)**: `KINDS` holds the three round-based kinds. `main` dispatches the modes `run`, `check`, `triage`, `record-decision` and `status`. `_run_with_candidate_exhaustion` walks `(provider, profile)` candidates through three attempt branches, classifies each attempt with `classify_review_attempt`, stops through `_handle_stopping_defect` (exit code 2) for `bad_review` and `unparseable_verdict`, finishes through `_finish_verdict` and returns `EXIT_CANDIDATES_EXHAUSTED` (3) when no candidate is left. `blocking_changes` refuses a dirty tree with the message `commit or stash your changes before a review`; `tree_changes` detects a reviewer that modified the working tree (`reviewer modified working tree`). The module-level hooks `_launcher_override`, `_quota_fetcher_override`, `_binary_resolver_override` and `_pool_override` replace the provider call, the quota read, the binary lookup and the agy pool in tests. The file does not pass `ruff format --check` at HEAD; do not reformat it.
- **New contract — kind and dispatch**: `CRITIC_KIND = "critic"`; `KINDS` is unchanged; `run --kind` accepts all four values. `run` gains `--force`. In `main`, a `run` whose kind is `critic` is dispatched to a new function `run_critic(args)` before `run(args)` is reached. `--target` is not added by this task (Task 10 adds it); `run_critic` handles the code target.
- **New contract — `run_critic`, in order**: (1) refuse a dirty tree as the existing kinds do, exit code 2. (2) When `critic_review.production_paths_changed` is empty, print `CRITIC_REVIEW: not required` and exit 0. When `evaluate_code_record` reports a current record (one that `validate_record` accepts and that is bound to the critic fingerprint of `HEAD`) and `--force` is absent, print that record's `CRITIC_REVIEW:` line and exit 0 without a call. (3) Compute `critic_review.design_families`, then `persona_config.critic_candidates(review_cfg, models, families)`; print every notice to stderr. `--cli <provider> [--profile <name>]` restricts the candidates to that one entry; the family rule still applies. An `agy:<profile>` entry whose profile is not in the pool is skipped with a notice. With `--auto-quota`, a candidate below its quota thresholds is skipped with a notice that names the provider and the quota reason. (4) Call `_run_with_candidate_exhaustion` once per remaining candidate, with that single candidate and its profile pinned through `args.profile`. (5) The first candidate that yields a valid reply ends the run: write the record built by `critic_review.build_record` to `.devtool/epic/<epic_dir>/critic_review.json`, print `CRITIC_REVIEW: position=<position> provider=<provider> family=<family> code_tree=<sha12>` and exit 0. The record is bound to `critic_review.critic_tree_fingerprint(root)`, and its `profile` is the profile argument the loop passes to `finish` (`default` for `claude`, `codex` and `kiro`, the leased pool profile for `agy`). The command never commits; the caller commits the record, and that commit leaves it current. (6) With no candidate, print `CRITIC_REVIEW: missing — no eligible provider` to stdout and exit 3; when every candidate was tried or skipped without a record, print `CRITIC_REVIEW: missing — all candidates exhausted` and exit 3. No record is written in either case.
- **New contract — loop arguments**: `_run_with_candidate_exhaustion` gains three keyword arguments that default to today's behaviour: `classify` (called in place of `classify_review_attempt`), `finish` (called in place of `_finish_verdict`) and `continue_on_defect=False`. With `continue_on_defect=True`, at each of the three `_handle_stopping_defect` call sites a reply that the classifier rejects is logged and the function returns `EXIT_CANDIDATES_EXHAUSTED`, so `run_critic` tries the next candidate. A modified working tree still stops the run with exit code 2 for every kind. The critic's classifier accepts an attempt when `critic_review.parse_reply(output, head_sha)` returns a mapping, and reuses `classify_review_attempt` only for its `tree_modified`, `timeout` and `profile_unusable` outcomes.
- **Decision — known couplings (LCD-2)**: set `args.max_rounds = 1` before calling the loop, because `resolve_effective_max_rounds` has no limit for the kind `critic`. Guard `_emit_review_heartbeat` and the attempt log so a kind with no rounds file does not raise. The critic writes no rounds file, no receipt and no entry in `review_results.md`. If the loop depends on verdict parsing anywhere other than `classify_review_attempt` and `_finish_verdict`, or an existing-kind test in V3 changes behaviour, stop and report the line: that is LCD-2 proving wrong.
- **New contract — commands**: `critic-eligibility --epic-dir <dir>` prints `CRITIC_ELIGIBLE: <entry>[,<entry>...]|none design_family=<family>[,<family>...] order=derived|explicit` to stdout and the notices to stderr, exits 0, reads no quota and calls no provider. `critic-report --epic-dir <dir> --base <ref>` prints the lines of `critic_review.render_gate5_block(root, epic_dir, base)` and exits 0; `--base` is required, as it is for `run`, because the block needs the merge base to tell a missing record from one that is not required. `collect_facts` passes `--critic-not-due` to `audit_epic.py`, because a review round runs before the critic is due.
- **New contract — `tests/dtrp_support.py`**: add `StubProvider`, which installs the four override hooks on a loaded `run_external_review` module so that every binary resolves, every quota is sufficient unless a provider is listed as low, and a call to a provider returns exit code 0 with the configured output (by default a reply that ends in a fenced `json` block with `candidate_sha` equal to `HEAD` and the configured position). Each call is appended to `calls` as `(provider, profile)`; a per-provider callback may run before the reply is returned. The scenario tests call `run_external_review.main([...])` in process with the working directory set to the fixture repository.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] A code pass on a Claude-designed epic calls `codex` only, writes the record bound to the code tree with `profile` `default`, and leaves it as the only uncommitted path (V2) — exit 0, 22 passed
- [x] An explicit list is followed in order with the pinned agy profile, and a provider of the design family is skipped with a notice (V2) — exit 0, 22 passed
- [x] An unparsable reply moves on to the next candidate; a modified working tree stops with exit code 2 and no record (V2) — exit 0, 22 passed
- [x] No eligible provider, an exhausted explicit list and a dirty tree end with the exit codes and lines of their scenarios, and no provider outside an explicit list is called (V2) — exit 0, 22 passed
- [x] A current record is reused without a call and `--force` calls a provider again (V2) — exit 0, 22 passed
- [x] An HLD without a `Design model` line falls back to the architect binding and records `design_model_source` `binding` (V2) — exit 0, 22 passed
- [x] `critic-eligibility` prints the line without calling a provider and `critic-report` prints the Gate 5 block (V2) — exit 0, 22 passed
- [x] Kind `code` still stops with exit code 2 on a reply with no Verdict line, and every existing review suite passes (V2, V3) — exit 0, 22 passed and 151 passed
- [x] The critic core and audit suites still pass (V4) — exit 0, 159 passed
- [x] Lint and type checks pass on all three files and the format check passes on the two test files (V5) — exit 0, ruff check, ruff format --check and mypy clean
- [x] The assigned scenarios pass with a fresh JUnit report (V6) — exit 0, 22 tests 0 failures, build/test-results/dtrp-task-09.xml

## Dependencies & Blockers

- Blocked by [Task 06](task_06_critic_core.md) and [Task 08](task_08_audit_critic_section_and_flag.md).

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/run_external_review.py` and `tests/dtrp_support.py`; delete `tests/test_dtrp_critic_run_integration.py`.
