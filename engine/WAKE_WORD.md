# Wake word: "Hey Friday"

Status in this build: **not working.** The engine has the gate, the state machine, and a pluggable
detector interface. No detector is installed, so FRIDAY never activates from the wake word, and the
UI must say that.

## What was verified (fetched 2026-12-18 from the openWakeWord README)

- openWakeWord ships pretrained models for: alexa, hey mycroft, hey jarvis, hey marvin, weather, and timers.
  **There is no "hey friday" model.** [Certain, from the README and from the installed wheel]
- The PyPI `openwakeword` 0.4.0 wheel bundles these models plus the feature and VAD models, so no download is
  needed to run inference. Real inference on silence was verified in this build (score 0.0). [Certain]
- Code is Apache-2.0. Pretrained models are **CC BY-NC-SA 4.0** (non-commercial), per the README's License
  section (checked in the cloned repository). Do not ship the stock models in a commercial build. [Certain]
- A custom phrase needs training data: synthetic speech (text-to-speech) examples, several thousand
  recommended, plus a large negative set (speech, noise, music) to keep false accepts low.
  The README describes a Colab notebook for a basic model. [Certain]
- Only English models are listed as supported. [Certain]
- Whether training needs a GPU is not stated. [Unknown]
- Not verified: how well a model trained this way performs on your microphone and room. [Unknown]

## Options

1. **openWakeWord with a custom "hey friday" model** (recommended to try first).
   Train with the openWakeWord notebooks, export ONNX, and put the file at
   `~/Library/Application Support/FRIDAY/wake/hey_friday.onnx`. Then write a detector class
   that implements `WakeWordDetector` (`friday_engine/voice/wake.py`).
   The detector runs locally. It needs `onnxruntime` and `openwakeword` installed on the Mac.
   This is not implemented in this build.
2. **Another local engine** (for example Picovoice Porcupine, which uses its own custom-keyword
   training and has its own licence terms). Not evaluated in this build.

## Interface a detector must implement

```python
class WakeWordDetector(Protocol):
    name: str
    def available(self) -> tuple[bool, str]: ...   # (True, "") only when the model loads
    def start(self) -> None: ...                  # open the mic stream only here
    def stop(self) -> None: ...                   # release the mic stream
    def score(self, audio_frame: bytes, sample_rate: int) -> float: ...  # 0..1
```

`WakeGate` then applies sensitivity, consecutive-frame confirmation, and a cooldown. Sensitivity
0 is strictest and 1 is most permissive.

## Rules the controller must follow

- Call `stop()` when FRIDAY goes to Sleeping or Disabled. Listening only runs in Idle, Sleeping,
  Completed, Cancelled, or Error (see `wake_word_active` in `voice/state.py`).
- Never report "listening for Hey Friday" while `available()` is false.


## Reference: Cursor Voice's approach (reviewed, not copied)

Cursor Voice does not use a wake-word model. It runs continuous Apple speech recognition and fuzzy-matches the
partial transcript against its wake phrase. Two things to note:
- It can false-trigger on ordinary speech that contains the phrase. Its model is not a dedicated detector.
- Its code sets on-device recognition only when the device supports it. Otherwise it falls back to Apple's
  server. For FRIDAY that is a privacy failure, so FRIDAY must fail closed instead (require on-device recognition
  or disable wake word). Do not copy that fallback.

## Status

- `OpenWakeWordDetector` (friday_engine/adapters/wake_openwakeword.py) runs real inference when given a model path.
  Verified here with the stock hey_jarvis model on silence. It does not detect "Hey Friday".
- A trained "Hey Friday" model does not exist yet. Training needs synthetic speech and a large negative set.
  Per the README, the training notebooks are for openWakeWord's models. The training cost and accuracy are not verified here.
- Microphone capture (AVAudioEngine) is not built. Nothing opens a microphone yet.
