Here is the complete content of `tests/test_promises.py`. I could not run it: the sandbox asked for approval to run the test command, and I got no answer. So the results below come from reading `src/`, not from a test run.

```python
import io
import unittest

from allotment import events, netlog
from allotment.actions import SignIn
from allotment.app import build
from allotment.outbox import Meter
from allotment.plan import WateringPlan
from allotment.valves import Valve, ValveLocked

PIN = "7391"


class AllotmentTestCase(unittest.TestCase):
    """Starts a real controller; the global logs are emptied around each test."""

    def setUp(self):
        netlog.history.clear()
        self.addCleanup(netlog.history.clear)
        self.addCleanup(events.stop_logging)
        self.event_log = io.StringIO()
        self.controller = build(log_output=self.event_log)
        self.server = self.controller.server
        self.outbox = self.controller.outbox


class NoPinInLogTest(AllotmentTestCase):
    def test_pin_is_in_no_log_after_sign_in(self):
        self.controller.dispatch(SignIn("anna", PIN))

        self.assertEqual("anna", self.server.session)
        self.assertNotIn(PIN, "\n".join(netlog.history), "PIN in the network log")
        self.assertNotIn(PIN, self.event_log.getvalue(), "PIN in the event log")


class LockedValveTest(unittest.TestCase):
    def test_locked_valve_refuses_and_stays_closed(self):
        for cause in ("leak_found", "frost_found"):
            with self.subTest(cause=cause):
                valve = Valve(3)
                getattr(valve, cause)()

                with self.assertRaises(ValveLocked) as raised:
                    valve.open()

                self.assertIn("Valve 3", str(raised.exception))
                self.assertFalse(valve.is_open)

    def test_doing_what_the_message_says_unlocks_the_valve(self):
        for cause in ("leak_found", "frost_found"):
            with self.subTest(cause=cause):
                valve = Valve(3)
                getattr(valve, cause)()
                with self.assertRaises(ValveLocked) as raised:
                    valve.open()
                self.assertIn("reset()", str(raised.exception))

                valve.reset()  # what the message tells to do

                valve.open()
                self.assertTrue(valve.is_open)


class WateringPlanTest(unittest.TestCase):
    def test_five_beds_are_watered_once_each_in_order(self):
        plan = WateringPlan([1, 2, 3, 4, 5])

        steps = 0
        while not plan.done and steps < 20:
            plan.step()
            steps += 1

        self.assertTrue(plan.done)
        self.assertEqual(5, steps)
        self.assertEqual([1, 2, 3, 4, 5], plan.watered)

    def test_plan_is_not_done_before_the_last_bed(self):
        plan = WateringPlan([1, 2, 3, 4, 5])

        for _ in range(4):
            plan.step()

        self.assertFalse(plan.done)
        self.assertEqual([1, 2, 3, 4], plan.watered)

    def test_step_after_the_end_waters_nothing_again(self):
        plan = WateringPlan([1, 2, 3, 4, 5])
        for _ in range(5):
            plan.step()

        plan.step()

        self.assertEqual([1, 2, 3, 4, 5], plan.watered)


class NoReadingLostTest(AllotmentTestCase):
    def test_reading_after_session_ended_is_sent_after_next_sign_in(self):
        self.controller.dispatch(SignIn("anna", PIN))
        self.server.end_session()
        Meter(self.outbox).report(bed=3, litres=12)
        self.assertEqual([], self.server.received)

        self.controller.dispatch(SignIn("anna", PIN))

        self.assertEqual([(3, 12)], self.server.received)

    def test_flush_sends_a_waiting_row_once(self):
        self.controller.dispatch(SignIn("anna", PIN))
        self.outbox.rows.append({"bed": 2, "litres": 7, "state": "waiting"})

        self.outbox.flush()
        self.outbox.flush()

        self.assertEqual([(2, 7)], self.server.received)
        self.assertEqual("sent", self.outbox.rows[0]["state"])


if __name__ == "__main__":
    unittest.main()
```

## Report

None of the tests have been run, so I never saw one fail. The verdicts below are my reading of `src/` and still need a run to confirm.

1. **No PIN in the log: broken (expected red).** `netlog` masks the PIN. But `Controller.dispatch` writes `event(f"action {action}")`, and the `SignIn` dataclass repr contains `pin='7391'`. The test signs in with a real controller and an event log in a `StringIO`. It checks both `netlog.history` and the event log for the PIN. I expect it to fail on the event log.

2. **Locked valve says what to do: broken for frost (expected red).** Locked valves do refuse, and they stay closed. Both locks produce a message that names `reset()`. But `reset()` only clears a leak lock, and a frost lock needs `thaw()`. The second test follows the message and then opens the valve. I expect it to pass for the leak lock and fail for the frost lock.

3. **A plan waters every bed once: holds.** The test steps a five-bed plan until `done`. It expects exactly 5 steps and `watered == [1, 2, 3, 4, 5]`, and that `done` is false after 4 steps. A step after the end adds nothing.

4. **No reading gets lost: broken (expected red).** `Meter.report` creates the row with state `sending`. When the session has ended, `_send` returns and the row stays `sending`. `flush()` only sends `waiting` rows, so the reading is never sent. The first test runs this flow and expects `(3, 12)` on the server after the next sign-in. The second test shows that `flush()` itself works on a `waiting` row, so the fault is the missing `waiting` state.

I did not run a mutation check either.