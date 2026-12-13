# Design-Time Risk Prompts High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and Interfaces](#module-contracts-and-interfaces)
- [Least-Confident Decisions](#least-confident-decisions)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `design_time_risk_prompts`
- **Status**: Design (awaiting Gate 2)
- **PIC**: `khangatuaon248`
- **Target release**: Next `d3nexus` plugin release
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Design-Time Risk Prompts Design](2026-12-13-design-time-risk-prompts-design.md)
- **Change kind**: feature
- **Design model**: `claude-fable-5-2`

## Background

Epic 1 (`verification_integrity`, merged as `40873464`) made Gate 4 prove that tests mean something.
Nothing yet asks the questions that come before code exists, and nothing asks whether a finished
change should have been built that way. The approved spec lists six facts about the kit; each was
re-read in source while writing this design.

1. An HLD presents every decision with the same confidence. `check_epic_readiness.py` has rules
   `R1` to `R8` and none reads a statement of doubt.
2. A migration or refactor epic can pass readiness without saying what proves the old and the new
   behaviour are the same. `check_code_impact.py` prints `UNPROTECTED CODE` as advice only.
3. `dev-brainstorming` does not require a spec to state what it leaves out.
4. `/principal-review` and `/cross-model-review` both receive mechanical results before the work, and
   both ask whether the work matches its contract. Neither asks whether a simpler design exists.
5. No artefact records which model wrote a design. `run_external_review.py` selects a review provider
   from `review.provider_priority` and quota alone, so a Claude-written HLD can be reviewed by Claude.
6. `check_task_contract.py --design` accepts a RED row on a task whose `Allowed files` are all tests.

## Goals and Non-Goals

### Goals

- A Stage 1 spec states its Non-Goals and a shipped announcement, checked by one new flag of
  `check_document.py`.
- Every HLD declares its `Change kind`, its `Design model` and exactly three least-confident
  decisions; a `migration` or `refactor` HLD also declares its behaviour oracle. Readiness rule `R9`
  enforces all of it and prints one `DESIGN_RISKS` block that Gate 2 and the Principal Review read.
- `check_task_contract.py --design` warns about a RED row on a task with no production file.
- A critic, run as a new kind of external review on a model family other than the design author's,
  records one position on the finished code of every epic that changes production code. The audit
  turns that record into two new `HUMAN_READ_REQUIRED` reason codes. It never fails Gate 4.
- Under Full Auto Mode the same critic reads the HLD and the BDD suite before any task file exists.
  An `oppose` position is a sixth hard-halt code; Gate 2 cannot be stamped `--by full-auto` until
  the pass has an outcome on record.
- `/d3nexus:dev-config` shows the model family of every catalogue entry, lets Role 1.0 name the
  accounts the critic may spend, and prints which providers are critic-eligible.

### Non-Goals

- An automatic design pass in interactive mode, a fix loop for critic output, risk-based triggers
  for the critic, a `critic` persona key or an on/off switch.
- Model-family exclusion for `/principal-review` and `/cross-model-review` (observation 2405).
- Review of tasks below `review_tier: "full"` and of Orchestrator briefs (observation 2403).
- A design-time hint for RED and GREEN rows that run different commands (Epic 1, `SE-22`); the spec
  measured it and rejected it.
- Repository `tier`, `load_bearing_paths`, charter and back-pressure (Epic 3), and the four open
  items of Epic 1.
- Any edit to `rules/CRITICAL_RULES.md`, and any raised size cap.

## Architecture and Technical Design

Two new modules hold the logic; the existing scripts gain thin wiring. Selection of critic
candidates lives beside the review configuration it reads, so `dev-config` and the review runner
print the same answer.

```mermaid
flowchart TD
    subgraph CFG["scripts/"]
        PC["persona_config.py: model family, review.critic_priority, critic_candidates"]
        DC["dev_config.py: models family, review critic-priority, critic line"]
        FAM["full_auto_mode.py: rule ledger entry, DESIGN_CRITIC_OPPOSE halt"]
        RC["resume_context.py: Gate 2 full-auto precondition"]
    end
    subgraph DESIGN["Design time"]
        CD["check_document.py --require-spec-sections"]
        DR["design_risks.py (new): parsers, R9 evaluation, DESIGN_RISKS block"]
        CER["check_epic_readiness.py: rule R9"]
        CTC["check_task_contract.py --design: RED row warning"]
        PRP["principal-review-prompt.md: LCD paragraph and P9"]
    end
    subgraph CRITIC["Critic"]
        CR["critic_review.py (new): prompt, reply parser, records, outcome, Gate 5 block"]
        RER["run_external_review.py: kind critic, critic-eligibility, critic-decision, critic-report"]
        AUD["audit_epic.py: Critic section, two reason codes"]
        LR["lifecycle_runner.py: critic step, Gate 5 reports"]
    end
    PC --> DC
    PC --> DR
    PC --> CR
    DR --> CER
    CER -->|"readiness output"| PRP
    DR --> CR
    CR --> RER
    CR --> AUD
    RER -->|"critic_review.json, critic_design.json"| AUD
    RER -->|"design pass outcome"| FAM
    FAM --> RC
    AUD -->|"epic_audit.json reasons"| LR
    CR -->|"Gate 5 block"| LR
```

The design-time parts are deterministic checks on document structure. The critic is one external
model call per code tree (two per epic under Full Auto Mode) whose reply is stored as JSON and read
mechanically afterwards. No critic output enters a fix loop.

Three placements differ from the spec's file table and are recorded as errata: the parsers and `R9`
live in a new `design_risks.py` instead of `task_contract.py` ([SE-03](#spec-errata)); the critic
logic lives in a new `critic_review.py` so `run_external_review.py` (6122 lines) gains wiring only
([SE-04](#spec-errata)); and the Full Auto trigger is enforced at the Gate 2 stamp, because the
autonomous runner starts at the Principal Review and never executes Stage 2
([SE-07](#spec-errata)).

## Feature Maintenance Map

| Capability | Canonical Entry Point | Paired Verification Suite |
| :--- | :--- | :--- |
| Model family, `review.critic_priority`, critic candidate order, `dev-config` output | [persona_config.py](../../../scripts/persona_config.py), [dev_config.py](../../../scripts/dev_config.py) | `tests/test_dtrp_model_family_and_critic_priority_integration.py` |
| Spec sections flag | [check_document.py](../../../skills/doc_quality_check/resources/scripts/check_document.py) | `tests/test_dtrp_spec_sections_integration.py` |
| Design-risk parsers, rule `R9`, `DESIGN_RISKS` block | `skills/dev-implementation/resources/scripts/design_risks.py` (new), [check_epic_readiness.py](../../../skills/dev-implementation/resources/scripts/check_epic_readiness.py) | `tests/test_dtrp_design_risks_unit.py`, `tests/test_dtrp_readiness_r9_integration.py` |
| RED row with no production file | [check_task_contract.py](../../../skills/dev-implementation/resources/scripts/check_task_contract.py) | `tests/test_dtrp_red_row_hint_integration.py` |
| LCD paragraph, `P9`, `R1` to `R9`, handoff pointer, Gate 2 quoting rules | [principal-review-prompt.md](../../../skills/principal-review/references/principal-review-prompt.md), [handoff-template.md](../../../skills/dev-lifecycle/references/handoff-template.md), [dev-designer SKILL.md](../../../skills/dev-designer/SKILL.md) | `tests/test_dtrp_design_risk_consumers_integration.py` |
| Critic prompt, reply parser, records, outcome evaluation, Gate 5 block | `skills/dev-implementation/resources/scripts/critic_review.py` (new) | `tests/test_dtrp_critic_core_unit.py`, `tests/test_dtrp_critic_record_integration.py` |
| `Critic` audit section, reason codes, `--critic-not-due` | [audit_epic.py](../../../skills/dev-implementation/resources/scripts/audit_epic.py) | `tests/test_dtrp_audit_critic_integration.py` |
| Rule ledger entries, `DESIGN_CRITIC_OPPOSE`, Gate 2 precondition | [full_auto_mode.py](../../../scripts/full_auto_mode.py), [resume_context.py](../../../scripts/resume_context.py) | `tests/test_dtrp_full_auto_design_pass_integration.py` |
| Kind `critic`, `--target`, eligibility, overrule, report | [run_external_review.py](../../../skills/dev-implementation/resources/scripts/run_external_review.py) | `tests/test_dtrp_critic_run_integration.py`, `tests/test_dtrp_critic_design_pass_integration.py` |
| Runner critic step, Gate 5 reports, Pre-Review flag | [lifecycle_runner.py](../../../skills/dev-lifecycle/resources/scripts/lifecycle_runner.py) | `tests/test_dtrp_runner_critic_and_reports_integration.py` |
| Lifecycle prose, release note | [dev-implementation SKILL.md](../../../skills/dev-implementation/SKILL.md), [CHANGELOG.md](../../../CHANGELOG.md) | `tests/test_dtrp_docs_contract_integration.py` |
| End-to-end acceptance, suite registration | [verify.sh](../../../scripts/verify.sh) | `tests/test_dtrp_e2e_acceptance.py` |

## Module Contracts and Interfaces

### Model Family and Critic Priority

`scripts/persona_config.py` gains, all additive:

```python
MODEL_FAMILIES: tuple[str, ...] = ("anthropic", "openai", "google", "local")

def derive_model_family(model_id: str) -> str | None: ...
def model_family_for(identifier: str, models: Mapping[str, Any]) -> str | None: ...

@dataclass(frozen=True)
class CriticCandidate:
    provider: str
    profile: str | None
    model_id: str
    family: str

def critic_candidates(
    review_cfg: ResolvedReviewConfig,
    models: Mapping[str, Any],
    design_families: Collection[str],
    *,
    exclude_provider: str | None = None,
) -> tuple[list[CriticCandidate], list[str]]: ...
```

- `derive_model_family` lower-cases the identifier and returns the first match: `anthropic` when it
  contains `claude`, `opus`, `sonnet`, `haiku`, `fable` or `mythos`; `openai` when it starts with
  `gpt`, `o1`, `o3` or `o4`, or contains `codex`; `google` when it contains `gemini`; `local` when
  it contains `qwen`, `gemma`, `llama` or a `:` (the Ollama `name:tag` form); otherwise `None`.
- `model_family_for` resolves, in order: a catalogue alias (its `family`, else derived from its
  `id`); a catalogue entry whose `id` with any of its efforts substituted equals the identifier and
  that sets `family`; then `derive_model_family(identifier)`.
- A catalogue entry accepts the optional key `family`, validated against `MODEL_FAMILIES` in
  `_validate_model_entry`. No entry of `personas.default.json` needs it.
- `review.critic_priority` is a list of entries `<provider>` or `agy:<profile>`: the provider is one
  of `REVIEW_PRIORITY_PROVIDERS`, a `:<profile>` suffix is accepted for `agy` only and must match
  `_PROFILE_NAME_RE`, duplicates are rejected, and an empty list is rejected (reset removes the
  key). `_ALLOWED_REVIEW_KEYS` gains `critic_priority`; `_merge_review_section` merges it like
  `provider_priority`; `ResolvedReviewConfig` gains `critic_priority: tuple[str, ...] = ()` as its
  last field and `sources["critic_priority"]` (`derived` when unset).
- `critic_candidates` returns the ordered candidates and a list of notices. With an explicit list it
  walks the entries in order. Without one it walks `review_cfg.provider_priority` reversed and drops
  `exclude_provider`. In both modes a candidate is dropped, with a notice naming it, when the family
  of its `ReviewProviderBinding.model_id` is `None` or is in `design_families`. An empty
  `design_families` yields no candidate.

`scripts/dev_config.py`:

- `models add` accepts `--family <family>`; `models` prints a `Family` column after `Used By` and a
  `family` key per JSON entry (`unknown` plus one warning line when none resolves).
- `review critic-priority <entry>[,<entry>...] [--scope global|project]` stores the list;
  `review critic-priority --reset [--scope ...]` removes it. A profile that is not in the agy pool
  is stored with a warning. An entry whose family equals that of the current
  `ai_architect_reviewer` binding prints a warning. A malformed list is a `PersonaConfigError`:
  exit `1`, as for every other `dev-config` validation error, and nothing is stored.
- `review` and `status` print one line after the review summary and add a `critic` object to their
  JSON payload (`design_family`, `eligible`, `order_source`, `source`):

  ```text
  Critic eligible: codex, agy (design family: anthropic; derived: reverse of review priority)
  Critic eligible: agy:hoangcongtam690, codex (design family: anthropic; explicit, global)
  Critic eligible: none (design family: anthropic) — no provider outside the design family
  ```

  The design family is that of the current `ai_architect_reviewer` binding. A warning is appended to
  `warnings` when no provider is eligible, or when the first critic entry is also the first entry of
  `provider_priority`.

### Spec Sections Flag

`check_document.py --require-spec-sections` adds these findings per file, in the existing
`<path>: <message>` form, exit `1`:

| Condition | Message |
| :--- | :--- |
| No `## Non-Goals` heading | `missing section "## Non-Goals"` |
| No `## Shipped Announcement` heading | `missing section "## Shipped Announcement"` |
| Either section has no non-blank line before the next `##` | `section "## <name>" is empty` |
| The announcement holds a backtick or a fenced block | `"## Shipped Announcement" must not contain code spans or fenced blocks` |

`check_file(path, require_toc)` keeps its signature; the new check is a separate function
`check_spec_sections(path) -> list` called from `main` when the flag is set.

### Design-Risk Sections and Rule R9

`skills/dev-implementation/resources/scripts/design_risks.py` (new):

```python
CHANGE_KINDS = ("feature", "migration", "refactor")

@dataclass(frozen=True)
class Lcd:
    number: int
    title: str
    assumption: str
    if_wrong: str
    tasks: tuple[str, ...]      # task stems; empty when "none — <reason>"

def parse_change_kind(hld_text: str) -> str | None: ...
def parse_design_models(hld_text: str) -> list[str]: ...
def parse_lcds(hld_text: str) -> list[Lcd]: ...
def parse_oracle(hld_text: str) -> dict[str, str] | None: ...
def evaluate(root: Path, hld_text: str, tasks: Mapping[Path, str], *, packaged: bool,
             models: Mapping[str, Any]) -> tuple[list[tuple[str, str]], list[str]]: ...
```

Grammar:

- Meta Data lines: `- **Change kind**: <value>` and `- **Design model**: <id>[, <id>...]`.
  Backticks around a value are ignored; the kind is compared lower-case.
- `## Least-Confident Decisions` holds headings `### LCD-<n>: <title>` and, under each, the bullets
  `- **Assumption**:`, `- **If wrong**:` and `- **Tasks**:`. A bullet's value runs to the next
  bullet or heading. `Tasks` is a list of task file names in code spans or Markdown links, or
  `none — <reason>` (an em dash or a hyphen, reason required).
- `## Behaviour Oracle` holds the bullets `- **Oracle**:`, `- **Oracle tasks**:` (task file names,
  or `none — existing suite`) and `- **Pinned by**:` (paths in code spans).

`evaluate` returns `(findings, block_lines)`; a finding is `(severity, message)`.

| Condition | Severity and message |
| :--- | :--- |
| No `Change kind` line and `packaged` | `NOTE` `legacy HLD — design-risk sections not required`; block `DESIGN_RISKS: legacy`; nothing else is checked |
| No `Change kind` line, not packaged | `FAIL` `Meta Data line "- **Change kind**:" is missing` |
| Kind not in `CHANGE_KINDS` | `FAIL` `Change kind '<value>' is not one of feature, migration, refactor` |
| No `Design model` line or no identifier | `FAIL` `Meta Data line "- **Design model**:" is missing` |
| An identifier with no family | `FAIL` `Design model '<id>' maps to no model family` |
| Entries are not exactly `LCD-1`, `LCD-2`, `LCD-3` | `FAIL` `Least-Confident Decisions must hold exactly LCD-1, LCD-2, LCD-3 (found: <list or none>)` |
| A field of an entry is empty or absent | `FAIL` `LCD-<n>: field '<field>' is empty` |
| A named task has no mirror | `FAIL` `LCD-<n>: task <stem> does not exist` |
| A named task is not `review_tier: "full"` | `FAIL` `LCD-<n>: task <stem> is not review_tier "full"` |
| A named task lacks the token `LCD-<n>` | `FAIL` `LCD-<n>: task <stem> does not mention LCD-<n>` |
| Kind is `migration` or `refactor`, section absent | `FAIL` `Behaviour Oracle section is missing for a <kind> epic` |
| An oracle field is empty or absent | `FAIL` `Behaviour Oracle: field '<field>' is empty` |
| An oracle task has no mirror or lacks the label `oracle` | `FAIL` `Behaviour Oracle: task <stem> does not exist` / `... lacks the label 'oracle'` |
| `Oracle tasks` is `none` and a `Pinned by` path is not a tracked file or directory | `FAIL` `Behaviour Oracle: pinned path <path> does not exist` |
| A non-oracle task with an existing production file is not blocked by an oracle task | `FAIL` `<task> edits existing production code and is not blocked by oracle task <oracle>` |
| Kind is `migration` or `refactor`, an existing production file has no paired test | `WARN` `unpinned: <path>` |
| `find_paired_test` cannot be loaded | `WARN` `unpinned list unavailable` |

- An existing production file of a task is an `Allowed files` entry without `(new)` that resolves,
  literally or as a glob over `git ls-files`, to a tracked path outside `.devtool/` that
  `_stack_lifecycle_registry.is_test_path` rejects and whose suffix is not one of
  `.md`, `.mdx`, `.rst`, `.txt`, `.adoc`.
- "Blocked by" is the transitive closure of `compute_execution_order.parse_blockers` over each
  task's `## Dependencies & Blockers` section. When the graph has a cycle the ordering check is
  skipped; `R1` already reports the cycle.
- Labels and `review_tier` are read from task frontmatter with the same rules as
  `lifecycle_runner._parse_task_frontmatter` (inline list, block list, single value).

Block, returned only when no finding is `FAIL`:

```text
DESIGN_RISKS: kind=<kind> design_model=<id>[,<id>...] lcd=3 oracle=<stem>[,<stem>...]|existing-suite|n/a unpinned=<n>|?|n/a
LCD-1: <title> [<stem>, <stem>]
LCD-2: <title> [<stem>]
LCD-3: <title> [none]
```

`oracle` and `unpinned` are `n/a` for a `feature` epic.

`check_epic_readiness.py` gains `check_design_risks(ctx)` as `("R9", ...)` in `CHECKS`; findings use
`Finding("R9", severity, message)`. `packaged` is the presence of `handoff.md`, as in `check_metadata`.
`render_report` prints the `R9` lines after the `R8` lines (`R9 PASS` when no finding is `FAIL`),
then the block, then the unchanged `Result:` line, which stays the last line
([SE-01](#spec-errata)).

### Design-Time Contract Hint

In `check_task_contract.py`, design mode only, one warning per task that has at least one `RED` row
while every `Allowed files` entry satisfies `_is_test_path`:

```text
warning: <task_stem>: RED row has no production file to fail on; use "RED: n/a — <reason>" or list the production file whose change the test needs
```

It is appended to `Checker.warnings`, changes no exit code, and is not emitted for a task with no
`Allowed files` entry.

### Critic Core

`skills/dev-implementation/resources/scripts/critic_review.py` (new):

```python
POSITIONS = ("no-objection", "concerns", "oppose")
CODE_RECORD = "critic_review.json"
DESIGN_RECORD = "critic_design.json"

def design_families(root: Path, hld_text: str) -> tuple[list[str], list[str], str]: ...
def production_paths_changed(root: Path, merge_base: str) -> list[str]: ...
def design_fingerprint(root: Path, epic_dir: str) -> str: ...
def render_prompt(target: str, *, sha: str, base: str, epic_dir: str, root: Path,
                  diff_limit: int | None = None) -> str: ...
def parse_reply(out: str, expected_sha: str) -> tuple[dict[str, Any] | None, str]: ...
def build_record(reply: Mapping[str, Any], *, target: str, bound_sha: str, head_sha: str,
                 candidate: Any, design_models: Sequence[str], design_family: Sequence[str],
                 design_model_source: str) -> dict[str, Any]: ...
def evaluate_code_record(root: Path, epic_dir: str, merge_base: str) -> tuple[str, str | None, list[str]]: ...
def read_design_record(root: Path, epic_dir: str) -> dict[str, Any] | None: ...
def render_gate5_block(root: Path, epic_dir: str, base: str) -> list[str]: ...
```

- `design_families` returns `(models, families, source)`: the identifiers of the HLD's
  `Design model` line and their families, `source="hld"`; when the line is absent, the model
  identifier and family of the resolved `ai_architect_reviewer` binding, `source="binding"`. An
  identifier with no family contributes nothing, so an HLD whose every identifier is unknown yields
  no family and therefore no eligible provider.
- `production_paths_changed` lists the paths of `git diff --name-only <merge_base> HEAD` that are
  outside `.devtool/`, are not test paths and are not documentation (same three tests as above).
- `design_fingerprint` is the SHA-256 of the HLD bytes, a zero byte, and the BDD suite bytes, both
  read from the working tree.
- `render_prompt` fills `references/critic-review-prompt.md`. For `target="code"` the subject is the
  code diff (`git diff <base>...<sha>`, `.devtool/**` and `*.vi.md` excluded, the existing
  `--diff-limit` rule applied) plus the paths of the spec and the HLD. For `target="design"` the
  subject is the paths of the spec, the HLD and the BDD suite. The prompt never contains the audit
  output, the results output, the proof receipt, or the names `review_results.md` and
  `principal_review.md`, and it states that contract conformance and evidence quality are not the
  critic's subject.
- `parse_reply` reads the last fenced `json` block of the output. It returns `(None, reason)` when
  there is no block (`no json block`), the block is not an object (`json block is not an object`),
  `position` is not in `POSITIONS` (`position '<value>' is not valid`), `strongest_objection` is not
  a non-empty string (`strongest_objection is empty`), or `candidate_sha` neither equals nor is a
  prefix of seven characters or more of `expected_sha` (`candidate_sha <value> is not HEAD`).
- A record is the reply fields plus `schema_version: 1`, `target`, `code_tree_sha` or `design_sha`,
  `head_sha`, `provider`, `profile`, `model`, `family`, `design_model`, `design_family`,
  `design_model_source` and `recorded_at`. `code_tree_sha` is `audit_epic.code_tree_fingerprint`.
- `evaluate_code_record` returns `(line, reason_code, detail_lines)`:

  | State | `line` | `reason_code` |
  | :--- | :--- | :--- |
  | No production path changed | `not required — no production change in <base12>..HEAD` | `None` |
  | No record | `missing — required: <n> production paths changed` | `critic-missing` |
  | Unreadable, schema-invalid, `target` not `code`, or `family` in the design families | `invalid — <reason>` | `critic-missing` |
  | `code_tree_sha` differs from the current fingerprint | `stale — recorded for code tree <sha12>` | `critic-missing` |
  | Current, `no-objection` | `position=no-objection provider=<p> family=<f> (current)` | `None` |
  | Current, `concerns` or `oppose` | `position=<pos> provider=<p> family=<f> (current)` and one detail line `strongest objection: <text>` | `critic-concerns` |

- `render_gate5_block` returns Markdown lines with bold labels, no headings, so the block nests
  under any report section:

  ```text
  **Critic**
  - Code pass: position=concerns provider=codex family=openai (current)
    - Strongest objection: <text>
    - Assumptions: <assumption> — breaks if wrong: <text>; ...
    - Simpler alternative: <text>
    - Stranger test: no — <what is missing>
  - Design pass: position=oppose provider=codex family=openai at <candidate_sha12> — overruled by Role 1.0: "<words>"
  - <one sentence per critic reason code>

  **Least-Confident Decisions**
  - LCD-1: <title>
  - LCD-2: <title>
  - LCD-3: <title>
  ```

  The code pass line is the `line` of `evaluate_code_record`; its four sub-bullets appear for
  `concerns` and `oppose` only. The design pass line appears when a design record exists. The
  sentences are "A critic from another model family argues against this change; read its objection
  before the diff." for `critic-concerns` and "No critic covers this code tree; read the diff as the
  critic would." for `critic-missing`. An HLD with no LCD section prints
  `- not declared (legacy HLD)`.

### External Review Kind `critic`

`run_external_review.py` keeps `KINDS` for the three round-based kinds and adds
`CRITIC_KIND = "critic"`; `run --kind` accepts all four.

| Command | Behaviour |
| :--- | :--- |
| `run --kind critic --epic-dir <dir> --base <ref> [--target code\|design] [--auto-quota] [--cli <p> [--profile <name>]] [--force]` | Runs the pass. `--target` defaults to `code`. `--cli` restricts the candidates to one entry; the family rule still applies |
| `critic-eligibility --epic-dir <dir> [--target code\|design]` | Prints `CRITIC_ELIGIBLE: <entry>[,<entry>...]\|none design_family=<family>[,<family>...] order=derived\|explicit` to stdout and the notices to stderr; exit `0`; calls no provider. With `--target design` it also applies the first-review-provider exclusion, which reads quota |
| `critic-decision --epic-dir <dir> --decision "<Role 1.0's words>"` | Adds `overrule: {"words", "design_sha", "recorded_at"}` to a design record whose position is `oppose`; exit `2` for any other record |
| `critic-report --epic-dir <dir> --base <ref>` | Prints `render_gate5_block`; `--base` is required, as for `run`, because the block needs the merge base to tell a missing record from one that is not required |

`run --kind critic` is dispatched from `main` before `run`, so no round, receipt or max-rounds logic
of the existing kinds applies to it.

1. Refuse a dirty tree as the existing kinds do (`blocking_changes`), exit `2`.
2. Code target: when `production_paths_changed` is empty, print `CRITIC_REVIEW: not required` and
   exit `0`. When a valid record for the current code tree exists and `--force` is absent, print its
   `CRITIC_REVIEW:` line and exit `0` without a call. Design target: the same reuse applies to a
   record whose `design_sha` equals the current fingerprint.
3. Compute `design_families`, then `critic_candidates`. Design target with a derived order passes
   `exclude_provider=` the provider returned by `select_provider_by_quota` for the review priority.
   An `agy:<profile>` entry whose profile is not in the pool is skipped with a notice.
4. Call `_run_with_candidate_exhaustion` once per candidate, with that single candidate, its profile
   pinned through `args.profile`, and three new keyword arguments, all defaulting to today's
   behaviour: `classify` (replaces `classify_review_attempt`), `finish` (replaces `_finish_verdict`)
   and `continue_on_defect`. With `continue_on_defect=True` a reply that fails `parse_reply` is
   logged and the function returns `EXIT_CANDIDATES_EXHAUSTED`, so the next candidate is tried. A
   modified working tree still stops the run with exit `2` ([SE-06](#spec-errata)).
5. `finish` writes the record and prints the verdict line. The command never commits; the caller
   commits the record as `[<EPIC_NAME>] Record critic review`.

   ```text
   CRITIC_REVIEW: position=concerns provider=agy family=google code_tree=<sha12>
   CRITIC_REVIEW: position=oppose provider=codex family=openai design=<sha12>
   ```

6. No candidate, or none that produced a record: exit `3` and no record. The line
   `CRITIC_REVIEW: missing — <reason>` goes to stdout; the reason is `no eligible provider` or
   `all candidates exhausted`.

Exit codes: `0` recorded, reused or not required; `2` usage error, dirty tree or modified tree;
`3` no record; `4` design `oppose` under Full Auto Mode.

`collect_facts` passes `--critic-not-due` to `audit_epic.py`.

Design target, after step 5 or 6, only when `full_auto_mode.is_full_auto_armed` is true for the
epic: the command calls `full_auto_mode.apply_design_critic_outcome` and, when it returns `halt`,
prints `DESIGN_CRITIC_OPPOSE: provider=<p> family=<f> design=<sha12>` and exits `4`. When Full Auto
Mode is not armed nothing else happens, whatever the position.

### Audit and Flag

`audit_epic.py`:

- New function `audit_critic(root, epic_dir, base, *, due=True) -> tuple[list[str], str | None]`
  returns the items of the `Critic` section and the reason code: `[line, *detail_lines]` and the
  code of `critic_review.evaluate_code_record` for the merge base of `base` and `HEAD`, or
  `["not due (pre-review)"]` and `None` when `due` is false. It imports `critic_review` inside the
  function.
- `build_audit`, `build_report` and `human_read_reasons` keep their signatures and their return
  values. `tests/test_vint_audit_and_flag_integration.py` pins the section list of `build_audit`
  and an empty reason list for a legacy epic, so the section is not added there.
- `main` accepts `--critic-not-due`, prints `Critic` after the sections of `build_audit` and
  appends the code after its reasons, so a critic code always follows `integrity-report-mode`.
  `EPIC_AUDIT:`, `Result:` and the exit code are computed exactly as before; `epic_audit.json`
  lists the new codes in `reasons`.

### Full Auto Design Pass

`scripts/full_auto_mode.py`:

```python
RULE_PERSONA = "rule"

def log_rule_entry(root: Path, epic_slug: str, *, trigger: str, rationale: str,
                   reported_location: str, stage: str = "design_critic",
                   now_utc: datetime | None = None) -> dict[str, Any]: ...

def apply_design_critic_outcome(root: Path, epic_slug: str, *, position: str | None,
                                provider: str | None, strongest_objection: str,
                                design_sha: str, overruled: bool,
                                now_utc: datetime | None = None) -> dict[str, Any]: ...
```

- `log_rule_entry` appends one ledger record with the next `FAD-<NN>` id under the existing lock:
  `decided_by_persona: "rule"`, `decided_by_model: None`, `options` `continue` and `halt`,
  `selected_option: "continue"`. It returns the existing record, and appends nothing, when the
  ledger already holds an entry with the same `trigger` and `reported_location`.
  `log_decision` and its validation are unchanged.
- `apply_design_critic_outcome` returns `{"action": "continue" | "halt", "decision_id": ...}`:

  | Input | Effect |
  | :--- | :--- |
  | `no-objection` | `continue`, no entry |
  | `concerns` | `log_rule_entry(trigger="DESIGN_CRITIC_CONCERNS")`, `continue` |
  | `position is None` | `log_rule_entry(trigger="DESIGN_CRITIC_MISSING")`, `continue` |
  | `oppose`, `overruled` | `continue`, no entry |
  | `oppose`, not overruled | Disarm with `disarmed_reason="DESIGN_CRITIC_OPPOSE"`, record a checkpoint (`event: "full_auto_design_critic_oppose"`) and a `blocker` pending decision through the state envelope, as `enforce_ttl_or_halt` does; `halt` |

  `reported_location` is `design@<design_sha12>` in both entries.

`scripts/resume_context.py`, `validate_full_auto_gate_approval`, `gate == 2`, after the existing
checks: the stamp is refused unless the epic directory holds a `critic_design.json` whose position
is `no-objection` or `concerns`, or `oppose` with an `overrule`, or the epic's decision ledger holds
a `DESIGN_CRITIC_MISSING` entry. The refusal names the command to run; an unresolved `oppose` is
refused with `DESIGN_CRITIC_OPPOSE`. Stamps `--by developer` are untouched.

`lifecycle_runner.py`: `HARD_HALT_SAFETY_FLOOR_CODES` gains `DESIGN_CRITIC_OPPOSE`.

### Runner and Gate 5

`lifecycle_runner.py`:

- `_run_critic_step()` runs at the start of `_complete_post_review_gate4`, before the fast-path
  rebind: it invokes `run_external_review.py run --kind critic --epic-dir <slug> --base <base>
  --auto-quota`, commits the record when the file changed, and continues on exit `0` and `3`. Exit
  `2` is logged in `last_error` and the step still continues to Gate 4, where the audit reports
  `critic-missing`. A current record costs no provider call.
- `_build_gate4_verifier_prompt(attempt_num, profile)` appends ` --critic-not-due` to step `3b`
  when `profile == "pr"`.
- `render_final_executive_report` inserts `render_gate5_block` (with the runner's base branch)
  after the `HUMAN_READ_REQUIRED:` line; `render_unified_gate5_report` adds a section `## Critic Positions and Least-Confident
  Decisions` with one block per epic.

`resume_context.py`: the `gate4-verifier` brief contract names the `--critic-not-due` flag for the
Pre-Review Gate.

Prose: Phase 4.1 of `dev-implementation` prints the output of `critic-report` under the
`HUMAN_READ_REQUIRED:` line; the Orchestrator runs the critic after convergence and before the
`gate4-verifier`; `dev-designer` quotes the `DESIGN_RISKS` block and the `CRITIC_ELIGIBLE:` line
verbatim in the Gate 2 prompt. Detail lives in three new reference files:
`dev-implementation/references/critic-review.md`, `dev-designer/references/design-risk-sections.md`
and `dev-brainstorming/references/spec-risk-sections.md`, plus
`dev-config/references/critic-settings.md`.

## Least-Confident Decisions

### LCD-1: Existing readiness fixtures reach a strict R9 by inserted lines only

- **Assumption**: Every pre-existing test whose fixture HLD is unpackaged and must pass readiness
  (candidates: the 21 test files that reach `check_epic_readiness.py` or `package_epic.py`) builds
  that HLD from a multi-line string into which the design-risk lines can be inserted without
  changing or removing an existing line, and no such test asserts the complete readiness output.
  This was read from the lock (`existing_test_modifications` flags removed lines only), from the
  assertions of `test_check_epic_readiness.py`, and from a scan that located in each of the 21
  files the function that writes a fixture HLD or invokes readiness or packaging (the anchors of
  Task 03). Five files show no fixture HLD of their own. No test was run against a prototype of
  `R9`, so which fixtures actually fail is not known.
- **If wrong**: A fixture needs a changed line, which the existing-test lock rejects in the task's
  SCOPE row. It shows first in the REGRESSION rows of the R9 task; the task stops and reports, and
  the path then needs an `(amend)` bullet from Role 2.1.
- **Tasks**: [task_03_design_risk_parsers_and_readiness_r9.md](task_03_design_risk_parsers_and_readiness_r9.md)

### LCD-2: The candidate loop serves the critic through three injected arguments

- **Assumption**: `_run_with_candidate_exhaustion` (L3196-L3753, three attempt branches) depends on
  verdict parsing only through `classify_review_attempt` and `_finish_verdict`, and its heartbeat
  and attempt-log code tolerates a kind that has no rounds file. The first branch was read in full;
  the two agy branches were read only at their classification and defect sites.
- **If wrong**: Either an existing kind changes behaviour, or a critic reply is recorded as a review
  round. It shows first in `test_run_external_review.py` and `tests/test_urc_external_review_integration.py`.
- **Tasks**: [task_09_critic_code_pass_and_eligibility.md](task_09_critic_code_pass_and_eligibility.md)

### LCD-3: The Gate 2 stamp is the right place to enforce the Full Auto design pass

- **Assumption**: Every Full Auto path that reaches Stage 2 stamps Gate 2 through
  `resume_context.py --gate 2 --by full-auto`, so a precondition there cannot be skipped, and an
  epic armed after its Gate 2 never stamps it again. `run_full_auto_queue` was not traced end to
  end for stacked epics.
- **If wrong**: Either a Full Auto run stops at Gate 2 on an epic that cannot run the pass, or the
  pass is skipped silently on a path that does not use the stamp. It shows first in
  `tests/test_fam_lifecycle_hooks.py` and `tests/test_fam_end_to_end_acceptance.py`.
- **Tasks**: [task_07_full_auto_design_pass.md](task_07_full_auto_design_pass.md)

## Impact Analysis

`check_code_impact.py --base-ref main` on the ten existing scripts reported no upstream conflict, no
bridge and a paired test for every file. Its caller list for the changed symbols:
`tests/test_urc_dev_config_cli.py`, `tests/test_urc_persona_review_config.py`,
`tests/test_urc_end_to_end_acceptance.py`, `tests/test_urc_external_review_integration.py`,
`tests/test_phase1a_review_and_streaming.py`, `tests/test_fam_runner_arbiter.py`,
`tests/test_fam_state_and_ledger.py`, `tests/test_vint_audit_and_flag_integration.py`,
`tests/test_htr_host_tuning.py`, `scripts/agy_dispatch.py` and `scripts/host_tuning.py`.

- **Target files over 200 lines (bounded-read anchors)**:
  - `scripts/persona_config.py` (1660 lines): `_ALLOWED_REVIEW_KEYS` (L94-L96),
    `ResolvedReviewConfig` (L191-L209), `_validate_review_priority` (L349-L369),
    `_validate_review_section` (L437-L530), `_merge_review_section` (L561-L590),
    `_validate_model_entry` (L655-L688), `resolve_review_config` (L1211-L1378).
  - `scripts/dev_config.py` (3084 lines): `_serialize_review_config` and `_print_review_summary`
    (L186-L229), `cmd_status` (L413-L505), `cmd_models` and `cmd_models_add` (L506-L637),
    `cmd_review_status` and `cmd_review_priority` (L1173-L1227), parser (L2529-L2637),
    `_dispatch_args` (L2787-L3015).
  - `skills/doc_quality_check/resources/scripts/check_document.py` (337 lines): `check_file`
    (L66-L182), `main` (L275-L337).
  - `skills/dev-implementation/resources/scripts/check_epic_readiness.py` (1157 lines): `Finding`
    and `Context` (L44-L66), `check_metadata` (L716-L829), `CHECKS` (L914-L924), `render_report`
    (L957-L996).
  - `skills/dev-implementation/resources/scripts/check_task_contract.py` (3588 lines): `Checker`
    (L126), `_is_test_path` (L1038-L1060), design loop in `main` (L3505-L3545).
  - `skills/dev-implementation/resources/scripts/audit_epic.py` (522 lines): `code_tree_fingerprint`
    (L343), `build_audit` (L411-L455), `build_report` (L457-L459), `write_audit_receipt`
    (L462-L472), `main` (L475-L522).
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (6122 lines): `KINDS`
    (L72), `select_provider_by_quota` (L600-L625), `collect_facts` (L1578-L1590),
    `classify_review_attempt` (L2525-L2595), `_handle_stopping_defect` (L3120-L3169),
    `_run_with_candidate_exhaustion` (L3196-L3753), `run` (L4218-L4451), `main` (L5981-L6122).
  - `scripts/full_auto_mode.py` (1688 lines): `disarm_full_auto` (L518-L539), `enforce_ttl_or_halt`
    (L574-L668), `log_decision` (L1062-L1089), `render_decisions_report` (L1241-L1356).
  - `scripts/resume_context.py`: `validate_full_auto_gate_approval` (L1955-L2014),
    `_BRIEF_ROLE_CONTRACTS["gate4-verifier"]` (L3138-L3145).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (7546 lines):
    `HARD_HALT_SAFETY_FLOOR_CODES` (L49-L57), `_build_gate4_verifier_prompt` (L4288-L4384),
    `_complete_post_review_gate4` (L5778-L5802), `_human_read_line` and
    `render_final_executive_report` (L6401-L6495), `render_unified_gate5_report` (L6808-L6879).
- **Outputs that existing tests read**:
  - Readiness stdout: tests assert `R<n> PASS` lines by containment and the last line by position
    (`test_check_epic_readiness.py` L475-L490, L745, L807). `R9` lines and the block are placed
    before `Result:`.
  - `warnings` of `check_task_contract.py --json`: `tests/test_plq_task_contract_polyglot.py`
    (L587 asserts `== []` for a task whose `Allowed files` is `lib/cart.dart`, which the new rule
    does not match), `tests/test_stack_lifecycle_registry.py`,
    `tests/test_vint_amend_and_test_lock_integration.py`,
    `tests/test_slqr_receipt_coverage_and_scaffolder.py`.
  - `dev-config` output: `tests/test_urc_dev_config_cli.py` (asserts `External review priority:`
    and `Quota thresholds:` by containment), `tests/test_fpg_persona_config.py`,
    `tests/test_phase1a_review_and_streaming.py`, `tests/test_trc_persona_limits.py`,
    `tests/test_urc_end_to_end_acceptance.py`, `tests/test_assistant_orchestrator_handoff.py`,
    `tests/test_agy_effortless_models.py`. Every addition is a new column at the end, a new line or
    a new JSON key.
  - Audit stdout: `tests/test_vint_audit_and_flag_integration.py` (L181-L187, L222, L238-L239,
    L281, L676-L677) and `tests/test_vint_e2e_acceptance.py` (L166) compare the
    `HUMAN_READ_REQUIRED:` line of fixtures that change production code and hold no critic record.
    Their `audit` helpers (L134-L143 and L122-L131) gain one inserted argument line,
    `"--critic-not-due",`. `build_audit` and `human_read_reasons` are not changed, because L715-L721
    of the first file pin the section list and the reasons of `build_audit`.
  - Gate 2 stamps `--by full-auto`: `tests/test_fam_lifecycle_hooks.py` (L271-L317, L733) and
    `tests/test_fam_end_to_end_acceptance.py` (L337) stamp Gate 2 on a fixture with no design pass
    outcome. They gain inserted lines that record one.
  - Hard-halt codes: `tests/test_fam_skill_contracts.py` (L38-L44) requires the five existing codes
    to be present; a sixth is compatible.
- **Readiness fixtures that may need inserted design-risk lines** (see LCD-1):
  `test_check_epic_readiness.py`, `test_inter_epic_dependencies.py`,
  `test_package_and_revise_epic.py`, `test_replay_and_measure.py`, `test_run_external_review.py`
  under `skills/dev-implementation/resources/scripts/`, and under `tests/`:
  `test_execution_infra_acceptance.py`, `test_fpg_acceptance.py`,
  `test_fpg_english_only_and_ownership.py`, `test_fpg_runner_personas.py`,
  `test_lifecycle_runner.py`, `test_multi_epic_governance_acceptance.py`,
  `test_ohk_docs_and_acceptance.py`, `test_ohk_revise_and_replay.py`,
  `test_phase2a_validator_parity.py`, `test_phase2b_cli_and_stage4.py`,
  `test_rsdh_orchestration.py`, `test_runtime_sync_and_dashboard_hardening.py`,
  `test_token_throttling_acceptance.py`, `test_tto_bilingual_and_surgical.py`,
  `test_tto_external_review.py`, `test_urc_lifecycle_runner_review_config.py`.
- **Size caps** (measured on `main` at `6598e8c3`): `dev-lifecycle/SKILL.md` 2488 of 2500 words,
  `dev-implementation/SKILL.md` 4489 of 4500 words, `full-auto-on/SKILL.md` 437 of 450 words,
  `rules/CRITICAL_RULES.md` 980 of 1000 words and 8189 of 8192 bytes. Edits to the first two are
  word-neutral or shrink them, `full-auto-on/SKILL.md` gains at most thirteen words, and
  `CRITICAL_RULES.md` is not edited.
- **Base health** (`main` at `6598e8c3`): `ruff format --check`, `ruff check` and `mypy` exit `0`.

## Shared Contract Impact

None — self-contained feature inside `ai-agent-tools` (`shared-contracts/` is absent in this
repository).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/design_time_risk_prompts/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/design-time-risk-prompts.xml tests/test_dtrp_model_family_and_critic_priority_integration.py tests/test_dtrp_spec_sections_integration.py tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py tests/test_dtrp_red_row_hint_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_dtrp_critic_core_unit.py tests/test_dtrp_critic_record_integration.py tests/test_dtrp_full_auto_design_pass_integration.py tests/test_dtrp_critic_run_integration.py tests/test_dtrp_critic_design_pass_integration.py tests/test_dtrp_audit_critic_integration.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_dtrp_docs_contract_integration.py tests/test_dtrp_e2e_acceptance.py -> build/test-results/design-time-risk-prompts.xml

Each test file that holds a `[Tier C - Integration]` scenario carries an `integration` or `e2e`
token in its name, so its JUnit case classnames pass the Tier C provenance check.

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| Catalogue and review settings to critic candidates | `persona_config.py` | `dev_config.py`, `critic_review.py` | Tier A Unit, Tier C1 Subprocess on a temporary home |
| HLD text to `R9` findings and block | `design_risks.py` | `check_epic_readiness.py`, Gate 2 prompt, Principal Review prompt | Tier A Unit, Tier C1 Subprocess on a git fixture |
| Provider reply to critic record | Stub provider, `critic_review.parse_reply` | `run_external_review.py` | Tier A Unit, Tier C1 Subprocess with a stub CLI |
| Critic record to audit reasons | `run_external_review.py` | `audit_epic.py`, `epic_audit.json` | Tier C1 Subprocess on a git fixture |
| Design pass outcome to Full Auto state | `run_external_review.py` | `full_auto_mode.py`, `resume_context.py --gate 2` | Tier C1 Subprocess and state files |
| Audit receipt and records to Gate 5 report | `audit_epic.py`, `critic_review.py` | `lifecycle_runner.py`, Phase 4.1 prompt | Tier C1 In-process runner on a git fixture |

## Verification Environment

- **Data Isolation**: Every test builds its own git repository, state directory and home directory
  inside a pytest `tmp_path`, with `GIT_CONFIG_GLOBAL=/dev/null`, `HOME` and `REAL_HOME` pointing
  into `tmp_path`, so persona layers, the agy pool, the Full Auto state and the decision ledger are
  never the real ones.
- **No external model is ever called.** Critic runs use a stub provider: either the module-level
  overrides `_launcher_override`, `_quota_fetcher_override`, `_binary_resolver_override` and
  `_pool_override` of `run_external_review.py`, or a stub executable placed first on `PATH`.
- **Forbidden Live Stores**: `~/.gemini`, `~/.claude`, `~/.codex`, the real
  `.devtool/state/full_auto_mode.json`, the real persona layers and any network endpoint. No task
  of this epic has a `Needs` variable.
- **Live-store sentinel**: the first task asserts that `persona_config.get_real_home()` resolves
  inside `tmp_path` before it writes any layer.

## Comprehensive BDD Scenario Coverage

All 50 scenarios (`DTRP-HP-01`..`DTRP-HP-12`, `DTRP-EC-01`..`DTRP-EC-14`, `DTRP-ST-01`..`DTRP-ST-08`,
`DTRP-AR-01`..`DTRP-AR-07`, `DTRP-FR-01`..`DTRP-FR-09`) across Happy Path, Edge Cases, State
Transitions, Architecture and Isolation, and Fault Resilience are defined in
[bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **Which script copy this epic's gates run.** The kit is the repository under change. Design-time
  checks of this epic (readiness, `check_task_contract.py --design`, `/principal-review`) run the
  copy on `main`, which predates `R9`; this HLD therefore carries the new Meta Data lines and the
  three LCDs by hand, in exactly the grammar defined above, so the worktree copy accepts it once
  Task 03 lands. The Pre-Review Gate, the Cross-Model Review and Gate 4 run the scripts of the epic
  worktree.
- **The critic runs for this epic.** It changes production code, so its Gate 4 audit (worktree
  copy) requires a code-pass record. The Orchestrator runs
  `python3 skills/dev-implementation/resources/scripts/run_external_review.py run --kind critic
  --epic-dir design_time_risk_prompts --base main --auto-quota` from the worktree after convergence.
  The design model is `claude-fable-5-2`, so `claude` and `kiro` are never eligible; `codex` and
  `agy` are. No design pass runs: Full Auto Mode is not armed for this epic.
- **Packaged epics are grandfathered by `R9`**; an unpackaged HLD without a `Change kind` line
  fails. An epic in Stage 2 when the kit updates adds the lines before its Gate 2.
- **In-flight epics get the critic at their next Gate 4**, with the binding fallback for the design
  family. A missing record raises `critic-missing`; it never fails Gate 4.
- **Full Auto Mode**: a queue armed before the update and already past Gate 2 is unaffected. A run
  that reaches the Gate 2 stamp after the update needs a design-pass outcome; when no provider is
  eligible the pass itself writes the `DESIGN_CRITIC_MISSING` entry that satisfies the stamp.
- **Mitigation**: the critic is removed from a run by nothing short of having no eligible provider;
  that is deliberate. If the pass proves to be noise, `review critic-priority` cannot disable it,
  and the fallback recorded in the spec (merge into review round 1) is a later epic. Reverting the
  epic's merge commit restores the previous behaviour; records already committed under
  `.devtool/epic/` are inert files.
- **Pre-Review Gate addition for this epic**: one full `scripts/verify.sh` run.

## Kanban Tasks Breakdown

1. [Task 01](task_01_model_family_and_critic_priority.md) — Model family derivation, catalogue
   `family`, `review.critic_priority`, `critic_candidates`, and the `dev-config` surface (`models`,
   `models add --family`, `review critic-priority`, the critic line in `review` and `status`).
2. [Task 02](task_02_spec_sections_flag.md) — `check_document.py --require-spec-sections`, the
   `dev-brainstorming` verification command and `references/spec-risk-sections.md`.
3. [Task 03](task_03_design_risk_parsers_and_readiness_r9.md) — New `design_risks.py`, rule `R9`
   and the `DESIGN_RISKS` block in `check_epic_readiness.py`, inserted design-risk lines in the
   readiness fixtures of pre-existing tests (LCD-1).
4. [Task 04](task_04_red_row_without_production_file_warning.md) — The design-time warning of
   observation 2398 in `check_task_contract.py`.
5. [Task 05](task_05_design_risk_consumers.md) — LCD paragraph and `P9` in the Principal Review
   prompt, `R1` to `R9` in its rules, the handoff pointer, HLD structure and Gate 2 quoting in
   `dev-designer` with `references/design-risk-sections.md`.
6. [Task 06](task_06_critic_core.md) — New `critic_review.py` and `critic-review-prompt.md`:
   prompt rendering, reply parsing, records, outcome evaluation, Gate 5 block.
7. [Task 07](task_07_full_auto_design_pass.md) — `log_rule_entry`, `apply_design_critic_outcome`
   and the `DESIGN_CRITIC_OPPOSE` halt in `full_auto_mode.py`; the Gate 2 `--by full-auto`
   precondition in `resume_context.py`; the halt code in `full-auto-on` and its protocol reference
   (LCD-3).
8. [Task 08](task_08_audit_critic_section_and_flag.md) — `Critic` section, `critic-concerns` and
   `critic-missing`, `--critic-not-due` in `audit_epic.py`.
9. [Task 09](task_09_critic_code_pass_and_eligibility.md) — Kind `critic` for the code target in
   `run_external_review.py`: the three injected arguments of the candidate loop, candidate order,
   record writing and reuse, `critic-eligibility`, `critic-report`, and `--critic-not-due` in
   `collect_facts` (LCD-2).
10. [Task 10](task_10_critic_design_pass_and_overrule.md) — `--target design`, the
    first-review-provider exclusion, `critic-decision`, and the Full Auto consequence of the design
    pass (exit `4`).
11. [Task 11](task_11_runner_critic_step_and_gate5_reports.md) — Critic step before Gate 4, the
    sixth hard-halt code, the Pre-Review flag, both Gate 5 reports in `lifecycle_runner.py`; the
    `gate4-verifier` brief contract.
12. [Task 12](task_12_lifecycle_prose_and_release.md) — Critic step and codes in the lifecycle
    skills and references within their caps, the new `critic-review.md` reference, links to the
    new reference files, `CHANGELOG.md`.
13. [Task 13](task_13_end_to_end_acceptance.md) — One acceptance test on a scratch repository from
    a failing HLD to the Gate 5 block, and the registration of the epic's suites in
    `scripts/verify.sh`.

## Spec Errata

- **[SE-01] The `DESIGN_RISKS` block precedes the `Result:` line (Ref: Source Spec, Readiness Rule R9)**: the spec prints the block "last in its output". `test_check_epic_readiness.py` asserts by position that the last line is `Result: ...`, and `get_last_non_empty_line` callers read it the same way. The block is printed after the `R9` lines and immediately before `Result:`.
- **[SE-02] There is no `decide` mode; the overrule is a new command (Ref: Source Spec, Design Pass Under Full Auto Mode)**: `run_external_review.py` has `run`, `check`, `triage`, `record-decision` and `status`. `record-decision` rewrites a Decision cell of a findings table and cannot address a JSON record. The overrule is recorded by `critic-decision --epic-dir <dir> --decision "<words>"`.
- **[SE-03] Parsers and R9 live in a new module (Ref: Source Spec, Components and Files Touched)**: the spec places the parsers in `task_contract.py`. They, the R9 evaluation and the block renderer live in `design_risks.py`, which `check_epic_readiness.py` and `critic_review.py` import; `task_contract.py` is not edited.
- **[SE-04] Critic logic lives in a new module and candidate selection in `persona_config.py` (Ref: Source Spec, Components and Files Touched)**: `critic_review.py` holds the prompt, parser, records, outcome and Gate 5 block; `persona_config.critic_candidates` holds the family filter and the order, so `dev-config` and the runner share one implementation. `run_external_review.py` gains wiring and four commands.
- **[SE-05] Readiness checks pinned paths in the working tree, not "at the base" (Ref: Source Spec, Behaviour Oracle)**: `check_epic_readiness.py` receives no base ref and runs before the epic branch diverges. A `Pinned by` path must be a tracked file or directory of the tree readiness runs in.
- **[SE-06] Existing kinds stop on an unparsable reply; the critic deliberately does not (Ref: Source Spec, Record)**: the spec says the next provider is tried "as the existing kinds do". `_handle_stopping_defect` returns exit `2` for `bad_review` and `unparseable_verdict`. The critic passes `continue_on_defect=True` and moves to the next candidate. A reply that modified the working tree still stops with exit `2` for every kind, because the tree is no longer the candidate; the spec's "next provider" for that row is not implemented.
- **[SE-07] The Full Auto trigger is enforced at the Gate 2 stamp (Ref: Source Spec, Design Pass Under Full Auto Mode)**: `lifecycle_runner.py` starts at the Principal Review and never executes Stage 2, so no runner step can start the pass. Role 2.1 runs it at the task-breakdown checkpoint, and `validate_full_auto_gate_approval` refuses a Gate 2 stamp `--by full-auto` with no outcome on record. This precondition is an addition to the spec.
- **[SE-08] The design record is shown whenever it exists, not only when current (Ref: Source Spec, Consumers of the Block)**: Step 2 of `dev-designer` rewrites the HLD's Kanban section after the checkpoint and the Principal Review edits it later, so `design_sha` rarely matches at Gate 2 or Gate 5. The Gate 2 prompt and the Gate 5 block print the record with its `candidate_sha`. `design_sha` decides only whether a re-armed run reuses the record or calls a provider again.
- **[SE-09] "Continued by rule" entries use a new ledger function (Ref: Source Spec, Design Pass Under Full Auto Mode)**: `log_decision` rejects any `decided_by_persona` other than `ai_architect_reviewer`. `log_rule_entry` writes entries with `decided_by_persona: "rule"`; `render_decisions_report` already prints whatever persona a record holds.
- **[SE-10] Exit code 4 and `critic-report` are additions (Ref: Source Spec, Orchestration)**: a design `oppose` under Full Auto Mode exits `4` so a caller can tell the halt from a missing record (`3`). `critic-report` prints the Gate 5 block so that Phase 4.1 quotes it verbatim.
- **[SE-11] The unified Gate 5 report has no `HUMAN_READ_REQUIRED:` line to print under (Ref: Source Spec, Human Read Required Flag Extension)**: `render_unified_gate5_report` prints no flag line today. It gains its own section with one critic and LCD block per epic.
- **[SE-12] `critic-eligibility` reads quota only for the design target (Ref: Source Spec, Independence and Provider Selection)**: the line in the Gate 2 prompt uses the default target and is a pure configuration read. Quota decides at run time which eligible candidate answers.
- **[SE-13] All thirteen tasks carry `review_tier: "full"` (Ref: Source Spec, Non-Goals)**: the spec leaves tasks below `full` with one viewpoint and defers that question. For this epic Role 1.0's rule that every persona output gets a second viewpoint is met by marking every task `full`.
- **[SE-14] The prompt has one canonical copy and a pointer (Ref: Source Spec, Consumers of the Block)**: the spec says both copies of the Principal Review prompt receive the same text. `skills/dev-implementation/references/principal-review-prompt.md` and `principal-review-rules.md` are three-line pointers to the files under `skills/principal-review/references/`, which `principal_prompt_path()` and `principal_rules_path()` resolve first; `tests/test_tto_docs_and_slimming.py` pins the pointers. Only the canonical files are edited, and `DTRP-HP-04` checks that the pointer still points.
