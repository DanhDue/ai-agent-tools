# Critic Measurement: project_charter_backpressure

This file records every critic pass of the epic, so that Role 1.0 can judge at Gate 5 what the
critic adds beyond the review rounds. Role 2.1 fills it in; Role 1.0 decides the dispositions.

## Protocol

For each pass the record holds:

- the provider, the model and the model family;
- the duration and the quota used;
- the position and the strongest objection;
- whether a review round or a task-review observation raised the same point;
- the read-only verdict of Role 2.1 on the objection: `true`, `false` or `debatable`.

At Gate 5 Role 1.0 chooses one disposition per objection: `accept`, `fix` or `follow-up`.

## Baseline: design_time_risk_prompts

| Pass | Provider | Duration | Position | Objections | Raised elsewhere | Verdict |
|------|----------|----------|----------|------------|------------------|---------|
| code | codex | under 2 minutes | concerns | 1 | no (9 review findings and 103 task-review observations; one observation came close) | not verified at the time |

The objection was that the critic's eligibility test and the oracle-ordering rule both ignore
every documentation suffix, so an epic that changes only skill or prompt files is invisible to
both. Role 2.1 verified it at the start of this epic: `true`. On the merge diff of that epic
(`30f895fe^1..30f895fe`), 59 paths lie outside `.devtool/`; 21 of them were classified as
documentation and all 21 are skill or prompt files. This epic answers it with the charter key
`behaviour_doc_paths`.

## Design Pass

Design commit: `ac1323f6`. Design model: `claude-fable-5-2` (family `anthropic`).

| Attempt | Time (2026-12-14) | Command | Duration | Result |
|---------|-------------------|---------|----------|--------|
| 1 | 16:06 | `run_external_review.py run --kind critic --target design --epic-dir project_charter_backpressure --base main` | 179 s | exit 3, `CRITIC_REVIEW: missing — all candidates exhausted` |
| 2 | 16:10 | the same with `--cli codex` | 10 s | exit 3, `CRITIC_REVIEW: missing — no eligible provider` |

Attempts 1 and 2 produced no record:

- `claude` and `kiro` are excluded: their models share the design family `anthropic`.
- `codex` is excluded for the design target: with a derived order the critic leaves out the
  provider the Principal Review would pick first.
- `agy` was the only candidate and no profile of its pool could serve: 9 profiles were
  `INELIGIBLE`, 3 had 0.0% of the Argon quota left, 1 does not offer `gemini-4-carbon-medium`.

Role 1.0 then chose the fallback: `agy`, profile `khangatuaon248`, model `neon`, effort `xhigh`.
Role 2.1 added the profile to the agy pool and set, in the global scope, the agy review model to
`neon` with effort `xhigh` and `review.critic_priority` to `agy:khangatuaon248`.

### Attempt 3: the Recorded Pass

| Field | Value |
|-------|-------|
| Command | `run_external_review.py run --kind critic --target design --epic-dir project_charter_backpressure --base main` |
| Provider, model, family | `agy` (profile `khangatuaon248`), `gemini-4-neon-xhigh`, `google` |
| Time and duration | 2026-12-14 16:24 to 16:32, 511 s |
| Quota used | not measurable: the probe before the pass read 5H=80.4% and 7D=88.2%; the probe after it printed no figures |
| Candidate and design | `835106f3`, design `166fe3dcd62b` |
| Position | `oppose` |
| Raised elsewhere | not yet comparable: the Principal Review has not run |

The record is `critic_design.json`. Strongest objection, in short: on every tier other than
`client-production` the queue check stops only while Full Auto Mode is armed, but the runner's
halt disarms Full Auto Mode and sets the stage `halted`; `--release` then sees `warn` and refuses
with `nothing to release`, and `--resume` does not leave the halted stage. The design documents no
working way out of `BACK_PRESSURE_STOP`.

### Verdicts of Role 2.1 (Read-Only, Against Source)

| # | Point | Verdict | Evidence | Proposed disposition |
|---|-------|---------|----------|----------------------|
| 1 | No working recovery from `BACK_PRESSURE_STOP` under Full Auto Mode | true | `_halt_with_decision` disarms and sets `HALTED` (`lifecycle_runner.py` L1453-L1477); a halted state returns 1 on resume (L2039-L2041); the HLD refuses a release unless the status is `stop` | fix: allow a release whenever the queue is full, print the recovery steps in the halt reason, document them |
| 2 | The runner records no gate in a consumer repository, so the count stays 0 | debatable | `sync_gate_ledger` looks for `scripts/resume_context.py` under the repository root (L1861); the ledgers of two consumer repositories do hold Gate 4 entries (36 and 61), written by another path; a runner-driven queue was not checked | follow-up |
| 3 | `scan_gate_ledger` writes the jsonl ledger without the lock, and a revocation under the other slug spelling is missed | true | `scan_gate_ledger` calls `hydrate_gate_ledger_jsonl_if_needed` (`resume_context.py` L1734, L462); `awaiting_epics` groups by the raw slug | fix: read the ledger files directly and read-only, group by the normalised slug |
| 4 | An epic whose HLD is not on the primary checkout counts as landed | debatable | this is LCD-1 and erratum SE-04; it was chosen to drop two ledger entries with no epic directory | Role 1.0 decides |
| 5 | `first_load_bearing` resolves globs with `fnmatch`, the scope check uses `path_matches` | true | `**/*.json` matches the root file `hooks.json` under `path_matches` and not under `fnmatch`, so `R10` and the stamp refusal can be bypassed | fix: resolve with the module's own matcher |
| 6 | A declared Markdown document can never be paired with a test, so `unpinned` warns for ever | true | `find_paired_test` scans `*<ext>` under the test directories (`check_code_impact.py` L284) | fix: keep documentation suffixes out of the unpinned check |
| 7 | A multi-epic Full Auto queue prints no load-bearing lines at Gate 5 | true | the queue suppresses the final report (L7399); `_human_read_line` has one call site (L6589) | fix: print the lines in the unified report as well |
| 8 | Three of the four tiers behave alike | debatable | decided by Role 1.0 at Gate 1 (proposal P4) | accept |
| 9 | No `SKILL.md` may name the charter, so a cold reader cannot find it | debatable | the step pages each role already reads link to the charter page; the ban in PCB-AR-07 is stricter than the word caps need | Role 1.0 decides |
| 10 | The section is added in `main`, outside `build_audit` | debatable | erratum SE-03: an existing test pins the section list of `build_audit` | accept |

### Decision of Role 1.0 on the Design Pass (2026-12-14)

| # | Disposition | Where it landed |
|---|-------------|-----------------|
| 1 | fix | Task 06 (a release is recorded whenever the queue is full), Task 08 (the halt reason names the way out), Task 09 (the Full Auto page documents it); PCB-ST-03, PCB-ST-06, PCB-ST-09; erratum SE-11 |
| 2 | follow-up | not in this epic |
| 3 | fix | Task 06 (reads the ledger files itself, groups by the normalised slug); PCB-EC-08, PCB-AR-09; erratum SE-12 |
| 4 | keep the design | LCD-1 and erratum SE-04 stand |
| 5 | fix | Task 01 (`first_load_bearing` uses the module's matcher); PCB-EC-11 |
| 6 | fix | Task 04 (the unpinned check leaves out documentation suffixes); PCB-AR-06; erratum SE-13 |
| 7 | fix | Task 08 (the unified queue report prints the lines per epic); PCB-HP-14; erratum SE-09 revised |
| 8 | accept | no change |
| 9 | change, the light way | PCB-AR-07 no longer forbids the word in `SKILL.md`; the word caps guard the size |
| 10 | accept | no change |

The fixes change the design, so the record of attempt 3 is stale and the pass is run again on the
revised design.

### Attempt 4: the Pass on the Revised Design

| Field | Value |
|-------|-------|
| Provider, model, family | `agy` (profile `khangatuaon248`), `gemini-4-neon-xhigh`, `google` |
| Time and duration | 2026-12-14 17:01 to 17:13, 707 s |
| Candidate and design | `cd842d09`, design `1cdeb8747d90` |
| Position | `oppose` |
| Raised elsewhere | not yet comparable: the Principal Review has not run |

Strongest objection, in short: the new way out of `BACK_PRESSURE_STOP` still fails for a
multi-epic queue, because `--reset-stage implementation` is passed to every epic of the queue and
restarts the finished ones, and a release recorded under the hyphenated slug does not match the
underscore slug the queue uses.

| # | Point | Verdict | Evidence | Disposition |
|---|-------|---------|----------|-------------|
| 11 | `--reset-stage` restarts every epic of a queue; release slugs are compared raw | true | `run_full_auto_queue` passes `reset_stage` to each runner (`lifecycle_runner.py` L7394-L7402) | fixed: the gate puts the stage back to `implementation`, a plain re-run repeats the check; slugs are normalised; PCB-ST-06, PCB-ST-09 |
| 12 | The gate ran before the Full Auto TTL check, so an expired window marked the queue as checked | true | the order written in Task 08 | fixed: the TTL check runs first; PCB-ST-10 |
| 13 | A Markdown ledger row that the jsonl file lacks is ignored | true | the hydration merges such rows (`resume_context.py` L485-L499) | fixed: both files are merged in memory; PCB-AR-09 |
| 14 | An error stop hides its error and advises a release that is refused | true | `Evaluation.line()` prints `?` fields | fixed: the reason carries the error and its own advice; PCB-FR-10 |
| 15 | With the primary checkout on another branch than the epics' base, every epic counts as landed | debatable | LCD-1 again | kept, as Role 1.0 decided for point 4 |
| 16 | The dashboard raises only `quota` and `blocker` decisions | true | `check_tasks.py` L5688 | fixed: the decision kind is `blocker` |
| 17 | A missing or stale receipt is silent in the unified report | true | the unified report prints no `HUMAN_READ_REQUIRED:` line | fixed: one `unknown` line; PCB-HP-14 |
| 18 | A malformed release line is undefined; the stamp check globs mirror files | true | the contracts of Tasks 06 and 07 | fixed: an error `stop`; names ending `.vi.md` are left out; PCB-FR-04 |
| 19 | LCD-2 still said a declared document enters the unpinned check | true | HLD LCD-2 against erratum SE-13 | fixed: LCD-2 rewritten |
| 20 | `R9` resolves globs with `fnmatch`, `R10` with the matcher; the matcher is a copy held equal by a test | debatable | `design_risks._resolve` is the behaviour of 1.45.0; the copy is erratum SE-05 | follow-up |

Role 2.1 applied the rule Role 1.0 set for the first pass: points verified as true are fixed, and
LCD-1 stays. Role 1.0 has not confirmed these ten dispositions one by one.

### Attempt 5: the Second Pass on a Revised Design

| Field | Value |
|-------|-------|
| Provider, model, family | `agy` (profile `khangatuaon248`), `gemini-4-neon-xhigh`, `google` |
| Time and duration | 2026-12-14 17:16 to 17:26, 615 s |
| Candidate and design | `7024e70b`, design `11dbcbf26b5b` |
| Position | `oppose` |
| Raised elsewhere | not yet comparable: the Principal Review has not run |

Strongest objection, in short: `lifecycle_runner.sync_gate_ledger` looks for
`scripts/resume_context.py` under the repository root and returns false elsewhere, so a runner in a
consumer repository records no Gate 4 and the queue count stays 0, while every planned test stays
green on a hand-written ledger.

Role 1.0 then decided: fix all findings, run no further critic pass, and go on to the Principal
Review in its usual flow.

| # | Point | Verdict | Disposition |
|---|-------|---------|-------------|
| 21 | The runner records no gate in a consumer repository (point 2 again, now with the call sites) | true for the runner path (`lifecycle_runner.py` L1861-L1863) | fixed: fall back to the kit's script; Task 08, PCB-FR-11, erratum SE-14 |
| 22 | A landed HLD with another Status syntax never matches `has_landed` | true (`sync_task_status.py` L1060-L1082 accepts more forms) | fixed: Task 06 copies those patterns; PCB-EC-08 |
| 23 | An epic whose HLD is not on the primary checkout counts as landed | debatable, LCD-1 | kept: Role 1.0 decided this explicitly for point 4 |
| 24 | A receipt stays current across `docs/**` commits, so later load-bearing changes there are not listed | true (`verify_polyglot_registry.py` L885-L886) | fixed: both reports name commits after the audit as not listed; Task 08, PCB-HP-10 |
| 25 | A change made only in a merge commit is missed | true (`audit_epic.py` L107-L113 uses `diff-tree` without `-m`) | fixed: the net diff adds `(merge) <path>` items; Task 05, PCB-EC-12 |
| 26 | A passing re-run leaves the halt reason and the blocker decision behind | true | fixed: the passing check clears them; Task 08, PCB-ST-06 |
| 27 | `R9` and `R10` expand globs with two matchers (point 20 again) | true | fixed: `design_risks._resolve` uses `path_matches`; Task 04, PCB-AR-06 |
| 28 | Three of four tiers behave alike; a third ledger reader | debatable | accepted, as for points 8 and 20 |

The record `critic_design.json` is bound to design `11dbcbf26b5b` and is stale against the design
that goes to the Principal Review. That is known and accepted by Role 1.0's decision above.

### Summary of the Design Pass

Three recorded passes, 511 s, 707 s and 615 s, all on `agy` with `gemini-4-neon-xhigh`; position
`oppose` each time; 28 points in all, of which Role 2.1 verified 19 as true. Against the baseline
of one pass under 2 minutes with one objection, the design pass cost about 30 minutes of provider
time and found defects in the design before any code existed.

## Comparison With the Principal Review

Role 1.0 asked on 2026-12-14 how the design critic compares with the Principal Review, with the
aim of merging the two if they find the same things, so the workflow does not grow.

### What Each Review Cost and Found

| Review | Runs | Provider and model | Provider time | Points | Verified true |
|---|---|---|---|---|---|
| Design critic | 3 passes | `agy` / `gemini-4-neon-xhigh` (google) | 1833 s | 28 | 19 |
| Principal Review | 3 rounds | round 1 `codex` / `gpt-6.1-sol` (openai); rounds 2 and 3 `agy` / `gemini-4-neon-xhigh` | 1501 s | 7 | 7 |

Codex did not run in rounds 2 and 3. The logs do not print why; Role 1.0 reported its 5H quota
empty that day. The Principal Review stopped on `FIX_LOOP` after round 3 of 3; Role 1.0 ruled that
the round 3 finding be fixed and the epic packaged without a fourth round.

### Each Principal Review Finding Against the Critic

| Round | # | Severity | Finding | Raised by the critic? | Origin |
|---|---|---|---|---|---|
| 1 | 1 | Critical | LCD-1: an epic with no HLD on the primary checkout counted as landed | yes: points 4, 15 and 23, once per pass | original design; kept by Role 1.0's decision until the Principal Review |
| 1 | 2 | Important | after a `BACK_PRESSURE_STOP` a `warn` passed without a release | no | introduced by the fix after critic pass 2; pass 3 did not see it |
| 1 | 3 | Important | malformed Markdown ledger rows and entries without epic or gate were dropped | no | the ledger merge added after critic pass 2 |
| 1 | 4 | Important | a failed Gate 4 recording did not halt the runner | partly: point 21 named both call sites | the fix of point 21 added only the fallback |
| 2 | 1 | Important | the fallback ran the kit's script in the repository and left the tree dirty | no | introduced by the fix of point 21 |
| 2 | 2 | Minor | empty epic cell, `bool` gate and non-ASCII digits passed the ledger read | no | gap in the fix of round 1 finding 3 |
| 3 | 1 | Important | the jsonl-only fallback let a later render drop tracked Markdown rows | no | introduced by the fix of round 2 finding 1 |

### Reading

- Two of the seven findings overlap with the critic: one fully, one in part. The one Critical
  finding is the full overlap, and the critic had raised it three times. Role 2.1 first rated that
  point `debatable`; that rating was too light.
- The other five findings are defects in revisions, not in the design the critic first read. Four
  come from fixes of critic points and of earlier findings; one decision, the ledger fallback of
  point 21, was reported four times because each fix was partial.
- The comparison is not a fair one. The Principal Review read the design only after 19 critic
  points were fixed, so it could not show whether it would have found them. Nothing here says the
  critic's other true points would have been missed or found.
- What the data does show: a third critic pass did not catch a defect that its own fixes
  introduced (round 1 finding 2), and repeated passes of either review mostly inspect the author's
  latest fixes. A second or third critic pass on a design costs about as much as a review round.

### A/B Run Still Owed

To settle the question, run the Principal Review once on the design as it was before any critic
fix: commit `ac1323f6`, in a separate worktree so that this epic's `principal_review.md` is not
touched, with `codex` as the reviewer (`--cli codex`), scope full. Then compare its findings with
the 28 points above and record:

- how many of the 19 true points the round reports, and at what severity;
- what it reports that no critic pass did;
- its duration against the 511 s of the first critic pass.

Role 1.0 decides from those numbers. If the round finds most of what the first critic pass found,
the proposal to bring to Role 1.0 is to drop the separate design pass and carry its one distinct
instruction, a stated position with the strongest objection, into round 1 of the Principal
Review. If it does not, the design pass stays, limited to one pass (Role 1.0's rule of
2026-12-14). Ask Role 1.0 before running it; it was not run on 2026-12-14 because the Codex 5H
quota was empty.

## Code Pass

Not run yet. It runs before Gate 4. If it would print `not required`, Role 2.1 tells Role 1.0
before Gate 4.

## Gate 5 Dispositions

Not decided yet.
