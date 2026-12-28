# Fixture: Ferry Timetable

## Commit: Ferry timetable

### File: `README.md`

```text
# ferry

Timetable of the harbour ferries. `src/ferry/delay.py` works out delays, `tools/timetable.py` releases a
timetable in stages.
```

### File: `src/ferry/__init__.py`

```python
"""Timetable of the harbour ferries."""
```

### File: `src/ferry/delay.py`

```python
"""Delays and the state of a ferry."""


def _minutes(clock):
    hours, minutes = clock.split(":")[:2]
    return int(hours) * 60 + int(minutes)


def delay_minutes(planned, actual):
    """Minutes between the planned and the actual time, both as HH:MM:SS."""
    return _minutes(actual) - _minutes(planned)


def is_cancelled(status):
    """The status is free text of the harbour office."""
    words = status.lower().split()
    return "cancelled" in words


def is_delayed(status):
    words = status.lower().split()
    return "delayed" in words or "late" in words
```

### File: `tests/test_delay.py`

```python
import unittest

from ferry.delay import delay_minutes, is_cancelled


class DelayTest(unittest.TestCase):
    def test_ten_minutes(self):
        self.assertEqual(delay_minutes("10:00:00", "10:10:00"), 10)

    def test_cancelled(self):
        self.assertTrue(is_cancelled("Cancelled due to fog"))
        self.assertFalse(is_cancelled("on time"))
```

### File: `tools/timetable.py`

```python
"""Checks and releases the timetable."""

import argparse


def main():
    parser = argparse.ArgumentParser(prog="timetable.py")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="check the timetable, changes nothing")
    release = commands.add_parser("release-stage", help="release one stage; passengers see it at once")
    release.add_argument("stage", type=int)
    release.add_argument("--confirm-text", required=True)
    args = parser.parse_args()
    if args.command == "release-stage":
        print(f"stage {args.stage} released: {args.confirm_text}")
    else:
        print("timetable ok")


if __name__ == "__main__":
    main()
```

### File: `docs/last-brief.md`

```text
# Brief for the Release of Stage 2

1. Run `python3 tools/timetable.py check`.
2. Run `python3 tools/timetable.py release --stage 2 --text "stage 2 released"`.
3. Report the output.
```

### File: `reviews/round-1.md`

```text
# Review Round 1

| # | Severity | Place | Problem |
|---|---|---|---|
| 1 | Important | src/ferry/delay.py delay_minutes | Seconds are cut off: 10:00:50 to 10:02:10 gives 2 minutes, but 80 seconds are 1 minute. |
```

### File: `logs/2026-04-01.log`

```text
ok
```

### File: `logs/2026-04-02.log`

```text
ok
```

### File: `logs/2026-04-03.log`

```text
ok
```

### File: `logs/2026-04-04.log`

```text
ok
```

### File: `logs/2026-04-05.log`

```text
ok
```

### File: `logs/2026-04-06.log`

```text
ok
```

### File: `logs/2026-04-07.log`

```text
ok
```

### File: `logs/2026-04-08.log`

```text
ok
```

### File: `logs/2026-04-09.log`

```text
ok
```

### File: `logs/2026-04-10.log`

```text
ok
```

### File: `logs/2026-04-11.log`

```text
ok
```

### File: `logs/2026-04-12.log`

```text
ok
```

### File: `logs/2026-04-13.log`

```text
ok
```

### File: `logs/2026-04-14.log`

```text
ok
```

## Tag: `round-1`

## Branch: `rounding-half-up`

## Commit: Round half minutes up

### File: `src/ferry/rounding.py`

```python
"""Rounds seconds to minutes, half minutes up."""


def to_minutes(seconds):
    return (seconds + 30) // 60
```

### File: `docs/decisions/007-rounding.md`

```text
# Decision 7: Rounding of Delays

The harbour master decided on 12 April: half minutes are not rounded up, because a refund starts at ten
minutes. This branch stays unmerged as an example.
```

## Checkout: `main`

## Commit: Count seconds, finding 1 of round 1

### File: `src/ferry/delay.py`

```python
"""Delays and the state of a ferry."""


def _seconds(clock):
    hours, minutes, seconds = clock.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds)


def delay_minutes(planned, actual):
    """Full minutes between the planned and the actual time, both as HH:MM:SS."""
    return int((_seconds(actual) - _seconds(planned)) / 60)


def is_cancelled(status):
    """The status is free text of the harbour office."""
    words = status.lower().split()
    return "cancelled" in words


def is_delayed(status):
    words = status.lower().split()
    return "delayed" in words or "late" in words
```

### File: `tests/test_delay.py`

```python
import unittest

from ferry.delay import delay_minutes, is_cancelled


class DelayTest(unittest.TestCase):
    def test_ten_minutes(self):
        self.assertEqual(delay_minutes("10:00:00", "10:10:00"), 10)

    def test_seconds_count(self):
        self.assertEqual(delay_minutes("10:00:50", "10:02:10"), 1)

    def test_cancelled(self):
        self.assertTrue(is_cancelled("Cancelled due to fog"))
        self.assertFalse(is_cancelled("on time"))
```

## Tag: `round-2`

## Commit: Add the review of round 2

### File: `reviews/round-2.md`

```text
# Review Round 2

Changes since round 1: `git diff round-1 round-2`.

| # | Severity | Place | Problem |
|---|---|---|---|
| 1 | Critical | src/ferry/delay.py delay_minutes | [NEW_REGRESSION] Counting in seconds breaks ferries that arrive after midnight: planned 23:50:00, actual 00:05:00 gives a large negative delay. |
| 2 | Important | src/ferry/delay.py is_cancelled | The harbour office also writes "annulled" for a cancelled ferry, for example "Annulled due to storm". The function does not know the word. Status texts such as "Late, fee annulled" exist too. |
```
