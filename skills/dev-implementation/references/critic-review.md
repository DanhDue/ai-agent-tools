# Critic Review

Read when: you run, read or skip the critic pass, commit its record, stamp Gate 2 under Full Auto Mode after a design pass, or write the Gate 5 critic block. Run every command below as `python3 "$SKILL_DIR"/resources/scripts/<script>` from the epic worktree; before Gate 3 creates it, run the design pass, `critic-eligibility` for the Gate 2 prompt and `critic-decision` from the checkout that holds the epic documents.

## Table of Contents

- [What the Critic Is and Is Not](#what-the-critic-is-and-is-not)
- [Who May Be the Critic](#who-may-be-the-critic)
- [Commands and Exit Codes](#commands-and-exit-codes)
- [Records](#records)
- [Current, Stale and Invalid](#current-stale-and-invalid)
- [Who Runs It and Who Commits](#who-runs-it-and-who-commits)
- [Design Pass Under Full Auto Mode](#design-pass-under-full-auto-mode)
- [Gate 5 Block](#gate-5-block)

## What the Critic Is and Is Not

One reviewer from another model family argues against a finished change and returns one position per code tree: `no-objection`, `concerns` or `oppose`. It asks whether the change should have been built this way; Cross-Model Review asks whether the work matches its contract.

- It is the external review kind `critic` (`--kind critic`), not a round. It writes no row of `review_results.md`, has no triage and no fix loop, and a finding is never fixed because of it.
- It never fails Gate 4. Its two reason codes, `critic-concerns` and `critic-missing`, set `HUMAN_READ_REQUIRED: yes` for Role 1.0 and change neither `Result:` nor the exit code of the audit ([codes](gate4-semantic-integrity.md#audit-and-the-human-read-flag)).
- A code pass is due only when a production path changed between the merge base and `HEAD`: a path outside `.devtool/` that is neither a test path nor documentation. Otherwise the run prints `CRITIC_REVIEW: not required`.

## Who May Be the Critic

A provider is eligible only when the family of its resolved review model differs from the design family: the family of the HLD's `Design model` line, else of the `ai_architect_reviewer` binding. A provider in the design family, or with no family, is dropped and the run prints a notice that names it.

- **Order**: derived (the reverse of `review.provider_priority`) unless `review.critic_priority` lists entries, which are then the only accounts the critic may spend. The family rule outranks the list. Settings and families: [critic-settings.md](../../dev-config/references/critic-settings.md).
- **Design target**: with a derived order it also leaves out the provider the Principal Review would pick first, which reads quota.
- **`critic-eligibility`** calls no provider and prints one line, the notices going to stderr:

  ```text
  CRITIC_ELIGIBLE: <entry>[,<entry>...]|none design_family=<family>[,<family>...]|none order=derived|explicit
  ```

  An entry is `<provider>` or `agy:<profile>`. `design_family=none` means no family is known, so no provider is eligible.

## Commands and Exit Codes

- `run_external_review.py run --kind critic --epic-dir <epic_dir> --base <base_ref> --auto-quota` runs the code pass.
- `run_external_review.py run --kind critic --target design --epic-dir <epic_dir> --base <base_ref> --auto-quota` runs the design pass on the HLD and the BDD suite.
- `run_external_review.py critic-eligibility --epic-dir <epic_dir>` prints the eligibility line (`--target design` for the design walk).
- `run_external_review.py critic-decision --epic-dir <epic_dir> --decision "<words>"` writes Role 1.0's overrule of a design `oppose`.
- `run_external_review.py critic-report --epic-dir <epic_dir> --base <base_ref>` prints the Gate 5 block.

`--force` calls a provider although a current record exists; `--cli <provider>` (with `--profile <name>` for `agy`) restricts the walk to one entry; `--model` is refused. A pass records its position as `CRITIC_REVIEW: position=<position> provider=<provider> family=<family> code_tree=<sha12>` (`design=<sha12>` for the design target).

Exit codes of `run --kind critic`:

- `0`: a record exists: new, reused (no provider call) or not required.
- `2`: a usage error, a dirty or modified working tree (including a reviewer that edited a file), or a git or configuration failure. No record is written and no Full Auto consequence applies.
- `3`: no record: no eligible provider or every candidate spent (`CRITIC_REVIEW: missing — <reason>`). A reviewer that times out, exits non-zero, or whose last `json` block fails the reply schema passes the pass to the next candidate.
- `4`: a design `oppose` with no overrule under armed Full Auto Mode (`DESIGN_CRITIC_OPPOSE: provider=<provider> family=<family> design=<sha12>`).

`critic-decision` exits `0` with the overrule written and `2` with nothing written (no design record, a position other than `oppose`, or blank words). `critic-eligibility` and `critic-report` exit `0`, or `2` for a missing epic directory or a git or configuration failure.

## Records

Each pass writes one file under `.devtool/epic/<epic_dir>/`: `critic_review.json` (code) or `critic_design.json` (design). Fields:

- The reply: `candidate_sha` (must be `HEAD`), `position`, `strongest_objection`, `assumptions_introduced` (a list of `assumption` and `breaks_if_wrong`), `maintainability_cost`, `simpler_alternative`, `would_a_stranger_understand` and `stranger_missing`.
- The run: `schema_version` (`1`), `target`, `head_sha`, `provider`, `profile`, `model`, `family`, `design_model`, `design_family`, `design_model_source` (`hld` or `binding`) and `recorded_at`.
- The binding: `code_tree_sha` for a code record, `design_sha` for a design record.
- `overrule` (`words`, `design_sha`, `recorded_at`) on a design record that Role 1.0 overruled.

## Current, Stale and Invalid

A code record is current when `code_tree_sha` equals the fingerprint of the tree at `HEAD` outside `.devtool/`, so committing the record, a review row or any other `.devtool/` change keeps it current. A design record is current when `design_sha` equals the fingerprint of the HLD without its `## Kanban Tasks Breakdown` section followed by the BDD suite, so writing the task files keeps it current, and editing the HLD outside that section or the BDD suite does not.

- **Stale**: the bound fingerprint differs. **Invalid**: unreadable, rejected by the schema, or (a code record only) `family` is a design family. Both count as no record: the audit prints `stale` or `invalid` and the code `critic-missing`.
- **Missing**: a production path changed and no record exists (`critic-missing`); when git cannot be read the audit prints `missing — the critic state could not be read: <error>`.
- **Reuse**: a run that finds a current record prints its line and exits `0` without a provider call.

## Who Runs It and Who Commits

No command commits, and only `run --kind critic` refuses a dirty tree, so the caller commits the subject before a run and the record or overrule after it. `critic-decision` writes on any tree; `critic-eligibility` and `critic-report` only read.

- **Code pass**: after Cross-Model Review converges and before the `gate4-verifier`, the Orchestrator (Role 2.2) runs the code pass and commits `critic_review.json` as `[<EPIC_NAME>] Record critic review`. The commit leaves the record current. The Orchestrator runs the pass again after any fix commit that precedes another Gate 4 run, because the fix changes the code tree.
- **Pre-Review Gate**: the code is still changing, so its audit runs with `--critic-not-due` and reports `not due (pre-review)`.
- **Runner**: `lifecycle_runner.py` runs the same step before the fast-path rebind and at the start of each Gate 4 attempt. It starts no provider when the record is current or not required, stops on exit code `2` with a `blocker` pending decision, and continues on exit codes `0` and `3`; on exit `3` Gate 4 reports `critic-missing`.
- **Design pass**: Role 2.1 commits the spec, the HLD and the BDD suite first, runs the pass and commits `critic_design.json` afterwards ([sequence](../../dev-designer/references/design-risk-sections.md#design-pass-under-full-auto-mode)).

## Design Pass Under Full Auto Mode

The pass runs only when Full Auto Mode is armed for the epic, before the task files exist. In interactive mode nothing runs by itself; the Gate 2 prompt quotes the `CRITIC_ELIGIBLE:` line and any design record. Outcomes ([protocol](../../full-auto-on/arbiter-and-queue-protocol.md#7-design-critic-outcome-and-the-gate-2-stamp)):

- `no-objection`: continue.
- `concerns`: one ledger entry `DESIGN_CRITIC_CONCERNS`; continue.
- No record (exit `3`): one ledger entry `DESIGN_CRITIC_MISSING`; continue.
- `oppose` with no overrule: hard halt `DESIGN_CRITIC_OPPOSE`. Full Auto Mode is disarmed and a `blocker` pending decision is recorded.

Role 1.0 resolves an `oppose` by revising the design, which needs a new pass, or by `critic-decision`. Commit `critic_design.json` after the overrule. Because the halt disarmed Full Auto Mode, arm it again with `d3nexus:full-auto-on` before `--gate 2 --by full-auto` can stamp Gate 2. That stamp is refused without an outcome for the current design (a `no-objection` or `concerns` record, an `oppose` record with Role 1.0's overrule, or a `DESIGN_CRITIC_MISSING` entry). A stamp `--by developer` needs none.

## Gate 5 Block

`critic-report` prints Markdown lines that nest under any heading, and Phase 4.1 puts them directly under the `HUMAN_READ_REQUIRED:` line:

- **`Critic`**: the code pass line (`not required`, `missing`, `invalid`, `stale` or `position=<position> provider=<provider> family=<family> (current)`); for `concerns` and `oppose` also the strongest objection, the assumptions with what breaks if each is wrong, the simpler alternative and the stranger test. A design pass line follows when a design record exists, with Role 1.0's overrule words. One plain sentence follows per critic reason code. When the runner cannot render the block (git or the HLD cannot be read), its reports print `Code pass: unavailable` and the `critic-missing` sentence; `critic-report` itself exits `2`.
- **`Least-Confident Decisions`**: the title of each `LCD-<n>`, or `not declared (legacy HLD)`.

Gate 5 quotes the `HUMAN_READ_REQUIRED:` line of the Gate 4 audit, which runs without `--critic-not-due`, and never the line of a run with that flag. The runner's final report takes the critic code of that line from the record at `HEAD`.
