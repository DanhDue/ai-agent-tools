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
   - **Cause**: Give the cause one of three labels: `reproduced by replay`, `not reproduced` or `not replayable`. "Likely" is not one of them. List every deterministic stage after the suspected one that can change the same field, and replay those stages on the stored input. Do not place a fix before the cause has a label.
   - **Claims about a test**: "Test X cannot fail when Y breaks" is also a claim about a run: break Y and run X, or mark it `[unrun]`.
   - **Extent**: Count the places from the sink, not only from the pattern: every function that reaches the transport, including helpers that take the varying part as an argument, and the screen that calls each one. When the goal is one shared implementation, list every place that exists before you present options, including the correct copies, the senders and the scripts that configure them. Search by symbol, configuration key, wire name and default value.
3. **Composition-Root & Queued-Task Grounding**: Before you present options, open the DI / composition-root registration that constructs the object in the running application, for every premise about how it is built or run, and cite the line. A `MUST` in a rule file is a requirement, not evidence of what the code does. In a checkout that other sessions share, read code at the committed revision (`git show HEAD:<path>` or a clean worktree), and ask the same of every subagent. For every defect or lifecycle premise cited from code or an earlier erratum, also grep queued `.devtool/features/*.md` and `.devtool/epic/*/task_*.md` (English SSOT only — never Vietnamese mirrors per `CRITICAL_RULES.md` §11) for that class/symbol name.
4. **Probe Before Presenting Runtime Options**: Before presenting approach options whose value depends on a runtime behaviour, run a minimal throwaway read-only probe through the application's own wiring — or explicitly label the scenario `[unrun]` and state what observation would refute it. A path that production has never called is unverified until one run with the real dependencies; a dry run with stand-ins does not count. A risk of the form "not used in production today" names the step that retires it.
5. **Async / Batch Call-Chain Dependency Probe**: When migrating synchronous calls onto a batch, queue, or deferred transport, inspect every prompt/request builder for carried-over output dependencies (context windows, running ledgers), record the longest dependency chain, and derive round-trip, polling, and approval cadence from that chain. For a batch or queue mode of a provider, read the price page for the exact model id, list every billing mode, and compare each with that chain and with any price table in the repository.
6. **UI Surface Reality & Implicit-Reset Audit**:
   - Before placing a feature entry on an existing UI screen, verify and record (a) an active navigation path from the application shell reaching it, (b) the real data source populating it (not hardcoded placeholder constants), and (c) for each dialog, toast or other shared part that the feature relies on, the line where the target page mounts the component that renders it.
   - Any design that removes an implicit hard reset (full document reload → SPA soft navigation, process restart → reuse, cache flush → retention) is a behaviour-changing `migration` or `refactor` and must list every affected destination with first-entry and repeat-visit behaviour.
7. **Live Process Logs & Reviewer Independence**:
   - Before asking the user for runtime logs during problem exploration, inspect running project processes, shell redirect/`tee` targets, and project log/state directories.
   - Before proposing a reviewer, critic, or verifier role in a design, inspect `python3 scripts/dev_config.py status` and state any model-family overlap with the authoring persona.
8. **Offline-First Local Cache Clock Domain**: For offline-first optimistic UI overlays, never compare client wall-clock timestamps against `server_timestamp` (anchor on client `fetchedAtLocalMs` or outbox state) and bound response-triggered credential/cache refreshes to single-flight max-1 retry.
9. **Provider Settings & Manual Checks**: A decision or a manual check that depends on a provider setting quotes the provider's documentation. A setting that you cannot find there is an open risk, not a checkbox. For a check in an app, name the feature flags of that build. For each case that a person will try, cite the server code that gives the expected answer for that role, and show with one read-only call that the route is mounted. A case without both is marked `not reachable yet`.
10. **Server Limits and Status in a Mockup**: Before a design or mockup surfaces a server limit, usage figure or status, read [Client-Disabled Actions in Mockups](../../dev-implementation/references/ui-and-test-lessons.md#client-disabled-actions-in-mockups).

## 3. Cross-Repo Grounding & Prior-Epic Continuity

1. **Bidirectional Producer ↔ Consumer Verification**: When a change introduces or modifies cross-repo wire fields, exports, or importable deliverables, inspect *both* the producing handler/DB schema and the consuming repository's live surface (endpoints, tables, canonical vocabulary, DTO readers) in read-only mode with `file:line` evidence before Gate 1. Absence from `shared-contracts/` proves contract absence, never consumer absence. When a design reads a field of a stored document in a new place, find the accessor that other code already uses for that fact, and copy its order of names and its default. Count every name of the field in the stored data, not only the one that the design uses.
2. **Prior-Epic Follow-Up Check**: Before presenting `include` / `split` / `ignore` options for a contract warning or scope item, grep `.devtool/epic/` (English SSOT only — never Vietnamese mirrors per `CRITICAL_RULES.md` §11) for the RFC/GAP ID, key field names, `"split into"`, and `"follow-up"`, and display any standing prior decisions alongside the options.

## 4. Hardened Spec Self-Review Checklist

Run these checks alongside the six standard self-review items before requesting Gate 1 approval:

1. **Concurrency & Check-Then-Act Audit**: For any shared mutable state, list every suspension, `await`, or lock-release boundary between the check and the protected use (including retry sends), name the exact mutating operation per step, list excluded callers, and specify single-flight or concurrency bounds for repeated background work.
2. **Pinned Existing-Test Audit**: Whenever a spec decision changes existing behaviour (startup sequence, events, defaults, contract-gate timing, CLI outputs), grep existing tests asserting the old behaviour and list them in the spec as expected changes; never claim a prior suite stays green without reading its affected assertions. Search by effect as well as by name. `grep -rl <file name> <test roots>` finds the tests that read a changed file. For a changed size, spacing, colour or default, run the owning suite once with the new value in a scratch copy, and list every failing assertion with its new expected value. For a changed shared default, also list the call sites that override only a part of it.
3. **Worst-Case Numeric Safety Bounds**: For every numeric bound claim (`"cannot exceed"`, `"at most"`, `"never more than"`), write the worst-case inputs inline and recompute the arithmetic; rewrite estimate-based guards as bounds on system-controlled quantities.
4. **Existing-Code Behaviour Citations**: For every sentence claiming an existing script or module `"already"`, `"as today"`, or `"the existing X"` behaves a certain way, inspect its actual function body (not merely its name or signature) and cite `path:L<start>-L<end>`, or rewrite the claim as a new requirement to implement.
5. **Markers on Mutable Records**: For each rule of the form "a marker, key or flag travels with record X through stage Y", list every statement in Y that creates, splits, merges, removes or replaces X (`file:line`), and say what happens to the marker at each one.
6. **Commands in the Document**: Run every shell block that a person will run, copied from the file, in the shell of that person and in bash, and compare the output with what the document says. In zsh, write `${var}` before a colon, because `"$b:src"` is a substitution, and loop with `while read`, because an unquoted list is not split. When a check passes by printing nothing, run it once on an input where it must print.
