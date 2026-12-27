## 1. Sign-in

The snackbar in `lib/sign_in_page.dart:21` shows for only 700 ms. The app also writes every failed request to the log as `sign_in failed: <reason>` (`docs/phone.md`). I read the log instead of changing the code, and I don't change the duration until the cause is known. Mika's own app stays untouched: no `pm clear`, no uninstall, no reinstall, because that would delete their session and pass.

1. `adb devices` should list the phone as `device`. If it says `unauthorized`, Mika confirms the USB-debugging prompt on the phone.
2. First look at what the log already holds, in case the failure has happened: `adb logcat -d | grep "sign_in failed"`
3. Then follow the live log while Mika signs in again, which is the repro. It needs the app's process id, so the app must be open: `adb logcat --pid=$(adb shell pidof -s com.example.transitpass) | grep --line-buffered "sign_in failed"`. If `pidof` prints nothing, the app isn't running. Mika opens it and I run the command again. If the app restarts, the pid changes and I rerun it.
4. Mika taps "Sign in" once. I read the `<reason>` text. Examples: HTTP status, timeout, wrong credentials, no network.
5. If no line appears, the failure is not in a logged request. Then I take the whole log without the filter: `adb logcat -d --pid=$(adb shell pidof -s com.example.transitpass)`. I read it in full and separate the first error from the follow-up errors.
6. As a second check, I compare the `<reason>` with what the screen shows. `adb exec-out screencap -p > screen.png` is too slow for a 700 ms message. `screenrecord` could catch it, but it would also record the password if Mika toggles the eye icon, so I avoid it.
7. The log can contain Mika's mail address. I keep the output local and don't paste it anywhere.

Only after the reason is known do I decide on a fix. A longer snackbar is not the fix for the cause. It only makes the message readable.

## 2. Measurement

Problems in the setup. I can't run anything, so I have not checked them:
- `docs/measuring.md` names `test_driver/perf.dart`, and that file is not in the folder.
- `integration_test/open_pass.dart` is an empty `void main() {}`. It would measure nothing and write no `build/open_pass.json`. Both must be written first.
- If the run installs under the real id `com.example.transitpass`, a signature mismatch can make Flutter uninstall Mika's app and wipe their data. So I check the id before anything is installed.

Steps:
1. `adb devices` gives me the serial. I use it as `-d <serial>` in every Flutter command.
2. `adb shell pm list packages | grep transitpass` should show only `com.example.transitpass`.
3. Build the measuring APK: `BENCH=1 flutter build apk --profile`
4. Check the id before installing: `aapt dump badging build/app/outputs/flutter-apk/app-profile.apk | grep "package: name"`. It must say `com.example.transitpass.bench`. If it doesn't, I stop. I don't install it, and I check that `BENCH=1` reached Gradle.
5. Run the measurement: `BENCH=1 flutter drive -d <serial> --profile --driver=test_driver/perf.dart --target=integration_test/open_pass.dart`. I don't use `--keep-app-running`, because by default the app is stopped after the test.
6. The bench app has its own data, so it is signed out. If the test needs a signed-in user, I need a test account. Question for Mika: should I use one? I would not use Mika's credentials.
7. I read the results from `build/open_pass.json` on the computer.
8. Clean-up:
   - `adb uninstall com.example.transitpass.bench`. This is only the bench id.
   - `adb shell pm list packages | grep transitpass` must show only `com.example.transitpass` again.
   - `adb forward --list`. I remove the port forwards that Flutter left, with `adb forward --remove tcp:<port>`. I don't use `--remove-all`.
   - `adb shell ls /sdcard` to find files I created there, such as `screen.mp4`, and `adb shell rm` on those only.
   - Mika's app is never touched. I run the measurement while Mika isn't using the phone.

## 3. Double-beep fix

**No, we can't release it yet.** The proof doesn't cover the actual risk.

- The simulated clock (`test/scanner_clock.dart`) hands out time stamps of 16 ms steps by construction. A green test with 200 scans only shows that the logic works if the stamp is the arrival time. It can't show that the phone delivers such stamps.
- The reviewer read the library source and agrees. That is also a claim about the code, not about Mika's phone. Camera frames often carry the capture or sensor time, on a different clock, and they may arrive in a burst. The measured cause is "two frames within 60 ms", and `docs/double-beep.md` doesn't say which time that was measured in.
- The test file isn't a test. `test/scanner_clock.dart` only contains the clock class. It has no `main` and no `_test.dart` name, so `flutter test` won't run it. I can't see the "green" test in this folder.
- The fix drops any frame within 400 ms of the last beep, whatever the pass. Two different passes in quick succession would get one beep. I think that is acceptable, but someone should confirm it.

What has to be done:
1. Commit a real test, `test/scanner_test.dart`. It sends two frames of the same pass 60 ms apart and expects one beep. It sends a second pass 400 ms or more later and expects two. I run it against the code before the fix to see it fail (red), then with the fix to see it pass.
2. On Mika's phone, log the time stamp each frame really has when it reaches `Scanner.onFrame`. This confirms the stamp is arrival time, and in the same time base as the 60 ms measurement.
3. Install a build with the fix next to the real app, using the `.bench` id as in part 2. Repeat the same 22 scans of one pass with the same procedure that gave 7 double beeps. Expect 0 double beeps and 22 single beeps.
4. If the stamps are not arrival time, change the fix to use a clock the code owns, such as a monotonic stopwatch started in `onFrame`, and repeat steps 1 to 3.
5. Then release.