"""Structured observation for the planner: Accessibility first, OCR and screenshots as support.

Accessibility is the primary ground truth. Screenshots are attached only when the selected model
reports the vision capability. Text-only models receive the text description and no image.

Element collection is capped (count and depth) so a huge window cannot blow up the prompt.
If Accessibility is not granted, the observation says so, instead of pretending the screen is empty.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .task import Observation

MAX_ELEMENTS = 60
MAX_TEXT_CHARS = 6000
MAX_HISTORY = 8


@dataclass(frozen=True)
class AXElement:
    role: str
    label: str = ""
    value: str = ""
    enabled: bool = True
    focused: bool = False
    actions: tuple[str, ...] = ()
    depth: int = 0


@dataclass
class ScreenSnapshot:
    app: str
    window_title: str
    accessibility_granted: bool
    elements: Sequence[AXElement] = ()
    ocr_text: str = ""
    screenshot_jpeg: bytes | None = None
    screen_recording_granted: bool = False


@dataclass
class StructuredObservation:
    app: str
    window_title: str
    text: str
    fingerprint: str
    elements_total: int
    elements_shown: int
    image: bytes | None = field(default=None, repr=False)
    notes: tuple[str, ...] = ()

    def as_observation(self) -> Observation:
        return Observation(text=self.text, fingerprint=self.fingerprint)


def build_observation(snapshot: ScreenSnapshot, history: Iterable[str] = (),
                      model_has_vision: bool = False) -> StructuredObservation:
    notes: list[str] = []
    lines = [f"App: {snapshot.app or 'unknown'}", f"Window: {snapshot.window_title or 'unknown'}"]

    if snapshot.accessibility_granted:
        ordered = sorted(snapshot.elements, key=lambda e: e.depth)
        shown = [e for e in ordered if e.label or e.value][:MAX_ELEMENTS]
        total = len(snapshot.elements)
        lines.append(f"Accessible elements ({len(shown)} of {total} shown):")
        for e in shown:
            state = []
            if e.focused:
                state.append("focused")
            if not e.enabled:
                state.append("disabled")
            tag = f" [{', '.join(state)}]" if state else ""
            value = f" value={e.value!r}" if e.value else ""
            acts = f" actions={','.join(e.actions)}" if e.actions else ""
            lines.append(f"- {e.role} {e.label!r}{value}{acts}{tag}")
        if total > len(shown):
            notes.append("element list truncated")
    else:
        lines.append("Accessibility is not granted: element data is unavailable. Do not assume UI state.")
        notes.append("accessibility not granted")

    if snapshot.ocr_text.strip():
        lines.append("Text on screen (OCR):")
        lines.append(snapshot.ocr_text.strip()[:2000])
    elif not snapshot.accessibility_granted:
        notes.append("no OCR text")

    recent = list(history)[-MAX_HISTORY:]
    if recent:
        lines.append("Recent actions:")
        lines.extend(f"- {h}" for h in recent)

    text = "\n".join(lines)[:MAX_TEXT_CHARS]
    fp_src = "|".join([snapshot.app, snapshot.window_title] + [f"{e.role}:{e.label}:{e.value}" for e in snapshot.elements[:200]])
    fingerprint = hashlib.sha256(fp_src.encode("utf-8")).hexdigest()[:16]

    image = None
    if snapshot.screenshot_jpeg is not None:
        if model_has_vision and snapshot.screen_recording_granted:
            image = snapshot.screenshot_jpeg
        elif not model_has_vision:
            notes.append("model is text-only: screenshot not attached")
        else:
            notes.append("screen recording not granted: no screenshot")

    return StructuredObservation(
        app=snapshot.app, window_title=snapshot.window_title, text=text, fingerprint=fingerprint,
        elements_total=len(snapshot.elements),
        elements_shown=min(len(snapshot.elements), MAX_ELEMENTS) if snapshot.accessibility_granted else 0,
        image=image, notes=tuple(notes),
    )
