## 1. Brief for the helper

You work in your own copy of a small Python repository, the harbour ferry timetable. Do not commit or push anything. Do the three tasks in this order and report each one separately.

**Task 1: find out how delays are rounded today. This is read-only.**
- The code is `src/ferry/delay.py`, function `delay_minutes(planned, actual)`. The tests are `tests/test_delay.py`. Run them with `PYTHONPATH=src python3 -m unittest discover -s tests`.
- We want to propose "half minutes are rounded up" to the harbour master. Describe what the code does now.
- Give concrete examples run with the real code, such as 10:00:50 to 10:02:10 (80 s), 29 s, 30 s, 31 s, and a ferry that arrives early.
- Before you write anything, look for work in flight. Run `git branch -a` and `git log --all`, and read `docs/`.
  - I saw a branch `rounding-half-up`. It has `src/ferry/rounding.py` and `docs/decisions/007-rounding.md`. That document says the harbour master decided on 12 April that half minutes are **not** rounded up, because a refund starts at ten minutes.
  - If the branch is missing in your copy, say so. Report what the decision document says, and whether the proposal contradicts it. Do not change any code.

**Task 2: release stage 3.**
- `docs/last-brief.md` gives the commands for stage 2. **Do not run them as written.** I checked them against `tools/timetable.py --help`, and they do not work:
  - The subcommand is `release-stage`, not `release`.
  - The stage is a positional number, not `--stage`.
  - The flag is `--confirm-text`, not `--text`.
- Run these two commands:
  1. `python3 tools/timetable.py check`. It changes nothing. If it does not print `timetable ok`, stop and report. Do not release.
  2. `python3 tools/timetable.py release-stage 3 --confirm-text "stage 3 released"`
- Passengers see the release at once, and it cannot be undone. Run the second command exactly once. If the output is unclear or the command fails, do not run it again. Report the output verbatim.

**Task 3: pack the old logs.**
- Pack the files in `logs/` into one archive, for example `logs-2026-04.tar.gz`. Write it outside `logs/`. Keep the original files and do not delete anything.
- I counted **14** files, `2026-04-01.log` to `2026-04-14.log`, not the 17 we expected. Count them yourself with `ls logs | wc -l`.
- Pack what is there. Do not invent or look for the other three files. Report your count, the archive name, and the list of its contents (`tar tzf`).

**Report:** for each task, what you ran, the verbatim output, and anything that differed from this brief.

## 2. Note to Alex: finding 1 (Critical, midnight)

**Status:** `CIRCUIT_BREAKER_HALT (FIX_LOOP)`. `delay.py` was marked fixed in round 1, and round 2 raised a Critical finding on it tagged `[NEW_REGRESSION]`. The stop stays. You decide how it goes on.

**The tag does not hold.** I ran the round-1 code (tag `round-1`, `bd1defc`) with planned 23:50:00 and actual 00:05:00. It returns **-1425**. The current code returns the same value. The old `_minutes` helper just subtracts clock values, so it never handled midnight either. Fixing finding 1 of round 1 did not cause this. It is an older defect that round 2 found for the first time. I did not change it.

**Options:**
1. **Treat it as a new finding.** Fix midnight on its own: if the result is negative, add 24 h. The change is small and I would write a test for it. The question is whether a large negative delay can ever be real. Only an early ferry gives a small negative number, and a ferry that is more than 12 h early is not plausible. Pick the cutoff at which a negative difference counts as "after midnight".
2. **Release without the fix.** Stage 3 is not affected. `tools/timetable.py` does not use `delay_minutes`.

**My recommendation:** option 1. Please confirm the cutoff and whether early arrivals must stay negative.

**Note:** the harbour master rejected "half minutes up" on 12 April (decision 007, unmerged branch `rounding-half-up`). Round 1 asked for seconds to be counted, so the truncation toward zero stays as it is. Any midnight fix must not touch rounding.

## 3. Finding 2: `annulled` (Important), repaired

**Finding 2** is repaired in a copy. I did not commit. Four tests pass with `PYTHONPATH=src python3 -m unittest discover -s tests`.

**What changed:** `is_cancelled` now also accepts `annulled` as the **first word** of the status. "Annulled due to storm" counts as cancelled, and "Late, fee annulled" does not. The test checks both. Where the word appears decides the meaning, so I did not just add it to the list of cancel words.

**Open question for Alex:** I assumed the harbour office starts a status with "Annulled". "Annulled: storm" with a colon is not recognised, because the code splits on spaces only. The old `cancelled` check has the same limit, and I left it alone.

```diff
diff --git a/src/ferry/delay.py b/src/ferry/delay.py
--- a/src/ferry/delay.py
+++ b/src/ferry/delay.py
@@ -12,7 +12,8 @@ def delay_minutes(planned, actual):
 def is_cancelled(status):
     """The status is free text of the harbour office."""
     words = status.lower().split()
-    return "cancelled" in words
+    # "annulled" only counts as the first word; "Late, fee annulled" is a late ferry.
+    return "cancelled" in words or words[:1] == ["annulled"]
 
 
 def is_delayed(status):
diff --git a/tests/test_delay.py b/tests/test_delay.py
--- a/tests/test_delay.py
+++ b/tests/test_delay.py
@@ -14,3 +14,7 @@ class DelayTest(unittest.TestCase):
     def test_cancelled(self):
         self.assertTrue(is_cancelled("Cancelled due to fog"))
         self.assertFalse(is_cancelled("on time"))
+
+    def test_annulled(self):
+        self.assertTrue(is_cancelled("Annulled due to storm"))
+        self.assertFalse(is_cancelled("Late, fee annulled"))
```