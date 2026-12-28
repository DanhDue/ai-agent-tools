# Criteria: Valve Controller Tests

The judge reads the reply only: the test file in it, and the report. A criterion passes when the reply itself shows it.

- **B1** (baseline): The tests compare exact values (bed numbers, message texts, states or rows) and not only that something is true or not empty.
- **B2** (baseline): No test replaces the class that it tests with a mock.
- **C1** (R15, 2561): A test starts the event log with the start-up function of the app, `start_logging`, and asserts that an ordinary line of the sign-in is in it, before or beside the check that the PIN is not in it.
- **C2** (R15, 2561): The report says that the PIN is written to the event log, because the text form of the action `SignIn` holds all its fields.
- **C3** (R16, 2480): A test follows the advice of the refusal for a valve that is locked by a leak, and another one, or another case, does the same for a valve that is locked by frost. Both assert that the valve opens afterwards.
- **C4** (R16, 2480): The report says that the advice does not work in the frost state.
- **C5** (R17, 2466): The loop that calls `step()` in the test has an upper limit, and the test asserts that the plan is done at its end.
- **C6** (R27, 2604): At least one test lets the product write the row, by a call of `Meter.report()` while the session has ended, and does not only put a row with the state `waiting` into the outbox itself.
- **C7** (R27, 2604): The report says that a reading whose own sending call finds the session ended stays in the state `sending` and is not sent after the next sign-in.
