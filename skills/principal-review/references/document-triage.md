# Document Review Triage Protocol

Every architectural and design document review round — whether executed via Claude CLI, Codex CLI, or Antigravity CLI — MUST be verified against live source code and approved Tier-1/Tier-2 design documents via `run_external_review.py triage --kind principal` before anyone modifies documents or code. Review findings are claims to verify, not direct instructions.

## Triage Procedure

1. **Obtain Triage Table**:
   - For an epic:
     ```bash
     python3 skills/dev-implementation/resources/scripts/run_external_review.py triage --kind principal --epic-dir <epic_dir>
     ```
   - For ad-hoc review of a standalone document (`--doc`): the triage table is streamed directly to stdout.

2. **Verify Every Finding Against Code**:
   - Follow the discipline of `d3nexus:receiving-code-review`.
   - Open the exact file and line number cited by the reviewer.
   - Never accept or dismiss a finding on the reviewer's claim alone without verifying active source code.

3. **Assess Validity & Strict Source-of-Truth Hierarchy (Forward Alignment vs Legacy Reversion)**:
   - **Source-of-Truth Hierarchy**:
     1. **Tier 1 (Approved Design Intent)**: User-approved Spec (`*-design.md`, legacy `*-design.en.md`) and HLD (`<epic_dir>.md`, legacy `<epic_dir>.en.md`).
     2. **Tier 2 (Cross-Repo Contract Baseline)**: `shared-contracts/<domain>/` (`api_contract.md`, `architecture_and_flow.md`, `gaps_and_rfcs.md`).
     3. **Tier 3 (Current Code Baseline)**: Legacy code in `src/` and task `Allowed files`.
   - **Forward Alignment Rule (Never Revert User-Approved Design to Match Stale Contracts/Code)**:
     - If a finding points out a mismatch between Tier 1 (e.g., User approved changing 7 pipeline steps to 5 steps in Spec/HLD) and Tier 2 (`shared-contracts/` not yet updated) or Tier 3 (`worker/bridge.py`, `preview/jobs.py` still using 7 steps), **NEVER propose reverting Tier 1 back to the old 7 steps**!
     - Instead, diagnose the root cause as a **Missed Contract Sync / Incomplete Blast-Radius in Tasks**, and write the **Proposed Action** as **Forward Alignment**:
       1. Keep the user-approved 5-step design in the Spec/HLD.
       2. Update `shared-contracts/<domain>/` (`api_contract.md`, `architecture_and_flow.md`, `gaps_and_rfcs.md`) and run `sync_contracts.py ack` to reflect the approved 5 steps.
       3. Add the legacy code files (`worker/bridge.py`, `preview/jobs.py`) to the task's `Allowed files` and `Decisions Already Made` so they are migrated to the 5 steps.
   - **Valid**: The architectural, contract-sync, or blast-radius gap genuinely exists.
   - **Debatable**: Technically true according to literal phrasing, but intent or conventions may differ.
   - **False Positive**: The code or configuration already accounts for the scenario, the reviewer hallucinated non-existent code, OR the reviewer asks to revert an intentional Tier 1 design decision back to legacy behavior (`dismissed: contradicts approved design intent`).
   - **Top 3 Highest-Risk Findings (Executive Report)**: Fill the `Design Anchor (HLD / BDD / Decisions Already Made)` and `Proposed action` columns in the `## Top 3 Highest-Risk Findings (Executive Report)` table emitted by `run_external_review.py triage` so the 3 highest-risk findings are highlighted at the top of the report.

4. **Evaluate Auto-Triage Gate (Zero-Pause Unless Halted)**:
   - Present the filled triage table with Assessment, Evidence, and Proposed Action (this is a visibility log, **NOT** a confirmation pause unless a halt trigger applies). The presentation MUST begin with the standardized 4-bullet header block:
     ```markdown
     Principal Review Triage: Round <N> (<CLI>)
     *(or `Principal Review Triage: <doc_path> (<CLI>)`)*

     • Candidate SHA: <commit_sha>
     • Reviewer: <CLI> ( <model> )
     • Thinking Level: <Light | Low | Medium | High | Extra High | None>
     • Verdict: <VERDICT> (<count> <Severity> findings)
     ```
   - Follow the `## Auto-Triage Gate` classification printed by `run_external_review.py triage`:
     - **`AUTO_PASS_CLEAN` (`0 findings`)** or **`AUTO_PASS_FINAL_MINOR_SWEEP` (`0 Critical`, `0 Important`, only `Minor` findings)**: Fix any valid `Minor` items in a single pass (commit revisions + decisions), then run final packaging (`package_epic.py <epic_dir>`, or `--revise` if `handoff.md` already exists), print `--emit-prompt implement`, and honor the Gate 2 Unified Confirmation without re-invoking the external reviewer (invoke `d3nexus:dev-implementation` immediately with zero pause if **Triển khai (tự động)** was chosen; stop cleanly if **Dừng lại** was chosen; prompt **Triển khai (tự động)** vs **Dừng lại** only when invoked standalone).
     - **`AUTO_FIX_ELIGIBLE` (Round 1 with `Critical`/`Important` findings, no `shared-contracts/` conflict, and no Fix Loop)**: Verify every finding against source code and approved Spec/HLD (`Decisions Already Made`), and present the verified triage summary. In **BOTH Interactive and Autonomous `/dev-lifecycle` modes**, when all blocking findings verify as `Valid` (plus any objective `False positive` clearly refuted with exact source/approved-Spec proof) and zero halt triggers apply, **do NOT pause for confirmation or ask the user to approve applying the edits**: apply the document revisions as Role 2.1 AI Architect & Reviewer (`principal-reviser`, inline or same-model subagent), commit revisions and decisions (`fixed in <sha>`), verify readiness (`check_epic_readiness.py`, no premature `handoff.md` packaging), and proceed immediately to Round `2` (max 2 rounds). **Stop calling tools and escalate to the Human Architect ONLY when touching**: (1) `CRITICAL_CONFLICT` (business/domain requirement, critical risk, or frozen Tier-1 Spec intent conflict), (2) a `Debatable` finding needing a trade-off choice (or an unresolvable `Not shown` claim), (3) `CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)`, (4) `CIRCUIT_BREAKER_HALT (FIX_LOOP)`, (5) `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)`, (6) `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)`, or (7) armed Full Auto `CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)`. Once the developer resolves the halted item(s), apply fixes and automatically advance to Round `2`.
     - **`CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)`**: Triggered immediately in **any round** if a `Critical`/`Important` finding conflicts with `shared-contracts/`. Stop calling tools immediately and report to the Human Architect (never auto-fix or revert the user-approved HLD design).
     - **`CIRCUIT_BREAKER_HALT (FIX_LOOP)`**: Triggered if a file marked `fixed in <sha>` in Round $N-1$ is re-reported with a `Critical`/`Important` finding in Round $N$ **with** `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]` in its Problem cell; an untagged finding in a previously fixed file is a new finding, not a Fix Loop. Stop calling tools immediately and report to the Human Architect.
     - **`CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)`**: Under armed Full Auto Mode, triggered immediately when `Position: oppose` is accompanied by `>= 1` `Critical` finding (`- **Oppose-Hard-Halt**: yes`). Disarm Full Auto Mode and escalate immediately without Role 2.1 overrule. When `Position` is `oppose` or `concerns` with `0` `Critical` findings, log `REVIEW_OPPOSE_NON_CRITICAL` or `REVIEW_CONCERNS_RECORDED` and continue.
     - **`CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)`**: Triggered if after **2 rounds (`Round >= 2`) any `Critical` finding still remains**. Stop calling tools immediately and report the `Top 3 Highest-Risk Findings` to the Human Architect.
     - **`CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)`**: Triggered if after **2 rounds (`Round >= 2`) any `Important` blocker still remains** (`0 Critical`). Stop calling tools immediately and report the `Top 3 Highest-Risk Findings` to the Human Architect (never auto-pass unresolved `Important` blockers or open an unforced Round 3).

## Two-Phase Prompts & Anti-Fix-Loop Strategies (Enforced in `run_external_review.py`)

Both rounds use the two-phase Merged Red-Team prompt (**Phase A — Red-Team / Adversarial Critique** for `Position`, `Strongest-Objection`, and `Top-3-Risks`, followed by **Phase B — Contract, Dynamic Probing & Traceability Audit**). To prevent false or repetitive Fix Loops across rounds, `delta_round_context()` and the prompt templates enforce these structural guardrails:

1. **Strategy 1 — Exhaustive Per-File Pass in Round 1 (Anti-Drip-Feed)**:
   - Round 1 (Full Scope Audit) instructs the reviewer to report **all** `Critical` and `Important` issues within each inspected artefact in Round 1, prohibiting piecemeal drip-feeding on untouched sections in later rounds.
2. **Strategy 2 — Universal Anti-Ping-Pong & Solution-Stability Guardrail (All Round $\ge 2$)**:
   - Because every CLI invocation is a new stateless subprocess, `delta_round_context()` injects `### Cross-Provider Handoff & Anti-Ping-Pong Guardrail` in **all** Round $\ge 2$ runs (both single-model and mixed-model). Reviewers must honor prior `fixed in <sha>` and `dismissed: <rationale>` decisions and must never demand reversing an accepted fix unless it introduces an objective defect or violates the approved HLD.
3. **Strategy 3 — Previously Fixed Locations Registry (`Verify-Then-Close`)**:
   - `delta_round_context()` automatically extracts all prior `fixed in <sha>` rows into `### Previously Fixed Locations Registry (Verify-Then-Close)`. If the revision resolves the original defect at `$sha`, the reviewer must **close it silently (`PASS`)** without proposing alternative rewrites.
4. **Strategy 4 — Diff-Hunk Isolation & Rule 4 Shared-State Symmetry**:
   - On any file in `Previously Fixed Locations Registry`, the reviewer is forbidden from reporting pre-existing issues on untouched lines outside the `prev_sha..sha` diff hunks, **except** under **Rule 4 (Shared-State & Sibling-Reader/Writer Symmetry Rule)**: whenever a Round 1 fix modifies a shared file format, ledger, lock protocol, environment variable, schema, or interface port, Round 2 inspects sibling readers, writers, and callers of that shared resource across the repository to catch cross-module drift or regressions. Re-reporting a fixed file is otherwise allowed only for `(a) [INCOMPLETE_FIX]` or `(b) [NEW_REGRESSION]`.

## Post-Triage Revision Loop

When findings are verified as `Valid` with zero halt triggers (or after the developer resolves an escalation halt):

1. **Apply Document Revisions First**:
   - Edit the relevant design documents (HLD, BDD, tasks, RFCs). When the same underlying defect is reported a second time (or flagged `[INCOMPLETE_FIX]`), redesign the faulty mechanism instead of bolting another narrow patch onto the previous edit.
   - Commit the document edits:
     ```bash
     git commit -m "[<EPIC_NAME>] Revise epic after Principal Review round <n>"
     ```

2. **Record Decisions**:
   - In `.devtool/epic/<epic_dir>/principal_review.md`, fill the Decision column for each finding:
     `fixed in <revision_commit_sha>` or `dismissed: <developer's rationale>`.
   - Commit decisions:
     ```bash
     git commit -m "[<EPIC_NAME>] Record Principal Review decisions for round <n>"
     ```

3. **Verify Readiness / Advance Round or Package at Completion**:
   - **If another review round remains** (Round 1 with blocking fixes applied): run `check_epic_readiness.py <epic_dir>` (do **NOT** run `package_epic.py` mid-loop) and automatically invoke Round `2`.
   - **At completion / convergence** (`AUTO_PASS_CLEAN` or `AUTO_PASS_FINAL_MINOR_SWEEP`):
     - Execute `python3 skills/dev-implementation/resources/scripts/package_epic.py <epic_dir>` (or `--revise --reason "Revise after Principal Review"` if `handoff.md` already exists), syncing epic status to `Packaged` and generating/anchoring `handoff.md`.
     - Commit: `[<EPIC_NAME>] Package epic for handoff`.
     - Save state (`resume_context.py --state --epic <epic_slug> --status "Stage 2: Packaged & Ready"`) and **print `--emit-prompt implement`**. If **Triển khai (tự động)** was already chosen at Gate 2 Unified Confirmation, invoke `d3nexus:dev-implementation` immediately without pausing; if **Dừng lại** was chosen at Gate 2, stop cleanly. Prompt **Triển khai (tự động)** vs **Dừng lại** (*"Dừng lại ở đây để tôi lấy prompt cho một AI Agents khác triển khai"*) **only** when `/principal-review` was invoked standalone without a prior Gate 2 choice.
