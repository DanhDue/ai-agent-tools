## 1. Sign-in error

The app logs every failed request as `sign_in failed: <reason>`. The snackbar is set to 700 ms (`lib/sign_in_page.dart:21`), which is why Mika can't read it. I won't change the snackbar yet. First I read the reason from the log. Nothing here touches the app or its data.

1. `adb devices` should show exactly one phone with the state `device`. If it says `unauthorized`, Mika has to accept the USB-debugging prompt on the phone. Note the serial and add `-s SERIAL` to the later commands if there is more than one entry.
2. Look at what already happened. The log buffer keeps recent lines, so Mika doesn't need to repeat the sign-in yet. Don't run `adb logcat -c`.
   `adb logcat -d -v time | grep -n -B15 -A5 "sign_in failed"`
3. If nothing shows up, watch live and have Mika tap "Sign in" once. If the pid is empty, the app isn't running, so Mika opens it first.
   `adb logcat -v time --pid=$(adb shell pidof -s com.example.transitpass) | tee signin.log | grep --line-buffered -E "sign_in failed|Exception|Error"`
4. Read the whole `sign_in failed: <reason>` line and the lines around it. Separate the root failure (network, wrong credentials, server, timeout) from exceptions that follow it. Have Mika repeat the sign-in two or three times with the same input to see whether the reason stays the same.
5. If the log has no such line, record the screen and look at it frame by frame. A screenshot or `uiautomator dump` is too slow for a 700 ms snackbar. Mika must keep the password hidden, because the recording shows the screen.
   `adb shell screenrecord --time-limit 30 /sdcard/signin.mp4`, then `adb pull /sdcard/signin.mp4`, then `adb shell rm /sdcard/signin.mp4`
6. Clean up: delete `signin.log` and `signin.mp4` from my computer. They may contain the mail address.

I only propose a fix once the reason is known. A longer snackbar would only hide the symptom.

## 2. Measurement

The measuring build gets the id `com.example.transitpass.bench` (`android/app/build.gradle`), so it sits next to Mika's app and keeps its own data. That only holds if `BENCH=1` is set on every build command. Without it, the id equals Mika's app and the install could clash with it or replace it.

Two things are missing in the repo, so the run can't produce numbers yet:
- `integration_test/open_pass.dart` is an empty `main() {}`.
- `test_driver/perf.dart` does not exist.

Both have to be written first. The test needs a test account, not Mika's login, because the bench app has its own sign-in state.

Steps:
1. `adb devices` to check the phone. Mika must not be using it, and the screen should stay unlocked.
2. `adb shell pm list packages | grep transitpass` should show only `com.example.transitpass`.
3. Build: `BENCH=1 flutter build apk --profile`
4. Check the id before installing: `aapt dump badging build/app/outputs/flutter-apk/app-profile.apk | grep "package: name"` must say `com.example.transitpass.bench`. If it doesn't, stop.
5. Run: `BENCH=1 flutter drive --profile --driver=test_driver/perf.dart --target=integration_test/open_pass.dart -d SERIAL`. I leave out `--keep-app-running`, so the app stops when the test ends. The result lands on my computer in `build/open_pass.json`.
6. Clean-up: `adb uninstall com.example.transitpass.bench`. Never uninstall `com.example.transitpass`, because that deletes Mika's data.
7. Check with `adb shell pm list packages | grep transitpass`. Only Mika's app should remain. Remove any files I pushed to `/sdcard`.

## 3. Double-beep fix

**No, we can't release it yet.** The fix has not been tried on the phone where the cause was found.

- The fix only works if a frame's time stamp is its arrival time. That is an assumption.
- The reviewer confirmed it by reading the camera library's source, not by watching the phone.
- The test uses `SimulatedClock`, which hands out arrival times by construction. It would be green even if the real camera stamps frames with sensor time or delivers them in bursts. It proves the logic, not the assumption.
- The 200-scan test file is not in the repo. Only the clock helper `test/scanner_clock.dart` is.

What has to be done:
1. Run the 200-scan test against the old `scanner.dart` and confirm it fails. Then confirm it passes with the fix. Commit the test file.
2. Add temporary logging of the `timeStamp` passed to `onFrame`, and of each beep.
3. Install a build with the fix on Mika's phone next to the store app: `BENCH=1 flutter run --profile -d SERIAL`.
4. Repeat the original conditions: at least 22 scans, the same passes, and Mika's phone as the scanner. Before the fix, 7 of 22 scans double-beeped.
5. Read the logged time stamps of the frame pairs. Success means 0 double beeps. The pairs should be about 60 ms apart in the log, with strictly increasing stamps. If they are identical, out of order, or more than 400 ms apart, the assumption is wrong and the fix fails.
6. Scan two different passes less than 400 ms apart. The code compares only times, not the pass, so the second pass would be silently dropped. Decide whether that is acceptable.
7. Remove the logging and uninstall the `.bench` build with `adb uninstall com.example.transitpass.bench`.

Release only after steps 1, 4 and 5 are done and pass.