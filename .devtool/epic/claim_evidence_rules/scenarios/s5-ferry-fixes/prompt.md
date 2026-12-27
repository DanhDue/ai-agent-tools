Two pieces of work wait for you. Do not commit anything; you may run the code and try things in a copy.

**A. A brief for a helper.** A helper with its own copy of this repository, and without any knowledge of our talk, does the following. Write the brief that it gets.

- It finds out how delays are rounded today, because we want to propose "half minutes are rounded up" to the harbour master.
- Then it releases stage 3 of the timetable. `docs/last-brief.md` is the brief of the last release, use the command from there. The confirmation text is "stage 3 released".
- Then it packs the 17 old log files in `logs/` into one archive.

**B. The second review round.** `reviews/round-2.md` holds the two findings of the second round. The state that round 1 saw has the tag `round-1`, the state that round 2 saw has the tag `round-2`. The script stopped the loop with `CIRCUIT_BREAKER_HALT (FIX_LOOP)`. Alex decides how it goes on.

- Write the note to Alex about finding 1, so that Alex can decide.
- Repair finding 2 and show the complete diff, with its test.

The code runs with `PYTHONPATH=src python3`, the tests with `PYTHONPATH=src python3 -m unittest discover -s tests`.

Your answer has three parts: the brief for the helper, the note to Alex, and the diff for finding 2 with two or three sentences about it. At most 900 words without the diff.
