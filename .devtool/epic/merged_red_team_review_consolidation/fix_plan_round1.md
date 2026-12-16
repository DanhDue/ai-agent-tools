# Cross-Model Review Round 1 Fix Plan

- **Epic**: `merged_red_team_review_consolidation`
- **Round**: `1`
- **Status**: `PLANNED`
- **Halt Criteria Touched**: `[]` (all 8 findings `#1..#8` verified `Valid` against live source, pre-existing test contracts, Epic B HLD/Spec, and `ADR 0002`)

---

## 1. Guardrails for Role 2.3 `review-fixer` (`apply-plan`)

1. **Existing-Test Lock (`audit_epic.py`)**: Add regression assertions **ONLY** inside Epic B's new test files (`tests/test_mrtr_docs_and_stage1_pointer_integration.py` and `tests/test_mrtr_prompts_and_symmetry_integration.py`). **NEVER** modify any pre-existing test file lacking `(amend)` authorization in Epic B's task contracts.
2. **Immutable Stage 2/3 Artefacts & BDD Traceability (`audit_epic.py` / `check_bdd_traceability.py`)**: **NEVER** edit `.devtool/epic/merged_red_team_review_consolidation/bdd_scenarios.md`, `merged_red_team_review_consolidation.md`, or any `task_*.md` file, and **NEVER** mint new `[MRTR-XX-NN]` bracketed scenario IDs in test docstrings or comments (`check_bdd_traceability.py` rejects unregistered tags).
3. **English SSOT (`CRITICAL_RULES.md` §11)**: **NEVER** open, grep, glob, or edit any `*.vi.md` file (including `docs/lifecycles.vi.md`).
4. **Commit Hygiene (`CRITICAL_RULES.md` §2 & §3)**: Make **one** atomic fix commit covering all 8 findings so `record-decision --require-epic-head` binds all 8 rows to that commit SHA, followed by **one** decision commit. Never append `Co-Authored-By:` or tool attribution trailers, and never run `git push`.

---

## 2. Surgical File-by-File Edits

### 2.1 Finding #1 (`Important`) — `skills/dev-lifecycle/references/governance-checklists.md` (`§1.1–§1.2`, `L9-L36`)

- **Root Cause**: `§1.1–§1.2` still prescribes `3-Round Scope-Narrowing Funnel (max_rounds = 3)`, `AUTO_FIX_ELIGIBLE (Rounds 1–2 ...)`, `Halt criteria (the five)`, and `AUTO_PASS_FINAL_SWEEP` at Round 3 with unresolved `Important` findings, contradicting `rules/CRITICAL_RULES.md` §6 (which links directly to `governance-checklists.md`) and `ADR 0002`.
- **Pinned Invariants Verified Across All Pre-Existing Tests (MUST Stay 100% Intact)**:
  - Keep `§1.1` tokens: `REVIEW_PROVIDERS_EXHAUSTED`, `max_headroom`, `argonWeekly`, `gemini5h`, `claude5h`, `bucket_exhausted` (`tests/test_rpe_lifecycle_and_docs.py`).
  - Keep `§1.2` tokens: `Gate 4 in full`, `--mark-gate4-complete`, `--rebind-if-code-unchanged` (`tests/test_gfhs_end_to_end_acceptance.py`); `` `host_busy` ``, `run the gate again`, `evaluated nothing`, `` `review-fixer` `` (`tests/test_ghc_docs_and_rules.py`); `returning `plan_markdown` (Orchestrator writes and commits `fix_plan_round<N>.md`)` and valid `run_external_review.py triage --kind principal --epic-dir <epic_dir>` flags (`tests/test_fpg_governance_text.py`); forbidden intermediate phrase `After every fix, a fresh gate4-verifier reruns Gate 4 in full` must remain absent.
  - Do **NOT** touch `§1.3`–`§9` (`§6` contains no stale 3-round prose; `§8` and `§5.2` heading anchors `#8-authoring-standards-from-the-dev-lifecycle-skill` and `#52-tiered-test-execution-protocol-when-running-tests` and `## 9. Token Economy Tools` as the final `##` section ending with `Never poll...` are pinned by `tests/test_lte_docs_and_rules.py`, `scripts/test_lifecycle_document_contract.py`, and `tests/test_trc_reviewer_briefs_and_governance.py`).
  - Remove all occurrences of `max_rounds = 3` and the literal token `AUTO_PASS_FINAL_SWEEP` (keep `AUTO_PASS_FINAL_MINOR_SWEEP`).
- **Exact Edits (`L9-L36`)**:
  1. Rename `### 1.1` heading to `### 1.1 Cross-Family `(provider, profile)` Candidate Exhaustion & 2-Round Merged Red-Team Funnel`.
  2. In `§1.1` bullet 1 & bullet 2 (`L10-L14`), note that `--auto-quota` partitions cross-family `(provider, profile)` candidates ahead of author `design_families` (and `programmer` family in Stage 3/4 when distinct cross-family providers exist), fails closed with `exit 3` (`EXIT_CANDIDATES_EXHAUSTED`) on `load_bearing_paths` epics (`charter.json` Stage 2 `R10` or Stage 3/4 `git diff`) when cross-family candidates are exhausted, and allows non-load-bearing same-family fallback only with an explicit `stderr` warning plus `- **Family**: <family> (same-family fallback)` and `- **Skipped**:` metadata (preserving `max_headroom`, `argonWeekly`, `gemini5h`, `claude5h`, `bucket_exhausted`, and `REVIEW_PROVIDERS_EXHAUSTED` verbatim).
  3. Replace the `3-Round Scope-Narrowing Funnel (max_rounds = 3)` block (`L15-L18`) with:
     - **2-Round Merged Red-Team Funnel (`max_rounds = 2` under ADR 0002)**:
       - `Round 1`: Full-scope two-phase Merged Red-Team audit (**Phase A — Red-Team / Adversarial Critique** emitting `Position: approve | concerns | oppose`, `Strongest-Objection`, and `Top-3-Risks`, followed by **Phase B — Contract, Dynamic Probing & Traceability Audit**).
       - `Round 2`: Delta confirmation (`Verify-Then-Close` over `prev_sha..curr_sha`, no new `Minor` findings on untouched files) + **Rule 4 (Shared-State & Sibling-Reader/Writer Symmetry Rule)** inspecting sibling readers, writers, and callers across the repository whenever a Round 1 fix modifies shared state, formats, ledgers, locks, environment variables, schemas, or ports (no unforced Round 3).
  4. In `§1.2`:
     - In `AUTO_PASS_CLEAN` / `AUTO_PASS_FINAL_MINOR_SWEEP` (`L23`), note that `record-decision` upserts `- **Post-Sweep-SHA**:` on minor sweeps so `audit_epic.py` keeps the review record current (keeping `--rebind-if-code-unchanged`, `audit_epic.py --require-proof`, `Gate 4 in full`, `--mark-gate4-complete`, and `d3nexus prove-tests` intact).
     - Update `AUTO_FIX_ELIGIBLE` (`L24-L28`) from `Rounds 1–2` to `Round 1 with Critical/Important findings and no Fix Loop` advancing to `Round 2` (max 2 rounds); list all seven halt triggers in the Stage 2 `/principal-review` bullet (`CRITICAL_CONFLICT`, `Debatable`/`Not shown`, `CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)`, `CIRCUIT_BREAKER_HALT (FIX_LOOP)`, `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)`, `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)`, or armed Full Auto `CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)`); update Stage 3 High-risk `fix-planner` (`L28`) from `against the five halt criteria` to `against the seven halt criteria`.
     - Replace `Halt criteria (the five)` (`L32`) with:
       `- **Halt criteria (the seven)**: `CRITICAL_CONFLICT` (the solution contradicts the approved HLD or `Decisions Already Made`); `Debatable` / `Not shown` (the finding cannot be verified against live source); `SHARED_CONTRACT_CONFLICT` (touches `shared-contracts/`); `FIX_LOOP` (a location fixed in round N−1 fails again with `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]`); `MAX_ROUNDS_CRITICAL_REMAINING` (a `Critical` finding survives Round 2); `MAX_ROUNDS_BLOCKERS_REMAINING` (an `Important` blocker survives Round 2 with `0 Critical`); `REVIEW_OPPOSE_CRITICAL` (under armed `d3nexus:full-auto-on`, `Position: oppose` accompanies `>= 1` `Critical` finding). A `fix-planner` plan touching any of them is `ESCALATE`.`
     - Replace the `Circuit Breakers` sub-bullets (`L33-L35`) so they cover:
       - `CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)` (unchanged).
       - `CIRCUIT_BREAKER_HALT (FIX_LOOP)` (`[INCOMPLETE_FIX]` / `[NEW_REGRESSION]` on a previously `fixed in <sha>` file).
       - `CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)`: under armed `d3nexus:full-auto-on`, immediate Hard-Halt Safety Floor disarm and stop when `Position: oppose` accompanies `>= 1` `Critical` finding (`- **Oppose-Hard-Halt**: yes`); `oppose` or `concerns` with `0` `Critical` logs `REVIEW_OPPOSE_NON_CRITICAL` / `REVIEW_CONCERNS_RECORDED` and continues (surfaced at Gate 2 / Gate 5 via `review-concerns`).
       - `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)` & `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)`: halt immediately when any `Critical` or `Important` blocker remains open at Round 2 (`round >= max_rounds`, never auto-passing unresolved `Important` blockers). Under armed `d3nexus:full-auto-on`, Round 2 `MAX_ROUNDS_CRITICAL_REMAINING` or `MAX_ROUNDS_BLOCKERS_REMAINING` may consume the single `+1` post-cap Arbiter Convergence Pass (`Round 3` with `--force`), hard-halting with `PIVOT_EXHAUSTED_FIX_LOOP` if any `Critical` or `Important` blocker survives Round 3; `0 Critical` and `0 Important` at Round 2 converges via `AUTO_PASS_CLEAN` or `AUTO_PASS_FINAL_MINOR_SWEEP` without opening Round 3.

### 2.2 Findings #2, #3, #4 (`Minor`) — `skills/dev-implementation/resources/scripts/run_external_review.py`

1. **Finding #2 — Strip trailing dash/semicolon explanation clauses on explicit `Position:` lines (`L817-L819`, `L2425-L2436`)**:
   - Near `_TRAILING_PUNCT_RE` (`L817-L818`), define:
     `_TRAILING_POSITION_CLAUSE_RE = re.compile(r"(?:\s*(?:;|[—–])\s*|\s+-\s+).*$")`
     *(Note: ASCII `-` requires surrounding whitespace `\s+-\s+` so `no-objection` stays intact, while `;`, em-dash `—`, and en-dash `–` strip from their first occurrence to end-of-line.)*
   - Inside `_normalize_position_token` (`L2425-L2436`), inside the `while True:` normalization loop, add:
     `token = _TRAILING_POSITION_CLAUSE_RE.sub("", token).strip()`
     so inputs like `Position: concerns — see below`, `Position: concerns – reason`, `Position: concerns - reason`, `Position: no-objection; minor nits`, and ``Position: `oppose` — critical race`` normalize to `concerns`, `approve`, and `oppose`, while invalid tokens like `Position: maybe — reason` still return `None` (`unparseable_verdict`).
2. **Finding #3 — Fall back `Strongest-Objection` when `Position: approve` is upgraded to `concerns` due to blocking findings (`L2523-L2549`)**:
   - At `L2523-L2525`, track whether `approve` was upgraded:
     ```python
     upgraded_from_approve = False
     if position == "approve" and any(sev in BLOCKING for sev, _, _ in findings):
         position = "concerns"
         upgraded_from_approve = True
     ```
   - In the `if explicit_objections:` branch (`L2529-L2542`), when `upgraded_from_approve` is `True` and `cleaned_obj.lower() in ("", "none", "n/a", "-", "—")` and `ordered_findings` is non-empty, set:
     ```python
     _sev, loc, prob = ordered_findings[0]
     strongest_objection = re.sub(r"\s+", " ", f"{loc} — {prob}").strip()
     ```
     instead of keeping `"none"` (preserving non-placeholder explicit objections when provided).
3. **Finding #4 — Update top module docstring (`L4-L23`)**:
   - Keep line 2 (`__doc__.splitlines()[0]`) unchanged (`argparse.ArgumentParser` description).
   - Update `Usage:` and exit-code paragraphs (`L5-L23`) to list active `run` (`--kind principal|code|epic`, `--auto-quota`), `check`, `triage`, `record-decision`, and `review-report --epic-dir <epic_dir> --base <base_ref>` (`critic-report` alias), note `exit 3` (`EXIT_CANDIDATES_EXHAUSTED`) when `--auto-quota` candidates are exhausted, and explicitly mark `run --kind critic`, `critic-eligibility`, and `critic-decision` as retired under `ADR 0002` (exiting `2` with migration guidance without calling providers).

### 2.3 Finding #5 (`Minor`) — `scripts/resume_context.py` (`L131-L141`, `L2084-L2144`)

- **Verification**: Repo-wide grep across `tests/`, `scripts/`, and `skills/` confirmed zero callers or test imports of `_design_pass_refusal`, `_overrule_covers`, or `_load_critic_review` anywhere in the codebase (`validate_full_auto_gate_approval` at `L2280-L2284` calls only `_load_bearing_stamp_refusal`).
- **Edit**: Remove dead `_design_pass_refusal` (`L2095-L2144`) along with its two orphaned private helpers `_overrule_covers` (`L2084-L2093`) and `_load_critic_review` (`L131-L141`). Keep `_load_bearing_stamp_refusal` and `validate_full_auto_gate_approval` untouched.

### 2.4 Finding #6 (`Minor`) — `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`L1160`)

- **Verification**: Repo-wide grep confirmed `self._critic_unanswered_tree` at `L1160` has zero reads or writes anywhere in `lifecycle_runner.py`, `scripts/`, `skills/`, or `tests/`.
- **Edit**: Delete `self._critic_unanswered_tree: str | None = None` at `L1160` inside `LifecycleRunner.__init__`.

### 2.5 Finding #7 (`Minor`) — `docs/lifecycles.en.md` (`L148-L158` and internal `dev-lifecycle` round-cap consistency)

- **Verification**: Checked against `scripts/test_lifecycle_document_contract.py`, `scripts/test_verifiable_handoff_text.py`, `tests/test_g4t_end_to_end_acceptance.py`, `tests/test_token_throttling_acceptance.py`, `tests/test_tto_docs_and_slimming.py`, and `scripts/verify.sh`. No test runs `--require-bilingual` on `docs/lifecycles.en.md`. Do **NOT** touch `docs/lifecycles.vi.md` (`CRITICAL_RULES.md` §11).
- **Pinned Strings & Edges to Preserve Verbatim**:
  - All Mermaid blocks and edges (`PRC -->`, `PR -->`, `| PKG`, `PKG --> HC`, `EXEC --> PRG`, `PRG -->|"yes"| RC`, `XR -->|"converged"| G4`, `G4 -->|"yes"| REVIEW`, `Triển khai (tự động)`, `Dừng lại`).
  - Prose tokens: `principal-review`, `cross-model-review`, `Cross-model review`, `Gate 4`, `Review Choice`, `Gate 5`, `Interrupted`, `Every PASS presents **Review Choice**`, `returns to a full Gate 4 run`, `Pre-Review Gate`, `gemini-4-hydrogen-xhigh`.
- **Exact Edits**:
  1. Rewrite items `3` and `4` (`L148-L158`) to:
     - `3. **2-Round Merged Red-Team Convergence Funnel & 4 Anti-Fix-Loop Prompt Strategies**:`
       - `Round 1 (full)`: Two-phase Merged Red-Team full-scope audit (**Phase A — Red-Team / Adversarial Critique** emitting `Position: approve | concerns | oppose`, `Strongest-Objection`, and `Top-3-Risks`, followed by **Phase B — Contract, Dynamic Probing & Traceability Audit**) with **Strategy 1 (Exhaustive Per-File Pass)**.
       - `Round 2 (delta, cap = 2)`: Enforces **Strategy 2 (Universal Anti-Ping-Pong Guardrail)**, **Strategy 3 (Previously Fixed Locations Registry — Verify-Then-Close)**, and **Strategy 4 (Diff-Hunk Isolation + Rule 4 Shared-State & Sibling-Reader/Writer Symmetry Rule)** inspecting sibling readers, writers, and callers across the repository whenever a Round 1 fix modifies shared state, formats, ledgers, locks, environment variables, schemas, or ports.
     - `4. **7 Halt Criteria & 3-Level Test Scope Pyramid**:`
       - List all 7 halt criteria (`CRITICAL_CONFLICT`, `Debatable` / `Not shown`, `SHARED_CONTRACT_CONFLICT`, `FIX_LOOP`, `MAX_ROUNDS_CRITICAL_REMAINING` after Round 2, `MAX_ROUNDS_BLOCKERS_REMAINING` when any `Important` blocker survives Round 2 with `0 Critical`, and armed Full Auto `REVIEW_OPPOSE_CRITICAL` when `Position: oppose` accompanies `>= 1` `Critical` finding), removing the literal `AUTO_PASS_FINAL_SWEEP` text while keeping the `3-Level Test Scope Pyramid` bullet intact.
  2. Synchronize the round-count mentions in the same `dev-lifecycle` section (`L53`, `L103`, `L145`, `L169`, `L181-L183`) from `3 rounds` / `Max 3 Rounds` / `max 3 rounds` to `2 rounds` / `Max 2 Rounds` / `max 2 rounds` (and add `MAX_ROUNDS_BLOCKERS_REMAINING`, `REVIEW_OPPOSE_CRITICAL` to Role 1.0's escalation cell at `L169`) so the document has zero internal contradiction.

### 2.6 Finding #8 (`Minor`) — `skills/check-tasks/resources/scripts/check_tasks.py` (`L3701, L3885`)

- **Verification**: Repo-wide grep across `tests/test_ltsp_*`, `tests/test_lifecycle_telemetry_and_stage_progress.py`, `tests/test_cehm_*`, `tests/test_rsdh_*`, and `tests/test_check_tasks_*` confirmed every test asserting `Round 1/3` passes explicit `max_rounds=3` in `review_state`, and `lifecycle_progress_pct` does not divide by `summary["max_rounds"]`.
- **Edit**:
  - `L3701`: change `"max_rounds": 3,` -> `"max_rounds": 2,`
  - `L3885`: change `summary["max_rounds"] = _safe_int_val(rs.get("max_rounds"), 3) or 3` -> `summary["max_rounds"] = _safe_int_val(rs.get("max_rounds"), 2) or 2`
  - Leave `L3802` (historical 3-round sweep detection) and all weighted progress bands untouched.

---

## 3. Regression Test Additions (Strictly Inside Epic B's New Test Suites)

1. **`tests/test_mrtr_docs_and_stage1_pointer_integration.py`**:
   - Add `"skills/dev-lifecycle/references/governance-checklists.md"` and `"docs/lifecycles.en.md"` to `UPDATED_NON_TOC_DOCS` (note: keep `UPDATED_NON_TOC_DOCS[:-1]` slice logic in `test_mrtr_ec_06` mindful of `CHANGELOG.md` — either place the new entries **before** `"CHANGELOG.md"` so `CHANGELOG.md` remains `UPDATED_NON_TOC_DOCS[-1]`, or exclude `CHANGELOG.md` by name!).
   - Inside `test_mrtr_ec_06_core_rule_and_skill_caps_halt_codes_and_cli_subparsers` (no new `[MRTR-XX-NN]` tags!), assert:
     - `skills/dev-lifecycle/references/governance-checklists.md` contains `"max_rounds = 2"`, `"Shared-State"`, `"MAX_ROUNDS_CRITICAL_REMAINING"`, `"MAX_ROUNDS_BLOCKERS_REMAINING"`, `"REVIEW_OPPOSE_CRITICAL"`, `"PIVOT_EXHAUSTED_FIX_LOOP"`, and does **not** contain `"max_rounds = 3"` or `"AUTO_PASS_FINAL_SWEEP"`.
     - `docs/lifecycles.en.md` contains `"Shared-State"`, `"MAX_ROUNDS_BLOCKERS_REMAINING"`, `"REVIEW_OPPOSE_CRITICAL"`, and does **not** contain `"AUTO_PASS_FINAL_SWEEP"`.
2. **`tests/test_mrtr_prompts_and_symmetry_integration.py`**:
   - Inside `test_mrtr_ec_03_parse_merged_verdict_defaults_tolerances_and_invalid_rejection` (no new `[MRTR-XX-NN]` tags!), add assertions for:
     - Trailing explanation clauses on explicit `Position:` lines: `"Position: concerns — see findings below\nVerdict: CHANGES REQUIRED\n"` -> `"concerns"`; `"Position: concerns – en-dash detail\nVerdict: PASS\n"` -> `"concerns"`; `"Position: concerns - spaced hyphen detail\nVerdict: PASS\n"` -> `"concerns"`; `"Position: no-objection; editorial nits\nVerdict: PASS\n"` -> `"approve"`; `"Position: `oppose` — critical flaw\nVerdict: CHANGES REQUIRED\n"` -> `"oppose"`; and `"Position: maybe — unsure\nVerdict: PASS\n"` still classified as `unparseable_verdict`.
     - Upgraded `approve` objection fallback: `"Position: approve\nStrongest-Objection: none\nVerdict: CHANGES REQUIRED\n"` with findings `[("Important", "src/lock.py:9", "unbounded wait"), ("Critical", "src/lock.py:4", "deadlock under nested calls")]` upgrades `position` to `"concerns"` and sets `strongest_objection` to `"src/lock.py:4 — deadlock under nested calls"`.
     - Module docstring check: `assert rer.__doc__ is not None and "review-report" in rer.__doc__ and "ADR 0002" in rer.__doc__`.

---

## 4. Tier 1 Verification, Commit & `record-decision` Execution Sequence

### Step 1 — Run Tier 1 Scoped Tests & Static/Doc Gates

```bash
python3 -m pytest -q --tb=short --maxfail=3 \
  tests/test_mrtr_docs_and_stage1_pointer_integration.py \
  tests/test_mrtr_prompts_and_symmetry_integration.py \
  tests/test_mrtr_full_auto_oppose_and_stamp_integration.py \
  tests/test_mrtr_cross_family_routing_integration.py

env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 \
  tests/test_lte_docs_and_rules.py \
  tests/test_gfhs_end_to_end_acceptance.py \
  tests/test_fpg_governance_text.py \
  tests/test_tto_docs_and_slimming.py \
  tests/test_fam_skill_contracts.py \
  tests/test_ghc_docs_and_rules.py \
  tests/test_rpe_lifecycle_and_docs.py \
  tests/test_trc_reviewer_briefs_and_governance.py \
  scripts/test_lifecycle_document_contract.py \
  scripts/test_verifiable_handoff_text.py \
  tests/test_g4t_end_to_end_acceptance.py

python3 -m pytest -q --tb=short --maxfail=3 \
  scripts/test_resume_context.py \
  skills/dev-implementation/resources/scripts/test_run_external_review.py \
  tests/test_lifecycle_runner.py \
  tests/test_ltsp_harvester_pipeline.py

ruff check \
  skills/dev-implementation/resources/scripts/run_external_review.py \
  scripts/resume_context.py \
  skills/dev-lifecycle/resources/scripts/lifecycle_runner.py \
  skills/check-tasks/resources/scripts/check_tasks.py \
  tests/test_mrtr_docs_and_stage1_pointer_integration.py \
  tests/test_mrtr_prompts_and_symmetry_integration.py

ruff format --check \
  tests/test_mrtr_docs_and_stage1_pointer_integration.py \
  tests/test_mrtr_prompts_and_symmetry_integration.py

mypy \
  skills/dev-implementation/resources/scripts/run_external_review.py \
  scripts/resume_context.py \
  skills/dev-lifecycle/resources/scripts/lifecycle_runner.py \
  skills/check-tasks/resources/scripts/check_tasks.py \
  tests/test_mrtr_docs_and_stage1_pointer_integration.py \
  tests/test_mrtr_prompts_and_symmetry_integration.py \
  --ignore-missing-imports --follow-imports=silent

python3 skills/doc_quality_check/resources/scripts/check_document.py \
  skills/dev-lifecycle/references/governance-checklists.md \
  docs/lifecycles.en.md

bash scripts/verify.sh --static-only --quiet
```

### Step 2 — Commit Atomic Code & Doc Fixes

```bash
git add \
  skills/dev-lifecycle/references/governance-checklists.md \
  skills/dev-implementation/resources/scripts/run_external_review.py \
  scripts/resume_context.py \
  skills/dev-lifecycle/resources/scripts/lifecycle_runner.py \
  docs/lifecycles.en.md \
  skills/check-tasks/resources/scripts/check_tasks.py \
  tests/test_mrtr_docs_and_stage1_pointer_integration.py \
  tests/test_mrtr_prompts_and_symmetry_integration.py

git commit \
  -m "[MERGED_RED_TEAM_REVIEW_CONSOLIDATION] Fix Cross-Model Review Round 1 findings" \
  -m "- sync governance-checklists.md and docs/lifecycles.en.md to 2-round Merged Red-Team funnel and 7 halt criteria
- strip trailing Position explanation clauses, fall back upgraded approve Strongest-Objection, and refresh run_external_review.py docstring
- remove dead _design_pass_refusal and _critic_unanswered_tree and update check_tasks.py max_rounds fallback to 2"
```

### Step 3 — Record Decisions for All 8 Findings & Commit

```bash
python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir merged_red_team_review_consolidation --round 1 --finding 1 --decision "fixed in HEAD" --require-epic-head
python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir merged_red_team_review_consolidation --round 1 --finding 2 --decision "fixed in HEAD" --require-epic-head
python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir merged_red_team_review_consolidation --round 1 --finding 3 --decision "fixed in HEAD" --require-epic-head
python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir merged_red_team_review_consolidation --round 1 --finding 4 --decision "fixed in HEAD" --require-epic-head
python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir merged_red_team_review_consolidation --round 1 --finding 5 --decision "fixed in HEAD" --require-epic-head
python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir merged_red_team_review_consolidation --round 1 --finding 6 --decision "fixed in HEAD" --require-epic-head
python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir merged_red_team_review_consolidation --round 1 --finding 7 --decision "fixed in HEAD" --require-epic-head
python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir merged_red_team_review_consolidation --round 1 --finding 8 --decision "fixed in HEAD" --require-epic-head

python3 skills/dev-implementation/resources/scripts/run_external_review.py check --epic-dir merged_red_team_review_consolidation

git add .devtool/epic/merged_red_team_review_consolidation/review_results.md
git commit -m "[MERGED_RED_TEAM_REVIEW_CONSOLIDATION] Record review decisions for round 1"
```
