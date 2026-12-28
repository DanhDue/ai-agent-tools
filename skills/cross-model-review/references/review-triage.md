# Review Triage

Every cross-model review round (Claude CLI, Codex CLI, Kiro CLI, Antigravity CLI, or Ollama) is verified before acting. Shared rules: [review-rules.md](../../dev-implementation/references/review-rules.md) and [governance-checklists.md](../../dev-lifecycle/references/governance-checklists.md).

## Steps

1. Print the round triage skeleton:
   - Epic: `python3 skills/dev-implementation/resources/scripts/run_external_review.py triage --epic-dir <epic_dir>`
   - Ad-hoc: triage skeleton streams directly to stdout.
2. Check `## Passes` (`none` or error means that slice was unreviewed — note in Next Steps).
3. Verify every row in `## Top 3 Highest-Risk Findings (Executive Report)` and `## Findings` against candidate-SHA source AND approved English HLD (`<epic_dir>.md`, legacy `<epic_dir>.en.md`), `bdd_scenarios.md` (legacy `bdd_scenarios.en.md`), and `Decisions Already Made` (`d3nexus:receiving-code-review` discipline).
4. Fill `## Top 3 Highest-Risk Findings (Executive Report)` (`Design Anchor`, `Proposed action`) and each `## Findings` row:
   - **Assessment**: `Valid`, `Debatable`, `False positive`, or `Not shown`.
   - **Evidence**: exact `file:line` and HLD/Task contract reference checked.
   - **Proposed action**: `fix` (anchored to approved design), `dismiss: <reason>`, `deferred: out-of-scope epic doc (§4.4)` (sole machine-recordable non-action terminal decision for `Minor` code-review findings targeting immutable `.devtool/epic/<epic_dir>/` files; never valid for `Critical`/`Important` blockers or ordinary source files), or `none` (non-blocking `Minor`).
5. Inspect `## Round Comparison` and `## Since Round <n>` (`check the fix` marks re-reported items for re-inspection).
6. Replace Next Steps with concrete Fix commits, recorded decisions, and confirmation round status.
7. Evaluate `## Auto-Triage Gate` and begin output with the standardized 4-bullet header block:
   ```markdown
   Cross-Model Review Triage: Round <N> (<CLI>)

   • Candidate SHA: <commit_sha>
   • Reviewer: <CLI> ( <model> )
   • Thinking Level: <Light | Low | Medium | High | Extra High | None>
   • Verdict: <VERDICT> (<count> <Severity> findings)
   ```
   - **`AUTO_PASS_CLEAN` (`0 findings`)** / **`AUTO_PASS_FINAL_MINOR_SWEEP` (`0 Critical`, `0 Important`)**: Sweep valid `Minor` items once (recording `fixed in <sha>` via `record-decision` upserts `- **Post-Sweep-SHA**:` in `review_results.md` so `audit_epic.py` keeps the review current); if only allowed review/ledger/docs metadata changed since `verified_code_sha` with a clean tree, complete the `pre_review_complete` receipt via `verify_polyglot_registry.py --finalize-pre-review --epic-dir <epic_dir>` (it checks the review record and the audit itself; for a `gate4_complete` receipt verify `run_external_review.py check` + `audit_epic.py` and use `--rebind-if-code-unchanged`), otherwise pass full Gate 4 (`--mark-gate4-complete`), and finish the stage without another CLI round.
   - **`AUTO_FIX_ELIGIBLE` (Round 1 with `Critical`/`Important`, no contract conflict/Fix Loop)**: In AUTO MODE (Gate 2 `Triển khai (tự động)` or `lifecycle_runner.py`), route by risk without pausing for confirmation (low risk -> `review-fixer` `fast-track`; high risk -> `fix-planner` -> `PLANNED` -> `apply-plan`), record `fixed in <sha>`, run **scoped tests only**, and advance to Round `2` (max 2 rounds); halt ONLY on `ESCALATE` or a Circuit Breaker. Only in standalone/ad-hoc interactive mode (outside AUTO MODE) wait for developer decision.
   - **`CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)`**: Immediate stop if any `Critical`/`Important` finding conflicts with `shared-contracts/` (never auto-fix or revert approved HLD).
   - **`CIRCUIT_BREAKER_HALT (FIX_LOOP)`**: Immediate stop if a file marked `fixed in <sha>` in Round $N-1$ receives a `Critical`/`Important` finding in Round $N$ **with** `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]` in its Problem cell (an untagged finding in a previously fixed file is a new finding, not a Fix Loop). The tag is a claim. The stop stays, and the note for Role 1.0 says whether the tag holds at the previous round's SHA.
   - **`CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)`**: Under armed Full Auto Mode, immediate hard-halt and disarm when `Position: oppose` accompanies `>= 1` `Critical` finding (`- **Oppose-Hard-Halt**: yes`). When `Position` is `oppose` or `concerns` with `0` `Critical` findings, log `REVIEW_OPPOSE_NON_CRITICAL` or `REVIEW_CONCERNS_RECORDED` and continue (surfaced at Gate 5 via `review-concerns`).
   - **`CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)`**: Immediate stop if any `Critical` finding survives Round 2; report `Top 3 Highest-Risk Findings`.
   - **`CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)`**: Immediate stop if any `Important` blocker survives Round 2 (`0 Critical`, no silent auto-pass or unforced Round 3); report `Top 3 Highest-Risk Findings`.

## Remediation Loop Protocol

- **Scoped Tests Only in Intermediate Rounds**: Run fast static checks (`ruff`, `mypy`, `lint-imports`) and targeted unit test files (`uv run pytest -q --tb=short --maxfail=3 <file.py>`). Repo-wide `pytest`, `tests/e2e/`, and `| tail` are forbidden until the **Final Convergence Gate**.
- **Anti-Evasion**: Never remove required packages from `pyproject.toml` instead of `uv lock`, never delete stale reports without regenerating them, never synthesize fake test fixtures, and run `uv run playwright install chromium` after Playwright upgrades. See [governance-checklists.md](../../dev-lifecycle/references/governance-checklists.md).
- **Redesign on Repeat & Guard-Relaxation Discipline**: When the same underlying defect is reported a second time (or tagged `[INCOMPLETE_FIX]`), redesign the root mechanism instead of stacking another patch on top of the first fix. Before relaxing or removing any wait, lock, or security guard, enumerate every writer and caller of the guarded state and independently verify concurrency/security invariants.
- **Mandatory 3-Section `fix-planner` Contract**: Every high-risk `fix_plan_round<N>.md` (`plan_markdown`) drafted by Role 2.1 `fix-planner` MUST include three sections: `## Same-Family Enumeration` (all sibling readers, writers, callers, and handlers in the same family), `## Before/After Trace` (concrete execution/state trace before and after the proposed fix; for a finding tagged `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]` also the behaviour at the previous round's SHA, and a verdict on whether the tag holds), and `## Convergence Options` (ranked remediation options with trade-offs and the selected path).
- **Stay with the Finding**: Change only what a finding names. A related case goes into the decision text or a new observation, unless the finding cannot be closed without it. When a fix adds a list of names to match, one test uses each name where it means something else.

## Two-Phase Prompts & Anti-Fix-Loop Strategies (`run_external_review.py`)

Both rounds run the two-phase Merged Red-Team prompt (**Phase A — Red-Team / Adversarial Critique** emitting `Position`, `Strongest-Objection`, and `Top-3-Risks`, followed by **Phase B — Contract, Dynamic Probing & Traceability Audit**). `delta_round_context()` enforces:

1. **Exhaustive Per-File Round 1 Pass**: Report all `Critical`/`Important` defects per inspected file in Round 1 (anti-drip-feed).
2. **Universal Anti-Ping-Pong Guardrail (Round >= 2)**: Injects `### Cross-Provider Handoff & Anti-Ping-Pong Guardrail`; reviewers honor prior `fixed in <sha>`, `dismissed:`, and `deferred:` rulings unless an objective runtime bug or HLD violation exists.
3. **Previously Fixed Locations Registry (`Verify-Then-Close`)**: Closes verified prior `fixed in <sha>` locations silently (`PASS`) without proposing alternative refactors.
4. **Diff-Hunk Isolation & Rule 4 Shared-State Symmetry**: Restricts re-reports on previously fixed files to `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]` within `prev_sha..sha` diff hunks, **except** under **Rule 4 (Shared-State & Sibling-Reader/Writer Symmetry Rule)**: whenever a Round 1 fix modifies a shared file format, ledger, lock protocol, environment variable, schema, or interface port, Round 2 inspects sibling readers, writers, and callers across the repository to catch cross-module drift or regressions.

## After the developer decides

- Commit each fix as `[<EPIC_NAME>] Fix <what>`.
- Record Decision cells in `review_results.md` verbatim (`fixed in <sha>`, developer-supplied `dismissed: <reason>`, or `deferred: out-of-scope epic doc (§4.4)` strictly for `Minor` code-review findings on immutable `.devtool/epic/` files) and commit `[<EPIC_NAME>] Record review decisions for round <n>`.
- Validate intermediate rounds with **scoped tests only**; at final convergence, authorize `verify_polyglot_registry.py --finalize-pre-review` (`--rebind-if-code-unchanged` for a `gate4_complete` receipt) when only allowed review/ledger/docs metadata changed since `verified_code_sha` with clean `git status --porcelain -uall`, otherwise run Phase 4 / Gate 4 in full (with `--mark-gate4-complete`), then present Stage 4 Finish Decision.
