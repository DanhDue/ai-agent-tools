# Fix Plan Round 1 — Cross-Model Review findings #4 and #5

Status: **PLANNED** (Role 2.1 `fix-planner`). Halt criteria: none. Round verdict: PASS. All evidence is read from commit `4c107cac`. Findings #1–#3 belong to the running fixer and are not ruled on here.

## Context

Round 1 of the cross-model review (`review_results.md:30-31`) raised two Minor findings:

- **#4**: `scripts/verify.sh` splits the VLH suite path across two string literals so that the literal-count check in VLH-HP-07 still finds it only once.
- **#5**: `preflight_low_swap_disk` has no production caller.

This plan decides whether either finding needs work now.

## #4 — Valid, no runtime effect, deferred

**Evidence**

- **The split has no runtime effect.**
  - At `scripts/verify.sh:860-866`, the split literal sits inside a quoted `<<'PY'` heredoc, so the shell does not expand it.
  - Python joins adjacent string literals at compile time. The parentheses hold no comma, so they make a string, not a tuple.
  - I evaluated the block from `4c107cac` without running any test. It gives the same four exact paths, including `tests/test_vlh_host_gate_and_contract_warn_integration.py`.
  - The split between parallel and serial suites (`:869-874`) and the `ast.literal_eval` parse in QGCCH-HP-07 are unchanged.
- **Two tests lock the literal count, each over the whole file.**
  - `tests/test_vlh_e2e_acceptance.py:328-330` requires `text.count('"<path>"') == 1`. The `SUITES` entry is at `scripts/verify.sh:794`.
  - Commit `7328841c` added the same check to `tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py:197-200`, so the epic's own test now locks the split too.
- **The proposed fix cannot be made in Stage 3.**
  - No task lists `tests/test_vlh_e2e_acceptance.py` as `(amend)`.
  - `check_quality.json` has no `verification_integrity` key, so the mode is `enforce` (`task_contract.py:1337-1349`).
  - An unauthorised edit therefore fails `audit_epic.py:316-332` and the SCOPE check in `run_task_checks.py:754-759`.
  - Adding a new `(amend)` bullet during Stage 3 halts with `CRITICAL_CONFLICT`. This is the kit gap recorded in `fix_plan_round0.md`.
- **Root cause.**
  - Task 05 (`task_05…md:24,128`) required a second literal of this path in `TIMING_SENSITIVE_SUITES`.
  - The spec's Pinned Existing-Test Audit (spec:285-301) does not list `tests/test_vlh_e2e_acceptance.py`.
  - Task 05's V3 REGRESSION row (`:111`) does not run that test.

**Ruling**

- Make no change now. The reviewer's fix breaks the existing-test lock.
- Any other rewrite of `verify.sh` would bend the file in the same way. The comment at `verify.sh:860-862` already explains the split.

## #5 — Valid as a fact (no caller), but no behaviour is missing; case (b); no doc edit

**Evidence**

- **The spec offers the function, not a runner call.**
  - Spec:220 reads "Also *expose* `preflight_low_swap_disk(repo_root, env)` for *optional* pre-heavy-capability fast-blocking…".
  - This sits under the `_host_heavy_semaphore.py` item (spec:208-220).
  - Spec §4, Runner Integration (spec:226-249), wires only the classifier and never names the preflight.
- **The HLD names only the function.**
  - HLD:143 names the function and nothing more.
  - HLD §4 (`:152-160`) wires only `classify_host_pressure_sigkill` → `BLOCKED` (`:159`).
- **The tasks do not ask for wiring.**
  - Task 03:25 and Task 03:127 add the function only.
  - The Task 03 DoD (`:138`) covers only the classifier.
  - Task 04 (`:26`, `:89`, `:140`) wires only the classifier.
- **No BDD scenario calls the preflight.**
  - QGCCH-ST-02 (`bdd_scenarios.md:105-108`) and line `:115` cover only the classifier.
  - The function's own tests are at `tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py:495-600` and `:702-760`.
- **No shipped doc overstates the preflight.**
  - No file under `skills/` names `D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB` or `preflight_low_swap_disk`.
  - Three docs added by this epic mention low swap disk:
    - `skills/quality_check/SKILL.md:131`
    - `skills/quality_check/references/gate4-speed-guide.md:112-115`
    - `skills/dev-implementation/references/gate4-semantic-integrity.md:151`
  - All three describe only the classification after a `SIGKILL`.
  - Both runners do classify after a `SIGKILL`: `verify_polyglot_registry.py:2237` and `validate_web_quality.py:725,752`.
  - The "fail fast on active-swap pressure" text in `python-quality-check/SKILL.md:55` and `test-driven-development/SKILL.md:232` was already present at merge base `92089ebd`, before this epic. It refers to `safe_command_runner.py`, not this function.
- **Wiring the function as it stands would block hosts that pass today.**
  - With the variable unset, the function auto-blocks on live darwin hosts when free disk is below 12 GiB and swap use is at least 1 GiB (`_host_heavy_semaphore.py:949-975`).

**Ruling**

- This is case (b): the documents require only the function.
- No shipped doc overstates it, so no doc edit is needed.

## Work now

- None for #4 or #5. Do not dispatch a fixer for them, and edit no files.
- The Orchestrator records the Decision for #4 and #5 as `Deferred — fix_plan_round1.md`.

## Follow-ups (handoff and Gate 5 report)

1. **#4 fix.** The next epic that touches scheduling in `verify.sh` does the following:
   - Lists `tests/test_vlh_e2e_acceptance.py (amend)`, so that VLH-HP-07 counts only inside the `SUITES = [...]` block.
   - Restores a plain literal at `verify.sh:863-866` and drops the comment at `:860-862`.
   - Removes the whole-file count check at `tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py:197-200`.
2. **#4 design rule.** When a task adds a second literal of an existing path to `verify.sh`, dev-designer searches the tests for `.count(` locks on that path and lists each locking test as `(amend)`.
3. **#5, only if a future epic wants the preflight.**
   - Wire it opt-in only, in `_run_capability_subprocess` and `validate_web_quality.run_capabilities`, ending in `BLOCKED` with `host_low_swap_disk`.
   - Call it only when `D3NEXUS_LOW_SWAP_DISK_PREFLIGHT_GB` is set and greater than 0.
   - When the variable is unset, run no preflight. To make that true, remove or gate the auto-darwin branch at `_host_heavy_semaphore.py:949-975`.
   - Add a BDD scenario and a row in the `gate4-speed-guide.md` table.
4. **Kit gap from Round 0.** Stage 3 still has no way to add an `(amend)` bullet. Finding #4 is a second instance of that gap.

## Verification

- No files change, so nothing needs to be run.
