# BDD Scenarios: Design-Time Risk Prompts

- **Epic**: `design_time_risk_prompts`
- **Prefix**: `DTRP`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)

Every scenario runs inside a pytest `tmp_path` with `HOME` and `REAL_HOME` pointing into it. Terms
used below:

- **The fixture repository**: a git repository with a base commit on `main`, an epic branch
  `epic/demo` checked out, and an epic directory `.devtool/epic/demo/` holding the HLD `demo.md`,
  `bdd_scenarios.md` and the task mirrors `task_01_alpha.md`, `task_02_beta.md` and
  `task_03_gamma.md`, each with `review_tier: "full"` and each allowing only files marked `(new)`
  unless a scenario says otherwise.
- **A valid feature HLD**: `demo.md` with `- **Change kind**: feature`,
  `- **Design model**: claude-opus-5-5`, and a `## Least-Confident Decisions` section whose entries
  are `LCD-1: Cache key shape` (Tasks `task_01_alpha.md`), `LCD-2: Retry budget` (Tasks
  `task_02_beta.md`) and `LCD-3: Log format` (Tasks `none — documentation only`); the two named
  tasks contain the tokens `LCD-1` and `LCD-2`.
- **The review settings**: `review.provider_priority` is `agy, codex, claude, kiro` with the models
  `gemini-4-argon-high`, `gpt-6.1-sol`, `opus` and `claude-opus-5.5`.
- **The stub provider**: the overrides of `run_external_review.py` (`_launcher_override`,
  `_quota_fetcher_override`, `_binary_resolver_override`, `_pool_override`) set so that every
  provider binary resolves, every quota is sufficient, and a call to provider `<p>` returns exit
  code 0 with output that ends in a fenced `json` block holding `candidate_sha` equal to `HEAD` and
  the stated `position`. Each call is appended to a list the test reads.
- **A production change**: the epic branch adds one commit that modifies `src/calc.py`.
- **The critic fingerprint**: `critic_review.critic_tree_fingerprint`, a digest of the committed
  tree outside `.devtool/`.
- **The design fingerprint**: `critic_review.design_fingerprint`, a digest of the HLD without its
  `## Kanban Tasks Breakdown` section and of the BDD suite.
- **The audit fixture epic**: the fixture repository with its task mirrors marked done and their
  evidence committed, so that `audit_epic.py --epic-dir demo --base main` exits with code 0 and
  prints `HUMAN_READ_REQUIRED: no reasons=none` before any critic state is added.

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition Scenarios (ST)](#3-state-transition-scenarios-st)
- [4. Architecture and Isolation Scenarios (AR)](#4-architecture-and-isolation-scenarios-ar)
- [5. Fault Resilience Scenarios (FR)](#5-fault-resilience-scenarios-fr)

---

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [DTRP-HP-01] [Tier C - Integration] A spec with both sections passes the spec flag
Given a file "spec.md" with a linked table of contents, a "## Non-Goals" section holding the bullet "- No billing changes" and a "## Shipped Announcement" section holding the sentence "Refunds now arrive the same day."
When "check_document.py --require-toc --require-spec-sections spec.md" runs
Then it exits with code 0 and prints no line containing "missing section"

Scenario: [DTRP-HP-02] [Tier C - Integration] A feature epic passes R9 and prints the block before the result line
Given the fixture repository with a valid feature HLD and no "handoff.md"
When "check_epic_readiness.py demo" runs
Then it exits with code 0 and stdout contains the line "R9 PASS"
And stdout contains the line "DESIGN_RISKS: kind=feature design_model=claude-opus-5-5 lcd=3 oracle=n/a unpinned=n/a"
And the next three lines are "LCD-1: Cache key shape [task_01_alpha]", "LCD-2: Retry budget [task_02_beta]" and "LCD-3: Log format [none]"
And the last stdout line is "Result: 0 FAIL, 0 WARN — PASS"

Scenario: [DTRP-HP-03] [Tier C - Integration] A refactor epic with an oracle task passes and lists unpinned files
Given the fixture repository where "src/calc.py" and "src/fmt.py" are tracked, "tests/test_calc.py" exists and "src/fmt.py" has no paired test
And the valid feature HLD is changed to declare "- **Change kind**: refactor" and a "## Behaviour Oracle" section with Oracle tasks "task_01_alpha.md" and Pinned by "tests/test_calc.py"
And "task_01_alpha" carries the label "oracle" and allows only "tests/test_calc_characterization.py (new)"
And "task_02_beta" allows "src/calc.py" and "src/fmt.py" and is "Blocked by" task_01_alpha
When "check_epic_readiness.py demo" runs
Then it exits with code 0 and stdout contains the line "R9 WARN unpinned: src/fmt.py"
And stdout contains the line "DESIGN_RISKS: kind=refactor design_model=claude-opus-5-5 lcd=3 oracle=task_01_alpha unpinned=1"

Scenario: [DTRP-HP-04] [Tier C - Integration] The Principal Review prompt carries the block, the LCD paragraph and P9
Given the readiness output of DTRP-HP-02 as the value of "readiness_output"
When the template "skills/principal-review/references/principal-review-prompt.md" is rendered with that value
Then the rendered prompt contains the line "DESIGN_RISKS: kind=feature design_model=claude-opus-5-5 lcd=3 oracle=n/a unpinned=n/a"
And it contains the sentence beginning "Attack the least-confident decisions first" before the first checklist item "P1"
And it contains a checklist item beginning "P9 (Change kind and oracle)"
And "skills/dev-implementation/references/principal-review-prompt.md" contains the link target "../../principal-review/references/principal-review-prompt.md" and no line beginning "- **P"

Scenario: [DTRP-HP-05] [Tier C - Integration] dev-config shows model families and the derived critic line
Given the kit default catalogue, the review settings and "ai_architect_reviewer" bound to the alias "claude-opus"
When "dev_config.py models --json", "dev_config.py review" and "dev_config.py status --json" run
Then the "models" entry "claude-opus" has "family" equal to "anthropic", "codex-gpt" has "openai" and "argon" has "google"
And "review" prints the line "Critic eligible: codex, agy (design family: anthropic; derived: reverse of review priority)"
And the "status" payload has "critic.eligible" equal to ["codex", "agy"] and its "personas" object has exactly the keys "ai_architect_reviewer", "orchestrator" and "programmer"

Scenario: [DTRP-HP-06] [Tier C - Integration] An explicit critic priority is stored, shown and reset
Given the review settings and an agy pool that holds the profile "poolA"
When "dev_config.py review critic-priority agy:poolA,codex --scope global" runs
Then it exits with code 0 and the global layer holds "review.critic_priority" equal to ["agy:poolA", "codex"]
And "dev_config.py review" prints the line "Critic eligible: agy:poolA, codex (design family: anthropic; explicit, global)"
When "dev_config.py review critic-priority --reset --scope global" runs
Then the global layer has no "critic_priority" key and "dev_config.py review" prints the derived line of DTRP-HP-05

Scenario: [DTRP-HP-07] [Tier C - Integration] A critic code pass records a position bound to the code tree
Given the fixture repository with a valid feature HLD, a production change, a clean tree and the review settings
And the stub provider replies "concerns" with strongest_objection "src/calc.py:4 retries forever"
When "run_external_review.py run --kind critic --epic-dir demo --base main --auto-quota" runs
Then it exits with code 0 and the only provider called is "codex"
And ".devtool/epic/demo/critic_review.json" has "position" "concerns", "provider" "codex", "profile" "default", "family" "openai", "design_model" ["claude-opus-5-5"], "design_model_source" "hld" and "code_tree_sha" equal to the critic fingerprint of HEAD
And stdout contains a line matching "CRITIC_REVIEW: position=concerns provider=codex family=openai code_tree=[0-9a-f]{12}"
And "git status --porcelain" lists only that file

Scenario: [DTRP-HP-08] [Tier C - Integration] A current no-objection record adds no reason code
Given the audit fixture epic with a production change and a committed "critic_review.json" with position "no-objection", provider "codex", family "openai", bound to the current code tree
When "audit_epic.py --epic-dir demo --base main" runs
Then the "Critic" section holds the line "position=no-objection provider=codex family=openai (current)"
And the "HUMAN_READ_REQUIRED:" line names neither "critic-concerns" nor "critic-missing"

Scenario: [DTRP-HP-09] [Tier C - Integration] A current concerns record raises critic-concerns with the objection
Given the same epic with a committed record whose position is "concerns" and strongest_objection is "src/calc.py:4 retries forever"
When "audit_epic.py --epic-dir demo --base main" runs
Then the "Critic" section holds "position=concerns provider=codex family=openai (current)" followed by "strongest objection: src/calc.py:4 retries forever"
And the "HUMAN_READ_REQUIRED:" line is "HUMAN_READ_REQUIRED: yes reasons=critic-concerns"
And "build/quality/epic_audit.json" has "reasons" equal to ["critic-concerns"]

Scenario: [DTRP-HP-10] [Tier C - Integration] Both Gate 5 reports show the critic block and the LCD titles
Given a runner on the fixture repository with a valid feature HLD, an audit receipt whose reasons are ["critic-concerns"] and the record of DTRP-HP-09
When "render_final_executive_report()" and "render_unified_gate5_report()" are called
Then in the final report the line after the blank line that follows "HUMAN_READ_REQUIRED: yes reasons=critic-concerns" is "**Critic**"
And both reports contain "position=concerns provider=codex family=openai", "Strongest objection: src/calc.py:4 retries forever" and the three lines "- LCD-1: Cache key shape", "- LCD-2: Retry budget" and "- LCD-3: Log format"
And the unified report contains the heading "## Critic Positions and Least-Confident Decisions"

Scenario: [DTRP-HP-11] [Tier C - Integration] End to end from a failing HLD to the Gate 5 block
Given the fixture repository whose HLD has no "Change kind" line and no "handoff.md"
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R9 FAIL Meta Data line \"- **Change kind**:\" is missing"
When the HLD is replaced by a valid feature HLD and readiness runs again
Then it exits with code 0 and prints the "DESIGN_RISKS:" block
When a production change is committed and the critic code pass runs with the stub provider replying "oppose" with strongest_objection "the cache is never invalidated"
And the record is committed and "audit_epic.py --epic-dir demo --base main" runs
Then the "HUMAN_READ_REQUIRED:" line names "critic-concerns" and the audit exit code equals the exit code of the same audit run with "--critic-not-due"
And "run_external_review.py critic-report --epic-dir demo --base main" prints "position=oppose", "Strongest objection: the cache is never invalidated" and "- LCD-1: Cache key shape"

Scenario: [DTRP-HP-12] [Tier C - Integration] critic-eligibility lists the eligible providers without calling any
Given the fixture repository with a valid feature HLD, the review settings and the stub provider
When "run_external_review.py critic-eligibility --epic-dir demo" runs
Then it exits with code 0, the stub provider list of calls is empty and stdout contains the line "CRITIC_ELIGIBLE: codex,agy design_family=anthropic order=derived"
```

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [DTRP-EC-01] [Tier C - Integration] A spec without Non-Goals fails the spec flag
Given a file "spec.md" with a "## Shipped Announcement" section and no "## Non-Goals" heading
When "check_document.py --require-spec-sections spec.md" runs
Then it exits with code 1 and prints a line ending in "missing section \"## Non-Goals\""

Scenario: [DTRP-EC-02] [Tier C - Integration] An announcement with a code span or an empty section fails the spec flag
Given a file "a.md" whose "## Shipped Announcement" section holds the sentence "Run `d3nexus doctor` first." and a file "b.md" whose "## Non-Goals" heading is followed directly by the next "##" heading
When "check_document.py --require-spec-sections a.md b.md" runs
Then it exits with code 1
And it prints for "a.md" a line ending in "\"## Shipped Announcement\" must not contain code spans or fenced blocks"
And it prints for "b.md" a line ending in "section \"## Non-Goals\" is empty"

Scenario: [DTRP-EC-03] [Tier A - Unit] The LCD section must hold exactly three entries
Given HLD text whose "## Least-Confident Decisions" section holds only "### LCD-1: Cache key shape" and "### LCD-2: Retry budget" with all fields filled
When "design_risks.evaluate" is called with "packaged=False"
Then the findings contain ("FAIL", "Least-Confident Decisions must hold exactly LCD-1, LCD-2, LCD-3 (found: LCD-1, LCD-2)") and the returned block is empty

Scenario: [DTRP-EC-04] [Tier C - Integration] A task named by an LCD must be full tier and mention the LCD
Given the fixture repository with a valid feature HLD where "task_01_alpha" has no "review_tier" line and "task_02_beta" does not contain the token "LCD-2"
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R9 FAIL LCD-1: task task_01_alpha is not review_tier \"full\"" and "R9 FAIL LCD-2: task task_02_beta does not mention LCD-2"
And stdout contains no line beginning "DESIGN_RISKS:"

Scenario: [DTRP-EC-05] [Tier C - Integration] A refactor task that is not blocked by the oracle task fails readiness
Given the refactor epic of DTRP-HP-03 where "task_03_gamma" allows the tracked file "src/calc.py" and has no "Blocked by" line
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R9 FAIL task_03_gamma edits existing production code and is not blocked by oracle task task_01_alpha"

Scenario: [DTRP-EC-06] [Tier C - Integration] An existing-suite oracle needs pinned paths that exist
Given the refactor epic of DTRP-HP-03 with Oracle tasks "none — existing suite" and Pinned by "tests/test_missing.py"
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R9 FAIL Behaviour Oracle: pinned path tests/test_missing.py does not exist"
When Pinned by is changed to "tests/test_calc.py" and readiness runs again
Then it exits with code 0 and the "DESIGN_RISKS:" line contains "oracle=existing-suite"

Scenario: [DTRP-EC-07] [Tier C - Integration] A design model with no known family fails readiness
Given the fixture repository with a valid feature HLD whose Design model line is "- **Design model**: zeta-9"
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R9 FAIL Design model 'zeta-9' maps to no model family"

Scenario: [DTRP-EC-08] [Tier C - Integration] A RED row on a test-only task warns at design time
Given an epic whose task "task_01_alpha" allows only "tests/test_calc.py (new)" and has a RED row, whose task "task_02_beta" allows only "tests/test_fmt.py (new)" and writes "RED: n/a — characterization" under its table, and whose task "task_03_gamma" allows "src/calc.py" and "tests/test_gamma.py (new)" with a RED row
When "check_task_contract.py --design --json" runs for the epic
Then "warnings" contains exactly one entry beginning "warning: task_01_alpha: RED row has no production file to fail on"
And no entry of "warnings" names "task_02_beta" or "task_03_gamma" and the exit code is the same as without the rule

Scenario: [DTRP-EC-09] [Tier A - Unit] Model identifiers map to families by name
Given the identifiers "claude-opus-5-5", "opus", "claude-fable-5-2", "gpt-6.1-sol", "gemini-4-hydrogen-xhigh", "qwen38-reviewer:latest" and "zeta-9"
When "derive_model_family" is called on each
Then the results are "anthropic", "anthropic", "anthropic", "openai", "google", "local" and None
And "model_family_for" returns "google" for the alias "argon" of the kit default catalogue and "local" for an alias whose entry sets "family" to "local"

Scenario: [DTRP-EC-10] [Tier C - Integration] Malformed critic priorities are rejected and store nothing
Given the review settings with no "critic_priority"
When "dev_config.py review critic-priority gemini,codex" runs and then "dev_config.py review critic-priority codex:work" runs
Then each exits with code 1, stderr of the first names "gemini", stderr of the second states that a profile suffix is accepted for agy only, and no layer holds "critic_priority"

Scenario: [DTRP-EC-11] [Tier A - Unit] Critic candidates follow the family rule and the reverse order
Given the review settings
When "critic_candidates" is called with design families ["anthropic"], then ["google"], then [], then ["anthropic"] with "exclude_provider" "codex"
Then the provider lists are ["codex", "agy"], ["kiro", "claude", "codex"], [] and ["agy"]
And the notices of the first call name "kiro" and "claude" as sharing the design family

Scenario: [DTRP-EC-12] [Tier A - Unit] A critic reply is accepted only with a valid final JSON block
Given the commit "0123456789abcdef0123456789abcdef01234567" as the expected sha
When "parse_reply" is called on output with no fenced json block, with position "maybe", with candidate_sha "ffffffff", and with candidate_sha "0123456789ab" and position "oppose"
Then the first three calls return (None, reason) with reasons containing "no json block", "position" and "candidate_sha"
And the fourth returns a mapping whose "position" is "oppose"

Scenario: [DTRP-EC-13] [Tier C - Integration] The audit needs no critic for a documentation-only epic or before review
Given the audit fixture epic whose only non-evidence commit changes "docs/guide.md"
When "audit_epic.py --epic-dir demo --base main" runs
Then the "Critic" section holds a line beginning "not required — no production change in" and no critic reason code is printed
Given the audit fixture epic with a production change and no record
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then the "Critic" section holds exactly "not due (pre-review)" and no critic reason code is printed

Scenario: [DTRP-EC-14] [Tier C - Integration] An HLD without a Design model line falls back to the architect binding
Given the fixture repository whose packaged HLD has no "Design model" line, "ai_architect_reviewer" bound to "claude-opus", a production change and the stub provider replying "no-objection"
When "run_external_review.py run --kind critic --epic-dir demo --base main --auto-quota" runs
Then it exits with code 0, the only provider called is "codex" and the record has "design_model_source" "binding" and "design_family" ["anthropic"]
```

## 3. State Transition Scenarios (ST)

```gherkin
Scenario: [DTRP-ST-01] [Tier C - Integration] Packaging state decides whether a missing Change kind line fails
Given the fixture repository whose HLD has no "Change kind" line, Status "Packaged" and a "handoff.md" with a valid Design commit
When "check_epic_readiness.py demo" runs
Then it exits with code 0 and stdout contains "R9 NOTE legacy HLD — design-risk sections not required" and the line "DESIGN_RISKS: legacy"
When "handoff.md" is removed, the Status is set to "Design" and readiness runs again
Then it exits with code 1 and stdout contains "R9 FAIL Meta Data line \"- **Change kind**:\" is missing"

Scenario: [DTRP-ST-02] [Tier C - Integration] A code commit makes the record stale and a record or review-log commit does not
Given the fixture repository with a production change and a "critic_review.json" with position "no-objection" bound to the critic fingerprint of HEAD and then committed in a commit of its own
Then "evaluate_code_record" returns a line ending in "(current)" and the reason code None
When a commit that changes only ".devtool/epic/demo/review_results.md" and the HLD ".devtool/epic/demo/demo.md" is added
Then "evaluate_code_record" still returns a line ending in "(current)" and the reason code None
When a commit that changes "src/calc.py" is added
Then "evaluate_code_record" returns a line beginning "stale — recorded for code tree " and the reason code "critic-missing"

Scenario: [DTRP-ST-03] [Tier C - Integration] A current record is reused and --force calls a provider again
Given the state after DTRP-HP-07 with the record committed and the stub provider list of calls cleared
When "run_external_review.py run --kind critic --epic-dir demo --base main --auto-quota" runs
Then it exits with code 0, the list of calls is empty and stdout contains a line beginning "CRITIC_REVIEW: position=concerns provider=codex"
When the same command runs with "--force"
Then the list of calls holds exactly one call, to "codex"

Scenario: [DTRP-ST-04] [Tier C - Integration] A design oppose under Full Auto Mode disarms and stops
Given the fixture repository with a valid feature HLD, no task file, Full Auto Mode armed for "demo" and the stub provider replying "oppose" with strongest_objection "two services own the same table"
When "run_external_review.py run --kind critic --target design --epic-dir demo --base main --auto-quota" runs
Then it exits with code 4 and stdout contains a line beginning "DESIGN_CRITIC_OPPOSE: provider="
And ".devtool/epic/demo/critic_design.json" has "position" "oppose" and a "design_sha"
And the Full Auto state has "armed" false and "disarmed_reason" "DESIGN_CRITIC_OPPOSE"
And the state envelope holds a pending decision of kind "blocker" for "demo" whose text contains "two services own the same table"

Scenario: [DTRP-ST-05] [Tier C - Integration] A concerns outcome writes one rule entry and is not repeated
Given a repository with Full Auto Mode armed for "demo" and an empty decision ledger
When "apply_design_critic_outcome" is called with position "concerns", provider "codex", strongest_objection "the retry budget is unbounded" and design_sha "abc123abc123abc1"
Then it returns action "continue" and the ledger holds one record with "decision_id" "FAD-01", "trigger" "DESIGN_CRITIC_CONCERNS", "decided_by_persona" "rule", "selected_option" "continue" and "reported_location" "design@abc123abc123"
And Full Auto Mode is still armed
When it is called again with the same arguments
Then the ledger still holds exactly one record

Scenario: [DTRP-ST-06] [Tier C - Integration] An overruled oppose does not halt a re-armed run
Given the state after DTRP-ST-04 with the record committed
When "run_external_review.py critic-decision --epic-dir demo --decision \"Proceed: the table split is planned in the next epic\"" runs
Then it exits with code 0 and the record has "overrule.words" equal to that text and "overrule.design_sha" equal to the record's "design_sha"
When the changed record is committed, Full Auto Mode is armed again, the stub provider list of calls is cleared and the design pass command runs again
Then it exits with code 0, the list of calls is empty and Full Auto Mode is still armed
And "run_external_review.py critic-report --epic-dir demo --base main" prints a line containing "overruled by Role 1.0" and "Proceed: the table split is planned in the next epic"

Scenario: [DTRP-ST-07] [Tier C - Integration] Gate 2 cannot be stamped by full-auto without a design pass outcome
Given a repository with an HLD and a BDD suite for "demo", Full Auto Mode armed for "demo", Gate 1 recorded and no "critic_design.json"
When "resume_context.py --gate 2 --epic demo --by full-auto --approved \"[FULL-AUTO] tasks locked\"" runs
Then it exits with a non-zero code, stderr names "--kind critic --target design" and Gate 2 is not recorded
When a ledger entry with trigger "DESIGN_CRITIC_MISSING" and "reported_location" "design@" followed by the first 12 characters of the design fingerprint is written for "demo" and the stamp runs again
Then it exits with code 0 and Gate 2 is recorded by "full-auto"
Given a second repository in the same state with a "critic_design.json" bound to the design fingerprint whose position is "oppose" and which has no "overrule"
When the stamp runs
Then it exits with a non-zero code and stderr contains "DESIGN_CRITIC_OPPOSE"
And in a third repository with no Full Auto state, "resume_context.py --gate 2 --epic demo --approved \"tasks confirmed\"" exits with code 0

Scenario: [DTRP-ST-08] [Tier C - Integration] The runner runs the critic before Gate 4 only when the record is not current
Given a runner on the fixture repository after Cross-Model Review convergence, with a production change, no critic record and a recorded list of subprocess commands
When "_complete_post_review_gate4()" runs with a critic subprocess stub that writes a valid record and exits 0
Then the command list holds one command containing "--kind critic" that precedes every Gate 4 command
And HEAD is a commit with the subject "[DEMO] Record critic review" that changes only ".devtool/epic/demo/critic_review.json"
When "_complete_post_review_gate4()" runs again with the record current
Then no further command containing "--kind critic" is issued and no new commit is created by the critic step

Scenario: [DTRP-ST-09] [Tier C - Integration] A production fix inside the Gate 4 retry loop refreshes the critic before the next attempt
Given the runner state of DTRP-ST-08 with a current critic record, a Gate 4 verifier stub that fails its first attempt and passes its second, and a fixer stub that commits a change to "src/calc.py" between them
When "run_gate4()" runs with profile "epic"
Then no command containing "--kind critic" is issued before the first verifier dispatch
And one command containing "--kind critic" is issued after the fix commit and before the second verifier dispatch
And "run_gate4()" with profile "pr" on the same state issues no command containing "--kind critic"

Scenario: [DTRP-ST-10] [Tier C - Integration] A design changed after its pass cannot be stamped until the pass is repeated
Given a repository with an HLD and a BDD suite for "demo", Full Auto Mode armed for "demo", Gate 1 recorded and a "critic_design.json" with position "no-objection" bound to the design fingerprint
When the "## Kanban Tasks Breakdown" section of the HLD is rewritten with task links and "resume_context.py --gate 2 --epic demo --by full-auto --approved \"[FULL-AUTO] tasks locked\"" runs
Then it exits with code 0 and Gate 2 is recorded by "full-auto"
When one sentence is added to the HLD's Architecture section of that repository and the stamp runs again with the text "[FULL-AUTO] passed Principal Review"
Then it exits with code 0
Given a second repository in the same starting state where one sentence is then added to the HLD's Architecture section
When the stamp runs
Then it exits with a non-zero code, stderr contains "design changed since the design pass" and names "--kind critic --target design"
And the stamp is also refused, with stderr naming "--kind critic --target design", when the stale record is an overruled "oppose", and when the only outcome is a "DESIGN_CRITIC_MISSING" entry whose "reported_location" names another design
And in the second repository, once a "DESIGN_CRITIC_MISSING" entry whose "reported_location" is "design@" followed by the first 12 characters of the current design fingerprint is written, the stamp exits with code 0 while the stale record is still present
```

## 4. Architecture and Isolation Scenarios (AR)

```gherkin
Scenario: [DTRP-AR-01] [Tier C - Integration] The critic prompt supplies no gate result as context
Given the fixture repository with a valid feature HLD, a design spec "2026-01-01-demo-design.md" in the epic directory and a production change that adds the comment line "# see audit_epic.py" to "src/calc.py"
When "critic_review.render_prompt" is called for target "code" and for target "design"
Then outside its fenced "diff" block neither prompt contains "audit_epic", "EPIC_AUDIT", "NEGATIVE_PROOF", "review_results.md", "principal_review.md" or "Result:"
And both contain the sentence "Contract conformance and evidence quality are not your subject."
And the fenced "diff" block of the code prompt contains the diff hunk header of "src/calc.py" and the line "+# see audit_epic.py", and the prompt names the paths of the spec and the HLD
And the design prompt contains the paths of the spec, the HLD and "bdd_scenarios.md" and no fenced "diff" block

Scenario: [DTRP-AR-02] [Tier C - Integration] An explicit list is followed in order and never overrides the family rule
Given the fixture repository with a valid feature HLD, a production change, an agy pool holding "poolA", and "review.critic_priority" set to ["claude", "agy:poolA", "codex"]
And the stub provider replies "no-objection"
When the critic code pass runs with "--auto-quota"
Then exactly one provider call is made, to "agy" with the profile "poolA"
And stderr contains a notice that "claude" is skipped because its family "anthropic" is the design family
And the record has "provider" "agy", "profile" "poolA" and "family" "google"

Scenario: [DTRP-AR-03] [Tier C - Integration] The design pass leaves the first review provider alone
Given the fixture repository with a valid feature HLD, the review settings with every quota sufficient, no "critic_priority" and the stub provider replying "no-objection"
When the design pass runs with "--target design --auto-quota"
Then the only provider called is "codex" and the record has "provider" "codex"
Given the same repository with "review.provider_priority" set to ["codex", "claude", "kiro"]
When the design pass runs again with "--force"
Then it exits with code 3, no provider is called and stdout contains a line beginning "CRITIC_REVIEW: missing"

Scenario: [DTRP-AR-04] [Tier C - Integration] A design pass run by hand halts nothing
Given the fixture repository with a valid feature HLD, no Full Auto state file and the stub provider replying "oppose"
When the design pass runs with "--target design --auto-quota"
Then it exits with code 0, "critic_design.json" has "position" "oppose", no decision ledger file exists and the state envelope holds no pending decision for "demo"

Scenario: [DTRP-AR-05] [Tier C - Integration] Existing review kinds keep their stopping behaviour
Given the fixture repository prepared for a code review round and the stub provider returning exit code 0 with output that has no Verdict line
When "run_external_review.py run --kind code --epic-dir demo --base main --cli codex --no-receipt-check" runs
Then it exits with code 2, exactly one provider call is made and no "critic_review.json" exists

Scenario: [DTRP-AR-06] [Tier C - Integration] No critic state changes the audit result
Given the audit fixture epic with a production change and a passing audit
When "audit_epic.py --epic-dir demo --base main" runs with no record, with a current "no-objection" record, with a current "oppose" record, with a stale record and with "--critic-not-due"
Then all five runs exit with the same code and print the same "Result:" line
And the same holds when the quality registry sets "verification_integrity" to "report"

Scenario: [DTRP-AR-07] [Tier C - Integration] Prose stays within its caps and every new reference is linked
Given the repository at the epic head
When the documentation contract test reads the skill files
Then "skills/dev-lifecycle/SKILL.md" has at most 2500 words, "skills/dev-implementation/SKILL.md" at most 4500, "skills/full-auto-on/SKILL.md" at most 450 and contains "DESIGN_CRITIC_OPPOSE"
And "git diff --quiet main -- rules/CRITICAL_RULES.md" exits with code 0
And "critic-review.md", "design-risk-sections.md", "spec-risk-sections.md" and "critic-settings.md" are each linked from the "SKILL.md" of their skill
And "skills/dev-implementation/SKILL.md" names "critic-report" and "--kind critic", and "skills/dev-implementation/references/gate4-semantic-integrity.md" names "critic-concerns" and "critic-missing"

Scenario: [DTRP-AR-08] [Tier C - Integration] The exclusion follows the agy pool, not the host profile
Given the fixture repository with a valid feature HLD, the review settings, no "critic_priority", an agy pool holding "poolA", a stub quota fetcher that reports the agy host profile below its thresholds and "poolA" sufficient, and the stub provider replying "no-objection"
When the design pass runs with "--target design --auto-quota"
Then the only provider called is "codex"
And "run_external_review.py critic-eligibility --epic-dir demo --target design" prints the line "CRITIC_ELIGIBLE: codex design_family=anthropic order=derived"

Scenario: [DTRP-AR-09] [Tier C - Integration] A disabled pool profile does not make agy the first review provider
Given the fixture repository with a valid feature HLD, the review settings with every quota sufficient, no "critic_priority", an agy pool whose only entry "poolA" has "max_concurrent" 0, and the stub provider replying "no-objection"
When "run_external_review.py critic-eligibility --epic-dir demo --target design" runs
Then stdout contains the line "CRITIC_ELIGIBLE: agy design_family=anthropic order=derived" and the agy pool leases file is the same before and after the command
When the design pass runs with "--target design --auto-quota"
Then it exits with code 3, no provider is called, "codex" in particular is not called, and stdout contains a line beginning "CRITIC_REVIEW: missing"
```

## 5. Fault Resilience Scenarios (FR)

```gherkin
Scenario: [DTRP-FR-01] [Tier C - Integration] No eligible provider yields exit 3 and no record
Given the fixture repository with a valid feature HLD, a production change and "review.provider_priority" set to ["claude", "kiro"]
When the critic code pass runs with "--auto-quota"
Then it exits with code 3, no provider is called, no "critic_review.json" exists and stdout contains a line beginning "CRITIC_REVIEW: missing — no eligible provider"

Scenario: [DTRP-FR-02] [Tier C - Integration] An unparsable reply moves on to the next candidate
Given the fixture repository with a valid feature HLD, a production change and the review settings
And the stub provider returns for "codex" output with no fenced json block and for "agy" a reply with position "no-objection"
When the critic code pass runs with "--auto-quota"
Then it exits with code 0, the providers called are "codex" then "agy" and the record has "provider" "agy"

Scenario: [DTRP-FR-03] [Tier C - Integration] A critic that modifies the working tree is rejected
Given the fixture repository with a valid feature HLD, a production change and a stub provider whose call to "codex" appends a line to "src/calc.py" before returning a valid reply
When the critic code pass runs with "--auto-quota"
Then it exits with code 2, stderr contains "reviewer modified working tree", no "critic_review.json" exists and "agy" is not called

Scenario: [DTRP-FR-04] [Tier C - Integration] A dirty tree is refused before any call
Given the fixture repository with a valid feature HLD, a production change and an uncommitted edit to "src/calc.py"
When the critic code pass runs with "--auto-quota"
Then it exits with code 2, stderr contains "commit or stash your changes before a review" and no provider is called

Scenario: [DTRP-FR-05] [Tier C - Integration] An invalid record counts as missing
Given the audit fixture epic with a production change and a committed "critic_review.json" bound to the current code tree whose "family" is "anthropic" while the HLD's Design model is "claude-opus-5-5"
When "audit_epic.py --epic-dir demo --base main" runs
Then the "Critic" section holds a line beginning "invalid — " that names the family "anthropic" and the "HUMAN_READ_REQUIRED:" line names "critic-missing"
When the record is replaced by the text "not json" and the audit runs again
Then the "Critic" section holds a line beginning "invalid — " and the "HUMAN_READ_REQUIRED:" line names "critic-missing"

Scenario: [DTRP-FR-06] [Tier C - Integration] An unavailable pairing helper degrades to a warning
Given the refactor epic of DTRP-HP-03 and "design_risks" configured so that loading "check_code_impact.py" raises ImportError
When "design_risks.evaluate" is called and the result is rendered by readiness
Then the findings contain ("WARN", "unpinned list unavailable") and no "FAIL"
And the "DESIGN_RISKS:" line ends with "unpinned=?"

Scenario: [DTRP-FR-07] [Tier C - Integration] An exhausted explicit list never reaches a provider outside it
Given the fixture repository with a valid feature HLD, a production change, "review.critic_priority" set to ["codex"] and a stub quota fetcher that reports "codex" below its thresholds
When the critic code pass runs with "--auto-quota"
Then it exits with code 3, no provider is called, no record exists and stderr names "codex" with a quota reason and does not name "agy"

Scenario: [DTRP-FR-08] [Tier C - Integration] A missing design pass is recorded and does not halt
Given a repository with Full Auto Mode armed for "demo" and an empty decision ledger
When "apply_design_critic_outcome" is called with position None, provider None and design_sha "abc123abc123abc1"
Then it returns action "continue", Full Auto Mode is still armed and the ledger holds one record with "trigger" "DESIGN_CRITIC_MISSING" and "decided_by_persona" "rule"
And the state envelope holds no pending decision for "demo"

Scenario: [DTRP-FR-09] [Tier C - Integration] The runner reaches Gate 4 when the critic produces no record
Given the runner state of DTRP-ST-08 with a critic subprocess stub that exits 3 and writes nothing
When "_complete_post_review_gate4()" runs
Then the Gate 4 commands are still issued after the critic command and no critic commit is created
And with an audit receipt whose reasons are ["critic-missing"], "render_final_executive_report()" contains the sentence "No critic covers this code tree; read the diff as the critic would."

Scenario: [DTRP-FR-10] [Tier C - Integration] The runner stops when the critic run reports a dirty or modified tree
Given the runner state of DTRP-ST-08 with a critic subprocess stub that exits 2 and prints "reviewer modified working tree"
When "_complete_post_review_gate4()" runs
Then it returns False and no Gate 4 command is issued
And the runner state holds a halt reason containing "critic" and a pending decision of kind "blocker" is recorded for "demo"
```
