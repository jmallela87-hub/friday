# Test report

Scope: the Python engine test suite and the project consistency check. The Swift app was **not
compiled or tested**, and no macOS runtime test was run. Nothing here is a macOS result.

## 1. Results

| Environment | Python | Packages | Result |
|---|---|---|---|
| Full adapter set (`make test-engine` with the project venv) | 3.13.18 | pillow 13.0.0, numpy 2.5.5, onnxruntime 1.32.0, openwakeword 0.4.0, piper-tts 1.9.2, pytest 9.2.0 | **232 passed, 4 skipped** |
| Default system interpreter (`make test-engine`) | 3.13.18 | pytest | **232 passed, 4 skipped** |
| Core only (no optional adapters) | 3.11.18 | pytest 9.2.0 | 206 passed, 5 skipped |
| Core only | 3.12.3 | pytest 9.2.0 | 206 passed, 5 skipped |
| Core only | 3.13.18 | pytest 9.2.0 | 206 passed, 5 skipped |
| Bridge process start, no packages | 3.11.18 | none | Emitted `{"event":"ready","protocol":1}`, answered hello with `backend: none`, shut down cleanly |
| Python 3.9 grammar (parse only) | n/a (ast `feature_version=(3,9)`) | none | No syntax errors in `engine/` |
| Project consistency check (`make project-check`) | 3.13 | none | Run after fixes; see section 4 |
| Swift syntax parse (tree-sitter-swift, parse only) | n/a | tree-sitter, tree-sitter-swift | 37 files, 0 syntax errors |

The 5 skips in core-only runs are the `test_adapters` module (skipped as a unit because Pillow is missing)
plus the 4 real-adapter skips. The 4 skips in full runs are the real-adapter checks below.

## 2. The 4 skips (full environment)

They need external model files or CLI paths and are off by default:

| Skip | Enable with |
|---|---|
| openWakeWord real inference | `FRIDAY_TEST_WAKE_MODEL=<path to a model>` |
| whisper-cli run | `FRIDAY_WHISPER_CLI=<path>` |
| whisper transcription | both `FRIDAY_WHISPER_CLI` and `FRIDAY_WHISPER_MODEL=<path>` |
| Piper synthesis | `FRIDAY_PIPER_MODEL=<path to a voice model>` |

No model was supplied, so none of the four ran. Adapter output has not been verified with real speech or
wake audio.

## 3. What the engine suite covers

- `test_actions.py`: action schema, rejection of unknown kinds and bad parameters.
- `test_policy.py`: ALLOW, CONFIRM and DENY, allowlists, sensitive-text confirmation, dangerous chords, file scope, command allowlist.
- `test_control.py`: control words.
- `test_task.py`: task loop, budgets, statuses, recovery.
- `test_verify.py`: literal postconditions.
- `test_llm_ollama.py`: Ollama client against local fake servers, loopback-only check, vision detection, model choice.
- `test_bridge.py`, `test_bridge_process.py`: in-process bridge and real child-process run over stdin/stdout.
- `test_bridge_voice_confirm.py`, `test_voice_logic.py`: confirmation flow and voice logic (engine side).
- `test_remote_desktop.py` (17 tests): desktop channel, RemoteObserver, RemoteExecutor, refusal of non-app kinds.
- `test_screenshot_and_codes.py`: screenshot contract and result codes.
- `test_memory.py`: memory module (not loaded by the running app).
- `test_adapters.py`, `test_real_adapters.py`: optional adapters and their skips.

Tests use fakes from `engine/tests/observation_fakes.py`. The fakes are not in the production package.

## 4. Project consistency check

`tools/check_project.py` (standard library) checks:
- required files exist, no nested duplicate trees, fakes are out of the production package;
- Swift file names are unique and no file exceeds 900 lines;
- `project.yml` references the right source, resource and entitlement paths and the three privacy strings;
- the app launches `python -m friday_engine.bridge` with `--remote-desktop`, `--model`, `--ollama-url`, and
  resolves the engine from the bundle;
- the protocol version matches on both sides;
- no stale paths or counts in the docs;
- engine code parses under Python 3.9 grammar;
- entitlements is well-formed XML;
- licence notices exist.

Problems found and fixed during this merge:
- `docs/MAC_RUNTIME_CHECKLIST.md` told testers to run `cd FRIDAY`. Replaced with repository-root commands.
- The checklist's kill-switch step expected a cancel that the build cannot produce. Marked as a known gap.
- The checklist's engine test step is now `make test-engine`.
- `engine/README.md` still gave an old test count. Rewritten.
- `observation_fakes.py` used relative imports after the move. Changed to absolute imports.
- `test_adapters.py` broke collection without Pillow. Added `importorskip`.

## 5. What is not tested

- Swift compilation, Swift warnings, and any Swift unit test (none exist).
- XcodeGen generation and `xcodebuild` (needs a Mac with Xcode.app).
- Any macOS runtime behaviour: permissions, Accessibility, Screen Recording, microphone, speech, clicks, typing.
- A real Ollama model. All Ollama tests use local fake servers.
- Real speech recognition, synthesis, or wake detection.
- Python 3.9 at runtime.
- The kill switch, input monitor, file and command executors (not implemented or not wired).

Use `docs/MAC_RUNTIME_CHECKLIST.md` to record each result on a Mac. A step counts as passed only when
you observe it.
