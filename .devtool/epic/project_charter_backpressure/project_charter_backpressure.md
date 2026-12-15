# Project Charter and Back-Pressure High-Level Design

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

- **Epic name**: `project_charter_backpressure`
- **Status**: Packaged (2026-12-14)
- **PIC**: `khangatuaon248`
- **Target release**: Next `d3nexus` plugin release
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Project Charter and Back-Pressure Design](2026-12-14-project-charter-backpressure-design.md)
- **Change kind**: feature
- **Design model**: `claude-fable-5-2`

## Background

The approved spec gives the problem and the decisions D1 to D4 and P1 to P5. In short: the kit has
no repository-level statement of which paths are dangerous to change, no limit on finished epics
waiting for Role 1.0, and two checks of the previous epic (critic eligibility and oracle ordering)
treat every Markdown file as documentation, although skill and prompt files carry behaviour.

This document fixes what the spec left to Stage 2: where each piece of code lives, the exact
signatures and output lines, the landed signal of the awaiting-finish count, and the places where
the source differs from what the spec assumed (see [Spec Errata](#spec-errata)).

Facts read from the source at `83ce0138` that shape the design:

- Gate entries written in an epic worktree are mirrored into the primary checkout's
  `.devtool/state/gate_ledger.jsonl` (`resume_context.record_gate_approval`,
  `_append_gate_entry_jsonl_only`), so the primary ledger is the complete record. A revocation is an
  entry with `status` `REVOKED` (`revoke_gate_approval`); `check_gate_approval` treats the latest
  entry of a gate as the truth.
- `tests/test_vint_audit_and_flag_integration.py` asserts the exact section list that
  `audit_epic.build_audit` returns. The `Critic` section is appended in `audit_epic.main`, outside
  that list.
- `lifecycle_runner._human_read_line` builds its line from the receipt's `reasons` without the two
  critic codes, then appends the critic code it derives from the record at `HEAD`.
- `resume_context.validate_full_auto_gate_approval` is the single place that accepts or refuses a
  `--by full-auto` stamp; the design-pass rule of the previous epic lives there
  (`_design_pass_refusal`).
- The runner reaches Stage 3 through `StageName.IMPLEMENTATION`; the same branch of `_run_stages`
  serves a fresh entry and a resume.
- `check_epic_readiness.render_report` prints `R1` to `R9` line by line, then the `DESIGN_RISKS`
  block, then `Result:` as the last line.

## Goals and Non-Goals

### Goals

The goals G1 to G8 of the spec, unchanged. Stated as deliverables:

1. `scripts/project_charter.py`: one loader, one validator, one load-bearing test and one
   production-path classifier.
2. Readiness rule `R10`: charter validity, a summary line, stale-glob warnings and the
   `review_tier` rule for load-bearing tasks.
3. `audit_epic.py`: the `Load-bearing paths` section, the reason code `load-bearing-path` and one
   additive receipt key.
4. `critic_review.py` and `design_risks.py` classify paths through the shared classifier.
5. `scripts/back_pressure.py` and the `d3nexus back-pressure` subcommand: the count, the
   `BACK_PRESSURE:` line and the release record.
6. The Full Auto Gate 2 stamp refusal on tier `client-production`.
7. The runner runs the back-pressure check once before Stage 3 and prints the load-bearing sentence
   in its Gate 5 reports.
8. The kit's own charter, a charter template, a reference page, and the lifecycle prose that tells
   each role when to run what.

### Non-Goals

The Non-Goals of the spec apply unchanged. Added by this design:

- No change to `audit_epic.build_audit`, `build_report` or `human_read_reasons`. Their return
  shapes are pinned by existing tests.
- No change to `rules/CRITICAL_RULES.md` and no `SKILL.md` grows; new prose goes to `references/`.
- No charter reading in `run_task_checks.py`, `task_contract.py` or the negative proof.

## Architecture and Technical Design

```mermaid
flowchart TD
    CH[".agents/config/charter.json"] --> PC["scripts/project_charter.py<br>load, validate, is_load_bearing, is_production_path"]
    PC --> R10["check_epic_readiness.py<br>rule R10"]
    PC --> CR["critic_review.py<br>production_paths_changed"]
    PC --> DR["design_risks.py<br>_production_files"]
    PC --> AE["audit_epic.py main<br>Load-bearing paths section"]
    PC --> BP["scripts/back_pressure.py"]
    PC --> RC["resume_context.py<br>validate_full_auto_gate_approval"]
    GL["primary .devtool/state/gate_ledger.jsonl"] --> BP
    HS["primary HLD Status lines"] --> BP
    FA["full_auto_mode.is_full_auto_armed"] --> BP
    AE --> RX["epic_audit.json<br>reasons, load_bearing"]
    RX --> LR["lifecycle_runner.py<br>Gate 5 reports"]
    BP --> LR
    BP --> G2["Gate 2 prompt and Stage 3 entry (prose)"]
```

One module owns the charter. Every consumer imports it; none reads the file itself. The module
lives in `scripts/` beside `persona_config.py`, because consumers exist both in `scripts/`
(`resume_context.py`, `back_pressure.py`) and under `skills/dev-implementation/resources/scripts/`.
Skill scripts load it the way `design_risks.persona_config_module()` loads `persona_config`.

Two decisions keep existing tests untouched:

- **The audit grows in `main`, not in `build_audit`.** The new section and code are computed by a
  new function and merged where the `Critic` section is merged today.
- **Readiness grows by a new rule.** `R10` has its own check function and its own lines; no line of
  `R1` to `R9` changes.

## Feature Maintenance Map

| To change this | Edit here | Then run |
|---|---|---|
| Charter keys, defaults, validation messages | `scripts/project_charter.py` (`load_charter`, `_validate`) | `tests/test_pcb_charter_unit.py` |
| What counts as load-bearing | `project_charter.is_load_bearing` | `tests/test_pcb_charter_unit.py`, `tests/test_pcb_readiness_r10_integration.py` |
| What counts as production for the critic and oracle ordering | `project_charter.is_production_path` | `tests/test_pcb_classifier_integration.py`, the `dtrp` critic and design-risk suites |
| The readiness rule and its messages | `check_epic_readiness.check_charter` | `tests/test_pcb_readiness_r10_integration.py` |
| The audit section, the reason code, the receipt key | `audit_epic.audit_load_bearing`, `audit_epic.main` | `tests/test_pcb_audit_load_bearing_integration.py` |
| The awaiting-finish count or the landed signal | `back_pressure.awaiting_epics`, `back_pressure.has_landed` | `tests/test_pcb_back_pressure_integration.py` |
| The `BACK_PRESSURE:` line, exit codes, release | `back_pressure.evaluate`, `back_pressure.main` | `tests/test_pcb_back_pressure_integration.py` |
| The Full Auto stamp refusal | `resume_context._load_bearing_stamp_refusal` | `tests/test_pcb_full_auto_stamp_integration.py` |
| When the runner checks the queue; the Gate 5 sentence | `lifecycle_runner._back_pressure_gate`, `_load_bearing_gate5_lines` | `tests/test_pcb_runner_integration.py` |
| The kit's own lists | `.agents/config/charter.json` | `d3nexus check-readiness <epic>` on any open epic |
| What a role is told to do | `skills/dev-lifecycle/references/project-charter.md` and the references it links | `tests/test_pcb_docs_contract_integration.py` |

## Module Contracts and Interfaces

### Charter Module

`scripts/project_charter.py`, standard library only.

```python
CHARTER_PATH = ".agents/config/charter.json"
TIERS = ("revival", "greenfield", "oss", "client-production")
STRICT_TIER = "client-production"
DEFAULT_MAX_AWAITING = 3
DOC_SUFFIXES = (".md", ".mdx", ".rst", ".txt", ".adoc")

class CharterError(Exception): ...

@dataclass(frozen=True)
class Charter:
    tier: str
    load_bearing_paths: tuple[str, ...]
    behaviour_doc_paths: tuple[str, ...]
    max_epics_awaiting_finish: int

def parse_charter(text: str) -> Charter
def load_charter(root: Path, ref: str | None = None) -> Charter | None
def is_load_bearing(path: str, charter: Charter | None) -> bool
def is_production_path(path: str, charter: Charter | None, is_test: Callable[[str], bool]) -> bool
def first_load_bearing(entries: Iterable[tuple[str, bool]], tracked: Sequence[str], charter: Charter | None) -> str | None
def summary(charter: Charter | None) -> str
```

- `parse_charter` raises `CharterError` with one message naming the first problem, checked in this
  order: `charter is not valid JSON`, `charter is not an object`, `missing key '<key>'`,
  `unknown key '<key>'`, `key '<key>' has the wrong type`, `schema_version must be 1`,
  `tier '<value>' is not one of revival, greenfield, oss, client-production`,
  `max_epics_awaiting_finish must be at least 1`, `'<key>' holds an empty glob`,
  `'<key>' holds an absolute glob: <glob>`. A boolean is not an integer.
- `load_charter(root)` reads the working tree. `load_charter(root, ref)` reads `git show
  <ref>:.agents/config/charter.json`. Both return `None` when the file does not exist there and
  raise `CharterError` when it exists and is invalid. A git failure other than "path does not
  exist" raises `CharterError`.
- `is_load_bearing` is true for `CHARTER_PATH` whenever `charter` is not `None`, and for a path
  matching any glob of `load_bearing_paths`. Globs are matched with the dialect of
  `task_contract.path_matches` (`**/`, `**`, `*`, `?`); the module carries its own copy of that
  small function so that `scripts/` does not import from a skill directory, and a unit test holds
  the two implementations equal on a shared table of cases.
- `is_production_path` is false for a path under `.devtool/`, for a path ending in `.vi.md`, and
  when `is_test(path)` is true. Otherwise it is true when the lower-cased path does not end in one
  of `DOC_SUFFIXES`, or when the path matches a glob of `behaviour_doc_paths`.
- `first_load_bearing` is the "may edit" rule shared by readiness and the Full Auto stamp. Each
  entry is `(pattern, is_new)` from a task's `Allowed files`. An entry with `is_new` true is tested
  as the literal path. Any other entry is resolved over `tracked` with the module's own matcher, the
  dialect that enforces `Allowed files`, and as a directory prefix; `fnmatch` is not used, because
  it disagrees with that dialect on `**/` and on `*`. An entry that resolves to nothing is tested
  as the literal path. The
  function returns the first load-bearing path in sorted order, or `None`.
- `summary` returns `charter: absent` or
  `charter: tier=<tier> load_bearing_paths=<n> behaviour_doc_paths=<n> max_epics_awaiting_finish=<m>`.

### Readiness Rule R10

`check_epic_readiness.check_charter(ctx) -> list[Finding]`, registered in `CHECKS` after `R9`.
`render_report` prints the `R10` lines after the `R9` finding lines and before the `DESIGN_RISKS`
block, so the block still sits directly above `Result:`.

| Condition | Line |
|---|---|
| No charter in the working tree | `R10 PASS`, `R10 NOTE charter: absent` |
| Charter invalid | `R10 FAIL charter: <message of CharterError>` |
| Charter valid | `R10 NOTE <summary>` |
| A glob of either list matches no tracked file | `R10 WARN charter: glob matches no tracked file: <glob>` |
| A task may edit a load-bearing path and is not `review_tier: "full"` | `R10 FAIL <task stem>: may edit load-bearing path <path> and is not review_tier "full"` |

- A task **may edit** a load-bearing path when `project_charter.first_load_bearing` returns one for
  the entries of `task_contract.parse_allowed_files` and the files of `git ls-files`.
- One `FAIL` per task, naming the path the function returns.
- `review_tier` is read with `design_risks`' frontmatter reader, the one `R9` uses.
- Tasks whose mirror is already `status: "done"` (`_is_task_done`) are skipped.

### Shared Production Classifier

- `critic_review.production_paths_changed(root, merge_base)` loads the charter at `HEAD` and keeps
  a changed path when `project_charter.is_production_path(name, charter, is_test)` is true, with
  `is_test` built from `slr.is_test_path` and the globs it already loads.
- `design_risks._production_files(root, mirrors, tracked)` loads the charter from the working tree
  and applies the same function.
- `design_risks.DOC_SUFFIXES` stays as a name bound to `project_charter.DOC_SUFFIXES`, because
  `critic_review.py` and tests import it. `audit_epic.DOC_SUFFIXES` is not touched.
- An invalid charter makes both functions raise. `production_paths_changed` re-raises
  `CharterError` as `RuntimeError("charter: <message>")`, the error type its callers already
  handle: the audit renders it as `missing — the critic state could not be read: ...` with the code
  `critic-missing`. `design_risks.evaluate` calls the classifier only for the change kinds
  `migration` and `refactor`; there it adds one `FAIL` finding `charter: <message>` and skips the
  oracle checks. For a `feature` an invalid charter is reported by `R10` alone.
- The unpinned check leaves out every path with a documentation suffix, declared or not:
  `find_paired_test` pairs a file only with a test of the same suffix, so a declared document
  would warn for ever (erratum SE-13). Oracle ordering still sees it.
- `design_risks._resolve` expands a glob entry with the charter module's `path_matches` in place of
  `fnmatch`, so `R9` and `R10` read `Allowed files` in the dialect that enforces them.

### Audit Section and Reason Code

```python
def audit_load_bearing(root: Path, merge_base: str, commits: list[Commit]) -> tuple[list[str], list[str]]:
    """Items of the `Load-bearing paths` section and the changed load-bearing paths, sorted and unique."""
```

- Charters are loaded at `merge_base` and at `HEAD`, keeping whether `.agents/config/charter.json`
  exists at `merge_base` (`base_exists`) separate from whether it parses (`base`). A path is listed
  when it is load-bearing under either parsed charter, or equals `.agents/config/charter.json`.
  Invalid at `HEAD` raises `ContractError(f"charter: {message}")`, which `main` turns into exit `2`.
  Invalid at `merge_base` keeps `base = None` with `base_exists = True`, so replacing it with a valid
  charter uses `HEAD` alone and deleting it at `HEAD` still lists `.agents/config/charter.json`
  rather than collapsing to `charter absent`.
- Items are `<short sha> <path>`, one per commit and path, in commit order.
- No charter file on either side (`head is None` and `not base_exists`): the items are
  `["charter absent"]` and the path list is empty.
- `main` calls it after `build_audit` and before `audit_critic`, inside the block that turns
  `ContractError` into exit `2`, with the commits of `load_commits(root, base)`. The printed
  sections become the nine of `build_audit`, then `Load-bearing paths`, then `Critic`.
- The reason list becomes the reasons of `build_audit`, then `load-bearing-path` when the path list
  is not empty, then the critic code (erratum SE-01). A load-bearing path of the net diff
  `merge_base..HEAD` that no listed commit names, as after a merge resolution, is listed as
  `(merge) <path>` and counts for the code.
- `write_audit_receipt` gains a keyword argument `load_bearing: list[str] = ()` and writes it as
  the receipt key `load_bearing`. No other key changes.
- `Result:` and the exit code do not depend on the section.

### Back-Pressure Check

`scripts/back_pressure.py`, exposed as `d3nexus back-pressure`.

```text
back_pressure.py --epic <slug> [--release --confirm-text "<Role 1.0's words>"]
```

```python
@dataclass(frozen=True)
class Evaluation:
    status: str            # "ok", "warn" or "stop"
    awaiting: tuple[str, ...]
    limit: int
    tier: str              # a tier name or "none"
    released: bool
    error: str             # empty unless the first row of the status table applies
    def line(self) -> str
    def exit_code(self) -> int   # 2 for "stop", else 0

def has_landed(primary_root: Path, slug: str) -> bool
def awaiting_epics(primary_root: Path, exclude: str) -> list[str]
def evaluate(primary_root: Path, epic: str) -> Evaluation
```

- **Primary root** is `full_auto_mode.resolve_primary_repo_root(cwd)`. Outside a git repository
  the command prints the stop line and `not inside a git repository` on standard error.
- **Strict ledger read.** `scan_gate_ledger` skips a line it cannot parse. Before it is called, the
  command reads `.devtool/state/gate_ledger.jsonl` itself when the file exists: a non-blank line
  that is not a JSON object is the error `gate ledger: line <n> is not a JSON object`, and a file
  that cannot be read is the error `gate ledger: <reason>`. Either one is a `stop`. A Markdown data
  row that the ledger parser cannot read or whose epic cell is empty, and a jsonl entry without a
  text `epic` or an integer `gate` (a `bool` and non-ASCII digits are refused), are errors of the
  same kind: a dropped row would undercount.
- **Counted.** `awaiting_epics` reads both ledger files of the primary checkout itself and only reads
  them: the entries of `.devtool/state/gate_ledger.jsonl`, then every entry of
  `resume_context.parse_gate_ledger_markdown` for `.devtool/GATE_LEDGER.md` whose key (timestamp,
  epic, gate, commit) the jsonl file lacks, the key the hydration uses; the union is ordered by
  timestamp. A row that arrived by a pull is therefore counted although the local jsonl file exists. It does not call
  `scan_gate_ledger`, which rewrites the jsonl file (erratum SE-12). Entries are grouped by the
  slug with `-` replaced by `_`. An epic is counted when the latest Gate 4 entry of its group is not
  a revocation, it has not landed, and its group differs from that of `exclude`. The printed slug is
  the spelling of that latest entry. The result is sorted.
- **Landed signal.** `has_landed` is true when the primary checkout holds the epic's HLD
  (`.devtool/epic/<dir>/<dir>.md` or the legacy `<dir>.en.md`, the directory found under the slug
  or its `-`/`_` variant) and its Status value begins with `done`, compared in lower case after backticks and quotes are
  stripped. The Status line is found with the patterns of `sync_task_status.py`, so every form the
  board sync accepts is accepted here.
  When the primary checkout holds no HLD for the slug, the epic has not landed and is counted: its
  documents may still sit on an unmerged branch. Role 1.0 removes a stale entry by revoking its
  Gate 4. See LCD-1.
- **Status.** `limit` is the charter's `max_epics_awaiting_finish` or `3`. `tier` is the charter's
  tier or `none`. With `n = len(awaiting)`:

| Condition | `status` | Exit |
|---|---|---|
| Charter invalid, ledger unreadable, or not a git repository | `stop` | 2 |
| `n < limit` | `ok` | 0 |
| `n >= limit`, tier is not `client-production`, Full Auto not armed | `warn` | 0 |
| `n >= limit`, tier is `client-production` or Full Auto armed, a matching release exists | `warn` | 0 |
| `n >= limit`, tier is `client-production` or Full Auto armed, no matching release | `stop` | 2 |

- **Output.** One line on standard output, and nothing else there:

```text
BACK_PRESSURE: status=<ok|warn|stop> awaiting=<n> limit=<m> tier=<tier|none> epics=<slug,slug|none> release=<none|recorded>
```

  A `stop` caused by the first row prints `awaiting=? limit=? tier=? epics=? release=none` and the
  reason on standard error. The `release` field is erratum SE-02.
- **Full Auto armed** is `full_auto_mode.is_full_auto_armed(primary_root, epic)`.
- **Release.** `--release` requires `--confirm-text` with non-blank text. It appends
  `{"timestamp", "epic", "awaiting": [...], "confirm_text"}` to
  `.devtool/state/back_pressure_releases.jsonl` in the primary checkout, under the state lock the
  ledger uses, then evaluates and prints the line. A release **matches** when its `epic` equals
  `--epic` and the current awaiting list is a subset of the recorded one: if another epic joins the
  queue, the check stops again. `--release` exits `2` without recording when `n < limit`, and when the
  `stop` comes from the first row of the table. It records whenever the queue is full, also when
  the status is `warn`: the runner's halt disarms Full Auto Mode, so the release must be recordable
  after the halt (erratum SE-11). The `release` field prints `recorded` whenever the queue is full
  and a matching release exists. Slugs in a release are compared with `-` replaced by `_`, as
  in the count. A line of the release file that is not a JSON object is the error
  `releases: line <n> is not a JSON object`, a `stop`.
- The command never writes to the ledger and never changes a pending decision; the caller does
  that, as with `quota-check`.

### Full Auto Gate 2 Stamp

`resume_context._load_bearing_stamp_refusal(root, epic_slug, worktree_root) -> str`, called by
`validate_full_auto_gate_approval` for gate `2` after the existing design-pass block, on every
`--by full-auto` stamp of Gate 2, a re-stamp included. It reads `Allowed files` with
`task_contract.parse_allowed_files`, loaded the way `_load_critic_review` loads `critic_review`.

- Charter absent, or tier other than `client-production`: empty string, the stamp proceeds.
- Charter invalid: `Gate 2 --by full-auto refused: charter: <message>`.
- Tier `client-production` and at least one task mirror of the epic may edit a load-bearing path
  (the `R10` rule): `Gate 2 --by full-auto refused: tier client-production and load-bearing paths
  in <stem>, <stem>; Role 1.0 stamps Gate 2 for this epic`.
- The epic directory is found the way `_design_pass_refusal` finds it.

### Runner and Gate 5

- **Back-pressure gate.** `lifecycle_runner._back_pressure_gate() -> bool` calls the injectable
  attribute `self.back_pressure_eval` (default `back_pressure.evaluate`, as `self.quota_gate` holds
  the quota check) once per epic. `PipelineState` gains the field
  `back_pressure_checked: bool = False`; the gate runs in the `IMPLEMENTATION` branch of
  `_run_stages` before `step_implementation` when the field is false, prints the line, and sets
  the field on `ok` and `warn`. On `stop`, and when the evaluation raises, it calls
  `_halt_with_decision` with the halt reason `BACK_PRESSURE_STOP`, the checkpoint event
  `runner_halted` and the decision kind `blocker`, and Stage 3 does not start. The decision
  reason holds the line, the error of an error stop, and the way out: finish an epic of the queue
  or record a release (for an error stop: repair the charter or the ledger), re-arm Full Auto Mode
  if it was armed, and run the runner again. After the halt the gate puts the stage back to
  `implementation`, so a plain re-run repeats the check; `--reset-stage` is not needed, and in a
  queue it would restart every epic. The gate runs after the Full Auto TTL check, so an expired
  window halts first and never marks the queue as checked. The decision kind is `blocker`, because
  the task dashboard raises only `quota` and `blocker` decisions. A passing check that follows
  such a halt clears the halt reason, the last error and the pending decision. `sync_gate_ledger`
  appends the entry to the jsonl ledger of the primary checkout when the repository has no
  `scripts/resume_context.py`, after copying into that file the Markdown ledger rows it lacks, and
  writes nothing else, so a runner in a consumer repository records
  its gates, the tree stays clean for Gate 4 and the queue can be counted (erratum SE-14). At both
  places where Gate 4 completes, a failed recording halts with the reason `GATE_LEDGER_SYNC_FAILED`
  and a `blocker` decision: a finished epic that is missing from the ledger is missing from the
  queue. After a `BACK_PRESSURE_STOP` of the same epic a `warn` passes only with a recorded release,
  because the halt has disarmed Full Auto Mode and a plain re-run would otherwise pass unreleased. That helper
  disarms Full Auto Mode, as every runner halt does. A resumed run with the field set skips the
  gate. A dry run does not evaluate.
- **Gate 5 sentence.** `_load_bearing_gate5_lines(root) -> list[str]`, a module-level function,
  reads `load_bearing` from a current `epic_audit.json` under `root`. When the list is not empty it returns
  `This epic changed load-bearing paths; read these diffs line by line:` followed by one `- <path>`
  line each, sorted. `render_final_executive_report`, the one report that prints
  `_human_read_line()`, prints these lines directly under it. `_human_read_line` itself is
  unchanged. `render_unified_gate5_report` prints the same lines for each epic of a queue, under
  its critic block and read from that epic's worktree (erratum SE-09). Without a current receipt
  there it prints `Load-bearing paths: unknown (no current audit receipt)`; the single-epic report
  prints nothing in that case, because its `HUMAN_READ_REQUIRED:` line already says
  `audit-receipt-missing`. When a current receipt names a `head_sha` other than `HEAD`, both reports add
  `Load-bearing paths: commits after the audit at <sha> are not listed`, because a receipt stays
  current across commits under `docs/**`.

### Charter Files and Prose

- `.agents/config/charter.json`: the content of the spec's section The Kit's Own Charter.
- `templates/charter.json`: a valid charter with tier `greenfield` and empty lists.
- `skills/dev-lifecycle/references/project-charter.md`: keys, tiers, Silence Is Stop, the
  `BACK_PRESSURE:` line and its three call points, how to release a stop, how to adopt.
- Linked from the references that already carry the step in question, never from a `SKILL.md`
  body that would grow: the Gate 2 prompt rules (`dev-designer/references/design-risk-sections.md`,
  Gate 2 Quoting Rules, one added rule: quote the `BACK_PRESSURE:` line), the Stage 3 entry
  (`dev-implementation/references/entry-point-and-resume.md`, one added step for a fresh entry),
  the reason-code table (`dev-implementation/references/gate4-semantic-integrity.md`), the task
  rules (`dev-designer/references/task-template-examples.md`, the `review_tier` rule), and the
  Full Auto protocol (`full-auto-on/arbiter-and-queue-protocol.md`, the stamp refusal and the
  queue rule).

## Least-Confident Decisions

### LCD-1: The HLD Status line on the primary checkout is the landed signal

- **Assumption**: After an epic is merged, the primary checkout's HLD always says `Done`, and it
  never says so before the merge. Run against the real ledger at `83ce0138`: 21 epics have a Gate
  4 entry, none revoked, all 21 have an HLD whose Status begins with `done`, so the count is `0`
  and the two epics without a Gate 5 entry are excluded. Not verified: a squash merge, an epic
  abandoned after Gate 4, an epic recorded with `--repo` for another repository, and whether any
  flow writes `Done` on the base branch before the merge.
- **If wrong**: The count is wrong in one direction for good. An epic that never reaches `Done`
  keeps the queue one fuller until someone edits its HLD; a `Done` written early hides waiting
  work. It shows first as a `BACK_PRESSURE:` line that names an epic Role 1.0 knows is finished.
- **Tasks**: `task_06_back_pressure_check.md`

### LCD-2: Declared documents enter oracle ordering through the same classifier as the critic

- **Assumption**: One classifier for both checks is right: a declared skill file is production for
  the critic and for oracle ordering, and it stays out of the unpinned list because no test can be
  paired with a Markdown file.
- **If wrong**: A refactor epic must order a declared document after the oracle task although no
  test can pin a document, and designers read that as noise; or the classifier disagrees with the
  negative proof, which still treats the same file as documentation. It shows first in the
  regression rows of the classifier task, on the `dtrp` design-risk suite.
- **Tasks**: `task_04_shared_production_classifier.md`

### LCD-3: New output is inserted where no existing test looks

- **Assumption**: No existing test depends on the line that follows the `R9` lines of the
  readiness report, on `Critic` directly following `Gate 5 items` in the audit output, or on the
  exact key set of `epic_audit.json`. This was read from greps over `tests/` and the script test
  files (`R9 PASS` is asserted by membership, `DESIGN_RISKS:` by prefix, `Result:` as the last
  line, receipts by the keys they read). No prototype was run against the full suite.
- **If wrong**: An existing test needs a changed line, which the existing-test lock rejects. It
  shows first in the REGRESSION rows of the readiness and audit tasks; the task stops and reports,
  and the path then needs an `(amend)` bullet granted by Role 1.0.
- **Tasks**: `task_03_readiness_charter_rule.md`, `task_05_audit_load_bearing_section.md`

## Impact Analysis

| File | Change | Existing callers and tests to keep green |
|---|---|---|
| `scripts/project_charter.py` (new) | Whole module | — |
| `scripts/back_pressure.py` (new) | Whole module | — |
| `bin/d3nexus` | One mapping entry `back-pressure` | The tests that list subcommands (to be grepped at task writing) |
| `skills/dev-implementation/resources/scripts/check_epic_readiness.py` | `check_charter`, `CHECKS`, `render_report` | `test_check_epic_readiness.py`, the `dtrp` readiness suites, every suite that runs readiness or packaging on a fixture |
| `skills/dev-implementation/resources/scripts/critic_review.py` | `production_paths_changed` | The `dtrp` critic suites, `audit_epic.audit_critic` |
| `skills/dev-implementation/resources/scripts/design_risks.py` | `_production_files`, `DOC_SUFFIXES` binding, the charter finding in `evaluate` | `tests/test_dtrp_design_risks_unit.py`, the readiness suites |
| `skills/dev-implementation/resources/scripts/audit_epic.py` | `audit_load_bearing`, `main`, `write_audit_receipt` | `test_audit_epic.py`, the `vint` and `dtrp` audit suites, `run_external_review.py` (reads `###` sections generically), `lifecycle_runner.py`, the `gate4-verifier` contract |
| `scripts/resume_context.py` | `_load_bearing_stamp_refusal`, one call in `validate_full_auto_gate_approval` | The `fam` and `dtrp` Full Auto suites |
| `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `_back_pressure_gate`, state field, `_load_bearing_gate5_lines`, two report sites | The runner suites; the state file of a run started on 1.45.0 lacks the new field and must load with the default |
| `scripts/verify.sh` | Registration of the new suites | — |
| `.agents/config/charter.json` (new), `templates/charter.json` (new) | Data | — |
| Six reference pages, `CHANGELOG.md` | Prose | The docs-contract tests of earlier epics (word caps, link checks) |

Blast radius outside the kit: a consumer repository gains the `BACK_PRESSURE:` line and, under Full
Auto, a stop when three epics await finish. Nothing else changes there until it adds a charter.

Self-application: once the kit's charter is committed in this epic, `scripts/verify.sh` and
`.agents/**` are load-bearing. The tasks of this epic that touch them are `review_tier: "full"` by
design, and the epic's own Gate 5 report carries `load-bearing-path`.

## Shared Contract Impact

None — self-contained feature. The repository has no `shared-contracts/` directory.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/project_charter_backpressure/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/project-charter-backpressure.xml tests/test_pcb_charter_unit.py tests/test_pcb_charter_git_integration.py tests/test_pcb_kit_charter_integration.py tests/test_pcb_readiness_r10_integration.py tests/test_pcb_classifier_integration.py tests/test_pcb_audit_load_bearing_integration.py tests/test_pcb_back_pressure_integration.py tests/test_pcb_full_auto_stamp_integration.py tests/test_pcb_runner_integration.py tests/test_pcb_docs_contract_integration.py tests/test_pcb_e2e_acceptance.py -> build/test-results/project-charter-backpressure.xml

Each test file that holds a `[Tier C - Integration]` scenario carries `integration` or `e2e` in its
name.

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| Charter file to `Charter` value | `.agents/config/charter.json` | `project_charter.load_charter` | Tier A Unit; Tier C1 on a git fixture for the `ref` form |
| Charter and task mirrors to `R10` lines | `project_charter`, task mirrors | `check_epic_readiness.py` | Tier C1 Subprocess on a git fixture |
| Charter to critic eligibility and oracle ordering | `project_charter.is_production_path` | `critic_review.py`, `design_risks.py` | Tier C1 on a git fixture, with and without the key |
| Charter and commits to audit section, reasons, receipt | `audit_epic.audit_load_bearing` | `audit_epic.main`, `epic_audit.json` | Tier C1 Subprocess on a git fixture |
| Ledger, HLD Status, Full Auto state to `BACK_PRESSURE:` line | Gate ledger, epic directories | `back_pressure.py`, the runner | Tier C1 Subprocess on a git fixture and state files |
| Charter and task mirrors to stamp refusal | `project_charter`, task mirrors | `resume_context.py --gate 2 --by full-auto` | Tier C1 Subprocess and state files |
| Receipt to Gate 5 report | `epic_audit.json` | `lifecycle_runner.py` reports | Tier C1 In-process runner on a git fixture |

## Verification Environment

- **Data Isolation**: Every test builds its own git repository, `.devtool/state` directory and home
  directory inside a pytest `tmp_path`, with `GIT_CONFIG_GLOBAL=/dev/null` and `HOME` and
  `REAL_HOME` pointing into `tmp_path`. The gate ledger, the release file, the Full Auto state and
  the charter are always the fixture's.
- **No external model is called.** No task of this epic starts a review provider.
- **Forbidden Live Stores**: the real `.devtool/state/` of this repository, `~/.claude`,
  `~/.codex`, `~/.gemini` and any network endpoint. The kit's own
  `.agents/config/charter.json` is read by one test only, the one that checks it is valid; no
  other test takes it as input. No task has a `Needs` variable.
- **Live-store sentinel**: the first task asserts that the fixture's primary root resolves inside
  `tmp_path` before any state file is written.
- **Fixture reuse**: read-only git fixtures are module-scoped; inputs that differ only in value use
  `pytest.mark.parametrize`.

## Comprehensive BDD Scenario Coverage

All 57 scenarios (`PCB-HP-01`..`PCB-HP-14`, `PCB-EC-01`..`PCB-EC-12`, `PCB-ST-01`..`PCB-ST-10`,
`PCB-AR-01`..`PCB-AR-09`, `PCB-FR-01`..`PCB-FR-12`) across Happy Path, Edge Cases, State
Transitions, Architecture and Isolation, and Fault Resilience are defined in
[bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **Order inside the epic.** The charter module lands first; every other code task depends on it.
  The kit's own charter lands in its own task, so a faulty list can be reverted alone.
- **Default-off for results.** With no charter, the critic, `R9`, the audit result and the stamp
  behave as in 1.45.0. Regression rows run the `vint` and `dtrp` suites unchanged to show it.
- **Default-on for the queue check.** Limit 3, `warn`, in every repository; `stop` under Full Auto.
  The changelog and the release notes say so in their first lines for this epic.
- **Old runner state.** A runner state file written by 1.45.0 has no `back_pressure_checked`; it
  loads as `False`, so an epic resumed across the upgrade is checked once. That is accepted.
- **Reverting.** Deleting `.agents/config/charter.json` returns a repository to the default
  behaviour without a code change; the deletion itself is reported once as a load-bearing change.
- **Full Auto Mode is not armed for this epic** unless Role 1.0 arms it.

## Kanban Tasks Breakdown

1. [Task 01](task_01_charter_module.md) — `scripts/project_charter.py` with `parse_charter`,
   `load_charter`, `is_load_bearing`, `is_production_path`, `first_load_bearing`, `summary`, the
   loader `design_risks.project_charter_module`, the shared test support and the live-store
   sentinel.
2. [Task 02](task_02_kit_charter_template_and_reference.md) — `.agents/config/charter.json`,
   `templates/charter.json`, `skills/dev-lifecycle/references/project-charter.md`.
3. [Task 03](task_03_readiness_charter_rule.md) — rule `R10` in `check_epic_readiness.py` (LCD-3).
4. [Task 04](task_04_shared_production_classifier.md) — `critic_review.py` and `design_risks.py` call the
   shared classifier (LCD-2).
5. [Task 05](task_05_audit_load_bearing_section.md) — `audit_load_bearing`, the section, the reason code
   and the receipt key in `audit_epic.py` (LCD-3).
6. [Task 06](task_06_back_pressure_check.md) — `scripts/back_pressure.py`, the `d3nexus back-pressure`
   mapping, the release record (LCD-1).
7. [Task 07](task_07_full_auto_gate2_stamp_refusal.md) — `_load_bearing_stamp_refusal` in
   `resume_context.py`.
8. [Task 08](task_08_runner_back_pressure_gate_and_gate5_lines.md) — the runner gate, the state field and
   the Gate 5 lines in `lifecycle_runner.py`.
9. [Task 09](task_09_lifecycle_prose_and_changelog.md) — the five reference pages, `CHANGELOG.md`, the
   docs-contract test.
10. [Task 10](task_10_end_to_end_acceptance_and_suite_registration.md) — the end-to-end acceptance suite,
    the registration of every new suite in `scripts/verify.sh`, the remaining scenario IDs.

All ten tasks are `review_tier: "full"`: tasks 03 to 06 carry a least-confident decision, tasks 02
and 10 edit load-bearing paths of the kit's own charter, and tasks 01, 07, 08 and 09 change a shared
module, the gate stamp, the runner or the instructions every role reads.

Dependencies: 01 blocks 02 to 07; 05 and 06 block 08; 02 to 08 block 09; 09 blocks 10.

## Spec Errata

- **[SE-01] `load-bearing-path` sits before the critic code, not last (Ref: Source Spec, Gate 4: Reason Code, and Acceptance Criterion 7)**: the spec appends the new code after all existing codes. `lifecycle_runner._human_read_line` rebuilds its line from the receipt's reasons without the critic codes and then appends the critic code derived at `HEAD`. Appending the new code last in the audit would make the audit and the runner print different orders. The new code therefore follows `integrity-report-mode` and precedes `critic-concerns` or `critic-missing`. The relative order of the codes of 1.45.0 is unchanged, and the runner's line needs no change.
- **[SE-02] The `BACK_PRESSURE:` line has a sixth field, `release` (Ref: Source Spec, The Check)**: the spec lists five fields and says a release is recorded. Without a field, a `warn` that Role 1.0 released cannot be told from a `warn` on a lenient tier. The line ends with `release=<none|recorded>`.
- **[SE-03] The audit section is added in `main`, and an absent charter is one item (Ref: Source Spec, Gate 4: Reason Code)**: `tests/test_vint_audit_and_flag_integration.py` pins the section list of `build_audit`. The section is computed by `audit_load_bearing` and merged in `main` before `Critic`. `build_audit`, `build_report` and `human_read_reasons` keep their signatures.
- **[SE-04] An epic with a Gate 4 entry and no HLD in the primary checkout is counted as awaiting (Ref: Source Spec, Error Handling, "An epic in the ledger has no epic directory")**: the spec left this to Stage 2. The first design counted such an epic as landed; the design critic and the Principal Review (round 1, finding 1) showed that this hides an epic whose documents sit on an unmerged branch. The count is conservative now, and Role 1.0 removes a stale entry by revoking its Gate 4. On the real ledger no Gate 4 entry lacks an HLD, so the count on `main` stays 0.
- **[SE-05] The charter module lives in `scripts/`, not beside the lifecycle scripts (Ref: Source Spec, Components and Files Touched)**: `resume_context.py` and the new `back_pressure.py` are in `scripts/` and must not import from a skill directory; skill scripts already load `scripts/persona_config.py` through a loader.
- **[SE-06] The behaviour-document rule of the previous epic's HLD is superseded (Ref: `design_time_risk_prompts.md`, Design-Risk Sections and Rule R9, the definition of an existing production file)**: that HLD excludes every path whose suffix is `.md`, `.mdx`, `.rst`, `.txt` or `.adoc`. From this epic on, such a path is production when the charter's `behaviour_doc_paths` matches it. The archived HLD is not edited.
- **[SE-10] The epic writes the changelog entry, not the release notes (Ref: Source Spec, Components and Files Touched)**: `RELEASE_NOTES.md` describes one released version and is rewritten by the release commit. The epic adds its entry to `CHANGELOG.md` under a heading that no test pins.
- **[SE-08] The queue check validates the ledger file itself (Ref: Source Spec, Error Handling, "Gate ledger unreadable or malformed")**: `resume_context.scan_gate_ledger` drops a line it cannot parse and returns the rest, which would undercount in silence. `back_pressure.py` checks every line before it calls the scanner.
- **[SE-09] One report prints the load-bearing sentence (Ref: Source Spec, Gate 4: Reason Code, Gate 5)**: only `render_final_executive_report` prints the `HUMAN_READ_REQUIRED:` line in the runner. The unified queue report prints no such line today and is not changed; Phase 4.1 of `dev-implementation` learns the sentence from the reason-code table of `gate4-semantic-integrity.md`. Revised after the design critic pass: the unified queue report prints the same lines for each epic, because a queue suppresses the single-epic report.
- **[SE-07] An invalid charter reaches the critic as `critic-missing`, not as an audit error of its own (Ref: Source Spec, Silence Is Stop, clause 1)**: the audit already stops with exit `2` through `audit_load_bearing` before the critic section matters. In the critic's own commands an invalid charter surfaces through the existing `RuntimeError` path. No new exit code is added to `run_external_review.py`.
- **[SE-11] A release is recorded whenever the queue is full (Ref: Source Spec, The Check, Release)**: the spec lets Role 1.0 release a `stop`. The runner's halt disarms Full Auto Mode, after which the same queue reads `warn` on a lenient tier and the release would be refused. The command therefore records a release for any full queue, and the halt reason names the steps: release, re-arm, run again; the gate leaves the stage at `implementation`, so no `--reset-stage` is needed. The decision kind is `blocker`, not a kind of its own. Found by the design critic pass.
- **[SE-12] The queue check parses the ledger files itself (Ref: Source Spec, Back-Pressure, "reads the gate ledger")**: `scan_gate_ledger` hydrates the jsonl file from the Markdown ledger without the lock, so a read-only command cannot call it. Entries are grouped by the slug with `-` replaced by `_`, so a revocation written under the other spelling counts. This narrows SE-08. Found by the design critic pass. Revised after the second pass: both ledger files are merged in memory by the key the hydration uses.
- **[SE-13] Declared documents enter oracle ordering and not the unpinned check (Ref: Source Spec, Behaviour-Bearing Documents)**: the spec says a declared document counts as production for the design-risk checks. `find_paired_test` can never pair a Markdown file with a Python test, so the unpinned warning would be permanent noise. Found by the design critic pass.
- **[SE-14] The runner records its gates in a consumer repository (Ref: Source Spec, Back-Pressure, "counted from the gate ledger")**: the spec counts Gate 4 entries and assumes the runner writes them. `sync_gate_ledger` looked for `scripts/resume_context.py` under the repository root and returned false elsewhere, so a runner-driven queue in a consumer repository would always count 0. It now appends the entry to `.devtool/state/gate_ledger.jsonl` of the primary checkout and writes neither the Markdown ledger nor the lock file, either of which would leave the tree dirty before Gate 4. Found by the design critic pass. Revised after Principal Review round 2: the first form ran the kit's script inside the repository. Revised after round 3: the Markdown ledger rows are hydrated into the jsonl file before the append, because that hydration is count-based and a later render would otherwise drop tracked rows.
