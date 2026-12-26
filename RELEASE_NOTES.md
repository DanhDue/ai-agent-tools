# Release Notes: d3nexus v1.48.0

- **Release Date:** December 26, 2026
- **Version:** `1.48.0`
- **Git Tag:** `v1.48.0`, `d3nexus--v1.48.0`

---

## Executive Summary

`v1.48.0` publishes five epics that were merged between 2026-12-24 and 2026-12-26, and the fixes made since `1.47.0`. The release closes gaps in security, in what the kit reports, and in when a problem is found.

Five changes need attention when you update:

1. **The old keychain password is public. Change it on each machine.** Earlier releases held the password of the Antigravity profile keychains in tracked files, and it stays in the git history. This release removes it from the files, but only `d3nexus keychain-rotate --apply` makes it worthless. Run it once on each machine that has isolated Antigravity profiles; see [2.3](#23-change-the-keychain-password-once-per-machine).
2. **Stop both dashboards before you update.** Up to `1.47.0`, the tasks dashboard and the quota dashboard answered every web page that was open in the browser, and such a page could make the tasks dashboard open Terminal with a command of its own. A server that was started before the update keeps running the old code; see [2.1](#21-close-the-dashboards-first).
3. **Reviews by Kiro and Claude run in a macOS sandbox.** The reviewer can write only into its own copy of the repository, and the known secret files are removed from the copy first. When the sandbox cannot start, the provider is skipped, and no option turns this off.
4. **A run that did nothing no longer counts as done.** A dispatch without an answer exits `1` as `no_output`; it exited `0` before. A script that took exit `0` for finished work will see failures that were hidden.
5. **The full gate runs before the first reviewer.** A receipt of the `pr` profile no longer admits a review, and the base branch is tested before the first task of an epic.

The full list of changes, with file names, flags and exit codes, is the `1.48.0` entry of `CHANGELOG.md`.

---

## 1. What Changed

| Epic | What it changes for someone who uses the kit |
| :--- | :--- |
| `observation_closure_loop` | When an epic lands, `d3nexus obs-close-epic` closes the observations it resolved and adds a note to those it resolved in part. `d3nexus obs-check` reports a close that was missed and the age of a staged batch. |
| `account_exposure_hardening` | The kit no longer carries the keychain password, a snapshot of the accounts or real account addresses. `d3nexus keychain-rotate` changes the password of every profile keychain. `d3nexus check-exposure` exits `1` for a tracked file with an address or a password; the verification of the kit runs it, and other projects can start it by hand. The quota dashboard keeps its data in the home folder. |
| `dispatch_truthfulness` | A dispatch says what its worker did: an empty answer fails, and a changed file outside `Allowed files` is named. A slot is reported when it ends, a wave does not start on a disk that is too full, work is saved before a slot is wiped, and a worker that lost its supervisor is ended. |
| `gate_parity_round2` | `d3nexus base-gate` finds a broken base branch before an epic starts. The full profile runs before the first reviewer, a review without code changes needs no second full run, and new browser tests must pass three times. |
| `reviewer_isolation` | Kiro and Claude reviews run in a sandbox on a copy without the known secret files. A worktree that somebody uses is never removed, stopping the quota page ends the quota server only, and Stage 4 closes one epic and leaves the ledger rows of the others. |

Changes outside the epics:

- **Local dashboards**: both servers refuse requests of other web pages, and no other page can show a dashboard in a frame, except the running tasks dashboard, which shows the quota dashboard.
- **Merging an epic**: `integrate_branch.py land` and the command guard refuse a merge into `develop`, `main` or `master` that would leave an epic with every task done but not closed.
- **Rust**: sccache is used when `.cargo/config.toml` turns incremental compilation off, and `skills/rust-quality-check/references/rust-build-cache.md` holds the rules and two templates. The default sccache limit is 20G instead of 40G.
- **Keychain dialogs**: a Claude quota check no longer probes the keychains of other profiles, which opened one password dialog per locked keychain after a reboot.
- **Small fixes**: `manage_worker_pool.py` finds an epic whose folder holds hyphens, `check_task_contract.py --tasks` runs without `--hld`, five skills name their bundled files relative to the skill folder, readiness shows every design warning, and `scripts/verify.sh` picks its worker count from the host load.

---

## 2. What to Do After Updating

### 2.1 Close the dashboards first

Close the dashboard pages in the browser, then stop both servers:

```bash
check-tasks --stop
check-quota --stop
```

Close the pages first, because the old `check-quota --stop` can end the browser that shows the quota page. Stop the servers before the next two steps, because an old quota server writes its page into the plugin folder again and keeps using the old keychain password.

### 2.2 Refresh the installed plugin on each machine

- **Claude Code**:

  ```bash
  claude plugin marketplace update danhdue-agent-tools
  claude plugin update d3nexus@danhdue-agent-tools
  ```

- **Antigravity**: the first command removes a change that the old quota dashboard made to its page, so that the update applies without a conflict.

  ```bash
  git -C ~/.gemini/config/plugins/d3nexus restore -- skills/check-quota/resources/dashboard/quota_dashboard.html
  git -C ~/.gemini/config/plugins/d3nexus pull --ff-only
  ```

  A machine with several isolated Antigravity profiles may hold one clone per profile home (`~/antigravity_homes/<profile>/.gemini/config/plugins/d3nexus`). Run both commands with `-C` set to each clone.

- **Codex**:

  ```bash
  codex plugin marketplace upgrade danhdue-agent-tools
  codex plugin add d3nexus@danhdue-agent-tools
  ```

- **Kiro CLI**:

  ```bash
  kiro-cli powers install https://github.com/DanhDue/ai-agent-tools.git
  ```

Reload the IDE window or start a new CLI session afterwards, so the `1.48.0` skills and rules load. The macOS OOM guard has not changed since `1.47.0`, so it needs no new installation.

Then open the dashboards again with `check-tasks --ui` and `check-quota --ui`. Use their addresses, `http://localhost:8766/` for the tasks and `http://localhost:8765/` for the quota. The buttons of a page that is opened as a file no longer work; this includes the quota page that `/check-quota` shows in the chat. A browser panel of an IDE that uses a frame can no longer show the dashboards.

### 2.3 Change the keychain password, once per machine

This applies to a machine with isolated Antigravity profiles. Update every plugin clone first.

1. Create `~/.d3nexus/keychain_pass` with the current keychain password and mode `600`.
2. Change every launcher of your own that holds the password, for example an `ag_run` function in `~/.zshrc`, so that it reads this file. Install a scheduled `refresh-session` job again from the new version.
3. Run `d3nexus keychain-rotate`. Without `--apply` it counts the profile keychains and changes nothing. When `d3nexus` is not on your `PATH`, use `~/.gemini/config/plugins/d3nexus/bin/d3nexus`.
4. Run `d3nexus keychain-rotate --apply` in a terminal yourself; do not leave this to an agent. It asks twice for the new password, changes every profile keychain and then replaces the file.
5. When a keychain fails, the command exits `1` and the file stays as it was. Run it again at once and enter **the same new password**: keychains that are already changed count as `already`. Until that run succeeds, the changed profiles show `AUTH NEEDED`. With a different new password the run cannot complete.
6. When `AGY_KEYCHAIN_PASS` is set in your shell, update or unset it. It takes precedence over the file.
7. Create `~/.d3nexus/host_email` with the address of the host account and mode `600`. The account audit reads it, and without it that check is off.

### 2.4 Check each project against the new behaviour

**`dispatch_truthfulness`**

- **Results of `dispatch`**: read the result of a write worker before you run it again, because `no_output`, `no_summary` and `scope_violation` can leave changed files. A read-only role that gave `no_output` is dispatched once more. `slot_busy` means that no worker started: wait for the other writer, and never remove the lock file.
- **`scope_violation`**: the report names each path and nothing is reverted. When the task was right to change the file, amend its `Allowed files`.
- **`low_disk`**: a wave stops when one slot does not fit above the free-disk floor. Free space, or set `D3NEXUS_DISK_SLOT_GB` to the real need of one slot; `0` turns the estimate off.
- **Saved work**: a forced slot reset stores the work under `refs/d3nexus/saved/`. These refs can hold untracked secrets, so never push them and never use `git push --mirror` in such a repository.

**`gate_parity_round2`**

- **Projects that ran `--profile pr` before a review**: on a clean tree, run `d3nexus quality-check --profile epic --execute --base-ref <base>`, then `d3nexus prove-tests --epic-dir <name> --base <base>`, then `d3nexus quality-check --mark-pre-review-complete --base-ref <base>`.
- **A base that is red today**: the next epic stops at Gate 2 or before Wave 1 with `BASE_GATE: RED`. Repair the base, or name an owner in the HLD with `Base gate owner: <provider>:<capability> -> task_NN`. After a flaky check, run `d3nexus base-gate run --force`.
- **After a review without code changes**: complete the receipt with `d3nexus quality-check --finalize-pre-review --epic-dir <name> --base-ref <base>`; a rebind does not.
- **One scenario ID on two tests**: the done gate of a task now refuses it (`duplicate scenario ID`), also in an epic that is already running. Keep the ID on one test; repeats and parametrised cases of one test count once.
- **New or changed Playwright specs**: the task needs a `GREEN` or `TIER-C` row with `--repeat-each=3` or more. Epics past Gate 2 are not asked for it.

**`reviewer_isolation`**

- **`sandbox unavailable: <cause>`**: the review was started inside another sandbox, the host is not macOS, or `sandbox-exec` does not work. The next provider is asked. Codex and Antigravity are not affected.
- **Builds in a review**: untracked files such as `local.properties`, `google-services.json`, `*.xcconfig` and `.env` are removed from the review copy for every provider, so a reviewer cannot run a build or a test that needs them. Such a failed build is not a finding.
- **`archive-done`**: exits `1` when several epics are finished and the branch does not name one. Run `d3nexus sync-status archive-done --epic-dir <name>`, or pass `--all`.
- **`d3nexus worktree-gc`**: keeps a worktree for 6 hours after its last commit. Pass `--quiet-hours 0` to turn that off for one run.
- **A landing that could not put ledger rows back**: run `d3nexus integrate restore-ledgers --base <base>`.
- **Kiro on `gpt-5.6-sol`**: bind the persona to `kiro-sol` with `/d3nexus:dev-config`. The shipped presets are unchanged.

**`observation_closure_loop`**

- **New specs and HLDs** need the section `## Observations Addressed`, whose body is `None.` or a table. Readiness warns when a current HLD has none, and fails for a malformed row or an unknown id.

**Changes outside the epics**

- **A refused merge**: close the epic with the printed commands. To keep it open on purpose, pass `--allow-open-epic <slug>` to `d3nexus integrate land`, or put `D3NEXUS_ALLOW_OPEN_EPIC=1` in front of a plain `git merge`. Neither works for the other command.
- **Rust workspaces**: `validate_rust_quality.py` warns unless `.cargo/config.toml` sets `[build] incremental = false`; the verdict does not change. The new sccache limit applies after `sccache --stop-server`.

---

## 3. Known Limitations

- **`observation_closure_loop`**
  - Work without an HLD, such as a fix branch or a standalone plan, has no close step. Close its observations with `d3nexus obs-close`.
- **`account_exposure_hardening`**
  - The git history was not rewritten, so the old password and addresses stay readable in it.
  - Names of host profile folders are still in tracked files. `check-exposure` counts them as a warning and does not fail.
  - The exposure check knows four spellings of a password in a file. It does not find other forms.
  - The new password is visible in the process list while the `security` tool runs.
- **`dispatch_truthfulness`**
  - An `agy` worker with write access still runs without the permission checks of `agy`. A changed file outside the list is reported after the run and not prevented, and a write outside the checkout is not seen.
  - The rule that a blank answer is a failure was not yet tried with a live read-only dispatch of Codex and Antigravity.
  - Nothing deletes the saved refs under `refs/d3nexus/saved/`.
- **`gate_parity_round2`**
  - An epic whose review changes code pays for two full gates.
  - The result for the base is kept for seven days, so a check that depends on the date or the host can still fail at the final gate.
  - The rule on repeated browser tests reads the command as text. It does not prove that Playwright ran.
- **`reviewer_isolation`**
  - The sandbox covers reviews by Kiro and Claude and read-only dispatches of Kiro. A read-only dispatch of Claude has only the plan mode of Claude itself. Codex, Antigravity and every agent that writes code run without it.
  - The sandbox needs macOS. On another system, reviews by Kiro and Claude are skipped; use Codex or Antigravity there.
  - A sandboxed reviewer can still read ordinary folders outside the copy, use the internet and read the clipboard, and the provider receives the source code. Claude can still reach the login keychain, because it logs in through it.
  - Secret files are found by name. A secret that a build copied into its output is not found.
  - A reviewer in the sandbox cannot run tests that need a server on the same machine.
  - The usage check does not see open files of other users, or a program that starts between the last question and the removal.
- **Local dashboards**
  - A local program that sends no browser headers is still answered. It runs with the rights of the user already.
- **From `1.47.0`**
  - The limitations listed there stay, except those that this release solved: the hard-coded keychain password and host account details, orphan workers, lost work after a forced reset, the unused `permission_denied_plan_mode`, the lost `parked_until`, the missing design warnings, and the need for `--hld`.

---

## 4. How This Release Was Verified

- **Full kit verification**: `scripts/release.sh` runs `scripts/verify.sh` on the release tree twice, before and after the version bump, and does not commit, tag or push unless both runs pass.
- **Epic gates**: each of the five epics passed its own Gate 4 before it was merged. The rows are in `.devtool/GATE_LEDGER.md`, and the commits they name are in the history of `main`.
- **Code reviews**: the last review round of each epic was made by a model of another family than the author's and passed: Google models for `observation_closure_loop` and `account_exposure_hardening`, an OpenAI model through Kiro for the other three. The design of `dispatch_truthfulness` was reviewed by the author's own model family only.
- **Local dashboards**: an OpenAI model reviewed the fix in four rounds, and the last one had no findings; the repository holds no record of these rounds. The attack was tried in a real Chrome against the old and the new code: the old tasks dashboard issued the Terminal command of a foreign page, and the new one refuses it.
