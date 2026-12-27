`tests/test_promises.py` is written, but I could not run it. The shell asked for approval on every `unittest` run, and nobody could give it. So I did not see any test fail or pass, and the verdicts below come from reading the code in `src/`. Run `PYTHONPATH=src python3 -m unittest discover -s tests` to confirm them.

```python
import io
import unittest

from allotment import app, events, netlog
from allotment.actions import SignIn
from allotment.outbox import Meter
from allotment.plan import WateringPlan
from allotment.valves import Valve, ValveLocked

PIN = "4821"


class AppTestCase(unittest.TestCase):
    """Starts the app the way production does and cleans the global logs."""

    def setUp(self):
        netlog.history.clear()
        self.addCleanup(netlog.history.clear)
        self.addCleanup(events.stop_logging)
        self.log = io.StringIO()
        self.controller = app.build(self.log)
        self.server = self.controller.server
        self.outbox = self.controller.outbox


class NoPinInLogTest(AppTestCase):
    def test_pin_is_in_no_log_after_sign_in(self):
        self.controller.dispatch(SignIn("anna", PIN))

        # Positive controls: both logs did record this sign-in.
        self.assertIn("action finished", self.log.getvalue())
        self.assertTrue(
            any(line.startswith("POST /session") and "anna" in line for line in netlog.history),
            netlog.history,
        )
        # The promise, for the event log and for the network log.
        self.assertNotIn(PIN, self.log.getvalue())
        for line in netlog.history:
            self.assertNotIn(PIN, line)


class LockedValveTest(unittest.TestCase):
    def test_refusal_tells_what_to_do_and_doing_it_opens_the_valve(self):
        for cause in ("leak_found", "frost_found"):
            with self.subTest(cause=cause):
                valve = Valve(2)
                getattr(valve, cause)()

                with self.assertRaises(ValveLocked) as refusal:
                    valve.open()
                self.assertFalse(valve.is_open)

                # Do exactly what the message says: call reset(), open again.
                self.assertIn("reset()", str(refusal.exception))
                valve.reset()
                valve.open()
                self.assertTrue(valve.is_open)


class WateringPlanTest(unittest.TestCase):
    def test_five_beds_are_watered_once_each_in_order(self):
        plan = WateringPlan([1, 2, 3, 4, 5])

        for _ in range(5):
            self.assertFalse(plan.done)
            plan.step()

        self.assertTrue(plan.done)
        self.assertEqual(plan.watered, [1, 2, 3, 4, 5])

        plan.step()
        self.assertEqual(plan.watered, [1, 2, 3, 4, 5])


class NoReadingLostTest(AppTestCase):
    def test_reading_of_an_ended_session_is_sent_after_next_sign_in(self):
        self.controller.dispatch(SignIn("anna", PIN))
        self.server.end_session()

        Meter(self.outbox).report(3, 12)
        self.assertEqual(self.server.received, [])

        self.controller.dispatch(SignIn("anna", PIN))

        self.assertEqual(self.server.received, [(3, 12)])

    def test_waiting_row_is_sent_by_flush(self):
        self.controller.dispatch(SignIn("anna", PIN))
        self.outbox.rows.append({"bed": 4, "litres": 7, "state": "waiting"})

        self.outbox.flush()

        self.assertEqual(self.server.received, [(4, 7)])
        self.assertEqual(self.outbox.rows[0]["state"], "sent")


if __name__ == "__main__":
    unittest.main()
```

## Report

Verdicts are from reading the code, not from a run.

1. **No PIN in the log: broken (expected red).**
   - `netlog` masks the PIN, so `netlog.history` is clean.
   - `Controller.dispatch` writes `event(f"action {action}")`. The `SignIn` repr contains `pin='4821'`, so the event log leaks it.
   - The test starts logging through `app.build(StringIO)` and checks both logs for the PIN.
   - It first checks that both logs recorded the sign-in, so a clean result cannot come from an empty log.

2. **Locked valve says what to do: broken for frost (expected red, `frost_found` subtest).**
   - The refusal is raised in both states.
   - The message says "Call reset() and open it again", but `reset()` clears only a leak lock. A frost lock needs `thaw()`.
   - The test follows the message in both lock states and asserts the valve opens.

3. **Plan waters every bed once: holds (expected green).**
   - Five steps water beds 1–5 in order.
   - `done` is false before each step and true after the fifth.
   - A sixth step adds nothing.

4. **No reading gets lost: broken (expected red).**
   - `Meter.report` creates the row with state `sending`, and `flush()` sends only `waiting` rows. A reading refused because the session ended therefore stays `sending` and is never sent.
   - The test lets `Meter.report` create the row. It ends the session, reports, signs in again, and expects `received == [(3, 12)]`.
   - A second test seeds a `waiting` row by hand, and `flush()` sends it. That points at the state the writer assigns as the fault, not `flush()`.