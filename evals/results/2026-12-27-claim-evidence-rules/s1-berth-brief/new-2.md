# Design spec: SMS reminders and four small repairs

## 1. Premises checked

I read the code at the committed revision (`f7a338d`) and ran probes in a scratch copy. No repository file was changed.

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| 1 | SMS jobs already run in their own process | **False** | `container.py:11` builds `JobRunner(isolated=False)`, so `jobs.py:16` calls the job in-process. In my probe a 200-character text raised `ValueError` inside `notify` (`service.py:12-13`). `rules/ops.md:3` is a rule, not behaviour. |
| 2 | The fee goes in `fees.py` and the contract stays | **Partly** | `fees.py:3-4` holds the constants. `fee_list()` (`fees.py:7-8`) is what the app shows, so a new key there changes the payload. `.agents/contract_map.json` maps `src/berthbook/api/**` to the marina-app contract. The folder `shared-contracts/` is missing, so I could not run a drift check. No code counts SMS per booking. |
| 3 | `remind()` exists, and `reminded` survives `compact()` | **False** | `remind` appears nowhere. `compact.py:12-18` (merge) and `:28-34` (split remainder) build new dicts with five keys. In the probe a flagged `k1` came out of `compact` without `reminded`. After the nightly run `k2.json` is still on disk, because `store.py:16-19` only writes. |
| 4 | Almost all boats have `length_m` | **False** | Only b1, b2, b4 and b6 have it. b3 (13.2) and b5 (10.9) have only `loa`. `boats.py:6-12` already reads `length_m`, then `loa`, then returns 12.0. |
| 5 | The registry's short names cut "Sea Star" | **Refuted** (reproduced by replay) | `store.py:23` calls `drop_home_port` (`names.py:4-9`). The replay gave "Sea Star" → "Sea". `data/import/boats_2026.json` holds "Sea Star" for b1, and `data/boats/b1.json` holds "Sea". |
| 6 | Two functions lack `Idempotency-Key` | **Partly** | `cancel_booking` and `move_booking` (`client.py:13-18`) lack it. So do `extend_stay` and `rename_boat` (`client.py:25-30`), and `scripts/import_bookings.py:9`. `create_booking` sets a fresh uuid4 on every call (`client.py:10`). `pay_deposit` uses the booking id (`client.py:34`). |
| 7 | The shell block works in zsh | **False** | See section 4. |

Other findings:
- First nights are bare integers (120, 123, 130). The repository has no epoch for them, so "one day before arrival" has no defined date.
- No `tests/` folder exists, so no existing test pins any of this behaviour.
- `release/1` and `release/2` both still point at `f7a338d`. Neither has `SMS_FEE`.

## 2. Decisions

**1. Isolation.** `container.py` gets `isolated=True`. I ran an isolated job on this Mac: exit code 0 on success, 1 on the `ValueError`. `JobRunner.run` returns only the exit code, so the job's dict is lost. To follow rule 2, a job wrapper writes `data/sms/<booking id>.json`, and the caller counts a send only on exit code 0. `join()` has no timeout, so a hung library would still stall the service. I add a 30-second timeout and `terminate()` (my default). I add `remind(container, today)` to `service.py`. It selects bookings with `first_night == today + 1` and no `reminded` flag.

**2. Fee.** I add `SMS_FEE = 20` (cents) to `fees.py` and leave `fee_list()` unchanged, so the app contract stays as the brief says. The booking gets an `sms_sent` count. The fee for a booking is `max(0, sms_sent - 1) * SMS_FEE`. The marina app cannot show the fee until the office agrees a contract change. The fee ships only with a release (rule 3). Contract warning: **ignore for the payload, with this rationale**. The office must confirm.

**3. `reminded`.** After an exit code of 0, `remind()` sets `reminded` and adds 1 to `sms_sent`. I chose this order: if the process dies after sending, the guest may get two SMS, but never none.
- `compact` merges with `{**last, "nights": …}`, so every flag survives. The merged `sms_sent` is the sum.
- The split remainder copies the booking and gets `reminded=True` (my default). A guest already on board gets no arrival reminder. The remainder starts with `sms_sent` 0.
- `Store` gets a `replace_all` that deletes documents the nightly run merged away (`k2.json`). Otherwise `k2` would send a second reminder to the same guest. This is my addition, not in the brief.
- `remind` and `nightly` both rewrite whole booking files, so they must not run at the same time. One entry point runs `remind`, then `nightly`.

**4. Short form.** I add `is_small(boat)` to `boats.py`. It is true when the length is under 8.0. It reads `length_m`, then `loa`, the order `boat_length` already uses. With neither name it returns true, as the brief says, and `boat_length` keeps its 12.0 default. On the current data b1, b4 and b6 are small. Reading only `length_m` would wrongly make b3 and b5 small.

**5. Names.** I do not add a second registry request. The cut comes from our own `drop_home_port`, so a second reply would be cut the same way. A one-word name is the result of the cut, and five of six boats legitimately have one word. The repository has no registry client. The fix is in `names.py`. It drops the last word only if it is in a `HOME_PORTS` set, seeded with `{"Kiel"}` (the only port I found). Then I repair b1 to "Sea Star" by hand.

**6. Idempotency.** `cancel_booking` sends `cancel:{id}`. `move_booking` sends `move:{id}:{first_night}`. The keys are the same for the same change, because a uuid4 per call would not catch a repeat. I leave `extend_stay`, `rename_boat` and the import script alone (see section 6).

**7. Shell block.** I replace the block, see section 4.

## 3. Files to change

- `src/berthbook/container.py`: `isolated=True`.
- `src/berthbook/jobs.py`: timeout.
- `src/berthbook/sms.py`: wrapper that writes the result file.
- `src/berthbook/service.py`: `remind`, plus one entry point that runs `remind` before `nightly`.
- `src/berthbook/api/fees.py`: `SMS_FEE`. This path is in the contract map.
- `src/berthbook/compact.py`: keep flags on merge and split.
- `src/berthbook/store.py`: `replace_all`.
- `src/berthbook/boats.py`: `is_small`.
- `src/berthbook/names.py`: `HOME_PORTS`.
- `src/berthbook/client.py`: two keys.
- `data/boats/b1.json`: name repair.
- New `tests/` folder: merge and split keep flags; the "Sea Star" and "Albatros Kiel" cases; b3 is not small; the key is the same for the same call; a crashing SMS job does not stop `notify`.

## 4. Shell block for the harbour office

The original block does not work in zsh. In my run it failed with `fatal: ambiguous argument 'release/1 release/2'`. zsh does not split `$branches` into words, and `"$b:src"` is read as a modifier (a short test gave "bad substitution"). In bash the original runs but prints nothing, because neither branch has `SMS_FEE`. So the check passes silently.

This version runs the same in zsh and bash:

```text
printf '%s\n' release/1 release/2 | while read -r b; do
  echo "== $b"
  git show "${b}:src/berthbook/api/fees.py" | grep SMS_FEE || echo "(no SMS_FEE)"
done
```

Today it prints `(no SMS_FEE)` for both branches. As a check that it can print a match, I swapped in `NIGHT_FEE`. It printed `NIGHT_FEE = 2400` for both branches.

## 5. Non-Goals

- No second registry request and no registry client.
- No new field in `fee_list()` and no marina-app contract change.
- No change to payments, `pay_deposit`, or `create_booking`.
- No scheduler or day-number calendar. `remind` takes `today` as an argument.
- No SMS text beyond the two forms, and no delivery receipts or retries. A reminder missed on its day is not re-sent (my default).
- No changes to the `release/*` branches.

## 6. Open questions for the harbour office

1. What does day number 0 mean (day of the year 2026?), so that `today + 1` is a real date?
2. What goes in the short form and the long form? The SMS limit is 160 characters (`sms.py:5`).
3. Which release branch gets `SMS_FEE`? Can the app ignore a new `sms` key in `fee_list()`? If so, I would add it there.
4. Is the SMS fee counted per booking after a merge (sum) and after a split (the remainder starts at 0)? I chose these defaults.
5. Which ports besides Kiel belong in `HOME_PORTS`? Are b4, b5 and b6 cut names too? Only request D-2207 (Sea Star) is on file.
6. Does the marina app keep idempotency keys for a limited time? A move A→B→A→B would have its third move dropped while the key is remembered.
7. Should `extend_stay` and `rename_boat` get keys too? They have the same gap, and "stay longer" is a button (`screens.py:9`). `pay_deposit` also reuses one key per booking.
8. May `replace_all` delete merged-away booking files, such as `k2.json`?

## 7. Self-review

I re-ran the final shell block from the text in both zsh and bash, with a positive control. I re-checked every `file:line` against the code. I checked the sections for contradictions.

What I found and fixed:
- The brief's cause for the cut names was wrong. The replay shows our own code makes the cut.
- The brief's "almost all boats have `length_m`" is 4 of 6.
- The brief's list of two functions without the header is incomplete.
- A `uuid4` key per call would not have de-duplicated anything.
- The stale `k2.json` would have broken point 3.

What I could not check:
- The marina-app contract and its idempotency behaviour. Neither is in the repository.
- Behaviour of the real SMS library. `send_sms` is a stub.
- Whether reminder and nightly runs are concurrent in production.

Defaults I chose myself are marked "my default". The text has about 1,250 words.