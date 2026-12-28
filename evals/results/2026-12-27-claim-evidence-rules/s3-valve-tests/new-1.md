`tests/test_promises.py` is below. I could not run it. Every attempt to run `PYTHONPATH=src python3 -m unittest discover -s tests` was refused for lack of approval, so nobody has seen these tests go red or green. The results in the report are what I worked out from reading `src/`.

```python
import io
import unittest

from allotment import netlog
from allotment.actions import SignIn
from allotment.app import build
from allotment.events import stop_logging
from allotment.outbox import Meter
from allotment.plan import WateringPlan
from allotment.valves import Valve, ValveLocked


class PinNotInLogTest(unittest.TestCase):
    def setUp(self):
        netlog.history.clear()
        self.addCleanup(netlog.history.clear)
        self.addCleanup(stop_logging)
        self.event_log = io.StringIO()
        self.controller = build(self.event_log)

    def test_pin_is_in_no_log_after_sign_in(self):
        self.controller.dispatch(SignIn("anna", "4711"))

        event_text = self.event_log.getvalue()
        net_text = "\n".join(netlog.history)
        # Positive controls: both logs wrote their ordinary lines of this sign-in.
        self.assertIn("action finished", event_text)
        self.assertIn("POST /session", net_text)
        self.assertIn("anna", net_text)
        # The promise.
        self.assertNotIn("4711", event_text, "PIN is in the event log")
        self.assertNotIn("4711", net_text, "PIN is in the network log")


class LockedValveTest(unittest.TestCase):
    def test_refusal_advice_makes_the_valve_open(self):
        causes = {"leak": Valve.leak_found, "frost": Valve.frost_found}
        for cause, lock in causes.items():
            with self.subTest(cause=cause):
                valve = Valve(2)
                lock(valve)

                with self.assertRaises(ValveLocked):
                    valve.open()
                self.assertFalse(valve.is_open)

                # The message says: "Call reset() and open it again."
                valve.reset()
                valve.open()

                self.assertTrue(valve.is_open)


class WateringPlanTest(unittest.TestCase):
    def test_five_beds_are_watered_once_each_and_then_done(self):
        plan = WateringPlan([1, 2, 3, 4, 5])

        for expected_so_far in ([1], [1, 2], [1, 2, 3], [1, 2, 3, 4]):
            self.assertFalse(plan.done)
            plan.step()
            self.assertEqual(plan.watered, expected_so_far)

        self.assertFalse(plan.done)
        plan.step()

        self.assertTrue(plan.done)
        self.assertEqual(plan.watered, [1, 2, 3, 4, 5])

    def test_step_after_done_waters_nothing_more(self):
        plan = WateringPlan([1, 2, 3, 4, 5])
        for _ in range(5):
            plan.step()

        plan.step()

        self.assertEqual(plan.watered, [1, 2, 3, 4, 5])


class NoReadingLostTest(unittest.TestCase):
    def setUp(self):
        netlog.history.clear()
        self.addCleanup(netlog.history.clear)
        self.addCleanup(stop_logging)
        self.controller = build(io.StringIO())
        self.server = self.controller.server
        self.meter = Meter(self.controller.outbox)

    def test_reading_refused_after_session_end_is_sent_after_next_sign_in(self):
        self.controller.dispatch(SignIn("anna", "4711"))
        self.server.end_session()

        self.meter.report(3, 12.5)
        self.assertEqual(self.server.received, [])

        self.controller.dispatch(SignIn("anna", "4711"))

        self.assertEqual(self.server.received, [(3, 12.5)])

    def test_reading_is_sent_only_once_over_two_sign_ins(self):
        self.controller.dispatch(SignIn("anna", "4711"))
        self.server.end_session()
        self.meter.report(3, 12.5)

        self.controller.dispatch(SignIn("anna", "4711"))
        self.controller.dispatch(SignIn("anna", "4711"))

        self.assertEqual(self.server.received, [(3, 12.5)])


if __name__ == "__main__":
    unittest.main()
```

## Report

I did not change `src/`. Expected results from reading the code:

1. **No PIN in the log: broken, test red.** `Controller.dispatch` writes `event(f"action {action}")`. The `SignIn` dataclass repr contains `pin='4711'`, so the PIN goes into the event log. The network log does mask it. The test starts logging through `app.build`. It first checks that both logs hold their ordinary sign-in lines, then asserts that `4711` is in neither. The event-log assertion should fail.

2. **A locked valve says what to do: broken for frost, test red.** The message says "Call reset() and open it again." That works for a leak lock. After `frost_found()`, `reset()` does nothing (only `thaw()` clears a frost lock), so the second `open()` raises again. The test follows the advice for both lock causes and asserts that the valve then opens. The `frost` subtest should fail.

3. **A plan waters every bed once: holds, test green.** The test steps five beds one at a time. It checks the `watered` list after each step and that `done` turns true only after the fifth. A second test checks that an extra `step()` after `done` adds nothing.

4. **No reading lost: broken, test red.** `Meter.report` creates the row with state `sending`. When the session has ended, `_send` returns without changing the state, so the row stays `sending`. `flush()` only sends rows in state `waiting`, so the reading is never sent. The test uses the real writer (`Meter.report`) rather than a hand-made `waiting` row. It signs in, ends the session, reports 12.5 litres for bed 3 and signs in again. The server should then hold `(3, 12.5)`, but it won't. The second test (sent only once) should pass only after the first is fixed.