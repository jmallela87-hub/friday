"""Wake-word detector backed by openWakeWord (Apache-2.0 code).

Runtime: `openwakeword` Python package, which bundles its ONNX runtime models and a
Silero VAD. The package's stock models include hey_jarvis, hey_mycroft, alexa, hey_marvin,
weather and timer. None of them is "Hey Friday". A custom model must be trained and passed
as `model_path`; see WAKE_WORD.md.

Licence: openWakeWord code is Apache-2.0. Its pretrained models are CC BY-NC-SA 4.0 (non-commercial).
Do not ship them in a commercial build. A model trained by you is governed by your own licence choice.

This adapter does not open a microphone. It receives 16 kHz mono int16 PCM from the caller
(the Swift AVAudioEngine capture, once built) and returns scores. openWakeWord processes
1280-sample (80 ms) frames.
"""

from __future__ import annotations

import os
from typing import Any

FRAME_SAMPLES = 1280       # 80 ms at 16 kHz, the size openWakeWord expects
REQUIRED_RATE = 16000


class OpenWakeWordDetector:
    name = "openwakeword"

    def __init__(self, model_path: str | None) -> None:
        self._model_path = model_path
        self._model: Any = None
        self._pending = b""

    def available(self) -> tuple[bool, str]:
        if not self._model_path:
            return False, ("No wake-word model is configured. openWakeWord has no \"Hey Friday\" model; "
                           "train one and set its path. See WAKE_WORD.md.")
        if not os.path.isfile(self._model_path):
            return False, f"Wake-word model file not found: {self._model_path}"
        try:
            import openwakeword  # noqa: F401
        except Exception as exc:
            return False, f"openwakeword is not installed ({type(exc).__name__})"
        return True, ""

    def start(self) -> None:
        ok, reason = self.available()
        if not ok:
            raise RuntimeError(reason)
        from openwakeword.model import Model

        self._model = Model(wakeword_model_paths=[self._model_path])
        self._pending = b""

    def stop(self) -> None:
        self._model = None
        self._pending = b""

    def score(self, audio_frame: bytes, sample_rate: int) -> float:
        """Max score over the complete 80 ms frames in this call. Partial frames are kept for the next call."""
        if self._model is None:
            raise RuntimeError("detector is not started")
        if sample_rate != REQUIRED_RATE:
            raise ValueError(f"openWakeWord needs {REQUIRED_RATE} Hz audio, got {sample_rate}")
        if len(audio_frame) % 2:
            raise ValueError("audio must be 16-bit PCM (even byte count)")
        import numpy as np

        self._pending += audio_frame
        step = FRAME_SAMPLES * 2
        best = 0.0
        while len(self._pending) >= step:
            chunk, self._pending = self._pending[:step], self._pending[step:]
            samples = np.frombuffer(chunk, dtype="<i2")
            prediction = self._model.predict(samples)
            if prediction:
                best = max(best, max(float(v) for v in prediction.values()))
        return min(1.0, max(0.0, best))
