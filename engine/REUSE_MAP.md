# FRIDAY reuse map

Built from source in the scratchpad copies of the three repositories. Every file path below was
checked to exist. "Verified" means the file was read; it does not mean the code was run on a Mac.

## Decision rules used

1. Reuse a leaf module when it is self-contained and its logic is testable without the OS.
2. Do not import a whole subsystem that brings a second agent loop, a second safety authority,
   or a second protocol. FRIDAY's `TaskRunner` is the only loop.
3. Keep FRIDAY's engine stdlib-only. Pillow and pyobjc are imported only by macOS adapter modules.
4. Keep the MIT notice on every ported file (open-skydive is MIT, with a Freefall attribution).
   openSkydive is Apache-2.0, and no code from it was copied.

## Feature to source map

| FRIDAY feature | Source | Status | Action taken |
|---|---|---|---|
| Keyboard/mouse output | open-skydive `act/quartz.py` (173 lines) | Ported | `adapters/mac_quartz.py`. Rewritten to take FRIDAY Actions. Tag `OUR_TAG` kept. Layout-independent unicode typing used for text. Posting not run here. |
| Own-input tagging | open-skydive `act/quartz.py` `OUR_TAG` | Ported | Same constant, used by the input monitor. |
| Real-user takeover detection | open-skydive `act/interrupt.py` (144 lines) | Ported | `adapters/input_monitor.py`. `handle()` and `idle_for()` tested. Quartz tap untested. |
| Esc-Esc hard stop | open-skydive `safety/killswitch.py` (31 lines) | Ported, wired | `adapters/killswitch.py`. `TaskRunner` now checks it before planning and before every execution. |
| Frame change gate and JPEG | open-skydive `capture/gate.py` (67), `capture/ring.py` (69) | Ported | `adapters/frames.py`. Async waiting removed. Tested with Pillow. |
| Local Ollama planner | open-skydive `providers/openai_compatible.py` (126) | Not ported | Depends on httpx, its own config and its line-command prompt. Replaced by `adapters/ollama_planner.py` (new, stdlib). |
| Accessibility element table | open-skydive `elements.py` (225), Swift `AX.swift`, `Elements.swift` | Not ported yet | Depends on the `Command` DSL. Needs a Swift or pyobjc AX backend, which this build lacks. `click_element` is refused. |
| Screen capture | Swift `Capture.swift` (ScreenCaptureKit), `FrameGate.swift` | Not integrated | Swift code coupled to open-skydive's WebSocket brain. Needs a Mac to compile. The Python side is ready to receive frames. |
| Voice input (macOS) | Swift `Speech.swift`, `Audio.swift`; openSkydive `src-tauri/src/voice/macos.rs` (SFSpeechRecognizer) | Not integrated | Needs a Swift service in FRIDAY's app. No code copied this session. |
| Voice control words | openSkydive `bridge/openskydive_bridge/live_voice.py` `control_of` | Idea only | FRIDAY's `control.py` already does exact-phrase matching, and it was already tested. |
| Wake word and small-command spotting | openSkydive `local_words.py` (sherpa-onnx) | Not integrated | Needs a model download and a Python audio path. Not in this build. |
| Local STT (Parakeet) | open-skydive `audio/local_speech.py`, Swift `SpeechInstall.swift` | Not integrated | Large model (about 670 MB per the report). Phase 3 work. |
| Safety judgement | open-skydive `safety/gate.py` | Not ported | Its risk judge fails open to a keyword list. The regex deny list was bypassed in the earlier test. FRIDAY's policy is the only authority. |
| Agent loop | open-skydive `brain/loop.py`; openSkydive `jiuwen_agent.py`, `plan_runner.py` | Not ported | Would create a second agent engine. Its verification ideas are already in `TaskRunner`. |
| Desktop driver (click by element, shell) | openSkydive `computer_use_agent` | Not available | The driver is not in the repository; `bridge/pyproject.toml` has `dependencies = []`. Nothing to reuse. |
| Redaction of keys in errors | open-skydive `redact.py` (102) | Not ported | Needed only when a cloud provider exists. FRIDAY has no cloud path. |
| Menu bar, overlay, settings | open-skydive Swift `UI/Overlay.swift`, `BuddyViews.swift` | Not used | FRIDAY's own SwiftUI shell is kept. The open-skydive design is a different product (a buddy character), and its UI is tied to its brain protocol. |

## What changed in the engine this session

- `friday_engine/task.py`: optional `killswitch` parameter. Checked after observing, before
  planning, and before each execution. Existing behaviour is unchanged when it is not passed.
- New package `friday_engine/adapters/` with five modules and `NOTICE.md`.
- New tests in `tests/test_adapters.py`. The Ollama tests run against a real loopback HTTP server
  that speaks Ollama's `/api/chat`. This tests the transport, not a real model.

> **Historical (written before the observer, verifier and executor existed).** The list below is the old
> plan, kept for the record. Current status: see `../docs/UNVERIFIED_FEATURES.md` and `../docs/ARCHITECTURE_AND_DEPENDENCIES.md`.

## Historical: what was still missing at the time

1. An observer: screen frames plus an accessibility text view. Needed by the bridge before `start_task` works.
2. A verifier: checks an `expect` description against the next observation. Not built.
3. A confirmer that uses the Swift confirmation sheet. The bridge's `RemoteConfirmer` exists, but there is no Swift-side Python-to-Swift channel for the sheet beyond the bridge events already defined.
4. Wiring: `Backends` must be built from these adapters at launch, and `UserInputMonitor` and `KillSwitch` must be passed into the runner. Not done, because the observer and verifier are missing and the bridge would still refuse tasks.
5. Compile and run the Swift shell in Xcode (unchanged from before).

## Unverified claims, marked

- [Likely] Positive scroll `dy` scrolls up on macOS. Not tested on a Mac.
- [Likely] Keycodes in `KEYCODES` are the US ANSI virtual key codes. Non-US layouts differ for letters.
- [Certain] Checked in tests: planning, policy refusals, planner transport, kill-switch ordering.


## Session 3: Ollama and voice vocabulary (phases 1–2 of the FRIDAY brief)

Audit findings, from the current source:
- `friday_engine/control.py` already had pause, resume and cancel. Sleep, Disable, Repeat, Confirm and Deny were added.
  "stop" and "cancel" both still map to CANCEL. The brief lists them separately; splitting them is a product decision left open.
- `yes`/`no` map to CONFIRM/DENY. They are only valid while a confirmation is pending. The bridge still rejects these words, so they have no effect yet.
- The Ollama planner was the only Ollama code. It was non-streaming and could not be cancelled mid-request.

New in this session:
- `friday_engine/llm/ollama.py` (new, stdlib): version, model listing with size and family, capability check
  (vision only when Ollama lists it), running-model list, unload via keep_alive 0, switch-to-one-model,
  streaming chat with a cancel token that closes the socket, a stall timeout, and user-safe error messages.
  Model choice is never hard-coded: an explicit preference must be installed, otherwise the largest installed model within a 10 GB budget.
- `adapters/ollama_planner.py` now streams and supports `cancel()`. The runner reports a cancelled model call as CANCELLED.
- `task.py`: the planner's Cancelled exception is reported as CANCELLED.

Tested on Linux, against a stub server that speaks the Ollama paths. Real Ollama was not available, so model behaviour is untested.
- Discovery, capabilities, unload on switch, unreachable server, malformed discovery replies.
- Streaming order, HTTP 404 naming the model, malformed lines, truncated streams, error objects in the stream.
- Cancel during a slow stream returns in under 4 s; cancel before a request never contacts the server; stalled streams time out.

Still open, needs a Mac or other work: wake word, microphone, speech recognition, Accessibility, ScreenCaptureKit observation,
the macOS executor on real hardware, TTS, Swift UI wiring, onboarding and permission settings.


## Session 4: voice logic and observation (Linux-testable parts)

New, no reused code. Written against the brief's state list and tested on Linux:
- `friday_engine/voice/state.py`: 16 states from the brief. Illegal transitions raise. Cancel works while paused.
  Sleep is refused mid-task (cancel first). Confirm and Deny require a pending confirmation.
- `friday_engine/voice/wake.py`: sensitivity to threshold mapping, consecutive-frame confirmation, cooldown,
  and an `UnavailableDetector` that never fires. A detector interface for a real model.
- `friday_engine/voice/speech.py`: ASR and TTS protocols. Unavailable engines raise rather than returning sample text.
  `needs_repeat` for low confidence. `sanitize_for_speech` removes JSON, code, logs, paths, and tracebacks.
- `friday_engine/observation.py`: structured observation (Accessibility elements capped at 60, OCR, history),
  a denied-permission message, a screenshot only for vision models with screen-recording permission, and a fingerprint.

Verified from the web (see WAKE_WORD.md): openWakeWord has no "hey friday" model; its pretrained models are CC BY-NC-SA 4.0.

Not reused from the reference repositories this session. The Swift microphone, Speech, Capture, AX, and Executor files
from open-skydive are still candidates, but they are tied to that project's WebSocket protocol and cannot be compiled here.


## Session 5: real reference implementations, what was actually reused

Verified in this build (Linux):
- whisper.cpp: cloned, `whisper-cli` built with CMake, `--help` runs. JSON schema taken from `examples/cli/cli.cpp`.
  Adapter: `adapters/speech_whisper.py`. Transcription of real speech: not verified (no model).
- openWakeWord: `pip install openwakeword` (0.4.0). Real ONNX inference runs on the bundled hey_jarvis model.
  Adapter: `adapters/wake_openwakeword.py`. "Hey Friday" model: does not exist.
- piper-tts: installed (1.9.2), import and API verified. No voice file, so no synthesis verified.
  Adapter: `adapters/speech_piper.py`. Licence: GPL-3.0-or-later (see TTS.md).

Reviewed, not copied:
- Cursor Voice: transcript-based wake matching. Its privacy fallback to server recognition is rejected.
- Freefall: macOS CGEvent click, double click, right click, drag, scroll and hotkeys in `backend/platform_control.py`
  (lines about 961-1200). Its non-ASCII typing overwrites the user's clipboard, which FRIDAY must not do.
  Not yet ported; the Python executor port is the next candidate.
- OpenDex: reviewed, not used.

Not done in this build: Swift AVAudioEngine capture, Accessibility observer, ScreenCaptureKit observer, Swift wiring,
onboarding, Xcode build. The Cursor Voice Swift sources are the candidate references for those.

## Session 6: bridge confirmations and local memory (new, Linux-tested)

- `bridge.py`: voice Confirm and Deny now answer the single pending confirmation. With none pending they are refused
  (`no_pending_confirmation`). With two or more pending they are refused (`ambiguous_confirmation`) and nothing is answered.
  Sleep, Disable and Repeat return `not_supported` instead of being silently ignored. The bridge does not implement them yet.
- `memory.py`: bounded local conversation memory. It stores the transcribed command and FRIDAY's spoken reply only,
  capped at 50 turns and 500 characters each. Writes are atomic with 0600 permissions. A corrupt file is set aside.
- Tests: `tests/test_bridge_voice_confirm.py`, `tests/test_memory.py`. Total: 188 passed, 4 skipped on Linux.

Not reused in this session: no new reference code. Pure Python, no third-party dependency added.
