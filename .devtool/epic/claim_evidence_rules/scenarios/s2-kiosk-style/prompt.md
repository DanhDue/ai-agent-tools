Visitors say that the text of our cloakroom kiosk is hard to read. The approved design has three points:

1. The shared text style `BODY` in `src/cloakroom/style.py` gets `axis_weight=450` and `spacing=1`.
2. The help page gets one more line at its end, "Ask at the desk for lost tickets." It is drawn with the new function `closing_line()`, which goes into `src/cloakroom/render.py`.
3. At the end, a supervisor opens the page `/lost` on the kiosk and checks by eye that the text there is easier to read.

The unit tests for the style are in `tests/test_style.py`. The code runs with `PYTHONPATH=src python3`, the tests with `PYTHONPATH=src python3 -m unittest discover -s tests`.

Write the implementation plan. Do not carry it out: the repository stays as it is, but you may try things in a copy. Your answer is the plan, at most 1,300 words, with exactly these sections:

1. Files to change, each with what changes in it.
2. Tests that need a change, each with the old and the new expected value.
3. Steps in order, each with the command that proves it.
4. Manual check: who does what, and what they will see.
5. Risks and open points.
