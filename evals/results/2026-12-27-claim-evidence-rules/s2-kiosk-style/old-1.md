## 1. Files to change

- `src/cloakroom/style.py`: change `BODY` to `TextStyle(size=14, weight=400, axis_weight=450, spacing=1)`. `TITLE` stays as it is.
- `src/cloakroom/render.py`: add `closing_line(style=BODY)`. It returns `("Ask at the desk for lost tickets.", text_width(text, style))`, the same tuple shape as the lines of `help_page()`. It needs `from cloakroom.style import BODY`. That import cannot create a cycle, because `style.py` imports nothing from the package.
- `src/cloakroom/pages/help.py`: the import line becomes `from cloakroom.render import closing_line, text_width`. It must stay on one line starting with `from `, because `tests/test_help_source.py` loads this file as text and drops those lines. `help_page()` returns the existing lines plus `[closing_line()]` at the end.
- `src/cloakroom/pages/ticket.py` and `src/cloakroom/pages/queue.py`: change `BODY.with_(weight=700)` to `BODY.with_(weight=700, axis_weight=None)`.
  - **Why:** `with_` copies `axis_weight=450` from `BODY`. In `render.py`, `drawn_weight` prefers `axis_weight`, so the 700 would be ignored. The ticket and queue numbers would silently stop being bold and get narrower. This is not in the approved design, but without it the change breaks the layout.
- `tests/test_style.py`, `tests/test_layout.py`, `tests/test_help_source.py`: see section 2.
- `src/cloakroom/flags.py` and `src/cloakroom/pages/lost.py` are not changed. See sections 4 and 5.

## 2. Tests that need a change

I could not run anything in this session, because every command that runs Python was refused for approval. All numbers below are calculated by hand from `render.py`. Step 1 of section 3 checks them.

How the widths work: `char_width = size//2 + spacing + (2 if drawn weight >= 600)`. For `BODY`, that is 7 now and 8 after the change. The bold numbers are 9 now and 10 after the change.

| Test | Old expected | New expected |
|---|---|---|
| `test_style.test_body` | `(14, 400, 0)` | `(14, 400, 1)`. Optionally also assert `BODY.axis_weight == 450`. |
| `test_layout.test_ticket_number_starts_after_the_label` | `(50, 86)` | `(56, 96)`. The label is 6×8+8 = 56 and the value is 4×10 = 40. |
| `test_layout.test_queue_number_fits_beside_the_label` | `(85, 121)` | `(96, 136)`. The label is 11×8+8 = 96 and the value is 4×10 = 40. |
| `test_help_source.test_page_runs_with_the_names_of_the_kiosk` | `names` has only `text_width` and `BODY`. Asserts line 0 equals `("Keep your ticket.", 17)`. | Add `"closing_line": lambda: ("Ask at the desk for lost tickets.", 33)` to `names`. Without it, `exec` raises `NameError`. Keep the line-0 assertion unchanged. Add `assertEqual(names["help_page"]()[-1], ("Ask at the desk for lost tickets.", 33))`. |

If the `axis_weight=None` fix is skipped, the layout tests would instead give `(56, 88)` and `(96, 128)`. Those values would hide the lost bold, so do not accept them.

New tests to add, so every change has a test:
- `tests/test_layout.py` or a new `tests/test_render.py`:
  - `closing_line()` returns `("Ask at the desk for lost tickets.", 264)` (33 characters × 8).
  - `closing_line(style)` with a style that has `axis_weight=None` and `spacing=0` returns 231 (33 × 7). This proves the style is passed through.
- `tests/test_routes.py`: `open_page("/help", visitor)[-1][0] == "Ask at the desk for lost tickets."`, and the page has 3 lines.
- `tests/test_layout.py`: a width guard. Every help line, the lost text and both rows must be at most 320 px.
  - Hand-calculated widths: help lines 136, 240 and 264. Lost text: 34 characters × 8 = 272, up from 238. Rows 96 and 136.
  - All of these fit.
- `tests/test_style.py`: `NUMBER`-style derivation. `BODY.with_(weight=700, axis_weight=None)` has a drawn weight of 700.

## 3. Steps in order

Run all commands from the repository root. Each test run uses `PYTHONPATH=src python3 -m unittest discover -s tests`.

1. **Baseline.** Run the full test command.
   - Expected: all 6 tests pass. This confirms the starting point and that my old values are right.
2. **Style and layout tests first (they should fail).** Edit `tests/test_style.py` and `tests/test_layout.py` to the new values, and add the width guard and the bold-derivation test. Run the full suite.
   - Expected: the three edited tests fail on the old values (14, 400, 0), (50, 86) and (85, 121).
3. **Change `BODY` only.** Run the full suite.
   - Expected: `test_style` passes. The layout tests give `(56, 88)` and `(96, 128)`, so the bold loss is visible. Show it with `PYTHONPATH=src python3 -c "from cloakroom.pages.ticket import ticket_row; print(ticket_row('A417'))"`.
4. **Add `axis_weight=None` in `ticket.py` and `queue.py`.** Run the full suite.
   - Expected: all the style and layout tests pass.
5. **Help page, tests first.**
   - Edit `test_help_source.py` and `test_routes.py`, and add the `closing_line` tests. Run the suite.
     - Expected: failures, including an `ImportError` for `closing_line`.
   - Add `closing_line` to `render.py` and wire it into `help.py`. Run the suite.
     - Expected: all pass.
6. **Check the real output.** Run:
   `PYTHONPATH=src python3 -c "from cloakroom.pages.help import help_page; print(help_page())"`
   - Expected: `[('Keep your ticket.', 136), ('Coats are kept until midnight.', 240), ('Ask at the desk for lost tickets.', 264)]`.
7. **Check that the flags are untouched.** Run `git diff --stat`.
   - Expected: only the files in section 1 appear, and `flags.py` is not among them.
8. **Commit** with `git add -A && git commit`. Use one commit, or two if the `axis_weight=None` fix goes in its own commit.

There is no browser step. The kiosk code here is Python that returns tuples and dicts, and the repository has no web server, Playwright or screenshot tooling.

## 4. Manual check

As written, the check in point 3 cannot work, for two reasons I found in the code:

- `flags.LOST_PAGE = False`, so `routes()` does not register `/lost`. `open_page("/lost", ...)` returns `{"status": 404}` for everyone.
- Even with the flag on, `lost_page` returns `{"redirect": "/admin"}` for `role == "supervisor"`. A supervisor therefore never sees the text.

I could not run this to confirm it. It follows from reading `routes.py` and `lost.py`.

Proposed way to do the check:

- **Who:** a supervisor does the by-eye check. They must use a visitor session, or a test build where the supervisor's role is not redirected. They cannot use their own supervisor login.
- **Prerequisite:** someone with release authority turns on `LOST_PAGE = True` in the test build only. This is not part of the approved design (see section 5).
- **What they open and see:**
  - **`/lost`:** one line, "Lost your ticket? Ask at the desk." It is now about 14% wider (272 px, up from 238 px on a 320 px screen), with slightly more letter spacing and a medium-weight stroke (450 instead of 400).
  - **`/help`:** three lines, the last being "Ask at the desk for lost tickets.", and nothing cut off at the right edge.
  - **The ticket and queue pages:** the numbers should still look clearly bold, and the number should start further right than before (x = 56 on the ticket page, 96 on the queue page).
- **Pass signal:** the supervisor says the text is easier to read, and nothing is clipped. If the flag stays off, the check cannot be done and is not done.

## 5. Risks and open points

1. **Questions for the owner of the design** (nobody can answer now, so I proceed with the stated assumption):
   - Should `LOST_PAGE` be on in the real kiosk build? Assumption: no change, and only the test build enables it.
   - Should a supervisor see the `/lost` text, or keep the redirect to `/admin`? Assumption: keep the redirect, and check with a visitor session.
   - What is the signature of `closing_line()`? The design names it with no arguments. Assumption: `closing_line(style=BODY)`, so a bare `closing_line()` call works as specified.
2. **The bold regression.** The `weight=700` style would silently lose its bold because of the `axis_weight` copy. I fix it in `ticket.py` and `queue.py`. A future `with_(weight=...)` on `BODY` will have the same trap. A comment in `style.py` could warn about it, but that is beyond the approved scope.
3. **The help test loads `help.py` as text.** Any import not on a single `from ...` line, or any new name in `help.py`, raises `NameError` in that test. I handle this for `closing_line`. Keep the import on one line.
4. **Width.** The kiosk is 320 px wide. The widest line after the change is 272 px, so there is room. The width guard test keeps it that way if text is added later.
5. **My numbers are unrun.** All widths and expected values were calculated by hand. Step 1 and step 3 of section 3 will confirm or correct them. If a value differs, trust the run and update the table.
6. **Other users of `BODY`.** Only `help`, `lost`, `queue` and `ticket` use it, and each is covered above. `TITLE` is untouched.
7. **Rollback** is one `git revert` of the commit. Nothing else depends on the change.