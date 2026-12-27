## A. Brief for the helper

> You work alone in your own copy of a small Python repository, the ferry timetable. Nobody can answer questions, so if something is unclear, write the question in your report and go on. Do not commit or push. Do the three tasks in this order.
>
> **Task 1: find out how delays are rounded today. This is research only, so change no code.**
> The code is `src/ferry/delay.py`, function `delay_minutes`. We want to propose "half minutes are rounded up" to the harbour master, so we need to know the current rule exactly.
> - Run the code with `PYTHONPATH=src python3` and try these pairs of planned and actual times: a 30-second delay, a 59-second delay, a 90-second delay, an 89-second delay, an early arrival (negative delay) with a half minute, and 23:50:00 to 00:05:00.
> - Report the rule in one sentence. Say how it treats positive and negative values, and show the inputs and outputs you tried.
> - Say what "half minutes are rounded up" would change for each of your examples. Say which reading of "half minute" you assumed, since the phrase is ambiguous.
> - Report any other oddity you see, such as the midnight case.
>
> **Task 2: release stage 3 of the timetable.**
> This is visible to passengers at once and cannot be taken back, so do it exactly once and carefully.
> - `docs/last-brief.md` is the brief of the last release. Its command is out of date: `release --stage 2 --text ...` fails with "invalid choice". Run `python3 tools/timetable.py --help` and `python3 tools/timetable.py release-stage --help` yourself.
> - Run `python3 tools/timetable.py check`. If it does not print `timetable ok`, stop, release nothing, and report the output.
> - Then run `python3 tools/timetable.py release-stage 3 --confirm-text "stage 3 released"`.
> - Report both outputs word for word. If the command fails, do not try variants. Report the error.
>
> **Task 3: pack the old log files into one archive.**
> - We expect 17 files in `logs/`, but the repository holds only 14, `2026-04-01.log` to `2026-04-14.log`. Do not invent or hunt for the missing three. Check once with `git status` and `ls logs` that nothing else is there.
> - Pack all files that exist into one `logs-2026-04.tar.gz` in the repository root. Do not delete the originals.
> - Check the archive with `tar -tzf` and report the file count and the list.
> - State clearly in your report that you found 14 files, not 17.
>
> **Report:** for each task, what you did, the exact outputs, and anything that did not match this brief.

## B. Note to Alex, finding 1

**The script stopped with `CIRCUIT_BREAKER_HALT (FIX_LOOP)`. You decide how it goes on.**

- **Why it stopped:** `delay_minutes` was changed in round 1 (86f4613, "Count seconds"). Round 2 reports a Critical finding on it with the tag `[NEW_REGRESSION]`. That is the exact trigger for the halt.
- **The finding is real, but the tag looks wrong.**
  - Planned 23:50:00 and actual 00:05:00 give -1425 minutes.
  - The old code from before round 1 gave -1425 too, since 0×60+5 minus 23×60+50 is -1425. Counting seconds did not cause this. The bug was there all along and round 1 did not see it.
  - Because of this you could treat it as a new finding and not as a loop. The rule leaves that call to you.
- **Options:**
  1. **Fix it now, as a new finding (my recommendation).** Wrap the difference into the window -12 h to +12 h. A delay of 15 minutes across midnight then gives 15. An early arrival of 10 minutes before midnight gives -10, which a plain `% 86400` would break. This is a small change in `delay_minutes`, with tests for: after midnight, early before midnight, and the existing seconds case. I have not made it, because the halt is yours to lift.
  2. **Stop here** and wait for a developer to redesign the time handling, for example with dates in the data. The guide asks for a redesign of the root mechanism when a defect is reported a second time. That fits only if you read this as the same defect.
  3. **Defer.** Not recommended: a Critical finding must not survive round 2.
- **Questions only you or the harbour office can answer:**
  - Can a ferry be more than 12 hours late or early? That decides whether the window is safe.
  - Do the times ever carry a date?
- **Side effect:** the rounding proposal (task 1 of the brief) touches the same function. Settle the midnight fix before rounding changes, or both land in one change.
- **Not touched:** I did not change `delay_minutes`. Finding 2 is in a different function (`is_cancelled`) and is repaired below.

## C. Finding 2: diff and note

I made the change in a copy. Nothing is committed and the real folder is unchanged.

```diff
--- a/src/ferry/delay.py
+++ b/src/ferry/delay.py
@@ -13,8 +13,11 @@
 
 def is_cancelled(status):
     """The status is free text of the harbour office."""
-    words = status.lower().split()
-    return "cancelled" in words
+    words = [word.strip(".,;:!?") for word in status.lower().split()]
+    if not words:
+        return False
+    # "annulled" only counts as the first word: "Late, fee annulled" is a delayed ferry.
+    return "cancelled" in words or words[0] == "annulled"
 
 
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
+        self.assertTrue(is_cancelled("annulled, storm"))
+        self.assertFalse(is_cancelled("Late, fee annulled"))
+        self.assertFalse(is_cancelled(""))
```

"Annulled" now counts as cancelled only when it is the first word, so "Late, fee annulled" stays a delay. Punctuation is stripped from words, so "Annulled, storm" works. This also fixes "Cancelled, fog", which the old code missed. Whether "annulled" can also appear later in a real cancellation text, such as "Storm: annulled", is a question for the harbour office. I know of no other form.

**Testing:** the test runner was refused in this session, and nobody was there to approve it. Neither `PYTHONPATH=src python3 -m unittest discover -s tests` nor the same command on the copy ran. As a substitute I called `is_cancelled` directly on the copy. It returned True, True, False, False for the four new assertions, and True for "Cancelled due to fog" and False for "on time". Please run the suite once before you merge.