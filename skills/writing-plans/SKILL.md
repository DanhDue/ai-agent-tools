---
name: writing-plans
description: Use when you have a spec or requirements for a multi-step task, before touching code
---

# Writing Plans

## Overview

Write comprehensive implementation plans assuming the engineer has zero context for our codebase and questionable taste. Document everything they need to know: which files to touch for each task, code, testing, docs they might need to check, how to test it. Give them the whole plan as bite-sized tasks. DRY. YAGNI. TDD. Frequent commits.

Assume they are a skilled developer, but know almost nothing about our toolset or problem domain. Assume they don't know good test design very well. Crucially, plans must define bite-sized steps that not only cover unit TDD, but also **Integration Test Planning & Boundary Edge Cases** (empty states, errors, timeouts, race conditions). For any Web or UI deliverables, the plan MUST include a dedicated **Browser Verification** step using **hermetic Playwright E2E assertions and screenshot capture** as the primary automated gate (with optional interactive Chrome DevTools via `browser_subagent` pre-flight checked for `DevToolsActivePort` and falling back to Playwright in isolated multi-profile `HOME` environments).

**Announce at start:** "I'm using the writing-plans skill to create the implementation plan."

**Context:** If working in an isolated worktree, it should have been created via the `d3nexus:using-git-worktrees` skill at execution time, bootstrapped with `bootstrap_worktree.sh` (seeding gitignored codegen and `secureFiles/`), and confirmed to have baseline analyzer parity before Task 1 begins.

**Save plans as one English-only file:**

- `docs/superpowers/plans/YYYY-MM-DD-<feature-name>.md` (a legacy `.en.md` plan is accepted, not produced)
- (User preferences for plan location override this default)

The plan MUST carry a linked table of contents covering every `##` and `### Task` section. Produce
a Vietnamese explanation only when Role 1.0 explicitly asks for it.

The plan MUST strictly satisfy **Markdown & Diagram Lint Standards**:
- **Markdown Lint**: Single H1 title, no skipped heading levels, space after `#`, no trailing punctuation in headings, language tags on all fenced code blocks (no bare fences), and formatting hygiene (no trailing whitespace, no hard tabs).
- **Mermaid Standards**: ALWAYS use `flowchart TD/LR` (NEVER legacy `graph TD/LR`), double-quote node labels containing special characters/parentheses/brackets/colons (e.g. `node["Text (Details)"]`), use clean alphanumeric IDs, and avoid trailing semicolons.
- **Graphviz (DOT) Standards**: Follow semantic shapes (`diamond` for decisions `?`, `box` for actions, `plaintext` for commands, `ellipse` for states, `octagon` for warnings, `doublecircle` for start/complete), semicolons on every statement, and quoted labels.

## Mandatory Integration & Edge Case Testing

Unit tests in isolation are necessary but insufficient to guarantee that a feature works end-to-end. When writing implementation plans:

1. **Map Critical Use Cases to Integration Tests**:
   - If the feature introduces or modifies user flows, APIs, or database interactions, the plan MUST include an explicit integration test step or dedicated integration task that exercises the end-to-end contract.
   - Test full data paths: UI/Action -> Controller/Reducer -> Store/Repository -> Mock/Live Backend -> UI State update.

2. **Exhaustive Edge Case Verification**:
   For every feature, the plan MUST explicitly define test steps covering:
   - **Boundary inputs**: Null, undefined, empty strings/collections, zero, negative, maximum limits.
   - **Error states & resilience**: Network timeouts, 4xx/5xx HTTP errors, malformed payloads, storage failures.
   - **Concurrency & race conditions**: Rapid consecutive clicks/toggles, cancellation, debouncing, state transitions.

3. **Live Web Browser Verification (For Web / UI Deliverables)**:
   - Component unit tests and DOM mocks do not prove that a web page actually renders or behaves correctly in a real browser engine.
   - Any task that creates or modifies web pages, UI components, styling, or browser interactions MUST include a **Browser Verification** step with **hermetic Playwright E2E assertions and screenshot capture** (running against project-local bundled Chromium independent of host `HOME`) as the primary automated browser gate.
   - Interactive Chrome DevTools (`browser_subagent`) is an optional visual pass that MUST run a pre-flight check for `DevToolsActivePort` in the active Chrome user data directory and fall back cleanly to hermetic Playwright E2E + screenshots whenever `DevToolsActivePort` is absent (`ENOENT`) in isolated multi-profile `HOME` environments.
   - Specify the exact operational steps:
     1. Build and launch the dev or preview server (e.g. `npm run dev` or `npx --no-install astro preview --port 4324`).
     2. Run the hermetic Playwright E2E suite (e.g. `npx --no-install playwright test`) to exercise interactive flows, assert DOM text/states and CSS layout geometry, enforce zero unexpected console errors, and capture screenshot artifacts.
     3. Optional interactive visual pass: pre-flight check `DevToolsActivePort` in the active Chrome user data directory; if present, dispatch `browser_subagent` to inspect visual hierarchy and record a WebP (`.webp`) interaction artifact; if absent, record the fallback to hermetic Playwright E2E + screenshots and proceed without stalling.

4. **100% BDD & Edge Case Traceability**:
   - Every use case and boundary edge case identified in the spec MUST map to an explicit automated test step (unit test step for Tier A, integration test step for Tier C).
   - Never write an edge case requirement without an accompanying executable test step.

5. **Quality-Manifest Verification Commands & No Bare `npx`**:
   - Run `d3nexus resolve-quality --files <planned_files>` (when `.agents/quality/*-quality.json` exists) before locking task files and test steps to derive canonical/forbidden test roots, dual Web V8 LCOV unit + Playwright E2E rules, `coverage_floors.json` ratchets, referencing `?v=` templates, and `$D3NEXUS_KIT/skills`-interpolated scoped `type_check`/`lint` commands (never emit unexpanded `{skills_dir}` or `{base_ref}` literals).
   - Never write bare `npx <bin>` in plan steps or verification commands (bare `npx` can hang on interactive install prompts in headless subagents) — always pass `npx --no-install <bin>` (or explicit `npx --yes --package <pkg> <bin>` when a non-interactive install is intentionally required).
   - Whenever a task adds a write-keyed save hook, migration, or post-write invariant on a persisted record, grep every writer and constructor of that record across the repository and include all of them in the plan so no alternate write path bypasses the hook.

## Reviewing a Written Plan

Before handing a plan to an executor, dispatch a reviewer subagent using
[`plan-document-reviewer-prompt.md`](plan-document-reviewer-prompt.md). A plan that reads well to
its author and is missing a step reads exactly the same either way. Review the plan and apply every
content fix to it.

## Scope Check

If the spec covers multiple independent subsystems, it should have been broken into sub-project specs during `dev-brainstorming`. If it wasn't, suggest breaking this into separate plans — one per subsystem. Each plan should produce working, testable software on its own.

## File Structure

Before defining tasks, map out which files will be created or modified and what each one is responsible for. This is where decomposition decisions get locked in.

- Design units with clear boundaries and well-defined interfaces. Each file should have one clear responsibility.
- You reason best about code you can hold in context at once, and your edits are more reliable when files are focused. Prefer smaller, focused files over large ones that do too much.
- Files that change together should live together. Split by responsibility, not by technical layer.
- In existing codebases, follow established patterns. If the codebase uses large files, don't unilaterally restructure - but if a file you're modifying has grown unwieldy, including a split in the plan is reasonable.
- When `.agents/contract_map.json` exists, mark each planned file that one of its `paths` globs matches.

This structure informs the task decomposition. Each task should produce self-contained changes that make sense independently.

## Task Right-Sizing

A task is the smallest unit that carries its own test cycle and is worth a
fresh reviewer's gate. When drawing task boundaries: fold setup,
configuration, scaffolding, and documentation steps into the task whose
deliverable needs them; split only where a reviewer could meaningfully
reject one task while approving its neighbor. Each task ends with an
independently testable deliverable.

## Bite-Sized Task Granularity

**Each step is one action (2-5 minutes):**
- "Write the failing test" - step
- "Run it to make sure it fails" - step
- "Implement the minimal code to make the test pass" - step
- "Run the tests and make sure they pass" - step
- "Commit" - step

## Plan Document Header

**Every plan MUST start with this header:**

```markdown
# [Feature Name] Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use d3nexus:subagent-driven-development (recommended) or d3nexus:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** [One sentence describing what this builds]

**Architecture:** [2-3 sentences about approach]

**Tech Stack:** [Key technologies/libraries]

**Spec:** [path to the spec/design doc this plan implements — the plan
argues from the spec, so the spec travels with it; executors read both]

## Table of Contents

[A linked entry for every major section and every `### Task` heading]

## Global Constraints

[The spec's project-wide requirements — version floors, dependency limits,
naming and copy rules, platform requirements — one line each, with exact
values copied verbatim from the spec. Every task's requirements implicitly
include this section.]

---
```

## Task Structure

````markdown
### Task N: [Component Name]

**Files:**
- Create: `exact/path/to/file.py`
- Modify: `exact/path/to/existing.py:123-145`
- Test: `tests/exact/path/to/test.py`, plus every test file that reads a changed file (`grep -rl <file name> <test roots>`)

**Interfaces:**
- Consumes: [what this task uses from earlier tasks — exact signatures]
- Produces: [what later tasks rely on — exact function names, parameter
  and return types. A task's implementer sees only their own task; this
  block is how they learn the names and types neighboring tasks use.]

- [ ] **Step 1: Write the failing test**

```python
def test_specific_behavior():
    result = function(input)
    assert result == expected
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/path/test.py::test_name -v`
Expected: FAIL with "function not defined"

- [ ] **Step 3: Write minimal implementation**

```python
def function(input):
    return expected
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/path/test.py::test_name -v`
Expected: PASS

- [ ] **Step 5: Integration, Edge Case & Static Quality Checks (if touching workflows/data/APIs)**

Write & run integration test exercising multi-component flow and boundary edge cases (empty payload, timeout, error fallback), plus the `$D3NEXUS_KIT/skills`-interpolated scoped `type_check`/`lint` commands and required unit/LCOV tests resolved via `d3nexus resolve-quality --files <planned_files>` (never bare `npx <bin>` — use `npx --no-install` or explicit `npx --yes --package <pkg>`):
Run: `npm test tests/integration/test_flow.test.ts` (or `pytest tests/integration/...`)
Expected: PASS with 100% boundary coverage

- [ ] **Step 6: Browser Verification (for Web / UI Tasks)**

Launch the preview/dev server and run the primary hermetic Playwright E2E gate:
1. Run `npx --no-install playwright test` against `http://localhost:<port>/<route>` (project-local bundled Chromium, independent of host `HOME`)
2. Assert interactive DOM states, layout geometry, and zero console exceptions
3. Capture and save screenshot artifacts for the verified views
4. Optional interactive supplement: pre-flight check `DevToolsActivePort` in the active Chrome user data directory; if present, dispatch `browser_subagent` for an interactive `.webp` visual pass; if absent (`ENOENT` in isolated `HOME`), record the fallback to hermetic Playwright E2E + screenshots and proceed without stalling
5. When manual or live-cache smoke validation is required, include a 4-point manual smoke preamble (preconditions, exact launch command, observable pass signal, and cleanup/rollback step). Run final verification suites on a clean/immutable tree and inspect full log files rather than piping unfiltered runs through `| tail`. A step that runs the whole regression suite names the limits it needs (`--wall-timeout-secs`, `--max-pgid-rss-mb`), measured once. A task that hardens a test names three outcomes: the changed test fails when Y is broken (the gap is closed); it cannot be made to fail (stop and report); the old test already fails (close the gap as not reproducible).

- [ ] **Step 7: Commit**

```bash
git add tests/path/test.py src/path/file.py
git commit -m "[SCOPE] Add specific feature" -m "- <what this step changed>"
```
````

## No Placeholders

Every step must contain the actual content an engineer needs. These are **plan failures** — never write them:
- `TBD`, `TODO`, "implement later", "fill in details"
- "Add appropriate error handling" / "add validation" / "handle edge cases"
- "Write tests for the above" (without actual test code)
- "Similar to Task N" (repeat the code — the engineer may be reading tasks out of order)
- Steps that describe what to do without showing how (code blocks required for code steps)
- References to types, functions, or methods not defined in any task

## Self-Review

After writing the complete plan, look at the spec with fresh eyes and check the plan against it. This is a checklist you run yourself — not a subagent dispatch.

**1. Spec coverage:** Skim each section/requirement in the spec. Can you point to a task that implements it? List any gaps.

**2. Placeholder scan:** Search your plan for red flags — any of the patterns from the "No Placeholders" section above. Fix them.

**3. Type consistency:** Do the types, method signatures, and property names you used in later tasks match what you defined in earlier tasks? A function called `clearLayers()` in Task 3 but `clearFullLayers()` in Task 7 is a bug.

**4. Markdown & Diagram lint check:** Does the plan strictly adhere to markdown lint standards (all code blocks tagged with language, no skipped headings, clean formatting)? Do any embedded Mermaid diagrams use modern `flowchart` instead of legacy `graph`, with quoted special-character labels? Do any DOT diagrams follow standard semantic shapes and statement semicolons?

**5. Integration & Edge Case Verification Check:** Does the plan specify tests for boundary edge cases (empty states, errors, race conditions)? If the plan touches Web/UI code, does it mandate a hermetic Playwright E2E + screenshot verification gate as primary and include a `DevToolsActivePort` pre-flight with Playwright fallback for any optional interactive `browser_subagent` steps?

Plans that split inline text or restyle an existing dialog: read [Inline DOM Split Line-Wrap Probe](../dev-implementation/references/ui-and-test-lessons.md#inline-dom-split-line-wrap-probe) and [Restyling Existing Dialogs and Real-Font Widths](../dev-implementation/references/ui-and-test-lessons.md#restyling-existing-dialogs-and-real-font-widths).

If you find issues, fix them inline. No need to re-review — just fix and move on. If you find a spec requirement with no task, add the task.

Verify the plan mechanically after all fixes:

```bash
python3 skills/doc_quality_check/resources/scripts/check_document.py \
  --require-toc docs/superpowers/plans/YYYY-MM-DD-<feature-name>.md
python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_task_contract.py" \
  --check-plan docs/superpowers/plans/YYYY-MM-DD-<feature-name>.md
```

## Execution Handoff

After saving the plan, offer execution choice:

**"Plan complete and saved to `docs/superpowers/plans/<filename>.md`. Two execution options:**

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?"**

**If Subagent-Driven chosen:**
- **REQUIRED SUB-SKILL:** Use d3nexus:subagent-driven-development
- Fresh subagent per task + two-stage review

**If Inline Execution chosen:**
- **REQUIRED SUB-SKILL:** Use d3nexus:executing-plans
- Batch execution with checkpoints for review
