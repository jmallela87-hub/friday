# friday_engine: the Python engine

The engine is the part of FRIDAY that decides what is allowed. The Swift app starts it as
`python -m friday_engine.bridge --remote-desktop --model <tag> --ollama-url <url>`, with the bundled
`friday_engine` folder as the working directory. The two talk over JSON lines on stdin and stdout
(protocol version 1). The core engine uses only the Python standard library.

For the full architecture and dependency picture, see `../docs/ARCHITECTURE_AND_DEPENDENCIES.md`.
For test results, see `../docs/TEST_REPORT.md`.

## Layout

| File | Role | Loaded by the running app? |
|---|---|---|
| `actions.py` | Action schema: 12 kinds with typed parameters. Unknown or malformed input is rejected | yes |
| `policy.py` | Fail-closed safety policy. Every action returns ALLOW, CONFIRM or DENY. Any error returns DENY | yes |
| `control.py` | Spoken or typed control words: pause, resume, stop, yes, no | yes |
| `task.py` | Task loop: Observe, Plan, Validate, Confirm, Execute, Verify, Recover, with step and time budgets | yes |
| `verify.py` | Literal postcondition checks: `text_contains`, `text_absent` | yes |
| `remote.py` | Desktop channel to the Mac app: screenshot contract, RemoteObserver, RemoteExecutor | yes |
| `bridge.py` | JSON-lines server, protocol version 1, confirmation flow with `confirm_resolved` events | yes |
| `llm/ollama.py` | Stdlib Ollama client: loopback only, streaming chat, model listing, vision check | yes |
| `adapters/ollama_planner.py` | Planner: JSON-mode plans, images only for vision models, fails closed | yes |
| `memory.py` | Memory store | no. Tested only |
| `observation.py` | Observation helpers | no. Tested only |
| `voice/state.py`, `voice/speech.py`, `voice/wake.py` | Voice state machine and wake logic | no. Tested only |
| `adapters/frames.py`, `input_monitor.py`, `killswitch.py`, `mac_quartz.py` | Screen frames, input monitor, kill switch, Quartz bridge | no. Not wired (see below) |
| `adapters/speech_whisper.py`, `speech_piper.py`, `wake_openwakeword.py` | Optional ASR, TTS and wake-word adapters | no. Not loaded |

"Loaded by the running app" was measured by tracing the import closure of `bridge.py`.

## Inbound requests the bridge accepts

- A task request carrying a `goal`.
- `control` with a `word` (pause, resume, stop, yes, no).
- `configure` with `allowed_roots` and `allowed_apps`.
- `confirm` with `confirm_id` and `allow`. A confirmation that is ambiguous, or does not match a pending
  request, is refused.
- `desktop_reply` (the Mac app's answer to a desktop request).
- `shutdown`.

## Actions and where they execute

| Action | Policy | Executed by |
|---|---|---|
| `click_element`, `type_text`, `press_keys`, `scroll`, `open_app`, `focus_app` | ALLOW or CONFIRM. Apps must be on the allowlist. Sensitive text and some shortcuts need confirmation | Mac app (`ComputerExecutor.swift`) through the desktop channel. **Not run on macOS yet** |
| `wait` | ALLOW | Engine (sleeps up to 10 s) |
| `done` | ALLOW | Engine (ends the task after verification) |
| `run_command` | DENY unless the command is on the allowlist. Git is limited to read-only subcommands | **Nothing executes it.** The engine and the Mac app both refuse it |
| `read_file` | ALLOW only inside allowed folders | **Nothing executes it** |
| `write_file`, `delete_file` | CONFIRM inside allowed folders. Paths outside them are denied | **Nothing executes them** |

The file and command rows are a real limit: the policy is tested, but no executor exists. A plan that
uses them is refused, not run.

## Known gaps

- The kill switch (Esc twice) and the input monitor are not created by the bridge. Pressing Esc does not stop a task.
- The engine's wake-word detector is not installed. The wake phrase is handled on the Swift side.
- The engine's speech adapters (Whisper, Piper) are not loaded. Speech recognition and synthesis run through
  Apple's APIs in the Swift app. Neither path has been tested with real models or voices.
- Sensitive-word matching is keyword-based and can miss paraphrases.
- Default allowed apps and folders come from configuration. The app sends them with `configure`.

## Running the tests

```sh
cd engine
python3 -m pytest -q
```

From the repository root, use `make test-engine`. See `../docs/TEST_REPORT.md` for the expected output
and the four skips.

## Licences

Optional adapters have their own licences. Read `NOTICE.md`, `WAKE_WORD.md`, `TTS.md` and `ASR.md`
before distributing.
