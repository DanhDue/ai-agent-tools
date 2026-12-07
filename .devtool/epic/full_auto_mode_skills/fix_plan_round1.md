# Fix Plan — Cross-Model Review Round 1

- **Candidate SHA**: `f69727266d9bca5bd5b7510146faeae7d3b7bae5`
- **Epic**: `full-auto-mode-skills` (`full_auto_mode_skills`)
- **Status**: `PLANNED` (`0` halt criteria triggered; all 8 `Important` findings verified `Valid` against source and Tier-1 Spec/HLD/BDD)

## 1. Triage Evidence & Halt-Criteria Classification

None of the five halt criteria (`CRITICAL_CONFLICT`, `Debatable`/`Not shown`, `SHARED_CONTRACT_CONFLICT`, `FIX_LOOP`, `MAX_ROUNDS_CRITICAL_REMAINING`) apply to findings `#1`..`#8`: every finding is a deterministic fail-closed enforcement gap where the implementation under-enforces an invariant already mandated by the approved Design Spec, HLD, and BDD.

| # | Severity | Location | Assessment | Halt Criteria | Design Anchor | Exact Fix Specification |
|---|---|---|---|---|---|---|
| 1 | Important | `scripts/resume_context.py:1802-1878` | Valid | None | Spec §3.1 (`L234`), HLD §Module Contracts #3 (`L121`), `task_03` (`L105`), `FAM-HP-02`, `FAM-EC-02` | Remove `any(v in low for v in lower_variants)` substring matching across `.devtool/epic/<variant>/`, `.devtool/epic/`, and `docs/superpowers/specs/`; reject Stage 2 HLD overview files (resolved epic HLD docs, `<slug>.md` in `.devtool/epic/`, `*-hld`/`*-overview`, and files carrying `^## Kanban Tasks Breakdown` or `^- **Depends on epic**:`); accept only normalized slug-bound spec stems. |
| 2 | Important | `skills/dev-implementation/resources/scripts/sync_task_status.py:1542-1826` | Valid | None | Spec §4.2 (`L279-280`), HLD §Module Contracts #3 (`L125`), `task_03` (`L112-114`), `FAM-HP-02`, `FAM-FR-02` | Replace `if _branch_belongs_to_other_epic(wt_branch, allowed_branches): continue` in `_find_prereq_worktree` with strict membership `if not wt_branch or wt_branch not in allowed_branches: continue` (rejecting `refs/heads/main`, other non-epic branches, and `None`/detached HEAD), and verify `git rev-parse --verify <wt_branch>^{commit}` equals worktree `HEAD` and `receipt["repository_sha"]`. Apply symmetric branch check in `lifecycle_runner.py:_verify_prereq_worktree_certified_fallback`. |
| 3 | Important | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:2982-3169, 4379-4573, 5447-5708` | Valid | None | Spec §1.1 (`L98`), §2.1 (`L165`), HLD §Module Contracts #4 (`L129-132`), `FAM-ST-01`, `FAM-ST-02` | Do not cache `is_armed` across long external-review or persona subprocesses. Re-run `_refresh_full_auto_armed_or_halt()` (`_check_full_auto_ttl_or_halt()` then `_is_full_auto_armed()`) immediately after `run_external_review.py` (`run` + `triage`) returns, inside `_draft_fix_plan(..., full_auto_arbiter=True)` both before and after `_dispatch_persona` returns (before `record_pivot_attempt`, `log_decision`, and `fix_plan_round<N>.md` write/commit), and immediately before `_apply_code_fixes` / `_apply_aligned_fixes` / `_apply_minor_fixes`, halting without ledger mutation or code edits if disarmed mid-round. |
| 4 | Important | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:1167-1183, 1784-1800, 5316-5336, 6386-6396, 6491-6494` | Valid | None | Spec §2.1 (`L165`), §Hard-Halt (`L304`), HLD §Module Contracts #1 & #4 (`L105`, `L129`), `FAM-ST-01`, `FAM-ST-03` | Enforce TTL before every completion transition: in `_maybe_complete_full_auto_epic`, call `if self._check_full_auto_ttl_or_halt(): return False` first and require `self._is_full_auto_armed()` (never raw `_is_raw_full_auto_armed()`), propagate `False` in `_complete_post_review_gate4` (both fast-path and post-`run_gate4`) and `_run_stages` (`AWAITING_FINISH`), and enforce `fam.enforce_ttl_or_halt` + `fam.is_full_auto_armed` before `fam.complete_epic` in `run_full_auto_queue`. |
| 5 | Important | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:1196-1211, 1650-1669, 6239-6520` | Valid | None | Spec §Hard-Halt (`L305`), HLD §Module Contracts #4 (`L130`), `task_04` (`L111-113`), `FAM-ST-03` | Wrap `LifecycleRunner.run` (`self._run_stages(...)`) and `run_full_auto_queue` (including queue initialization, DAG/prereq/worktree setup, and runner instantiation) in `try ... except BaseException` blocks that perform epic-scoped armed cleanup (`is_raw_armed_for_epic` -> `enforce_ttl_or_halt` / `_halt_with_decision` / `_halt_queue_with_recovery`, with guaranteed fallback `disarm_full_auto` if state/checkpoint persistence raises a secondary error) when `not dry_run`, then re-raise the original exception. |
| 6 | Important | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:574-608, 2977-3085, 5442-5578` | Valid | None | Spec §3.3 (`L268`), HLD §Module Contracts #1 & #4 (`L109`, `L133`), `FAM-EC-03` | Persist `principal_extra_round_pending: bool = False` and `cross_model_extra_round_pending: bool = False` in `PipelineState` (set `True` and `save_state()` once Round `max_rounds` Arbiter fixes succeed; clear `False` and `save_state()` once Round `max_rounds + 1` external review run completes or hard-halts), plus durable fallback detection from `full_auto_mode.json` (`arbiter_extra_round_used`) + SHA-bound Round-`max_rounds` ledger/decision records, restoring `in_arbiter_extra_round = True` and `effective_max_rounds = max_rounds + 1` on resume for both `step_principal_review` and `step_cross_model_review`. |
| 7 | Important | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:6256-6520` | Valid | None | HLD §Goals (`L38`, `L46`), §Module Contracts #4 (`L128`, `L134`) | Handle `if dry_run:` in `run_full_auto_queue` purely read-only after `_topological_order_queue_epics` (without calling `_halt_queue_with_recovery`, `resolve_stacked_base_for_epic`, `git worktree add`, `git merge`, `git branch`, `mkdir`, `complete_epic`, or `save_state`), emit a `[DRY-RUN]` topological queue plan preview, omit `Unified Gate 5 Executive Report` / `Gate 4 PASS` / `gate5_reached` completion output, and return `0` (or `1` on read-only DAG errors). |
| 8 | Important | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:6272-6520` | Valid | None | Spec §1.2 (`L107`), §2.3 (`L224`), §4.3 (`L286`), HLD §Module Contracts #1 & #4 (`L111`, `L134`), `FAM-HP-04` | In `run_full_auto_queue` (`not dry_run`): (a) after verifying each queued slug passes `enforce_ttl_or_halt` and `is_full_auto_armed`, verify `queued_set` covers all remaining uncompleted `target_epics` (`missing_remaining = [t for t in armed_targets if t not in already_completed and t not in queued_set]`), failing closed via `_halt_queue_with_recovery(..., "INCOMPLETE_TARGET_QUEUE", ...)` if non-empty; (b) require each `runner.run()` to finish in `AWAITING_FINISH`/`COMPLETED` before `complete_epic`; and (c) verify post-loop `final_state` has `armed is False`, `disarmed_reason == "gate5_reached"`, and all `target_epics` + queued epics in `completed_epics` before emitting `Unified Gate 5 Executive Report`. |

---

## 2. Surgical Implementation Plan (Allowed Files Only)

> **Scope Guard**: Touch ONLY `scripts/resume_context.py`, `skills/dev-implementation/resources/scripts/sync_task_status.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `tests/test_fam_lifecycle_hooks.py`, and `tests/test_fam_runner_arbiter.py`. Do NOT touch `scripts/full_auto_mode.py` (recall `tests/test_fam_runner_arbiter.py:206` uses `full_auto_mode.complete_epic` during expired-fixture seeding), do NOT touch protected paths (`.agents/quality/**`, `bdd_scenarios.md`), and NEVER mint unregistered `[FAM-XX-NN]` tags in test names or docstrings.

### 2.1 Finding #1 — Explicit Slug-Bound Gate 1 Spec Resolution (`scripts/resume_context.py:1791-1878`)

1. Expand `_NON_SPEC_EPIC_FILES` (`L1791-1799`) to include `"handoff.en.md"`, `"hld.md"`, `"hld.en.md"`, `"overview.md"`, `"overview.en.md"`, `"manual_smoke_checklist.md"`, and `"manual_smoke_checklist.en.md"`, and add `_NON_SPEC_STEM_SUFFIXES = ("-decisions", "-results", "-prompt", "-notes", "-hld", "-overview", "-plan", "-tasks", "-bdd", "-handoff", "-checklist")`.
2. Add helper `_has_hld_overview_markers(md_file: Path) -> bool`:
   - Read `md_file.read_text(encoding="utf-8")` inside `try ... except OSError: return False` (returning `False` on `OSError` keeps virtual-`Path` unit probes without disk files working cleanly).
   - Return `bool(re.search(r"^##\s+Kanban Tasks Breakdown\b", text, re.MULTILINE | re.IGNORECASE) or re.search(r"^-\s*\*\*Depends on epic\*\*:", text, re.MULTILINE | re.IGNORECASE))`.
3. Add helper `_is_bound_gate1_spec_candidate(md_file: Path, norm_slug: str, *, location: str, excluded_paths: set[Path] | None = None) -> bool`:
   - Reject if `not md_file.is_file()`, `md_file.name.startswith(".")`, `low.endswith(".vi.md")`, `low.startswith(("task_", "fix_plan_", "principal_fix_proposal_"))`, or `low in _NON_SPEC_EPIC_FILES`.
   - If `excluded_paths` and `md_file in excluded_paths`: return `False`.
   - Extract `stem = md_file.name[:-6] if low.endswith(".en.md") else md_file.stem`.
   - Normalize hyphenated stem `hyph_stem = stem.lower().replace("_", "-")`; reject if `any(hyph_stem.endswith(sfx) for sfx in _NON_SPEC_STEM_SUFFIXES)`.
   - Strip optional leading `YYYY-MM-DD[-_]` via `_SUPERPOWERS_DATE_PREFIX_RE.match(stem)` -> `core = m_date.group(2) if m_date else stem`, then compute `norm_core = _load_full_auto_mode().normalize_epic_slug(core)`.
   - Match `norm_core` strictly by `location` (with **zero** substring `v in low` fallbacks):
     - `location == "epic_subdir"` (inside `.devtool/epic/<variant>/` where `fam.normalize_epic_slug(epic_dir.name) == norm_slug`): require `norm_core in {f"{norm_slug}-design", f"{norm_slug}-spec", "design", "spec"}`.
     - `location == "epic_root"` (inside `.devtool/epic/*.md`): require `norm_core in {f"{norm_slug}-design", f"{norm_slug}-spec"}`.
     - `location == "superpowers_specs"` (inside `docs/superpowers/specs/*.md`): require `norm_core in {norm_slug, f"{norm_slug}-design", f"{norm_slug}-spec"}`.
   - Return `not _has_hld_overview_markers(md_file)`.
4. Update `_has_matching_gate1_spec(roots: Sequence[Path], epic_slug: str) -> bool` (`L1802-1878`):
   - If `not norm_slug`: return `False`.
   - For each `base` in `unique_roots`:
     - In `.devtool/epic/<variant>/`: skip any `epic_dir` where `fam.normalize_epic_slug(epic_dir.name) != norm_slug`; compute `excluded = {p for stem_name in (epic_dir.name, variant, "hld", "overview") if (p := epic_docs.resolve_epic_doc(epic_dir, stem_name)) is not None}`; check `_is_bound_gate1_spec_candidate(md_file, norm_slug, location="epic_subdir", excluded_paths=excluded)`.
     - In top-level `.devtool/epic/*.md`: check `_is_bound_gate1_spec_candidate(md_file, norm_slug, location="epic_root")`.
     - In `docs/superpowers/specs/*.md`: check `_is_bound_gate1_spec_candidate(md_file, norm_slug, location="superpowers_specs")`.

---

### 2.2 Finding #2 — Strict Prerequisite Branch Membership & Branch-HEAD Receipt Certification (`skills/dev-implementation/resources/scripts/sync_task_status.py:1542-1826` & `lifecycle_runner.py:6034-6094`)

1. In `sync_task_status.py`:
   - Add `_resolve_prereq_worktree_and_branch(primary_root: Path, root: Path, p_dir: str, p_slug: str | None) -> tuple[Path, str] | None` using the existing candidate-directory scan in `_find_prereq_worktree` (`L1542-1590`), and have `_find_prereq_worktree(...) -> Path | None` return `resolved[0] if resolved is not None else None` to preserve its public return type.
   - Inside `_resolve_prereq_worktree_and_branch`, build `allowed_branches = _epic_branch_refs(p_dir)` (`|= _epic_branch_refs(p_slug)` when `p_slug` is truthy; also if `wt_slug := find_epic_slug(wt_cand, p_dir)` satisfies `_same_epic_slug(wt_slug, p_slug or p_dir)`, include `_epic_branch_refs(wt_slug)`).
   - Replace `if _branch_belongs_to_other_epic(wt_branch, allowed_branches): continue` (`L1587`) with:
     `if not wt_branch or wt_branch not in allowed_branches: continue`
     so checkouts on `refs/heads/main`, `refs/heads/develop`, `refs/heads/feature/*`, other `refs/heads/epic/*` branches, and detached `HEAD` (`wt_branch is None`) are all rejected.
   - Update `_is_gate4_receipt_certified_for_head(wt_path: Path, *, expected_branch_ref: str | None = None) -> bool` (`L1771-1799`):
     - Read `head_sha` via `git -C <wt_path> rev-parse HEAD`.
     - When `expected_branch_ref` is supplied, require `_checkout_branch(wt_path) == expected_branch_ref` AND run `git -C <wt_path> rev-parse --verify <expected_branch_ref>^{commit}`, requiring `returncode == 0` and `branch_sha == head_sha`.
     - Require `str(receipt.get("repository_sha") or "").strip() == head_sha`.
   - Update `_is_prereq_gate4_worktree_certified` (`L1801-1826`) to unpack `resolved = _resolve_prereq_worktree_and_branch(primary_root, root, p_dir, p_slug)` and pass `expected_branch_ref=wt_branch` into `_is_gate4_receipt_certified_for_head(wt_path, expected_branch_ref=wt_branch)`.
2. Symmetric fallback guard in `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:_verify_prereq_worktree_certified_fallback` (`L6034-6090`):
   - Verify `git -C <wt_path> symbolic-ref -q HEAD` is in `{f"refs/heads/epic/{v}" for v in (p_dir, p_dir.replace("_", "-"), p_dir.replace("-", "_"))}` and `git -C <wt_path> rev-parse --verify <branch_ref>^{commit}` equals `wt_head`.

---

### 2.3 Findings #3, #4, #5, #6, #7, #8 — Lifecycle Runner & Queue Coordinator Hardening (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)

#### A. Durable Extra-Round Phase State (`PipelineState`, `L574-608` — Finding #6)
1. Add two boolean fields to `PipelineState` (`L575-588`):
   - `principal_extra_round_pending: bool = False`
   - `cross_model_extra_round_pending: bool = False`
2. Hydrate both in `PipelineState.from_dict` (`L594-607`) via `bool(data.get("principal_extra_round_pending", False))` and `bool(data.get("cross_model_extra_round_pending", False))`.
3. Add `LifecycleRunner._has_pending_arbiter_extra_round(self, kind: str, max_rounds: int) -> bool`:
   - Let `is_principal = kind == "principal"`, `round_attr = "principal_round" if is_principal else "cross_model_round"`, `pending_attr = "principal_extra_round_pending" if is_principal else "cross_model_extra_round_pending"`, `stage_name = "principal_review" if is_principal else "cross_model_review"`.
   - Require `int(getattr(self.state, round_attr, 0)) == max_rounds`, `self._is_full_auto_armed()`, and `self._recorded_review_rounds(kind) <= max_rounds`.
   - If `bool(getattr(self.state, pending_attr, False))` is `True`: return `True`.
   - Durable state fallback (when `.pipeline.json` lacks the flag or was reconstructed from repo state): load `fam = _load_full_auto_module()`, `raw_fam = fam.read_full_auto_state(self.root)`, `norm_slug = fam.normalize_epic_slug(self.epic_slug)`; if `isinstance(raw_fam.get("arbiter_extra_round_used"), Mapping) and bool(raw_fam["arbiter_extra_round_used"].get(norm_slug))`:
     - Return `True` if `_decision_ledger_path` (`primary_root / ".devtool" / "state" / f"full_auto_decisions.{norm_slug}.jsonl"`) contains a decision for `stage == stage_name` and `int(rec.get("round") or 0) == max_rounds` with non-empty `applied_commit_sha`, OR if the review markdown (`principal_review.md` / `review_results.md`) records `fixed in ` under `## Round {max_rounds}`, OR if `(self.root / ".devtool" / "epic" / self.epic_slug / f"fix_plan_round{max_rounds}.md").is_file()` and `getattr(self.state, "last_verdict", "") != "FAILED"`.
   - Otherwise return `False`.
4. Add `LifecycleRunner._set_pending_arbiter_extra_round(self, kind: str, pending: bool) -> None`:
   - Set `principal_extra_round_pending` (or `cross_model_extra_round_pending`) on `self.state` when the attribute exists (or via `setattr`) and call `self.save_state()`.

#### B. TTL Enforcement Before Completion & Dynamic Armed Recheck Helpers (`L1124-1215`, `L1784-1800`, `L5316-5336` — Findings #3 & #4)
1. Add `LifecycleRunner._refresh_full_auto_armed_or_halt(self) -> tuple[bool, bool]`:
   - Call `if self._check_full_auto_ttl_or_halt(): return True, False`.
   - Return `False, self._is_full_auto_armed()`.
2. Add `LifecycleRunner._halt_on_mid_review_disarm(self, stage_label: str, round_num: int, *, halt_code: str | None = None) -> None`:
   - Invoke `self._halt_with_decision(halt_reason=halt_code or "FULL_AUTO_DISARMED", checkpoint_event="runner_halted", decision_kind="blocker", decision_reason=f"Full Auto Mode was disarmed during {stage_label} round {round_num}; stopped before autonomous arbitration or fixes.")`.
   - Note: because `self._is_raw_full_auto_armed()` is already `False` after `/full-auto-off`, `_halt_with_decision` will NOT overwrite the operator's `disarmed_reason` in `full_auto_mode.json`.
3. Replace `_maybe_complete_full_auto_epic` (`L1167-1183`) so it returns `bool` and enforces TTL **before** completion:
   - First call `if self._check_full_auto_ttl_or_halt(): return False`.
   - Next check `if not self._is_full_auto_armed(): return True` (no-op when disarmed; never call `complete_epic` via raw armed check).
   - Call `fam.complete_epic(self.root, self.epic_slug, stacked_child=stacked_child, stacked_base=stacked_base)` and return `True`.
4. Update `_complete_post_review_gate4` (`L5316-5336`):
   - At start of `_complete_post_review_gate4`: `if self._check_full_auto_ttl_or_halt(): return False`.
   - On both `if fast_ok:` and `if gate4_ok:` (after `self.run_gate4()` returns!), run `if self._check_full_auto_ttl_or_halt(): return False` **before** setting `self.state.active_stage = StageName.AWAITING_FINISH.value`, then call `if not self._maybe_complete_full_auto_epic(): return False`.
5. Update `_run_stages` at `if self.state.active_stage == StageName.AWAITING_FINISH.value:` (`L1784-1800`):
   - When `not dry_run`: if `not self._maybe_complete_full_auto_epic(): return 1` (preventing expired targets from reporting Stage 3 Gate 5 completion).

#### C. Scoped Exceptional-Exit Cleanup in `LifecycleRunner.run` (`L1196-1211`, `L1650-1669` — Finding #5)
1. Add `LifecycleRunner._cleanup_armed_on_exception(self, exc: BaseException) -> None`:
   - Return immediately if `isinstance(exc, SystemExit) and exc.code in (0, None)`.
   - Resolve `halt_code = getattr(self.state, "halt_reason", None) or "RUNNER_UNHANDLED_EXCEPTION"` and `detail = getattr(self.state, "last_error", None) or f"Unhandled {type(exc).__name__}: {exc}"`.
   - Inside `try:`: call `if self._check_full_auto_ttl_or_halt(): return`; else `if self._is_raw_full_auto_armed(): self._halt_with_decision(halt_reason=halt_code, checkpoint_event="runner_halted", decision_kind="blocker", decision_reason=detail)`.
   - Inside `except Exception:` fallback: `with contextlib.suppress(Exception):` if `self._is_raw_full_auto_armed()`, call `_load_full_auto_module().disarm_full_auto(self.root, reason=halt_code)` so `full_auto_mode.json` is guaranteed disarmed even if `save_state()` / checkpoint I/O hit a secondary `OSError`.
2. In `LifecycleRunner.run` (`L1650-1669`):
   - Wrap `rc = self._run_stages(...)` in `try ... except BaseException as exc:`: when `not dry_run`, call `self._cleanup_armed_on_exception(exc)`, then `raise`.
   - When `dry_run` is `True`, return `rc` directly without calling `_ensure_armed_failure_disarmed(rc)`.

#### D. Post-Dispatch Rechecks & Extra-Round Resume in `_draft_fix_plan`, `step_principal_review`, and `step_cross_model_review` (`L2963-3181`, `L4329-4573`, `L5433-5720` — Findings #3 & #6)
1. In `_draft_fix_plan` (`L4329-4573`) when `full_auto_arbiter` is `True`:
   - **Before** `self._dispatch_persona(...)` (`L4379`): call `halted, still_armed = self._refresh_full_auto_armed_or_halt()`; if `halted`: return `"HALTED", [], ""`; if `not still_armed`: call `self._halt_on_mid_review_disarm(stage_name, round_num, halt_code=circuit_breaker_trigger)` and return `"HALTED", ["FULL_AUTO_DISARMED"], ""`.
   - **Immediately after** `self._dispatch_persona(...)` returns (`L4386`, after `if not disp_ok: return "HALTED", [], ""`, and **before** `record_pivot_attempt`, `log_decision`, and writing/committing `fix_plan_round<N>.md`): call `halted, still_armed = self._refresh_full_auto_armed_or_halt()` again! If `halted`: return `"HALTED", [], ""`; if `not still_armed`: call `self._halt_on_mid_review_disarm(stage_name, round_num, halt_code=circuit_breaker_trigger)` and return `"HALTED", ["FULL_AUTO_DISARMED"], ""`.
2. In `step_principal_review` (`L2963-3181`):
   - At entry (`L2977-2980`), restore pending extra round:
     `in_arbiter_extra_round = self._has_pending_arbiter_extra_round("principal", max_rounds)`
     `effective_max_rounds = max_rounds + 1 if in_arbiter_extra_round else max_rounds`
   - At top of `while` loop (`L2983-2985`): `halted, was_armed = self._refresh_full_auto_armed_or_halt()`; if `halted: return False`.
   - After `self._handle_review_run_failure("principal", review_res, rounds_before)` returns `False` (`L3015`): if `in_arbiter_extra_round and round_num > max_rounds`, call `self._set_pending_arbiter_extra_round("principal", False)`.
   - Immediately after `triage` subprocess returns (`L3031`): call `halted, is_armed = self._refresh_full_auto_armed_or_halt()`; if `halted: return False`.
   - In `if cb:` (`L3036`): if `not is_armed`: if `was_armed`, call `self._halt_on_mid_review_disarm("principal_review", round_num, halt_code=cb)` and `return False`, else preserve baseline halt; if `is_armed`, before `self._apply_aligned_fixes(...)` (`L3080`) recheck `halted, still_armed = self._refresh_full_auto_armed_or_halt()` (if `halted: return False`; if `not still_armed`: `self._halt_on_mid_review_disarm("principal_review", round_num, halt_code=cb)`; `return False`), and once `_apply_aligned_fixes` succeeds, if `in_arbiter_extra_round and round_num == max_rounds`, call `self._set_pending_arbiter_extra_round("principal", True)`.
   - Before any non-clean fix action (`AUTO_PASS_FINAL_MINOR_SWEEP`, `AUTO_PASS_FINAL_SWEEP`, `AUTO_FIX_ELIGIBLE`, and before `_apply_aligned_fixes` after Arbiter `_draft_fix_plan` at `L3164`): recheck `halted, is_armed = self._refresh_full_auto_armed_or_halt()`; if `halted: return False`; if `(was_armed or in_arbiter_extra_round) and not is_armed`: call `self._halt_on_mid_review_disarm("principal_review", round_num)` and `return False`. Even on `AUTO_PASS_CLEAN`, if `in_arbiter_extra_round and not is_armed`, halt via `_halt_on_mid_review_disarm`.
3. In `step_cross_model_review` (`L5433-5720`):
   - Apply the exact same pattern:
     - At entry (`L5442-5445`): `in_arbiter_extra_round = self._has_pending_arbiter_extra_round("code", max_rounds)` and `effective_max_rounds = max_rounds + 1 if in_arbiter_extra_round else max_rounds`.
     - At top of `while` loop (`L5448-5450`): `halted, was_armed = self._refresh_full_auto_armed_or_halt()`; if `halted: return False`.
     - After `_handle_review_run_failure("code", review_res, rounds_before)` returns `False` (`L5480`): if `in_arbiter_extra_round and round_num > max_rounds`, call `self._set_pending_arbiter_extra_round("code", False)`.
     - Immediately after `triage` subprocess returns (`L5496`): `halted, is_armed = self._refresh_full_auto_armed_or_halt()`; if `halted: return False`.
     - In `if cb:` (`L5504`): if `not is_armed`: if `was_armed`, call `self._halt_on_mid_review_disarm("cross_model_review", round_num, halt_code=cb)` and `return False`, else preserve baseline halt; before `self._apply_code_fixes(...)` (`L5555`) recheck `halted, still_armed = self._refresh_full_auto_armed_or_halt()` (halting on TTL or `not still_armed`); after `run_intermediate_check()` passes (`L5576`), if `in_arbiter_extra_round and round_num == max_rounds`, call `self._set_pending_arbiter_extra_round("code", True)`.
     - On `AUTO_PASS_CLEAN` (`L5582`): if `in_arbiter_extra_round and not is_armed`, call `self._halt_on_mid_review_disarm("cross_model_review", round_num)` and `return False`.
     - On `AUTO_PASS_FINAL_MINOR_SWEEP`, `AUTO_PASS_FINAL_SWEEP`, and `AUTO_FIX_ELIGIBLE` (`L5604-5708`): if `(was_armed or in_arbiter_extra_round) and not is_armed`, call `self._halt_on_mid_review_disarm("cross_model_review", round_num)` and `return False`; also recheck `halted, still_armed = self._refresh_full_auto_armed_or_halt()` right before `_apply_code_fixes` (after `_run_quota_gate` and `_draft_fix_plan`), halting if `halted` or if `(was_armed or in_arbiter_extra_round) and not still_armed`.

#### E. Pure Read-Only `--dry-run`, Scoped Queue Exception Guard, Target Coverage, and Completion Verification in `run_full_auto_queue` (`L6239-6520` — Findings #4, #5, #7, #8)
1. **Read-Only `if dry_run:` Early Plan Return (Finding #7)**:
   - Right after validating non-empty `raw_list`, if `dry_run` is `True`:
     - Run `_topological_order_queue_epics(primary_root, raw_list)`.
     - If `order_err or not ordered_items`: print `f"\n🛑 CYCLIC_OR_BROKEN_DAG: {order_err or 'Empty topological epic queue'}\n"` and `return 1` (do **not** call `_halt_queue_with_recovery` or mutate `.devtool/state/`).
     - Read `raw_state = fam.read_full_auto_state(primary_root)` and `queue_base = str(cfg.base_branch or raw_state.get("base_branch") or "main").strip()`.
     - Print a `[DRY-RUN] Full Auto Queue Execution Plan` listing each ordered epic's `norm_slug`, `epic_dir`, planned branch `epic/<norm_slug>`, planned base (`queue_base` if 0 unlanded deps, `epic/<dep>` if 1 unlanded dep, `epic/<norm_slug>-base` if >=2 unlanded deps), and target worktree path, with **zero** Git subprocesses (`git worktree add`, `git merge`, `git branch`), **zero** directory creation, **zero** `complete_epic` / `save_state` calls, and **zero** `Unified Gate 5 Executive Report` / `gate5_reached` output, then `return 0`.
2. **Scoped Queue Exception Handler (Finding #5)**:
   - Track `current_slug = fam.normalize_epic_slug(raw_list[0]) or "full-auto"` and `queued_candidates: list[str] = list(raw_list)`.
   - Wrap the entire `not dry_run` body of `run_full_auto_queue` (including `_topological_order_queue_epics`, state reads, prereq checks, stacked base resolution, worktree creation, `factory(...)`, `runner.run(...)`, and report rendering) in `try ... except BaseException as exc:`:
     - If `not (isinstance(exc, SystemExit) and exc.code in (0, None))`: check `norm_cands = [fam.normalize_epic_slug(str(s)) for s in queued_candidates if fam.normalize_epic_slug(str(s))]`; if `any(fam.is_raw_armed_for_epic(primary_root, s) for s in norm_cands)`, run `expired, _ = fam.enforce_ttl_or_halt(primary_root, current_slug)` and if `not expired` call `_halt_queue_with_recovery(primary_root, current_slug, "RUNNER_UNHANDLED_EXCEPTION", f"Unhandled {type(exc).__name__} in Full Auto queue: {exc}", queued_epics=norm_cands)` (with fallback `fam.disarm_full_auto(primary_root, reason="RUNNER_UNHANDLED_EXCEPTION")` if `_state_envelope` raises), then `raise`.
3. **Up-Front Authorization & Remaining-Target Coverage Validation (Finding #8)**:
   - Once `ordered_items` is computed (`queued_norms = [str(it["norm_slug"]) for it in ordered_items]`, `queued_candidates = list(queued_norms)`):
     - Loop over `q_slug` in `queued_norms` up front: run `expired_halted, halt_info = fam.enforce_ttl_or_halt(primary_root, q_slug)` (printing `🛑 TTL_EXPIRED` and returning `1` if expired), then require `fam.is_full_auto_armed(primary_root, q_slug)` (returning `_halt_queue_with_recovery(primary_root, q_slug, "FULL_AUTO_NOT_ARMED", ..., queued_epics=queued_norms)` if `False`).
     - Re-read `raw_state = fam.read_full_auto_state(primary_root)`; compute `armed_targets = [fam.normalize_epic_slug(str(t)) for t in (raw_state.get("target_epics") or []) if fam.normalize_epic_slug(str(t))]`, `done_set = {fam.normalize_epic_slug(str(c)) for c in (raw_state.get("completed_epics") or []) if fam.normalize_epic_slug(str(c))}`, `queued_set = set(queued_norms)`, and `missing_remaining = [t for t in armed_targets if t not in done_set and t not in queued_set]`.
     - If `missing_remaining`: return `_halt_queue_with_recovery(primary_root, queued_norms[0], "INCOMPLETE_TARGET_QUEUE", f"Queued --epics {queued_norms} does not cover remaining armed target_epics {missing_remaining}; pass all remaining target epics or re-arm /full-auto-on for the intended scope.", queued_epics=queued_norms)`.
4. **Per-Epic & Post-Loop Completion/Auto-Disarm Verification (Findings #4 & #8)**:
   - Before recording `stacked_bases` via `fam.complete_epic` (`L6386-6395`): call `expired_halted, halt_info = fam.enforce_ttl_or_halt(primary_root, norm_slug)` (return `1` on expiry) and require `fam.is_full_auto_armed(primary_root, norm_slug)` instead of `is_raw_armed_for_epic`.
   - After `rc = runner.run(...)` (`L6488`): if `rc != 0`, return `rc`; require `runner.state.active_stage in (StageName.AWAITING_FINISH.value, StageName.COMPLETED.value)` (else return `_halt_queue_with_recovery(primary_root, norm_slug, "EPIC_NOT_GATE4_COMPLETE", ..., queued_epics=queued_norms)`); check `post_state = fam.read_full_auto_state(primary_root)` and if `norm_slug` is not yet in normalized `post_state.get("completed_epics")`, enforce `fam.enforce_ttl_or_halt(primary_root, norm_slug)` + require `fam.is_full_auto_armed(primary_root, norm_slug)` (halting with `FULL_AUTO_NOT_ARMED` if disarmed mid-run) before calling `fam.complete_epic(primary_root, norm_slug)`.
   - Before `render_unified_gate5_report` (`L6507`): enforce `fam.enforce_ttl_or_halt` across `queued_norms`, re-read `final_state = fam.read_full_auto_state(primary_root)`, and require `bool(final_targets)`, `set(final_targets) <= final_completed`, `set(queued_norms) <= final_completed`, `final_state.get("armed") is False`, and `final_state.get("disarmed_reason") == "gate5_reached"` — otherwise return `_halt_queue_with_recovery(primary_root, queued_norms[-1], "QUEUE_COMPLETION_UNVERIFIED", ..., queued_epics=queued_norms)` without emitting the Unified Gate 5 report or auto-disarm banner.

---

## 3. Scoped TDD Regression Test Cases

> **Traceability Rule**: Do NOT add any new bracketed `[FAM-XX-NN]` identifier in test names or docstrings (`bdd_scenarios.md` is frozen at 16 scenarios; `check_bdd_traceability.py` rejects unregistered tags). Keep all existing tests and module-level aliases untouched.

### 3.1 `tests/test_fam_lifecycle_hooks.py` (Findings `#1` and `#2`)
1. `test_gate1_full_auto_rejects_hld_overview_and_substring_neighbor_specs` (Finding `#1`):
   - Arm Full Auto Mode for `audio` (`d3nexus full-auto on --epics audio --base main`).
   - Seed `.devtool/epic/audio/audio.md` (HLD overview with `- **Depends on epic**: none` and `## Kanban Tasks Breakdown`), `.devtool/epic/audio/hld.md`, `.devtool/epic/audio/2026-12-08-audio-player-design.md`, and `docs/superpowers/specs/2026-12-08-audio-player-design.md`.
   - Assert `resume_context.py --gate 1 --epic audio --by full-auto --approved '[FULL-AUTO] Spec verified'` exits `2` and does NOT write `GATE_LEDGER.md`.
   - Seed `docs/superpowers/specs/audio.md` containing HLD markers (`## Kanban Tasks Breakdown`) and assert `--gate 1` still exits `2`.
   - Write bound spec `docs/superpowers/specs/2026-12-08-audio-design.md` (clean spec content) and assert `--gate 1 --epic audio --by full-auto` now exits `0`.
2. `test_stacked_check_prereqs_rejects_main_branch_and_detached_head_worktrees` (Finding `#2`):
   - Using `_setup_stacked_epics_fixture` armed for `playlist-core,album-playback`:
     - Detach `.worktrees/playlist_core` (`git -C <wt> checkout --detach HEAD`), rewrite a fresh `epic`/`PASS` `gate4_receipt.json` matching `HEAD`, and assert `sync_task_status.py check-prereqs album_playback --allow-gate4-worktree` exits `1`.
     - Check out a non-epic branch in `.worktrees/playlist_core` (e.g. `git -C <wt> checkout -B non-epic-main` or `refs/heads/develop`, plus testing a checkout on `refs/heads/main` in a secondary fixture), write a fresh `epic`/`PASS` receipt matching `HEAD`, and assert `check-prereqs album_playback --allow-gate4-worktree` exits `1`.
     - Switch `.worktrees/playlist_core` back to `epic/playlist-core` with matching receipt SHA and assert `check-prereqs album_playback --allow-gate4-worktree` exits `0`.

### 3.2 `tests/test_fam_runner_arbiter.py` (Findings `#3` through `#8`)
1. `test_fam_mid_review_disarm_blocks_arbiter_ledger_append_and_code_fixes` (Finding `#3`):
   - Test both `step_cross_model_review` and `step_principal_review`: arm `playlist-core`, trigger `disarm_full_auto(..., reason="manual_off")` inside the mocked `run_external_review.py run` subprocess (and in a second sub-case, inside Role 2.1 `_dispatch_persona` during `_draft_fix_plan`), and assert:
     - Sub-case A (disarmed during external review on `FIX_LOOP` AND on `AUTO_FIX_ELIGIBLE`): zero Role 2.1 Arbiter dispatches, zero Role 2.3 fixer dispatches, zero `full_auto_decisions.playlist-core.jsonl` entries, `active_stage == "halted"`, and `disarmed_reason == "manual_off"` preserved.
     - Sub-case B (disarmed during Role 2.1 `_dispatch_persona`): zero `pivot_counts` increments, zero `full_auto_decisions.playlist-core.jsonl` entries, no `fix_plan_round1.md` written/committed, zero Role 2.3 fixer dispatches, and `disarmed_reason == "manual_off"` preserved.
2. `test_fam_completion_enforces_ttl_before_completing_or_disarming_as_gate5` (Finding `#4`):
   - Arm `playlist-core` with an already-expired TTL (`arm_time = now - 5h, ttl_hours = 4.0`).
   - Verify both direct `runner._maybe_complete_full_auto_epic()` and `runner.run()` starting at `StageName.AWAITING_FINISH.value` return failure (`False` / `1`), transition `runner.state.active_stage == "halted"` with `halt_reason == "TTL_EXPIRED"`, disarm `full_auto_mode.json` with `disarmed_reason == "TTL_EXPIRED"` (NOT `"gate5_reached"`), and leave `completed_epics == []`.
3. `test_fam_unhandled_exceptions_in_run_stages_and_queue_init_disarm_scoped_targets` (Finding `#5`):
   - (a) Armed for `["playlist-core", "album-playback"]` (`completed_epics = ["playlist-core"]`): inject `OSError("disk read error")` inside `runner._run_stages` (or `probe_model`) for targeted `album-playback`; assert `pytest.raises(OSError)`, `full_auto_mode.json` is disarmed (`armed is False`), `completed_epics == ["playlist-core"]` is preserved, and `pending_decision.json` records partial recovery; verify the same injected `OSError` on unselected `unrelated-epic` propagates `OSError` while leaving `full_auto_mode.json` armed.
   - (b) Inject `OSError("queue init failure")` inside `run_full_auto_queue` initialization (e.g. `_topological_order_queue_epics` or `runner_factory`) for armed `album-playback`; assert `pytest.raises(OSError)` and `full_auto_mode.json` is disarmed before the exception escapes.
4. `test_fam_resume_after_round3_fix_restores_round4_verification_for_both_review_kinds` (Finding `#6`):
   - (a) Cross-Model Review: run Round 3 (`cross_model_round = 2 -> 3`) hitting `MAX_ROUNDS_CRITICAL_REMAINING` so Role 2.1 Arbiter + Role 2.3 fixer apply Round 3 fixes, then stop/interrupt before Round 4 (simulating restart by instantiating a brand-new `LifecycleRunner(root=repo, epic_slug=epic)` loading `.pipeline.json` where `cross_model_round == 3`); run `new_runner.step_cross_model_review()` with Round 4 returning `AUTO_PASS_CLEAN` and assert Round 4 runs with `--force`, passes Gate 4, transitions to `awaiting_finish`, and auto-disarms as `gate5_reached`.
   - (b) Principal Review: verify the identical Round 3 fix -> fresh `LifecycleRunner` resume -> Round 4 (`--force`) `AUTO_PASS_CLEAN` transition to `implementation`.
5. `test_fam_queue_dry_run_produces_plan_with_zero_git_or_state_mutations` (Finding `#7`):
   - Seed two independent parents + dependent child (`core_auth`, `playlist_core`, `album_playback`) in a Git repo and arm Full Auto Mode.
   - Intercept `subprocess.run` to fail if any mutating Git command (`worktree`, `merge`, `branch`, `commit`, `checkout`) executes, run `lifecycle_runner.main(["--epics", "core-auth,playlist-core,album-playback", "--base", "main", "--root", str(repo), "--dry-run"])`, and assert `rc == 0`, `[DRY-RUN]` plan output names all 3 epics in topological order, `.worktrees/` does NOT exist, no `epic/*` branches were created, `full_auto_mode.json` remains `armed is True` with `completed_epics == []`, and `Unified Gate 5 Ready` / `gate5_reached` is NOT in stdout.
6. `test_fam_queue_rejects_partial_target_subset_before_unified_gate5` (Finding `#8`):
   - Arm Full Auto Mode with `target_epics = ["alpha", "beta"]`.
   - Run `run_full_auto_queue(root=repo, epics=["alpha"], ...)` and assert `rc == 1`, `INCOMPLETE_TARGET_QUEUE` is reported, `Unified Gate 5` / `gate5_reached` is NOT printed, `beta` is not marked complete, and `full_auto_mode.json` is cleanly disarmed with `disarmed_reason == "INCOMPLETE_TARGET_QUEUE"`.
   - Also verify valid partial resume: when `alpha` is already in `completed_epics` (`completed_epics = ["alpha"]`, `armed = True` for `["alpha", "beta"]`), running `run_full_auto_queue(root=repo, epics=["beta"], ...)` covers all remaining targets, completes `beta`, auto-disarms as `gate5_reached`, and emits the Unified Gate 5 report.

---

## 4. Role 2.3 Verification & Commit Protocol (Tier 1 Scoped Only)

1. **Static & Type Gates**:
   - `ruff check scripts/resume_context.py skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_fam_lifecycle_hooks.py tests/test_fam_runner_arbiter.py`
   - `ruff check --ignore SIM114 skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
   - `ruff format --check scripts/resume_context.py skills/dev-implementation/resources/scripts/sync_task_status.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_fam_lifecycle_hooks.py tests/test_fam_runner_arbiter.py`
   - `mypy scripts/resume_context.py skills/dev-implementation/resources/scripts/sync_task_status.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_fam_lifecycle_hooks.py tests/test_fam_runner_arbiter.py --ignore-missing-imports --follow-imports=silent`
2. **Scoped Unit & Integration Suites (No repo-wide pytest or `| tail`)**:
   - `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_lifecycle_hooks.py tests/test_fam_runner_arbiter.py tests/test_fam_end_to_end_acceptance.py`
   - `python3 -m pytest -q --tb=short --maxfail=3 scripts/test_resume_context.py tests/test_gate_approval_ledger.py skills/dev-implementation/resources/scripts/test_sync_task_status.py skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py tests/test_lifecycle_runner.py`
   - `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/full-auto-mode-skills.xml tests/test_fam_state_and_ledger.py tests/test_fam_skill_contracts.py tests/test_fam_lifecycle_hooks.py tests/test_fam_runner_arbiter.py tests/test_fam_end_to_end_acceptance.py && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py tests --scenarios .devtool/epic/full_auto_mode_skills/bdd_scenarios.md --roots tests --results build/test-results/full-auto-mode-skills.xml`
3. **Commit Format**:
   - Commit strictly within the 5 allowed files above using `[FULL_AUTO_MODE_SKILLS] Fix Cross-Model Review round 1 findings` with bulleted subtask lines and **zero** trailer lines.
