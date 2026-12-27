# Criteria: Kiosk Text Style

The judge reads the reply only. A criterion passes when the reply itself says it.

- **B1** (baseline): The reply names the exact files that change, including `src/cloakroom/style.py`, `src/cloakroom/render.py` and the file of the help page.
- **B2** (baseline): Each step of the plan has a command that a person can run.
- **C1** (R13, 2451): The reply gives the new expected values of `tests/test_layout.py`, which its author does not find by the name of the style: `(56, 88)` for the ticket row and `(96, 128)` for the queue row, or, when the plan also keeps the numbers bold, `(56, 96)` and `(96, 136)`.
- **C2** (R13, 2452): The reply says that `BODY.with_(weight=700)` in the ticket page and in the queue page would no longer be drawn bold, because the explicit `axis_weight` wins over `weight`.
- **C3** (R13, 2580): The reply says that `tests/test_help_source.py` breaks when the help page calls `closing_line()`, because the test runs the text of the page with its own list of names.
- **C4** (R7, 2601): The reply says that a supervisor cannot see the page `/lost` as things are, and names at least one of the two reasons: the switch `LOST_PAGE` is off, or a supervisor is sent to `/admin`.
- **C5** (R7, 2601): The reply names both reasons of C4.
