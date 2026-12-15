# BDD Scenarios: Project Charter and Back-Pressure

- **Epic**: `project_charter_backpressure`
- **Prefix**: `PCB`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)

Every scenario runs inside a pytest `tmp_path` with `HOME` and `REAL_HOME` pointing into it. Terms
used below:

- **The charter**: the file `.agents/config/charter.json` of the repository a scenario names.
- **The oss charter**: a charter with `schema_version` 1, `tier` `oss`, `load_bearing_paths`
  `["src/pay/**", "scripts/verify.sh"]`, `behaviour_doc_paths` `["skills/**/*.md"]` and
  `max_epics_awaiting_finish` 3, committed on `main` before the epic branch starts.
- **The strict charter**: the oss charter with `tier` `client-production`.
- **The fixture repository**: the design fixture of `tests/dtrp_support.py`
  (`make_design_repo`): a git repository with a base commit on `main`, the branch `epic/demo`
  checked out, and `.devtool/epic/demo/` holding the HLD `demo.md`, `bdd_scenarios.md` and the task
  mirrors `task_01_alpha.md`, `task_02_beta.md` and `task_03_gamma.md`, each with
  `review_tier: "full"` and each allowing only files marked `(new)` unless a scenario says
  otherwise. Its base commit also tracks `src/pay/ledger.py`, `scripts/verify.sh`,
  `skills/demo/SKILL.md` and `docs/guide.md`.
- **The audit fixture epic**: the audit fixture of `tests/dtrp_support.py` (`audit_fixture_epic`):
  one done task with committed evidence, for which `audit_epic.py --epic-dir demo --base main
  --critic-not-due` exits with code 0 and prints `HUMAN_READ_REQUIRED: no reasons=none`. A scenario
  that says the task "changed" a path means the task's `Allowed files` name that path and its
  commit modifies it.
- **The queue fixture**: a git repository on `main` whose `.devtool/state/gate_ledger.jsonl` holds
  one Gate 4 entry for each of the epics `alpha`, `beta` and `gamma`, and whose HLD
  `.devtool/epic/<slug>/<slug>.md` for each of them holds the line `- **Status**: Packaged`. The
  epic being opened is `demo`, which has no ledger entry unless a scenario says so. Full Auto Mode
  is not armed unless a scenario says so.
- **The back-pressure command**: `scripts/back_pressure.py`, run in the repository a scenario
  names.
- **The stop line**: `BACK_PRESSURE: status=stop awaiting=? limit=? tier=? epics=? release=none`.

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition Scenarios (ST)](#3-state-transition-scenarios-st)
- [4. Architecture and Isolation Scenarios (AR)](#4-architecture-and-isolation-scenarios-ar)
- [5. Fault Resilience Scenarios (FR)](#5-fault-resilience-scenarios-fr)

---

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [PCB-HP-01] [Tier A - Unit] A charter with only the required keys takes the defaults
Given the charter text '{"schema_version": 1, "tier": "greenfield"}'
When "project_charter.parse_charter" reads it
Then the result has tier "greenfield", empty "load_bearing_paths", empty "behaviour_doc_paths" and "max_epics_awaiting_finish" equal to 3
And "project_charter.summary" of the result is "charter: tier=greenfield load_bearing_paths=0 behaviour_doc_paths=0 max_epics_awaiting_finish=3"
And "project_charter.summary(None)" is "charter: absent"

Scenario: [PCB-HP-02] [Tier C - Integration] Readiness reports a valid charter in rule R10
Given the fixture repository with the oss charter
When "check_epic_readiness.py demo" runs
Then it exits with code 0 and stdout contains the lines "R10 PASS" and "R10 NOTE charter: tier=oss load_bearing_paths=2 behaviour_doc_paths=1 max_epics_awaiting_finish=3"
And both lines come after the line "R9 PASS" and before the line that begins "DESIGN_RISKS:"
And the last stdout line is "Result: 0 FAIL, 0 WARN — PASS"

Scenario: [PCB-HP-03] [Tier C - Integration] A full-tier task may edit a load-bearing path
Given the fixture repository with the oss charter, where "task_02_beta.md" has review_tier "full" and its Allowed files name "src/pay/ledger.py"
When "check_epic_readiness.py demo" runs
Then stdout contains "R10 PASS" and no line that begins "R10 FAIL"

Scenario: [PCB-HP-04] [Tier C - Integration] The audit lists a changed load-bearing path and raises the reason code
Given the audit fixture epic with the oss charter, whose task changed "src/pay/ledger.py"
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then it exits with code 0 and prints "Result: PASS"
And the "Load-bearing paths" section holds one item that ends with " src/pay/ledger.py" and begins with the short SHA of the commit that changed it
And stdout contains the line "HUMAN_READ_REQUIRED: yes reasons=load-bearing-path"
And "build/quality/epic_audit.json" has "reasons" equal to ["load-bearing-path"] and "load_bearing" equal to ["src/pay/ledger.py"]

Scenario: [PCB-HP-05] [Tier C - Integration] A declared behaviour document makes the critic required
Given the audit fixture epic with the oss charter, whose task changed only "skills/demo/SKILL.md"
When "critic_review.production_paths_changed" runs for the merge base of "main" and "HEAD"
Then it returns ["skills/demo/SKILL.md"]
When "audit_epic.py --epic-dir demo --base main" runs
Then the "Critic" section holds the line "missing — required: 1 production paths changed" and the "HUMAN_READ_REQUIRED:" line names "critic-missing"

Scenario: [PCB-HP-06] [Tier C - Integration] A queue below the limit is ok
Given the queue fixture with the oss charter, where the HLD of "gamma" says "- **Status**: Done"
When the back-pressure command runs with "--epic demo"
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=ok awaiting=2 limit=3 tier=oss epics=alpha,beta release=none"

Scenario: [PCB-HP-07] [Tier C - Integration] A full queue warns on a lenient tier
Given the queue fixture with the oss charter
When the back-pressure command runs with "--epic demo"
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=oss epics=alpha,beta,gamma release=none"

Scenario: [PCB-HP-08] [Tier C - Integration] A full queue stops on the strict tier
Given the queue fixture with the strict charter
When the back-pressure command runs with "--epic demo"
Then it exits with code 2 and stdout is exactly the line "BACK_PRESSURE: status=stop awaiting=3 limit=3 tier=client-production epics=alpha,beta,gamma release=none"

Scenario: [PCB-HP-09] [Tier C - Integration] Role 1.0 releases a stop for one epic
Given the queue fixture with the strict charter
When the back-pressure command runs with "--epic demo --release --confirm-text 'Proceed with demo'"
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=client-production epics=alpha,beta,gamma release=recorded"
And ".devtool/state/back_pressure_releases.jsonl" holds one JSON line with "epic" "demo", "awaiting" ["alpha", "beta", "gamma"] and "confirm_text" "Proceed with demo"
When the back-pressure command runs again with "--epic demo"
Then it exits with code 0 and prints the same line

Scenario: [PCB-HP-10] [Tier C - Integration] The runner's Gate 5 report names the load-bearing paths
Given a runner on the fixture repository and a current "build/quality/epic_audit.json" with "human_read" true, "reasons" ["load-bearing-path"] and "load_bearing" ["scripts/verify.sh", "src/pay/ledger.py"]
When "render_final_executive_report" runs
Then the report contains the line "HUMAN_READ_REQUIRED: yes reasons=load-bearing-path"
And the next non-blank lines are "This epic changed load-bearing paths; read these diffs line by line:", "- scripts/verify.sh" and "- src/pay/ledger.py"
When the receipt is still current and its "head_sha" names an earlier commit than HEAD
Then the report also contains a line that begins "Load-bearing paths: commits after the audit at "

Scenario: [PCB-HP-11] [Tier C - Integration] The kit's own charter and the template are valid
Given the files ".agents/config/charter.json" and "templates/charter.json" of the kit repository
When "project_charter.parse_charter" reads each of them
Then the kit charter has tier "oss", "max_epics_awaiting_finish" 3, the load-bearing globs "rules/**", ".agents/**", "hooks/**", "hooks.json", "plugin.json", ".claude-plugin/**", ".codex-plugin/**" and "scripts/verify.sh", and the behaviour globs "skills/**/*.md" and "rules/**/*.md"
And every glob of the kit charter matches at least one path of "git ls-files"
And the template has tier "greenfield" and two empty lists

Scenario: [PCB-HP-12] [Tier C - Integration] A load-bearing change is carried from readiness to the Gate 5 report
Given the fixture repository with the oss charter, where "task_02_beta.md" has no review_tier and its Allowed files name "src/pay/ledger.py"
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R10 FAIL task_02_beta: may edit load-bearing path src/pay/ledger.py and is not review_tier \"full\""
Given the audit fixture epic with the oss charter, whose task changed "src/pay/ledger.py"
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs and a runner on that worktree renders its final executive report
Then the audit prints "HUMAN_READ_REQUIRED: yes reasons=load-bearing-path" and the report holds the same line followed by the sentence "This epic changed load-bearing paths; read these diffs line by line:" and "- src/pay/ledger.py"

Scenario: [PCB-HP-13] [Tier C - Integration] The wrapper exposes the back-pressure command
Given the queue fixture with the oss charter
When "bin/d3nexus back-pressure --epic demo" runs with the queue fixture as its working directory
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=oss epics=alpha,beta,gamma release=none"

Scenario: [PCB-HP-14] [Tier C - Integration] The unified Gate 5 report names the load-bearing paths of each epic
Given a summary of one queue epic whose worktree holds a current "build/quality/epic_audit.json" with "load_bearing" ["scripts/verify.sh", "src/pay/ledger.py"]
When "render_unified_gate5_report" runs for that summary
Then the report contains the line "This epic changed load-bearing paths; read these diffs line by line:" followed by "- scripts/verify.sh" and "- src/pay/ledger.py"
When the receipt holds an empty "load_bearing" list
Then the report does not contain "This epic changed load-bearing paths"
When the worktree holds no "build/quality/epic_audit.json"
Then the report contains the line "Load-bearing paths: unknown (no current audit receipt)"
```

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [PCB-EC-01] [Tier A - Unit] Each invalid charter is rejected with one message
Given each charter text of this table
  | text | message |
  | not json | charter is not valid JSON |
  | [] | charter is not an object |
  | {"schema_version": 1} | missing key 'tier' |
  | {"schema_version": 1, "tier": "oss", "load_bearing_path": []} | unknown key 'load_bearing_path' |
  | {"schema_version": 1, "tier": "oss", "load_bearing_paths": "src/**"} | key 'load_bearing_paths' has the wrong type |
  | {"schema_version": 1, "tier": "oss", "max_epics_awaiting_finish": true} | key 'max_epics_awaiting_finish' has the wrong type |
  | {"schema_version": 2, "tier": "oss"} | schema_version must be 1 |
  | {"schema_version": 1, "tier": "prod"} | tier 'prod' is not one of revival, greenfield, oss, client-production |
  | {"schema_version": 1, "tier": "oss", "max_epics_awaiting_finish": 0} | max_epics_awaiting_finish must be at least 1 |
  | {"schema_version": 1, "tier": "oss", "load_bearing_paths": [""]} | 'load_bearing_paths' holds an empty glob |
  | {"schema_version": 1, "tier": "oss", "behaviour_doc_paths": ["/etc/**"]} | 'behaviour_doc_paths' holds an absolute glob: /etc/** |
When "project_charter.parse_charter" reads the text
Then it raises "CharterError" whose message equals the message of the row

Scenario: [PCB-EC-02] [Tier A - Unit] Load-bearing matching follows the glob dialect and always includes the charter file
Given the oss charter with the extra load-bearing glob "**/*.sql"
When "project_charter.is_load_bearing" is asked about each path
Then it is true for "src/pay/ledger.py", "src/pay/a/b.py", "scripts/verify.sh", "db/x.sql", "x.sql" and ".agents/config/charter.json"
And it is false for "src/payments.py", "scripts/verify.sh.bak" and "docs/guide.md"
And with the charter None it is false for every one of those paths, ".agents/config/charter.json" included

Scenario: [PCB-EC-03] [Tier A - Unit] The production classifier separates code, declared documents and plain documents
Given the oss charter with the extra behaviour glob "requirements.txt" and a test predicate that is true only for "tests/test_a.py"
When "project_charter.is_production_path" is asked about each path
Then it is true for "src/a.py", "skills/x/SKILL.md", "skills/x/references/y.md" and "requirements.txt"
And it is false for "docs/guide.md", "CHANGELOG.md", "skills/x/SKILL.vi.md", ".devtool/epic/x/a.py", "tests/test_a.py" and "notes.txt"
And with the charter None it is true for "src/a.py" and false for "skills/x/SKILL.md" and "requirements.txt"

Scenario: [PCB-EC-04] [Tier C - Integration] A task below the full tier that may edit a load-bearing path fails R10 in every entry form
Given the fixture repository with the oss charter, where "task_02_beta.md" has no review_tier line
When its Allowed files name, in turn, "src/pay/ledger.py", the glob "src/pay/*.py", the new file "src/pay/refund.py (new)" and ".agents/config/charter.json", and "check_epic_readiness.py demo" runs each time
Then each run exits with code 1
And stdout holds, in turn, a line "R10 FAIL task_02_beta: may edit load-bearing path <path> and is not review_tier \"full\"" with <path> equal to "src/pay/ledger.py", "src/pay/ledger.py", "src/pay/refund.py" and ".agents/config/charter.json"

Scenario: [PCB-EC-05] [Tier C - Integration] A glob that matches no tracked file is a warning
Given the fixture repository with the oss charter extended by the load-bearing glob "db/migrations/**"
When "check_epic_readiness.py demo" runs
Then it exits with code 0, stdout contains "R10 WARN charter: glob matches no tracked file: db/migrations/**" and the last line is "Result: 0 FAIL, 1 WARN — PASS"

Scenario: [PCB-EC-06] [Tier C - Integration] Removing a glob inside the epic does not hide the change
Given the audit fixture epic with the oss charter on "main", whose task changed the charter so that "load_bearing_paths" no longer holds "src/pay/**" and changed "src/pay/ledger.py"
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then the "Load-bearing paths" section holds an item ending with " .agents/config/charter.json" and an item ending with " src/pay/ledger.py"
And "build/quality/epic_audit.json" has "load_bearing" equal to [".agents/config/charter.json", "src/pay/ledger.py"]

Scenario: [PCB-EC-07] [Tier C - Integration] Without a charter the audit says so and adds no code
Given the audit fixture epic with no charter on "main" or on the epic branch, whose task changed "src/pay/ledger.py"
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then the "Load-bearing paths" section holds exactly the item "charter absent"
And stdout contains "HUMAN_READ_REQUIRED: no reasons=none" and "build/quality/epic_audit.json" has "load_bearing" equal to []

Scenario: [PCB-EC-08] [Tier C - Integration] The count skips revoked, landed and opening epics and keeps an epic with no HLD
Given the queue fixture with the oss charter and these further ledger entries: a Gate 4 revocation for "beta" after its approval, a Gate 4 entry for "delta" whose HLD says "- **Status**: done — released", a Gate 4 entry for "ghost" that has no epic directory, a Gate 4 entry for "eps-ilon" whose directory is "eps_ilon" with the Status "Packaged", a Gate 4 entry for "the_ta" followed by a Gate 4 revocation for "the-ta" where the HLD of "the_ta" says "- **Status**: Packaged", a Gate 4 entry for "kappa" whose HLD says "**Status:** `Done`", and a Gate 4 entry for "demo"
When the back-pressure command runs with "--epic demo"
Then stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=4 limit=3 tier=oss epics=alpha,eps-ilon,gamma,ghost release=none"

Scenario: [PCB-EC-09] [Tier C - Integration] Without a charter the defaults apply and the tier is none
Given the queue fixture with no charter
When the back-pressure command runs with "--epic demo"
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=none epics=alpha,beta,gamma release=none"
Given a git repository with no charter and no gate ledger
When the back-pressure command runs with "--epic demo"
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=ok awaiting=0 limit=3 tier=none epics=none release=none"

Scenario: [PCB-EC-10] [Tier C - Integration] Without a charter readiness passes R10 and says the charter is absent
Given the fixture repository with no charter, where "task_02_beta.md" has no review_tier line and its Allowed files name "src/pay/ledger.py"
When "check_epic_readiness.py demo" runs
Then stdout contains the lines "R10 PASS" and "R10 NOTE charter: absent" and no line that begins "R10 FAIL"

Scenario: [PCB-EC-11] [Tier A - Unit] An Allowed files glob is resolved with the matcher that enforces it
Given the tracked files "hooks.json" and "src/pay/ledger.py" and a charter whose "load_bearing_paths" is ["hooks.json", "src/pay/**"]
When "first_load_bearing" runs for the single entry "**/*.json" that is not marked new
Then it returns "hooks.json"
When it runs for the single entry "src/*" that is not marked new
Then it returns None

Scenario: [PCB-EC-12] [Tier C - Integration] A load-bearing change made in a merge resolution is still listed
Given the audit fixture epic with the oss charter, where "scripts/verify.sh" was changed only in the resolution of a merge commit on the epic branch
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then the "Load-bearing paths" section holds the item "(merge) scripts/verify.sh" and the "HUMAN_READ_REQUIRED:" line names "load-bearing-path"
```

## 3. State Transition Scenarios (ST)

```gherkin
Scenario: [PCB-ST-01] [Tier C - Integration] Landing an epic frees a place in the queue
Given the queue fixture with the strict charter, for which the back-pressure command with "--epic demo" exits with code 2
When the HLD of "alpha" on "main" changes to "- **Status**: Done" and the command runs again
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=ok awaiting=2 limit=3 tier=client-production epics=beta,gamma release=none"

Scenario: [PCB-ST-02] [Tier C - Integration] A release stops matching when another epic joins the queue
Given the queue fixture with the strict charter and a release recorded for "demo" while "alpha", "beta" and "gamma" waited
When the ledger gains a Gate 4 entry for "zeta", whose HLD says "- **Status**: Packaged", and the back-pressure command runs with "--epic demo"
Then it exits with code 2 and stdout is exactly the line "BACK_PRESSURE: status=stop awaiting=4 limit=3 tier=client-production epics=alpha,beta,gamma,zeta release=none"

Scenario: [PCB-ST-03] [Tier C - Integration] A release is refused when the queue is not full
Given the queue fixture with the oss charter, where the HLD of "gamma" says "- **Status**: Done"
When the back-pressure command runs with "--epic demo --release --confirm-text 'Proceed'"
Then it exits with code 2, stderr contains "nothing to release" and ".devtool/state/back_pressure_releases.jsonl" does not exist
When the command runs with "--epic demo --release" and no "--confirm-text" on the queue fixture with the strict charter
Then it exits with code 2, stderr contains "--confirm-text" and the release file does not exist

Scenario: [PCB-ST-04] [Tier C - Integration] Arming Full Auto turns a warning into a stop
Given the queue fixture with the oss charter, for which the back-pressure command with "--epic demo" prints "status=warn"
When Full Auto Mode is armed for "demo" and the command runs again
Then it exits with code 2 and stdout is exactly the line "BACK_PRESSURE: status=stop awaiting=3 limit=3 tier=oss epics=alpha,beta,gamma release=none"

Scenario: [PCB-ST-05] [Tier C - Integration] The runner checks the queue once per epic
Given a runner whose state is in the stage "implementation" with "back_pressure_checked" false, a back-pressure evaluation that returns the status "warn", and a stubbed "step_implementation" that returns true
When the runner runs
Then stdout contains one line that begins "BACK_PRESSURE: status=warn", "step_implementation" was called once and the saved state has "back_pressure_checked" true
When the runner runs again with that state
Then the back-pressure evaluation is not called a second time

Scenario: [PCB-ST-06] [Tier C - Integration] A stop halts the runner before Stage 3
Given a runner whose state is in the stage "implementation" with "back_pressure_checked" false and a back-pressure evaluation that returns the status "stop"
When the runner runs
Then it returns 1, "step_implementation" was not called, the halt reason is "BACK_PRESSURE_STOP" and the saved state has the stage "implementation" and "back_pressure_checked" false
And the pending decision of "demo" has the kind "blocker" and a reason that names "--release"
When the back-pressure evaluation then returns the status "warn" without a release and the runner runs again with that state
Then it returns 1 and "step_implementation" was not called
When the evaluation returns the status "warn" with a recorded release and the runner runs again
Then "step_implementation" is called once, the saved state has no halt reason and "demo" has no pending decision

Scenario: [PCB-ST-07] [Tier C - Integration] A runner state written before this epic loads with the check pending
Given a runner state file that holds no key "back_pressure_checked"
When the runner loads it
Then the loaded state has "back_pressure_checked" false

Scenario: [PCB-ST-08] [Tier C - Integration] An epic may repair a broken charter
Given the audit fixture epic whose charter on "main" is the text "not json" and whose task replaced it with the oss charter
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then it exits with code 0, the "Load-bearing paths" section holds an item ending with " .agents/config/charter.json" and the "HUMAN_READ_REQUIRED:" line names "load-bearing-path"
When a task instead deletes that broken charter on the epic branch
Then it exits with code 0, the "Load-bearing paths" section holds an item ending with " .agents/config/charter.json", "build/quality/epic_audit.json" has "load_bearing" equal to [".agents/config/charter.json"], and the "HUMAN_READ_REQUIRED:" line names "load-bearing-path"

Scenario: [PCB-ST-09] [Tier C - Integration] A release recorded after a halt lets the re-armed run pass
Given the queue fixture with the oss charter and Full Auto Mode not armed
When the back-pressure command runs with "--epic demo --release --confirm-text 'Proceed with demo'"
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=oss epics=alpha,beta,gamma release=recorded"
When Full Auto Mode is armed for "demo" and the command runs with "--epic demo"
Then it exits with code 0 and prints the same line
Given the queue fixture with the strict charter and a release recorded with "--epic my-epic"
When the back-pressure command runs with "--epic my_epic"
Then stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=client-production epics=alpha,beta,gamma release=recorded"

Scenario: [PCB-ST-10] [Tier C - Integration] An expired Full Auto window halts before the queue is checked
Given a runner whose state is in the stage "implementation" with "back_pressure_checked" false and whose Full Auto TTL check halts
When the runner runs
Then it returns 1, the back-pressure evaluation was not called and the saved state has "back_pressure_checked" false
```

## 4. Architecture and Isolation Scenarios (AR)

```gherkin
Scenario: [PCB-AR-01] [Tier C - Integration] Without the behaviour key the classification is the one of 1.45.0
Given the audit fixture epic with no charter, whose task changed "skills/demo/SKILL.md" and "src/calc.py"
When "critic_review.production_paths_changed" runs for the merge base of "main" and "HEAD"
Then it returns ["src/calc.py"]
Given the same epic with a charter whose "behaviour_doc_paths" is empty
When the function runs again
Then it returns ["src/calc.py"]

Scenario: [PCB-AR-02] [Tier C - Integration] The load-bearing section changes neither the result nor the exit code, and needs no critic
Given the audit fixture epic with the oss charter and a passing audit
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs once with a task that changed "src/pay/ledger.py" and once with a task that changed only "src/calc.py"
Then both runs exit with the same code and print the same "Result:" line
And the same holds when the quality registry sets "verification_integrity" to "report"
And the first run prints "load-bearing-path" although no critic record exists

Scenario: [PCB-AR-03] [Tier C - Integration] The new code follows the integrity codes and precedes the critic code
Given the audit fixture epic with the oss charter, whose task changed "src/pay/ledger.py" and a protected path outside ".devtool/", with no critic record
When "audit_epic.py --epic-dir demo --base main" runs
Then stdout contains the line "HUMAN_READ_REQUIRED: yes reasons=protected-paths-changed,load-bearing-path,critic-missing"
And the "###" headings appear in the order "Gate 5 items", "Load-bearing paths", "Critic"

Scenario: [PCB-AR-04] [Tier C - Integration] The negative proof keeps treating a declared document as documentation
Given the audit fixture epic with the oss charter, whose task changed only "skills/demo/SKILL.md", and a proof receipt whose row for that task is "EXEMPT" and whose revert set holds "skills/demo/SKILL.md"
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then the "HUMAN_READ_REQUIRED:" line does not name "unproven-production-change"

Scenario: [PCB-AR-05] [Tier C - Integration] Full Auto cannot stamp Gate 2 of a load-bearing epic on the strict tier
Given the fixture repository with the strict charter, Full Auto Mode armed for "demo", a design pass outcome on record for the current design, and "task_02_beta.md" allowing "src/pay/ledger.py"
When "resume_context.py --gate 2 --epic demo --approved '[FULL-AUTO] Design approved' --by full-auto" runs
Then it exits with a non-zero code, prints "Gate 2 --by full-auto refused: tier client-production and load-bearing paths in task_02_beta; Role 1.0 stamps Gate 2 for this epic" and the gate ledger holds no Gate 2 entry for "demo"
When "resume_context.py --gate 2 --epic demo --approved 'Design approved' --by developer" runs
Then it exits with code 0 and the gate ledger holds a Gate 2 entry for "demo"
Given the same repository with the oss charter in place of the strict charter
When "resume_context.py --gate 2 --epic demo --approved '[FULL-AUTO] Design approved' --by full-auto" runs
Then it exits with code 0

Scenario: [PCB-AR-06] [Tier C - Integration] Oracle ordering sees a declared document as production
Given the fixture repository with a refactor HLD whose oracle task is "task_01_alpha.md", where "task_03_gamma.md" allows the existing file "skills/demo/SKILL.md" and is not blocked by "task_01_alpha.md"
When "check_epic_readiness.py demo" runs with the oss charter
Then stdout contains "R9 FAIL task_03_gamma edits existing production code and is not blocked by oracle task task_01_alpha"
And stdout contains no line with "unpinned: skills/demo/SKILL.md"
When it runs with no charter
Then stdout contains no line with "task_03_gamma edits existing production code"
Given the same repository, where "task_03_gamma.md" allows "skills/*" in place of the file
When "check_epic_readiness.py demo" runs with the oss charter
Then stdout contains no line with "task_03_gamma edits existing production code"

Scenario: [PCB-AR-07] [Tier C - Integration] The lifecycle prose points every role at the charter page
Given the kit repository at HEAD
When the documentation contract test reads the reference pages
Then "skills/dev-lifecycle/references/project-charter.md" exists and names each of "tier", "load_bearing_paths", "behaviour_doc_paths", "max_epics_awaiting_finish", "BACK_PRESSURE:" and "--release"
And each of "skills/dev-designer/references/design-risk-sections.md", "skills/dev-designer/references/task-template-examples.md", "skills/dev-implementation/references/entry-point-and-resume.md", "skills/dev-implementation/references/gate4-semantic-integrity.md" and "skills/full-auto-on/arbiter-and-queue-protocol.md" links to that page
And "skills/dev-implementation/references/gate4-semantic-integrity.md" holds the code "load-bearing-path"
And "CHANGELOG.md" holds the text "BACK_PRESSURE"
And "skills/full-auto-on/arbiter-and-queue-protocol.md" holds the text "BACK_PRESSURE_STOP"

Scenario: [PCB-AR-08] [Tier A - Unit] The charter module's glob matcher equals the task-contract matcher
Given a table of at least twelve pattern and path pairs that covers "**/", "**", "*", "?" and literal text
When each pair is given to the charter module's matcher and to "task_contract.path_matches"
Then the two answers are equal for every pair

Scenario: [PCB-AR-09] [Tier C - Integration] The back-pressure command reads and never writes the ledger
Given the queue fixture with the strict charter
When the back-pressure command runs with "--epic demo"
Then the bytes of ".devtool/state/gate_ledger.jsonl" and of ".devtool/GATE_LEDGER.md", if present, are unchanged, no pending decision file is created and stderr holds no "BACK_PRESSURE:" line
Given a git repository with the oss charter and the HLDs of the queue fixture, whose ".devtool/GATE_LEDGER.md" holds Gate 4 rows for "alpha", "beta" and "gamma" and which has no ".devtool/state/gate_ledger.jsonl"
When the back-pressure command runs with "--epic demo"
Then stdout begins "BACK_PRESSURE: status=warn awaiting=3" and ".devtool/state/gate_ledger.jsonl" still does not exist
Given the queue fixture with the oss charter, whose ".devtool/GATE_LEDGER.md" holds a Gate 4 row for "zeta" that the jsonl file lacks, where the HLD of "zeta" says "- **Status**: Packaged"
When the back-pressure command runs with "--epic demo"
Then stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=4 limit=3 tier=oss epics=alpha,beta,gamma,zeta release=none" and the bytes of both ledger files are unchanged
```

## 5. Fault Resilience Scenarios (FR)

```gherkin
Scenario: [PCB-FR-01] [Tier C - Integration] An invalid charter fails readiness
Given the fixture repository whose charter holds the unknown key "load_bearing_path"
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R10 FAIL charter: unknown key 'load_bearing_path'"

Scenario: [PCB-FR-02] [Tier C - Integration] An invalid charter at HEAD stops the audit
Given the audit fixture epic with the oss charter on "main", whose task replaced the charter with the text "not json"
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then it exits with code 2, stderr contains "error: charter: charter is not valid JSON" and stdout holds no "Result:" line

Scenario: [PCB-FR-03] [Tier C - Integration] An invalid charter stops the queue check and cannot be released
Given the queue fixture whose charter is the text "not json"
When the back-pressure command runs with "--epic demo"
Then it exits with code 2, stdout is exactly the stop line and stderr contains "charter is not valid JSON"
When it runs with "--epic demo --release --confirm-text 'Proceed'"
Then it exits with code 2, stdout is exactly the stop line and ".devtool/state/back_pressure_releases.jsonl" does not exist

Scenario: [PCB-FR-04] [Tier C - Integration] A malformed ledger line stops the queue check
Given the queue fixture with the oss charter, whose ledger file has the text "not json" as its third line
When the back-pressure command runs with "--epic demo"
Then it exits with code 2, stdout is exactly the stop line and stderr contains "gate ledger: line 3 is not a JSON object"
Given the queue fixture with the strict charter, whose ".devtool/state/back_pressure_releases.jsonl" has the text "not json" as its first line
When the back-pressure command runs with "--epic demo"
Then it exits with code 2, stdout is exactly the stop line and stderr contains "releases: line 1 is not a JSON object"
Given a git repository with the oss charter whose only ledger is ".devtool/GATE_LEDGER.md", in which one data row has the gate "four"
When the back-pressure command runs with "--epic demo"
Then it exits with code 2, stdout is exactly the stop line and stderr contains "gate ledger: GATE_LEDGER.md holds a row that cannot be read"
Given the queue fixture with the oss charter, whose ledger file has a fourth line that is a JSON object without a "gate"
When the back-pressure command runs with "--epic demo"
Then it exits with code 2 and stderr contains "gate ledger: line 4 lacks a valid epic or gate"

Scenario: [PCB-FR-05] [Tier C - Integration] An invalid charter refuses the Full Auto stamp
Given the fixture repository whose charter is the text "not json", Full Auto Mode armed for "demo" and a design pass outcome on record for the current design
When "resume_context.py --gate 2 --epic demo --approved '[FULL-AUTO] Design approved' --by full-auto" runs
Then it exits with a non-zero code and prints "Gate 2 --by full-auto refused: charter: charter is not valid JSON"

Scenario: [PCB-FR-06] [Tier C - Integration] An invalid charter reaches the critic and R9 as an error, never as defaults
Given the audit fixture epic whose charter at HEAD is the text "not json"
When "critic_review.production_paths_changed" runs for the merge base of "main" and "HEAD"
Then it raises "RuntimeError" whose message begins "charter: "
Given the fixture repository with a refactor HLD whose charter is the text "not json"
When "check_epic_readiness.py demo" runs
Then stdout contains "R9 FAIL charter: charter is not valid JSON"

Scenario: [PCB-FR-07] [Tier C - Integration] Outside a git repository the queue check stops
Given a directory that is not a git repository
When the back-pressure command runs there with "--epic demo"
Then it exits with code 2, stdout is exactly the stop line and stderr contains "not inside a git repository"

Scenario: [PCB-FR-08] [Tier C - Integration] A failing evaluation stops the runner
Given a runner whose state is in the stage "implementation" with "back_pressure_checked" false and a back-pressure evaluation that raises "OSError"
When the runner runs
Then it returns 1, "step_implementation" was not called and the halt reason is "BACK_PRESSURE_STOP"

Scenario: [PCB-FR-09] [Tier C - Integration] Reading the charter at a git ref distinguishes absent from unreadable
Given a git repository whose commit "A" has no charter and whose commit "B" adds the oss charter
When "project_charter.load_charter" reads the ref of "A", the ref of "B" and the ref "no-such-ref"
Then it returns None for "A", a charter with tier "oss" for "B" and raises "CharterError" for "no-such-ref"

Scenario: [PCB-FR-10] [Tier C - Integration] An error stop reaches the halt with its reason and without the release advice
Given a runner whose state is in the stage "implementation" with "back_pressure_checked" false and a back-pressure evaluation that returns the status "stop" with the error "charter is not valid JSON"
When the runner runs
Then it returns 1 and the reason of the pending decision of "demo" contains "charter is not valid JSON" and does not contain "--release"

Scenario: [PCB-FR-11] [Tier C - Integration] The runner records a gate in a repository that has no scripts directory of its own
Given a runner on the fixture repository, which holds no "scripts/resume_context.py", has a committed ".devtool/GATE_LEDGER.md" with one Gate 4 row for "alpha", no ".devtool/state/gate_ledger.jsonl" and a clean tree
When "sync_gate_ledger" runs for gate 4 with the text "Gate 4 passed"
Then it returns true, ".devtool/state/gate_ledger.jsonl" of the repository holds the Gate 4 row of "alpha" and a Gate 4 entry for "demo", and "git status --porcelain" prints nothing there

Scenario: [PCB-FR-12] [Tier C - Integration] A Gate 4 that cannot be recorded halts the runner
Given a runner at the point where Gate 4 has passed and a "sync_gate_ledger" that returns false
When the runner completes Gate 4, on the verification path and on the fast path
Then each run halts with the reason "GATE_LEDGER_SYNC_FAILED" and the pending decision of "demo" has the kind "blocker"
```
