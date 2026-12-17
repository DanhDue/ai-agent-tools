# Fix Plan — Cross-Model Review Round 1 (`kit_foundation_hygiene_and_memory`)

- **Candidate SHA reviewed**: `d619f8b5b8c2b6add6856417df143a7024e59e49` (`HEAD` with Round 1 record: `ac549afa`)
- **Planner**: Role 2.1 AI Architect & Reviewer (`gemini-4-carbon-high`)
- **Target Executor**: Role 2.3 `review-fixer` (`apply-plan` mode)
- **Findings fixed in this round**: `#1` (`Important`), `#3` (`Minor`), `#4` (`Minor`), `#5` (`Minor`)
- **Non-blocking `Minor` findings left untouched (`Proposed action: none`, empty Decision cell)**: `#2` (`Debatable` — conflicts with frozen `bdd_scenarios.md` `KFHM-HP-04`), `#6` (`False positive` — every hunk in `d619f8b5` is pinned by existing doc-contract suites and `handoff.md` is immutable in Stage 3)

---

## 1. Finding-by-Finding Verification Table (`#1..#6`)

| # | Severity | Location | Assessment | Evidence (`file:line` & Approved Contract) | Proposed action |
|---|---|---|---|---|---|
| 1 | Important | `scripts/resume_context.py:complete_feature_and_rotate` (`L1859-L1886`) | `Valid` | `complete_feature_and_rotate()` builds `deduped_dirs` across `[root/.devtool, primary_root/.devtool, ledger_root/.devtool] + [root/r/.devtool for r in REPOS] + _matching_epic_worktrees` + non-slot worktrees (`L1822-L1858`) and calls `_untrack_if_ignored(devtool_dir.parent, target_file)` (`L1885`) on every candidate, running `git rm -f --cached` (`L1720-L1736`) in sibling `REPOS` checkouts, `primary_root` (when invoked from a linked worktree), and other linked worktrees — violating `CRITICAL_RULES.md §7` and Principle #2 (`tests/test_lfwh_runner_worktree_and_release_integration.py:611`, `tests/test_phase2b_cli_and_stage4.py:686`). | `fix` |
| 2 | Minor | `scripts/resume_context.py:_prioritize_state_snapshot_lines` (`L3052-L3130`) | `Debatable` | Protected `bdd_scenarios.md:36-37` (`KFHM-HP-04`) and `L155` (`KFHM-FR-02`), `task_03:129-131` (`Decisions Already Made`), and `tests/test_kfhm_resume_context_memory_integration.py:182-196,232-246,783-792` explicitly pin unprefixed bullet strings (`"- Run task_04 verification"`, `"- Implementing wave 2"`, `"- Kiểm tra bước kế tiếp 🚀"`), omission of `## ` headings, and a 4-slot `max_snap=4` tight slice (`[header0, header1, next_step, status]`) where inserting headings evicts `Repo/Task Status`. Ruled via Role 2.1 `autonomous_decisions` to preserve the approved contract. | `none` (leave Decision cell blank; NEVER `dismissed:`) |
| 3 | Minor | `scripts/resume_context.py:_WRAPPED_CONTINUATION_RE` (`L61-L63`, `L1594-L1611`) | `Valid` | `_WRAPPED_CONTINUATION_RE` only matches `\r?\n[ \t]+`, so blockquoted wrapped status items repeating `>` with indentation (`> **Status**: Draft (\n>   wrapped)` or `> - **Status**: Draft (\n>   wrapped)`) leave a dangling `>   wrapped)` line, whereas `tests/test_kfhm_resume_context_memory_integration.py:320` pins preserving `"  > nested quote\n"` after non-blockquoted `Status:` lines. | `fix` |
| 4 | Minor | `scripts/resume_context.py:_is_paused_status` (`L1222-L1243`) | `Valid` | Putting `"quota"` in substring `paused_markers` (`L1236`) and matching `r"\bstop(?:ped)?\b"` (`L1240`, where `-` is a regex `\b` boundary) false-matches non-paused progress strings (`"Implemented quota-check fix"`, `"Updated quotation parser"`, `"Fixed stop-loss calc"`, `"Working non-stop"` -> `True`). HLD `L48`, `bdd_scenarios.md:82` (`KFHM-EC-05`), and `task_03:159` specify word-bounded `stop`/`stopped` and `quota`. | `fix` |
| 5 | Minor | `scripts/observation_log_tools.py:_obs_id_lock` (`L639-L648`) & `skills/task-observer/references/observation-log.md` (`L10-L32`) | `Valid` | `<log_dir>/.obs.lock` is pinned by protected `bdd_scenarios.md:99` (`KFHM-ST-01`), `task_02:129`, and `tests/test_kfhm_observation_log_tooling_integration.py:320`, so the lock path must remain `<log_dir>/.obs.lock`. Documenting `.obs.lock` in `## Layout` and adding `.gitignore` guidance in `skills/task-observer/references/observation-log.md` (`task_05` `Allowed files`) cleanly fulfills Finding #5's documented `.gitignore` option. | `fix` |
| 6 | Minor | `skills/**` (commit `d619f8b5`) | `False positive` | Every hunk in `d619f8b5` restored exact literals pinned by pre-existing in-repo contract tests: `skills/{cross-model-review,principal-review}/SKILL.md` (`tests/test_rpe_lifecycle_and_docs.py:285`), `skills/dev-brainstorming/**` (`tests/test_fpg_english_only_text.py:34-53` `_unguarded_mirror_lines`), `skills/dev-implementation/SKILL.md:57,131` (`scripts/test_lifecycle_document_contract.py:264`, `tests/test_ohk_docs_and_acceptance.py:244`), and `skills/dev-lifecycle/SKILL.md:169-171` (`scripts/test_verifiable_handoff_text.py:144`, `scripts/test_lifecycle_document_contract.py:302,431`, caps in `tests/test_gfhs_end_to_end_acceptance.py:139-175` & `tests/test_awso_end_to_end_acceptance.py`). `.devtool/epic/kit_foundation_hygiene_and_memory/handoff.md` is immutable in Stage 3 (`orchestration-roles.md §4.4`), and `deferred:` is prohibited on `skills/**` findings. | `none` (leave Decision cell blank; NEVER `dismissed:` or `deferred:`) |

---

## 2. Exact File Edits (Role 2.3 `review-fixer`)

> **Hard Rules**:
> - Touch **ONLY** `scripts/resume_context.py`, `tests/test_kfhm_resume_context_memory_integration.py`, `skills/task-observer/references/observation-log.md`, `tests/test_kfhm_e2e_acceptance_integration.py`, and `.devtool/epic/kit_foundation_hygiene_and_memory/review_results.md` (via `record-decision`).
> - **NEVER** edit `.devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md`, `handoff.md`, `kit_foundation_hygiene_and_memory.md`, `2026-12-17-kit-foundation-hygiene-and-memory-design.md`, or `task_*.md`.
> - **NEVER** coin new `[KFHM-XX-NN]` bracketed scenario IDs in docstrings or test names (`bdd_scenarios.md` is frozen and `check_bdd_traceability.py` rejects unregistered tags).
> - **NEVER** open, grep, glob, or list `*.vi.md`.

### Edit A — `scripts/resume_context.py`

1. **Finding #3 (`_BLOCKQUOTED_WRAPPED_CONTINUATION_RE` & `_stamp_status_done_in_doc`, lines `61-64` and `1594-1615`)**:
   - Immediately below `_WRAPPED_CONTINUATION_RE` (`L61-63`), define:
     ```python
     _BLOCKQUOTED_WRAPPED_CONTINUATION_RE = (
         r"(?:\r?\n(?:>(?:[ \t]{2,}|\t)|[ \t]+)"
         r"(?![ \t]|[-*+]\s|\d+\.\s|>\s|#{1,6}\s|\*\*[^*]+\*\*:)\S[^\n\r]*)*"
     )
     ```
     *(Why `(?:>(?:[ \t]{2,}|\t)|[ \t]+)`: inside a blockquote, `> ` with a single space is column-0 of the quote block, so unindented sibling lines like `> Next callout sentence` or `> Author: Alice` have only 1 space after `>` and are NOT consumed, whereas indented blockquote continuations like `>   wrapped` or `>\twrapped` have `>= 2` spaces or a tab after `>` and ARE consumed atomically while backtrack-proof negative lookahead preserves `>   - sub note`, `>   **PIC**: ...`, `>   1. step`, `>   > nested`, and `>   ## heading`. Non-blockquoted `Status:` lines continue using `_WRAPPED_CONTINUATION_RE` so `"  > nested quote\n"` at `test_kfhm_resume_context_memory_integration.py:320` remains untouched.)*
   - In `_stamp_status_done_in_doc()` (`L1594-1611`), replace `status_patterns` with three ordered patterns separating blockquoted from non-blockquoted status lines:
     ```python
     status_patterns = (
         (
             re.compile(
                 r"^(>\s*(?:-\s*)?(?:\*\*Status(?:\*\*:\s*|:\*\*\s*)|Status:\s*))[^\n\r]*"
                 + _BLOCKQUOTED_WRAPPED_CONTINUATION_RE
                 + r"(?=\r?$)",
                 re.MULTILINE | re.IGNORECASE,
             ),
             rf"\g<1>{done_label}",
         ),
         (
             re.compile(
                 r"^((?:-\s*)?\*\*Status(?:\*\*:\s*|:\*\*\s*))[^\n\r]*"
                 + _WRAPPED_CONTINUATION_RE
                 + r"(?=\r?$)",
                 re.MULTILINE | re.IGNORECASE,
             ),
             rf"\g<1>{done_label}",
         ),
         (
             re.compile(
                 r"^(Status:\s*)[^\n\r]*" + _WRAPPED_CONTINUATION_RE + r"(?=\r?$)",
                 re.MULTILINE | re.IGNORECASE,
             ),
             rf"\g<1>{done_label}",
         ),
     )
     ```

2. **Finding #4 (`_is_paused_status`, lines `1222-1243`)**:
   - Remove bare substring `"quota"` from `paused_markers` and replace `if re.search(r"\bstop(?:ped)?\b", lowered):` with hyphen- and identifier-safe whole-word / checkpoint-token matching:
     ```python
     def _is_paused_status(status: str) -> bool:
         lowered = status.strip().lower()
         if not lowered:
             return False
         paused_markers = (
             "waiting",
             "paused",
             "pending",
             "halt",
             "blocked",
             "choice a",
             "human action",
             "circuit breaker",
             "awaiting",
         )
         if any(marker in lowered for marker in paused_markers):
             return True
         if re.search(
             r"(?<![a-z0-9_-])(?:quota_low|low_quota(?:_stop)?|low-quota|quota|stop(?:ped)?)(?![a-z0-9_-])",
             lowered,
         ):
             return True
         return bool(re.search(r"\bgate\s*[125]\b.*(?:approval|review|sign)", lowered))
     ```
     *(Preserves `True` on `"Stopped on quota_low"`, `"stop immediately"`, `"Hard STOP reached"`, `"Quota exhausted"`, `"quota_low"`, `"low_quota_stop"`, `"low-quota"`, while returning `False` on `"Implemented quota-check fix"`, `"Updated quota_check helper"`, `"Updated quotation parser"`, `"Fixed stop-loss calc"`, `"Working non-stop"`, `"Working nonstop"`, and `"unstoppable progress"`.)*

3. **Finding #1 (`complete_feature_and_rotate` active-tree guard around `_untrack_if_ignored`, lines `1859-1889`)**:
   - Immediately before `for devtool_dir in deduped_dirs:` (`L1859`), resolve the single active git working tree authorized for index mutation:
     ```python
     active_repo_root = (
         worktree_root
         if (worktree_root is not None and repo is None)
         else resolve_target_devtool_dir(root, repo).parent
     ).resolve()
     ```
   - Inside `for devtool_dir in deduped_dirs:` (`L1859-1886`), compute `can_untrack = devtool_dir.parent.resolve() == active_repo_root` and guard `_untrack_if_ignored`:
     ```python
     for devtool_dir in deduped_dirs:
         can_untrack = devtool_dir.parent.resolve() == active_repo_root
         with file_lock(devtool_dir):
             archive_dir = devtool_dir / "archive"
             for variant in slug_variants:
                 for target_file, stem, suffix in (
                     (
                         devtool_dir / "state" / f"{variant}.md",
                         f"state_{variant}_{timestamp}",
                         ".md",
                     ),
                     (
                         devtool_dir / "state" / f"{variant}.heartbeat.json",
                         f"heartbeat_{variant}_{timestamp}",
                         ".json",
                     ),
                     (
                         devtool_dir / "logs" / f"activity_{variant}.log",
                         f"activity_{variant}_{timestamp}",
                         ".log",
                     ),
                     (
                         devtool_dir / "logs" / f"events_{variant}.jsonl",
                         f"events_{variant}_{timestamp}",
                         ".jsonl",
                     ),
                 ):
                     if can_untrack:
                         _untrack_if_ignored(devtool_dir.parent, target_file)
                     _safe_archive_move(target_file, archive_dir, stem, suffix)
             render_assistant_state_rollup(devtool_dir)
             refresh_activity_stream_rollup(devtool_dir)
     ```

### Edit B — `tests/test_kfhm_resume_context_memory_integration.py` (No new `[KFHM-*]` tags!)

1. **Extend `test_kfhm_hp_05_wrapped_multiline_status_stamping_preserves_sub_bullets` (`L333-L345`)**:
   - Add blockquoted wrapped continuation assertions covering `> **Status**: Draft (\n>   wrapped callout continuation)\n>   - sub note\n> **PIC**: trananh\n> Next unindented callout line\n` and `> - **Status**: In Progress\n>\ttab-indented continuation\n> Status: Draft\n`, asserting `> **Status**: Done (2026-12-17)` replaces `>   wrapped callout continuation)` while preserving `>   - sub note`, `> **PIC**: trananh`, and `> Next unindented callout line` verbatim.
2. **Extend `test_kfhm_ec_05_paused_status_keep_pending_and_clearance_notice` (`L418-L428`)**:
   - Add `"quota_low"`, `"low_quota_stop"`, and `"low-quota mode"` to `paused_text` (`True`), and add `"Implemented quota-check fix"`, `"Updated quota_check helper"`, `"Updated quotation parser"`, `"Fixed stop-loss calc"`, and `"Working non-stop"` to `active_text` (`False`).
3. **Add `test_complete_untracks_only_active_tree_skipping_sibling_repos_and_other_worktrees(tmp_path: Path) -> None`** (plain docstring with NO `[KFHM-*]` bracketed tag):
   - **Case 1 (Sibling `REPOS` isolation)**: Under `ws = tmp_path / "ws"`, initialize two git repos `active_repo = ws / "ai-agent-tools"` and `sibling_repo = ws / "D3Nexus"` (and a nested `active_repo / "nexus"` git repo) each with `.gitignore` containing `".devtool/state/\n.devtool/logs/\n"`, force-add (`git add -f`) and commit `.devtool/state/sib_epic.md` in all three repos, then run `_run_resume(active_repo, env, "--workspace-root", str(ws), "--repo", "ai-agent-tools", "--complete", "sib_epic", "Complete active repo only", "--no-sync-title")` (and a second run directly in `active_repo` without `--repo`). Assert `active_repo` untracks `.devtool/state/sib_epic.md` (`git ls-files -- .devtool/state/` == `""`), while `sibling_repo` (`ws / "D3Nexus"`) and `active_repo / "nexus"` have **zero staged index deletions** (`git diff --cached --name-only` == `""` and `git ls-files -- .devtool/state/sib_epic.md` == `".devtool/state/sib_epic.md"`).
   - **Case 2 (Primary checkout & other linked worktree isolation when completing inside an active linked worktree)**: Initialize `primary = tmp_path / "primary_iso"` with `.gitignore` ignoring `.devtool/state/`, `.devtool/logs/`, `.devtool/archive/`, `.devtool/.memory.lock`, `.worktrees/`; create two linked worktrees `wt_active = primary / ".worktrees" / "wt_iso"` (`-b epic/wt_iso`) and `wt_other = primary / ".worktrees" / "wt_other"` (`-b epic/wt_other`); force-add and commit `.devtool/state/wt_iso.md` independently in `primary`, `wt_active`, and `wt_other`. Run `_run_resume(wt_active, env, "--complete", "wt_iso", "Complete inside wt_active", "--no-sync-title")`. Assert `wt_active` untracks `.devtool/state/wt_iso.md` (`git -C wt_active ls-files -- .devtool/state/wt_iso.md` == `""`), while BOTH `primary` and `wt_other` have **zero staged index deletions** (`git diff --cached --name-only` == `""` and `git ls-files -- .devtool/state/wt_iso.md` == `".devtool/state/wt_iso.md"`).

### Edit C — `skills/task-observer/references/observation-log.md` & `tests/test_kfhm_e2e_acceptance_integration.py` (Finding #5)

1. In `skills/task-observer/references/observation-log.md` (`L12-L32`):
   - In the ```` ```text ```` `## Layout` block (`L14-L16`), add `.obs.lock` under `observation-log/`:
     ```text
     skill-observations/
       observation-log/       # the log IS this directory: one file per observation
         .obs.lock            # ephemeral fcntl.flock file for obs-next-id / obs-close (gitignored)
         0001-short-slug.md
     ```
   - Append one sentence at the end of the paragraph following the layout fence (`L31`): `If a repository tracks skill-observations/ in Git rather than ignoring the directory, add skill-observations/observation-log/.obs.lock (or .obs.lock) to .gitignore so the ephemeral fcntl.flock file never shows up as untracked.`
   - Do **not** alter any `##` heading or the single `bash` `next_id=$(( hi + 1 ))` code fence (`L190-L198`).
2. In `tests/test_kfhm_e2e_acceptance_integration.py` (`L259-L265`):
   - Add `assert ".gitignore" in OBS_LOG_DOC.read_text(encoding="utf-8")` and `assert "skill-observations/observation-log/.obs.lock" in OBS_LOG_DOC.read_text(encoding="utf-8")` inside `test_kfhm_hp_07_d3nexus_obs_next_id_cli_docs_and_section52`.

---

## 3. Tier 1 Scoped Test, Lint, Typecheck & Doc Verification Commands

Run **strictly Tier 1 scoped checks only** (repo-wide `pytest` and `tests/e2e/` are forbidden in intermediate fix rounds):

```bash
ruff format scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py tests/test_kfhm_e2e_acceptance_integration.py
ruff check scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py tests/test_kfhm_e2e_acceptance_integration.py
ruff format --check scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py tests/test_kfhm_e2e_acceptance_integration.py
mypy scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py --ignore-missing-imports --follow-imports=silent
mypy --strict tests/test_kfhm_e2e_acceptance_integration.py
python3 skills/doc_quality_check/resources/scripts/check_document.py skills/task-observer/references/observation-log.md
python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py plan --scenarios .devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md --tasks .devtool/epic/kit_foundation_hygiene_and_memory/task_*.md
python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_resume_context_memory_integration.py tests/test_kfhm_e2e_acceptance_integration.py tests/test_task_observer_id_allocator.py scripts/test_resume_context.py tests/test_lte_lean_output.py tests/test_rsdh_state_envelope.py tests/test_lfwh_runner_worktree_and_release_integration.py
```

---

## 4. Commit & `record-decision` Commands (Role 2.3 `review-fixer`)

1. Stage and commit the code/doc/test fixes (universal commit format, **no trailer lines**):
   ```bash
   git add scripts/resume_context.py tests/test_kfhm_resume_context_memory_integration.py skills/task-observer/references/observation-log.md tests/test_kfhm_e2e_acceptance_integration.py
   git commit -m "[KIT_FOUNDATION_HYGIENE_AND_MEMORY] Fix round 1 active-tree untracking, wrapped status, paused markers, and lock docs"
   ```
2. Capture `<sha>` (`git rev-parse --short HEAD`) and record `fixed in <sha>` **ONLY** for Findings `#1`, `#3`, `#4`, and `#5` (leave non-blocking `Minor` `#2` and `#6` Decision cells completely blank — **NEVER** write `dismissed:` or `deferred:`):
   ```bash
   python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir kit_foundation_hygiene_and_memory --round 1 --finding 1 --decision "fixed in <sha>"
   python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir kit_foundation_hygiene_and_memory --round 1 --finding 3 --decision "fixed in <sha>"
   python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir kit_foundation_hygiene_and_memory --round 1 --finding 4 --decision "fixed in <sha>"
   python3 skills/dev-implementation/resources/scripts/run_external_review.py record-decision --epic-dir kit_foundation_hygiene_and_memory --round 1 --finding 5 --decision "fixed in <sha>"
   python3 skills/dev-implementation/resources/scripts/run_external_review.py check --epic-dir kit_foundation_hygiene_and_memory
   ```
3. Commit the recorded Round 1 decisions:
   ```bash
   git add .devtool/epic/kit_foundation_hygiene_and_memory/review_results.md
   git commit -m "[KIT_FOUNDATION_HYGIENE_AND_MEMORY] Record review decisions for round 1"
   ```
