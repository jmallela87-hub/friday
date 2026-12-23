# Architecture and dependencies

This report describes what the merged project contains and how the parts connect. Status labels:
**Verified** means run and observed here. **Code-read** means present in source and traced, not run.
**Not verified** means it has not been compiled or run on macOS.

## 1. What was merged

- `FRIDAY` (Swift app) and `friday-engine` (Python engine) are now one project:
  - `app/FRIDAY/` holds the Swift sources, moved from the app folder unchanged except where noted below.
  - `engine/friday_engine/` holds the engine package. `engine/tests/` holds the tests.
  - `docs/`, `tools/`, `project.yml` and `Makefile` are shared at the top level.
- The app launches the engine from its own bundle. `project.yml` copies `engine/friday_engine` into the app's
  Resources folder. `AppSettings.engineFolderURL` resolves to `Bundle.main.resourceURL`. `EngineManager`
  checks for `friday_engine/__init__.py` before starting the process.
- The engine's test-only fakes were moved out of the production package. `observation_fakes.py` now lives in
  `engine/tests/` and imports the package by absolute name.
- Changes to Swift source (small, to keep the wording honest):
  - `ModelSettings` footer now says a model change takes effect after the engine restarts.
  - `TaskStateManager` comment now states the real condition (a configured desktop backend).
  - `AppSettings.detectPython()` checks Homebrew paths before `/usr/bin/python3`.
- Nothing was deleted from the source. Original folders were kept as backups and not changed.

## 2. Runtime architecture

```
 SwiftUI menu-bar app (macOS 14+)                 Python engine (friday_engine, stdlib only)
 ─────────────────────────────────                ──────────────────────────────────────────
 Voice: AudioCapture, SpeechRecognizer  ──┐
        VoiceCommandRouter, Speaker       │
 Observation: AccessibilityObserver,      │  JSON lines over stdin/stdout
              ScreenCaptureObserver  ─────┼──► bridge.py (protocol 1)
 Execution: ComputerExecutor (CGEvent,    │       │
            AX, NSWorkspace)  ◄───────────┘       ▼
 Bridge: EngineManager, DesktopBridge    task.py TaskRunner
                                         Observe → Plan → Validate → Confirm → Execute → Verify → Recover
                                             │         │          │           │
                                             │         │          │           └─ remote.py RemoteExecutor
                                             │         │          └─ policy.py (ALLOW / CONFIRM / DENY)
                                             │         └─ adapters/ollama_planner.py → llm/ollama.py ──► Ollama (127.0.0.1)
                                             └─ remote.py RemoteObserver (screenshot contract, sha256, PNG)
```

Safety chain for each proposed action, in order:
1. `actions.py` parses it. Unknown kinds or bad parameters are rejected.
2. `policy.py` returns ALLOW, CONFIRM or DENY. Any exception is DENY.
3. CONFIRM asks the user through the bridge (`confirm_id`). A reply with no matching pending request is refused.
4. Execution goes only to an executor. Kinds without an executor are refused, not run.
5. `verify.py` checks the postcondition literally. An unverified result ends the task as `failed`.

Task statuses: `done`, `cancelled`, `stopped` (budget reached), `blocked` (policy or user refused too often),
`failed` (repeated failure, planner error, or unverified result).

## 3. Protocol

- Version: `PROTOCOL_VERSION = 1` in `bridge.py`, `static let version = 1` in `EngineProtocol.swift`.
  `make project-check` fails if they differ. The app also checks on every hello.
- Engine emits `{"event": "ready", "protocol": 1}` when it starts.
- Hello replies with the protocol version and `backend` (`configured` or `none`).
- Desktop requests use `desktop_request` and `desktop_reply` with matching ids. Screenshots use the
  contract in `remote.py`: `format` png, `encoding` base64, `sha256`, `width`, `height`, `captured_at`
  (Unix seconds), optional `source` and `changed`. Limits are enforced on size and dimensions.

## 4. Dependencies

### Runtime (what the app needs)

| Component | Dependency | Version | Licence | Status |
|---|---|---|---|---|
| Engine core | Python standard library | 3.11+ (tested 3.11, 3.12, 3.13) | PSF | Verified |
| Engine core | Ollama (external process, loopback HTTP, not bundled) | any version with `/api/chat`, `/api/tags`, `/api/show`, `/api/ps` | not checked here | Code-read. Tested with fake servers only |
| App | Apple frameworks: SwiftUI, AppKit, AVFoundation, Speech, ScreenCaptureKit, ApplicationServices (AX), CoreGraphics, CryptoKit, ImageIO, ServiceManagement | macOS 14 SDK | Apple | Not verified (not compiled) |
| App build | Xcode.app (`xcodebuild`), Command Line Tools (`swiftc`, SDK) | Xcode 15+ | Apple | Not verified |
| App build | XcodeGen | any recent version | MIT | Not verified |

### Optional (not loaded by the running app)

| Package | Pinned version | Licence | Used by | Status |
|---|---|---|---|---|
| pillow | 13.0.0 | MIT-CMU | `adapters/frames.py` | Tested, not loaded |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | openWakeWord dependency | Tested, not loaded |
| onnxruntime | 1.32.0 | MIT | openWakeWord inference | Tested, not loaded |
| openwakeword | 0.4.0 | Apache-2.0 (code) | `adapters/wake_openwakeword.py` | Tested only with the real package installed. No pretrained model run |
| openWakeWord pretrained models | — | **CC BY-NC-SA 4.0 (non-commercial)** | wake detector | Not included or verified |
| piper-tts | 1.9.2 | **GPL-3.0-or-later** | `adapters/speech_piper.py` | Installed in the test environment. No voice model run |
| whisper.cpp `whisper-cli` | external binary, not bundled | not checked here | `adapters/speech_whisper.py` | Not run (no binary or model here) |
| pytest | 9.2.0 | MIT | tests only | Verified |

### Licence blockers for distribution

- The non-commercial openWakeWord models must be removed or replaced before any commercial distribution.
- piper-tts is GPL-3.0-or-later. Shipping it in a binary imposes GPL obligations on the distribution.
- The project has no top-level licence yet (see `NOTICE.md`).

## 5. Which Python files are actually loaded

Measured by tracing the import closure of `bridge.py`:

- Loaded: `actions`, `control`, `policy`, `remote`, `task`, `verify`, `bridge`, `llm/ollama`,
  `adapters/ollama_planner`, package `__init__` files.
- Not loaded by the running app: `memory`, `observation`, `voice/*`, `adapters/frames`, `input_monitor`,
  `killswitch`, `mac_quartz`, `speech_piper`, `speech_whisper`, `wake_openwakeword`.

The unloaded modules are tested but not part of the running product. This matters for the feature
claims in the README. See `UNVERIFIED_FEATURES.md`.

## 6. Python version support

- Tested: 3.11.18, 3.12.3, 3.13.18 (core-only and full-adapter environments).
- macOS ships an older `/usr/bin/python3`. A Python 3.9 parse check passes (`make project-check`), but the
  engine has **not been run on 3.9**. Runtime compatibility is unknown.
- `detectPython()` checks Homebrew interpreters first. The fallback `/usr/bin/python3` may be older than 3.11.

## 7. Known structural limits

- Two confirmed limits from reading the code: the engine has no executor for `run_command`, `read_file`,
  `write_file` or `delete_file`, and the kill switch and input monitor are not created by the bridge.
- The Swift app has no unit tests. Its behaviour is checked only by the manual Mac checklist.
- XcodeGen's handling of the engine folder as a resource (copied with its structure intact) has not been checked
  in a real build.
