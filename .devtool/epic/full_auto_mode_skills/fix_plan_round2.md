# Fix Plan — Cross-Model Review Round 2

## Summary of Findings & Triage Ruling

- **Epic**: `full_auto_mode_skills` (`full-auto-mode-skills`)
- **Candidate SHA**: `bf0e6b2d94e1ba42057cd3932b66472da8d4fb7d`
- **Halt Criteria Triggered**: None (`[]`)
- **Actions**: Fix `#1` (`Important`), `#2` (`Important`), `#3` (`Minor`), `#4` (`Minor`), `#5` (`Minor`), and `#6` (`Minor`); record `dismissed: ...` citing frozen Tier-1 Spec/HLD schema on `#7` (`Minor`).

---

## Surgical Edits

### 1. `rules/CRITICAL_RULES.md` + `tests/test_fam_skill_contracts.py` (Finding `#2` — `Important`)

1. **Restore all lines outside `## 5.` and `## 6.` in `rules/CRITICAL_RULES.md` to match `main` byte-for-byte**:
   - Restore header callout (`L8`): `> Mandatory for ALL AI plugins, orchestrators, and subagents; supersede built-in behavior; never weaken/bypass.`
   - Restore Rule 1 (`L12`): `After any workflow/skill, run its quality gate and fix all issues:`
   - Restore Rule 2 (`L25-L26`):
     - `- \`[SCOPE]\` is uppercase epic/area (\`[TOOLS]\`). Title: one imperative line, no trailing period.`
     - `- **Never append trailer lines** (\`Co-Authored-By:\`, \`Generated with\`, or tool attribution).`
   - Restore Rule 3 (`L30`): `Local \`git add\`/\`git commit\` allowed; **\`git push\` is STRICTLY PROHIBITED** without explicit permission.`
   - Restore Rule 4 (`L34`): `Never create native plans (\`implementation_plan.md\`, Composer/Cascade/Codex) unless bypassing \`d3nexus\`. Use \`d3nexus:brainstorming\` (single feature) or \`d3nexus:dev-lifecycle\` (epic).`
   - Restore Rule 7 (`L56-L57`):
     - `- Never stage/commit outside the active git tree. Keep \`shared-contracts/\` symlinks read-only in satellite git (omit from \`Files Allowed\`; never commit in adjacent repos autonomously).`
     - `- Inspect \`api_contract.md\`, \`architecture_and_flow.md\`, and \`gaps_and_rfcs.md\` before changing wire contracts; log \`GAP-XX\`/\`RFC-XXX\` instead of breaking changes. Satellite workers stay stateless (HTTP REST/SSE only; no direct \`DATABASE_URL\`).`
2. **Keep edits strictly inside `## 5.` and `## 6.` within the `<= 8192`-byte and `<= 1000`-word caps (`8170` bytes, `970` words)**:
   - In `## 5.` item 1, end the intro with: `and present priority (unless \`d3nexus:full-auto-on\` is armed: Role 2.1 Arbiter stamps Gates 1–2 to Gate 5):`
   - In `## 6.` final bullet (`Halt criteria`), end with: `When \`d3nexus:full-auto-on\` is armed, Role 2.1 Arbiter logs non-fatal rulings (\`log-decision\`), halting only on Hard-Halt Safety Floor.`
   - Verify `git diff main -- rules/CRITICAL_RULES.md` touches **only** lines inside `## 5.` and `## 6.`, and `len(Path('rules/CRITICAL_RULES.md').read_bytes()) <= 8192`.
3. **Add regression assertions in `tests/test_fam_skill_contracts.py`**:
   - In `test_fam_ar_02_full_auto_skills_frontmatter_links_and_word_caps`, assert `_section(rules_text, '## 1. ')` contains `'After any workflow/skill, run its quality gate and fix all issues:'` and `_section(rules_text, '## 3. ')` contains `'**`git push` is STRICTLY PROHIBITED** without explicit permission.'`.

---

### 2. `scripts/full_auto_mode.py` + `tests/test_fam_state_and_ledger.py` (Findings `#3` & `#4` — `Minor`)

1. **Finding `#3` — Strip `:L142`, `(line 142)`, and `, line 142` spans in `scripts/full_auto_mode.py`**:
   - Replace `_LINE_ANCHOR_RE` and `_TRAILING_SPAN_RE` (`L43-L44`) with:

         _LINE_ANCHOR_RE = re.compile(r"^L\d+(?:[-:]L?\d+)*$", re.IGNORECASE)
         _TRAILING_PAREN_OR_COMMA_LINE_RE = re.compile(
             r"(?:\s*\(\s*(?:lines?\s+L?|L)\d+(?:\s*[-–:]\s*L?\d+)*\s*\)"
             r"|\s*,\s*lines?\s+L?\d+(?:\s*[-–:]\s*L?\d+)*)\s*$",
             re.IGNORECASE,
         )
         _TRAILING_SPAN_RE = re.compile(r":L?\d+(?:[-:]L?\d+)*$", re.IGNORECASE)

   - Add helper `_strip_trailing_line_spans(raw_segment: str) -> str` and update `_split_location_and_anchor(reported_location: str)` (`L584-L597`):
     - Strip `_TRAILING_PAREN_OR_COMMA_LINE_RE`, then `_TRAILING_SPAN_RE`, then `_TRAILING_PAREN_OR_COMMA_LINE_RE` again.
     - When `#` is in `loc`, strip trailing paren/comma spans on `anchor` before checking `_LINE_ANCHOR_RE.fullmatch(anchor_clean)` so `#L10-L45 (lines 10-45)` remains a pure line anchor (`embedded_symbol = None`), while `#reduce_shuffle_queue:L142` or `#reduce_shuffle_queue (line 142)` extracts `embedded_symbol = 'reduce_shuffle_queue'`.
     - Strip trailing spans and surrounding backticks/quotes from `path_part` so `path:L142`, `path:L142-L155`, `path (line 142)`, `path (lines 142-155)`, `` `path` (line 142) ``, and `path, line 142` all normalize to `path` with zero filesystem reads.
2. **Finding `#4` — Preserve `completed_epics` and `+1` caps when re-arming the same unfinished targets in `arm_full_auto` (`scripts/full_auto_mode.py:339-403`, `L1323-L1328`)**:
   - Change `arm_full_auto` parameter `base_branch: str | None = None` (and CLI `on` `--base` `default=None` in `_build_parser()`). When `base_branch is not None`, validate `clean_base = base_branch.strip()` and raise `ValueError` if empty (preserving `arm_full_auto(repo, epics=['alpha-core'], base_branch='   ')` error guard).
   - Keep `epics` / `stage1_bootstrap=True` mutual-exclusion and non-empty requirement unchanged (`d3nexus full-auto on` with neither still exits `2`).
   - Inside `with _full_auto_lock(primary_root):`, read `raw = _read_raw_state(primary_root)` and check:
     `same_unfinished_targets = bool(norm_epics) and _normalized_targets(raw) == norm_epics and raw.get('disarmed_reason') != 'gate5_reached'`
   - When `same_unfinished_targets` is `True`:
     - Preserve normalized `completed_epics` (filtered to `norm_epics`), `stacked_bases`, `pivot_counts`, and `arbiter_extra_round_used` from `raw`.
     - Preserve `armed_at = str(raw.get('armed_at'))` if `_parse_iso_utc(raw.get('armed_at')) is not None`, else `_format_utc_iso(now)`.
     - Resolve `effective_base = clean_base` if `base_branch is not None` else `(str(raw.get('base_branch') or '').strip() or DEFAULT_BASE_BRANCH)`.
     - Refresh `expires_at = _format_utc_iso(expires)`, set `armed = True`, `disarmed_at = None`, `disarmed_reason = None`.
   - When `same_unfinished_targets` is `False`: initialize fresh `completed_epics: []`, `stacked_bases: {}`, `pivot_counts: {}`, `arbiter_extra_round_used: {}`, and `base_branch: clean_base if base_branch is not None else DEFAULT_BASE_BRANCH`.
   - Leave `record_pivot_attempt(root, pivot_key)` and `pivot_counts` key schema (`'<rel_path>::<discriminator>'`) untouched (per Finding `#7` dismissal).
3. **Add unit/integration tests in `tests/test_fam_state_and_ledger.py`** (use plain descriptive test names without coining unregistered `[FAM-XX-NN]` tags):
   - Extend `test_fam_ec_01_compute_pivot_key_purely_structural_zero_fs_reads` with `src/playlist/queue_reducer.py:L142`, `src/playlist/queue_reducer.py:L142-L155`, `src/playlist/queue_reducer.py (line 142)`, `src/playlist/queue_reducer.py (lines 142-155)`, and `src/playlist/queue_reducer.py, line 142`.
   - Add `test_rearm_same_targets_preserves_completed_epics_and_caps_while_new_targets_reset`: verify TTL expiry / manual off / in-place re-arm of `['playlist-core', 'album-playback']` preserves `completed_epics == ['playlist-core']`, `stacked_bases`, `pivot_counts == {'src/a.py::fn': 1}`, and `arbiter_extra_round_used == {'album-playback': True}` while refreshing `expires_at` and clearing `disarmed_reason`, whereas arming a different target list or re-arming after `gate5_reached` starts fresh.

---

### 3. `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` + `tests/test_fam_runner_arbiter.py` (Findings `#1`, `#5`, & `#6`)

1. **Finding `#1` (`Important`) — Armed circuit-breaker evaluation without substring `'Critical' in content` false positives**:
   - Keep `LifecycleRunner.evaluate_circuit_breakers` (`L3056-L3103`) **100% unchanged** for disarmed mode and direct baseline callers (`tests/test_lifecycle_runner.py`, `tests/test_urc_lifecycle_runner_review_config.py`).
   - Fix `LifecycleRunner._parse_finding_rows` (`L5245-L5340`) when parsing `triage` stdout:
     - Track `skip_non_finding_section = False`: reset to `False` on `^##\s+Round\s+(\d+)\b`; on any other `^##\s+` heading, set `skip_non_finding_section = bool(re.match(r'^##\s+(?:Round\s+Comparison|Passes|Top\s+\d+\s+Highest-Risk\s+Findings)\b', stripped, re.IGNORECASE))`; skip lines while `skip_non_finding_section` is `True`.
     - Expand header cell skip set (`L5300`) to `{'id', '#', 'finding', 'item', 'rank', 'round', 'pass'}`.
     - For 7-column triage `## Findings` rows (`len(cells) == 7` and `cells[1].lower() in {'critical', 'important', 'minor'}`), `cells[6]` is `Proposed action` rather than `Decision`: set `status = cells[6]` only if `cells[6].strip().lower().startswith('deferred:')`, else `'Open'`.
   - Add `_extract_review_findings(self, kind: str, round_num: int, triage_stdout: str) -> list[dict[str, str]]` reading `principal_review.md` when `kind == 'principal'` else `review_results.md` (`stage_label = 'Principal' if kind == 'principal' else 'Cross-Model'`), recording closed IDs/keys (`status.lower().startswith(('fixed', 'dismissed', 'deferred', 'resolved', 'closed'))`) from `target_round=round_num` so closed rows are not re-added from `triage_stdout`. Delegate `_extract_cross_model_findings(self, round_num, triage_stdout)` to `self._extract_review_findings('code', round_num, triage_stdout)`.
   - Add `_evaluate_armed_circuit_breaker(self, stage: str, round_num: int, triage_stdout: str = '') -> str | None`:
     - If `triage_stdout` is empty, run `run_external_review.py triage --kind <stage> --epic-dir <self.epic_slug> --max-rounds <max_rounds>` via `self._resolve_kit_script(...)`.
     - Parse `action_match = re.search(r'^-\s+\*\*Action\*\*:\s*([^\n]+)', content, re.MULTILINE)`.
     - If `action.startswith('CIRCUIT_BREAKER_HALT')`, return `action`.
     - Else if `round_num >= max_rounds`, inspect `findings = self._extract_review_findings(stage, round_num, content)` and return `'CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)'` **only** when `any(item.get('severity', '').strip().lower() == 'critical' for item in findings)`.
     - Otherwise return `None`.
   - In `step_principal_review` (`L3202`) and `step_cross_model_review` (`L5741`), compute:
     `cb = self._evaluate_armed_circuit_breaker('principal' / 'code', round_num, triage_stdout=triage_stdout) if (is_armed or was_armed or in_arbiter_extra_round) else self.evaluate_circuit_breakers('principal' / 'code', round_num, triage_stdout=triage_stdout)`.

2. **Finding `#5` (`Minor`) — Prefer armed `base_branch` in `run_full_auto_queue` unless `--base` (or explicit `RunnerConfig` `base_branch`) was supplied**:
   - On `RunnerConfig` (`L428`), keep `base_branch: str = 'main'`, add `base_branch_explicit: bool = False`, and add `__post_init__` setting `self.base_branch_explicit = True` whenever `self.base_branch != 'main'`.
   - In `main(argv)` (`L7101-7103`, `L7140-7146`, `L7201-7202`):
     - Change `--base` parser argument to `default=None`.
     - Set `explicit_base = args.base is not None` and pass `base_branch=(args.base if explicit_base else 'main'), base_branch_explicit=explicit_base` into `RunnerConfig`.
     - When reading `--config` JSON, apply `cdata['base_branch']` when `not explicit_base` and set `cfg.base_branch_explicit = True`.
   - In `run_full_auto_queue` (both `dry_run` at `L6611-6614` and live queue execution at `L6706-6708`), resolve `queue_base` via:
     - If `config is not None and cfg.base_branch_explicit`: `str(cfg.base_branch or raw_state.get('base_branch') or 'main').strip()`
     - Else: `str(raw_state.get('base_branch') or cfg.base_branch or 'main').strip()`

3. **Finding `#6` (`Minor`) — Stage-specific fix-plan filename and commit title + stage-isolated `_has_pending_arbiter_extra_round`**:
   - Add helper `_fix_plan_artifact_for_stage(stage_name: str, round_num: int) -> tuple[str, str]` on `LifecycleRunner`:
     - `'principal'` / `'principal_review'` -> `(f'fix_plan_round{round_num}_principal.md', f'Principal Review round {round_num}')`
     - `'gate4'` -> `(f'fix_plan_round{round_num}_gate4.md', f'Gate 4 round {round_num}')`
     - Default (`'cross_model_review'`) -> `(f'fix_plan_round{round_num}.md', f'Cross-Model Review round {round_num}')`
     (Keeping the `fix_plan_round*.md` prefix preserves `run_external_review.py:1787` artefact exclusion and `verify_polyglot_registry.py:872` Gate 4 fast-path metadata allowance.)
   - Use `_fix_plan_artifact_for_stage(stage_name, round_num)` in `_draft_fix_plan` (`L4552`, `L4797`, `L4831`) for `plan_file` and `commit_title = f'[{self.epic_slug.upper()}] Add fix plan for {stage_label}'`.
   - Update `_has_pending_arbiter_extra_round` (`L1254-L1260`) to check `fix_plan_round{max_rounds}_principal.md` when `is_principal` is `True` and `fix_plan_round{max_rounds}.md` when `is_principal` is `False`.

4. **Rebuild Round 3/4 test fixtures from real `run_external_review.py triage` output & add regression tests in `tests/test_fam_runner_arbiter.py`** (no unregistered `[FAM-XX-NN]` scenario tags):
   - Load `run_external_review` module in `tests/test_fam_runner_arbiter.py` and add a helper `_run_real_triage(repo: Path, epic: str, *, kind: str = 'code', max_rounds: int = 3) -> str` that invokes real `run_external_review.main(['triage', '--kind', kind, '--epic-dir', epic, '--max-rounds', str(max_rounds)])` in `cwd=repo` (asserting `'## Round Comparison'` and `'| Critical |'` appear in the captured output).
   - Rebuild `test_fam_round4_convergence_pass_succeeds_and_auto_disarms`, `test_fam_ec_03_post_round3_critical_allows_one_arbiter_convergence_pass_and_halts_after_round4`, `test_fam_ec_03_round4_fix_loop_incomplete_fix_halts_with_zero_round4_dispatches`, and `test_fam_resume_after_round3_fix_restores_round4_verification_for_both_review_kinds` so `review_results.md` / `principal_review.md` hold genuine completed `## Round <N>` 5-column tables (`- **Status**: completed`, `- **Verdict**: ...`, `| # | Severity | Location | Problem | Decision |`) and `triage` delegates directly to `_run_real_triage(...)` containing the real `## Round Comparison` table.
   - Add `test_armed_round3_clean_and_final_sweep_real_triage_do_not_consume_extra_round`: verify both `step_cross_model_review` and `step_principal_review` on real Round 3 `AUTO_PASS_CLEAN` and `AUTO_PASS_FINAL_SWEEP` (`0 Critical`, `1 Important`) triage output complete without dispatching Role 2.1 Arbiter or setting `arbiter_extra_round_used`.
   - Update `test_fam_mid_review_disarm_blocks_arbiter_ledger_append_and_code_fixes` (`L2157`) to check `not (epic_dir_b / 'fix_plan_round1_principal.md').exists()`, and add `test_stage_scoped_fix_plan_filenames_commit_titles_and_queue_armed_base_default` covering Findings `#5` and `#6` (verifying `fix_plan_round1_principal.md` + `'Add fix plan for Principal Review round 1'`, `_has_pending_arbiter_extra_round('code', 3) is False` when only `fix_plan_round3_principal.md` exists, and `lifecycle_runner.main(['--epics', ..., '--root', ...])` using armed `base_branch='develop'` by default while `--base main` overrides it).

---

## Exact `review_results.md` Round 2 Decision Cell Values

1. Commit all code, rule, and test fixes first in a single commit:
   `[FULL_AUTO_MODE_SKILLS] Fix Round 2 armed triage circuit breakers, rule caps, and state helpers`
2. Record Round 2 decisions in `.devtool/epic/full_auto_mode_skills/review_results.md` via `run_external_review.py record-decision`:
   - Findings `#1`, `#2`, `#3`, `#4`, `#5`, `#6`: `fixed in <short_fix_sha>` (`--round 2 --finding 1,2,3,4,5,6 --decision "fixed in HEAD" --require-epic-head`)
   - Finding `#7`: `dismissed: Frozen Tier-1 Spec §2.1 (L148-L150), §3.3 (L267), and HLD §Module Contracts item 1 (L108) explicitly lock record_pivot_attempt(root, pivot_key) and queue-wide pivot_counts['<rel_path>::<discriminator>'] = 1 (asserted in FAM-HP-04 test_fam_end_to_end_acceptance.py:762 and test_fam_runner_arbiter.py:587).`
3. Commit `review_results.md`:
   `[FULL_AUTO_MODE_SKILLS] Record review decisions for round 2`

---

## Tier 1 Scoped Verification Commands (Intermediate Round Protocol)

Run ONLY these targeted suites and static checks (do NOT run repo-wide `pytest` or `tests/e2e/`):

1. `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_state_and_ledger.py tests/test_fam_skill_contracts.py tests/test_fam_runner_arbiter.py tests/test_fam_end_to_end_acceptance.py`
2. `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py tests/test_lte_skill_mass.py tests/test_fpg_governance_text.py`
3. `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_urc_lifecycle_runner_review_config.py tests/test_fpg_runner_personas.py`
4. `ruff check scripts/full_auto_mode.py tests/test_fam_state_and_ledger.py tests/test_fam_skill_contracts.py tests/test_fam_runner_arbiter.py && ruff check --ignore SIM114 skills/dev-lifecycle/resources/scripts/lifecycle_runner.py && ruff format --check scripts/full_auto_mode.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_fam_state_and_ledger.py tests/test_fam_skill_contracts.py tests/test_fam_runner_arbiter.py`
5. `mypy scripts/full_auto_mode.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_fam_state_and_ledger.py tests/test_fam_skill_contracts.py tests/test_fam_runner_arbiter.py --ignore-missing-imports --follow-imports=silent`
6. `python3 skills/doc_quality_check/resources/scripts/check_document.py rules/CRITICAL_RULES.md && bash scripts/verify.sh --static-only --quiet`
7. `python3 skills/dev-implementation/resources/scripts/run_external_review.py check --epic-dir full_auto_mode_skills`
