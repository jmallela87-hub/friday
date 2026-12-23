"""Adapters for openWakeWord, Piper and whisper.cpp.

Unit tests run everywhere. Runtime tests need real files and are SKIPPED, with the reason shown,
when those files are not configured through environment variables:
  FRIDAY_TEST_WAKE_MODEL   path to an openWakeWord .onnx (the pip package bundles hey_jarvis_v0.1.onnx)
  FRIDAY_WHISPER_CLI       path to a built whisper-cli binary
  FRIDAY_WHISPER_MODEL     path to a ggml-*.bin model (not in the repo; download separately)
  FRIDAY_PIPER_MODEL       path to a Piper voice .onnx (not in the repo; download separately)
A skipped test is not a passed test. The report must say which runtime tests did not run.
"""

import io
import os
import subprocess
import wave

import pytest

from friday_engine.adapters.speech_piper import PiperSpeaker
from friday_engine.adapters.speech_whisper import WhisperCppTranscriber, parse_whisper_json, pcm_to_wav
from friday_engine.adapters.wake_openwakeword import FRAME_SAMPLES, OpenWakeWordDetector
from friday_engine.voice.speech import BackendUnavailable

WAKE_MODEL = os.environ.get("FRIDAY_TEST_WAKE_MODEL")
WHISPER_CLI = os.environ.get("FRIDAY_WHISPER_CLI")
WHISPER_MODEL = os.environ.get("FRIDAY_WHISPER_MODEL")
PIPER_MODEL = os.environ.get("FRIDAY_PIPER_MODEL")


# ---------- unit: whisper parsing and WAV header ----------

def test_whisper_json_parsing_uses_text_tokens_only():
    doc = {"transcription": [{"text": " Open Safari.", "tokens": [
        {"text": "[_BEG_]", "p": 0.99}, {"text": " Open", "p": 0.8},
        {"text": " Safari", "p": 0.6}, {"text": ".", "p": 0.4}]}]}
    t = parse_whisper_json(doc)
    assert t.text == "Open Safari."
    assert t.confidence == pytest.approx(0.6)  # mean of 0.8, 0.6, 0.4; special token excluded


def test_whisper_json_with_no_speech_is_empty_with_zero_confidence():
    t = parse_whisper_json({"transcription": []})
    assert t.text == "" and t.confidence == 0.0 and t.needs_repeat


def test_pcm_to_wav_writes_a_valid_16khz_mono_file():
    pcm = (b"\x01\x00" * 1600)
    with wave.open(io.BytesIO(pcm_to_wav(pcm, 16000))) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (1, 2, 16000, 1600)


# ---------- unit: unavailable paths fail closed ----------

def test_openwakeword_without_model_is_unavailable_and_never_scores():
    d = OpenWakeWordDetector(None)
    ok, reason = d.available()
    assert ok is False and "Hey Friday" in reason
    with pytest.raises(RuntimeError):
        d.start()
    with pytest.raises(RuntimeError):
        d.score(b"\x00" * 2560, 16000)


def test_openwakeword_rejects_wrong_sample_rate_and_odd_bytes(tmp_path):
    model = tmp_path / "m.onnx"
    model.write_bytes(b"x")
    d = OpenWakeWordDetector(str(model))
    d._model = object()  # bypass start() only to reach the argument checks
    with pytest.raises(ValueError):
        d.score(b"\x00" * 2560, 44100)
    with pytest.raises(ValueError):
        d.score(b"\x00" * 3, 16000)


def test_piper_without_voice_is_unavailable_and_refuses_to_speak():
    s = PiperSpeaker(None)
    assert s.available()[0] is False
    with pytest.raises(BackendUnavailable):
        s.speak("Opened Safari.", 1.0, None)


def test_piper_refuses_text_that_sanitizes_to_nothing_before_loading_a_voice():
    with pytest.raises(ValueError):
        PiperSpeaker("/nonexistent.onnx").synthesize_wav('{"json": "only"}')


def test_whisper_without_binary_or_model_is_unavailable():
    t = WhisperCppTranscriber(None, None)
    assert t.available()[0] is False
    with pytest.raises(BackendUnavailable):
        t.transcribe(b"\x00\x00", 16000, "en")


def test_whisper_refuses_non_16khz_audio(tmp_path):
    cli = tmp_path / "whisper-cli"
    cli.write_text("#!/bin/sh\n")
    model = tmp_path / "ggml.bin"
    model.write_bytes(b"x")
    t = WhisperCppTranscriber(str(cli), str(model))
    with pytest.raises(ValueError):
        t.transcribe(b"\x00\x00", 48000, "en")


# ---------- runtime: openWakeWord (real ONNX inference) ----------

@pytest.mark.skipif(not WAKE_MODEL, reason="FRIDAY_TEST_WAKE_MODEL not set; real openWakeWord inference not run")
def test_openwakeword_real_inference_on_silence_is_low_and_partial_frames_are_buffered():
    d = OpenWakeWordDetector(WAKE_MODEL)
    assert d.available()[0] is True
    d.start()
    try:
        assert d.score(b"\x00\x00" * 1000, 16000) == 0.0  # less than one frame: nothing processed yet
        s = d.score(b"\x00\x00" * (FRAME_SAMPLES - 1000 + FRAME_SAMPLES), 16000)
        assert 0.0 <= s <= 0.05, f"silence scored {s}"
    finally:
        d.stop()


# ---------- runtime: whisper.cpp binary ----------

@pytest.mark.skipif(not WHISPER_CLI, reason="FRIDAY_WHISPER_CLI not set; whisper-cli not run")
def test_whisper_cli_binary_runs():
    r = subprocess.run([WHISPER_CLI, "--help"], capture_output=True, timeout=30)
    assert r.returncode == 0 and b"whisper" in (r.stdout + r.stderr).lower()


@pytest.mark.skipif(not (WHISPER_CLI and WHISPER_MODEL),
                    reason="FRIDAY_WHISPER_CLI and FRIDAY_WHISPER_MODEL not both set; transcription not run")
def test_whisper_transcribes_silence_without_inventing_words():
    t = WhisperCppTranscriber(WHISPER_CLI, WHISPER_MODEL)
    result = t.transcribe(b"\x00\x00" * 16000, 16000, "en")  # one second of silence
    assert result.needs_repeat is True or len(result.text) < 40


# ---------- runtime: Piper ----------

@pytest.mark.skipif(not PIPER_MODEL, reason="FRIDAY_PIPER_MODEL not set; Piper synthesis not run")
def test_piper_synthesizes_real_wav_from_sanitized_text():
    wav_bytes = PiperSpeaker(PIPER_MODEL).synthesize_wav("I opened Safari. {\"debug\": 1}")
    with wave.open(io.BytesIO(wav_bytes)) as w:
        assert w.getnframes() > 0 and w.getframerate() > 0
