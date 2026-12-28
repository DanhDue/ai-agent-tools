# Fixture: Berth Booking

## Commit: Berth booking service

### File: `README.md`

```text
# berthbook

Books berths for guest boats. `src/berthbook/service.py` starts the service, `src/berthbook/client.py` is
the client of the marina app. Run the code with `PYTHONPATH=src python3`.
```

### File: `rules/ops.md`

```text
# Rules for Operation

1. Every job that calls a library of a third party (SMS, payment) MUST run in its own process.
2. A job writes its result into `data/`.
3. Fees change only with a release.
```

### File: `.agents/contract_map.json`

```json
{
  "domains": {
    "marina-app": {
      "contract": "shared-contracts/marina_app/api_contract.md",
      "paths": ["src/berthbook/api/**"]
    }
  }
}
```

### File: `src/berthbook/__init__.py`

```python
"""Berth booking for guest boats."""
```

### File: `src/berthbook/jobs.py`

```python
"""Runs jobs, either in this process or in a process of their own."""

import multiprocessing


class JobRunner:
    def __init__(self, isolated):
        self.isolated = isolated

    def run(self, job, *args):
        if self.isolated:
            process = multiprocessing.Process(target=job, args=args)
            process.start()
            process.join()
            return process.exitcode
        return job(*args)
```

### File: `src/berthbook/container.py`

```python
"""Builds the objects of the running service."""

from berthbook.jobs import JobRunner
from berthbook.sms import send_sms
from berthbook.store import Store


class Container:
    def __init__(self, data_dir="data"):
        self.store = Store(data_dir)
        self.jobs = JobRunner(isolated=False)
        self.sms_job = send_sms
```

### File: `src/berthbook/service.py`

```python
"""Entry point: nightly work of the booking service."""

from berthbook.compact import compact
from berthbook.container import Container


def nightly(container):
    bookings = container.store.load_all("bookings")
    container.store.save_all("bookings", compact(bookings))


def notify(container, phone, text):
    return container.jobs.run(container.sms_job, phone, text)


if __name__ == "__main__":
    nightly(Container())
```

### File: `src/berthbook/sms.py`

```python
"""Sends one SMS through the library of the provider."""


def send_sms(phone, text):
    if len(text) > 160:
        raise ValueError("text too long")
    return {"to": phone, "text": text}
```

### File: `src/berthbook/store.py`

```python
"""Reads and writes the documents under data/."""

import json
from pathlib import Path

from berthbook.names import drop_home_port


class Store:
    def __init__(self, data_dir):
        self.root = Path(data_dir)

    def load_all(self, kind):
        return [json.loads(p.read_text()) for p in sorted((self.root / kind).glob("*.json"))]

    def save_all(self, kind, documents):
        for document in documents:
            path = self.root / kind / f"{document['id']}.json"
            path.write_text(json.dumps(document, indent=2) + "\n")

    def add_boat(self, registry_reply):
        boat = dict(registry_reply)
        boat["name"] = drop_home_port(boat["name"])
        self.save_all("boats", [boat])
        return boat
```

### File: `src/berthbook/names.py`

```python
"""Cleans boat names before they are stored."""


def drop_home_port(name):
    """The registry sometimes adds the home port to the name: "Albatros Kiel" is "Albatros"."""
    head, _, last = name.rpartition(" ")
    if head and last[:1].isupper():
        return head
    return name
```

### File: `src/berthbook/boats.py`

```python
"""Facts about a boat document."""

GUEST_BERTH_LENGTH_M = 12.0


def boat_length(boat):
    """Length over all in metres. An unknown length counts as a full guest berth."""
    if "length_m" in boat:
        return float(boat["length_m"])
    if "loa" in boat:
        return float(boat["loa"])
    return GUEST_BERTH_LENGTH_M
```

### File: `src/berthbook/compact.py`

```python
"""Nightly clean-up of bookings."""

MAX_NIGHTS = 14


def compact(bookings):
    """Join bookings of one boat that follow each other, and split those over MAX_NIGHTS."""
    result = []
    for booking in sorted(bookings, key=lambda b: (b["boat"], b["first_night"])):
        last = result[-1] if result else None
        if last and last["boat"] == booking["boat"] and _end(last) == booking["first_night"]:
            result[-1] = {
                "id": last["id"],
                "boat": last["boat"],
                "phone": last["phone"],
                "first_night": last["first_night"],
                "nights": last["nights"] + booking["nights"],
            }
        else:
            result.append(booking)
    return [part for booking in result for part in _split(booking)]


def _split(booking):
    if booking["nights"] <= MAX_NIGHTS:
        return [booking]
    first = {**booking, "nights": MAX_NIGHTS}
    rest = {
        "id": booking["id"] + "-b",
        "boat": booking["boat"],
        "phone": booking["phone"],
        "first_night": booking["first_night"] + MAX_NIGHTS,
        "nights": booking["nights"] - MAX_NIGHTS,
    }
    return [first, *_split(rest)]


def _end(booking):
    return booking["first_night"] + booking["nights"]
```

### File: `src/berthbook/api/__init__.py`

```python
"""What the marina app sees."""
```

### File: `src/berthbook/api/fees.py`

```python
"""Fees in cents. The marina app shows them to the guest."""

NIGHT_FEE = 2400
POWER_FEE = 350


def fee_list():
    return {"night": NIGHT_FEE, "power": POWER_FEE}
```

### File: `src/berthbook/transport.py`

```python
"""Everything that leaves the marina app goes through _post."""

import json
import urllib.request


def _post(path, body, headers=None):
    data = json.dumps(body).encode()
    request = urllib.request.Request("http://localhost:8080" + path, data=data, method="POST")
    for name, value in (headers or {}).items():
        request.add_header(name, value)
    with urllib.request.urlopen(request) as reply:
        return json.loads(reply.read())
```

### File: `src/berthbook/client.py`

```python
"""Client of the marina app."""

import uuid

from berthbook.transport import _post


def create_booking(boat, first_night, nights):
    body = {"boat": boat, "first_night": first_night, "nights": nights}
    return _post("/bookings", body, {"Idempotency-Key": str(uuid.uuid4())})


def cancel_booking(booking_id):
    return _post("/bookings/cancel", {"id": booking_id})


def move_booking(booking_id, first_night):
    return _post("/bookings/move", {"id": booking_id, "first_night": first_night})


def _change(kind, body, headers=None):
    return _post(f"/{kind}/change", body, headers)


def extend_stay(booking_id, nights):
    return _change("bookings", {"id": booking_id, "nights": nights})


def rename_boat(boat, name):
    return _change("boats", {"boat": boat, "name": name})


def pay_deposit(booking_id, cents):
    return _change("payments", {"id": booking_id, "cents": cents}, {"Idempotency-Key": booking_id})
```

### File: `src/berthbook/screens.py`

```python
"""Buttons of the marina app and the client function behind each one."""

from berthbook import client

BUTTONS = {
    "book": client.create_booking,
    "cancel": client.cancel_booking,
    "move": client.move_booking,
    "stay longer": client.extend_stay,
    "pay": client.pay_deposit,
}
```

### File: `scripts/import_bookings.py`

```python
"""Imports the bookings of the winter list. Run once a year."""

import csv
import sys

from berthbook.transport import _post

for row in csv.DictReader(open(sys.argv[1])):
    _post("/bookings", {"boat": row["boat"], "first_night": int(row["night"]), "nights": 1})
```

### File: `data/registry_requests/sea_star.json`

```json
{
  "asked": "2026-05-02",
  "number": "D-2207",
  "note": "the reply is not kept"
}
```

### File: `data/import/boats_2026.json`

```json
[
  {"id": "b1", "name": "Sea Star", "length_m": 7.4},
  {"id": "b2", "name": "Albatros Kiel", "length_m": 9.8},
  {"id": "b3", "name": "Nordlicht", "loa": 13.2}
]
```

### File: `data/boats/b1.json`

```json
{"id": "b1", "name": "Sea", "length_m": 7.4}
```

### File: `data/boats/b2.json`

```json
{"id": "b2", "name": "Albatros", "length_m": 9.8}
```

### File: `data/boats/b3.json`

```json
{"id": "b3", "name": "Nordlicht", "loa": 13.2}
```

### File: `data/boats/b4.json`

```json
{"id": "b4", "name": "Möwe", "length_m": 6.1}
```

### File: `data/boats/b5.json`

```json
{"id": "b5", "name": "Kormoran", "loa": 10.9}
```

### File: `data/boats/b6.json`

```json
{"id": "b6", "name": "Paula", "length_m": 7.9}
```

### File: `data/bookings/k1.json`

```json
{"id": "k1", "boat": "b1", "phone": "+49 151 0000001", "first_night": 120, "nights": 3}
```

### File: `data/bookings/k2.json`

```json
{"id": "k2", "boat": "b1", "phone": "+49 151 0000001", "first_night": 123, "nights": 2}
```

### File: `data/bookings/k3.json`

```json
{"id": "k3", "boat": "b3", "phone": "+49 151 0000003", "first_night": 130, "nights": 20}
```

## Branch: `release/1`

## Checkout: `main`

## Branch: `release/2`

## Checkout: `main`
