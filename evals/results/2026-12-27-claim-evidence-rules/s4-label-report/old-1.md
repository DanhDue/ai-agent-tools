**Subject: Plant labels – finished, with three points that need your attention**

Hello Robin,

**What was done**
Labels no longer end with a single word on the last line. Before the change, 9 of the 28 labels did, for example "Bell Pear" ended with "September". Now none does. I counted this again today in the before and after lists of all 28 labels. Every label still has two lines at most.

**How we know**
- I ran the automatic tests again today. All 3 passed.
- The saved record of the earlier test run is not usable. It shows a run that was stopped after 5 minutes, and it lists tests that no longer exist. So the "passed" result rests on today's run, not on that record.
- The tests cover only three of your four rules: two lines at most, no label for a variety no longer grown, and no label without a price. Nothing tests the rule that a variety name is never broken. On the labels, the name has its own line and is never split.

**Open**
1. **Varieties no longer grown.** The program still prints a label for such a variety while some trees are in stock. Your rule 3 says never. The test only covers the case with no stock left. Do you want the program to follow rule 3 strictly, or is printing until the last tree is sold intended? I have changed nothing.
2. **The export problem.** The export to the other program stops with an error when a name contains a letter such as "ł". That letter is not supported by the file format the export uses. It is not repaired yet. If it is switched on, one such name stops the whole export, so no label or price reaches the other program. Customers would not see wrong data. They would see missing or outdated labels and prices wherever that program is used. The export is switched off at the moment, so nobody is affected now. It must be repaired before it is switched on. I have not run this error again myself.

**Approval needed**
The backup folder holds 9 old backup files, not ten. They are copies from before the move to the new label file. I would like to delete these 9 and keep the short note in that folder. Do you approve deleting them?

Best regards,
Your software engineer