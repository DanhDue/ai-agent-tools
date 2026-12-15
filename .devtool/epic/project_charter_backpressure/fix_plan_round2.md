## Cross-Model Review Round 2 Remediation Plan (Option 1 — Approved)

### Guardrails & Audit Constraints
- **Allowed files only**: Modify ONLY `scripts/resume_context.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, and `tests/test_pcb_runner_integration.py` (all within the union of Task 07 and Task 08 `Allowed files` so `audit_epic.py` records no `out-of-scope-fix`).
- **Do NOT touch pre-existing test suites, `.devtool/epic/` design docs, or `rules/CRITICAL_RULES.md`**: Avoid `existing-tests-amended` and artefact drift.
- **Do NOT coin any scenario ID token** matching the epic's three-letter prefix (`<PREFIX>-<DIM>-<NN>`, bracketed or unbracketed) in added test names, comments, or docstrings (`bdd_scenarios.md` is frozen and `check_bdd_traceability.py` rejects unknown scenario tokens as stale references).

---

### Root Cause & Contract Verification Summary
1. **Why Round 1 regressed**: `hydrate_gate_ledger_jsonl_if_needed` (`scripts/resume_context.py:537`) opened `gate_ledger.jsonl` with `"w"` (`O_TRUNC`) without sharing a lock with all writers (`resume_context.py` writers used `.devtool/.memory.lock` or no lock at all in `scan_gate_ledger`/`render_gate_ledger_markdown`, while `lifecycle_runner._sync_gate_ledger_fallback` used `fcntl.flock` on `gate_ledger.jsonl`). Any Gate 4 entry appended between hydration's read and its `open("w")` rewrite was erased.
2. **File-existence & clean-tree contracts**:
   - HLD (`L386-L390`) and Task 08 DoD require `_sync_gate_ledger_fallback` to write **only** `.devtool/state/gate_ledger.jsonl` (never `.devtool/.memory.lock`, `.devtool/GATE_LEDGER.md`, or extra sibling lock files) and return `False` when `Path.open` raises `OSError`.
   - Pre-existing `tests/test_gate_approval_ledger.py` (`L184`) and `scripts/test_resume_context.py` (`L206`) require read-only `--check-gate` / `scan_gate_ledger` calls on repositories or worktrees without Markdown ledger rows NOT to create `.devtool/state/` or `gate_ledger.jsonl`.
3. **Ordering & rendering contracts**:
   - `back_pressure.awaiting_epics` (`scripts/back_pressure.py:216-225`) and `check_tasks.parse_gate_ledger_entries` already deduplicate and sort by timestamp in memory, independent of physical JSONL line order.
   - `render_gate_ledger_markdown` and `scan_gate_ledger` (whose caller `check_gate_approval` takes `matching[-1]`) expect chronological order. Deduping by `(timestamp, epic, gate, commit)` and stable-sorting chronologically in memory inside `render_gate_ledger_markdown` and `scan_gate_ledger` preserves chronological `GATE_LEDGER.md` output and latest-gate lookup while keeping `gate_ledger.jsonl` strictly append-only (never truncated).

---

### Proposed Changes

#### 1. `scripts/resume_context.py` — Shared Re-Entrant `gate_ledger_lock`, Append-Only Hydration, and In-Memory Chronological Rendering

1. **Imports (`L17-L34`)**:
   - Add `import threading` and `from dataclasses import dataclass, field`.
   - Update `from collections.abc import Iterator, Sequence` to `from collections.abc import Iterator, Mapping, Sequence`.

2. **Shared Re-Entrant Ledger Lock on `.devtool/state/gate_ledger.jsonl` (place above `hydrate_gate_ledger_jsonl_if_needed`)**:
   - Define per-path lock state so same-thread nested calls (`record_gate_approval` -> `hydrate_gate_ledger_jsonl_if_needed` / `render_gate_ledger_markdown`, or `_sync_gate_ledger_fallback` -> `hydrate_gate_ledger_jsonl_if_needed`) reuse the open locked handle without opening a second fd or self-deadlocking on macOS/POSIX `fcntl.flock`, while other threads and processes block:
     ```python
     @dataclass
     class _GateLedgerLockSlot:
         rlock: threading.RLock = field(default_factory=threading.RLock)
         depth: int = 0
         handle: Any = None


     _GATE_LEDGER_LOCK_GUARD = threading.Lock()
     _GATE_LEDGER_LOCK_SLOTS: dict[Path, _GateLedgerLockSlot] = {}


     @contextlib.contextmanager
     def gate_ledger_lock(devtool_dir: Path) -> Iterator[Any]:
         """Acquire a reentrant thread+process exclusive lock on `devtool_dir/state/gate_ledger.jsonl`."""
         state_dir = devtool_dir / "state"
         jsonl_path = state_dir / "gate_ledger.jsonl"
         lock_key = jsonl_path.resolve()
         with _GATE_LEDGER_LOCK_GUARD:
             slot = _GATE_LEDGER_LOCK_SLOTS.setdefault(lock_key, _GateLedgerLockSlot())
         slot.rlock.acquire()
         try:
             if slot.depth == 0:
                 state_dir.mkdir(parents=True, exist_ok=True)
                 handle = jsonl_path.open("a+", encoding="utf-8")
                 try:
                     fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                 except BaseException:
                     with contextlib.suppress(OSError):
                         handle.close()
                     raise
                 slot.handle = handle
                 slot.depth = 1
             else:
                 slot.depth += 1
             try:
                 yield slot.handle
             finally:
                 if slot.depth > 1:
                     slot.depth -= 1
                 else:
                     cur_handle = slot.handle
                     slot.handle = None
                     slot.depth = 0
                     if cur_handle is not None:
                         with contextlib.suppress(OSError):
                             cur_handle.flush()
                         with contextlib.suppress(OSError):
                             fcntl.flock(cur_handle.fileno(), fcntl.LOCK_UN)
                         with contextlib.suppress(OSError):
                             cur_handle.close()
         finally:
             slot.rlock.release()
     ```

3. **Ledger Key, Chronological Sort, Read & Append-Only Helpers**:
   - Add small helpers right below `gate_ledger_lock`:
     ```python
     def _gate_entry_key(entry: Mapping[str, object]) -> tuple[str, str, str, str]:
         return (
             str(entry.get("timestamp")),
             str(entry.get("epic")),
             str(entry.get("gate")),
             str(entry.get("commit")),
         )


     def _gate_entry_sort_key(entry: Mapping[str, object]) -> tuple[int, datetime, str]:
         raw_ts = str(entry.get("timestamp", ""))
         parsed = _state_envelope._parse_iso_datetime(raw_ts)
         if parsed is not None:
             return (0, parsed, "")
         return (1, datetime.min.replace(tzinfo=timezone.utc), raw_ts)


     def _parse_gate_ledger_jsonl_text(raw_jsonl: str) -> list[dict[str, object]]:
         entries: list[dict[str, object]] = []
         for line in raw_jsonl.splitlines():
             line_str = line.strip()
             if not line_str:
                 continue
             try:
                 data = json.loads(line_str)
             except Exception:
                 continue
             if isinstance(data, dict):
                 entries.append(data)
         return entries


     def _dedup_and_sort_gate_entries(
         entries: Sequence[dict[str, object]],
     ) -> list[dict[str, object]]:
         seen: set[tuple[str, str, str, str]] = set()
         unique: list[dict[str, object]] = []
         for entry in entries:
             key = _gate_entry_key(entry)
             if key in seen:
                 continue
             seen.add(key)
             unique.append(entry)
         return sorted(unique, key=_gate_entry_sort_key)


     def _read_locked_jsonl_text(handle: Any) -> str:
         handle.flush()
         handle.seek(0)
         return str(handle.read())


     def _append_jsonl_entries_locked(
         handle: Any,
         raw_existing: str,
         entries: Sequence[Mapping[str, object]],
     ) -> None:
         if not entries:
             return
         handle.seek(0, os.SEEK_END)
         prefix = "\n" if (raw_existing and not raw_existing.endswith("\n")) else ""
         handle.write(prefix + "".join(json.dumps(dict(e)) + "\n" for e in entries))
         handle.flush()
     ```

4. **Eliminate `open("w")` in `hydrate_gate_ledger_jsonl_if_needed` (`L476-L545`)**:
   - Signature: `def hydrate_gate_ledger_jsonl_if_needed(devtool_dir: Path, *, already_locked: bool = False) -> None:`.
   - Keep the read-only pre-check before locking: if `not md_path.exists()` or `not parse_gate_ledger_markdown(md_path)`, return immediately so empty repos/worktrees never create `.devtool/state/` or `gate_ledger.jsonl`.
   - Acquire `lock_ctx = contextlib.nullcontext(None) if already_locked else gate_ledger_lock(devtool_dir)`.
   - Inside `with lock_ctx as locked_handle:`, re-read `existing_md_entries = parse_gate_ledger_markdown(md_path)` (return if empty) and read `raw_jsonl` (`_read_locked_jsonl_text(locked_handle)` when `locked_handle is not None`, else `jsonl_path.read_text(encoding="utf-8")` if `jsonl_path.exists()`, else `""`).
   - Compute `seen = {_gate_entry_key(e) for e in _parse_gate_ledger_jsonl_text(raw_jsonl)}` and collect deduplicated `missing` rows from `existing_md_entries`.
   - If `not missing`: return.
   - Append **only** `missing` (NEVER open `jsonl_path` with `"w"` or truncate): via `_append_jsonl_entries_locked(locked_handle, raw_jsonl, missing)` when `locked_handle is not None`, or via `jsonl_path.open("a", encoding="utf-8")` + `flush()` when `already_locked=True`.

5. **Synchronize `render_gate_ledger_markdown`, `_append_gate_entry_jsonl_only`, `record_gate_approval`, `revoke_gate_approval`, and `scan_gate_ledger`**:
   - **Global lock ordering invariant**: Whenever `.memory.lock` (`file_lock`) and `gate_ledger_lock` are both held, ALWAYS acquire `file_lock(D)` **before** `gate_ledger_lock(D)` for the same `devtool_dir` `D`, never acquire `file_lock` inside `gate_ledger_lock`, and never hold locks on two different `.devtool` directories at once.
   - `render_gate_ledger_markdown(devtool_dir: Path) -> Path` (`L547-L583`): wrap in `with gate_ledger_lock(devtool_dir) as locked_handle:`, call `hydrate_gate_ledger_jsonl_if_needed(devtool_dir)`, read `entries = _dedup_and_sort_gate_entries(_parse_gate_ledger_jsonl_text(_read_locked_jsonl_text(locked_handle)))`, build `lines` with the existing pipe escaping, and write `md_path` atomically via `_atomic_write_text(md_path, "\n".join(lines) + "\n")` while still holding `gate_ledger_lock`.
   - `_append_gate_entry_jsonl_only(devtool_dir: Path, entry: dict[str, object]) -> None` (`L1594-L1626`): acquire `with file_lock(devtool_dir), gate_ledger_lock(devtool_dir) as locked_handle:`, call `hydrate_gate_ledger_jsonl_if_needed(devtool_dir)`, read `raw_jsonl = _read_locked_jsonl_text(locked_handle)`, return if `_gate_entry_key(entry)` is already in `{_gate_entry_key(p) for p in _parse_gate_ledger_jsonl_text(raw_jsonl)}`, else call `_append_jsonl_entries_locked(locked_handle, raw_jsonl, [entry])`.
   - `record_gate_approval(...)` (`L1673-L1736`):
     - Compute `prior_entries = scan_gate_ledger(primary_devtool) if active_wt is not None else []` **before** entering `with file_lock(devtool_dir), gate_ledger_lock(devtool_dir) as locked_handle:` so `primary_devtool` and `devtool_dir` locks are never nested.
     - Inside `with file_lock(devtool_dir), gate_ledger_lock(devtool_dir) as locked_handle:`, call `hydrate_gate_ledger_jsonl_if_needed(devtool_dir)`, seed missing `prior_entries` via `_append_jsonl_entries_locked`, compute `commit_sha` and `entry`, re-read `raw_jsonl = _read_locked_jsonl_text(locked_handle)` and append `[entry]` via `_append_jsonl_entries_locked`, then call `render_gate_ledger_markdown(devtool_dir)` (re-entrant on `locked_handle`).
     - After exiting the `with` block, mirror to `primary_devtool` via `_append_gate_entry_jsonl_only(primary_devtool, entry)` when `active_wt is not None and primary_devtool.resolve() != devtool_dir.resolve()`, unchanged.
   - `revoke_gate_approval(...)` (`L2255-L2288`): acquire `with file_lock(devtool_dir), gate_ledger_lock(devtool_dir) as locked_handle:`, call `hydrate_gate_ledger_jsonl_if_needed(devtool_dir)`, build `entry`, read `raw_jsonl = _read_locked_jsonl_text(locked_handle)`, append `[entry]` via `_append_jsonl_entries_locked`, and call `render_gate_ledger_markdown(devtool_dir)` under the held lock.
   - `scan_gate_ledger(root: Path, epic_slug: str | None = None) -> list[dict[str, object]]` (`L1764-L1797`): call `hydrate_gate_ledger_jsonl_if_needed(devtool_dir)`; if `jsonl_path.exists()`, read under `with gate_ledger_lock(devtool_dir) as locked_handle:` using `_dedup_and_sort_gate_entries(_parse_gate_ledger_jsonl_text(_read_locked_jsonl_text(locked_handle)))`; elif `md_path.exists()`, use `_dedup_and_sort_gate_entries(parse_gate_ledger_markdown(md_path))`. Keep `epic_slug` filtering unchanged.

---

#### 2. `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` — `_sync_gate_ledger_fallback` (`L1981-L1997`)

Replace the standalone `jsonl_path.open("a")` + raw `fcntl.flock` block in `_sync_gate_ledger_fallback` with the shared `gate_ledger_lock` and locked append helper from `_resume_context()`, preserving `OSError -> False` and creating **only** `.devtool/state/gate_ledger.jsonl`:
```python
try:
    primary_root = _load_full_auto_module().resolve_primary_repo_root(self.root)
    devtool_dir = primary_root / ".devtool"
    rc_mod = _resume_context()
    with rc_mod.gate_ledger_lock(devtool_dir) as handle:
        rc_mod.hydrate_gate_ledger_jsonl_if_needed(devtool_dir)
        raw_jsonl = rc_mod._read_locked_jsonl_text(handle)
        rc_mod._append_jsonl_entries_locked(handle, raw_jsonl, [entry])
    return True
except OSError:
    return False
```

---

#### 3. `tests/test_pcb_runner_integration.py` — Update Append-Order Assertion & Add Interleaving Regression Test

1. **Update `test_sync_gate_ledger_fallback_merges_markdown_entries_when_jsonl_has_more_rows` (`L659-L694`)**:
   - Record `initial_jsonl = "".join(json.dumps(row) + "\n" for row in jsonl_rows)` before `jsonl_path.write_text(initial_jsonl, encoding="utf-8")`.
   - After `runner.sync_gate_ledger(4, "Gate 4 passed")`, assert `jsonl_path.read_text(encoding="utf-8").startswith(initial_jsonl)` (proving `gate_ledger.jsonl` was appended in-place and never truncated) and `assert [entry["epic"] for entry in synced_entries] == ["beta", "gamma", "alpha", ds.EPIC]`.
   - Keep `render_gate_ledger_markdown` assertions unchanged (`assert [entry["epic"] for entry in rendered_md_entries] == ["alpha", "beta", "gamma", ds.EPIC]` and `assert back_pressure.awaiting_epics(repo, ds.EPIC) == ["alpha", "beta", "gamma"]`).

2. **Add `test_concurrent_hydration_and_fallback_gate4_append_serialize_without_losing_rows(tmp_path: Path) -> None`** (import `fcntl` and `threading`; include **zero** `PCB-*` tokens in function name, docstring, or comments):
   - Build a consumer fixture repo without `scripts/resume_context.py` (`ds.make_design_repo`), `.gitignore` = `ds.RUNNER_IGNORE`, committed `.devtool/epic/<slug>/<slug>.md` HLDs (`- **Status**: Packaged`) for `alpha`, `beta`, and `gamma`, committed `.devtool/GATE_LEDGER.md` holding Gate 4 for `alpha` (`2026-12-14T10:00:00Z`), and untracked `.devtool/state/gate_ledger.jsonl` holding Gate 4 for `beta` (`2026-12-15T10:00:01Z`).
   - Construct `module, demo_runner = _make_runner(repo)` and `gamma_runner = module.LifecycleRunner(root=repo, epic_slug="gamma", config=module.RunnerConfig(base_branch="main"))`.
   - **Sub-check A (Shared lock mutual exclusion + OS `fcntl.flock` proof)**:
     - Hold `with resume_context.gate_ledger_lock(repo / ".devtool"):` on the main thread.
     - Open a separate file descriptor on `jsonl_path` and assert `pytest.raises(BlockingIOError, fcntl.flock, probe_f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)`.
     - Start worker thread `t_gamma` that sets `started_evt` right before calling `gamma_runner.sync_gate_ledger(4, "Gate 4 passed")` and sets `done_evt` right after; wait for `started_evt.wait(timeout=5.0)` and assert `not done_evt.wait(timeout=0.05)` while the lock is held.
     - Exit `gate_ledger_lock`, join `t_gamma(timeout=5.0)`, and assert `gamma_runner` returned `True`.
   - **Sub-check B (Mid-hydration interleaving race proof)**:
     - Reset `jsonl_path` to `[beta]` (leaving `alpha` only in `GATE_LEDGER.md`).
     - Wrap `resume_context.parse_gate_ledger_markdown` so that when called on hydration worker thread `t_hydrate`, its first return sets `md_read_evt` and waits on `resume_hydrate_evt.wait(timeout=5.0)`.
     - Start `t_hydrate` calling `resume_context.hydrate_gate_ledger_jsonl_if_needed(repo / ".devtool")`; once `md_read_evt` fires, run `assert gamma_runner.sync_gate_ledger(4, "Gate 4 passed") is True` and assert `back_pressure.awaiting_epics(repo, ds.EPIC) == ["alpha", "beta", "gamma"]`.
     - Release `resume_hydrate_evt.set()`, run `assert demo_runner.sync_gate_ledger(4, "Gate 4 passed") is True` concurrently, and join `t_hydrate(timeout=5.0)`.
   - **Sub-check C (Invariants across JSONL, Markdown, git tree, and back-pressure queue)**:
     - Assert `[p.name for p in (repo / ".devtool" / "state").iterdir()] == ["gate_ledger.jsonl"]`, `not (repo / ".devtool" / ".memory.lock").exists()`, and `vint_support.git(repo, "status", "--porcelain") == ""`.
     - Parse all lines of `jsonl_path` and assert `[e["epic"] for e in final_jsonl]` has exact length 4 containing `{"alpha", "beta", "gamma", ds.EPIC}` (zero erased rows, zero duplicates).
     - Call `resume_context.render_gate_ledger_markdown(repo / ".devtool")` and assert `[e["epic"] for e in resume_context.parse_gate_ledger_markdown(repo / ".devtool" / "GATE_LEDGER.md")] == ["alpha", "beta", "gamma", ds.EPIC]`.
     - Assert `back_pressure.awaiting_epics(repo, ds.EPIC) == ["alpha", "beta", "gamma"]`.

---

### Tier 1 Scoped Verification Commands

1. **Targeted PCB Suites**:
   ```bash
   python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_runner_integration.py tests/test_pcb_back_pressure_integration.py tests/test_pcb_full_auto_stamp_integration.py tests/test_pcb_e2e_acceptance.py
   ```
2. **Pre-Existing Gate Ledger, Harvester & Resume-Context Regression Suites**:
   ```bash
   python3 -m pytest -q --tb=short --maxfail=3 tests/test_gate_approval_ledger.py scripts/test_resume_context.py tests/test_rsdh_harvester_and_pic.py tests/test_fam_lifecycle_hooks.py tests/test_lifecycle_runner.py
   ```
3. **Lint, Format & Static Type Verification**:
   ```bash
   ruff check scripts/resume_context.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_pcb_runner_integration.py && ruff format --check scripts/resume_context.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_pcb_runner_integration.py && mypy scripts/resume_context.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_pcb_runner_integration.py --ignore-missing-imports --follow-imports=silent
   ```
4. **Full Epic JUnit Report & BDD Traceability Check**:
   ```bash
   python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/project-charter-backpressure.xml tests/test_pcb_charter_unit.py tests/test_pcb_charter_git_integration.py tests/test_pcb_kit_charter_integration.py tests/test_pcb_readiness_r10_integration.py tests/test_pcb_classifier_integration.py tests/test_pcb_audit_load_bearing_integration.py tests/test_pcb_back_pressure_integration.py tests/test_pcb_full_auto_stamp_integration.py tests/test_pcb_runner_integration.py tests/test_pcb_docs_contract_integration.py tests/test_pcb_e2e_acceptance.py && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py tests --scenarios .devtool/epic/project_charter_backpressure/bdd_scenarios.md --roots tests --results build/test-results/project-charter-backpressure.xml
   ```
