---
id: "task_01_review_limits_and_critic_priority_deprecation"
status: "done"
priority: "high"
assignee: null
epic: "merged_red_team_review_consolidation"
dueDate: null
created: "2026-12-16T10:35:00+07:00"
modified: "2026-12-16T04:55:52Z"
completedAt: "2026-12-16T04:55:52Z"
labels: ["architecture", "config", "review"]
order: "a01"
review_tier: "full"
---

# Task 01: Lower Default Review Pass Caps to 2 and Deprecate review.critic_priority

Epic: [merged_red_team_review_consolidation](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)

## Requirement Analysis

Under `ADR 0002` (`docs/adr/0002-fold-critic-into-cross-family-reviews.md`), external Principal Review and Cross-Model Review converge within a hard two-round default cap (`Round 1: Full Scope` -> `1 Fix Pass` -> `Round 2: Verify-Then-Close + Shared-State Symmetry`) and derive cross-family candidates directly from `review.provider_priority` in forward priority order rather than a separate `review.critic_priority` list. This task updates kit defaults in `scripts/personas.default.json` and `scripts/persona_config.py` from `3` to `2`, adds `cross_family_review_candidates` and non-fatal `review.critic_priority` deprecation warnings in `scripts/persona_config.py`, updates `scripts/dev_config.py` (`status`, `review`, and `review critic-priority` `--reset` vs exit-`2` set refusal per `SE-05`), amends the three pre-existing config/limits suites that pinned `3`-round defaults or active `critic-priority` mutations, and adds the live-store `tmp_path` isolation sentinel (`MRTR-AR-01`).

## Files

Allowed files:
- `scripts/personas.default.json`
- `scripts/persona_config.py`
- `scripts/dev_config.py`
- `tests/test_urc_persona_review_config.py` (amend) — ADR 0002 lowers kit default max_principal_review_passes and max_cross_model_review_passes from 3 to 2
- `tests/test_urc_external_review_integration.py` (amend) — ADR 0002 lowers kit default max_rounds, max_principal_review_passes, and max_cross_model_review_passes from 3 to 2
- `tests/test_dtrp_model_family_and_critic_priority_integration.py` (amend) — ADR 0002 replaces active critic_priority mutations and 'Critic eligible:' line with non-fatal deprecation warnings, exit-2 set refusal, --reset cleanup, and forward-order 'Cross-family review eligible:' output
- `tests/test_mrtr_config_and_limits_integration.py` (new)

Read-only context:
- `.devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md`
- `.devtool/epic/merged_red_team_review_consolidation/bdd_scenarios.md`
- `docs/adr/0002-fold-critic-into-cross-family-reviews.md`
- `tests/test_fpg_persona_config.py`
- `tests/test_urc_dev_config_cli.py`
- `tests/test_urc_end_to_end_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Keeping `"critic_priority"` in `persona_config._ALLOWED_REVIEW_KEYS` without failing validation guarantees existing developer `~/.d3nexus/personas.json` and project `.agents/config/personas.json` files continue loading cleanly after plugin upgrade, while `detect_legacy_warnings` surfaces the exact `ADR 0002` remediation command (`dev-config review critic-priority --reset`).
- Forward-order `cross_family_review_candidates` matches `run_external_review.py`'s `--auto-quota` walk so `dev-config status` and `dev-config review` accurately display which providers will run first for the active `ai_architect_reviewer` design family.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/personas.default.json` (222 lines): `"max_principal_review_passes"` and `"max_cross_model_review_passes"` (`L187-L188`).
  - `scripts/persona_config.py` (1821 lines): `DEFAULT_MAX_PRINCIPAL_REVIEW_PASSES` & `DEFAULT_MAX_CROSS_MODEL_REVIEW_PASSES` (`L30-L31`), `_ALLOWED_REVIEW_KEYS` (`L105-L107`), `_validate_review_section` (`L492-L515`), `resolve_review_config` (`L1305-L1484`), `cross_family_review_candidates` & `critic_candidates` (`L1486-L1538`), `detect_legacy_warnings` (`L1663-L1735`).
  - `scripts/dev_config.py` (3273 lines): `_cross_family_review_state`, `_cross_family_review_warnings`, `_print_cross_family_review_line` (`L230-L284`), `cmd_status` (`L475-L570`), `cmd_review_status` (`L1254-L1288`), `cmd_review_critic_priority` (`L1351-L1397`).
  - `tests/test_urc_persona_review_config.py` (784 lines): kit default assertions (`L88-L108`, `L355-L386`).
  - `tests/test_urc_external_review_integration.py` (565 lines): kit fallback default assertions (`L535-L565`).
  - `tests/test_dtrp_model_family_and_critic_priority_integration.py` (646 lines): `DTRP-HP-05`, `DTRP-HP-06`, `DTRP-EC-10`, `DTRP-EC-11` (`L141-L646`).
- **Downstream Callers**: `tests/test_fpg_persona_config.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_urc_end_to_end_acceptance.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_check_tasks_server.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% branch coverage across `cross_family_review_candidates`, `detect_legacy_warnings`, `_cross_family_review_state`, and `cmd_review_critic_priority`.

### BDD SCENARIOS

Covers: MRTR-HP-01, MRTR-EC-01, MRTR-AR-01, MRTR-FR-01

```gherkin
Scenario: [MRTR-HP-01] [Tier C - Integration] Kit defaults resolve two-round external review caps and forward-order cross-family eligibility
Given a clean git repository and an isolated REAL_HOME with no global or project "personas.json"
When "persona_config.resolve_review_config", "dev_config.py status --json", and "dev_config.py review" run
Then "limits.max_principal_review_passes" equals 2 and "limits.max_cross_model_review_passes" equals 2 with source "kit"
And the JSON payload contains "cross_family_review" with "design_family" equal to "google", "eligible" equal to ["claude", "codex", "kiro"], and "provider_priority" equal to ["claude", "codex", "kiro", "agy"]
And "dev_config.py review" stdout contains "Cross-family review eligible: claude, codex, kiro (design family: google; priority: claude, codex, kiro, agy)"

Scenario: [MRTR-EC-01] [Tier C - Integration] Legacy review.critic_priority in personas.json loads non-fatally with deprecation warning and clears on --reset
Given global and project "personas.json" files containing '"review": {"critic_priority": ["agy:poolA", "codex"], "provider_priority": ["codex", "claude"]}'
When "dev_config.py review --json" runs, followed by "dev_config.py review critic-priority --reset --scope project" and "dev_config.py review critic-priority --reset --scope global"
Then the initial "dev_config.py review --json" exits with code 0 and includes the warning "Legacy 'review.critic_priority' is deprecated under ADR 0002 and ignored; cross-family routing uses 'review.provider_priority'. Run 'dev-config review critic-priority --reset' to remove it."
And both "--reset" commands exit with code 0, remove "critic_priority" from their target "personas.json" files, and a subsequent "dev_config.py review --json" reports zero "critic_priority" warnings

Scenario: [MRTR-AR-01] [Tier C - Integration] Config fixtures stay strictly inside tmp_path and single-family provider_priority warns about load-bearing exit 3
Given a pytest "tmp_path" fixture overriding HOME and REAL_HOME where "ai_architect_reviewer" uses "claude-opus" (family "anthropic") and "review.provider_priority" is ["claude", "kiro"] (both "anthropic")
When "dev_config.py status --json" and "persona_config.resolve_persona_lock_dir" run
Then all resolved config and lock paths sit strictly inside "tmp_path" and never touch the host user's home directory
And "status --json" reports "cross_family_review.eligible" equal to [] and a warning containing "no provider in review.provider_priority is outside the 'anthropic' design model family; load-bearing epics will fail closed with exit 3"

Scenario: [MRTR-FR-01] [Tier C - Integration] dev_config.py review critic-priority refuses set mutations with exit 2 and leaves personas.json untouched
Given an isolated REAL_HOME and project repository with no "personas.json" files
When "dev_config.py review critic-priority codex,agy --scope global" and "dev_config.py review critic-priority codex --reset --scope global" run
Then both commands exit with code 2, stderr references "ADR 0002" and "dev-config review priority" on the set attempt, and neither global nor project "personas.json" is created or modified
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_config_and_limits_integration.py::test_mrtr_hp_01_kit_defaults_two_round_caps_and_cross_family_status_line` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_config_and_limits_integration.py tests/test_urc_persona_review_config.py tests/test_urc_external_review_integration.py tests/test_dtrp_model_family_and_critic_priority_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_persona_config.py tests/test_urc_dev_config_cli.py tests/test_urc_end_to_end_acceptance.py tests/test_phase1a_review_and_streaming.py tests/test_check_tasks_server.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/persona_config.py scripts/dev_config.py tests/test_urc_persona_review_config.py tests/test_urc_external_review_integration.py tests/test_dtrp_model_family_and_critic_priority_integration.py tests/test_mrtr_config_and_limits_integration.py && ruff format --check tests/test_urc_persona_review_config.py tests/test_urc_external_review_integration.py tests/test_dtrp_model_family_and_critic_priority_integration.py tests/test_mrtr_config_and_limits_integration.py && mypy scripts/persona_config.py scripts/dev_config.py tests/test_urc_persona_review_config.py tests/test_urc_external_review_integration.py tests/test_dtrp_model_family_and_critic_priority_integration.py tests/test_mrtr_config_and_limits_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/mrtr-task-01.xml tests/test_mrtr_config_and_limits_integration.py` | exit 0; results build/test-results/mrtr-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/personas.default.json`, `L187-L188`, and `scripts/persona_config.py`, `L30-L31`)**: set `"max_principal_review_passes": 2`, `"max_cross_model_review_passes": 2`, `DEFAULT_MAX_PRINCIPAL_REVIEW_PASSES: int = 2`, and `DEFAULT_MAX_CROSS_MODEL_REVIEW_PASSES: int = 2`. Keep `max_task_review_passes = 2` and `max_fix_passes = 1` unchanged.
- **New contract — `persona_config.py` legacy `review.critic_priority` tolerance and `cross_family_review_candidates`**:
  - Keep `"critic_priority"` in `_ALLOWED_REVIEW_KEYS` (`L105-L107`). In `_validate_review_section` (`L506-L507`), do **not** raise `PersonaConfigError` on stored `review.critic_priority` values in existing `personas.json` files (tolerate any JSON value so deprecated configs never crash startup, and ignore `critic_priority` for routing).
  - Add `cross_family_review_candidates(review_cfg: ResolvedReviewConfig, models: Mapping[str, Any], excluded_families: Collection[str]) -> tuple[list[CriticCandidate], list[CriticCandidate], list[str]]` walking `review_cfg.provider_priority` in forward order (skipping `"ollama"`), classifying known non-excluded families into `cross_family`, known excluded (or unknown-author) families into `same_family`, and `family is None` models as ineligible with notice `f"{provider} skipped: model '{model_id}' has unknown model family"`. Update `critic_candidates` to ignore `review_cfg.critic_priority` and return `(cross_family, notices)` from forward `provider_priority` (with `exclude_provider` filtered if passed) so internal callers see consistent cross-family ordering.
  - In `detect_legacy_warnings` (`L1671-L1694`), if `"critic_priority"` is present inside `layer_doc.get("review")` in either `global` or `project` `personas.json`, append once: `"Legacy 'review.critic_priority' is deprecated under ADR 0002 and ignored; cross-family routing uses 'review.provider_priority'. Run 'dev-config review critic-priority --reset' to remove it."`.
- **New contract — `dev_config.py` `Cross-family review eligible:` and `cmd_review_critic_priority` (`SE-05`)**:
  - Build `cross_family_review = {"design_family": family or "unknown", "eligible": [...], "provider_priority": list(review_cfg.provider_priority), "source": review_cfg.sources["provider_priority"]}`. Store under `payload["cross_family_review"]` in `cmd_status` and `cmd_review_status` (and keep `payload["critic"] = {**cross_family_review, "order_source": "provider_priority"}` for read-only JSON compatibility).
  - Print `Cross-family review eligible: {', '.join(eligible)} (design family: {family}; priority: {', '.join(provider_priority)})` when `eligible` is non-empty, else `Cross-family review eligible: none (design family: {family}; priority: {', '.join(provider_priority)}) — no provider outside the design family` plus warning `f"Cross-family review: no provider in review.provider_priority is outside the '{family}' design model family; load-bearing epics will fail closed with exit 3 until a cross-family provider is configured."`.
  - In `cmd_review_critic_priority`: when `reset` is `True` and `not entries`, delete `"critic_priority"` from target scope (`_prune_empty_review`), print `f"Reset review.critic_priority in {scope} scope."`, and return `0`. When `reset` and `entries` are both set, print `"error: cannot combine critic-priority entries with --reset"` to `sys.stderr` and return `2`. When `not reset`, print `"error: 'review.critic_priority' is retired under ADR 0002; cross-family routing partitions 'review.provider_priority' automatically. Configure priority with 'dev-config review priority <providers>' or remove stale keys with 'dev-config review critic-priority --reset'."` to `sys.stderr` and return `2`.
- **Amended tests**: update `3` -> `2` kit default assertions in `tests/test_urc_persona_review_config.py` (`L89-L90`, `L101-L102`, `L356`, `L383`) and `tests/test_urc_external_review_integration.py` (`L537-L538`, `L544-L546`, `L565`), and update `tests/test_dtrp_model_family_and_critic_priority_integration.py` to test model-family mapping (`DTRP-HP-05`), `Cross-family review eligible:`, legacy `critic_priority` deprecation warnings, exit-`2` set refusal, and `--reset` cleanup.

## Definition of Done

- [x] Kit defaults resolve `max_principal_review_passes == 2` and `max_cross_model_review_passes == 2` and `dev_config.py status` / `review` print forward-order `Cross-family review eligible:` (V2) — exit 0, 116 passed
- [x] Legacy `review.critic_priority` in global or project `personas.json` loads without error, emits the `ADR 0002` deprecation warning, and is removed cleanly by `dev_config.py review critic-priority --reset` while setting new entries exits `2` (V2) — exit 0, 116 passed
- [x] Live-store sentinel confirms all config/lock paths stay strictly under `tmp_path` and single-family `provider_priority` warns about load-bearing `exit 3` (V2) — exit 0, 116 passed
- [x] Amended config/review suites and downstream `dev_config` / `persona_config` regression suites pass cleanly (V2, V3) — exit 0, passed
- [x] Lint, format, and type checks pass across all Allowed files (V4) — exit 0 (ruff check, ruff format --check, mypy clean)
- [x] Assigned scenarios pass with a fresh JUnit XML report at `build/test-results/mrtr-task-01.xml` (V5) — exit 0, 8 passed, JUnit XML written

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [merged_red_team_review_consolidation.md](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)
- Rollback: Revert `scripts/personas.default.json`, `scripts/persona_config.py`, `scripts/dev_config.py`, and the three amended test files; delete `tests/test_mrtr_config_and_limits_integration.py`.
