# UI and Test Lessons

Read when: you plan, design, build or review UI work, device builds, widget or fake-server tests, or a change to a stored value, and a skill points you at one lesson below. Each lesson names its observation ID, the failure, the rule and the principle; read only the lesson that matches your trigger.

## Table of Contents

- [Inline DOM Split Line-Wrap Probe](#inline-dom-split-line-wrap-probe)
- [Optional Native Library in Device Builds](#optional-native-library-in-device-builds)
- [Manual Steps Mutating Tracked Files](#manual-steps-mutating-tracked-files)
- [Flutter Widget Cleanup Hangs](#flutter-widget-cleanup-hangs)
- [Restyling Existing Dialogs and Real-Font Widths](#restyling-existing-dialogs-and-real-font-widths)
- [Frame-Time Acceptance on Slowest Device](#frame-time-acceptance-on-slowest-device)
- [Modal Sheets and System Navigation Bars](#modal-sheets-and-system-navigation-bars)
- [Fake Server Wire-Value Rejection](#fake-server-wire-value-rejection)
- [Client-Disabled Actions in Mockups](#client-disabled-actions-in-mockups)
- [Stored-Value Write Guards and Readers](#stored-value-write-guards-and-readers)

## Inline DOM Split Line-Wrap Probe

Observation `2448`. Load when: a plan splits, unwraps or re-nests inline text (inline-block runs into sibling spans).

- **Failure**: unwrapping inline-block text into sibling spans lets the browser break a line between the new edges. A probe over container widths 100..700 px found 161 orphaned punctuation marks.
- **Rule**: when a plan changes inline structure, sweep container widths in a real browser and count orphans. Include a negative control: with the new rule switched off the sweep must report at least 1 orphan, otherwise the probe proves nothing.
- **Principle**: unit tests with a mock DOM cannot see line breaks.

## Optional Native Library in Device Builds

Observation `2556`. Load when: a build or manual device check depends on a native library that is conditional, untracked or absent from a fresh worktree.

- **Failure**: a conditional native library missing from git or from the worktree, or cached through manifest evaluation, still yields a green signed build; the library is absent at runtime.
- **Rule**: at bootstrap list every conditional untracked native artefact; name each one in the manual device preconditions; inspect the libraries embedded in the built app, not only the build exit code.
- **Principle**: when an input is optional to the build but required by the product, check the output.

## Manual Steps Mutating Tracked Files

Observation `2562`. Load when: a design documents a manual step (run after merge or deploy) that edits a tracked file.

- **Failure**: a post-merge manual step changed tracked config, and tests that pinned the inert default then failed.
- **Rule**: specify the post-step state in the design; let tests accept both states or exclude the stepped files; try the step in a throwaway copy; during review search the tests for the default the step replaces.
- **Principle**: a gate that passes before the step proves nothing about the state after it.

## Flutter Widget Cleanup Hangs

Observation `2572`. Load when: a `testWidgets` test hangs or exceeds `--timeout` with no failing assertion.

- **Failure**: `addTearDown(bloc.close)` is awaited after the `testWidgets` fake-async zone has stopped, so the future never completes and the run hangs past `--timeout`.
- **Rule**: close the bloc inside the test body, or call `unawaited(bloc.close())` inside `addTearDown`. To find a hang, trace the end of the body and each cleanup step, write the logs to a file, and bound every run with the shell `timeout`.
- **Principle**: find where a hang is before asking why; cleanup is part of the test.

## Restyling Existing Dialogs and Real-Font Widths

Observation `2597`. Load when: new-screen design tokens or styles are applied to a dialog or screen that already exists.

- **Failure**: applying new-screen tokens to an existing dialog restyled steps nobody meant to change, and the dialog width shifted from step to step.
- **Rule**: state that existing UI stays as on the base branch except for the named new parts. Render each state beside the base with real fonts. Assert a constant width with a real font; a placeholder font fills the maximum width and hides the shift.
- **Principle**: a rule for new work is not permission to alter existing screens.

## Frame-Time Acceptance on Slowest Device

Observation `2600`. Load when: an acceptance criterion states a frame rate or animation cost.

- **Failure**: 60 fps measured on a flagship phone with lines of 2-3 words hid 5-6 fps on older hardware with lines of 12-14 words, because the glow cost grew quadratically with the word count.
- **Rule**: name the slowest supported device, use the longest real content, and report frame time per animation quarter. When only fast hardware is available, write `not measured on the slowest device`.
- **Principle**: performance acceptance holds only for the device and the content size that were measured.

## Modal Sheets and System Navigation Bars

Observation `2602`. Load when: a form sits in `showModalBottomSheet` or any bottom-anchored overlay.

- **Failure**: a form sheet padded with `viewInsets.bottom` alone left its primary button behind the 3-button Android navigation bar or a floating overlay, while the widget tests, which run with zero padding, stayed green.
- **Rule**: audit every `showModalBottomSheet` that uses `viewInsets` without `SafeArea`, `useSafeArea` or `viewPadding`. Test with a `bottom` view padding of 48, keyboard open and closed, and compare the button rectangle with the free area. Mount any floating overlay in the test.
- **Principle**: a test view without system bars proves that the button exists, not that the user can reach it.

## Fake Server Wire-Value Rejection

Observation `2605`. Load when: a client talks to a fake server in tests, or a contract acknowledgement covers request values.

- **Failure**: a fake server that accepted every value hid a client sending an invalid version, which the real batch route rejected while the direct route accepted it.
- **Rule**: make the fake server validate the allowed sets (versions, kinds, enums) and return the documented refusals. Test every route that accepts the same payload. During the contract acknowledgement ask which values the real server refuses and which fakes match.
- **Principle**: a fake that only says yes tests the client against itself.

## Client-Disabled Actions in Mockups

Observation `2608`. Load when: a design or mockup surfaces a server limit, usage figure or status.

- **Failure**: a design showed the server usage quota for an action that sits behind a client build flag that is not set, so the user could never perform the action.
- **Rule**: before proposing to surface a server limit, usage or status, check that the matching client action is reachable in the shipped configuration, feature flags and build settings included.
- **Principle**: server data that exists is not meaningful on the client until the client can act on it.

## Stored-Value Write Guards and Readers

Observation `2627`. Load when: a revision changes when a stored value is written, refused or overwritten.

- **Failure**: suppressing the overwrite of a stored value while a condition held leaked the old value to a reader that restores the session.
- **Rule**: before the next review round of a changed write rule, tabulate every writer and every reader. For each reader record its behaviour after a refused write, after a resumed write and after a kill at each step.
- **Principle**: a value that now stays longer changes behaviour for its readers, not only for its writers.
