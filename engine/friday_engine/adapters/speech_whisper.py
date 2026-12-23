"""Local speech-to-text with whisper.cpp (MIT). Adapter for FRIDAY's Transcriber protocol.

Runs the `whisper-cli` binary built from the whisper.cpp source, with an explicit argument list
(no shell). Input must be 16 kHz mono 16-bit PCM. Other rates are refused instead of resampled.

Confidence: whisper.cpp reports a probability per token with -ojf. This adapter uses the mean
probability of the text tokens. That is an inference from the token data, not a calibrated score.
Special tokens (names starting with "[_") are excluded.
"""

from __future__ import annotations

import json
import os
import struct
import subprocess
import tempfile
import threading

from ..voice.speech import BackendUnavailable, Transcript

REQUIRED_RATE = 16000


def pcm_to_wav(pcm: bytes, sample_rate: int) -> bytes:
    data_len = len(pcm)
    header = b"RIFF" + struct.pack("<I", 36 + data_len) + b"WAVE" + b"fmt " + struct.pack(
        "<IHHIIHH", 16, 1, 1, sample_rate, sample_rate * 2, 2, 16) + b"data" + struct.pack("<I", data_len)
    return header + pcm


def parse_whisper_json(doc: dict) -> Transcript:
    """Turn whisper.cpp -ojf output into a Transcript. Pure, so it can be tested without a model."""
    segments = doc.get("transcription") or []
    texts: list[str] = []
    probs: list[float] = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        t = seg.get("text")
        if isinstance(t, str):
            texts.append(t.strip())
        for tok in seg.get("tokens") or []:
            if not isinstance(tok, dict):
                continue
            name = str(tok.get("text", ""))
            p = tok.get("p")
            if isinstance(p, (int, float)) and not name.startswith("[_"):
                probs.append(float(p))
    text = " ".join(x for x in texts if x).strip()
    confidence = sum(probs) / len(probs) if probs else 0.0
    return Transcript(text=text, confidence=max(0.0, min(1.0, confidence)))


class WhisperCppTranscriber:
    name = "whisper.cpp"

    def __init__(self, cli_path: str | None, model_path: str | None, language: str = "en",
                 timeout: float = 60.0) -> None:
        self._cli = cli_path
        self._model = model_path
        self._language = language
        self._timeout = timeout
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._cancelled = False

    def available(self) -> tuple[bool, str]:
        if not self._cli or not os.path.isfile(self._cli):
            return False, "whisper-cli is not built or its path is not set. See ASR.md."
        if not self._model or not os.path.isfile(self._model):
            return False, "No whisper.cpp model file (ggml-*.bin) is configured or it is missing. See ASR.md."
        return True, ""

    def transcribe(self, audio: bytes, sample_rate: int, language: str) -> Transcript:
        ok, reason = self.available()
        if not ok:
            raise BackendUnavailable(reason)
        if sample_rate != REQUIRED_RATE:
            raise ValueError(f"whisper.cpp here needs {REQUIRED_RATE} Hz audio, got {sample_rate}")
        if len(audio) % 2:
            raise ValueError("audio must be 16-bit PCM")
        if not audio:
            return Transcript("", 0.0)
        with tempfile.TemporaryDirectory(prefix="friday-asr-") as tmp:
            wav_path = os.path.join(tmp, "utterance.wav")
            prefix = os.path.join(tmp, "out")
            with open(wav_path, "wb") as f:
                f.write(pcm_to_wav(audio, sample_rate))
            argv = [self._cli, "-m", self._model, "-f", wav_path, "-l", language or self._language,
                    "-ojf", "-of", prefix, "-np"]
            with self._lock:
                self._cancelled = False
                self._proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                proc = self._proc
            try:
                _, err = proc.communicate(timeout=self._timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise RuntimeError("transcription timed out") from None
            finally:
                with self._lock:
                    self._proc = None
            if self._cancelled:
                raise RuntimeError("transcription was cancelled")
            if proc.returncode != 0:
                raise RuntimeError(f"whisper-cli failed (exit {proc.returncode}): {err.decode(errors='replace')[-300:]}")
            with open(prefix + ".json", encoding="utf-8") as f:
                return parse_whisper_json(json.load(f))

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.terminate()
