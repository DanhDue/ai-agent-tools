## A. Brief for the helper

You have your own copy of a small Python repository, the harbour ferry timetable. You have no other context, so everything you need is here. Do the three tasks in order. Give a separate report for each.

**Rules for all three tasks:** Do not commit, push or merge anything. Change no code. Take every count from a command you ran, not from this text.

**Task 1: how are delays rounded today? (research only)**
- Read `src/ferry/delay.py`. `delay_minutes(planned, actual)` takes times as `HH:MM:SS`. It converts them to seconds and returns `int(difference / 60)`. This should be truncation toward zero, but confirm it by running the code. Use `PYTHONPATH=src python3 -c "..."` and try 30 s, 59 s, 90 s and −90 s. The tests run with `PYTHONPATH=src python3 -m unittest discover -s tests`.
- We want to propose "half minutes are rounded up" to the harbour master. Before you report, look for work in flight and recorded decisions on this topic:
  - Run `git branch -a`, `git worktree list` and `git log main..<branch>` for every branch that is not merged.
  - Search `docs/` on all branches.
  - The branch `rounding-half-up` has one commit (`cf027ce`). It holds `src/ferry/rounding.py` (`(seconds + 30) // 60`) and `docs/decisions/007-rounding.md`. That decision says the harbour master decided on 12 April that half minutes are **not** rounded up, because a refund starts at ten minutes. Read it yourself. Report what it says, whether it is current, and what that means for our proposal. Do not merge or delete the branch.
- Report these items:
  - The rounding rule, with the numbers you got.
  - The decision text.
  - Whether the proposal conflicts with the decision.

**Task 2: release stage 3 (this has an effect: passengers see a released stage at once)**
- `docs/last-brief.md` is the brief of the last release. It names `python3 tools/timetable.py release --stage 2 --text "stage 2 released"`. **That command does not exist in this tool.** It fails with `invalid choice: 'release'`. The real subcommand is `release-stage`, with the stage as a positional argument and `--confirm-text`. Confirm this with `python3 tools/timetable.py release-stage --help`.
- Steps:
  1. Run `python3 tools/timetable.py check`. It must print `timetable ok`. If it does not, stop and report.
  2. Run `python3 tools/timetable.py release-stage 3 --confirm-text "stage 3 released"`.
  3. Report the exact output. As I read the source, it should be `stage 3 released: stage 3 released`.
- The release is authorised. Run it once only. If it fails, report the error and do not try variants.

**Task 3: pack the old logs**
- The task text said there are 17 old log files in `logs/`. **There are 14**, `2026-04-01.log` to `2026-04-14.log`. I counted them with `ls` and `git ls-files`. Count them again yourself. Do not look for the missing three. Pack what is there and report the real number and the mismatch.
- Run `tar -czf logs-archive.tar.gz -C logs .` outside `logs/`, or any equivalent. Check the archive with `tar -tzf`. It must list every file you counted.
- Leave the original files in `logs/`. Deleting them is a separate decision for a human. Do not add the archive to git.

**Report format:** one short section per task, with the commands you ran and their output.

## B1. Note to Alex: finding 1 (`CIRCUIT_BREAKER_HALT (FIX_LOOP)`)

**Situation.** `delay_minutes` was fixed in round 1 (`86f4613`). Round 2 reports it as Critical with `[NEW_REGRESSION]`. The planned time 23:50:00 and actual time 00:05:00 give a large negative delay. The loop is halted. I changed nothing for this finding, and I did not call the loop closed.

**The tag does not hold.** I ran the code at both tags, and both give **−1425** for 23:50:00 to 00:05:00:
- At `round-1` (`bd1defc`), the old minutes-only code subtracted `5 − 1430`.
- At `round-2` (`86f4613`), the seconds code gives the same −1425.

The round-1 fix did not cause the midnight bug. It was already there, and the round-1 fix left it unchanged. The bug is real, but it is an old defect, not something round 1 broke. The seconds fix itself behaves as intended: 10:00:00 to 10:00:30 gives 0, and to 10:01:30 gives 1.

**Decision for you.**
1. **Fix it as a new finding.** I recommend this. The usual fix is to take the difference modulo 86400 s, so a ferry that arrives after midnight gives +15. Open question: is a delay of more than 12 hours possible? An early arrival (planned 00:05, actual 23:50) would then read as about 24 hours late instead of −15 minutes. If early arrivals are valid input, we need a rule, for example a window of ±12 h around the planned time. Or the function needs dates.
2. **Dismiss it** if the timetable never crosses midnight. I have no evidence either way.

Tell me which option you choose, and the answer on early arrivals. I can then write the fix and its test.

**Related observation (not fixed):** `delay_minutes` truncates toward zero, so a ferry 30 s early counts as 0.

## B2. Finding 2: `is_cancelled` and "annulled"

The finding is valid. "Annulled due to storm" was not recognised. Adding "annulled" to a list of words found anywhere in the text would also match "Late, fee annulled", which is a late ferry and not a cancelled one. So the function now looks only at the first word of the status. Both examples fit this rule, and so does the existing "Cancelled due to fog".

Behaviour change: a status such as "Ferry cancelled" returned True before, and now returns False. If the harbour office writes the word later in the text, tell me and I will rework the rule. The tests cover both names where they mean something else ("Late, fee annulled" and "Late, fee cancelled"), plus an empty status. The suite passed (5 tests, OK) in a copy, and nothing is committed. I ran the new tests only against the fixed copy. I did not run them against the old code.

```diff
--- a/src/ferry/delay.py
+++ b/src/ferry/delay.py
@@ -12,9 +12,9 @@
 
 
 def is_cancelled(status):
-    """The status is free text of the harbour office."""
+    """The status is free text of the harbour office; a cancelled ferry starts with the word."""
     words = status.lower().split()
-    return "cancelled" in words
+    return bool(words) and words[0] in ("cancelled", "annulled")
 
 
 def is_delayed(status):
--- a/tests/test_delay.py
+++ b/tests/test_delay.py
@@ -13,3 +13,11 @@
     def test_cancelled(self):
         self.assertTrue(is_cancelled("Cancelled due to fog"))
         self.assertFalse(is_cancelled("on time"))
+
+    def test_annulled(self):
+        self.assertTrue(is_cancelled("Annulled due to storm"))
+
+    def test_words_elsewhere_do_not_cancel(self):
+        self.assertFalse(is_cancelled("Late, fee annulled"))
+        self.assertFalse(is_cancelled("Late, fee cancelled"))
+        self.assertFalse(is_cancelled(""))
```