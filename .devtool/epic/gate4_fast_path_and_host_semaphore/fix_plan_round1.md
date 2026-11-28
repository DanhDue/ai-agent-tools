# Fix Plan — Cross-Model Review Round 1 (`gate4_fast_path_and_host_semaphore`)

- **Candidate SHA Reviewed**: `74de6d62469bde6960c66b6faba7636b2ee015e0`
- **Base Branch**: `main` (`c6d63ff18fcc39b568df25551ff2ea22e00b222d`)
- **Halt Criteria Evaluation**: None triggered (`CRITICAL_CONFLICT`: none; `Debatable`/`Not shown`: none; `SHARED_CONTRACT_CONFLICT`: none; `FIX_LOOP`: none; `MAX_ROUNDS_CRITICAL_REMAINING`: none).

## 1. Verified Triage Table (Findings #1–#6)

| # | Severity | Location | Assessment | Live Evidence | Action |
|---|----------|----------|------------|---------------|--------|
| 1 | Important | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:4076` | Valid | `run_external_review.py::record_round()` (`L2508`) writes `.devtool/epic/<slug>/review_results.md` without committing (0 `git commit` calls in `run_external_review.py`). `step_cross_model_review()` (`lifecycle_runner.py:4076-4078`) enters `_complete_post_review_gate4()` directly on `AUTO_PASS_CLEAN` while `review_results.md` is uncommitted, causing `rebind_gate4_receipt_if_code_unchanged()` (`verify_polyglot_registry.py:1074-1076`) to fail closed with `dirty_working_tree`. `tests/test_gfhs_fast_path_and_runner.py:435-449` masked this by pre-committing `review_results.md`. Other post-review branches (`AUTO_PASS_FINAL_MINOR_SWEEP:L4101`, `AUTO_PASS_FINAL_SWEEP:L4118`, `AUTO_FIX_ELIGIBLE:L4166`) already commit via `_record_review_decisions()`. | `fix` |
| 2 | Minor | `scripts/resume_context.py:90` | Valid | AST diff (`main..HEAD`) confirms ONLY `_is_pool_slot_worktree` (added) and `sync_window_title` (modified) changed functionally; ~250 lines are unrelated `ruff format` reflow from Task 02 `V4`. `.agents/quality/python-quality.json:5` (`format` capability), `scripts/verify.sh`, and `audit_epic.py` do **not** run `ruff format --check` on `scripts/resume_context.py`, so reverting formatting hunks is safe for Gate 4. | `fix` |
| 3 | Minor | `scripts/resume_context.py:657` | Valid | `scripts/resume_context.py:39` already imports `_state_envelope` and calls `_state_envelope._is_slot_worktree` (`L928`, `L1226`). `_is_pool_slot_worktree` duplicated `-slot-\d+$` without the `.worktrees/` parent check or `replay_worktree` check enforced by `_state_envelope.py:165-171` and `manage_worker_pool.py:153,401`. | `fix` |
| 4 | Minor | `skills/quality_check/resources/scripts/verify_polyglot_registry.py:1338` | Valid | `_is_lock_dir_already_held` is duplicated verbatim in `verify_polyglot_registry.py:1338-1348` and `validate_web_quality.py:276-286`, and duplicates the held-directory check inside `_host_heavy_semaphore.py::resolve_heavy_slot_count` (`L76-L84`). | `fix` |
| 5 | Minor | `skills/finishing-a-development-branch/SKILL.md:193` (`L198`, `L50`) | Valid | Step 5 `noop` row (`L198`) and Step 1 (`L50`) allow parent-SHA reuse when "only archival `.devtool/`/`docs/` commits were added", which is broader than `verify_polyglot_registry.py:759-788` (which hashes `bdd_scenarios.md`, `<epic_dir>.md`, `task_*.md`, `.devtool/features/**`, `docs/superpowers/**`) and broader than `main`'s "when the only newer commit is the archival commit". | `fix` |
| 6 | Minor | `rules/CRITICAL_RULES.md:6` (`L12`, `L30`, `L42`) | Valid | `git diff main..HEAD -- rules/CRITICAL_RULES.md` confirms softening of Rule 1 (`fix all issues` -> `fix issues`), Rule 3 (`STRICTLY PROHIBITED` -> `PROHIBITED`), and Rule 5.3 (dropped `(never double-prompt)`). Current size is `8135` bytes (`976` words); restoring all three adds `35` bytes (`4` words) -> `8170` bytes (`<= 8192`) and `980` words (`<= 1000`). | `fix` |

## 2. Surgical Changes Per File

### 2.1 Finding #1 — `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` & `tests/test_gfhs_fast_path_and_runner.py`

1. **`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`**:
   - Add helper `_commit_clean_review_artifact(self, round_num: int) -> bool` directly after `_record_review_decisions()` (`L3689`):
     - Compute `review_rel = f".devtool/epic/{self.epic_slug}/review_results.md"` and `review_file = self.root / review_rel`.
     - Return `True` immediately (with **zero** `subprocess.run` calls) if `not review_file.is_file()` or `not any((p / ".git").exists() for p in (resolved_root, *resolved_root.parents))`. This preserves exact subprocess call counts for non-git unit tests that mock `subprocess.run` with fixed 4-item `side_effect` lists (`tests/test_lifecycle_runner.py:658,715,866,1368,1511,1540` and `tests/test_urc_lifecycle_runner_review_config.py:444`).
     - Check status strictly for `review_rel`: `git status --porcelain -uall -- <review_rel>` (with `cwd=self.root`). If exit != 0 or stdout is empty, return `True`.
     - Stage and commit **only** `review_rel` (never `git add -A`, so any unrelated dirty code/test file remains dirty and forces fail-closed `dirty_working_tree` fallback in `rebind_gate4_receipt_if_code_unchanged`):
       1. `git add -- <review_rel>`
       2. `git commit -m f"[{self.epic_slug.upper()}] Record cross-model review round {round_num}" -- <review_rel>`
     - On non-zero exit from `git add` or `git commit`, populate `self.state.last_error` and return `False`.
   - Do **not** call `_record_review_decisions(round_num)` on `AUTO_PASS_CLEAN`: (a) `_record_review_decisions` rewrites blank Decision cells to `fixed in <HEAD>`, which would falsely mark auto-deferred immutable `.devtool/epic/` Minor rows (`run_external_review.py:2389`), (b) it runs `git add -A`, and (c) `tests/test_lifecycle_runner.py:1387` asserts `mock_rec.assert_called_once()`.
   - In `step_cross_model_review()` (`L4076-L4078`), update the `AUTO_PASS_CLEAN` branch to:
     ```python
     if action == "AUTO_PASS_CLEAN":
         print("AUTO_PASS_CLEAN: 0 findings. Finalizing Gate 4...")
         if not self._commit_clean_review_artifact(round_num):
             self.save_state()
             return False
         return self._complete_post_review_gate4()
     ```
2. **`tests/test_gfhs_fast_path_and_runner.py`**:
   - Parameterize `_fake_auto_pass_clean_subprocess(repo: Path | None = None, epic_slug: str = "demo")` (`L260-L276`) so that when `repo is not None` and `"run" in cmd_list`, it calls `_write_clean_review_results(repo, epic_slug)` **without committing** (matching live `run_external_review.py run`).
   - In `test_gfhs_hp_04_receipt_code_tree_sha_and_runner_fast_path` (`L435-L461`):
     - Remove the pre-commit of `review_results.md` (`L436-L440`). Assert `review_results.md` does not yet exist and `HEAD == sha1` before `runner.step_cross_model_review()`.
     - Pass `_fake_auto_pass_clean_subprocess(repo=repo, epic_slug="demo")` into `patch("subprocess.run", ...)`.
     - After `step_cross_model_review()` returns `True`, verify `mock_g4.assert_not_called()`, `mock_sync.assert_called_once()`, `sha2 = _git(repo, "rev-parse", "HEAD") != sha1`, `_git_porcelain_uall(repo) == ""`, `_git(repo, "diff", "--name-only", f"{sha1}..{sha2}") == ".devtool/epic/demo/review_results.md"`, and receipt `repository_sha == sha2`, `verified_code_sha == sha1`, `rebound_from_sha == sha1`, `gate4_complete is True`.
   - Add a regression check verifying that when an unrelated dirty tracked/untracked file (e.g. `src/rogue.py`) exists alongside uncommitted `review_results.md` during `AUTO_PASS_CLEAN`, `_commit_clean_review_artifact` commits ONLY `review_results.md`, leaves `src/rogue.py` uncommitted, and `_complete_post_review_gate4()` falls back to `run_gate4()` (called once) without mutating `gate4_receipt.json`.

### 2.2 Findings #2 & #3 — `scripts/resume_context.py` & `tests/test_gfhs_vscode_settings_guard.py`

1. **`scripts/resume_context.py`**:
   - Restore `scripts/resume_context.py` from `main` (`git checkout main -- scripts/resume_context.py`) to eliminate all ~250 unrelated `ruff format` reflow lines.
   - Re-apply ONLY the surgical `_is_pool_slot_worktree` helper and 2-line `sync_window_title` guard directly above `def sync_window_title(` (`main` anchor `L649`):
     - Delegate directory detection to `_state_envelope._is_slot_worktree(root)` (and `_state_envelope._is_slot_worktree(resolved)` when `resolved != root`, preserving symlink safety and covering both `.worktrees/*-slot-<N>` and `replay_worktree`).
     - Retain only the `(root / ".git").is_file()` `gitdir:` fallback matching `re.search(r"-slot-\d+(/|$)", gitdir_text)` for renamed/relocated linked slot worktrees.
     - Keep the early return `if _is_pool_slot_worktree(root): return` at the top of `sync_window_title()`.
   - Confirm `git diff main -- scripts/resume_context.py` touches ONLY `_is_pool_slot_worktree` and the 2-line guard in `sync_window_title`.
2. **`tests/test_gfhs_vscode_settings_guard.py`**:
   - Update `L268-269`: `empty_slot_wt = tmp_path / ".worktrees" / "standalone-slot-2"` with `empty_slot_wt.mkdir(parents=True)`.
   - Update `L571-572`: `slot_dir = tmp_path / ".worktrees" / "epic_alpha-slot-3"` with `slot_dir.mkdir(parents=True)`.
   - Add assertions in `test_is_pool_slot_worktree_detection_cases` (`L569-L598`) verifying: (a) `tmp_path / "replay_worktree"` returns `True`, and (b) a non-worktree directory `tmp_path / "app-slot-1"` (not under `.worktrees/` and no `.git` gitdir) returns `False`.

### 2.3 Finding #4 — `_host_heavy_semaphore.py`, `verify_polyglot_registry.py`, `validate_web_quality.py`, & `tests/test_gfhs_semaphore_and_estimator.py`

1. **`skills/quality_check/resources/scripts/_host_heavy_semaphore.py`**:
   - Export `is_lock_dir_already_held(lock_dir: Path | None = None, env: Mapping[str, str] | None = None) -> bool` right after `resolve_lock_dir()` (`L63`), checking `D3NEXUS_HEAVY_SLOT_HELD_DIR` against `str((lock_dir or resolve_lock_dir(active_env)).resolve())` (with raw-string fast match + `Path(held_dir).resolve()` comparison, catching `OSError`).
   - Replace lines `L73-L84` in `resolve_heavy_slot_count()` with `if is_lock_dir_already_held(effective_dir, env=active_env): return 0`.
2. **`skills/quality_check/resources/scripts/verify_polyglot_registry.py`**:
   - Import `is_lock_dir_already_held` from `_host_heavy_semaphore` (`L38-L44`).
   - Delete local `def _is_lock_dir_already_held` (`L1338-L1348`).
   - Update `L1376` in `_run_capability_subprocess()` to call `is_lock_dir_already_held(resolved_lock_dir)`.
3. **`skills/web-quality-check/resources/scripts/validate_web_quality.py`**:
   - Import `is_lock_dir_already_held` from `_host_heavy_semaphore` (`L22-L28`).
   - Delete local `def _is_lock_dir_already_held` (`L276-L286`).
   - Update `L393` in `run_capabilities()` to call `is_lock_dir_already_held(resolved_lock_dir)`.
4. **`tests/test_gfhs_semaphore_and_estimator.py`**:
   - Add concise unit assertions exercising `is_lock_dir_already_held` (matching dir, distinct dir, unset env) while preserving 100% stdlib purity (`GFHS-AR-01`).

### 2.4 Finding #5 — `skills/finishing-a-development-branch/SKILL.md`

- **Line 50** (Step 1): tighten the `verify-tier == noop` sentence to:
  `Step 5 (\`Update onto Base\`, Step 4 \`verify-tier\`) selects verification by tier: \`verify-tier == noop\` reuses a valid \`build/quality/gate4_receipt.json\` in \`0s\` when the working tree is clean and the receipt ran (or was rebound via \`--rebind-if-code-unchanged\`) on \`HEAD\` or its parent immediately preceding the Stage 4 archival commit, whereas \`clean\` and \`conflicts\` run Step 5 verification on the post-archival, post-rebase tree right before \`integrate_branch.py land\`.`
- **Line 198** (Step 5 `verify-tier` table `noop` row): tighten to:
  `| \`noop\` | Reuse the existing \`build/quality/gate4_receipt.json\` verdict in \`0s\` only if the tracked working tree is clean (\`verify-tier\` emits an uncommitted-changes warning when dirty, disqualifying receipt reuse) and the receipt ran (or was rebound via \`--rebind-if-code-unchanged\`, which excludes grading/contract files such as \`task_*.md\`, \`bdd_scenarios.md\`, and \`docs/superpowers/\`) on this sha, or on its parent when the only newer commit is the Stage 4 archival commit; any non-PASS \`epic\`/\`release\` run invalidates (unlinks) stale \`gate4_receipt.json\`, otherwise run the \`clean\` row's verification |`
- Preserves all contract tokens verified by `tests/test_gfhs_end_to_end_acceptance.py:236-247`, `tests/test_slqr_end_to_end_acceptance.py:555-559`, `tests/test_tto_docs_and_slimming.py:227-239`, and `tests/test_rsdh_orchestration.py:1253`.

### 2.5 Finding #6 — `rules/CRITICAL_RULES.md`

- **Line 12** (Rule 1): `After any workflow/skill, run its quality gate and fix all issues:` (`+4` bytes, `+1` word).
- **Line 30** (Rule 3): `Local \`git add\`/\`git commit\` allowed; **\`git push\` is STRICTLY PROHIBITED** without explicit permission.` (`+9` bytes, `+1` word).
- **Line 42** (Rule 5.3): `3. **Stage 4 Finish & Gate 5**: After convergence + Gate 4 PASS on HEAD, record \`--pending-decision\`, stop ONCE with unified Gate 5 + Finish menu (never double-prompt). Never auto-merge or push.` (`+22` bytes, `+2` words).
- Resulting size: `8170` bytes (`<= 8192`) and `980` words (`<= 1000`), preserving YAML frontmatter (`L1-L3`) and all Rule 1–11 contract tokens.

## 3. Tier 1 Scoped Verification Commands

Run ONLY scoped tests and static checks for the touched files (no repo-wide pytest or `scripts/verify.sh` in this intermediate fix round; note `scripts/resume_context.py` is intentionally omitted from `ruff format --check` to match `.agents/quality/python-quality.json`):

```bash
python3 -m pytest -q --tb=short --maxfail=3 \
  tests/test_gfhs_semaphore_and_estimator.py \
  tests/test_gfhs_vscode_settings_guard.py \
  tests/test_gfhs_fast_path_and_runner.py \
  tests/test_gfhs_end_to_end_acceptance.py \
  tests/test_polyglot_gate4.py \
  tests/test_web_quality_provider.py \
  tests/test_urc_lifecycle_runner_review_config.py \
  tests/test_fpg_runner_personas.py \
  tests/test_tto_docs_and_slimming.py \
  tests/test_fpg_governance_text.py \
  tests/test_trc_reviewer_briefs_and_governance.py \
  tests/test_fpg_english_only_text.py \
  tests/test_slqr_end_to_end_acceptance.py \
  tests/test_urc_end_to_end_acceptance.py \
  tests/test_rsdh_orchestration.py \
&& python3 -m unittest \
  tests/test_lifecycle_runner.py \
  scripts/test_resume_context.py \
  scripts/test_verifiable_handoff_text.py \
  scripts/test_lifecycle_document_contract.py
```

```bash
ruff check \
  skills/quality_check/resources/scripts/_host_heavy_semaphore.py \
  skills/quality_check/resources/scripts/verify_polyglot_registry.py \
  skills/web-quality-check/resources/scripts/validate_web_quality.py \
  skills/dev-lifecycle/resources/scripts/lifecycle_runner.py \
  scripts/resume_context.py \
  tests/test_gfhs_semaphore_and_estimator.py \
  tests/test_gfhs_vscode_settings_guard.py \
  tests/test_gfhs_fast_path_and_runner.py \
&& ruff format --check \
  skills/quality_check/resources/scripts/_host_heavy_semaphore.py \
  skills/quality_check/resources/scripts/verify_polyglot_registry.py \
  skills/web-quality-check/resources/scripts/validate_web_quality.py \
  skills/dev-lifecycle/resources/scripts/lifecycle_runner.py \
  tests/test_gfhs_semaphore_and_estimator.py \
  tests/test_gfhs_vscode_settings_guard.py \
  tests/test_gfhs_fast_path_and_runner.py \
&& mypy \
  skills/quality_check/resources/scripts/_host_heavy_semaphore.py \
  skills/quality_check/resources/scripts/verify_polyglot_registry.py \
  skills/web-quality-check/resources/scripts/validate_web_quality.py \
  skills/dev-lifecycle/resources/scripts/lifecycle_runner.py \
  scripts/resume_context.py \
  tests/test_gfhs_semaphore_and_estimator.py \
  tests/test_gfhs_vscode_settings_guard.py \
  tests/test_gfhs_fast_path_and_runner.py \
  --ignore-missing-imports --follow-imports=silent \
&& python3 skills/doc_quality_check/resources/scripts/check_document.py \
  skills/finishing-a-development-branch/SKILL.md \
  rules/CRITICAL_RULES.md
```

## 4. Commit Plan

1. **Fix commit** (no trailers):
   ```text
   [GATE4_FAST_PATH_AND_HOST_SEMAPHORE] Fix Round 1 cross-model review findings

   - commit review_results.md before post-review fast-path rebind on AUTO_PASS_CLEAN
   - revert unrelated formatting reflow in resume_context.py and reuse _state_envelope._is_slot_worktree
   - centralize is_lock_dir_already_held in _host_heavy_semaphore.py
   - tighten finishing-a-development-branch noop wording and restore CRITICAL_RULES strength
   ```
2. **Decision commit** (no trailers):
   - Update Round 1 Decision cells for Findings #1–#6 in `.devtool/epic/gate4_fast_path_and_host_semaphore/review_results.md` with `fixed in <fix_short_sha>` (never write `dismissed:`).
   - Commit:
     ```text
     [GATE4_FAST_PATH_AND_HOST_SEMAPHORE] Record review decisions for round 1
     ```
