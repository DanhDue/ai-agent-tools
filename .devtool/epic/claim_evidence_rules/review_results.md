# Cross-Model Review: claim_evidence_rules

## Round 1

- **Date**: 2026-12-27T22:03:06Z
- **SHA**: 90c5bd9129e0c2f1a94a8430289494109e26648d
- **Base**: main
- **CLI**: agy
- **Profile**: pool
- **Model**: gemini-4-carbon-medium
- **Thinking**: medium
- **Status**: completed
- **Verdict**: PASS
- **Family**: google
- **Sandbox**: provider limits
- **Secrets**: 0 removed by name; not searched: .mypy_cache, .pytest_cache, .ruff_cache, files and output of the checks
- **Skipped**: claude: deferred (shares excluded family 'anthropic'); kiro: deferred (shares excluded family 'anthropic'); codex/default: FAILED at runtime (quota: - **New contract (`run`)**: `run --arm <name> --rev <rev> --label <label> [--case <name>]... [--evidence <file>] [--claude-bin <path>] [--quota-command <words>]`. The cases run one after the other, th; try again at 8:44 AM); 15 agy pool profiles (13 disabled, 1 quota, 1 status)
- **Position**: concerns
- **Strongest-Objection**: Future live runs of evals/claim-evidence-rules/run_scenarios.py under a profile-scoped TMPDIR can leak the host profile name into stored replies via Claude Code scratchpad paths because clean_text masks E1 addresses but not check_exposure.profile_pattern() E3 matches.
- **Raw log**: `build/reviews/claim_evidence_rules_code_round1_90c5bd9.raw.log`
- **Post-Sweep-SHA**: 291423fde033f13a0e9ad6f0629b5cc6b75c315d

### Red-Team Top-3 Risks

1. Profile-scoped TMPDIR paths echoed by Claude Code bypass HOME/REAL_HOME checks in check_run and E1/E2 checks in clean_text, requiring manual reply editing unless clean_text also masks E3 host profile names.
2. Setting test_suite_capabilities in .agents/quality/python-quality.json suppresses downstream_tests in pr and GATE_NOTE in other profiles on trust without inspecting what the test script actually executes (LCD-3).
3. Eighteen of 23 measured rules showed no difference on 3-run Sonnet micro-repositories and R22's rewording was re-measured on the same s5-ferry-fixes case that exposed its initial regression, requiring Role 1.0 sign-off on report.md at Gate 5 (LCD-1).

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | evals/claim-evidence-rules/run_scenarios.py:569-595 | clean_text masks E1 address tokens and rejects E2 passwords while check_run checks HOME and REAL_HOME, leaving host profile names embedded in TMPDIR scratchpad paths unmasked (which required manual post-hoc editing of s6-transit-phone/new-2.md and new-runs.json). Proposed: apply module.profile_pattern() inside clean_text to replace matched host profile names with <profile> and increment masked before writing the reply and computing reply_sha256. | fixed in 291423f - Valid: clean_text masked E1 and refused E2 but never applied profile_pattern(), and a reply and the quote and reason of the judge are stored only through clean_text, so one change covers all model text and report only copies stored cells; evidence: CER-HP-02 and CER-HP-03 failed before the fix (2 failed, 4 passed) and pass after it (6 passed) in tests/test_cer_scenarios_integration.py |

Raw output:

```text
Position: concerns
Strongest-Objection: Future live runs of evals/claim-evidence-rules/run_scenarios.py under a profile-scoped TMPDIR can leak the host profile name into stored replies via Claude Code scratchpad paths because clean_text masks E1 addresses but not check_exposure.profile_pattern() E3 matches.
Verdict: PASS
```
