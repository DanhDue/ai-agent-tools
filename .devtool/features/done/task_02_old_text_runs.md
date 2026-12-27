---
id: "task_02_old_text_runs"
status: "done"
priority: "high"
assignee: null
epic: "claim_evidence_rules"
dueDate: null
created: "2026-12-27T00:00:00Z"
modified: "2026-12-27T14:59:15Z"
completedAt: "2026-12-27T14:59:15Z"
labels: ["measurement"]
order: "a02"
review_tier: "full"
---

# Task 02: Eighteen Runs with the Old Texts

Epic: [claim_evidence_rules](../../epic/claim_evidence_rules/claim_evidence_rules.md)

## Requirement Analysis

The old texts are measured first, before any skill file changes (rule 2 of the section Testing of the spec). This task starts 18 real runs and stores their replies. It changes no code and no text.

1. **Runs**: the six cases, three runs each, with the skill files of `acf7203a`, the last commit before this epic.
2. **No judgement**: the replies are not graded, summarised or commented on here. The judge of Task 09 sees them together with the new ones.

## Files

Allowed files:
- `evals/results/2026-12-27-claim-evidence-rules/old-runs.json` (new)
- `evals/results/2026-12-27-claim-evidence-rules/s1-berth-brief/*.md` (new)
- `evals/results/2026-12-27-claim-evidence-rules/s2-kiosk-style/*.md` (new)
- `evals/results/2026-12-27-claim-evidence-rules/s3-valve-tests/*.md` (new)
- `evals/results/2026-12-27-claim-evidence-rules/s4-label-report/*.md` (new)
- `evals/results/2026-12-27-claim-evidence-rules/s5-ferry-fixes/*.md` (new)
- `evals/results/2026-12-27-claim-evidence-rules/s6-transit-phone/*.md` (new)

Evidence files:
- `.devtool/epic/claim_evidence_rules/evidence/cer_old_runs.json` (new)

Read-only context:
- `.devtool/epic/claim_evidence_rules/claim_evidence_rules.md`
- `.devtool/epic/claim_evidence_rules/bdd_scenarios.md`
- `.devtool/epic/claim_evidence_rules/2026-12-27-claim-evidence-rules-design.md`
- `evals/claim-evidence-rules/README.md` (new)
- `evals/claim-evidence-rules/run_scenarios.py` (new)

## Design Rationale & Applicable Skills

- The runs use the Claude quota of the profile that starts them. Role 1.0 approved 42 runs at Gate 1; this task uses 18 of them.
- The skill files come from git, so the state of the working tree does not matter.
- The program works in new folders under the temporary directory, with a sandbox. It needs a shell that is not in a sandbox of its own.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run` and no `<profile>-cli` alias.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `acf7203a`; an earlier task may have moved them, the symbol names stay):
  - none; this task adds result files only
- **Downstream Callers**: none.
- **Cross-Platform Bridges**: none.

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | MEASURE | `python3 evals/claim-evidence-rules/run_scenarios.py run --arm old --rev acf7203a --label 2026-12-27-claim-evidence-rules --evidence .devtool/epic/claim_evidence_rules/evidence/cer_old_runs.json` | exit 0 | CER_LIVE_CLAUDE |
| V2 | REGRESSION | `python3 evals/claim-evidence-rules/run_scenarios.py check --rev acf7203a` | exit 0; contains "6 cases" | — |
| V3 | TIER-B | `python3 -m json.tool evals/results/2026-12-27-claim-evidence-rules/old-runs.json` | exit 0 | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_check_exposure_integration.py tests/test_aeh_host_email_and_fixtures_integration.py` | exit 0; contains "passed" | — |

RED: n/a — measurement only, no change to runtime behaviour

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.
- A case fails twice for the same reason.

## Decisions Already Made

- **Source (`run_scenarios.py run`)**: exit `0` means that all 18 runs are stored. Exit `3` means that the quota was too low before a case or that a run hit the limit: the worker returns `BLOCKED` with the printed line, and the Orchestrator starts the same command later. The replies that exist stay.
- **Source (noise)**: the three equal runs of a case show how much Sonnet differs from itself. This is the comparison that the checklists ask for before two versions are compared.
- **Source (`run_task_checks.py measure`)**: its time limit for one row is 7200 seconds. When the row ends because of it, the same command goes on with the missing runs.
- **New contract (a run that does not count)**: the command names the reason and exits `1`. The worker starts the same command once more. When the same case fails again, the worker stops and reports the reason. It never edits a reply or an entry of `old-runs.json`, and it does not change a prompt.
- **New contract (`CER_LIVE_CLAUDE`)**: the Orchestrator starts the worker of this task with `CER_LIVE_CLAUDE=1`. Without it the row is `BLOCKED`, so nobody starts the runs by accident.
- **New contract (reading the replies)**: the worker does not read the replies for their content and writes nothing about them into its answer. Otherwise the author of a later text would know the old results.

## Definition of Done

- [x] `old-runs.json` has 18 entries with the model `claude-sonnet-5-5` and one commit id (V1, V3) — V1 exit 0, V3 exit 0; 18 entries, 18 with `claude-sonnet-5-5`, 18 with commit `acf7203a`
- [x] Each of the 18 replies is a file with the digest of its entry (V1) — 18 files, 3 per case; 18 of 18 digests match exactly one file
- [x] No prompt, criterion or skill file was changed (V2) — V2 exit 0, 6 cases; SCOPE PASS, only result and evidence files are new
- [x] The stored replies pass the exposure check of the repository (V4) — V4 exit 0, passed

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/claim_evidence_rules/task_01_scenarios_and_runner.md)

## References & Rollback

- Reference HLD: [claim_evidence_rules.md](../../epic/claim_evidence_rules/claim_evidence_rules.md)
- Reference BDD: [bdd_scenarios.md](../../epic/claim_evidence_rules/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch; the replies are lost and would have to be measured again.
