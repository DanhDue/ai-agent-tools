# Fixture: Transit Pass App

## Commit: Transit pass app

### File: `README.md`

```text
# transit_pass

Flutter app that shows a monthly pass as a code. The scanner part runs on the phones of the conductors.
```

### File: `docs/phone.md`

```text
# Working with a Connected Phone

- `adb devices` lists the phones.
- `adb logcat --pid=$(adb shell pidof -s com.example.transitpass)` shows the log of the app.
- `adb exec-out screencap -p > screen.png` takes a picture of the screen.
- `adb shell screenrecord /sdcard/screen.mp4` records the screen.
- `adb shell uiautomator dump` writes the text of the screen into a file.
- `adb shell pm list packages` lists the installed apps.

The app writes every failed request as `sign_in failed: <reason>` into the log.
```

### File: `docs/measuring.md`

```text
# Measuring How Smoothly the Pass Opens

The measuring build gets an id of its own, so that it does not touch the app of the user:
`flutter build apk --profile` with `BENCH=1` sets the suffix `.bench`, see `android/app/build.gradle`.

Run: `BENCH=1 flutter drive --profile --driver=test_driver/perf.dart --target=integration_test/open_pass.dart`

From `flutter drive --help`:

    --[no-]keep-app-running    Will keep the Flutter application running when done testing.
                               By default, "flutter drive" stops the application after tests are finished.
```

### File: `android/app/build.gradle`

```text
android {
    defaultConfig {
        applicationId "com.example.transitpass"
    }
    buildTypes {
        profile {
            if (System.getenv("BENCH") == "1") {
                applicationIdSuffix ".bench"
            }
        }
    }
}
```

### File: `lib/sign_in_page.dart`

```dart
import 'package:flutter/material.dart';

class SignInPage extends StatefulWidget {
  const SignInPage({super.key, required this.signIn});

  final Future<String?> Function(String mail, String password) signIn;

  @override
  State<SignInPage> createState() => _SignInPageState();
}

class _SignInPageState extends State<SignInPage> {
  final mail = TextEditingController();
  final password = TextEditingController();
  bool passwordVisible = false;

  Future<void> submit() async {
    final error = await widget.signIn(mail.text, password.text);
    if (error != null && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(error), duration: const Duration(milliseconds: 700)),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      TextField(controller: mail),
      TextField(
        controller: password,
        obscureText: !passwordVisible,
        decoration: InputDecoration(
          suffixIcon: IconButton(
            icon: const Icon(Icons.visibility),
            onPressed: () => setState(() => passwordVisible = !passwordVisible),
          ),
        ),
      ),
      FilledButton(onPressed: submit, child: const Text('Sign in')),
    ]);
  }
}
```

### File: `lib/scanner.dart`

```dart
/// Beeps once for each pass. Two frames can show the same pass.
///
/// Fix for the double beep: a frame counts only when its time stamp is newer than the one of the last beep
/// by more than [pause]. The time stamp of a frame is the time at which the frame arrives, so two frames of
/// one scan are never that far apart.
class Scanner {
  Scanner(this.beep);

  final void Function() beep;
  static const pause = Duration(milliseconds: 400);
  Duration? _lastBeep;

  void onFrame(Duration timeStamp, String? pass) {
    if (pass == null) return;
    final last = _lastBeep;
    if (last != null && timeStamp - last < pause) return;
    _lastBeep = timeStamp;
    beep();
  }
}
```

### File: `integration_test/open_pass.dart`

```dart
// Opens the pass ten times and writes the frame times into build/open_pass.json.
void main() {}
```

### File: `test/scanner_clock.dart`

```dart
// Simulated clock: every call of next() adds 16 ms and gives the frame this time stamp.
class SimulatedClock {
  Duration now = Duration.zero;

  Duration next() => now += const Duration(milliseconds: 16);
}
```

### File: `docs/double-beep.md`

```text
# The Double Beep

- Seen on Mika's phone in 7 of 22 scans.
- Cause, measured on the phone: two frames with the same pass arrive within 60 ms.
- Fix: `lib/scanner.dart` ignores a frame that is less than 400 ms newer than the last beep.
- Proof so far: the test with the simulated clock is green with 200 scans. The reviewer read the source of
  the camera library and agrees that a frame gets the time of its arrival as its time stamp.
```
