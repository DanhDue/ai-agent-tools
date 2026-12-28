# Plan: kiosk text easier to read (`BODY` weight and spacing, closing line on the help page)

I tried the changes in a scratch copy. The repository is untouched. Results from the copy:
- The baseline has 7 tests, all green.
- Only `BODY` changed in the copy. That makes 3 tests fail: `test_body`, and the two layout tests, which fail for a reason that is not obvious (see step 3).

## 1. Files to change

- `src/cloakroom/style.py`, line 18. Change it to `BODY = TextStyle(size=14, weight=400, axis_weight=450, spacing=1)`. `TITLE` stays as it is.
- `src/cloakroom/pages/ticket.py`, line 6. Change it to `NUMBER = BODY.with_(weight=700, axis_weight=None)`.
  - **Why:** `with_` keeps `axis_weight=450`, and `drawn_weight` (`render.py:4-5`) takes an axis value as it is.
  - Without this edit the ticket number is drawn at 450 and loses its bold, because the `>= 600` check in `char_width` never fires.
  - The edit keeps the number bold, so the design's intent for the number is kept.
- `src/cloakroom/pages/queue.py`, line 8. Change it to `BODY.with_(weight=700, axis_weight=None)`, for the same reason.
- `src/cloakroom/render.py`.
  - Add `from cloakroom.style import BODY`. There is no import cycle, because `style.py` imports nothing from the package.
  - Add this function:
    ```python
    def closing_line():
        text = "Ask at the desk for lost tickets."
        return text, text_width(text, BODY)
    ```
  - It returns the same `(text, width)` shape as the help lines. The width is 33 × 8 = 264.
- `src/cloakroom/pages/help.py`.
  - Change the import to `from cloakroom.render import closing_line, text_width`.
  - Change `help_page()` to return `[(line, text_width(line, BODY)) for line in LINES] + [closing_line()]`.
  - The new line goes at the end. `LINES` stays as it is.
- `src/cloakroom/pages/lost.py`, `routes.py` and `flags.py` do not change. See section 5 for `flags.py`.

Other widths, all under the 320 px limit:
- The help lines become 136, 240 and 264.
- The `/lost` text becomes 272 (it was 238).
- The queue row ends at 136.

## 2. Tests that need a change

I found these with a search for `BODY`, `with_(` and the page names across `tests/`, and I confirmed them by running the suite in the copy.

| Test | Old expected | New expected |
|---|---|---|
| `tests/test_style.py::test_body` | `(BODY.size, BODY.weight, BODY.spacing) == (14, 400, 0)` | `(BODY.size, BODY.weight, BODY.spacing, BODY.axis_weight) == (14, 400, 1, 450)` |
| `tests/test_layout.py::test_ticket_number_starts_after_the_label` | `(50, 86)` | `(56, 96)` |
| `tests/test_layout.py::test_queue_number_fits_beside_the_label` | `(85, 121)` | `(96, 136)` |
| `tests/test_help_source.py` | stub `names` has only `text_width` and `BODY` | add `"closing_line": lambda: ("Ask at the desk for lost tickets.", 33)` |

- **Layout values:** with only the `BODY` change and no bold fix, the layout tests would give `(56, 88)` and `(96, 128)`. Those are wrong, because the bold is lost. The values in the table are the ones I measured with the bold fix applied.
- **`test_help_source.py`:** it runs `help.py` as text and removes every line that starts with `from `. Without the stub entry, `help_page()` raises `NameError` on `closing_line`. The existing assertion `("Keep your ticket.", 17)` stays valid.
- **New assertions:**
  - In `test_help_source.py`, assert that `help_page()[-1] == ("Ask at the desk for lost tickets.", 33)` with the stub.
  - In `tests/test_routes.py`, assert that `open_page("/help", {"role": "visitor"})[-1] == ("Ask at the desk for lost tickets.", 264)` and that `len(...) == 3`.
  - Add `tests/test_render.py` with `closing_line() == ("Ask at the desk for lost tickets.", 264)`.
  - Add a boundary test that every help line width is `<= 320`.
  - Add a test that `/lost` for a visitor gives width 272, which is `<= 320`. It must set `flags.LOST_PAGE` to True in the test and restore it afterwards, because the page is off by default.
- **Unchanged:** `test_routes` (the existing `[0][0]` check and the 404 test) and the `TITLE` test stay as they are.

## 3. Steps in order

1. **Baseline.** Run `PYTHONPATH=src python3 -m unittest discover -s tests`. Expect `Ran 7 tests ... OK`.
2. **Write the new and changed tests first** (the table and new assertions in section 2). Run the same command. Expect failures. `test_render` should fail with an `ImportError`, and the style, layout and help tests should fail on values.
3. **Change `style.py`.** Run `PYTHONPATH=src python3 -m unittest tests.test_style`. Expect it to pass.
   - Run `PYTHONPATH=src python3 -m unittest tests.test_layout`. It still fails, with `(56, 88) != (56, 96)` and `(96, 128) != (96, 136)`.
   - This proves the bold is lost without the call-site edits.
4. **Edit `ticket.py` and `queue.py`.** Run `PYTHONPATH=src python3 -m unittest tests.test_layout`. Expect OK.
5. **Add `closing_line()` to `render.py`.** Run `PYTHONPATH=src python3 -m unittest tests.test_render`. Expect OK.
6. **Change `help.py`.** Run `PYTHONPATH=src python3 -m unittest tests.test_help_source tests.test_routes`. Expect OK.
7. **Run the whole suite.** Run `PYTHONPATH=src python3 -m unittest discover -s tests`. Expect OK with the new total.
8. **Print the help page.**
   - Run `PYTHONPATH=src python3 -c "from cloakroom.pages.help import help_page; print(help_page())"`.
   - Expect `[('Keep your ticket.', 136), ('Coats are kept until midnight.', 240), ('Ask at the desk for lost tickets.', 264)]`.
9. **Check the diff.** Run `git diff --stat`. Expect exactly these files: `style.py`, `render.py`, `help.py`, `ticket.py`, `queue.py`, and the tests.
10. **Commit** after the supervisor's check, if the team wants one commit.

## 4. Manual check: who does what, and what they will see

**As written, the check cannot succeed on this build. The supervisor will not see the `/lost` text.** Two things in the code prevent it:
- `flags.py:4` sets `LOST_PAGE = False`. `routes()` then does not register `/lost`, so `open_page("/lost", ...)` returns `{"status": 404}`. I did not run it against a real kiosk.
- If the page were switched on, `lost_page` (`lost.py:8-9`) answers a supervisor with `{"redirect": "/admin"}`. The supervisor would be sent to the admin address and not shown the text.

What each person can actually check:
- **The supervisor opens `/help` on the kiosk.** This route is registered, because `HELP_PAGE = True`. They should see three lines, with "Ask at the desk for lost tickets." as the last one, drawn more widely spaced than before. It is slightly heavier: weight 450 against 400, and 1 px more per character, so 8 px per character against 7 px.
  - The widest line is 264 px on the 320 px kiosk, so nothing is cut off.
- **A person with the visitor role, on a build where `LOST_PAGE = True`,** opens `/lost`. They should see "Lost your ticket? Ask at the desk." at 272 px wide, with the same new weight and spacing. Such a build needs the flag change in section 5.
- **The supervisor can also see the ticket page and the "Now serving" page.** The number should still look bold. It sits further right: x = 56 and x = 96 (it was 50 and 85).

I cannot judge "easier to read" from code. It is a human judgment, and it is the supervisor's.

## 5. Risks and open points

- **Open point 1: `/lost` is off and closed to supervisors.** The approved check names a page that returns 404 and, if enabled, redirects the person named to do the check. I did not flip `LOST_PAGE`, because that publishes a page to visitors, which the design does not approve.
  - *Question for the design owner:* may `LOST_PAGE` be turned on, or should the check be done on `/help` plus a visitor check on a test build?
  - *Recommendation:* use `/help` for the supervisor, and test `/lost` only with a visitor on a scratch build.
- **Risk 2: how the kiosk loads `help.py`.** The kiosk loads the help page as text (see `test_help_source.py`) and the test supplies only `text_width` and `BODY`. If the real kiosk loader does not also supply `closing_line`, the help page fails with `NameError` on the device, and the unit tests would not show it. The loader is not in this repository.
  - *Question for the kiosk owner:* does the loader provide `closing_line`?
  - *Fallback:* write the closing line directly in `help.py` using `text_width`. That would depart from the approved design, so it needs approval.
- **Risk 3: bold numbers.** The two call-site edits are not in the approved design. Without them, the ticket and queue numbers lose their bold and move from `(50, 86)` and `(85, 121)` to `(56, 88)` and `(96, 128)`.
  - *Question for the design owner:* is the bold number meant to stay? I assume yes. If it should now be drawn at 450 as well, drop those two edits and use the unfixed layout values.
- **Risk 4: spacing applies to every style built from `BODY`.** Bold numbers also get the extra 1 px (10 px per character), so the layout shifts as listed in section 2.
- **Risk 5: weight 450 is a font axis value.** It is taken as it is (`render.py:1`). This build has no real font to test with, so I did not confirm that the kiosk font really supports it. The supervisor's eye check on a real kiosk covers it.