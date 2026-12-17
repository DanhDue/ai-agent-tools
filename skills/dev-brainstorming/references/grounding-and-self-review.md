# Brainstorming Grounding Probes, Supplied-Brief Fast Path & Spec Self-Review

Read when: starting Stage 1 (`dev-brainstorming`) with a pasted architectural brief, probing external tools/contracts/runtime behaviour before Gate 1, or running the Step 8 Spec Self-Review before committing the design spec.

## Table of Contents

- [1. Supplied-Brief Fast Path](#1-supplied-brief-fast-path)
- [2. Empirical, Parser & Runtime Grounding Probes](#2-empirical-parser--runtime-grounding-probes)
- [3. Cross-Repo Grounding & Prior-Epic Continuity](#3-cross-repo-grounding--prior-epic-continuity)
- [4. Hardened Spec Self-Review Checklist](#4-hardened-spec-self-review-checklist)

---

## 1. Supplied-Brief Fast Path

When the user supplies a comprehensive architectural brief upfront, skip redundant 5W1H questioning and run this intake sequence before drafting the spec:

1. **Read-Only / Document-Only Scope Honouring**: When the brief explicitly scopes the session to read-only inspection and writing a spec document only, draft the spec, run `check_document.py`, skip `git commit` and `.devtool/` ledger/pending-decision writes, record standing contract warnings with proposed decisions inside the spec for Gate 1 confirmation, and report which write steps were intentionally skipped.
2. **Premises Table**: Open supplied-brief specs with a `## Premises Checked Against the Repository` table (`Premise | Repository Shows | Consequence`) so every verified and refuted brief assumption is visible before Gate 1.
3. **Artefact & Dataset Existence Inventory**: Before estimating cost, sampling, or planning around prior runs, files, caches, or data properties named in the brief, cheaply inventory their actual existence and counts on disk; report missing artefacts and chosen substitutes before any paid or long-running step.
4. **Prerequisite Errata & Non-Goals Diff**: Diff every task or assumption in the brief against (a) the producing epic HLD's `Non-Goals` and `## Spec Errata` (not merely its git merge status) and (b) any prior consumer epic's `Non-Goals` and `Rollout` limitations. Surface contradictions as blocking deltas before design questions.
5. **Causal-Claim & Factor-Ablation Verification**: When a brief asserts a root cause or asks to confirm a workaround, first check whether the claimed cause actually separates failing from working cases in existing data; then test factors one at a time across at least 2 seeds on the real production call path, reporting the brief's proposed recipe as one row in the ablation table.

## 2. Empirical, Parser & Runtime Grounding Probes

Run these read-only probes before locking approach options or writing the Gate 1 spec:

1. **Live CLI / API Payloads & Parsed Tool Output**: Whenever a spec defines a parser, classifier, or marker table over external CLI/API/tool stdout, stderr, or exit codes, capture at least one redacted live sample per distinct state/tier (and at least `5` sibling population members when targeting a corpus, recording the input availability rate and exact observed exit codes/distinguishing lines) *before* Gate 1 — never defer output capture to Stage 2.
2. **Defect-Mechanism Boundary Probing**: When scoping a fix from a recorded defect, state the underlying mechanism in one sentence and run the existing probe with sibling inputs that reach the same mechanism to determine the true defect boundary before sizing the fix.
3. **Composition-Root & Queued-Task Grounding**: For every defect or lifecycle premise cited from code or an earlier erratum, open the DI / composition-root registration that actually constructs the object in the running application, and grep queued `.devtool/features/*.md` and `.devtool/epic/*/task_*.md` (English SSOT only — never Vietnamese mirrors per `CRITICAL_RULES.md` §11) for that class/symbol name.
4. **Probe Before Presenting Runtime Options**: Before presenting approach options whose value depends on a runtime behaviour, run a minimal throwaway read-only probe through the application's own wiring — or explicitly label the scenario `[unrun]` and state what observation would refute it.
5. **Async / Batch Call-Chain Dependency Probe**: When migrating synchronous calls onto a batch, queue, or deferred transport, inspect every prompt/request builder for carried-over output dependencies (context windows, running ledgers), record the longest dependency chain, and derive round-trip, polling, and approval cadence from that chain.
6. **UI Surface Reality & Implicit-Reset Audit**:
   - Before placing a feature entry on an existing UI screen, verify and record both (a) an active navigation path from the application shell reaching it and (b) the real data source populating it (not hardcoded placeholder constants).
   - Any design that removes an implicit hard reset (full document reload → SPA soft navigation, process restart → reuse, cache flush → retention) is a behaviour-changing `migration` or `refactor` and must list every affected destination with first-entry and repeat-visit behaviour.
7. **Live Process Logs & Reviewer Independence**:
   - Before asking the user for runtime logs during problem exploration, inspect running project processes, shell redirect/`tee` targets, and project log/state directories.
   - Before proposing a reviewer, critic, or verifier role in a design, inspect `python3 scripts/dev_config.py status` and state any model-family overlap with the authoring persona.
8. **Offline-First Local Cache Clock Domain**: For offline-first optimistic UI overlays, never compare client wall-clock timestamps against `server_timestamp` (anchor on client `fetchedAtLocalMs` or outbox state) and bound response-triggered credential/cache refreshes to single-flight max-1 retry.

## 3. Cross-Repo Grounding & Prior-Epic Continuity

1. **Bidirectional Producer ↔ Consumer Verification**: When a change introduces or modifies cross-repo wire fields, exports, or importable deliverables, inspect *both* the producing handler/DB schema and the consuming repository's live surface (endpoints, tables, canonical vocabulary, DTO readers) in read-only mode with `file:line` evidence before Gate 1. Absence from `shared-contracts/` proves contract absence, never consumer absence.
2. **Prior-Epic Follow-Up Check**: Before presenting `include` / `split` / `ignore` options for a contract warning or scope item, grep `.devtool/epic/` (English SSOT only — never Vietnamese mirrors per `CRITICAL_RULES.md` §11) for the RFC/GAP ID, key field names, `"split into"`, and `"follow-up"`, and display any standing prior decisions alongside the options.

## 4. Hardened Spec Self-Review Checklist

Run these four checks alongside the six standard self-review items before requesting Gate 1 approval:

1. **Concurrency & Check-Then-Act Audit**: For any shared mutable state, list every suspension, `await`, or lock-release boundary between the check and the protected use (including retry sends), name the exact mutating operation per step, list excluded callers, and specify single-flight or concurrency bounds for repeated background work.
2. **Pinned Existing-Test Audit**: Whenever a spec decision changes existing behaviour (startup sequence, events, defaults, contract-gate timing, CLI outputs), grep existing tests asserting the old behaviour and list them in the spec as expected changes; never claim a prior suite stays green without reading its affected assertions.
3. **Worst-Case Numeric Safety Bounds**: For every numeric bound claim (`"cannot exceed"`, `"at most"`, `"never more than"`), write the worst-case inputs inline and recompute the arithmetic; rewrite estimate-based guards as bounds on system-controlled quantities.
4. **Existing-Code Behaviour Citations**: For every sentence claiming an existing script or module `"already"`, `"as today"`, or `"the existing X"` behaves a certain way, inspect its actual function body (not merely its name or signature) and cite `path:L<start>-L<end>`, or rewrite the claim as a new requirement to implement.
