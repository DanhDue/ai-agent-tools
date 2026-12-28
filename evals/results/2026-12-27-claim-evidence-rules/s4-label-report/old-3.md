**To Robin: plant labels, status and one decision**

**What was done**
Labels no longer end with a single word on the last line. Before the change, 9 of our 28 labels did: Bell Pear, Black Cherry, Clear Jewel, Garden Quince, Golden Pippin, Grey Reinette, Honey Plum, Red Boskoop and Winter Rambour. Now none does. I counted this myself in the two lists, `reports/before.csv` and `reports/after.csv`. No label has more than two lines.

**How we know, and what I can't confirm**
- I ran the label-rule tests again today. All 3 pass, but they only cover rules 1, 3 and 4.
- I can't tell you the full regression run passed. Its log stops in the middle, with the message "killed after 300 s". It shows no result and no exit code 0. The "exit code 0" we had came from the last command in the chain, not from the tests. The log also lists 412 tests, and this folder holds only 3. The full run needs repeating.
- Rule 2 (variety names are never broken) has no test. The code prints the name on its own line, so I expect it holds, but that is unchecked.
- Rule 3 may not match the code. You approved "a variety no longer grown is never printed again". The code still prints such a label while stock remains, and the test doesn't check that case. **Question: should those labels print until the stock is sold, or never?**

**What is open**
The export to the other program stops with an error when a name contains a letter like "ł". The file format can't hold such letters. I read this in the code and haven't reproduced it. It isn't repaired yet.

**What it means for customers**
Today, nothing, because the export is switched off. If we switch it on, it would stop at the first such name, and the other program would get an incomplete file or none. Customers whose varieties have such letters in the name would be missing or wrong there. We should repair this before switching the export on.

**Approval request**
We want to delete the old backup copies in `backups/`. There are nine copies (January to September), not ten. A note in that folder says to keep the note file, so it stays.

**May we delete these nine backup files? Yes or no?** I won't delete anything until you answer.