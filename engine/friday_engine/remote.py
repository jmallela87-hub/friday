"""Python-to-app request/reply channel for screen observation and computer control.

The engine cannot see the screen or post input events itself; the macOS app can.
So the engine emits `desktop_request` events and the app answers each one with a
`desktop_reply` line on stdin. Every failure raises, and the task loop treats a
raised observer or executor as a failed step, so the channel fails closed:

- no reply within the timeout -> DesktopTimeout
- reply with ok=false         -> DesktopError with the app's code
- malformed reply             -> DesktopError (never a guessed value)

The fingerprint is recomputed here from the text, so the app cannot make two
different screens look identical or the same screen look changed.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import threading
import time
from typing import Any, Callable

from .actions import Action
from .task import Observation

MAX_OBSERVATION_CHARS = 20_000
MAX_SCREENSHOT_BYTES = 4 * 1024 * 1024
MAX_SCREENSHOT_AGE_SECONDS = 10.0
MAX_SCREENSHOT_CLOCK_SKEW_SECONDS = 2.0
MAX_SCREENSHOT_DIMENSION = 8192
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
OBSERVE_TIMEOUT_SECONDS = 10.0
EXECUTE_TIMEOUT_SECONDS = 30.0


class DesktopError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class DesktopTimeout(DesktopError):
    def __init__(self, op: str) -> None:
        super().__init__("desktop_timeout", f"the Mac app did not answer '{op}' in time")


class DesktopChannel:
    """Sends one desktop request at a time and waits for its matching reply."""

    def __init__(self, emit: Callable[[dict[str, Any]], None]) -> None:
        self._emit = emit
        self._lock = threading.Lock()
        self._waiting: dict[str, tuple[threading.Event, list[dict[str, Any]]]] = {}
        self._counter = 0

    def call(self, op: str, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
        with self._lock:
            self._counter += 1
            req_id = f"d{self._counter}"
            event, box = threading.Event(), []
            self._waiting[req_id] = (event, box)
        try:
            self._emit({"event": "desktop_request", "req_id": req_id, "op": op, "payload": payload})
            if not event.wait(timeout):
                raise DesktopTimeout(op)
        finally:
            with self._lock:
                self._waiting.pop(req_id, None)
        reply = box[0]
        if reply.get("ok") is not True:
            err = reply.get("error")
            code = err.get("code", "desktop_failed") if isinstance(err, dict) else "desktop_failed"
            message = err.get("message", "the Mac app reported a failure") if isinstance(err, dict) else \
                "the Mac app reported a failure"
            raise DesktopError(str(code)[:64], str(message)[:300])
        result = reply.get("result")
        if not isinstance(result, dict):
            raise DesktopError("desktop_bad_reply", f"'{op}' reply had no result object")
        return result

    def deliver(self, msg: dict[str, Any]) -> bool:
        """Route a `desktop_reply` line. Returns False for a reply nobody is waiting for."""
        req_id = msg.get("req_id")
        if not isinstance(req_id, str):
            return False
        with self._lock:
            entry = self._waiting.get(req_id)
        if entry is None:
            return False
        entry[1].append(msg)
        entry[0].set()
        return True


def parse_screenshot(shot: Any, now: float) -> tuple[bytes, float]:
    """Validate the app's screenshot object. Returns (png bytes, captured_at). Raises DesktopError.

    Contract (the Swift side must match): {"format": "png", "encoding": "base64", "data": str,
    "sha256": hex of the decoded PNG, "width": int, "height": int, "captured_at": unix seconds}.
    """
    def bad(message: str) -> DesktopError:
        return DesktopError("desktop_bad_reply", f"screenshot {message}")

    if not isinstance(shot, dict):
        raise bad("must be an object")
    if shot.get("format") != "png" or shot.get("encoding") != "base64":
        raise bad("must be base64 PNG")
    data = shot.get("data")
    if not isinstance(data, str) or len(data) > MAX_SCREENSHOT_BYTES * 4 // 3 + 8:
        raise bad("data is missing or too large")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise bad("is not valid base64") from None
    if len(raw) > MAX_SCREENSHOT_BYTES or not raw.startswith(PNG_SIGNATURE):
        raise bad("is not a PNG within the size limit")
    if shot.get("sha256") != hashlib.sha256(raw).hexdigest():
        raise bad("checksum does not match")
    for dim in ("width", "height"):
        value = shot.get(dim)
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_SCREENSHOT_DIMENSION:
            raise bad(f"{dim} is invalid")
    captured = shot.get("captured_at")
    if isinstance(captured, bool) or not isinstance(captured, (int, float)):
        raise bad("has no capture time")
    age = now - float(captured)
    if age > MAX_SCREENSHOT_AGE_SECONDS or age < -MAX_SCREENSHOT_CLOCK_SKEW_SECONDS:
        raise DesktopError("stale_screenshot", "the screenshot is too old to plan from")
    return raw, float(captured)


class RemoteObserver:
    """Observer whose observations come from the app's Accessibility and ScreenCaptureKit code.

    With want_screenshot=True the app is asked for a fresh PNG, and it is validated here. Without it
    the observation is text only, and no pixels are requested at all."""

    def __init__(self, channel: DesktopChannel, timeout: float = OBSERVE_TIMEOUT_SECONDS,
                 want_screenshot: bool = False) -> None:
        self._channel = channel
        self._timeout = timeout
        self._want_screenshot = want_screenshot

    def observe(self) -> Observation:
        result = self._channel.call("observe", {"screenshot": self._want_screenshot}, self._timeout)
        text = result.get("text")
        if not isinstance(text, str):
            raise DesktopError("desktop_bad_reply", "observe reply needs a string 'text'")
        if len(text) > MAX_OBSERVATION_CHARS:
            raise DesktopError("desktop_bad_reply", "observe reply text is too long")
        image_png: bytes | None = None
        captured_at: float | None = None
        if self._want_screenshot and result.get("screenshot") is not None:
            image_png, captured_at = parse_screenshot(result["screenshot"], time.time())
        elif self._want_screenshot:
            raise DesktopError("screenshot_unavailable",
                               "the app returned no screenshot; screen observation may be off in Settings")
        digest = hashlib.sha256(text.encode("utf-8"))
        if image_png is not None:
            digest.update(hashlib.sha256(image_png).digest())
        return Observation(text=text, fingerprint=digest.hexdigest()[:16],
                           image_png=image_png, captured_at=captured_at)


# Only these kinds may travel to the Mac app. File and shell actions are not
# executed by the app; they are refused here until an engine-side executor exists.
APP_EXECUTABLE_KINDS = frozenset({"click_element", "type_text", "press_keys", "scroll", "open_app", "focus_app"})
LOCAL_KINDS = frozenset({"wait"})


class RemoteExecutor:
    """Executor that asks the app to perform GUI actions, and handles `wait` itself."""

    def __init__(self, channel: DesktopChannel, timeout: float = EXECUTE_TIMEOUT_SECONDS,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._channel = channel
        self._timeout = timeout
        self._sleep = sleep

    def execute(self, action: Action) -> None:
        kind = action.kind.value
        if kind in LOCAL_KINDS:
            self._sleep(float(action.params["seconds"]))
            return
        if kind not in APP_EXECUTABLE_KINDS:
            raise DesktopError("not_app_action", f"'{kind}' is not executed by the Mac app")
        result = self._channel.call("execute", {"kind": kind, "params": action.params}, self._timeout)
        if result.get("performed") is not True:
            raise DesktopError("not_performed", "the Mac app did not confirm the action was performed")
