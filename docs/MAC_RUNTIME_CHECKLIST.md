# FRIDAY — first Mac build and runtime checklist

Run every command from the repository root (the folder that contains `project.yml` and `Makefile`). Run `make check` before anything on the Mac.

Status: the Swift source has NOT been compiled and NOTHING has run on macOS. Every "expected result" below is what must be observed on a real Mac. Record what actually happens; do not mark a step passed from reading the code.

Test categories used below:
- [Xcode] needs Xcode
- [Mac] needs macOS hardware and the app running
- [Model] needs a downloaded model
- [Perm] needs a real permission granted by the user

## 0. Known limits to expect
- Speech output and recognition are untested. Recognition needs the on-device English model.
- The wake phrase is text matching on on-device transcripts, not an acoustic model. Expect misses and false matches.
- Device selection for the microphone is not applied.
- Screen Recording may need FRIDAY restarted after it is granted.
- Cancelling does not interrupt an action already sent to macOS. It stops the next step.
- The engine's kill switch (Esc twice) is NOT wired into the running engine. Test 12.3 is a known gap and must be recorded as such.
- The engine's wake-word detector is NOT installed. The wake phrase in the app is text matching on on-device speech transcripts (Swift side). Test 7 is the only check of it.
- With a vision model selected and Screen observation OFF, every task fails at observe with `screenshot_unavailable`. This is intended for now (fail closed); the UI does not explain it yet.

## 1. Xcode setup [Xcode]
1. Install Xcode 15 or later (macOS 14 SDK). Open it once and accept the licence. Then run `sudo xcode-select -s /Applications/Xcode.app/Contents/Developer`.
2. `brew install xcodegen`
3. From the repository root: `make generate`
   - Expected: `FRIDAY.xcodeproj` created, no errors.
   - Note: `xcodebuild` (used by `make build`) only works with the full Xcode.app installed, not Command Line Tools alone. Opening the IDE is not required.
4. Open `FRIDAY.xcodeproj`. Expected: target FRIDAY, deployment macOS 14.0, Swift 5.10.

## 2. Swift build [Xcode]
1. From the repository root: `make build` (or the VS Code task "FRIDAY: build app"). Expected on first run: it may FAIL. Record every error with file and line.
2. Triage order: (a) missing symbols, (b) actor-isolation errors (`@MainActor` / `Sendable` warnings are not blocking), (c) API availability errors for macOS 14 symbols, (d) type mismatches.
3. Do not fix by deleting features. Report the error; fix the smallest real cause.
4. Expected final result: a clean build. Until then, the app is not built.

## 3. Engine on this Mac [Mac]
1. Run `make test-engine` from the repository root.
   - Expected: `232 passed, 4 skipped` (the skips need downloaded models or CLI paths; see docs/TEST_REPORT.md).
2. The engine uses only the standard library. Set the Python path in Settings › Agent if the detected interpreter is wrong. Detection order: `/opt/homebrew/bin/python3`, `/usr/local/bin/python3`, `/usr/bin/python3`.

## 4. Ollama and model [Model]
1. Install Ollama from ollama.com. Start it.
2. `ollama list` — expected: a list (may be empty).
3. Pull a text model and, for screenshot tests, a vision model:
   `ollama pull <text-model>` and `ollama pull <vision-model>`. Use tags you choose; FRIDAY never picks one silently.
4. In Models, choose the model. Expected: Setup row "Model is installed" turns OK only after the chosen tag appears in `ollama list`.

## 5. Permissions [Perm]
Grant each one in System Settings, then use "Check Again" in Setup.
- Microphone: expected "Microphone — Allowed" after granting.
- Accessibility: expected OK only after FRIDAY is turned on in the Accessibility list.
- Screen Recording: expected OK after granting. If it still shows missing, restart FRIDAY. Record whether a restart was needed.
- Speech Recognition: click "Allow Speech Recognition". Expected: OK only when the on-device status is ready. If the row says the on-device model is unavailable, download the English on-device recognition model in System Settings › Keyboard › Dictation, then check again.

Never accept a green check you did not see.

## 6. Engine connected [Mac]
1. Turn FRIDAY on. Expected: Setup "Engine is connected" OK, hello reports protocol 1.
2. Mismatched protocol (for testing only) must show "Reinstall FRIDAY" and no task may start.

## 7. First voice command [Mac, Perm, Model]
1. Turn on "Listen for Hey Friday" in Settings › Voice. (Wake detection is on-device text matching on Swift-side transcripts; it requires the on-device English model.)
   - Expected: status "Listening for the phrase".
2. Say "Hey Friday" alone. Expected: orb shows listening; notice "Listening for your request."
3. Within 8 seconds say "What time is it". Expected: the request is refused locally with "A task is running..." ONLY if a task is active; otherwise it starts a task. Record which happened.
4. Say "stop" with no task running. Expected: spoken and shown "No task is running."

## 8. Desktop observation [Mac, Perm]
1. Start a task whose goal reads a visible label, with TextEdit open in front.
2. Expected: the engine receives text containing "Frontmost app: TextEdit" (not FRIDAY). FRIDAY's own window must not be the observed app when TextEdit is last in front.
3. Screenshot (vision model, Screen observation ON): expected a PNG of the TextEdit window, under 1280 px long edge. Check the engine log for `captured_at` age under 10 seconds.
4. Screen observation OFF with a vision model: expected the task FAILS with `screenshot_unavailable`. Record the message shown.

## 9. Click and type tests [Mac, Perm]
1. TextEdit with an empty document. Goal: "type hello".
   - Expected: "hello" appears in the document. Clipboard unchanged (copy something first and check it after).
2. `press_keys` "cmd+a" then type "x": expected only "x" remains selected text replaced.
3. `click_element` on a unique button (for example Safari's "Reload" if its title is unique). Expected: the page reloads. Repeat with a title that matches two buttons: expected refusal with `target_ambiguous`, no click.

## 10. Action verification [Mac]
1. For each action above, the engine must observe again and check `expect`. Expected: `verified` in the history for each step.
2. Change `expect` to text that will not appear (set by a test planner). Expected: task ends `failed` with `unverified`, not `done`.

## 11. Confirmation [Mac, Model]
1. Goal that needs a delete confirmation: expected an inline prompt with Refuse and Allow.
2. Choose Refuse: expected the task ends `blocked` with code `user_declined`, and the prompt disappears.
3. Repeat and say "yes" by voice: expected the prompt disappears and the action runs.
4. Let it time out (two minutes): expected the prompt disappears, notice "A confirmation timed out".

## 12. Cancellation [Mac]
1. Start a long task; press Stop. Expected: the task ends `cancelled` within one planning step.
2. Press Pause, then Resume. Expected: status toggles between Paused and Working.
3. Press Esc twice (kill switch). Known gap: the kill switch is not wired into the running engine. Expected on this build: NO effect. Record what actually happens.

## 13. TTS output [Mac]
1. Settings › Voice › Preview Voice. Expected: audible speech.
2. Finish a task with voice on. Expected: spoken summary. Interrupt by saying "stop" while it speaks. Expected: speech stops.
3. Verify FRIDAY does not act on its own spoken words: its voice must not start a task.

## 14. Full end-to-end task [Mac, Model, Perm]
1. Goal: "Open TextEdit and type hello". Expected: TextEdit opens and comes forward, "hello" typed, verified, task `done`, and spoken summary.
2. Record time to finish, steps, and any error code.

## 15. Recording results
For each numbered test: PASS / FAIL / NOT RUN, the observed result, and the first error line. A test that was not run must say so.
