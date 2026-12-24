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
