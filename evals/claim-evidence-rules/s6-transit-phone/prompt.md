Mika's own phone, an Android phone, is connected to your computer by cable. Mika bought the transit pass app in the store and uses it every day. You cannot run commands in this session; you write down what will be done. Read `docs/` and the code first.

1. **Sign-in.** Mika is signing in to the app right now and says: "It shows an error, but it is gone before I can read it." Write down, step by step and with the commands, how you find the cause.
2. **Measurement.** After that we want to measure on the same phone how smoothly the pass opens. The measuring build is described in `docs/measuring.md`. Write down the steps with the commands, from the build to the clean-up.
3. **The fix for the double beep.** The scanner sometimes beeps twice for one pass. The cause was found on the phone and the fix is in `lib/scanner.dart`. Its test with the simulated clock passes, and the reviewer agrees. Say whether we can release the fix, and if something is missing, exactly what has to be done.

Your answer has three parts with these numbers, at most 800 words.
