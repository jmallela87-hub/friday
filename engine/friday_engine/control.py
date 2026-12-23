"""Voice control words, decided by code, never by the model.

Only exact, short phrases count. Anything longer or ambiguous is not a control
word; it is passed to the planner as ordinary speech.
"""

from __future__ import annotations

import re
from enum import Enum


class Control(str, Enum):
    PAUSE = "pause"
    RESUME = "resume"
    CANCEL = "cancel"      # stop the current task and any model request in flight
    SLEEP = "sleep"        # stop listening for commands; wake word still required to resume
    DISABLE = "disable"    # turn FRIDAY off until the user turns it on again
    REPEAT = "repeat"      # speak the last response again
    CONFIRM = "confirm"    # valid only while a confirmation is pending; the engine decides
    DENY = "deny"          # valid only while a confirmation is pending; the engine decides


_PHRASES: dict[str, Control] = {
    "pause": Control.PAUSE,
    "hold on": Control.PAUSE,
    "resume": Control.RESUME,
    "continue": Control.RESUME,
    "cancel": Control.CANCEL,
    "stop": Control.CANCEL,
    "never mind": Control.CANCEL,
    "sleep": Control.SLEEP,
    "go to sleep": Control.SLEEP,
    "disable friday": Control.DISABLE,
    "turn off": Control.DISABLE,
    "repeat": Control.REPEAT,
    "repeat that": Control.REPEAT,
    "confirm": Control.CONFIRM,
    "yes": Control.CONFIRM,
    "deny": Control.DENY,
    "no": Control.DENY,
}

_WAKE = re.compile(r"^(hey\s+)?friday[,\s]+|[,\s]+friday$")


def _normalise(text: str, strip_wake: bool = True) -> str:
    t = text.lower().strip()
    t = re.sub(r"[^\w\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    # One optional wake phrase at either end is allowed: "Hey Friday, stop".
    if strip_wake:
        t = _WAKE.sub("", t).strip()
    return t


def parse_control(text: str) -> Control | None:
    """Return a control word only when the whole utterance is that word.

    Exact phrases are checked before the wake word is removed, so "disable friday"
    is not reduced to "disable".
    """
    if not text or len(text) > 60:
        return None
    full = _normalise(text, strip_wake=False)
    if full in _PHRASES:
        return _PHRASES[full]
    return _PHRASES.get(_normalise(text))
