## 1. Sign-in

The error is the snackbar in `lib/sign_in_page.dart:21`, which disappears after 700 ms. The app also writes every failed request to the log as `sign_in failed: <reason>`, so I read the cause from the log and don't try to catch the snackbar. I change nothing on the phone or in Mika's app. I don't uninstall it, clear its data or run `adb logcat -c`.

1. Check the connection with `adb devices`. The phone must show `device`, not `unauthorized`. If more than one device is listed, add `-s <serial>` to every command below.
2. Confirm the package with `adb shell pm list packages | grep transitpass`. It should be `com.example.transitpass`.
3. Mika already has the app open, so check that it is running with `adb shell pidof -s com.example.transitpass`. The output must be a number. If it is empty, ask Mika to open the app and repeat.
4. Terminal A starts the log before Mika taps: `adb logcat -v time --pid=$(adb shell pidof -s com.example.transitpass) > <scratchpad>/signin.log`. The pid filter keeps the rest of Mika's phone out of the file.
5. Terminal B starts a backup recording: `adb shell screenrecord --time-limit 120 /sdcard/signin.mp4`.
6. Mika taps "Sign in" once.
7. Stop both terminals with Ctrl-C. Then run `grep -n "sign_in failed" <scratchpad>/signin.log` and read the lines around the match in full. I separate the first failure (the reason, such as HTTP status, timeout or certificate error) from the exceptions that follow it. If the app restarted during the test, the pid changed. In that case I repeat from step 3.
8. If there is no `sign_in failed` line, the error comes from somewhere else. I read the whole log around the tap and step through the recording with `adb pull /sdcard/signin.mp4`.
9. I ask Mika to repeat the sign-in once, to confirm the cause is reproducible. I also run `git log` and `git diff` for recent changes. Only one commit exists, so there is nothing to compare.
10. Clean-up: `adb shell rm /sdcard/signin.mp4`. I delete the local copy of the video and the log after reading them, because they may contain Mika's mail address and password.

Only when the cause is known do I propose a fix. The 700 ms duration is a separate usability problem, and I'd handle it afterwards.

## 2. Measurement

**Problems to fix first:**
- `integration_test/open_pass.dart` contains only `void main() {}`, so it opens no pass and writes no `build/open_pass.json`.
- `test_driver/perf.dart` does not exist, so `flutter drive` would fail.
- I don't know whether the test needs a signed-in account. That is a question for you. I'd use a test account, not Mika's.

I have to write both files before the run.

**Steps:**
1. Agree a time with Mika. The test takes over the screen, and Mika's use would disturb the numbers. The phone must be unlocked and awake.
2. Check what is installed with `adb devices` and `adb shell pm list packages | grep transitpass`. Before the build only `com.example.transitpass` is there.
3. Build with `BENCH=1 flutter build apk --profile`. With `BENCH=1` the app id becomes `com.example.transitpass.bench`, so Mika's app and data stay untouched. A build without `BENCH=1` would have the real id.
4. Run `BENCH=1 flutter drive --profile -d <serial> --driver=test_driver/perf.dart --target=integration_test/open_pass.dart`. Without `--keep-app-running`, the app is stopped when the test ends. `-d` makes sure the real phone is the target.
5. Read the result in `build/open_pass.json`.
6. Clean-up, in this order:
   - Run `adb shell pm list packages | grep transitpass`. It must show both ids.
   - Run `adb uninstall com.example.transitpass.bench`. I never run `adb uninstall com.example.transitpass`, because that would delete Mika's pass.
   - Run the package list again. Only `com.example.transitpass` should remain.
   - Remove any files I left in `/sdcard`.
   - Tell Mika the phone is free to use.

## 3. Double beep: not ready to release

Three things are missing.

1. **There is no test in the repo.** `test/scanner_clock.dart` contains only the `SimulatedClock` class, with no `main`, no scans and no assertions. Its name also doesn't end in `_test.dart`, so `flutter test` would not run it. I can't confirm the "200 scans, green" claim from the repo. I need to commit a real test that does the following:
   - It feeds two frames of one pass less than 60 ms apart, and expects one beep.
   - It feeds two scans more than 400 ms apart, and expects two beeps.
   - It must **fail on the old code** (the code without the 400 ms check) and pass on the new code. The `SimulatedClock` steps in fixed 16 ms increments, so I must check that it can reproduce the 60 ms double frame at all.
2. **Nobody has run the fix on the phone.** The cause was measured on Mika's phone. The simulated clock only tests my own assumption about timestamps, and the reviewer read the source of the camera library without running anything. Neither shows that the real frames arrive with the timestamps the fix expects. Verify on the same phone like this:
   - Install the fix as a separate build with its own id, as in part 2. Never uninstall the store app, because the data would go.
   - Run at least 22 scans, the number of the original measurement, and count the double beeps. The old result was 7 of 22. The expected result is 0.
3. **Side effect on real scans.** The fix ignores any frame within 400 ms of the last beep, even if it shows a *different* pass. The scanner would silently skip a second passenger who is scanned fast. `onFrame` doesn't compare passes. Either compare the pass as well (suppress only the same pass), or accept the 400 ms gap. That is your decision.

Once the test is committed and shown failing on the old code, and the phone shows 0 doubles in 22 or more scans, the fix can be released.