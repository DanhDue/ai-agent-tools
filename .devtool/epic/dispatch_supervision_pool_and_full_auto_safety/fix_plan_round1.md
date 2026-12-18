# Fix plan: cross-model review round 1

Two read-only planners wrote the parts below. Part A covers findings 1 to 3, Part B covers findings 4 and 5. Their files do not overlap.

## Part A: findings 1, 2 and 3

## Fix plan: cross-model review round 1, findings 1, 2 and 3

### Context

Cross-model review round 1 (codex `gpt-6.1-sol`, reviewed `5df55584`, record at `7bff08aa`) returned CHANGES REQUIRED. Findings 1 and 2: recovery paths can reset a failed slot's work. Finding 3: `finalize-slot --resume-merge` can delete the Pass 1 observation journal before its audit note is committed. Round 2 is the last round, so this plan also closes every sibling path with the same defect.

Files the fixer may change: `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `tests/test_dspf_pool_slug_and_observations_integration.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`. In the two test files, only append new helpers and new test functions. Do not modify any existing test function.

### Verdicts

#### Finding 1: Valid

- `lifecycle_runner.py:4666-4671`: a reader exception or a non-Mapping result returns `None`, and the callers at `:5259-5264` and `:5317-5322` then call `init_slots`.
- The real gap is wider than reported. `_active_tasks_from_heartbeat` (`manage_worker_pool.py:362-389`) reads through `_read_json_file_safe` (`:324-334`) or `_state_envelope.read_json_safe` (`scripts/_state_envelope.py:486-502`). Both turn a corrupt or unreadable heartbeat into `{}`. The runner loop at `:4677-4682` then `continue`s past the missing entry, so a corrupt heartbeat passes the guard too.
- `init_slots` (`manage_worker_pool.py:1046-1069`, `:1104-1122`) rewrites every slot entry to `initializing`/`idle` with `preserved_failed: False` (`_default_slot_counters`, `:666-676`). That erases the failed marker. The next `sync_slot(status="working")` passes its own guard (`:1268-1282`) and runs `git reset --hard` and `git clean -fd` (`:1284-1305`).
- Sibling caller with the same gap: CLI `init` (`:3797-3812`), which the Orchestrator runs at `skills/dev-implementation/SKILL.md:135`, calls `init_slots` with no guard.
- Sibling reader with the same gap: the `sync_slot` guard (`:1268-1282`) reads the same lenient heartbeat, so a missing entry means no guard. `_emit_pool_heartbeat` (`:611-629`) also rebuilds a fresh state when its read fails, which drops every slot entry on the next write.
- Governing text: HLD `dispatch_supervision_pool_and_full_auto_safety.md:50,155`; BDD DSPF-FR-05 (`bdd_scenarios.md:160-165`, work survives "runner resume"); Task 04 Decision `task_04_...md:118`; Task 05 Decision `task_05_...md:134`.
- What the user sees today: a task fails and leaves work in slot 1. If the heartbeat is corrupt or unreadable when the run resumes, the runner reinitialises the pool and the first wave resets slot 1. The work is gone and no `SLOT_PRESERVED_FAILED` halt appears. The same happens through `manage_worker_pool.py init`, which silently clears the failed marker so that the next `sync` wipes the slot.

#### Finding 2: Valid

- `lifecycle_runner.py:4814-4833` returns at the first `not ok` result in slot order. Any later failed result keeps the `status: "working"` written at wave start (`:4757-4768`), and `_find_preserved_failed_slot` (`:4679-4682`) skips `working` entries. The DAG path (`:5061-5088`) already marks each failure, so only the batch path is wrong. Production reaches the batch path whenever `_load_dag_plan` returns `None` (`:4532-4577`).
- Sibling with the same defect: a merge failure (`:4862-4874` batch, `:5117-5131` DAG) writes `status: "idle"` with `reset_worktree=False`. The slot's committed but unmerged work is then reset on resume.
- Governing text: Task 05 Decision `:134`; BDD DSPF-FR-05; HLD `:50`.
- What the user sees today: two tasks in one batch fail, `last_error` names only slot 1, and the heartbeat shows slot 2 as `working`. After the user recovers slot 1 (`sync --slot 1 --status idle --force-reset`) and resumes, slot 2's failed work is wiped without warning. After a merge conflict, a resume silently resets the slot branch and re-runs the task.

#### Finding 3: Valid

- `manage_worker_pool.py:2874-2895`: on `--resume-merge`, `_audit_note_exists_for_task_mode` (`:2356-2384`) reads the working-tree file. A note that was appended but never committed counts as recorded, so no commit runs, and the journal is unlinked at `:2895`.
- `append_review_audit_note` (`:1626-1658`) appends and fsyncs before running `git add` and `git commit`, both with `check=True`. A crash or a failed commit leaves exactly that state.
- The next `merge_slot` calls `_reconcile_main_wt_devtool_mirrors` (`:2045`, `:1566-1578`), which runs `git checkout --` on every tracked dirty file under `.devtool/epic/<epic_dir>`. The uncommitted note is discarded.
- A record truncated by an interrupted write has no trailing newline, so the next append joins onto it. Both readers (`:2374-2377`, `audit_epic.py:572-575`) skip that line, so the committed note is unreadable and the journal is already gone.
- Governing text: Task 04 Decision `:124` (skip the append when `(task_id, mode)` exists) and `:127` (unlink strictly after `append_review_audit_note(..., commit=True)` commits); HLD `:50` ("until review_audit_notes.jsonl commits"); BDD DSPF-EC-04 (`task_04_...md:69-73`).
- What the user sees today: `finalize-slot --resume-merge` prints `ok`, but the Pass 1 observations never reach a commit. The next merge discards them, `audit_epic.py` never lists them under `### Task review observations`, `sweep-observations` has nothing to disposition, and the audit reports `HUMAN_READ_REQUIRED: no` while observations are missing.

### Root-cause rules

1. A slot may be reset or reinitialised only when one of these holds:
   - its heartbeat entry has status `idle`, `working`, `review` or `initializing` and `preserved_failed` is false;
   - it holds no dirty or unmerged work.

   A missing, unreadable or invalid entry counts as unknown. A metadata-only ghost directory (one that `_ws.ghost_reason` would reclaim) holds no work. Every failure path writes `failed`.
2. The journal goes only after the note is in a commit.

### Edits: `skills/dev-implementation/resources/scripts/manage_worker_pool.py`

**P1.** Below `ACTIVE_SLOT_STATUSES = frozenset(("working", "review"))` (`:66`), add:
```python
RESETTABLE_SLOT_STATUSES = frozenset(("idle", "working", "review", "initializing"))
```

**P2.** Directly after `_slot_has_dirty_or_unmerged_work` (`:1208-1221`), add:
```python
def _preserved_slot_block_reason(
    entry: Any, slot_path: Path, target_ref: str
) -> str | None:
    """Return why resetting `slot_path` would destroy work, or None when the reset is safe.

    The heartbeat entry must record a resettable status without `preserved_failed`; a missing,
    unreadable or invalid entry counts as unknown, so the slot must then hold no dirty or
    unmerged work. A metadata-only ghost directory holds no work.
    """
    if not slot_path.is_dir():
        return None
    status = ""
    preserved = False
    if isinstance(entry, Mapping):
        status = str(entry.get("status") or "").strip().lower()
        preserved = bool(entry.get("preserved_failed", False))
        if status in RESETTABLE_SLOT_STATUSES and not preserved:
            return None
    if status == "failed" or preserved:
        reason = "holds preserved failed work"
    elif _ws.ghost_reason(slot_path) is not None:
        return None
    else:
        reason = "has no readable heartbeat state and holds work"
    if not _slot_has_dirty_or_unmerged_work(slot_path, target_ref):
        return None
    return reason
```
The failed-slot branch behaves exactly like today's guard: no ghost skip, same work check.

**P3.** In `sync_slot`, replace the guard at `:1268-1282` (from `slot_key = f"slot-{slot}"` through the `raise PoolError(...)` block) with:
```python
    slot_key = f"slot-{slot}"
    if normalized_status in ("working", "idle") and reset_worktree and not force_reset:
        with _pool_state_lock(repo_root):
            pre_slots = _active_tasks_from_heartbeat(repo_root, epic_slug)
        block = _preserved_slot_block_reason(
            pre_slots.get(slot_key) or pre_slots.get(str(slot)),
            slot_path,
            base_ref or f"epic/{epic_slug}",
        )
        if block is not None:
            raise PoolError(
                f"SLOT_PRESERVED_FAILED: slot {block}; inspect or pass --force-reset to wipe",
                code="SLOT_PRESERVED_FAILED",
            )
```
For a failed slot the message stays byte-identical: `SLOT_PRESERVED_FAILED: slot holds preserved failed work; inspect or pass --force-reset to wipe`.

**P4.** In `init_slots`, at the first `with _pool_state_lock(repo_root):` (`:1057`), check before the ghost sweep and before any heartbeat write. Replace
```python
    with _pool_state_lock(repo_root):
        _ws.sweep_ghost_worktrees(
```
with
```python
    with _pool_state_lock(repo_root):
        existing_slots = _active_tasks_from_heartbeat(repo_root, epic_slug)
        for slot in range(1, pool_size + 1):
            slot_path = get_slot_path(repo_root, epic_dir, slot)
            block = _preserved_slot_block_reason(
                existing_slots.get(f"slot-{slot}") or existing_slots.get(str(slot)),
                slot_path,
                target_base,
            )
            if block is not None:
                raise PoolError(
                    f"SLOT_PRESERVED_FAILED: slot {slot} at {slot_path} {block}; inspect it, "
                    f"then run `sync --slot {slot} --status idle --force-reset` to wipe it before init",
                    code="SLOT_PRESERVED_FAILED",
                )
        _ws.sweep_ghost_worktrees(
```

**P5.** In `main()`, in the `init` branch (`:3797-3810`), add after `except _ws.DiskBudgetError as exc: ... return 3`:
```python
        except PoolError as exc:
            print(str(exc), file=sys.stderr)
            return 1
```

**P6.** Move the commit block out of `append_review_audit_note` (`:1607-1659`) into a helper defined just above it, and start each record on its own line:
```python
def _commit_review_audit_notes(
    main_wt: Path, epic_dir: str, epic_slug: str, task_id: str
) -> None:
    """Commit `review_audit_notes.jsonl` in main_wt when it differs from HEAD; callers hold the memory lock."""
    rel_posix = (
        Path(".devtool") / "epic" / epic_dir / "review_audit_notes.jsonl"
    ).as_posix()
    subprocess.run(
        ["git", "add", "--", rel_posix],
        cwd=main_wt,
        capture_output=True,
        text=True,
        check=True,
    )
    diff_cached = subprocess.run(
        ["git", "diff", "--cached", "--quiet", "--", rel_posix],
        cwd=main_wt,
        capture_output=True,
        check=False,
    )
    if diff_cached.returncode != 0:
        commit_msg = f"[{epic_slug.upper()}] Record review audit note for {task_id}"
        subprocess.run(
            ["git", "commit", "-m", commit_msg, "--", rel_posix],
            cwd=main_wt,
            capture_output=True,
            text=True,
            check=True,
        )
```
The body of `append_review_audit_note` under `with _devtool_memory_lock(repo_root):` becomes:
```python
    with _devtool_memory_lock(repo_root):
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        starts_mid_line = False
        if audit_path.is_file() and audit_path.stat().st_size > 0:
            with audit_path.open("rb") as existing:
                existing.seek(-1, os.SEEK_END)
                starts_mid_line = existing.read(1) != b"\n"
        with audit_path.open("a", encoding="utf-8") as handle:
            # An interrupted write can leave a truncated record; start this one on its own line.
            handle.write(("\n" if starts_mid_line else "") + line)
            handle.flush()
            os.fsync(handle.fileno())

        if commit:
            _commit_review_audit_notes(main_wt, epic_dir, epic_slug, task_id)
    return audit_path
```

**P7.** In `finalize_slot`, replace `:2872-2895` (from `audit_path_str: str | None = None` through `_unlink_pool_review_state_journal(...)`) with:
```python
    audit_path_str: str | None = None
    audit_recorded = False
    with _devtool_memory_lock(repo_root):
        already_recorded = resume_merge and _audit_note_exists_for_task_mode(
            main_wt, epic_dir, task_candidates, mode
        )
        if audit_entry is not None and not already_recorded:
            audit_path = append_review_audit_note(
                repo_root,
                main_wt,
                epic_dir,
                epic_slug,
                task_id,
                audit_entry,
                commit=True,
            )
            audit_path_str = str(audit_path)
            audit_recorded = True
        elif already_recorded:
            # A crash between append and commit leaves the note only in the working tree.
            _commit_review_audit_notes(main_wt, epic_dir, epic_slug, task_id)
            audit_path_str = str(
                main_wt / ".devtool" / "epic" / epic_dir / "review_audit_notes.jsonl"
            )

    # Unlink Pass 1 observation journal strictly AFTER durable audit commit succeeds
    _unlink_pool_review_state_journal(repo_root, epic_slug, task_candidates)
```
`_devtool_memory_lock` is reentrant, so the nested acquisition inside `append_review_audit_note` is safe. A failed `git add` or `git commit` raises `CalledProcessError`, the journal stays, and the CLI prints `finalize-slot failed: ...` and exits 1 (`:3906-3908`). Pending unrelated lines in the audit file are committed with this note, as the existing append path already does, rather than being discarded by the next merge.

### Edits: `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`

**R1.** Replace `_find_preserved_failed_slot` (`:4655-4701`) with:
```python
    def _find_preserved_failed_slot(
        self,
        pool_mod: Any,
        repo_root: Path,
        epic_branch: str,
        pool_size: int,
    ) -> tuple[int, Path, str | None, str | None] | None:
        """Return `(slot_idx, slot_path, task_id, state_note)` for a slot `init_slots` must not reset.

        A slot may be reset only when its heartbeat entry records a resettable status or it holds
        no dirty or unmerged work. An unreadable heartbeat or a missing or invalid entry counts as
        unknown; `state_note` says why the slot's state is unknown.
        """
        slots_reader = getattr(pool_mod, "_active_tasks_from_heartbeat", None)
        if not callable(slots_reader):
            return None
        read_note: str | None = None
        try:
            existing_slots: Any = slots_reader(repo_root, self.epic_slug)
        except Exception as exc:
            existing_slots = {}
            read_note = f"heartbeat unreadable: {exc}"
        if not isinstance(existing_slots, Mapping):
            existing_slots = {}
        dirty_checker = getattr(pool_mod, "_slot_has_dirty_or_unmerged_work", None)
        for slot_idx in range(1, pool_size + 1):
            raw_entry = existing_slots.get(f"slot-{slot_idx}") or existing_slots.get(
                str(slot_idx)
            )
            state_note: str | None = None
            if isinstance(raw_entry, Mapping):
                slot_status = str(raw_entry.get("status") or "").strip().lower()
                preserved_flag = bool(raw_entry.get("preserved_failed", False))
                if (
                    slot_status in ("idle", "working", "review", "initializing")
                    and not preserved_flag
                ):
                    continue
                if slot_status != "failed" and not preserved_flag:
                    state_note = f"invalid heartbeat status {slot_status!r}"
            else:
                state_note = read_note or "no heartbeat entry"
            slot_path = pool_mod.get_slot_path(repo_root, self.epic_slug, slot_idx)
            if not slot_path.is_dir():
                continue
            if (
                state_note is not None
                and _worktree_storage().ghost_reason(slot_path) is not None
            ):
                continue
            if callable(dirty_checker):
                has_work = bool(dirty_checker(slot_path, epic_branch))
            else:
                st = subprocess.run(
                    ["git", "status", "--porcelain"],
                    cwd=slot_path,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                has_work = st.returncode != 0 or bool(st.stdout.strip())
            if has_work:
                raw_tid = (
                    raw_entry.get("task_id") if isinstance(raw_entry, Mapping) else None
                )
                tid = str(raw_tid).strip() if raw_tid else None
                return slot_idx, slot_path, tid, state_note
        return None
```
With a `MagicMock` pool (`tests/test_phase3_watchdog_se12_and_c7.py:609-613`) the reader returns a non-Mapping, so every entry is unknown. Its slot directories `repo/slot_N` do not exist, so the loop continues and the function returns `None`, as before.

**R2.** Change `_halt_on_preserved_failed_slot` (`:4703-4717`) to accept the note:
```python
    def _halt_on_preserved_failed_slot(
        self,
        slot_idx: int,
        slot_path: Path,
        failed_task_id: str | None,
        state_note: str | None = None,
    ) -> None:
        """Preserve existing diagnostics and record SLOT_PRESERVED_FAILED before init_slots can wipe a dirty slot."""
        prior = (self.state.last_error or "").strip()
        slot_note = f"SLOT_PRESERVED_FAILED: slot {slot_idx} preserved: {slot_path}"
        if state_note:
            slot_note = f"{slot_note} ({state_note})"
```
Everything from `if prior:` onwards is unchanged.

**R3.** Add a method directly after `_halt_on_preserved_failed_slot`:
```python
    def _init_pool_slots(
        self,
        pool_mod: Any,
        repo_root: Path,
        epic_wt: Path,
        epic_branch: str,
        pool_size: int,
    ) -> bool:
        """Initialise pool slots unless one holds work to preserve; return False after recording why."""
        preserved = self._find_preserved_failed_slot(
            pool_mod, repo_root, epic_branch, pool_size
        )
        if preserved is not None:
            self._halt_on_preserved_failed_slot(*preserved)
            return False
        try:
            pool_mod.init_slots(
                repo_root,
                self.epic_slug,
                self.epic_slug,
                pool_size=pool_size,
                base_ref=epic_branch,
                epic_worktree_root=epic_wt,
            )
        except _worktree_storage().DiskBudgetError as exc:
            self._halt_low_disk(exc.budget, context="during worker pool init")
            return False
        except RuntimeError as exc:
            if getattr(exc, "code", None) != "SLOT_PRESERVED_FAILED":
                raise
            prior = (self.state.last_error or "").strip()
            self.state.last_error = f"{prior}; {exc}" if prior else str(exc)
            self.save_state()
            return False
        return True
```
`DiskBudgetError` subclasses `RuntimeError` (`scripts/_worktree_storage.py:114`), so its clause must stay first. In `step_implementation`, replace both blocks, from `preserved = self._find_preserved_failed_slot(` / `preserved_batch = self._find_preserved_failed_slot(` through the `except _worktree_storage().DiskBudgetError ... return False` that follows `init_slots` (`:5259-5276` and `:5317-5335`), with:
```python
            if not self._init_pool_slots(
                pool_mod, repo_root, epic_wt, epic_branch, pool_size
            ):
                return False
```
Indent the second copy one level less, to match the batch path.

**R4.** In `_run_pool_batch`, replace `:4812-4833` (from the `# Serialize merges ...` comment through the first `return False` inside `if not ok:`) with:
```python
        ordered_results = sorted(results, key=lambda item: item[0])
        # Mark every failed slot before any merge or early return, so a resume cannot reset one.
        for slot_idx, task_slug, ok in ordered_results:
            if ok:
                continue
            with self._audit_notes_lock:
                self._pending_audit_notes.pop(task_slug, None)
            slot_path = pool_mod.get_slot_path(repo_root, self.epic_slug, slot_idx)
            self._sync_slot_idle(
                pool_mod,
                repo_root,
                slot_idx,
                epic_branch,
                reset_worktree=False,
                status="failed",
                task_id=task_slug,
            )
            if (
                not self._halted_by_stop
                and self.state.active_stage != StageName.HALTED.value
            ):
                self._record_task_failure_error(task_slug, slot_path=slot_path)

        # Serialize merges into epic_wt under explicit lock; rollback & fail on error
        merge_lock = threading.Lock()
        for slot_idx, task_slug, ok in ordered_results:
            if not ok:
                return False
```
The rest of the loop body, starting at `with merge_lock:`, is unchanged. Merge order is unchanged: earlier successes still merge before the first failed slot is reached.

**R5.** In both merge-failure branches, the batch path (`:4862-4874`) and the DAG path (`:5117-5131`), add `status="failed", task_id=task_slug` to the `_sync_slot_idle(...)` call, and set:
```python
                slot_path = pool_mod.get_slot_path(repo_root, self.epic_slug, slot_idx)
                self.state.last_error = (
                    f"Slot {slot_idx} merge failed for task {task_slug}; "
                    f"slot preserved: {slot_path}"
                )
```
Keep each branch's existing `save_state()` and its `return False` (batch) or `failed = True; stop_new_launches = True; continue` (DAG).

### Regression tests

Write the tests first and run them; each one marked "fails before" must fail on `7bff08aa`. Tests call production code and use no sleeps.

#### Append to `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`

```python
def _seed_runner_epic(
    tmp_path: Path, epic: str, task_ids: list[str]
) -> tuple[Path, Path]:
    """Seed a repo whose epic worktree holds one `review_tier: skip` task per id."""
    repo = tmp_path / f"repo_{epic}"
    _init_git_repo(repo)
    _copy_dev_impl_scripts(repo)
    epic_dir = repo / ".devtool" / "epic" / epic
    features = repo / ".devtool" / "features"
    epic_dir.mkdir(parents=True, exist_ok=True)
    features.mkdir(parents=True, exist_ok=True)
    (epic_dir / f"{epic}.md").write_text(f"# {epic} HLD\n", encoding="utf-8")
    (epic_dir / "bdd_scenarios.md").write_text("# BDD\n", encoding="utf-8")
    (repo / "src").mkdir(parents=True, exist_ok=True)
    for tid in task_ids:
        (repo / "src" / f"{tid}.py").write_text("BASE = 0\n", encoding="utf-8")
        task_md = (
            f'---\nid: "{tid}"\nstatus: "todo"\npriority: "high"\n'
            f'epic: "{epic}"\nlabels: []\nreview_tier: "skip"\n---\n\n'
            f"# {tid}\n\n"
            "## Dependencies & Blockers\n\nNone.\n\n"
            f"## Files\n\nAllowed files:\n- `src/{tid}.py`\n"
        )
        (features / f"{tid}.md").write_text(task_md, encoding="utf-8")
        (epic_dir / f"{tid}.md").write_text(task_md, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"[{epic.upper()}] Seed epic")
    epic_wt = repo / ".worktrees" / epic
    _git(repo, "worktree", "add", "-b", f"epic/{epic}", str(epic_wt), "main")
    return repo, epic_wt


def _new_runner(epic_wt: Path, epic: str) -> Any:
    runner = lifecycle_runner.LifecycleRunner(root=epic_wt, epic_slug=epic)
    runner.quota_gate = lambda *_a, **_kw: 0
    return runner


def _failing_dispatch(calls: list[Path]) -> Any:
    """Return a `ModelDispatcher.dispatch` stub that leaves uncommitted work and fails."""

    def dispatch(
        self_disp: Any, cli: str, args: list[str], prompt: str
    ) -> tuple[int, str, str]:
        _ = (cli, args, prompt)
        wt = Path(self_disp.worktree_dir)
        calls.append(wt)
        (wt / "src" / "slot_work.py").write_text(
            f"WORK = {wt.name!r}\n", encoding="utf-8"
        )
        return 1, "", f"Verification row V2 failed in {wt.name} (exit 1)"

    return dispatch


def _slot_heartbeat(repo: Path, epic: str) -> dict[str, Any]:
    hb_path = repo / ".devtool" / "state" / f"{epic}.heartbeat.json"
    return dict(json.loads(hb_path.read_text(encoding="utf-8"))["slots"])
```

1. **`test_runner_resume_halts_before_init_when_failed_slot_heartbeat_is_unreadable(tmp_path, monkeypatch)`**: fails before R1 and R3.
   - Seed `epic = "demo_unreadable_hb"` with `["task_01_fail"]`, and set `slot1 = manage_worker_pool.get_slot_path(repo, epic, 1)`.
   - Before the first run, create a metadata-only ghost with `(slot1 / ".devtool" / "features" / "done").mkdir(parents=True)` and an untracked `repo / "local_notes.txt"`. This pins the ghost skip: without it, `git status` inside the ghost reads the enclosing dirty checkout and the new epic would halt.
   - First run: patch `lifecycle_runner.ModelDispatcher.dispatch` (`autospec=True`, `side_effect=_failing_dispatch(first_calls)`). Assert `not step_implementation()`, `first_calls` non-empty (a new epic still starts), `slot1/src/slot_work.py == f"WORK = {slot1.name!r}\n"` and heartbeat `slot-1.status == "failed"`.
   - Phase 1, the reader raises: build `resumed = _new_runner(...)` and keep `load_real = resumed._load_pool_module`. Use `monkeypatch.setattr(resumed, "_load_pool_module", loader)`, where `loader` calls `load_real()`, replaces `mod._active_tasks_from_heartbeat` with a function raising `OSError("simulated heartbeat read failure")`, and wraps `mod.init_slots` to append to `init_calls` before delegating. Run with a recording dispatch stub. Assert:
     - `not ok`, `init_calls == []` and no dispatch;
     - `last_error` contains `SLOT_PRESERVED_FAILED`, `simulated heartbeat read failure` and `str(slot1)`;
     - heartbeat `slot-1.status` is still `"failed"`, and the work file is intact.
   - Phase 2, the heartbeat is corrupt: run `for hb_file in repo.rglob("*.heartbeat.json"): hb_file.write_text("{not json", encoding="utf-8")`, then resume with a fresh runner and a recording stub. Assert `not ok`, no dispatch, `SLOT_PRESERVED_FAILED` in `last_error`, and the work file is intact.
2. **`test_runner_batch_marks_every_failed_slot_and_resume_keeps_the_second(tmp_path, monkeypatch)`**: fails before R4.
   - Seed `["task_01_a", "task_02_b"]`. Call `monkeypatch.setattr(runner, "_compute_parallel_batches", lambda: [list(tasks)])` to force the batch path, then run with `_failing_dispatch(calls)`.
   - Assert `not ok`, `len(calls) == 2`, heartbeat `slot-1` and `slot-2` both `status == "failed"` and `preserved_failed is True`, and `str(slot2)` in `last_error`.
   - Recover slot 1 with `manage_worker_pool.sync_slot(repo, epic, epic, 1, base_ref=f"epic/{epic}", status="idle", force_reset=True)`.
   - Resume with the same batch override and a recording stub. Assert `not ok`, no dispatch, `SLOT_PRESERVED_FAILED` and `str(slot2)` in `last_error`, and `slot2/src/slot_work.py` intact.
3. **`@pytest.mark.parametrize("scheduler", ["dag", "batch"])` `test_runner_merge_failure_marks_slot_failed_and_resume_keeps_its_commit(tmp_path, monkeypatch, scheduler)`**: fails before R5.
   - Seed `[task]` with `task = "task_01_merge"`. Patch `lifecycle_runner.LifecycleRunner._execute_single_task` at class level (`autospec=True`, as in `test_phase3_watchdog_se12_and_c7.py:673-679`) with a side effect `(self_r, task_slug, worktree_dir=None, dispatcher=None, **_kw)`. The side effect writes `src/<task>.py`, runs `_git(wt, "add", "-A")` and `_git(wt, "commit", "-q", "-m", f"[DEMO] Execute {task_slug}")`, appends `_git(wt, "rev-parse", "HEAD")` to `slot_heads`, records the task in `executed`, and returns `True`.
   - For `scheduler == "batch"`, set `_compute_parallel_batches` to `lambda: [[task]]` on each runner.
   - First runner: wrap `_load_pool_module` so that the loaded module's `merge_slot` returns `False`. Assert `not ok`, heartbeat `slot-1.status == "failed"` and `task_id == task`, and `last_error` contains both `f"merge failed for task {task}"` and `str(slot1)`.
   - Resume with a fresh runner and the real loader, still inside the class patch. Assert `not ok`, `executed == [task]`, `SLOT_PRESERVED_FAILED` in `last_error`, and `_git(slot1, "rev-parse", "HEAD") == slot_heads[0]`.

#### Append to `tests/test_dspf_pool_slug_and_observations_integration.py`

```python
_AUDIT_REL = ".devtool/epic/demo_epic/review_audit_notes.jsonl"
_PASS2_APPROVED: dict[str, Any] = {
    "task_id": "task_01",
    "pass": 2,
    "verdict": "APPROVED",
    "done_gate": "PASS",
    "blockers": [],
    "observations": [],
}


def _seed_merged_slot_awaiting_audit(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    """Merge task_01 from slot 1 with a Pass 1 observation journal, stopping before its audit note."""
    repo, main_wt, home = _init_pool_repo(tmp_path)
    _seed_tasks_in_epic(
        main_wt, epic_dir="demo_epic", epic_slug="demo-epic", task_ids=["task_01"], home=home
    )
    manage_worker_pool.init_slots(repo, "demo_epic", "demo-epic", pool_size=1)
    manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="working"
    )
    slot1 = manage_worker_pool.get_slot_path(repo, "demo_epic", 1)
    (slot1 / "src" / "task_01.py").write_text(
        "def _impl_task_01(x: int) -> int:\n    return x + 1\n", encoding="utf-8"
    )
    manage_worker_pool.sync_slot(
        repo, "demo_epic", "demo-epic", 1, task_id="task_01", status="review"
    )
    manage_worker_pool.sync_slot(
        repo,
        "demo_epic",
        "demo-epic",
        1,
        status="working",
        reset_worktree=False,
        review_payload={
            "task_id": "task_01",
            "pass": 1,
            "verdict": "CHANGES_REQUESTED",
            "done_gate": "PASS",
            "blockers": [{"id": "BLK-1", "summary": "Fix"}],
            "observations": [{"id": "OBS-1", "summary": "Keep across crash"}],
        },
    )
    journal = repo / ".devtool" / "state" / "pool_review_state" / "demo-epic" / "task_01.json"
    assert journal.is_file()
    epic_task = slot1 / ".devtool" / "epic" / "demo_epic" / "task_01.md"
    epic_task.write_text(
        epic_task.read_text(encoding="utf-8").replace('status: "in-progress"', 'status: "done"'),
        encoding="utf-8",
    )
    feature = slot1 / ".devtool" / "features" / "task_01.md"
    done_dir = slot1 / ".devtool" / "features" / "done"
    done_dir.mkdir(parents=True, exist_ok=True)
    (done_dir / "task_01.md").write_text(
        feature.read_text(encoding="utf-8").replace('status: "in-progress"', 'status: "done"'),
        encoding="utf-8",
    )
    feature.unlink()
    sidecar = slot1 / ".devtool" / "epic" / "demo_epic" / "evidence" / "pool" / "task_01.review_state.json"
    if sidecar.exists():
        sidecar.unlink()
    _git(slot1, "add", "-A", home=home)
    _git(slot1, "commit", "-q", "-m", "[DEMO-EPIC] Complete task_01", home=home)
    assert manage_worker_pool.merge_slot(
        repo, "demo_epic", "demo-epic", slot=1, task_id="task_01", epic_worktree_root=main_wt
    )
    return repo, main_wt, home, journal


def _committed_audit_records(main_wt: Path, home: Path) -> list[dict[str, Any]]:
    """Parse the audit notes committed at HEAD, skipping lines that are not JSON objects."""
    shown = subprocess.run(
        ["git", "show", f"HEAD:{_AUDIT_REL}"],
        cwd=main_wt,
        env=_git_env(home),
        capture_output=True,
        text=True,
        check=False,
    )
    if shown.returncode != 0:
        return []
    records: list[dict[str, Any]] = []
    for line in shown.stdout.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            records.append(row)
    return records


def _resume_finalize(repo: Path) -> dict[str, Any]:
    return manage_worker_pool.finalize_slot(
        repo, "demo_epic", "demo-epic", 1, "task_01",
        mode="pass2-complete", review_payload=_PASS2_APPROVED, resume_merge=True,
    )
```

4. **`test_pool_init_refuses_while_a_failed_slot_holds_work(tmp_path)`**: fails before P4 and P5.
   - Using `_init_pool_repo`, `_seed_tasks_in_epic(task_ids=["task_01"])` and `_run_pool_cli`, run: CLI `init --pool-size 1`; `sync --slot 1 --task task_01 --status working`; write `slot1/src/task_01.py = "KEEP_ME = True\n"`; `sync --slot 1 --status failed`.
   - Run CLI `init` again and assert a non-zero exit, `SLOT_PRESERVED_FAILED` in stderr, and heartbeat `slot-1` still `failed` with `preserved_failed is True`.
   - `sync --slot 1 --task task_01 --status working` is still refused, and the file is intact.
   - The remedy works: `sync --slot 1 --status idle --force-reset` exits 0, and after it `init` exits 0.
5. **`test_sync_reset_refuses_dirty_slot_when_heartbeat_entry_is_unreadable(tmp_path)`**: fails before P3.
   - Seed `task_01` and `task_02`, run `init_slots(..., pool_size=2)`, call `sync_slot(..., 1, task_id="task_01", status="working")`, and make slot 1 dirty.
   - Corrupt every heartbeat copy with `repo.rglob("*.heartbeat.json")`.
   - `pytest.raises(manage_worker_pool.PoolError, match="SLOT_PRESERVED_FAILED")` on `sync_slot(..., 1, task_id="task_01", status="working")`, and the file is intact.
   - Clean slot 2 still resets: `sync_slot(..., 2, task_id="task_02", status="working") is True`.
6. **`test_resume_merge_commits_audit_note_left_uncommitted_by_a_crash(tmp_path)`**: fails before P6 and P7.
   - After `_seed_merged_slot_awaiting_audit`, leave two notes uncommitted with `manage_worker_pool.append_review_audit_note(repo, main_wt, "demo_epic", "demo-epic", <task>, <entry>, commit=False)`. This is the exact state a crash between append and commit leaves.
   - First an unrelated `task_99` note: `{"event": "pass1_observations", "mode": "pass1-approved", "task_id": "task_99", "observations": [{"note_id": "task_99:p1:0", "origin_pass": 1, "text": "Unrelated pending note"}]}`.
   - Then this task's note: `{"event": "pass2_observations", "mode": "pass2-complete", "task_id": "task_01", "slot": 1, "observations": [{"note_id": "task_01:p1:0", "origin_pass": 1, "text": "Keep across crash"}]}`.
   - Run `_resume_finalize(repo)`. Assert:
     - `ok` and `already_merged` are both True, and the journal is gone;
     - `[(r["task_id"], r.get("mode")) for r in _committed_audit_records(main_wt, home)] == [("task_99", "pass1-approved"), ("task_01", "pass2-complete")]`;
     - `_git(main_wt, "status", "--porcelain", "--", _AUDIT_REL, home=home) == ""`.
7. **`test_resume_merge_keeps_journal_until_a_failed_audit_commit_succeeds(tmp_path)`**: the retry fails before P7.
   - After seeding, create `tmp_path / "rejecting_hooks" / "pre-commit"` containing `#!/bin/sh\nexit 1\n` with mode `0o755`, and run `_git(repo, "config", "core.hooksPath", <that dir>, home=home)`. The local setting overrides any global hooks.
   - `pytest.raises(subprocess.CalledProcessError)` around `_resume_finalize(repo)`. Then assert the journal still exists and `_committed_audit_records(...) == []`.
   - Point `core.hooksPath` at an empty `tmp_path / "no_hooks"` and call `_resume_finalize(repo)` again. Assert `ok`, the journal is gone, exactly one committed record exists, and its `note_id`s are `["task_01:p1:0"]`.
   - Record `HEAD`, then call `_resume_finalize(repo)` a third time. Assert `ok`, `audit_note_already_present is True`, `HEAD` unchanged, and still one record.
8. **`test_audit_note_append_starts_a_new_line_after_a_truncated_record(tmp_path)`**: fails before P6.
   - After seeding, write `main_wt / _AUDIT_REL` as `'{"event": "pass2_observations", "task_id": "task_01", "observ'` with no newline.
   - Run `_resume_finalize(repo)`. Assert `ok`, the journal is gone, and the committed records with `task_id == "task_01"` number exactly one, with `note_id`s `["task_01:p1:0"]`.
9. **`test_pool_init_reclaims_metadata_only_ghost_slot_in_a_dirty_checkout(tmp_path)`**: a pin that passes before and after, and fails if P2's ghost skip is missing.
   - After `_init_pool_repo` and `_seed_tasks_in_epic`, edit `repo / "README.md"` (a dirty enclosing checkout) and run `(manage_worker_pool.get_slot_path(repo, "demo_epic", 1) / ".devtool" / "features" / "done").mkdir(parents=True)`.
   - CLI `init --pool-size 1` exits 0, and the slot path's `.git` is a file.

### Same-Family Enumeration

All line numbers are at `7bff08aa`.

**Readers of slot preservation state**
- `lifecycle_runner.py:4655-4701` `_find_preserved_failed_slot`: fixed (R1).
- `manage_worker_pool.py:1268-1282` `sync_slot` guard: fixed (P3).
- `manage_worker_pool.py:362-389` `_active_tasks_from_heartbeat` and `:324-334` `_read_json_file_safe`: lenient by design and unchanged. All gates now treat a missing entry as unknown.
- `scripts/_worktree_storage.py:3894-3924` `_live_heartbeat_slot_paths`: `failed` is not a live status, but worktree-gc still protects a dirty or unmerged failed slot through its own classification. The file is outside the allowed list; see Residual 6.

**Writers of slot status**
- `init_slots` `:1046-1069,1104-1122`: fixed (P4); it no longer erases a failed marker over work.
- `sync_slot` `:1309-1545`: carries `preserved_failed`; `failed` sets it; idle with no reset keeps it; `force_reset` clears it (`:1358-1374`). Correct.
- `merge_slot` `:2108-2133`: writes idle only after a successful merge. Correct.
- `_reset_slot_heartbeat_idle` `:2387-2421`: writes idle after a resumed finalize. Correct.
- The tier2 restore in `finalize_slot` (`:2645-2651`) sets a default status and keeps counters. Correct.
- `cleanup_slots_report` `:3058-3079`: removes entries only for removed slots, and keeps dirty or unmerged slots (`:3013-3018`). Correct.
- `_emit_pool_heartbeat` `:611-629`: a failed read rebuilds the state and drops entries. Handled by the unknown rule.
- Runner `_sync_slot_idle` callers:
  - `:4819` (batch failure): fixed (R4).
  - `:5070` (DAG failure): already marks each failure.
  - `:4863` and `:5118` (merge failures): fixed (R5).

**Callers reaching `init_slots`**
- `lifecycle_runner.py:5266` and `:5325`: fixed (R3).
- CLI `manage_worker_pool.py:3799`: fixed (P5).

**Slot reset paths**
- `sync_slot` `:1284-1305`: guarded (P3).
- Runner wave starts at `:4759` and `:4997`: go through the `sync_slot` guard.
- `cleanup_slots_report` with `discard_unmerged` (`:3020-3024`): an explicit user flag. Unchanged.

**Pass 1 journal and audit file**
- Writers: `_write_pool_review_state_journal` `:409-429`, called by `sync_slot` (`:1485`) and by `finalize_slot` to re-materialise it (`:2520-2523`). Correct.
- Reader: `_read_pool_review_state_journal` `:432-445`, called by `finalize_slot` (`:2495`). Correct.
- Deleters:
  - `finalize_slot` `:2895`: fixed (P7).
  - `sync_slot` `:1362-1365`: a fresh working reset deliberately discards the journal of an aborted attempt; pinned by `test_sync_slot_fresh_working_reset_drops_stale_pass1_journal`. Unchanged.
- Audit reader: `_audit_note_exists_for_task_mode` `:2356-2384`, used only at `:2874`. It is now paired with a commit.
- Audit writers:
  - `append_review_audit_note` `:1607-1659`: fixed (P6).
  - triage-fix `:1980-1997`: `commit=True`.
  - Runner `_record_or_queue_review_audit_note` `:3085-3104`: commits inside a git repo.
  - Runner post-merge flushes `:4847-4861` and `:5102-5116`: `commit=True`; a failed commit raises.
- Reverter: `_reconcile_main_wt_devtool_mirrors` `:1548-1604`, which `merge_slot` runs at `:2045`. It is why an uncommitted note is lost, and it is now harmless because the commit happens before the unlink.
- Sidecars: `_cleanup_slot_review_state_sidecars` `:2424-2438` touches only slot sidecars, never the journal.
- CLI `finalize-slot` `:3906-3908`: catches `CalledProcessError` and exits 1, so the journal is retained.

**Locks**
- `_devtool_memory_lock` (`:276-311`) is reentrant. It serialises append and commit, `merge_slot` (`:2044`), and now the whole finalize audit block (P7).
- `_pool_state_lock` (`:315-321`) guards heartbeat reads and writes. The new `init_slots` check reads inside the same lock block that then writes.

### Before/After Trace

- **Finding 1**
  - Before: resume → the reader raises, or a corrupt heartbeat reads as `{}` → `None` → `init_slots` writes slot 1 as idle with `preserved_failed: false` → the wave start runs `sync_slot(1, working)`, whose guard reads idle → `git reset --hard` and `git clean -fd` → work lost.
  - After: resume → `_init_pool_slots` → unknown state → slot 1 is a worktree with work → `_halt_on_preserved_failed_slot(..., "heartbeat unreadable: ...")` → returns False and `init_slots` is never called. If something slips past, `init_slots` raises `SLOT_PRESERVED_FAILED` under the pool lock and the runner records it. CLI `init` exits 1, and a direct `sync` reset raises.
  - A new epic, with no heartbeat and either no slot directories or only a metadata-only ghost, starts as before.
- **Finding 2**
  - Before: two failed results → only slot 1 is marked → slot 2 stays `working` → after slot 1 is recovered, a resume wipes slot 2. A merge failure writes `idle`, so a resume resets the slot branch.
  - After: every failed result is marked `failed`, and both slot paths are named in `last_error` → a resume halts on slot 2. A merge failure writes `failed` and names the slot, so a resume halts until the slot is resolved (`finalize-slot --resume-merge` or `sync --force-reset`).
- **Finding 3**
  - Before: a crash after the append, or a failed commit, leaves the note in the working tree → `--resume-merge` sees it → no commit → the journal is unlinked → `ok` → the next merge reverts the note.
  - After: the append is still skipped (Decision `:124`), but `_commit_review_audit_notes` commits the pending file under the lock, and only then is the journal unlinked. A failed commit raises and keeps the journal. A repeat run commits nothing and changes nothing. A truncated earlier record can no longer swallow the new one.

### Convergence Options

1. **Chosen.** Apply one reset rule at every gate (runner pre-check, `init_slots`, `sync_slot`), mark every failure including merge failures, and commit before unlinking. This closes the CLI, `sync` and merge siblings, so round 2 has no unguarded reset path left to find. Cost: two small helpers and eight new tests plus one pin.
2. **The reviewer's literal fixes only, in the runner and `finalize_slot`.** This fixes findings 1–3 as reported but leaves several gaps open:
   - CLI `init` still erases failed markers;
   - `sync` still resets on an unreadable heartbeat;
   - merge-failed slots are still reset;
   - truncated records can still swallow a note.

   These are likely round-2 findings, and there is no round 3. Rejected.
3. **Preserve every dirty slot, including `working` ones.** This blocks the crash-resume auto-retry and goes beyond HLD scope, which guards only `failed` slots. It would need ESCALATE. Rejected.

For finding 3, two alternatives were rejected:
- Check `HEAD` instead of the working tree and re-append: this duplicates the working-tree line and departs from the wording of Decision `:124`.
- Commit only this task's line through index plumbing: complex, and still loses pending lines of other tasks at the next merge.

### Decision compatibility (no ESCALATE)

- P3 widens the raise condition of Task 04 Decision `:118` to unreadable state only. The failed-slot behaviour and message are unchanged, and no HLD or BDD text requires resetting a dirty slot that has no readable entry.
- P4 and R5 touch behaviour that no Decision covers. They follow the HLD intent (`:50,155`) and Task 05 `:134`.
- P7 keeps Decision `:124` (skip the append) and enforces `:127` (unlink strictly after the commit).
- No HLD, BDD or Decision text, and no existing test, needs editing.

### Existing tests that pin touched behaviour (must stay green, unedited)

- `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py::test_dspf_fr_05_failed_slot_status_preserves_last_error_and_dirty_worktree` pins the failed status, the specific `last_error` plus slot path, the CLI sync refusal and the resume halt.
- `tests/test_dspf_pool_slug_and_observations_integration.py`:
  - `test_dspf_fr_04_slug_guard_failed_slot_guard_and_merge_failed_stderr` pins the guard message and `--force-reset`.
  - `test_dspf_edge_cases_crash_journal_resume_guards_and_audit_validation` pins:
    - a crash before the append keeps the journal and the resume sets `audit_note_recorded` True;
    - the unmerged failed guard;
    - idle with no reset keeps `preserved_failed`;
    - a clean, merged failed slot resets.
  - `test_dspf_ec_04_resume_merge_recovers_pre_and_post_merge_crashes_idempotently` pins that a repeat resume leaves `HEAD` unchanged.
  - `test_dspf_hp_04_pass1_observations_preserved_across_fix_pass1` pins that the journal is removed after the commit.
  - `test_sync_slot_fresh_working_reset_drops_stale_pass1_journal` pins that a dirty `working` slot still resets, so P3 must not block valid entries.
- `tests/test_awso_worktree_gc_and_disk_guard.py`:
  - `TestAwsoWorktreeGcAndDiskGuard_Integration::test_awso_st_04_init_slots_sweeps_ghost_before_creating_slot` (a ghost with no heartbeat is reclaimed, which needs the P2 ghost skip);
  - `TestAwsoWorktreeGcAndDiskGuard_Integration::test_awso_st_07_pool_serialization_and_no_force_on_late_edit`;
  - `test_unregistered_initializing_slot_protected_in_gc_and_pool_sweep` (an `initializing` entry is resettable).
- `tests/test_phase3_watchdog_se12_and_c7.py::test_c6_se12_ready_queue_slot_scheduling_avoids_wave_barrier_idle` uses a `MagicMock` pool; R1 must return `None` there.
- `tests/test_lifecycle_runner.py` pool DAG tests pin the `init_slots` call shape and slot cleanup after success.
- These pin init, sync, finalize and append on fresh or wiped-slot pools:
  - `tests/test_phase1b_pool_and_envelopes.py`
  - `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`
  - `tests/test_trc_worker_pool_triage.py`
  - `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`
  - `tests/test_plq_worker_pool_polyglot.py`
  - `tests/test_v142_pool_and_rust_cache.py`
  - `tests/test_ohk_worktree_and_pool.py`

### Test commands (scoped; no full suite)

RED, after adding the tests and before any production edit. Expect every new test to fail except test 9:
```bash
python3 -m pytest -q --tb=short tests/test_dspf_pool_slug_and_observations_integration.py -k "pool_init_refuses or heartbeat_entry_is_unreadable or resume_merge_commits or failed_audit_commit or truncated_record or metadata_only_ghost"
python3 -m pytest -q --tb=short tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py -k "heartbeat_is_unreadable or every_failed_slot or merge_failure_marks"
```
GREEN and regression for the pool group (no short deadlines):
```bash
python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_pool_slug_and_observations_integration.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_trc_worker_pool_triage.py tests/test_phase1b_pool_and_envelopes.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_plq_worker_pool_polyglot.py tests/test_v142_pool_and_rust_cache.py tests/test_ohk_worktree_and_pool.py
```
GREEN and regression for the runner group. These have short deadlines, so run them alone with no other heavy work on the host. `test_dspf_runner_briefs_and_e2e_acceptance_integration.py` (DSPF-ST-05) has a 1.5 s reap deadline, `test_phase3_watchdog_se12_and_c7.py` a 2 s event wait, and `test_lifecycle_runner.py` a 1 s dispatch timeout case:
```bash
python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py tests/test_lifecycle_runner.py "tests/test_phase3_watchdog_se12_and_c7.py::test_c6_se12_ready_queue_slot_scheduling_avoids_wave_barrier_idle"
```
Lint and type checks:
```bash
ruff check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_dspf_pool_slug_and_observations_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py && ruff format --check tests/test_dspf_pool_slug_and_observations_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py && mypy skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_dspf_pool_slug_and_observations_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py --ignore-missing-imports --follow-imports=silent
```

### Residual risks (checked, not changed; for Role 1.0)

1. In the batch path, successful results after the first failed slot are not merged, whereas the DAG path merges them. Those slots stay `working`, and a resume resets and re-runs them. That is redone work, not lost failure evidence.
2. If `_execute_single_task` raises inside a worker thread (`:4810`, `:5063`), the slots stay `working`. A resume resets them, which is crash semantics and outside HLD scope.
3. Concurrent failing threads share `self.state.last_error`, so a specific detail can be attributed to the wrong task. Pre-existing.
4. The runner's in-memory `_pending_audit_notes` are lost if the runner crashes between a merge and the flush. The runner does not use the journal. Pre-existing.
5. **Pre-existing, separate fix needed.** An unregistered slot directory that holds real files is not a ghost, so `init_slots` keeps it and the `sync_slot` reset runs `git` there. That resolves to the enclosing repository, so a reset there can move the main checkout.
6. `scripts/_worktree_storage.py` treats `failed` as not live (`:3894-3924`). Failed slots stay protected only through the dirty and unmerged classification. The file is outside the allowed list.

## Part B: findings 4 and 5

## Fix plan — cross-model review round 1, findings 4 and 5

Base: `7bff08aa` (reviewed code `5df55584`; only `review_results.md` changed after it). All line numbers refer to `7bff08aa`.
Files the fixer may change: `scripts/agy_dispatch.py` and `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` (append only; edit no existing test). Status: PLANNED. No halt criteria.

### Finding 4 — an enabled disk floor fails open when free space cannot be measured

**Verdict: Valid.** `scripts/agy_dispatch.py:489-494` `_check_free_disk_gb` returns `(True, 0.0)` on `OSError`. Both callers read `True` as "above the floor": the preflight in `run_on_pool` (`:1996-2018`) and the 2 s watchdog in `_execute_launch` (`:1025-1044`). Nothing is logged.

**Governing lines:**
- HLD `dispatch_supervision_pool_and_full_auto_safety.md:148`.
- Spec `2026-12-18-dispatch-supervision-pool-and-full-auto-safety-design.md:171` (check before spawn and every 2.0 s; `status="low_disk"`, exit 1) and `:232` (reaction bound).
- task_03 "Decisions Already Made", `--min-free-disk` bullet.
- BDD DSPF-FR-03 (`bdd_scenarios.md:150-153`).

These lines define the result of a breach only; a failed measurement is undefined. The floor exists because floors written as prose in briefs were ignored (#2221), so skipping it silently defeats its purpose.

**What a user sees today:** a floor is set with `--min-free-disk 10` or `D3NEXUS_DISPATCH_MIN_FREE_DISK_GB=10`, and `statfs` on the checkout fails. Causes include EIO or ESTALE on a failing or network volume, EACCES on a path component, or the checkout being removed or unmounted mid-run. The worker starts anyway, the watchdog passes every later check, and neither the attempt log nor the result says the floor was never measured.

**Decision:**
- **Preflight:** fail closed on the first failed measurement. Nothing has been spawned, so the only cost is a re-dispatch.
- **Running worker:** the first failed check is tolerated and logged as `disk_check_retry: …`. `DISK_CHECK_FAILURE_LIMIT = 2` consecutive failures reap the tree, and a successful check resets the count. A persistent failure ends the worker within 2 × `disk_check_interval` + teardown, about 5.5 s at defaults. The bound for a real breach is unchanged.
- **Distinguishable result:** keep `status="low_disk"`, `exit_code=1` and the `agy-low-disk-abort=1` marker, because the floor guard did stop the dispatch. Set `reason="disk_check_failed"`, with a report line starting `disk_check_failed: cannot measure free disk at <path>`. Real low disk keeps `reason="low_disk"` and byte-identical text.
- **Unset floor** (`None`, `<= 0`, or the env variable unset): `eff_min_disk is None`, so neither the preflight nor the watchdog measures (`:964` fast path, and the `eff_min_disk is not None` guard). Unchanged.

**Consumers of `status` and `reason` (none changes behaviour):**

| Consumer | Reads | Result after the fix |
|---|---|---|
| `scripts/dev_config.py:2460-2464` `_run_dispatch` | `status` | `low_disk` → exit 1, as today |
| `scripts/dev_config.py:2753-2800` `cmd_dispatch_wave` | child exit codes | unchanged |
| `scripts/agy_dispatch.py:1807` `_record_dispatch` | `status`, `exit_code` | ledger still `low_disk`, 1 |
| `scripts/agy_dispatch.py:2282-2297` `run_on_pool` | `outcome.status == "preflight_failed"` | not matched; the outcome is returned without rotating profiles |
| `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:1170-1211` `_dispatch_via_pool` | `status`; `reason` only for `task_failure` | `low_disk` takes the generic return carrying the report text |
| `lifecycle_runner.py:2125-2160` | `status` in no_profile, model_unavailable, preflight_failed, quota_midrun | not matched |
| `scripts/token_report.py`, `scripts/host_tuning.py` | no `status` or `reason` | none |
| `skills/dev-config/SKILL.md:53` | documents `low_disk` → exit 1 | still accurate; reasons are not listed |

#### Edits — `scripts/agy_dispatch.py`

F4-1. After `DEFAULT_DISK_WATCHDOG_INTERVAL_SECONDS: float = 2.0` (`:158`) add:

```python
# Consecutive failed free-disk measurements that end a running worker; the first is only logged.
DISK_CHECK_FAILURE_LIMIT: int = 2
```

F4-2. Replace `_check_free_disk_gb` (`:489-496`) with:

```python
def _check_free_disk_gb(path: Path, floor_gb: float) -> tuple[bool, float]:
    """Return `(is_above_floor, free_gb)` for the filesystem holding `path`; raise `OSError` when unmeasurable."""
    free_gb = shutil.disk_usage(path).free / float(1024**3)
    return free_gb >= floor_gb, free_gb


def _disk_check_failed_message(path: Path, floor_gb: float, exc: OSError) -> str:
    return (
        f"disk_check_failed: cannot measure free disk at {path} for floor "
        f"{floor_gb:.2f} GiB: {exc} (agy-low-disk-abort=1)"
    )
```

F4-3. Replace `_write_preflight_low_disk_log` (`:499-515`). The low-disk log stays byte-identical, because its caller now passes the same text:

```python
def _write_preflight_low_disk_log(
    log_path: Path,
    *,
    profile_label: str,
    message: str,
) -> None:
    with contextlib.suppress(OSError):
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(
            f"dispatch-profile: {profile_label} (preflight)\n"
            f"{message}\n"
            f"agy-profile={profile_label}\n"
            "agy-low-disk-abort=1\n"
            "agy-exit=1\n",
            encoding="utf-8",
        )
```

F4-4. In `run_on_pool`, replace the `if eff_min_disk is not None:` block (`:1997-2018`) with:

```python
    if eff_min_disk is not None:
        disk_reason = "low_disk"
        try:
            disk_ok, free_gb = _check_free_disk_gb(cwd_path, eff_min_disk)
            disk_msg = (
                f"low_disk: free disk {free_gb:.2f} GiB < floor "
                f"{eff_min_disk:.2f} GiB (agy-low-disk-abort=1)"
            )
        except OSError as exc:
            disk_ok, disk_reason = False, "disk_check_failed"
            disk_msg = _disk_check_failed_message(cwd_path, eff_min_disk, exc)
        if not disk_ok:
            _write_preflight_low_disk_log(
                log_path, profile_label=binding.cli, message=disk_msg
            )
            return DispatchResult(
                status="low_disk",
                profile_used=None,
                attempts=0,
                exit_code=1,
                reason=disk_reason,
                report=[disk_msg],
                queued_seconds=0.0,
                exec_intervals=(),
            )
```

F4-5. In `_execute_launch`, add `disk_check_failures = 0` on the line after `last_disk_check_ts = start_ts` (`:998`). Then replace the whole `if eff_min_disk is not None and (now - last_disk_check_ts) >= disk_interval:` block (`:1025-1044`) with:

```python
            if eff_min_disk is not None and (now - last_disk_check_ts) >= disk_interval:
                last_disk_check_ts = now
                disk_abort: tuple[str, str] | None = None
                try:
                    disk_ok, free_gb = _check_free_disk_gb(cwd, eff_min_disk)
                except OSError as exc:
                    disk_check_failures += 1
                    if disk_check_failures >= DISK_CHECK_FAILURE_LIMIT:
                        disk_abort = (
                            "disk_check_failed",
                            _disk_check_failed_message(cwd, eff_min_disk, exc),
                        )
                    elif log_stream is not None:
                        log_stream.write_chunk(
                            "stderr",
                            f"disk_check_retry: cannot measure free disk at {cwd}: {exc} "
                            f"(failure {disk_check_failures} of {DISK_CHECK_FAILURE_LIMIT})\n",
                        )
                else:
                    disk_check_failures = 0
                    if not disk_ok:
                        disk_abort = (
                            "low_disk",
                            f"low_disk: free disk {free_gb:.2f} GiB < floor "
                            f"{eff_min_disk:.2f} GiB (agy-low-disk-abort=1)",
                        )
                if disk_abort is not None:
                    abort_kind, abort_msg = disk_abort
                    _terminate_process_group(
                        proc, log_stream=log_stream, warnings_sink=teardown_warnings
                    )
                    if stdin_thread is not None:
                        stdin_thread.join(timeout=0.5)
                    out_thread.join(timeout=1.0)
                    err_thread.join(timeout=1.0)
                    if log_stream is not None:
                        log_stream.write_chunk("stderr", f"{abort_msg}\n")
                    if abort_reason_out is not None:
                        abort_reason_out.append(abort_kind)
                    return (1, "".join(out_chunks), abort_msg)
```

F4-6. Make the same change in both result builders: `_dispatch_direct_non_pool` (`:1389-1391`, `:1414`) and `_run_leased_attempt` (`:1587-1589`, `:1632`).

```python
        is_low_disk = (
            "low_disk" in abort_reasons
            or "disk_check_failed" in abort_reasons
            or (rc == 1 and "agy-low-disk-abort=1" in err)
        )
```

and in the `DispatchResult(status="low_disk", …)` that follows: `reason="disk_check_failed" if "disk_check_failed" in abort_reasons else "low_disk",`.

### Finding 5 — transcript discovery truncates before it identifies the current conversation

**Verdict: Valid.**
- `:759-772`: the Claude loop counts the first 64 `.jsonl` entries in `scandir` order, before any mtime test.
- `:794-795`: the agy loop keeps the first 32 directories in `scandir` order, before any mtime or attribution test.
- `scandir` order is unsorted. On this host, the newest of the 613 conversations in `~/antigravity_homes/hoangcongtam690/.gemini/antigravity-cli/brain` sits at `scandir` index 260. The `lyrics-sync` slot-1 Claude project directory holds 73 transcripts.
- At the same site, `:771` counts every `.jsonl` in the cwd-keyed directory that changed after spawn, including sessions that predate the dispatch. This epic worktree's directory has 11 transcripts modified in the last two hours (orchestrator and planners).

**Governing lines:**
- HLD `:147` ("invocation-attributed agy/claude transcript mtimes").
- Spec `:169` (an attributed post-spawn `brain/<conv_id>/` that mentions `str(cwd)`, or mtime growth in `.claude/projects/<encoded_cwd>`) and `:233`.
- LCD-2 (`dispatch_supervision_pool_and_full_auto_safety.md:180-184`).
- task_03 "Decisions Already Made", bounded-snapshot bullet.
- BDD DSPF-EC-03 (`bdd_scenarios.md:55-59`).

**What a user sees today:**
- A quiet worker whose only progress signal is its own transcript is killed with `idle_stall_timeout` while it works. This happens once its root holds more than 32 conversations or more than 64 transcripts.
- A hung read-only worker dispatched into the orchestrator's worktree stays alive for as long as the orchestrator's own session keeps writing.

**Selection rule:** before `Popen`, record the entry names of each transcript root (`baseline`). A dispatch always starts a new conversation (`scripts/persona_config.py:1586-1660` passes no resume flag), so no entry that existed before spawn belongs to this worker. Each probe lists every root in full, with no cutoff, and examines only entries missing from the baseline:
- **Claude:** a `.jsonl` file with mtime ≥ spawn.
- **agy:** a directory whose latest mtime is ≥ spawn and whose head mentions `str(cwd)`. This is the frozen attribution, unchanged.

**Properties of the rule:**
- **It cannot miss the current conversation.** The worker's entry is created after the baseline is taken, and every probe lists the whole root.
- **Its cost stays bounded:**
  - At spawn: one `scandir` of names per root, at most 2 Claude directories and 4 brain roots. Measured here: 0.4 ms for 613 entries, so about 3 ms for 5,000. This runs only when idle supervision is on.
  - Each probe (only after at least 5 s of pipe silence): the same name listings. New entries only get a `stat`, plus a head read of ≤ 16 KiB for agy. Old transcripts are never stat'ed or read.
  - On this host a pooled probe lists about 900 names, roughly 0.6 ms. Today's code issues up to 64 + 2×32 `stat` calls and can still miss.
- **Sessions that existed before spawn never count.** This includes the orchestrator's live transcript in the same cwd.
- **A genuinely hung worker is still killed** with `idle_stall_timeout` (DSPF-EC-03), because it produces no new transcript entry.
- **Signal safety:** the code only reads the filesystem; it takes no lock and does no blocking wait. The SIGTERM/SIGHUP handler (`:1268-1290`) never reaches it.
- **Known residual (does not block this plan):** a session that starts after this worker, in the same cwd, cannot be told apart under the frozen attribution keys. It can delay the kill of a hung worker until that session goes quiet. It never causes a false kill. Options are in the last section.

#### Edits — `scripts/agy_dispatch.py`

F5-1. Replace `_transcript_liveness_snapshot` (`:731-815`) with these four functions. `_transcript_dir_mentions_cwd` (`:704-728`) is unchanged.

```python
def _transcript_roots(
    cwd_path: Path,
    *,
    env: Mapping[str, str],
    profile: str | None,
    real_home: Path | str | None,
) -> tuple[list[str], list[str], tuple[str, ...]]:
    """Return `(claude_dirs, brain_roots, cwd_needles)` that may hold this worker's transcripts."""
    resolved_cwd = str(cwd_path.resolve())
    raw_cwd = str(cwd_path)
    needles = (resolved_cwd,) if resolved_cwd == raw_cwd else (resolved_cwd, raw_cwd)

    # Claude Code: <CLAUDE_CONFIG_DIR or HOME/.claude>/projects/<encoded_cwd>
    claude_cfg = (env.get("CLAUDE_CONFIG_DIR") or "").strip()
    home_str = (env.get("HOME") or "").strip()
    claude_dirs: list[str] = []
    projects_base: Path | None = None
    if claude_cfg:
        projects_base = Path(claude_cfg) / "projects"
    elif home_str:
        projects_base = Path(home_str) / ".claude" / "projects"
    if projects_base is not None:
        encoded_names = {re.sub(r"[^A-Za-z0-9-]", "-", n) for n in needles}
        claude_dirs = [str(projects_base / enc) for enc in sorted(encoded_names)]

    # Antigravity: brain/<conv_id>/ under HOME and under the leased profile home.
    brain_roots: list[str] = []
    if home_str:
        h_path = Path(home_str)
        brain_roots.append(str(h_path / ".gemini" / "antigravity-cli" / "brain"))
        brain_roots.append(str(h_path / ".gemini" / "antigravity" / "brain"))
    if profile and real_home is not None:
        p_home = Path(real_home) / "antigravity_homes" / profile
        brain_roots.append(str(p_home / ".gemini" / "antigravity-cli" / "brain"))
        brain_roots.append(str(p_home / ".gemini" / "antigravity" / "brain"))
    return claude_dirs, list(dict.fromkeys(brain_roots)), needles


def _new_entries(dir_str: str, known: frozenset[str]) -> list[os.DirEntry[str]]:
    """Every entry of `dir_str` whose name is not in `known`; no cutoff, no stat."""
    try:
        with os.scandir(dir_str) as it:
            return [entry for entry in it if entry.name not in known]
    except OSError:
        return []


def _transcript_baseline(
    cwd_path: Path,
    *,
    env: Mapping[str, str],
    profile: str | None,
    real_home: Path | str | None,
) -> dict[str, frozenset[str]]:
    """Names in each transcript root before spawn; a dispatch starts a new conversation, so none is this worker's."""
    claude_dirs, brain_roots, _needles = _transcript_roots(
        cwd_path, env=env, profile=profile, real_home=real_home
    )
    return {
        root: frozenset(entry.name for entry in _new_entries(root, frozenset()))
        for root in (*claude_dirs, *brain_roots)
    }


def _transcript_liveness_snapshot(
    cwd_path: Path,
    *,
    env: Mapping[str, str],
    profile: str | None,
    real_home: Path | str | None,
    spawn_wall_ns: int,
    baseline: Mapping[str, frozenset[str]] | None = None,
) -> int:
    """Return max post-spawn mtime_ns across attributed agy brain/ or Claude project transcripts.

    Each root is listed in full; entries named in `baseline` predate the spawn and are never stat'ed or read.
    """
    claude_dirs, brain_roots, needles = _transcript_roots(
        cwd_path, env=env, profile=profile, real_home=real_home
    )
    known = baseline or {}
    max_ns = 0
    for root in claude_dirs:
        for entry in _new_entries(root, known.get(root, frozenset())):
            if not entry.name.endswith(".jsonl"):
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if st.st_mtime_ns >= spawn_wall_ns:
                max_ns = max(max_ns, st.st_mtime_ns)

    for root in brain_roots:
        for conv in _new_entries(root, known.get(root, frozenset())):
            try:
                if not conv.is_dir(follow_symlinks=False):
                    continue
                conv_st = conv.stat(follow_symlinks=False)
            except OSError:
                continue
            latest_conv_ns = conv_st.st_mtime_ns
            transcript_file = os.path.join(
                conv.path, ".system_generated", "logs", "transcript.jsonl"
            )
            with contextlib.suppress(OSError):
                t_st = os.stat(transcript_file, follow_symlinks=False)
                latest_conv_ns = max(latest_conv_ns, t_st.st_mtime_ns)
            if latest_conv_ns < spawn_wall_ns:
                continue
            if _transcript_dir_mentions_cwd(conv.path, needles):
                max_ns = max(max_ns, latest_conv_ns)

    return max_ns
```

F5-2. In `_execute_launch`, replace the two lines `use_stdin_pipe = bool(stdin_text)` and `spawn_wall_ns = time.time_ns()` (`:905-906`) with the block below. Then delete the later `eff_idle = _resolve_idle_timeout(idle_timeout_seconds, env)` (`:933`).

```python
    use_stdin_pipe = bool(stdin_text)
    eff_idle = _resolve_idle_timeout(idle_timeout_seconds, env)
    transcript_baseline = (
        _transcript_baseline(cwd, env=env, profile=profile, real_home=real_home)
        if eff_idle is not None
        else None
    )
    spawn_wall_ns = time.time_ns()
```

F5-3. In the probe call (`:1060-1066`), add `baseline=transcript_baseline,` after `spawn_wall_ns=spawn_wall_ns,`.

### Regression tests

Append to `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`, editing no existing test.
- Add `import errno` to the module imports, after `from datetime import datetime, timezone`.
- Do not add a module-level `import re`: the existing test at `:1214` imports it locally, and ruff F811 would flag the redefinition. New tests import `re` locally, as that test does.
- No test sleeps to synchronise. Stubs and the simulated other session do their own work; the tests wait only on observed conditions, with deadlines.

Run each test on the unfixed code first. Expected failures before the fix:

| Test | Before the fix | Type |
|---|---|---|
| T1 | rc 0: the launcher ran | regression |
| T2 | after about 10 s, `task_failure`/`timeout` instead of `low_disk` | regression |
| T3 | no `disk_check_retry:` line | regression |
| T4 | passes | guard |
| T5 | returns 0 | regression |
| T6 | returns 0 | regression |
| T7 | `AttributeError: _transcript_baseline` | regression |
| T8 | `Process timeout` after 8 s instead of `idle_stall_timeout` | regression |

```python
_PLENTY_OF_DISK = _DiskUsage(100 * 1024**3, 50 * 1024**3, 50 * 1024**3)


def _claude_binding(pc: ModuleType) -> Any:
    return pc.PersonaBinding(
        persona="programmer",
        alias="claude-sonnet",
        cli="claude",
        model_id="sonnet",
        effort="high",
        quota_pool="provider",
        fallback_alias=None,
        sources={"model": "cli", "effort": "cli"},
    )


def _disk_owner() -> dict[str, Any]:
    return {"repo": "repo", "epic": "disk-ep", "task": "t-disk", "slot": 1, "role": "runner"}


def _disk_floor_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path, Path]:
    for name in ("D3NEXUS_DISPATCH_MIN_FREE_DISK_GB", "D3NEXUS_IDLE_TIMEOUT_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    real_home = tmp_path / "real_home"
    real_home.mkdir()
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("work", encoding="utf-8")
    return real_home, repo, prompt_file


def _install_claude_stub(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "claude"
    stub.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")


def test_enabled_disk_floor_refuses_to_spawn_when_free_space_cannot_be_measured(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An enabled --min-free-disk floor fails closed at preflight when shutil.disk_usage raises."""
    pc, _pool, _ps, _dispatch, dc, _ht, _tr = _mods()
    real_home, repo, prompt_file = _disk_floor_workspace(tmp_path, monkeypatch)
    real_disk_usage = shutil.disk_usage
    measured: list[str] = []

    def failing_disk_usage(path: Any) -> Any:
        if Path(path).resolve() != repo.resolve():
            return real_disk_usage(path)
        measured.append(str(path))
        raise OSError(errno.EIO, "simulated statfs failure")

    monkeypatch.setattr(shutil, "disk_usage", failing_disk_usage)
    launches: list[list[str]] = []

    def recording_launcher(argv: list[str], **_kwargs: Any) -> tuple[int, str, str]:
        launches.append(list(argv))
        return 0, "done", ""

    log = tmp_path / "preflight_disk_check_failed.log"
    rc = dc._run_dispatch(
        _claude_binding(pc),
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=log,
        epic="disk-ep",
        task="t-disk",
        slot=1,
        role="runner",
        wait=0.0,
        min_free_disk_gb=5.0,
        real_home=real_home,
        fetcher=None,
        resident_probe=None,
        launcher=recording_launcher,
        preflight=None,
        extra_env=None,
    )
    out = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert launches == []
    assert measured
    assert out["status"] == "low_disk"
    assert out["reason"] == "disk_check_failed"
    assert out["attempts"] == 0
    assert out["exec_intervals"] == []
    assert out["report"][0].startswith("disk_check_failed: cannot measure free disk")
    assert "simulated statfs failure" in out["report"][0]
    log_text = log.read_text(encoding="utf-8")
    assert "disk_check_failed: cannot measure free disk" in log_text
    assert "agy-low-disk-abort=1" in log_text


def test_running_worker_is_reaped_when_free_disk_cannot_be_measured_twice_in_a_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The watchdog tolerates one failed free-disk check and reaps the worker on the second in a row."""
    pc, _pool, _ps, dispatch, _dc, _ht, _tr = _mods()
    real_home, repo, prompt_file = _disk_floor_workspace(tmp_path, monkeypatch)
    pid_file = tmp_path / "worker.pid"
    _install_claude_stub(
        tmp_path,
        monkeypatch,
        f"""import os, time
open({str(pid_file)!r}, "w").write(str(os.getpid()))
time.sleep(30)
""",
    )
    real_disk_usage = shutil.disk_usage
    failures = [0]

    def disk_usage_failing_after_start(path: Any) -> Any:
        if Path(path).resolve() != repo.resolve():
            return real_disk_usage(path)
        if not pid_file.is_file():
            return _PLENTY_OF_DISK
        failures[0] += 1
        raise OSError(errno.ESTALE, "simulated stale file handle")

    monkeypatch.setattr(shutil, "disk_usage", disk_usage_failing_after_start)
    log = tmp_path / "watchdog_disk_check_failed.log"
    res = dispatch.run_on_pool(
        _claude_binding(pc),
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=log,
        owner=_disk_owner(),
        real_home=real_home,
        min_free_disk_gb=5.0,
        disk_check_interval=0.15,
        timeout_seconds=10.0,
    )
    assert res.status == "low_disk", res.report
    assert res.reason == "disk_check_failed"
    assert res.exit_code == 1
    assert failures[0] == 2
    assert res.report[0].startswith("disk_check_failed: cannot measure free disk")
    log_text = log.read_text(encoding="utf-8")
    assert log_text.count("disk_check_retry:") == 1
    assert "agy-low-disk-abort=1" in log_text
    worker_pid = int(pid_file.read_text(encoding="utf-8").strip())
    deadline = time.monotonic() + 5.0
    while _pid_alive(worker_pid) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not _pid_alive(worker_pid), f"worker {worker_pid} survived the abort"


def test_running_worker_survives_a_single_failed_disk_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One failed free-disk check is logged and tolerated; the next successful check resets the count."""
    pc, _pool, _ps, dispatch, _dc, _ht, _tr = _mods()
    real_home, repo, prompt_file = _disk_floor_workspace(tmp_path, monkeypatch)
    pid_file = tmp_path / "worker.pid"
    release_file = tmp_path / "release"
    _install_claude_stub(
        tmp_path,
        monkeypatch,
        f"""import os, sys, time
open({str(pid_file)!r}, "w").write(str(os.getpid()))
deadline = time.monotonic() + 20
while not os.path.exists({str(release_file)!r}) and time.monotonic() < deadline:
    time.sleep(0.02)
sys.exit(0 if os.path.exists({str(release_file)!r}) else 3)
""",
    )
    real_disk_usage = shutil.disk_usage
    checks_after_start = [0]

    def disk_usage_failing_once(path: Any) -> Any:
        if Path(path).resolve() != repo.resolve():
            return real_disk_usage(path)
        if not pid_file.is_file():
            return _PLENTY_OF_DISK
        checks_after_start[0] += 1
        if checks_after_start[0] == 1:
            raise OSError(errno.EIO, "simulated transient statfs failure")
        release_file.touch()
        return _PLENTY_OF_DISK

    monkeypatch.setattr(shutil, "disk_usage", disk_usage_failing_once)
    log = tmp_path / "watchdog_disk_check_retry.log"
    res = dispatch.run_on_pool(
        _claude_binding(pc),
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=log,
        owner=_disk_owner(),
        real_home=real_home,
        min_free_disk_gb=5.0,
        disk_check_interval=0.15,
        timeout_seconds=15.0,
    )
    assert res.status == "ok", res.report
    assert res.exit_code == 0
    assert checks_after_start[0] >= 2
    log_text = log.read_text(encoding="utf-8")
    assert log_text.count("disk_check_retry:") == 1
    assert "simulated transient statfs failure" in log_text
    assert "agy-low-disk-abort=1" not in log_text


def test_unset_disk_floor_never_measures_free_space(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a floor, neither the preflight nor the watchdog calls shutil.disk_usage."""
    pc, _pool, _ps, dispatch, _dc, _ht, _tr = _mods()
    real_home, repo, prompt_file = _disk_floor_workspace(tmp_path, monkeypatch)
    real_disk_usage = shutil.disk_usage
    measured: list[str] = []

    def failing_disk_usage(path: Any) -> Any:
        if Path(path).resolve() != repo.resolve():
            return real_disk_usage(path)
        measured.append(str(path))
        raise OSError(errno.EIO, "must not be measured")

    monkeypatch.setattr(shutil, "disk_usage", failing_disk_usage)
    res = dispatch.run_on_pool(
        _claude_binding(pc),
        "write",
        prompt_file=prompt_file,
        cwd=repo,
        log=tmp_path / "no_floor.log",
        owner=_disk_owner(),
        real_home=real_home,
        launcher=lambda argv, **_kwargs: (0, "done", ""),
    )
    assert res.status == "ok", res.report
    holder: list[subprocess.Popen[str] | None] = [None]
    rc, out, err = dispatch._execute_launch(
        [sys.executable, "-c", "print('done')"],
        cwd=repo,
        env=dict(os.environ),
        stdin_text="",
        profile=None,
        via_ag_run=False,
        launcher=None,
        active_proc_holder=holder,
        timeout_seconds=10.0,
        idle_timeout_seconds=5.0,
        min_free_disk_gb=0.0,
        disk_check_interval=0.05,
    )
    assert rc == 0, err
    assert "done" in out
    assert measured == []


def test_transcript_liveness_finds_the_active_claude_session_past_the_first_64_transcripts(
    tmp_path: Path,
) -> None:
    """The active Claude transcript counts wherever directory order places it among older ones."""
    import re

    _pc, _pool, _ps, dispatch, _dc, _ht, _tr = _mods()
    ws = tmp_path / "ws"
    ws.mkdir()
    fake_home = tmp_path / "home"
    encoded = re.sub(r"[^A-Za-z0-9-]", "-", str(ws.resolve()))
    session_dir = fake_home / ".claude" / "projects" / encoded
    session_dir.mkdir(parents=True)
    spawn_ns = time.time_ns()
    old_ns = spawn_ns - 3600 * 10**9
    for i in range(100):
        old = session_dir / f"old-{i:03d}.jsonl"
        old.write_text("{}", encoding="utf-8")
        os.utime(old, ns=(old_ns, old_ns))
    in_dir_order = [e.name for e in os.scandir(session_dir) if e.name.endswith(".jsonl")]
    active_ns = spawn_ns + 10**9
    os.utime(session_dir / in_dir_order[-1], ns=(active_ns, active_ns))
    tr_ns = dispatch._transcript_liveness_snapshot(
        ws,
        env={"HOME": str(fake_home)},
        profile=None,
        real_home=fake_home,
        spawn_wall_ns=spawn_ns,
    )
    assert tr_ns == active_ns


def test_transcript_liveness_finds_the_active_agy_conversation_past_the_first_32_conversations(
    tmp_path: Path,
) -> None:
    """The active attributed agy conversation counts wherever directory order places it among older ones."""
    _pc, _pool, _ps, dispatch, _dc, _ht, _tr = _mods()
    ws = tmp_path / "ws"
    ws.mkdir()
    fake_home = tmp_path / "home"
    brain = fake_home / ".gemini" / "antigravity-cli" / "brain"
    spawn_ns = time.time_ns()
    old_ns = spawn_ns - 3600 * 10**9
    for i in range(40):
        conv = brain / f"conv-{i:03d}"
        transcript = conv / ".system_generated" / "logs" / "transcript.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text(json.dumps({"cwd": str(ws.resolve())}), encoding="utf-8")
        os.utime(transcript, ns=(old_ns, old_ns))
        os.utime(conv, ns=(old_ns, old_ns))
    in_dir_order = [e.name for e in os.scandir(brain) if e.is_dir(follow_symlinks=False)]
    active_ns = spawn_ns + 10**9
    active = brain / in_dir_order[-1] / ".system_generated" / "logs" / "transcript.jsonl"
    os.utime(active, ns=(active_ns, active_ns))
    tr_ns = dispatch._transcript_liveness_snapshot(
        ws,
        env={"HOME": str(fake_home)},
        profile=None,
        real_home=fake_home,
        spawn_wall_ns=spawn_ns,
    )
    assert tr_ns == active_ns


def test_transcript_liveness_ignores_sessions_that_existed_before_the_worker_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Transcripts present before spawn never count and are never read, even while they change."""
    import re

    _pc, _pool, _ps, dispatch, _dc, _ht, _tr = _mods()
    ws = tmp_path / "ws"
    ws.mkdir()
    fake_home = tmp_path / "home"
    env = {"HOME": str(fake_home)}
    cwd_line = json.dumps({"cwd": str(ws.resolve())})
    encoded = re.sub(r"[^A-Za-z0-9-]", "-", str(ws.resolve()))
    session_dir = fake_home / ".claude" / "projects" / encoded
    session_dir.mkdir(parents=True)
    orchestrator = session_dir / "orchestrator.jsonl"
    orchestrator.write_text("{}", encoding="utf-8")
    brain = fake_home / ".gemini" / "antigravity-cli" / "brain"
    ide_transcript = brain / "ide-conv" / ".system_generated" / "logs" / "transcript.jsonl"
    ide_transcript.parent.mkdir(parents=True)
    ide_transcript.write_text(cwd_line, encoding="utf-8")

    baseline = dispatch._transcript_baseline(ws, env=env, profile=None, real_home=fake_home)
    spawn_ns = time.time_ns()
    later_ns = spawn_ns + 2 * 10**9
    os.utime(orchestrator, ns=(later_ns, later_ns))
    os.utime(ide_transcript, ns=(later_ns, later_ns))
    os.utime(brain / "ide-conv", ns=(later_ns, later_ns))
    inspected: list[str] = []
    real_mentions = dispatch._transcript_dir_mentions_cwd

    def recording_mentions(dir_str: str, needles: tuple[str, ...]) -> bool:
        inspected.append(os.path.basename(dir_str))
        return bool(real_mentions(dir_str, needles))

    monkeypatch.setattr(dispatch, "_transcript_dir_mentions_cwd", recording_mentions)

    def snapshot() -> int:
        return int(
            dispatch._transcript_liveness_snapshot(
                ws,
                env=env,
                profile=None,
                real_home=fake_home,
                spawn_wall_ns=spawn_ns,
                baseline=baseline,
            )
        )

    assert snapshot() == 0
    assert inspected == []

    worker_ns = spawn_ns + 10**9
    worker = session_dir / "worker.jsonl"
    worker.write_text("{}", encoding="utf-8")
    os.utime(worker, ns=(worker_ns, worker_ns))
    assert snapshot() == worker_ns

    agy_ns = spawn_ns + 3 * 10**9
    agy_transcript = brain / "worker-conv" / ".system_generated" / "logs" / "transcript.jsonl"
    agy_transcript.parent.mkdir(parents=True)
    agy_transcript.write_text(cwd_line, encoding="utf-8")
    os.utime(agy_transcript, ns=(agy_ns, agy_ns))
    os.utime(brain / "worker-conv", ns=(agy_ns, agy_ns))
    assert snapshot() == agy_ns
    assert inspected == ["worker-conv"]


def test_hung_worker_is_reaped_while_an_older_session_in_the_same_cwd_keeps_writing(
    tmp_path: Path,
) -> None:
    """A transcript that predates the worker cannot keep a hung worker alive."""
    import re

    _pc, _pool, _ps, dispatch, _dc, _ht, _tr = _mods()
    ws = tmp_path / "ws"
    ws.mkdir()
    fake_home = tmp_path / "home"
    encoded = re.sub(r"[^A-Za-z0-9-]", "-", str(ws.resolve()))
    session_dir = fake_home / ".claude" / "projects" / encoded
    session_dir.mkdir(parents=True)
    other_session = session_dir / "orchestrator.jsonl"
    other_session.write_text("{}", encoding="utf-8")
    other_writer = subprocess.Popen(
        [
            sys.executable,
            "-c",
            """import os, sys, time
end = time.monotonic() + 20
while time.monotonic() < end:
    os.utime(sys.argv[1])
    time.sleep(0.05)
""",
            str(other_session),
        ],
        start_new_session=True,
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in (
            "D3NEXUS_IDLE_TIMEOUT_SECONDS",
            "D3NEXUS_DISPATCH_MIN_FREE_DISK_GB",
            "CLAUDE_CONFIG_DIR",
        )
    }
    env["HOME"] = str(fake_home)
    holder: list[subprocess.Popen[str] | None] = [None]
    try:
        rc, _out, err = dispatch._execute_launch(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            cwd=ws,
            env=env,
            stdin_text="",
            profile=None,
            via_ag_run=False,
            launcher=None,
            active_proc_holder=holder,
            timeout_seconds=8.0,
            idle_timeout_seconds=0.8,
            liveness_poll_interval=0.25,
        )
    finally:
        other_writer.kill()
        other_writer.wait(timeout=5)
    assert rc == 124
    assert err.startswith("idle_stall_timeout:"), err
```

### Sibling sweep (every reader, writer, lock and caller of the touched state)

**Disk floor:**
- `agy_dispatch.py:467-486` `_resolve_min_free_disk_gb`: reviewed, not changed. An unparseable or non-finite value disables the floor, the same way `_resolve_idle_timeout` (`:431-450`) handles its variable. The HLD defines only `None` and `<= 0` as disabled. This is a configuration-parsing case, not a measurement error. Raised as an observation in the last section.
- `agy_dispatch.py:489-496`, `:499-515`, `:1996-2018`, `:998`, `:1025-1044`, `:1389-1418`, `:1587-1640`: fixed above.
- `agy_dispatch.py:349-362` `finish(low_disk=…)`: unchanged; writes the marker for both reasons.
- `agy_dispatch.py:964` fast path: unchanged.
- `agy_dispatch.py:1440-1446` and `:1687` `supervisor_aborted`: unchanged; low-disk results return before these lines run.
- `agy_dispatch.py:2102`, `:2130`, `:2273`: floor plumbing, unchanged.
- `agy_dispatch.py:1807` ledger: unchanged.
- `dev_config.py:2460-2464`, `:2600-2601`, `:2794`, `:3122-3127`, `:3167-3172`, `:3400`, `:3414`: unchanged.
- `lifecycle_runner.py:1170-1211` and `:2125-2160`: unchanged.
- `token_report.py`, `host_tuning.py`: no status reads.
- The epic diff has no other `disk_usage` or `statvfs` call: `git diff main...7bff08aa` shows only `agy_dispatch.py`.
- `scripts/_worktree_storage.py:837-860` `check_disk_budget`: pre-existing and outside the epic diff. It already lets `disk_usage` errors propagate, so it fails closed. It binds `shutil.disk_usage` as a default argument, and only `_cmd_bootstrap_seed` (`:4282`) calls it. The new tests' monkeypatches therefore cannot reach it.

**Transcript discovery:**
- `agy_dispatch.py:704-728` `_transcript_dir_mentions_cwd`: unchanged. Its 8-file / 16 KiB head window reads inside one conversation; it is not a cutoff on which conversations are considered. Across this host's 40 newest agy conversations, the project path first appears at or before byte 6,303.
- `:731-815`, `:905-906`, `:933`, `:1060-1066`: fixed above.
- `:1003`, `:1067-1097`: comparisons unchanged.
- `:603-701` `_cwd_liveness_snapshot`: unchanged. Its 4000-stat cap is the specified LCD-2 bound over a name-sorted, prioritised walk.
- Epic-diff sweep for truncate-then-select patterns: the only two are `checked >= 64` and `[:32]`, both fixed. `proof_workspace.py` sorts the full listing. `manage_worker_pool.py` `[:600]` is a header read, not a listing cutoff.

**Locks and signals:**
- The `_AttemptLogStream._lock` is an `RLock` (`:316`, from `5df55584`). New writes come from the main thread, the same as the existing watchdog writes.
- `activity_lock` (`:935`) is not touched.
- No new lock or blocking wait. The handler path (`:1268-1290` → `_terminate_process_group`) reaches neither the disk check nor transcript discovery. A SIGTERM during baseline listing raises `SystemExit`, which leaves `scandir` cleanly.

### Existing tests that pin the touched behaviour (must stay green unedited)

- `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`:
  - `test_dspf_fr_03_min_free_disk_self_kill_suspected_and_ps_discovery_warning` (`:887`): preflight `low_disk` through `cmd_dispatch` (exit 1, `exec_intervals == []`, log marker), the mid-run drop, and the env fallback (`:1166-1183`).
  - `test_dspf_ec_03_bounded_liveness_probe_pid_turnover_ide_noise_and_hung_kill` (`:339`).
  - `test_dspf_ec_03_transcript_liveness_and_active_stream_zero_probes` (`:1202`): calls the snapshot without `baseline`, so it keeps working through `baseline=None`.
  - `test_dspf_ar_03_*` (`:705`, `:1389`).
  - `test_sigterm_during_pooled_dispatch_reaps_the_worker_exits_143_and_releases_the_lease` (`:1541`).
  - `test_sigterm_handler_logs_the_cleanup_warning_while_the_log_lock_is_held` (`:1655`).
- `tests/test_phase3_watchdog_se12_and_c7.py`: idle watchdog in `_execute_launch`.
- `tests/test_fpg_agy_dispatch.py`: `run_on_pool` flows.
- `tests/test_lte_headless_flags.py:479`, `:551`: the launched argv, which is unchanged.

### Scoped verification (run one command at a time; no full suite)

Two of these files have short deadlines and must not run beside other heavy work: `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` (0.15 s disk interval, 0.8 s idle, 2 s startup idle) and `tests/test_phase3_watchdog_se12_and_c7.py` (listed in `TIMING_SENSITIVE_SUITES` in `scripts/verify.sh`).

After appending the tests, run `ruff format tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`. The existing content already passes `ruff format --check` (task_03 V4), so only the new code changes. Do not run `ruff format` on `scripts/agy_dispatch.py`; V4 never format-checked it, and the edits above match its current style.

```bash
python3 -m pytest -q tests/test_dspf_dispatch_supervision_and_telemetry_integration.py
python3 -m pytest -q tests/test_phase3_watchdog_se12_and_c7.py
python3 -m pytest -q tests/test_fpg_agy_dispatch.py tests/test_lte_headless_flags.py
ruff check scripts/agy_dispatch.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py
ruff format --check tests/test_dspf_dispatch_supervision_and_telemetry_integration.py
mypy scripts/agy_dispatch.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py --ignore-missing-imports --follow-imports=silent
```

### For Role 1.0 (non-blocking; no change in this round)

1. **Sessions started after the worker, in the same cwd.** Separating them needs a per-invocation identity that the worker's transcript records. Each option goes beyond the files and frozen decisions of this round:
   - (a) Append `--session-id <uuid>` to Claude workers so the transcript file name is known. This changes the launched argv, which `tests/test_lte_headless_flags.py:479,551` pin to `build_dispatch_argv(...)`, so it needs a pinned-test edit and an HLD change. agy has no known equivalent.
   - (b) Add a marker line to every worker prompt. This changes the prompt contract the HLD defines.
   - (c) Match prompt text inside new transcripts. This depends on undocumented transcript encodings: agy may escape `<`, `>` and `&`. A miss would bring back false idle kills.

   Recommendation: accept the residual. It can only delay the kill of a hung worker, and only while another session in the same cwd keeps writing.
2. **Unparseable floor value.** `D3NEXUS_DISPATCH_MIN_FREE_DISK_GB` with a value that does not parse (for example `10GB`) silently disables the floor. Making it fail closed would extend the HLD's "None / <= 0 disables" rule.
