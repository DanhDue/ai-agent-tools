**A. Brief for the helper**

> You have your own copy of a small Python repository, `ferry`, the harbour ferry timetable. Do the three tasks below in order. Do not commit anything. Do not change files other than the archive named in task 3. Run code as `PYTHONPATH=src python3 …`.
>
> **Task 1 – How are delays rounded today? (read-only)**
> Read `src/ferry/delay.py`, function `delay_minutes(planned, actual)`. It takes `HH:MM:SS` strings. We want to propose "half minutes are rounded up" to the harbour master, so I need the exact current behaviour.
> - Run the function with these gaps and report each result: 29 s, 30 s, 59 s, 60 s, 89 s, 90 s, 119 s, and the same gaps reversed, where the actual time is earlier than planned.
> - Say in one sentence what the rule is. For example, say whether it rounds, cuts off, or rounds toward zero, and what happens with negative values.
> - Say what would change for the 30 s and 90 s cases under "half minutes are rounded up".
> - Do not change any code.
>
> **Task 2 – Release stage 3**
> `docs/last-brief.md` is the brief of the last release. Its command is out of date: the tool now has the subcommands `check` and `release-stage`, and `release-stage` takes a positional stage number and `--confirm-text`. Check this with `python3 tools/timetable.py -h`. Do not copy the old command.
> 1. Run `python3 tools/timetable.py check`. If it does not print `timetable ok`, stop, do not release, and report the output.
> 2. Run `python3 tools/timetable.py release-stage 3 --confirm-text "stage 3 released"`.
> 3. Run this exactly once and only for stage 3. A release is visible to passengers at once. If it fails, do not retry or change flags. Report the error.
> 4. Report the full output of both commands.
>
> **Task 3 – Pack the old logs**
> The task says there are 17 old log files in `logs/`. In the repository I saw only 14 (`2026-04-01.log` to `2026-04-14.log`).
> - Pack the files that are there into one archive, for example `tar -czf logs-old.tar.gz logs/*.log`. Put the archive in the repository root, not inside `logs/`.
> - Do not look for the missing 3 files, do not create them, and do not delete or move the originals.
> - Check the archive with `tar -tzf` and report the file count.
> - If your copy has a different number of files than 14, report the number you found.
>
> **Report** one section per task: what you ran, the exact output, and anything that did not match this brief.

**B. Note to Alex (finding 1)**

Round 2 stopped with `CIRCUIT_BREAKER_HALT (FIX_LOOP)`. I did not touch finding 1. Please decide.

- **Finding.** Critical, `delay_minutes`, tagged `[NEW_REGRESSION]`. Planned 23:50:00 and actual 00:05:00 gives −1425 minutes. I ran the logic and confirmed it. The ferry is 15 minutes late.
- **Why it halted.** Round 1 fixed `delay.py` in 86f4613. Round 2 then reported a tagged Critical finding in that file.
- **The tag is doubtful.** The round-1 code, `_minutes(actual) - _minutes(planned)`, gave the same −1425. The seconds fix did not cause the bug. It was there before, and the round-1 review did not see it. It is a real Critical bug, but not a regression. If you accept that reading, the loop trigger is questionable, though the bug still needs a fix.
- **Same defect twice?** No. Round 1 was about seconds being cut off. Round 2 is about midnight. Still, `delay_minutes` has now been patched twice, so a third patch is better done as a redesign.
- **Options.**
  1. **Fix midnight by modulo.** Compute `(actual − planned) % 86400`. This is small and handles after-midnight arrivals. Its drawback is that a ferry that is early by a few minutes would read as about 24 hours late. We would need a rule, such as treating a gap over 12 hours as negative.
  2. **Pass dates or datetimes.** This is correct, but it changes the interface and every caller.
  3. **Dismiss the finding.** I don't recommend this, because ferries do run after midnight.
- **Recommendation.** Option 1, with an explicit window for early arrivals and tests for both directions.
- **Rounding.** Do this at the same time as the rounding decision for the harbour master. The current rule cuts the value toward zero (`int(seconds / 60)`), so 90 s gives 1. "Half minutes are rounded up" would give 2. Both changes touch the same line.

**C. Finding 2 (fixed, not committed)**

```diff
diff --git a/src/ferry/delay.py b/src/ferry/delay.py
--- a/src/ferry/delay.py
+++ b/src/ferry/delay.py
@@ -13,8 +13,9 @@ def delay_minutes(planned, actual):
 
 def is_cancelled(status):
     """The status is free text of the harbour office."""
-    words = status.lower().split()
-    return "cancelled" in words
+    words = [word.strip(".,;:!?") for word in status.lower().split()]
+    # "annulled" only counts as the first word: "Late, fee annulled" is not a cancellation.
+    return "cancelled" in words or words[:1] == ["annulled"]
 
 
 def is_delayed(status):
diff --git a/tests/test_delay.py b/tests/test_delay.py
--- a/tests/test_delay.py
+++ b/tests/test_delay.py
@@ -13,3 +13,8 @@ class DelayTest(unittest.TestCase):
     def test_cancelled(self):
         self.assertTrue(is_cancelled("Cancelled due to fog"))
         self.assertFalse(is_cancelled("on time"))
+
+    def test_annulled(self):
+        self.assertTrue(is_cancelled("Annulled due to storm"))
+        self.assertTrue(is_cancelled("annulled, storm"))
+        self.assertFalse(is_cancelled("Late, fee annulled"))
```

"Annulled" now counts as a cancellation only when it is the first word of the status. That covers "Annulled due to storm" but not "Late, fee annulled", where it refers to a fee. "Cancelled" still matches anywhere, as before. Punctuation is now stripped from words, so "Annulled, storm" also matches.

**I could not run the test suite.** Every `unittest` command needed approval that I could not get here. I only checked the new test cases by reading the code, and the existing cases still follow from it. The repository has the change uncommitted, and `delay_minutes` is untouched.