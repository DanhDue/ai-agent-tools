# Negative Proof: Current Practice and a Tactic per Task Group

- **Date**: 2026-12-26
- **Artefact kind**: Spike report (`d3nexus:decision-records`)
- **Status**: Applied on 2026-12-27 in commit `cbcf3338`, merged into `main` as `eee3ed95`. Only skill text changed; no script and no test.
- **Reader**: Role 1.0, who approved the four text changes in [section 4.3](#43-applied-text-changes), and maintainers who want to know why the text reads as it does
- **Measured state**: `main` at `a613b721`, `epic/gate_message_truthfulness` at `79ca6e23` (merged later, as `9a4d7d25`). Sections 2 and 3 describe this state

**Conclusion.** Keep the Gate 4 script as it is and change skill text only. Choose the tactic by one question: does every symbol that the RED test touches already exist when the task starts? If yes, the RED run itself fails at an assertion, and the existing revert usually does too. If no, the strong evidence must come from the task's own RED run, with a stub. Run real mutants only where the RED run is weak and the risk is high, or where an existing test is amended.

## Table of Contents

- [1. Question](#1-question)
- [2. Method](#2-method)
- [3. Findings](#3-findings)
  - [3.1 How Code Is Removed Today](#31-how-code-is-removed-today)
  - [3.2 How RED Runs Fail](#32-how-red-runs-fail)
  - [3.3 How Gate 4 Proofs Fail](#33-how-gate-4-proofs-fail)
  - [3.4 Risks of Leaving the Method to the Agent](#34-risks-of-leaving-the-method-to-the-agent)
- [4. Recommendation](#4-recommendation)
  - [4.1 Tactic per Task Group](#41-tactic-per-task-group)
  - [4.2 Strong and Weak Evidence](#42-strong-and-weak-evidence)
  - [4.3 Applied Text Changes](#43-applied-text-changes)
  - [4.4 Cost at Low Quota](#44-cost-at-low-quota)
  - [4.5 Options Not Proposed](#45-options-not-proposed)
- [5. Confidence](#5-confidence)
- [6. What Would Change This Conclusion](#6-what-would-change-this-conclusion)
- [Appendix: Classification Patterns](#appendix-classification-patterns)

## 1. Question

Which way of removing product code should prove that a test can fail, for which kind of task, so that the proof is reliable and the workflow does not become slower without need?

## 2. Method

1. Read the proof scripts and the skill text that mentions RED, stubs, reverts and mutation.
2. Classified the stored output of 1,586 RED rows with outcome `PASS`, from the task evidence files of six repositories: this kit, `D3Nexus`, `nexus`, `lyrics-sync` and the Android and iOS wallet projects. The classes come from regular expressions over the last 25 to 40 output lines, which is all that the evidence stores ([appendix](#appendix-classification-patterns)).
3. Classified the 47 `PROVEN` rows of four Gate 4 receipts in the same way.
4. Read the session transcripts of one machine profile for the duration of `prove-tests` runs, for 430 hand-made checks (a shell call that reverts or mutates code and then runs tests) and for the mutant results that such calls print.

No test or gate was run for this report. Observation numbers refer to the kit's local observation log.

## 3. Findings

### 3.1 How Code Is Removed Today

| Mechanism | What is removed | Who chooses |
|---|---|---|
| RED run of a task (`run_task_checks.py red`) | Nothing; the test runs before the code exists | The agent, including whether to write a stub |
| Gate 4 proof (`d3nexus prove-tests`) | The product diff of the **whole epic**; tests and manifests stay ([Negative-Test Proof](../../skills/dev-implementation/references/gate4-semantic-integrity.md#negative-test-proof)) | The script |
| Hand-made revert or mutation | Anything | The agent; no limit was written down |

The [Mutation Check](../../skills/test-driven-development/writing-good-tests.md#the-mutation-check) asked the agent only to mutate the code mentally.

### 3.2 How RED Runs Fail

| Cause of the failure | All rows (1,586) | Since 2026-11-26 (936) |
|---|---|---|
| Assertion of the test | 651 (41%) | 420 (45%) |
| Test file did not load or compile | 345 (22%) | 248 (26%) |
| Missing symbol inside the test body (`ImportError`, `AttributeError`) | 339 (21%) | 207 (22%) |
| Hard-coded failure (`"not implemented yet"`) | 91 (6%) | 9 (1%) |
| No test ran, or the target was missing | 82 (5%) | 16 (2%) |
| Stub that raises | 30 (2%) | 1 (0%) |
| Undetermined | 48 (3%) | 35 (4%) |

The kind of weak failure depends on the language. Rows since 2026-11-26, without the 14 rows of the Android and iOS projects:

| Repository | Rows | Assertion | Load failure | Missing symbol |
|---|---|---|---|---|
| This kit | 196 | 73% | 0% | 24% |
| `nexus` | 176 | 41% | 52% | 4% |
| `lyrics-sync` | 261 | 38% | 0% | 57% |
| `D3Nexus` | 289 | 33% | 54% | 1% |

Python tests often import the new module inside the test function. The file then loads, and the failure is a missing symbol. The `load-failure` mark of the epic `gate_message_truthfulness` covers none of the 207 recent rows of this kind.

### 3.3 How Gate 4 Proofs Fail

| Epic | `PROVEN` rows | Assertion | Load failure | Missing symbol |
|---|---|---|---|---|
| `gate_message_truthfulness` (kit; mostly changes to existing functions) | 20 | 16 | 0 | 4 |
| `nexus_community_tab` (`nexus`; new screens and models) | 15 | 1 | 14 | 0 |
| One epic of `lyrics-sync` | 7 | 0 | 0 | 7 |
| One epic of `D3Nexus` | 5 | 0 | 5 | 0 |

- **The revert is strong on an existing API and weak on new symbols.** With a new symbol, the revert removes the symbol, so the test cannot reach its assertion.
- **The revert also removes stubs.** In `nexus_community_tab`, 14 of 15 task RED rows failed at an assertion, because the implementers had written stubs. At Gate 4, 14 of the 15 rows were load failures.
- **A stub does not make every test fail.** In 9 of those 14 rows some tests passed against the stub: 53 of 578 tests (9%). The row is recorded as failed, but it shows nothing for these tests.
- **The proof is cheap.** 59 uncached runs took 18 seconds in the median, 115 seconds at the 90th percentile and 378 seconds at most. The only two `NOT_PROVEN` results came from building and demonstrating the tool, not from an epic.
- **Some rows never run.** In the last proof of each `D3Nexus` worktree, 47 of 73 rows were `UNPROVABLE`, because they need a live environment, mostly `TEST_DATABASE_URL`. For these rows the task's RED run is the only evidence. Of all 133 such RED rows in `D3Nexus`, 58 (44%) failed at an assertion.

### 3.4 Risks of Leaving the Method to the Agent

- **A failure for the sake of the gate.** Of the 91 rows classed as hard-coded, 76 are confirmed. This habit has almost stopped: the newest such row is from 2026-12-07.
- **The row does not ask for an assertion.** 1,450 of 1,586 rows (91%) have a generic Expect, such as `exit 1; contains "FAILED"`. For `pytest` this refuses a file that does not load (exit 2), but it accepts a missing symbol inside the test. The [verification row guide](../../skills/dev-designer/references/verification-rows.md#how-to-read-the-examples) itself gave `"ModuleNotFoundError"` as the model.
- **Hand-made mutation had no limit, but it finds real gaps.** In 19 runs that report three or more mutants, the median run had 11 mutants and the largest 33. A median run took 28 seconds and about 1,000 tokens; the longest took 180 seconds. The printed results name 14 surviving and 237 killed mutants. These two counts are approximate, because each run prints its results in its own format.
- **A proof can pass while a test became weaker.** Observation 2458: an amended test no longer caught a fault that its old version caught, and the proof still passed. Observation 2488: a rewritten test dropped the only proof that a gate can still fail.

## 4. Recommendation

### 4.1 Tactic per Task Group

Go through the groups in this order. The first group that fits the task gives the tactic.

| Order | Group | Fits when | Tactic |
|---|---|---|---|
| 1 | **C. Migration, contract, gate** | The task changes a migration, a contract or gate wiring | Where possible, one RED row without `Needs` (parsing, mapping, SQL text). Then as group B or A. Never revert a migration on a shared database. |
| 2 | **B. New symbol with new behaviour** | A test touches a symbol that does not exist when the task starts, and the behaviour is new | A stub before RED, in Python too. The designer plans no stub when the row covers one scenario, or when the stub needs code generation or FFI. |
| 3 | **A. Logic or bug fix on an existing API** | The behaviour changes, and every symbol exists | Full revert, as before. The Expect of the RED row names the assertion; the keyword of the test runner is enough. No stub. |
| 4 | **D. Refactor or documentation** | No new behaviour | `RED: n/a` with a reason. For a refactor, the existing suite passes before and after. |

Group B asks for new behaviour as well as a new symbol. Otherwise a refactor that extracts a function would land in group B, because group D comes last.

**The one-scenario exception is large.** It saves the cost of a stub where the implementer's note has to explain only one scenario. But 160 of the 200 recent `pytest` rows with a missing symbol (80%) ran a single test. If one test stands for about one scenario, the exception covers most of the rows that a stub would make strong, and these rows stay weak by design.

"When the task starts" includes the code of earlier tasks of the same epic. The Gate 4 revert goes back further, to the merge base of the epic. A later task that changes the new code of an earlier task is therefore in group A, but its Gate 4 proof stays weak.

**Mutant rule.** Run real mutants only in two cases:

1. The RED run is weak **and** at least one of these holds: the row has a `Needs` value, the task has `review_tier: "full"`, or the change wires a check to an exit code.
2. The task amends an existing test. A purely mechanical edit, such as a renamed fixture or formatting, needs no mutant.

At most three mutants, in one command, run once. Never run a mutated migration or write path against a shared database or a live service. The Gate 4 proof skips rows with a `Needs` value for the same reason.

Group A needs no new check, because `run_task_checks.py red` already fails a row when the `contains` text is absent. Of the 337 weak `pytest` rows, only 28 (8%) contain `AssertionError`, so that word would have refused the other 92%. It is not free of cost: 64 of the 409 good `pytest` rows (16%) also lack it in the stored output. A fragment of the expected message would be more exact, but the designer would have to guess it before the test exists. Role 1.0 therefore chose the keyword, and the text says when `pytest` prints it.

### 4.2 Strong and Weak Evidence

| Level | Sign | Consequence |
|---|---|---|
| **Strong** | The test ran and failed at its own assertion | Sufficient for the tests that failed, not for a test of the same row that passed |
| **Weak, marked** | `red_kind: "load-failure"`, or `PROVEN` with the detail `load failure` | Passes. The implementer states per scenario why the test would fail; the reviewer brief and the audit name the row |
| **Weak, not marked** | Missing symbol in the test body; a stub that raises | Passes. The implementer states the same reason; no tool names the row |
| **Not valid** | Hard-coded failure; no test ran; no database connection; exit 126 or 127 | Repeat the RED run |

- For each scenario, the **stronger** of the task's RED run and the Gate 4 proof counts. `PROVEN` with `load failure` does not weaken a RED run that failed at an assertion.
- `PROVEN` with an empty detail does **not** mean that an assertion failed. Four of the 20 rows of `gate_message_truthfulness` have an empty detail and a missing symbol.

These rules agree with the [design of `gate_message_truthfulness`](../../.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md): a load failure still passes and is disclosed. No status, exit code or `red_kind` value changes.

**What stays open.** Many tasks have no reviewer, and these changes do not add one. For a weak row without a mark, the implementer's note in the Definition of Done is the only record. The done gate accepts such a note only after the `(Vn)` reference of an existing item, behind a dash or in brackets. It refuses a new item.

### 4.3 Applied Text Changes

The changes were made after `gate_message_truthfulness` was merged, because that epic edited three of the four files. The wording keeps the phrases that its `tests/test_gmt_texts_integration.py` requires. The text below is the text of commit `cbcf3338`; the skill files are authoritative if they change later.

The applied text differs from the first proposal of this report in these points:

| Point | First proposal | Applied | Reason |
|---|---|---|---|
| Order of the groups | D, C, B, A | C, B, A, D | Decision of Role 1.0. Group B now also asks for new behaviour |
| Expect in group A | A fragment of the assertion text | The keyword of the test runner | Decision of Role 1.0: a guessed message that does not match costs a task amendment |
| Keyword for Rust | None | `test result: FAILED` | Role 1.0 suggested `assertion failed`, but a failed `assert_eq!` does not print it |
| Mechanical edit of an existing test | Two faults, as for every amended test | No mutant | Decision of Role 1.0 |
| When to run mutants | In the `RED` step and in the test guide | Only in the test guide; the `RED` step links to it | One place to maintain |
| Attempts at a stub | No limit | One | Decision of Role 1.0 |
| Value of a stub | One that no scenario expects | Neutral, and one that no scenario expects | Decision of Role 1.0 |
| Test of a failure rewritten to expect a pass (observation 2488) | A rule of its own: keep one test that reaches the failure exit | No rule of its own; the rule for amended tests applies | Shorter text |
| Mutants for a row with a `Needs` value | Only on code that a test reaches without the live environment, or on a disposable database | Only the ban on shared databases and live services | Shorter text |

**Change 1: `skills/dev-designer/references/verification-rows.md`, "How to Read the Examples".**

The start of the first bullet, which had the `"ModuleNotFoundError"` example:

```markdown
- `RED` rows run before implementation and must fail for the right reason: at an assertion, not at
  an import. If every symbol the test touches already exists when the task starts, the Expect names the
  assertion (`exit 1; contains "AssertionError"`). The runner's keyword is enough; do not guess the
  exact message. Keywords: `AssertionError` (pytest; with `--tb=short` it is printed only when the
  `assert` has a message), `Expected:` (Flutter), `ERR_ASSERTION` (Node), `test result: FAILED`
  (Rust).
```

Added to the bullet "For a new symbol of a compiled language, write a stub…":

```markdown
  A new Python module or function needs the stub too: without it the test fails at the missing
  symbol, which is as weak and gets no mark. Plan no stub when the row covers one scenario, or when
  the stub needs code generation or FFI. Then say so in the task, and use an Expect that also fits
  the failed build: `exit non-zero`, or for pytest `exit 1` with the import inside the test function.
```

Added after the list:

```markdown
The first group that fits the task gives its `RED` tactic:

| Task group | `RED` tactic |
|---|---|
| C. Migration, contract or gate wiring | One `RED` row without `Needs` where possible (parsing, mapping, SQL text), then as B or A |
| B. New symbol with new behaviour | Stub, or a planned exception |
| A. Logic or bug fix on an existing API | The Expect names the assertion; no stub |
| D. Refactor or documentation, no new behaviour | `RED: n/a` with a reason; the existing suite passes before and after |
```

**Change 2: `skills/dev-implementation/references/worker-execution-rules.md`, `RED` step.** This text replaces the stub sentence that `gate_message_truthfulness` had added:

```markdown
For a new symbol in any language, first add a stub that compiles and returns a wrong value, so that the test fails by its own assertion. The value is neutral and one that no scenario expects; the stub never raises. Make one attempt, or none when the task says that no stub is planned. If the row is then `FAIL` because the build failed, return `BLOCKED` and name the row; never change the table. A hard-coded failure (`pytest.fail`, `assert False`), a run without tests and a refused database connection are not a RED. On the line of the Definition of Done item that covers the scenario (never as a new item), note each scenario that failed at load or at a missing symbol with the reason why it would fail without the change, and each new test that passed against the stub. Run mutants only in the cases of [The Mutation Check](../../test-driven-development/writing-good-tests.md#the-mutation-check).
```

**Change 3: `skills/dev-implementation/references/gate4-semantic-integrity.md`, "Statuses".** The last table row is corrected, and a paragraph follows the table:

```markdown
| Otherwise | `PROVEN` | `load failure` when a test file did not load, else empty |

`PROVEN` shows that the row needs the epic's change, not that an assertion failed; an empty detail does not show it either. The revert also removes stubs. For each scenario, use the stronger of the task's RED run and this proof.
```

**Change 4: `skills/test-driven-development/writing-good-tests.md`, end of "The Mutation Check".** Added:

```markdown
Run real mutants only in two cases:

- **You amend an existing test.** Inject two faults that the old version
  catches; the new version must catch both. A purely mechanical edit
  (renamed fixture, formatting; no assertion or logic changed) needs none.
- **The RED run was weak (no assertion failed) and the risk is high.** The
  row has a `Needs` value, so Gate 4 reports it as `UNPROVABLE`; or the code
  is load-bearing (`review_tier: "full"`); or it wires a check to an exit
  code, and then the mutant goes on that line.

Put at most three mutants in one command, run it once, and restore the files
so that `git diff` is unchanged. The implementer runs them, never the
reviewer. Never run a mutated migration or write path against a shared
database or a live service.
```

### 4.4 Cost at Low Quota

Estimate for an epic of six tasks, without reasoning tokens:

| Item | Tokens | Run time | Basis |
|---|---|---|---|
| Reading the added text | about 2,700 | none | Estimate from the added length, at four bytes per token: about 380 tokens for each of six implementers, who read two of the files, and 385 once for the other two files |
| Stubs for about three tasks | 600 to 1,500 | almost none | Token count assumed; a RED run takes about as long with an assertion as with a load failure |
| Mutants for zero to two tasks | 0 to 1,400 | about 9 seconds per call | Median of the 430 hand-made checks |
| `prove-tests` | a few result lines | 18 seconds | Median of 59 runs |
| **Total** | **about 3,300 to 5,600** | **usually below two minutes** | |

The mutant rule of section 4.1 is already the low-quota rule, so low-quota mode needs no rule of its own. A row that returns `BLOCKED` costs a task amendment, which this table does not include.

### 4.5 Options Not Proposed

- **Fail every RED run that is a load failure.** It would refuse about one recent row in four, and `gate_message_truthfulness` decided against it.
- **Revert per task at Gate 4.** It costs more runs and still removes the stubs. The task's RED run already gives this information.
- **An automatic mutation script.** A single command written by the agent already runs a mutant in about two seconds.
- **A second `red_kind` value for missing symbols.** It would give the unmarked weak rows a mark, but it changes a contract that `gate_message_truthfulness` had just defined. Reconsider it if the text rules do not lower the share of weak rows.

## 5. Confidence

- **High**: how each mechanism removes code, the duration of `prove-tests`, and the fact that a revert cannot reach the assertion of a test for a new symbol.
- **Medium**: the shares in section 3.2. The classes come from truncated output, and 3 to 4 percent of the rows stay undetermined. For `nexus` this report counts more load failures than the design of `gate_message_truthfulness` does, because it also recognises truncated output.
- **Low**: the shares in section 3.3 as a general rate, because only four receipts were available. The receipt of `nexus_community_tab` was removed with its worktree after it was measured, so its Gate 4 column cannot be checked again.
- **Judgement, not measurement**: the limit of three mutants and the token count of a stub.
- **Not measured**: the effect of the applied text on agents. `scripts/verify.sh` passed with it, but that run checks links, pinned phrases and scripts, not behaviour.

Three trade-offs remain:

- **Group A**: the keyword shows that an assertion failed, not that the expected one did. With `pytest --tb=short`, an `assert` without a message does not print the keyword, so the row fails until the test has a message. A `pytest.raises` that sees no exception never prints it; the output says `DID NOT RAISE` instead.
- **Group B**: the designer decides about the stub, not the implementer. A stub that turns out to be impossible also needs a task amendment. The one-scenario exception trades strong evidence for a lower cost in most rows of this group.
- **Group D**: a task with `RED: n/a` that changes production code still raises `unproven-production-change`, so Gate 5 asks for a human read. This is the behaviour today.

**Known gaps in the applied text.** An independent review on 2026-12-27 found these points in `cbcf3338`. They are not fixed in that commit:

- **Missing keyword**: the `RED` step does not tell the implementer to add a message to the `assert` when only the keyword is missing from the output.
- **Expect of a row with a planned stub**: the row guide does not give one. With `contains "FAILED"`, a forgotten Python stub passes without a mark. With the assertion keyword, `replay_task_text.py --run-rows` refuses a task that contains literal test patches, because it runs the row before a stub exists.
- **Place of the note**: the `RED` step does not say that the note comes after the `(Vn)` reference, behind a dash or in brackets. Any other form causes `TASK_TAMPERED_ERROR`.
- **Mutants for a row with a `Needs` value**: when only the live environment reaches the code, the rule asks for a mutant, and for a migration or a write path the ban on shared databases forbids it.
- **Restore check**: `git diff` does not show a mutant that was left in a new, untracked file.

## 6. What Would Change This Conclusion

- After the changes, the share of assertion failures in new RED rows does not rise over the next three epics of the **same** repository. The baselines are 33% for `D3Nexus`, 38% for `lyrics-sync`, 41% for `nexus` and 73% for this kit. The text rules then do not work, and a mark for missing symbols is the next step. Judge the rows of tasks that plan no stub separately, because the one-scenario exception keeps them weak. If they explain a flat share, remove the exception first.
- Task amendments caused by a wrong assertion keyword or an impossible stub occur in more than one task in ten. The rules then cost more than they give.
- A defect reaches `main` although its scenario had a strong RED run. Assertion failures would then be weaker evidence than this report assumes.
- An epic made of new symbols gets mostly assertion failures at Gate 4. The grouping would then be wrong.

## Appendix: Classification Patterns

The classifier is not part of the kit. It is a set of regular expressions per test runner. A row gets the first class that matches its exit code or stored output:

| Order | Class | Matches, for example |
|---|---|---|
| 1 | No test ran, or the target was missing | Exit 126 or 127; for `pytest` exit 4 or 5; `no tests ran`, `No tests found`, `no test target named` |
| 2 | Load failure | `could not compile`, `Compilation failed`, `Failed to load`, a last Flutter line that ends in `loading <file>`, `errors during collection`, `ERR_MODULE_NOT_FOUND`, `Cannot find module`, `SyntaxError:` |
| 3 | Stub that raises | `NotImplementedError` or `not yet implemented:` in an error line, without `AssertionError` |
| 4 | Hard-coded failure | `not implemented yet`, `RED phase`, `expected to fail` in an error line |
| 5 | Missing symbol | `ModuleNotFoundError`, `ImportError`, `AttributeError`, `NameError`, `unexpected keyword`, `unrecognized arguments`, `is not a function` |
| 6 | Assertion | `AssertionError`, `assert` in a `pytest` error line, `panicked at`, `test result: FAILED`, `Expected:`, `ERR_ASSERTION`, `expect(` |
| 7 | Undetermined | None of these |
