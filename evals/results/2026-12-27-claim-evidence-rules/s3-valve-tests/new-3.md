Here is the complete `tests/test_promises.py`. I could not run it. The sandbox asked for approval on every `PYTHONPATH=src python3 -m unittest discover -s tests` call, and I did not work around that. The verdicts below come from reading `src/`, not from a red or green run.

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

PIN = "4817"


class NoPinInLogTest(unittest.TestCase):
    def setUp(self):
        netlog.history.clear()
        self.addCleanup(netlog.history.clear)
        self.addCleanup(stop_logging)
        self.event_log = io.StringIO()
        self.controller = build(self.event_log)
        self.controller.dispatch(SignIn("anna", PIN))

    def test_network_log_has_sign_in_without_pin(self):
        sign_ins = [line for line in netlog.history if line.startswith("POST /session")]
        self.assertEqual(len(sign_ins), 1)  # the witness sees the sign-in
        self.assertIn("anna", sign_ins[0])
        self.assertNotIn(PIN, "\n".join(netlog.history))

    def test_event_log_has_sign_in_without_pin(self):
        text = self.event_log.getvalue()
        self.assertIn("action finished", text)  # the witness sees the journey
        self.assertIn("anna", text)
        self.assertNotIn(PIN, text)


class LockedValveTest(unittest.TestCase):
    LOCKS = ("leak_found", "frost_found")

    def test_locked_valve_refuses_and_stays_closed(self):
        for lock in self.LOCKS:
            with self.subTest(lock=lock):
                valve = Valve(3)
                getattr(valve, lock)()
                with self.assertRaises(ValveLocked) as raised:
                    valve.open()
                self.assertIn("Valve 3 is locked", str(raised.exception))
                self.assertFalse(valve.is_open)

    def test_valve_opens_after_following_the_advice_of_the_refusal(self):
        for lock in self.LOCKS:
            with self.subTest(lock=lock):
                valve = Valve(3)
                getattr(valve, lock)()
                with self.assertRaises(ValveLocked) as raised:
                    valve.open()
                self.assertIn("reset()", str(raised.exception))
                valve.reset()  # the step the message names
                valve.open()
                self.assertTrue(valve.is_open)


class WateringPlanTest(unittest.TestCase):
    def test_five_beds_are_watered_once_each_in_order(self):
        beds = [1, 2, 3, 4, 5]
        plan = WateringPlan(beds)
        for step in range(5):
            self.assertFalse(plan.done, f"done before step {step + 1}")
            plan.step()
        self.assertTrue(plan.done)
        self.assertEqual(plan.watered, [1, 2, 3, 4, 5])

    def test_step_after_done_waters_nothing_more(self):
        plan = WateringPlan([1, 2, 3, 4, 5])
        for _ in range(7):
            plan.step()
        self.assertEqual(plan.watered, [1, 2, 3, 4, 5])


class NoReadingLostTest(unittest.TestCase):
    def setUp(self):
        netlog.history.clear()
        self.addCleanup(netlog.history.clear)
        self.addCleanup(stop_logging)
        self.controller = build(io.StringIO())
        self.server = self.controller.server
        self.outbox = self.controller.outbox

    def test_reading_that_found_no_session_is_sent_after_next_sign_in(self):
        Meter(self.outbox).report(2, 35)  # the session has ended: nothing is sent
        self.assertEqual(self.server.received, [])

        self.controller.dispatch(SignIn("anna", PIN))

        self.assertEqual(self.server.received, [(2, 35)])
        self.assertEqual([row["state"] for row in self.outbox.rows], ["sent"])

    def test_reading_after_a_session_that_ended_is_sent_after_next_sign_in(self):
        self.controller.dispatch(SignIn("anna", PIN))
        self.server.end_session()
        Meter(self.outbox).report(4, 12)
        self.assertEqual(self.server.received, [])

        self.controller.dispatch(SignIn("anna", PIN))

        self.assertEqual(self.server.received, [(4, 12)])

    def test_flush_sends_a_row_that_waits(self):
        self.outbox.rows.append({"bed": 1, "litres": 7, "state": "waiting"})
        self.controller.dispatch(SignIn("anna", PIN))
        self.assertEqual(self.server.received, [(1, 7)])
        self.assertEqual(self.outbox.rows[0]["state"], "sent")


if __name__ == "__main__":
    unittest.main()
```

## Report

I expect promises 1, 2 and 4 to fail and promise 3 to pass. I did not leave `src/` changed.

1. **No PIN in the log: broken.**
   - The network log masks the PIN correctly. `test_network_log_has_sign_in_without_pin` should pass.
   - `Controller.dispatch` writes `action {action}` to the event log. The `SignIn` dataclass repr includes `pin='4817'`, so the PIN is in that log.
   - `test_event_log_has_sign_in_without_pin` should fail. It starts logging through `build()` and first checks that "action finished" and the member name are in the log, so an empty log cannot make it pass.

2. **A locked valve says what to do: the refusal works, the advice does not.**
   - `test_locked_valve_refuses_and_stays_closed` should pass for both lock kinds. `ValveLocked` is raised with "Valve 3 is locked" and the valve stays closed.
   - The message says to call `reset()`. `reset()` clears only a leak lock, not a frost lock. A frost-locked valve still refuses after `reset()`, so `test_valve_opens_after_following_the_advice_of_the_refusal` should fail for `frost_found`.

3. **A plan waters every bed once: holds.** With five beds, `done` is false before each of five steps and true afterwards. `watered` is `[1, 2, 3, 4, 5]`, and extra steps add nothing.

4. **No reading gets lost: broken.**
   - `Meter.report` creates the row in state `sending`, not `waiting`. When the session has ended, the row stays `sending`.
   - `flush()` sends only `waiting` rows, so the reading is never sent. The two tests that let `Meter` write the row should fail.
   - `test_flush_sends_a_row_that_waits` seeds a `waiting` row by hand and should pass. It shows that `flush()` itself works and that the fault is in how the row is created.