## Cross-Model Review Round 1 Remediation Plan

### Guardrails & Audit Constraints
- **Allowed files only**: Touch ONLY the six files listed below (all within the union of Tasks 01, 03, 04, 07, and 08 `Allowed files` so `audit_epic.py` records no `out-of-scope-fix`).
- **Do NOT touch pre-existing tests, `.devtool/epic/` docs, or `rules/CRITICAL_RULES.md`**: Avoid `existing-tests-amended` and doc drift.
- **Do NOT coin any `PCB-XX-NN` token** (bracketed or unbracketed) in new regression test names, comments, or docstrings (`bdd_scenarios.md` is frozen and `check_bdd_traceability.py` rejects unknown `PCB-*-*` tokens as stale references).
- **Do NOT run `ruff format` on `skills/dev-implementation/resources/scripts/check_epic_readiness.py`**: Per Task 03 `Decisions Already Made`, that file uses legacy line widths at `HEAD`; format-check only the other five modified files.

---

### Fix 1: Identity-Based Gate Ledger Hydration Regardless of Row Counts (Finding 1)

#### 1. `scripts/resume_context.py` — `hydrate_gate_ledger_jsonl_if_needed` (lines 476-525)
Remove the `len(jsonl_entries) < len(existing_md_entries)` count guard so Markdown-only rows are always merged by `(str(e.get("timestamp")), str(e.get("epic")), str(e.get("gate")), str(e.get("commit")))` identity even when `gate_ledger.jsonl` already holds as many or more rows than `GATE_LEDGER.md`:
- Parse `jsonl_path` when it exists, tracking `jsonl_entries: list[dict[str, object]]`, `had_unparsed_line: bool` (true if any non-blank line fails `json.loads` or is not a `dict`), and `needs_newline: bool` (`bool(raw_jsonl) and not raw_jsonl.endswith("\n")`).
- Compute `seen` over `jsonl_entries` using the 4-tuple `(str(e.get("timestamp")), str(e.get("epic")), str(e.get("gate")), str(e.get("commit")))`.
- Collect `missing` in `existing_md_entries` order for keys not in `seen`, adding each accepted key to `seen` so duplicate Markdown rows are deduplicated.
- Return early when `not missing and jsonl_path.exists()`.
- Ensure `state_dir.mkdir(parents=True, exist_ok=True)`.
- When `jsonl_entries and missing and not had_unparsed_line`, merge chronologically with Python's stable sort (`merged = sorted([*missing, *jsonl_entries], key=lambda e: str(e.get("timestamp", "")))`) and write all lines in a single `f.write("".join(json.dumps(entry) + "\n" for entry in merged))` call via `with jsonl_path.open("w", encoding="utf-8") as f:` (truncating in-place on the same inode — NEVER `os.replace` — so `lifecycle_runner._sync_gate_ledger_fallback`'s `fcntl.flock` and `O_APPEND` handle remain bound to the locked inode and append the new gate entry at EOF).
- Otherwise (new/empty `jsonl_path` or `had_unparsed_line`), open `jsonl_path` in `"a"` mode, write `"\n"` first if `needs_newline`, and write each entry in `missing`.

#### 2. `tests/test_pcb_runner_integration.py` — Regression test for pre-populated, divergent ledgers
Add `test_sync_gate_ledger_fallback_merges_markdown_entries_when_jsonl_has_more_rows(tmp_path: Path) -> None` (no `PCB-*` ID token in name or docstring):
- Create a fixture git repo without `scripts/resume_context.py`, with `.gitignore` set to `ds.RUNNER_IGNORE`, committed `.devtool/epic/<slug>/<slug>.md` HLDs (`- **Status**: Packaged`) for `alpha`, `beta`, and `gamma`, and committed `.devtool/GATE_LEDGER.md` containing one Gate 4 row for `alpha` (`2026-12-14T10:00:00Z`).
- Pre-populate untracked `.devtool/state/gate_ledger.jsonl` with two Gate 4 rows for `beta` (`2026-12-15T10:00:01Z`) and `gamma` (`2026-12-15T10:00:02Z`), so JSONL starts with 2 rows while Markdown has 1 divergent row.
- Assert `back_pressure.awaiting_epics(repo, ds.EPIC) == ["alpha", "beta", "gamma"]` before sync.
- Run `assert runner.sync_gate_ledger(4, "Gate 4 passed") is True`; assert `git status --porcelain` is empty and `.devtool/state/gate_ledger.jsonl` holds `["alpha", "beta", "gamma", ds.EPIC]`.
- Call `resume_context.render_gate_ledger_markdown(repo / ".devtool")` and assert both `resume_context.parse_gate_ledger_markdown(repo / ".devtool" / "GATE_LEDGER.md")` and `back_pressure.awaiting_epics(repo, ds.EPIC)` retain `alpha` (`["alpha", "beta", "gamma"]`, awaiting count stays 3).

---

### Fix 2: Fail-Closed Tracked-File Discovery in `R10` and Full Auto Gate 2 Stamp (Finding 2)

#### 1. `skills/dev-implementation/resources/scripts/design_risks.py` — Strict `tracked_files(root)` helper (around lines 12-16 and 281-293)
- Import `os` in standard-library imports.
- Add public `tracked_files(root: Path) -> list[str]` that runs `subprocess.run(["git", "-C", str(root), "ls-files", "-z"], **kwargs)` (with `capture_output=True, text=True, check=False`, passing `env` stripped of `("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")` when any of those variables is present in `os.environ`).
  - Catch `(OSError, subprocess.SubprocessError) as exc` and raise `RuntimeError(f"cannot list tracked files: {exc}") from exc`.
  - When `done.returncode != 0`, extract the last non-empty line of `(done.stderr or done.stdout or "").strip()` (fallback `f"git ls-files exited with code {done.returncode}"`) and raise `RuntimeError(f"cannot list tracked files: {detail}")`.
  - Return `[path for path in done.stdout.split("\0") if path]`.
- Keep `_tracked_files(root: Path) -> list[str]` wrapping `tracked_files(root)` in `try ... except RuntimeError: return []` so `R9` behaviour is unchanged.

#### 2. `skills/dev-implementation/resources/scripts/check_epic_readiness.py` — `check_charter` (lines 942-944)
- Replace `tracked = design_risks._tracked_files(ctx.root)` with:
  ```python
  try:
      tracked = design_risks.tracked_files(ctx.root)
  except RuntimeError as error:
      findings.append(Finding("R10", "FAIL", f"charter: {error}"))
      return findings
  ```
  When `git ls-files` fails (e.g., exit `128`), `R10` emits `R10 FAIL charter: cannot list tracked files: <detail>`, omits `R10 PASS`, emits no false stale-glob `R10 WARN` lines, and exits `1`.

#### 3. `scripts/resume_context.py` — `_load_bearing_stamp_refusal` (lines 2091-2103)
- Wrap `subprocess.run(["git", "-C", str(epic_root), "ls-files"], env=env, capture_output=True, text=True, check=False)` in `try ... except (OSError, subprocess.SubprocessError) as error:`, returning `f"Gate 2 --by full-auto refused: charter: cannot list tracked files: {error}"`.
- When `listed.returncode != 0`, extract the last non-empty line of `(listed.stderr or listed.stdout or "").strip()` (fallback `f"git ls-files exited with code {listed.returncode}"`) and return `f"Gate 2 --by full-auto refused: charter: cannot list tracked files: {detail}"`.
- Only when `listed.returncode == 0` compute `tracked = [line for line in listed.stdout.splitlines() if line]`.

#### 4. `tests/test_pcb_readiness_r10_integration.py` & `tests/test_pcb_full_auto_stamp_integration.py` — Regression coverage
- In `tests/test_pcb_readiness_r10_integration.py`, add `test_r10_fails_closed_when_tracked_file_discovery_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None` (no `PCB-*` ID token):
  1. Build a `pcb_support.design_repo` with `tier="client-production"` (or `oss` charter whose `load_bearing_paths` includes `"src/pay/ledger.py"`) and `task_02_beta` allowing `["src/**/*.py"]` with `review_tier=None`.
  2. Corrupt `(repo / ".git" / "index").write_bytes(b"corrupt-index")` so real `git ls-files` exits `128`, run `dtrp_support.readiness(repo)`, and assert `result.returncode == 1`, `"R10 PASS"` not in stdout lines, no `"R10 WARN charter: glob matches no tracked file"` in stdout, and `any(line.startswith("R10 FAIL charter: cannot list tracked files:") for line in lines)`.
  3. Also verify in-process `check_charter` when `design_risks.subprocess.run` raises `OSError("git unavailable")` returns `R10 FAIL charter: cannot list tracked files: git unavailable`.
- In `tests/test_pcb_full_auto_stamp_integration.py`, add `test_full_auto_gate2_stamp_refused_when_tracked_file_discovery_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None` (no `PCB-*` ID token):
  1. Build an armed strict-tier repo (`_prepare_armed_repo`) where `task_02_beta` allows `["src/**/*.py"]`.
  2. Corrupt `(repo / ".git" / "index").write_bytes(b"corrupt-index")` so `git ls-files` exits `128`, run `_stamp_gate2(repo)`, and assert `refused.returncode != 0`, `"Gate 2 --by full-auto refused: charter: cannot list tracked files:"` in `refused.stderr`, and `_gate2_entries(repo) == []`.
  3. Verify `_stamp_gate2(repo, by="developer", approved=DEVELOPER_APPROVED)` still succeeds (`returncode == 0`) so Role 1.0 is never deadlocked.

---

### Tier 1 Scoped Verification Commands (No Repo-Wide Pytest)

1. **Targeted PCB Suites**:
   ```bash
   python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_runner_integration.py tests/test_pcb_readiness_r10_integration.py tests/test_pcb_full_auto_stamp_integration.py tests/test_pcb_classifier_integration.py tests/test_pcb_back_pressure_integration.py tests/test_pcb_e2e_acceptance.py
   ```
2. **Targeted Pre-Existing Ledger, Readiness & Full-Auto Regression Suites**:
   ```bash
   python3 -m pytest -q --tb=short --maxfail=3 tests/test_gate_approval_ledger.py tests/test_rsdh_harvester_and_pic.py tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py tests/test_dtrp_full_auto_design_pass_integration.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py scripts/test_resume_context.py
   ```
3. **Lint, Format (excluding `check_epic_readiness.py` from `ruff format --check`), Typecheck & BDD Traceability**:
   ```bash
   ruff check scripts/resume_context.py skills/dev-implementation/resources/scripts/design_risks.py skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_pcb_runner_integration.py tests/test_pcb_readiness_r10_integration.py tests/test_pcb_full_auto_stamp_integration.py && ruff format --check scripts/resume_context.py skills/dev-implementation/resources/scripts/design_risks.py tests/test_pcb_runner_integration.py tests/test_pcb_readiness_r10_integration.py tests/test_pcb_full_auto_stamp_integration.py && mypy scripts/resume_context.py skills/dev-implementation/resources/scripts/design_risks.py skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_pcb_runner_integration.py tests/test_pcb_readiness_r10_integration.py tests/test_pcb_full_auto_stamp_integration.py --ignore-missing-imports --follow-imports=silent
   ```
4. **Epic JUnit Report & BDD Traceability Gate**:
   ```bash
   python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/project-charter-backpressure.xml tests/test_pcb_charter_unit.py tests/test_pcb_charter_git_integration.py tests/test_pcb_kit_charter_integration.py tests/test_pcb_readiness_r10_integration.py tests/test_pcb_classifier_integration.py tests/test_pcb_audit_load_bearing_integration.py tests/test_pcb_back_pressure_integration.py tests/test_pcb_full_auto_stamp_integration.py tests/test_pcb_runner_integration.py tests/test_pcb_docs_contract_integration.py tests/test_pcb_e2e_acceptance.py && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py tests --scenarios .devtool/epic/project_charter_backpressure/bdd_scenarios.md --roots tests --results build/test-results/project-charter-backpressure.xml
   ```
