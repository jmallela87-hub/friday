# Adapted from Open Skydive, src/openskydive/capture/gate.py and capture/ring.py (MIT, see NOTICE.md).
"""Frame helpers (Pillow) and a change gate that keeps frames only when the screen changed.

Pillow is an optional dependency, needed only by the macOS observer. The engine core
never imports this module.
"""

from __future__ import annotations

import io
import threading
import time
from collections import deque
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageStat

THUMB = (96, 60)


def fit_size(width: int, height: int, max_edge: int) -> tuple[int, int]:
    """Size with the long edge capped at max_edge, aspect kept, never upscaled."""
    long_edge = max(width, height)
    if long_edge <= max_edge:
        return width, height
    s = max_edge / long_edge
    return max(1, round(width * s)), max(1, round(height * s))


def downscale(img: Image.Image, max_edge: int) -> Image.Image:
    size = fit_size(img.width, img.height, max_edge)
    if size == img.size:
        return img
    return img.resize(size, Image.Resampling.BILINEAR)


def encode_jpeg(img: Image.Image, quality: int = 70) -> bytes:
    if img.mode != "RGB":
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=False)
    return buf.getvalue()


def thumbnail(img: Image.Image) -> Image.Image:
    return img.convert("L").resize(THUMB, Image.Resampling.BILINEAR)


def diff_score(a: Image.Image | None, b: Image.Image) -> float:
    """Mean absolute difference of two gray thumbnails, 0..255. No previous frame -> 255."""
    if a is None:
        return 255.0
    return float(ImageStat.Stat(ImageChops.difference(a, b)).mean[0])


class ChangeGate:
    """Keep a frame when it differs enough from the last kept frame, or when
    `heartbeat_s` has passed so the planner never works from a stale view."""

    def __init__(self, threshold: float = 1.5, heartbeat_s: float = 2.0):
        self.threshold = threshold
        self.heartbeat_s = heartbeat_s
        self.last_thumb: Image.Image | None = None
        self.last_kept_t: float | None = None

    def check(self, img: Image.Image, t: float) -> tuple[bool, bool, float]:
        """Return (keep, changed, score)."""
        th = thumbnail(img)
        score = diff_score(self.last_thumb, th)
        changed = score >= self.threshold
        heartbeat = self.last_kept_t is None or (t - self.last_kept_t) >= self.heartbeat_s
        keep = changed or heartbeat
        if keep:
            self.last_thumb = th
            self.last_kept_t = t
        return keep, changed, score


@dataclass
class Frame:
    t: float
    changed: bool
    jpeg: bytes
    seq: int = 0


class FrameRing:
    """Thread-safe ring of recent kept frames."""

    def __init__(self, size: int = 8):
        self._frames: deque[Frame] = deque(maxlen=size)
        self._lock = threading.Lock()
        self._seq = 0
        self.last_changed_t: float | None = None

    def push(self, frame: Frame) -> Frame:
        with self._lock:
            self._seq += 1
            frame.seq = self._seq
            self._frames.append(frame)
            if frame.changed:
                self.last_changed_t = frame.t
        return frame

    def newest(self) -> Frame | None:
        with self._lock:
            return self._frames[-1] if self._frames else None

    def changed_after(self, t: float) -> Frame | None:
        with self._lock:
            for f in self._frames:
                if f.changed and f.t > t:
                    return f
        return None


def capture_frame_if_changed(gate: ChangeGate, ring: FrameRing, img: Image.Image, now: float | None = None,
                             max_edge: int = 1280) -> Frame | None:
    """Gate one captured image into the ring. Returns the stored frame, or None when skipped."""
    now = time.monotonic() if now is None else now
    keep, changed, _ = gate.check(img, now)
    if not keep:
        return None
    return ring.push(Frame(t=now, changed=changed, jpeg=encode_jpeg(downscale(img, max_edge))))
