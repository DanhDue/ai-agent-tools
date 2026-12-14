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
