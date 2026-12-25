# Principal Review: reviewer_isolation

## Round 1

- **Date**: 2026-12-25T15:07:10Z
- **SHA**: 8ffc5b1928f016142540f5fc6201428b5db5023a
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: gpt-5.6-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: The sandbox silently reopens the entire AWS SSO cache for Kiro, contradicting the approved secret-boundary contract and exposing unrelated cloud credentials to a network-enabled reviewer.
- **Raw log**: `build/reviews/reviewer_isolation_principal_round1_8ffc5b1.raw.log`

### Red-Team Top-3 Risks

1. Kiro can read and modify unrelated credentials under `~/.aws/sso/cache` without that exposure appearing in the review record.
2. Worktree deletion and quota-server signalling retain check-then-act races that can affect a newly started user or a reused PID.
3. The mandatory full verification after Task 01 must fail because its new tracked suite remains unregistered until Task 11.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/reviewer_isolation/task_07_sandbox.md:Decisions Already Made, lines 148-157 and sandbox rules, lines 178-217 and 230-242 | The later Kiro rules reopen read/write access to all of `~/.aws/sso/cache`, although the approved spec at `.devtool/epic/reviewer_isolation/2026-12-25-reviewer-isolation-design.md:200-210` closes cloud logins and its accepted-risk table names only `KIRO_API_KEY` for Kiro. `RVI-HP-08` does not probe the reopened path, and `record()` reports only `sandbox-exec`, so unrelated AWS SSO tokens could be read and sent over the open network without disclosure. Proposed: deny the shared cache and provide isolated Kiro login material, or explicitly amend the Tier-1 accepted risk, restrict access to identified Kiro entries, include the exception in `Sandbox`, and add a test proving unrelated AWS SSO entries remain unreadable. | fixed in 574d7d28 - the rules no longer open `~/.aws/sso/cache` for Kiro, and `RVI-HP-08` probes a file in it. Kiro logs in without that folder: it does not exist on this host, and Round 1 ran. |
| 2 | Important | .devtool/epic/reviewer_isolation/reviewer_isolation.md:Rollout Strategy and Mitigation, line 317 | The required full `scripts/verify.sh` run after Task 01 cannot pass: Task 01 adds tracked `tests/test_rvi_host_guard_integration.py`, Task 11 does not register it until lines 98-100, and active `tests/test_g4t_verify_flags.py:206-219` requires every tracked `tests/test_*.py` file to appear exactly once in `scripts/verify.sh`, where that enforcing suite is already registered at line 699. Proposed: remove the post-Task-01 full run and rely on Task 01’s targeted guard tests until the full Gate 4 run after Task 11, or redesign registration ownership so every new suite is registered before any workspace-wide run. | fixed in 574d7d28 - Task 01 registers its own suite and runs `tests/test_g4t_verify_flags.py`; Task 11 registers the other ten. Tried in a clone: 2 failed before the entry, 15 passed after it. |
| 3 | Important | .devtool/epic/reviewer_isolation/task_02_worktree_in_use.md:Decisions Already Made, line 147 | The final `in_use()` check and `git worktree remove` are separate operations, as the current removal site at `skills/dev-implementation/resources/scripts/manage_worker_pool.py:3804-3814` demonstrates; the same pattern is specified for the dashboard and landing in Tasks 04 and 05. `RVI-ST-02` starts the user before final reclassification, so it does not exercise a process starting after the final check. Proposed: define one shared protected-removal protocol for every caller, enumerate the remaining suspension and lock-release points, add an injected barrier test at the final check/removal boundary, and either add an ownership/quarantine mechanism or narrow Goal 4 and LCD-2 to an explicit best-effort guarantee with the residual race documented. | fixed in 574d7d28 - one order for all four removals in the module contracts; `RVI-ST-02` and `RVI-AR-02` hold that the question is the last command before the removal; the gap that stays is named in Goal 4, `LCD-2`, `SE-18` and observation 2518. No quarantine: moving the folder would pull it from under a program that the question missed. |
| 4 | Important | .devtool/epic/reviewer_isolation/task_03_quota_server.md:Decisions Already Made, lines 113-117 | `_server_listeners` identifies only a numeric PID, and `stop_server` sends SIGTERM after that check without pinning the process start time; a server that exits and has its PID reused can therefore cause SIGTERM to reach an unrelated process. The takeover scenario checks the port before SIGKILL but does not cover PID reuse before SIGTERM. Proposed: carry a process identity containing PID and start time from discovery, require the same identity and listening socket immediately before every signal, refuse when identity cannot be established, and add an injected PID-reuse case covering both SIGTERM and SIGKILL. | fixed in 574d7d28 - `_still_serves` runs right before SIGTERM as well as before SIGKILL, with a third case in `RVI-ST-04`. No start time: the check asks again for the port and for `agy_quota` in the command line, so a reused number of another program does not pass. |
| 5 | Important | .devtool/epic/reviewer_isolation/task_02_worktree_in_use.md:Decisions Already Made, line 148 | The contract first exempts `stale_only` candidates from entering `checkout_guard` and then says the same protection “also holds” for `stale_only`; active source at `manage_worker_pool.py:3750-3753` instead skips every existing worktree in that mode. Proposed: replace the contradictory wording with an explicit contract that `stale_only` never removes an existing worktree and therefore never reaches the removal guard, and add that behavior to the regression scenario. | fixed in 574d7d28 - the contract now says that `stale_only` keeps every existing slot and never reaches the guard. `tests/test_rsdh_orchestration.py` holds this and is in row V4 of the task. |

Raw output:

```text
Position: concerns
Strongest-Objection: The sandbox silently reopens the entire AWS SSO cache for Kiro, contradicting the approved secret-boundary contract and exposing unrelated cloud credentials to a network-enabled reviewer.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-25T15:13:57Z
- **SHA**: 9f776fd72bc946226f4db8dd8c3494b757d2bee4
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: gpt-5.6-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Kind**: principal
- **Scope**: delta from round 1 (8ffc5b1)
- **Position**: concerns
- **Strongest-Objection**: The quota shutdown contract still cannot distinguish the selected server from a same-named replacement after PID reuse.
- **Raw log**: `build/reviews/reviewer_isolation_principal_round2_9f776fd.raw.log`

### Red-Team Top-3 Risks

1. A replacement `agy_quota` listener can receive SIGTERM or SIGKILL intended for the original server.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/reviewer_isolation/task_03_quota_server.md:Decisions Already Made, lines 113-117 | The Round 1 PID-reuse fix is incomplete: `_still_serves` identifies only the PID, listening range, and an `agy_quota` command line, so a reused PID belonging to a replacement `agy_quota` listener still passes; `RVI-ST-04` cannot detect this because its replacement deliberately has another name. The repository already exposes process start identity at `scripts/_worker_records.py:44-55`. Proposed: capture the selected listener’s start time, require PID, start time, listening socket, and command to match immediately before each signal, and extend `RVI-ST-04` with an injected PID-reuse case where a same-named replacement has a different start time and receives no signal. | fixed in da89727f - the start time from `ps` is now part of the identity before both signals, and `RVI-ST-04` has a newer quota server with the reused number before SIGTERM and before SIGKILL. Tried on the prototype: it got no signal. |

Raw output:

```text
Position: concerns
Strongest-Objection: The quota shutdown contract still cannot distinguish the selected server from a same-named replacement after PID reuse.
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-25T15:39:29Z
- **SHA**: 9d319eb53c76eccf7f56c69b628f0e196f2591e8
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: gpt-5.6-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: openai
- **Kind**: principal
- **Scope**: convergence from round 2 (9f776fd)
- **Position**: approve
- **Strongest-Objection**: none
- **Raw log**: `build/reviews/reviewer_isolation_principal_round3_9d319eb.raw.log`

### Red-Team Top-3 Risks

1. none

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Position: approve
Strongest-Objection: none
Verdict: PASS
```
