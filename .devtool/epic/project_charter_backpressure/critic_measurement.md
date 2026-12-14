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

No record was produced, so there is no position and no objection yet.

Why no provider answered:

- `claude` and `kiro` are excluded: their models share the design family `anthropic`.
- `codex` is excluded for the design target: with a derived order the critic leaves out the
  provider the Principal Review would pick first, and that provider is `codex` today.
  `critic-eligibility --target design` prints `CRITIC_ELIGIBLE: agy design_family=anthropic order=derived`.
- `agy` is the only candidate and no profile of its pool could serve: 9 profiles were
  `INELIGIBLE`, 3 had 0.0% of the Argon quota left, 1 does not offer `gemini-4-carbon-medium`.

Quota used: none on a critic provider. The Claude weekly quota of Role 2.1 read 5.0% before the
attempts and 4.0% after them and the diagnosis.

Open decision for Role 1.0: which provider runs the design pass, or whether the epic goes on
without one. Until a record exists, the comparison with the Principal Review findings cannot be
made.

## Code Pass

Not run yet. It runs before Gate 4. If it would print `not required`, Role 2.1 tells Role 1.0
before Gate 4.

## Gate 5 Dispositions

Not decided yet.
