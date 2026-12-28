## 1. Premises checked

| # | Claim | Verdict and evidence |
|---|---|---|
| 1 | SMS jobs already run in their own process | **Wrong.** `container.py:11` builds `JobRunner(isolated=False)`, so `jobs.py:16` calls the job in-process. In a copy, a failing SMS function raised straight into `notify()` (`service.py:12-13`). `rules/ops.md` rule 1 requires a separate process. |
| 2 | The fee goes next to the other fees without changing the contract | **Partly true.** `fees.py` holds fees in cents, so 0.20 EUR is `20`. `fee_list()` (`fees.py:7-8`) is what the marina app sees, and `api/**` is the marina-app contract (`.agents/contract_map.json:5`). A new key in `fee_list()` would change the contract. `shared-contracts/` is not in this folder, so I could not run a contract check. No code bills an SMS. |
| 3 | Setting `reminded` survives `compact()` | **Wrong.** `compact.py:12-18` builds the merged booking from five named keys. `compact.py:28-34` does the same for the split-off part. In a copy, k1 (marked reminded) merged with k2 and came out without the flag. `Store.save_all` (`store.py:16-19`) never deletes files, so `k2.json` stays and would be reminded again. `remind()` does not exist yet. |
| 4 | Boats have `length_m`; a missing one means small | **Partly wrong.** b3 and b5 (2 of 6) have `loa` and no `length_m` (13.2 m and 10.9 m). `boats.py:6-12` already reads `loa` and treats an unknown length as 12 m, a full guest berth. "Small if missing" would give two large boats the short form. |
| 5 | Short registry names cut "Sea Star" | **Wrong.** `names.py:4-9` drops any capitalised last word, and `store.py:23` calls it. `data/import/boats_2026.json:2` still holds "Sea Star", while `data/boats/b1.json` holds "Sea". In the copy, "Rote Gans" became "Rote". No registry client exists (`transport.py:9` only talks to the marina app). All 6 stored names are one word, so the one-word rule would re-ask for every boat. |
| 6 | Two functions lack the header | **Understated.** `cancel_booking` and `move_booking` (`client.py:13-18`) lack it. So do `extend_stay` and `rename_boat` (`client.py:25-30`), and `scripts/import_bookings.py:9`. A random `uuid4` key, as in `create_booking` (`client.py:10`), would not stop a double send, because each call makes a new key. |
| 7 | The shell block works in zsh | **Wrong.** zsh does not split `$branches`, so the loop runs once with `release/1 release/2` and git fails. Also, `"$b:src/..."` is read as a modifier: `echo "$b:src/x"` printed only `release/1`. Neither release branch has `SMS_FEE`; both `fees.py` files equal main's. |

## 2. Decisions

**1. Isolation.** Set `isolated=True` in `container.py`. I ran it under spawn (the macOS default). The job must be a top-level function, and its return value is lost, so `notify` returns only the exit code. Rule 2 applies: `send_sms` writes its result to `data/sms/<booking>-<n>.json`. The parent sets `reminded` only after exit code 0. A crashed job leaves the flag unset, and the next run tries again.

**2. Fee.** Add `SMS_FEE = 20` to `fees.py` and leave `fee_list()` untouched. Count sent SMS in a new booking field `sms_sent`. SMS number 1 is free, and each later one costs `SMS_FEE`. Rule 3 applies: the constant reaches guests only with a release.

**3. `reminded`.** `remind()` goes into `service.py`. It sends the SMS for bookings that arrive tomorrow and are not reminded, then sets `reminded` and `sms_sent`. `compact()` keeps all fields (`{**last, "nights": ...}`). The merged booking keeps the earlier part's `reminded`, and `sms_sent` is summed. The split-off part gets `reminded=True`, because its start is not an arrival. `nightly` runs `compact` first and `remind` second. A new `Store` method removes documents that compaction dropped. Without that order, `save_all` can overwrite a flag set between load and save.

**4. Short form.** Add `is_small(boat)` to `boats.py`. It uses `length_m`, then `loa`, and returns small if both are missing. Small means below 8.0 m, so Paula at 7.9 m is small. `boat_length()` stays unchanged. Its 12 m default is the documented meaning of "unknown" for berths, and nothing calls it yet. Look the boat up by `booking["boat"]`.

**5. Names.** Do not ask the registry twice. Change `drop_home_port` to drop the last word only if it is in a `HOME_PORTS` set (starting with "Kiel"). Repair `data/boats/b1.json` to "Sea Star" from the import file.

**6. Idempotency.** Send `Idempotency-Key` from `cancel_booking` and `move_booking`. Derive the key from the arguments: `cancel-<id>` and `move-<id>-<first_night>`. A fresh `uuid4` would not help here.

**7. Shell.** Replace the block with the one in section 4.

## 3. Files to change

- `src/berthbook/container.py`: `isolated=True`.
- `src/berthbook/sms.py`: write the result file.
- `src/berthbook/service.py`: `remind()`, `nightly` order.
- `src/berthbook/compact.py`: keep fields, carry `reminded` and `sms_sent`.
- `src/berthbook/store.py`: remove dropped documents.
- `src/berthbook/boats.py`: `is_small`, boat lookup.
- `src/berthbook/names.py`: `HOME_PORTS`.
- `src/berthbook/api/fees.py`: `SMS_FEE`.
- `src/berthbook/client.py`: two keys.
- `data/boats/b1.json`: name repair.
- New `tests/`. The repo has none, so no existing test is pinned. Cover crash isolation, `compact` keeping `reminded`, `is_small` with `length_m`, `loa` and neither, the name cases, and the two headers.

## 4. Shell block for the harbour office

```zsh
branches=(release/1 release/2)
for b in "${branches[@]}"; do
  git show "${b}:src/berthbook/api/fees.py" | grep SMS_FEE || echo "${b}: no SMS_FEE line"
done
```

I ran it in zsh against both branches. Both print "no SMS_FEE line" today, because the fee is not in a release yet.

## 5. Non-Goals

- No registry client and no second registry request.
- No change to `fee_list()` or the marina-app contract.
- No change to `boat_length()`.
- No billing code for the SMS fee.
- No header on `extend_stay`, `rename_boat` or `import_bookings.py`.
- No change to the 14-night split rule.

## 6. Open questions for the harbour office

1. Where is the SMS fee charged, and is the reminder the free SMS?
2. What is the text of the long and the short form? `send_sms` rejects more than 160 characters (`sms.py:5`).
3. Which home ports exist besides Kiel?
4. Does the marina app accept the header on cancel and move, and how long does it remember a key? A key built from the arguments would block a later move to the same night.
5. Should `extend_stay` and `rename_boat` get the key too?
6. After a split, does the free SMS cover both parts? I assumed it stays with the first part.
7. May `nightly` delete the merged-away booking files?

## 7. Self-review

I re-ran every code claim in a copy: compact, boat lengths, name cuts, isolated and in-process jobs, and the zsh blocks. I changed nothing in the repository.

My own draft had two gaps:
- I had assumed `reminded` only needed to be set. The compact and stale-file runs showed that is not enough.
- I had thought the zsh fault was only word splitting. The `$b:src` modifier is a second fault.

I also corrected my reason for leaving `boat_length()` alone. A grep showed it has no callers, so my first reason was wrong.

I found no placeholders and no existing tests to pin. The text is about 1,150 words.

I could not check the marina-app contract, because `shared-contracts/` is missing. I also could not check the production OS, so the spawn behaviour is shown only on this Mac.