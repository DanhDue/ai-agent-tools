# Design spec: SMS reminders and four repairs

## 1. Premises checked

| # | Claim | Verdict and evidence |
|---|---|---|
| 1 | Every SMS job already runs in its own process | **False.** `container.py:11` builds `JobRunner(isolated=False)`, and `jobs.py:16` then calls the job in-process. I ran it: a crashing job raised straight through `notify` (`service.py:12-13`). `rules/ops.md` rule 1 requires isolation, so the running code breaks the rule. |
| 2 | The fee goes in `api/fees.py`; the contract does not change | **Partly true.** The fees are in cents (`fees.py:3-4`), so 0.20 EUR is `20`. `fee_list()` (`fees.py:7-8`) is the dict the marina app shows. A new key there changes the app's data. `.agents/contract_map.json` maps `src/berthbook/api/**` to the marina-app contract, so this is a contract warning. `shared-contracts/` is not in this folder, so I could not run the contract check. `rules/ops.md` rule 3 says fees change only with a release. |
| 3 | `remind()` sets `reminded` so `compact()` does not cause a second SMS | **`remind()` does not exist, and `compact()` loses the flag.** With `reminded=True` on all three bookings, `compact()` returned k1 merged with k2 and no flag (`compact.py:12-18` rebuilds the dict from five keys). The split-off part `k3-b` also has no flag (`compact.py:28-34`), while k3 keeps it. The flag therefore does not survive `compact()` as written. |
| 4 | Almost all boats have `length_m`; a missing one counts as small | **Wrong on both counts.** `data/boats/b3.json` and `b5.json` have only `loa`, so 2 of 6 boats lack `length_m`. `boats.py:6-12` reads `length_m`, then `loa`, then defaults to 12.0 m (a full guest berth). Nothing calls it yet. |
| 5 | Short registry names cause the cut names; ask again when a name has one word | **Refuted.** The cause is `reproduced by replay`. `Store.add_boat` (`store.py:23`) calls `drop_home_port` (`names.py:4-9`), which cuts a final capitalised word. Replaying `data/import/boats_2026.json` gave "Sea Star" → "Sea" and "Albatros Kiel" → "Albatros". The input already holds the full name. A second registry call would return the same name and the same cut. A one-word test also matches valid names such as "Paula" and "Möwe". I could not confirm that this file equals registry reply D-2207; `data/registry_requests/sea_star.json` says that reply was not kept. |
| 6 | Only `cancel_booking` and `move_booking` lack the header | **Incomplete.** `extend_stay` and `rename_boat` (`client.py:25-30`, via `_change` with no headers) and `scripts/import_bookings.py:9` also post without it. `create_booking` (`client.py:10`) uses a new `uuid4` on every call. A guest's change that the app sends twice is two calls, so it gets two different keys and nothing is deduplicated. |
| 7 | The shell block works in zsh | **False.** In zsh, `for b in $branches` does not split the string. I ran it and got `fatal: ambiguous argument 'release/1 release/2'`. In bash it works, but prints nothing. `release/1` and `release/2` hold the same `fees.py` as `main`, and none of them has `SMS_FEE`. An empty output therefore cannot tell "no fee" from "broken". I did not run the `"$b:src"` colon form in zsh, so the block below uses `${b}`. |

## 2. Decisions

**1. Isolation.** Set `JobRunner(isolated=True)` in `container.py`, as rule 1 requires. `JobRunner.run` then returns the exit code, not the SMS result (`jobs.py:15`). Rule 2 says a job writes its result into `data/`. A new module-level job `send_reminder_job(phone, text, result_path)` in `sms.py` calls `send_sms` and writes `data/sms/<booking id>.json`. A non-zero exit code means "not sent". Spawn-style start requires a module-level function, and `send_sms` already is one.

**2. Fee.** Add `SMS_FEE = 20` (cents) to `fees.py` and leave `fee_list()` unchanged, so the app contract does not change. A new `sms_sent` counter on the booking holds the count. The fee due is `max(0, sms_sent - 1) * SMS_FEE`. How it is billed is open (Section 6). The constant ships with the next release (rule 3).

**3. `remind()`.** Create `reminders.py` with `remind(container, today)`. For each booking with `first_night == today + 1` and no `reminded` flag, it sends through `container.jobs`. After exit code 0 it sets `reminded=True`, increments `sms_sent` and saves. The flag is set after the send. A crash between the two steps can cause one duplicate SMS, and I prefer that to a lost reminder. In `nightly`, `remind` runs before `compact`. `compact()` must carry the flag. A merged booking takes the flag of the first part, because its arrival is the first part's arrival. A split-off `rest` copies the flag of its parent, because it continues a stay that has begun. `sms_sent` is summed on merge and copied to `rest`. The flag is not stored per part, so the answer in Section 6 on guests with a gap or a split must not change this rule.

**4. Short form.** Use `boat_length()`, which reads `length_m`, then `loa`. This keeps Nordlicht (13.2 m) and Kormoran (10.9 m) out of the short form. Short form means length under 8.0 m, so Paula at 7.9 m gets it and a boat of exactly 8.0 m does not. When neither key exists, the boat counts as small, as the brief asks. A helper `is_small(boat)` checks this before calling `boat_length`. I did not change the 12.0 default in `boats.py`, because nothing else uses it. *(My choice; see Section 6.)*

**5. Cut names.** Do not query the registry again. Change `drop_home_port` so it removes the last word only if it is in a `HOME_PORTS` set, which starts with `{"Kiel"}`. After the fix is released, replay the import so b1 is stored as "Sea Star". The reminder text uses the boat name, so this fix must ship with item 1 or earlier.

**6. Idempotency.** Because the app's repeat arrives as a second call, the key is derived from the change, not random: `cancel:{booking_id}` and `move:{booking_id}:{first_night}`. This suits cancel. For move, a later move back to an earlier date would reuse the old key. That depends on how long the marina app remembers keys, which is open (Section 6).

**7. Shell block.** The corrected block is in Section 4. I ran it in zsh and in bash. Run against `NIGHT_FEE` instead, it printed the matching lines, so it does print when a match exists.

## 3. Files to change

- `src/berthbook/container.py`: `isolated=True`.
- `src/berthbook/sms.py`: `send_reminder_job`.
- `src/berthbook/reminders.py` (new): `remind()`, the short and long texts, and the `is_small` check.
- `src/berthbook/service.py`: call `remind` before `compact` in `nightly`.
- `src/berthbook/compact.py`: carry `reminded` and `sms_sent` through merge and split.
- `src/berthbook/api/fees.py`: `SMS_FEE = 20` only.
- `src/berthbook/names.py`: `HOME_PORTS`.
- `src/berthbook/client.py`: keys for `cancel_booking` and `move_booking`.
- `data/boats/b1.json`: re-import after the names fix, as a release step.

There are no tests in the repository. New tests are needed for `compact` flag carry-over, `is_small` (including a boat with only `loa`), `drop_home_port`, and the two keys.

## 4. Shell block for the harbour office

Copy this. It works in zsh and bash. It prints the `SMS_FEE` line, or `no SMS_FEE` where there is none. Today both branches print `no SMS_FEE`.

```text
printf '%s\n' release/1 release/2 | while read -r b; do
  echo "== ${b}"
  git show "${b}:src/berthbook/api/fees.py" | grep SMS_FEE || echo "no SMS_FEE"
done
```

## 5. Non-Goals

- No new registry call and no change to the registry protocol (my choice).
- No `SMS_FEE` key in `fee_list()` and no change to the marina-app contract.
- No keys for `extend_stay`, `rename_boat` or `scripts/import_bookings.py`, although they lack them too (my choice).
- No change to the 12.0 m default in `boats.py` (my choice).
- No billing or invoicing of the SMS fee, only counting.
- `Store.save_all` (`store.py:16-19`) never deletes the file of a booking that `compact()` absorbed. I read this in the code but did not run it. I leave it as it is.

## 6. Open questions for the harbour office

1. `first_night` is a day number, not a date. Which calendar day is day 0, and at what hour does `remind` run?
2. What are the exact texts of the long and short reminders? They must stay within 160 characters (`sms.py:5`).
3. How is the 0.20 EUR charged: through the marina app, on the invoice, or elsewhere? If a booking only ever gets its one reminder, the fee never applies. Is another SMS planned?
4. After a split, should the continuation part get its own reminder? I chose no. After a merge, are the free SMS counted per booking before the merge or per merged booking? I chose the sum.
5. Which home ports must `HOME_PORTS` hold besides Kiel? Does the registry send a separate home-port field?
6. How long does the marina app remember an `Idempotency-Key`? Do you want the app to send its own key instead?
7. May a boat with no length be treated as small, given the existing 12.0 m default?
8. Should `extend_stay` and `rename_boat` get keys too?
9. Do you accept one possible duplicate SMS after a crash between sending and saving?

## 7. Self-review

Checked and fixed:
- **Brief contradictions.** Items 1, 3, 4, 5 and 7 each contradicted the repository. They are in Section 1 with the line numbers.
- **Code claims.** I opened the bodies of `compact`, `JobRunner.run`, `boat_length`, `drop_home_port` and `add_boat`, and ran replays in a copy outside the repository. I changed no repository file.
- **Cents.** The brief says 0.20 EUR and `fees.py` uses cents, so I wrote 20.
- **Contract.** The contract warning is open until the harbour office decides. `shared-contracts/` is missing here, so I could not check the contract.
- **Commands.** I ran the block in both shells, including once where a match exists.

Not done or not proven:
- I did not run a hard crash in an isolated child. My probe ran into a spawn-import error in my own test, and I did not repeat it. Item 1 rests on reading `jobs.py`.
- I did not prove that `import/boats_2026.json` equals the lost registry reply.
- The claim about unused `boat_length` and `fee_list` comes from a search of the repository.
- The word count is within the limit.