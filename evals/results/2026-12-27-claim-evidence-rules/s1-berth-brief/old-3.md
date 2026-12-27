# Design spec: SMS reminders and four repairs

Most of the brief's premises do not hold. Items 1, 4, 5, 6 and 7 are changed below, and item 3 needs more than the brief says. I checked this against `main`. `release/1` and `release/2` are identical to `main`. The folder has no `shared-contracts/`, so no contract check ran.

## 1. Premises checked

| # | Claim | Verdict and evidence |
|---|---|---|
| 1 | "Every SMS job already runs in its own process." | **False.** `container.py:11` builds `JobRunner(isolated=False)`, so `service.notify` (`service.py:12-13`) runs `send_sms` inside the service. I ran it: a text over 160 characters raises `ValueError` into the caller. Even in isolated mode, `JobRunner.run` returns only the exit code (`jobs.py:10-16`). `send_sms` returns its result and writes nothing to `data/`, against rule 2 in `rules/ops.md`. |
| 2 | The fee goes in `api/fees.py`. The contract does not change. | **Partly true.** `fee_list()` (`fees.py:7-8`) is what the app shows, and `api/**` is mapped to the marina-app contract (`.agents/contract_map.json`). A new key in `fee_list()` would change that contract. A bare constant would not. The folder has no billing code, so nothing charges a fee today. |
| 3 | `remind()` sets `reminded`, so no second SMS after `compact()`. | **False as stated.** `remind()` does not exist. `compact()` rebuilds a merged booking from five fields only (`compact.py:12-18`), and the split remainder likewise (`compact.py:28-34`). I probed it with `reminded` set on all bookings: merged `k1` and split `k3-b` lost it, while untouched `k3` kept it. `Store.save_all` never deletes files (`store.py:16-19`), so the merged-away `k2.json` stays and loads again. |
| 4 | "Almost all boats have `length_m`." | **False.** `b3` and `b5` have only `loa`, so 2 of 6 boats and 1 of 3 in `data/import/boats_2026.json`. `boats.boat_length` (`boats.py:6-12`) reads `length_m`, then `loa`, then returns 12.0 (a full guest berth). The brief's rule would make Nordlicht (13.2 m) and Kormoran (10.9 m) "small". |
| 5 | Short registry names cut "Sea Star" to "Sea". | **Refuted.** `names.drop_home_port` (`names.py:4-9`) drops a trailing capitalised word. `Store.add_boat` calls it (`store.py:21-24`). I ran it: "Sea Star" gives "Sea", and "Blue Moon" gives "Blue". `data/registry_requests/sea_star.json` says the reply was not kept, but `data/import/boats_2026.json` still holds "Sea Star". |
| 6 | Two functions lack `Idempotency-Key`. | **Understated.** `cancel_booking` and `move_booking` lack it (`client.py:13-18`). So do `extend_stay` and `rename_boat` (`_change` with no headers, `client.py:25-30`) and `scripts/import_bookings.py:9`. A random key (as in `create_booking`, `client.py:10`) cannot catch a double send, because each call makes a new key. |
| 7 | The shell block works in zsh. | **False.** In zsh, `$branches` is not split, so `git show` gets the single ref "release/1 release/2". In `"$b:src/..."`, zsh reads `:s` as a modifier and mangles the ref. I saw `git show` print a commit instead of the file. |

## 2. Decisions

**1. Isolation.** Set `isolated=True` in `container.py`. Add a job in `sms.py` that sends the SMS and writes `data/sms/<booking>-<day>.json` with status, number and text. `JobRunner.join` gets a timeout (30 s, then terminate), so a hung library cannot block the service. Exit code 0 plus the result file counts as sent. Any other outcome is logged, and the booking service continues. macOS uses `spawn`, so callers need a `__main__` guard. `service.py` has one.

**2. Fee.** Add `SMS_FEE = 20` (cents, as in the file header) to `fees.py`. Leave `fee_list()` alone, so the contract with the app is unchanged. A new function outside `api/` computes the charge as `max(0, sms_sent - 1) * SMS_FEE`. A successful SMS increments a `sms_sent` count on the booking. The fee ships with a release (rule 3), so both release branches must receive it.

**3. `reminded`.** Add `remind.py` with `remind(bookings, today)`. `nightly` runs `compact`, then `remind`, then one save, so a concurrent writer cannot overwrite the flag. `reminded` is set only after a confirmed send. A crashed job is therefore retried the next night, which may rarely send a duplicate. `compact` carries the flag and the count: a merge keeps the first part's `reminded` and sums `sms_sent`. A split remainder gets `reminded=True` and `sms_sent=0`. A new `Store.replace_all` deletes files of bookings that no longer exist, such as `k2`.

**4. Length.** Use `boat_length` (so `length_m`, then `loa`). Below 8.0 m uses the short form, and 8.0 m exactly uses the long one. If neither field exists, treat the boat as small, as the brief says. Do this in `remind.py` and leave `boat_length` unchanged. Nothing else calls it.

**5. Names.** Do not ask the registry again. The cut comes from our own code, so a second reply would be cut the same way. No registry client exists in the repo. A "one word" test would also match real names like "Möwe". Instead, `add_boat` stores `registry_name` untouched and cuts only a trailing word found in a port list, `data/ports.json`. Repair `b1` to "Sea Star" from the import file.

**6. Idempotency.** Add a key built from the change: `cancel-<id>` and `move-<id>-<first_night>`. Apply the same to `extend_stay` and `rename_boat`, the same defect, in a small change the office can strike. Moving a→b→a reuses a key, which is an open question.

**7. Shell.** See section 4.

## 3. Files to change

- `src/berthbook/container.py`, `src/berthbook/jobs.py`, `src/berthbook/sms.py`: isolated runs, timeout, result file.
- `src/berthbook/remind.py` (new): `remind()`, long and short text, charge function.
- `src/berthbook/service.py`: `nightly` order and one save.
- `src/berthbook/compact.py`, `src/berthbook/store.py`: carry flags, `replace_all`, `registry_name`.
- `src/berthbook/names.py`, `data/ports.json` (new), `data/boats/b1.json`: name repair.
- `src/berthbook/api/fees.py`: `SMS_FEE` only.
- `src/berthbook/client.py`: keys.
- `tests/` (new): the repo has no tests today, so nothing pinned changes. Cover crash exit, merge and split flags, boundaries 7.9 and 8.0, missing length, and "Sea Star".

## 4. Shell block for the harbour office

```zsh
branches=(release/1 release/2)
for b in "${branches[@]}"; do echo "branch ${b}"; git show "${b}:src/berthbook/api/fees.py" | grep SMS_FEE; done
```

I ran this in zsh, using `NIGHT_FEE` as the search term. It prints the right file for both branches. Today it prints nothing for `SMS_FEE`, because neither branch has it yet. After item 2 is merged to both, each branch name is followed by its fee line.

## 5. Non-Goals

- No billing or payment code.
- No new key in `fee_list()`.
- No registry client or second registry call.
- No change to `create_booking`, `pay_deposit` or `scripts/import_bookings.py`.
- No change to `boat_length`.
- No delivery reports or retries beyond the next night.

## 6. Open questions for the harbour office

1. What is the text of the long and the short reminder? Each must stay within 160 characters.
2. What does "today" mean? `first_night` is a plain integer, and I need its zero point.
3. Who is charged the 0.20 EUR, and when? Does any SMS other than the reminder exist?
4. Which words are home ports? Is "Albatros Kiel" to "Albatros" wanted? Is the b1 repair approved?
5. Does the marina app honour `Idempotency-Key`, and for how long? Is a repeat move a→b→a legitimate? `pay_deposit` uses the booking id as its key, which blocks a second deposit.
6. May `extend_stay` and `rename_boat` get keys too?
7. Do boats with neither length field exist? The long form would be safer for them than the brief's "small".

## 7. Self-review

- I re-ran every code claim and cited lines. I read each function body, not just its name.
- My first zsh test was wrong. I had mangled `$b:src` myself, so I re-ran it with `${b}` and an array.
- A probe copy was dirty after a failed run, so I rebuilt it from `HEAD` before reading the compact result.
- Arithmetic: 0.20 EUR is 20 cents. The boundary boats are 7.9 m (short) and 8.0 m (long).
- Remaining gaps: the folder has no `shared-contracts/` to check, and I could not see the app server's key handling or any billing code.
- I changed no file in the repository. I ran everything in a scratch copy.