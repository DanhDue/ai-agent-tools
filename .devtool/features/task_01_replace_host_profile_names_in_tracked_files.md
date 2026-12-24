---
id: "task_01_replace_host_profile_names_in_tracked_files"
status: "backlog"
priority: "medium"
assignee: null
epic: "account_exposure_hardening_followups"
dueDate: null
created: "2026-12-24T17:38:20+07:00"
modified: "2026-12-24T17:38:20+07:00"
completedAt: null
labels: ["privacy", "exposure", "docs"]
order: "b01"
---

# Follow-up 01: Replace Host Profile Names In Tracked Files

Source epic: [account_exposure_hardening](../epic/account_exposure_hardening/account_exposure_hardening.md) (Done, merged as
`d98a1a50`). Decision D5 and Spec Erratum `[SE-05]` moved this work out of the epic.

This is a backlog card, not a task contract. It has no Verification table yet. Line numbers are as of `d98a1a50`. It needs a short design first, because it touches closed epic records.

## Problem

Tracked files of this public repository name the Antigravity profile folders of the host. A profile name is
often the local part of an account address. Rule E3 of `d3nexus check-exposure` only counts these files and
never fails, so new names can still be added.

## Evidence

Counted on 2026-12-24 at `d98a1a50`:

| Count | Files |
|---|---|
| Rule E3, as printed | 589 |
| Files that name a valid profile folder, without the Vietnamese mirrors | 267 (1,491 occurrences) |

The second count by top folder: `.devtool` 174, `tests` 41, `docs` 22, `skills` 14, `scripts` 8, other 8.

Rule E3 counts too much. [`profile_pattern`](../../scripts/check_exposure.py#L134-L144) takes every folder of
`antigravity_homes` with five or more characters. On this host that is 48 folders, and 24 of them are not
profiles. One has the name of a standard macOS folder, so every file with a keychain path counts.

## Proposed Direction

1. Make E3 use the profile rules that exist: `is_valid_profile_dir` and `RESERVED_NON_PROFILES` in
   [`audit_account_block.py`](../../skills/audit-account-block/resources/scripts/audit_account_block.py#L641-L655).
2. Replace the names in shipped files first (`scripts`, `skills`, `templates`), then in `tests`, then in records.
   Two known places:
   - the static list `AVAILABLE_PROFILES` in
     [`tasks_dashboard.html`](../../skills/check-tasks/resources/dashboard/tasks_dashboard.html#L2323-L2348);
   - the fixtures in `tests/test_check_quota_dynamic_provider_tiers.py`.
3. Decide what to do with closed epic records and review ledgers. Rewriting them changes history that other
   records cite. Git history keeps the old names in any case.
4. Once the count is zero for the chosen scope, make E3 a failure for that scope, and add one sentence to the two
   review skills that says terminal output may name pool profiles but committed records may not.

## Related Dead Code

The critic record writer (`_critic_hooks`, `_critic_walk` and `_run_design_critic` in
[`run_external_review.py`](../../skills/dev-implementation/resources/scripts/run_external_review.py#L8356-L8504))
can still write a named profile, but nothing calls it since ADR 0002. Remove it here or in a cleanup of its own.

## Decision Needed From Role 1.0

- Are closed epic records in scope, or only shipped files and tests?
