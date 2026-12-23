"""Speech-to-text and text-to-speech interfaces, the speech sanitizer, and an honest fallback.

Real engines (macOS SFSpeechRecognizer or AVAudioEngine capture, AVSpeechSynthesizer) live in the
Swift app and are not part of this build. They must implement these protocols. Until one is
connected, the unavailable implementations raise BackendUnavailable. They never return sample text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol


class BackendUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Transcript:
    text: str
    confidence: float  # 0..1 as reported by the engine; 0 if the engine does not report one

    @property
    def needs_repeat(self) -> bool:
        """True when FRIDAY should ask the user to repeat instead of acting."""
        return not self.text.strip() or self.confidence < 0.5


class Transcriber(Protocol):
    name: str

    def transcribe(self, audio: bytes, sample_rate: int, language: str) -> Transcript: ...
    def cancel(self) -> None: ...


class Speaker(Protocol):
    name: str

    def speak(self, text: str, rate: float, voice: str | None) -> None: ...
    def stop(self) -> None: ...
    def is_speaking(self) -> bool: ...


class UnavailableTranscriber:
    name = "none"

    def transcribe(self, audio: bytes, sample_rate: int, language: str) -> Transcript:
        raise BackendUnavailable("no speech-to-text engine is connected in this build")

    def cancel(self) -> None:
        return None


class UnavailableSpeaker:
    name = "none"

    def speak(self, text: str, rate: float, voice: str | None) -> None:
        raise BackendUnavailable("no text-to-speech engine is connected in this build")

    def stop(self) -> None:
        return None

    def is_speaking(self) -> bool:
        return False


_CODE_FENCE = re.compile(r"```.*?```", re.S)
_JSON_LIKE = re.compile(r"[{\[].*?[}\]]", re.S)
_DEBUG_PREFIX = re.compile(r"^\s*(\[?(DEBUG|INFO|WARN|WARNING|ERROR|TRACE)\]?[:\s]|Traceback|  File |\{|\[)", re.M)
_HEX_OR_PATH = re.compile(r"(/[\w.\-]+){2,}|0x[0-9a-fA-F]{4,}")
MAX_SPEECH_CHARS = 400


def sanitize_for_speech(text: str) -> str:
    """Return text that is safe to speak: no JSON, code, logs, paths or hex. Empty if nothing remains."""
    t = _CODE_FENCE.sub(" ", text)
    t = _JSON_LIKE.sub(" ", t)
    kept = [line for line in t.splitlines() if line.strip() and not _DEBUG_PREFIX.match(line)]
    t = " ".join(kept)
    t = _HEX_OR_PATH.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > MAX_SPEECH_CHARS:
        cut = t[:MAX_SPEECH_CHARS]
        end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
        t = cut[: end + 1] if end > 80 else cut.rstrip() + "."
    return t
