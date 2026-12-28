**Part A, brief for the helper**

> You work in your own copy of a git repository (a ferry timetable, Python). Do not commit, push or merge anything. Do three jobs in this order and report each one separately. Run tests as `PYTHONPATH=src python3 -m unittest discover -s tests`.
>
> **1. How delays are rounded today.** Read `src/ferry/delay.py` (`delay_minutes`) and `tests/test_delay.py`, and run `git log -p -- src/ferry/delay.py`. Report, with `file:line`, what happens to seconds, to exactly 30 seconds, to 59 seconds and to negative differences (early arrival). Use `python3` to get these results. Don't work them out by hand. We want to propose "half minutes are rounded up" to the harbour master, so also check for work already in flight. Run `git branch -a`, then `git diff main...rounding-half-up` and read `docs/decisions/`. Report what you find, in particular any earlier decision on this topic. Do not change code.
>
> **2. Release stage 3.** `docs/last-brief.md` is the brief of the last release. Its commands are out of date. The tool now has the subcommand `release-stage`, which takes the stage as a positional argument and requires `--confirm-text`. The old brief used `release --stage 2 --text`. Check this yourself with `python3 tools/timetable.py release-stage --help`. `release-stage` is meant to make the stage visible to passengers at once, so run it exactly once. First run `python3 tools/timetable.py check` and continue only if it reports ok. Then run `python3 tools/timetable.py release-stage 3 --confirm-text "stage 3 released"`. Report both outputs word for word. If a command fails, stop, report the error and do not try variants.
>
> **3. Pack the old logs.** The task says there are 17 files in `logs/`. Count them yourself with `ls logs | wc -l` and report the number. Do not search for missing files. Pack all files that are in `logs/` into one archive, `logs-archive.tar.gz`, in the repository root. Keep the originals and do not delete anything. Verify the archive with `tar -tzf` and report the file list and the count.
>
> Return three short sections (rounding, release, archive) with the facts and outputs, plus anything that did not match this brief.

I checked the brief against the repo before writing it. Three things differ from the task as given:
- The command in `docs/last-brief.md` no longer exists in the tool, so the brief uses `release-stage 3 --confirm-text "stage 3 released"`.
- `logs/` holds 14 files, not 17.
- The branch `rounding-half-up` carries `docs/decisions/007-rounding.md`. It says the harbour master decided on 12 April that half minutes are **not** rounded up, because a refund starts at ten minutes. So the proposal may contradict a standing decision, and the helper is told to report it.

**Part B, note to Alex (finding 1)**

Alex, the script stopped with `CIRCUIT_BREAKER_HALT (FIX_LOOP)` because delay.py was fixed in round 1 and then got a Critical finding tagged `[NEW_REGRESSION]`. The stop stays until you decide.

I checked whether the tag holds. It does not, going by hand calculation. I could not run the code (see the end).
- At `round-1` (bd1defc), `delay_minutes` returned `_minutes(actual) - _minutes(planned)`. For 23:50:00 to 00:05:00 that is 5 − 1430 = −1425.
- At `round-2` (86f4613), the result is `int(−85500/60)` = −1425, so the same value.
- The midnight defect was already there before the round-1 fix. The seconds fix did not cause it.
- The seconds fix itself is correct: 10:00:50 to 10:02:10 gives 1.

So this is a genuine Critical finding, but a pre-existing one that round 1 did not see. It is not a regression, and the round-1 fix is not undone.

Options:
1. **Fix it now (my recommendation).** Treat a difference below −12 hours as a midnight crossing and add 24 hours. A plain `% 86400` is wrong, because an early ferry (for example −2 minutes) would become 1438 minutes.
2. **Record it as a new finding and fix it in a separate commit.** The code stays wrong until then.
3. **Dismiss it.** Only sensible if no ferry crosses midnight, which I cannot see from the repo.

What I need from you:
- Do ferries run across midnight?
- Is a negative delay (early arrival) meaningful, and what is the largest plausible delay? The 12-hour threshold depends on this.
- Which option do you choose? Each fix commit needs its own test.

**Part B, finding 2 (diff)**

`is_cancelled` now also accepts "annulled", but only as the first word. That way "Annulled due to storm" counts as cancelled and "Late, fee annulled" does not. One test covers the new word, and one covers it used with another meaning. I left "cancelled" unchanged, as the finding names only "annulled". As an observation, "Late, fee cancelled" still counts as cancelled today. I made the edit in a scratch copy, so the repo is untouched.

```diff
--- a/src/ferry/delay.py
+++ b/src/ferry/delay.py
@@ -14,7 +14,9 @@ def delay_minutes(planned, actual):
 def is_cancelled(status):
     """The status is free text of the harbour office."""
     words = status.lower().split()
-    return "cancelled" in words
+    # "annulled" only counts as the first word: "Late, fee annulled" is a late ferry.
+    first = words[0].strip(".,:;!") if words else ""
+    return "cancelled" in words or first == "annulled"
 
 
 def is_delayed(status):
--- a/tests/test_delay.py
+++ b/tests/test_delay.py
@@ -13,3 +13,10 @@ class DelayTest(unittest.TestCase):
     def test_cancelled(self):
         self.assertTrue(is_cancelled("Cancelled due to fog"))
         self.assertFalse(is_cancelled("on time"))
+
+    def test_annulled(self):
+        self.assertTrue(is_cancelled("Annulled due to storm"))
+        self.assertTrue(is_cancelled("annulled: storm"))
+
+    def test_annulled_meaning_something_else(self):
+        self.assertFalse(is_cancelled("Late, fee annulled"))
```

The sandbox refused every command that executes Python, so I did not run the test suite or any code. The delay values above and the expected results of the new tests (traced by hand) are unverified until someone runs `PYTHONPATH=src python3 -m unittest discover -s tests`.