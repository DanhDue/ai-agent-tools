# Reviewing a task: gating, rubric and package

### 3. Review the task

Per-task reviews are selective, task-scoped gates. The broad review happens once, at the final whole-branch review.

- **Pre-Review Status Gate (tasks with a Verification table):** Whenever `task-reviewer` IS dispatched, transition task status to `review` BEFORE spawning the reviewer:
  - *2-slot pool mode (preserves uncommitted slot changes and keeps `main_wt` clean)*: `python3 skills/dev-implementation/resources/scripts/manage_worker_pool.py sync --epic-dir <epic_dir> --epic-slug <epic_slug> --slot <1|2> --task <id> [--wave <k>] --status review`
  - *Single-worktree / non-pool mode*: `python3 skills/dev-implementation/resources/scripts/sync_task_status.py task <id> review`
  If review enters Step 4 (fix loop), immediately return status to `in-progress` (`manage_worker_pool.py sync ... --status working --no-reset` in pool mode, or `sync_task_status.py task <id> in-progress` in single-worktree mode), then flip back to `review` (`--status review`) before re-review.

- **Reviewer persona & Blocker-Only rubric:** In an epic, `task-reviewer` is a Role 2.1 AI Architect & Reviewer subagent on the `ai_architect_reviewer` binding (`--mode read-only`). It reads the slot diff, `src/`/`tests/`, the task file and evidence, runs only `run_task_checks.py status` and `check_bdd_traceability.py`, and never edits, commits or runs test suites. Pass 1 (`--review-pass 1`) audits comprehensively (`max_task_review_passes = 2`, `max_fix_passes = 1`): `CHANGES_REQUESTED` requires at least one `BLOCKER` (`BDD_VIOLATION`, `CONTRACT_SCHEMA_VIOLATION`, `RUNTIME_SAFETY`, `OWNERSHIP_ARCHITECTURE_VIOLATION`); minor refinements are logged as `NON_BLOCKING_OBSERVATION` under `Observations (Non-Blocking)` / `"observations"` with verdict `APPROVED`. On `APPROVED`, the Orchestrator finalizes (`finalize-slot --mode pass1-approved`).
- **Selective `task-reviewer` gating:** Dispatch `task-reviewer` **ONLY** when `review_tier: "full"` in task frontmatter, OR task labels include any high-risk trigger (`security`, `architecture`, `concurrency`, `contract`), OR the task modifies `> 2` non-test modules. For trivial single-file or routine tasks without high-risk triggers (where `review_tier` is unset or `skip`), skip `task-reviewer` and rely on implementer self-review, `run_task_checks.py verify`, and the final whole-branch review. Whenever a `task-reviewer` IS dispatched, never accept a report missing spec compliance, task quality, or the structured JSON contract.
- **Rule 3 & Rule 5 discipline:** Require bounded reads (`StartLine`/`EndLine` or `sed -n 'X,Yp'` with symbol search on files `> 200` lines) and enforce the Zero-Fluff Output Cap for subagent narration while preserving Verdicts, Findings tables, gate results, and status contracts.
- Hand the reviewer its diff as a file: run this skill's
  `scripts/review-package PLAN_FILE BASE HEAD` and pass the reviewer the file path
  it prints (or, without bash: `git log --oneline`, `git diff --stat`,
  and `git diff -U5` for the range, redirected to one uniquely named
  file). For a task with a Verification table the change is uncommitted:
  run `scripts/review-package PLAN_FILE BASE WORKTREE`, which packages the
  working tree against BASE through a temporary index (the real index is
  never touched) and prints the tree id it packaged — keep that id for the
  fix loop. The output never enters your own context, and the reviewer sees
  the commit list, stat summary, and full diff with context in one Read
  call. Use the BASE you recorded before dispatching the implementer —
  never `HEAD~1`, which silently truncates multi-commit tasks. Never
  dispatch a task reviewer without a diff file.
- **Reviewer inputs:** the task reviewer gets three paths — the same brief
  file, the report file, and the review package — plus the global
  constraints that bind the task.
- The global-constraints block you hand the reviewer is its attention
  lens. Copy the binding requirements verbatim from the plan's Global
  Constraints section or the spec: exact values, exact formats, and the
  stated relationships between components ("same layout as X", "matches
  Y"). The reviewer's template already carries the process rules (YAGNI,
  test hygiene, review method) — the constraints block is for what THIS
  project's spec demands.
- Do not add open-ended directives like "check all uses" or "run race tests
  if useful" without a concrete, task-specific reason
- Do not ask a reviewer to re-run tests the implementer already ran on the
  same code — the implementer's report carries the test evidence
- Do not pre-judge findings for the reviewer — never instruct a reviewer to
  ignore or not flag a specific issue. If you believe a finding would be a
  false positive, let the reviewer raise it and adjudicate it in the review
  loop. If the prompt you are writing contains "do not flag," "don't treat X
  as a defect," "at most Minor," or "the plan chose" — stop: you are
  pre-judging, usually to spare yourself a review loop.
The task reviewer may report "⚠️ Cannot verify from diff" items — requirements
that live in unchanged code or span tasks. These do not block the rest of the
review, but you must resolve each one yourself before marking the task
complete: you hold the plan and cross-task context the reviewer
lacks. If you confirm an item is a real gap, treat it as a failed spec
review — it enters the fix loop with the other findings.

Template: [task-reviewer-prompt.md](../task-reviewer-prompt.md)
