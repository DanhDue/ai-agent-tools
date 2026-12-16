---
id: "task_02_single_record_audit_flags_and_legacy_fallback"
status: "done"
priority: "high"
assignee: null
epic: "merged_red_team_review_consolidation"
dueDate: null
created: "2026-12-16T10:35:00+07:00"
modified: "2026-12-16T04:55:54Z"
completedAt: "2026-12-16T04:55:54Z"
labels: ["architecture", "quality_gate", "review"]
order: "a02"
review_tier: "full"
---

# Task 02: Derive Single-Record Audit Flags and Gate 5 Red-Team Block with Historical Fallback

Epic: [merged_red_team_review_consolidation](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)

## Requirement Analysis

Post-convergence `critic_review.json` commits previously moved `HEAD` and invalidated certified `build/quality/gate4_receipt.json` receipts before Gate 4. Under `ADR 0002` (`docs/adr/0002-fold-critic-into-cross-family-reviews.md`) Decision 5 and HLD Module Contracts §2 (`SE-04`), `review_results.md` and `principal_review.md` become the sole review artefacts per gate. This task updates `critic_review.py` and `audit_epic.py` so `audit_epic.py` (`### Red-Team Review`) derives `review-concerns`, `same-family-review`, and `review-missing` directly from the latest completed round of `review_results.md`, falls back in read-only mode to historical `critic_review.json` records when `review_results.md` predates `- **Position**:` (or is absent alongside an archived `critic_review.json`), renders the Gate 5 `**Red-Team Review**` + `**Least-Confident Decisions**` block from `review_results.md` and `principal_review.md` (with legacy `critic_*.json` fallback), and amends the four pre-existing `audit_epic` / `critic_record` test suites that pinned `critic-missing` or `**Critic**` headings.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/critic_review.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `tests/test_dtrp_audit_critic_integration.py` (amend) — ADR 0002 derives review-concerns, same-family-review, and review-missing under '### Red-Team Review' while retaining historical critic_review.json fallback
- `tests/test_dtrp_critic_record_integration.py` (amend) — ADR 0002 updates render_gate5_block heading to '**Red-Team Review**' derived from review_results.md / principal_review.md with legacy critic_*.json fallback
- `tests/test_pcb_audit_load_bearing_integration.py` (amend) — ADR 0002 renames missing-review reason code from critic-missing to review-missing when no review_results.md or historical critic_review.json exists
- `tests/test_pcb_classifier_integration.py` (amend) — ADR 0002 renames section to 'Red-Team Review' and missing-review reason code from critic-missing to review-missing when behaviour_doc_paths change without a review record
- `tests/test_mrtr_audit_and_fallback_integration.py` (new)

Read-only context:
- `.devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md`
- `.devtool/epic/merged_red_team_review_consolidation/bdd_scenarios.md`
- `docs/adr/0002-fold-critic-into-cross-family-reviews.md`
- `skills/dev-implementation/resources/scripts/test_audit_epic.py`
- `tests/test_dtrp_critic_core_unit.py`
- `tests/test_vint_audit_and_flag_integration.py`
- `tests/test_pcb_e2e_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Preserving `critic_review.py`'s pure schema/record/fingerprint helpers (`POSITIONS`, `build_record`, `validate_record`, `evaluate_code_record`, `design_fingerprint`, `critic_tree_fingerprint`, `production_paths_changed`) and keeping `audit_epic.audit_critic` as a 2-tuple compatibility wrapper (`(items, codes[0] if codes else None)`) ensures `test_dtrp_critic_core_unit.py`, `test_vint_audit_and_flag_integration.py`, `test_fam_lifecycle_hooks.py`, `test_pcb_full_auto_stamp_integration.py`, `test_pcb_runner_integration.py`, and `test_pcb_e2e_acceptance.py` continue passing with zero churn (`SE-02`, `SE-04`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/critic_review.py` (478 lines): `REASON_SENTENCES` (`L46-L54`), `_code_outcome` & `evaluate_code_record` (`L377-L414`), `evaluate_review_record` (new), `render_gate5_block` (`L463-L478`).
  - `skills/dev-implementation/resources/scripts/audit_epic.py` (595 lines): `audit_red_team_review` & `audit_critic` (`L510-L522`), `main` (`L538-L591`).
  - `tests/test_dtrp_audit_critic_integration.py` (259 lines): section heading `"Critic"` -> `"Red-Team Review"` and missing-record reason `"critic-missing"` -> `"review-missing"` when no `critic_review.json` exists (`L27-L35`, `L205-L240`).
  - `tests/test_dtrp_critic_record_integration.py` (817 lines): `render_gate5_block` heading `"**Critic**"` -> `"**Red-Team Review**"` (`L535-L742`).
  - `tests/test_pcb_audit_load_bearing_integration.py` (322 lines): `test_pcb_ar_03_the_new_code_follows_the_integrity_codes_and_precedes_the_critic_code` (`L250-L275`).
  - `tests/test_pcb_classifier_integration.py` (226 lines): `test_pcb_hp_05` (`L56-L85`) and `test_pcb_fr_06` (`L169-L202`).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_audit_epic.py`, `tests/test_dtrp_critic_core_unit.py`, `tests/test_vint_audit_and_flag_integration.py`, `tests/test_vint_e2e_acceptance.py`, `tests/test_pcb_e2e_acceptance.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% branch coverage across `evaluate_review_record`, `audit_red_team_review`, and `render_gate5_block` (consolidated, same-family, stale, doc-only, invalid-charter, and legacy JSON fallback paths).

### BDD SCENARIOS

Covers: MRTR-HP-05, MRTR-EC-05, MRTR-ST-03, MRTR-FR-02

```gherkin
Scenario: [MRTR-HP-05] [Tier C - Integration] audit_epic.py derives review-concerns and same-family-review directly from review_results.md without critic_review.json
Given an epic branch modifying production file "src/service.py" with no "critic_review.json"
And ".devtool/epic/demo/review_results.md" records a completed Round 1 at current HEAD with "- **Position**: concerns", "- **Strongest-Objection**: Shared cache eviction is coarse-grained.", and "- **Family**: google (same-family fallback)" for design family "google"
When "audit_epic.py --epic-dir demo --base main" runs
Then it exits with code 0, prints section "### Red-Team Review" containing "position=concerns" and "strongest objection: Shared cache eviction is coarse-grained."
And stdout contains "HUMAN_READ_REQUIRED: yes reasons=review-concerns,same-family-review" and "build/quality/epic_audit.json" stores "reasons" equal to ["review-concerns", "same-family-review"]

Scenario: [MRTR-EC-05] [Tier C - Integration] Doc-only changes, --critic-not-due, and minor-sweep Post-Sweep-SHA rounds emit no review-missing while stale or missing review_results.md emits review-missing
Given four epic branches: (a) modifying only non-behaviour doc "docs/notes.md", (b) modifying "src/app.py" audited with "--critic-not-due" (and "--review-not-due"), (c) modifying "src/app.py" with an unreviewed commit after an earlier "review_results.md" round SHA, and (d) an AUTO_PASS_FINAL_MINOR_SWEEP convergence where Round 1 (0 Critical, 0 Important, 1 Minor) is followed by a minor fix commit recorded in "- **Post-Sweep-SHA**:" of "review_results.md"
When "audit_epic.py" runs on branches (a), (b), (c), and (d)
Then branch (a) prints "not required — no production change" under "### Red-Team Review" and "HUMAN_READ_REQUIRED: no reasons=none"
And branch (b) prints "not due (pre-review)" under both "--critic-not-due" and "--review-not-due" with "HUMAN_READ_REQUIRED: no reasons=none"
And branch (c) prints "stale — recorded for SHA" and "HUMAN_READ_REQUIRED: yes reasons=review-missing", while branch (d) prints "(current)" with zero "review-missing" reason code

Scenario: [MRTR-ST-03] [Tier C - Integration] Historical archived epics with legacy critic_review.json and pre-Position review_results.md evaluate and render cleanly via read-only fallback
Given an archived-shape epic branch modifying "src/legacy.py" whose "review_results.md" has a completed Round 1 without "- **Position**:" and whose ".devtool/epic/demo/critic_review.json" is a current cross-family record with position "concerns" and strongest_objection "Legacy lock order risk."
When "audit_epic.py --epic-dir demo --base main" and "critic_review.render_gate5_block(repo, 'demo', 'main')" execute
Then "audit_epic.py" exits with code 0 and prints "HUMAN_READ_REQUIRED: yes reasons=critic-concerns"
And "render_gate5_block" includes "**Red-Team Review**", "position=concerns", and "Strongest objection: Legacy lock order risk."

Scenario: [MRTR-FR-02] [Tier C - Integration] Corrupt charter.json fails closed to review-missing in audit_red_team_review without silently using default charter globs
Given an epic branch modifying "docs/guide.md" whose ".agents/config/charter.json" contains invalid JSON (or an unknown charter key)
When "audit_epic.audit_red_team_review" (and "audit_epic.audit_critic") evaluates the repository
Then it returns reason code "review-missing" and an item starting with "missing — the review state could not be read: charter: "
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_audit_and_fallback_integration.py::test_mrtr_hp_05_audit_derives_review_concerns_and_same_family_from_review_results` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_audit_and_fallback_integration.py tests/test_dtrp_audit_critic_integration.py tests/test_dtrp_critic_record_integration.py tests/test_pcb_audit_load_bearing_integration.py tests/test_pcb_classifier_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_audit_epic.py tests/test_dtrp_critic_core_unit.py tests/test_vint_audit_and_flag_integration.py tests/test_vint_e2e_acceptance.py tests/test_pcb_e2e_acceptance.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/critic_review.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_dtrp_audit_critic_integration.py tests/test_dtrp_critic_record_integration.py tests/test_pcb_audit_load_bearing_integration.py tests/test_pcb_classifier_integration.py tests/test_mrtr_audit_and_fallback_integration.py && ruff format --check tests/test_dtrp_audit_critic_integration.py tests/test_dtrp_critic_record_integration.py tests/test_pcb_audit_load_bearing_integration.py tests/test_pcb_classifier_integration.py tests/test_mrtr_audit_and_fallback_integration.py && mypy skills/dev-implementation/resources/scripts/critic_review.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_dtrp_audit_critic_integration.py tests/test_dtrp_critic_record_integration.py tests/test_pcb_audit_load_bearing_integration.py tests/test_pcb_classifier_integration.py tests/test_mrtr_audit_and_fallback_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/mrtr-task-02.xml tests/test_mrtr_audit_and_fallback_integration.py` | exit 0; results build/test-results/mrtr-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract — `critic_review.py` consolidated review parser & `evaluate_review_record`**:
  - Parse `review_results.md` / `principal_review.md` rounds ignoring fenced code blocks (`## Round (\d+)`, lines up to `Raw output:`, `- **Key**: Value` metadata, and numbered items under `### Red-Team Top-3 Risks`). Read working-tree `.devtool/epic/<epic_dir>/<name>` if `is_file()`, falling back to `git show HEAD:.devtool/epic/<epic_dir>/<name>`.
  - `evaluate_review_record(root: Path, epic_dir: str, merge_base: str) -> tuple[str, list[str], list[str]]`:
    1. If `not production_paths_changed(root, merge_base)`: return `f"not required — no production change in {merge_base[:12]}..HEAD"`, `[]`, `[]`.
    2. Inspect completed rounds (`Status == "completed"`) in `review_results.md`. If `>= 1` completed round exists and the latest completed round has `"Position"` in metadata:
       - Normalize `pos = meta["Position"].strip().lower()` (`"no-objection"` / `"no objection"` -> `"approve"`). Reject unknown `pos` outside `("approve", "concerns", "oppose")` as `f"invalid — position '{pos}' is not valid"`, `["review-missing"]`, `[]`.
       - Verify `round_sha = meta.get("SHA", "").strip()` resolves via `git rev-parse --verify --quiet f"{round_sha}^{commit}"`; if unresolved return `invalid — round SHA '<sha>' not found` + `["review-missing"]`. Compare `head_fp = critic_tree_fingerprint(root, "HEAD")`: the round is current when `critic_tree_fingerprint(root, resolved_sha) == head_fp`, OR when that round's findings table contains zero blocking (`Critical`/`Important`) rows (`AUTO_PASS_FINAL_MINOR_SWEEP`), `post_sweep_sha = meta.get("Post-Sweep-SHA", "").strip()` resolves via `git rev-parse --verify --quiet f"{post_sweep_sha}^{commit}"`, and `critic_tree_fingerprint(root, resolved_post_sweep_sha) == head_fp`. Otherwise return `f"stale — recorded for SHA {round_sha[:12]}"` + `["review-missing"]`.
       - Check family: add helper `excluded_review_families(root: Path, hld_text: str, *, include_programmer: bool = True) -> list[str]` in `critic_review.py` starting from `design_fams = design_families(root, hld_text)[1]` and (inside a `try / except Exception:` guard matching `design_families`) reading `models = persona_config.load_persona_config(root)["models"]`, `prog_binding = persona_config.resolve_persona("programmer", root)`, and `review_cfg = persona_config.resolve_review_config(root)` (`ResolvedReviewConfig` dataclass directly — never subscripted!), computing `prog_fam = persona_config.model_family_for(prog_binding.model_id, models)`, and returning `sorted(set(design_fams) | {prog_fam})` whenever `include_programmer` is `True`, `prog_fam` is not `None`, and at least one non-`ollama` `prov` in `review_cfg.provider_priority` maps via `persona_config.model_family_for(review_cfg.providers[prov].model_id, models)` to a known family outside `set(design_fams) | {prog_fam}`, else `list(design_fams)`. Read `family_raw = meta.get("Family", "").strip()`; if `not family_raw`, derive family from `meta.get("Model", "")` via `persona_config.model_family_for` (or `"unknown"`). `base_fam = family_raw.split(" ", 1)[0].strip().lower()`. `is_same = ("same-family" in family_raw.lower()) or (base_fam in ("", "unknown")) or (not excluded_fams) or (base_fam in excluded_fams)`.
       - Build `codes: list[str] = []` and `details: list[str] = []`: if `pos in ("concerns", "oppose")`, append `"review-concerns"` and `f"strongest objection: {meta.get('Strongest-Objection', 'none').strip() or 'none'}"`; if `is_same`, append `"same-family-review"`. Return `f"position={pos} provider={meta.get('CLI', 'unknown').strip()} family={family_raw or 'unknown'} (current)"`, `codes`, `details`.
    3. Else if `review_results.md` has completed rounds without `"Position"`, OR `(_epic_path(root, epic_dir) / CODE_RECORD).is_file()`: delegate to `evaluate_code_record(root, epic_dir, merge_base)` returning `line, ([code] if code else []), details`.
    4. Else: return `f"missing — required: {len(changed)} production paths changed"`, `["review-missing"]`, `[]`.
  - Update `render_gate5_block(root, epic_dir, base)` to open with `"**Red-Team Review**"` and summarize both the code review (`review_results.md`, or legacy `critic_review.json` fallback) and principal review (`principal_review.md` if latest completed round has `"Position"`, else `read_design_record`), followed by one `- <REVIEW_REASON_SENTENCES[code]>` line per emitted reason code and `"**Least-Confident Decisions**"`.
- **New contract — `audit_epic.py` (`SE-04`)**:
  - Add `--review-not-due` alongside `--critic-not-due` (`parser.add_argument("--critic-not-due", "--review-not-due", dest="critic_not_due", action="store_true")`).
  - Add `audit_red_team_review(root, epic_dir, base, *, due=True) -> tuple[list[str], list[str]]` catching `RuntimeError` as `[f"missing — the review state could not be read: {error}"]`, `["review-missing"]`. Keep `audit_critic` returning `(items, codes[0] if codes else None)`.
  - Render section `("Red-Team Review", review_items)` after `"Load-bearing paths"` and extend `reasons` with `review_codes`.

## Definition of Done

- [x] `audit_epic.py` derives `review-concerns`, `same-family-review`, and `review-missing` under `### Red-Team Review` directly from `review_results.md` without `critic_review.json` (V2) — exit 0, passed
- [x] Documentation-only branches and `--critic-not-due` / `--review-not-due` emit zero review-stance reason codes while stale `review_results.md` and corrupt `charter.json` fail closed to `review-missing` (V2) — exit 0, passed
- [x] Read-only fallback evaluates historical `critic_review.json` / `critic_design.json` records and `render_gate5_block` renders `**Red-Team Review**` + `**Least-Confident Decisions**` (V2) — exit 0, passed
- [x] Amended DTRP/PCB audit suites and untouched `test_audit_epic.py`, `test_dtrp_critic_core_unit.py`, `test_vint_*`, and `test_pcb_e2e_acceptance.py` suites pass cleanly (V2, V3) — exit 0, passed
- [x] Lint, format, and type checks pass across all Allowed files (V4) — exit 0, ruff + ruff format + mypy clean
- [x] Assigned scenarios pass with a fresh JUnit XML report at `build/test-results/mrtr-task-02.xml` (V5) — exit 0, 10 passed, XML generated

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [merged_red_team_review_consolidation.md](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/critic_review.py`, `skills/dev-implementation/resources/scripts/audit_epic.py`, and the four amended test files; delete `tests/test_mrtr_audit_and_fallback_integration.py`.
