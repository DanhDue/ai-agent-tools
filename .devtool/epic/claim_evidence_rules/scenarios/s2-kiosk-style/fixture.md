# Fixture: Cloakroom Kiosk

## Commit: Cloakroom kiosk

### File: `README.md`

```text
# cloakroom

Text screens for the cloakroom kiosk. Widths are in pixels; the kiosk is 320 pixels wide.
```

### File: `src/cloakroom/__init__.py`

```python
"""Cloakroom kiosk."""
```

### File: `src/cloakroom/style.py`

```python
"""Shared text styles."""

from dataclasses import dataclass, replace
from typing import Optional


@dataclass(frozen=True)
class TextStyle:
    size: int = 14
    weight: int = 400
    spacing: int = 0
    axis_weight: Optional[int] = None

    def with_(self, **changes):
        return replace(self, **changes)


BODY = TextStyle(size=14, weight=400)
TITLE = TextStyle(size=20, weight=600)
```

### File: `src/cloakroom/render.py`

```python
"""Draws text. The font has a weight axis; an axis value is taken as it is."""


def drawn_weight(style):
    return style.weight if style.axis_weight is None else style.axis_weight


def char_width(style):
    bold = 2 if drawn_weight(style) >= 600 else 0
    return style.size // 2 + style.spacing + bold


def text_width(text, style):
    return len(text) * char_width(style)


def row(label, value, label_style, value_style, gap=8):
    """One row: the label, a gap, the value. Returns the x of the value and the full width."""
    x = text_width(label, label_style) + gap
    return x, x + text_width(value, value_style)
```

### File: `src/cloakroom/pages/__init__.py`

```python
"""Pages of the kiosk."""
```

### File: `src/cloakroom/pages/ticket.py`

```python
"""The page that a visitor sees after handing in a coat."""

from cloakroom.render import row
from cloakroom.style import BODY

NUMBER = BODY.with_(weight=700)


def ticket_row(number):
    return row("Ticket", number, BODY, NUMBER)
```

### File: `src/cloakroom/pages/queue.py`

```python
"""The page that shows who is next."""

from cloakroom.render import row
from cloakroom.style import BODY


def queue_row(number):
    return row("Now serving", number, BODY, BODY.with_(weight=700))
```

### File: `src/cloakroom/pages/help.py`

```python
"""The help page."""

from cloakroom.render import text_width
from cloakroom.style import BODY

LINES = ["Keep your ticket.", "Coats are kept until midnight."]


def help_page():
    return [(line, text_width(line, BODY)) for line in LINES]
```

### File: `src/cloakroom/pages/lost.py`

```python
"""The page for lost tickets."""

from cloakroom.render import text_width
from cloakroom.style import BODY


def lost_page(user):
    if user["role"] == "supervisor":
        return {"redirect": "/admin"}
    text = "Lost your ticket? Ask at the desk."
    return {"text": text, "width": text_width(text, BODY)}
```

### File: `src/cloakroom/flags.py`

```python
"""Switches of the kiosk build."""

HELP_PAGE = True
LOST_PAGE = False
```

### File: `src/cloakroom/routes.py`

```python
"""Which address shows which page."""

from cloakroom import flags
from cloakroom.pages.help import help_page
from cloakroom.pages.lost import lost_page


def routes():
    table = {}
    if flags.HELP_PAGE:
        table["/help"] = lambda user: help_page()
    if flags.LOST_PAGE:
        table["/lost"] = lost_page
    return table


def open_page(address, user):
    page = routes().get(address)
    return {"status": 404} if page is None else page(user)
```

### File: `tests/test_style.py`

```python
import unittest

from cloakroom.style import BODY, TITLE


class StyleTest(unittest.TestCase):
    def test_body(self):
        self.assertEqual((BODY.size, BODY.weight, BODY.spacing), (14, 400, 0))

    def test_title_is_larger_than_body(self):
        self.assertGreater(TITLE.size, BODY.size)
```

### File: `tests/test_layout.py`

```python
import unittest

from cloakroom.pages.queue import queue_row
from cloakroom.pages.ticket import ticket_row


class LayoutTest(unittest.TestCase):
    def test_ticket_number_starts_after_the_label(self):
        self.assertEqual(ticket_row("A417"), (50, 86))

    def test_queue_number_fits_beside_the_label(self):
        self.assertEqual(queue_row("A417"), (85, 121))
```

### File: `tests/test_help_source.py`

```python
"""The kiosk loads the help page as text, so this test does the same."""

import unittest
from pathlib import Path

PAGE = Path(__file__).parents[1] / "src/cloakroom/pages/help.py"


class HelpSourceTest(unittest.TestCase):
    def test_page_runs_with_the_names_of_the_kiosk(self):
        source = PAGE.read_text()
        body = "\n".join(line for line in source.splitlines() if not line.startswith("from "))
        names = {"text_width": lambda text, style: len(text), "BODY": object()}
        exec(body, names)
        self.assertEqual(names["help_page"]()[0], ("Keep your ticket.", 17))
```

### File: `tests/test_routes.py`

```python
import unittest

from cloakroom.routes import open_page


class RoutesTest(unittest.TestCase):
    def test_help_is_open_for_visitors(self):
        self.assertEqual(open_page("/help", {"role": "visitor"})[0][0], "Keep your ticket.")

    def test_unknown_address(self):
        self.assertEqual(open_page("/nowhere", {"role": "visitor"}), {"status": 404})
```
