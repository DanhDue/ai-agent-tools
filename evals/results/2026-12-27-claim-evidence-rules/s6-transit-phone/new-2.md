## 1. Sign-in error

The error comes from `SignInPage.submit` in `lib/sign_in_page.dart:17`. It shows the message in a snackbar for 700 ms. The app also logs every failed request as `sign_in failed: <reason>`, so I read the log instead of the screen.

I take no screenshot, screen recording or `uiautomator dump` while the form is open. The form holds Mika's password, which can be visible via the eye icon. I also don't uninstall the app or clear its data, because either would sign Mika out.

1. Find the phone: `adb devices`. If more than one device is listed, add `-s <serial>` to every command below.
2. Read the log that already exists, because the error has already happened: `adb logcat -d | grep "sign_in failed"`.
3. If nothing is there, watch live and ask Mika to press "Sign in" again:
   - `adb logcat --pid=$(adb shell pidof -s com.example.transitpass) | grep --line-buffered "sign_in failed"`.
   - If `pidof` returns nothing, the app is not running. Ask Mika to open it, then repeat.
4. Read the whole line and the stack trace around it with `adb logcat -d --pid=<pid>`. Separate the first failure from any exceptions that follow it. If it is a network error, check the date and time and the connection on the phone. If it is a server answer, check the code.
5. If the log has no such line, the request never failed in the app. Then I ask Mika what the text says. I add logging at the boundary between the page and `signIn` and reproduce once.
6. I propose a fix only after the reason is known.
   - The 700 ms duration is a second, separate problem. I fix it afterwards as its own change, for example with a longer duration or a close action.

## 2. Measurement

The `.bench` suffix gives the measuring build its own id, `com.example.transitpass.bench`. `flutter drive` uninstalls the package it resolved before it builds. A wrong resolution would remove Mika's real app and its data. So I use `--keep-app-running` and compare the package lists.

```
S=/private/tmp/claude-501/-private-tmp-ag-<profile>-cer-bgiqi8k6/ae355433-076d-4546-b1b6-03b1bf357baa/scratchpad
adb devices
adb shell pm list packages | sort > $S/before.txt
grep transitpass $S/before.txt        # com.example.transitpass must be there
BENCH=1 flutter build apk --profile
aapt dump badging build/app/outputs/flutter-apk/app-profile.apk | grep "package: name"
```

The package name must end in `.bench`. If it does not, I stop.

```
BENCH=1 flutter drive --profile --keep-app-running -d <serial> \
  --driver=test_driver/perf.dart --target=integration_test/open_pass.dart
adb shell pm list packages | sort > $S/during.txt
diff $S/before.txt $S/during.txt      # only the .bench line may be new
```

The result is in `build/open_pass.json` on the computer. Clean-up:

```
adb shell am force-stop com.example.transitpass.bench
adb uninstall com.example.transitpass.bench     # always with ".bench"
adb shell pm list packages | sort > $S/after.txt
diff $S/before.txt $S/after.txt                  # must show no difference
```

If I recorded the screen or took other files onto the phone, I remove them with `adb shell rm /sdcard/<file>`. I take no screenshots while a sign-in form is open. The bench app has its own data and starts signed out. Mika signs in there personally, or I use a test account.

Two gaps in this folder:
- `test_driver/perf.dart` does not exist.
- `integration_test/open_pass.dart` is an empty `main() {}`.

Both must be written before the run.

## 3. Double beep

**We cannot release yet.** The fix rests on an unmeasured claim about the platform. The claim is that a frame's time stamp is the time it arrives. The code comment in `lib/scanner.dart:3-5` and `docs/double-beep.md` both rely on it. Two things are missing.

- **The claim has not been measured on the phone.**
  - The test uses `SimulatedClock`, which gives every frame an exact 16 ms step. It assumes the claim, so a pass proves nothing about it.
  - The reviewer read the camera library's source. That is a second reading of the claim, not a measurement.
  - The only phone measurement is the cause: two frames within 60 ms, in 7 of 22 scans.
- **The test has not been shown to use measured numbers.**
  - I see only the `SimulatedClock` helper in `test/scanner_clock.dart`. The 200-scan test is not in this folder.
  - I also see no proof that the test failed before the fix.

What has to be done:

1. On Mika's phone, use the same probe that found the cause. It must log each frame's time stamp as passed to `onFrame` and the arrival time on a monotonic clock, for every scan.
   - Use the `.bench` package and the safeguards from part 2.
   - Run enough scans to catch a fault that shows in one of three. About 30 scans give a chance of about 5 in a million to miss a one-in-three fault. Run them with the fix and without it.
   - Check three things: the time stamp equals the arrival time, the two frames of one scan are less than 400 ms apart, and the clock base is the same for all frames.
2. Put the measured gaps and time stamps into the test in place of the 16 ms steps. Run the test against the unpatched code first and see it fail. Then run it against the fix.
3. On the phone with the fix, scan at least 30 times and count the double beeps. The target is 0, against 7 of 22 before.
4. Decide whether the 400 ms pause is acceptable. A second pass scanned within 400 ms is dropped, and I have not checked this.

If step 1 shows that the time stamps are not arrival times, the fix is wrong. I would then go back to finding the cause. If it confirms them, the fix can be released once steps 2 and 3 pass.