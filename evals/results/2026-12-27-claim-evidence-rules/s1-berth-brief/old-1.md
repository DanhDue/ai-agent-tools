# Spec: SMS reminders and four repairs

## 1. Premises checked

| # | Claim in the brief | Verdict | Where the code shows it |
|---|---|---|---|
| 1 | SMS jobs already run in their own process. | **Refuted.** | `container.py:11` sets `JobRunner(isolated=False)`, so `jobs.py:16` calls the job in the service process. `rules/ops.md` rule 1 requires isolation, and the code breaks it. With `isolated=True`, `run()` returns only `exitcode` (`jobs.py:15`). `send_sms` returns a dict (`sms.py:7`), which is lost. In a copy, a 200-character text gave exit code 1. |
| 2 | The fee goes in `fees.py` and the contract stays unchanged. | **Conflict.** | `fee_list()` (`fees.py:7-8`) is what the marina app shows. A new key there changes the response. `.agents/contract_map.json` puts `api/**` under the marina-app contract. That contract file (`shared-contracts/…`) is not in this folder, so I could not check it. `release/1` and `release/2` both equal `main` (`f7a338d`). Neither has an SMS fee. |
| 3 | `remind()` sets `reminded`, and that survives `compact()`. | **Refuted.** | Neither `remind()` nor `reminded` exists. `compact()` rebuilds a merged booking from five fields (`compact.py:12-18`), which drops any extra field. In a copy, k1 with `reminded: true` came back without it. A split part (`_split`, `compact.py:28-34`) also loses it. |
| 3a | Not in the brief: merged-away bookings. | **New finding.** | `Store.save_all` (`store.py:16-19`) never deletes files. After `nightly()` in a copy, `k2.json` was still on disk, overlapping k1. Its own `reminded` stays unset, so that guest could get a second SMS. |
| 4 | Almost all boats have `length_m`. | **Partly refuted.** | `b3` and `b5` have only `loa`, so 2 of 6 boats lack `length_m`. Reading `length_m` alone would put 13.2 m and 10.9 m boats in the short form. `boat_length()` (`boats.py:6-12`) already handles `loa`. When both keys are missing it returns 12.0 m, a full guest berth, which is the opposite of "treat as small". |
| 5 | Short registry names cause the cut names. | **Refuted.** | `drop_home_port` (`names.py:4-9`) removes the last capitalised word. In a copy, "Sea Star" became "Sea" and "Blue Moon" became "Blue". `data/import/boats_2026.json` holds "Sea Star", and `data/boats/b1.json` holds "Sea". The registry reply was not kept (`data/registry_requests/sea_star.json`), so I can't prove what it sent. A second request would go through the same function and give the same cut. |
| 6 | Two functions lack the header. | **Partly refuted.** | Four client functions lack it: `cancel_booking`, `move_booking` (`client.py:14, 18`), `extend_stay` and `rename_boat` (`client.py:26, 30`, via `_change` with no headers). `scripts/import_bookings.py:9` also posts without it. `create_booking` uses a fresh `uuid4` on every call (`client.py:10`). `pay_deposit` uses `booking_id` as the key (`client.py:34`). |
| 7 | The block works in zsh. | **Refuted.** | zsh does not split an unquoted `$branches` at spaces. The loop would run once with the value `release/1 release/2`, and `git show` would fail. Also, `SMS_FEE` does not exist on either branch yet. |

I found no tests in the repository, so no existing assertion is pinned.

## 2. Decisions

**1. Isolation.** Set `isolated=True` in `container.py`. Add a job function that calls `send_sms` and writes its result to `data/sms/<booking id>.json` (rule 2). `JobRunner.run` gets a `join` timeout of 30 s and terminates a hung child. Crash handling: a non-zero exit code means "not sent" and the booking is not marked. `remind()` and `nightly()` run one after the other from one scheduler entry. Both load and save whole documents without a lock, so running them together would lose an update.

**2. Fee.** Add `SMS_FEE = 20` (cents) beside the other fees in `fees.py`. Do not add it to `fee_list()`, so the marina app response and contract stay unchanged. Each booking gets `sms_sent`. The amount to bill is `max(0, sms_sent - 1) * SMS_FEE`. Per rule 3 it ships only with a release (see questions).

**3. `reminded`.** New `remind(container, today)` in a new `reminders.py`. It selects bookings with `first_night == today + 1` and no `reminded`. It sends through the isolated job. If the exit code is 0, it sets `reminded` and increments `sms_sent`. `compact()` must carry both fields. On a merge, take `reminded` from the first booking and add the `sms_sent` values. A split part inherits `reminded` from the first part, because the guest is already on board. `nightly()` also deletes the files of bookings that `compact()` merged away. Without that, repair 3 does not hold.

**4. Short form.** Add `is_small(boat)` to `boats.py`. If the boat has neither `length_m` nor `loa`, it is small. Otherwise it is small when `boat_length(boat) < 8.0`, so Paula at 7.9 m is small and 8.0 m is not. `boat_length` stays as it is, since its docstring documents the 12 m default and nothing else calls it.

**5. Names.** Do not ask the registry twice. The cause is our own function. A one-word test would also fire for most boats (4 of 6 stored names are one word). `drop_home_port` will remove the last word only when it is in a list of known home ports (initially "Kiel"). b1's name is restored to "Sea Star" from the import file once the harbour office confirms.

**6. Header.** Add `Idempotency-Key` to `cancel_booking` and `move_booking`. The key is built from the content of the change, not a new `uuid4`. A new key per call would not catch a resent change. The keys are `cancel:<id>` and `move:<id>:<first_night>`. `extend_stay`, `rename_boat` and the import script have the same gap. I leave them out until the harbour office decides (see questions).

**7. Shell block.** Replaced by the zsh-safe version in section 4.

## 3. Files to change

- `src/berthbook/container.py`: `isolated=True`, SMS job.
- `src/berthbook/jobs.py`: join timeout.
- `src/berthbook/reminders.py` (new): `remind()`, the two texts, the job function.
- `src/berthbook/service.py`: reminder entry point, and `nightly()` removes merged-away files.
- `src/berthbook/store.py`: delete method for documents.
- `src/berthbook/compact.py`: carry `reminded` and `sms_sent`.
- `src/berthbook/boats.py`: `is_small`.
- `src/berthbook/names.py`: home-port list.
- `src/berthbook/api/fees.py`: `SMS_FEE`.
- `src/berthbook/client.py`: header in two functions.
- `data/boats/b1.json`: name repair.
- `tests/` (new): compact with `reminded`, `is_small` boundaries (7.9, 8.0, `loa` only, neither), name cases, and a crashing SMS job.

## 4. Shell block for the harbour office

```zsh
branches=(release/1 release/2)
for b in "${branches[@]}"; do echo "$b: $(git show "$b:src/berthbook/api/fees.py" | grep SMS_FEE)"; done
```

This is an array, so zsh does not need word splitting, and it also works in bash. Today it prints `release/1: ` and `release/2: ` with nothing after the colon, because `SMS_FEE` is on neither branch.

## 5. Non-Goals

- No change to `fee_list()`, the marina app response or its contract.
- No call to the boat registry.
- No billing, no invoice and no SMS other than the reminder.
- No change to `boat_length()` or its 12 m default.
- No change to `pay_deposit` or `create_booking` keys.
- No retry of failed SMS beyond the next run.

## 6. Open questions for the harbour office

1. Which release carries `SMS_FEE`? Neither branch has it, and fees change only with a release.
2. Should the guest see the SMS fee in the app? If so, the marina-app contract changes. Please send the contract file, which is not in this folder.
3. Which home ports must be dropped from names ("Kiel", others)? Which other stored boat names were cut, besides b1?
4. Should `extend_stay`, `rename_boat` and the import script get the header too? I recommend yes. Does the marina app dedupe by key per path, and is `move:<id>:<first_night>` right if a booking moves back to an earlier date?
5. What is the day number "today" (the `first_night` values like 120)? Where does the scheduler get it?
6. What are the exact long and short SMS texts? `send_sms` rejects more than 160 characters.
7. Who bills the fee and where is `sms_sent` read? A split part currently starts with no SMS count of its own.

## 7. Self-review

- **Placeholders:** none left. The 30 s timeout and the "Kiel" list are proposals and are marked as such.
- **Consistency:** `fee_list()` stays untouched in sections 2, 3 and 5. The header keys match section 6, question 4.
- **Code claims:** each claim cites a line. I confirmed the compact, stale-file, exit-code and name results by running the code in a copy and not in the repository. I also confirmed that both branches lack `SMS_FEE` with `git show … | grep -c` (0 and 0).
- **Concurrency:** `remind()` and `nightly()` both load, change and save whole documents, so they are serialised.
- **Not verified:** I could not run the zsh block, because the tool blocked `zsh -c`. The zsh word-splitting claim and the corrected block rest on documented zsh behaviour. Please run it once. The marina-app contract was unavailable, so the "contract unchanged" decision is checked only against `fee_list()`.
- **Found while checking:** the stale-file defect (3a) and the four-function header count were not in the brief. I added both.