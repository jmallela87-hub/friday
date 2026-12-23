"""Typed actions. The model may only produce these; there is no free-form shell string."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ActionError(ValueError):
    """Raised when a proposed action does not match its schema. Never executed."""


class ActionKind(str, Enum):
    CLICK_ELEMENT = "click_element"    # target: accessibility element id
    TYPE_TEXT = "type_text"            # text
    PRESS_KEYS = "press_keys"          # keys: e.g. "cmd+l"
    SCROLL = "scroll"                  # direction: up|down, amount: 1..20
    OPEN_APP = "open_app"              # app: bundle name from a fixed list
    FOCUS_APP = "focus_app"            # app
    RUN_COMMAND = "run_command"        # command: argv list, validated by policy
    READ_FILE = "read_file"            # path
    WRITE_FILE = "write_file"          # path, text
    DELETE_FILE = "delete_file"        # path
    WAIT = "wait"                      # seconds: 0..10
    DONE = "done"                      # summary


# Required fields and their types per kind. Anything not listed is rejected.
_SCHEMA: dict[ActionKind, dict[str, type]] = {
    ActionKind.CLICK_ELEMENT: {"target": str},
    ActionKind.TYPE_TEXT: {"text": str},
    ActionKind.PRESS_KEYS: {"keys": str},
    ActionKind.SCROLL: {"direction": str, "amount": int},
    ActionKind.OPEN_APP: {"app": str},
    ActionKind.FOCUS_APP: {"app": str},
    ActionKind.RUN_COMMAND: {"command": list},
    ActionKind.READ_FILE: {"path": str},
    ActionKind.WRITE_FILE: {"path": str, "text": str},
    ActionKind.DELETE_FILE: {"path": str},
    ActionKind.WAIT: {"seconds": (int, float)},
    ActionKind.DONE: {"summary": str},
}

_MAX_TEXT = 4000


@dataclass(frozen=True)
class Action:
    kind: ActionKind
    params: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Frozen dataclass: validate through the same schema the parser uses.
        _validate(self.kind, self.params)


def _validate(kind: ActionKind, params: dict[str, Any]) -> None:
    schema = _SCHEMA[kind]
    extra = set(params) - set(schema)
    if extra:
        raise ActionError(f"{kind.value}: unexpected fields {sorted(extra)}")
    for name, typ in schema.items():
        if name not in params:
            raise ActionError(f"{kind.value}: missing field '{name}'")
        value = params[name]
        # bool is a subclass of int; reject it explicitly for numeric fields.
        if isinstance(value, bool) or not isinstance(value, typ):
            raise ActionError(f"{kind.value}: field '{name}' has the wrong type")
    if kind in (ActionKind.TYPE_TEXT, ActionKind.WRITE_FILE, ActionKind.DONE):
        text = params.get("text", params.get("summary"))
        if len(text) > _MAX_TEXT:
            raise ActionError(f"{kind.value}: text longer than {_MAX_TEXT} characters")
    if kind is ActionKind.SCROLL:
        if params["direction"] not in ("up", "down"):
            raise ActionError("scroll: direction must be 'up' or 'down'")
        if not 1 <= params["amount"] <= 20:
            raise ActionError("scroll: amount must be 1..20")
    if kind is ActionKind.WAIT and not 0 <= params["seconds"] <= 10:
        raise ActionError("wait: seconds must be 0..10")
    if kind is ActionKind.RUN_COMMAND:
        cmd = params["command"]
        if not cmd or not all(isinstance(a, str) for a in cmd):
            raise ActionError("run_command: command must be a non-empty list of strings")


def parse_action(raw: Any) -> Action:
    """Turn a model's JSON object into a validated Action, or raise ActionError."""
    if not isinstance(raw, dict):
        raise ActionError("action must be a JSON object")
    if "kind" not in raw:
        raise ActionError("action has no 'kind'")
    try:
        kind = ActionKind(raw["kind"])
    except ValueError as exc:
        raise ActionError(f"unknown action kind: {raw['kind']!r}") from exc
    params = {k: v for k, v in raw.items() if k != "kind"}
    return Action(kind=kind, params=params)
