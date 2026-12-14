# Fix Plan: design_time_risk_prompts, Cross-Model Review Round 1 (Codex gpt-6.1-sol, candidate `b3b39c86`)

## Context

Codex (another model family) reviewed the epic at `b3b39c86` and returned CHANGES REQUIRED with 4 Important findings and 1 Minor. Each finding was reproduced in a scratch copy outside the repository and checked against the approved spec, the HLD with its Spec Errata, `bdd_scenarios.md` and the tasks' Decisions Already Made. All five are Valid. Each one is a place where the implementation (or the task contract it was built from) dropped or weakened something the spec states. The fixes stay in files this epic created or changed. They change no line of a test file that exists on `main`, add no word to either capped `SKILL.md`, and edit no task file, HLD, spec or BDD document.

The whole plan (source changes plus the new tests) was applied to a scratch copy (`git archive HEAD`). There, the 15 new test cases pass, and 12 of them fail on the unchanged source (the other 3 are controls that pin today's correct behaviour). `ruff check` and `mypy` are clean. The `ruff format` drift count of `run_external_review.py` stays at 27 lines. On all 48 real HLDs under `.devtool/epic/`, the new parsers and the Kanban exclusion give identical output, and this epic's design fingerprint is unchanged (`75903d41…0274`).

The patched copy also ran the 27 pre-existing test files that reach readiness, packaging or the Gate 2 stamp, plus every `tests/test_dtrp_*.py` suite and the suites that read either prompt: 988 passed, 4 failed. All 4 failures are the two tests that wrap `scripts/verify.sh --full` (`test_ohk_ar_03_*`, `test_tto_ec_06_*`). Inside that run, `test_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock` times out after 10 s, and it fails identically when run alone on the unpatched copy. `test_cehm_e2e_cdp.py` passes alone on both copies, so its failure in the wrapped run came from host load. The full `scripts/verify.sh` in the real worktree remains the authoritative check.

## Findings

| # | Severity | Assessment | Evidence | Proposed action |
|---|----------|------------|----------|-----------------|
| 1 | Important | Valid | `critic_review.py:140-151` `_without_section` treats any line equal to `## Kanban Tasks Breakdown` as the section start, including a line inside a fenced block or an HTML comment, and stops only at the next `## ` line. Probe: an HLD with a fenced skeleton holding that heading, then real prose; changing the prose left `_without_section` output, and so `design_fingerprint`, identical (`same after change: True`). HLD `Critic Core` defines the exclusion as "the HLD text without its `## Kanban Tasks Breakdown` section (from that heading up to the next `## ` heading…)", meaning the Markdown section; SE-08 says "any other change to the HLD or the BDD suite changes it". A stale `design_sha` lets the Gate 2 `--by full-auto` precondition (`resume_context.py`) and the run's reuse check accept a design pass that never covered the changed prose (LCD-3's assumption) | fix |
| 2 | Important | Valid | `design_risks.py:72-74` `_meta_value` takes the first regex match anywhere in the HLD; `_section` (L89-100) takes the first `## <heading>` line anywhere. Reproduced through `check_epic_readiness.py` on the fixture repo. (a) Refactor HLD without an oracle: `R9 FAIL Behaviour Oracle section is missing`, exit 1. (b) The same HLD with a fenced `- **Change kind**: feature` before it: exit 0, `DESIGN_RISKS: kind=feature … oracle=n/a`. (c) The same with an HTML comment instead: exit 0. (d) An unpackaged HLD with no real `Change kind` line and a fenced example further down: exit 0. Spec `Rollout and Compatibility`: "An HLD that has not been packaged must pass R9, so a new epic cannot skip it". Goals: "Refuse Gate 2 readiness for a migration or refactor epic that does not name its behaviour oracle". Spec `Division of Labour` lists "a parser that matches text inside comments" as a verifiable defect. `skills/dev-designer/references/design-risk-sections.md:48-80` ships a fenced "Complete Example" holding exactly these lines, so copying it into an HLD is a realistic accident | fix (Arbiter ruling D1) |
| 3 | Important | Valid | `run_external_review.py:4767-4769` `_critic_candidates_to_try` takes the first `agy` candidate and overwrites its profile with `--profile`. Probe with `critic_priority=["agy:poolA","codex"]`, pool `poolA,poolB`, `--cli agy --profile poolB`: exit 0, `stub.calls == [("agy","poolB")]`. Spec `Independence and Provider Selection`: the list "names the accounts the critic may spend … a provider that is not listed is never called by the critic"; an `agy:<profile>` entry "pins that profile". `critic-review.md`: the listed entries "are then the only accounts the critic may spend" | fix (Arbiter ruling D2) |
| 4 | Important | Valid | `critic-review-prompt.md` holds only "strictly read-only … do not run commands that write to the repository". It has no ban on running tests, linters, builds or gates, no ban on style comments, and no rule against manufacturing objections. L47 sets the `oppose` threshold at "would not merge the change as it stands". Spec `What the Critic Asks`: "does not run tests, linters, builds or gates; read-only inspection such as `git diff` and `git grep` is allowed. It does not comment on formatting, naming or style. It does not manufacture objections: `no-objection` in one line is a valid result, and `oppose` is reserved for a cost the critic would still argue after one round of pushback". `Other Risks`: "The prompt reserves `oppose` for …"; "The prohibition on running tests is prompt-level only". Found while verifying: the six lenses are also missing, and the spec `Design Pass` says "The lenses, the prohibitions and the reply block are the same" for both targets. Root cause: Task 06's prompt contract (Decisions Already Made, "New contract — prompt") omitted the spec's `What the Critic Asks` section; the spec wins | fix, lenses included (Arbiter ruling D3) |
| 5 | Minor | Valid | `principal-review-prompt.md:39` reports a finding only "for every assumption that does not hold". Spec `Consumers of the Block`: "report a finding when the assumption is false, when no Verification row would notice it failing, or when `If wrong` has no Stop condition or rollback". Task 05's prompt contract dropped the last two; the spec wins. `test_dtrp_hp_04_a` checks the paragraph's presence and four tokens only | fix |

## Fix A: Findings 2 and 1 (one shared helper, one commit)

Order: Finding 2 first, because it adds the helper that Finding 1 uses.

### A.1 `skills/dev-implementation/resources/scripts/design_risks.py`

1. Add `import check_bdd_traceability as cbt` right after `import _stack_lifecycle_registry as slr`. The module is already loaded through `task_contract`. Reuse its `FENCE` regex, `^\s*(`{3,}|~{3,})\s*(\S*)`, and the closing rule of its `iter_unfenced_lines`: same character, at least as long, no info string.
2. Add these two functions immediately above `_meta_value`:

```python
def prose_flags(lines: Sequence[str]) -> list[bool]:
    """Per line, True outside fenced code blocks and HTML comments, so an example is never read as a declaration."""
    flags: list[bool] = []
    fence = ""
    in_comment = False
    for line in lines:
        marker = cbt.FENCE.match(line)
        if in_comment:
            in_comment = "-->" not in line
            flags.append(False)
        elif fence:
            if (
                marker
                and marker.group(1)[0] == fence[0]
                and len(marker.group(1)) >= len(fence)
                and not marker.group(2).strip()
            ):
                fence = ""
            flags.append(False)
        elif marker:
            fence = marker.group(1)
            flags.append(False)
        elif line.lstrip().startswith("<!--"):
            in_comment = "-->" not in line.lstrip()[4:]
            flags.append(False)
        else:
            flags.append(True)
    return flags


def _prose_lines(hld_text: str) -> list[str]:
    """The lines of `hld_text`, with every line inside a fenced block or an HTML comment emptied."""
    lines = hld_text.splitlines()
    return [line if prose else "" for line, prose in zip(lines, prose_flags(lines))]
```

Rule in words: fence delimiter lines and every line between them are not prose. Outside a fence, a line whose first non-blank characters are `<!--` starts a comment. That line, and every line up to and including the one holding `-->`, is not prose. A comment that closes on its own line covers only that line. An unclosed fence or comment covers everything to the end of the file, which fails closed.

3. `_meta_value`: search `"\n".join(_prose_lines(hld_text))` instead of `hld_text`. The regex and the return expression stay the same.
4. `_section`: set `lines = _prose_lines(hld_text)` instead of `hld_text.splitlines()`. Everything that reads through `_section` becomes fence- and comment-aware with no other edit: `_lcd_blocks`, `parse_lcds`, `_lcd_findings`, `parse_oracle` and `_oracle_findings`. `_bullets` already skips the emptied lines through its `part.strip()` filter.

Parsers that change: `_meta_value` (so `parse_change_kind` and `parse_design_models`) and `_section` (so `parse_lcds` and `parse_oracle`). Consumers: R9 (`check_epic_readiness.check_design_risks`), `critic_review.design_families` (the critic family filter) and `critic_review.render_gate5_block` (the LCD titles). Unchanged: R1–R8 (`check_epic_readiness.py` CHECKS R1–R8 never call `design_risks`; R7 `check_metadata` keeps its own parsing), `task_contract.section` and `check_bdd_traceability.iter_unfenced_lines`. All of these files are on `main` and are not edited.

### A.2 `skills/dev-implementation/resources/scripts/critic_review.py`, `_without_section`

Keep the original text in the hash. Decide heading-ness only on prose lines:

```python
def _without_section(text: str, heading: str) -> str:
    """`text` without the lines from `heading` up to, not including, the next `## ` line.

    A line inside a fenced block or an HTML comment is never a heading."""
    lines = re.findall(r"[^\n]*\n|[^\n]+", text)
    kept: list[str] = []
    skipping = False
    for line, prose in zip(lines, design_risks.prose_flags(lines)):
        if prose and skipping and line.startswith("## "):
            skipping = False
        if prose and line.rstrip() == heading:
            skipping = True
        if not skipping:
            kept.append(line)
    return "".join(kept)
```

`design_fingerprint`, `resume_context.py`'s Gate 2 precondition (which loads this function by path) and the reuse check pick up the change with no further edit.

### A.3 Tests (append to this epic's suites; tier label only, no bracketed ID)

- `tests/test_dtrp_design_risks_unit.py`: append `test_an_example_in_a_fence_or_a_comment_is_not_a_declaration`, `[Tier A - Unit]`, parametrized over `form`: ```` ```markdown\n{}\n```\n\n ```` (id `fenced`), `~~~\n{}\n~~~\n\n` (id `tilde-fenced`) and `<!--\n{}\n-->\n\n` (id `comment`). Docstring: "[Tier A - Unit] The parsers skip Meta Data lines and sections inside a fenced block or an HTML comment." With `meta = form.format("- **Change kind**: feature\n- **Design model**: gpt-6.1-sol")` it asserts:
  - `parse_change_kind(meta + ds.feature_hld(kind="refactor")) == "refactor"`, and `parse_design_models` of the same text is `["claude-opus-5-5"]`;
  - with `undeclared = meta + ds.feature_hld(kind=None, design_model=None)`: `parse_change_kind(undeclared) is None` and `parse_design_models(undeclared) == []`;
  - a `form`-wrapped `ds.ORACLE_SECTION.format(oracle="x", tasks="`task_01_alpha.md`", pinned="`tests/test_calc.py`").strip()` prefixed to `ds.feature_hld()` gives `parse_oracle(...) is None`;
  - a `form`-wrapped `"## Least-Confident Decisions\n\n### LCD-9: Example\n\n- **Assumption**: a\n- **If wrong**: b\n- **Tasks**: none — example"` prefixed to `ds.feature_hld()` gives LCD numbers `[1, 2, 3]`.
- `tests/test_dtrp_readiness_r9_integration.py`: append `test_an_example_change_kind_line_neither_replaces_nor_supplies_the_declaration`, `[Tier C - Integration]`. It is parametrized over `example` (fenced and HTML-comment forms of `- **Change kind**: feature`, each followed by a blank line) and over `(kind, failure)`:
  - `("refactor", "R9 FAIL Behaviour Oracle section is missing for a refactor epic")`, id `declared-refactor`;
  - `(None, 'R9 FAIL Meta Data line "- **Change kind**:" is missing')`, id `undeclared`. Write this `pytest.param` with one argument per line so `ruff format --check` passes.

  The HLD is `ds.feature_hld(kind=kind)` with `example` inserted before `## Table of Contents`. Tasks are `ds.refactor_tasks()` when `kind` is set, else the default. The test runs `ds.readiness` and asserts exit 1, that `failure` is one of the stdout lines, and that no line starts with `DESIGN_RISKS:`.
- `tests/test_dtrp_critic_record_integration.py`: append `test_a_kanban_heading_inside_an_example_leaves_the_prose_after_it_in_the_fingerprint`, `[Tier C - Integration]`. It is parametrized over ```` ```markdown\n## Kanban Tasks Breakdown\n\n1. Example\n```\n\n ```` (id `fenced`) and `<!--\n## Kanban Tasks Breakdown\n-->\n\n` (id `comment`). The example is inserted right after `## Verification Environment\n\n` of `ds.feature_hld()`, and the repo is built with `ds.make_design_repo(tmp_path, hld=hld)`. Assertions:
  - replacing `Tests run in temporary` with `Tests run in scratch` in the working-tree HLD changes `design_fingerprint`;
  - replacing `1. [Task 01]` with `9. [Task 09]` (the real Kanban section) leaves it equal to the original.
- RED before the source change: all three unit cases, all four readiness cases and both fingerprint cases fail (verified in scratch).

## Fix B: Finding 3

### `skills/dev-implementation/resources/scripts/run_external_review.py`, `_critic_candidates_to_try`

Replace the `if args.cli:` block (today: take `[:1]` of the provider's candidates, then `replace(c, profile=args.profile or c.profile)`) with:

```python
    if args.cli:
        chosen = [c for c in candidates if c.provider == args.cli]
        if args.profile:
            allowed = [c for c in chosen if c.profile in (None, args.profile)]
            if chosen and not allowed:
                print(
                    f"{args.cli}:{args.profile} skipped: the critic priority does not "
                    f"list profile '{args.profile}'",
                    file=sys.stderr,
                )
            chosen = [replace(c, profile=args.profile) for c in allowed]
        candidates = chosen[:1]
```

Behaviour:
- `--profile` pins only an entry with no pinned profile: every agy entry of the derived order, or a bare `agy` entry of an explicit list.
- It selects an explicit `agy:<profile>` entry only when the profiles are equal. It never rewrites a pinned entry.
- When no entry allows the profile, the candidate list is empty. The existing path then prints `CRITIC_REVIEW: missing — no eligible provider` and returns exit 3 with no record, as `--cli` does today for a provider of the design family. The stderr notice is the one above.
- Without `--profile`, behaviour is unchanged. The pool check that follows is unchanged. Do not reformat the file: the `ruff format --diff` drift count must stay at 27 changed lines.

### Test

`tests/test_dtrp_critic_run_integration.py`: append `test_cli_agy_with_a_profile_never_spends_an_account_the_critic_priority_leaves_out`, `[Tier C - Integration]`, parametrized over `(critic_priority, profile, calls, exit_code)`:

| id | `critic_priority` | `profile` | `calls` | exit |
|---|---|---|---|---|
| `unlisted-profile` | `["agy:poolA", "codex"]` | `poolB` | `[]` | 3 |
| `listed-profile` | `["agy:poolA", "codex"]` | `poolA` | `[("agy", "poolA")]` | 0 |
| `unpinned-agy-entry` | `["codex", "agy"]` | `poolB` | `[("agy", "poolB")]` | 0 |
| `derived-order` | `None` | `poolB` | `[("agy", "poolB")]` | 0 |

The test uses `write_settings`, `with_change`, `make_stub(pool=["poolA", "poolB"])` and `run_critic(repo, monkeypatch, "--cli", "agy", "--profile", profile)`. It asserts the exit code and `stub.calls`. For exit 3 it also asserts `NO_PROVIDER_LINE` is among the stdout lines, `agy:<profile> skipped` appears in stderr, and no record exists. RED before the change: `unlisted-profile` (the other three are controls that pass before and after).

## Fix C: Findings 4 and 5 (prompt prose)

### C.1 `skills/dev-implementation/references/critic-review-prompt.md` (one template; both targets render it)

In `## Your task`, replace the trailing `Cover:` of the first paragraph so that the section reads:

```markdown
Argue against the change. Your question is whether it should have been built this way, and what it costs later. Read it through six lenses:

1. Assumption propagation: what the change assumes that nobody stated.
2. Abstraction bloat: an interface, factory or option with exactly one caller.
3. Behaviour change behind a green suite: a case the tests never covered that now behaves differently.
4. Dead code and orphans: what an earlier approach left behind.
5. Maintainability: whether a person who was not in the session understands the shape in six months.
6. Blast radius: what else reads this data, calls this function or depends on this shape.

Do not run tests, linters, builds or gates; read-only inspection such as `git diff`, `git show` and `git grep` is allowed. Do not comment on formatting, naming or style. Do not manufacture objections: `no-objection` with `none` as the strongest objection is a valid answer.

In your answer, cover:
```

The five existing bullets and the `Contract conformance and evidence quality are not your subject.` paragraph follow unchanged. In `## Required output`, replace the first bullet with:

`- \`position\` is exactly one of \`no-objection\`, \`concerns\` or \`oppose\`. Reserve \`oppose\` for a cost you would still argue after one round of pushback from the author, and use \`no-objection\` when you have no objection worth the author's time.`

Constraints already enforced by `test_dtrp_ar_01_*`: the new text holds no `$`, `Result:`, `audit_epic`, `EPIC_AUDIT`, `NEGATIVE_PROOF`, `review_results.md` or `principal_review.md`.

### C.2 `skills/principal-review/references/principal-review-prompt.md` (canonical copy; the pointer stays as SE-14 says)

In the `**Attack the least-confident decisions first.**` paragraph, which must stay one line directly above the blank line before `## Checklist`, replace `and report a finding for every assumption that does not hold.` with:

`and report a finding when an assumption does not hold, when no Verification row would notice it failing, or when its \`If wrong\` has no Stop condition or rollback.`

### C.3 Tests

- `tests/test_dtrp_critic_record_integration.py`: append two module constants and one test:
  - `CRITIC_LENSES`: the six lens names "Assumption propagation", "Abstraction bloat", "Behaviour change behind a green suite", "Dead code and orphans", "Maintainability" and "Blast radius".
  - `CRITIC_PROHIBITIONS`: `"Do not run tests, linters, builds or gates"`, `"Do not comment on formatting, naming or style."`, `"Do not manufacture objections"` and `"after one round of pushback"`.
  - `test_both_critic_prompts_carry_the_lenses_the_prohibitions_and_the_oppose_threshold`, `[Tier C - Integration]`. For targets `code` and `design`, it renders with `prompt_repo(tmp_path)`, takes the text outside the diff block via `split_prompt`, and asserts: no lens missing, no prohibition missing, and `"would not merge the change as it stands"` absent. RED before the change.
- `tests/test_dtrp_design_risk_consumers_integration.py`, in `test_dtrp_hp_04_a_…`: insert two lines after the existing `for token in ("DESIGN_RISKS", …)` loop:
  `for token in ("Verification row", "\`If wrong\`", "Stop condition", "rollback"):` / `assert token in paragraph`. RED before the change.

## Commits (Orchestrator; standard format, no trailer)

1. `[DESIGN_TIME_RISK_PROMPTS] Ignore fenced and commented examples in R9 parsers and the design fingerprint`: Fix A.
2. `[DESIGN_TIME_RISK_PROMPTS] Keep explicit critic accounts pinned under --cli agy --profile`: Fix B.
3. `[DESIGN_TIME_RISK_PROMPTS] Restore the spec's critic lenses, prohibitions and LCD checks in review prompts`: Fix C.

## Verification (scoped, then full)

1. RED: add the tests first. `python3 -m pytest -q tests/test_dtrp_critic_record_integration.py tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py tests/test_dtrp_critic_run_integration.py tests/test_dtrp_design_risk_consumers_integration.py -k "kanban_heading_inside or lenses_the_prohibitions or fence_or_a_comment or neither_replaces or spends_an_account or hp_04_a"` must report exactly 12 failed and 3 passed.
2. GREEN: the same command after the source changes reports 15 passed.
3. Before and after Fix A, the output must be identical: `feature ['claude-fable-5-2'] [1, 2, 3] None 75903d41a24c945095fb8947036118ca05cb4fc5fd3ecd58e761d3e690940274`. The command: `python3 -B -c "import sys; sys.path.insert(0,'skills/dev-implementation/resources/scripts'); import design_risks as d, critic_review as c; from pathlib import Path; t=Path('.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md').read_text(encoding='utf-8'); print(d.parse_change_kind(t), d.parse_design_models(t), [l.number for l in d.parse_lcds(t)], d.parse_oracle(t), c.design_fingerprint(Path('.'), 'design_time_risk_prompts'))"`.
4. Suites: `python3 -m pytest -q tests/test_dtrp_*.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_urc_external_review_integration.py tests/test_fam_lifecycle_hooks.py tests/test_fam_end_to_end_acceptance.py tests/test_tto_external_review.py tests/test_cqra_external_review_proposed.py tests/test_phase1a_review_and_streaming.py tests/test_fpg_english_only_text.py tests/test_tto_docs_and_slimming.py scripts/test_lifecycle_document_contract.py`.
5. Static checks:
   - `ruff check` on the three scripts and five test files;
   - `ruff format --check skills/dev-implementation/resources/scripts/design_risks.py skills/dev-implementation/resources/scripts/critic_review.py` plus the five test files;
   - `ruff format --diff skills/dev-implementation/resources/scripts/run_external_review.py | grep -c '^[-+][^-+]'` must print `27`, the same as at HEAD;
   - `mypy --ignore-missing-imports --follow-imports=silent` on the same eight files.
6. One full `scripts/verify.sh` run (Pre-Review Gate), then the Round 2 confirmation review.

## Decisions for review_results.md

- #1: `fixed in <sha of commit 1>`
- #2: `fixed in <sha of commit 1>`
- #3: `fixed in <sha of commit 2>`
- #4: `fixed in <sha of commit 3>`
- #5: `fixed in <sha of commit 3>`

## Note for Role 1.0 (not part of this round)

R7 (`check_metadata`, on `main`) also reads Meta Data lines without regard to fences. It is a pre-existing rule outside this epic's limits and stays unchanged. Making it fence-aware is a candidate follow-up.
