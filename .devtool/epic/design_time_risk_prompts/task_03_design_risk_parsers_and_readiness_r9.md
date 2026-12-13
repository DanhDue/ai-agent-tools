---
id: "task_03_design_risk_parsers_and_readiness_r9"
status: "done"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T21:23:02Z"
completedAt: "2026-12-13T21:23:02Z"
labels: ["quality_gate", "architecture"]
order: "a03"
review_tier: "full"
---

# Task 03: Design-Risk Parsers, Readiness Rule R9 and the DESIGN_RISKS Block

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

An HLD presents every decision with the same confidence, and a migration or refactor can pass readiness without naming what proves behaviour is unchanged. This task adds the module `design_risks.py` (parsers, evaluation, block renderer), wires it into `check_epic_readiness.py` as rule `R9`, and inserts the design-risk lines into the readiness fixtures of pre-existing tests. It carries the HLD's LCD-1: the assumption that every such fixture can be repaired by inserted lines only.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/design_risks.py` (new)
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `tests/dtrp_support.py` (new)
- `tests/test_dtrp_design_risks_unit.py` (new)
- `tests/test_dtrp_readiness_r9_integration.py` (new)
- `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`
- `skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py`
- `skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py`
- `skills/dev-implementation/resources/scripts/test_replay_and_measure.py`
- `skills/dev-implementation/resources/scripts/test_run_external_review.py`
- `tests/test_execution_infra_acceptance.py`
- `tests/test_fpg_acceptance.py`
- `tests/test_fpg_english_only_and_ownership.py`
- `tests/test_fpg_runner_personas.py`
- `tests/test_lifecycle_runner.py`
- `tests/test_multi_epic_governance_acceptance.py`
- `tests/test_ohk_docs_and_acceptance.py`
- `tests/test_ohk_revise_and_replay.py`
- `tests/test_phase2a_validator_parity.py`
- `tests/test_phase2b_cli_and_stage4.py`
- `tests/test_rsdh_orchestration.py`
- `tests/test_runtime_sync_and_dashboard_hardening.py`
- `tests/test_token_throttling_acceptance.py`
- `tests/test_tto_bilingual_and_surgical.py`
- `tests/test_tto_external_review.py`
- `tests/test_urc_lifecycle_runner_review_config.py`

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `scripts/persona_config.py`
- `skills/dev-implementation/resources/scripts/compute_execution_order.py`
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `skills/impact-analysis/resources/scripts/check_code_impact.py`
- `tests/vint_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The parsers live in their own module because the critic (Task 06) reads the same HLD lines; `task_contract.py` is not edited (HLD SE-03).
- `R9` is strict for an unpackaged HLD and silent for a packaged one, so no epic already past Gate 2 is stopped by a kit update.
- The block is printed before the `Result:` line, which stays the last line of the report (HLD SE-01).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/design_risks.py` (new): `CHANGE_KINDS`, `Lcd`, `parse_change_kind`, `parse_design_models`, `parse_lcds`, `parse_oracle`, `load_find_paired_test`, `evaluate`.
  - `skills/dev-implementation/resources/scripts/check_epic_readiness.py` (1157 lines): `Finding` and `Context` (L44-L66), `check_metadata` (L716-L829), `CHECKS` (L914-L924), `render_report` (L957-L996); new `check_design_risks`.
  - `tests/dtrp_support.py` (new): the fixture repository and the valid feature HLD that the BDD suite defines.
  - `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py` (1294 lines): `build_ready_epic`, whose `hld_en` (L138-L168) is the HLD every test of the file shares; the tests that write their own `Status` line (L552-L565, L1109-L1178).
  - `skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py` (292 lines): `test_MEO_EC_01_transitive_dependencies` (L54-L99), `test_MEO_FR_01_missing_or_cyclic_dependencies` (L127-L155), `test_MEO_HP_01_dependent_epic_readiness_and_replay` (L184-L210), `test_replay_prereqs_cli_flag` (L282).
  - `skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py` (391 lines): the fixture HLD (L66-L79), `test_MEO_HP_03_package_and_revise_epic` (L90).
  - `skills/dev-implementation/resources/scripts/test_replay_and_measure.py` (410 lines): the module import (L17); no fixture HLD of its own was found.
  - `skills/dev-implementation/resources/scripts/test_run_external_review.py` (2001 lines): `test_vth_hp_12_a_clean_review_round_is_recorded` (L237), `round_text` (L319-L362), `test_rwe_hp_04_clean_facts_collection_proceeds_to_cli` (L520).
  - `tests/test_execution_infra_acceptance.py` (175 lines): `test_EVI_AR_01_readiness_replay_isolated_worktree` (L19), its readiness `--replay` call (L126-L135).
  - `tests/test_fpg_acceptance.py` (951 lines): `_setup_demo_epic_repo` (L363-L372).
  - `tests/test_fpg_english_only_and_ownership.py` (1660 lines): `_setup_solo_epic` (L194-L210), `test_fpg_hp_06_english_only_epic_passes_readiness_and_packaging` (L355), `_setup_vi_task_mirror_repo` (L1419-L1428).
  - `tests/test_fpg_runner_personas.py` (2491 lines): `route_run` (L1592); no fixture HLD of its own was found.
  - `tests/test_lifecycle_runner.py` (1947 lines): `test_alr_hp_03` (L533); no fixture HLD of its own was found.
  - `tests/test_multi_epic_governance_acceptance.py` (322 lines): `test_MEO_HP_01_to_04_end_to_end_multi_epic_governance` (L232-L262).
  - `tests/test_ohk_docs_and_acceptance.py` (422 lines): `test_ohk_hp_06_skill_contracts_and_directives` (L162); no fixture HLD of its own was found.
  - `tests/test_ohk_revise_and_replay.py` (502 lines): `test_ohk_hp_02_package_revise_after_rebase` (L156-L164).
  - `tests/test_phase2a_validator_parity.py` (1046 lines): `test_integration_results_non_live_needs_and_fail_closed_malformed` (L221), `test_dag_ancestor_new_files_cross_wave_interface_warn_and_done_task_r5_skip` (L891).
  - `tests/test_phase2b_cli_and_stage4.py` (1141 lines): `test_c4_package_epic_reground_and_queued_handoff_dashboard_heuristic` (L465-L466), `test_c5_stage4_archival_rebind_and_verify_tier_post_rebase_noop` (L822-L975).
  - `tests/test_rsdh_orchestration.py` (1506 lines): `_add_epic_files_for_slug` (L155).
  - `tests/test_runtime_sync_and_dashboard_hardening.py` (1487 lines): `_seed_additional_epic` (L460).
  - `tests/test_token_throttling_acceptance.py` (1222 lines): `test_tto_hp_08_end_to_end_pipeline` (L369).
  - `tests/test_tto_bilingual_and_surgical.py` (445 lines): `test_tto_hp_06_compact_context_and_dynamic_config` (L123).
  - `tests/test_tto_external_review.py` (734 lines): `test_tto_hp_01_diff_only_round1_and_round2` (L298).
  - `tests/test_urc_lifecycle_runner_review_config.py` (460 lines): `test_urc_hp_05_kit_defaults_and_step_subprocess_arguments` (L138); no fixture HLD of its own was found.
- **Downstream Callers**: every test file in `Allowed files`, plus `skills/dev-implementation/resources/scripts/package_epic.py` and `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, which run readiness as a subprocess.
- **Cross-Platform Bridges**: the `DESIGN_RISKS` block in readiness stdout, read by the Principal Review prompt (Task 05) and quoted at Gate 2; `design_risks.parse_design_models` and `parse_lcds`, imported by Task 06.
- **Target Coverage Threshold**: every row of the HLD's finding table has a test that produces its message.

### BDD SCENARIOS

Covers: DTRP-HP-02, DTRP-HP-03, DTRP-EC-03, DTRP-EC-04, DTRP-EC-05, DTRP-EC-06, DTRP-EC-07, DTRP-ST-01, DTRP-FR-06

```gherkin
Scenario: [DTRP-HP-02] [Tier C - Integration] A feature epic passes R9 and prints the block before the result line
Given the fixture repository with a valid feature HLD and no "handoff.md"
When "check_epic_readiness.py demo" runs
Then it exits with code 0 and stdout contains the line "R9 PASS"
And stdout contains the line "DESIGN_RISKS: kind=feature design_model=claude-opus-5-5 lcd=3 oracle=n/a unpinned=n/a"
And the next three lines are "LCD-1: Cache key shape [task_01_alpha]", "LCD-2: Retry budget [task_02_beta]" and "LCD-3: Log format [none]"
And the last stdout line is "Result: 0 FAIL, 0 WARN — PASS"

Scenario: [DTRP-HP-03] [Tier C - Integration] A refactor epic with an oracle task passes and lists unpinned files
Given the fixture repository where "src/calc.py" and "src/fmt.py" are tracked, "tests/test_calc.py" exists and "src/fmt.py" has no paired test
And the valid feature HLD is changed to declare "- **Change kind**: refactor" and a "## Behaviour Oracle" section with Oracle tasks "task_01_alpha.md" and Pinned by "tests/test_calc.py"
And "task_01_alpha" carries the label "oracle" and allows only "tests/test_calc_characterization.py (new)"
And "task_02_beta" allows "src/calc.py" and "src/fmt.py" and is "Blocked by" task_01_alpha
When "check_epic_readiness.py demo" runs
Then it exits with code 0 and stdout contains the line "R9 WARN unpinned: src/fmt.py"
And stdout contains the line "DESIGN_RISKS: kind=refactor design_model=claude-opus-5-5 lcd=3 oracle=task_01_alpha unpinned=1"

Scenario: [DTRP-EC-03] [Tier A - Unit] The LCD section must hold exactly three entries
Given HLD text whose "## Least-Confident Decisions" section holds only "### LCD-1: Cache key shape" and "### LCD-2: Retry budget" with all fields filled
When "design_risks.evaluate" is called with "packaged=False"
Then the findings contain ("FAIL", "Least-Confident Decisions must hold exactly LCD-1, LCD-2, LCD-3 (found: LCD-1, LCD-2)") and the returned block is empty

Scenario: [DTRP-EC-04] [Tier C - Integration] A task named by an LCD must be full tier and mention the LCD
Given the fixture repository with a valid feature HLD where "task_01_alpha" has no "review_tier" line and "task_02_beta" does not contain the token "LCD-2"
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R9 FAIL LCD-1: task task_01_alpha is not review_tier \"full\"" and "R9 FAIL LCD-2: task task_02_beta does not mention LCD-2"
And stdout contains no line beginning "DESIGN_RISKS:"

Scenario: [DTRP-EC-05] [Tier C - Integration] A refactor task that is not blocked by the oracle task fails readiness
Given the refactor epic of DTRP-HP-03 where "task_03_gamma" allows the tracked file "src/calc.py" and has no "Blocked by" line
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R9 FAIL task_03_gamma edits existing production code and is not blocked by oracle task task_01_alpha"

Scenario: [DTRP-EC-06] [Tier C - Integration] An existing-suite oracle needs pinned paths that exist
Given the refactor epic of DTRP-HP-03 with Oracle tasks "none — existing suite" and Pinned by "tests/test_missing.py"
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R9 FAIL Behaviour Oracle: pinned path tests/test_missing.py does not exist"
When Pinned by is changed to "tests/test_calc.py" and readiness runs again
Then it exits with code 0 and the "DESIGN_RISKS:" line contains "oracle=existing-suite"

Scenario: [DTRP-EC-07] [Tier C - Integration] A design model with no known family fails readiness
Given the fixture repository with a valid feature HLD whose Design model line is "- **Design model**: zeta-9"
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R9 FAIL Design model 'zeta-9' maps to no model family"

Scenario: [DTRP-ST-01] [Tier C - Integration] Packaging state decides whether a missing Change kind line fails
Given the fixture repository whose HLD has no "Change kind" line, Status "Packaged" and a "handoff.md" with a valid Design commit
When "check_epic_readiness.py demo" runs
Then it exits with code 0 and stdout contains "R9 NOTE legacy HLD — design-risk sections not required" and the line "DESIGN_RISKS: legacy"
When "handoff.md" is removed, the Status is set to "Design" and readiness runs again
Then it exits with code 1 and stdout contains "R9 FAIL Meta Data line \"- **Change kind**:\" is missing"

Scenario: [DTRP-FR-06] [Tier C - Integration] An unavailable pairing helper degrades to a warning
Given the refactor epic of DTRP-HP-03 and "design_risks" configured so that loading "check_code_impact.py" raises ImportError
When "design_risks.evaluate" is called and the result is rendered by readiness
Then the findings contain ("WARN", "unpinned list unavailable") and no "FAIL"
And the "DESIGN_RISKS:" line ends with "unpinned=?"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_readiness_r9_integration.py::test_dtrp_hp_02_a_feature_epic_passes_r9_and_prints_the_block_before_the_result_line` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_epic_readiness.py skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py skills/dev-implementation/resources/scripts/test_replay_and_measure.py skills/dev-implementation/resources/scripts/test_run_external_review.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_execution_infra_acceptance.py tests/test_fpg_acceptance.py tests/test_fpg_english_only_and_ownership.py tests/test_fpg_runner_personas.py tests/test_lifecycle_runner.py tests/test_multi_epic_governance_acceptance.py tests/test_ohk_docs_and_acceptance.py tests/test_ohk_revise_and_replay.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_phase2a_validator_parity.py tests/test_phase2b_cli_and_stage4.py tests/test_rsdh_orchestration.py tests/test_runtime_sync_and_dashboard_hardening.py tests/test_token_throttling_acceptance.py tests/test_tto_bilingual_and_surgical.py tests/test_tto_external_review.py tests/test_urc_lifecycle_runner_review_config.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/dev-implementation/resources/scripts/design_risks.py tests/dtrp_support.py tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py skills/dev-implementation/resources/scripts/test_replay_and_measure.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_execution_infra_acceptance.py tests/test_fpg_acceptance.py tests/test_fpg_english_only_and_ownership.py tests/test_fpg_runner_personas.py tests/test_lifecycle_runner.py tests/test_multi_epic_governance_acceptance.py tests/test_ohk_docs_and_acceptance.py tests/test_ohk_revise_and_replay.py tests/test_phase2a_validator_parity.py tests/test_phase2b_cli_and_stage4.py tests/test_rsdh_orchestration.py tests/test_runtime_sync_and_dashboard_hardening.py tests/test_token_throttling_acceptance.py tests/test_tto_bilingual_and_surgical.py tests/test_tto_external_review.py tests/test_urc_lifecycle_runner_review_config.py && ruff format --check skills/dev-implementation/resources/scripts/design_risks.py tests/dtrp_support.py tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_execution_infra_acceptance.py tests/test_fpg_acceptance.py tests/test_fpg_english_only_and_ownership.py tests/test_fpg_runner_personas.py tests/test_lifecycle_runner.py tests/test_multi_epic_governance_acceptance.py tests/test_ohk_docs_and_acceptance.py tests/test_ohk_revise_and_replay.py tests/test_phase2a_validator_parity.py tests/test_phase2b_cli_and_stage4.py tests/test_rsdh_orchestration.py tests/test_runtime_sync_and_dashboard_hardening.py tests/test_token_throttling_acceptance.py tests/test_tto_bilingual_and_surgical.py tests/test_tto_external_review.py tests/test_urc_lifecycle_runner_review_config.py && python3 -c "import subprocess as s, sys; base = s.run(['git', 'merge-base', 'HEAD', 'main'], capture_output=True, text=True, check=True).stdout.strip(); drift = lambda src, f: sum(1 for x in s.run(['ruff', 'format', '--diff', '--stdin-filename', f, '-'], input=src, capture_output=True, text=True).stdout.splitlines() if x.startswith(('+', '-')) and not x.startswith(('+++', '---'))); added = [f for f in sys.argv[1:] if drift(open(f, encoding='utf-8').read(), f) > drift(s.run(['git', 'show', base + ':' + f], capture_output=True, text=True, check=True).stdout, f)]; print('format drift added: ' + (' '.join(added) or 'none')); sys.exit(1 if added else 0)" skills/dev-implementation/resources/scripts/test_check_epic_readiness.py skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py skills/dev-implementation/resources/scripts/test_replay_and_measure.py && mypy skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/dev-implementation/resources/scripts/design_risks.py tests/dtrp_support.py tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_execution_infra_acceptance.py tests/test_fpg_acceptance.py tests/test_fpg_english_only_and_ownership.py tests/test_lifecycle_runner.py tests/test_multi_epic_governance_acceptance.py tests/test_ohk_docs_and_acceptance.py tests/test_ohk_revise_and_replay.py tests/test_phase2a_validator_parity.py tests/test_phase2b_cli_and_stage4.py tests/test_runtime_sync_and_dashboard_hardening.py tests/test_token_throttling_acceptance.py tests/test_tto_bilingual_and_surgical.py tests/test_tto_external_review.py tests/test_urc_lifecycle_runner_review_config.py --ignore-missing-imports --follow-imports=silent && mypy skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/dev-implementation/resources/scripts/design_risks.py tests/dtrp_support.py tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py skills/dev-implementation/resources/scripts/test_replay_and_measure.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_execution_infra_acceptance.py tests/test_fpg_acceptance.py tests/test_fpg_english_only_and_ownership.py tests/test_fpg_runner_personas.py tests/test_lifecycle_runner.py tests/test_multi_epic_governance_acceptance.py tests/test_ohk_docs_and_acceptance.py tests/test_ohk_revise_and_replay.py tests/test_phase2a_validator_parity.py tests/test_phase2b_cli_and_stage4.py tests/test_rsdh_orchestration.py tests/test_runtime_sync_and_dashboard_hardening.py tests/test_token_throttling_acceptance.py tests/test_tto_bilingual_and_surgical.py tests/test_tto_external_review.py tests/test_urc_lifecycle_runner_review_config.py --ignore-missing-imports --follow-imports=silent --disable-error-code=union-attr --disable-error-code=index --disable-error-code=func-returns-value --disable-error-code=dict-item --disable-error-code=arg-type` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-03.xml tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py` | exit 0; results build/test-results/dtrp-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`check_epic_readiness.py`)**: `Finding(check, severity, message)` and `Context` are frozen dataclasses and stay unchanged. `CHECKS` is the ordered tuple of `(id, function)` pairs `R1` to `R8`. `render_report(ctx, findings)` prints `<id> PASS` when a rule has no `FAIL`, then that rule's findings as `<id> <severity> <message>`, then the `R8` lines, then `Result: <n> FAIL, <n> WARN — PASS|FAIL` as the last line; the counters count `FAIL` and `WARN` only. `check_metadata` treats the presence of `<epic_path>/handoff.md` as packaged (L719). The file does not pass `ruff format --check` at HEAD; do not reformat it.
- **Source (helpers)**: `compute_execution_order.parse_dependencies_section(text)` and `parse_blockers(section)` return the blockers of a task. `_stack_lifecycle_registry.is_test_path(rel_path, routing_globs)` with `test_path_globs(repo_root)` is the one definition of a test path. `lifecycle_runner._parse_task_frontmatter` shows the three accepted forms of a frontmatter list. `check_code_impact.find_paired_test(root: Path, src_file: Path) -> Path | None` (L245) finds the paired test of a source file.
- **New contract — module**: `design_risks.py` implements the section `Design-Risk Sections and Rule R9` of the HLD exactly: the grammar of the Meta Data lines, of `## Least-Confident Decisions` and of `## Behaviour Oracle`; every row of the finding table with its severity and message; the definitions of an existing production file and of `Blocked by`; and the block format. Signatures: `CHANGE_KINDS = ("feature", "migration", "refactor")`; `@dataclass(frozen=True) class Lcd` with `number: int`, `title: str`, `assumption: str`, `if_wrong: str`, `tasks: tuple[str, ...]`; `parse_change_kind(hld_text) -> str | None`; `parse_design_models(hld_text) -> list[str]`; `parse_lcds(hld_text) -> list[Lcd]`; `parse_oracle(hld_text) -> dict[str, str] | None`; `evaluate(root, hld_text, tasks, *, packaged, models) -> tuple[list[tuple[str, str]], list[str]]`.
- **New contract — families and catalogue**: `evaluate` resolves each `Design model` identifier with `persona_config.model_family_for(identifier, models)` (Task 01). `check_design_risks` loads `scripts/persona_config.py` by path from the kit root and passes the merged model catalogue that `dev_config.py models` lists.
- **New contract — pairing helper**: `design_risks.load_find_paired_test()` loads `find_paired_test` by path from `skills/impact-analysis/resources/scripts/check_code_impact.py`. When it raises, `evaluate` adds `("WARN", "unpinned list unavailable")` and the block shows `unpinned=?`. The unpinned list is the sorted set of existing production files, over all tasks, for which `find_paired_test` returns `None`; each is one `WARN` `unpinned: <path>`.
- **New contract — readiness wiring**: `check_design_risks(ctx)` is appended to `CHECKS` as `("R9", ...)`. It returns each finding as `Finding("R9", severity, message)` and each block line as `Finding("R9", "BLOCK", line)`. `render_report` prints, after the `R8` lines: `R9 PASS` when no `R9` finding is `FAIL`; the `R9` findings whose severity is not `BLOCK`; then the `BLOCK` messages bare, in order; then the unchanged `Result:` line. A packaged HLD with no `Change kind` line yields `R9 PASS`, `R9 NOTE legacy HLD — design-risk sections not required` and the block line `DESIGN_RISKS: legacy`.
- **New contract — `tests/dtrp_support.py`**: provides, for this and the later tasks, `feature_hld(...)` (the valid feature HLD of the BDD suite, with keyword arguments to change the kind, the design model, the LCD task lists and to append sections), `make_design_repo(tmp_path, ...)` (the fixture repository of the BDD suite: base commit on `main`, branch `epic/demo`, `.devtool/epic/demo/` with `demo.md`, `bdd_scenarios.md` and the three task mirrors) and `readiness(repo, *args)` (runs `check_epic_readiness.py demo` as a subprocess with `HOME`, `REAL_HOME` and `GIT_CONFIG_GLOBAL` isolated). The repository passes `R1` to `R8` as built; model it on the passing fixture of `test_check_epic_readiness.py`. It may import `vint_support`.
- **Decision — pre-existing fixtures (LCD-1)**: run the three REGRESSION rows after `R9` is wired. For each test that now fails because its unpackaged fixture HLD lacks the design-risk lines, repair the fixture by inserted lines only: the Meta Data lines `- **Change kind**: feature` and `- **Design model**: claude-opus-5-5` after the fixture's `Status` line, a `## Least-Confident Decisions` section with three entries `### LCD-1: ...` to `### LCD-3: ...` whose `Tasks` value is `none — fixture`, and a table-of-contents line where the fixture has a table of contents. Do not change or remove an existing line of any pre-existing test file, and leave a listed file untouched when its tests pass. A fixture that cannot be repaired by insertion alone is a stop: report the file and the line.
- **Decision — TIER-B scope**: the 21 pre-existing test files pass `ruff check` at HEAD, and 17 of them pass `ruff format --check`. `test_check_epic_readiness.py`, `test_inter_epic_dependencies.py`, `test_package_and_revise_epic.py` and `test_replay_and_measure.py` under `skills/dev-implementation/resources/scripts/` fail `ruff format --check` at HEAD and on `main` (HLD SE-18); do not reformat them. V6 runs `ruff format --check` on every other listed Python file except `check_epic_readiness.py`, and for these four checks that the task adds no formatting drift: for each file, the lines that `ruff format --diff` would change must not outnumber those of the same file at `git merge-base HEAD main`. Three of them carry `mypy` errors at HEAD in lines this task does not touch: `test_replay_and_measure.py` (5 `index`, 2 `union-attr`), `tests/test_fpg_runner_personas.py` (8 `func-returns-value`, 3 `dict-item`) and `tests/test_rsdh_orchestration.py` (1 `arg-type`). V6 therefore runs `mypy` twice, as Task 16 of `verification_integrity` did: first on every other file with no code disabled, then on all Allowed Python files with exactly those five codes disabled. The second call is the one that covers every Allowed Python file.
- **Source — where the fixtures are**: the Target Files list names, for each of the 21 files, the function that writes a fixture HLD or invokes readiness or packaging. A line anchor after such a function marks a line inside it (a fixture `Status` line or a line that refers to readiness or packaging), not the function's span. Five of them show no fixture HLD of their own and are expected to need no edit; they are listed so that a repair, if one is needed, is inside this task's scope.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] A valid feature HLD prints `R9 PASS` and the four block lines immediately before the `Result:` line (V2) — exit 0, 69 passed
- [x] Each `FAIL`, `WARN` and `NOTE` row of the HLD's finding table is produced by its condition, and no block is printed when a finding is `FAIL` (V2) — exit 0, 69 passed
- [x] A refactor epic lists its unpinned files and an unavailable pairing helper degrades to `unpinned=?` (V2) — exit 0, 69 passed
- [x] A packaged HLD without the new lines passes with the legacy note; the same HLD unpackaged fails (V2) — exit 0, 69 passed
- [x] Every pre-existing suite that reaches readiness passes, with inserted lines only in the listed test files (V3, V4, V5) — exit 0; 110, 152 and 83 passed
- [x] Lint and type checks pass on every listed Python file, with only the five pre-existing error codes disabled in the second type-check call; the format check passes on every listed Python file that passes it on `main`, and the four that fail it there gain no formatting drift (V6) — exit 0; ruff check, ruff format --check and no added format drift on the four exempt files, mypy clean on 23 and 26 files
- [x] The assigned scenarios pass with a fresh JUnit report (V7) — exit 0, 69 passed, fresh build/test-results/dtrp-task-03.xml

## Dependencies & Blockers

- Blocked by [Task 01](task_01_model_family_and_critic_priority.md).

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/check_epic_readiness.py` and the edited pre-existing test files; delete `skills/dev-implementation/resources/scripts/design_risks.py`, `tests/dtrp_support.py`, `tests/test_dtrp_design_risks_unit.py` and `tests/test_dtrp_readiness_r9_integration.py`.
