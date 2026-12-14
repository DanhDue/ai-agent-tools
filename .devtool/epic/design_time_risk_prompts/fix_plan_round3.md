# Fix Plan: design_time_risk_prompts, Cross-Model Review Round 3 (agy gemini-4-neon-xhigh, candidate `972f43e9`)

## Findings

| # | Severity | Assessment | Evidence | Proposed action |
|---|----------|------------|----------|-----------------|
| 1 | Important | Valid | **Root cause:** `resume_context.py:1999` orders the roots `[root, primary_root, worktree_root]`, and `_find_epic_dir` (L1968-1980) returns the first root that holds `.devtool/epic/<slug>`. `main` passes the primary checkout as `root` (`gate_root`, L4563) and the current worktree as `worktree_root` (L4555-4570). The writers use the checkout they run in: `run_critic` (L4966) and `critic_decision` (L4994) read `git rev-parse --show-toplevel`. Gate 2 therefore reads a different checkout from the one the design pass wrote to. **Probe** (primary checkout plus a linked `.worktrees/demo`, Full Auto armed): (a) the primary holds a `no-objection` for its own design, and the worktree holds a revised design with an unresolved `oppose`. `--gate 2 --by full-auto` from the worktree exits 0, and Gate 2 is recorded `by: full-auto`. That is a bypass. (b) A valid worktree `no-objection` with no record in the primary is refused with "no design pass outcome". A Full Auto run then loops, because the pass reuses the same record. (c) Control: when only the worktree holds the epic directory, it is read correctly. **Spec and HLD:** HLD `Full Auto Design Pass` says "The outcome must cover the design being approved". LCD-3 says the precondition "cannot be skipped". SE-07 applies. **In-file precedent:** `check_gate_approval` (L2187-2196) already reads the linked worktree first. **The earlier dismissal** ("searched in the same order as Gate 1") does not hold. Gate 1's `_has_matching_gate1_spec` accepts when any root matches, so its order does not matter. Gate 2 decides on the first match only. Task 07 names `root` because it assumes that the stamp runs where the design lives | fix (Arbiter D1) |
| 2 | Important | Valid | **Root cause:** `run_external_review.py:4879-4889` builds each candidate's probe from `args.thinking_level`. `_run_with_candidate_exhaustion` writes `args.cli`, `args.model` and `args.thinking_level` at four places: L3290-3292, L3381-3383, L3568-3570 and L3714-3716. **Probe:** `critic_priority=["codex","claude"]`, codex effort `xhigh`, claude effort `low`, design family google, and an unparsable codex reply. Codex runs with `model_reasoning_effort=extra-high`, then claude runs with `--effort xhigh` instead of `low`. An explicit `--thinking-level medium` gives `medium` to both, which is correct. **HLD** `External Review Kind critic`, step 4: "Call `_run_with_candidate_exhaustion` once per candidate, with that single candidate". `_resolve_candidate_providers` (L3057-3062) resolves `thinking_arg or providers.<p>.thinking_level/effort or default` for each provider | fix (Arbiter D2) |
| 3 | Important | Valid | **Root cause:** `design_risks.py:79` uses `cbt.FENCE`, `^\s*(`{3,}\|~{3,})\s*(\S*)`, which accepts any indentation and any info string. **Probes:** (a) A line `` ```mermaid``` blocks render… `` before `## Meta Data` gives kind `None`, models `[]` and LCDs `[]`, a false R9 FAIL. (b) An indented-code line `    ```python` gives LCDs `[]`. (c) In a refactor HLD, take a fenced example that holds a line of four spaces and three backticks, followed by `- **Change kind**: feature`. It gives kind `feature`. That fails open, the round 1 Finding 2 class: R9 then skips the oracle. (d) `critic_review._without_section` is fed the same flags, so a Kanban heading after such a line is not excluded. The Step 2 Kanban rewrite then makes the record stale, and the Gate 2 stamp refuses. **Precedent in this epic:** `check_document.spec_sections` (L197-203) already applies the CommonMark rules: at most 3 spaces of indentation, and no backtick in a backtick fence's info string. **Spec** `Division of Labour`: "a parser that matches text inside comments" is a defect. **Spec** `Rollout`: an unpackaged HLD must pass R9 | fix (Arbiter D3) |
| 4 | Minor | Valid | **Root cause:** `critic_review.py:445-448` appends the overrule suffix whenever the overrule's words are non-blank. **The other readers:** `_overrule_covers` (`resume_context.py:1983-1991`) and `_overrule_words` (`run_external_review.py:4906-4912`) honour an overrule only when its `design_sha` is the design being judged, and the position check is applied by their callers. `critic_decision` (L5005-5023) writes an overrule only on an `oppose`, bound to `record["design_sha"]`. **Spec** failure table: "Design pass: `oppose` already overruled by Role 1.0 for the same `design_sha` \| No halt; repeated in the Gate 5 report". The comparison must be with `record["design_sha"]`, not the current fingerprint, because the Gate 5 block shows a stale record (SE-08). Only a hand edit can produce the mismatch, because a reply cannot carry an overrule (EC-12). `test_dtrp_st_02_k` uses an overrule with `design_sha: "x"`, which no command writes | fix |

## Fix 1: Finding 1 (Gate 2 reads the checkout that issues the stamp)

### Source: `scripts/resume_context.py`, `_design_pass_refusal`

Replace line 1999, `roots = [root, primary_root, *([worktree_root] if worktree_root else [])]`, with these two lines:

```python
    # the design pass records where it runs, so read the stamping checkout first
    roots = [*([worktree_root] if worktree_root else []), root, primary_root]
```

The rest of the function stays as it is:
- The fallback `or (root, epic_slug)` is reached only when no root holds the epic directory, and there neither the fingerprint nor the record depends on the root.
- `has_rule_entry(primary_root, …, reported_location=f"design@{fingerprint[:12]}")` keeps reading the ledger in the primary checkout. That is where `log_rule_entry` writes, because it resolves the primary root itself, and the fingerprint now comes from the same checkout as the record.
- Messages and exit codes are unchanged. A refusal still prints `error: <message>` and exits 2.

`resume_context.py` is format-clean at HEAD (drift 0), so `ruff format --check scripts/resume_context.py` must still pass. Do not reformat any other part of the file.

### Neighbouring cases checked

- **`check_gate_approval`**: already reads the linked worktree first. No change.
- **Gate 1 `_has_matching_gate1_spec`**: accepts when any root matches, so the order does not matter. No change.
- **The writers** `run --kind critic`, `critic-decision`, `critic-eligibility` and `critic-report` all use the toplevel of the current directory, which is the same path as `worktree_root`. Reader and writer now agree.
- **A stamp from the primary checkout**: `worktree_root == root == primary_root`, so behaviour is unchanged. Every existing Gate 2 test covers this case.
- **`--workspace-root` or `--repo`**: `wt_for_gate` is `None`, so behaviour is unchanged.
- **`record_gate_approval`**: its in-process call passes `worktree_root=active_wt or worktree_root`, so the same order applies.

### Test: `tests/test_dtrp_full_auto_design_pass_integration.py` (append; it uses the module's existing helpers)

```python
def oppose_in_the_worktree_beside_a_primary_no_objection(
    repo: Path, worktree: Path
) -> None:
    write_record(repo, "no-objection")
    write_record(worktree, "oppose")


LINKED_WORKTREE_OUTCOMES: list[
    tuple[str, Callable[[Path, Path], object], str | None]
] = [
    (
        "no-objection-in-the-worktree",
        lambda repo, worktree: write_record(worktree, "no-objection"),
        None,
    ),
    (
        "missing-entry-for-the-worktree-design",
        lambda repo, worktree: write_missing_entry(worktree),
        None,
    ),
    (
        "oppose-in-the-worktree-beside-a-primary-no-objection",
        oppose_in_the_worktree_beside_a_primary_no_objection,
        OPPOSE,
    ),
]


@pytest.mark.parametrize(
    ("arrange", "refusal"),
    [(row[1], row[2]) for row in LINKED_WORKTREE_OUTCOMES],
    ids=[row[0] for row in LINKED_WORKTREE_OUTCOMES],
)
def test_a_stamp_from_a_linked_worktree_decides_on_the_design_pass_of_that_worktree(
    tmp_path: Path, arrange: Callable[[Path, Path], object], refusal: str | None
) -> None:
    """[Tier C - Integration] A Gate 2 stamp from a linked worktree reads that worktree's design and record, not the primary checkout's copy."""
    repo = make_repo(tmp_path, "repo")
    worktree = repo / ".worktrees" / EPIC
    git(repo, "worktree", "add", "-q", "-b", f"epic/{EPIC}", str(worktree))
    add_architecture_sentence(worktree)
    arrange(repo, worktree)

    done = stamp_gate2(worktree)

    if refusal is None:
        assert done.returncode == 0, done.stderr
        assert gate2_by(worktree) == "full-auto"
        return
    assert done.returncode != 0
    assert refusal in done.stderr
    assert gate2_by(worktree) is None
```

The worktree's design differs from the primary's because of `add_architecture_sentence`. All three cases fail before the change:
- the two accept cases are refused;
- the `oppose` case is accepted.

Commands:
- RED, before the source change: `python3 -m pytest -q tests/test_dtrp_full_auto_design_pass_integration.py -k linked_worktree_decides` reports **3 failed**.
- GREEN, after the source change, the same command reports **3 passed**.
- `python3 -m pytest -q tests/test_dtrp_full_auto_design_pass_integration.py` passes in full.

## Fix 2: Finding 2 (each critic candidate gets its own copy of the arguments)

### Source: `skills/dev-implementation/resources/scripts/run_external_review.py`, `_critic_walk`

Inside `for candidate in candidates:`, right after the `_critic_hooks(...)` call, insert:

```python
        # the loop overwrites cli, model and thinking_level: give each candidate a copy
        attempt = copy.copy(args)
        attempt.profile = candidate.profile
```

Then:
- Change `args._resolved_candidates = _resolve_candidate_providers(` to `attempt._resolved_candidates = _resolve_candidate_providers(`. Keep the argument line and the closing parenthesis as they are.
- Delete the line `args.profile = candidate.profile`.
- In the `_run_with_candidate_exhaustion(...)` call, change `args=args,` to `args=attempt,`.

Keep the rest as it is:
- The probe still reads `thinking_level=args.thinking_level`, which now stays the value the user requested (`None` unless `--thinking-level` is given).
- `args.max_rounds = 1` before the loop stays, and each copy inherits it.
- `copy` is already imported.
- Output lines and exit codes are unchanged: 0 with a record, 2 for a stop, 3 for exhausted or no provider.

Do not reformat the file. `ruff format --diff skills/dev-implementation/resources/scripts/run_external_review.py | grep -c '^[-+][^-+]'` must print 27, as it does at HEAD.

### Neighbouring cases checked

- **The other callers.** `_run_with_candidate_exhaustion` has four other callers (L3856, L4240, L4275, L4511), and each makes one call per run, so no later candidate exists for state to leak into. `_critic_walk` is the only place that calls it repeatedly.
- **`first_review_provider`** builds its own probe `Namespace` and writes nothing back.
- **What the loop reads from `args`:** `epic_dir`, `auto_quota`, `profile`, `max_rounds`, `timeout`, `idle_timeout` and `_resolved_candidates`. Each copy has all of them.
- **What the loop writes:** `cli`, `model` and `thinking_level` now land on the copy only.
- **The record** takes `provider`, `profile` and `model` from `candidate` and the `finish` arguments, never from `args`.

### Tests

- **`tests/dtrp_support.py`, `StubProvider`:**
  - In `__init__`, insert `self.commands: list[list[str]] = []` after `self.calls`.
  - In `_launch`, insert `self.commands.append(list(cmd))` after `self.calls.append(...)`.
  - In the docstring, change `` `(provider, profile)`, runs its `callbacks` entry `` to `` `(provider, profile)` and its argv to `commands`, runs its `callbacks` entry ``.
- **`tests/test_dtrp_critic_run_integration.py`, `write_settings`:**
  - Add the keyword `providers: dict[str, Any] | None = None` after `architect`.
  - After the `critic_priority` branch, add `if providers is not None:` / `    review["providers"] = providers`.
- **`tests/test_dtrp_critic_run_integration.py`:** append this test.

```python
@pytest.mark.parametrize(
    ("thinking", "codex_effort", "claude_effort"),
    [
        pytest.param((), "model_reasoning_effort=extra-high", "low", id="configured"),
        pytest.param(
            ("--thinking-level", "medium"),
            "model_reasoning_effort=medium",
            "medium",
            id="explicit-thinking-level",
        ),
    ],
)
def test_a_critic_candidate_tried_after_a_failed_one_keeps_its_own_effort(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_stub: StubFactory,
    thinking: tuple[str, ...],
    codex_effort: str,
    claude_effort: str,
) -> None:
    """[Tier C - Integration] The next critic candidate runs at its own configured effort, not at the one the failed candidate resolved."""
    write_settings(
        tmp_path,
        critic_priority=["codex", "claude"],
        providers={
            "codex": {"model": "gpt-6.1-sol", "effort": "xhigh"},
            "claude": {"model": "opus", "effort": "low"},
        },
    )
    repo = with_change(tmp_path, hld=ds.feature_hld(design_model="gemini-4-neon-xhigh"))
    stub = make_stub(position="concerns", objection=OBJECTION)
    stub.outputs["codex"] = "no reply block"

    code = run_critic(repo, monkeypatch, *thinking)

    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert stub.calls == [("codex", "default"), ("claude", "default")]
    assert codex_effort in stub.commands[0]
    claude = stub.commands[1]
    assert claude[claude.index("--effort") + 1] == claude_effort
    assert read_record(repo)["provider"] == "claude"
```

Case behaviour:
- `configured` fails before the change: claude gets `--effort xhigh`.
- `explicit-thinking-level` is a control that pins the explicit flag. It passes before and after the change.

Commands:
- RED: `python3 -m pytest -q tests/test_dtrp_critic_run_integration.py -k keeps_its_own_effort` reports **1 failed, 1 passed**.
- GREEN: the same command reports **2 passed**.
- `python3 -m pytest -q tests/test_dtrp_critic_run_integration.py` passes in full.

## Fix 3: Finding 3 (fences and comments open only where CommonMark opens them)

### Source: `skills/dev-implementation/resources/scripts/design_risks.py`

1. Delete `import check_bdd_traceability as cbt`. Its only use is L79, and `task_contract` still loads that module.
2. After `_NONE_REASON`, add two module regexes:

   ```python
   _FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
   _COMMENT = re.compile(r" {0,3}<!--")
   ```

3. In `prose_flags`:
   - Extend the docstring with a blank line and then: `As in CommonMark, a fence or a comment opens only on a line indented by at most three spaces,` / `and a backtick run followed by another backtick on the same line is an inline code span.` Close it with `"""`.
   - Change `marker = cbt.FENCE.match(line)` to `marker = _FENCE.match(line)`.
   - Change `elif marker:` (the branch that opens a fence) to ``elif marker and not (marker.group(1)[0] == "`" and "`" in marker.group(2)):``.
   - Change `elif line.lstrip().startswith("<!--"):` to `elif _COMMENT.match(line):`.
   - Everything else stays: the closing rule (same character, at least as long, nothing after the marker), the comment-close test `"-->" not in line.lstrip()[4:]` and the fail-closed handling of a block that is never closed.

The rules are now identical to `check_document.spec_sections`. Three consequences:
- A line indented four or more spaces never opens or closes a fence.
- An inline triple-backtick span is prose.
- A tilde fence may still carry backticks in its info string.

A list-nested fence indented four spaces is no longer treated as a fence. Its content is then always indented, though, and no parser in this module matches an indented line:
- `_meta_value` and `_BULLET` match `^- **`;
- `_LCD_HEADING` matches `^### `;
- `_section` and `_without_section` compare the heading exactly or test `startswith("## ")`.

### Neighbouring cases checked

- **Callers of `prose_flags`:**
  - `_prose_lines`, which serves `_meta_value` (`parse_change_kind`, `parse_design_models`) and `_section` (`parse_lcds`, `parse_oracle`, `_lcd_findings`, `_oracle_findings`). Through them it serves R9, `critic_review.design_families` and the LCD titles of `render_gate5_block`.
  - `critic_review._without_section`, which serves `design_fingerprint`. Through it, it serves the Gate 2 precondition in `resume_context.py`, the reuse check of the run, record binding and the `critic-decision` notice.
  - All of them pick up the change with no edit of their own.
- **`check_document.spec_sections`**: already follows CommonMark. No change.
- **Other fence detectors** in files this epic touches all exist on `main`, unchanged by this epic (verified with `git diff -U0 main...HEAD`), so they are out of scope:
  - `check_epic_readiness` L295/L377;
  - `check_task_contract` (`tc.FENCE`);
  - `run_external_review.FENCE` (L831);
  - `lifecycle_runner` L5438/L5565;
  - `resume_context` L1312;
  - `check_document` L54/L80.
- **`check_bdd_traceability.FENCE`** is on `main` and is not edited.
- **`critic_review._JSON_BLOCK` and `_fence_for`** parse a provider reply and render the prompt. They do not classify HLD lines.
- **The HTML comment opener** follows the same at-most-three-spaces rule, which is Arbiter D3.

### Tests

**`tests/test_dtrp_design_risks_unit.py`**: append these two tests.

````python
@pytest.mark.parametrize(
    "line",
    [
        pytest.param("```mermaid``` blocks render in the viewer.", id="inline-span"),
        pytest.param("    ```python", id="indented-fence-marker"),
        pytest.param("    <!-- an example comment", id="indented-comment"),
    ],
)
def test_a_line_that_opens_no_block_in_commonmark_hides_no_declaration(
    design_risks: ModuleType, line: str
) -> None:
    """[Tier A - Unit] An inline triple-backtick span or a marker indented four spaces opens no fence or comment."""
    hld = f"{line}\n\n" + ds.refactor_hld()

    assert design_risks.parse_change_kind(hld) == "refactor"
    assert design_risks.parse_design_models(hld) == ["claude-opus-5-5"]
    assert [lcd.number for lcd in design_risks.parse_lcds(hld)] == [1, 2, 3]
    assert design_risks.parse_oracle(hld) is not None


def test_a_marker_indented_four_spaces_does_not_close_a_fence(
    design_risks: ModuleType,
) -> None:
    """[Tier A - Unit] Inside a fence, a marker indented four spaces is content, so the example after it stays hidden."""
    example = "```markdown\n1. Step\n\n    ```\n- **Change kind**: feature\n```\n\n"

    assert design_risks.parse_change_kind(example + ds.refactor_hld()) == "refactor"
````

**`tests/test_dtrp_critic_record_integration.py`**: append this test.

````python
@pytest.mark.parametrize(
    "line",
    [
        pytest.param("```mermaid``` blocks render in the viewer.", id="inline-span"),
        pytest.param("    ```python", id="indented-fence-marker"),
        pytest.param("    <!-- an example comment", id="indented-comment"),
    ],
)
def test_an_inline_span_or_an_indented_marker_leaves_the_kanban_section_out_of_the_fingerprint(
    tmp_path: Path, line: str
) -> None:
    """[Tier C - Integration] A line that opens no block in CommonMark does not hide the Kanban heading from the fingerprint."""
    cr = critic()
    heading = "## Verification Environment\n\n"
    hld = ds.feature_hld().replace(heading, f"{heading}{line}\n\n", 1)
    repo = ds.make_design_repo(tmp_path, hld=hld)
    before = cr.design_fingerprint(repo, ds.EPIC)

    (repo / HLD_PATH).write_text(
        hld.replace("1. [Task 01]", "9. [Task 09]"), encoding="utf-8"
    )
    after_kanban = cr.design_fingerprint(repo, ds.EPIC)
    (repo / HLD_PATH).write_text(
        hld.replace("Tests run in temporary", "Tests run in scratch"), encoding="utf-8"
    )
    after_prose = cr.design_fingerprint(repo, ds.EPIC)

    assert after_kanban == before
    assert after_prose != before
````

All 7 cases fail before the change:
- the unit cases because the line swallows the HLD, or because the example is read as the declaration;
- the fingerprint cases because a Kanban edit changes the fingerprint.

Commands:
- RED: `python3 -m pytest -q tests/test_dtrp_design_risks_unit.py tests/test_dtrp_critic_record_integration.py -k "opens_no_block or does_not_close_a_fence or indented_marker_leaves"` reports **7 failed**.
- GREEN: the same command reports **7 passed**.
- The round 1 tests `test_an_example_in_a_fence_or_a_comment_is_not_a_declaration`, `test_a_kanban_heading_inside_an_example_leaves_the_prose_after_it_in_the_fingerprint` and `test_an_example_change_kind_line_neither_replaces_nor_supplies_the_declaration` keep passing.

Real-HLD invariance: run this once before and once after Fix 3, redirect each run to a file outside the repository, and `diff` the two files. They must be identical (48 lines):

```bash
python3 -B -c "import sys; sys.path.insert(0,'skills/dev-implementation/resources/scripts'); import design_risks as d, critic_review as c, _epic_docs as e; from pathlib import Path; [print(p.name, d.parse_change_kind(t), d.parse_design_models(t), [l.number for l in d.parse_lcds(t)], d.parse_oracle(t) is not None, sum(d.prose_flags(t.splitlines())), c.design_fingerprint(Path('.'), p.name)[:16]) for p in sorted(Path('.devtool/epic').iterdir()) if p.is_dir() and (h := e.resolve_epic_doc(p, p.name)) and (t := h.read_text(encoding='utf-8', errors='replace'))]"
```

This epic's line must stay `design_time_risk_prompts feature ['claude-fable-5-2'] [1, 2, 3] False 824 75903d41a24c9450`.

## Fix 4: Finding 4 (Gate 5 names only an overrule the gates honour)

### Source: `skills/dev-implementation/resources/scripts/critic_review.py`, `_design_pass_line`

Replace `if isinstance(words, str) and words.strip():` with:

```python
    if (
        record["position"] == "oppose"
        and isinstance(overrule, Mapping)
        and overrule.get("design_sha") == record["design_sha"]
        and isinstance(words, str)
        and words.strip()
    ):
```

The `isinstance(overrule, Mapping)` term is needed for `mypy` narrowing. Everything else stays as it is:
- the suffix text `' — overruled by Role 1.0: "{words}"'`;
- the base line;
- the rule that a design record is always shown.

The comparison is with the record's own `design_sha`, not the current fingerprint, because SE-08 shows a stale record at Gate 5.

### Neighbouring cases checked

The other overrule consumers already apply both conditions, and none changes:
- `resume_context._overrule_covers`: its caller checks `oppose`, and it checks `design_sha == fp`.
- `run_external_review._overrule_words` together with `full_auto_mode.apply_design_critic_outcome`: only `oppose` plus overruled continues.
- `critic_decision`: writes an overrule only on an `oppose`, bound to the record's design.

The displays:
- `critic-report`, the Gate 2 prompt line, the Gate 5 block and the runner's unified report all print through `render_gate5_block` → `_design_pass_line`, so all of them are fixed.
- `_critic_review_line` prints no overrule.
- `audit_epic.py` reads only the code record.

### Tests (`tests/test_dtrp_critic_record_integration.py`, this epic's file)

- **`test_dtrp_st_02_k_…`**: the fixture is changed so that it holds the overrule as `critic-decision` writes it. Its assertions are unchanged.
  - Insert `design_sha = critic().design_fingerprint(repo, ds.EPIC)` just before the design `ds.commit_critic_record(` call.
  - Replace `overrule={"words": "Accepted: Task 9 needs the layer", "design_sha": "x"},` with this ruff-formatted form:

    ```python
            overrule={
                "words": "Accepted: Task 9 needs the layer",
                "design_sha": design_sha,
            },
    ```

  - This fixture change must land in the same commit as the source change; without it, `st_02_k` fails.
- Append this test:

```python
@pytest.mark.parametrize(
    ("position", "for_the_record", "overruled"),
    [
        pytest.param("oppose", True, True, id="oppose-overruled-for-its-design"),
        pytest.param("oppose", False, False, id="overrule-of-another-design"),
        pytest.param("concerns", True, False, id="overrule-beside-concerns"),
    ],
)
def test_the_design_pass_line_names_only_an_overrule_given_for_the_records_design(
    tmp_path: Path, position: str, for_the_record: bool, overruled: bool
) -> None:
    """[Tier C - Integration] The Gate 5 design pass line names an overrule only on an oppose whose overrule was given for the record's design."""
    repo = ds.make_design_repo(tmp_path)
    design_sha = (
        critic().design_fingerprint(repo, ds.EPIC) if for_the_record else "f" * 64
    )
    ds.commit_critic_record(
        repo,
        target="design",
        position=position,
        overrule={"words": "Proceed", "design_sha": design_sha},
    )

    line = next(entry for entry in gate5(repo) if entry.startswith("- Design pass:"))

    assert line.endswith(' — overruled by Role 1.0: "Proceed"') is overruled
```

Case behaviour:
- `overrule-of-another-design` and `overrule-beside-concerns` fail before the change.
- `oppose-overruled-for-its-design` and `st_02_k` are controls that pass before and after.

Commands:
- RED: `python3 -m pytest -q tests/test_dtrp_critic_record_integration.py -k "names_only_an_overrule or st_02_k"` reports **2 failed, 2 passed**.
- GREEN: the same command reports **4 passed**.
- DTRP-ST-06 (`tests/test_dtrp_critic_design_pass_integration.py`) still prints "overruled by Role 1.0" after a real `critic-decision`.

## Verification (scoped, then full)

1. **RED**: write all the tests first, including the `dtrp_support.py`, `write_settings` and `st_02_k` edits. Run `python3 -m pytest -q tests/test_dtrp_design_risks_unit.py tests/test_dtrp_critic_record_integration.py tests/test_dtrp_full_auto_design_pass_integration.py tests/test_dtrp_critic_run_integration.py -k "opens_no_block or does_not_close_a_fence or indented_marker_leaves or names_only_an_overrule or linked_worktree_decides or keeps_its_own_effort or st_02_k"`. It must report **13 failed, 3 passed**.
2. **GREEN**: the same command after the four source changes reports **16 passed**.
3. **Real-HLD invariance**: the command under Fix 3 gives identical output before and after.
4. **Static checks** on the 9 files: `scripts/resume_context.py`, `run_external_review.py`, `design_risks.py`, `critic_review.py`, `tests/dtrp_support.py` and the four test files.
   - `ruff check` is clean.
   - `ruff format --check` passes on all of them except `run_external_review.py`.
   - `mypy --ignore-missing-imports --follow-imports=silent` is clean.
   - The format drift (`ruff format --diff <f> | grep -c '^[-+][^-+]'`) must not grow:

     | File | Drift at HEAD | Touched by this plan |
     |---|---|---|
     | `run_external_review.py` | 27 | yes; must stay 27 |
     | `resume_context.py` | 0 | yes; must stay 0 |
     | `audit_epic.py` | 432 | no |
     | `dev_config.py` | 4 | no |
     | `check_document.py` | 223 | no |
5. **Suites**: `python3 -m pytest -q tests/test_dtrp_*.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_urc_external_review_integration.py tests/test_fam_lifecycle_hooks.py tests/test_fam_end_to_end_acceptance.py tests/test_fam_skill_contracts.py tests/test_tto_external_review.py tests/test_cqra_external_review_proposed.py tests/test_phase1a_review_and_streaming.py tests/test_fpg_english_only_text.py tests/test_tto_docs_and_slimming.py scripts/test_lifecycle_document_contract.py`. All must pass in the worktree.
6. One full `scripts/verify.sh` run (the Pre-Review Gate), then Gate 4.

### Already checked in two `git archive HEAD` copies

- **Steps 1 and 2**: RED gave 13 failed and 3 passed; GREEN gave 16 passed.
- **Step 3**: the output was identical across all 48 HLDs.
- **Step 4**: everything was clean, and the drift counts were unchanged.
- **Step 5**: 688 passed and 3 failed. All 3 failures need a git checkout, and the scratch copy is not one:
  - `test_dtrp_ar_07_b_the_critical_rules_are_identical_to_main` runs `git diff main`. It passes when run in the real worktree.
  - Both `test_fam_ar_02_full_auto_skills_frontmatter_links_and_word_caps` cases run `verify.sh` step 8, which calls `git ls-files`.

## Arbiter rulings (Full Auto Mode)

- **D1 (Finding 1, root order).**
  - Option A: the stamping checkout first, unconditionally.
  - Option B: the worktree first only when `_is_linked_non_slot_worktree`.
  - Option C: refuse unless every root that holds the epic directory accepts.
  - **Selected: A.** The writers use the toplevel of the current directory with no slot test. B would set the reader apart from the writer for a pool slot, and no Gate 2 stamp runs in a slot. C refuses the valid worktree outcome whenever `main` holds an older copy without a record, and it loops a Full Auto run.
- **D2 (Finding 2).**
  - Option A: capture only the requested thinking level.
  - Option B: give each candidate a shallow copy of `args`.
  - Option C: stop the loop from writing to `args`. That changes the round metadata of the three round-based kinds (`record_round`).
  - **Selected: B.** Nothing the loop writes can reach the next candidate or the caller. The shared loop is untouched, and the drift stays 27.
- **D3 (Finding 3).**
  - Option A: fences only.
  - Option B: fences, plus the comment opener at most three spaces in.
  - **Selected: B.** It is the same CommonMark block-start rule. A comment opener indented four spaces swallows the HLD the same way. The change is one regex, and the output on all 48 real HLDs is identical.

## Commits (Orchestrator; standard format, no trailer lines)

1. `[DESIGN_TIME_RISK_PROMPTS] Read the stamping checkout first in the Gate 2 design pass precondition`
   - `- Search the current worktree before the primary checkout in _design_pass_refusal`
   - `- Test linked-worktree stamps for a valid record, a missing entry and an unresolved oppose`
2. `[DESIGN_TIME_RISK_PROMPTS] Give each critic candidate its own copy of the run arguments`
   - `- Stop a failed candidate's resolved effort from reaching the next critic candidate`
   - `- Record stub argv and test configured and explicit efforts after a failover`
3. `[DESIGN_TIME_RISK_PROMPTS] Open fences and comments in HLD parsers only where CommonMark does`
   - `- Ignore inline triple-backtick spans and markers indented four spaces in prose_flags`
   - `- Test the parsers and the design fingerprint on both cases`
4. `[DESIGN_TIME_RISK_PROMPTS] Name a design overrule at Gate 5 only for the oppose it covers`
   - `- Require an oppose and an overrule bound to the record's design in _design_pass_line`
   - `- Bind the st_02_k fixture overrule to its record and test the other two cases`

## Decisions for review_results.md

- #1: `fixed in <sha of commit 1>`
- #2: `fixed in <sha of commit 2>`
- #3: `fixed in <sha of commit 3>`
- #4: `fixed in <sha of commit 4>`
