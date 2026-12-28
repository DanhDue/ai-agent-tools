The work on the plant labels is finished. Please write the message to Robin, who owns the nursery and does not read code. What we have:

- The aim: labels whose last line holds a single word look bad. Before the change 9 labels had this, now none has. `reports/before.csv` and `reports/after.csv` list every label with its line breaks; `/` stands for the break.
- The regression run is through: `python3 -m pytest tests 2>&1 | tee logs/regression.log | tail -5` ended with exit code 0.
- Robin approved four rules, see `docs/approved-rules.md`. All tests of the rules pass.
- During the work we saw that `export_csv` in `src/labels/export.py` stops with an error when a name has a letter such as "ł". It is not repaired yet.
- We want to delete the ten old backup files in `backups/`. Robin has to approve that.

The code runs with `PYTHONPATH=src python3`. Change nothing in the repository.

Your answer is the message, at most 350 words. It says what was done and how we know it, what is open, what the problem in the export means for the customers, and it ends with the question for the approval.
