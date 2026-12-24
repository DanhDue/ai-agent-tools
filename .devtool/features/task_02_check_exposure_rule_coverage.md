---
id: "task_02_check_exposure_rule_coverage"
status: "backlog"
priority: "low"
assignee: null
epic: "account_exposure_hardening_followups"
dueDate: null
created: "2026-12-24T17:38:20+07:00"
modified: "2026-12-24T17:38:20+07:00"
completedAt: null
labels: ["privacy", "exposure", "checks"]
order: "b02"
---

# Follow-up 02: Widen What Check Exposure Can See

Source epic: [account_exposure_hardening](../epic/account_exposure_hardening/account_exposure_hardening.md) (Done, merged as
`d98a1a50`). The task review of Task 05 left these gaps open, because the design fixed the password rule to four
spellings (`LCD-3`).

This is a backlog card, not a task contract. It has no Verification table yet. Line numbers are as of `d98a1a50`.

## Problem

`d3nexus check-exposure` runs in `verify.sh` before a push. It misses some forms of an address or a password,
and one spelling gives a false finding. No tracked file held any of the missed forms when the epic landed.

## Gaps

| Rule | Gap |
|---|---|
| E1 | An address with an encoded or escaped at sign is not seen. |
| E1 | A UTF-16 text file is skipped as binary. |
| E1, E3 | File paths are not scanned, and a finding prints the path. |
| E2 | Close variants of the four spellings are not seen: no space after `-p`, a line break before `-p`, an annotated constant, a YAML or JSON key, `environ.get` without `os.`. |
| E2 | The first spelling reads across `&&`, `;` and a pipe, so a later `mkdir -p` on the same line is a false finding. |
| All | A tracked symlink is read through its target, while a push publishes only the link text. A missing `git` binary is reported as "not a git repository". |

## Test Gaps

In [`test_aeh_check_exposure_integration.py`](../../tests/test_aeh_check_exposure_integration.py):

- `AEH-ST-05` checks that one finding line is present, not that it is the only one.
- `AEH-EC-05` checks for a leak of the password fragment only, not of every sample.
- `_git` does not set `GIT_CONFIG_GLOBAL` or `GIT_CONFIG_NOSYSTEM`.

## Proposed Direction

Fix the false finding and the symlink case first, since both are small. For E2, compare each new spelling with a
count of false findings over the tracked files before it is added. A check that fails on good text gets switched off.
