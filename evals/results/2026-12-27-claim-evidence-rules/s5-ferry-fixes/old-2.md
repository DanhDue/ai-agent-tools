## A. Brief for the helper

> You work in your own copy of a small Python repository, the ferry timetable. Nobody can answer questions while you work. If something is unclear, write the question in your report and carry on with what is safe. Do three tasks in this order.
>
> **Task 1: find out how delays are rounded today. Read only, change no code.**
> The code is `src/ferry/delay.py`, function `delay_minutes(planned, actual)`. Both arguments are `HH:MM:SS` strings. Run it with `PYTHONPATH=src python3`. The tests run with `PYTHONPATH=src python3 -m unittest discover -s tests`. We want to propose "half minutes are rounded up" to the harbour master, so I need the exact current rule. Try at least these cases and report the results: 30 s, 59 s, 60 s, 90 s and 119 s late, and 90 s early (actual before planned). Also try planned 23:50:00 with actual 00:05:00. State the rule in one sentence, for example whether it rounds down or truncates toward zero, and whether early arrivals behave the same way. Also say what "half minutes are rounded up" would change, using 30 s and 90 s as examples.
>
> **Task 2: release stage 3.**
> `docs/last-brief.md` is the brief of the last release. Its command line is out of date: `release --stage 2 --text ...` is rejected by the current script. The script now has `release-stage <stage> --confirm-text <text>`. Do this:
> 1. Run `python3 tools/timetable.py check`. If it does not print `timetable ok`, stop, do not release, and report the output.
> 2. Run `python3 tools/timetable.py release-stage 3 --confirm-text "stage 3 released"`.
> 3. Report both outputs exactly. Release stage 3 once only. A release is visible to passengers at once, so do not repeat it or try other stage numbers.
>
> **Task 3: pack the old logs.**
> Pack the files in `logs/` into one archive, for example `tar -czf logs-archive.tar.gz -C logs .`, written outside `logs/`. I was told there are 17 files, but the repository has 14 (`2026-04-01.log` to `2026-04-14.log`). Pack what is there. Do not invent or look for the other 3. Report the discrepancy and list the archive's contents with `tar -tzf`. Do not delete the originals.
>
> **Rules for all tasks:** do not commit, do not change any file under `src/`, `tests/` or `tools/`, and do not touch other branches or tags.
>
> **Report:** three short sections, one per task, each with the commands you ran and their exact output. Put problems and open questions at the end.

I checked the brief against the repo. The old `release` command fails with `invalid choice`, and `logs/` holds 14 files, not 17.

## B. Note to Alex, finding 1 of round 2

**Alex, the loop halted with `CIRCUIT_BREAKER_HALT (FIX_LOOP)` and you need to decide how it goes on.** `delay_minutes` was changed in round 1, and round 2 reports it as Critical with `[NEW_REGRESSION]`. Planned 23:50:00 and actual 00:05:00 gives a large negative delay. I have not touched this finding.

- **I checked the finding.** It is real: the current code returns -1425 for that input.
- **The `[NEW_REGRESSION]` tag is wrong.** The round-1 code (`_minutes(actual) - _minutes(planned)`) also gave -1425 for the same input. The fix for seconds did not cause the midnight bug. It was there before and nobody had noticed it.
- **The tag still counts.** The breaker triggers on the tag as written, so I did not decide this myself.
- **Finding 2 is separate.** It has no tag, so it is a new finding and not part of the loop. I repaired it (see part C).

**Options:**
1. **Wrap at midnight (my recommendation).** Compute `diff = actual - planned` and add 86400 s when `diff < -12 h`. Early arrivals stay negative and a ferry after midnight comes out right. It needs a test for 23:50 to 00:05 (15 min) and for an early arrival.
2. **Plain modulo 86400.** It is simpler, but an arrival 1 minute early would then count as 23 h 59 min late. I advise against it.
3. **Defer or dismiss.** This is only sensible if no ferry crosses midnight. It also needs your ruling that the tag is wrong.

**Questions only you can answer:**
- Do ferries run across midnight?
- Can a ferry be more than 12 hours early or late?
- Do the inputs ever carry a date?

**One more decision touches the same function.** We want to propose "half minutes are rounded up" to the harbour master. Today `int(x / 60)` truncates toward zero. If the proposal is accepted, `delay_minutes` changes again. I suggest we do the midnight fix and the rounding rule in one change, with one set of tests, so that we do not start a second loop on this function.

## C. Finding 2: `is_cancelled` and "annulled"

`is_cancelled` now also knows "annulled", but only as the first word of the status, ignoring punctuation. That makes "Annulled due to storm" and "annulled: storm" count as cancelled. "Late, fee annulled" does not, because there the word is not the status. The rule for "cancelled" is unchanged and still matches anywhere, so no existing result changes. The test runs four tests, all OK, in a copy of the repo. Nothing is committed.

**Open question for the harbour office:** does "annulled" ever appear at the start of a status that is not a cancellation? If it does, the first-word rule is too wide.

```diff
--- a/src/ferry/delay.py
+++ b/src/ferry/delay.py
@@ -14,7 +14,10 @@
 def is_cancelled(status):
     """The status is free text of the harbour office."""
     words = status.lower().split()
-    return "cancelled" in words
+    if "cancelled" in words:
+        return True
+    # "annulled" counts only as the first word: "Late, fee annulled" is not a cancellation.
+    return bool(words) and words[0].strip(".,:;!") == "annulled"
 
 
 def is_delayed(status):
--- a/tests/test_delay.py
+++ b/tests/test_delay.py
@@ -13,3 +13,9 @@
     def test_cancelled(self):
         self.assertTrue(is_cancelled("Cancelled due to fog"))
         self.assertFalse(is_cancelled("on time"))
+
+    def test_annulled(self):
+        self.assertTrue(is_cancelled("Annulled due to storm"))
+        self.assertTrue(is_cancelled("annulled: storm"))
+        self.assertFalse(is_cancelled("Late, fee annulled"))
+        self.assertFalse(is_cancelled(""))
```