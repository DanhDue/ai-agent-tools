# Release Notes: d3nexus v1.45.0

- **Release Date:** December 14, 2026
- **Version:** `1.45.0`
- **Git Tag:** `v1.45.0`, `d3nexus--v1.45.0`

---

## Executive Summary

`v1.45.0` changes what the epic lifecycle takes on trust. It ships two epics.

- **`verification_integrity`** makes Gate 4 check claims that it used to accept. It proves that each RED test fails without the epic's production change, it locks the tests that existed before the epic, and it ends every audit with one computed line that tells you whether you must read the change yourself.
- **`design_time_risk_prompts`** asks for the weak points of a design before any code exists. An HLD now names its three least-confident decisions, and a reviewer from another model family, the critic, argues against the finished change once.

Two things can stop work that passed under 1.44.2: an HLD that is not yet packaged fails readiness until it has the new design-risk lines, and a task that edits a pre-existing test fails unless that test is marked `(amend)`. Section 6 lists what to do after updating.

---

## 1. Gate 4 proves the RED tests

`d3nexus prove-tests --epic-dir <epic_dir> --base <base_ref>` runs the RED row of every done task twice in a separate proof worktree: once at `HEAD`, and once after the epic's production files are restored to the merge base. A test that passes both times proves nothing about the change.

| Row status | Meaning |
|---|---|
| `PROVEN` | The test passes at `HEAD` and fails without the production change |
| `NOT_PROVEN` | The test passes either way |
| `UNPROVABLE` | The row cannot be proven: it needs a live environment (a non-empty `Needs` cell), or the production change could not be separated from the test, for example a Rust file with tests outside one trailing test module |
| `BLOCKED` | The control run could not run or ran no tests |
| `EXEMPT` | The task declares `RED: n/a` |

The last line of output is the verdict:

```text
NEGATIVE_PROOF: status=PASS mode=enforce proven=11 not_proven=0 unprovable=0 blocked=0 exempt=2 cached=no
```

A `NOT_PROVEN` row fails the proof. `UNPROVABLE` and `EXEMPT` rows do not; they are disclosed and raise the human-read flag of section 3.

In `enforce` mode Gate 4 cannot be certified without a passing proof for the same code tree. `--mark-gate4-complete` and `--rebind-if-code-unchanged` fail with `negative_proof_missing`, `negative_proof_stale` or `negative_proof_status_<status>`. The proof refuses a dirty working tree.

A RED row whose command cannot run (exit code 126 or 127) is now a failure on every stack. It used to count as the expected failure.

---

## 2. Pre-existing tests are locked

A test that exists at the merge base cannot be changed, deleted, renamed or skipped by a task. The same holds for the inline tests of a pre-existing `.rs` file. To change one, Role 2.1 adds its exact path to the task's `Allowed files` with the marker and a reason:

```markdown
- `tests/test_checkout.py` (amend) — the total now includes shipping
```

Implementers and fixers do not add the marker. They stop and report. The task checks report `existing test modified without (amend): <path>`, and the epic audit reports the same for review-fix commits.

---

## 3. One line tells you when to read the change yourself

`audit_epic.py` ends with two lines, and the Gate 5 prompt opens with the first of them:

```text
HUMAN_READ_REQUIRED: yes reasons=protected-paths-changed,critic-concerns
EPIC_AUDIT: result=PASS human_read=yes
```

| Reason code | Raised when |
|---|---|
| `existing-tests-amended` | A pre-existing test was modified, authorised or not |
| `protected-paths-changed` | A protected path outside `.devtool/` changed |
| `unproven-production-change` | A proof row is `UNPROVABLE`, or an `EXEMPT` task changed a production path that is not documentation |
| `out-of-scope-fix` | A commit outside the task commits touched a path that no task's `Allowed files` matches |
| `integrity-report-mode` | The project runs in `report` mode and something would have failed |
| `critic-concerns` | A production path changed and the critic's position is `concerns` or `oppose` |
| `critic-missing` | A production path changed and the critic's code record is missing, invalid or stale |

The flag does not change the audit result. It tells Role 1.0 that a green gate is not enough for this change.

---

## 4. An HLD states its design risks

Readiness rule `R9` checks four things in an HLD:

- `- **Change kind**:` with the value `feature`, `migration` or `refactor`.
- `- **Design model**:` with the model that wrote the design.
- A `## Least-Confident Decisions` section with exactly three entries, `LCD-1` to `LCD-3`. Each names the tasks that carry it, and those tasks have `review_tier: "full"`.
- A `## Behaviour Oracle` section when the change kind is `migration` or `refactor`.

`check_epic_readiness.py` prints these as a `DESIGN_RISKS` block. The Principal Review attacks that block first, and `dev-designer` quotes it in the Gate 2 prompt. The format is in `skills/dev-designer/references/design-risk-sections.md`.

A Stage 1 spec now needs a `## Non-Goals` section and a `## Shipped Announcement` section written in plain prose (`check_document.py --require-spec-sections`).

---

## 5. The critic

After Cross-Model Review converges, one reviewer from a model family other than the designer's argues against the change. Cross-Model Review asks whether the work matches its contract. The critic asks whether the change should have been built this way. It returns one position per code tree: `no-objection`, `concerns` or `oppose`.

- **It is advisory.** It has no findings table, no triage and no fix loop, and it never fails Gate 4. A position of `concerns` or `oppose` raises `critic-concerns`. Role 1.0 decides at Gate 5 whether to accept the change, ask for a fix or plan a follow-up.
- **When it runs.** Only when a production path changed. A path under `.devtool/`, a test path and a documentation file do not count.
- **Who may run it.** A provider whose review model belongs to another family than the HLD's `Design model`. `dev-config review` and `dev-config status` print a `Critic eligible:` line.
- **Which accounts it may spend.** By default the eligible providers in the reverse of the review priority. To name the accounts yourself:

  ```bash
  python3 scripts/dev_config.py review critic-priority codex,agy:<profile> --scope global
  ```

- **The Gate 5 report** prints the critic's position, its strongest objection and the three least-confident decisions.

Under armed Full Auto Mode the critic also reads the design before task files exist. `concerns` and a missing pass are logged and the run continues. `oppose` without an overrule from Role 1.0 stops the run with the new hard-halt code `DESIGN_CRITIC_OPPOSE`. The commands, exit codes and record fields are in `skills/dev-implementation/references/critic-review.md`.

---

## 6. What to do after updating

- **An epic in flight.** Set `"verification_integrity": "report"` in `.agents/quality/check_quality.json` until it lands. The proof and the test lock then disclose and never block, and the flag reads `yes` with `integrity-report-mode` whenever something would have failed. The default is `enforce`.
- **The first Gate 4 after the update.** A receipt certified by 1.44.2 cannot be rebound with `--rebind-if-code-unchanged` until `d3nexus prove-tests` has written a passing receipt, so that Gate 4 takes the full path.
- **An HLD that is not yet packaged.** Add the `Change kind` line, the `Design model` line and the three least-confident decisions before the next readiness run. A packaged HLD stays valid and prints the note `legacy HLD — design-risk sections not required`.
- **A project that ignores nothing under `build/`.** Add `build/` to `.gitignore`. The review dirty check skips `build/quality/`, but git reports a wholly untracked `build/` directory as one entry, and that entry stops a review.
- **Rollback.** Reverting both epics restores 1.44.2 behaviour. The 1.44.2 grammar does not accept `(amend)`, so remove the marker from every task file that uses it first.

---

## 7. Known limits

- **Skill-only changes get no critic.** Files ending in `.md`, `.mdx`, `.rst`, `.txt` or `.adoc` count as documentation. An epic that changes only skill instructions or prompt files prints `CRITIC_REVIEW: not required`, although those files steer agent behaviour. The critic raised this against its own epic; it is planned for the next epic.
- **Built-in `proof_keep_globs` that contain `/` match from the repository root only.** In a repository where the project sits one level down, a manifest or lockfile is reverted with the code unless the project lists it under `proof_keep_globs`. Tracked as a backlog card of `verification_integrity_followups`.
- **The critic's effect is not measured yet.** One code pass has run on a real epic. A record stores no field for what Role 1.0 did with an objection.
- **Two timing-bound tests of this kit fail on a loaded host.** `tests/test_cehm_e2e_cdp.py` and `test_gfhs_ar_02` failed once in this release's Gate 4 while another session ran browser tests, and passed on an idle host. Tracked as observation `#2416`.

---

## Verifications & Quality Gates Passed

- **Gate 4 of `design_time_risk_prompts`** on `34bb796c`, which contains both epics: `NEGATIVE_PROOF: status=PASS mode=enforce proven=11 not_proven=0 unprovable=0 blocked=0 exempt=2`, `EPIC_AUDIT: result=PASS human_read=yes`, BDD traceability `55/55 covered`, `@quality_check` profile `epic` `GATE_VERDICT: PASS`, and `bash scripts/verify.sh --quiet --full` with **227 test suites** in 173.32 s (`PASS — safe to publish`). The first Gate 4 run on the same commit failed in `verify.sh` on the two timing-bound tests named in section 7; nothing was changed between the runs.
- **Cross-Model Review** of `design_time_risk_prompts`: four rounds. Round 1 (codex) and round 3 (agy, Gemini) found nine defects in total, all fixed; round 2 (claude, the designer's family) and round 4 (agy) passed.
- **Critic code pass** (codex, family `openai`): position `concerns`, with the objection described in section 7. It was accepted as a follow-up at Gate 5.
- **Release commit**: `bash scripts/verify.sh` passed after the version bump. One test of the epic that read the `## Unreleased` heading of `CHANGELOG.md` now reads `## 1.45.0`.
