---
id: "task_03_cross_family_routing_and_load_bearing_guard"
status: "done"
priority: "high"
assignee: null
epic: "merged_red_team_review_consolidation"
dueDate: null
created: "2026-12-16T10:35:00+07:00"
modified: "2026-12-16T05:30:54Z"
completedAt: "2026-12-16T05:30:54Z"
labels: ["architecture", "security", "review"]
order: "a03"
review_tier: "full"
---

# Task 03: Enforce Cross-Family Candidate Routing, Load-Bearing Fail-Closed Exit 3, and Critic CLI Retirement

Epic: [merged_red_team_review_consolidation](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)

## Requirement Analysis

Previously `_resolve_candidate_providers` in `run_external_review.py` walked `review.provider_priority` without checking the epic's `design_families`, allowing same-family confirmations to run silently when earlier providers ran low on quota (`Observation 2415`). Under `ADR 0002` (`docs/adr/0002-fold-critic-into-cross-family-reviews.md`) Decision 1 & Decision 5, this task partitions `--auto-quota` candidates cross-family first (`design_families` at Stage 2; `design_families` unioned with `programmer` family at Stage 3/4 when distinct cross-family providers exist), fails closed with `EXIT_CANDIDATES_EXHAUSTED` (`exit 3`) whenever an epic touches `.agents/config/charter.json` `load_bearing_paths` (detected via Stage 2 `R10` task `Allowed files` or Stage 3/4 `git diff`, `LCD-2`) and all cross-family candidates are exhausted, permits non-load-bearing same-family fallback only with an explicit `stderr` warning plus persisted `- **Family**: <family> (same-family fallback)` and `- **Skipped**:` round metadata, adds `review-report` (`critic-report` alias), retires active `--kind critic` / `critic-eligibility` / `critic-decision` execution (`exit 2` with `ADR 0002` migration message), and amends the two DTRP CLI critic integration suites.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_dtrp_critic_run_integration.py` (amend) — ADR 0002 retires active 'run --kind critic' and 'critic-eligibility' CLI execution (exit 2 with migration message) while retaining 'review-report' and its 'critic-report' alias
- `tests/test_dtrp_critic_design_pass_integration.py` (amend) — ADR 0002 retires active 'run --kind critic --target design' and 'critic-decision' CLI execution (exit 2 with migration message)
- `tests/test_phase1a_review_and_streaming.py` (amend) — ADR 0002 partitions --auto-quota cross-family first so agy,codex pool and timeout rotation fixtures declare a non-google author family to keep both agy and codex cross-family
- `tests/test_mrtr_cross_family_routing_integration.py` (new)

Read-only context:
- `.devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md`
- `.devtool/epic/merged_red_team_review_consolidation/bdd_scenarios.md`
- `docs/adr/0002-fold-critic-into-cross-family-reviews.md`
- `scripts/persona_config.py`
- `scripts/project_charter.py`
- `skills/dev-implementation/resources/scripts/critic_review.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `LCD-2`: Stage 2 Principal Review runs before implementation commits exist on the branch, so `is_load_bearing_epic` MUST inspect both committed `<merge_base>..HEAD` changes (`audit_epic.audit_load_bearing`) and Stage 2 task `Allowed files` (`project_charter.first_load_bearing` against `git ls-files`, matching `check_epic_readiness.py` `R10` and `resume_context._load_bearing_stamp_refusal`).
- Models whose resolved identifier maps to `None` (`"unknown"` family) are never treated as cross-family (Spec §3 Invariant 1); they are skipped with an explicit ledger entry so a custom uncatalogued alias can never bypass load-bearing cross-family enforcement.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (6774 lines): `MAX_REVIEW_ROUNDS` (`L112`), `_resolve_candidate_providers` (`L3028-L3136`), `_run_with_candidate_exhaustion` (`L3263-L3858`), `first_review_provider` (`L4620-L4652`), `critic_eligibility` / `critic_report` / `run_critic` / `critic_decision` (`L4681-L5065`), `record_round` (`L5372-L5512`), `main` (`L6593-L6770`).
  - `tests/test_dtrp_critic_run_integration.py` (701 lines): update active `run --kind critic` and `critic-eligibility` expectations to exit `2` with `ADR 0002` migration message, while verifying `review-report` and `critic-report` (`L130-L701`).
  - `tests/test_dtrp_critic_design_pass_integration.py` (611 lines): update active `run --kind critic --target design` and `critic-decision` expectations to exit `2` with `ADR 0002` migration message (`L130-L611`).
  - `tests/test_phase1a_review_and_streaming.py` (990 lines): set non-`google` author family (`- **Design model**: claude-opus-5-5` and `programmer` -> `claude-opus`) in `test_agy_eligibility_patterns_classified_profile_unusable_and_rotate` (`L170-L222`) and `test_auto_quota_rotates_on_single_candidate_timeout` (`L577-L625`).
- **Downstream Callers**: `tests/test_v142_review_contracts_and_title.py`, `tests/test_pcb_readiness_r10_integration.py`, `tests/test_pcb_audit_load_bearing_integration.py`, `tests/test_vlh_review_dirty_check_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% branch coverage on `_excluded_author_families`, `is_load_bearing_epic`, cross-family/same-family candidate partitioning, load-bearing `exit 3` termination, non-load-bearing fallback `stderr`/metadata disclosure, and retired critic CLI handlers.

### BDD SCENARIOS

Covers: MRTR-HP-02, MRTR-EC-02, MRTR-AR-02, MRTR-FR-03

```gherkin
Scenario: [MRTR-HP-02] [Tier C - Integration] Auto-quota partitions cross-family providers ahead of same-family authors across Stage 2 and Stage 3
Given a non-load-bearing epic whose HLD declares "- **Design model**: claude-opus-5-5" (family "anthropic"), "programmer" is bound to "codex-gpt" (family "openai"), and "review.provider_priority" is ["claude", "codex", "agy"]
And all three providers have passing quota and return a valid two-phase "Verdict: PASS" reply
When "run_external_review.py run --kind principal --epic-dir demo --base main --auto-quota" and "run_external_review.py run --kind code --epic-dir demo --base main --auto-quota --no-receipt-check" run
Then the Stage 2 principal round selects "codex" (first provider outside design family "anthropic") without invoking "claude" and records "- **Family**: openai" and "- **Skipped**:" naming "claude" as same-family deferred in "principal_review.md"
And the Stage 3 code round selects "agy" (first provider outside both "anthropic" and "openai") without invoking "claude" or "codex" and records "- **Family**: google" and "- **Skipped**:" naming "claude" and "codex" in "review_results.md"

Scenario: [MRTR-EC-02] [Tier C - Integration] Non-load-bearing epic falls back to same-family only after cross-family exhaustion with explicit stderr and round disclosure
Given a non-load-bearing epic with design family "anthropic" and "review.provider_priority" set to ["codex", "agy", "claude"]
And "codex" fails pre-launch quota check while "agy" fails at runtime with HTTP 429 quota exhaustion and "claude" succeeds with "Position: approve" and "Verdict: PASS"
When "run_external_review.py run --kind code --epic-dir demo --base main --auto-quota --no-receipt-check" runs
Then stderr contains "warning: all cross-family review candidates exhausted; falling back to same-family claude/default (anthropic)"
And "review_results.md" records "- **Family**: anthropic (same-family fallback)" and "- **Skipped**:" listing both "codex/default: SKIPPED" and "agy/" quota failure details

Scenario: [MRTR-AR-02] [Tier C - Integration] Load-bearing epics fail closed with exit 3 on cross-family exhaustion at both Stage 2 R10 and Stage 3 diff boundaries and reject unknown-family models
Given two load-bearing repositories with design family "google" and "review.provider_priority" set to ["claude", "codex", "agy"]: Repo A at Stage 2 (no code diff yet, but "task_01.md" lists "rules/CRITICAL_RULES.md" in Allowed files) and Repo B at Stage 3 (committed diff touches "scripts/verify.sh", while "codex" is bound to custom model id "mystery-llm-v1" with unknown family)
And "claude" fails pre-launch quota while "agy" has ample quota
When "run_external_review.py run --kind principal --epic-dir demo --base main --auto-quota" runs in Repo A and "run_external_review.py run --kind code --epic-dir demo --base main --auto-quota --no-receipt-check" runs in Repo B
Then both commands exit with code 3 ("EXIT_CANDIDATES_EXHAUSTED"), invoke "agy" zero times, and print skip ledgers showing "agy" refused on a load-bearing epic and "mystery-llm-v1" skipped for unknown model family

Scenario: [MRTR-FR-03] [Tier C - Integration] Retired standalone critic CLI subcommands fail closed with exit 2 and ADR 0002 migration guidance without calling providers
Given an epic repository with a stubbed provider launcher that raises AssertionError if invoked
When "run_external_review.py" is invoked with "run --kind critic --epic-dir demo --base main", "run --kind critic --target design --epic-dir demo --base main", "critic-eligibility --epic-dir demo", and "critic-decision --epic-dir demo --decision 'overrule'"
Then every invocation exits with code 2, invokes zero provider binaries, writes zero "critic_*.json" files, and prints stderr containing "retired under ADR 0002"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_cross_family_routing_integration.py::test_mrtr_hp_02_auto_quota_prioritizes_cross_family_across_stage2_and_stage3` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_cross_family_routing_integration.py tests/test_dtrp_critic_run_integration.py tests/test_dtrp_critic_design_pass_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_phase1a_review_and_streaming.py tests/test_v142_review_contracts_and_title.py tests/test_vlh_review_dirty_check_integration.py tests/test_pcb_readiness_r10_integration.py tests/test_pcb_audit_load_bearing_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_external_review.py tests/test_dtrp_critic_run_integration.py tests/test_dtrp_critic_design_pass_integration.py tests/test_phase1a_review_and_streaming.py tests/test_mrtr_cross_family_routing_integration.py && ruff format --check tests/test_dtrp_critic_run_integration.py tests/test_dtrp_critic_design_pass_integration.py tests/test_phase1a_review_and_streaming.py tests/test_mrtr_cross_family_routing_integration.py && mypy skills/dev-implementation/resources/scripts/run_external_review.py tests/test_dtrp_critic_run_integration.py tests/test_dtrp_critic_design_pass_integration.py tests/test_phase1a_review_and_streaming.py tests/test_mrtr_cross_family_routing_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/mrtr-task-03.xml tests/test_mrtr_cross_family_routing_integration.py` | exit 0; results build/test-results/mrtr-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`run_external_review.py`, `MAX_REVIEW_ROUNDS`, `L112`)**: set `MAX_REVIEW_ROUNDS = 2`.
- **New contract — Author family exclusion & `is_load_bearing_epic` (`LCD-2`)**:
  - `_excluded_author_families(root: Path, epic_dir: str | None, kind: str, order: Sequence[str], config: Mapping[str, Any], real_home: Path) -> tuple[list[str], list[str]]`:
    - Resolve `design_fams` via `critic_review.design_families(root, hld_text)[1]` when `epic_dir` resolves an HLD, else from `persona_config.resolve_persona("ai_architect_reviewer", root, real_home=real_home)` + `model_family_for`.
    - When `kind in ("code", "epic")`, also resolve `programmer` binding family `prog_fam`. Compute `union_fams = sorted(set(design_fams) | ({prog_fam} if prog_fam else set()))`. Check whether at least one non-`ollama` provider in `order` resolves to a known model family outside `union_fams`; if yes, `excluded = union_fams`, else `excluded = list(design_fams)`. Return `(design_fams, excluded)`.
  - `is_load_bearing_epic(root: Path, epic_dir: str | None, base: str, doc_path: str | None = None) -> bool`:
    - Import `audit_epic`, `design_risks`, and `task_contract`. Load `charter_mod = design_risks.project_charter_module()`. Call `head_charter = charter_mod.load_charter(root, "HEAD")` (converting `CharterError` into `ContractError(f"charter: {err}")` so invalid charters fail closed with `exit 2`).
    - Initialise `merge_base: str | None = None`, `base_charter = None`, and `base_exists = False`. When `base` resolves to a valid git commit, compute `base_sha` and `merge_base`, call `audit_epic.audit_load_bearing(root, merge_base, audit_epic.load_commits(root, base_sha))` (returning `True` immediately if `lb_paths` is non-empty), and load `base_charter` at `merge_base` (suppressing `CharterError` on base while setting `base_exists = True` if the blob exists, matching `audit_epic.audit_load_bearing`). When `merge_base is None`, skip both the diff check and `base_charter` loading. If `head_charter is None` and `not base_exists`, return `False`.
    - If `doc_path`: check `charter_mod.is_load_bearing(doc_path, head_charter) or charter_mod.is_load_bearing(doc_path, base_charter) or doc_path == charter_mod.CHARTER_PATH`.
    - If `epic_dir`: scan sorted `(root / ".devtool" / "epic" / epic_dir).glob("task_*.md")` (excluding `*.vi.md`), list tracked files via `git_run(root, "ls-files")`, parse `entries = [(e.pattern, e.new) for e in task_contract.parse_allowed_files(text)]`, and return `True` if `charter_mod.first_load_bearing(entries, tracked, head_charter)` or `charter_mod.first_load_bearing(entries, tracked, base_charter)` is not `None` or any `pattern == charter_mod.CHARTER_PATH`.
- **New contract — Two-tier candidate walk & metadata disclosure (`Obs 2415`)**:
  - Keep `_resolve_candidate_providers(root, args, kind, real_home)` returning `(candidates, thresholds)` as `list[tuple[str, str, str]]` (`(provider, resolved_model_id, thinking_level)`) ordered cross-family first then same-family (skipping unknown-family providers from cross-family and recording metadata on `args._candidate_partition` containing `cross_entries`, `same_entries`, `unknown_skips`, `deferred_notes`, and `design_fams`) so existing callers unpacking 3-tuples `(prov, model_id, t_lvl)` remain 100% signature-compatible!
  - In `_run_with_candidate_exhaustion`:
    - Seed `ledger` with any `unknown_skips` (`f"{prov}/default: SKIPPED (model '{m_id}' has unknown model family)"`) and, when a cross-family candidate is selected after skipping an earlier same-family entry in `order`, include `f"{prov}: deferred (shares excluded family '{fam}')"` in `- **Skipped**:`.
    - Walk `cross_entries` first. On verdict, pass `Family: <fam>` (and `Skipped: <"; ".join(ledger)>` when `ledger` is non-empty) into `record_round`.
    - If `cross_entries` yields 0 verdicts under `--auto-quota`: check `is_load_bearing_epic(root, active_epic, args.base, getattr(args, "doc", None))`.
      - When `True`: append `f"{prov}/default: SKIPPED (same-family '{fam}' fallback forbidden on load-bearing epic)"` for each entry in `same_entries`, print `"error: all cross-family review provider/profile candidates exhausted on load-bearing epic (same-family fallback forbidden):"` + bulleted `ledger` to `sys.stderr`, and return `EXIT_CANDIDATES_EXHAUSTED` (`3`).
      - When `False`: before launching each candidate in `same_entries`, print `f"warning: all cross-family review candidates exhausted; falling back to same-family {prov}/{prof_label} ({fam})"` to `sys.stderr`; on verdict, record `- **Family**: {fam} (same-family fallback)` and `- **Skipped**: <"; ".join(ledger)>`.
    - Under explicit `--cli <provider>` (not `--auto-quota`), record `- **Family**: {fam} (same-family)` when `fam in effective_excluded_fams` or `fam == "unknown"`, else `- **Family**: {fam}`.
- **New contract — Retired critic CLI modes & `review-report`**:
  - Add `review-report` subparser (`--epic-dir`, `--base`) sharing handler `review_report` with `critic-report` (calling `critic_review.render_gate5_block`).
  - Route `run --kind critic` (any `--target`), `critic-eligibility`, and `critic-decision` to `_retired_critic_cmd(args)` which prints `"error: standalone --kind critic (and critic-eligibility / critic-decision) is retired under ADR 0002; Red-Team critique and cross-family routing now run inside --kind principal and --kind code (use 'review-report' for the Gate 5 summary)."` to `sys.stderr` and returns `2`.
- **Amendment scope in `tests/test_phase1a_review_and_streaming.py` (`L170-L222`, `L577-L625`)**: Because `_init_epic_repo` omits `- **Design model**:` and `personas.json`, both `ai_architect_reviewer` and `programmer` default to `google`, causing `--auto-quota --provider-priority agy,codex` under `ADR 0002` cross-family partitioning to defer same-family `agy` (`google`) behind cross-family `codex` (`openai`). Update only those two `agy,codex` `--auto-quota` rotation fixtures (`test_agy_eligibility_patterns_classified_profile_unusable_and_rotate` and `test_auto_quota_rotates_on_single_candidate_timeout`) to set `- **Design model**: claude-opus-5-5` in their committed `demo.md` HLD fixture and write `personas.json` (`fake_home / ".d3nexus" / "personas.json"`) binding `programmer` to `claude-opus` (`anthropic`) so both `agy` (`google`) and `codex` (`openai`) remain cross-family and test `agy -> codex` rotation without weakening `ADR 0002`.

## Definition of Done

- [x] `--auto-quota` prioritizes cross-family providers ahead of same-family authors at Stage 2 and Stage 3/4 and records `- **Family**:` and `- **Skipped**:` round metadata (V2) — PASS (`68 passed in 32.52s`, exit 0)
- [x] Non-load-bearing epics fall back to same-family only after cross-family exhaustion with explicit `stderr` warning and `- **Family**: <fam> (same-family fallback)` disclosure (V2) — PASS (`68 passed in 32.52s`, exit 0)
- [x] Load-bearing epics (Stage 2 `R10` task `Allowed files` or Stage 3/4 git diff) fail closed with `exit 3` on cross-family exhaustion without invoking same-family providers, and exclude unknown-family models from cross-family priority (V2) — PASS (`68 passed in 32.52s`, exit 0)
- [x] `run --kind critic`, `critic-eligibility`, and `critic-decision` exit `2` with the `ADR 0002` migration notice while `review-report` and `critic-report` exit `0` (V2) — PASS (`68 passed in 32.52s`, exit 0)
- [x] Downstream streaming, dirty-check, `R10`, and load-bearing audit regression suites pass cleanly (V3) — PASS (`77 passed in 48.03s`, exit 0)
- [x] Lint, format, and type checks pass across all Allowed files (V4) — PASS (`ruff check` clean, `4 files already formatted`, `mypy` 0 issues across 5 files, exit 0)
- [x] Assigned scenarios pass with a fresh JUnit XML report at `build/test-results/mrtr-task-03.xml` (V5) — PASS (`10 passed in 14.71s`, fresh XML with 4/4 BDD scenarios covered, exit 0)

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/merged_red_team_review_consolidation/task_01_review_limits_and_critic_priority_deprecation.md) and [Task 02](../../epic/merged_red_team_review_consolidation/task_02_single_record_audit_flags_and_legacy_fallback.md).

## References & Rollback

- Reference HLD: [merged_red_team_review_consolidation.md](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/run_external_review.py`, `tests/test_dtrp_critic_run_integration.py`, `tests/test_dtrp_critic_design_pass_integration.py`, and `tests/test_phase1a_review_and_streaming.py`; delete `tests/test_mrtr_cross_family_routing_integration.py`.
