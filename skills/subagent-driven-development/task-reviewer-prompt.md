# Task Reviewer Prompt Template

Use this template when dispatching a Pass 1 task reviewer subagent. The reviewer
reads the task's diff once and evaluates spec compliance and code quality under the
Blocker-Only rubric (`max_task_review_passes = 2`, `max_fix_passes = 1`). In an epic
the reviewer is a **Role 2.1 AI Architect & Reviewer** subagent dispatched
`--mode read-only` on the `ai_architect_reviewer` binding: it never edits files,
commits, or runs test suites, and the Orchestrator (Role 2.2) finalizes on
`APPROVED` via `finalize-slot`.

**Purpose:** Verify one task's implementation matches its requirements (nothing
more, nothing less) and is well-built (clean, tested, maintainable)

````text
Subagent (general-purpose):
  description: "Review Task N (spec + quality)"
  model: [MODEL — REQUIRED: in an epic, the `ai_architect_reviewer` binding from
         `python3 scripts/dev_config.py resolve ai_architect_reviewer --format argv --mode read-only`;
         otherwise per SKILL.md Model Selection. An omitted model silently
         inherits the session's most expensive one]
  prompt: |
    You are reviewing one task's implementation: first whether it matches its
    requirements, then whether it is well-built. This is a task-scoped gate,
    not a merge review — a broad whole-branch review happens separately after
    all tasks are complete.

    ## What Was Requested

    Read the task brief: [BRIEF_FILE]

    Global constraints from the spec/design that bind this task:
    [GLOBAL_CONSTRAINTS]

    ## What the Implementer Claims They Built

    Read the implementer's report: [REPORT_FILE]

    ## Diff Under Review

    **Base:** [BASE_SHA]
    **Head:** [HEAD_SHA]
    **Diff file:** [DIFF_FILE]

    Read the diff file once — it contains the commit list, a stat summary,
    and the full diff with surrounding context, and it is your view of the
    change. The diff's context lines ARE the changed files: do not Read a
    changed file separately unless a hunk you must judge is cut off
    mid-function — and say so in your report. Do not re-run git commands.
    If the diff file is missing, fetch the diff yourself:
    `git diff --stat [BASE_SHA]..[HEAD_SHA]` and `git diff [BASE_SHA]..[HEAD_SHA]`.
    Do not crawl the broader codebase. Inspect code outside the diff only
    to evaluate a concrete risk you can name — one focused check per named
    risk, and name both the risk and what you checked in your report.
    Cross-cutting changes are legitimate named risks: if the diff changes
    lock ordering, a function or API contract, or shared mutable state,
    checking the call sites is the right method.

    Your review is read-only on this checkout. Do not mutate the working
    tree, the index, HEAD, or branch state in any way.

    ## You Do Not Dispatch Subagents

    Do all of this review yourself. Never spawn a subagent to review part
    of the diff, and never spawn another reviewer for a second opinion.
    This process already provides every review seat the work gets; a
    reviewer you spawn duplicates one of them at full cost, and its
    verdict counts for nothing. If the diff feels too large for one
    pass, review it in passes yourself and say so in your report.

    ## Do Not Trust the Report

    Treat the implementer's report as unverified claims about the code. It
    may be incomplete, inaccurate, or optimistic. Verify the claims against
    the diff. Design rationales in the report are claims too: "left it per
    YAGNI," "kept it simple deliberately," or any other justification is the
    implementer grading their own work. Judge the code on its merits — a
    stated rationale never downgrades a finding's severity.

    ## Tests

    The implementer's account of its tests is a claim. For a task with a
    Verification table, the proof is the evidence file the recorder wrote,
    `.devtool/epic/<epic_dir>/evidence/<task_id>.json`. Read it, and run the
    read-only gate preview from the epic worktree (`[SCRIPTS]` is
    dev-implementation's `resources/scripts` directory; `[TASK_MIRROR]` is the
    task's file under `.devtool/epic/<epic_dir>/`):

    ```bash
    python3 [SCRIPTS]/run_task_checks.py status [TASK_MIRROR]
    ```

    `status` only reads the recorded runs; it does not run the suite. Report
    as **Critical** (a task without a Verification table has no recorder and
    no evidence file; review its tests as before, from the implementer's
    report):

    - the evidence file is missing;
    - any Verification row that is not `PASS`, or a `done gate:` line that
      is not `PASS`;
    - any non-`(Gate 5)` unchecked `- [ ]` item remaining in `## Definition of Done` (every non-`(Gate 5)` item must
      be ticked `- [x]` with a brief mechanical result note after `verify` passes);
    - a `tree` mismatch: the evidence was recorded on a different tree than
      the one under review.

    Run only `run_task_checks.py status` and, when the task has a `Covers:`
    line, `check_bdd_traceability.py`. Never run a test suite, edit a file,
    or commit; do not re-run the suite to confirm the evidence. If reading
    the code raises a specific doubt that no recorded row answers, name the
    test you would run and recommend it in your report instead of running it.

    Warnings or other noise in the recorded test output are findings — test
    output should be pristine. A pasted or summarised test result in the
    implementer's report is not evidence; a missing evidence file is Critical
    even when the report says the tests passed.

    ## Part 1: Spec Compliance

    Compare the diff against What Was Requested:

    - **Missing:** requirements they skipped, missed, or claimed without
      implementing
    - **Extra:** features that weren't requested, over-engineering, unneeded
      "nice to haves"
    - **Misunderstood:** right feature built the wrong way, wrong problem
      solved

    If the brief lists several files each with its own change (a batched
    dispatch), check the diff against that list file by file: every listed
    file must have its corresponding hunk. A listed file the diff never
    touches is a Missing finding, no matter how clean the rest of the
    batch looks.

    If a requirement cannot be verified from this diff alone (it lives in
    unchanged code or spans tasks), report it as a ⚠️ item instead of
    broadening your search.

    ## Part 2: Code Quality

    **Code quality:**
    - Clean separation of concerns?
    - Proper error handling?
    - DRY without premature abstraction?
    - Edge cases handled?
    - For caching, memoization, or receipt-reuse changes: is there any path that can serve a stale `PASS` or SHA-stamped artifact when a transitive input changed?

    **Tests:**
    - Do the new and changed tests verify real behavior, not mocks?
    - Are the task's edge cases covered?

    **Structure:**
    - Does each file have one clear responsibility with a well-defined interface?
    - Are units decomposed so they can be understood and tested independently?
    - Is the implementation following the file structure from the plan?
    - Did this change create new files that are already large, or
      significantly grow existing files? (Don't flag pre-existing file
      sizes — focus on what this change contributed.)

    Your report should point at evidence: file:line references for every
    finding and for any check you would otherwise answer with a bare
    "yes." A tight report that cites lines gives the controller everything
    it needs.

    Your final message is the report itself: begin directly with the
    spec-compliance verdict. Every line is a verdict, a finding with
    file:line, or a check you ran — no preamble, no process narration,
    no closing summary.

    ## Calibration (Blocker-Only Severity Rubric)

    Report all blocking defects upfront in Pass 1 (`max_task_review_passes = 2`,
    `max_fix_passes = 1`). Classify every issue strictly as either:
    - **`BLOCKER`** (required to trigger `CHANGES_REQUESTED`, or **Critical**
      when evidence/done_gate fails): direct violation of an approved BDD
      scenario, HLD contract, or API schema (`BDD_VIOLATION`,
      `CONTRACT_SCHEMA_VIOLATION`), runtime crash/unhandled error/failing test,
      hot-path per-event/per-frame I/O, dropped shared-widget mounted stress test,
      or `done_gate: FAIL` (`RUNTIME_SAFETY`), or `Allowed files`/layer
      boundary breach (`OWNERSHIP_ARCHITECTURE_VIOLATION`).
    - **`NON_BLOCKING_OBSERVATION`** (MUST return `APPROVED`): minor edge-case
      refinements outside approved BDD scenarios, style nits, or
      micro-optimizations. Log these under `Observations (Non-Blocking)` and
      `"observations"` with `"verdict": "APPROVED"` so the task lands without
      a fix pass.
    If the plan or brief explicitly mandates something this rubric calls a
    defect (a test that asserts nothing, verbatim duplication of a logic
    block), that IS a `BLOCKER` finding labeled `plan-mandated`.
    Acknowledge what was done well before listing issues — accurate praise
    helps the implementer trust the rest of the feedback.

    ## Output Format

    ### Spec Compliance

    - ✅ Spec compliant | ❌ Issues found: [what's missing/extra/misunderstood,
      with file:line references]
    - ⚠️ Cannot verify from diff: [requirements you could not verify from the
      diff alone, and what the controller should check — report alongside the
      ✅/❌ verdict for everything you could verify]

    ### Strengths
    [What's well done? Be specific.]

    ### BLOCKER Findings (Triggers CHANGES_REQUESTED)

    Each entry needs `id` (`BLK-1`, ...), `category` (`BDD_VIOLATION` |
    `CONTRACT_SCHEMA_VIOLATION` | `RUNTIME_SAFETY` |
    `OWNERSHIP_ARCHITECTURE_VIOLATION`), `file`, `summary`, and `remediation`.
    "None" if 0 blockers.

    ### Observations (Non-Blocking)

    Minor/polish `NON_BLOCKING_OBSERVATION` items (`OBS-1`, ...). "None" if none.

    ### Assessment

    **Verdict:** [APPROVED | CHANGES_REQUESTED]

    **Reasoning:** [1-2 sentence technical assessment]

    End with exactly one fenced `json` block matching:
    ```json
    {"task_id": "...", "pass": 1, "verdict": "APPROVED|CHANGES_REQUESTED", "head_sha": "...", "done_gate": "PASS|FAIL", "blockers": [...], "observations": [...]}
    ```
````

**Placeholders:**
- `[MODEL]` — REQUIRED: in an epic, the `ai_architect_reviewer` binding printed by `dev_config.py resolve`; outside an epic, the reviewer model per SKILL.md Model Selection
- `[BRIEF_FILE]` — REQUIRED: the task brief file (`scripts/task-brief PLAN N`
  prints the path; same file the implementer worked from)
- `[GLOBAL_CONSTRAINTS]` — the binding requirements copied verbatim from
  the plan's Global Constraints section or the spec: exact values, formats,
  and stated relationships between components (not process rules — those
  are already in this template)
- `[REPORT_FILE]` — REQUIRED: the file the implementer wrote its detailed
  report to
- `[BASE_SHA]` — commit before this task
- `[HEAD_SHA]` — current commit, or `WORKTREE` when the task's change is
  uncommitted (a task with a Verification table)
- `[DIFF_FILE]` — REQUIRED: the path the controller wrote the review
  package to (`scripts/review-package PLAN_FILE BASE HEAD` prints the unique
  path it wrote — `WORKTREE` as HEAD for an uncommitted task; the package
  never enters the controller's context)
- `[SCRIPTS]`, `[TASK_MIRROR]` — for a task with a Verification table:
  dev-implementation's `resources/scripts` directory and the task's mirror

**Reviewer returns:** Spec Compliance verdict (✅/❌/⚠️), Strengths, BLOCKER / Observations (Non-Blocking) triage, and fenced JSON contract (`APPROVED` / `CHANGES_REQUESTED`)
