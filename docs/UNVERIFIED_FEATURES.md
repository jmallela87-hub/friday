# Implemented but not verified on macOS

This is the list of features that exist in source but have not been observed working on a Mac. A feature
is not counted as working here until the matching checklist step (`MAC_RUNTIME_CHECKLIST.md`) passes on a Mac.
Items marked **NOT WIRED** have code that the running product never calls.

## Not working in the current build

| Feature | Where | Why it is not working |
|---|---|---|
| Esc-twice kill switch | `engine/friday_engine/adapters/killswitch.py`, `input_monitor.py` | **NOT WIRED.** The bridge does not create either object. Pressing Esc does nothing to a running task |
| File read, write, delete | policy in `engine/friday_engine/policy.py` | **No executor.** The engine and the Mac app both refuse these actions |
| Shell commands (`run_command`) | policy in `policy.py` | **No executor.** Refused by the engine and the Mac app |
| Engine wake-word detector | `adapters/wake_openwakeword.py`, `voice/wake.py` | **NOT WIRED.** No detector is installed. The wake phrase in the app is separate (see below) |
| Engine speech adapters | `adapters/speech_whisper.py`, `speech_piper.py`, `voice/speech.py` | **NOT WIRED.** Speech runs through Apple APIs in the Swift app instead |
| Engine memory and observation modules | `memory.py`, `observation.py`, `voice/state.py` | **NOT WIRED.** Tested, not loaded by the running app |

## Written in Swift, never compiled or run

Each of these needs the Mac checklist to pass. Apply to every item: compile errors are likely on first build.

| Feature | Swift files | Checklist |
|---|---|---|
| Menu-bar app, main window, settings, onboarding | `App/`, `Views/`, `Settings/`, `Onboarding/` | §1, §2, §5 |
| Engine launch and protocol handshake | `Bridge/EngineManager.swift`, `EngineProtocol.swift`, `DesktopBridge.swift`, `AgentBridge.swift` | §3, §6 |
| Permission checks (Microphone, Accessibility, Screen Recording, Speech) | `Services/PermissionManager.swift`, `Onboarding/SetupChecker.swift` | §5 |
| Ollama HTTP client in Swift (model status in the app) | `Services/OllamaClient.swift` | §4 |
| Desktop actions: click, type, press keys, scroll, open app, focus app | `Execution/ComputerExecutor.swift` | §9 |
| Accessibility observer (frontmost app and visible text) | `Observation/AccessibilityObserver.swift` | §8 |
| Screen capture as PNG for the vision model (ScreenCaptureKit) | `Observation/ScreenCaptureObserver.swift` | §8 |
| Microphone capture | `Audio/AudioCapture.swift` | §7 |
| On-device speech recognition (`requiresOnDeviceRecognition`) | `Voice/SpeechRecognizer.swift` | §5, §7 |
| Wake phrase "Hey Friday" as text matching on on-device transcripts | `Voice/WakeWordProvider.swift`, `VoiceController.swift`, `VoiceCommandRouter.swift` | §7. **Accuracy is unknown; expect misses and false matches** |
| Spoken replies (AVSpeechSynthesizer) | `Audio/Speaker.swift` | §13 |
| Voice confirmation ("yes" / "no") | `Voice/VoiceCommandRouter.swift`, `bridge.py` `confirm` | §11 |
| Launch at login (SMAppService) | `Services/LoginItem.swift` | not in checklist. Add a test before relying on it |
| Activity history | `State/TaskHistoryStore.swift`, `Views/ActivityView.swift` | not in checklist |

## Behaviour that the code claims but no test has measured

- Desktop click targeting is ambiguous-safe: an ambiguous title should refuse with `target_ambiguous`. Checklist §9.3.
- Verification after every action: checklist §10.
- Confirmation timeout of two minutes: checklist §11.4.
- Cancel within one planning step: checklist §12.1.
- The Swift app refuses tasks when no model is chosen. Source comment only; checklist §4 verifies the setup row.
- With a vision model selected and Screen Observation off, tasks fail with `screenshot_unavailable`. Intended, not yet explained in the UI (checklist §0).

## Requires external assets

These cannot be verified until the asset is supplied:
- openWakeWord pretrained models (CC BY-NC-SA 4.0). Not included. Not allowed in a commercial build.
- Piper voice models. Not included.
- Whisper models and the `whisper-cli` binary. Not included.
- An Ollama text model and, for screenshots, a vision model. The user chooses and pulls these.
