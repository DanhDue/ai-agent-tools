---
id: "task_06_provider_ready"
status: "done"
priority: "high"
assignee: null
epic: "reviewer_isolation"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T18:52:56Z"
completedAt: "2026-12-25T18:52:56Z"
labels: ["feature", "contract"]
order: "a06"
review_tier: "full"
---

# Task 06: A Provider Is Ready Only When It Can Finish

Epic: [reviewer_isolation](../../epic/reviewer_isolation/reviewer_isolation.md)

## Requirement Analysis

A provider with enough quota can still fail after the start. Kiro refuses a model that the plan lacks (Unit 6 of the spec). Claude's login can end during a review, and in the sandbox Claude cannot store a renewed one (Unit 1).

1. **Models**: the quota data of Kiro holds the list of offered models. The review runner and `quota-check` refuse a bound model that is not in it.
2. **Catalogue**: the alias `kiro-sol` for `gpt-5.6-sol`. No shipped preset uses it (decision D4).
3. **Login**: before a Claude review, the kit renews a login that ends within the time limit of the review. When this fails, Claude is skipped with a reason.

## Files

Allowed files:
- `scripts/agy_quota.py`
- `scripts/personas.default.json`
- `scripts/dev_config.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_rvi_provider_ready_integration.py` (new)

Read-only context:
- `.devtool/epic/reviewer_isolation/reviewer_isolation.md`
- `.devtool/epic/reviewer_isolation/bdd_scenarios.md`
- `.devtool/epic/reviewer_isolation/2026-12-25-reviewer-isolation-design.md`
- `scripts/persona_config.py`
- `tests/rvi_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `_default_quota_fetcher` of the review runner is also the fetcher of `dev_config.py quota-check`. One place therefore feeds both checks.
- The list of models is asked once for each fetch, and `quota-check` fetches once for each CLI. Three roles on Kiro cost one question.
- A list that Kiro does not give never refuses: the command may be missing in another version of the CLI.
- The check for the login uses the existing function that reads and renews the token. It gets a parameter for the time that must be left.
- The check is not made for a launcher that a test puts in place, and it does not read the keychain when the home has no login keychain.
- Task 09 adds the reason of the sandbox to `_start_problem`.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `a731ab5a`; an earlier task may have moved them, the symbol names stay):
  - `scripts/agy_quota.py`: `get_claude_oauth_token` (`L2560-L2684`, one parameter and two comparisons), two new functions before `fetch_kiro_quota` (`L4203`).
  - `scripts/personas.default.json`: the catalogue, behind `kiro-sonnet` (`L55`).
  - `scripts/dev_config.py`: `_evaluate_binding_quota` (`L364-L458`, the branch for `kiro`).
  - `skills/dev-implementation/resources/scripts/run_external_review.py`: two new functions behind `_load_persona_config_module` (`L207`), `evaluate_provider_quota` (`L535-L655`, the branch for `kiro`), `_default_quota_fetcher` (`L658-L722`), `_entry_is_eligible` in `_preflight_has_eligible_candidate` (`L5714-L5841`), `_try_candidate_entry` in `_run_with_candidate_exhaustion` (`L6175-L6706`).
- **Downstream Callers**: `get_claude_oauth_token` is called in `agy_quota.py` only, and the new parameter has the old value as its default. `_default_quota_fetcher` is used by `dev_config.py` (`L1898`) and by the review runner. `evaluate_provider_quota` is called by the runner and by tests. Suites that name them: the ones in the rows V3 to V5. Suites that run the changed code: `tests/test_agy_quota.py`, `tests/test_check_quota_dynamic_provider_tiers.py`, `tests/test_kiro_quota.py`, `tests/test_claude_quota.py`, `tests/test_cqra_quota_discovery.py`, `tests/test_erif_oauth_and_quota_preflight_integration.py`, `tests/test_rvi_quota_server_integration.py`, `tests/test_fpg_dispatch_and_quota.py`, `tests/test_fpg_persona_config.py`, `tests/test_agy_effortless_models.py`, `tests/test_mrtr_config_and_limits_integration.py`, `tests/test_urc_persona_review_config.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_lfwh_charter_init_and_quota_integration.py`, `tests/test_rpe_review_exhaustion.py`, `tests/test_mrtr_e2e_acceptance.py`, `tests/test_urc_external_review_integration.py`, `tests/test_fpg_acceptance.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_lifecycle_runner.py`, `tests/test_aeh_dashboard_state_integration.py`, `tests/test_cqra_quota_ui.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RVI-HP-07, RVI-EC-08, RVI-EC-09, RVI-ST-09

```gherkin
Scenario: [RVI-HP-07] [Tier C - Integration] the catalogue offers the new Kiro model and the shipped presets do not use it
Given the shipped file "scripts/personas.default.json" and a personal configuration in the temporary home that binds "ai_architect_reviewer" to "kiro-sol" with the effort "high"
When "dev_config.py resolve ai_architect_reviewer --format json" runs with and without the personal configuration
Then the first answer has the CLI "kiro" and the model "gpt-5.6-sol", the second has the CLI "agy", and no preset of the file names "kiro-sol"

Scenario: [RVI-EC-08] [Tier C - Integration] Kiro is ready only when it offers the bound model
Given a Kiro quota with 500 credits, the bound model "gpt-5.6-sol", and three lists of offered models: one with it, one without it, and none because the command failed
When "evaluate_provider_quota" of the review runner and "dev_config.py quota-check" judge each case
Then both accept the first and the third, and both refuse the second with "model not offered: gpt-5.6-sol"

Scenario: [RVI-EC-09] [Tier C - Integration] Claude starts only with a login that outlasts the review
Given a time limit of 1800 seconds and a stored login that ends in 2 hours, one that ends in 10 minutes and can be renewed, one that ends in 10 minutes and cannot be renewed, and no stored login
When "claude_login_outlasts" judges each case
Then the answers are True, True, False and True, the second case has stored the renewed login, and the review runner skips Claude in the third case with "login ends during the review and could not be renewed"

Scenario: [RVI-ST-09] [Tier C - Integration] Kiro is asked for its models once per run
Given a stub "kiro-cli" that counts how often it is called with "--list-models", and a configuration that binds all three roles to "kiro-sol"
When "dev_config.py quota-check" runs once
Then its output names all three roles with "kiro/kiro-sol", and the counter is 1
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_provider_ready_integration.py::test_rvi_hp_07_the_catalogue_offers_the_new_kiro_model_and_the_shipped_presets_do_not_use_it` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_provider_ready_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_agy_quota.py tests/test_check_quota_dynamic_provider_tiers.py tests/test_kiro_quota.py tests/test_claude_quota.py tests/test_cqra_quota_discovery.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_rvi_quota_server_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_dispatch_and_quota.py tests/test_fpg_persona_config.py tests/test_agy_effortless_models.py tests/test_mrtr_config_and_limits_integration.py tests/test_urc_persona_review_config.py tests/test_urc_dev_config_cli.py tests/test_lfwh_charter_init_and_quota_integration.py tests/test_rpe_review_exhaustion.py tests/test_mrtr_e2e_acceptance.py tests/test_urc_external_review_integration.py tests/test_fpg_acceptance.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_lifecycle_runner.py tests/test_aeh_dashboard_state_integration.py tests/test_cqra_quota_ui.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check scripts/agy_quota.py scripts/dev_config.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_rvi_provider_ready_integration.py && ruff format --check scripts/dev_config.py tests/test_rvi_provider_ready_integration.py && mypy --ignore-missing-imports --follow-imports=silent scripts/agy_quota.py scripts/dev_config.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_rvi_provider_ready_integration.py && python3 -m json.tool scripts/personas.default.json` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-task-06.xml tests/test_rvi_provider_ready_integration.py` | exit 0; results build/test-results/rvi-task-06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`agy_quota.fetch_kiro_models() -> list[str] | None`)**: runs `<kiro-cli> chat --list-models --format json` with only `HOME` and `PATH` in its environment, the same two values as in `fetch_kiro_quota`, no input and a limit of 15 seconds. It returns the `model_id` of each entry of `models`. A missing program, an error, other data or an empty list give `None`.
- **New contract (`get_claude_oauth_token(min_valid_seconds: int = 60)`)**: a stored token counts as valid when it ends later than `min_valid_seconds` from now, in both places that compare the time. Otherwise the existing renewal runs.
- **New contract (`agy_quota.claude_login_outlasts(seconds: int) -> bool`)**: `True` when the home has no `Library/Keychains/login.keychain-db`; `True` when `get_claude_oauth_token()` returns no token, because Claude then reports the missing login itself (`[SE-12]`); else whether `get_claude_oauth_token(min_valid_seconds=seconds)` returns one.
- **New contract (`personas.default.json`)**: the alias `"kiro-sol": {"cli": "kiro", "id": "gpt-5.6-sol", "efforts": ["low", "medium", "high", "xhigh"]}`. The presets do not change.
- **New contract (`offeredModels`)**: `_default_quota_fetcher` returns the data of `fetch_kiro_quota()` with the additional key `offeredModels` from `fetch_kiro_models()`.
- **New contract (both checks)**: when the quota of Kiro is sufficient, the list is not empty and the bound model is not in it, `evaluate_provider_quota` returns `(False, "model not offered: <id>")` and `_evaluate_binding_quota` returns `(False, "model not offered: <id>", None)`.
- **New contract (`skills/dev-implementation/resources/scripts/run_external_review.py`)**: `_load_agy_quota() -> Any` loads `scripts/agy_quota.py` of the kit by its path. `_start_problem(provider: str, timeout: int) -> str | None` returns `None` for every provider but `claude` and when `_launcher_override` is set; else `login ends during the review and could not be renewed` when `claude_login_outlasts(timeout)` is false. The preflight and the walk over the candidates call it with `args.timeout` after a sufficient quota, for the providers without profiles. A reason is handled like a missing quota: `<provider>/default: SKIPPED (<reason>)`.
- **New contract (personal configuration in tests)**: `~/.d3nexus/personas.json` in the temporary home holds `{"schema_version": 1, "overrides": {"<role>": {"model": "kiro-sol", "effort": "high"}}}`.
- **New contract (`RVI-ST-09`)**: the temporary home needs the folder `.kiro/` and the stub `kiro-cli` in `.local/bin/`. The stub answers `whoami` with the lines `Logged in with Builder ID` and `Email: kiro@example.invalid`, the question for models with `{"models": [{"model_id": "gpt-5.6-sol"}]}`, and ends every other call with `1`.
- **New contract (`RVI-EC-08`)**: `quota-check` is called as `cmd_quota_check(repo, personas=["ai_architect_reviewer"], fetcher=<function>, real_home=<home>)`. The quota data has `success`, `status` equal to `ACTIVE`, `isSessionActive`, `creditsRemaining` and `creditsPool` with `fraction`, `remaining` and `limit`.
- **New contract (`RVI-EC-09`)**: a stub `security` before the guard on `PATH` reads and writes a JSON file `{"claudeAiOauth": {"accessToken": ..., "refreshToken": ..., "expiresAt": <milliseconds>}}` with invented values, and `urllib.request.urlopen` is replaced. `login.keychain-db` in the temporary home is a text file. No test talks to a server.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_rvi_hp_07_...`) and in its docstring (`[RVI-HP-07] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] `kiro-sol` resolves to `gpt-5.6-sol` on Kiro, and no preset names it (V2) — exit 0, 4 passed
- [x] Both checks refuse a model that Kiro does not offer, and accept one when Kiro gives no list (V2) — exit 0, 4 passed
- [x] A login that ends too early is renewed, or Claude is skipped with the reason (V2) — exit 0, 4 passed
- [x] One `quota-check` asks Kiro once for its models (V2) — exit 0, 4 passed
- [x] The suites of the quota code, of the configuration and of the review runner pass (V3, V4, V5) — exit 0, 132 + 211 + 132 passed
- [x] The static checks pass on the files of this task (V6) — exit 0 (ruff check, ruff format --check, mypy, json.tool)
- [x] The four assigned scenarios pass with a fresh JUnit report at `build/test-results/rvi-task-06.xml` (V7) — exit 0, 4 passed

## Dependencies & Blockers

- Blocked by: [Task 04](../../epic/reviewer_isolation/task_04_review_copy.md)
- Blocked by: [Task 05](../../epic/reviewer_isolation/task_05_stage4_one_epic.md)

## References & Rollback

- Reference HLD: [reviewer_isolation.md](../../epic/reviewer_isolation/reviewer_isolation.md)
- Reference BDD: [bdd_scenarios.md](../../epic/reviewer_isolation/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.
