# Workspace, ledger and pre-flight scan

## Setup

Ensure the work happens in an isolated workspace: use
d3nexus:using-git-worktrees to create one or verify the existing one.
Never start implementation on a main/master branch without your human
partner's explicit consent. For Python linked worktrees that reuse a
symlinked parent `.venv` instead of an isolated venv, kit runners and
`agy_dispatch.py` inject isolation automatically through
`build_isolated_python_env()`. Native subagents running commands outside
them should invoke `_worktree_storage.py exec --worktree <path> -- <cmd>`,
since `UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"` alone loads no
isolation shim and cannot block parent-only modules.

- **Pre-Task-1 Analyzer Parity Baseline**: After worktree bootstrap on codegen-heavy stacks (Flutter/Melos, Android, iOS, TypeScript), verify that the static analyzer/type-checker starts clean (matching the base checkout) before dispatching Task 1 — missing gitignored codegen (`*.g.dart`, `*.freezed.dart`) or `secureFiles/` must be seeded at bootstrap, not discovered mid-task.
- **Isolated Multi-Profile Browser Verification Fallback:** when a plan
  step requests interactive Chrome DevTools (`browser_subagent`) in an
  isolated multi-profile `HOME` environment, pre-flight check
  `DevToolsActivePort` first; if absent (`ENOENT`), execute the hermetic
  Playwright E2E + screenshot gate instead, record
  `Ruling: Fell back from interactive Chrome DevTools (DevToolsActivePort ENOENT in isolated HOME) to hermetic Playwright E2E + screenshots — <why> — <cost if wrong>`
  in `<workspace>/progress.md`, and continue without stalling.

Conversation memory does not survive compaction. In real sessions,
controllers that lost their place have re-dispatched entire completed task
sequences — the single most expensive failure observed. Track progress in
a ledger file, not only in todos.

- Each plan owns a workspace: at skill start, run this skill's
  `scripts/sdd-workspace PLAN_FILE` — it prints the plan's git-ignored
  directory (`<repo-root>/.superpowers/sdd/<plan-basename>/`), home to
  every artifact for THIS plan: ledger, briefs, reports, review packages.
  Another plan's directory is never yours to read or write.
- Check for this plan's ledger at `<workspace>/progress.md`. If its first
  line names your plan file, tasks with a `Task <N>: complete` line are DONE
  — do not re-dispatch them; resume at the first task without one. A task
  whose last line is a fix round is mid-loop: resume the loop at the next
  round. A ledger whose first line names a different plan file — or a stray
  ledger at the old flat path `.superpowers/sdd/progress.md` — is another
  plan's progress: leave it in place and start your own, fresh.
- Create the ledger with its identity as the first line:
  `# SDD ledger — plan: <plan file path>`.
- The ledger is your recovery map: the commits it names exist in git even
  when your context no longer remembers creating them. After compaction,
  trust the ledger and `git log` over your own recollection.
- `git clean -fdx` will destroy the workspace (it's git-ignored scratch); if
  that happens, recover from `git log`.

Read the plan once, note its context and Global Constraints, and create a
todo per task. If the plan names a Spec, read that too: the spec is the
authority the plan argues from, and conflicts inside the plan resolve
against it. A plan with no reachable spec gets a ledger note saying so —
rulings made without one are provisional.

Before dispatching Task 1, scan the plan once for conflicts, writing down
what you checked as you check it:

- tasks that contradict each other or the plan's Global Constraints
- anything the plan explicitly mandates that the review rubric treats as a
  defect (a test that asserts nothing, verbatim duplication of a logic block)

The scan's output is a table, not a verdict. One row for every pair of tasks
that share a file or an interface: the two tasks, what one produces against
what the other consumes, and what you found. One row for every task: whether
its own text agrees with itself — the tests it specifies against the code it
specifies, the files it creates against the files it later touches. "The scan
is clean" without those rows is not a scan you ran.

Write the table to the ledger. Rule on everything you find before execution
begins — each finding against the plan text that mandates it — and record
each ruling in the ledger. If the scan is clean, proceed without comment.
Rule on each conflict it surfaces — the spec is the binding authority, the
plan is its argument — record the ruling beside its row, and dispatch
Task 1. The review loop remains the net for conflicts that only emerge from
implementation.
