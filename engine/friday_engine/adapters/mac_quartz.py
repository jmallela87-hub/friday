"""macOS keyboard, mouse and scroll output for FRIDAY actions, using Quartz CGEvent.

Adapted in part from Open Skydive, src/openskydive/act/quartz.py (MIT, see NOTICE.md).

Design:
- Planning is pure. `plan_action` turns a FRIDAY Action into a list of Stroke objects, with
  no Quartz import. It is tested on any OS.
- Posting is the only Quartz-dependent step. `MacKeyboardExecutor.execute` posts the plan.
- Every posted event carries OUR_TAG so the input monitor ignores the agent's own input.
- Unsupported actions raise NotSupported. Nothing is simulated.
- Element clicks need an accessibility backend, which is not in this build.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass

from ..actions import Action, ActionKind

OUR_TAG = 0x05C7D1FE  # marker written into kCGEventSourceUserData

# Virtual key codes (kVK_*) for US ANSI layout. Non-US layouts may type different characters
# for the same code, so letter and symbol keys in shortcuts are layout-dependent.
KEYCODES = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11,
    "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21,
    "6": 22, "5": 23, "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31,
    "u": 32, "[": 33, "i": 34, "p": 35, "return": 36, "l": 37, "j": 38, "'": 39, "k": 40,
    ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46, ".": 47, "tab": 48, "space": 49,
    "`": 50, "backspace": 51, "escape": 53, "left": 123, "right": 124, "down": 125, "up": 126,
}
MODIFIER_FLAGS = {  # CGEventFlags masks
    "cmd": 0x100000, "shift": 0x20000, "alt": 0x80000, "ctrl": 0x40000,
}
MODIFIER_ALIASES = {"command": "cmd", "option": "alt", "opt": "alt", "control": "ctrl"}
TYPE_CHUNK = 20  # UTF-16 units per unicode event, kept small so apps don't drop characters
MAX_SCROLL_LINES = 20


class NotSupported(RuntimeError):
    """The action needs a backend this build does not have."""


@dataclass(frozen=True)
class Stroke:
    """One output step. kind is 'key' (keycode + flags + down), 'text', 'scroll' or 'wait'."""

    kind: str
    keycode: int = 0
    flags: int = 0
    down: bool = False
    text: str = ""
    dy: int = 0
    seconds: float = 0.0


def parse_keys(spec: str) -> tuple[int, list[str]]:
    """'cmd+shift+s' -> (flags, ['s']). Raises ValueError on unknown names."""
    flags = 0
    main: list[str] = []
    for part in (p.strip().lower() for p in spec.split("+")):
        if not part:
            raise ValueError("empty key name")
        part = MODIFIER_ALIASES.get(part, part)
        if part in MODIFIER_FLAGS:
            flags |= MODIFIER_FLAGS[part]
        elif part in KEYCODES:
            main.append(part)
        else:
            raise ValueError(f"unknown key '{part}'")
    if len(main) != 1:
        raise ValueError("a key combination needs exactly one non-modifier key")
    return flags, main


def plan_action(action: Action) -> list[Stroke]:
    """Pure: map a validated FRIDAY Action to output strokes. Raises NotSupported or ValueError."""
    k, p = action.kind, action.params
    if k is ActionKind.TYPE_TEXT:
        text = p["text"]
        return [Stroke("text", text=text[i:i + TYPE_CHUNK]) for i in range(0, len(text), TYPE_CHUNK)]
    if k is ActionKind.PRESS_KEYS:
        flags, main = parse_keys(p["keys"])
        code = KEYCODES[main[0]]
        return [Stroke("key", code, flags, True), Stroke("key", code, flags, False)]
    if k is ActionKind.SCROLL:
        amount = p["amount"]
        if not 1 <= amount <= MAX_SCROLL_LINES:
            raise ValueError("scroll amount out of range")
        return [Stroke("scroll", dy=amount if p["direction"] == "up" else -amount)]
    if k is ActionKind.WAIT:
        return [Stroke("wait", seconds=float(p["seconds"]))]
    if k is ActionKind.CLICK_ELEMENT:
        raise NotSupported("element clicks need the accessibility backend, which this build does not include")
    raise NotSupported(f"{k.value} is not an input action")


class MacKeyboardExecutor:
    """Posts planned strokes with Quartz. Construct only on macOS with pyobjc installed."""

    def __init__(self, post_strokes: bool = True) -> None:
        self._post_strokes = post_strokes
        self._Q = None
        if post_strokes:
            import Quartz as Q  # deferred: not importable off macOS

            self._Q = Q
            self._source = Q.CGEventSourceCreate(Q.kCGEventSourceStateHIDSystemState)

    def execute(self, action: Action) -> None:
        for stroke in plan_action(action):
            self._post(stroke)

    def _post(self, s: Stroke) -> None:
        Q = self._Q
        if s.kind == "wait":
            import time
            time.sleep(s.seconds)
            return
        if Q is None:
            raise RuntimeError("executor was created without posting enabled")
        if s.kind == "key":
            ev = Q.CGEventCreateKeyboardEvent(self._source, s.keycode, s.down)
            Q.CGEventSetFlags(ev, s.flags)
        elif s.kind == "text":
            ev = Q.CGEventCreateKeyboardEvent(self._source, 0, True)
            Q.CGEventKeyboardSetUnicodeString(ev, len(s.text.encode("utf-16-le")) // 2, s.text)
        elif s.kind == "scroll":
            ev = Q.CGEventCreateScrollWheelEvent(self._source, Q.kCGScrollEventUnitLine, 1, s.dy)
        else:
            raise ValueError(s.kind)
        Q.CGEventSetIntegerValueField(ev, Q.kCGEventSourceUserData, OUR_TAG)
        Q.CGEventPost(Q.kCGHIDEventTap, ev)


def open_app(app: str, allowed: set[str]) -> None:
    """Open a macOS app by name. Only names in `allowed` (the policy's list) are launched."""
    if app not in allowed:
        raise PermissionError(f"{app!r} is not in the allowed app list")
    subprocess.run(["/usr/bin/open", "-a", app], check=True, timeout=15)
