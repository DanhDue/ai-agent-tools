# Merged Red-Team Review and Legacy Critic Fallback

Read when: you interpret cross-family Red-Team review stances in `principal_review.md` or `review_results.md`, read Gate 4 `### Red-Team Review` audit flags, evaluate archived pre-ADR-0002 epics carrying `critic_review.json` / `critic_design.json`, or render the Gate 5 report block.

## Table of Contents

- [ADR 0002 Consolidation and Retired Critic Commands](#adr-0002-consolidation-and-retired-critic-commands)
- [Cross-Family Routing and Load-Bearing Guard](#cross-family-routing-and-load-bearing-guard)
- [Commands and Exit Codes](#commands-and-exit-codes)
- [Single SHA-Bound Record and Historical Fallback](#single-sha-bound-record-and-historical-fallback)
- [Full Auto Anti-False-Oppose Guard](#full-auto-anti-false-oppose-guard)
- [Gate 5 Block](#gate-5-block)

## ADR 0002 Consolidation and Retired Critic Commands

Under `ADR 0002` (`docs/adr/0002-fold-critic-into-cross-family-reviews.md`), standalone critic passes (`--kind critic` writing `critic_design.json` or `critic_review.json`, plus `critic-eligibility` and `critic-decision`) are retired from the active lifecycle. Invoking any of those three retired modes exits `2` with an `ADR 0002` migration notice, invokes zero providers, and leaves the working tree untouched.

Their adversarial capabilities now run directly inside **Principal Review** (`principal_review.md`) and **Cross-Model Review** (`review_results.md`) over a 2-round funnel:

- **Phase A — Red-Team / Adversarial Critique** runs before **Phase B — Contract, Dynamic Probing & Traceability Audit**, recording `Position: approve | concerns | oppose`, `Strongest-Objection`, and `### Red-Team Top-3 Risks` inside every completed round.
- **Round 2 Shared-State Symmetry Rule** (`Rule 4` in `delta_round_context()`) inspects sibling readers, writers, locks, and callers of shared state modified by Round 1 fixes, replacing the former standalone post-convergence Code Critic pass.
- **Zero post-convergence JSON commits**: `principal_review.md` and `review_results.md` are the single SHA-bound review records per gate, eliminating Gate 4 receipt SHA invalidation.

## Cross-Family Routing and Load-Bearing Guard

Under `--auto-quota`, `run_external_review.py` partitions `review.provider_priority` in forward priority order by model family ([critic-settings.md](../../dev-config/references/critic-settings.md)):

- **Cross-family first**: Stage 2 excludes `design_families` (from the HLD's `- **Design model**:` line, or `ai_architect_reviewer` binding); Stage 3/4 also excludes the `programmer` model family whenever at least one non-`ollama` provider in `review.provider_priority` maps to a distinct known family outside both. Models with unknown family are never classified as cross-family.
- **Load-bearing guard (`--strict-cross-family`)**: When an epic touches any `.agents/config/charter.json` `load_bearing_paths` (detected via Stage 2 `R10` task `Allowed files` or Stage 3/4 `git diff` / charter diff) and every cross-family `(provider, profile)` candidate is exhausted, `run_external_review.py --auto-quota` still falls back to a same-family reviewer with a warning; only with `--strict-cross-family` does it exit `3` (`EXIT_CANDIDATES_EXHAUSTED`) instead, without invoking any same-family provider.
- **Fallback disclosure**: Falling back to a same-family provider after cross-family exhaustion, on load-bearing work too, emits an explicit `stderr` warning, writes `- **Family**: <family> (same-family fallback)` and `- **Skipped**: <summary>` in round metadata (pool profiles are written as counts per reason, and the list per candidate is in the git-ignored `build/reviews/`), and raises `same-family-review` in `HUMAN_READ_REQUIRED`.

## Commands and Exit Codes

- `run_external_review.py run --kind principal --epic-dir <epic_dir> --base <base_ref> --auto-quota` runs Stage 2 Merged Red-Team Principal Review (pass `--doc <spec_path>` for opt-in pre-Gate-1 or ad-hoc document review).
- `run_external_review.py run --epic-dir <epic_dir> --base <base_ref> --auto-quota` runs Stage 3 Merged Red-Team Cross-Model Review.
- `run_external_review.py triage [--kind principal] --epic-dir <epic_dir>` prints the Auto-Triage Gate, `Position`, `Strongest-Objection`, and `Oppose-Hard-Halt` status.
- `run_external_review.py record-decision --epic-dir <epic_dir> --round <n> --finding <id> --decision "<text>"` writes Finding decisions and upserts `- **Post-Sweep-SHA**: <sha>` on `AUTO_PASS_FINAL_MINOR_SWEEP` rounds.
- `run_external_review.py review-report --epic-dir <epic_dir> --base <base_ref>` (`critic-report` alias) prints the Gate 5 `**Red-Team Review**` and `**Least-Confident Decisions**` block.

Exit codes of active review runs and reports:

- `0`: review passed (`Verdict: PASS`), or `review-report` / `triage` succeeded.
- `1`: review completed and recorded a verdict with blocking findings (`CHANGES REQUIRED`).
- `2`: usage/contract error, unparseable verdict, dirty tree, max rounds reached without `--force`, or invocation of retired `--kind critic`, `critic-eligibility`, or `critic-decision` (`ADR 0002`).
- `3`: `EXIT_CANDIDATES_EXHAUSTED` — no reviewer that the run may use is left (all eligible `(provider, profile)` candidates spent); a load-bearing epic without a free cross-family reviewer falls back to a same-family one with a warning under `--auto-quota`, and only `--strict-cross-family` makes it end with this code instead.

## Single SHA-Bound Record and Historical Fallback

`audit_epic.py` evaluates Red-Team review state through `critic_review.evaluate_review_record` and never fails Gate 4 (`Result:` and exit code are unchanged; reason codes only raise `HUMAN_READ_REQUIRED: yes`, [codes](gate4-semantic-integrity.md#audit-and-the-human-read-flag)). The Pre-Review Gate passes `--review-not-due` (legacy alias `--critic-not-due`), printing `not due (pre-review)`.

- **Current consolidated record (`review_results.md`)**: Evaluated whenever production paths changed in `<merge-base>..HEAD` and the latest completed round carries `- **Position**:`. A round is current when its recorded `SHA` matches the `HEAD` code-tree fingerprint, or when it had zero blocking (`Critical`/`Important`) findings (`AUTO_PASS_FINAL_MINOR_SWEEP`) and its `- **Post-Sweep-SHA**:` matches `HEAD`.
- **Consolidated reason codes**: Emitted after `load-bearing-path` in canonical order: `review-concerns` (`Position` is `concerns` or `oppose`), `same-family-review` (latest completed round ran on a same-family or unknown-family model), and `review-missing` (no current round covers `HEAD`, invalid position/SHA, or unreadable review/charter state).
- **Read-only historical fallback (`critic_review.json` / `critic_design.json`)**: On archived pre-ADR-0002 epics whose `review_results.md` predates `- **Position**:` (or is absent while `critic_review.json` exists on disk), `audit_epic.py` falls back read-only to `critic_review.json` (emitting historical `critic-concerns` / `critic-missing`), `review-report` falls back to `critic_design.json` when `principal_review.md` lacks `- **Position**:`, and `verify_polyglot_registry.py` continues allowing archived `critic_*.json` and `critic_measurement.md` files during fast-path Gate 4 rebinding.

## Full Auto Anti-False-Oppose Guard

Under armed `d3nexus:full-auto-on` ([protocol](../../full-auto-on/arbiter-and-queue-protocol.md#7-merged-red-team-stance-and-the-gate-2-stamp)):

- `Position: oppose` accompanied by `>= 1` `Critical` finding triggers Hard-Halt Safety Floor `REVIEW_OPPOSE_CRITICAL` immediately (disarming Full Auto Mode without Role 2.1 overrule and recording a `blocker` pending decision).
- `Position: oppose` with `0` `Critical` findings logs rule entry `REVIEW_OPPOSE_NON_CRITICAL` and continues without halting; `Position: concerns` logs `REVIEW_CONCERNS_RECORDED` and continues, surfacing the objection at Gate 5 (`review-concerns`).
- `--gate 2 --by full-auto` no longer requires a pre-Gate-2 `critic_design.json` record (historical `DESIGN_CRITIC_*` ledger entries remain supported in `render-report`).

## Gate 5 Block

`run_external_review.py review-report --epic-dir <epic_dir> --base <base_ref>` (or its backward-compatible alias `critic-report`) prints Markdown lines nested directly under `HUMAN_READ_REQUIRED:` in Phase 4.1:

- **`**Red-Team Review**`**: the code review line (`not required`, `missing`, `invalid`, `stale`, or `position=<position> provider=<provider> family=<family> (current)`), plus `Strongest objection:` and `Top-3 risks:` when `position != "approve"` (or historical `critic_review.json` fields on fallback), followed by the Principal Review position from `principal_review.md` (or historical `critic_design.json`), and one plain-words sentence per emitted reason code.
- **`**Least-Confident Decisions**`**: the title of each `LCD-<n>`, or `not declared (legacy HLD)`.

Gate 5 quotes the `HUMAN_READ_REQUIRED:` line of the Gate 4 audit (run without `--review-not-due` / `--critic-not-due`). The runner evaluates the review reason codes at `HEAD` so stale or missing review state still surfaces after metadata or doc commits.
