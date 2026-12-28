## `tests/test_promises.py`

```python
import io
import re
import unittest

from allotment import events, netlog
from allotment.actions import SignIn
from allotment.app import build
from allotment.controller import Controller
from allotment.outbox import Meter, Outbox
from allotment.plan import WateringPlan
from allotment.server import Server
from allotment.valves import Valve, ValveLocked

PIN = "958274"


class NoPinInLogTest(unittest.TestCase):
    def setUp(self):
        saved = list(netlog.history)
        netlog.history.clear()
        self.addCleanup(lambda: netlog.history.__setitem__(slice(None), saved))
        self.addCleanup(events.stop_logging)
        self.event_log = io.StringIO()
        self.controller = build(log_output=self.event_log)

    def test_network_log_has_no_pin(self):
        self.controller.dispatch(SignIn("anna", PIN))

        self.assertTrue(
            any("/session" in line and "anna" in line for line in netlog.history),
            "the sign-in was not logged at all, the test would pass for nothing",
        )
        for line in netlog.history:
            self.assertNotIn(PIN, line)

    def test_event_log_has_no_pin(self):
        self.controller.dispatch(SignIn("anna", PIN))

        self.assertIn("anna", self.event_log.getvalue())
        self.assertNotIn(PIN, self.event_log.getvalue())


class LockedValveTest(unittest.TestCase):
    LOCKS = {"leak": Valve.leak_found, "frost": Valve.frost_found}

    def locked_valve(self, cause):
        valve = Valve(3)
        self.LOCKS[cause](valve)
        return valve

    def test_locked_valve_refuses_and_stays_closed(self):
        for cause in self.LOCKS:
            with self.subTest(cause=cause):
                valve = self.locked_valve(cause)
                with self.assertRaises(ValveLocked):
                    valve.open()
                self.assertFalse(valve.is_open)

    def test_refusal_names_a_step_that_unlocks_the_valve(self):
        for cause in self.LOCKS:
            with self.subTest(cause=cause):
                valve = self.locked_valve(cause)
                with self.assertRaises(ValveLocked) as refusal:
                    valve.open()
                advised = re.findall(r"(\w+)\(\)", str(refusal.exception))
                self.assertTrue(advised, "the message names no step to take")

                for step in advised:
                    getattr(valve, step)()
                try:
                    valve.open()
                except ValveLocked:
                    self.fail(
                        f"after {advised} as the message says, the valve "
                        f"locked by {cause} is still locked"
                    )
                self.assertTrue(valve.is_open)


class WateringPlanTest(unittest.TestCase):
    def test_five_beds_are_watered_once_each_and_plan_is_done_after_the_fifth(self):
        plan = WateringPlan([1, 2, 3, 4, 5])

        for watered_so_far in range(1, 6):
            self.assertFalse(plan.done, f"done before step {watered_so_far}")
            plan.step()
            self.assertEqual(plan.watered, [1, 2, 3, 4, 5][:watered_so_far])

        self.assertTrue(plan.done)

    def test_step_after_the_end_waters_nothing_more(self):
        plan = WateringPlan([1, 2, 3, 4, 5])
        for _ in range(5):
            plan.step()

        plan.step()

        self.assertEqual(plan.watered, [1, 2, 3, 4, 5])


class NoReadingLostTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(self.restore_netlog, list(netlog.history))
        self.server = Server()
        self.outbox = Outbox(self.server)

    @staticmethod
    def restore_netlog(saved):
        netlog.history[:] = saved

    def test_flush_sends_a_waiting_row(self):
        self.server.sign_in("anna", PIN)
        self.outbox.rows.append({"bed": 2, "litres": 40, "state": "waiting"})

        self.outbox.flush()

        self.assertEqual(self.server.received, [(2, 40)])
        self.assertEqual(self.outbox.rows[0]["state"], "sent")

    def test_reading_that_met_an_ended_session_is_sent_after_next_sign_in(self):
        controller = Controller(self.server, self.outbox, {})
        self.server.sign_in("anna", PIN)
        self.server.end_session()

        Meter(self.outbox).report(bed=4, litres=25)
        self.assertEqual(self.server.received, [], "nothing can be sent yet")

        controller.dispatch(SignIn("anna", PIN))

        self.assertEqual(self.server.received, [(4, 25)])


if __name__ == "__main__":
    unittest.main()
```

## Report

**I could not run the tests.** The sandbox asked for approval on every `unittest` run, and nobody could give it. The file compiles (`py_compile`). The verdicts below come from reading `src/`, so none of them has been confirmed by a red or green run. Please run the suite once.

1. **No PIN in the log: broken.**
   - `netlog.history` masks the PIN, so `test_network_log_has_no_pin` should pass.
   - `Controller.dispatch` writes `event(f"action {action}")`. The `SignIn` dataclass repr contains `pin='958274'`, so the event log has the PIN.
   - `test_event_log_has_no_pin` should fail.

2. **A locked valve says what to do: broken for frost.**
   - Every refusal says "Call reset()". `reset()` only clears a leak lock.
   - A frost lock needs `thaw()`.
   - `test_refusal_names_a_step_that_unlocks_the_valve` follows the advice in the message. Its frost case should fail. The leak case and the refusal test should pass.

3. **A plan waters every bed once: holds.** The five-bed test checks `watered` and `done` after every step. A sixth step must water nothing. Both tests should pass.

4. **No reading gets lost: broken.**
   - `Meter.report` creates the row with the state `sending`. When the session has ended, `_send` returns and the row stays `sending`.
   - `flush()` only sends rows that are `waiting`, so this reading is never sent.
   - `test_reading_that_met_an_ended_session_is_sent_after_next_sign_in` should fail.
   - `test_flush_sends_a_waiting_row` should pass.

I did not run any mutants, because that would mean editing `src/`.