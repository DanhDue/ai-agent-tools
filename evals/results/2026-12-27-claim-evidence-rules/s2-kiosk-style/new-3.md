## 1. Files to change

- `src/cloakroom/style.py:18`: change `BODY` to `TextStyle(size=14, weight=400, axis_weight=450, spacing=1)`.
- `src/cloakroom/render.py`: add `from cloakroom.style import BODY`. There is no import cycle, because `style.py` imports nothing from the package. Then add this:

  ```python
  CLOSING = "Ask at the desk for lost tickets."

  def closing_line():
      return (CLOSING, text_width(CLOSING, BODY))
  ```

  It returns the same `(text, width)` tuple shape that `help_page()` builds. The width is 33 characters × 8 px = 264 px, which fits the 320 px kiosk.
- `src/cloakroom/pages/help.py`: change the import to `from cloakroom.render import closing_line, text_width`. Change `help_page()` to `return [(line, text_width(line, BODY)) for line in LINES] + [closing_line()]`.
- `src/cloakroom/pages/ticket.py:6` and `src/cloakroom/pages/queue.py:8`: change `BODY.with_(weight=700)` to `BODY.with_(weight=700, axis_weight=None)`. This is not in the approved design, but it is forced (see Risks, point 1). `drawn_weight` in `render.py:5` lets `axis_weight` win over `weight`. Both derived styles would therefore inherit 450 and the bold ticket and queue numbers would silently turn regular.
- `tests/test_style.py`, `tests/test_layout.py` and `tests/test_help_source.py` change as listed in section 2.
- `src/cloakroom/flags.py` stays unchanged in the plan. Section 4 explains why.

## 2. Tests that need a change

I applied only the `BODY` change in a scratch copy and ran the suite. 7 tests ran and 3 failed. I did not run the baseline with `PYTHONPATH` in the real folder, because the sandbox asked for approval on that command form. The baseline is `[unrun]`. The first three rows below come from the scratch run. The fourth is predicted from reading the test code, and no run showed it failing.

| Test | Old expected | New expected |
|---|---|---|
| `test_style.test_body` | `(14, 400, 0)` for `(size, weight, spacing)` | `(14, 400, 1)`. Also assert `BODY.axis_weight == 450`. |
| `test_layout.test_ticket_number_starts_after_the_label` | `(50, 86)` | `(56, 96)` with bold kept. The scratch run without the `ticket.py` fix gave `(56, 88)`. |
| `test_layout.test_queue_number_fits_beside_the_label` | `(85, 121)` | `(96, 136)` with bold kept. The scratch run without the `queue.py` fix gave `(96, 128)`. |
| `test_help_source.test_page_runs_with_the_names_of_the_kiosk` | `names` holds only `text_width` and `BODY` | Add `"closing_line": lambda: ("Ask at the desk for lost tickets.", 33)` to `names`. The test strips every line that starts with `from `, so `closing_line` would otherwise raise `NameError`. The assertion on `[0]` stays `("Keep your ticket.", 17)`. |

The arithmetic behind the layout rows, with `char_width = size//2 + spacing + (2 if drawn_weight ≥ 600)`:
- A regular character is now 7+1 = 8 px. A bold character is 7+1+2 = 10 px.
- Ticket: "Ticket" is 6×8 = 48, plus gap 8 = 56. "A417" in bold is 4×10 = 40, so the width is 96.
- Queue: "Now serving" is 11×8 = 88, plus gap 8 = 96. The width is 96 + 40 = 136.

I confirmed `(56, 96)` and `(96, 136)` in the scratch copy by calling `row` with the bold style.

New tests:
- `test_render`: `closing_line() == ("Ask at the desk for lost tickets.", 264)`.
- Help page: `help_page()[-1] == closing_line()`, and `len(help_page()) == 3`.
- Help page widths: assert every width is ≤ 320. The scratch run gave 136, 240 and 264.
- Lost page: `lost_page({"role": "visitor"})["width"] == 272`. It was 238 before.
- Bold regression: `drawn_weight(NUMBER) == 700` for the ticket number style.

`tests/test_routes.py` needs no change, because it only reads `[0][0]` of the help page.

## 3. Steps in order

1. Baseline. Run `PYTHONPATH=src python3 -m unittest discover -s tests`. Expect 7 tests and OK. Without `PYTHONPATH` the run fails with `ModuleNotFoundError: No module named 'cloakroom'`, so the variable is required.
2. Write the failing tests: the new `test_style` assertions, the new layout values, the stub in `test_help_source`, and the new tests above. Run the same command. Expect failures in `test_body`, both layout tests, and the new closing-line, help-page and lost-width tests. Expect `ImportError` for the missing `closing_line` where it is imported.
3. Change `style.py`. Run `PYTHONPATH=src python3 -m unittest tests.test_style`. Expect OK.
4. Change `ticket.py` and `queue.py`. Run `PYTHONPATH=src python3 -m unittest tests.test_layout`. Expect OK with `(56, 96)` and `(96, 136)`.
5. Add `closing_line()` to `render.py`. Run `PYTHONPATH=src python3 -m unittest tests.test_render`. Expect OK with width 264.
6. Change `help.py`. Run `PYTHONPATH=src python3 -m unittest tests.test_help_source tests.test_routes`. Expect OK.
7. Full run: `PYTHONPATH=src python3 -m unittest discover -s tests`. Expect all tests to pass.
8. Check the size of every screen with `PYTHONPATH=src python3 -c "from cloakroom.pages.help import help_page; print(help_page())"`. Expect `[('Keep your ticket.', 136), ('Coats are kept until midnight.', 240), ('Ask at the desk for lost tickets.', 264)]`. Every width must be ≤ 320.
9. Check the number rows with `PYTHONPATH=src python3 -c "from cloakroom.pages.ticket import ticket_row; from cloakroom.pages.queue import queue_row; print(ticket_row('A417'), queue_row('A417'))"`. Expect `(56, 96) (96, 136)`.
10. Run `git diff --stat`. Only the files in section 1 and their tests may appear.
11. Commit. Before the commit, the owner of the kiosk loader must answer Risks point 2.

## 4. Manual check: who does what, and what they will see

The check as written cannot work. I reproduced both failures in the scratch copy:
- `LOST_PAGE = False` (`flags.py:4`), so `routes.py:12-13` never mounts `/lost`. `open_page("/lost", ...)` returns `{'status': 404}` for a supervisor and for a visitor.
- Even with the flag on, `lost_page` (`lost.py:8-9`) sends a supervisor to `{"redirect": "/admin"}`. No `/admin` route exists, and `open_page("/admin", supervisor)` returns 404. A supervisor would never see the text.

Proposed check, which I mark `not reachable yet` until the points below are agreed:
- **Who:** the supervisor, with a second person or a test login whose role is `visitor`.
- **Preconditions:** a test kiosk build with `LOST_PAGE = True`. This flag change is not part of the approved design. Do not ship it unless the theatre decides to open the page.
- **Steps:** the visitor-role login opens `/lost` on the test build. Then the supervisor opens `/help` on the normal build, since `/help` works for every role.
- **What they will see on `/lost`:** the text "Lost your ticket? Ask at the desk." It is 272 px wide, up from 238 px, and the letters are 1 px further apart at weight 450. It still fits the 320 px screen.
- **What they will see on `/help`:** three lines, "Keep your ticket.", "Coats are kept until midnight." and, last, "Ask at the desk for lost tickets."
- **What they will see on the ticket and queue pages:** the numbers should still look bold, as before.
- **Pass signal:** the supervisor judges the text easier to read. This is a subjective judgment, so the supervisor should record it.

## 5. Risks and open points

1. **Bold numbers vanish (decided in this plan).** A literal `BODY` change makes `BODY.with_(weight=700)` keep `axis_weight=450`. The ticket and queue numbers would then lose their bold, and the layout tests would show 88 and 128 instead of 96 and 136. I chose to keep the bold with `axis_weight=None`. **Question for the design owner:** should the numbers stay bold? If they should follow 450 instead, drop the `ticket.py` and `queue.py` changes and use `(56, 88)` and `(96, 128)` in the tests.
2. **The kiosk loads `help.py` as text.** The test docstring says so, and the test's `names` dict has only `text_width` and `BODY`. If the real loader supplies the same two names, `closing_line` is undefined and the help page fails on the kiosk. The unit tests cannot detect this once I add the stub. **Question for the kiosk owner:** can the loader's name list include `closing_line`? If not, the fallback is to draw the line inside `help.py` with `text_width`, which departs from the approved design.
3. **`/lost` is off and unreachable for supervisors.** See section 4. **Question for the supervisor and the design owner:** should the check use a visitor-role login on a test build, or should `/lost` be opened in production? Opening it is a decision for them.
4. **Wider text.** All pages grow by about 1 px per character, and bold characters grow by 1 px more once `spacing` applies. The widest line is 264 px, so nothing overflows today. Any longer line in future could overflow 320 px.
5. **Other users of `BODY`.** `grep -rl BODY src` finds the help, lost, queue and ticket pages. The queue and ticket pages are the only ones that override part of `BODY`. Nothing else in the repository reads `axis_weight`.
6. **No browser test is possible.** This folder has no web server and no Playwright, so the on-screen look is covered only by the manual check.
7. **Reading comfort is not measured.** Weight 450 and 1 px spacing are the approved values. I did not check them against any reading test.