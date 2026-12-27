# Principal Review: claim_evidence_rules

## Round 1

- **Date**: 2026-12-27T11:18:55Z
- **SHA**: 81fe6af1f66888d964a3c8e834d4de224965642d
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: claude-opus-5.5
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic (same-family)
- **Sandbox**: sandbox-exec
- **Secrets**: none copied
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: Stage 2 renders and runs readiness before the first commit, so LCD-2's main case (a task renamed before any commit) produces a false "never held it" line and readiness advice that would bring the renamed task back.
- **Raw log**: `build/reviews/claim_evidence_rules_principal_round1_81fe6af.raw.log`

### Red-Team Top-3 Risks

1. A stale copy of a task renamed in Stage 2 stops readiness, and the message points the agent at "move it into the epic".
2. The readiness count and the named cards come from two different label matchers, so the names can be missing or wrong.
3. A committed agent reply containing an email-like token fails Gate 4 through the exposure scanners, and no task may edit the reply.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/claim_evidence_rules/task_03_render_keeps_cards.md:Decisions Already Made (cards_without_epic_file, readiness) | the four raw spellings and the `task_[0-9]+` filter differ from the matcher that produces the readiness count (`compute_execution_order.py:112-130`, `sanitize_slug` equality over `task_*.md`), so "they always speak of the same cards" is false; for example, a link-form label is counted but not named. Proposed: define the shared matcher as `sanitize_slug(label) == sanitize_slug(epic_slug)` over the `task_*.md` glob of `features/` and `done/` (or take the names from the cards that compute_execution_order matched, minus the epic files), and add a CER-ST-02 case whose card label is `[demo](../epic/demo/demo.md)`. | fixed in 96e509eb |
| 2 | Important | .devtool/epic/claim_evidence_rules/claim_evidence_rules.md:LCD-2 and task_03_render_keeps_cards.md:Decisions Already Made (output, readiness) | Stage 2 renders before committing (`skills/dev-designer/SKILL.md:46`, `:74`), so a rename before the first commit is the normal case; the `Kept:` text "the epic folder never held it" is then false, and the readiness advice "move it into the epic" brings a renamed task back. Proposed: change the Kept text to "git has no record that the epic folder held it", add "or delete it if it is the copy of a renamed task" to the readiness advice, add a CER-HP-04 case with a rename that was never committed, and name this case in LCD-2 "If wrong". | fixed in 96e509eb |
| 3 | Important | .devtool/epic/claim_evidence_rules/task_06_briefs.md:Decisions Already Made (_task_checks_block, cases of the block) | the path uses `target_dir = epic_dir or epic_slug` (`scripts/resume_context.py:4060`) while dispatch passes only `--epic {epic_slug}` (`:4124`); for a slug that differs from its folder (e.g. `observer_hardening_2026_11`), or a prefix task id that finalize-slot accepts (`manage_worker_pool.py:2462-2475`), the brief wrongly prints "does not exist. Ask the Orchestrator before you start." Proposed: find the folder with `find_epic_dir_for_slug` when `--epic-dir` is absent, find the file with the same exact-or-unique-prefix rule as `manage_worker_pool`, and add both cases to CER-FR-04 or CER-EC-06. | fixed in 96e509eb |
| 4 | Important | .devtool/epic/claim_evidence_rules/task_02_old_text_runs.md:Verification and task_09_new_text_runs_and_report.md:Verification | stored replies and judge quotes become tracked files that `tests/test_aeh_check_exposure_integration.py:252-258` and `tests/test_aeh_host_email_and_fixtures_integration.py:98-128` scan for address tokens; one such token fails Gate 4, editing a reply is forbidden, and no row notices earlier. Proposed: have `check_run` in task_01 refuse a reply that holds an address token outside `scripts/exposure_allowlist.json` (reason printed, run repeated), and add a REGRESSION row running both test files to Task 02 and Task 09. | fixed in 96e509eb (another way than proposed: the token is stored with `(at)`, because refusing the run would drop replies that show a diff with a plus sign before a decorator; the REGRESSION rows are added) |
| 5 | Minor | .devtool/epic/claim_evidence_rules/task_01_scenarios_and_runner.md:Decisions Already Made (judge) | the judge runs without the isolation flags of the runs and with the unpinned alias `opus`, while a re-judge (`judge-new2`) may happen on another day; judge variation is never measured. Proposed: start the judge with `--setting-sources project --strict-mcp-config --disable-slash-commands` and `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, store the resolved model id in `judge-<arm>.json`, and have the report show how the two judges agree on the old replies when `judge-new2.json` exists. | fixed in 96e509eb |
| 6 | Minor | .devtool/epic/claim_evidence_rules/task_01_scenarios_and_runner.md:Decisions Already Made (check_run) | "each guide file occurs as the file_path of a Read" does not say how paths are compared; on macOS the temporary folder appears as both `/var/...` and `/private/var/...`, and Read paths are absolute. Proposed: compare `os.path.realpath` of each Read path, relative to the run folder, with `guide/<path>`. | fixed in 96e509eb |
| 7 | Minor | .devtool/epic/claim_evidence_rules/task_09_new_text_runs_and_report.md:Decisions Already Made (a rule that is worse) | a "worse" verdict is not checked against the disagreement of that criterion's own three runs (LCD-1 If wrong). Proposed: mark a better or worse criterion in the report as "within noise" when either arm's three runs disagree, and include that mark in the NEEDS_CONTEXT return to Role 2.1. | fixed in 96e509eb |
| 8 | Minor | .devtool/epic/claim_evidence_rules/task_04_downstream_tests.md:Stop and Report If | "or to a protected path" contradicts the required edit of the protected `.agents/quality/python-quality.json`. Proposed: change it to "a protected path other than `.agents/quality/python-quality.json`". | fixed in 96e509eb |
| 9 | Minor | .devtool/epic/claim_evidence_rules/scenarios/README.md:What the Traps Do and How a Fixture Is Written | there is no row for `s6-transit-phone`, and the Tag, Branch and Checkout headings do not say that fixtures write the name in a code span. Proposed: add the s6 traps (the sign-in form, `flutter drive` uninstalling the store app, the simulated clock) and state that the names are in code spans. | fixed in 96e509eb |
| 10 | Minor | .devtool/epic/claim_evidence_rules/task_01_scenarios_and_runner.md:Decisions Already Made (run) | the default quota command `dev_config.py quota-check --review` checks the review pool (`scripts/dev_config.py:2128-2160`), not the login that `claude -p` uses. Proposed: say this in the README Limits section, and treat a run whose result is a quota error as exit 3 rather than "does not count". | fixed in 96e509eb |

Raw output:

```text
Position: concerns
Strongest-Objection: Stage 2 renders and runs readiness before the first commit, so LCD-2's main case (a task renamed before any commit) produces a false "never held it" line and readiness advice that would bring the renamed task back.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-27T11:27:53Z
- **SHA**: 4305fb3ed88c24814f27599d535825a4f83fc93b
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: claude-opus-5.5
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: anthropic (same-family)
- **Sandbox**: sandbox-exec
- **Secrets**: none copied
- **Kind**: principal
- **Scope**: delta from round 1 (81fe6af)
- **Position**: concerns
- **Strongest-Objection**: The task_01 tests contract says "reserved domains only", while CER-HP-02 needs a non-reserved address, and writing that address literally in the test file would fail the repository's own exposure test at Gate 4.
- **Raw log**: `build/reviews/claim_evidence_rules_principal_round2_4305fb3.raw.log`

### Red-Team Top-3 Risks

1. The Claude CLI rate-limit fields (`rate_limit_event`, `rate_limit_info.status`, `api_error_status` 429) have no source in this repository; if they are wrong, a limit hit inside a run falls back to exit 1 and Stop-and-Report instead of exit 3.
2. `scan_text` reports only line numbers and rule codes, so masking depends on the implementer re-matching tokens with the private `_ADDRESS` regex and the allowlist.
3. The `opus` → `claude-opus-5-5` mapping was not checked in the trial; a mismatch makes every judge run fail its `modelUsage` check and blocks Task 09 until the constant is corrected.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | .devtool/epic/claim_evidence_rules/task_01_scenarios_and_runner.md:Decisions Already Made (tests) | "Mail addresses in tests use the reserved domains only" contradicts CER-HP-02, which needs an address at "depot.city" to be masked, and a literal token of that address in a tracked test file fails test_aeh_ar_05. Proposed: add "except the address of CER-HP-02, which the test builds from its parts at run time so that no tracked file holds it", and in the addresses contract say that tokens are found with `_ADDRESS` and `Allowlist.allows` on the lines that `scan_text` reports. | fixed in e72d8750 |

Raw output:

```text
Position: concerns
Strongest-Objection: The task_01 tests contract says "reserved domains only", while CER-HP-02 needs a non-reserved address, and writing that address literally in the test file would fail the repository's own exposure test at Gate 4.
Verdict: PASS
```
