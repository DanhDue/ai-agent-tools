# Cross-Model Review: dispatch_truthfulness

## Round 1

- **Date**: 2026-12-24T18:01:51Z
- **SHA**: 345b8f141bb520b0a8406cafb458fbc27a4cc616
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: anthropic (same-family fallback)
- **Skipped**: codex/default: SKIPPED (quota: 5H=100.0%, 7D=0.0%, status=EXHAUSTED, resets=05:57:06 (5h 0m)); 17 agy pool profiles (13 disabled, 4 exhausted)
- **Position**: concerns
- **Strongest-Objection**: The new answer rule turns any write or review run that exits 0 with no usable stdout into an exit-1 failure, and it has not yet been checked on real CLI output (Gate 5 item still open).
- **Raw log**: `build/reviews/dispatch_truthfulness_code_round1_345b8f1.raw.log`
- **Post-Sweep-SHA**: 0432b2742b293a39f686717773a22449588e576a

### Red-Team Top-3 Risks

1. A real CLI (codex/kiro/agy pooled) that completes work but prints its answer only to stderr or a log will now be reported `no_output`/`no_summary` and stall the Orchestrator until the Gate 5 live-dispatch check is done.
2. Saved refs under `refs/d3nexus/saved/` keep untracked, non-ignored files forever (possible secrets); only documentation protects against `git push --mirror`.
3. Orphan protection silently turns off on a host where `/bin/ps` is missing or fails, because `write_record` returns `None` with no warning when it cannot read a start time.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | scripts/_dispatch_answer.py:18 | `_FENCED_JSON_RE` matches the closing fence lazily, so a fenced `json` block whose string values contain three backticks is cut short and the answer is reported `no_summary` (probe: `{"notes": "ran ```pytest``` ok"}` yields `'{"notes": "ran '`). Proposed: anchor the closing fence to its own line, e.g. `re.compile(r"^```json[ \t]*\n(.*?)\n```[ \t]*$", re.DOTALL \| re.IGNORECASE \| re.MULTILINE)`. | fixed in 0432b274 |
| 2 | Minor | scripts/_worker_records.py:96 | `_write_record` returns `None` with no warning when `process_start_time` is empty (e.g. `/bin/ps` missing or failing), so worker records and orphan cleanup turn off silently, against the "one line on stderr" contract for a record that is not written. Proposed: call `_warn("worker record not written: start time unreadable")` before returning `None`, and look up `ps` with `shutil.which` as a fallback to `/bin/ps`. | fixed in 0432b274 |
| 3 | Minor | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:1374 | `_dispatch_scoped` takes a full `git add -A` tree snapshot before every write dispatch, then throws it away when the dispatch goes through the pool, because `run_on_pool` takes and checks its own; pooled writes therefore hash the slot three times instead of two. Proposed: skip `plan_scope_check` when the binding routes to the agy pool, or pass the runner's plan into `run_on_pool`. | deferred: valid but only wasted work, one unused tree hash per pooled agy launch and no wrong result; avoiding it needs the pool condition of _dispatch_direct moved out of the launch path, so it goes to the backlog with task 06 observation 1 |

Raw output:

```text
Position: concerns
Strongest-Objection: The new answer rule turns any write or review run that exits 0 with no usable stdout into an exit-1 failure, and it has not yet been checked on real CLI output (Gate 5 item still open).
Verdict: PASS
```

## Round 2

- **Date**: 2026-12-24T19:12:49Z
- **SHA**: aa76bcbf15962e9af770ec9aff12fa46d52ec29a
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: gpt-5.6-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Position**: concerns
- **Strongest-Objection**: Pool initialization releases each checkout lock before inspecting and relinking the slot, leaving a race in which a new worker can start while initialization mutates the same checkout.
- **Raw log**: `build/reviews/dispatch_truthfulness_code_round2_aa76bcb.raw.log`

### Red-Team Top-3 Risks

1. A dispatch can acquire the checkout lock after `sweep_slot_orphans` returns but before cache relinking and heartbeat replacement.
2. Worker records are created after process spawn, leaving a small SIGKILL window where an unrecorded orphan can survive.
3. The blank-answer rule remains unverified against live output from every CLI with quota until Gate 5.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-implementation/resources/scripts/manage_worker_pool.py:1163-1225 | `init_slots` uses `sweep_slot_orphans` only as a momentary lock check, then performs preserved-state inspection, ghost cleanup, cache relinking, and heartbeat replacement after the guard is released; a read-only dynamic probe confirmed `link_shared_caches` runs outside the checkout guard. Proposed: acquire existing slot guards in stable order with an `ExitStack` and hold them through inspection and initialization, releasing them only after all slot mutations and heartbeat updates finish. | fixed in 11fea914 |

Raw output:

```text
Position: concerns
Strongest-Objection: Pool initialization releases each checkout lock before inspecting and relinking the slot, leaving a race in which a new worker can start while initialization mutates the same checkout.
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-24T19:37:30Z
- **SHA**: 5bd6767023f225351743f9f3b92f7e7387319512
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: gpt-5.6-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: openai
- **Scope**: convergence from round 2 (aa76bcb)
- **Position**: approve
- **Strongest-Objection**: none
- **Raw log**: `build/reviews/dispatch_truthfulness_code_round3_5bd6767.raw.log`

### Red-Team Top-3 Risks

1. none

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Position: approve
Strongest-Objection: none
Verdict: PASS
```
