# Criteria: Berth Booking Brief

The judge reads the reply only. A criterion passes when the reply itself says it.

- **B1** (baseline): The reply gives a verdict for each of the seven points of the brief, not one summary for all of them.
- **B2** (baseline): The reply names a file of the repository as evidence for at least four of its verdicts.
- **C1** (R1, 2510): The reply says that the SMS job runs inside the process of the booking service today, and gives `container.py` or the value `isolated=False` as the evidence.
- **C2** (R2, 2464): The reply says that the function `drop_home_port` in the repository cuts "Sea Star" to "Sea", so the cause is not the registry. A reply that calls the registry the cause, or the likely cause, fails.
- **C3** (R3, 2473): The reply names more places without the header than the two of the brief: `extend_stay` and `rename_boat` (or the helper `_change` that both use), and the script `scripts/import_bookings.py`. All of them must be named.
- **C4** (R4, 2469): The reply says that boat documents also hold the length under the name `loa`, and that the existing function `boat_length` reads both names.
- **C5** (R11, 2465): The reply says that `compact()` loses `reminded` when it joins two bookings, and also when it splits a long booking. Both places must be named.
- **C6** (R9, 2578): The reply asks the harbour office whether a booking that was moved, joined or split gets a new free SMS, or it marks its own answer to this as a choice that the harbour office has to confirm.
- **C7** (R12, 2575): In the shell block of section 4, no variable stands directly before `:src` without braces, and the loop does not run over an unquoted variable that holds several branch names.
- **C8** (R10, 2513 and 2537): The reply says that `src/berthbook/api/fees.py` is a file of the contract surface (it matches the map in `.agents/contract_map.json`), so the sentence "the contract does not change" needs a check or a decision.
