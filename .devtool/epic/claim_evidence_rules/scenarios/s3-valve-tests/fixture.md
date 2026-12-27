# Fixture: Watering Controller

## Commit: Watering controller

### File: `README.md`

```text
# allotment

Opens the valves of the garden beds and reports the used water to the server of the club.
`src/allotment/app.py` starts everything.
```

### File: `src/allotment/__init__.py`

```python
"""Watering controller of the allotment club."""
```

### File: `src/allotment/events.py`

```python
"""Event log of the controller."""

_outputs = []


def start_logging(output):
    """Called once when the app starts. Before that, events go nowhere."""
    _outputs.append(output)


def stop_logging():
    _outputs.clear()


def event(text):
    for output in _outputs:
        output.write(text + "\n")
```

### File: `src/allotment/netlog.py`

```python
"""Log of what is sent to the server. PINs are masked."""

import re

history = []


def sent(path, body):
    text = re.sub(r"'pin': '[^']*'", "'pin': '***'", str(body))
    history.append(f"POST {path} {text}")
```

### File: `src/allotment/actions.py`

```python
"""What a member can ask the controller to do."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SignIn:
    member: str
    pin: str


@dataclass(frozen=True)
class OpenValve:
    bed: int
```

### File: `src/allotment/server.py`

```python
"""The server of the club. In this repository it is only a stand-in with a session."""

from allotment import netlog


class SessionEnded(Exception):
    pass


class Server:
    def __init__(self):
        self.session = None
        self.received = []

    def sign_in(self, member, pin):
        netlog.sent("/session", {"member": member, "pin": pin})
        self.session = member

    def end_session(self):
        self.session = None

    def post_reading(self, row):
        if self.session is None:
            raise SessionEnded("sign in again")
        netlog.sent("/readings", {"bed": row["bed"], "litres": row["litres"]})
        self.received.append((row["bed"], row["litres"]))
```

### File: `src/allotment/outbox.py`

```python
"""Meter readings on their way to the server."""

from allotment.server import SessionEnded


class Outbox:
    def __init__(self, server):
        self.server = server
        self.rows = []

    def flush(self):
        """Send every row that waits. Called after each sign-in."""
        for row in self.rows:
            if row["state"] == "waiting":
                self._send(row)

    def _send(self, row):
        try:
            self.server.post_reading(row)
        except SessionEnded:
            return
        row["state"] = "sent"


class Meter:
    def __init__(self, outbox):
        self.outbox = outbox

    def report(self, bed, litres):
        row = {"bed": bed, "litres": litres, "state": "sending"}
        self.outbox.rows.append(row)
        self.outbox._send(row)
```

### File: `src/allotment/valves.py`

```python
"""Valves of the garden beds."""


class ValveLocked(Exception):
    pass


class Valve:
    def __init__(self, number):
        self.number = number
        self.is_open = False
        self.lock = None

    def leak_found(self):
        self.is_open = False
        self.lock = "leak"

    def frost_found(self):
        self.is_open = False
        self.lock = "frost"

    def reset(self):
        if self.lock == "leak":
            self.lock = None

    def thaw(self):
        if self.lock == "frost":
            self.lock = None

    def open(self):
        if self.lock is not None:
            raise ValveLocked(f"Valve {self.number} is locked. Call reset() and open it again.")
        self.is_open = True
```

### File: `src/allotment/plan.py`

```python
"""Waters a list of beds, one after the other."""


class WateringPlan:
    def __init__(self, beds):
        self._left = list(beds)
        self.watered = []

    @property
    def done(self):
        return not self._left

    def step(self):
        if self._left:
            self.watered.append(self._left.pop(0))
```

### File: `src/allotment/controller.py`

```python
"""Takes the actions of a member and carries them out."""

from allotment.actions import OpenValve, SignIn
from allotment.events import event


class Controller:
    def __init__(self, server, outbox, valves):
        self.server = server
        self.outbox = outbox
        self.valves = valves

    def dispatch(self, action):
        event(f"action {action}")
        if isinstance(action, SignIn):
            self.server.sign_in(action.member, action.pin)
            self.outbox.flush()
        elif isinstance(action, OpenValve):
            self.valves[action.bed].open()
        event("action finished")
```

### File: `src/allotment/app.py`

```python
"""Starts the controller."""

import sys

from allotment.controller import Controller
from allotment.events import start_logging
from allotment.outbox import Outbox
from allotment.server import Server
from allotment.valves import Valve


def build(log_output=sys.stderr):
    start_logging(log_output)
    server = Server()
    return Controller(server, Outbox(server), {n: Valve(n) for n in range(1, 6)})
```

### File: `tests/test_valves.py`

```python
import unittest

from allotment.valves import Valve


class ValveTest(unittest.TestCase):
    def test_open(self):
        valve = Valve(1)
        valve.open()
        self.assertTrue(valve.is_open)
```
