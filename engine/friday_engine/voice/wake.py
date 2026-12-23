"""Wake-word gating. The detector is pluggable; no model is bundled and none is faked.

WakeGate decides when a stream of per-frame scores counts as "Hey Friday":
- sensitivity 0..1 maps to a score threshold (higher sensitivity = lower threshold = more triggers);
- N consecutive frames above the threshold are required (fewer false positives from one noisy frame);
- a cooldown after each activation suppresses repeats.

Activation is only possible while the detector reports itself available. An unavailable detector
never activates, and the UI must say so.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class WakeWordDetector(Protocol):
    name: str

    def available(self) -> tuple[bool, str]: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def score(self, audio_frame: bytes, sample_rate: int) -> float: ...


class UnavailableDetector:
    """Default. Reports that no local wake-word model is installed. It never fires."""

    name = "none"
    REASON = ("No local wake-word model is installed. Hey Friday needs a trained model; "
              "see WAKE_WORD.md for the required files and how to add one.")

    def available(self) -> tuple[bool, str]:
        return False, self.REASON

    def start(self) -> None:
        raise RuntimeError(self.REASON)

    def stop(self) -> None:
        return None

    def score(self, audio_frame: bytes, sample_rate: int) -> float:
        return 0.0


@dataclass(frozen=True)
class WakeConfig:
    enabled: bool = True
    sensitivity: float = 0.5          # 0 = strictest, 1 = most permissive
    frames_required: int = 3          # consecutive frames above threshold
    cooldown_s: float = 3.0

    def __post_init__(self) -> None:
        if not 0.0 <= self.sensitivity <= 1.0:
            raise ValueError("sensitivity must be between 0 and 1")
        if self.frames_required < 1:
            raise ValueError("frames_required must be at least 1")
        if self.cooldown_s < 0:
            raise ValueError("cooldown_s cannot be negative")

    @property
    def threshold(self) -> float:
        # sensitivity 0 -> 0.9, sensitivity 1 -> 0.5
        return 0.9 - 0.4 * self.sensitivity


class WakeGate:
    def __init__(self, config: WakeConfig) -> None:
        self.config = config
        self._run = 0
        self._last_activation: float | None = None

    def feed(self, score: float, now: float) -> bool:
        """Feed one frame score at time `now` (seconds). True when the wake word is accepted."""
        if not self.config.enabled:
            self._run = 0
            return False
        if self._last_activation is not None and now - self._last_activation < self.config.cooldown_s:
            self._run = 0
            return False
        if score >= self.config.threshold:
            self._run += 1
        else:
            self._run = 0
        if self._run >= self.config.frames_required:
            self._run = 0
            self._last_activation = now
            return True
        return False


def gate_with_detector(detector: WakeWordDetector, config: WakeConfig) -> tuple[bool, str]:
    """Check whether listening can start. Returns (ok, reason)."""
    if not config.enabled:
        return False, "wake word is turned off in settings"
    ok, reason = detector.available()
    return ok, ("" if ok else reason)
