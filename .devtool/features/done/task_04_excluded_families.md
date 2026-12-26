---
id: "task_04_excluded_families"
status: "done"
priority: "high"
assignee: null
epic: "gate_message_truthfulness"
dueDate: null
created: "2026-12-26T00:00:00Z"
modified: "2026-12-26T11:22:07Z"
completedAt: "2026-12-26T11:22:07Z"
labels: ["feature", "architecture"]
order: "a04"
review_tier: "full"
---

# Task 04: One Answer for the Excluded Families

Epic: [gate_message_truthfulness](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)

## Requirement Analysis

Two functions decide which model families may not review, one in the runner and one in the critic module, and `dev_config.py` asks neither of them. The Gate 2 line therefore names reviewers that the runner leaves out, exit code 3 does not say why a provider was skipped, and a warning says that a load-bearing epic stops although it falls back since 1.47.0 (Unit 4 of the spec, observation 2467).

1. **One function**: `author_families` gives the design families, the excluded families and the source of each. The runner, the critic module and `dev_config.py` use it.
2. **`dev_config.py review --epic <epic_dir>`**: the Gate 2 line for this epic, with the excluded families and their sources.
3. **Exit code 3** starts with the excluded families.
4. **A chosen reviewer** of an excluded family starts with a warning.
5. **The text about load-bearing epics** says what the runner does.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/critic_review.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `scripts/dev_config.py`
- `tests/test_mrtr_config_and_limits_integration.py` (amend) — it holds the outdated sentence about exit code 3
- `tests/test_dtrp_model_family_and_critic_priority_integration.py` (amend) — it holds the same sentence
- `tests/test_mrtr_cross_family_routing_integration.py` (amend) — it calls the function of the runner that the common one replaces (`[SE-10]`)
- `tests/test_gmt_excluded_families_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_message_truthfulness/gate_message_truthfulness.md`
- `.devtool/epic/gate_message_truthfulness/bdd_scenarios.md`
- `.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md`
- `scripts/persona_config.py`
- `skills/dev-implementation/resources/scripts/design_risks.py`
- `tests/dtrp_support.py`
- `tests/rvi_support.py`
- `docs/adr/0002-fold-critic-into-cross-family-reviews.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- A reader who sees only a family name cannot repair the cause. The source tells whether to change the HLD, a binding or the priority.
- The fallback to a same-family reviewer stays the default (`D1` of the spec). Only the texts change.
- The runner and the configuration resolve the model of a provider in two ways, because the runner also knows command line options. The common function therefore takes the families of the reviewers as an argument, and asks the configuration only when the caller gives none.
- `dev_config.py` loads the critic module by its path, like it loads the runner today, so `scripts/` gets no import of a skill folder.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `78880c6f`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/critic_review.py`: `design_families` (`L124-L147`) and `excluded_review_families` (`L150-L178`); new `AuthorFamilies` and `author_families` beside them.
  - `skills/dev-implementation/resources/scripts/run_external_review.py`: `_excluded_author_families` (`L5075-L5131`) and its two calls in `_resolve_candidate_providers` (about `L5306` and `L5384`); `_run_with_candidate_exhaustion` (`L5976-L6927`) with `_populate_verdict_meta` (`L6234-L6266`); the text of exit code 3 behind the preflight (about `L7995-L8010`); `_critic_eligibility` (`L8426-L8456`) does not change its result.
  - `scripts/dev_config.py`: `_cross_family_review_state` (`L247-L262`), `_cross_family_review_warnings` (`L265-L275`), `_print_cross_family_review_line` (`L278-L292`), `cmd_status` (`L484-L582`), `cmd_review_status` (`L1264-L1298`), the parser of `review` (about `L3013-L3025`) and its dispatch (about `L3411`).
  - `tests/test_mrtr_config_and_limits_integration.py` (about `L293`), `tests/test_dtrp_model_family_and_critic_priority_integration.py` (about `L225`), `tests/test_mrtr_cross_family_routing_integration.py` (`L688-L712`).
- **Downstream Callers**: `_excluded_author_families` is called twice in the runner and by `tests/test_mrtr_cross_family_routing_integration.py`. `excluded_review_families` is called by `critic_review.py` where it judges a record, and by `tests/test_mrtr_audit_and_fallback_integration.py`. `design_families` is called by the critic module, by `_critic_eligibility` of the runner and by `tests/test_dtrp_critic_core_unit.py`. The Gate 2 prompt quotes the line of `dev_config.py review`. Suites that run or read the changed code: `tests/test_mrtr_config_and_limits_integration.py`, `tests/test_dtrp_model_family_and_critic_priority_integration.py`, `tests/test_mrtr_cross_family_routing_integration.py`, `tests/test_mrtr_audit_and_fallback_integration.py`, `tests/test_dtrp_critic_core_unit.py`, `tests/test_mrtr_e2e_acceptance.py`, `tests/test_dtrp_design_risk_consumers_integration.py`, `tests/test_rpe_review_exhaustion.py`, `tests/test_rpe_lifecycle_and_docs.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_fpg_persona_config.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_urc_end_to_end_acceptance.py`, `tests/test_rvi_provider_ready_integration.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GMT-HP-04, GMT-EC-05, GMT-EC-06, GMT-ST-02, GMT-AR-03, GMT-FR-02, GMT-FR-03

```gherkin
Scenario: [GMT-HP-04] [Tier C - Integration] the Gate 2 line of an epic names the reviewers and the source of each excluded family
Given a personal configuration in the temporary home with the priority "claude, codex, kiro, agy", an architect of the family "openai", a programmer of the family "google", and the demo epic whose HLD has the Design model "claude-opus-5-6"
When "dev_config.py review --epic demo" runs with and without "--json"
Then the text holds the line "Cross-family review eligible:" with the design family "anthropic" and without "claude", the line "Excluded families: anthropic (HLD Design model claude-opus-5-6)", and a line for code reviews that also names "google" with "programmer binding" and leaves out "agy", and the JSON holds the same families and sources

Scenario: [GMT-EC-05] [Tier C - Integration] the source of the design family is always named
Given the demo epic with a Design model in its HLD, the same without that line, an epic folder without an HLD, no epic at all, and the name of a folder that does not exist
When "dev_config.py review" runs for each, with "--epic" in all cases but the fourth
Then the source is the Design model in the first case and the architect binding in the second and third, the fourth prints the line of today and below it "design family from the architect binding; use --epic <epic_dir> for an epic", and the fifth exits 1 and names the missing folder

Scenario: [GMT-EC-06] [Tier C - Integration] a programmer family that would leave no reviewer is not excluded, and the text says so
Given a design of the family "anthropic", a programmer of the family "openai", and the priority "claude, codex"
When the runner chooses the candidates of a code review, and "dev_config.py review --epic demo" runs
Then only "anthropic" is excluded, and both print once that the programmer family "openai" is not excluded because no reviewer would be left

Scenario: [GMT-ST-02] [Tier C - Integration] the text about a load-bearing epic says what the runner does
Given a load-bearing demo epic, a priority with only providers of the design family, and a stub reviewer
When a review runs without and with "--strict-cross-family", and "dev_config.py review --epic demo" runs
Then the first review warns and is done by the stub, the second exits 3 without starting it, and the warning of "dev_config.py" says that a load-bearing epic falls back to a same-family reviewer with a warning and that "--strict-cross-family" makes it stop with exit 3

Scenario: [GMT-AR-03] [Tier C - Integration] the runner, the critic module and the configuration tool exclude the same families
Given four combinations: a design family from the HLD or from the binding, each with a programmer family that is excluded or dropped
When the runner chooses its candidates, the critic module judges a record, and "dev_config.py review --epic demo --json" runs
Then all three name the same excluded families in each combination

Scenario: [GMT-FR-02] [Tier C - Integration] exit code 3 starts with the excluded families
Given a design of the family "anthropic" from the HLD, a programmer of the family "google" from the binding, and no free reviewer
When a principal review and a code review run with "--auto-quota"
Then both exit 3, the first item of the first list is "excluded families: anthropic (HLD Design model claude-opus-5-6)", that of the second also names "google" with "programmer binding", and the candidates follow with their reasons

Scenario: [GMT-FR-03] [Tier C - Integration] a chosen reviewer of an excluded family starts with a warning
Given a design of the family "anthropic" and stub programs for "claude" and "codex"
When a review runs with "--cli claude" and another with "--cli codex"
Then the first prints a warning with the family "anthropic" and its source before the stub starts, exits like today and records the family with "(same-family)", and the second prints no such warning
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_excluded_families_integration.py::test_gmt_hp_04_the_gate_2_line_of_an_epic_names_the_reviewers_and_the_source_of_each_excluded_family` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_excluded_families_integration.py::test_gmt_fr_02_exit_code_3_starts_with_the_excluded_families` | exit 1; contains "FAILED" | — |
| V3 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_excluded_families_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_config_and_limits_integration.py tests/test_dtrp_model_family_and_critic_priority_integration.py tests/test_mrtr_cross_family_routing_integration.py tests/test_mrtr_audit_and_fallback_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_core_unit.py tests/test_mrtr_e2e_acceptance.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_rpe_review_exhaustion.py tests/test_rpe_lifecycle_and_docs.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_runner_arbiter.py tests/test_fpg_persona_config.py tests/test_urc_dev_config_cli.py tests/test_urc_end_to_end_acceptance.py tests/test_rvi_provider_ready_integration.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py` | exit 0; contains "passed" | — |
| V8 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/critic_review.py skills/dev-implementation/resources/scripts/run_external_review.py scripts/dev_config.py tests/test_gmt_excluded_families_integration.py tests/test_mrtr_config_and_limits_integration.py tests/test_dtrp_model_family_and_critic_priority_integration.py tests/test_mrtr_cross_family_routing_integration.py && ruff format --check scripts/dev_config.py tests/test_gmt_excluded_families_integration.py tests/test_mrtr_config_and_limits_integration.py tests/test_dtrp_model_family_and_critic_priority_integration.py tests/test_mrtr_cross_family_routing_integration.py && mypy --ignore-missing-imports --follow-imports=silent skills/dev-implementation/resources/scripts/critic_review.py skills/dev-implementation/resources/scripts/run_external_review.py scripts/dev_config.py tests/test_gmt_excluded_families_integration.py tests/test_mrtr_config_and_limits_integration.py tests/test_dtrp_model_family_and_critic_priority_integration.py tests/test_mrtr_cross_family_routing_integration.py` | exit 0 | — |
| V9 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-task-04.xml tests/test_gmt_excluded_families_integration.py` | exit 0; results build/test-results/gmt-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`AuthorFamilies`, a frozen dataclass in `critic_review.py`)**: `identifiers` (the model identifiers of the design), `design_source` (`hld` or `binding`), `design` (the design families in their order), `excluded` (the families that may not review), `sources` (for each family the list of its sources) and `dropped` (the programmer family that is not excluded because no reviewer would be left, else `None`). A source is one of `HLD Design model <identifier>`, `architect binding <model id>` and `programmer binding <model id>`. Its method `describe()` gives `anthropic (HLD Design model claude-opus-5-6), google (programmer binding gemini-4-hydrogen)`: the excluded families in their order, with the sources of one family separated by a semicolon.
- **New contract (`author_families(root, hld_text, *, code_review, reviewer_families=None, real_home=None) -> AuthorFamilies`)**: the design families come from `design_families(root, hld_text, real_home=real_home)`. With `code_review=False` they are the excluded families. With `code_review=True` the programmer family joins them when at least one family in `reviewer_families` is outside of both; else it is `dropped`. When the programmer family is a design family already, it only adds a source. Without `reviewer_families` the function takes the families of the providers in `review.provider_priority` without `ollama`, as `excluded_review_families` does today. An unreadable configuration gives the answer of today: the design families only.
- **New contract (order)**: `excluded` holds the design families in their order and then the programmer family. Callers compare families as a set.
- **New contract (`design_families`)**: it gets the keyword `real_home: Path | None = None` and passes it to `load_persona_config` and `resolve_persona`. Its three return values do not change.
- **Source (`excluded_review_families`)**: signature and result stay (a sorted list when the programmer family is excluded); the body asks `author_families`.
- **New contract (runner)**: `_excluded_author_families` gives an `AuthorFamilies`. It reads the HLD of the epic, or passes an empty text without an epic, and passes the families of its own resolved order. `code_review` is true for the kinds `code` and `epic`, as today. The partition in `args._candidate_partition` keeps its keys and gets the new key `author_families`.
- **New contract (exit code 3)**: in both places that print the list, the first item is `excluded families: <describe()>` when there are excluded families. It is part of the printed list and not of the ledger, so the field `Skipped` of a review record does not hold it. The critic pass (`continue_on_defect`) does not print it.
- **New contract (warning for a chosen reviewer)**: with `--cli`, or with the provider that is used again, and a family that is excluded, stderr gets before the start `warning: <provider> is of the excluded family <family> (<sources>)`, and with an epic, whose record gets a round, also `; the review is recorded as (same-family)`. It is printed once for each run, also when several profiles of `agy` are tried. An unknown family gets no warning. The start, the exit code and the field `Family` stay.
- **New contract (dropped family)**: once for each run, before the first candidate, stderr gets `note: the programmer family <family> is not excluded, because no provider of the priority would be left to review`. The new output of `scripts/dev_config.py` for an epic holds the same sentence without `note: `.
- **New contract (the option `--epic <epic_dir>` of `review` and of `review status` in `scripts/dev_config.py`)**: the epic is a folder below `.devtool/epic/`. An unknown folder exits 1 with `Error: no epic folder .devtool/epic/<name>`. The line `Cross-family review eligible: ...` keeps its form, with the design family of the epic and the providers that may review its design. Below it stands `Excluded families: <describe()>`. When the design has no known family, it is `Excluded families: none (no known family for <HLD Design model or architect binding> <identifiers>)`. When a code review excludes more, one further line follows: `Code review: excluded families: <describe()>; eligible: <providers or none>`. Without `--epic` the line of today is followed by `design family from the architect binding; use --epic <epic_dir> for an epic`.
- **New contract (JSON)**: without `--epic`, `cross_family_review` keeps exactly its four keys, as `test_dtrp_hp_05` of an earlier epic holds. With `--epic` it also gets `design_family_source`, `excluded_families` (a list of objects with `family` and `sources`) and `code_review` (an object with `excluded_families`, `eligible` and `dropped_family`). `dev_config.py status` keeps its output and its JSON, except the text of the warning.
- **New contract (warning about load-bearing epics)**: `Cross-family review: no provider in review.provider_priority is outside the '<family>' design model family; a load-bearing epic falls back to a same-family reviewer with a warning, and --strict-cross-family makes it stop with exit 3 instead.` Two cases have a sentence of their own, the first one first. No provider of the priority has a known family: `Cross-family review: no provider in review.provider_priority has a known model family, so --auto-quota finds no reviewer and stops with exit 3.` The design has no known family: `Cross-family review: the design model has no known family, so no provider counts as cross-family for a design review.` `test_mrtr_ar_01_unknown_model_and_unknown_author_family_classifications` holds the old text of this case in one assertion, which changes to the new text. The three existing tests that hold the old sentence or the old function are changed to the new text and the new result, and to nothing else.
- **Source (behaviour)**: the order of the candidates, the fallback, `--strict-cross-family` and all exit codes stay as they are.
- **New contract (tests)**: configurations are files in the temporary home. Reviewers are stub programs on `PATH` that record their start in a file. The test for `GMT-AR-03` compares the runner, the critic module and the JSON of `dev_config.py` as sets.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gmt_hp_04_...`) and in its docstring (`[GMT-HP-04] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it, so that the id has one passed case. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] The runner, the critic module and `dev_config.py` name the same excluded families (V3) — exit 0, 7 passed
- [x] `review --epic` names each excluded family with its source, for design reviews and code reviews (V3) — exit 0, 7 passed
- [x] Exit code 3 starts with the excluded families, and a chosen reviewer of such a family starts with a warning (V3) — exit 0, 7 passed
- [x] The text about load-bearing epics matches the runner with and without `--strict-cross-family` (V3) — exit 0, 7 passed; one case each for a priority of the design family, a priority without a known family and a design without a known family
- [x] Candidates, fallback and exit codes stay; three existing tests change only the text or the call that this task changes (V4, V5, V6, V7) — exit 0, 85, 151, 101 and 74 passed
- [x] Each new test of a RED row failed on the code before the change, for the reason that its observation describes (V1, V2) — both rows exit 1 before the change, run again with the production files set aside
- [x] The static checks pass on the files of this task (V8) — exit 0, ruff and mypy clean
- [x] The 7 assigned scenarios pass with a fresh JUnit report at `build/test-results/gmt-task-04.xml` (V9) — exit 0, 7 passed, 0 skipped

## Dependencies & Blockers

- Blocked by: [Task 03](../../epic/gate_message_truthfulness/task_03_quota_reset.md)

## References & Rollback

- Reference HLD: [gate_message_truthfulness.md](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_message_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.
