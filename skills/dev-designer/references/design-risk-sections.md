# Design-Risk Sections

Read when: you write or revise an HLD and need the grammar of its design-risk lines and sections, or you stamp Gate 2 and need the quoting rules and the Full Auto design pass sequence.

## Meta Data Lines

| Line | Value |
|------|-------|
| `- **Change kind**: <value>` | `feature`, `migration` or `refactor`. `migration` moves existing behaviour to another stack, library, schema or storage; `refactor` restructures existing production code and promises unchanged behaviour; everything else is `feature`. A mixed epic takes the riskier value: `migration`, then `refactor`, then `feature` |
| `- **Design model**: <id>[, <id>...]` | The model or models that wrote the HLD, each a catalogue alias or a model identifier that maps to a model family ([families](../../dev-config/references/critic-settings.md#model-families)) |

Backticks around a value are ignored and the kind is compared in lower case.

## Least-Confident Decisions

`## Least-Confident Decisions` holds exactly three entries, `LCD-1` to `LCD-3`, never fewer and never more:

```markdown
### LCD-<n>: <title>

- **Assumption**: <what was assumed and not verified>
- **If wrong**: <what breaks, and where it shows first>
- **Tasks**: `task_<nn>_<name>.md`, `task_<nn>_<name>.md`
```

A bullet's value runs to the next bullet or heading. `Tasks` is a list of task file names in code spans, or `none — <reason>` (an em dash or a hyphen; the reason is required).

## Behaviour Oracle

A `migration` or `refactor` HLD also holds `## Behaviour Oracle`:

```markdown
- **Oracle**: <the artefact that proves old and new behaviour are the same>
- **Oracle tasks**: `task_<nn>_<name>.md`, `task_<nn>_<name>.md`
- **Pinned by**: `<existing test path>`, `<existing test path>`
```

`Oracle tasks` may read `none — existing suite` when every `Pinned by` path is a tracked file or directory of the tree readiness runs in.

## Rules for a Named Task

- Every task named by an LCD `Tasks` line exists as a mirror in the epic directory, has `review_tier: "full"` and contains the token `LCD-<n>` in its text, so the reviewer reads the doubt in the task it reviews.
- Every task named by `Oracle tasks` exists and carries the label `oracle`.
- Every other task whose `Allowed files` hold an existing production file is blocked, directly or transitively, by every oracle task.

## Complete Example

```markdown
## Meta Data

- **Epic name**: demo
- **Change kind**: refactor
- **Design model**: claude-opus-5-5

## Least-Confident Decisions

### LCD-1: Cache key shape

- **Assumption**: Every caller builds the cache key from the same two fields.
- **If wrong**: Stale entries are served and the golden outputs differ.
- **Tasks**: `task_02_cache_keys.md`

### LCD-2: Retry budget

- **Assumption**: Three retries cover the slowest backend.
- **If wrong**: Requests fail under load and the retry task needs a second pass.
- **Tasks**: `task_03_retry.md`

### LCD-3: Log format

- **Assumption**: No consumer parses the log line.
- **If wrong**: A downstream parser breaks silently.
- **Tasks**: none — documentation only

## Behaviour Oracle

- **Oracle**: Characterization tests pin the output of the cache module.
- **Oracle tasks**: `task_01_pin_cache.md`
- **Pinned by**: `tests/test_cache.py`
```

## R9 Messages

Readiness rule `R9` prints one line per finding as `R9 <FAIL|WARN|NOTE> <message>`. `<...>` stands for the value found.

| Message | Meaning |
|---------|---------|
| `Meta Data line "- **Change kind**:" is missing` | An unpackaged HLD has no kind line; a packaged one gets the `NOTE` `legacy HLD — design-risk sections not required` instead |
| `Change kind '<value>' is not one of feature, migration, refactor` | The kind is misspelt |
| `Meta Data line "- **Design model**:" is missing` | No identifier |
| `Design model '<id>' maps to no model family` | Fix the identifier or add it to the catalogue |
| `Least-Confident Decisions must hold exactly LCD-1, LCD-2, LCD-3 (found: <list or none>)` | Wrong number of entries |
| `LCD-<n>: field '<field>' is empty` | An `Assumption`, `If wrong` or `Tasks` value is empty |
| `LCD-<n>: task <stem> does not exist` | No mirror in the epic directory |
| `LCD-<n>: task <stem> is not review_tier "full"` | Set the tier |
| `LCD-<n>: task <stem> does not mention LCD-<n>` | Add the token to the task |
| `Behaviour Oracle section is missing for a <kind> epic` | Add the section |
| `Behaviour Oracle: field '<field>' is empty` | An oracle bullet has no value |
| `Behaviour Oracle: task <stem> does not exist` and `... lacks the label 'oracle'` | Fix the oracle task |
| `Behaviour Oracle: pinned path <path> does not exist` | `Oracle tasks` is `none` and a pinned path is not tracked |
| `<task> edits existing production code and is not blocked by oracle task <oracle>` | Add the blocker |
| `unpinned: <path>` (`WARN`) | An existing production file has no paired test; informs Role 1.0 |
| `unpinned list unavailable` (`WARN`) | The pairing helper could not be loaded |

When no finding is `FAIL`, readiness prints the `DESIGN_RISKS` block (a `DESIGN_RISKS:` line and one `LCD-<n>:` line per entry) before its `Result:` line. A packaged HLD with no `Change kind` line prints only the `NOTE` above and the single line `DESIGN_RISKS: legacy`.

## Gate 2 Quoting Rules

1. Quote the `DESIGN_RISKS` block of the readiness output verbatim in the Gate 2 prompt, above the provider priority. Never paraphrase it and never recompute a number or a title.
2. Below it quote the `CRITIC_ELIGIBLE:` line as printed by `run_external_review.py critic-eligibility --epic-dir <epic_dir>`, or one warning sentence when it names no eligible provider. When a design critic record exists, current or not, its `CRITIC_REVIEW:` line, its `candidate_sha` and its strongest objection follow.
3. Run `d3nexus back-pressure --epic <epic_slug>` and quote its `BACK_PRESSURE:` line verbatim above the execution-mode menu. When it reports `status=stop`, state that Stage 3 cannot open until Role 1.0 finishes an awaiting epic or releases the stop ([project-charter.md](../../dev-lifecycle/references/project-charter.md#the-queue-check)).

## Code Spans Stay Code Spans

Write the `Tasks` and `Oracle tasks` values as code spans. These lines sit outside `## Kanban Tasks Breakdown`, so they are part of the design fingerprint, the hash of the HLD text without that section and of the BDD suite. When Step 2 upgrades the Kanban code spans to links, leave these lines as code spans: turning them into links after the task files exist changes the fingerprint and voids the design pass.

## Design Pass Under Full Auto Mode

Trigger: Full Auto Mode is armed for the epic, the HLD and `bdd_scenarios.md` pass `check_document.py`, and no task file exists yet. In interactive mode the pass never runs by itself.

1. Commit the spec, the HLD and the BDD suite of the checkpoint, staging only `.devtool/epic/<epic_dir>/`, because the pass refuses a dirty tree.
2. Run the critic's design pass: `run_external_review.py run --kind critic --target design --epic-dir <epic_dir> --base <base_ref> --auto-quota`.
3. Commit `critic_design.json` when the pass wrote it.
4. Repeat the pass when the HLD outside its `## Kanban Tasks Breakdown` section or the BDD suite changes before the first Gate 2 stamp, which is otherwise refused.

| Position | Under Full Auto Mode |
|----------|----------------------|
| `no-objection` | Continue |
| `concerns` | One ledger entry `DESIGN_CRITIC_CONCERNS`; continue; repeated in the Gate 5 report |
| `oppose` | Hard halt `DESIGN_CRITIC_OPPOSE`: stop for Role 1.0, who revises the design or overrules |
| No record (no eligible provider, quota, unparsable reply) | One ledger entry `DESIGN_CRITIC_MISSING`; continue |
