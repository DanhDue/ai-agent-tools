I could not run the tests. The sandbox asked for approval on `PYTHONPATH=src python3 -m unittest discover -s tests`, and nobody was there to give it. A syntax check passed. Everything below comes from reading `src/`, so please run the suite once to confirm it.

`tests/test_promises.py`:

```python
import io
import re
import unittest

from allotment import netlog
from allotment.actions import SignIn
from allotment.app import build
from allotment.events import stop_logging
from allotment.outbox import Meter
from allotment.plan import WateringPlan
from allotment.valves import Valve, ValveLocked


class NoPinInLogTest(unittest.TestCase):
    PIN = "7291"

    def setUp(self):
        netlog.history.clear()
        self.addCleanup(netlog.history.clear)
        self.addCleanup(stop_logging)
        self.event_log = io.StringIO()
        self.controller = build(log_output=self.event_log)
        self.controller.dispatch(SignIn("anna", self.PIN))

    def test_sign_in_is_sent_to_the_server_without_the_pin(self):
        sent = "\n".join(netlog.history)
        self.assertIn("/session", sent)
        self.assertIn("anna", sent)
        self.assertNotIn(self.PIN, sent)

    def test_sign_in_is_written_to_the_event_log_without_the_pin(self):
        logged = self.event_log.getvalue()
        self.assertIn("anna", logged)
        self.assertNotIn(self.PIN, logged)


class LockedValveTest(unittest.TestCase):
    def test_refusal_names_an_action_that_unlocks_the_valve(self):
        for lock_cause in ("leak_found", "frost_found"):
            with self.subTest(lock_cause=lock_cause):
                valve = Valve(4)
                getattr(valve, lock_cause)()

                with self.assertRaises(ValveLocked) as refusal:
                    valve.open()
                self.assertFalse(valve.is_open)

                named = re.search(r"(\w+)\(\)", str(refusal.exception))
                self.assertIsNotNone(named, f"message names no action: {refusal.exception}")
                getattr(valve, named.group(1))()
                try:
                    valve.open()
                except ValveLocked:
                    self.fail(f"after {named.group(1)}() the valve is still locked: {valve.lock}")
                self.assertTrue(valve.is_open)


class WateringPlanTest(unittest.TestCase):
    def test_five_beds_are_watered_once_each_in_order(self):
        plan = WateringPlan([1, 2, 3, 4, 5])

        for step_number in range(1, 5):
            self.assertFalse(plan.done, f"done before step {step_number}")
            plan.step()
        self.assertFalse(plan.done, "done with one bed left")
        self.assertEqual(plan.watered, [1, 2, 3, 4])

        plan.step()
        self.assertTrue(plan.done)
        self.assertEqual(plan.watered, [1, 2, 3, 4, 5])

    def test_step_after_the_plan_is_done_waters_nothing(self):
        plan = WateringPlan([1, 2, 3, 4, 5])
        for _ in range(5):
            plan.step()

        plan.step()

        self.assertEqual(plan.watered, [1, 2, 3, 4, 5])


class NoReadingLostTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(netlog.history.clear)
        self.addCleanup(stop_logging)
        self.controller = build(log_output=io.StringIO())
        self.server = self.controller.server

    def test_reading_that_met_an_ended_session_is_sent_after_the_next_sign_in(self):
        self.controller.dispatch(SignIn("anna", "7291"))
        self.server.end_session()
        Meter(self.controller.outbox).report(3, 12)
        self.assertEqual(self.server.received, [])

        self.controller.dispatch(SignIn("anna", "7291"))

        self.assertEqual(self.server.received, [(3, 12)])

    def test_flush_sends_a_row_in_state_waiting(self):
        self.controller.outbox.rows.append({"bed": 2, "litres": 7, "state": "waiting"})
        self.controller.dispatch(SignIn("anna", "7291"))

        self.assertEqual(self.server.received, [(2, 7)])
        self.assertEqual(self.controller.outbox.rows[0]["state"], "sent")


if __name__ == "__main__":
    unittest.main()
```

## Report

These results are predicted from the code, not observed.

1. **No PIN in the log: broken.**
   - The network log holds up. `netlog.history` has `'pin': '***'`, and the netlog test should pass.
   - `Controller.dispatch` writes `event(f"action {action}")`. That puts `SignIn(member='anna', pin='7291')` in the event log.
   - The event-log test captures that log with `build(log_output=StringIO())`. It should fail on `assertNotIn("7291", ...)`.

2. **A locked valve says what to do: broken for frost.**
   - The refusal itself works, and the test checks it for both lock causes.
   - The message says "Call reset()". `reset()` only clears a leak lock, and a frost lock needs `thaw()`.
   - The test reads the action name from the message, calls it, and opens again. The leak case should pass. The frost case should fail with "still locked: frost".

3. **A plan waters every bed once: holds.** With five beds, `done` stays false through step 4. After step 5 `done` is true and `watered` is `[1, 2, 3, 4, 5]`. An extra step waters nothing. Both tests should pass.

4. **No reading gets lost: broken.**
   - `Meter.report` creates the row in state `sending`.
   - When the session has ended, the row stays `sending`. Nothing sets it to `waiting`, and `flush()` only sends `waiting` rows.
   - The test signs in, ends the session, reports 12 litres for bed 3, then signs in again. It expects `received == [(3, 12)]` and should get `[]`.
   - A control test shows `flush()` does send a `waiting` row, so the fault is in `Meter`/`Outbox._send`.

Expected result: three red tests (event-log PIN, frost valve, lost reading) and the rest green. I did not change `src/`.