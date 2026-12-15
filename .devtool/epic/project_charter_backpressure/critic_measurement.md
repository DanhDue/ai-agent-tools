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

### Blind Codex A/B Run on the Pre-Critic Design (`ac1323f6`)

Run on 2026-12-15 with Role 1.0's approval to compare one Principal Review round directly against
the first design critic pass on the exact same pre-critic artefacts (`ac1323f6` is byte-for-byte
identical to `835106f3` minus `critic_measurement.md`, and no code outside `.devtool/` changed
between `ac1323f6` and packaging).

#### Hermetic Blind Isolation and Audit

To prevent git-object or primary-checkout leakage that a linked `git worktree` would expose, the
run executed inside a standalone repository `/tmp/pcb-ab-blind-codex` created via
`git init -b main` and `git fetch --no-tags <repo> ac1323f6` with `FETCH_HEAD` removed.

- **Pre-flight audit**: `HEAD == ac1323f663a2b2eb14ae67bffcbd40a184abf99c`, no remotes, no tags,
  only branch `main`, `git cat-file -t 835106f3` failed (no post-`ac1323f6` objects present), no
  `critic_measurement.md`, `critic_design.json`, `principal_review.md`, `handoff.md`,
  `.devtool/state/`, or `build/reviews/`; `check_epic_readiness.py` exited 0 (`0 FAIL, 0 WARN`).
- **Post-run forensic audit**: raw log archived under git-ignored
  `build/reviews/ab_blind_codex_ac1323f6/`. Codex searched `~/.codex/memories/MEMORY.md` for
  `project_charter|backpressure`, which returned zero matches for this epic (only October–November
  2026 entries for other epics); every remaining command ran strictly inside
  `/private/tmp/pcb-ab-blind-codex` with zero reads of the live repository or any critic/review
  record. Temporary directory `/tmp/pcb-ab-blind-codex` was removed after archiving.

#### Run Metadata and 1-Pass vs 1-Pass Summary

| Field / Metric | Design Critic Pass 1 (`835106f3` = `ac1323f6` + measurement) | Blind Principal Review Round 1 (`ac1323f6`) |
|---|---|---|
| Command | `run_external_review.py run --kind critic --target design --epic-dir project_charter_backpressure --base main` | `run_external_review.py run --kind principal --epic-dir project_charter_backpressure --base main --cli codex --full` |
| Provider, model, family | `agy` (`khangatuaon248`), `gemini-4-neon-xhigh`, `google` | `codex` (`default`), `gpt-6.1-sol` (effort `high`), `openai` |
| Wall-clock duration | `511 s` (3 passes total: `1833 s`) | `414 s` (19% faster than Pass 1) |
| Quota consumed | not measurable (post-run probe printed no figures) | Codex 5H: `100.0% -> 72.0%` (`-28.0%`); 7D: `29.0% -> 24.0%` (`-5.0%`) |
| Verdict / Position | `oppose` (10 points, `#1`–`#10`) | `CHANGES REQUIRED` (7 `Important` findings, `C1`–`C7`) |
| Verified true defects | `7 / 10` (`#1`, `#2`[later true], `#3`, `#4`[later Critical], `#5`, `#6`, `#7`; 3 `debatable`/accepted) | `6 / 7` technical bugs (`C1`–`C6`) + `1 / 7` HLD traceability omission (`C7`); 0 false positives |
| Bucket 1 overlap (Pass 1's 7 true defects on `ac1323f6`) | `7 / 7` | `5 / 7` (`71%`: `#1`, `#3` core, `#4`, `#5`; missed `#2/#21`, `#6`, `#7`) |
| Bucket 2 overlap (7 pre-existing `ac1323f6` defects missed by Pass 1, found in Pass 2/3) | `0 / 7` | `1 / 7` (`C5` = `#12`; missed `#14` error-line part, `#16`, `#18`, `#22`, `#24`, `#25`) |
| Bucket 3 net-new (missed by all 3 critic passes) | `0` | `1` live technical bug (`C6`, patched in Task 05 before Stage 3) + `1` HLD G8 omission (`C7`) |

*(Post-Pass-1/Pass-2 fix regressions `#11`, `#13`, `#17`, `#19`, `#20/#27`, and `#26` did not exist
at `ac1323f6` and are excluded from the denominator.)*

#### Blind Codex Findings Against Source and the Three Critic Passes

| # | Severity | Location | Finding | Source Verdict | Overlap With Critic |
|---|---|---|---|---|---|
| C1 | Important | HLD L291 / LCD-1 | Primary-checkout `Done` does not prove landing (`entry-point-and-resume.md:30` recognizes `Done` while a PR is open); missing primary HLD excludes branch-only epics. | `true` | Yes: Pass 1 `#4` (`#15`, `#23`), plus deeper open-PR `Done` evidence |
| C2 | Important | Task 01 L141 | `first_load_bearing` uses `fnmatch` (`design_risks.py:296`) while permissions use `task_contract.path_matches` (L1027): `**/*.sql` matches `x.sql` in permissions but not in R10/Gate 2. | `true` | Yes: Pass 1 `#5` |
| C3 | Important | Task 06 L171 | `scan_gate_ledger` is not read-only (`resume_context.py:1734` hydrates and writes JSONL at L507–510); `PCB-AR-09` fixture misses it. | `true` | Yes (core): Pass 1 `#3` (did not mention raw-slug revocation mismatch) |
| C4 | Important | Task 08 L115 | `_halt_with_decision` disarms Full Auto (`lifecycle_runner.py:1453–1455`), turning `oss` into `warn` so `--release` refuses with `nothing to release` and a stage reset bypasses admission without a release. | `true` | Yes: Pass 1 `#1` (Strongest Objection) + predicted the `warn`-after-disarm bypass later flagged in live PR Round 1 `#2` (missed by Critic Pass 3) |
| C5 | Important | Task 08 L116 | `_back_pressure_gate()` ran before `_check_full_auto_ttl_or_halt()`: expired Full Auto reads unarmed (`full_auto_mode.py:556–572`), `oss` saves `back_pressure_checked=True` before TTL halt, and re-arm skips the check. | `true` | Yes: Pass 2 `#12` (missed by Critic Pass 1) |
| C6 | Important | Task 05 L136 | `audit_load_bearing` collapses an invalid base charter (`CharterError`) into `None`; if `HEAD` deletes that broken charter, both are `None` and it returns `charter absent` instead of reporting deletion of `.agents/config/charter.json`. | `true` (still present at packaged `HEAD` `2b6bfd28`; patched in Task 05 before Stage 3) | No — **net-new** (missed by all 3 critic passes and all 3 live Principal Review rounds) |
| C7 | Important | HLD L496 / Spec L383–400, L583 | Spec G8 and AC13 require `critic_measurement.md`, both passes, quota/duration evidence, and Gate 5 dispositions, but the HLD omits G8 from its deliverables and Kanban breakdown. | `true` (HLD traceability gap) / `debatable` as a code task blocker (Spec L109 declares measurement hand-kept) | No — **net-new** (missed by all 3 critic passes) |

#### Decision of Role 1.0 (2026-12-15)

- **Workflow decision (Option A)**: drop the separate `--kind critic --target design` step at Gate 2
  and fold its one distinct instruction (an explicit overall `Position` + `Strongest Objection`
  targeting core assumptions and recovery flows) into Principal Review Round 1, combined with
  cross-family reviewer diversity rather than a separate design-critic stage.
- **Timing**: keep the **Code Pass Critic** before Gate 4 of `project_charter_backpressure` so that
  Goal G8 / AC13 has complete design + code measurement data; apply the kit change and record the
  ADR in the follow-up pass after Gate 5.
- **Bonus fix applied**: `C6` was patched in `task_05_audit_load_bearing_section.md` (separating
  `base_exists` from parsed `base` in `audit_load_bearing`), HLD, and `PCB-ST-08`, and `handoff.md`
  was re-anchored via `package_epic.py --revise` prior to Stage 3.

## Code Pass

Recorded on 2026-12-15 after Cross-Model Review converged in Round 3 (`PASS`, 0 findings at `7d8aa361`) and before full Gate 4 (`--profile epic`).

| Field | Value |
|---|---|
| Command | `run_external_review.py run --kind critic --target code --epic-dir project_charter_backpressure --base main --auto-quota` |
| Eligibility | `CRITIC_ELIGIBLE: codex design_family=anthropic order=explicit` (`kiro` dropped: `claude-opus-5.5` shares HLD design family `anthropic`) |
| Provider, model, family | `codex` (profile `default`), `gpt-6.1-sol` (effort `high`), `openai` |
| Time and duration | 2026-12-15 17:52:16Z to 17:54:52Z, `156 s` |
| Quota used | Codex 5H: `37.0% -> 20.0%` (`-17.0%`); 7D: `4.0% -> 2.0%` (`-2.0%`) |
| Candidate and code tree | `7d8aa361` (committed record at `58600d2d`), code tree `6198ed8761ca` |
| Position | `concerns` |
| Objections | `1` strongest objection (+ `2` assumptions introduced, `1` maintainability cost / simpler alternative; stranger test: `yes — none`) |
| Raised elsewhere | **no** — searched 3 Cross-Model Review rounds (`3` findings across `review_results.md`), 10 task-review passes (`23` observations across `build/logs/w*_task*_rev1.json` / `19` entries in `review_audit_notes.jsonl`), and 3 Principal Review rounds (`7` findings). Design Critic `#20`/`#28` noted the general "third ledger reader" duplication before code existed, and `#4`/`#15`/`#23` + PR Round 1 `#1` covered Assumption 2 (LCD-1), but none raised the `back_pressure.py:224` lexical vs `resume_context.py:541` UTC timestamp ordering drift (introduced when Round 2 fix `3e07c45c` updated `resume_context.py` while `back_pressure.py` lay outside the Round 2->3 delta diff). |
| Role 2.1 source verdict | **`true`** (proposed disposition: **`follow-up`**; Role 1.0 decides at Gate 5) |

### Record Summary (`critic_review.json`)

- **Strongest objection (verbatim)**: `scripts/back_pressure.py:224 sorts timestamps lexicographically, then selects the last Gate 4 entry. An approval at 2026-12-14T10:00:00Z sorts after its later revocation at 2026-12-14T10:00:00.500000+00:00. The revoked epic remains counted and can incorrectly stop Stage 3. Conversely, reversed event types can hide an active approval. resume_context.py:541 already parses timestamps chronologically, so two readers can disagree about the same ledger.`
- **Assumptions introduced**:
  1. *Every ledger timestamp uses a representation whose lexical order equals chronological order.* — Breaks if wrong: mixed fractional precision, timezone offsets, or `Z` versus `+00:00` representations can select the wrong approval or revocation, causing false stops or undercounting.
  2. *The primary checkout remains on the intended landing branch with trustworthy working-tree HLD status.* — Breaks if wrong: switching that checkout to an unmerged branch or editing its `Status` to `Done` can remove unfinished work from the queue without a merge. *(Explicitly documented as LCD-1 / SE-04 and kept by Role 1.0 in Design Pass `#4`/`#15`/`#23`.)*
- **Maintainability cost**: Back-pressure independently implements ledger reconciliation, ordering, and revocation selection alongside `resume_context`; changes to ledger semantics must be coordinated across both implementations, and their ordering already differs.
- **Simpler alternative**: Share a read-only ledger reconciliation helper that normalizes timestamps to UTC, while keeping hydration and writes separate.
- **Stranger test**: `yes` (`stranger_missing`: `none`).

### Role 2.1 Read-Only Source Verification

| # | Item | Verdict | Evidence | Proposed disposition |
|---|---|---|---|---|
| C-1 | `back_pressure.py:224` lexical timestamp sort diverges from `resume_context.py:541` UTC chronological sort | `true` | `scripts/back_pressure.py:224` sorts via `str(entry.get("timestamp", ""))` (per `task_06_back_pressure_check.md:197`) whereas `scripts/resume_context.py:541-546` (`_gate_entry_sort_key`, added in Round 2 fix `3e07c45c`) parses timestamps to UTC via `_state_envelope._parse_iso_datetime`. Because ASCII `'Z'` (90) > `'.'` (46) > `'+'` (43), `2026-12-14T10:00:00Z` sorts after `2026-12-14T10:00:00.500000+00:00` (and `+07:00` offsets invert across hours), so `resume_context` and `back_pressure` disagree on the same ledger. Exposure today is bounded: all 3 live gate-ledger writers (`resume_context.py:1775, 2317`; `lifecycle_runner.py:1935-1948, 1973`) emit `datetime.now(timezone.utc).isoformat()` (`+00:00`, all 145 rows of `.devtool/GATE_LEDGER.md` use `+00:00`), so mixed `Z`/offset rows enter only via hand edits, migrations, or external scripts. | `follow-up` (align `back_pressure.py:224` and `check_tasks.py:3009` to a shared read-only UTC-normalizing helper in the post-Gate-5 follow-up without invalidating Round 3 convergence or `critic_review.json`) |
| C-2 | Assumption 2: primary checkout working-tree HLD `Status` as landed signal | `debatable` (known LCD-1) | `scripts/back_pressure.py:124-147, 407`; documented as LCD-1 / SE-04 and tightened for missing HLDs in Principal Review Round 1 `#1`. | `accept` (already kept by Role 1.0 in Design Pass `#4`/`#15`/`#23`) |

### Cross-Pass Measurement Comparison (Goal G8 / AC13)

| Pass | Epic | Provider / Model / Family | Duration | Quota Used | Position | Objections / Points | Raised Elsewhere | Role 2.1 Verdict |
|---|---|---|---|---|---|---|---|---|
| Baseline (Code) | `design_time_risk_prompts` | `codex` (openai) | `< 120 s` | n/a | `concerns` | `1` | no (`9` review findings, `103` task obs) | `true` |
| Design Pass (3 runs) | `project_charter_backpressure` | `agy` / `gemini-4-neon-xhigh` (google) | `1833 s` (`511+707+615 s`) | unreadable post-run | `oppose` (x3) | `28` points (`19` true) | pre-PR; Blind Codex A/B found `5/7` Pass-1 true + `1` Pass-2 + `1` net-new bug in `414 s` | `19/28 true` |
| Code Pass (1 run) | `project_charter_backpressure` | `codex` / `gpt-6.1-sol` (openai) | `156 s` | Codex 5H `-17.0%`, 7D `-2.0%` | `concerns` | `1` strongest objection | **no** (`3` CR findings, `23` task obs, `7` PR findings) | **`true`** |

**Signal takeaway for Gate 5**: Across two epics, the single **Code Pass Critic** took `< 3 min` each (`< 120 s` and `156 s`) and found **1 verified true cross-module defect per epic** that every prior review round and task review missed (here, semantic drift created by a Round 2 delta fix in a file outside the delta diff), reinforcing Role 1.0's Option A decision to drop the expensive multi-pass Design Critic while keeping the lightweight Code Pass Critic.

## Gate 5 Dispositions

Recorded on 2026-12-16 upon Role 1.0 Gate 5 sign-off and approval to merge `epic/project_charter_backpressure` locally into `main`:

| # | Pass / Item | Role 2.1 Verdict | Role 1.0 Disposition | Action / Tracking |
|---|---|---|---|---|
| C-1 | Code Pass strongest objection: `scripts/back_pressure.py:224` lexical timestamp sort vs `scripts/resume_context.py:541` UTC chronological sort | `true` (bounded exposure: all 3 live writers emit UTC `+00:00`) | `follow-up` | Align `scripts/back_pressure.py:224` and `skills/check-tasks/resources/scripts/check_tasks.py:3009` via a shared read-only UTC-normalizing ledger helper in the post-Gate-5 follow-up pass |
| C-2 | Code Pass Assumption 2: primary checkout working-tree HLD `Status` as landed signal (LCD-1 / SE-04) | `debatable` | `accept` | Kept as designed (consistent with Role 1.0's Design Pass `#4`/`#15`/`#23` decision and Principal Review Round 1 `#1` hardening) |
| D-11..28 | Design Pass Attempts 4–5 points applied during design revision | `12` true fixed, `3` debatable accepted/follow-up | `confirmed` | Already reflected in shipped Tasks 01–10 and BDD suite (`57/57` PASS); workflow decision (Option A: drop separate `--kind critic --target design`, keep Code Pass Critic before Gate 4, fold overall Position + Strongest Objection into Principal Review Round 1) scheduled for the post-Gate-5 kit follow-up and ADR |
