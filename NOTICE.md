# Notices and attribution

This file is the entry point for licence and attribution information for the merged FRIDAY project.
Read it before distributing any build.

## Engine notices
- `engine/NOTICE.md`: engine-level notices and the status of each optional component.
- `engine/friday_engine/adapters/NOTICE.md`: notices for the optional adapters.
- `engine/REUSE_MAP.md`: which open-source projects informed which parts of the design, and what was
  reused. Parts marked historical describe a past plan, not the current code.
- `engine/ASR.md`, `engine/TTS.md`, `engine/WAKE_WORD.md`: speech and wake-word component status and licences.

## Dependency licences (read from installed package metadata on the tested setup)
| Package | Licence | Used by |
|---|---|---|
| pillow 13.0.0 | MIT-CMU | adapters/frames.py (optional) |
| numpy 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | openWakeWord dependency (optional) |
| onnxruntime 1.32.0 | MIT | openWakeWord inference (optional) |
| openwakeword 0.4.0 | Apache-2.0 code | optional wake detector |
| openWakeWord pretrained models | CC BY-NC-SA 4.0 (non-commercial) | optional wake detector; see engine/WAKE_WORD.md |
| piper-tts 1.9.2 | GPL-3.0-or-later | optional TTS adapter; see engine/TTS.md |
| pytest 9.2.0 | MIT | development only |

The core engine and the Swift app use only the Python standard library and Apple frameworks.

## Licence blockers
- Do not distribute a build that includes the non-commercial openWakeWord models without a licence that
  allows it.
- Do not distribute a build that includes piper-tts unless you are prepared to comply with GPL-3.0-or-later.
- The project has no top-level licence file yet. Until one is chosen, the code is not licensed for reuse.
