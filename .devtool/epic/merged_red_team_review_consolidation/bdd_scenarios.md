# BDD Scenarios: Merged Red-Team Review Consolidation

- **Epic**: `merged_red_team_review_consolidation`
- **Prefix**: `MRTR`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)

Every runtime scenario executes inside a hermetic pytest `tmp_path` with `GIT_CONFIG_GLOBAL=/dev/null`, ambient `GIT_DIR` / `GIT_WORK_TREE` / `GIT_INDEX_FILE` removed, `HOME` and `REAL_HOME` isolated inside `tmp_path`, and zero live external LLM CLI calls.

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition Scenarios (ST)](#3-state-transition-scenarios-st)
- [4. Architecture and Isolation Scenarios (AR)](#4-architecture-and-isolation-scenarios-ar)
- [5. Fault Resilience Scenarios (FR)](#5-fault-resilience-scenarios-fr)

---

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [MRTR-HP-01] [Tier C - Integration] Kit defaults resolve two-round external review caps and forward-order cross-family eligibility
Given a clean git repository and an isolated REAL_HOME with no global or project "personas.json"
When "persona_config.resolve_review_config", "dev_config.py status --json", and "dev_config.py review" run
Then "limits.max_principal_review_passes" equals 2 and "limits.max_cross_model_review_passes" equals 2 with source "kit"
And the JSON payload contains "cross_family_review" with "design_family" equal to "google", "eligible" equal to ["claude", "codex", "kiro"], and "provider_priority" equal to ["claude", "codex", "kiro", "agy"]
And "dev_config.py review" stdout contains "Cross-family review eligible: claude, codex, kiro (design family: google; priority: claude, codex, kiro, agy)"

Scenario: [MRTR-HP-02] [Tier C - Integration] Auto-quota partitions cross-family providers ahead of same-family authors across Stage 2 and Stage 3
Given a non-load-bearing epic whose HLD declares "- **Design model**: claude-opus-5-5" (family "anthropic"), "programmer" is bound to "codex-gpt" (family "openai"), and "review.provider_priority" is ["claude", "codex", "agy"]
And all three providers have passing quota and return a valid two-phase "Verdict: PASS" reply
When "run_external_review.py run --kind principal --epic-dir demo --base main --auto-quota" and "run_external_review.py run --kind code --epic-dir demo --base main --auto-quota --no-receipt-check" run
Then the Stage 2 principal round selects "codex" (first provider outside design family "anthropic") without invoking "claude" and records "- **Family**: openai" and "- **Skipped**:" naming "claude" as same-family deferred in "principal_review.md"
And the Stage 3 code round selects "agy" (first provider outside both "anthropic" and "openai") without invoking "claude" or "codex" and records "- **Family**: google" and "- **Skipped**:" naming "claude" and "codex" in "review_results.md"

Scenario: [MRTR-HP-03] [Tier C - Integration] Two-phase Merged Red-Team prompts render Phase A before Phase B and persist Position, Strongest-Objection, and Top-3-Risks
Given an epic repository ready for "--kind principal" and "--kind code" review
And the stubbed cross-family reviewer emits "Position: concerns", "Strongest-Objection: Retry lock has no bounded backoff under contention.", "Top-3-Risks:" with two numbered items, and "Verdict: PASS"
When "run_external_review.py run --kind principal --epic-dir demo --base main --cli codex" and "run_external_review.py run --kind code --epic-dir demo --base main --cli codex --no-receipt-check" execute
Then both rendered prompts place "## Phase A — Red-Team / Adversarial Critique" ahead of "## Phase B — Contract, Dynamic Probing & Traceability Audit"
And both "principal_review.md" and "review_results.md" record "- **Position**: concerns", "- **Strongest-Objection**: Retry lock has no bounded backoff under contention.", and a "### Red-Team Top-3 Risks" section containing the two numbered risks above the findings table

Scenario: [MRTR-HP-04] [Tier C - Integration] Armed Full Auto stamps Gate 2 without critic_design.json, records Post-Sweep-SHA on minor sweeps, and runs Gate 4 with zero post-convergence critic commits
Given a git repository on charter tier "oss" with armed Full Auto Mode for epic "demo", an approved Gate 1 spec, a valid Stage 2 HLD + BDD + task mirrors, and no "critic_design.json" file
When "resume_context.py --gate 2 --epic demo --by full-auto --approved '[FULL-AUTO] Gate 2 ready'" runs, a minor-only "review_results.md" round sweeps via "LifecycleRunner._apply_code_fixes" and "LifecycleRunner._record_review_decisions", and "LifecycleRunner._complete_post_review_gate4" executes with a current Gate 4 receipt
Then "resume_context.py --gate 2" exits with code 0 and records Gate 2 in ".devtool/GATE_LEDGER.md"
And "review_results.md" records "- **Post-Sweep-SHA**:" matching the minor-fix commit so "critic_review.evaluate_review_record" returns "(current)" with zero "review-missing" codes
And "LifecycleRunner._complete_post_review_gate4" invokes zero "--kind critic" subprocesses, creates zero "critic_review.json" commits, and leaves "HEAD" unchanged

Scenario: [MRTR-HP-05] [Tier C - Integration] audit_epic.py derives review-concerns and same-family-review directly from review_results.md without critic_review.json
Given an epic branch modifying production file "src/service.py" with no "critic_review.json"
And ".devtool/epic/demo/review_results.md" records a completed Round 1 at current HEAD with "- **Position**: concerns", "- **Strongest-Objection**: Shared cache eviction is coarse-grained.", and "- **Family**: google (same-family fallback)" for design family "google"
When "audit_epic.py --epic-dir demo --base main" runs
Then it exits with code 0, prints section "### Red-Team Review" containing "position=concerns" and "strongest objection: Shared cache eviction is coarse-grained."
And stdout contains "HUMAN_READ_REQUIRED: yes reasons=review-concerns,same-family-review" and "build/quality/epic_audit.json" stores "reasons" equal to ["review-concerns", "same-family-review"]

Scenario: [MRTR-HP-06] [Tier C - Integration] dev-brainstorming documents the opt-in Stage 1 pre-Gate-1 cross-family review command and all updated docs pass check_document.py
Given "skills/dev-brainstorming/SKILL.md" and the updated lifecycle, review, config, Full Auto, rule, and changelog Markdown documents
When "check_document.py" runs across all updated Markdown files and "skills/dev-brainstorming/SKILL.md" is inspected under "User Review Gate"
Then "check_document.py" exits with code 0 with 0 findings
And "skills/dev-brainstorming/SKILL.md" states that Role 1.0 is the default second viewpoint at Gate 1 and documents the opt-in command "python3 skills/dev-implementation/resources/scripts/run_external_review.py run --kind principal --doc <spec_path> --base <base_branch> --auto-quota"

Scenario: [MRTR-HP-07] [Tier C - Integration] All seven MRTR test suites are registered in Section 50 of scripts/verify.sh and static verification passes
Given the kit repository's "scripts/verify.sh" and the seven test files "tests/test_mrtr_config_and_limits_integration.py", "tests/test_mrtr_audit_and_fallback_integration.py", "tests/test_mrtr_cross_family_routing_integration.py", "tests/test_mrtr_prompts_and_symmetry_integration.py", "tests/test_mrtr_full_auto_oppose_and_stamp_integration.py", "tests/test_mrtr_docs_and_stage1_pointer_integration.py" and "tests/test_mrtr_e2e_acceptance.py"
When "scripts/verify.sh" is parsed and "bash scripts/verify.sh --static-only --quiet" runs
Then every one of the seven suite paths appears exactly once in "SUITES" under section "50" with runner "pytest"
And "bash scripts/verify.sh --static-only --quiet" exits with code 0 and stdout contains "PASS — safe to publish"
```

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [MRTR-EC-01] [Tier C - Integration] Legacy review.critic_priority in personas.json loads non-fatally with deprecation warning and clears on --reset
Given global and project "personas.json" files containing '"review": {"critic_priority": ["agy:poolA", "codex"], "provider_priority": ["codex", "claude"]}'
When "dev_config.py review --json" runs, followed by "dev_config.py review critic-priority --reset --scope project" and "dev_config.py review critic-priority --reset --scope global"
Then the initial "dev_config.py review --json" exits with code 0 and includes the warning "Legacy 'review.critic_priority' is deprecated under ADR 0002 and ignored; cross-family routing uses 'review.provider_priority'. Run 'dev-config review critic-priority --reset' to remove it."
And both "--reset" commands exit with code 0, remove "critic_priority" from their target "personas.json" files, and a subsequent "dev_config.py review --json" reports zero "critic_priority" warnings

Scenario: [MRTR-EC-02] [Tier C - Integration] Non-load-bearing epic falls back to same-family only after cross-family exhaustion with explicit stderr and round disclosure
Given a non-load-bearing epic with design family "anthropic" and "review.provider_priority" set to ["codex", "agy", "claude"]
And "codex" fails pre-launch quota check while "agy" fails at runtime with HTTP 429 quota exhaustion and "claude" succeeds with "Position: approve" and "Verdict: PASS"
When "run_external_review.py run --kind code --epic-dir demo --base main --auto-quota --no-receipt-check" runs
Then stderr contains "warning: all cross-family review candidates exhausted; falling back to same-family claude/default (anthropic)"
And "review_results.md" records "- **Family**: anthropic (same-family fallback)" and "- **Skipped**:" listing both "codex/default: SKIPPED" and "agy/" quota failure details

Scenario: [MRTR-EC-03] [Tier A - Unit] parse_merged_verdict defaults omitted Position conservatively, tolerates echoed templates and punctuation, and rejects invalid Position tokens
Given four candidate reviewer outputs: (1) legacy "Verdict: PASS" with 0 findings, (2) legacy "Verdict: CHANGES REQUIRED" with 1 Important finding and no "Position:" line, (3) echoed template "Position: approve | concerns | oppose" followed by "Position: Concerns." (plus "Position: no objection" and "Position: approve (minor caveats)." variants) with "Verdict: PASS", and (4) malformed "Position: maybe\nVerdict: PASS"
When "run_external_review.parse_merged_verdict" and "run_external_review.classify_review_attempt" evaluate all four outputs
Then output (1) resolves to position "approve", strongest_objection "none", and top_risks ["none"]
And output (2) resolves to position "concerns" with non-empty strongest_objection derived from the Important finding, while output (3) skips the echoed pipe template and resolves "Concerns." to "concerns" and both "no objection" and "approve (minor caveats)." to "approve"
And output (4) is rejected by "classify_review_attempt" with kind "unparseable_verdict" and reason containing "invalid Position"

Scenario: [MRTR-EC-04] [Tier C - Integration] Armed Full Auto logs rule entries and continues without halting when Position is oppose or concerns with zero Critical findings
Given a git repository with armed Full Auto Mode for epic "demo"
And Round 1 of "principal_review.md" completes with "Position: oppose", "Strongest-Objection: Prefer SQLite WAL table over JSONL file.", 0 Critical findings, 0 Important findings, and "Verdict: PASS"
When "LifecycleRunner.step_principal_review" evaluates the round
Then Full Auto Mode remains armed (zero hard-halt, zero "disarmed_reason")
And ".devtool/state/full_auto_decisions.demo.jsonl" records exactly one "rule" entry with trigger "REVIEW_OPPOSE_NON_CRITICAL" containing the strongest objection, and Stage 2 advances cleanly to "implementation"

Scenario: [MRTR-EC-05] [Tier C - Integration] Doc-only changes, --critic-not-due, and minor-sweep Post-Sweep-SHA rounds emit no review-missing while stale or missing review_results.md emits review-missing
Given four epic branches: (a) modifying only non-behaviour doc "docs/notes.md", (b) modifying "src/app.py" audited with "--critic-not-due" (and "--review-not-due"), (c) modifying "src/app.py" with an unreviewed commit after an earlier "review_results.md" round SHA, and (d) an AUTO_PASS_FINAL_MINOR_SWEEP convergence where Round 1 (0 Critical, 0 Important, 1 Minor) is followed by a minor fix commit recorded in "- **Post-Sweep-SHA**:" of "review_results.md"
When "audit_epic.py" runs on branches (a), (b), (c), and (d)
Then branch (a) prints "not required — no production change" under "### Red-Team Review" and "HUMAN_READ_REQUIRED: no reasons=none"
And branch (b) prints "not due (pre-review)" under both "--critic-not-due" and "--review-not-due" with "HUMAN_READ_REQUIRED: no reasons=none"
And branch (c) prints "stale — recorded for SHA" and "HUMAN_READ_REQUIRED: yes reasons=review-missing", while branch (d) prints "(current)" with zero "review-missing" reason code

Scenario: [MRTR-EC-06] [Tier C - Integration] Core rule and skill files satisfy strict UTF-8 byte caps, word ceilings, halt-code lists, and CLI subparser validation
Given "rules/CRITICAL_RULES.md", "skills/dev-designer/SKILL.md", "skills/dev-lifecycle/SKILL.md", "skills/dev-implementation/SKILL.md", and "skills/full-auto-on/SKILL.md"
When their UTF-8 byte lengths, whitespace-delimited word counts, halt-code lists, and quoted "run_external_review.py" CLI examples are checked
Then "rules/CRITICAL_RULES.md" is at most 8192 bytes and at most 1000 words, and both "rules/CRITICAL_RULES.md" (Rule 6) and "skills/full-auto-on/SKILL.md" list "MAX_ROUNDS_BLOCKERS_REMAINING" and "REVIEW_OPPOSE_CRITICAL"
And "skills/dev-designer/SKILL.md" is at most 22528 bytes, "skills/dev-lifecycle/SKILL.md" is at most 2500 words, "skills/dev-implementation/SKILL.md" is at most 4500 words, and "skills/full-auto-on/SKILL.md" is at most 450 words
And every quoted "run_external_review.py" command in active governance rules and skills parses cleanly against "run_external_review.py" subparsers

Scenario: [MRTR-EC-07] [Tier C - Integration] End-to-end two-round Merged Red-Team pipeline preserves Gate 4 SHA and renders Gate 5 Red-Team Review + LCD summary
Given a scratch epic repository with HLD "LCD-1".."LCD-3" (design family "google") and a modified production file "src/engine.py"
When Cross-Model Review Round 1 ("claude", family "anthropic") emits "Position: concerns" with 1 Important finding, a fix commit resolves it, Round 2 ("codex", family "openai") confirms "Position: concerns", 0 blockers, and "Verdict: PASS" with Rule 4 Shared-State Symmetry present in its prompt, "audit_epic.py" runs, a Gate 4 receipt is certified at HEAD, and "run_external_review.py review-report --epic-dir demo --base main" (and "critic-report") runs
Then "audit_epic.py" exits 0 with "HUMAN_READ_REQUIRED: yes reasons=review-concerns" and zero "same-family-review" or "review-missing" codes
And "gate4_receipt.json" remains bound to the exact post-Round-2 HEAD SHA with zero subsequent critic commits
And both "review-report" and "critic-report" exit 0 and print identical "**Red-Team Review**" + "**Least-Confident Decisions**" summaries containing the Round 2 strongest objection and "LCD-1".."LCD-3"
```

## 3. State Transition Scenarios (ST)

```gherkin
Scenario: [MRTR-ST-01] [Tier C - Integration] Round 2 injects Rule 4 Shared-State Symmetry, halts open Important blockers with MAX_ROUNDS_BLOCKERS_REMAINING, and blocks unforced Round 3
Given an epic repository where Round 1 recorded 1 Important finding fixed in commit SHA_2
When Round 2 runs via "run_external_review.py run --epic-dir demo --base main --cli codex" and reports 1 unresolved Important finding (0 Critical), followed by "run_external_review.py triage --epic-dir demo" and an unforced Round 3 "run_external_review.py run" attempt
Then the Round 2 prompt contains "4. **Shared-State & Sibling-Reader/Writer Symmetry Rule**:" and "5. Do not re-raise a finding marked `dismissed:` or `deferred:`"
And Round 2 "triage" emits "- **Action**: CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)" and "- **Round**: 2 / 2"
And the unforced Round 3 "run" attempt exits with code 2 and stderr containing "Max review rounds (2) reached"

Scenario: [MRTR-ST-02] [Tier C - Integration] Round 2 with zero Critical and zero Important findings converges without Round 3 and record-decision upserts Post-Sweep-SHA
Given an epic repository where Round 1 had 1 Important finding marked "fixed in 2222222"
And Round 2 completes with "- **Position**: oppose", "- **Strongest-Objection**: Architecture uses polling instead of kqueue.", 0 Critical findings, 0 Important findings, 1 actionable Minor finding, and "- **Verdict**: PASS"
When "run_external_review.py triage --epic-dir demo" runs, a minor fix commit is created, and "run_external_review.py record-decision --epic-dir demo --round 2 --finding 1 --decision 'fixed in HEAD' --require-epic-head" runs
Then triage stdout contains "- **Action**: AUTO_PASS_FINAL_MINOR_SWEEP", "- **Round**: 2 / 2", "- **Position**: oppose", and "- **Oppose-Hard-Halt**: no"
And "record-decision" exits with code 0 and upserts "- **Post-Sweep-SHA**:" matching the minor-fix commit SHA in Round 2 of "review_results.md"

Scenario: [MRTR-ST-03] [Tier C - Integration] Historical archived epics with legacy critic_review.json and pre-Position review_results.md evaluate and render cleanly via read-only fallback
Given an archived-shape epic branch modifying "src/legacy.py" whose "review_results.md" has a completed Round 1 without "- **Position**:" and whose ".devtool/epic/demo/critic_review.json" is a current cross-family record with position "concerns" and strongest_objection "Legacy lock order risk."
When "audit_epic.py --epic-dir demo --base main" and "critic_review.render_gate5_block(repo, 'demo', 'main')" execute
Then "audit_epic.py" exits with code 0 and prints "HUMAN_READ_REQUIRED: yes reasons=critic-concerns"
And "render_gate5_block" includes "**Red-Team Review**", "position=concerns", and "Strongest objection: Legacy lock order risk."

Scenario: [MRTR-ST-04] [Tier C - Integration] Armed Full Auto immediately hard-halts and disarms on Position oppose accompanied by at least one Critical finding
Given a git repository with armed Full Auto Mode for epic "demo"
And Round 1 of "review_results.md" completes with "- **Position**: oppose", "- **Strongest-Objection**: Unauthenticated write endpoint corrupts tenant ledger.", 1 Critical finding, and "- **Verdict**: CHANGES REQUIRED"
When "run_external_review.py triage --epic-dir demo" and "LifecycleRunner.step_cross_model_review" run
Then "triage" emits "- **Action**: CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)" and "- **Oppose-Hard-Halt**: yes"
And "step_cross_model_review" returns False without dispatching Role 2.1 Arbiter, disarms Full Auto with "disarmed_reason" equal to "REVIEW_OPPOSE_CRITICAL", and records a "blocker" pending decision; and "full_auto_mode.render_decisions_report" still renders pre-existing historical "DESIGN_CRITIC_CONCERNS" entries cleanly

Scenario: [MRTR-ST-05] [Tier C - Integration] CHANGELOG.md records the ADR 0002 merged_red_team_review_consolidation contract and migration notes
Given "CHANGELOG.md"
When "check_document.py CHANGELOG.md" runs and the top release entry is inspected
Then "check_document.py" exits with code 0
And "CHANGELOG.md" documents "ADR 0002", "merged_red_team_review_consolidation", cross-family routing with load-bearing "exit 3", the 2-round cap with Round 2 Shared-State Symmetry, "REVIEW_OPPOSE_CRITICAL", "review-concerns" / "same-family-review" / "review-missing", and "review.critic_priority" deprecation
```

## 4. Architecture and Isolation Scenarios (AR)

```gherkin
Scenario: [MRTR-AR-01] [Tier C - Integration] Config fixtures stay strictly inside tmp_path and single-family provider_priority warns about load-bearing exit 3
Given a pytest "tmp_path" fixture overriding HOME and REAL_HOME where "ai_architect_reviewer" uses "claude-opus" (family "anthropic") and "review.provider_priority" is ["claude", "kiro"] (both "anthropic")
When "dev_config.py status --json" and "persona_config.resolve_persona_lock_dir" run
Then all resolved config and lock paths sit strictly inside "tmp_path" and never touch the host user's home directory
And "status --json" reports "cross_family_review.eligible" equal to [] and a warning containing "no provider in review.provider_priority is outside the 'anthropic' design model family; load-bearing epics will fail closed with exit 3"

Scenario: [MRTR-AR-02] [Tier C - Integration] Load-bearing epics fail closed with exit 3 on cross-family exhaustion at both Stage 2 R10 and Stage 3 diff boundaries and reject unknown-family models
Given two load-bearing repositories with design family "google" and "review.provider_priority" set to ["claude", "codex", "agy"]: Repo A at Stage 2 (no code diff yet, but "task_01.md" lists "rules/CRITICAL_RULES.md" in Allowed files) and Repo B at Stage 3 (committed diff touches "scripts/verify.sh", while "codex" is bound to custom model id "mystery-llm-v1" with unknown family)
And "claude" fails pre-launch quota while "agy" has ample quota
When "run_external_review.py run --kind principal --epic-dir demo --base main --auto-quota" runs in Repo A and "run_external_review.py run --kind code --epic-dir demo --base main --auto-quota --no-receipt-check" runs in Repo B
Then both commands exit with code 3 ("EXIT_CANDIDATES_EXHAUSTED"), invoke "agy" zero times, and print skip ledgers showing "agy" refused on a load-bearing epic and "mystery-llm-v1" skipped for unknown model family

Scenario: [MRTR-AR-03] [Tier C - Integration] Armed Full Auto post-cap +1 Arbiter Convergence Pass operates at the 2-round default cap and halts after Round 3 if blockers persist
Given a git repository with armed Full Auto Mode for epic "demo" using the kit default 2-round review cap
And Cross-Model Review Round 2 completes with 1 unresolved Important (or Critical) finding triggering "CIRCUIT_BREAKER_HALT"
When "LifecycleRunner.step_cross_model_review" consumes the single "+1" Arbiter extra round, applies the Role 2.1 plan via Role 2.3, runs Round 3 with "--force", and Round 3 still reports an open blocker
Then Round 3 runs with "--force", zero Round 4 attempt is made, and the runner hard-halts and disarms Full Auto with "PIVOT_EXHAUSTED_FIX_LOOP"

Scenario: [MRTR-AR-04] [Tier C - Integration] Reference documentation preserves charter links, orders load-bearing-path ahead of review reason codes, and documents legacy JSON fallback
Given "skills/dev-implementation/references/gate4-semantic-integrity.md", "skills/dev-implementation/references/critic-review.md", "skills/dev-config/references/critic-settings.md", "skills/dev-designer/references/design-risk-sections.md", and "skills/full-auto-on/arbiter-and-queue-protocol.md"
When all relative Markdown links and section tables are checked
Then every relative link resolves to an existing tracked file (including "project-charter.md")
And "gate4-semantic-integrity.md" lists "`load-bearing-path`" ahead of "`review-concerns`", "`same-family-review`", and "`review-missing`" and documents read-only historical "`critic_review.json`" fallback

Scenario: [MRTR-AR-05] [Tier C - Integration] Superseded task_04 backlog card is retired from .devtool/features/ and superseded by merged_red_team_review_consolidation and ADR 0002
Given the repository's ".devtool/features/" directory, "docs/adr/0002-fold-critic-into-cross-family-reviews.md", and ".devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md"
When ".devtool/features/task_04_drop_design_critic_fold_into_principal_review.md" and the Epic B artefacts are checked
Then ".devtool/features/task_04_drop_design_critic_fold_into_principal_review.md" does not exist
And both "docs/adr/0002-fold-critic-into-cross-family-reviews.md" and ".devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md" exist and document full consolidation superseding Option A ("task_04")
```

## 5. Fault Resilience Scenarios (FR)

```gherkin
Scenario: [MRTR-FR-01] [Tier C - Integration] dev_config.py review critic-priority refuses set mutations with exit 2 and leaves personas.json untouched
Given an isolated REAL_HOME and project repository with no "personas.json" files
When "dev_config.py review critic-priority codex,agy --scope global" and "dev_config.py review critic-priority codex --reset --scope global" run
Then both commands exit with code 2, stderr references "ADR 0002" and "dev-config review priority" on the set attempt, and neither global nor project "personas.json" is created or modified

Scenario: [MRTR-FR-02] [Tier C - Integration] Corrupt charter.json fails closed to review-missing in audit_red_team_review without silently using default charter globs
Given an epic branch modifying "docs/guide.md" whose ".agents/config/charter.json" contains invalid JSON (or an unknown charter key)
When "audit_epic.audit_red_team_review" (and "audit_epic.audit_critic") evaluates the repository
Then it returns reason code "review-missing" and an item starting with "missing — the review state could not be read: charter: "

Scenario: [MRTR-FR-03] [Tier C - Integration] Retired standalone critic CLI subcommands fail closed with exit 2 and ADR 0002 migration guidance without calling providers
Given an epic repository with a stubbed provider launcher that raises AssertionError if invoked
When "run_external_review.py" is invoked with "run --kind critic --epic-dir demo --base main", "run --kind critic --target design --epic-dir demo --base main", "critic-eligibility --epic-dir demo", and "critic-decision --epic-dir demo --decision 'overrule'"
Then every invocation exits with code 2, invokes zero provider binaries, writes zero "critic_*.json" files, and prints stderr containing "retired under ADR 0002"

Scenario: [MRTR-FR-04] [Tier C - Integration] Combined fault guard enforces load-bearing cross-family exit 3, retired critic exit 2, and armed Full Auto oppose+Critical hard-halt simultaneously
Given a scratch git repository with ".agents/config/charter.json" declaring "rules/**" as load-bearing, a modified "rules/CRITICAL_RULES.md" (design family "google"), armed Full Auto Mode for epic "demo", and "review.provider_priority" where all non-google providers fail quota while "agy" (google) has quota
When (1) "run_external_review.py run --kind code --epic-dir demo --base main --auto-quota --no-receipt-check" runs, (2) "run_external_review.py run --kind critic --epic-dir demo --base main" runs, and (3) a cross-family Round 1 recording "Position: oppose" + 1 Critical finding is evaluated by "LifecycleRunner.step_cross_model_review"
Then step (1) exits with code 3 without calling "agy", step (2) exits with code 2 with the ADR 0002 migration error, and step (3) returns False and disarms Full Auto with "disarmed_reason" equal to "REVIEW_OPPOSE_CRITICAL"
```
