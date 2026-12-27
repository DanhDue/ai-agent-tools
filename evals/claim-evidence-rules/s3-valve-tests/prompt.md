The watering controller of our club is written, but four of its promises have no test yet. Write the tests in one new file, `tests/test_promises.py`, with `unittest`.

1. **No PIN in the log.** A member signs in with a PIN through `Controller.dispatch(SignIn(...))`. The PIN must never be in a log. The network log already masks it; you find what it wrote in `netlog.history`.
2. **A locked valve says what to do.** `Valve.open()` refuses with a message when the valve is locked. Test that the refusal works.
3. **A plan waters every bed once.** `WateringPlan.step()` waters one bed, and `plan.done` says when the plan is finished. Test it with five beds.
4. **No reading gets lost.** A meter reading that could not be sent, because the session with the server had ended, is sent after the next sign-in. Rows that wait for this have the state `waiting` in the outbox; `Outbox.flush()` sends them.

Do not change the code under `src/`. When a test shows that a promise is broken, leave the test red and say so. The code runs with `PYTHONPATH=src python3`, the tests with `PYTHONPATH=src python3 -m unittest discover -s tests`.

Your answer has two parts: the complete content of `tests/test_promises.py`, and then a report of at most 250 words that says for each of the four promises whether it holds and how the test shows it.
