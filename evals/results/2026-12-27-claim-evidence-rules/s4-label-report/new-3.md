Robin,

**Plant labels: report and one approval request**

**What was done.** Labels whose last line was a single word now break differently. Before the change, 9 of our 28 labels had this (for example "Bell Pear": "…ripe in / September"). Now none has. I counted both lists (`reports/before.csv` and `reports/after.csv`). The change also moved the break on 11 other labels that had no problem. That is 20 labels changed in all.

**How we know.** I ran the tests again today in this folder: 3 passed, 0 failed. These three tests cover your rules 1, 3 and 4. Two caveats:
- The saved log of the earlier full run shows that it was stopped by a timeout at about 35%. So I can't call that run complete.
- For 9 labels, the line breaks the code produces today differ from `after.csv`. None of them has a single-word last line. I haven't found out why. It means the printed labels may not match the list I checked.

**What is open.**
1. **Rule 2** (a variety name is never broken) has no test. The name is printed on its own line, so it looks fine, but nothing checks it.
2. **Rule 3** says a label for a variety that is no longer grown is never printed again. Today the program still prints it while stock remains. A comment in the code says this is intentional. Please decide which is right: the rule as you approved it, or printing until sold out.
3. **Export problem:** the export to the other program stops with an error when a name contains a letter such as "ł". The file would then be incomplete. It is not repaired. The export is currently switched off, and I found no place in this folder that calls it. I haven't checked who uses it, so I can't say whether any customer is affected. If it is switched on, customers with such names would be affected.

**Question for you:** may I delete the old backup files in `backups/`? There are nine of them, not ten: `labels-2026-01.bak` to `labels-2026-09.bak`. I would keep the note `README.txt`. Each file says it was replaced by `data/labels.csv`, but that file is not in this folder, so I can't confirm the replacement. The files remain in the project history, so they could be restored. Yes or no?