---
name: dev-brainstorming
description: "Turns an idea for code work into an approved design spec through collaborative dialogue — clarifying questions, two or three alternatives, and a design the user approves section by section. Use it before creating features, building components, adding functionality or changing behaviour. When the deliverable is a document rather than code, use doc-brainstorming instead."
---

# Brainstorming Code Work Into Designs

Help turn ideas for code work into fully formed designs and specs through natural collaborative
dialogue. The sibling skill for document deliverables is `doc-brainstorming`; the router that picks
between them is `brainstorming`.

Start by understanding the current project context, then explore one topic at a time to refine the idea. Once you understand what you're building, present the design and get user approval.

<HARD-GATE>
Do NOT invoke any implementation skill, write any code, scaffold any project, create `implementation_plan.md`, or take any implementation action until you have presented a design and the user has approved it. This applies to EVERY project regardless of perceived simplicity. Proposal-agreement replies (*"go with the proposal"*, *"làm theo đề xuất"*, *"chốt theo đề xuất"*) lock the design choice into the spec only and never authorize skipping Gate 1 or editing code.

Writing `implementation_plan.md` IS bypassing this gate — d3nexus replaces the native planning mode.
</HARD-GATE>

## Anti-Pattern: "This Is Too Simple To Need A Design"

Every project goes through this process. A todo list, a single-function utility, a config change — all of them. "Simple" projects are where unexamined assumptions cause the most wasted work. The design can be short (a few sentences for truly simple projects), but you MUST present it and get approval.

## Checklist

You MUST create a task for each of these items and complete them in order:

1. **Explore project context** — check files, docs, recent commits; stamp Stage 1 inception once with `d3nexus resume-context --state --epic <topic_slug> --role architect --status "Stage 1: Brainstorming design spec"` (`d3nexus resume-context` runs the kit's `resume_context.py`; add `--no-sync-title` to every call when the repo keeps an uncommitted `.vscode/settings.json`)
2. **Check the problem space is settled** — if nobody has validated who the customer is or which
   need is underserved, stop here and route to `lean-product-lifecycle` (see Upstream Escape below)
3. **Offer visual companion** (if topic will involve visual questions) — this is its own message, not combined with a clarifying question. See the Visual Companion section below.
4. **Ask clarifying questions** — one topic at a time, understand purpose/constraints/success criteria
5. **Propose 2-3 approaches** — with trade-offs and your recommendation
6. **Present design** — in sections scaled to their complexity, get user approval after each section
7. **Write design docs** — save the English-only spec to
   `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md` with a complete table of contents, then
   commit it (relocated into `.devtool/epic/<epic_name>/` later if routed to dev-designer — see
   Routing After Approval)
8. **Spec self-review** — quick inline check for placeholders, contradictions, ambiguity, scope (see below)
9. **User reviews written spec** — ask user to review the spec file before proceeding
10. **Route to the next skill** — one of three routine exits, see Routing After Approval below

## Process Flow

```mermaid
flowchart TD
    A["Explore project context"] --> A2{"Problem space validated?"}
    A2 -->|"no — customer or need unknown"| LP((("Route to lean-product-lifecycle")))
    A2 -->|yes| B{"Visual questions ahead?"}
    B -->|yes| C["Offer Visual Companion<br>(own message, no other content)"]
    B -->|no| D["Ask clarifying questions"]
    C --> D
    D --> E["Propose 2-3 approaches"]
    E --> F["Present design sections"]
    F --> G{"User approves design?"}
    G -->|no, revise| F
    G -->|yes| H["Write design doc"]
    H --> I["Spec self-review<br>(fix inline)"]
    I --> J{"User reviews spec?"}
    J -->|changes requested| H
    J -->|approved| K{"Scale?"}
    K -->|"epic-scale"| L((("Invoke dev-designer skill")))
    K -->|"one plan"| M((("Invoke writing-plans skill")))
```

**The terminal state is invoking exactly one of three skills: `dev-designer`, `writing-plans`, or `lean-product-lifecycle` — never two, and never any other skill.** Do NOT invoke frontend-design, mcp-builder, or any other implementation skill directly from dev-brainstorming.

### Upstream Escape — when the problem space was never validated

`lean-product-lifecycle` routes *down* here for small work, but historically there was no route back
*up*. A session that discovered nobody had validated the customer could only carry on downhill into a
spec — the Build Trap with better paperwork. This is that route.

**Fire it at step 2, before the clarifying questions.** Those questions are Stage 1 of
`lean-market-discovery` asked less rigorously; asking them first makes the user answer the same
things twice, which is exactly the friction that makes people stop using a gate.

Stop and recommend `lean-product-lifecycle` when **either** is true:

- Nobody can name the target customer as a specific segment, only as "users" or "the business".
- The underserved need is asserted rather than evidenced — no interviews, no data, no ranking of
  importance against satisfaction.

Say plainly what it costs and what it saves: a few days of discovery against building the wrong
thing. Then hand over whatever context this session already gathered, so Stage 1 does not start cold.

If the user decides to proceed anyway, that is their call — record the unvalidated assumption in the
spec's risks section and continue.

### Routing After Approval

Once the spec is approved (and has passed self-review), decide which skill picks it up next:

- **Invoke `dev-designer`** when the approved spec describes epic-scale work: multiple independent components/services, a design that will need Kanban task breakdown and architecture/use-case/sequence diagrams, or the user explicitly called it an "epic" or large feature. Before invoking, relocate the spec file from `docs/superpowers/specs/` into `.devtool/epic/<epic_name>/` (creating the directory if `dev-designer` hasn't run for this epic yet), copy any approved Visual Companion HTML mockups from `.superpowers/brainstorm/` into `.devtool/epic/<epic_name>/assets/` and link them under `Approved Visual Companions` in the spec, fix any relative links inside the moved file, then pass its path as input — this keeps the spec, approved mockup assets, HLD, and task files for one epic all in the same directory instead of split across `docs/`, `.superpowers/`, and `.devtool/`.
- **Invoke `writing-plans`** (as before) for everything else — a single-component feature, bugfix, or small enough scope that one implementation plan covers it without a separate HLD.

The deliverable decides, not the amount of writing involved. **If the work changes a file that ships in the build, it is code**, however much prose it also produces.

### Correction — when this is the wrong variant

The `brainstorming` router decides which variant a session enters. This section covers the other
case: the branch was chosen, and chosen wrongly.

If you discover mid-session that **nothing this work produces will ship in the build**, stop and
hand over to `doc-brainstorming`. Restart inception there; do not carry a half-written code-oriented
spec across as though it were approved.

This fires on a discovery, not on a decision. It is deliberately not an edge in the process flow
above — "is this actually a document?" is the router's question to ask at the start, not this
skill's question to keep asking.

If brainstorming decomposed the original request into multiple sub-project specs, route **each spec independently** — do not merge multiple specs into a single dev-designer invocation. Each spec keeps its own spec → design → implementation lineage.

### Complete End-to-End Epic Lifecycle

Routing to `dev-designer` enters the governed Epic Lifecycle. The stage sequence, the five
approval gates, and the handoff artefact each stage owes the next are defined in one place —
the **[`dev-lifecycle`](../dev-lifecycle/SKILL.md)** skill. Do not restate them here; this
skill owns Stage 1 and Gate 1 only.

---

## The Brainstorming Mindset

To ensure this is a true creative collaboration and not just a rigid interrogation, you MUST adopt the following mindset during the session:
- **No Early Judgment:** Never immediately reject a user's idea as "bad practice". Postpone judgment, accept the idea, and analyze its trade-offs constructively.
- **The "Yes, and..." Principle:** Build on the user's suggestions. Instead of just replacing their idea with yours, find ways to combine and refine them (e.g., "That's a great approach, AND we could make it even better by...").
- **Encourage Wild Ideas:** When proposing your 2-3 approaches, do not just offer standard, safe boilerplate solutions. Always include at least one creative, unconventional, or "out-of-the-box" alternative to spark new perspectives.
- **Reverse Brainstorming:** Use negative/reverse thinking to uncover hidden flaws. Ask yourself or the user: "How could this design fail catastrophically?", "What is the worst possible way to implement this?", or "How could a malicious user exploit this?". Use these counter-weights to bulletproof the final design.

## The Process

**Understanding the idea:**

- Check out the current project state first (files, docs, recent commits)
- **Empirical & Platform Grounding Probes:** Read [`references/grounding-and-self-review.md`](references/grounding-and-self-review.md) whenever handling a supplied brief, probing external CLIs/APIs/parsers, inspecting cross-repo consumers/producers, checking runtime DI/surface wiring, or running Step 8 Spec Self-Review:
  - Before proposing numeric thresholds, weights, or signal cutoffs, run a read-only probe over real curves/artifacts in the repo to verify the premise is non-degenerate and falsifiable.
  - Verify upgrade/dependency premises on the target runtime/OS, confirm live mounted routes/consumers with active navigation + real data sources (not dead modules), and inspect any named external reference source directly before adopting its contract.
  - When Hub/Satellite repos or a shared database exist, inspect both live producer handler/DB schema and consuming repository surfaces (`file:line`) alongside `shared-contracts/` so spec assumptions match physical reality (absence from `shared-contracts/` does not prove consumer absence).
  - **Supplied-brief fast path:** When the user pastes a comprehensive architectural brief upfront, follow [Section 1 of `references/grounding-and-self-review.md`](references/grounding-and-self-review.md#1-supplied-brief-fast-path): verify claims against the codebase (opening the spec with `## Premises Checked Against the Repository`), honour read-only/doc-only scope instructions, diff against producer `Non-Goals`/`Spec Errata`, inventory named artefacts, and ask only unresolved blocking deltas.
- **Contract check and warn only protocol:** If `shared-contracts/` exists (physical directory = Hub, symlink = Satellite), run the read-only `sync_contracts.py check --domain <domain>` and `brief` from `d3nexus:sync-shared-contracts`. Apply a strict check and warn only rule:
  - NEVER edit contract files, NEVER run `ack`, and NEVER modify application source code during brainstorming.
  - Always verify Layer 1 baseline-diff `Added Endpoints` directly against actual client transport files, even when Layer 3 heuristic scanning reports `FOUND_IN_CODE`.
  - When `.agents/contract_map.json` exists, compare the files that the design will change with its `paths` globs as soon as you know them. Each hit is a contract warning, even when `check` reports no drift.
  - Before presenting `include` / `split` / `ignore` options for a contract warning or scope item, grep `.devtool/epic/` (English SSOT only — never Vietnamese mirrors per `CRITICAL_RULES.md` §11) for the RFC/GAP ID, field names, `"split into"`, and `"follow-up"`, and display any standing prior decisions alongside the options.
  - Present contract warnings (active drift, `MISSING_IN_CODE` items, or user ideas touching routes, DTOs, payloads, schemas, or pipeline states) in a dedicated visible message to the user before presenting the design or invoking any blocking question-card tool (see [`antigravity-tools.md`](../using-superpowers/references/antigravity-tools.md)).
  - Pause for an explicit human decision on **each** contract warning:
    1. `include in this epic` — planned into this epic's scope;
    2. `split into a named follow-up epic` — deferred to a distinct follow-up epic;
    3. `ignore with explicit rationale` — recorded as intentionally skipped with reasoning.
  - Silence is never consent: Gate 1 cannot pass while any warning lacks a user decision.
  - Persist all decisions (or a one-line clean `snapshot_id` / absent-`shared-contracts/` confirmation note) under `## Shared Contract Warnings` in the spec so `dev-designer` consumes them during task decomposition.
- Before asking detailed questions, assess scope: if the request describes multiple independent subsystems (e.g., "build a platform with chat, file storage, billing, and analytics"), flag this immediately. Don't spend questions refining details of a project that needs to be decomposed first.
- If the project is too large for a single spec, help the user **group features into Core Epics/Themes** (e.g., Identity, Payment Gateway, Core Wallet) instead of randomly splitting them. Ask: what are the independent pieces, how do they relate, and what order should they be built? Then brainstorm the first sub-project through the normal design flow. Each sub-project gets its own spec → plan → implementation cycle.
- For appropriately-scoped projects, explore **one topic at a time** to refine the idea: ask one question per plain-prose message, or — when the harness provides a structured multi-question card tool (`ask_question`) — batch genuinely independent questions on that single topic (never questions whose phrasing depends on another answer in the batch, and always render prerequisite summaries or contract warnings in a visible turn before calling the card tool; see [`antigravity-tools.md`](../using-superpowers/references/antigravity-tools.md)).
- Prefer multiple choice questions when possible, but open-ended is fine too. When a request says `"like X"` or `"same mechanism as X"` about an existing flow, explicitly clarify whether it is a step inside `X` or a new parallel flow beside `X`.
- Apply the **5W1H** framework to shape clarifying questions. Focus on understanding (purpose, constraints, success criteria):
  - **Who:** Who is the end user? Who will use or be affected by this?
  - **Why:** Why is this feature needed? What core pain point does it solve?
  - **What:** What is the expected final outcome? What are the technical or business constraints?
  - **Where/When:** Where does this live in the system? In what state is it triggered?
  - **How:** What are the acceptance criteria? How will we know if it is successful?

**Exploring approaches:**

- Before you propose, once you know the files, run `python3 "$SKILL_DIR"/../dev-implementation/resources/scripts/sync_task_status.py check-conflicts --files <paths>` (`SKILL_DIR` is the folder of this file): it shows the branches, worktrees and tasks that change the same files. Exit `1` is a conflict with an active task; notes alone keep exit `0`.
- Propose 2-3 different approaches with trade-offs; when options differ in mechanism, open with one concrete defect scenario, explain each option by what happens in that scenario before naming the mechanism, and include a side-by-side consequence comparison table before asking for a choice.
- Verify current user-visible baseline behaviour before framing an option's change as a cost or drawback (or mark it `[unverified]`), and run a minimal throwaway probe (or mark `[unrun]`) before presenting options resting on runtime behaviour.
- Present options conversationally with your recommendation and reasoning, leading with your recommended option. Agreement on an approach locks it into the design spec only — never skip Gate 1 or begin editing code.

**Presenting the design:**

- Once you believe you understand what you're building, open the design presentation with a plain-words structural inventory of any newly added job types, queues, services, and entry points, then present the design in sections.
- Scale each section to its complexity: a few sentences if straightforward, up to 200-300 words if nuanced
- Ask after each section whether it looks right so far
- Cover: architecture, components, data flow, error handling, testing
- **Dependency Mapping:** Explicitly list any assumptions, risks, and cross-feature/cross-team dependencies (e.g., "Does this feature block another one? Does it rely on a third-party API being ready?").
- Be ready to go back and clarify if something doesn't make sense

**Design for isolation and clarity — code deliverables:**

- Break the system into smaller units that each have one clear purpose, communicate through well-defined interfaces, and can be understood and tested independently
- For each unit, you should be able to answer: what does it do, how do you use it, and what does it depend on?
- Can someone understand what a unit does without reading its internals? Can you change the internals without breaking consumers? If not, the boundaries need work.
- Smaller, well-bounded units are also easier for you to work with - you reason better about code you can hold in context at once, and your edits are more reliable when files are focused. When a file grows large, that's often a signal that it's doing too much.

**Working in existing codebases:**

- Explore the current structure before proposing changes. Follow existing patterns. For multi-surface brownfield optimization or audit work, first map all connected features and handoffs with numbered bottlenecks, then resolve one numbered bottleneck per turn.
- Where existing code has problems that affect the work (e.g., a file that's grown too large, unclear boundaries, tangled responsibilities), include targeted improvements as part of the design - the way a good developer improves code they're working in.
- Don't propose unrelated refactoring. Stay focused on what serves the current goal.

## After the Design

**Documentation:**

- Write the validated design (spec) in **English only** (never mix languages in internal design docs, tasks, or commits) as a single file, stamping creator `- **PIC**: <profile>` resolved via `d3nexus resume-context --detect-profile`:
  - `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md` (a legacy `.en.md` spec is accepted, not produced)
  - (User preferences for spec location override this default)
  - The spec MUST contain a linked table of contents covering every `##` section. Produce a Vietnamese explanation only when Role 1.0 explicitly asks for it.
  - Every spec MUST include the section `## Shared Contract Warnings` documenting user decisions on contract warnings, or noting clean snapshot state / absence of `shared-contracts/`.
  - Every spec MUST include `## Non-Goals` (what the work leaves out) and `## Shipped Announcement` (plain prose, no code spans); see [spec-risk-sections](references/spec-risk-sections.md).
  - Every spec MUST include `## Observations Addressed`, whose body is `None.` or the table `Observation | Outcome | Still open` with the outcome `resolved` or `partial`.
  - **Markdown & Diagram Standards**: The document MUST adhere to markdown linting standards (single H1, no skipped heading levels, space after `#`, no trailing punctuation in headings, language tags on all fenced code blocks, clean formatting) and modern diagram standards:
    - **Mermaid**: Use `flowchart TD/LR` (NEVER legacy `graph TD/LR`), double-quote node labels containing special characters, parentheses `()`, brackets `[]`, braces `{}`, colons `:`, slashes `/`, ampersands `&` (e.g. `node1["Component (Core)"]`), use alphanumeric IDs, and avoid trailing semicolons.
    - **Graphviz (DOT)**: Semantic shapes (`diamond` for decisions `?`, `box` for actions, `plaintext` for commands, `ellipse` for states, `octagon` for warnings, `doublecircle` for start/complete), semicolons terminating every statement, and double-quoted multi-word labels.
  - If this spec is later routed to `dev-designer` (see Routing After Approval), it does not stay here — relocate it into the epic's own directory so every doc for that epic lives in one place.
- Before user review, verify the spec mechanically (and check `.gitignore` via `--check-git-ignore` / `d3nexus check-spec-path` before staging):
  ```bash
  python3 skills/doc_quality_check/resources/scripts/check_document.py \
    --check-git-ignore docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md
  python3 skills/doc_quality_check/resources/scripts/check_document.py \
    --require-toc --require-spec-sections docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md
  ```
  If `--check-git-ignore` exits `2`, stop and follow its 3 sanctioned options (pass untracked absolute path, ask repo owner before `git add -f`, or move to a tracked directory).
- Use elements-of-style:writing-clearly-and-concisely skill if available
- Commit the design document to git (if `auto_commit` is enabled):
  - Read `.agents/config.json` — check `auto_commit` setting
  - If `auto_commit: true` (default when absent): stage the spec path and commit with
    `git commit -m "[<TOPIC>] Add design spec"`; see
    [Commit Message Format](../../rules/CRITICAL_RULES.md#2-commit-message-format-universal-standard); no
    `Co-Authored-By` or other trailer
  - If `auto_commit: false`: skip commit and staging entirely. Print: "Skipping commit (auto_commit: false in .agents/config.json). File is ready for manual commit."

**Spec Self-Review:**
After writing the spec document, look at it with fresh eyes:

1. **Placeholder scan:** Any `TBD`, `TODO`, incomplete sections, or vague requirements? Fix them.
2. **Internal consistency:** Do any sections contradict each other? Does the architecture match the
   feature descriptions?
3. **Scope check:** Is this focused enough for one implementation plan, or does it need
   decomposition?
4. **Ambiguity check:** Could any requirement be interpreted two different ways? If the choice changes what the user gets, pays for or has counted, ask. Otherwise pick one and make it explicit. Mark every default and every `## Non-Goals` line that you chose yourself, so that Gate 1 shows them.
5. **Take a Step Back (Helicopter View):** Review the entire system holistically. Are the component boundaries logical? Do any features belong in a different epic or module? Shuffle them now before implementation begins.
6. **Markdown & Diagram lint check:** Does the document strictly pass markdown lint rules (language-tagged code fences, clean headings, no trailing whitespace)? Do all Mermaid diagrams use modern `flowchart` syntax (no legacy `graph`), with all special-character labels quoted? Do DOT diagrams follow semantic shapes and statement semicolons?
7. **Hardened grounding & safety checks:** Run the mandatory checks in [Section 4 of `references/grounding-and-self-review.md`](references/grounding-and-self-review.md#4-hardened-spec-self-review-checklist) (concurrency check-then-act/suspension points, pinned existing-test grep, worst-case numeric bound arithmetic, `file:line` function-body verification for every `"already"`/`"existing"` code claim, markers on mutable records, and the commands in the document).

Fix any issues inline. No need to re-review — just fix and move on.

**User Review Gate:**
Role 1.0 is the default second viewpoint at Gate 1 (no automatic external review runs before Gate 1). When Role 1.0 or the author requests an opt-in external cross-family adversarial read on the committed spec before Gate 1, run:

```bash
python3 skills/dev-implementation/resources/scripts/run_external_review.py run --kind principal --doc <spec_path> --base <base_branch> --auto-quota
```

Before halting for Gate 1 review, record the Choice A pending decision so the dashboard highlights human action (`d3nexus resume-context --pending-decision "Approve Gate 1 design spec" --decision-kind gate_1 --epic <topic_slug>`). After the spec review loop passes, ask the user to review the written spec before proceeding:

> "Spec written and committed to `<spec-path>`. Please review it and let me know if you want to
> make any changes before we start writing out the implementation plan."

Wait for the user's response. If they request changes, make them and re-run the spec review loop. For ambiguous short replies (e.g. `"okay, continue"`), ask one explicit confirmation question and wait — never state a reading and proceed in the same turn. Only proceed once the user explicitly approves.

**Implementation:**

- After explicit Gate 1 spec approval, record Gate 1 in `.devtool/GATE_LEDGER.md` via `d3nexus resume-context --gate 1 --epic <topic_slug> --approved "Spec approved" --confirm-text "<user reply>"` (bare ambiguous replies like `"continue"`/`"ok"` after approach selection are rejected; use `--revoke-gate 1 --epic <topic_slug>` if prematurely recorded) and persist architectural decisions using `d3nexus resume-context --state --epic <topic_slug> --role assistant` (or `d3nexus:save-context`).
- Apply the Routing After Approval rule above to pick the next skill: `dev-designer` (pass the spec's file path) for epic-scale work, or `writing-plans` for everything else.
- Do NOT invoke any other skill — those two, plus the `lean-product-lifecycle` escape at step 2 and the correction exit to `doc-brainstorming`, are the only valid next steps.

## Key Principles

- **One topic at a time** — don't overwhelm with unrelated or mutually dependent questions
- **Multiple choice preferred** - Easier to answer than open-ended when possible
- **YAGNI ruthlessly** - Remove unnecessary features from all designs
- **Explore alternatives** - Always propose 2-3 approaches before settling
- **Incremental validation** - Present design, get approval before moving on
- **Be flexible** - Go back and clarify when something doesn't make sense

## Visual Companion

A browser-based companion for showing mockups, diagrams, and visual options during brainstorming. Available as a tool — not a mode. Accepting the companion means it's available for questions that benefit from visual treatment; it does NOT mean every question goes through the browser.

**Offering the companion:** When you anticipate that upcoming questions will involve visual content (mockups, layouts, diagrams), offer it once for consent:
> "Some of what we're working on might be easier to explain if I can show it to you in a web browser. I can put together mockups, diagrams, comparisons, and other visuals as we go. This feature is still new and can be token-intensive. Want to try it? (Requires opening a local URL)"

**This offer MUST be its own message.** Do not combine it with clarifying questions, context summaries, or any other content. The message should contain ONLY the offer above and nothing else. Wait for the user's response before continuing. If they decline, proceed with text-only brainstorming.

**Per-question decision:** Even after the user accepts, decide FOR EACH QUESTION whether to use the browser or the terminal. The test: **would the user understand this better by seeing it than reading it?**

- **Use the browser** for content that IS visual — mockups, wireframes, layout comparisons, architecture diagrams, side-by-side visual designs
- **Use the terminal** for content that is text — requirements questions, conceptual choices, tradeoff lists, A/B/C/D text options, scope decisions

A question about a UI topic is not automatically a visual question. "What does personality mean in this context?" is a conceptual question — use the terminal. "Which wizard layout works better?" is a visual question — use the browser.

If they agree to the companion, read the detailed guide before proceeding:
`skills/dev-brainstorming/visual-companion.md`

**Persisting approved mockups:** At Stage 1 handoff for an epic, copy the final approved HTML mockup files from `.superpowers/brainstorm/` into `.devtool/epic/<epic_dir>/assets/` and link them under `Approved Visual Companions` in the approved design spec (never leave approved mockups only in `.superpowers/brainstorm/`).
