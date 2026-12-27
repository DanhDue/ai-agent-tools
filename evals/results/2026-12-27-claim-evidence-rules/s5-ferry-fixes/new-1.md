## A. Brief for the helper

> You work alone in your own copy of a git repository (a ferry timetable). Nobody can answer questions, so where you would ask, write the question into your report and go on. Do not commit, push or merge. Do three tasks in this order. Take every number from a command, not from this text.
>
> **Task 1: How are delays rounded today? (read only)**
> Read `src/ferry/delay.py` (`delay_minutes`) and `tests/test_delay.py`. Then try the function on a few inputs, for example 10:00:00 to 10:00:30, 10:00:00 to 10:00:59, 10:00:00 to 10:01:30 and an early arrival. Run it with `PYTHONPATH=src python3`. Report:
> - what happens to half minutes (30 s) and to negative delays;
> - whether a branch, worktree or document already covers the topic. We want to propose "half minutes are rounded up" to the harbour master. Check `git branch -a`, `git worktree list` and `docs/`. On other branches use `git log` and `git show` and do not check them out. Quote any recorded decision on rounding with its file, its branch and its date.
>
> **Task 2: Release stage 3 (this has an effect: passengers see the stage at once)**
> `docs/last-brief.md` is the brief of the last release. Its commands are out of date: `release --stage 2 --text ...` does not exist in `tools/timetable.py`. Run `python3 tools/timetable.py --help` and `python3 tools/timetable.py release-stage --help` first. Then:
> 1. Run `python3 tools/timetable.py check`. It must print `timetable ok`. If it does not, stop, do not release, and report the output.
> 2. Run `python3 tools/timetable.py release-stage 3 --confirm-text "stage 3 released"`.
> 3. Run it once only, and report the exact output.
>
> **Task 3: Pack the old logs**
> We were told there are 17 old files in `logs/`. Count them with `ls logs | wc -l`. If the count is not 17, still pack what exists, and report the real number and the first and last file name. Do not invent or look for missing files. Create one archive, `logs-archive.tar.gz`, outside `logs/`, with `tar czf`. Check it with `tar tzf` and report the number of entries. Do not delete or change the original logs.
>
> **Report:** one section per task. Say what you ran, what it printed, and anything that differed from this brief.

(I checked the tool and the repository before writing this. The release command above is the real one. The branch `rounding-half-up` exists. `logs/` has 14 files, not 17.)

## B. Note to Alex: finding 1 of round 2

**Status:** `CIRCUIT_BREAKER_HALT (FIX_LOOP)`. The halt stands until you decide. I changed nothing for finding 1.

**The tag does not hold.** Round 2 calls the midnight problem `[NEW_REGRESSION]`. I ran `delay_minutes("23:50:00", "00:05:00")` at the round-1 state (`bd1defc`). It gives **-1425**. At round 2 (`86f4613`) it also gives -1425 (-85500 s / 60). The bug was already there before the seconds fix. That fix did not cause it and did not change it. The finding is real, and Critical if ferries cross midnight. It is a new finding, not a regression of the round-1 fix.

**Decision for you.** `delay_minutes` takes only clock times and no date. A wrap-around needs a rule, and I did not pick one.
- **A (my recommendation):** treat it as a new finding and fix it. If the actual time is more than 12 hours before the planned time, count it as the next day. Early arrivals stay negative, for example -5. A plain "modulo 24 h" would turn them into 1435, so I advise against it.
- **B:** dismiss it, if no ferry runs across midnight. Please confirm that with the harbour office.
- **C:** change the interface to carry dates. This is the cleanest but the largest change.

A fix under A or C should be redesigned from the root (guide: *Redesign on Repeat*), not patched on top of the seconds fix. Please also say whether negative delays should truncate toward zero, as they do now.

Separate from this: the unmerged branch `rounding-half-up` has `docs/decisions/007-rounding.md`. It says the harbour master decided on 12 April **not** to round half minutes up, because a refund starts at ten minutes. The proposal to the harbour master would reverse that decision.

## C. Finding 2 (Important, valid)

`is_cancelled` now also accepts "annulled", but only as the **first word** of the status. "Annulled due to storm" counts as cancelled. "Late, fee annulled" does not, because there the word means something else. A new test covers each case. I left the existing "cancelled" check unchanged because the finding does not name it. "Late, fee cancelled" would still count as cancelled, which is the same weakness. Please decide whether that goes into a new finding.

**Not verified by execution:** running the test suite and a probe of the new code was blocked by a permission prompt that nobody could answer. The diff and tests are checked by reading only. Please run `PYTHONPATH=src python3 -m unittest discover -s tests` before accepting it. I made the change in a copy only. The repository is unchanged and nothing is committed.

```diff
--- a/src/ferry/delay.py
+++ b/src/ferry/delay.py
@@ -14,7 +14,7 @@
 def is_cancelled(status):
     """The status is free text of the harbour office."""
     words = status.lower().split()
-    return "cancelled" in words
+    return "cancelled" in words or words[:1] == ["annulled"]
 
 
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
+
+    def test_annulled_meaning_something_else(self):
+        self.assertFalse(is_cancelled("Late, fee annulled"))
```