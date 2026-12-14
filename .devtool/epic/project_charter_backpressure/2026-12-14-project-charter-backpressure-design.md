# Project Charter and Back-Pressure Design

- **Date**: 2026-12-14
- **PIC**: khangatuaon248
- **Status**: Approved at Gate 1 on 2026-12-14 (spec commit `67149bf6`)
- **Epic slug**: `project_charter_backpressure`
- **Sequence**: Epic 3 of 3 adopting Factory practices (Epic 1: verification integrity; Epic 2: design-time risk prompts; both released in 1.45.0 as `76a012c8`)
- **Source**: Factory reference repository (`template/docs/factory/CHARTER.md`, `CONTRACT.md`, `.claude/hooks/block-merge.sh`, `.factory/scripts/doctor.sh`) and the review report of 2026-12-12, both cross-checked against the kit at `76a012c8`

## Table of Contents

- [Background and Problem](#background-and-problem)
- [Shipped Announcement](#shipped-announcement)
- [Goals](#goals)
- [Non-Goals](#non-goals)
- [Scope Cross-Check Against the Factory Source](#scope-cross-check-against-the-factory-source)
- [Decisions Taken at Stage 1](#decisions-taken-at-stage-1)
- [Design Overview](#design-overview)
- [Project Charter](#project-charter)
- [Load-Bearing Paths](#load-bearing-paths)
- [Behaviour-Bearing Documents](#behaviour-bearing-documents)
- [Back-Pressure](#back-pressure)
- [The Kit's Own Charter](#the-kits-own-charter)
- [Critic Measurement for This Epic](#critic-measurement-for-this-epic)
- [Rollout and Compatibility](#rollout-and-compatibility)
- [Components and Files Touched](#components-and-files-touched)
- [Error Handling](#error-handling)
- [Testing Strategy](#testing-strategy)
- [Execution Constraints for This Epic](#execution-constraints-for-this-epic)
- [Assumptions, Risks and Dependencies](#assumptions-risks-and-dependencies)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Acceptance Criteria](#acceptance-criteria)

## Background and Problem

The lifecycle treats every repository the same way. Three gaps follow from that.

1. **No repository-level statement of what is dangerous to change.** The only path list the kit
   knows is the per-epic `Protected paths:` line of the HLD, which names the graders of one epic. A
   repository cannot say once "these paths hurt someone when they are wrong". The designer decides
   `review_tier` task by task with no fixed list to check against, and Gate 5 cannot tell Role 1.0
   that such a path changed.
2. **No limit on work waiting for the human.** The kit stops two epics from editing the same files
   (the Concurrent-Epic Backlog Rule of `dev-designer`). Nothing counts epics that finished Stage 3
   and wait for Gate 5 or for the merge. Full Auto Mode can queue epics, so finished work can pile up
   faster than one person reads it.
3. **Behaviour that lives in Markdown is invisible to two checks of Epic 2.** The critic's
   eligibility test (`critic_review.py`, `production_paths_changed`) and the oracle-ordering rule
   (`design_risks.py`, `_production_files`) both drop every path ending in `.md`, `.mdx`, `.rst`,
   `.txt` or `.adoc`. The critic of Epic 2 objected to this; the objection was verified at Stage 1 of
   this epic. On the diff of Epic 2 itself, 21 of the 59 changed paths outside `.devtool/` were
   classified as documentation, among them every `SKILL.md` and the critic's own prompt. An epic that
   changes only such files gets `not required` from the critic and no oracle ordering.

The gate ledger of this repository gives the size of the second gap. Of 31 epics, 21 have a Gate 4
record. At most 3 waited between Gate 4 and Gate 5 at the same time. The median wait was 1.26 hours
and the longest 4.9 hours. Two epics (`autonomous_lifecycle_runner`, `check_tasks_dashboard`) have a
Gate 4 record and never received a Gate 5 record, although both are finished and their HLDs say
`Done`.

## Shipped Announcement

Each repository can now state, in one small file, how much is at stake and which paths must never
change without a careful human read. Tasks that touch those paths are reviewed in full, and the
sign-off report tells you by name which of them changed. Before new implementation work starts, the
kit counts the epics that are finished and still waiting for you, and it warns you, or stops on the
strictest tier, when that queue is full. Skill and prompt files can be declared as behaviour, so a
change made only in them no longer slips past the critic.

## Goals

- **G1.** A repository declares its tier, its load-bearing paths, its behaviour-bearing documents and
  its awaiting-finish limit in one tracked file, the charter.
- **G2.** A charter that exists and cannot be validated stops the lifecycle. It never falls back to
  defaults.
- **G3.** A task that may edit a load-bearing path is `review_tier: "full"`, enforced at design time.
- **G4.** An epic that changed a load-bearing path raises `HUMAN_READ_REQUIRED` with the reason code
  `load-bearing-path` and the list of changed paths, whatever the critic said.
- **G5.** Before a new Stage 3 opens, the kit reports how many epics await finish against the limit,
  as one machine-readable line. The tier decides whether a full queue warns or stops.
- **G6.** A document path that the charter declares as behaviour-bearing counts as production for the
  critic's eligibility test and for oracle ordering, through one shared classifier.
- **G7.** A repository with no charter behaves as it did in 1.45.0, apart from a statement that the
  charter is absent and the back-pressure check at the default limit.
- **G8.** This epic records what each critic pass cost and whether its strongest objection was new
  and true, so Role 1.0 can judge the critic at Gate 5.

## Non-Goals

- **A `d3nexus doctor` command** (report item 3). Only charter validation is taken, as part of
  `check-readiness`. Placeholder scans, quality-manifest schema checks, worktree, hook and CLI-auth
  checks stay out.
- **The tracer-bullet first slice** (report item 9).
- **Report items 4, 12 and 17**: intake triage, remote claim branches, the post-merge monitor and
  threshold tuning. The charter therefore has no review-date fields.
- **Tier changing any gate that exists today.** Tier touches the two mechanisms this epic adds and
  nothing else. No review round, proof, audit rule or quality profile becomes lighter or heavier.
- **Blocking hooks or permission deny-lists** for the charter, merges or pushes. The charter protects
  itself through the reason code, not through a hook.
- **Merging `load_bearing_paths` with `Protected paths:`.** The per-epic line, its required presence
  and the code `protected-paths-changed` are unchanged.
- **Changing the negative proof.** `unproven-production-change` keeps its own documentation test
  (`audit_epic.py`, `DOC_SUFFIXES`); a behaviour-bearing document does not enter the revert set.
- **Reason codes for a skipped optional gate or for `accepted-with-reservations`.** The report lists
  them under item 16; no approved spec assigns them to this epic.
- **Counting across repositories.** The limit is per repository, from that repository's gate ledger.
- **A dashboard change** in `check-tasks`, and a scaffolder that writes a charter into consumer
  repositories. The epic ships a template and a reference page.
- **A kit feature for critic measurement.** The measurement of this epic is a hand-kept report; the
  critic record gains no field.
- **The open items of Epic 1 and Epic 2**: the three backlog cards of
  `verification_integrity_followups`, `enforce` on Rust repositories, the done gate for
  measurement-only tasks, the 15 deferred review observations of Epic 2, and model-family exclusion
  for `/principal-review` and `/cross-model-review` (observations 2405, 2415).

## Scope Cross-Check Against the Factory Source

The item numbers of the start prompt match the report. The sources differ from the report in these
points, and the design follows the sources.

| Topic | Report | Factory source | Kit today | This spec |
|---|---|---|---|---|
| Queue limit | "≥ 3 epics", warn | "More than 3 items are already awaiting human review", a stop condition, stated in prose only | No count | A new Stage 3 is checked when the count has reached the limit; warn or stop by tier |
| Tier | Should change ceremony | No script reads `TIER` except `doctor.sh`, which validates the value; skills read it as prose | None | Validated value with two fixed effects, both on new mechanisms |
| Silence = Stop | A declared policy | Not a field: the default-deny line of `NEVER_AUTOMATE` and "If the charter is silent, stop and ask" in `CONTRACT.md` | None | A fixed rule of the kit with three clauses, no key |
| Charter self-protection | Mentioned, no item | Edit deny-list and a shell hook | Hooks excluded by Epic 1 | The charter file is implicitly load-bearing |
| Load-bearing effect | `review_tier: "full"` and a Gate 5 flag | Deep gates, human read, never auto-merged, stop when reached unattended | Gate 5 is always human and never auto-merges | The report's two effects, plus one Full Auto refusal on the strictest tier |
| Human-read triggers (item 16) | Five triggers | — | Five integrity codes and two critic codes; none for load-bearing paths | Adds `load-bearing-path` only |
| Critic trigger (item 15) | On load-bearing epics | — | Epic 2: every epic that changes production code | Unchanged; the new code does not depend on the critic |

Confirmed assignments: the spec of Epic 1 (lines 346 and 483) and the spec of Epic 2 (line 757) both
give `load-bearing-path` to Epic 3 and state that it does not depend on the critic.

## Decisions Taken at Stage 1

Decided by Role 1.0 on 2026-12-14:

| # | Question | Decision |
|---|---|---|
| D1 | Report items 3 and 9 | Take only charter validation from item 3, inside `check-readiness`. Item 9 stays out. |
| D2 | The critic objection of Epic 2 | Fix in this epic, narrow: a charter key names behaviour-bearing documents; one classifier serves the critic and oracle ordering; the negative proof is untouched. |
| D3 | `load_bearing_paths` and `Protected paths:` | Two independent concepts and two reason codes. |
| D4 | What tier does | It controls only the two mechanisms this epic adds. |

Proposed by Role 2.1 in this spec and confirmed by Role 1.0 at Gate 1 on 2026-12-14, all five as
written (for P4, both effects are kept):

| # | Question | Proposal | Alternative rejected |
|---|---|---|---|
| P1 | Where the charter lives | `.agents/config/charter.json`, tracked, one source | `.devtool/CHARTER.md`: paths under `.devtool/` are exempt from the scope checks of `audit_epic.py`, so any task could edit the charter unflagged. `project_policy` in `personas.json`: that file is layered with a per-user file and rewritten by `dev-config` commands. |
| P2 | Meaning of Silence = Stop | A fixed rule with three clauses (see [Silence Is Stop](#silence-is-stop)); no charter key | A key with one legal value |
| P3 | Limit semantics | `max_epics_awaiting_finish: 3` means three may wait; the check fires when the count has reached the limit, because the new epic would be one more | Factory's "more than", which lets a fourth epic start |
| P4 | Tier effects | Two, both on `client-production`: a full queue stops instead of warning, and Full Auto may not stamp Gate 2 of an epic that touches a load-bearing path | Tier affecting back-pressure only |
| P5 | The kit's own charter | Tier `oss` and the lists in [The Kit's Own Charter](#the-kits-own-charter) | No charter for the kit, which would leave D2 without effect here |

## Design Overview

```mermaid
flowchart TD
    C["Charter<br>.agents/config/charter.json"] --> V["Charter loader<br>(validate, fail closed)"]
    V --> R["check-readiness<br>charter valid; load-bearing tasks are full"]
    V --> P["Production-path classifier<br>(behaviour-bearing documents)"]
    V --> A["audit_epic.py<br>Load-bearing paths section, reason code"]
    V --> B["Back-pressure check<br>BACK_PRESSURE line"]
    P --> CR["Critic eligibility"]
    P --> OR["Oracle ordering (R9)"]
    L["Gate ledger + landed signal"] --> B
    R --> G2["Gate 2"]
    B --> G2
    B --> S3["Stage 3 entry"]
    A --> G5["Gate 5 report"]
```

One loader reads and validates the charter. Four consumers use it: the readiness check at design
time, the classifier behind the critic and the oracle rule, the audit at Gate 4, and the
back-pressure check before Stage 3. No consumer parses the file itself.

## Project Charter

### File and Schema

The charter is `.agents/config/charter.json` at the repository root.

```json
{
  "schema_version": 1,
  "tier": "oss",
  "load_bearing_paths": ["rules/**", "scripts/verify.sh"],
  "behaviour_doc_paths": ["skills/**/*.md"],
  "max_epics_awaiting_finish": 3
}
```

| Key | Required | Type and values | Default when the key is absent |
|---|---|---|---|
| `schema_version` | yes | integer `1` | — |
| `tier` | yes | `revival`, `greenfield`, `oss` or `client-production` | — |
| `load_bearing_paths` | no | list of globs | empty list |
| `behaviour_doc_paths` | no | list of globs | empty list |
| `max_epics_awaiting_finish` | no | integer, at least `1` | `3` |

- Globs use the dialect of `task_contract.path_matches`, the one `Allowed files` and
  `Protected paths:` already use: `**/`, `**`, `*` and `?`, matched against repository-relative
  paths.
- The four tier names and their meanings are Factory's: `revival` (unlaunched, no users),
  `greenfield` (users do not depend on it yet), `oss` (published, others depend on it),
  `client-production` (someone else's business depends on it).

### Validation

The charter is **invalid** when the file is not valid JSON, is not an object, lacks a required key,
holds a key not listed above, holds a value of the wrong type or outside its range, or holds a glob
that is empty or absolute. Every invalid charter is reported with one message naming the first
problem.

`check-readiness` gains a charter check. It reports `FAIL` for an invalid charter, `WARN` for a glob
that matches no tracked file, and one `NOTE` line stating the tier and the three counts. This is the
part of report item 3 that this epic takes.

### Silence Is Stop

The rule is fixed; the charter has no key for it.

1. **An invalid charter stops.** Every consumer that reads an invalid charter fails closed: readiness
   fails, the back-pressure check reports `stop`, the audit exits with its contract-error code. No
   consumer continues on defaults.
2. **An absent charter is said out loud.** Readiness prints a `NOTE` that the charter is absent, the
   audit's `Load-bearing paths` section holds the single item `charter absent`, and the
   back-pressure line prints `tier=none`. The defaults then apply: no load-bearing paths, no
   behaviour-bearing documents, limit 3, warn only. This is the rollout compromise for the
   repositories that already use the kit; see
   [Rollout and Compatibility](#rollout-and-compatibility).
3. **What the charter does not delegate is not the AI's to decide.** Under Full Auto Mode, Role 2.1
   rules on halts in place of Role 1.0. A full awaiting-finish queue is excluded from that: it stops
   for Role 1.0 on every tier, with or without a charter.

### Tier Effects

| Mechanism | `revival`, `greenfield`, `oss`, or no charter | `client-production` |
|---|---|---|
| Queue at its limit, interactive mode | Warning; Stage 3 may open | Stop; Role 1.0 must release it |
| Queue at its limit, Full Auto Mode | Stop (clause 3) | Stop |
| Gate 2 stamp by Full Auto on an epic that touches a load-bearing path | Allowed | Refused; Role 1.0 stamps Gate 2 |

Tier has no other effect. The `review_tier` rule and the reason code below apply on every tier, as
Factory's load-bearing rule does.

## Load-Bearing Paths

### What Counts

A path is load-bearing when it matches a glob of `load_bearing_paths`, or when it is the charter file
itself. The charter is always load-bearing, in every repository that has one.

### Design Time: Review Tier

A task **may edit** a load-bearing path when an entry of its `Allowed files` names one: an existing
entry that resolves, literally, as a directory or as a glob over the tracked files, to a load-bearing
path, or a `(new)` entry whose literal path is load-bearing.

`check-readiness` fails when such a task is not `review_tier: "full"`, with a message that names the
task and the first matching path. The kit does not rewrite task files; the designer sets the tier and
the gate checks it, the pattern rule R9 already uses for least-confident decisions. The guidance for
`dev-designer` states the rule so that the tier is set while the task is written.

### Gate 4: Reason Code

`audit_epic.py` gains a section `Load-bearing paths`. It lists, as `<short sha> <path>`, every path
changed by a commit of `<base>..HEAD` that is load-bearing under the charter at the merge base **or**
at `HEAD`. Reading both sides means an epic cannot remove a glob and then change the path unseen; the
change to the charter is itself listed.

- A non-empty section adds the reason code `load-bearing-path`. The code is appended after the
  existing codes; their order does not change.
- The section never changes `Result:` or the exit code. It routes attention and does not gate, like
  the critic section.
- The code is computed from the charter and the commits only. It does not read the critic record.
- With no charter on either side the section holds the single item `charter absent` and adds no
  code.
- **Gate 5.** The reports that already print the `HUMAN_READ_REQUIRED:` line print one sentence for
  the new code, "This epic changed load-bearing paths; read these diffs line by line:", followed by
  the paths.

### Full Auto: Gate 2 Stamp

On tier `client-production`, a `--gate 2 --by full-auto` stamp is refused when any task of the epic
may edit a load-bearing path. The refusal names the tasks and tells Role 1.0 to stamp Gate 2. A stamp
`--by developer` is not checked. This is the same enforcement point the design critic outcome uses
(section 7 of the Full Auto arbiter protocol).

## Behaviour-Bearing Documents

One function answers "is this a production path" for the two checks of Epic 2. A path is production
when it lies outside `.devtool/`, is not a test path, and either its suffix is not one of `.md`,
`.mdx`, `.rst`, `.txt`, `.adoc`, or it matches a glob of `behaviour_doc_paths`. A path ending in
`.vi.md` is never production.

- `critic_review.production_paths_changed` and `design_risks._production_files` both call this
  function. Their own suffix tests are removed.
- With an empty `behaviour_doc_paths`, or no charter, the result is identical to 1.45.0.
- Effects when the list is set: an epic that changes only declared documents needs a critic record,
  and its absence at Gate 4 raises `critic-missing`; in a `migration` or `refactor` epic, a task that
  edits a declared document must be blocked by the oracle task, and a declared document with no
  paired test appears in the `unpinned` warnings.
- The classifier is not used by the negative proof. `audit_epic.py` keeps its own suffix test for
  `unproven-production-change`, so a Markdown-only task stays `EXEMPT` there.
- The charter is read at `HEAD` for the critic and from the working tree for readiness, as each check
  reads its other inputs today.
- The HLD of Epic 2 states the suffix rule in its R9 section. Stage 2 records the change as a Spec
  Erratum against that HLD and does not edit the archived file.
- The same key covers residual A-40 of Epic 2: a repository may list a requirements file ending in
  `.txt`.

## Back-Pressure

### What Is Counted

An epic **awaits finish** when the gate ledger of the repository holds a Gate 4 record for it that
has not been revoked, and the epic has not landed. Both cases the prompt names fall under this: Gate
4 passed and Gate 5 not given, and Gate 5 given but the branch not merged. The epic about to open is
never counted.

**The landed signal is an HLD decision**, bound by three conditions that Stage 2 must show with a
real run before Gate 2:

1. On `main` at `76a012c8`, the count is `0`. The two epics with a Gate 4 record and no Gate 5 record
   are not counted.
2. An epic that passed Gate 4 in its worktree is counted until its branch is merged into the base.
3. An epic whose Gate 4 record was revoked is not counted.

Known candidates: the HLD `Status` line on the base branch, which `check_epic_readiness._is_epic_done`
already reads and which says `Done` for both ledger-only epics, and the milestone lines of
`PROJECT_LEDGER.md`.

### The Check

One command prints one line and nothing else on standard output:

```text
BACK_PRESSURE: status=<ok|warn|stop> awaiting=<n> limit=<m> tier=<tier|none> epics=<slug,slug|none>
```

| Condition | `status` | Exit code |
|---|---|---|
| `awaiting` is below `limit` | `ok` | 0 |
| `awaiting` has reached `limit`; tier is not `client-production`; Full Auto is not armed | `warn` | 0 |
| `awaiting` has reached `limit`; tier is `client-production` or Full Auto is armed | `stop` | 2 |
| The charter is invalid, or the ledger cannot be read | `stop` | 2 |

- The line lists every counted epic; the list is never shortened.
- Exit 2 follows the convention of `dev_config.py quota-check`: the caller checkpoints, records a
  pending decision for Role 1.0 and stops.
- **Release.** After a `stop`, Role 1.0 either finishes an epic or tells the kit to proceed. The
  release is recorded with Role 1.0's words and applies to that one Stage 3 entry. A `stop` caused by
  an invalid charter cannot be released; the charter must be fixed.

### Where It Runs

| Point | Who runs it | Effect |
|---|---|---|
| Gate 2 Unified Confirmation | Role 2.1 | The line is shown above the execution-mode menu, so the choice is made knowing the queue |
| A fresh Stage 3 entry in `dev-implementation` | Role 2.2 | Beside the quota check that already runs "before Stage 3"; `warn` is quoted to Role 1.0 and work continues, `stop` stops |
| The lifecycle runner, before it opens Stage 3 of an epic | The runner | Same; under Full Auto a full queue is always `stop` |

Resuming an interrupted Stage 3 does not run the check: that epic is already open. The check does
not run per wave.

## The Kit's Own Charter

The epic adds a charter to this repository, so that the new rules apply to the kit and decision D2
has an effect here. Content, confirmed by Role 1.0 at Gate 1:

| Key | Value | Reason |
|---|---|---|
| `tier` | `oss` | The kit is published as a plugin and other repositories depend on it |
| `load_bearing_paths` | `rules/**`, `.agents/**`, `hooks/**`, `hooks.json`, `plugin.json`, `.claude-plugin/**`, `.codex-plugin/**`, `scripts/verify.sh` | The rules every agent obeys, the kit's own policy and quality configuration, the hook that runs in every session, the manifests an install depends on, and the kit's own gate |
| `behaviour_doc_paths` | `skills/**/*.md`, `rules/**/*.md` | Skill and rule files are the instructions the kit ships |
| `max_epics_awaiting_finish` | `3` | The default; the ledger never showed more than 3 waiting |

Consequences for later kit epics: an epic that edits only skill files needs a critic pass; a
`refactor` or `migration` epic lists the skill files it edits as unpinned unless a test names them.

## Critic Measurement for This Epic

This section binds the run of this epic. It changes nothing in the kit.

- **Two passes.** The critic runs on the design before Gate 2 and on the code before Gate 4. In
  interactive mode the design pass is not automatic (a Non-Goal of Epic 2), so Role 2.1 starts it by
  hand with the documented command.
- **Recorded per pass**, in `critic_measurement.md` in the epic directory:
  - provider, model and model family, copied from the critic record;
  - wall-clock duration, and the provider's quota reading before and after the pass;
  - position and strongest objection, quoted;
  - whether a review round or a task-review observation had already raised the objection, with the
    counts searched (findings of `principal_review.md` for the design pass; findings of
    `review_results.md` and task-review observations for the code pass);
  - Role 2.1's verdict after checking the objection against the source, read-only: true, false or
    debatable, with the file and line that decided it.
- **Gate 5.** The report presents both passes as one table beside the baseline, and asks Role 1.0 for
  a disposition of each objection: accept, fix, or follow-up. The answers are written into the same
  file.
- **Baseline, Epic 2.** One code pass; provider codex; under 2 minutes; position `concerns`; one
  objection that 9 review findings and 103 task-review observations had not raised (one observation
  came close); not verified at the time. This spec verifies it as true.
- **Not-required case.** This epic changes Python scripts, so the code pass is expected to be
  required. Role 2.1 confirms that with the audit's `Critic` line before Gate 4 and tells Role 1.0
  first if the line says `not required`.

## Rollout and Compatibility

- **No charter, no change in results.** Without a charter, readiness passes or fails as before, the
  critic and the oracle rule classify paths as before and print nothing new, and the audit adds no
  code. New output is limited to the readiness `NOTE`, the audit section and the `BACK_PRESSURE:`
  line.
- **Back-pressure applies everywhere at once**, with limit 3 and `warn`. Under Full Auto a full queue
  stops in every repository. This is the one behaviour a consumer repository gets without opting in;
  it is announced in the changelog and the release notes.
- **Audit output grows by one section.** `Load-bearing paths` is added after the existing sections.
  Callers that read the three machine lines (`Result:`, `HUMAN_READ_REQUIRED:`, `EPIC_AUDIT:`) are
  unaffected; Stage 2 lists every test that reads the section list or the reason order.
- **Adoption** is copying the template to `.agents/config/charter.json` and filling it in. A
  reference page explains each key, the tiers and the Silence Is Stop rule.
- **The epic that introduces a charter** flags itself: the charter file is load-bearing, so this
  epic's Gate 5 report carries `load-bearing-path`. That is intended.

## Components and Files Touched

Indicative; Stage 2 fixes the list.

| Component | Change |
|---|---|
| Charter loader (new module beside the lifecycle scripts) | Read, validate, defaults, glob matching, the production-path classifier |
| `check_epic_readiness.py` | Charter check; load-bearing `review_tier` rule |
| `critic_review.py`, `design_risks.py` | Call the shared classifier |
| `audit_epic.py` | `Load-bearing paths` section and reason code |
| Back-pressure check (new command, exposed through `bin/d3nexus`) | Count, landed signal, the `BACK_PRESSURE:` line, release |
| `lifecycle_runner.py` | Run the check before Stage 3; print the sentence for the new code |
| Full Auto Gate 2 stamp | Refusal on `client-production` |
| `.agents/config/charter.json`, charter template | The kit's charter; the template for consumers |
| References of `dev-lifecycle`, `dev-designer`, `dev-implementation`, `full-auto-on` | Charter reference page; the rule for designers; the Stage 3 entry step; the Gate 5 sentence |
| `CHANGELOG.md`, `RELEASE_NOTES.md` | Entries |

`rules/CRITICAL_RULES.md` is not changed (see
[Execution Constraints](#execution-constraints-for-this-epic)).

## Error Handling

| Situation | Behaviour |
|---|---|
| Charter absent | Reported as absent by readiness, the audit section and `tier=none`; defaults |
| Charter invalid | Readiness `FAIL`; back-pressure `stop`, exit 2, not releasable; audit exits with its contract-error code and names the problem |
| Charter invalid at the merge base and valid at `HEAD` | The audit uses `HEAD` and lists the charter change; an epic may repair a broken charter |
| Charter valid at the merge base and invalid at `HEAD` | Invalid; the audit stops |
| A glob matches no tracked file | Readiness `WARN`; other consumers ignore the glob |
| Gate ledger absent | Count is 0; `ok` |
| Gate ledger unreadable or malformed | `stop`, exit 2 |
| An epic in the ledger has no epic directory | Decided with the landed signal at Stage 2; the count must stay deterministic and the epic is named in the line if counted |
| Back-pressure check run outside a git repository | Error on standard error, exit 2 |

## Testing Strategy

- **Unit tests** beside each script: the loader (every invalid form, defaults, absent file), the
  classifier (suffix, declared document, `.vi.md`, test path, `.devtool/`), the readiness rule
  (existing entry, glob entry, directory entry, `(new)` entry, the charter file), the audit section
  (merge base and `HEAD` union, no charter, order of codes), the back-pressure table row by row.
  Inputs that differ only in value use `pytest.mark.parametrize`.
- **Integration tests (Tier C)** in files whose names contain `integration`, each on a temporary git
  repository: an epic that touches a load-bearing path end to end from readiness to the audit line; a
  Markdown-only change that is `not required` without the charter key and required with it; the
  count over a ledger with landed, waiting, revoked and ledger-only epics; the Full Auto stamp
  refusal.
- **Regression.** With no charter, the audit, the critic eligibility test and R9 produce the output
  of 1.45.0 on the existing fixtures. Existing tests are not edited.
- **Real-repository premise runs before Gate 2** (observation 2412): the count on `main` is 0; the
  classifier applied to the diff of Epic 2 with the kit's charter moves the 21 skill and rule
  documents to production and leaves `CHANGELOG.md` as documentation.
- **BDD** scenarios carry the prefix `PCB-` across the five dimensions of `dev-designer`.
- No test pins the heading `## Unreleased` of the changelog.

## Execution Constraints for This Epic

Lessons of Epic 1 and Epic 2 (observations 2398 to 2416), binding on Stage 2 and Stage 3.

- **Base health first.** Before Stage 3, `main` is checked on the `epic` quality profile. A red base
  is reported to Role 1.0 and fixed on `main` first. The two uncommitted files on `main` are Role
  1.0's to resolve before Stage 3.
- **Existing tests are append-only.** The lock runs in `enforce` mode. A task that must change an
  existing line stops and asks Role 1.0 for `(amend)`.
- **`rules/CRITICAL_RULES.md` stays identical to `main`.** An existing test
  (`tests/test_dtrp_docs_contract_integration.py`, DTRP-AR-07) compares it with `main`.
- **Skill files are at their word caps** (measured: `dev-lifecycle` 2491, `dev-designer` 2489,
  `dev-implementation` 4484 against a cap of 4500). New prose goes to `references/`; no cap is
  raised. The Stage 3 entry step goes into the reference that Phase 1 already makes mandatory.
- **HLD passes R9**: a Change kind line, a Design model line, exactly three least-confident
  decisions, and `review_tier: "full"` on the tasks that carry them.
- **Premises are run, clauses are traced.** Before Gate 2, every premise about `main` that a
  Verification row relies on is executed (2412), and every clause of this spec is mapped to a task
  contract (2413).
- **Changed outputs name their test callers.** A task that changes what an existing function returns
  or prints lists the tests that call it; pinned values are grepped before the task-breakdown
  checkpoint (2408). Known today: callers of `audit_epic.py` (`lifecycle_runner.py`,
  `run_external_review.py`, the `gate4-verifier` contract, `bin/d3nexus`) and the tests that read its
  section list and reason order.
- **Tier C test files carry `integration` or `e2e` in their name.**
- **Non-blocking task-review observations** are collected and handled once, before the Pre-Review
  Gate, by a plan of Role 2.1 (2414).
- **Review independence is reported.** After each review round the report names the provider and
  model that ran, the providers skipped and why. A reviewer of the same model family as the designer
  or the fixer stops the run for Role 1.0 (2415). Known fallback: agy, profile `khangatuaon248`,
  model neon, effort xhigh.
- **Full verification.** The Pre-Review Gate and Gate 4 run `bash scripts/verify.sh --quiet --full`,
  after a look at host load and never while another session runs browser tests (2416).
- **Gate 2** asks Role 1.0 for the reviewer order and the execution mode. Full Auto is armed only by
  Role 1.0's command. Stage 3 does not open before Role 1.0 is asked, given the quota.

## Assumptions, Risks and Dependencies

### Least-Confident Decisions

Candidates for the three the HLD must carry.

1. **The landed signal.** The HLD `Status` line is edited by hand in places and differs between a
   worktree and the base. If the signal is wrong, the count is wrong in the direction of either
   permanent warnings or none. Mitigation: the three conditions of
   [What Is Counted](#what-is-counted), shown by a real run.
2. **Declared documents in oracle ordering.** In a `refactor` epic of the kit, every edited skill
   file will be listed as unpinned. If that is noise, designers learn to ignore the list.
3. **Absent charter means defaults.** It keeps existing repositories running, and it means the rule
   "silence stops" has an exception exactly where a repository said nothing at all.

### Other Risks

- **A broad `load_bearing_paths` list makes every task `full`** and the reason code permanent, which
  removes its signal. The reference page says so; the kit's own list is kept short.
- **The Gate 2 stamp refusal touches Full Auto code** that Epic 2 changed last. It is isolated to the
  one enforcement point. Role 1.0 kept it at Gate 1 (proposal P4).
- **Tests that pin the audit's section list** may need a new line appended; none may be edited.

### Deferred for Role 1.0

- Whether an absent charter should stop on `client-production`-like repositories once adoption is
  complete.
- Whether the critic record should gain duration and disposition fields, after this epic's
  measurement shows whether the numbers are useful.

### Dependencies

- Epic 1 and Epic 2 as released in 1.45.0: the `HUMAN_READ_REQUIRED` line, the audit receipt, the
  critic record and rule R9.
- No dependency on another open epic.

## Shared Contract Warnings

This repository has no `shared-contracts/` directory, physical or symlinked. No contract check
applies and there are no warnings to decide.

## Acceptance Criteria

1. With the kit's charter in place, `check-readiness` on this epic reports the charter as valid and
   prints its tier and counts.
2. For each invalid form listed in [Validation](#validation), readiness fails, the back-pressure
   check prints `status=stop` and exits 2, and the audit exits with its contract-error code.
3. With no charter, readiness, the critic eligibility test, R9 and the audit give the results of
   1.45.0 on the existing fixtures; readiness and the audit state that the charter is absent, and
   the critic and R9 print nothing new.
4. A task whose `Allowed files` names a load-bearing path and whose `review_tier` is not `full` fails
   readiness with a message naming the task and the path; the same task with `full` passes.
5. An epic with a commit that changes a load-bearing path prints that path under
   `Load-bearing paths` and `load-bearing-path` in `HUMAN_READ_REQUIRED:`, with `Result:` and the
   exit code unchanged, and with no critic record present.
6. An epic that removes a glob from the charter and changes a path the glob matched still gets the
   code, and the charter change is listed.
7. The reason codes that exist in 1.45.0 keep their order; the new code comes last.
8. A change to one declared behaviour-bearing document makes the critic required; the same change
   with an empty `behaviour_doc_paths` is `not required`.
9. The negative proof treats a Markdown-only task as it does in 1.45.0.
10. On `main` at `76a012c8` the back-pressure check prints `awaiting=0`.
11. The check gives the status and exit code of each row of the table in [The Check](#the-check),
    including `stop` under Full Auto on a tier other than `client-production`.
12. On tier `client-production`, a Gate 2 stamp by Full Auto on an epic that touches a load-bearing
    path is refused; the same stamp by the developer is accepted.
13. The Gate 5 report of this epic carries `load-bearing-path` for the new charter file, and
    `critic_measurement.md` holds both passes, the baseline and Role 1.0's dispositions.
14. `bash scripts/verify.sh --quiet --full` passes, and no existing test file has a removed or
    changed line without an `(amend)` granted by Role 1.0.
