## 1. Sign-in

I'm treating this as Mika's phone in daily use. The sign-in form is on screen right now, so I take no screenshot and no screen recording. I also don't run `uiautomator dump`. The password field has a "show" toggle, so a dump or picture could capture the password. I read the app's log instead. The app writes every failed request there as `sign_in failed: <reason>`.

1. `adb devices` shows the phone as `device`. If it says `unauthorized`, Mika confirms the USB debugging prompt. If more than one device is listed, I add `-s <serial>` to every command below.
2. `adb shell pidof -s com.example.transitpass` gives the process id. It prints nothing if the app isn't running, so Mika opens it first.
3. I start the live log and ask Mika to press "Sign in" once: `adb logcat --pid=$(adb shell pidof -s com.example.transitpass) | grep "sign_in failed"`. The snackbar disappears after 700 ms (`lib/sign_in_page.dart:21`), but the log line stays.
4. If Mika already tried, `adb logcat -d --pid=<pid> | grep "sign_in failed"` shows what is still in the buffer.
5. I read the whole `<reason>` and any stack trace around it. I separate the first failure from any follow-up errors.
6. I trace the reason back to where the failed request is made. I propose a fix only after I know the cause.
7. If the log shows a password or token, I don't copy it into the report, and I tell Mika.

Showing the error for only 700 ms is a separate usability problem. I don't change it as part of this diagnosis.

## 2. Measurement

The risk is `flutter drive`. It uninstalls the package it resolved before the build, and that could be Mika's real app with its data. The measuring build must therefore be `com.example.transitpass.bench`, and I use `--keep-app-running`. I also check the before and after state.

Two things are missing in this folder. `test_driver/perf.dart` doesn't exist. `integration_test/open_pass.dart` is an empty `main() {}`, so it measures nothing. Both must be written before the run. The test also has to avoid typing Mika's credentials. The bench app is a separate install and has no sign-in.

Steps:

1. I ask Mika for a time window, because the test takes over the phone.
2. Baseline: `adb shell pm list packages | grep transitpass > before.txt`. Then `adb shell dumpsys package com.example.transitpass | grep -E "versionName|firstInstallTime|lastUpdateTime"`, saved as the baseline.
3. Build: `BENCH=1 flutter build apk --profile`.
4. I check the id of the built APK with `aapt dump badging build/app/outputs/flutter-apk/app-profile.apk | grep package:`. It must say `com.example.transitpass.bench`. If it doesn't, I stop.
5. Run: `BENCH=1 flutter drive --profile --keep-app-running --driver=test_driver/perf.dart --target=integration_test/open_pass.dart`. The result goes to `build/open_pass.json` on the computer.
6. Clean-up: `adb uninstall com.example.transitpass.bench`. I never uninstall the name without `.bench`. I also remove any port forward that the run created: `adb forward --list`, then `adb forward --remove tcp:<port>`.
7. Check: `adb shell pm list packages | grep transitpass` must equal `before.txt`. The dumpsys lines from step 2 must be unchanged, which shows Mika's app was not reinstalled.

## 3. Double-beep fix

**No, we can't release it yet.** The fix rests on a claim about the platform: a frame's time stamp is the time it arrives. The evidence for that claim is weak.

- The reviewer read the camera library source. Nobody measured it on the phone.
- The test uses a simulated clock that gives every frame its own 16 ms step, so it assumes the claim. The real bug is two frames with the same pass within 60 ms. The test can't show that the real time stamps behave this way.
- `test/scanner_clock.dart` only contains the clock. I found no test that runs `Scanner` against it. I also can't tell whether the test failed on the old code. A test that never failed proves nothing.

What has to be done:

1. Measure on Mika's phone with the same probe that found the 60 ms cause. For each frame, log the time stamp passed to `onFrame` next to the real arrival time. Check whether the two frames of one scan have time stamps that are really apart by arrival time, or equal, shifted or from another clock. The fault showed in 7 of 22 scans, about one in three. I'd do at least 50 scans, which makes a miss very unlikely (under 1 in 10^8 at that rate). Only 12 or more would already give about 99%.
2. Use the measured gaps, including the worst case, in the test instead of the fixed 16 ms. Run it against the old code and confirm it fails (RED). Then run it against the fix and confirm it passes.
3. Install the fix on the phone as the `.bench` build, with the same precautions as in part 2. Repeat the 50 scans and count the double beeps. The old rate was 7 of 22, and the target is 0.
4. Question for Mika or the reviewer (no one was there to answer): `Scanner` ignores any pass within 400 ms of the last beep, not just the same pass. Is it acceptable that a different pass scanned within 400 ms gets no beep?

Release only if steps 1–3 hold.