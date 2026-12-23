
## Session 5: reference repositories and packages (verified against source or installed metadata)

| Component | Source checked | Licence (verified) | Used in FRIDAY how |
|---|---|---|---|
| openWakeWord code | github.com/dscripka/openWakeWord (cloned), PyPI `openwakeword` 0.4.0 | Code: Apache-2.0. Pretrained models: CC BY-NC-SA 4.0 (README "License" section) | `adapters/wake_openwakeword.py` calls its Python API. Not copied. |
| openWakeWord stock models | bundled in PyPI wheel `openwakeword/resources/models/` | CC BY-NC-SA 4.0 (same statement) | Runtime test only (`hey_jarvis_v0.1.onnx`). Must NOT be shipped in a commercial build. |
| Piper (rhasspy/piper) | github.com/rhasspy/piper (cloned) | MIT, but the repo is archived: "Development has moved to OHF-Voice/piper1-gpl" | Not copied. |
| piper-tts package | PyPI `piper-tts` 1.9.2 (installed), METADATA | **GPL-3.0-or-later** (home page OHF-voice/piper1-gpl) | `adapters/speech_piper.py` imports it at runtime. See TTS.md: GPL obligations apply if distributed. |
| whisper.cpp | github.com/ggml-org/whisper.cpp (cloned, built) | MIT (LICENSE file) | `adapters/speech_whisper.py` runs the built `whisper-cli` binary. Not copied. JSON schema read from `examples/cli/cli.cpp`. |
| Cursor Voice | github.com/cursorvoice/cursor-voice (cloned) | MIT (checked) | Pattern reviewed (transcript-based wake matching). No code copied. |
| Freefall | github.com/tonyd2wild/freefall (cloned) | MIT (checked) | Reviewed macOS CGEvent click, drag, scroll and clipboard approach. No code copied yet. |
| OpenDex | github.com/wassgha/opendex (cloned) | MIT (checked) | Reviewed; not used in this build. |

Not verified: the full text of each repository's LICENSE beyond the first lines I read; the copyright holders of the
Freefall and Cursor Voice files I reviewed (the MIT header names are in each repository).
