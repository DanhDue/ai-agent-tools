# Full Auto Mode Skill Pair and Role 2.1 Circuit-Breaker Arbiter — Adversarial BDD Scenarios

- **Epic**: `full_auto_mode_skills`
- **Prefix**: `FAM`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)

## Table of Contents

- [Dimension 1 Happy Path Scenarios](#dimension-1-happy-path-scenarios)
- [Dimension 2 Edge Cases and Boundary Conditions](#dimension-2-edge-cases-and-boundary-conditions)
- [Dimension 3 State Transitions and Idempotency](#dimension-3-state-transitions-and-idempotency)
- [Dimension 4 Architecture Isolation and Zero-Bloat Boundaries](#dimension-4-architecture-isolation-and-zero-bloat-boundaries)
- [Dimension 5 Fault Resilience and Fail-Closed Contract Guards](#dimension-5-fault-resilience-and-fail-closed-contract-guards)

## Dimension 1 Happy Path Scenarios

```gherkin
Scenario: [FAM-HP-01] [Tier C - Integration] Arming Full Auto Mode resolves primary repo state across linked worktrees and records monotonic Role 2.1 decisions
Given a Git repository with primary checkout root and a linked epic worktree at ".worktrees/playlist_core" on branch "epic/playlist-core"
When "d3nexus full-auto on --epics playlist-core,album-playback --base main --for 12" runs from the primary root and "d3nexus full-auto log-decision --epic playlist-core" runs twice from inside ".worktrees/playlist_core" with Role 2.1 payloads followed by "bind-sha" on "FAD-01" with commit "a1b2c3d4"
Then "<primary_root>/.devtool/state/full_auto_mode.json" has armed equal to True and target_epics equal to ["playlist-core", "album-playback"] while ".worktrees/playlist_core" has zero untracked git-dirty tracked files
And "<primary_root>/.devtool/state/full_auto_decisions.playlist-core.jsonl" contains two records with decision_id values "FAD-01" (applied_commit_sha "a1b2c3d4") and "FAD-02", and "render-report --epics playlist-core" outputs a Markdown section titled "## Autonomous Circuit-Breaker Decisions" containing both FAD IDs and Role 2.1 rationales

Scenario: [FAM-HP-02] [Tier C - Integration] Armed lifecycle stamps Gate 1 and Gate 2 with --by full-auto, prefixes heartbeats, and unlocks Gate-4-certified stacked prerequisites
Given Full Auto Mode is armed for target_epics ["playlist-core", "album-playback"] where "playlist_core" has an approved spec file on disk and a linked worktree ".worktrees/playlist_core" on branch "epic/playlist-core" with all tasks status "done" and "build/quality/gate4_receipt.json" certified with profile "epic", verdict "PASS", gate4_complete True, and repository_sha matching HEAD of ".worktrees/playlist_core"
When "resume_context.py --gate 1 --epic playlist-core --by full-auto --approved '[FULL-AUTO] Spec verified'" and "resume_context.py --state --epic playlist-core --status 'Implementing Wave 1'" run, followed by "sync_task_status.py check-prereqs album_playback --allow-gate4-worktree" for dependent epic "album_playback" ("Depends on epic: playlist_core")
Then GATE_LEDGER.md records Gate 1 for "playlist-core" approved by "full-auto", the heartbeat status for "playlist-core" equals "[FULL-AUTO] Implementing Wave 1", and "check-prereqs album_playback --allow-gate4-worktree" exits 0 printing "0 unfinished prerequisites"

Scenario: [FAM-HP-03] [Tier C - Integration] Armed lifecycle_runner dispatches Role 2.1 Arbiter on soft Circuit Breakers, applies the selected plan, and embeds decisions in Gate 5 report
Given an armed "lifecycle_runner.py" execution on epic "playlist-core" where Cross-Model Review Round 1 reports a high-risk "Debatable" trade-off finding on "src/queue.py:44"
When Role 2.1 fix-planner runs with the Arbiter contract and returns status "PLANNED" with 2 evaluated options, selected_option "B", rationale "Preserves Tier-1 queue ordering invariant", and plan_markdown, followed by Role 2.3 review-fixer committing fix SHA "deadbeef" and Round 2 returning AUTO_PASS_CLEAN with Gate 4 PASS
Then the runner does not halt at Round 1, persists "FAD-01" with applied_commit_sha "deadbeef" in "full_auto_decisions.playlist-core.jsonl", writes ".devtool/epic/playlist-core/fix_plan_round1.md", transitions to "awaiting_finish", auto-disarms Full Auto Mode with disarmed_reason "gate5_reached", and includes "FAD-01" and "Preserves Tier-1 queue ordering invariant" in render_final_executive_report()

Scenario: [FAM-HP-04] [Tier C - Integration] End-to-end multi-epic stacked queue completes both epics to Gate 4, auto-disarms once, and renders Unified Gate 5 landing order
Given Full Auto Mode is armed for ordered target_epics ["playlist-core", "album-playback"] where "album_playback" declares "Depends on epic: playlist_core"
When "playlist-core" completes Stage 3, Role 2.1 arbitrates one first-occurrence FIX_LOOP via root-cause pivot, passes Gate 4 on branch "epic/playlist-core", registers "complete-epic --epic playlist-core --stacked-child album-playback --stacked-base epic/playlist-core", and "album-playback" branches stacked off "epic/playlist-core", passes Gate 4 against "--base-ref epic/playlist-core", and runs "complete-epic --epic album-playback"
Then Full Auto Mode remains armed after "playlist-core" finishes ("completed_epics": ["playlist-core"]), auto-disarms with disarmed_reason "gate5_reached" immediately when "album-playback" finishes, leaves "main" unmerged with zero unauthorized pushes, and renders a Unified Gate 5 report containing topological landing order "epic/playlist-core -> epic/album-playback" plus all Role 2.1 "FAD-01" audit details
```

## Dimension 2 Edge Cases and Boundary Conditions

```gherkin
Scenario: [FAM-EC-01] [Tier C - Integration] Line-shifted FIX_LOOP on the same function maps to the identical pivot_key and triggers PIVOT_EXHAUSTED_FIX_LOOP on the second repeat
Given a Python module "src/playlist/queue_reducer.py" defining function "def reduce_shuffle_queue(" spanning lines 120 to 190, and Round 2 recorded 1 Root-Cause Pivot at reported_location "src/playlist/queue_reducer.py:142"
When Round 2 edits insert 26 lines above line 142 so Round 3 reports "[INCOMPLETE_FIX]" at shifted reported_location "src/playlist/queue_reducer.py:168" inside "reduce_shuffle_queue" (and a non-symbol Markdown file "docs/spec.md:10" vs "docs/spec.md:45" with category "CONTRACT_SCHEMA_VIOLATION")
Then compute_pivot_key resolves both Round 2 and Round 3 Python targets to "src/playlist/queue_reducer.py::reduce_shuffle_queue" (and both Markdown targets to "docs/spec.md::CONTRACT_SCHEMA_VIOLATION"), and record_pivot_attempt returns (False, 1) triggering PIVOT_EXHAUSTED_FIX_LOOP

Scenario: [FAM-EC-02] [Tier C - Integration] Stage 1 wildcard bootstrap blocks Gate 1 stamping and cross-epic leakage until bind-epic locks the concrete slug
Given Full Auto Mode is armed via "d3nexus full-auto on --stage1-bootstrap" with target_epics equal to [] and bootstrap_stage1_wildcard equal to True
When an unrelated epic "other-epic" queries is_full_auto_armed(root, "other-epic") or "resume_context.py --gate 1 --epic new-audio-epic --by full-auto --approved '[FULL-AUTO] Spec verified'" runs before "bind-epic", and then "d3nexus full-auto bind-epic --epic new-audio-epic" runs followed by "--gate 1 --epic new-audio-epic --by full-auto"
Then is_full_auto_armed(root, "other-epic") returns False, the pre-bind "--gate 1 --by full-auto" call exits 2 without writing GATE_LEDGER.md, "bind-epic" sets target_epics to ["new-audio-epic"] and bootstrap_stage1_wildcard to False, and the post-bind "--gate 1 --by full-auto" call exits 0

Scenario: [FAM-EC-03] [Tier C - Integration] Post-Round-3 Critical finding allows exactly one Arbiter Convergence Pass and halts if Critical findings persist after Round 4
Given an armed "lifecycle_runner.py" execution on epic "playlist-core" where Cross-Model Review Round 3 completes with 1 unresolved Critical finding ("MAX_ROUNDS_CRITICAL_REMAINING") and arbiter_extra_round_used is empty
When the runner consumes the single post-Round-3 Arbiter Convergence Pass (Role 2.1 PLANNED + Role 2.3 fix + Round 4 convergence review) and Round 4 still reports 1 unresolved Critical finding
Then arbiter_extra_round_used["playlist-core"] equals True, no Round 5 is attempted, Full Auto Mode disarms with disarmed_reason "PIVOT_EXHAUSTED_FIX_LOOP", pending_decision.json records a blocker, and active_stage equals "halted"
```

## Dimension 3 State Transitions and Idempotency

```gherkin
Scenario: [FAM-ST-01] [Tier C - Integration] TTL expiry at a transition boundary triggers a clean TTL_EXPIRED Hard-Halt preserving completed_epics and checkpoints
Given Full Auto Mode was armed at "2026-12-08T00:00:00+00:00" with "--for 4" ("expires_at": "2026-12-08T04:00:00+00:00") for target_epics ["playlist-core", "album-playback"] with completed_epics ["playlist-core"]
When enforce_ttl_or_halt(root, "album-playback", now_utc=datetime(2026, 12, 8, 4, 0, 1, tzinfo=timezone.utc)) runs before starting "album-playback"
Then full_auto_mode.json transitions to armed False and disarmed_reason "TTL_EXPIRED" while preserving completed_epics ["playlist-core"] and target_epics ["playlist-core", "album-playback"], and pending_decision.json records a blocker for "album-playback" containing "/full-auto-on --for"

Scenario: [FAM-ST-02] [Tier C - Integration] Manual /full-auto-off disarms mid-run immediately while preserving recorded Decision Ledgers for audit
Given Full Auto Mode is armed for "playlist-core" with one logged decision "FAD-01" in "full_auto_decisions.playlist-core.jsonl"
When "d3nexus full-auto off --reason 'Operator requested interactive review'" executes
Then "d3nexus full-auto status --json" reports armed False and disarmed_reason "Operator requested interactive review", subsequent "resume_context.py --gate 2 --epic playlist-core --by full-auto" exits 2, and "full_auto_decisions.playlist-core.jsonl" retains "FAD-01" intact

Scenario: [FAM-ST-03] [Tier C - Integration] Hard-Halt on a stacked child epic surfaces completed parent epics as ready to land independently
Given target_epics ["playlist-core", "album-playback"] where "playlist-core" passed Gate 4 and is recorded in completed_epics, and stacked child "album-playback" encounters a Role 2.1 HARD_HALT ("TIER1_CRITICAL_CONFLICT")
When the runner executes the Hard-Halt disarm and renders the halt report with "include_partial_recovery=True"
Then Full Auto Mode disarms with disarmed_reason "TIER1_CRITICAL_CONFLICT" and the rendered halt report includes "## Ready-to-Land Completed Epics (Partial Queue Recovery)" naming "playlist-core" as ready for independent Gate 5 landing onto the base branch
```

## Dimension 4 Architecture Isolation and Zero-Bloat Boundaries

```gherkin
Scenario: [FAM-AR-01] [Tier C - Integration] Concurrent log-decision and bind-sha processes serialize on .full_auto.lock without duplicate FAD IDs or lost SHA bindings
Given Full Auto Mode is armed for "playlist-core" in a temporary Git repository
When 6 parallel worker subprocesses concurrently execute "d3nexus full-auto log-decision --epic playlist-core" followed by concurrent "bind-sha" updates across those 6 decisions
Then "full_auto_decisions.playlist-core.jsonl" contains exactly 6 valid JSON lines with unique sequential IDs ["FAD-01", "FAD-02", "FAD-03", "FAD-04", "FAD-05", "FAD-06"] and all 6 applied_commit_sha fields populated with zero corrupt lines or leftover ".tmp" files

Scenario: [FAM-AR-02] [Tier C - Integration] New Full Auto skills satisfy SDO frontmatter, reference link rules, family registration, and always-loaded skill word caps
Given the repository containing "skills/full-auto-on/SKILL.md", "skills/full-auto-on/references/arbiter-and-queue-protocol.md", "skills/full-auto-off/SKILL.md", and "skill-observations/skill-families.md"
When skill contract and static verification checks inspect frontmatter, word counts, relative links, and family entries
Then both SKILL.md files have frontmatter keys equal to ["name", "description"] with third-person "Use when" descriptions under 500 characters, "skill-observations/skill-families.md" registers both skills, "skills/dev-lifecycle/SKILL.md" stays at or below 2500 words, "skills/dev-implementation/SKILL.md" stays at or below 4500 words, and "bash scripts/verify.sh --static-only --quiet" exits 0

Scenario: [FAM-AR-03] [Tier C - Integration] Disarmed lifecycle_runner preserves 100% baseline escalation behavior on high-risk fix plans
Given Full Auto Mode is NOT armed (no "full_auto_mode.json" present) in a repository running "lifecycle_runner.py" on epic "baseline-epic"
When Cross-Model Review Round 1 dispatches Role 2.1 fix-planner on a "Debatable" or "FIX_LOOP" finding and fix-planner returns status "ESCALATE"
Then the runner invokes _escalate_fix_plan, sets active_stage to "halted" and halt_reason to "FIX_PLAN_ESCALATE", records pending_decision.json, and creates zero "full_auto_decisions.*.jsonl" files
```

## Dimension 5 Fault Resilience and Fail-Closed Contract Guards

```gherkin
Scenario: [FAM-FR-01] [Tier C - Integration] Decision Ledger rejects non-Role-2.1 personas, out-of-range option counts, and empty rationales
Given Full Auto Mode is armed for "playlist-core"
When "log-decision" is invoked with (a) decided_by_persona "orchestrator", (b) only 1 option in options, (c) 4 options in options, or (d) an empty whitespace rationale
Then all four calls fail closed with a non-zero exit code / ValueError and append 0 records to "full_auto_decisions.playlist-core.jsonl"

Scenario: [FAM-FR-02] [Tier C - Integration] Stacked check-prereqs --allow-gate4-worktree fails closed when disarmed, when receipt is pr-only, or when HEAD drifted past repository_sha
Given dependent epic "album_playback" ("Depends on epic: playlist_core") and prerequisite worktree ".worktrees/playlist_core" with all tasks "done"
When "sync_task_status.py check-prereqs album_playback --allow-gate4-worktree" runs under (a) Full Auto Mode disarmed, (b) armed but "gate4_receipt.json" has profile "pr" instead of "epic", or (c) armed with profile "epic" but a new commit moved ".worktrees/playlist_core" HEAD past receipt "repository_sha"
Then all three invocations exit 1 reporting prerequisite "playlist_core" is not certified

Scenario: [FAM-FR-03] [Tier C - Integration] Role 2.1 HARD_HALT on TIER1_CRITICAL_CONFLICT immediately disarms Full Auto Mode and refuses to apply any code edits
Given an armed "lifecycle_runner.py" execution on "playlist-core" where Round 1 reports a finding requiring a breaking edit to read-only "shared-contracts/"
When Role 2.1 Arbiter evaluates options and returns status "HARD_HALT" with halt_criteria ["TIER1_CRITICAL_CONFLICT"]
Then the runner dispatches zero Role 2.3 review-fixer runs, disarms Full Auto Mode with disarmed_reason "TIER1_CRITICAL_CONFLICT", sets active_stage to "halted", and records pending_decision.json with Role 2.1's conflict proof
```
