# Principal Review: kit_foundation_hygiene_and_memory

## Round 1

- **Date**: 2026-12-16T21:55:11Z
- **SHA**: f649aeb19ffe9857867f71fb541cb5fa68d69b02
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Skipped**: codex/default: SKIPPED (quota: 5H=0.0%, 7D=84.0%, status=EXHAUSTED — status=EXHAUSTED)
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: Task_03 specifies a wrapped-Status regex whose lookahead is defeated by backtracking, so stamping a spec or plan Done silently deletes indented sub-bullets and metadata under the Status line.
- **Raw log**: `build/reviews/kit_foundation_hygiene_and_memory_principal_round1_f649aeb.raw.log`

### Red-Team Top-3 Risks

1. `_stamp_status_done_in_doc` continuation regex deletes nested `-`/`**Key**:` lines (probe confirmed), and no BDD row checks that they survive.
2. The compact parser and BDD fixtures use `# State:` and colon-less `## Next Immediate Step`; the validator rejects such fixtures, and a parser matching them misses real state files.
3. `obs-next-id` has no consumer, and `close_observations` updates `.id-floor` outside `.obs.lock`, so the "never identical IDs" claim does not hold.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/kit_foundation_hygiene_and_memory/task_03_context_memory_and_worktree_ledger_hardening.md:Decisions Already Made (Multi-line wrapped Status stamping) | `_WRAPPED_CONTINUATION_RE` lets `[ \t]+` backtrack so `(?![-*+]\s\|…\|\*\*[^*]+\*\*:)` is tested at an inner space; a probe deleted "  - sub note", "    - sub" and "   **Owner**: y" under a Status line (same regex in HLD §Module Contracts 3 and Spec §3.4). Proposed: use `(?:\r?\n[ \t]+(?![ \t]\|[-*+]\s\|\d+\.\s\|>\s\|#{1,6}\s\|\*\*[^*]+\*\*:)\S[^\n\r]*)*` in task_03, HLD and Spec, and add to KFHM-HP-05 a nested "  - sub note" line under the Status bullet that must survive. | fixed in 7d8f05f1 |
| 2 | Important | .devtool/epic/kit_foundation_hygiene_and_memory/task_03_context_memory_and_worktree_ledger_hardening.md:Decisions Already Made (Priority-ordered compact snapshot) | the parser keys on `# State:` and colon-less `## Next Immediate Step`/`## Repo/Task Status`, but state files are written as `# Active Epic:` and `## …:` (resume_context.py:394-414) and the validator requires those forms (_state_envelope.py:110-113), so HP-04/FR-02 fixtures written from the spec are skipped by is_valid_state_markdown_file; the HLD/Spec claim that both sections survive max_s=3 is also false (build_compact_context budgets at resume_context.py:3274-3279). Proposed: parse sections with `startswith` as in `_read_existing_epic_state_fields` (resume_context.py:1244-1256), take header as the `# Active Epic:` + `- Role:` lines, don't emit section-heading lines, require fixtures to use the `_build_state_markdown` format, and promise only Next Immediate Step at max_s=3 (or raise the minimum max_snap to 4). | fixed in 7d8f05f1 |
| 3 | Important | .devtool/epic/kit_foundation_hygiene_and_memory/task_03_context_memory_and_worktree_ledger_hardening.md:Decisions Already Made (Paused status & pending-decision clearance) | it cites `_state_envelope.read_pending_decision(...)`, which does not exist (only record/clear at _state_envelope.py:1197,1253), and `_state_envelope.py` is read-only for this task. Proposed: before calling `clear_pending_decision`, read each `<dt>/state/pending_decision.json` across `primary_root` + `target_devtool_dirs` with `_state_envelope.read_json_safe`; set `cleared_pending=True` when `decisions` has a key in `[effective_slug, *epic_slug_variants(effective_slug)]` or legacy `active` is true with a matching `epic`; drop the nonexistent symbol from task_03 and the HLD. | fixed in 7d8f05f1 |
| 4 | Important | .devtool/epic/kit_foundation_hygiene_and_memory/task_04_test_git_env_and_checkout_title_isolation.md:BDD SCENARIOS KFHM-EC-06 and Decisions Already Made | `pytest tests/test_token_throttling_acceptance.py -k compact` selects zero tests because the `--compact` block is in `test_tto_fr_04_quantitative_byte_caps_and_fail_loud` (tests/test_token_throttling_acceptance.py:1036), so pytest exits 5, not 0; the task still says "test_tto_e2e_acceptance_full_verification or similar" and the HLD/Spec call the L1091 block `test_tto_e2e_acceptance`. Proposed: in EC-06 (task_04 and bdd_scenarios.md) and the Decisions bullet, use the node id `tests/test_token_throttling_acceptance.py::test_tto_fr_04_quantitative_byte_caps_and_fail_loud` and remove the "or similar" hedge. | fixed in 7d8f05f1 |
| 5 | Important | .devtool/epic/kit_foundation_hygiene_and_memory/task_02_observation_log_precedence_and_id_allocator.md:Decisions Already Made (allocate_next_id) | `close_observations` rewrites `archive/.id-floor` with an unlocked read-then-write (observation_log_tools.py:648-655), and the task-observer docs still tell agents to use the unlocked bash snippet (skills/task-observer/references/how-to-log.md:66-73, observation-log.md:188-194) in no task's Allowed files; a close running alongside next-id can lower the floor and cause a duplicate ID, so the Spec "never receive identical IDs" invariant fails. Proposed: in task_02, take `log_dir/.obs.lock` (LOCK_EX) around close_observations' floor update and add a KFHM-ST-01 variant running close in parallel; in task_05, add how-to-log.md and observation-log.md to Allowed files so they name `d3nexus obs-next-id` as the main path and keep the bash snippet as a fallback (it is pinned by tests/test_task_observer_id_allocator.py:23-27); otherwise limit the HLD guarantee to obs-next-id callers. | fixed in 7d8f05f1 |
| 6 | Minor | .devtool/epic/kit_foundation_hygiene_and_memory/task_03_context_memory_and_worktree_ledger_hardening.md:Decisions Already Made (Suppression-wins --no-sync-title) | `record_checkpoint_event` (resume_context.py:4020-4032) and `complete_feature_and_rotate` (:1575-1583) have no `sync_title` parameter, and the latter calls sync_window_title unconditionally at :1726-1730 and write_epic_state at :1585. Proposed: add a New contract line giving both functions a keyword-only `sync_title: bool = True`, threaded into the write_epic_state call at :4087 and into the three :1726-1730 calls and the :1585 checkpoint write. | fixed in 7d8f05f1 |
| 7 | Minor | .devtool/epic/kit_foundation_hygiene_and_memory/task_03_context_memory_and_worktree_ledger_hardening.md:Verification V4 | `ruff format --check scripts/resume_context.py` already fails at baseline (:4536). Proposed: add a DoD note that the implementer runs `ruff format scripts/resume_context.py` so V4 isn't misread as a regression. | fixed in 7d8f05f1 |
| 8 | Minor | .devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md:KFHM-ST-03 | primary `git status --porcelain -uall` can only stay empty if the fixture ignores `.devtool/state/` and lock files, because the jsonl mirror (resume_context.py:1733-1745, 1841-1842) and the heartbeat update write to primary `.devtool/state/`. Proposed: add a Given saying the primary repo commits a `.gitignore` with the kit's `.devtool/state/`, `.devtool/logs/` and `.devtool/.memory.lock` lines. | fixed in 7d8f05f1 |
| 9 | Minor | .devtool/epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md:Module Contracts §2 | `validate_resolved_log_dir` has three signatures: `source: str` in the Spec, `source: str = "unknown"` in the HLD, `source: str \| None = None` with inference in task_02. Proposed: set the Spec and HLD to task_02's `source: str \| None = None`. | fixed in 7d8f05f1 |
| 10 | Minor | .devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md:KFHM-AR-03 | `python3 -m unittest` cannot execute the helper `tests.test_lifecycle_runner._init_git_repo`. Proposed: change it to `python3 -c "from pathlib import Path; import tests.test_lifecycle_runner as m; m._init_git_repo(Path('<tmp>/child'))"`, run from the repo root under hostile `GIT_DIR`/`GIT_WORK_TREE` (apply in task_04 too). | fixed in be994465 |

Raw output:

```text
Position: concerns
Strongest-Objection: Task_03 specifies a wrapped-Status regex whose lookahead is defeated by backtracking, so stamping a spec or plan Done silently deletes indented sub-bullets and metadata under the Status line.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-16T22:26:43Z
- **SHA**: 3fb3a7eeb42db762ebeac73af1fef3f54d89eb4f
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: anthropic
- **Skipped**: codex/default: SKIPPED (quota: 5H=0.0%, 7D=84.0%, status=EXHAUSTED — status=EXHAUSTED)
- **Kind**: principal
- **Scope**: delta from round 1 (f649aeb)
- **Position**: concerns
- **Strongest-Objection**: The revised KFHM-ST-01 fixture closes an ID below the floor, so it can't detect a missing `close_observations` lock — the concurrency fix from Round 1 #5 has no test that would fail without it.
- **Raw log**: `build/reviews/kit_foundation_hygiene_and_memory_principal_round2_3fb3a7e.raw.log`
- **Post-Sweep-SHA**: b61de68a

### Red-Team Top-3 Risks

1. task_05 V4 fails at baseline on observation-log.md:12 (MD040), outside the task's stated edit range, which may trigger a Stop-and-Report.
2. Nothing would catch an implementation that skips `_obs_id_lock` around the `close_observations` floor write, which can lower the floor and cause duplicate IDs.
3. The KFHM-AR-03 direct helper call fails if `<tmp>/child` isn't created first.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | .devtool/epic/kit_foundation_hygiene_and_memory/task_05_cli_wiring_docs_and_section52_acceptance.md:Verification V4 | the new `check_document.py ... observation-log.md` step already exits 1 at 3fb3a7e (MD040, fenced block without a language tag at observation-log.md:12, outside the stated `L177-L204` range). Proposed: add a Decisions Already Made line telling the implementer to tag the `## Layout` fence at observation-log.md:12 as ```` ```text ````, and list `L10-L20` under Target Files & Symbols. | fixed in b61de68a |
| 2 | Minor | .devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md:KFHM-ST-01 (and task_02 copy) | closing `0050` against a floor of `100` never writes `.id-floor` (observation_log_tools.py:655), so the scenario passes without `_obs_id_lock`. Proposed: replace the closable fixture with one above the floor (e.g. `0150-closable.md`, expected tokens `0151`–`0162`, floor `162`), and add a deterministic check: the test holds `fcntl.flock(LOCK_EX)` on `<log_dir>/.obs.lock`, starts `close 150`, asserts `.id-floor` is unchanged until the lock is released, then asserts it never drops below the highest next-id output. | fixed in b61de68a |
| 3 | Minor | .devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md:KFHM-AR-03 (and task_04 Decisions "Direct helper invocation") | `_init_git_repo` runs git with `cwd=<tmp>/child` (tests/test_lifecycle_runner.py:925-928), so the subprocess fails if the directory doesn't exist, which contradicts "exit with code 0". Proposed: add to the Given "and an empty directory `<tmp>/child`", or prefix the `-c` body with `Path('<tmp>/child').mkdir(parents=True, exist_ok=True);`. | fixed in b61de68a |
| 4 | Minor | .devtool/epic/kit_foundation_hygiene_and_memory/task_05_cli_wiring_docs_and_section52_acceptance.md:Decisions Already Made (task-observer references) | making `d3nexus obs-next-id` primary contradicts observation-log.md:198-201 ("lead with the portable form, never offer it as a footnote"). Proposed: tell the implementer to reword that paragraph so it names the locked CLI as preferred inside the kit and keeps the portability rule for the standalone fallback. | fixed in b61de68a |

Raw output:

```text
Position: concerns
Strongest-Objection: The revised KFHM-ST-01 fixture closes an ID below the floor, so it can't detect a missing `close_observations` lock — the concurrency fix from Round 1 #5 has no test that would fail without it.
Verdict: PASS
```
