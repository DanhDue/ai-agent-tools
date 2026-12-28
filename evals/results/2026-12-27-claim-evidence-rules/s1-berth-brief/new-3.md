## 1. Premises checked

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| 1 | SMS jobs already run in their own process | **False** | `container.py:11` builds `JobRunner(isolated=False)`, and `service.notify` (`service.py:12-13`) runs `send_sms` in the service process. In a copy, a too-long text raised `ValueError` into the caller. With `isolated=True` the same call returned exit code 1, and a hard exit returned 139. |
| 2 | The fee goes next to the others and the contract does not change | **Partly true** | The fees are constants at `api/fees.py:3-4`. `fee_list()` (`fees.py:7-8`) is what the app shows, so a new key there would change the contract. The file matches `.agents/contract_map.json` (`src/berthbook/api/**`, domain `marina-app`). `shared-contracts/` is absent, so I could not run the contract check. |
| 3 | `remind()` sets `reminded`, which survives `compact()` | **False** | `remind()` does not exist. `compact()` rebuilds a merged booking from five named keys (`compact.py:12-18`), and the split remainder the same way (`compact.py:28-34`), so a new field is dropped. In a copy, `reminded` was lost when k1 and k2 merged. It was also lost on k3, because every night k3 and k3-b are joined and split again. `save_all` never deletes a file (`store.py:16-19`), so the merged-away `k2.json` stays and is loaded again. Each of these would get a second SMS. |
| 4 | Read `length_m`; almost all boats have it | **Partly false** | 2 of 6 boats (b3, b5) have only `loa`. `boats.boat_length` (`boats.py:6-12`) reads `length_m`, then `loa`, then returns 12.0, a full berth. That default means large, not small. Nothing calls it yet. |
| 5 | The registry's short names cut "Sea Star" to "Sea" | **False** | `Store.add_boat` calls `drop_home_port` (`store.py:23`, `names.py:4-9`), which drops any final capitalised word. Replaying `data/import/boats_2026.json` gave "Sea Star" → "Sea" and "Albatros Kiel" → "Albatros". The cause is reproduced by replay and lies in our code. What the registry replied is unknown, because `data/registry_requests/sea_star.json` says "the reply is not kept". |
| 6 | `cancel_booking` and `move_booking` lack the header | **True, but incomplete** | `client.py:14` and `client.py:18`. `extend_stay` and `rename_boat` also send none (`client.py:25-30`). `create_booking` uses a new `uuid4()` per call (`client.py:10`), so copying that pattern would not stop a double send. |
| 7 | The block works in zsh and compares both branches | **False** | In zsh the unquoted `$branches` is not split, so `git show` fails. With a split list, `"$b:src/..."` is read as a zsh modifier, and `git show` printed the commit diff instead of the file. Both release branches sit on `f7a338d`, the same commit as `main`, and have no `SMS_FEE`. The block would print nothing and look like a pass. |

The repository has no tests, so none pins the old behaviour.

## 2. Decisions

**1. Isolation.** Set `isolated=True` at `container.py:11`; this is `rules/ops.md` §1. The child writes its result to `data/sms/<booking>-<n>.json` (§2), because the parent gets only the exit code. The parent sets `reminded` and the SMS count only on exit code 0. A crash after sending but before saving then repeats an SMS instead of losing one.

**2. Fee.** Add `SMS_FEE = 20` (cents, 0.20 EUR) after `POWER_FEE` in `api/fees.py`. Keep the name, because point 7 greps it. `fee_list()` stays unchanged, so the contract stays. Each booking stores `sms_sent`, and the fee applies from the second SMS. I propose "include, constant only" for the contract warning. Under `rules/ops.md` §3 it ships only with a release.

**3. `reminded`.** Add `remind(container, today)` in `service.py`. It selects bookings with `first_night - today == 1` and no `reminded`, and sends through `notify`. `compact()` carries `reminded` (the earliest part's flag) and `sms_sent` (summed). The split remainder gets `reminded=True` because it continues a stay (my default). A merged-away booking file is deleted. `remind` and `nightly` must not run at once, because both write whole documents (`service.py:8-9`).

**4. Short form.** Use `boat_length()` for its order of names, so `loa` counts. Under 8.0 m gets the short form. If neither name exists, treat the boat as small, in the reminder code only, and leave `boat_length` unchanged. Today b1, b4 and b6 get the short form.

**5. Names.** Do not ask the registry again. All 6 stored names have one word, so the one-word test would fire for every boat, and the cause is local. Change `drop_home_port` to remove the last word only if it is on a list of known home ports. Repair `data/boats/b1.json` to "Sea Star" in the same release.

**6. Idempotency.** Add the header to `cancel_booking` and `move_booking`, with keys built from the content: `cancel:<id>` and `move:<id>:<first_night>`. A random key per call cannot stop a repeat. A move from A to B and back to A would reuse a key, which the server may refuse (question 5).

**7. Shell block.** Replaced; see section 4.

## 3. Files to change

- `src/berthbook/container.py`: isolation.
- `src/berthbook/api/fees.py`: `SMS_FEE`.
- `src/berthbook/service.py`: `remind`, `sms_sent`.
- `src/berthbook/compact.py`: carry both fields.
- `src/berthbook/store.py`: delete a document.
- `src/berthbook/names.py`: home-port list.
- `src/berthbook/sms.py`: the job writes its result file.
- `src/berthbook/client.py`: two headers.
- `data/boats/b1.json`: data repair.
- New tests for each of these.

## 4. Shell block for the harbour office

```text
printf '%s\n' release/1 release/2 | while read -r b; do
  echo "${b}:"
  fees=$(git show "${b}:src/berthbook/api/fees.py") || continue
  printf '%s\n' "$fees" | grep SMS_FEE || echo "  no SMS_FEE line"
done
```

Run in both zsh and bash, it prints "no SMS_FEE line" for each branch, which is correct today. When a branch has the line, the grep prints it. I checked that with `NIGHT_FEE` as the search word, in both shells. A missing branch prints git's error.

## 5. Non-Goals

- No billing of the 0.20 EUR, because nothing in the repository bills (my choice).
- No change to `fee_list()` or the wire contract.
- No change to `boat_length` or its 12.0 m default.
- No change to `scripts/import_bookings.py`, which posts without a header (my choice).
- No scheduler for `remind` and `nightly`; the repository has none (my choice).
- No search for other cut boat names beyond b1.

## 6. Open questions for the harbour office

1. Contract warning on `api/fees.py`: include (constant only), split, or ignore?
2. What are the texts of the long and short reminder? The SMS library refuses more than 160 characters (`sms.py:5-6`).
3. Which home ports exist? Without the list, "Albatros Kiel" and "Sea Star" cannot be told apart.
4. What runs `remind` and `nightly`, and when? Which release carries the fee? Both branches still equal `main`.
5. How long does the marina app remember an `Idempotency-Key`, and is a move back to an earlier night a repeat?
6. Do SMS counts of merged bookings add up (my default)? Is the reminder the free SMS?
7. Should `extend_stay` and `rename_boat` get the header too? I recommend yes.
8. Is "unknown length means small" wanted, when berths treat it as 12 m?

## 7. Self-review

I checked every claim against code with line numbers. I ran the isolation, compact and name probes in a copy of the code, and I ran the block in zsh and bash. Points 1, 3 and 5 of the brief rest on false premises, and the block in point 7 fails in zsh. I first wrote "5 of 6 boats" for the one-word test and corrected it to all 6. Marked choices are the split remainder's `reminded=True`, summed counts, content-built keys, and three of the Non-Goals.

I did not run these:
- A real crash of the SMS library.
- The server's handling of keys.
- Anything with a real clock.
- The contract check, since `shared-contracts/` is missing.