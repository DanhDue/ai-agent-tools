# Negative Proof: Current Practice and a Tactic per Task Group

- **Date**: 2026-12-26
- **Artefact kind**: Spike report (`d3nexus:decision-records`)
- **Status**: Applied on 2026-12-27 in commit `cbcf3338`, merged into `main` as `eee3ed95`. A follow-up of the same day closes the gaps that an independent review found. The follow-up also changes the replay of literal patches (`replay_task_text.py`); no other gate changes.
- **Reader**: Role 1.0, who approved the four text changes in [section 4.3](#43-applied-text-changes), and maintainers who want to know why the text reads as it does
- **Measured state**: `main` at `a613b721`, `epic/gate_message_truthfulness` at `79ca6e23` (merged later, as `9a4d7d25`). Sections 2 and 3 describe this state

**Conclusion.** Keep the Gate 4 script as it is and change the skill text. Choose the tactic by one question: does every symbol that the RED test touches already exist when the task starts? If yes, the RED run itself fails at an assertion, and the existing revert usually does too. If no, the strong evidence must come from the task's own RED run, with a stub. Run real mutants only where the RED run is weak and the risk is high, or where an existing test is amended.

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
| 1 | **C. Migration, contract, gate** | The task changes a migration, a contract or gate wiring, and the behaviour changes | Where possible, one RED row without `Needs` (parsing, mapping, SQL text). Then as group B or A. Never revert a migration on a shared database. |
| 2 | **B. New symbol with new behaviour** | A test touches a symbol that does not exist when the task starts, and the behaviour is new | A stub before RED, in Python too. The designer plans no stub only when it needs code generation or FFI. |
| 3 | **A. Logic or bug fix on an existing API** | The behaviour changes, and every symbol exists | Full revert, as before. The Expect of the RED row names the assertion; the keyword of the test runner is enough. No stub. |
| 4 | **D. Refactor or documentation** | No new behaviour | `RED: n/a` with a reason. For a refactor, the existing suite passes before and after. |

Groups C and B ask for new behaviour. Otherwise a refactor of gate wiring would land in group C, and a refactor that extracts a function in group B, because group D comes last.

**A row with one scenario needs the stub too.** The proposal and `cbcf3338` allowed the designer to skip the stub for such a row. But 160 of the 200 recent `pytest` rows with a missing symbol (80%) ran a single test. If one test stands for about one scenario, the exception covered most of the rows that a stub can make strong. Role 1.0 therefore removed it; a Python stub costs only a few lines.

"When the task starts" includes the code of earlier tasks of the same epic. The Gate 4 revert goes back further, to the merge base of the epic. A later task that changes the new code of an earlier task is therefore in group A, but its Gate 4 proof stays weak.

**Mutant rule.** Run real mutants only in two cases:

1. The RED run is weak **and** at least one of these holds: the row has a `Needs` value, the task has `review_tier: "full"`, or the change wires a check to an exit code.
2. The task amends an existing test. A purely mechanical edit, such as a renamed fixture or formatting, needs no mutant.

At most three mutants, in one command, run once. Never run a mutated migration or write path against a shared database or a live service. The Gate 4 proof skips rows with a `Needs` value for the same reason.

Group A needs no new check, because `run_task_checks.py red` already fails a row when the `contains` text is absent. Of the 337 weak `pytest` rows, only 28 (8%) contain `AssertionError`, so that word would have refused the other 92%. It is not free of cost: 64 of the 409 good `pytest` rows (16%) also lack it in the stored output. A fragment of the expected message would be more exact, but the designer would have to guess it before the test exists. Role 1.0 therefore chose the keyword, and the text says when `pytest` prints it.

### 4.2 Strong and Weak Evidence

| Level | Sign | Consequence |
|---|---|---|
| **Strong** | The test ran and failed at its own assertion, or at the exception that the task repairs | Sufficient for the tests that failed, not for a test of the same row that passed |
| **Weak, marked** | `red_kind: "load-failure"`, or `PROVEN` with the detail `load failure` | Passes. The implementer states per scenario why the test would fail; the reviewer brief and the audit name the row |
| **Weak, not marked** | Missing symbol in the test body; a stub that raises | Passes. The implementer states the same reason; no tool names the row |
| **Not valid** | Hard-coded failure; no test ran; no database connection; exit 126 or 127 | Repeat the RED run |

- For each scenario, the **stronger** of the task's RED run and the Gate 4 proof counts. `PROVEN` with `load failure` does not weaken a RED run that failed at an assertion.
- `PROVEN` with an empty detail does **not** mean that an assertion failed. Four of the 20 rows of `gate_message_truthfulness` have an empty detail and a missing symbol.

These rules agree with the [design of `gate_message_truthfulness`](../../.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md): a load failure still passes and is disclosed. No status, exit code or `red_kind` value changes.

**What stays open.** Many tasks have no reviewer, and these changes do not add one. For a weak row without a mark, the implementer's note in the Definition of Done is the only record. The done gate accepts such a note only after the `(Vn)` reference of an existing item, behind a dash or in brackets. It refuses a new item.

### 4.3 Applied Text Changes

The changes were made after `gate_message_truthfulness` was merged, because that epic edited three of the four files. The wording keeps the phrases that its `tests/test_gmt_texts_integration.py` requires. The text below includes the follow-up fixes of 2026-12-27; the skill files are authoritative if they change later.

The applied text differs from the first proposal of this report in these points:

| Point | First proposal | Applied | Reason |
|---|---|---|---|
| Order of the groups | D, C, B, A | C, B, A, D | Decision of Role 1.0. Groups C and B now also ask for new behaviour |
| Stub for a row with one scenario | Not needed | Needed | Decision of Role 1.0 after the review: the exception covered most weak rows |
| Expect of a row with a planned stub | Not stated | The assertion keyword | A forgotten stub fails the row |
| Expect in group A | A fragment of the assertion text | The keyword of the test runner | Decision of Role 1.0: a guessed message that does not match costs a task amendment |
| Bug that raises an exception | Not stated | The Expect names the exception | The test never reaches its assertion before the fix |
| Keyword for Vitest | None | `AssertionError` | Vitest 3 to 5 print it for a failed `assert` and for the usual matchers of `expect`. A snapshot, `toSatisfy`, `toBeOneOf`, `expect.assertions` and `expect.extend` matchers do not print it |
| Keyword for Rust | None | `test result: FAILED` | Role 1.0 suggested `assertion failed`, but a failed `assert_eq!` does not print it |
| Mechanical edit of an existing test | Two faults, as for every amended test | No mutant | Decision of Role 1.0 |
| When to run mutants | In the `RED` step and in the test guide | Only in the test guide; the `RED` step links to it | One place to maintain |
| Attempts at a stub | No limit | One | Decision of Role 1.0 |
| Value of a stub | One that no scenario expects | Neutral, and one that no scenario expects | Decision of Role 1.0 |
| Test of a failure rewritten to expect a pass (observation 2488) | A rule of its own: keep one test that reaches the failure exit | No rule of its own; the rule for amended tests applies | Shorter text |
| Mutants for a row with a `Needs` value | Only on code that a test reaches without the live environment, or on a disposable database | None when only a shared database or a live service reaches a migration or a write path; the note says so | Shorter text, with the same way out |
| Restoring files after a mutant | `git diff` is unchanged | Compare with copies | `git diff` does not show a new, untracked file |

**Change 1: `skills/dev-designer/references/verification-rows.md`, "How to Read the Examples".**

The start of the first bullet, which had the `"ModuleNotFoundError"` example:

```markdown
- `RED` rows run before implementation and must fail for the right reason: at an assertion, not at
  an import. If every symbol the test touches already exists when the task starts, or a stub is
  planned, the Expect names the assertion (`exit 1; contains "AssertionError"`). The runner's keyword
  is enough; do not guess the exact message. Keywords: `AssertionError` (pytest; with `--tb=short` an
  `assert` prints it only when it has a message, and a `pytest.raises` that sees no exception prints
  `DID NOT RAISE` instead), `AssertionError` (Vitest; a snapshot prints `mismatched` instead, and
  `toSatisfy`, `toBeOneOf`, `expect.assertions` and `expect.extend` matchers print only their own
  message), `Expected:` (Flutter), `ERR_ASSERTION` (Node), `test result: FAILED` (Rust). For another
  runner, keep the Expect of the platform's example row. When the current code
  raises instead, the Expect names that exception.
```

Added to the bullet "For a new symbol of a compiled language, write a stub…":

```markdown
  A new Python module or function needs the stub too: without it the test fails at the missing
  symbol, which is as weak and gets no mark. Plan no stub only when it needs code generation or FFI.
  Then say in the task that no stub is planned and, for pytest, that the import goes inside the test
  function, and use an Expect that also fits the failed build: `exit non-zero`, or `exit 1` for
  pytest. Keep the assertion in the Expect of a task with literal patches too: `--replay` runs its
  `RED` row before the stub exists. It accepts a missing symbol in pytest, Node and Vitest and a
  failed load or build in Cargo, Dart, Flutter, Swift and Gradle, and prints an `R8 NOTE`. The same
  note names a `RED` row that it does not run, because no literal patch changes a test file, for
  example when the test is a Rust unit test in the source file. Replay knows only literal patches,
  so a task that patches a fixture patches its test too. When the product itself is a file in a
  test folder, such as a test helper, write `RED: n/a`: Gate 4 keeps that file and cannot prove the
  test.
```

Added after the list:

```markdown
The first group that fits the task gives its `RED` tactic:

| Task group | `RED` tactic |
|---|---|
| C. Migration, contract or gate wiring, with a change of behaviour | One `RED` row without `Needs` where possible (parsing, mapping, SQL text), then as B or A |
| B. New symbol with new behaviour | Stub, or a planned exception |
| A. Logic or bug fix on an existing API | The Expect names the assertion; no stub |
| D. Refactor or documentation, no new behaviour | `RED: n/a` with a reason; the existing suite passes before and after |
```

The `RED` example rows for Python, Flutter and Vitest, and the row in `task-template-examples.md`, now expect the assertion keyword instead of `"FAILED"` and `"Some tests failed"`.

**Change 2: `skills/dev-implementation/references/worker-execution-rules.md`, `RED` step.** This text replaces the stub sentence that `gate_message_truthfulness` had added:

```markdown
For a new symbol in any language, first add a stub that compiles and returns a wrong value, so that the test fails by its own assertion. The value is neutral and one that no scenario expects; the stub never raises. Make one attempt at the stub, or none when the task says that no stub is planned. If the row is `FAIL` only because the output lacks the assertion keyword, although the test failed at its own `assert`, give that `assert` a message and run the row again. If the row is still `FAIL` because the build failed or the keyword is missing, return `BLOCKED` and name the row; never change the table. A hard-coded failure (`pytest.fail`, `assert False`), a run without tests and a refused database connection are not a RED. After the `(Vn)` reference of the Definition of Done item that covers the scenario, behind a dash as in step 6 (never as a new item), note each scenario that failed at load or at a missing symbol with the reason why it would fail without the change, and each new test that passed against the stub. Run mutants only in the cases of [The Mutation Check](../../test-driven-development/writing-good-tests.md#the-mutation-check).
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
  caught in the old code and that are still faults after your change; the
  new version must catch both. A purely mechanical edit (renamed fixture,
  formatting; no assertion or logic changed) needs none.
- **The RED run was weak (it stopped at a load error or a missing symbol) and
  the risk is high.** The row has a `Needs` value, so Gate 4 reports it as
  `UNPROVABLE`; or the code is load-bearing (`review_tier: "full"`); or it
  wires a check to an exit code, and then the mutant goes on that line.

Put at most three mutants in one command and run it once. Copy the files
first, restore them from the copies and compare: `git diff` does not show a
change in a new, untracked file. The implementer runs the mutants, never the
reviewer. Never run a mutated migration or write path against a shared
database or a live service; if no other test reaches that code, run no
mutant and say so in your result note.
```

### 4.4 Cost at Low Quota

Estimate for an epic of six tasks, without reasoning tokens:

| Item | Tokens | Run time | Basis |
|---|---|---|---|
| Reading the added text | about 3,600 | none | Estimate from the added length, at four bytes per token: about 500 tokens for each of six implementers, who read two of the files, and 545 once for the other two files |
| Stubs for about three tasks | 600 to 1,500 | almost none | Token count assumed; a RED run takes about as long with an assertion as with a load failure |
| Mutants for zero to two tasks | 0 to 1,400 | about 9 seconds per call | Median of the 430 hand-made checks |
| `prove-tests` | a few result lines | 18 seconds | Median of 59 runs |
| **Total** | **about 4,200 to 6,500** | **usually below two minutes** | |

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
- **Group B**: the designer decides about the stub, not the implementer. A stub that turns out to be impossible also needs a task amendment.
- **Group D**: a task with `RED: n/a` that changes production code still raises `unproven-production-change`, so Gate 5 asks for a human read. This is the behaviour today.

**Review of the applied text.** An independent review on 2026-12-27 found five gaps in `cbcf3338`: the missing keyword, the Expect of a row with a planned stub, the place of the note, mutants for a row with a `Needs` value, and the restore check. The follow-up closes them, and the text in section 4.3 includes the fixes.

**Replay of literal patches.** One gap needed a script change. The `RED` run of a task happens after the stub is written, but `--replay` runs the same row before any stub exists. Replay therefore refused an Expect that names the assertion, and the designer had to use a weak one, which a forgotten stub also satisfies. This concerns 38 of about 1,990 readable tasks (2%). Replay now accepts a `RED` row that fails at a missing symbol, and it reports an `R8 NOTE`. It still refuses a row that passes, a crash of code that exists and a command that cannot run. The `GREEN` row still shows that the patch repairs the failure. Replay reads the missing symbol from the errors of `pytest`, Node and Vitest; for the other runners it uses the load-failure rules.

**Node and Vitest.** Both report `TypeError: x is not a function` for a missing name and for a crash of existing code. Replay accepts a `TypeError` or a `ReferenceError` only when the test itself uses the name: the first frame outside the runtime and the dependencies is in the failed test file or in a helper in a test folder. This includes a property of a missing constant, a missing name at the top of the test file, a spy on a missing method and a missing name in a partly mocked module. An error about `null` is refused, because a missing name is `undefined`. Vitest now also gets the `load-failure` mark. The rules were checked on 820 real reports of Vitest 3.2.7, 4.1.12 and 5.1.2 and of Node 20.20.2, 22.24.0 and 25.6.0 in both report forms; an independent review added 1,074 reports of failures. No repository in this study uses Vitest. The rules for Node had missed most real commands: 171 of 196 readable `RED` rows with `node --test` put a flag such as `--experimental-strip-types` before `--test`. They are now recognised, also by the `load-failure` mark. These limits stay:

- Replay accepts some other failures of the test with the note, because the report looks the same. Examples are a property of the `undefined` that an existing function returns, a forgotten import, and a crash in `packages/<name>/dist/`, whose frames Vitest hides. A fault that stays fails at `GREEN`, and the `RED` run of the task checks the Expect.
- Replay refuses a missing name when the report does not show the place in the test: a missing React component, in Vitest a name in a server or timer callback, and in Node the `dot` reporter and an error at the top of a file that runs with `--test-isolation=none`.
- Replay refuses a missing data file (`ENOENT`), unless the Expect names that error.

**Which files replay takes for tests.** Replay runs a `RED` row only when a literal patch changes a test file, and it had a narrower rule for test files than the other gates. A test beside its source (`src/x.test.ts`), in Flutter (`test/`), Kotlin (`src/test/`) or Swift (`Tests/`) counted as product code. Replay then dropped the `RED` row without a message, and a test that passes before the change was accepted. Replay now uses the common rule of the kit with the test globs of the repository, and an `R8 NOTE` names each row that it does not run. A new package or test target runs only after its manifest names it, so replay runs a refused row again with the patched manifests, unless its tests ran and passed. A task whose product is itself a file in a test folder is refused, as Gate 4 reports it as `NOT_PROVEN`; it needs `RED: n/a`. Real runs with Node, Vitest, Dart, Swift and Gradle confirm it. None of the 45 real tasks with literal patches was affected, because their test patches are all in `tests/` folders or named `test_*`. All 470 paths that change class belong to tasks without patches.

## 6. What Would Change This Conclusion

- After the changes, the share of assertion failures in new RED rows does not rise over the next three epics of the **same** repository. The baselines are 33% for `D3Nexus`, 38% for `lyrics-sync`, 41% for `nexus` and 73% for this kit. The text rules then do not work, and a mark for missing symbols is the next step. Judge the rows of tasks that plan no stub separately: their Expect accepts a weak failure.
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
