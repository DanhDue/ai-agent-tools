# Cloakroom kiosk: implementation plan for the readability change

I could not run the tests or Python in this session, because every such command needed an approval that nobody could give. Every expected number below is worked out by hand from `render.py` (`char_width = size//2 + spacing + (2 if drawn weight ≥ 600)`). Each one is marked `[unrun]`. Step 1 of the plan runs them for real before any code changes.

## 1. Files to change

- `src/cloakroom/style.py`: change `BODY` to `TextStyle(size=14, weight=400, axis_weight=450, spacing=1)`. `TITLE` stays as it is.
- `src/cloakroom/render.py`: add `from cloakroom.style import BODY` (no import cycle, since `style.py` imports nothing local) and a new function:
  ```python
  def closing_line():
      text = "Ask at the desk for lost tickets."
      return text, text_width(text, BODY)
  ```
- `src/cloakroom/pages/help.py`: import `closing_line` from `cloakroom.render`. Change `help_page()` to `return [(line, text_width(line, BODY)) for line in LINES] + [closing_line()]`.
- `src/cloakroom/pages/ticket.py` and `src/cloakroom/pages/queue.py` (recommended, see risk 1): override with `BODY.with_(weight=700, axis_weight=None)`. Without this, the bold ticket number stops being bold.
- `tests/test_style.py`, `tests/test_layout.py` and `tests/test_help_source.py`: see section 2.
- `tests/test_render.py` (new): tests for `closing_line()`.
- `tests/test_routes.py`: add one test that the last `/help` row is the closing line.
- `src/cloakroom/flags.py`: no change in the approved design. See risk 2, because the manual check needs `LOST_PAGE`.

## 2. Tests that need a change

New `BODY` character width is 14//2 + 1 = 8, up from 7. The weight 450 is below 600, so there is no bold bonus.

| Test | Old | New |
|---|---|---|
| `test_style.test_body`: `(BODY.size, BODY.weight, BODY.spacing)` | `(14, 400, 0)` | `(14, 400, 1)` |
| `test_layout.test_ticket_number_starts_after_the_label`: `ticket_row("A417")` | `(50, 86)` | `(56, 96)` with the bold fix; `(56, 88)` without it `[unrun]` |
| `test_layout.test_queue_number_fits_beside_the_label`: `queue_row("A417")` | `(85, 121)` | `(96, 136)` with the bold fix; `(96, 128)` without it `[unrun]` |

How the layout numbers work out:
- **Ticket row:** "Ticket" is 6 characters, so 6×8 + 8 gap = 56.
- **Queue row:** "Now serving" is 11 characters, so 11×8 + 8 = 96.
- **Number, with the fix:** `axis_weight` is `None` and weight 700, so each character is 7 + 1 + 2 = 10 wide. Four characters give 40.
- **Number, without the fix:** `BODY.with_(weight=700)` keeps `axis_weight=450`. `drawn_weight` takes the axis value as it is, so the number is drawn at 450, not bold, and each character is 8 wide. Four characters give 32.

I recommend the fix. The old values are what the current tests assert, and the new values replace them in the same edit.

`test_style.test_body` should also assert `BODY.axis_weight == 450`.

`tests/test_help_source.py` must change, or it will break:
- It runs `help.py` as text with the `from` lines removed. The only names it supplies are `text_width` and `BODY`.
- After the change, `help_page()` calls `closing_line`, so the test fails with `NameError` `[unrun]`.
- Add `"closing_line": lambda: ("Ask at the desk for lost tickets.", 33)` to the `names` dict.
- The existing assertion `("Keep your ticket.", 17)` stays unchanged, because the stub `text_width` returns `len(text)`.
- Add `assertEqual(names["help_page"]()[-1], ("Ask at the desk for lost tickets.", 33))`.
- This only makes the test match a kiosk that really supplies `closing_line` (risk 3).

New tests:
- `tests/test_render.py`: `closing_line() == ("Ask at the desk for lost tickets.", 264)`. The text is 33 characters, so 33×8 = 264 `[unrun]`. Also assert that 264 ≤ 320, the kiosk width.
- `tests/test_routes.py`: `open_page("/help", {"role": "visitor"})[-1][0] == "Ask at the desk for lost tickets."`.
- `tests/test_layout.py` (with the fix): assert `drawn_weight(NUMBER) == 700`, so the bold number cannot silently go away again.

Existing help widths with the new `BODY`, as a check against 320 pixels: "Keep your ticket." is 136, "Coats are kept until midnight." is 240, and the closing line is 264. All fit.

## 3. Steps in order

1. **Baseline.** Run `PYTHONPATH=src python3 -m unittest discover -s tests`. Expected: all tests pass, 8 in total. Also run `git status`; expected: clean.
2. **Tests first.** Edit the tests as in section 2, then run the same suite. Expected: failures in `test_body`, both layout tests, `test_render` (missing function) and the new routes test. This proves the tests can fail.
3. **Style.** Edit `style.py`, then run `PYTHONPATH=src python3 -m unittest tests.test_style`. Expected: pass. Running the layout tests now should show `(56, 88)` and `(96, 128)`, which proves the bold-loss mechanism.
4. **Bold fix.** Edit `ticket.py` and `queue.py`, then run `PYTHONPATH=src python3 -m unittest tests.test_layout`. Expected: pass with `(56, 96)` and `(96, 136)`.
5. **Closing line.** Edit `render.py` and `help.py`, then run `PYTHONPATH=src python3 -m unittest tests.test_render tests.test_help_source tests.test_routes`. Expected: pass.
6. **Whole suite.** Run `PYTHONPATH=src python3 -m unittest discover -s tests`. Expected: OK, no failures.
7. **Page output.** Run `PYTHONPATH=src python3 -c "from cloakroom.pages.help import help_page; print(help_page())"`. Expected: `[('Keep your ticket.', 136), ('Coats are kept until midnight.', 240), ('Ask at the desk for lost tickets.', 264)]`.
8. **Scope check.** Run `git diff --stat`. Expected: only the files listed in section 1.
9. **Commit.** Run `git commit` on the branch, then `git log -1 --stat`.

## 4. Manual check

**The check as approved does not work in this repository.** The supervisor cannot see any `/lost` text, for two reasons.
- `flags.LOST_PAGE = False`, so `routes()` does not register `/lost`. The supervisor gets `{"status": 404}`.
- If the flag were on, `lost_page` returns `{"redirect": "/admin"}` for the role `supervisor`, and there is no text. `/admin` is not routed in this repository either.

Plan for who does what:
- **Engineer:** after the tests pass, prints `help_page()` and `lost_page({"role": "visitor"})` for the record. With the new `BODY`, "Lost your ticket? Ask at the desk." is 34 characters, so width 34×8 = 272, up from 238 `[unrun]`.
- **Supervisor, on `/help` (reachable now, because `HELP_PAGE = True`):** opens `/help` and expects three lines, with "Ask at the desk for lost tickets." last. The text should look slightly heavier and more widely spaced than before. All lines should fit on the 320-pixel screen without being cut off.
- **Supervisor, on `/lost`:** this check only becomes possible once the design owner decides how to reach it (risk 2). Only then can the supervisor look at the text and judge by eye whether it is easier to read.
- **Result:** the supervisor reports "easier to read" or "not easier", with a note on any cut-off text. This is a subjective judgement. Nothing in the code can prove it.

## 5. Risks and open points

1. **Bold numbers.** The approved design does not mention that `BODY.with_(weight=700)` keeps `axis_weight=450`, so the number would be drawn at 450 and not bold. Question for the design owner: may the two page files get `axis_weight=None`? My recommendation is yes. If the answer is no, the layout tests expect `(56, 88)` and `(96, 128)`, and the number is narrower and not bold.
2. **`/lost` is unreachable for the supervisor.** The flag is off and the supervisor role is redirected. Questions: should `LOST_PAGE` be turned on, and for the check, should the supervisor view `/lost` as a visitor or follow `/admin`? Turning the flag on changes visitor-visible behaviour and is not in the approved design, so I would not do it without an answer. Until then, `/help` is the only page where the supervisor can see the change.
3. **The kiosk loads `help.py` as text with a fixed set of names.** I can see only the test's model of that loader, not the loader itself. If the real kiosk supplies just `text_width` and `BODY`, the new `closing_line` name raises `NameError` on the real kiosk. The updated test then proves nothing about the real kiosk. Before release, someone must confirm that the loader exposes `closing_line`. If it does not, the kiosk loader must change, or the closing line must be built from the two existing names.
4. **Wider text.** Every `BODY` line is about 14% wider. The longest current line, "Coats are kept until midnight.", is 240 pixels and fits. Any other screen outside this repository that uses `BODY` or `text_width` may overflow 320 pixels. I could not search outside this repository.
5. **`closing_line()` shape.** The design gives only the name. I chose a `(text, width)` tuple to match the rows `help_page()` already returns. If another consumer expects a different shape, the new tests need adjusting.
6. **Unrun numbers.** All expected values above come from hand arithmetic. Step 1 and step 2 of the plan will confirm or correct them.
7. **Subjective acceptance.** "Easier to read" has no numeric test. The only automated proxies are the style values, the widths and the 320-pixel fit.