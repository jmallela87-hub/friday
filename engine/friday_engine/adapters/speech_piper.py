"""Local text-to-speech with Piper (MIT). Adapter for FRIDAY's Speaker protocol.

Piper ships its runtime and eSpeak data but NO voice. A voice is an .onnx file plus its .onnx.json
config, downloaded separately (for example from the rhasspy/piper-voices collection). Until a
voice file is present, available() is False and speak() raises. It never speaks a placeholder.

Input is sanitized with voice.speech.sanitize_for_speech before synthesis, so JSON, logs and
paths are not read aloud. Playback on macOS uses /usr/bin/afplay, run as an argument list.
"""

from __future__ import annotations

import io
import os
import subprocess
import tempfile
import threading
import wave

from ..voice.speech import BackendUnavailable, sanitize_for_speech


class PiperSpeaker:
    name = "piper"

    def __init__(self, model_path: str | None, config_path: str | None = None) -> None:
        self._model_path = model_path
        self._config_path = config_path
        self._voice = None
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def available(self) -> tuple[bool, str]:
        if not self._model_path or not os.path.isfile(self._model_path):
            return False, "No Piper voice file is configured or it is missing (.onnx). Download a voice; see TTS.md."
        try:
            import piper_tts  # noqa: F401
        except Exception as exc:
            return False, f"piper-tts is not installed ({type(exc).__name__})"
        return True, ""

    def _load(self):
        if self._voice is None:
            ok, reason = self.available()
            if not ok:
                raise BackendUnavailable(reason)
            from piper_tts import PiperVoice

            self._voice = PiperVoice.load(self._model_path, config_path=self._config_path)
        return self._voice

    def synthesize_wav(self, text: str, rate: float = 1.0) -> bytes:
        """Speak-ready WAV bytes for the sanitized text. rate 1.0 is normal; 0.5 is twice as slow."""
        spoken = sanitize_for_speech(text)
        if not spoken:
            raise ValueError("nothing speakable remains after sanitizing")
        if not 0.25 <= rate <= 2.0:
            raise ValueError("rate must be between 0.25 and 2.0")
        voice = self._load()  # checks availability first, so a missing package gives BackendUnavailable
        from piper_tts import SynthesisConfig

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            voice.synthesize_wav(spoken, wav, syn_config=SynthesisConfig(length_scale=1.0 / rate))
        return buf.getvalue()

    def speak(self, text: str, rate: float, voice: str | None) -> None:
        if voice is not None:
            raise BackendUnavailable("voice selection needs a Piper voice per file; select a model path instead")
        wav = self.synthesize_wav(text, rate)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(wav)
            path = f.name
        with self._lock:
            self._proc = subprocess.Popen(["/usr/bin/afplay", path])
        threading.Thread(target=self._cleanup, args=(path,), daemon=True).start()

    def _cleanup(self, path: str) -> None:
        proc = self._proc
        if proc is not None:
            proc.wait()
        try:
            os.unlink(path)
        except OSError:
            pass

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.terminate()

    def is_speaking(self) -> bool:
        with self._lock:
            proc = self._proc
        return proc is not None and proc.poll() is None
