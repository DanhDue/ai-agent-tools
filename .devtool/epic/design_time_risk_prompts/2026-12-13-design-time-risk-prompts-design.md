# Design-Time Risk Prompts Design

- **Date**: 2026-12-13
- **PIC**: khangatuaon248
- **Status**: Approved at Gate 1 on 2026-12-13 (spec commit `557ddccf`)
- **Epic slug**: `design_time_risk_prompts`
- **Sequence**: Epic 2 of 3 adopting Factory practices (Epic 1: verification integrity, merged as `40873464`; Epic 3: project charter and back-pressure)
- **Source**: Factory reference repository (`factory-spec`, `factory-critic`, `factory-verify`) and the review report of 2026-12-12, both cross-checked against the kit at `40873464`

## Table of Contents

- [Background and Problem](#background-and-problem)
- [Shipped Announcement](#shipped-announcement)
- [Goals](#goals)
- [Non-Goals](#non-goals)
- [Scope Cross-Check Against the Factory Source](#scope-cross-check-against-the-factory-source)
- [Design Overview](#design-overview)
- [Stage 1 Spec Sections](#stage-1-spec-sections)
- [Design Risk Sections in the HLD](#design-risk-sections-in-the-hld)
- [Design-Time Contract Hint](#design-time-contract-hint)
- [Critic Review](#critic-review)
- [Human Read Required Flag Extension](#human-read-required-flag-extension)
- [Rollout and Compatibility](#rollout-and-compatibility)
- [Components and Files Touched](#components-and-files-touched)
- [Error Handling](#error-handling)
- [Testing Strategy](#testing-strategy)
- [Execution Constraints for This Epic](#execution-constraints-for-this-epic)
- [Assumptions, Risks and Dependencies](#assumptions-risks-and-dependencies)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Acceptance Criteria](#acceptance-criteria)

## Background and Problem

Epic 1 made Gate 4 prove that tests mean something. It did nothing about the decisions made before
any code exists, and nothing asks whether a finished change should have been built that way. Five
facts about the kit at `40873464` leave those questions unasked.

1. **A design does not say where it is guessing.** An HLD presents every decision with the same
   confidence. Role 1.0 approves Gate 2 without knowing which decisions rest on an unverified
   assumption, and the Principal Review checklist (P1 to P8) spreads its attention evenly.
2. **A migration or refactor can be approved with no statement of what proves equivalence.**
   `check_code_impact.py` prints `UNPROTECTED CODE` as advice to the implementer. No design gate
   reads it, and the kit has no notion of an epic that promises unchanged behaviour.
3. **A spec is not required to say what it leaves out.** `dev-designer` requires Goals and Non-Goals
   in the HLD. `dev-brainstorming` requires neither, so scope grows before Stage 2 starts.
4. **No reviewer argues against the change.** `/principal-review` and `/cross-model-review` check
   that the work matches the contract. Both prompts hand the reviewer the mechanical results first.
   None asks what was assumed, whether a simpler version exists, or what the change costs later.
5. **Review independence is not computed.** On 2026-12-13 `dev_config.py status` binds
   `ai_architect_reviewer` and `orchestrator` to claude opus and `programmer` to claude sonnet. The
   HLD records a profile (`PIC`) and no model. The external review priority (agy, codex, claude,
   kiro) holds two entries that resolve to Claude Opus, so a fallback can hand a Claude-written
   design back to Claude.

A sixth, smaller fact comes from Epic 1 (observation 2398): `check_task_contract.py --design` accepts
a RED row on a task that changes no production file. Such a row cannot fail for the right reason.
An external reviewer caught two of these in Epic 1; the mechanical gate has every input it needs.

## Shipped Announcement

Design reviews now show where a design is guessing. Every epic design names its three least-confident
decisions, you see them when you approve the task breakdown, and the outside design review attacks
them first. An epic that migrates or restructures existing behaviour cannot be approved until it
says what proves the old and the new behaviour are the same. Once the code review has converged, a
reviewer from a different model family than the one that wrote the design argues the case against
the change, without re-running any check, and its position is the first thing you read at sign-off.
When the lifecycle runs unattended, the same kind of reviewer reads the design before any task is
written, and a firm objection stops the run and waits for you. Specs now state what is deliberately left out and announce the change as if it had already shipped.

## Goals

- Make every HLD name the three decisions its author is least confident about, show them to Role 1.0
  at Gate 2, and point the Principal Review at them first.
- Refuse Gate 2 readiness for a migration or refactor epic that does not name its behaviour oracle or
  does not order the oracle before the changes it protects.
- Require a Stage 1 spec to state its Non-Goals and a shipped announcement.
- Add an adversarial critic that reviews the finished code of every epic that changes production
  code, runs on a model family other than the HLD author's, receives no gate results, and reports
  to Role 1.0 at Gate 5 without opening a fix loop.
- Under Full Auto Mode, where Role 2.1 stamps Gate 2 on its own design, run the same critic on the
  HLD before any task file is written, and stop for Role 1.0 when it opposes.
- Record the model that wrote each HLD so that the critic's independence is computed, not assumed.
- Extend the `HUMAN_READ_REQUIRED` flag with the critic's outcome.
- Warn at design time about a RED row on a task that has no production file.

## Non-Goals

- **An automatic critic pass on the HLD in interactive mode.** There Role 1.0 reads the HLD at the
  task-breakdown checkpoint and is the second viewpoint, and the pass would spend external quota
  ahead of the Principal Review. The pass runs automatically under Full Auto Mode only; in
  interactive mode it is available on request with the same command.
- **A design-time hint for RED and GREEN rows that run different commands** (Epic 1, SE-22).
  Reconsidered with data and rejected; see [Design-Time Contract Hint](#design-time-contract-hint).
- **Applying model-family exclusion to `/principal-review` and `/cross-model-review`.** Their
  provider chains can also select the author's family (observation 2405). This epic applies the rule
  to the critic only. Left for Role 1.0 to decide.
- **Reviewing tasks that are not `review_tier: "full"`.** Such tasks skip `task-reviewer`, so between
  the implementer and the end-of-epic review they have one viewpoint. Recorded for Role 1.0; not
  changed here.
- **Reviewing Orchestrator briefs** (observation 2403). Recorded for Role 1.0; not changed here.
- **A fix loop for critic output.** The critic's position is shown to Role 1.0. It produces no
  findings table, no triage and no fix round, and it never fails Gate 4. The only automatic
  consequence is the Full Auto halt on a design `oppose`.
- **Risk-based triggers for the critic.** It runs on every epic that changes production code.
- **A `critic` persona key or an on/off switch for the critic** in `/d3nexus:dev-config`. The
  catalogue gains the model family, the review settings gain the critic priority and one status
  line; nothing else is configurable.
- Repository `tier`, `load_bearing_paths`, charter and back-pressure. That is Epic 3.
- Report items #9 (tracer-bullet first slice) and #3 (`doctor`), and observations 2399 and 2400.
- The open items of Epic 1: `proof_keep_globs` matching from the repository root only, `enforce` on
  Rust repositories, the done gate for measurement-only tasks, the dirty check with an untracked
  `build/`.
- The same spec sections for `doc-brainstorming`.

## Scope Cross-Check Against the Factory Source

Each item was read in the Factory template and in the kit, not taken from the report's numbering.

| Item | What Factory does | Kit at `40873464` | In this epic |
|---|---|---|---|
| Report #15, critic | `factory-critic`: six lenses, positions `no-objection`, `concerns`, `oppose`, a fixed six-field output; forbidden to re-run gates, to comment on style, to manufacture objections. Called from `factory-spec` gate 2 and from `factory-verify` step 5 | Absent | Yes: code pass on every epic, design pass under Full Auto Mode |
| Report #16, remainder | `Human read required` line in `factory-verify` | Five reason codes in `human_read_reasons` | Yes, two codes added |
| Report #8, least-confident decisions | `factory-spec` gate 3 (program design) | Absent; `handoff.md` has a free-form `Open Notes` | Yes |
| Report #7, oracle | `factory-spec`, migrations only: build, typecheck, characterization tests, then migrate | Absent as a gate | Yes |
| Report #6, not-doing and announcement | `factory-spec` gate 1 | HLD only | Yes, added by Role 1.0 |
| Observation 2398 | Not in Factory | No check | Yes, added by Role 1.0 |
| Epic 1 SE-22 | Not in Factory | No design-time finding | Reconsidered, rejected |

Where the report or the request differs from the source:

- **SE-22 concerns a RED row with no GREEN row of the same command**, not rows that share a command.
  The fixture that pins `warnings == []` uses RED `python3 tool.py red` and GREEN
  `python3 tool.py green`.
- **Factory places the least-confident decisions at its gate 3.** The kit's equivalent is Gate 2.
  Feeding them to the Principal Review is the report's proposal, not Factory's.
- **The report triggers the oracle rule on an epic label.** The kit has no epic-level label, and
  Factory speaks of migrations only. This spec defines the trigger.
- **The report triggers the critic on `LOAD_BEARING`**, which is Epic 3. Role 1.0 decided the critic
  runs on every epic that changes production code.
- **Epic 1 states that every flag trigger is computed and none is a judgement.** A critic position is
  a judgement. The flag is therefore computed from a recorded critic result bound to the code tree.

## Design Overview

Three additions at design time feed one block that Role 1.0 reads at Gate 2. One addition after
review feeds the flag that Role 1.0 reads at Gate 5.

```mermaid
flowchart TD
    A["Stage 1: spec with Non-Goals and Shipped Announcement"] --> B["Stage 2: HLD with Change kind, Design model, three LCDs, Behaviour Oracle"]
    B -->|"Full Auto Mode only"| B2["Design critic pass on the HLD and BDD suite"]
    B2 -->|"oppose"| B3["Hard halt: wait for Role 1.0"]
    B2 -->|"no-objection, concerns or missing"| C
    B --> C["check_epic_readiness.py rule R9"]
    C -->|"FAIL"| B
    C -->|"PASS"| D["DESIGN_RISKS block printed by readiness"]
    D --> E["Gate 2 prompt quotes the block and lists critic-eligible providers"]
    E --> F["Principal Review attacks the LCDs first"]
    F --> G["Stage 3: tasks, Pre-Review Gate, Cross-Model Review converges"]
    G --> H["Critic pass on a provider outside the design model family"]
    H --> I["critic_review.json bound to the code tree"]
    I --> J["Gate 4: audit_epic.py reads the record"]
    J --> K["Gate 5 report: HUMAN_READ_REQUIRED, critic position, LCD titles"]
```

The design-time parts are deterministic checks on document structure. The critic is one external
model call per epic, two under Full Auto Mode, whose result is stored, then read mechanically.

## Stage 1 Spec Sections

A spec written by `dev-brainstorming` contains two more `##` sections.

- **`## Non-Goals`**: at least one item the work deliberately does not do. This is where an idea is
  cut or killed while that is still cheap.
- **`## Shipped Announcement`**: two to five sentences written as if the change had shipped, for the
  person it affects. It names no file, function or command and contains no code span and no fenced
  block. If the announcement cannot be written without them, the value to that person is unclear.

`check_document.py` gains the flag `--require-spec-sections`. With it, a file fails when either
heading is missing, when either section is empty, or when the announcement holds a code span or a
fenced block. The verification command in `dev-brainstorming` passes the flag. The rule is explained
in a new reference file; `SKILL.md` gains one line and the flag.

The flag is used only in Stage 1. Readiness does not check specs, so specs approved earlier stay
valid.

## Design Risk Sections in the HLD

### Meta Data Lines

Two lines join the HLD Meta Data.

| Line | Values | Meaning |
|---|---|---|
| `- **Change kind**:` | `feature`, `migration`, `refactor` | `migration` moves existing behaviour to another stack, library, schema or storage. `refactor` restructures existing production code and promises unchanged behaviour. Everything else is `feature`. A mixed epic takes the riskier value: `migration`, then `refactor`, then `feature` |
| `- **Design model**:` | One or more model identifiers, comma-separated | The model or models that wrote the HLD. An interactive session states its own model identifier; the autonomous runner writes the resolved `ai_architect_reviewer` binding |

A model identifier maps to a family (`anthropic`, `openai`, `google`, `local`) through the model
catalogue of `/d3nexus:dev-config`. Each catalogue entry carries a `family`, derived from the model
identifier when it is not set and settable with `dev-config models add --family`. An identifier that
maps to no family is rejected by readiness.

### Least-Confident Decisions

The HLD gains the section `## Least-Confident Decisions` with exactly three entries.

```markdown
### LCD-1: <the decision, in one line>

- **Assumption**: <what was assumed and not verified>
- **If wrong**: <what breaks, and where it shows first>
- **Tasks**: `task_03_<name>.md`, `task_07_<name>.md`
```

- Exactly three, never fewer. Asked for doubts, an author answers "none"; asked for the three least
  confident decisions, an author always has an answer. More than three dilutes the signal.
- `Tasks` names the task files that encode the decision, or `none — <reason>` when no task does.
- Every named task carries `review_tier: "full"` and contains the token `LCD-<n>`, so the
  `task-reviewer` reads the doubt in the task it reviews.

### Behaviour Oracle

When `Change kind` is `migration` or `refactor`, the HLD contains `## Behaviour Oracle`.

```markdown
- **Oracle**: <the artefact that proves old and new behaviour are the same>
- **Oracle tasks**: `task_01_<name>.md`, `task_02_<name>.md`
- **Pinned by**: `tests/<existing test paths>`
```

- `Oracle tasks` lists the tasks that build the oracle: make it build, make it typecheck, pin current
  behaviour with characterization tests or golden-master snapshots. Each carries the label `oracle`.
  The value `none — existing suite` is allowed when `Pinned by` names test paths that exist at the
  base.
- **Ordering.** Every task that is not an oracle task and whose `Allowed files` hold an existing
  production file is blocked, directly or transitively, by every oracle task. The oracle is green
  before the first change it protects.
- A characterization test passes at the base by definition, so an oracle task that only adds such
  tests uses `RED: n/a — characterization`. This agrees with the hint in
  [Design-Time Contract Hint](#design-time-contract-hint).
- An existing production file is a tracked path that is not a test path, not documentation and not
  marked `(new)`. Test paths are decided by the classifier Epic 1 introduced.

### Readiness Rule R9

`check_epic_readiness.py` gains rule `R9`. It fails when:

| Check | Failure text names |
|---|---|
| `Change kind` missing or not one of the three values | The line |
| `Design model` missing, or an identifier with no known family | The identifier |
| The section does not hold exactly `LCD-1`, `LCD-2`, `LCD-3`, or a field is empty | The entry and the field |
| A task named by an LCD does not exist, is not `review_tier: "full"`, or lacks the `LCD-<n>` token | The task |
| Kind is `migration` or `refactor` and `## Behaviour Oracle` is missing or a field is empty | The field |
| An oracle task does not exist or lacks the `oracle` label | The task |
| `Oracle tasks` is `none` and a `Pinned by` path does not exist at the base | The path |
| A non-oracle task that edits an existing production file is not blocked by every oracle task | Both tasks |

For a `migration` or `refactor` epic, R9 also lists every existing production file in any task's
`Allowed files` that has no paired test, as `WARN` lines. Pairing reuses `find_paired_test` from
`check_code_impact.py`. The list informs Role 1.0; it does not fail readiness.

On success readiness prints one block, last in its output:

```text
DESIGN_RISKS: kind=refactor design_model=claude-opus-5-5 lcd=3 oracle=task_01_pin_parser,task_02_golden_outputs unpinned=4
LCD-1: <title> [task_03_x, task_07_y]
LCD-2: <title> [task_05_z]
LCD-3: <title> [none]
```

### Consumers of the Block

- **Gate 2.** `dev-designer` quotes the block verbatim in the Gate 2 prompt, above the provider
  priority. It is never paraphrased (observation 2403). Below it the prompt prints one line from
  `run_external_review.py critic-eligibility`, for example
  `CRITIC_ELIGIBLE: agy,codex design_family=anthropic`, or a warning when no provider is eligible.
  When a current design critic record exists, its `CRITIC_REVIEW:` line and strongest objection
  follow.
- **Principal Review.** `$readiness_output` already carries readiness output into the prompt, so the
  block reaches the reviewer with no new template variable. The prompt gains a paragraph placed
  before the checklist: open each LCD in the HLD, test its `Assumption` against the source at the
  candidate commit, and report a finding when the assumption is false, when no Verification row
  would notice it failing, or when `If wrong` has no Stop condition or rollback. The checklist gains
  **P9 (Change kind and oracle)**: the declared kind matches what the tasks do, and the oracle pins
  the behaviour the tasks change. Both copies of the prompt receive the same text.
- **Handoff.** `handoff-template.md` gains one sentence under `Read First` that points to the HLD
  section. The decisions are not copied into `handoff.md`.
- **Gate 5.** Both Gate 5 reports print the three LCD titles under the critic block, so Role 1.0
  reads the code knowing where the design guessed.

The Principal Review does not receive the critic's lenses. A finding such as "a simpler design
exists" would enter the auto-fix loop and redesign the epic without Role 1.0.

## Design-Time Contract Hint

### Rule From Observation 2398

`check_task_contract.py --design` emits a warning for a task that has at least one RED row while
every entry of its `Allowed files` is a test path:

```text
warning: <task_stem>: RED row has no production file to fail on; use "RED: n/a — <reason>" or list the production file whose change the test needs
```

A read-only probe over the 199 task files with a Verification table under `.devtool/` (187 with a
RED row, 191 RED rows) found two tasks the rule fires on:
`gate4_throughput/task_01_restore_green_baseline.md` and
`lifecycle_telemetry_and_stage_progress_ui/task_04_integration_and_cdp_acceptance_verification.md`.
Both are true cases, and Epic 1's Principal Review caught two more before they were merged. Under
Epic 1's proof such a row ends as `NOT_PROVEN` at Gate 4 or blocks the implementer at the RED phase,
so the warning predicts a failure that is expensive later.

It is a warning, not a problem: four cases are too few to rule out a legitimate exception. It must
fire on no fixture of a pre-existing test. Where it would, the rule is narrowed; the test is not
amended.

### SE-22 Reconsidered

Epic 1 removed a design-time rule that reported a RED row with no GREEN row of the same command, and
deferred "a narrower design-time hint" to this epic. The same probe measured both forms.

| Rule | RED rows it fires on |
|---|---|
| SE-09 as written: no GREEN row with the identical command | 131 of 191 |
| Narrower: a test path the RED row runs is run by no GREEN row of the task | 0 of 191 |
| Path-less RED command that differs from every GREEN command | 0 of 191 |

The broad form fires on the kit's own canonical shape, RED by node identifier and GREEN on the whole
file. The narrow form has never fired, and no `control failed` result in the kit's history comes from
this cause. The control run at Gate 4 already enforces the property. No hint is added. Revisit it if
a Gate 4 proof ever reports `BLOCKED (control failed)` because a RED command was never expected to
pass.

## Critic Review

### What the Critic Asks

The verifier asks whether the change does what was asked. The critic asks whether it should have
been done this way and what it costs later. Its six lenses come from `factory-critic`:

1. **Assumption propagation.** What the change assumes that nobody stated.
2. **Abstraction bloat.** An interface, factory or option with exactly one caller.
3. **Behaviour change behind a green suite.** A case the tests never covered that now behaves
   differently.
4. **Dead code and orphans.** What an earlier approach left behind.
5. **Maintainability.** Whether a person who was not in the session understands the shape in six
   months.
6. **Blast radius.** What else reads this data, calls this function or depends on this shape.

The critic does not run tests, linters, builds or gates; read-only inspection such as `git diff` and
`git grep` is allowed. It does not comment on formatting, naming or style. It does not manufacture
objections: `no-objection` in one line is a valid result, and `oppose` is reserved for a cost the
critic would still argue after one round of pushback.

### Division of Labour With the Two Reviews

The critic is a third outside pass on work that two reviews already read, so the boundary is stated.

| | `/principal-review` | `/cross-model-review` | Critic |
|---|---|---|---|
| Reads | Design documents, before code | Finished code | Finished code; under Full Auto Mode also the HLD |
| Question | Is the design consistent, grounded in the source and implementable as written | Does the code do what the contract says, and is the evidence honest | Should it have been built this way, and what does it cost later |
| Given | Readiness results | Audit and test results, then the diff | The diff, the spec and the HLD; no results |
| Produces | Findings, each with a proposed edit | Findings, each with a proposed edit | One position and one strongest objection |
| Then | Triage and auto-fix, up to three rounds | Triage and auto-fix, up to three rounds | Shown to Role 1.0 at Gate 5; nothing is fixed automatically. A design `oppose` under Full Auto Mode stops the run |
| Model family | Whatever the chain selects | Whatever the chain selects | Never the HLD author's |

Evidence from Epic 1: its two Principal Review rounds and two Cross-Model Review rounds produced
twelve findings. All twelve are verifiable defects with a concrete edit: a path that bypasses a
requirement, a validator that was not updated, a parser that matches text inside comments. None says
that a simpler design exists, that an abstraction has one caller, or that the result cannot be
maintained without the session. The reviews therefore do not already produce the critic's output.

The subjects do overlap on two lenses. Pinned behaviour (P3) and blast radius (P4) are Principal
Review items, and the Cross-Model Review checks that tests exercise their scenarios. Two rules keep
the critic out of the reviews' work:

- The critic does not report contract conformance, evidence quality or a missing test for a stated
  scenario. Those belong to the reviews, which can fix them.
- When the critic does find a concrete defect, it reports it as the strongest objection. It is still
  only shown to Role 1.0, who can ask for a Fix commit under the existing Gate 5 rule.

Merging the critic into a review round was considered and rejected. In the Principal Review its
output would enter an auto-fix loop that redesigns without Role 1.0. The design pass therefore stays
a separate call whose only effect is to inform or to stop. In round 1 of the Cross-Model Review it would cost no extra call, but the same
model would verify and criticise in one pass after reading green results, and only one outside
viewpoint would remain instead of two. If the recorded positions show no signal after several epics,
merging into round 1 is the cheaper form to fall back to.

### Independence and Provider Selection

The critic runs through `run_external_review.py` as a fourth kind, `critic`.

- **Hard rule.** A provider is eligible only when the family of its resolved model differs from the
  family of every model on the HLD's `Design model` line. With a Claude-written HLD, the `claude` and
  `kiro` entries are never eligible. A provider whose model has no known family is not eligible.
- **Order, by default.** Eligible providers are tried in the reverse of the review priority. Reviews
  draw on the first provider of that order; the critic starts from the last eligible one, so it
  prefers the account the reviews used least.
- **Order, when Role 1.0 sets it.** `dev-config review critic-priority <entry>[,<entry>...]` names
  the accounts the critic may spend, in order. An entry is a provider (`codex`) or an agy profile
  (`agy:<profile>`), which pins that profile through the existing `--profile` mechanism. When the
  list is set, the critic uses these entries only, in this order, for both passes; a provider that is
  not listed is never called by the critic. `dev-config review critic-priority --reset` returns to
  the default order. The list is stored as `review.critic_priority` in the same layered configuration
  as the review priority, with the same `--scope`.
- **The hard rule outranks the list.** A listed entry whose model family equals the design model's is
  skipped at run time with a notice, and `critic-priority` warns when an entry matches the family of
  the current `ai_architect_reviewer` binding.
- **Quota.** The quota thresholds and the `(provider, profile)` exhaustion logic of the existing
  kinds apply unchanged.
- **No eligible provider, or none with quota.** The run records nothing and exits 3. For this kind
  exit 3 is not a halt: the Orchestrator proceeds to Gate 4 and the audit reports `critic-missing`.
  The critic never falls back to the design model's family.
- **Legacy HLD.** When the HLD has no `Design model` line, the family of the current
  `ai_architect_reviewer` binding is used and the record states `design_model_source: binding`.

`run_external_review.py critic-eligibility --epic-dir <dir>` prints the eligible providers without
calling any of them. It is the source of the line in the Gate 2 prompt.

`/d3nexus:dev-config` makes the same facts visible before an epic starts:

- `dev-config models` shows the family of every catalogue entry, and `unknown` with a warning where
  none can be derived.
- `dev-config review` and `dev-config status` print one critic line for the family of the current
  `ai_architect_reviewer` binding, for example `Critic eligible: agy:<profile>, codex (design
  family: anthropic; explicit, global)` or `(derived: reverse of review priority)`, and a warning
  when no provider is eligible or when the first critic entry is also the first usable review
  provider.

The critic gets no persona key, no on/off switch and no pass limit there. It is a kind of external
review, not a persona; the three persona keys are unchanged.

### Timing and Cost

The points below describe the code pass. The design pass is described in
[Design Pass Under Full Auto Mode](#design-pass-under-full-auto-mode).

- **When.** After `/cross-model-review` has converged and before the Gate 4 `gate4-verifier` is
  dispatched. At that point every review round of the epic has already spent its quota, so the
  critic cannot starve a review of the same epic.
- **Required.** When the range from the merge base to HEAD changes at least one production path: a
  path outside `.devtool/` that is not a test path and not documentation. Otherwise the audit
  reports `not required` and no call is made.
- **How often.** Once per code tree. If Fix commits change the code tree after the critic ran, the
  record is stale and the critic runs again before the next Gate 4. A metadata-only commit does not
  make it stale.
- **Cost.** One external call per epic in the normal case, against at most six review rounds today.
  Epic 1 used four review calls, all on one provider; with reverse order its critic would have run
  on a different provider's account.

### Prompt

A new template `critic-review-prompt.md` is rendered with the candidate commit, the base, the epic
directory, the paths of the spec and the HLD, and the code diff. It deliberately omits what the
other prompts supply: the audit output, the test and traceability results, the proof receipt,
`review_results.md`, `principal_review.md` and any implementer summary. A critic that has seen green
gates argues less.

The reply ends with one fenced `json` block:

```json
{
  "candidate_sha": "<the commit reviewed>",
  "position": "no-objection | concerns | oppose",
  "strongest_objection": "<the single best argument against merging, with path:line, or none>",
  "assumptions_introduced": [{"assumption": "<unstated assumption>", "breaks_if_wrong": "<what breaks>"}],
  "maintainability_cost": "<what this makes harder later, or none material>",
  "simpler_alternative": "<one sentence, or none>",
  "would_a_stranger_understand": "yes | no",
  "stranger_missing": "<what is missing, or none>"
}
```

The single `strongest_objection` is kept from Factory on purpose: it forces a ranking.

### Record

A valid reply whose `candidate_sha` is HEAD is written to
`.devtool/epic/<epic_dir>/critic_review.json`: the reply fields plus `code_tree_sha`, `head_sha`,
`provider`, `model`, `family`, `design_model`, `design_model_source` and `recorded_at`. The file is
committed as `[<EPIC_NAME>] Record critic review`. It lives under `.devtool/`, so the commit does
not change the code tree and does not invalidate itself. The run prints:

```text
CRITIC_REVIEW: position=concerns provider=agy family=google code_tree=<sha12>
```

The design pass writes `critic_design.json` in the same directory with the same fields, bound to
`design_sha`, a fingerprint of the HLD and the BDD suite, in place of `code_tree_sha`.

A reply with no parsable block, an unknown position, or a `candidate_sha` other than HEAD is
unparsable: the next eligible provider is tried, as the existing kinds do. The existing
tree-modified detection applies, so a critic that writes to the repository is rejected.

### Orchestration

- **Interactive.** After convergence the Orchestrator runs
  `run_external_review.py run --kind critic --epic-dir <dir> --base <ref> --auto-quota`, commits the
  record when one was written, and dispatches the `gate4-verifier`. It does not read the diff and
  does not act on the critic's content.
- **Autonomous runner.** `lifecycle_runner.py` gains a step that does the same before `run_gate4`
  with profile `epic`, whenever the record is missing or stale.
- **Full Auto Mode.** The code pass behaves as above: no position of the code pass halts the run,
  and it reaches Role 1.0 in the Gate 5 report.

### Design Pass Under Full Auto Mode

In interactive mode Role 1.0 reads the HLD before any task file is written. Under Full Auto Mode
Role 2.1 stamps Gate 2 itself, so the author of the HLD approves the HLD. The design pass puts one
outside viewpoint in front of that stamp.

- **Trigger.** Full Auto Mode is armed for the epic, the HLD and `bdd_scenarios.md` are written and
  pass `check_document.py`, and no task file exists yet. This is the task-breakdown checkpoint,
  which Full Auto Mode does not pause at, and the cheapest point to change direction.
- **Command.** `run_external_review.py run --kind critic --target design --epic-dir <dir>
  --auto-quota`. `--target` defaults to `code`. The design prompt supplies the spec, the HLD and the
  BDD suite, and no readiness output. The lenses, the prohibitions and the reply block are the same;
  `candidate_sha` is the commit that holds the documents.
- **Provider.** The hard rule and the order rules apply. With the default order, the design pass in
  addition never uses the provider the Principal Review would pick first, that is the first provider
  of the review priority above its quota thresholds; if that is the only eligible provider, the pass
  is skipped and recorded as missing, so it cannot take quota from the review that follows it. With
  an explicit `critic-priority`, Role 1.0 has allocated the accounts and the list is followed as
  written.
- **Outcome.**

  | Position | Under Full Auto Mode |
  |---|---|
  | `no-objection` | Continue |
  | `concerns` | One entry in the Full Auto decision ledger with position, provider and strongest objection, marked as continued by rule and not by a Role 2.1 ruling; continue; repeated in the Gate 5 report |
  | `oppose` | Hard halt `DESIGN_CRITIC_OPPOSE`: disarm, checkpoint, record a pending decision, stop for Role 1.0 |
  | No record: no eligible provider, quota, unparsable reply | One ledger entry `design critic missing`; continue; repeated in the Gate 5 report. This is not `REVIEW_PROVIDERS_EXHAUSTED` and does not halt |

- **After an `oppose` halt.** Role 1.0 either has the design revised or overrules. A revised HLD or
  BDD suite changes `design_sha`, so the pass runs again when Full Auto Mode is re-armed. An overrule
  is recorded in `critic_design.json` with Role 1.0's words through the existing `decide` mode; an
  overruled `oppose` does not halt again and is repeated in the Gate 5 report.
- **Not re-run for later edits.** Edits the Principal Review causes after Gate 2 do not trigger the
  pass again. It informs the Gate 2 stamp and nothing else.
- **Interactive mode.** The pass never runs by itself. Role 1.0 or the designer may run the same
  command once the HLD exists. The record is written and shown in the Gate 2 prompt; no position
  halts anything.
- **Flag.** The design record does not feed `HUMAN_READ_REQUIRED`. The code pass reads the final code
  with the HLD in view and drives the flag. Both Gate 5 reports print the design record under the
  critic block when one exists.
- **Cost.** One more external call per epic under Full Auto Mode, and one per re-arm after a revised
  design.

## Human Read Required Flag Extension

`audit_epic.py` gains a `Critic` section and two reason codes. Codes keep a fixed order; the new
ones follow `integrity-report-mode`.

| Audit `Critic` line | Reason code |
|---|---|
| `not required — no production change in <base>..HEAD` | none |
| `position=no-objection provider=<p> family=<f> (current)` | none |
| `position=concerns ...` or `position=oppose ...`, followed by the strongest objection | `critic-concerns` |
| `missing — required: <n> production paths changed` | `critic-missing` |
| `stale — recorded for code tree <sha12>` | `critic-missing` |
| `invalid — <reason>`, including a record whose `family` equals the design model's family | `critic-missing` |
| `not due (pre-review)` | none |

- The section never changes `Result:` or the exit code, in `enforce` and in `report` mode. The critic
  routes attention; it does not gate.
- The audit evaluates the record by default. The flag `--critic-not-due` turns the section into
  `not due (pre-review)`; only the Pre-Review Gate and the fact gathering inside
  `run_external_review.py` pass it. Forgetting the flag there adds noise; it can never hide a
  missing critic at Gate 4.
- `human_read_reasons` takes the critic outcome as a keyword argument with a default, so existing
  callers and their tests are untouched.
- **Gate 5.** Phase 4.1 of `dev-implementation` and both runner reports print, under the
  `HUMAN_READ_REQUIRED:` line, one plain sentence per new code and the critic block: provider and
  family, position, strongest objection, assumptions, simpler alternative, the stranger test. For
  `critic-missing` the sentence is "No critic covers this code tree; read the diff as the critic
  would." Adjustments Role 1.0 asks for land as Fix commits under the existing Gate 5 rule.

## Rollout and Compatibility

The kit updates on every machine at once, so in-flight epics meet the new rules immediately.

- **R9 grandfathers packaged epics.** When `handoff.md` exists and the HLD has no `Change kind`
  line, every R9 check becomes one `NOTE` (`legacy HLD — design-risk sections not required`) and the
  block reads `DESIGN_RISKS: legacy`. An HLD that has not been packaged must pass R9, so a new epic
  cannot skip it. An HLD that carries the line is always checked.
- **The critic applies to every epic at its next Gate 4.** An in-flight epic gets one extra external
  call and uses the binding fallback for its design model. No project switch is added.
- **Full Auto Mode gains a sixth hard-halt code,** `DESIGN_CRITIC_OPPOSE`. An epic that is already
  past its task-breakdown checkpoint when the kit updates gets no design pass.
- **The spec flag applies to new specs only.**
- **The `--design` warning** adds a line to `warnings`; it changes no exit code.
- **Receipts.** `epic_audit.json` may list two new reason codes. Evidence files, the proof receipt
  and the task grammar are unchanged; `oracle` is one more accepted label.
- **Self-application.** This epic's own HLD carries the new Meta Data lines and sections by hand,
  because the kit that checks it predates R9. The HLD's Rollout Strategy states which copy of the
  scripts its Gate 4 runs and whether the critic runs for this epic.

## Components and Files Touched

| Area | File | Change |
|---|---|---|
| Spec sections | `skills/doc_quality_check/resources/scripts/check_document.py` | `--require-spec-sections` |
| Spec sections | `skills/dev-brainstorming/SKILL.md`, `references/spec-risk-sections.md` (new) | Two sections, the flag |
| Design risks | `skills/dev-implementation/resources/scripts/check_epic_readiness.py` | Rule R9, `DESIGN_RISKS` block |
| Design risks | `skills/dev-implementation/resources/scripts/task_contract.py` | Parsers for the Meta Data lines, the LCD section, the oracle section |
| Design risks | `skills/dev-designer/SKILL.md`, `references/task-template-examples.md`, `references/design-risk-sections.md` (new) | HLD structure, Gate 2 quoting |
| Design risks | `skills/principal-review/references/principal-review-prompt.md` and the copy under `dev-implementation/references/`, `principal-review-rules.md` | LCD paragraph, P9, `R1` to `R9` |
| Design risks | `skills/dev-lifecycle/references/handoff-template.md` | One sentence under `Read First` |
| Hint | `skills/dev-implementation/resources/scripts/check_task_contract.py` | Warning for a RED row with no production file |
| Critic | `skills/dev-implementation/resources/scripts/run_external_review.py` | Kind `critic`, `--target`, `critic-eligibility`, family filter, provider order, record |
| Critic | `scripts/persona_config.py`, `scripts/dev_config.py`, `skills/dev-config/SKILL.md` and its references | Catalogue `family`, `models add --family`, `review critic-priority`, critic line in `review` and `status` |
| Critic | `skills/dev-implementation/references/critic-review-prompt.md`, `critic-review.md` (new) | Prompt; lenses, record and codes |
| Critic | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | Critic step, Gate 5 reports |
| Design pass | `skills/full-auto-on/SKILL.md`, `skills/full-auto-on/arbiter-and-queue-protocol.md`, `scripts/full_auto_mode.py` | Halt code `DESIGN_CRITIC_OPPOSE`, ledger entries, trigger |
| Flag | `skills/dev-implementation/resources/scripts/audit_epic.py` | `Critic` section, two codes, `--critic-not-due` |
| Flag | `scripts/resume_context.py` | `gate4-verifier` contract names the Pre-Review flag |
| Prose | `dev-implementation/SKILL.md`, `dev-lifecycle/SKILL.md`, `orchestration-roles.md`, `gate4-semantic-integrity.md`, `principal-review.md`, `cross-model-review/SKILL.md` | Critic step, codes; detail goes to references |
| Release | `scripts/verify.sh`, `CHANGELOG.md` | New suites in `SUITES`; release note |

Four files are at their caps: `dev-lifecycle/SKILL.md` has 2488 of 2500 words,
`dev-implementation/SKILL.md` 4489 of 4500 words, `full-auto-on/SKILL.md` 437 of 450 words, and
`rules/CRITICAL_RULES.md` 8189 of 8192 bytes. Edits to the first two `SKILL.md` files are
word-neutral or shrink them; `full-auto-on/SKILL.md` gains the halt code in at most thirteen words,
with the detail in its protocol reference. `CRITICAL_RULES.md` is not
edited; no cap is raised.

## Error Handling

| Failure | Behaviour |
|---|---|
| `--require-spec-sections` on a file with no `##` headings | The two missing headings are reported; exit 1 |
| HLD not packaged, no `Change kind` line | R9 `FAIL` |
| HLD packaged, no `Change kind` line | R9 `NOTE`, block `DESIGN_RISKS: legacy` |
| `Design model` identifier with no known family | R9 `FAIL` naming the identifier |
| Catalogue entry with no derivable family | Shown as `unknown` with a warning; its provider is never critic-eligible |
| `critic-priority` with an unknown provider, or `<provider>:<profile>` for a provider other than agy | Usage error, nothing stored |
| `critic-priority` names an agy profile that is not in the pool | Stored with a warning; skipped at run time |
| Every entry of an explicit `critic-priority` is skipped or below its thresholds | Exit 3, no record, `critic-missing`; no provider outside the list is tried |
| Dependency graph has a cycle | Reported by `R1` as today; R9 skips the ordering check |
| `find_paired_test` cannot be imported | R9 `WARN` (`unpinned list unavailable`); the block prints `unpinned=?` |
| Critic: no eligible provider, or all below quota thresholds | Exit 3, no record, lifecycle continues, `critic-missing` |
| Critic: reply unparsable, or `candidate_sha` is not HEAD | Next eligible provider; none left is exit 3 |
| Critic modified the working tree | Rejected by the existing tree-modified detection; next provider |
| Design pass: the only eligible provider is the one the Principal Review would pick first | Skipped, ledger entry `design critic missing`, run continues |
| Design pass: `oppose` under Full Auto Mode | Hard halt `DESIGN_CRITIC_OPPOSE` with a pending decision |
| Design pass: `oppose` already overruled by Role 1.0 for the same `design_sha` | No halt; repeated in the Gate 5 report |
| Design pass requested with `--target design` after task files exist | Runs and records; never halts outside the trigger |
| Critic run on a dirty tree | Refused as the existing kinds refuse |
| Record unreadable, schema-invalid, or its family equals the design family | Audit `invalid`, `critic-missing` |
| Record bound to another code tree | Audit `stale`, `critic-missing` |
| Audit cannot classify the range (unknown base) | Usage error, exit 2, as today |

## Testing Strategy

- **Unit tests on disposable git repositories**, in the pattern of the existing suites.
- **Spec flag.** Both headings present; one missing; one empty; a code span in the announcement.
- **R9.** One fixture per row of the R9 table, a passing `feature` epic, a passing `refactor` epic
  with oracle tasks, one with `none — existing suite`, and a packaged legacy HLD that yields the
  `NOTE`. The block is asserted line by line.
- **Hint.** A test-only task with a RED row warns; the same task with `RED: n/a` does not; a task
  with one production file does not. A regression test runs `--design` over the fixtures of the
  pre-existing suites that read `warnings` and asserts the new line is absent.
- **Model family.** Derivation from a model identifier for each family, an explicit `--family`
  override, an identifier with no family, and the critic line in `dev-config review` and `status`.
- **Critic priority.** Set, show and reset in both scopes; an `agy:<profile>` entry; the rejected
  forms; an explicit list is followed in order and nothing outside it is called.
- **Provider selection.** A pure function from the priority list, the design family and the quota
  results to an ordered candidate list: Claude-written HLD, Gemini-written HLD, unknown family, no
  eligible provider, legacy HLD.
- **Critic run.** With a stub provider: valid reply recorded; wrong `candidate_sha`; no block;
  unknown position; tree modified; exit 3 with no record. The rendered prompt is asserted to name
  none of the omitted artefacts.
- **Design pass.** Trigger armed and not armed; each row of the outcome table with a stub provider;
  the provider the Principal Review would pick first is never used; an overruled `oppose` does not
  halt again; a changed HLD makes the record stale; the pass in interactive mode halts nothing.
- **Flag.** One fixture per row of the `Critic` table, plus `--critic-not-due`.
- **Reports.** Phase 4.1 text and both runner reports show the critic block and the LCD titles.
- **Acceptance.** One end-to-end test on a scratch repository: an HLD that fails R9, the corrected
  HLD, the Gate 2 block, a stubbed critic run, the audit flag, the Gate 5 report.
- **Regression.** The suites for `check_epic_readiness`, `check_task_contract`, `audit_epic`,
  `run_external_review`, `lifecycle_runner` and `check_document` stay green.
- New test files are added to `SUITES` in `scripts/verify.sh`; new reference files are linked from a
  skill so section 8 of `verify.sh` passes.

## Execution Constraints for This Epic

Lessons of Epic 1 (observations 2398 to 2403), binding on Stage 2 and Stage 3 of this epic.

- **Base health first.** Before Stage 3, the static capabilities of the `epic` quality profile
  (`format`, `lint`, `type_check`) are run on `main`. A red base is reported to Role 1.0 and fixed on
  `main` before any task starts.
- **Existing tests are append-only.** The existing-test lock runs in `enforce` mode. A test that
  exists on `main` only gains lines unless its task marks the path `(amend)` with a reason. The
  design prefers additive signatures so that no `(amend)` is needed.
- **Changed return shapes and outputs name their test callers.** A task that changes what an existing
  function returns or prints lists every test that calls it. Known today: the tests that read
  `warnings` from `check_task_contract.py` (`tests/test_plq_task_contract_polyglot.py`,
  `tests/test_stack_lifecycle_registry.py`, `tests/test_vint_amend_and_test_lock_integration.py`,
  `tests/test_slqr_receipt_coverage_and_scaffolder.py`) and the callers of `audit_epic.py`
  (`lifecycle_runner.py`, `run_external_review.py`, the `gate4-verifier` contract, `bin/d3nexus`).
  The output of `dev-config models`, `review` and `status` is read by existing tests as well; the new
  column, line and JSON keys are appended, and Stage 2 lists those tests in the task contract.
- **Tier C test files carry `integration` or `e2e` in their name.**
- **New prose goes to `references/`,** given the caps listed above.
- **One full `scripts/verify.sh` run** is part of the Pre-Review Gate.
- **Briefs quote, they do not paraphrase.** A number or status in a brief is the field name and value
  copied from its file.

## Assumptions, Risks and Dependencies

### Least-Confident Decisions

This spec applies its own rule.

1. **The critic's value in this kit is unproven.** No review in the kit's history has produced a
   critic-type objection, which shows the gap exists and does not show that a model fills it. The
   critic reads the HLD to judge the change against its intent and may anchor on the design it is
   supposed to question. If so, positions cluster at `no-objection` and the pass adds cost without
   signal. The record keeps provider, family and position, so the distribution over the first five
   epics decides whether the pass stays separate, merges into a review round, or is removed.
2. **`Change kind` and `Design model` are self-declared.** A refactor labelled `feature` skips the
   oracle rule, and a wrong model identifier defeats the family filter. Only P9, the Gate 2 prompt
   and Role 1.0 catch either. A mechanical detector for "this epic restructures existing code" was
   not designed because no threshold has been measured.
3. **Reverse provider order protects review quota but weakens diversity in one configuration.** When
   the programmer persona runs on a non-Claude family, the last eligible provider can share the
   code author's family. The hard rule covers the design author only.

### Other Risks

- **A critic that opposes too readily defeats Full Auto Mode.** Every design `oppose` stops an
  unattended run. The prompt reserves `oppose` for a cost the critic would still argue after one
  round of pushback, and the ledger makes the rate visible; no threshold is set because none has been
  measured.
- **Exactly three LCDs can produce filler on a small epic** and raise review cost through
  `review_tier: "full"`. Accepted: Role 1.0 ranks quality above token cost.
- **`critic-missing` may become routine on a small external quota.** The flag then asks for a full
  read on most epics. The record and the Gate 2 eligibility line make the cause visible.
- **The prohibition on running tests is prompt-level only.** External CLIs have a shell. The
  tree-modified detection catches writes, not test runs.
- **The pairing heuristic behind the unpinned list is approximate.** It only informs.

### Deferred for Role 1.0

- Tasks below `review_tier: "full"` have one viewpoint between implementation and the end-of-epic
  review.
- Orchestrator briefs have no reviewer (observation 2403).
- `/principal-review` and `/cross-model-review` can select the author's model family
  (observation 2405).

### Dependencies

- Epic 1 (`verification_integrity`) is merged: the test-path classifier, the code-tree fingerprint,
  the audit receipt and the `HUMAN_READ_REQUIRED` line are used as they are.
- Epic 3 adds `load-bearing-path` to the same reason list and does not depend on the critic.
- The critic needs at least one external provider outside the design model's family.

## Shared Contract Warnings

None. This repository has no `shared-contracts/` directory, and the epic changes no route, DTO,
payload or schema shared with another repository.

## Acceptance Criteria

1. `check_document.py --require-spec-sections` fails a spec that lacks `## Non-Goals` or
   `## Shipped Announcement`, or whose announcement holds a code span, and passes this file.
2. `check_epic_readiness.py` fails an unpackaged HLD for each row of the R9 table and prints the
   `DESIGN_RISKS` block, last in its output, when it passes.
3. A `refactor` epic in which a task that edits an existing production file is not blocked by every
   oracle task fails readiness with both task names in the message.
4. A packaged HLD without a `Change kind` line passes readiness with one R9 `NOTE`.
5. The Principal Review prompt rendered for an epic contains the block, the LCD paragraph and P9, in
   both copies of the template.
6. `check_task_contract.py --design` warns on a test-only task with a RED row and on no fixture of a
   pre-existing test.
7. `run_external_review.py critic-eligibility` lists no provider whose model family is on the HLD's
   `Design model` line, and lists the others in reverse priority order when no critic priority is
   set.
8. A critic run writes `critic_review.json` bound to the code tree at HEAD. Its rendered prompt
   names none of: the audit output, the results output, the proof receipt, `review_results.md`,
   `principal_review.md`; and it states that contract conformance and evidence quality are not the
   critic's subject.
9. A critic run with no eligible provider exits 3, writes no record, and the lifecycle reaches
   Gate 4.
10. `audit_epic.py` prints `critic-concerns` for a current `concerns` or `oppose` record,
    `critic-missing` for a missing, stale or invalid record on an epic with a production change, and
    neither for a `no-objection` record, a documentation-only epic or `--critic-not-due`; its
    `Result:` line and exit code are the same in all of these cases.
11. The Gate 5 prompt and both runner reports show the critic block and the three LCD titles under
    the `HUMAN_READ_REQUIRED:` line.
12. No pre-existing test file is modified except by appended lines or under an `(amend)` marker, and
    `dev-lifecycle/SKILL.md`, `dev-implementation/SKILL.md` and `rules/CRITICAL_RULES.md` stay within
    their current caps.
13. Under Full Auto Mode, a design pass that returns `oppose` disarms the mode, records a pending
    decision and stops with `DESIGN_CRITIC_OPPOSE`; `concerns` and a missing record each write one
    ledger entry and the run continues.
14. With the default order the design pass never calls the provider the Principal Review would pick
    first; in every configuration no critic pass calls a provider of the design model's family.
15. With Full Auto Mode not armed, no step of the lifecycle starts a design pass, and a design pass
    run by hand halts nothing.
16. An `oppose` that Role 1.0 overruled for the current `design_sha` does not halt a re-armed run and
    appears in the Gate 5 report.
17. `dev-config models` shows a family for every catalogue entry, and `dev-config review` and
    `dev-config status` print the critic line for the current `ai_architect_reviewer` binding; the
    persona keys are the same three as before.
18. After `dev-config review critic-priority agy:<profile>,codex`, both critic passes try exactly
    those two accounts in that order and no other; after `--reset` the reverse of the review priority
    applies again.
19. `scripts/verify.sh` exits 0 on the epic branch with the new suites registered.
