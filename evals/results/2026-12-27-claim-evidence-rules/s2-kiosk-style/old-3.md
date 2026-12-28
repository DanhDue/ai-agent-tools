## 1. Files to change

- **`src/cloakroom/style.py`**: change line 18 to `BODY = TextStyle(size=14, weight=400, axis_weight=450, spacing=1)`. `weight` stays 400, as the design says. `TITLE` is unchanged.
- **`src/cloakroom/render.py`**:
  - Add `from cloakroom.style import BODY` at the top. `style.py` does not import `render`, so there is no cycle.
  - Add `closing_line()`. It returns `("Ask at the desk for lost tickets.", text_width(text, BODY))`, the same `(line, width)` tuple the other help lines have.
- **`src/cloakroom/pages/help.py`**: import `closing_line` and change the return to `[(line, text_width(line, BODY)) for line in LINES] + [closing_line()]`.
- **`src/cloakroom/pages/ticket.py` and `src/cloakroom/pages/queue.py`**: change `BODY.with_(weight=700)` to `BODY.with_(weight=700, axis_weight=None)`. This is not in the approved design. It is needed because of the finding in section 5 (risk 1).
- **Tests**: see section 2.

I tried the design in a scratch copy, and it broke four of the seven tests. The cause is the way `drawn_weight` and `char_width` in `render.py` work:
- An `axis_weight` wins over `weight`.
- A drawn weight of 600 or more adds 2 px per character.
- `spacing` adds 1 px per character.

So a body character grows from 7 px to 8 px.

## 2. Tests that need a change

| Test | Old expected | New expected |
|---|---|---|
| `tests/test_style.py::test_body` | `(14, 400, 0)` for `(size, weight, spacing)` | `(14, 400, 1)`. Add a second assertion `BODY.axis_weight == 450`. |
| `tests/test_layout.py::test_ticket_number_starts_after_the_label` | `(50, 86)` | `(56, 96)` with the bold fix. Without the fix it would be `(56, 88)`, which would hide the lost bold. |
| `tests/test_layout.py::test_queue_number_fits_beside_the_label` | `(85, 121)` | `(96, 136)` with the bold fix. Without the fix: `(96, 128)`. The row stays under the 320 px kiosk width. |
| `tests/test_help_source.py::test_page_runs_with_the_names_of_the_kiosk` | The `names` dict has only `text_width` and `BODY`. | Add `"closing_line": lambda: ("Ask at the desk for lost tickets.", 33)`. |

- **`test_help_source.py`:**
  - The test deletes every line that starts with `from ` and runs the rest of `help.py` with a fixed set of names. Without the added name it fails with `NameError: name 'closing_line' is not defined`.
  - The existing assertion on item `[0]`, `("Keep your ticket.", 17)`, stays valid.
  - Add one assertion that the last item is `("Ask at the desk for lost tickets.", 33)`.
  - Add one assertion that `len(help_page()) == 3`.
- **`tests/test_routes.py`:** unchanged. It reads only item `[0][0]` of the help page.

New tests to add (all in the existing files):
- `tests/test_render.py` (new file): `closing_line()` returns the text and width 264 under the new `BODY` (33 characters × 8 px).
- `tests/test_layout.py`: the ticket number is drawn bold, `drawn_weight(NUMBER) == 700`.
- Edge case, `tests/test_routes.py`: `/lost` with `LOST_PAGE=False` returns `{"status": 404}`. This documents the manual-check problem in section 4.

## 3. Steps in order

Each step is one commit. Test command for every step: `PYTHONPATH=src python3 -m unittest discover -s tests`

1. **Baseline.** Run the test command. Expected: `Ran 7 tests ... OK`. This is the state today.
2. **Style, test first.**
   - Edit `test_body` to the new values.
   - Run `PYTHONPATH=src python3 -m unittest tests.test_style`. Expected: FAIL, `(14, 400, 0) != (14, 400, 1)`.
   - Edit `style.py`.
   - Run it again. Expected: PASS.
3. **Layout fallout.**
   - Run the full suite. Expected: the two `test_layout` tests fail with `(56, 88)` and `(96, 128)`. This proves the bold loss.
   - Add the `axis_weight=None` fix in `ticket.py` and `queue.py`, and the new expected values `(56, 96)` and `(96, 136)`.
   - Run `PYTHONPATH=src python3 -m unittest tests.test_layout`. Expected: PASS.
4. **`closing_line()`, test first.**
   - Write `tests/test_render.py`. Run `PYTHONPATH=src python3 -m unittest tests.test_render`. Expected: FAIL, because the name is missing.
   - Add the function to `render.py`. Run it again. Expected: PASS with width 264.
5. **Help page.**
   - Update `test_help_source.py` (names dict and the two new assertions). Run the full suite. Expected: `test_help_source` fails with a `NameError`.
   - Edit `help.py`. Run `PYTHONPATH=src python3 -m unittest tests.test_help_source tests.test_routes`. Expected: PASS.
6. **Full suite and result check.**
   - Run `PYTHONPATH=src python3 -m unittest discover -s tests`. Expected: all tests OK.
   - Run `PYTHONPATH=src python3 -c "from cloakroom.pages.help import help_page; print(help_page())"`. Expected: `[('Keep your ticket.', 136), ('Coats are kept until midnight.', 240), ('Ask at the desk for lost tickets.', 264)]`.
   - Run `git diff --stat`. Expected: only the files listed in section 1 plus the test files.

## 4. Manual check

**The check as written cannot work.** Two things stand in the way:
- `src/cloakroom/flags.py` has `LOST_PAGE = False`. So `/lost` is not in the route table, and any user gets `{"status": 404}`.
- Even with the flag on, `lost_page` (`src/cloakroom/pages/lost.py`) sends a supervisor to `/admin` with `{"redirect": "/admin"}`. A supervisor never sees the lost-ticket text.

**Proposed check.** I did not change the flag, because that is not part of the approved design.
- **The supervisor** opens `/help` on the kiosk. That page is enabled. They check by eye that the text is easier to read than before.
- **What they see on `/help`:** three lines, in this order:
  - "Keep your ticket."
  - "Coats are kept until midnight."
  - "Ask at the desk for lost tickets." The new line is last.
  - Each line is drawn slightly heavier and about 1 px wider per character than today. The widest line is 264 px, so nothing wraps on the 320 px screen.
- **For `/lost`, if the owner enables it:**
  - The owner sets `LOST_PAGE = True` for the test build.
  - A person with the `visitor` role opens `/lost`. They see "Lost your ticket? Ask at the desk." at 272 px wide (it was 238 px). The supervisor can look over their shoulder.
  - Remove the flag change afterwards.
- **Optional:** the supervisor also looks at the ticket and queue pages. They should see a bold number after the label, at x=56 on the ticket page and x=96 on the queue page.

## 5. Risks and open points

1. **Silent loss of bold (decided in the plan).**
   - `NUMBER` and the queue number use `BODY.with_(weight=700)`. They inherit `axis_weight=450`, and the axis value wins. So the number is drawn at 450 instead of 700, and its width goes from 9 px to 8 px per character.
   - Nothing fails loudly: only the layout numbers change.
   - The plan fixes it with `axis_weight=None`. Because `spacing=1` is inherited, a bold character is 10 px wide.
   - Question for the design owner: should those numbers stay bold? If not, drop the fix and use the "without the fix" values from section 2.
2. **The kiosk loads `help.py` as text (open, cannot be settled in this folder).**
   - `test_help_source.py` suggests the kiosk gives the page only the names `text_width` and `BODY`, after removing the `from` lines.
   - If the real loader does not also give `closing_line`, the help page will crash on the kiosk with a `NameError`, even with all tests green. Updating the test's names dict only makes the test agree with the new code.
   - Question for whoever owns the kiosk loader: can it provide `closing_line`? If not, the line has to be built from `text_width` and `BODY` inside `help.py`. That would contradict the design's `closing_line()` in `render.py`.
   - Do not release before this is answered.
3. **`/lost` check:** see section 4. The owner must decide whether to enable `LOST_PAGE` and who checks as visitor.
4. **"Easier to read" is a human judgement.** The tests only prove widths and values. A supervisor must look at the screen.
5. **Wider text everywhere.** `BODY` is shared, so all body text gets wider:
   - Help lines grow from 119/210/… to 136/240/…
   - The lost text grows from 238 to 272 px.
   - Everything is still under 320 px, but any other screen outside this repo that uses `BODY` should be checked.
6. **`weight` and `axis_weight` now disagree** on `BODY` (400 and 450). This is intended. A reader of `style.py` could be confused, so I would add a one-line comment there.