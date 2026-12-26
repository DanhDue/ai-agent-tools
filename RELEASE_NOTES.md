# Release Notes: d3nexus v1.49.0

- **Release Date:** December 26, 2026
- **Version:** `1.49.0`
- **Git Tag:** `v1.49.0`, `d3nexus--v1.49.0`

---

## Executive Summary

`v1.49.0` is about the quality gate. Gates of several repositories can now run on one machine without starving each other, and a gate reports a failed step when it fails and not when the whole run has ended.

Three changes need attention when you update:

1. **In an agent session, a Cargo command for a whole workspace is refused.** The refusal names the command to run instead, which puts the build into the same queue as the gates. A command limited to a part of the workspace, such as `cargo test -p <crate>`, runs as before.
2. **Up to four heavy steps run at the same time instead of two.** How many really run is decided by the cores they need, so a step can now wait although a slot is free.
3. **`scripts/verify.sh` of this kit waits for its turn.** It no longer starts while the machine is full; after ten minutes it starts anyway, with low priority.

The full list of changes, with file names and flags, is the `1.49.0` entry of `CHANGELOG.md`.

---

## 1. What Changed

### 1.1 A gate tells you what happens while it runs

- Each finished step writes a `GATE_STEP:` line at once, with its result, its time and the path of its log. Before, a step that failed after eight minutes became known when the last step had ended.
- Fast static steps such as `format`, `lint` and `ui_review` run before the first long one in every profile.
- A step that writes no output and uses almost no processor time for five minutes is reported as `GATE_STALL:`. Nothing is ended, and a step that waits for its turn is not reported.
- `--watch` follows a run and returns at the first failed or stalled step, at the end of the run, or when the runner has died.

### 1.2 Heavy steps share the machine

- Each heavy step says how many cores it uses. Another one starts beside it only when both fit the machine and at least 8 GB of memory and 8 GB of disk are free; otherwise it waits.
- The gate measures the steps that pass. A step that needs more cores than expected is counted with the measured number the next time.
- A step that has waited for ten minutes starts as soon as a slot is free, so small steps cannot hold a large one back for ever.
- A Cargo step that starts while no other heavy step runs gets more jobs than the usual six: the number of cores minus two.
- `d3nexus heavy-run -- <command>` puts a command that you type by hand into the same queue.
- A failed step names what ran beside it (`beside=`), a high load (`load=`) and short memory or disk (`short=`). The result stays `FAIL`; the note tells you to run the step again on a quiet machine before you change code.

### 1.3 Reviews can be measured

- The dispatch ledger keeps the verdict of each task review and the number of blockers and observations. `d3nexus tune` shows how many first reviews passed.
- The two document reviewer templates name the model to use, so these reviews no longer run on the model of the session.

---

## 2. What to Do After Updating

### 2.1 Refresh the installed plugin on each machine

- **Claude Code**:

  ```bash
  claude plugin marketplace update danhdue-agent-tools
  claude plugin update d3nexus@danhdue-agent-tools
  ```

- **Antigravity** (a machine with several isolated profiles may hold one clone per profile home; run it for each clone):

  ```bash
  git -C ~/.gemini/config/plugins/d3nexus pull --ff-only
  ```

- **Codex**:

  ```bash
  codex plugin marketplace upgrade danhdue-agent-tools
  codex plugin add d3nexus@danhdue-agent-tools
  ```

- **Kiro CLI**:

  ```bash
  git clone https://github.com/DanhDue/ai-agent-tools.git   # or `git pull` in a clone you have
  kiro-cli powers install "$PWD/ai-agent-tools"
  ```

Reload the IDE window or start a new CLI session afterwards, so the `1.49.0` skills and hooks load. A machine that skipped `1.48.0` also needs the steps of that release, above all the change of the keychain password; they are under "After updating" in the `1.48.0` entry of `CHANGELOG.md`.

### 2.2 Check each project

- **A project that sets `host_heavy_concurrency`** in `.agents/quality/check_quality.json` keeps its number. With a low number it can wait although the machine has room; remove the key to let the cores decide.
- **A static step that reads the output of a heavy step** must be listed in `heavy_capabilities` of its manifest, because static steps now run first.
- **Scripts that call Cargo** outside an agent session are not affected. To put them into the queue, start them with `d3nexus heavy-run --`.

### 2.3 Settings

| Setting | Default | Meaning |
| :--- | :--- | :--- |
| `D3NEXUS_HEAVY_CPU_BUDGET` | number of cores | Cores that heavy steps may use together; `0` leaves only the number of slots as a limit |
| `host_heavy_concurrency` or `D3NEXUS_HEAVY_QUALITY_SLOTS` | `4` | Highest number of heavy steps at the same time; `0` turns the queue off |
| `--stall-after <seconds>` | `300` | Silence after which a step is reported as stalled; `0` turns it off |

---

## 3. Known Limitations

- **Number of Cargo jobs**: the larger number for a Cargo step that runs alone is an estimate. It was not yet measured on a large Rust workspace.
- **No order among waiting steps**: within the ten minutes, small steps can overtake a large one.
- **Measured cores**: a step under about 45 seconds is never measured, and a measurement misses processes that end quickly. Both keep the default number.
- **`scripts/verify.sh` of this kit**: it is counted with six cores when `VERIFY_SH_WORKERS` is not set, and can use more on an idle machine.
- **Memory**: the limit is a fixed 8 GB of free memory, not the need of the step.
- **Not in the queue**: commands you type in your own terminal, containers and database servers.
- **Two epics that finish together**: the one that merges first makes the other rebase and run its gate again.
- **Stalled steps**: a step that loops and uses the processor is not reported as stalled, and a step that waits for the lock of another Cargo build can be reported although it only waits.
- **From `1.48.0`**: the limitations listed there stay.

---

## 4. How This Release Was Verified

- **Full kit verification**: `scripts/release.sh` runs `scripts/verify.sh` on the release tree twice, before and after the version bump, and does not commit, tag or push unless both runs pass.
- **New tests**: 83 tests cover the live lines, the order of the steps, the stall report, the budget, the queue and the command guard.
- **Code review**: a second reader, a model of the same family as the author, looked for deadlocks, changed verdicts and wrong refusals. It confirmed six defects with probes; all six are fixed, each with a test or an extended one. No model of another family reviewed this release.
- **Not verified**: the effect on the run time of a real project was not measured.
