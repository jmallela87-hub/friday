# Local text-to-speech: Piper, and a licence decision you must make

## Licence (verified from installed package metadata)

The `piper-tts` package on PyPI (version 1.9.2, which I installed) declares **GPL-3.0-or-later**, and its home page
is `OHF-voice/piper1-gpl`. The original `rhasspy/piper` repository is MIT, but it is archived and points to that GPL project.

Consequence: if FRIDAY is distributed (to anyone, including a paid build) with `piper-tts` inside the app, GPL terms
apply to the combined work. That affects how the app can be licensed. This is a decision for you, possibly with
legal advice. I have not resolved it.

Options:
1. **Personal use only**: install `piper-tts` yourself. Do not bundle it. Keep the adapter as an optional backend.
2. **Distributed app**: use macOS's built-in `AVSpeechSynthesizer` (native, no third-party licence). The Swift
   side still has to be built and compiled on a Mac. Piper stays optional.

## Voice files (not downloaded in this build)

A Piper voice is an `.onnx` model plus its `.onnx.json` config. The `piper-tts` package ships no voice. Voices are
published by the rhasspy/piper-voices collection on Hugging Face. That host was not reachable from this build,
so the exact voice files and their licences are NOT verified here. Check each voice's own licence before use.

## What is verified here

- `piper_tts` imports, and `PiperVoice.load`, `synthesize_wav` and `SynthesisConfig(length_scale=...)` exist with
  the signatures used by `friday_engine/adapters/speech_piper.py`.
- Missing packages and missing voice files raise `BackendUnavailable`. Nothing is spoken as a placeholder.
- Synthesis of real audio: NOT verified (no voice file).

## Config

Set `FRIDAY_PIPER_MODEL` to the voice `.onnx` file. `PiperSpeaker(model_path, config_path)` reads the config
from the same name plus `.json` when `config_path` is not given. Speech is sanitized before synthesis, so JSON,
logs and paths are not read aloud.
