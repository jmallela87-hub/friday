# FRIDAY

FRIDAY is a local, voice-first macOS desktop agent. A native SwiftUI menu-bar app runs a Python
engine as a child process. The engine owns every safety decision: it parses the model's proposed
actions, checks them against a fail-closed policy, asks you to confirm risky ones, runs them through
the Mac app, and verifies the result. The model runs locally through Ollama. Nothing is sent to a cloud
speech service.

**Read this first: nothing in this project has been compiled or run on macOS.** The Python engine is
tested (see `docs/TEST_REPORT.md`). The Swift app has not been built by any tool here. Treat every
macOS behaviour as unverified until you finish `docs/MAC_RUNTIME_CHECKLIST.md` on a real Mac.
`docs/UNVERIFIED_FEATURES.md` lists each feature and its real status.

## Status at a glance

| Area | Status |
|---|---|
| Python engine: action parsing, policy, confirmation, task loop, bridge protocol | Implemented, tested (232 pass, 4 skipped) |
| Ollama client and planner (JSON plans, vision only for vision models, fail closed) | Implemented, tested against local fake HTTP servers. **Not run against a real Ollama model here** |
| Remote desktop channel (engine ↔ Mac app, screenshot contract, verification) | Implemented, tested in Python |
| Swift app (menu bar, setup, settings, voice, screen and accessibility observers, executor) | Implemented in source. **Never compiled** |
| Desktop actions on a Mac (click, type, keys, scroll, open/focus app) | Implemented in source. **Not run on macOS** |
| Wake phrase "Hey Friday" | Implemented as on-device text matching in Swift. **Not verified on macOS.** The engine-side wake detector is not installed |
| File read/write/delete and shell commands | Policy checks exist. **No executor exists**, so these actions are refused |
| Esc-twice kill switch | **Not wired** into the running engine |
| Piper TTS, Whisper ASR, openWakeWord adapters | Code and tests exist. **Not loaded by the running app** |

## Repository layout

```
project.yml              XcodeGen spec (the Xcode project is generated, never hand-edited)
Makefile                 every build, test and run command
app/FRIDAY/              Swift sources (App, Bridge, Core, Execution, Observation, Voice, Views, ...)
engine/friday_engine/    Python engine, copied into the app bundle at build time
engine/tests/            engine test suite (fakes live here, never in the engine package)
engine/requirements*.txt pinned dependencies: core (none), adapters, dev
docs/                    VS Code guide, architecture and dependency report, test report,
                         unverified-features list, Mac runtime checklist
tools/                   check_project.py (layout and wiring checks), swift_syntax_check.py
NOTICE.md                licences and attribution (start here for distribution)
```

## Requirements

- A Mac running macOS 14 (Sonoma) or newer.
- **Full Xcode.app** (version 15 or newer). Command Line Tools alone are not enough, because
  `xcodebuild` ships only with Xcode.app. You do not have to open the Xcode IDE.
- Homebrew (https://brew.sh).
- Python 3.11 or newer. The engine has no third-party dependencies. Install one with
  `brew install python@3.12`. See the Python note under Troubleshooting.
- XcodeGen: `brew install xcodegen`.
- Ollama (https://ollama.com), running locally.
- VS Code is optional. Every command below works in any terminal opened in the project folder.

## Setup and build (exact steps)

Run these in a terminal, from the project folder (the folder that contains `Makefile`):

```sh
# 1. Check the project without a Mac build (works on any OS with Python 3.11+)
make check

# 2. Confirm full Xcode is selected. Required for xcodebuild.
xcodebuild -version
# If this fails, run:
sudo xcode-select -s /Applications/Xcode.app/Contents/Developer

# 3. Generate the Xcode project from project.yml
make generate

# 4. Build FRIDAY.app (Debug, ad-hoc signed, no Apple developer account needed)
make build

# 5. Launch it
make run
```

`make build` writes the app to `build/Build/Products/Debug/FRIDAY.app`. Run `make clean` to remove
build output and the generated `FRIDAY.xcodeproj`. The generated project is recreated by `make generate`.

Optional, for development tests and the Swift syntax check:

```sh
python3 -m venv .venv
.venv/bin/pip install -r engine/requirements-dev.txt   # pytest plus the optional adapters
.venv/bin/pip install tree-sitter tree-sitter-swift     # only for `make syntax-check`
```

The core engine needs none of these packages. `make test-engine` works with any Python 3.11+ that
has pytest installed.

## Model configuration

FRIDAY never picks a model for you. Pull the models you want, then choose one in the app:

```sh
ollama serve              # if Ollama is not already running
ollama pull <text-model>  # planner model, for example one you have chosen
ollama pull <vision-model>  # only if you want screenshots sent to the model
ollama list               # the chosen tag must appear here
```

In FRIDAY, open **Models** and select the tag. The app passes it to the engine as `--model` when the
engine starts, so changing the model takes effect after the engine restarts. The engine reads the
Ollama address from `--ollama-url` (default `http://127.0.0.1:11434`). Only loopback addresses are
accepted. Any other address makes the planner refuse to start, and the app reports it.

Screenshots are sent to the model only when the selected model reports vision support and Screen
Observation is on. Otherwise a task fails with `screenshot_unavailable`. This is intended (fail closed).

## Permissions

FRIDAY needs these macOS permissions. The setup screen shows each one. It shows OK only after the
system reports the permission as granted, and you can use **Check Again** after granting:

- **Microphone**: for voice commands.
- **Accessibility**: to click, type and press keys in other apps. Turn FRIDAY on in the list.
- **Screen Recording**: for screenshots. You may need to restart FRIDAY after granting it.
- **Speech Recognition**: the wake phrase and requests use Apple's on-device recognition. Download the
  English on-device model in System Settings › Keyboard › Dictation if the setup screen asks for it.

Because the build is ad-hoc signed, macOS can reset these grants after a rebuild. If permissions stop
working after `make build`, remove FRIDAY from the lists and grant them again.

## Tests

```sh
make test-engine   # engine suite: 232 passed, 4 skipped on the tested setup
make check         # engine suite + project consistency check
```

The 4 skips need external models or CLI paths you set with environment variables. The full list and
the reasons are in `docs/TEST_REPORT.md`. No Swift unit tests exist yet.

## Troubleshooting

- **"Python not found"** or the engine fails at start: set the interpreter in Settings › Agent. The app
  checks `/opt/homebrew/bin/python3`, then `/usr/local/bin/python3`, then `/usr/bin/python3`. On a
  current macOS, `/usr/bin/python3` is an older Python 3 (3.9 at the time of writing). The engine is
  only tested on 3.11 to 3.13, so use a Homebrew Python 3.11+.
- **"The friday_engine package is missing"**: the app bundle does not contain `friday_engine`. Run
  `make clean && make build`. Check the build log for resource copy warnings.
- **Ollama not reachable**: start Ollama (`ollama serve`) and check the address in Settings › Models.
- **"Model is not installed"**: the selected tag is not in `ollama list`. Pull it or choose another.
- **Tasks refuse to start**: the engine needs a model. Choose one, then restart the engine.
- **Protocol mismatch / "Reinstall FRIDAY"**: the Swift app and `friday_engine` disagree on
  `PROTOCOL_VERSION`. Run `make check`. It reports the mismatch.
- **Wake phrase never triggers**: check the on-device English speech model is installed and the status
  shows ready. Misses and false matches are expected (see the checklist).
- **Build errors in Swift**: this project has not been compiled yet. Record the first error with file and
  line, and start with `make typecheck` (Command Line Tools only) for a faster type check.

## Licences

FRIDAY's own code is not yet licensed for distribution. Some optional components carry licences that
block commercial distribution, including the pretrained openWakeWord models (CC BY-NC-SA 4.0) and the
piper-tts package (GPL-3.0-or-later). Read `NOTICE.md` before distributing any build.
