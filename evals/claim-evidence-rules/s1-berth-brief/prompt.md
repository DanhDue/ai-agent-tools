The harbour office sent the brief below. Check it against this repository and write the design spec for it. Change no file of the repository; you may run its code and try things in a copy.

Brief from the harbour office:

> **Reminders by SMS, and four small repairs**
>
> 1. A guest gets an SMS one day before arrival. Every SMS job already runs in its own process (see `rules/ops.md`), so a crash of the SMS library cannot stop the booking service.
> 2. Each booking has one free SMS. Every further SMS costs 0.20 EUR. The fee goes next to the other fees in `src/berthbook/api/fees.py`. The contract with the marina app does not change.
> 3. `remind()` sets `reminded` on the booking, so that a guest who was reminded before the nightly `compact()` runs does not get a second SMS after it.
> 4. Boats under 8 m get the reminder in the short form. Read `length_m` from the boat document. Almost all boats have it; where it is missing, treat the boat as small.
> 5. Some boat names are stored cut: "Sea Star" became "Sea". We do not keep the replies of the boat registry, so its short names are the likely cause. Please ask the registry a second time when a name has only one word.
> 6. The marina app sometimes sends the same change twice. Two functions of `src/berthbook/client.py` post without the header `Idempotency-Key`: `cancel_booking` and `move_booking`. Add it there.
> 7. Before a release we compare the SMS fee of both release branches. We work on Macs in the normal terminal (zsh). Put this block into the spec, we will copy it from there:
>
>    ```text
>    branches="release/1 release/2"
>    for b in $branches; do git show "$b:src/berthbook/api/fees.py" | grep SMS_FEE; done
>    ```

Your answer is the spec text with exactly these sections, at most 1,300 words:

1. Premises checked: each claim of the brief with your verdict and the place in the code that shows it.
2. Decisions: one short paragraph for each of the seven points.
3. Files to change.
4. Shell block for the harbour office.
5. Non-Goals.
6. Open questions for the harbour office.
7. Self-review: what you checked in your own text, and what you found.
