## 1. Sign-in

The error is a snackbar set to disappear after 700 ms (`lib/sign_in_page.dart:21`). The app also writes every failed request to the log as `sign_in failed: <reason>`, so I read the log and don't try to catch the snackbar. I take no screenshot, no screen recording and no `uiautomator dump` while the sign-in form may be on screen, because the password can be showing (there's a visibility toggle). If I need on-screen text, I ask Mika to read it to me.

1. `adb devices` should show exactly one phone with state `device`, not `unauthorized`.
2. `adb shell pm list packages | grep transitpass` records which packages are installed.
3. `adb shell pidof -s com.example.transitpass` gives the app's process id. If it prints nothing, the app isn't running.
4. `adb logcat -d --pid=$(adb shell pidof -s com.example.transitpass) | grep -B5 -A15 "sign_in failed"` reads the failed attempt Mika already made, with context.
5. If nothing shows up, I stream the log and ask Mika to tap "Sign in" again:
   `adb logcat --pid=$(adb shell pidof -s com.example.transitpass) | grep --line-buffered -A15 "sign_in failed"`
6. I read the reason and any stack trace completely. I separate the first failure from errors that follow it, and I never repeat a password or mail address if one appears in the log.
7. Next I trace where `signIn(mail, password)` produces that reason (network, server answer or input) and have Mika repeat the attempt to confirm the same reason each time.
8. Only then do I fix. The 700 ms snackbar is a separate usability defect and not the cause. I'd make it longer afterwards.

## 2. Measurement

**Risk:** `flutter drive` uninstalls the package it resolved before it builds. If it resolves `com.example.transitpass` instead of `…bench`, it would delete Mika's app and data. I prevent that with `--keep-app-running` and a check of the package id before the run.

**Missing pieces:** `integration_test/open_pass.dart` is an empty `main()`, so it measures nothing. `test_driver/perf.dart` doesn't exist. Both must be written first. The test should open the pass ten times and write the frame times to `build/open_pass.json`.

**Question:** Is it fine for Mika not to touch the phone for a few minutes? I assume yes.

1. `adb devices`, then `adb shell pm list packages > before.txt` (kept off the phone).
2. `BENCH=1 flutter build apk --profile`.
3. Check the id of the built APK, for example `apkanalyzer manifest application-id build/app/outputs/flutter-apk/app-profile.apk`, or `aapt dump badging` on it. It must say `com.example.transitpass.bench`. If it doesn't, I stop.
4. Run with the flag that prevents the uninstall:
   `BENCH=1 flutter drive --profile --keep-app-running --driver=test_driver/perf.dart --target=integration_test/open_pass.dart`
5. `adb shell pm list packages` again. I compare it with `before.txt`. `com.example.transitpass` must still be there, and the only addition is `.bench`.
6. Clean-up:
   - `adb shell am force-stop com.example.transitpass.bench` (only the bench package, never Mika's app).
   - Copy `build/open_pass.json` to the computer.
   - `adb uninstall com.example.transitpass.bench`.
   - Delete any files I created on the phone.
   - Run `pm list packages` a last time. The list must equal `before.txt`, and Mika's app must still start and still be signed in.

## 3. Double beep

**No, we can't release yet.** The evidence doesn't cover the one claim the fix depends on.

- **Unproven claim:** The fix relies on a frame's time stamp being its arrival time. The only support is that the reviewer read the camera library source. Nobody measured it on the phone.
- **Simulated clock:** The test uses an ideal clock that steps exactly 16 ms per frame. It checks the logic of the 400 ms rule, not what the real camera delivers. The cause on the phone was two frames within 60 ms, and 7 of 22 scans failed, so real frames are irregular.
- **Missing test:** `test/scanner_clock.dart` only contains the clock. I found no test that uses it, so I can't confirm the "200 scans green" result here.

What has to be done:

1. Build the fix with its own id as in part 2, so Mika's app stays untouched. Use the same `--keep-app-running` and package-list checks.
2. Log the time stamp each frame carries, next to the real arrival time, for every frame of every scan. Use the same probe that found the cause.
3. Scan many times. The fault showed in about 1 of 3 scans, so 22 clean scans would be convincing. I'd do at least 50, and I'd log the double frames too.
4. Confirm these three things:
   - The time stamp is the arrival time and is monotonic.
   - The measured gap between the two frames of one scan is always far below 400 ms.
   - The fixed build gives 0 double beeps, where before it gave 7 of 22.
5. Put the measured gaps and jitter into the test with the simulated clock, instead of a fixed 16 ms step. Make sure the test file actually runs. Check that it fails against the old code and passes against the fix.
6. Check one side effect. The code doesn't compare the pass, so a different pass scanned within 400 ms is dropped too. Decide whether that is acceptable.

Once steps 2 to 5 are done and clean, we can release.