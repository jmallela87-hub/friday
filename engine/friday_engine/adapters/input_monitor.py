# Adapted from Open Skydive, src/openskydive/act/interrupt.py (MIT, see NOTICE.md).
"""Listen-only macOS input monitor: real user input pauses the agent; Esc x2 kills it.

Injected events carry OUR_TAG (see mac_quartz.py) and are ignored, so the agent never
treats its own clicks as user takeover. The tap is listen-only and never blocks input.
It needs Input Monitoring permission; without it the tap cannot be created and `error` is set.
"""

from __future__ import annotations

import threading
import time
from typing import Callable

from .killswitch import KillSwitch
from .mac_quartz import OUR_TAG

ESC_KEYCODE = 53  # kVK_Escape on macOS


class UserInputMonitor:
    def __init__(
        self,
        killswitch: KillSwitch,
        on_user_input: Callable[[str], None] | None = None,
        on_kill: Callable[[], None] | None = None,
    ):
        self.killswitch = killswitch
        self.on_user_input = on_user_input
        self.on_kill = on_kill
        self.last_user_input: float | None = None  # time.monotonic()
        self.user_events = 0
        self.error: str | None = None
        self._loop = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()

    def handle(self, kind: str, keycode: int | None, tagged: bool, now: float | None = None) -> None:
        """Process one input event. Tagged (agent-posted) events are ignored."""
        if tagged:
            return
        now = time.monotonic() if now is None else now
        if kind == "key_down" and keycode == ESC_KEYCODE:
            if self.killswitch.on_escape(now) and self.on_kill:
                self.on_kill()
                return
        self.last_user_input = now
        self.user_events += 1
        if self.on_user_input:
            self.on_user_input(kind)

    def idle_for(self, now: float | None = None) -> float:
        if self.last_user_input is None:
            return float("inf")
        now = time.monotonic() if now is None else now
        return now - self.last_user_input

    # --- macOS tap (not exercised in this build's tests; requires a Mac) ---

    def start(self) -> "UserInputMonitor":
        self._thread = threading.Thread(target=self._run_quartz, name="friday-input-tap", daemon=True)
        self._thread.start()
        if not self._ready.wait(2.0):
            self.error = "input monitor startup timed out"
        return self

    def stop(self) -> None:
        if self._loop is not None:
            import Quartz as Q

            Q.CFRunLoopStop(self._loop)
            self._loop = None

    def _run_quartz(self) -> None:
        try:
            import Quartz as Q
        except Exception as exc:  # not macOS, or pyobjc missing
            self.error = f"pyobjc Quartz unavailable: {exc}"
            self._ready.set()
            return
        kinds = {
            Q.kCGEventKeyDown: "key_down",
            Q.kCGEventLeftMouseDown: "mouse_down",
            Q.kCGEventRightMouseDown: "mouse_down",
            Q.kCGEventOtherMouseDown: "mouse_down",
            Q.kCGEventScrollWheel: "scroll",
            Q.kCGEventMouseMoved: "mouse_move",
            Q.kCGEventLeftMouseDragged: "mouse_drag",
        }
        mask = 0
        for t in kinds:
            mask |= Q.CGEventMaskBit(t)
        holder: dict = {}

        def callback(proxy, etype, event, refcon):
            if etype in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
                if holder.get("tap") is not None:
                    Q.CGEventTapEnable(holder["tap"], True)
                return event
            kind = kinds.get(etype)
            if kind:
                tagged = Q.CGEventGetIntegerValueField(event, Q.kCGEventSourceUserData) == OUR_TAG
                keycode = Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventKeycode) if kind == "key_down" else None
                try:
                    self.handle(kind, keycode, tagged)
                except Exception:
                    pass  # never let a callback error disable the tap silently
            return event

        tap = Q.CGEventTapCreate(
            Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionListenOnly, mask, callback, None
        )
        if tap is None:
            self.error = "could not create event tap (grant Input Monitoring to the app)"
            self._ready.set()
            return
        holder["tap"] = tap
        src = Q.CFMachPortCreateRunLoopSource(None, tap, 0)
        self._loop = Q.CFRunLoopGetCurrent()
        Q.CFRunLoopAddSource(self._loop, src, Q.kCFRunLoopCommonModes)
        Q.CGEventTapEnable(tap, True)
        self._ready.set()
        Q.CFRunLoopRun()
