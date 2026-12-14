# Principal Review: project_charter_backpressure

## Round 1

- **Date**: 2026-12-14T10:34:36Z
- **SHA**: e16c6df77057b47506982b3091d91a910b7f6f47
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/project_charter_backpressure_principal_round1_e16c6df.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Critical | `.devtool/epic/project_charter_backpressure/project_charter_backpressure.md` | Back-Pressure Check / LCD-1, lines 304–310 — Missing primary-checkout HLDs count as landed, excluding epics whose documents remain on unmerged branches. Gate 4 entries are mirrored independently (`scripts/resume_context.py:1701`). Working-tree `Done` also lacks merge proof: `sync_epic` writes it without checking landing (`skills/dev-implementation/resources/scripts/sync_task_status.py:1093`). The fixtures preseed primary HLDs and miss both cases. Proposed: define a committed-base landing signal, count unresolved entries conservatively, and add Task 06 scenarios covering branch-only HLDs, pre-merge archival and squash landing. | fixed in 36be3c40 |
| 2 | Important | `.devtool/epic/project_charter_backpressure/task_08_runner_back_pressure_gate_and_gate5_lines.md` | Decisions Already Made, lines 143–144 — A Full Auto queue stop can disappear on retry without human release. `_halt_with_decision` disarms Full Auto (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:1453`); the proposed stage reset permits another evaluation, which returns `warn` on lenient tiers and clears the blocker. The read-only probe reproduced this transition. Proposed: preserve the unresolved stop across disarming until the queue shrinks or a matching release exists; add a retry-without-release regression. | fixed in 36be3c40 |
| 3 | Important | `.devtool/epic/project_charter_backpressure/task_06_back_pressure_check.md` | Decisions Already Made, lines 191–192 — Strict validation covers JSONL syntax but delegates Markdown rows to a parser that silently drops malformed records (`scripts/resume_context.py:427`, `:434`, `:457`). A probe with gate `four` returned `None`, allowing a Markdown-only ledger to undercount rather than stop. Proposed: validate Markdown data rows and required JSONL field types before counting; add malformed-row scenarios requiring exit 2 and the stop line. | fixed in 36be3c40 |
| 4 | Important | `.devtool/epic/project_charter_backpressure/task_08_runner_back_pressure_gate_and_gate5_lines.md` | Decisions Already Made, line 146 — The fallback script path does not guarantee durable Gate 4 recording. `sync_gate_ledger` returns false on subprocess failure (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:1876`), but both completion paths discard that result (`:4646`, `:5924`). Finished epics can therefore remain absent from the queue ledger. Proposed: require successful recording before reporting completion or entering awaiting-finish; halt with a blocker on failure and cover both completion paths. | fixed in 36be3c40 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-14T10:52:34Z
- **SHA**: c267922b9cbcd628545d861d48af308258fa71ba
- **Base**: main
- **CLI**: agy
- **Profile**: khangatuaon248
- **Model**: gemini-4-neon-xhigh
- **Thinking**: xhigh
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Scope**: delta from round 1 (e16c6df)
- **Raw log**: `build/reviews/project_charter_backpressure_principal_round2_c267922.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/project_charter_backpressure/task_08_runner_back_pressure_gate_and_gate5_lines.md:Decisions Already Made (L153-154) | [INCOMPLETE_FIX] Executing the kit's `scripts/resume_context.py` inside `self.root` as the `sync_gate_ledger` fallback breaks Task 08's V4 regression suite (`tests/test_dtrp_runner_critic_and_reports_integration.py`) and dirties consumer repositories before Gate 4. Unlike the six test files that mock `sync_gate_ledger`, `test_dtrp_st_08` (`tests/test_dtrp_runner_critic_and_reports_integration.py:130-154`) and `test_dtrp_fr_09` (`:231-253`) call `fx.runner._complete_post_review_gate4()` twice without mocking `sync_gate_ledger` on `dtrp_support.make_critic_runner` (`tests/dtrp_support.py:582`, whose `RUNNER_IGNORE` ignores `.devtool/state/` but neither `.devtool/.memory.lock` nor `.devtool/GATE_LEDGER.md`). Read-only probing reproduced that Call 1 creates untracked `.devtool/.memory.lock` (`scripts/resume_context.py:276`) and `.devtool/GATE_LEDGER.md` (`:548`, `:1699`), so Call 2 fails `clean_tree` in `run_gate4` (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:4578-4585`), loops, and crashes with `IndexError: pop from empty list` in `CriticRunner._verify` (`tests/dtrp_support.py:726`). The same files are written in real consumer repositories when Stage 3 calls `sync_gate_ledger(3, ...)` (`lifecycle_runner.py:2125`, `:3560`, `:3646`), violating both `run_gate4` (`:4585`) and `verify_polyglot_registry._check_clean_working_tree` (`skills/quality_check/resources/scripts/verify_polyglot_registry.py:1299`, `:1438`; `scripts/_bookkeeping_paths.py:15-18` exempts `.devtool/state` only). Proposed: Update `sync_gate_ledger` in `task_08_runner_back_pressure_gate_and_gate5_lines.md` (L153-154) and `project_charter_backpressure.md` (L380-382 and Spec Errata SE-14 L584) so that when `self.root / "scripts" / "resume_context.py"` is absent, the fallback appends the JSONL gate entry (`timestamp`, `epic`, `gate`, `commit`, `approved`, `deviations`, `by`) directly to `<primary_root>/.devtool/state/gate_ledger.jsonl` (via `_load_full_auto_module().resolve_primary_repo_root(self.root)` under an exclusive `fcntl.flock` on `<primary_root>/.devtool/state/.gate_ledger.lock`, returning `False` on `OSError`) without writing `.devtool/GATE_LEDGER.md` or `.devtool/.memory.lock` into `self.root`. | fixed in 54026c0a |
| 2 | Minor | .devtool/epic/project_charter_backpressure/task_06_back_pressure_check.md:Decisions Already Made (L198) | The revised ledger validation leaves two parsing edge cases: `parse_markdown_gate_row` (`scripts/resume_context.py:439`) accepts an empty epic cell (probed: returns `{'epic': '', 'gate': 4, ...}` rather than `None`), so row-count equality alone allows an empty-epic Markdown row; and Python treats `bool` as `int` (`isinstance(True, int)`) and Unicode superscripts as `.isdigit()` while `int()` raises `ValueError`. Proposed: Specify in `task_06_back_pressure_check.md` (L198) that parsed Markdown entries must also have a non-empty `epic` string, and that JSONL `gate` validation rejects `bool` and requires ASCII digits (`gate.isascii() and gate.isdigit()`). | fixed in 54026c0a |

Raw output:

```text
Verdict: CHANGES REQUIRED
```
