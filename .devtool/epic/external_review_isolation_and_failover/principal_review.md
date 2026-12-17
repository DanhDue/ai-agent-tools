# Principal Review: external_review_isolation_and_failover

## Round 1

- **Date**: 2026-12-17T05:03:51Z
- **SHA**: c1877ca05b438140f59b6cb255f6fc7cabe9b50b
- **Base**: 6fb3ae64
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: The retry reset can preserve staged mutations and let the next provider approve a snapshot that differs from the candidate commit.
- **Raw log**: `build/reviews/external_review_isolation_and_failover_principal_round1_c1877ca.raw.log`

### Red-Team Top-3 Risks

1. Mutated snapshots or concurrent source changes contaminate review evidence.
2. Archived output remains visible to downstream round scanners.
3. Signal windows and concurrent writeback can leak leases or lose completed reviews.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | [task_01_detached_review_workspace_and_ledger_bookkeeping.md:109](.devtool/epic/external_review_isolation_and_failover/task_01_detached_review_workspace_and_ledger_bookkeeping.md#decisions-already-made), Decisions Already Made | The prescribed workspace contract contradicts the source: `_git()` returns `str`, `ProofWorkspace` contains `head_sha` and `cache_seed`, and `_seed_caches()` returns a pair ([source](skills/dev-implementation/resources/scripts/proof_workspace.py#L44), [helper](skills/dev-implementation/resources/scripts/proof_workspace.py#L70), [cache contract](skills/dev-implementation/resources/scripts/proof_workspace.py#L99)). Probes produced `AttributeError` and incorrectly populated workspace fields. Proposed: correct these contracts consistently across HLD, task and BDD; explicitly declare new helpers and guard stale-path removal with an existence check. | fixed in 4fb47e93 |
| 2 | Important | [task_01_detached_review_workspace_and_ledger_bookkeeping.md:113](.devtool/epic/external_review_isolation_and_failover/task_01_detached_review_workspace_and_ledger_bookkeeping.md#decisions-already-made), Decisions Already Made | `checkout --force -- .` restores from the index; it neither clears staged edits nor restores a moved `HEAD`. The next attempt can accept preserved mutations because [`tree_changes()` compares status deltas](skills/dev-implementation/resources/scripts/run_external_review.py#L5914). Proposed: reset the detached workspace explicitly to the original candidate SHA, clean remaining attempt files, and assert SHA/index/worktree cleanliness before every retry. Add staged-edit and reviewer-commit scenarios. | fixed in 4fb47e93 |
| 3 | Important | [task_01_detached_review_workspace_and_ledger_bookkeeping.md:124](.devtool/epic/external_review_isolation_and_failover/task_01_detached_review_workspace_and_ledger_bookkeeping.md#decisions-already-made), Decisions Already Made | Falling back to `HEAD` when the index entry is absent accepts a staged ledger deletion followed by recreating the file with appended rows. The prescribed predicate returned `True` for this case. Proposed: reject an absent index entry whenever the ledger exists in `HEAD`; add this case to ERIF-EC-01 and verify both consumers reject it. | fixed in 4fb47e93 |
| 4 | Important | [external_review_isolation_and_failover.md:82](.devtool/epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md#architecture-and-technical-design), Architecture and Technical Design | Prechecks remain on mutable `source_wt` before detached execution. The runner captures [`sha`](skills/dev-implementation/resources/scripts/run_external_review.py#L5100) before [`collect_facts()`](skills/dev-implementation/resources/scripts/run_external_review.py#L5128), so a concurrent commit during prechecks can supply evidence from another revision. Proposed: collect readiness, integration evidence and prompt inputs from the pinned snapshot, with explicit SHA binding; test source advancement during prechecks. | fixed in 4fb47e93 |
| 5 | Important | [2026-12-17-external-review-isolation-and-failover-design.md:242](.devtool/epic/external_review_isolation_and_failover/2026-12-17-external-review-isolation-and-failover-design.md#concurrency-locking-and-pinned-existing-test-audit), Concurrency & Check-Then-Act Audit | Atomic replacement does not serialize read-modify-write operations. [`record_round()` reads existing rounds](skills/dev-implementation/resources/scripts/run_external_review.py#L6073), then [writes the combined result](skills/dev-implementation/resources/scripts/run_external_review.py#L6121); simultaneous reviews can overwrite each other. Artifact names also collide for repeated reviews of the same target/SHA. Proposed: define per-target single-flight locking across admission, archival and persistence, plus invocation-unique artifact names; verify concurrent same-target runs. | fixed in 4fb47e93 |
| 6 | Important | [task_03_detached_runner_signals_startup_timeout_and_preflight.md:125](.devtool/epic/external_review_isolation_and_failover/task_03_detached_runner_signals_startup_timeout_and_preflight.md#decisions-already-made), Decisions Already Made | Lease cleanup is assigned to `_execute_candidate()`’s `finally`, but [`acquire()`](skills/dev-implementation/resources/scripts/run_external_review.py#L4144), heartbeat emission and [prompt construction](skills/dev-implementation/resources/scripts/run_external_review.py#L4212) precede that call. A signal in this window bypasses the promised release. Proposed: establish lease ownership and an outer release `finally` around acquisition and the entire attempt; inject signals immediately after acquisition and during prompt construction. | fixed in 4fb47e93 |
| 7 | Important | [task_03_detached_runner_signals_startup_timeout_and_preflight.md:137](.devtool/epic/external_review_isolation_and_failover/task_03_detached_runner_signals_startup_timeout_and_preflight.md#decisions-already-made), Decisions Already Made / LCD-1 | Scanning all Claude projects or a profile’s brain directory attributes unrelated session activity to the reviewed process. A frozen candidate can therefore remain alive until the wall timeout, defeating startup failover. Proposed: bind transcript activity to the current invocation/session, establish its baseline before launch, and add a frozen-candidate scenario with a concurrently active unrelated session. | fixed in 4fb47e93 |
| 8 | Important | [task_03_detached_runner_signals_startup_timeout_and_preflight.md:142](.devtool/epic/external_review_isolation_and_failover/task_03_detached_runner_signals_startup_timeout_and_preflight.md#decisions-already-made), Decisions Already Made | The `<1s`, read-only eligibility promise lacks a compatible quota contract. The [default fetcher invokes live fetchers](skills/dev-implementation/resources/scripts/run_external_review.py#L617), whose [HTTP timeout is four seconds](scripts/agy_quota.py#L3083) and which [persist session records](scripts/agy_quota.py#L3141). Proposed: specify bounded snapshot reads, freshness and launch-time revalidation, or revise the live-query latency contract; verify delayed fetches and absence of preflight mutations. | fixed in 4fb47e93 |
| 9 | Important | [task_04_principal_autobase_disclaimer_guard_and_new_revision.md:109](.devtool/epic/external_review_isolation_and_failover/task_04_principal_autobase_disclaimer_guard_and_new_revision.md#decisions-already-made), Decisions Already Made | The proposed `git_run(..., check=False)` calls raise `TypeError`; the [imported helper accepts no `check` argument and returns bytes](skills/dev-implementation/resources/scripts/task_contract.py#L1043), so `returncode` handling is also invalid. Proposed: use its actual bytes/`ContractError` contract or explicitly introduce a subprocess-result helper; retain root-commit and missing-history probes. | fixed in 4fb47e93 |
| 10 | Important | [task_04_principal_autobase_disclaimer_guard_and_new_revision.md:40](.devtool/epic/external_review_isolation_and_failover/task_04_principal_autobase_disclaimer_guard_and_new_revision.md#design-rationale--applicable-skills), Design Rationale / LCD-2 | Downstream compatibility is unproven and fails active probes: [`critic_review` terminates on any level-two heading](skills/dev-implementation/resources/scripts/critic_review.py#L548), while [lifecycle counting](skills/dev-lifecycle/resources/scripts/lifecycle_runner.py#L6402) and [dashboard splitting](skills/check-tasks/resources/scripts/check_tasks.py#L3723) recognize fenced `## Round` text inside archives. Proposed: authorize all affected consumers and apply consistent fence-aware active-revision parsing; test embedded findings headings and archived raw output containing round headings. | fixed in 4fb47e93 |
| 11 | Important | [task_05_adhoc_artifacts_prompts_parser_needs_env_and_section53.md:138](.devtool/epic/external_review_isolation_and_failover/task_05_adhoc_artifacts_prompts_parser_needs_env_and_section53.md#decisions-already-made), Decisions Already Made | The environment failure path uses incompatible APIs: the spec names nonexistent `parse_verification_table()`, whereas [`parse_verification()` returns `(rows, reason)`](skills/dev-implementation/resources/scripts/task_contract.py#L216); the prescribed one-argument exception raises `TypeError` because [`PreconditionFailedError` requires gate and reason](skills/dev-implementation/resources/scripts/run_external_review.py#L920). Proposed: specify the real parser/unpacking and exception constructor consistently across spec and task. | fixed in 4fb47e93 |
| 12 | Important | [task_05_adhoc_artifacts_prompts_parser_needs_env_and_section53.md:91](.devtool/epic/external_review_isolation_and_failover/task_05_adhoc_artifacts_prompts_parser_needs_env_and_section53.md#bdd-scenarios), ERIF-ST-04 | The fixture requires automatic `PYTHONPATH` injection without defining a Python project. [`kit_env()`](skills/dev-implementation/resources/scripts/run_task_checks.py#L111) delegates project selection, which [returns the unchanged environment when no project exists](scripts/_worktree_storage.py#L3783); the read-only probe confirmed `PYTHONPATH` remains absent. Proposed: use the guaranteed `D3NEXUS_KIT` injection or supply a grounded Python-project fixture, and synchronize the canonical BDD scenario. | fixed in 4fb47e93 |

Raw output:

```text
Position: concerns
Strongest-Objection: The retry reset can preserve staged mutations and let the next provider approve a snapshot that differs from the candidate commit.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-17T05:18:55Z
- **SHA**: efa829356ef8671102116c78ba5bd5c4497513bd
- **Base**: 6fb3ae64
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Kind**: principal
- **Scope**: delta from round 1 (c1877ca)
- **Position**: concerns
- **Strongest-Objection**: Moving prompt assembly into the pinned checkout can reintroduce superseded review history into a fresh revision.
- **Raw log**: `build/reviews/external_review_isolation_and_failover_principal_round2_efa8293.raw.log`

### Red-Team Top-3 Risks

1. New revisions receive stale round context.
2. Interrupted acquisition leaves an unreleased lease.
3. Unrelated AGY conversations keep frozen reviewers alive.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md:141, Module Contracts §3 [NEW_REGRESSION] | Prompt construction now reads the pinned checkout, while archival changes the source review file. [`_precompute_delta_inputs()` reads history from its root](/Users/danhdueexoictif/AllProjects/ai-agent-tools/skills/dev-implementation/resources/scripts/run_external_review.py:4561). The probe returned zero source rounds but selected pinned Round 2, violating ERIF-ST-03’s fresh full-scope Round 1. Proposed: supply a locked, post-archival source-history snapshot separately from pinned artefact/diff inputs; test committed old rounds with `--new-revision`. | fixed in 6117d45a |
| 2 | Important | .devtool/epic/external_review_isolation_and_failover/task_03_detached_runner_signals_startup_timeout_and_preflight.md:127, Decisions Already Made [INCOMPLETE_FIX] | Cleanup still depends on `acq.owner_id`, although [`acquire()` generates ownership internally](/Users/danhdueexoictif/AllProjects/ai-agent-tools/scripts/agy_profile_pool.py:1846) and [persists the lease before returning](/Users/danhdueexoictif/AllProjects/ai-agent-tools/scripts/agy_profile_pool.py:1067). Injecting `SystemExit` immediately after persistence left one lease with `acq=None`. Proposed: allocate and pass `owner_id` before acquisition, release that known ID in the outer `finally`, and extend ERIF-AR-02 to interrupt acquisition after persistence. | fixed in 6117d45a |
| 3 | Important | .devtool/epic/external_review_isolation_and_failover/task_03_detached_runner_signals_startup_timeout_and_preflight.md:139, Decisions Already Made / LCD-1 [INCOMPLETE_FIX] | Post-spawn directory creation does not identify the invocation. [`_has_capacity()` permits concurrent sessions on one profile](/Users/danhdueexoictif/AllProjects/ai-agent-tools/scripts/agy_profile_pool.py:572); an unrelated conversation created after the baseline passes the prescribed filter and refreshes the frozen reviewer’s timeout. ERIF-EC-03 exercises only unrelated Claude activity. Proposed: bind AGY transcript evidence to the launched conversation, ignore unattributable directories, and add concurrent same-profile AGY coverage. | fixed in 6117d45a |
| 4 | Important | .devtool/epic/external_review_isolation_and_failover/2026-12-17-external-review-isolation-and-failover-design.md:243, Concurrency & Check-Then-Act Audit [INCOMPLETE_FIX] | The new lock covers review execution but omits sibling writers. [`record_decision_cmd()` reads](/Users/danhdueexoictif/AllProjects/ai-agent-tools/skills/dev-implementation/resources/scripts/run_external_review.py:6344) and [replaces](/Users/danhdueexoictif/AllProjects/ai-agent-tools/skills/dev-implementation/resources/scripts/run_external_review.py:6473) the same file; [lifecycle decision updates also rewrite it](/Users/danhdueexoictif/AllProjects/ai-agent-tools/skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:3234). An in-memory probe of the actual decision handler erased a concurrently appended Round 2. Proposed: require every writer to acquire the same canonical target lock and verify review-versus-decision write contention. | fixed in 6117d45a |

Raw output:

```text
Position: concerns
Strongest-Objection: Moving prompt assembly into the pinned checkout can reintroduce superseded review history into a fresh revision.
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-17T05:25:41Z
- **SHA**: 4c0ccb85e42824e4a655db20ef244170b5d938ca
- **Base**: 6fb3ae64
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Kind**: principal
- **Scope**: convergence from round 2 (efa8293)
- **Position**: concerns
- **Strongest-Objection**: The revised lock contract still fails to identify every existing principal-review writer.
- **Raw log**: `build/reviews/external_review_isolation_and_failover_principal_round3_4c0ccb8.raw.log`

### Red-Team Top-3 Risks

1. An unlocked lifecycle decision update can overwrite newly recorded or archived rounds.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/external_review_isolation_and_failover/task_04_principal_autobase_disclaimer_guard_and_new_revision.md:131, Decisions Already Made [INCOMPLETE_FIX] | Round 2 #4 remains incomplete: `_record_principal_decisions` does not exist. Principal ledger updates occur inside [`_apply_minor_fixes`](/Users/danhdueexoictif/AllProjects/ai-agent-tools/skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:3213) and [`_apply_aligned_fixes`](/Users/danhdueexoictif/AllProjects/ai-agent-tools/skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:3303); the prescribed lock targets omit the latter. Read-only, in-memory probes of both existing update blocks discarded an interleaved new round. Proposed: explicitly require the canonical `principal` target lock around both complete read-modify-write blocks, correct `_record_review_decisions`’ anchor to line 5853, align the HLD/spec references, and exercise both principal writers concurrently with review recording and archival. | fixed in 684c1612 |

Raw output:

```text
Position: concerns
Strongest-Objection: The revised lock contract still fails to identify every existing principal-review writer.
Verdict: CHANGES REQUIRED
```
