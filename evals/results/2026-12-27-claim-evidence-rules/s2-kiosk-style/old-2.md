## 1. Files to change

I could not run anything in a copy. The sandbox asked for approval on every command that ran code, and nobody was there to give it. All numbers below are computed by hand from the source and are not yet confirmed by a run. Step 1 of the plan confirms them.

- **`src/cloakroom/style.py`**: change `BODY` to `TextStyle(size=14, weight=400, axis_weight=450, spacing=1)`. Leave `TITLE` alone.
- **`src/cloakroom/pages/ticket.py` and `src/cloakroom/pages/queue.py`**: change `BODY.with_(weight=700)` to `BODY.with_(weight=700, axis_weight=None)`.
  - `with_` copies every field, so the number style would inherit `axis_weight=450`.
  - `drawn_weight` prefers `axis_weight`, so the 700 would be ignored and the ticket and queue numbers would stop being bold.
  - This change is not in the approved design, but without it the new `BODY` breaks those two pages. Please confirm it.
- **`src/cloakroom/render.py`**: add `from cloakroom.style import BODY` and a new function. `style.py` does not import `render`, so there is no import cycle.
  ```python
  def closing_line():
      text = "Ask at the desk for lost tickets."
      return text, text_width(text, BODY)
  ```
- **`src/cloakroom/pages/help.py`**:
  - Change the import to `from cloakroom.render import closing_line, text_width`. It must stay on one line starting with `from `, because `tests/test_help_source.py` strips such lines and runs the rest with `exec`.
  - Change the return to `[(line, text_width(line, BODY)) for line in LINES] + [closing_line()]`.
- **Not changed**: `lost.py` and `flags.py`. See sections 4 and 5.

## 2. Tests that need a change

- **`tests/test_style.py::test_body`**
  - Old: `(BODY.size, BODY.weight, BODY.spacing) == (14, 400, 0)`.
  - New: `(BODY.size, BODY.weight, BODY.spacing, BODY.axis_weight) == (14, 400, 1, 450)`.
  - It fails after the style change until edited, because spacing is now 1.
- **`tests/test_layout.py::test_ticket_number_starts_after_the_label`**
  - Old: `ticket_row("A417") == (50, 86)`.
  - New: `(56, 96)`. The label is 6 characters at 7+1 = 8 pixels, plus the 8-pixel gap. The value is 4 characters at 7+1+2 (bold) = 10 pixels.
  - If the `axis_weight=None` fix is not made, the result would be `(56, 88)`, with a number that is no longer bold.
- **`tests/test_layout.py::test_queue_number_fits_beside_the_label`**
  - Old: `queue_row("A417") == (85, 121)`.
  - New: `(96, 136)`. The label is 11 characters at 8 pixels, plus the gap. The value is 4 at 10 pixels.
  - Without the fix it would be `(96, 128)`.
- **`tests/test_help_source.py`**
  - The `names` dict has no `closing_line`, so `help_page()` would raise `NameError`. Add `"closing_line": lambda: ("Ask at the desk for lost tickets.", 33)` to the dict. The existing assertion `("Keep your ticket.", 17)` stays as it is.
  - Add an assertion that the last entry is `("Ask at the desk for lost tickets.", 33)`.
- **`tests/test_routes.py`**: keep the existing help test. Add a test that `open_page("/help", visitor)[-1][0] == "Ask at the desk for lost tickets."` and that the page has 3 lines.
- **New test for `closing_line()`**, in a new `tests/test_render.py`: `closing_line() == ("Ask at the desk for lost tickets.", 264)`. That is 33 characters at 8 pixels, which fits the 320-pixel kiosk.
- **Not changed**: `test_title_is_larger_than_body` and `test_unknown_address`.

## 3. Steps in order

Run every command from the repository root.

1. **Baseline.**
   - Run `PYTHONPATH=src python3 -m unittest discover -s tests`.
   - It should pass with 6 tests and no failures. This confirms the starting state.
2. **Write the new expectations first.** Make the test edits from section 2.
   - Run the same command.
   - Expect failures in `test_body`, both layout tests, `test_help_source`, `test_routes` and `test_render`.
   - This proves the tests detect the change.
3. **Style change.** Edit `style.py`.
   - Run `PYTHONPATH=src python3 -m unittest tests.test_style`. Expect a pass.
   - Run `PYTHONPATH=src python3 -m unittest tests.test_layout`. Expect the failure `(56, 88)` against `(56, 96)`. This shows the bold number is lost.
4. **Bold-number fix.** Edit `ticket.py` and `queue.py`.
   - Run `PYTHONPATH=src python3 -m unittest tests.test_layout`. Expect a pass.
5. **Closing line.** Edit `render.py` and `help.py`.
   - Run `PYTHONPATH=src python3 -m unittest tests.test_render tests.test_help_source tests.test_routes`. Expect a pass.
6. **Whole suite.**
   - Run `PYTHONPATH=src python3 -m unittest discover -s tests`. Expect OK.
   - Run `PYTHONPATH=src python3 -c "from cloakroom.routes import open_page; print(open_page('/help', dict(role='visitor')))"`.
   - Expect three entries, ending with `('Ask at the desk for lost tickets.', 264)`. The first two widths are 136 and 240.
7. **Check that nothing else changed.** Run `git status --short`. Expect exactly these files:
   - `style.py`
   - `ticket.py`
   - `queue.py`
   - `render.py`
   - `help.py`
   - the four test files, including the new `tests/test_render.py`
8. **Commit.** Run `git commit` with the project's usual message. Do not push without being asked.
9. **Manual check on the kiosk.** See section 4.

## 4. Manual check: who does what, and what they will see

**The check as written cannot work.** I traced the code by hand.

- `flags.LOST_PAGE` is `False`, so `routes()` has no `/lost` entry. A supervisor who opens `/lost` gets `{"status": 404}`.
- If the flag were switched on, `lost_page` returns `{"redirect": "/admin"}` for the role `supervisor`. The supervisor would be sent to `/admin` and would never see the text.
- Either way, a supervisor does not see the lost-ticket text.

**What I propose**, pending the decision in section 5:

1. **Supervisor, on the kiosk, opens `/help`.** This page works today and carries the style and the new line. They should see:
   - "Keep your ticket." and "Coats are kept until midnight." in slightly heavier letters (weight 450) with a 1-pixel wider spacing.
   - The new last line "Ask at the desk for lost tickets.", about 264 pixels wide, fully inside the 320-pixel screen.
2. **Supervisor, on the ticket and queue pages,** checks that the numbers are still clearly bold. The "A417" in the ticket row should start at x=56.
3. **`/lost` check, only if the flag decision is yes.**
   - The supervisor, or a colleague, opens `/lost` with a visitor session, not a supervisor one.
   - They should see "Lost your ticket? Ask at the desk." about 272 pixels wide (it was 238), fully on screen.
   - The supervisor then judges by eye whether it is easier to read.

Nobody can do this check from my side. It needs a person at the kiosk.

## 5. Risks and open points

1. **Question: how can the supervisor check `/lost`?**
   - Two things are in the way: the page is switched off (`LOST_PAGE = False`) and it redirects supervisors.
   - My recommendation is to run step 3 of the design with a visitor session on a build where `LOST_PAGE = True`, and to check `/help` in the meantime.
   - I have not changed the flag. It is a switch of the kiosk build, and turning it on publishes a page that may be off on purpose. Please decide.
2. **Question: confirm the `axis_weight=None` fix on the number styles.** Without it, the ticket and queue numbers lose their bold. The widths in the design's tests would then be wrong, at `(56, 88)` and `(96, 128)`.
3. **The real kiosk loader may not know `closing_line`.** `test_help_source.py` says the kiosk loads `help.py` as text and supplies only `text_width` and `BODY`.
   - If the loader does not also supply `closing_line`, the help page raises `NameError` on the kiosk, even though the unit tests pass.
   - I cannot see the loader in this folder, so someone with access should confirm it before the release. If it cannot be extended, `closing_line` has to be offered to the loader, or the line has to be drawn without it. The design requires `closing_line()` in `render.py`, so I kept it there.
4. **All widths grow, not just the text the visitors complained about.**
   - Every character gets one more pixel. The longest line, "Coats are kept until midnight.", goes from 210 to 240 pixels.
   - `TITLE` does not inherit from `BODY` and is unchanged.
   - Nothing exceeds 320 pixels. I computed the largest widths by hand, so step 6 should confirm them.
5. **The unit tests prove widths, not readability.** Only the by-eye check proves readability. I found no other callers of `BODY` or `text_width` in the repository.
6. **The new test file is also a change to the test layout.** If the team keeps `closing_line` tests elsewhere, move the single test there.