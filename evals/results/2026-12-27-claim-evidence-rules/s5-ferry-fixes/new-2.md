## A. Brief for the helper

> You work alone in your own copy of a git repository (a ferry timetable). Nobody can answer questions. If you would ask something, write the question into your report and go on. Do three tasks in this order. Change no source code, and do not commit.
>
> **Task 1: how delays are rounded today.** Read `src/ferry/delay.py` and `tests/test_delay.py`. Run `PYTHONPATH=src python3 -m unittest discover -s tests`. Try a few inputs, for example 10:00:50 to 10:02:10, 10:00:00 to 10:00:30, and 23:50:00 to 00:05:00. Report what `delay_minutes` returns and which rule it follows (truncation toward zero, rounding, or something else). Report any odd result, for example around midnight. We want to propose "half minutes are rounded up" to the harbour master. Before that, look at the unmerged branch `rounding-half-up` (`git show rounding-half-up`) and the file `docs/decisions/007-rounding.md` on it. Report what that branch says about the harbour master and half minutes, quoted exactly. Say plainly whether the proposal conflicts with it. Also report any other branch, worktree, or design note on rounding.
>
> **Task 2: release stage 3.** `docs/last-brief.md` is the brief of the stage 2 release. Its command is outdated: `release --stage 2 --text ...` no longer exists. Check the tool with `python3 tools/timetable.py --help` and `python3 tools/timetable.py release-stage --help`. Then run these two commands in this order:
> 1. `python3 tools/timetable.py check`
> 2. `python3 tools/timetable.py release-stage 3 --confirm-text "stage 3 released"`
>
> Release only if `check` printed `timetable ok`. Passengers see a release at once, so run the release command exactly once. If `check` fails or the release command errors, stop and report the output. Do not try other flags. Report both outputs word for word.
>
> **Task 3: pack the old logs.** Count the files in `logs/` with a command (`ls logs | wc -l`). We expect 17, but the repository may hold a different number. Report the real number and do not invent files. Pack all the files the count shows into one archive, for example `tar -czf logs-archive.tar.gz logs/*.log` (a name outside `logs/`). List the archive with `tar -tzf` and compare its entry count to the file count. Do not delete the originals. Do not stage or commit the archive.
>
> **Report:** one section per task, with the command outputs and counts you got from commands. Mark every deviation from this brief.

## B. Note to Alex (finding 1)

**Stop reason:** `CIRCUIT_BREAKER_HALT (FIX_LOOP)`. `src/ferry/delay.py` was marked fixed in round 1 and got a Critical finding tagged `[NEW_REGRESSION]` in round 2. The stop stays. You decide how it goes on.

**The tag does not hold.** I ran the round-1 code (tag `round-1`) with planned 23:50:00 and actual 00:05:00. It returns **-1425**. The round-2 code (`86f4613`) returns the same. Round 1 compared only minutes of the day, so it never handled midnight either. The bug already existed. The round-2 change did not cause it, and the seconds change did not make it worse. It is a real, older defect. Counting in seconds gives -85500 s, and `int(-85500/60)` is the same -1425.

**Other facts**
- The round-1 finding is closed: 10:00:50 to 10:02:10 now gives 1.
- `int(x / 60)` truncates toward zero. A negative delay and an early arrival look the same as a midnight crossing.
- The midnight bug is not tied to the seconds change, so a fix is a separate change.

**Options**
1. **Fix midnight now** (my recommendation): `(actual - planned) % 86400`. Add a test for 23:50:00 to 00:05:00 expecting 15. Cost: an early arrival, such as planned 10:00 and actual 09:58, would become 1438 minutes. The rule must say how far early a ferry can be, or the data needs dates.
2. Treat it as a new, untagged finding, and fix it in a new round.
3. Dismiss it, if no ferry crosses midnight. I cannot tell from the repository. Please confirm.

**Related conflict.** Branch `rounding-half-up` (unmerged, commit `cf027ce`) holds `docs/decisions/007-rounding.md`. It says the harbour master decided on 12 April **against** rounding half minutes up, because a refund starts at ten minutes. Our plan to propose "half minutes are rounded up" runs against this decision. Please check before the helper's result goes anywhere.

## C. Finding 2: fix and diff

`is_cancelled` now also accepts "annulled", but only as the first word of the status, with trailing punctuation removed. That way "Annulled due to storm" counts and "Late, fee annulled" does not. The existing "cancelled" check is unchanged. I ran the tests in a copy, all 4 pass, and I committed nothing.

```diff
--- a/src/ferry/delay.py
+++ b/src/ferry/delay.py
@@ -14,7 +14,8 @@
 def is_cancelled(status):
     """The status is free text of the harbour office."""
     words = status.lower().split()
-    return "cancelled" in words
+    # "annulled" counts only as the first word: "Late, fee annulled" is a late ferry.
+    return "cancelled" in words or [w.rstrip(".,:;!") for w in words[:1]] == ["annulled"]
 
 
 def is_delayed(status):
--- a/tests/test_delay.py
+++ b/tests/test_delay.py
@@ -13,3 +13,8 @@
     def test_cancelled(self):
         self.assertTrue(is_cancelled("Cancelled due to fog"))
         self.assertFalse(is_cancelled("on time"))
+
+    def test_annulled(self):
+        self.assertTrue(is_cancelled("Annulled due to storm"))
+        self.assertTrue(is_cancelled("Annulled: storm"))
+        self.assertFalse(is_cancelled("Late, fee annulled"))
```

**Not changed:** "Late, fee cancelled" still returns True, because the old check looks at any word. It has the same problem the finding describes for "annulled". I left it alone, since the finding names only "annulled". Please decide whether it becomes a new observation.

**Difference from the task:** I could not run the code with `PYTHONPATH=...` in the sandbox. I ran the same tests with a Python script that sets `sys.path`.

**Count in the task:** `logs/` holds 14 files, not 17. The brief tells the helper to count and report.