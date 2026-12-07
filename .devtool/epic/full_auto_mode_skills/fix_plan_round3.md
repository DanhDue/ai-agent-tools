# Fix Plan — Cross-Model Review Round 3 (Final Sweep)

## Summary of Findings & Triage Ruling

- **Epic**: `full_auto_mode_skills` (`full-auto-mode-skills`)
- **Candidate SHA**: `3263397717bd9efb76ce5d293c67495b0f85345f` (Round 3 converged with `Action: AUTO_PASS_FINAL_SWEEP`: `0 Critical`, `1 Important`, `5 Minor`, zero Fix Loops, no Round 4 required)
- **Halt Criteria Triggered**: None (`[]`)
- **Actions**: Fix all 6 Round 3 findings (`#1` `Important`, `#2`–`#6` `Minor`) cleanly inside existing Task 01, Task 02, and Task 04 `Allowed files`, then record `fixed in <short_fix_sha>` across Round 3 rows `1..6` in `.devtool/epic/full_auto_mode_skills/review_results.md`.

---

## Surgical Edits

### 1. `rules/CRITICAL_RULES.md`, `skills/full-auto-off/SKILL.md`, and `tests/test_fam_skill_contracts.py` (Findings `#1` `Important` & `#6` `Minor`)

1. **Finding `#1` (`Important`) — Restore 100% of `main` across Rules `5.1`–`5.3` and the Section `6` `AUTO MODE` bullet while fitting within `8192` bytes**:
   - **Baseline size verification**: `git show main:rules/CRITICAL_RULES.md` is `8192` UTF-8 bytes (`979` words, `0` spare bytes on `main`; the `8064`-byte figure was the Task 02 trimmed snapshot). Keeping `L1–L45` (including **all** of `## 5.` items `1`, `2`, and `3` byte-for-byte identical to `main`), `L49`, `L51` (the **entire** `Stage 3 /cross-model-review AUTO MODE` bullet byte-for-byte identical to `main`), and `L53–L86` (Rules `7`–`11` byte-for-byte identical to `main`) restores every baseline phrase (`"present provider priority:"`, `"pausing only on"`, `", no Review Choice prompt;"`, `"unified Gate 5 + Finish menu (never double-prompt)"`, `"(Gate 2 \`Triển khai (tự động)\` or runner; zero pause between rounds)"`, `"or the same check failing twice"`, and `"stop for Role 1.0."`).
   - Drop the duplicate parenthetical from Rule `5.1` (`L38`) so `## 5.` matches `main` 100% verbatim, and apply the narrow armed exception across only 4 lines in `## 6.` (`L46`, `L48`, `L50`, `L52`):
     - `L46`: `External reviews use \`/d3nexus:dev-config limits\` (default 3) and Auto-Triage ([ref](../skills/dev-lifecycle/references/governance-checklists.md)).`
     - `L48`: `- **\`AUTO_PASS_CLEAN\` / \`AUTO_PASS_FINAL_MINOR_SWEEP\`**: verify vs source + Spec/HLD, fix valid \`Minor\` once.`
     - `L50`: `  - **Stage 2 \`/principal-review\` (BOTH Interactive Mode and Autonomous Mode)**: run \`run_external_review.py triage --kind principal --epic-dir <epic_dir>\`, verify vs source + Spec/HLD; if blockers are \`Valid\` (no halt), Role 2.1 revises, runs \`check_epic_readiness.py <epic_dir>\`, starts Round \`N+1\`.`
     - `L52`: `- **Halt criteria (\`CIRCUIT_BREAKER_HALT\`)**: \`CRITICAL_CONFLICT\`, \`Debatable\`/\`Not shown\`, \`SHARED_CONTRACT_CONFLICT\`, \`FIX_LOOP\`, \`MAX_ROUNDS_CRITICAL_REMAINING\`. Armed \`d3nexus:full-auto-on\`: Role 2.1 rules on Gates 1-2/halts (\`log-decision\`).`
   - **Exact computed size**: **`8189` UTF-8 bytes** (`<= 8192` cap, `3` bytes spare) and **`980` words** (`<= 1000` cap), with `git diff main -- rules/CRITICAL_RULES.md` touching **only** `L46`, `L48`, `L50`, and `L52`.

2. **Finding `#6` (`Minor`) — Clarify mid-run `FULL_AUTO_DISARMED` runner halt and include `render-report` directly in `skills/full-auto-off/SKILL.md` (`194` words `<= 250`-word cap)**:
   - Keep YAML frontmatter (`name` + `description`) 100% unchanged.
   - Update `## Overview`, `## Disarm & Audit Commands`, and `## Immediate Effects` in `skills/full-auto-off/SKILL.md` to:
     - Run `d3nexus full-auto off --reason "<user reason or manual disarm>"`, `d3nexus full-auto status --json`, and `d3nexus full-auto render-report` together as part of the disarm workflow (noting `--epics <epic_slug>` and `--include-partial-recovery` options rather than making `render-report` optional).
     - State explicitly in `## Immediate Effects` that any in-flight armed `lifecycle_runner.py` run halts cleanly at its next boundary (`FULL_AUTO_DISARMED`) without further arbitration, ledger writes, or fixes, while interactive `d3nexus:dev-lifecycle`, `d3nexus:principal-review`, `d3nexus:cross-model-review`, and subsequent `lifecycle_runner.py` runs use baseline pauses and `ESCALATE` halts.
   - **Exact computed size**: **`194` words** (`<= 250` cap in `FULL_AUTO_OFF_WORD_CAP`).

3. **Update contract assertions in `tests/test_fam_skill_contracts.py`**:
   - In step 3 (`full-auto-off/SKILL.md` check, `L165-L171`), also assert `"d3nexus full-auto render-report"` and `"FULL_AUTO_DISARMED"` appear in `off_text`.
   - In step 4 (`CRITICAL_RULES.md` check, `L191-L198`), replace the duplicate `d3nexus:full-auto-on in rule_5` assertion with explicit baseline-preservation assertions on `rule_5` (`"present provider priority:"`, `"pausing only on"`, `", no Review Choice prompt;"`, `"unified Gate 5 + Finish menu (never double-prompt)"`) and `rule_6` (`"(Gate 2 `Triển khai (tự động)` or runner; zero pause between rounds)"`, `"or the same check failing twice"`, `"stop for Role 1.0."`), plus `assert "d3nexus:full-auto-on" in rule_6 and "Role 2.1" in rule_6 and "log-decision" in rule_6`.

---

### 2. `scripts/full_auto_mode.py` + `tests/test_fam_state_and_ledger.py` (Findings `#2` & `#5` — `Minor`)

1. **Finding `#2` (`Minor`) — Strip `:line (note)` parentheticals, comma-separated line lists (`:142-150, 160`), and bare `lines N-M` suffixes in `_strip_trailing_line_spans` and `_split_location_and_anchor`**:
   - In `scripts/full_auto_mode.py` (`L43-L50`), define:
     - `_LINE_SPAN_LIST = r"L?\d+(?:\s*[-–:]\s*L?\d+)*(?:\s*,\s*L?\d+(?:\s*[-–:]\s*L?\d+)*)*"`
     - `_LINE_ANCHOR_RE = re.compile(rf"^L\d+(?:\s*[-–:]\s*L?\d+)*(?:\s*,\s*L?\d+(?:\s*[-–:]\s*L?\d+)*)*$", re.IGNORECASE)`
     - `_TRAILING_PAREN_OR_BARE_LINES_RE = re.compile(rf"(?:\s*\(\s*(?:lines?\s+{_LINE_SPAN_LIST}|L\d+(?:\s*[-–:]\s*L?\d+)*(?:\s*,\s*L?\d+(?:\s*[-–:]\s*L?\d+)*)*)\s*\)|(?:(?:\s*,\s*|\s+)lines?\s+{_LINE_SPAN_LIST}))\s*$", re.IGNORECASE)`
     - `_TRAILING_COLON_SPAN_WITH_PAREN_RE = re.compile(rf":(?P<span>{_LINE_SPAN_LIST})`?\s*\(\s*(?P<note>[^()]+?)\s*\)\s*$", re.IGNORECASE)`
     - `_TRAILING_SYMBOL_PAREN_RE = re.compile(r"\s+\(\s*`?(?P<sym>[A-Za-z_][\w.]*)`?\s*\)\s*$")`
     - `_TRAILING_SPAN_RE = re.compile(rf":{_LINE_SPAN_LIST}\s*$", re.IGNORECASE)`
     - `_EMBEDDED_IDENT_RE = re.compile(r"^[A-Za-z_][\w.]*$")`
   - In `_strip_trailing_line_spans(raw_segment: str) -> str` (`L660-L666`), loop until convergence stripping outer backticks/quotes, `_TRAILING_PAREN_OR_BARE_LINES_RE`, `_TRAILING_COLON_SPAN_WITH_PAREN_RE`, and `_TRAILING_SPAN_RE` so direct calls on `src/a.py:142 (reduce_queue)`, `src/a.py:142-150, 160`, and `src/a.py lines 10-20` all return `"src/a.py"` (while preserving non-whitespace-preceded route directories like `app/(marketing)/page.tsx:42` -> `"app/(marketing)/page.tsx"`).
   - In `_split_location_and_anchor(reported_location: str)` (`L669-L687`):
     - When `"#" in loc`: strip `_TRAILING_PAREN_OR_BARE_LINES_RE` on `anchor` before `_LINE_ANCHOR_RE.fullmatch(anchor_clean)`.
     - When `"#" not in loc`: after stripping `_TRAILING_PAREN_OR_BARE_LINES_RE` on `path_part`, check `_TRAILING_COLON_SPAN_WITH_PAREN_RE` (extracting `embedded_symbol = cand` when `_EMBEDDED_IDENT_RE.fullmatch(cand)` and `not _LINE_ANCHOR_RE.fullmatch(cand)`, and slicing `path_part` to `m.start()`), else check `_TRAILING_SYMBOL_PAREN_RE` (extracting `embedded_symbol` when `not _LINE_ANCHOR_RE.fullmatch(cand)` and slicing `path_part` to `m.start()`), before passing `path_part` to `_strip_trailing_line_spans`.
     - Result: `compute_pivot_key("src/a.py:142 (reduce_queue)")` and `compute_pivot_key("src/a.py:168 (reduce_queue)", symbol="reduce_queue")` both resolve to `"src/a.py::reduce_queue"` with zero filesystem reads and 100% parity across all 17 existing parametrized cases.

2. **Finding `#5` (`Minor`) — Require `raw.get("armed") is True` in `complete_epic` (`scripts/full_auto_mode.py:1122-1131`)**:
   - Inside `with _full_auto_lock(primary_root):` in `complete_epic`, immediately after validating `if not targets:` and `if norm_slug not in set(targets):`, enforce:
     ```python
     if raw.get("armed") is not True:
         raise ValueError(
             "Full Auto Mode is not armed; cannot complete epic "
             f"(disarmed_reason={raw.get('disarmed_reason')!r})"
         )
     ```
   - Note: Checking `raw.get("armed") is not True` (rather than wall-clock `expires_at`) refuses post-disarm `complete-epic` calls after `TTL_EXPIRED`, `manual_off`, or Hard-Halt disarms (preventing `disarmed_reason` from being overwritten with `"gate5_reached"`), keeps existing `ValueError` messages for empty `target_epics` and `not-in-targets`, and preserves `_seed_partial_queue_repo(..., expired=True)` in `tests/test_fam_runner_arbiter.py:291`.

3. **Add regression coverage in `tests/test_fam_state_and_ledger.py`** (no unregistered `[FAM-XX-NN]` tags):
   - Extend `test_fam_ec_01_compute_pivot_key_purely_structural_zero_fs_reads` with `src/a.py:142 (reduce_queue)` (with and without explicit `symbol`), `` `src/a.py:142` (`reduce_queue`) ``, `src/a.py:142 (armed branch)`, `src/a.py:142-150, 160`, `src/a.py:L142-L150, L160-L170`, `src/a.py lines 10-20`, `` `src/a.py` lines 10-20, 35 ``, and `app/(marketing)/page.tsx:42`.
   - Add `test_complete_epic_refuses_when_disarmed_preserving_halt_reason` verifying that after `enforce_ttl_or_halt` (`disarmed_reason == "TTL_EXPIRED"`) or `disarm_full_auto(reason="TIER1_CRITICAL_CONFLICT")`, both `fam.complete_epic(repo, "album-playback")` (`ValueError`) and `d3nexus full-auto complete-epic --epic album-playback` (exit `2`) fail closed without modifying `completed_epics` or overwriting `disarmed_reason`.

---

### 3. `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` + `tests/test_fam_runner_arbiter.py` (Findings `#3` & `#4` — `Minor`)

1. **Finding `#3` (`Minor`) — Gate stage-suffixed fix-plan filenames/commit titles and armed triage status/section parsing strictly on armed mode**:
   - Update `_fix_plan_artifact_for_stage(stage_name: str, round_num: int, *, armed: bool = False) -> tuple[str, str]` (`L4600-L4619`):
     - When `not armed`: always return `(f"fix_plan_round{round_num}.md", f"Cross-Model Review round {round_num}")` (100% identical to `v1.42.0` baseline and compatible with `tasks_server.py:1461`).
     - When `armed`: return stage-scoped `fix_plan_round{round_num}_principal.md` / `fix_plan_round{round_num}_gate4.md` / `fix_plan_round{round_num}.md` and matching stage commit labels.
   - Update callers of `_fix_plan_artifact_for_stage`:
     - In `_has_pending_arbiter_extra_round` (`L1259`): pass `armed=True` (already guarded by `self._is_full_auto_armed()` at `L1202`).
     - In `_draft_fix_plan` (`L4632`): compute `use_armed_naming = bool(full_auto_arbiter or self._is_full_auto_armed())` and call `self._fix_plan_artifact_for_stage(stage_name, round_num, armed=use_armed_naming)`.
   - Gate Round 2 triage parsing extensions in `_parse_finding_rows` (`L5332`), `_extract_review_findings` (`L5457`), `_extract_cross_model_findings` (`L5524`), and `_collect_report_findings` (`L6190`):
     - Add `*, armed_triage: bool = False` to `_parse_finding_rows`: when `armed_triage is False` (default), use exact `v1.42.0` baseline behavior (no `skip_non_finding_section`, header skip set `{"id", "#", "finding", "item"}`, and `status = cells[-1]` without 7-column `proposed_action` remapping); enable `skip_non_finding_section`, extended header skip set, and 7-column `Open`/`deferred:` mapping only when `armed_triage is True`.
     - Add `*, armed_mode: bool | None = None` to `_extract_review_findings` and `_extract_cross_model_findings` (`use_armed = self._is_full_auto_armed() if armed_mode is None else bool(armed_mode)`): when `not use_armed`, use baseline `closed_prefixes = ("fixed", "dismissed", "resolved", "closed")`, `armed_triage=False`, and `key not in seen` deduplication; when `use_armed`, use `("fixed", "dismissed", "deferred", "resolved", "closed")`, `armed_triage=True`, and `closed_ids` / `closed_keys` / `seen_ids` filtering.
     - Pass `armed_mode=True` in `_evaluate_armed_circuit_breaker` (`L3149`) and armed `if cb:` in `step_cross_model_review` (`L5926`), `armed_mode=bool(is_armed or in_arbiter_extra_round)` at `step_cross_model_review` (`L6001`), and `armed_triage=self._is_full_auto_armed()` in `_collect_report_findings` (`L6190`).

2. **Finding `#4` (`Minor`) — Normalize `_hard_halt_full_auto` halt codes to the five-code Hard-Halt Safety Floor while preserving raw Arbiter criteria in decision text**:
   - Define module constant `HARD_HALT_SAFETY_FLOOR_CODES: frozenset[str] = frozenset({"TIER1_CRITICAL_CONFLICT", "PIVOT_EXHAUSTED_FIX_LOOP", "TTL_EXPIRED", "INFRA_QUOTA_OR_MODEL_STOP", "CYCLIC_OR_BROKEN_DAG"})` in `lifecycle_runner.py`.
   - Extend `_hard_halt_full_auto(self, halt_code: str, detail: str, *, raw_criteria: Sequence[str] = (), checkpoint_event: str = "full_auto_hard_halt") -> None` (`L1278-L1291`):
     - Normalize `cand = halt_code.strip().upper()`:
       - If `cand in HARD_HALT_SAFETY_FLOOR_CODES`: `safe_code = cand`
       - Else if `"FIX_LOOP" in cand` or `"MAX_ROUNDS_CRITICAL_REMAINING" in cand`: `safe_code = "PIVOT_EXHAUSTED_FIX_LOOP"`
       - Else if `"INCOMPARABLE_PREREQ_CONFLICT" in cand` or `"CYCLIC" in cand`: `safe_code = "CYCLIC_OR_BROKEN_DAG"`
       - Else (covering `SHARED_CONTRACT_CONFLICT`, `CRITICAL_CONFLICT`, `DEBATABLE`, `NOT_SHOWN`, `UNPARSEABLE`, `INVALID_ARBITER_PAYLOAD`, or unknown Arbiter criteria): `safe_code = "TIER1_CRITICAL_CONFLICT"`.
     - Collect `raw_tokens = [str(c).strip() for c in raw_criteria if str(c).strip()] or ([halt_code.strip()] if halt_code.strip() else [])`. Whenever `raw_tokens` and `raw_tokens != [safe_code]`, prefix `effective_detail = f"[Arbiter criteria: {', '.join(raw_tokens)}] {detail}"` so the raw criteria remain visible in `pending_decision.json` and `state.last_error`, and pass `halt_reason=safe_code, decision_reason=effective_detail` to `self._halt_with_decision(...)` (leaving direct `_halt_with_decision` stops like `MODEL_UNAVAILABLE` and `REVIEW_PROVIDERS_EXHAUSTED` untouched per `FAM-ST-03`).
   - At all 5 `_draft_fix_plan` `HARD_HALT`/`ESCALATE` call sites (`L3304`, `L3401`, `L4513`, `L5943`, `L6120`), pass `raw_criteria=criteria` to `self._hard_halt_full_auto(...)`.

3. **Update & extend `tests/test_fam_runner_arbiter.py`** (no unregistered `[FAM-XX-NN]` tags):
   - Update `test_fam_arbiter_rejects_invalid_planned_payload_fail_closed` (`L1398`) and `test_fam_fix_loop_cb_normalizes_incomplete_fix_and_fails_closed_on_evaded_trigger` (`L2299-L2302`) to assert `halt_reason == "TIER1_CRITICAL_CONFLICT"`, `disarmed_reason == "TIER1_CRITICAL_CONFLICT"`, and `"INVALID_ARBITER_PAYLOAD" in _read_pending_decision(...)["reason"]`.
   - Add assertions verifying:
     1. Disarmed `_draft_fix_plan(..., full_auto_arbiter=False, stage_name="gate4")` writes `fix_plan_round2.md` with commit subject `"[<EPIC>] Add fix plan for Cross-Model Review round 2"`, and disarmed `_parse_finding_rows` / `_extract_cross_model_findings` retain baseline `v1.42.0` row/status behavior.
     2. Armed Role 2.1 `HARD_HALT` with `halt_criteria=["SHARED_CONTRACT_CONFLICT"]` and unparseable Arbiter output (`["UNPARSEABLE"]`) both record `halt_reason == "TIER1_CRITICAL_CONFLICT"` and `disarmed_reason == "TIER1_CRITICAL_CONFLICT"` while preserving `"SHARED_CONTRACT_CONFLICT"` / `"UNPARSEABLE"` in `pending_decision.json["reason"]`.

---

## Exact `review_results.md` Round 3 Decision Recording & Commit Sequence

1. Commit all code, rule, skill, and test fixes in a single surgical commit (no trailers):
   `[FULL-AUTO-MODE-SKILLS] Fix cross-model review round 3 final sweep findings`
2. Record Round 3 decisions for all 6 items (`#1`–`#6`) in `.devtool/epic/full_auto_mode_skills/review_results.md`:
   `python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir full_auto_mode_skills --kind code --round 3 --finding 1,2,3,4,5,6 --decision "fixed in HEAD" --require-epic-head`
3. Commit `review_results.md` (no trailers):
   `[FULL-AUTO-MODE-SKILLS] Record review decisions for round 3`

---

## Tier 1 Scoped Verification Commands

1. `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_state_and_ledger.py tests/test_fam_skill_contracts.py tests/test_fam_lifecycle_hooks.py tests/test_fam_runner_arbiter.py tests/test_fam_end_to_end_acceptance.py`
2. `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py tests/test_lte_skill_mass.py tests/test_fpg_governance_text.py tests/test_fpg_english_only_text.py scripts/test_lifecycle_document_contract.py`
3. `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_urc_lifecycle_runner_review_config.py tests/test_fpg_runner_personas.py tests/test_gfhs_end_to_end_acceptance.py tests/test_urc_end_to_end_acceptance.py tests/test_g4t_pre_review_gate.py tests/test_trc_reviewer_briefs_and_governance.py`
4. `ruff check scripts/full_auto_mode.py tests/test_fam_state_and_ledger.py tests/test_fam_skill_contracts.py tests/test_fam_runner_arbiter.py && ruff check --ignore SIM114 skills/dev-lifecycle/resources/scripts/lifecycle_runner.py && ruff format --check scripts/full_auto_mode.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_fam_state_and_ledger.py tests/test_fam_skill_contracts.py tests/test_fam_runner_arbiter.py`
5. `mypy scripts/full_auto_mode.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_fam_state_and_ledger.py tests/test_fam_skill_contracts.py tests/test_fam_runner_arbiter.py --ignore-missing-imports --follow-imports=silent`
6. `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/full-auto-on/SKILL.md skills/full-auto-on/arbiter-and-queue-protocol.md skills/full-auto-off/SKILL.md rules/CRITICAL_RULES.md && bash scripts/verify.sh --static-only --quiet`
7. `python3 skills/dev-implementation/resources/scripts/run_external_review.py check --epic-dir full_auto_mode_skills`
